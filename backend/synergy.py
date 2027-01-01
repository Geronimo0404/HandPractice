"""Posture-dependent regularization. Lengths in mm, angles in radians."""
import numpy as np
from rig import KEYS, P, smooth, rotate, axisrot
# P95 absolute neighbour differences and median absolute differences
# (0.7.0.3 shipped examples, clear adjacent meshes only, see calibration).
P95=np.radians([[36.4,32.7,12.4,17.6],[34.8,36.1,13,20.7],[54.2,32.4,18,54.2]])
MED=np.radians([[14.5,9.7,4.7,5.1],[15.4,12.8,4.3,4],[18.8,9.1,5.2,7.5]])

def strain(q,lo,hi):
    # Progressively reduce relative freedom as either neighbour nears
    # its mechanical stops. No new hard angles or changes to bone lengths.
    x=q[:,1:,:4]
    extent=abs(2*(x-lo[1:,:4])/(hi[1:,:4]-lo[1:,:4])-1)
    edge=np.maximum(extent[:,1:],extent[:,:-1])
    allowance=P95-(P95-MED)*edge**4
    d=np.diff(x,axis=1)
    return np.sign(d)*np.maximum(0,abs(d)-allowance)

def groups(notes,t,s):
    # Match physical concurrent grips, not a series of fast scale notes.
    dense=np.zeros(len(t));outside=dense.copy();inside=dense.copy(); centre=dense.copy()
    local=[e for e in notes if e['a']<t[-1]+.25 and e['b']>t[0]-.25 and not e.get('glide')]
    for end in sorted({e['a'] for e in local}):
        ns=sorted([e for e in local if e['a']<=end<e['b']-1.e-6],key=lambda e:e['f'])
        if len(ns)<2:continue
        start=min(e['a'] for e in ns)
        stop=min(e['b'] for e in ns)
        if end-start>1e-5 and not all(e.get('rolled') for e in ns):continue
        if any((b['p']-a['p'])*s<=0 for a,b in zip(ns,ns[1:])):continue
        keys=[KEYS[e['p']-21] for e in ns]
        gain=smooth((t-start+.12)/.10)*smooth((stop+.13-t)/.13)
        if len(ns)>=4:
            dense=np.maximum(dense,gain)
            if (ns[0]['f']==1 and ns[-1]['f']==5 and keys[-1]['b']
                    and not any(k['b'] for k in keys[:-1])):
                midpoint=(keys[0]['x']+keys[-1]['x'])/2
                centre+=gain/(outside+gain+1e-20)*(midpoint-centre)
                outside=np.maximum(outside,gain)
        if [e['f'] for e in ns]==[1,3] and keys[0]['b'] and not keys[1]['b']:
            inside=np.maximum(inside,gain*smooth((4*P-abs(keys[0]["x"]-keys[1]["x"]))/P))
    return dense,outside,inside,centre


def orient(wp,root,target,active,s,gains):
    # Mirrored grip priors fitted in motion sweeps on this rig. The key
    # targets still drive the contact Jacobian. Units are radians and mm.
    _,g,h,c=gains
    I=np.eye(3)
    if g.any():
        wp[:,0]+=g*(c+s*9.44-wp[:,0])
        wp[:,1]+=g*(37.55-wp[:,1])
        wp[:,2]+=g*(73.2-wp[:,2])
        root=axisrot(I[1],s*g*.042)@root@axisrot(I[2],-s*g*.222)@axisrot(I[0],-g*.016)
        for f,(dx,z) in enumerate(zip([-2.,.25,-.4,.75,-3.],[-8.57,-30.0,-30.0,-31.60,-60.82])):
            # Preserve the previous black key until its key return.
            gain=g*active[:,f]
            if f!=4:gain=gain*smooth((target[:,f,2]+65)/12)
            target[:,f,0]+=s*gain*dx
            target[:,f,2]+=gain*(z-target[:,f,2])
    if h.any():
        wp+=h[:,None]*[-s*6.4,20,30]
        root=axisrot(I[1],-s*h*.154)@root@axisrot(I[2],s*h*.056)@axisrot(I[0],h*.065)
        target[:,2,2]+=h*active[:,2]*(-38-target[:,2,2])
        target[:,2,0]-=s*h*active[:,2]*6
    return root


