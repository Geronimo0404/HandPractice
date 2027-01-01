from audit import *
from collections import Counter


def quaternion(m):
    # row-major rotation matrices to normalized (x,y,z,w) unit quaternions
    a = m.reshape(-1, 3, 3)
    v = np.zeros((len(a), 4))
    ix = np.argmax(
        np.c_[np.diagonal(a, axis1=1, axis2=2), np.trace(a, axis1=1, axis2=2)], 1
    )
    for i in range(4):
        sel = ix == i
        b = a[sel]
        if i == 3:
            v[sel] = np.stack(
                [
                    b[:, 2, 1] - b[:, 1, 2],
                    b[:, 0, 2] - b[:, 2, 0],
                    b[:, 1, 0] - b[:, 0, 1],
                    1 + np.trace(b, axis1=1, axis2=2),
                ],
                1,
            )
        else:
            j, k = (i + 1) % 3, (i + 2) % 3
            v[sel, i] = 1 + b[:, i, i] - b[:, j, j] - b[:, k, k]
            v[sel, j] = b[:, j, i] + b[:, i, j]
            v[sel, k] = b[:, k, i] + b[:, i, k]
            v[sel, 3] = b[:, k, j] - b[:, j, k]
    return unit(v).reshape(len(m), -1)


def prepare(notes, meta, duration, fps=38, debug=False,notify=lambda *a:None,stream=False):
    warnings = []
    agents, rep = solve(notes,notify,stream,meta,warnings)
    events = []

    def warn(t, msg):
        warnings.append([round(float(t), 3), msg])

    for p in rep["problems"]:
        warn(p["t"], p["hand"] + " · " + p["kind"] + " / " + p["cat"])
    physical = {
        id(note): end for agent in agents.values() for _, end, note in agent.performance
    }
    for eventId,(n, info) in enumerate(zip(notes, meta)):
        ag = agents[n.hand]
        f = ag.finger_for(n)
        if info.get("glide"):
            if not ag.is_gliss(n) or abs(ag.gliss_start[id(n)]-n.start)>.0001:
                raise ValueError(f"{n.start:.3f}s 滑奏超出移动速度，未更改节奏")
            f=info["slideFinger"]
        if not f or n.finger and n.finger != f:
            raise ValueError(
                f"{n.start:.2f}s {n.hand} {note_name(n.pitch)} 无法按原谱安排指法"
            )
        events.append(
            dict(
                **info,eventId=eventId,
                a=n.start,
                b=n.end,
                release=info.get("slideEnd",min(n.end, max(n.start + 0.035, physical.get(id(n), n.end)))),
                p=n.pitch,
                v=n.velocity,
                h=n.hand,
                f=f,
            )
        )
    events.sort(key=lambda e: (e["a"], e["p"]))
    # A key passed between hands needs room for both thumb pads.
    prev={}
    for e in events:
        old=prev.get(e["p"])
        if (old and old["h"]!=e["h"] and not (old.get("glide") or e.get("glide"))
                and e["a"]-old["release"]<.125):
            # Only the physical key return and new downstroke require
            # separation. Don't deduct a blanket clearance time for the
            # moving hand. Opposing fingers share front and back lanes.
            old['passOut']=True
            e['passIn']=True
            limit=max(old["a"]+.035,e["a"]-.042)
            if limit<old["release"]:
                old["release"]=limit
                warn(limit,note_name(e["p"])+" · 双手同键交接，前指提前离键，保留声音时值")
        prev[e["p"]]=e
    # Denser samples through key edges and the wrist turn.
    from glides import transitions
    transitions(events)
    glide_times=[]
    for e in events:
        if e.get('glide'):
            glide_times.extend(np.linspace(e['a']-e['slideLead'], e['a'],5))
            glide_times.extend(np.linspace(e['a'],min(e['release'],e['a']+.4),10))
            if e['release']-e['a']>.4:
                glide_times.extend(np.linspace(e['release']-.05,e['release'],6))
    times = np.unique(
        np.round(
            np.clip(
                np.r_[
                    np.arange(0, duration, 1 / fps),
                    duration, glide_times,
                    [
                        x
                        for e in events
                        for x in [
                            e["a"],
                            e["release"],
                            e["release"] - min(0.05, (e["release"] - e["a"]) * 0.35),
                        ]
                    ],
                ],
                0,
                duration,
            ),
            6,
        )
    )
    # A rolled grip may share a key return with a reattack. Re-solve the
    # nonlinear part of that return; SLERP alone can clip a black key.
    rolled={}
    for e in events:
        if e.get("rolled") and not e.get("glide"):
            rolled.setdefault((e["h"],e["release"]),[]).append(e)
    extra=[]
    for (_,release),chord in rolled.items():
        if len(chord)<3:continue
        for edge in (min(e["a"] for e in chord),release):
            for u in edge-np.arange(1,5)*.01:
                i=np.searchsorted(times,u)
                if 0<u<duration and min(times[i]-u,u-times[i-1])>.004:
                    extra.append(u)
    contacts={}
    for h in agents:
        evs=[e for e in events if e['h']==h]
        from synergy import mark_transfers
        mark_transfers(evs)
        previous={}
        for i,e in enumerate(evs):
            f=e['f']
            if f in previous and previous[f]['b']>e['a']+.0005 and previous[f]['release']<=e['a']+.0005:
                warn(previous[f]['release'],h+" · 持音换位提前离键，保留声音时值 · "+note_name(previous[f]['p']))
            if f in previous and previous[f]['release']>e['a']+.0005:
                raise ValueError(f"{e['a']:.3f}s {h} 手 {f} 指仍有持音，不能兼按 {note_name(e['p'])}")
            previous[f]=e
            e['lead']=.018 if e.get('transfer') else e.get('slideLead',.042)
            if i and not (e.get("glide") or evs[i-1].get("glide")) and evs[i-1]['p']==e['p'] and e['a']-evs[i-1]['a']<.24 and evs[i-1]['f']!=f:
                evs[i-1]['lead']=e['lead']=.018
        contacts[h]=[dict(e,b=e['release']) for e in evs]
        from synergy import mixed_edges, single_turns
        sign=1 if h=='R' else -1
        grip_edges=list(mixed_edges(evs,sign))
        for edge in grip_edges:
            for n in contacts[h]:
                if n['f']==4 and min(abs(n['a']-edge),abs(n['b']-edge))<1e-6:
                    n.setdefault('mixEdges',[]).append(edge)
        for edge in grip_edges+list(single_turns(contacts[h],sign)):
            for u in edge-np.arange(1,5)*.01:
                i=np.searchsorted(times,u)
                if 0<u<duration and min(times[i]-u,u-times[i-1])>.004:
                    extra.append(u)
    for e in events:
        if 'artEnd' in e or e.get('accent'):
            for edge in (e['a']-e['lead'],e['release']):
                extra.extend(u for u in edge+np.arange(-4,6)*.01 if 0<u<duration)
    from synergy import return_samples
    extra.extend(return_samples(contacts,times,extra))
    from transitions import samples
    extra.extend(samples(contacts,times,extra))
    if extra:times=np.union1d(times,np.round(extra,6))
    data=dict(duration=duration,events=events,keys=KEYS,times=times.tolist(),warnings=warnings)
    return MotionPlan(agents,contacts,times,data,debug,stream)