def couple(pref,q,lo,hi,active,gain):
    if not gain.any():return
    d=strain(q,lo,hi)*gain[:,None,None]*np.array([.25,.55,.25])[None,:,None]
    mobility=(1.-.8*active[:,1:])[:,:,None]
    pref[:,1:4,:4]+=mobility[:,:-1]*d
    pref[:,2:5,:4]-=mobility[:,1:]*d

def follow(q,w,root,base,active,gain,lo,hi,forward):
    if not gain.any():return
    # Interpolate flexion for a resting finger between two supporting
    # fingers, then adjust the proximal joint for clearance above key tops.
    for f in (2,3):
        g=gain*(1-active[:,f])**2*active[:,f-1]*active[:,f+1]
        if not g.any():continue
        orig=q[:,f,:4].copy()
        q[:,f,:4]=.5*(q[:,f-1,:4]+q[:,f+1,:4])
        q[:,f,1:3]=np.maximum(lo[f,1:3],q[:,f,1:3]-MED[f-1,1:3])
        for i in range(3):
            _,seg,_=forward(q)
            tip=rotate(root,seg[:,f].sum(1))
            clear=18.-(w[:,1]+base[:,f,1]+tip[:,1])
            q[:,f,0]=np.clip(q[:,f,0]-clear/np.maximum(46,abs(tip[:,2])),lo[f,0],hi[f,0])
        q[:,f,:4]=orig+g[:,None]*(q[:,f,:4]-orig)


def preview(hand,pitches,fingers):
    """Probe a sustained grip with the same IK and final skin as playback."""
    from planner import Note, MidiSong, HandAnimator, points
    from audit import inspect_motion
    from rig import Rig
    import pianist
    line=[Note(p,0.,1.,70,0,hand,f) for p,f in zip(pitches,fingers)]
    song=MidiSong(line,[],1.,[0],[],path='grip.musicxml')
    mapping={id(n):n.finger for n in line}
    agent=HandAnimator(song,hand,fingering=mapping,pianist=pianist.active().copy(),repair=False)
    agent.black_rise_in=.5
    t=np.array([.46,.48,.50,.52,.54])
    raw=np.tile(points(agent,.5),(len(t),1,1))
    notes=[dict(p=n.pitch,f=n.finger,a=0.,b=1.,eventId=i) for i,n in enumerate(line)]
    a=Rig(hand)
    w,r,q,p=a.solve(raw,notes,t)
    mid=slice(2,3)
    v,j=a.skin(w[mid],r[mid])
    fail=set()
    issues,_,_=inspect_motion(a,w[mid],r[mid],p[mid],t[mid],notes,fail,(v,j))
    delta=a.sign*np.diff(j[0,8::4,0])
    inversions=int((delta<0).sum())
    differences=np.diff(q[2,1:,:4],axis=0)
    load=np.maximum(0,abs(differences)/P95-1)
    effort=float(np.sum(load**2*np.array([1.,2.,1.])[:,None]))
    if len(fingers)==3:
        # Relative angles alone can miss a whole grip stretched to its
        # stops. Include individual abduction reserve, unloaded digits and
        # palm rotation, using the actual IK ranges and resting arc.
        from posture import relaxed_arc
        neutral=relaxed_arc(a)
        az=np.arctan2(a.sign*neutral[:,0],-neutral[:,2])
        az[0]=np.radians(-40.)
        lateral=q[2,:,3]
        stop=np.where(lateral>az,np.radians([6.,54,54,54,54]),np.radians([-92.,-51,-51,-51,-51]))
        reserve=(lateral-az)/(stop-az)
        effort+=float((reserve**4).sum())
        effort+=float(np.arctan2(r[2,0,0,2],r[2,0,0,0])**2/.31**2)
        # Compare the interior key with its place in the open hand. A
        # valid contact alone does not justify bunching all pads to one side.
        from fingering import _OFF
        keys=np.array([KEYS[k-21]['x'] for k in pitches])
        lanes=np.array([_OFF[f] for f in fingers])
        residual=keys-keys[0]-(keys[-1]-keys[0])*(lanes-lanes[0])/(lanes[-1]-lanes[0])
        effort+=float(np.sum((residual/P)**2))
    return len(fail),inversions+sum('指网格相交' in msg for _,msg in issues),len(issues),effort



def reattack(chord,choice,after,line,plan,meta,evaluate,stop,hand):
    """Repeated inner notes of a chord can stay on their own keys.
    Avoid having adjacent digits exchange places over a loaded white key."""
    if len(after)!=2 or tuple(choice)!=(1,2,4,5):return
    picked=sorted(after,key=lambda n:n.pitch,reverse=hand=='L')
    if (picked[0].end!=picked[1].end or picked[0].end-stop<.30
        or any(n.finger or n.gliss or meta.get(id(n),{}).get('glide')
               or meta.get(id(n),{}).get('rolled') for n in picked)):return
    pitches=tuple(n.pitch for n in picked)
    if pitches!=(chord[1].pitch,chord[2].pitch) or not picked[0].is_black or picked[1].is_black:return
    if tuple(plan.get(id(n)) for n in picked)!=(2,5):return
    for n in line:
        if n is picked[0] or n is picked[1]:continue
        if n.end>stop+1e-6 and n.start<picked[0].end-1e-6:return
        if abs(n.start-picked[0].end)<1e-6 and plan.get(id(n))==4 and n.pitch!=pitches[1]:return
    if not any(evaluate(pitches,(2,4))[:3]):plan[id(picked[1])]=4


def ring_apron(wp,root,target,active,notes,t,s):
    """Bring a white pad towards the player between two elevated keys.
    Carry the contact point through reattacks. Never displace a preceding
    black-key support on the same finger."""
    # Include the original grip even on a seek into a long repeated note.
    local=[n for n in notes if n['a']<t[-1]+.24 and not n.get('glide')]
    repeated={(round(n['a'],6),n['p']):n['b'] for n in local if n['f']==4}
    g=np.zeros(len(t))
    support=np.zeros(len(t))
    for n in local:
        if n['f']!=4 or KEYS[n['p']-21]['b']:continue
        end=repeated.get((round(n['b'],6),n['p']),n['b'])
        if end<t[0]-.10:continue
        adjacent=[m for m in local if m['f'] in (2,5) and KEYS[m['p']-21]['b']
                  and min(n['b'],m['b'])-max(n['a'],m['a'])>.15]
        if not any(m['f']==2 and (n['p']-m['p'])*s==4 for m in adjacent):continue
        if not any(m['f']==5 and (m['p']-n['p'])*s==3 for m in adjacent):continue
        grip=smooth((t-n['a']+.094)/.087)*smooth((end+.1-t)/.1)
        g=np.maximum(g,grip)
        support=np.maximum(support,grip*smooth((n['b']+.175-t)/.18))
    if not g.any():return root
    # Rig calibration over 108 combinations of palm, wrist and pad offsets.
    # Use the raised-key corridor only while the index targets a black key.
    load=smooth((target[:,3,2]+65)/14)*active[:,3]
    h=support*load*smooth((-target[:,1,2]-45)/15)
    g*=load
    wp+=h[:,None]*[-s*5.215,3.638,15.241]
    target[:,3,0]-=s*g*3.054
    target[:,3,2]+=g*10.301
    target[:,1,0]+=s*h*.76
    target[:,1,2]-=h*10.13
    return axisrot(np.eye(3)[1],s*h*.01354)@root@axisrot(np.eye(3)[0],h*.09184)