from crossing import steer_idle, coordinate, surfaces


def incidents(items):
    """One entry per continuous incident, retain its first timestamp."""
    last={}
    out=[]
    for t,msg in sorted(items):
        if t-last.get(msg,-1)>.041:
            out.append([round(float(t),3),msg])
        last[msg]=t
    return out


def invalid_frame_ranges(frames,begin,limit):
    """A failed sample invalidates the two neighbouring interpolation intervals.
    The shared endpoint of two tiles is included; ranges are global, half-open.
    No other valid sample is classified as a failed musical note.
    """
    out=[]
    for i in sorted(set(frames)):
        lo=max(0,begin+i-1)
        hi=min(limit,begin+i+1)
        if lo>=hi:continue
        if out and lo<=out[-1][1]:out[-1][1]=max(out[-1][1],hi)
        else:out.append([lo,hi])
    return out


class MotionPlan:
    # Global hand, phrase and fingering state. Only sampling, IK and audits
    # are tiled. Every tile uses the same clock and retains a shared end frame.
    def __init__(self,agents,contacts,times,data,debug,stream=False):
        self.stream=stream
        self.agents,self.contacts,self.times,self.data=agents,contacts,times,data
        self.rigs={h:Rig(h) for h in agents}
        self.raw={h:{} for h in agents}
        self.debug=debug

    def blocks(self,size=360):
        return [(i,min(len(self.times)-1,i+size)) for i in range(0,len(self.times)-1,size)]

    def render(self,begin,last,progress=lambda *a:None):
        times=self.times
        # Blur stencils in both IK passes, anticipatory clearance and
        # neighbour voting all require context on BOTH sides of the seam.
        lo=max(0,np.searchsorted(times,times[begin]-1.95)-44)
        hi=min(len(times),np.searchsorted(times,times[last]+1.95)+45)
        t=times[lo:hi]
        core=slice(begin-lo,last-lo+1)
        pair={};raw={};failed=set();warnings=[];paths={};stats={};invalid={}
        for h,agent in self.agents.items():
            name='计算'+('左' if h=='L' else '右')+'手动作'
            cache=self.raw[h]
            for j in range(lo,hi):
                if (j-lo)%16==0:progress(name,j-lo,hi-lo)
                if j not in cache:cache[j]=points(agent,times[j])
            raw[h]=np.array([cache[j] for j in range(lo,hi)])
            if self.debug:Path('points-'+h+'.json').write_text(json.dumps(raw[h].tolist()))
            progress(name,hi-lo,hi-lo)
        from posture import clearance_weight
        from coordination import trajectory, ease_release
        releases=[]
        flight=trajectory(raw,self.contacts,t,self.rigs,releases)
        space=clearance_weight(raw)
        for h in self.agents:
            rig=self.rigs[h];evs=self.contacts[h]
            w,r,q,p=rig.solve(raw[h],evs,t,space=space,flight=flight[h])
            pair[h]=(rig,w,r,p,evs)
        checked=0
        preflight=[]
        if self.stream:
            progress('检查指法与持音')
            window=(times[begin] if begin else -np.inf,
                    times[last] if last<len(times)-1 else np.inf)
            rep=check_poses(self.agents,window,progress)
            checked=rep['samples']
            preflight=[[round(float(p['t']),3),p['hand']+' · '+p['kind']+' / '+p['cat']]
                       for p in rep['problems']]
        progress('协调双手轨迹')
        steer_idle(pair,t,raw,flight)
        from transitions import even_steps
        for _,w,r,_,evs in pair.values():
            even_steps(evs,t,w,r)
        ease_release(pair,t,releases)
        from coordination import ease_departure
        ease_departure(pair,t)
        from glides import animate
        for h,parts in pair.items():
            animate(*parts,t)
        from flow import pass_over
        pass_over(pair,t)
        mesh=surfaces(pair,progress)
        progress("检查双手间距")
        issues,details=coordinate(pair,t,mesh,progress)
        import forearm
        arms,issues=forearm.coordinate(pair,raw,t,mesh,issues,details,flight)
        for i,msg in issues:
            if core.start<=i<core.stop:warnings.append((t[i],msg))
        at=next((t[i] for i,msg in issues if "三维网格相交" in msg
                 and core.start<=i<core.stop and all(parts[3][i].any() for parts in pair.values())),None)
        if at is not None:
            warnings.append((at,'双手同时触键受限，建议核对指法与左右手分配'))
        collision={}
        if details:
            for key,val in details.items():
                collision[key]=val[core].max(0).round(3).tolist() if key=='lift' else int(val[core].sum())
        for h,(rig,w,r,p,evs) in pair.items():
            progress('检查'+('左' if h=='L' else '右')+'手触键与手型')
            bad_frames=set()
            issues,m,l=inspect_motion(rig,w[core],r[core],p[core],t[core],evs,failed,tuple(v[core] for v in mesh[h]),bad_frames)
            if bad_frames:invalid[h]=invalid_frame_ranges(bad_frames,begin,len(times)-1)
            warnings.extend((ti,h+' · '+msg) for ti,msg in issues)
            for i in np.where((norm(np.diff(w[core],axis=0))[:,0]>5+np.diff(t[core])*1800))[0]:
                warnings.append((t[core][i],h+' · 腕部移动过快'))
            stats[h]=[len(m),sum(1-x[1] for x in m),round(max((x[0] for x in m),default=0),3),
                      np.round([np.min(l,0),np.max(l,0)],3).tolist() if l else []]
            paths[h]=np.c_[w[core],quaternion(r[core]),quaternion(arms[h][core])].round(6).tolist()
        return dict(begin=begin,last=last,paths=paths,warnings=preflight+incidents(warnings),
                    stats=stats,checked=checked,failed=sorted(failed),collision=collision,
                    **({"invalidIntervals":invalid} if invalid else {}))


def perform(notes,meta,duration,fps=38,debug=False):
    plan=prepare(notes,meta,duration,fps,debug)
    block=plan.render(0,len(plan.times)-1)
    block['warnings']=incidents(plan.data['warnings']+block['warnings'])
    return {**plan.data,**block}