def refine(groups,hand,plan,notes,meta,cache,reports):
    """Re-open congested grips after the Hand-thesia beam.
    Keep written/editor assignments, occupied fingers and slides inviolate.
    """
    from itertools import combinations
    from fingering import MAX_SPAN, travel_time, _OFF
    s=1 if hand=='R' else -1
    line=[n for _,ns in groups for n in ns]
    buckets={}
    for n in line:
        info=meta.get(id(n),{})
        k=('roll',info.get('bar'),info.get('voice'),n.end) if info.get('rolled') else ('chord',n.start)
        buckets.setdefault(k,[]).append(n)
    def probe(pitches,fs):
        key=hand,pitches,fs
        if key not in cache:cache[key]=preview(*key)
        return cache[key]
    for chord in buckets.values():
        if len(chord) not in (3,4) or any(not plan.get(id(n)) or n.gliss or meta.get(id(n),{}).get('glide') for n in chord):continue
        chord.sort(key=lambda n:s*n.pitch)
        old=tuple(plan[id(n)] for n in chord)
        ps=tuple(n.pitch for n in chord)
        if min(np.diff(old))<=0 or len(set(ps))!=len(chord):continue
        xs=[s*KEYS[p-21]['x'] for p in ps]
        # Model reach reserve, in physical key widths. Don't use a
        # particular pitch, colour pattern, duration or fingering as trigger.
        strain=max((xs[j]-xs[i])/(P*MAX_SPAN[old[i],old[j]])
                   for i,j in combinations(range(len(old)),2))
        # Four loaded pads can exhaust the palm's freedom even with
        # uniform key gaps. Probe them before locking either outside finger.
        # The outside pair may fit while the inner pad is forced
        # sideways. Search reaches beyond a relaxed hand's width.
        width=xs[-1]-xs[0]
        lanes=np.array([_OFF[f] for f in old])
        offset=np.max(abs(np.array(xs)-xs[0]-width*(lanes-lanes[0])/(lanes[-1]-lanes[0])))
        wide=width>P*(_OFF[5]-_OFF[1]) and offset>P
        # Even evenly spaced contacts can tax the outer anchors. Check
        # wide grips against the same measured reach as Rig.solve before
        # committing fingers. Cache previews independently of the score.
        probe_outer=False
        if len(old)<4 and not wide and strain<=1-1/MAX_SPAN[1,5]:
            if width<=P*(_OFF[5]-_OFF[1]):continue
            if ('outer',hand) not in cache:
                from rig import Rig
                cache['outer',hand]=Rig(hand).length[[0,4],:,0].sum()-P
            if width<=cache['outer',hand]:continue
            probe_outer=True
        start=min(n.start for n in chord)
        stop=max(n.end for n in chord)
        if max(n.start for n in chord)>=min(n.end for n in chord):continue
        ids={id(n) for n in chord}
        if any(n.start<stop-1e-6 and n.end>start+1e-6 and id(n) not in ids for n in line):continue
        def evaluate(fs):
            return probe(ps,fs)
        base=evaluate(old)
        if not any(base[:3]) and base[3]<=1:continue
        # Include movement into and out of the grip. Preserve all
        # assignments outside this group, including marked notes.
        neighbours={}
        for finger in range(1,6):
            ns=[n for n in line if id(n) not in ids and plan.get(id(n))==finger]
            neighbours[finger]=(max((n for n in ns if n.end<=start+1e-6),key=lambda n:n.end,default=None),
                                min((n for n in ns if n.start>=stop-1e-6),key=lambda n:n.start,default=None))
        def transition(fs):
            total=0.
            for u,f in zip(chord,fs):
                prev,nxt=neighbours[f]
                for a,b in ((prev,u),(u,nxt)):
                    if a is None or b is None or a.pitch==b.pitch:continue
                    dist=(KEYS[a.pitch-21]['x']-KEYS[b.pitch-21]['x'])/P
                    need=travel_time(dist)
                    available=b.start-a.start-min(.035,a.duration)
                    if need>available+1e-6:return float('inf')
                    total+=(need/max(need,b.start-a.end))**2
            return total
        # A single brush warning must not outrank a much less
        # strained triad. Keep target failures and crossings hard, and
        # never introduce a new warning to obtain a more relaxed grip.
        def rank(result,move):
            missed,crossings,issues,effort=result
            if len(chord)==3:
                return missed,crossings,effort+issues+move
            return missed,crossings,issues,effort+move
        best=rank(base,transition(old))
        choice=old
        for fs in combinations(range(1,6),len(chord)):
            if fs==old:continue
            if any(n.finger and n.finger!=f for n,f in zip(chord,fs)):continue
            reach=max((xs[j]-xs[i])/(P*MAX_SPAN[fs[i],fs[j]])
                      for i,j in combinations(range(len(fs)),2))
            if reach>1:continue
            # A static preview can miss an early release in transit.
            # Preserve the search's one-key reserve when redistributing
            # a playable triad, or the existing margin if already tighter.
            if len(fs)==3 and not base[0] and reach>max(strain,1-1/MAX_SPAN[1,5])+1e-8:continue
            move=transition(fs)
            if not np.isfinite(move):continue
            check=evaluate(fs)
            cost=rank(check,move)
            if cost<best and not any(cost[:2]) and check[2]<=base[2]:
                best=cost
                choice=fs
        if choice!=old:
            # Preserve an existing same-finger reattack relationship when
            # the following note is unmarked and isolated. Do not replace
            # deliberate alternation, a trill or a held neighbour.
            after=[n for n in line if abs(n.start-stop)<1.e-6]
            reattack(chord,choice,after,line,plan,meta,probe,stop,hand)
            if len(after)==1:
                nxt=after[0]
                if (not nxt.finger and not nxt.gliss and not meta.get(id(nxt),{}).get('glide')
                    and not any(n is not nxt and n.start<nxt.end-1e-6 and n.end>stop+1e-6 for n in line)):
                    for n,f in zip(chord,choice):
                        if n.pitch==nxt.pitch and n.end==stop and plan.get(id(nxt))==plan[id(n)]:
                            # A repeated key is also an opportunity to
                            # change fingers before a different key needs f.
                            if not any(plan.get(id(y))==f and y.pitch!=n.pitch
                                       and abs(y.start-nxt.end)<1.e-6 for y in line):
                                plan[id(nxt)]=f
            for n,f in zip(chord,choice):plan[id(n)]=f
        elif any(base[:2]) or (base[3]>1 and not probe_outer):
            lock='，保留指定指法' if any(n.finger for n in chord) else ''
            reports.append([start,hand+' · 组合手型需复核'+lock])


def passage(q,notes,t,s,active,lo):
    # The thumb can pass underneath, with the unloaded index following
    # an arch. Do not apply ordinary chord ordering in this window.
    weight=np.zeros(len(t))
    local=[n for n in notes if n['b']>t[0]-.4 and n['a']<t[-1]+.4]
    for a,b in zip(local,local[1:]):
        if (a.get('glide') or b.get('glide') or a.get('rolled') or b.get('rolled')
            or {a['f'],b['f']}!={1,3} or (a['p']-b['p'])*(a['f']-b['f'])*s>=0
            or abs(a['b']-b['a'])>.08):continue
        start=max(a['a'],b['a']-.30)
        end=min(b['b'],b['a']+.22)
        weight=np.maximum(weight,smooth((t-start)/.12)*smooth((end-t)/.12))
    q[:,1,0]=np.maximum(lo[1,0],q[:,1,0]-MED[0,0]*weight*(1-active[:,1])**2)
    q[:,0,0]=np.minimum(np.radians(52),q[:,0,0]+.5*MED[0,0]*weight*(1-active[:,0])**2)


def clear_ring(q,notes,t,lo,hi):
    # The returning key stops bearing the pad about 21 ms before
    # release. Flex into the palm as the ring clears the black caps.
    for note in notes:
        if not note.get('transfer'):continue
        dt=t-note['a']
        g=smooth((dt+.021)/.021)*smooth((.076-dt)/.062)
        for dim,deg in ((3,3.),(1,10.)):
            q[:,3,dim]=np.clip(q[:,3,dim]+np.radians(deg)*g,lo[3,dim],hi[3,dim])


def mark_transfers(events):
    # Only a sustained chord followed by an isolated repeated white key.
    # Ordinary trills, glissandi and scale crossings retain their timing.
    releases={}
    for n in events:
        releases.setdefault(round(n['release'],6),[]).append(n)
    for e in events:
        if e['f']!=3 or e.get('glide') or e.get('rolled') or KEYS[e['p']-21]['b']:continue
        group=releases.get(round(e['a'],6),())
        if len(group)!=4 or any(n.get('glide') or n['release']-n['a']<.16 for n in group):continue
        if e['release']-e['a']<.20:continue
        if any(n is not e and n['a']<e['a']+.19 and n['release']>e['a']+1e-6 for n in events):continue
        if not any(n['f']==4 and n['p']==e['p'] for n in group):continue
        if sorted(n['f'] for n in group)!=[1,2,4,5]:continue
        if max(n['a'] for n in group)-min(n['a'] for n in group)>.16:continue
        if not all(n.get('rolled') for n in group) and len({n['a'] for n in group})!=1:continue
        e['transfer']=True


def exchange(wp,root,target,active,s,notes,t):
    root=ring_apron(wp,root,target,active,notes,t,s)
    root=separate_depths(wp,root,target,active,s,notes,t)
    root=mixed_turn(wp,root,target,active,s,notes,t)
    I=np.eye(3)
    for e in notes:
        if not e.get('transfer') or e['a']<t[0]-.19 or e['a']>t[-1]+.05:continue
        dt=t-e['a']
        g=smooth((dt+.048)/.041)*smooth((.186-dt)/.12)
        wp+=g[:,None]*[s*12.14,1.7,15.08]
        root=axisrot(I[1],-s*g*.002)@root@axisrot(I[2],-s*g*.054)@axisrot(I[0],-g*.09)
        # Share the front and back of the white key as support passes
        # to digit 3. Keep digit 2 inside the two adjacent black caps.
        support=smooth((dt+.135)/.078)*smooth((.01-dt)/.036)*active[:,1]
        target[:,1,0]+=s*.8*support
        target[:,1,2]+=support
        target[:,2,0]-=s*g*active[:,2]*5.77
        target[:,2,2]+=g*active[:,2]*(-39.14-target[:,2,2])
        target[:,3,0]+=s*g*active[:,3]*4.91
        target[:,3,2]+=g*active[:,3]*(-35.-target[:,3,2])
        target[:,4,0]+=s*g*active[:,4]*2
        target[:,4,2]-=g*active[:,4]*5
    return root


def mixed_edges(evs, sign):
    """White 3 <-> black 4 across an isolated 1-2-4 chord.
    Moving deeper on white is safe only with an open side facing 2.
    Evaluate once on the complete hand timeline, before partitioning.
    """
    by_start={}
    by_end={}
    for n in evs:
        by_start.setdefault(round(n['a'],6),[]).append(n)
        by_end.setdefault(round(n['release'],6),[]).append(n)
    for chord in by_start.values():
        if len(chord)!=3:continue
        a,b,c=sorted(chord,key=lambda n:n['f'])
        if [a['f'],b['f'],c['f']]!=[1,2,4]:continue
        if any(e.get('rolled') or e.get('glide') or e['release']-e['a']<.42
               or abs(e['release']-c['release'])>1e-6 for e in chord):continue
        if [bool(KEYS[n['p']-21]['b']) for n in (a,b,c)]!=[False,True,True]:continue
        # Only apply the measured offsets to grips of the tested width.
        widths=[(b['p']-a['p'])*sign,(c['p']-b['p'])*sign]
        if widths!=[5,3]:continue
        for edge,bucket in [(c['a'],by_end),(c['release'],by_start)]:
            group=bucket.get(round(edge,6),())
            if len(group)!=1:continue
            n=group[0]
            if n['f']!=3 or n['p']!=c['p']-sign or n.get('glide') or n.get('rolled'):continue
            if n['release']-n['a']<.30 or KEYS[n['p']-sign-21]['b']:continue
            if KEYS[n['p']-21]['b']:continue
            if any(e is not n and e not in chord and e['a']<edge+.18 and e['release']>edge-.235 for e in evs):continue
            yield edge


def mixed_turn(wp,root,target,active,s,notes,t):
    # Offsets fitted to the rig and validated against key surfaces.
    g=np.zeros(len(t))
    for edge in {u for n in notes for u in n.get('mixEdges',())}:
        if edge<t[0]-.18 or edge>t[-1]+.235:continue
        g=np.maximum(g,smooth((t-edge+.235)/.15)*smooth((edge+.18-t)/.13))
    if not g.any():return root
    wp[:,0]+=s*g*7.313
    wp[:,2]+=g*24.
    target[:,2,0]-=s*g*active[:,2]*4.183
    target[:,2,2]-=g*active[:,2]*25.
    target[:,3,0]+=s*g*active[:,3]*2.
    target[:,3,2]+=g*active[:,3]*4.
    return axisrot(np.eye(3)[1],-s*g*.05587)@root

def return_samples(contacts,times,extra):
    """Resolve the bottom of the key-return curve at repeated chord notes.
    Key height uses max(previous press, next press). The join occurs where
    the two smoothstep inputs are equal. A uniform frame grid misses it.
    """
    out=set()
    for evs in contacts.values():
        starts={}
        last={}
        for n in evs:
            starts.setdefault(n['a'],[]).append(n)
        for n in evs:
            prev=last.get(n['p'])
            last[n['p']]=n
            if not prev or n.get('glide') or prev.get('glide') or n['f']!=prev['f']:continue
            if abs(prev['b']-n['a'])>1e-6 or min(n['b']-n['a'],prev['b']-prev['a'])<.25:continue
            if max(len(starts[n['a']]),len(starts[prev['a']]))<2:continue
            up=min(.05,.35*(prev['b']-prev['a']))
            down=n['lead']
            edge=n['a']
            out.add(edge-up*down/(up+down))
            out.update(edge-i*.01 for i in range(1,5))
        for pair in starts.values():
            if len(pair)!=2 or any(n.get('glide') or KEYS[n['p']-21]['b'] for n in pair):continue
            if abs(pair[0]['p']-pair[1]['p'])!=7 or {n['f'] for n in pair}!={1,5}:continue
            for n in pair:
                if n['b']-n['a']>=.30:
                    out.update(n['b']-i*.01 for i in range(1,5))
    base=np.union1d(times,np.round(extra,6))
    for t in sorted(out):
        i=np.searchsorted(base,t)
        if 0<i<len(base) and min(base[i]-t,t-base[i-1])>.0015:yield t


def single_turns(evs,sign):
    """3 on white followed by 4 on the neighbouring raised key.
    Avoid applying the free-hand trajectory to occupied chord transitions.
    """
    for a,b in zip(evs,evs[1:]):
        if (a['f']!=3 or b['f']!=4 or b['p']-a['p']!=sign or
            abs(a['b']-b['a'])>1e-6 or not KEYS[b['p']-21]['b'] or
            any(n.get('glide') or n.get('rolled') or n['b']-n['a']<.30 for n in (a,b))):continue
        if not 21<=a['p']-sign<=108 or KEYS[a['p']-sign-21]['b']:continue
        edge=b['a']
        if any(e is not a and e is not b and e['a']<edge+.17 and e['b']>edge-.20 for e in evs):continue
        b['singleTurn']=True
        yield edge


def separate_depths(wp,root,target,active,s,notes,t):
    # Keep 3 near the front edge and lead 4 towards the back of the black
    # key. Calibrated for a free semitone transition, not a chord.
    g=np.zeros(len(t))
    for n in notes:
        if not n.get('singleTurn') or n['a']<t[0]-.17 or n['a']>t[-1]+.2:continue
        dt=t-n['a']
        g=np.maximum(g,smooth((dt+.20)/.13)*smooth((.17-dt)/.11))
    if not g.any():return root
    wp+=g[:,None]*[s*13.97,-1.67,9.37]
    target[:,2,0]-=s*g*active[:,2]*3.75
    target[:,2,2]+=g*active[:,2]*np.minimum(19.,np.maximum(0.,-target[:,2,2]-19.))
    target[:,3,0]+=s*g*active[:,3]*2.65
    target[:,3,2]-=g*active[:,3]*9.47
    return axisrot(np.eye(3)[1],s*g*.21)@root@axisrot(np.eye(3)[2],s*g*.16)

def inside(q,root,base,active,lo,hi,forward,s,compact):
    """Keep unloaded inner tips between neighbours in the hand's own plane."""
    from rig import tr
    for f in (2,3):
        g=compact*(1-active[:,f])**2*active[:,f-1]*active[:,f+1]
        if not g.any():continue
        _,seg,_=forward(q)
        tips=rotate(tr(root)[:,None],base)+seg.sum(2)
        goal=(tips[:,f-1,0]+tips[:,f+1,0])*.5
        origin=rotate(tr(root),base[:,f])[:,0]
        reach=np.hypot(seg[:,f,:,0].sum(1),seg[:,f,:,2].sum(1))
        angle=np.arcsin(np.clip(s*(goal-origin)/np.maximum(reach,1.),-1,1))
        q[:,f,3]+=g*(np.clip(angle,lo[f,3],hi[f,3])-q[:,f,3])
