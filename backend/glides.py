"""Explicit piano glissandi. Source endpoints stay in the engraved score."""
from dataclasses import replace
from collections import defaultdict
from planner import KEYS, Note, is_black_key
import glissando
import numpy as np


def expand(nodes, notes, meta, seconds, bars, warnings, limit):
    marks = {i:n.findall('notations/glissando') for i,n in enumerate(nodes)
             if n.find('notations/glissando') is not None}
    marked = set()
    pending = {}
    pairs = []
    for i,(n,m) in enumerate(zip(notes,meta)):
        sid = m['id']
        if sid is None:
            continue
        if nodes[sid].find('notations/slide') is not None:
            warnings.append([n.start,'暂不支持连续滑音 slide，按原谱音符播放'])
        for tag in marks.get(sid,[]):
            marked.add(sid)
            key = (n.hand,m['voice'],tag.get('number','1'))
            kind = tag.get('type')
            if kind == 'start' and key not in pending:
                pending[key] = i
            elif kind == 'stop' and key in pending:
                pairs.append((pending.pop(key),i))
            else:
                raise ValueError(f"{n.start:.3f}s 滑奏标记未配对或跨声部，请检查选段边界")
    if pending or set(marks)!=marked:
        raise ValueError("滑奏起止标记不完整，请包含两个端点并检查连音线")
    if not pairs:return notes,meta
    extra=[]
    occupied=set()
    for run,(i,j) in enumerate(pairs,1):
        a,b=notes[i],notes[j]
        head,tail=meta[i],meta[j]
        def reject(msg):
            raise ValueError(f"第 {head['bar']+1} 小节 · {a.start:.3f}s 滑奏未支持 · {msg}")
        if i in occupied or j in occupied or b.start<=a.start:reject("连续折返或重叠端点")
        occupied.update((i,j))
        if a.is_black!=b.is_black:reject("黑白键混合路线")
        if head['rolled'] or tail['rolled'] or head['graceAttack'] or tail['graceAttack']:
            reject("端点含琶音或装饰音")
        if abs(a.end-b.start)>.001:reject("端点之间有休止、重叠或断奏")
        step=1 if b.pitch>a.pitch else -1
        pitches=[k for k in range(a.pitch,b.pitch+step,step) if is_black_key(k)==a.is_black]
        if len(pitches)<3:reject("同色键不足三个")
        outward=(step>0)==(a.hand=='R')
        finger=1
        if outward:
            finger=2 if a.is_black or a.finger==2 or (not a.finger and b.finger==2) else 3
        # A notated thumb-to-index finish is a separate normal attack.
        # Allow time to unwind without stealing any of the ending note.
        handoff=not outward and not a.is_black and b.finger==2
        if a.finger and a.finger!=finger or (b.finger and b.finger!=finger and not handoff):
            reject(f"该方向仅支持 {finger} 指，保留原谱指号")
        ticks=[head['tick']+(tail['tick']-head['tick'])*k/(len(pitches)-1)
               for k in range(len(pitches))]
        ts=list(map(seconds,ticks))
        if handoff and (len(ts)<4 or ts[-1]-ts[-2]<.30-1e-8):
            reject("拇指转食指需至少三个滑过音且末两音间隔至少 0.30 秒")
        if min(np.diff(ts)) < (.050 if a.is_black else .035)-1e-8 or max(np.diff(ts))>.4:
            reject("每键间隔超出当前动作范围")
        if len(notes)+len(extra)+len(pitches)-2>limit:reject("展开后超出演奏事件上限")
        for k,n in enumerate(notes):
            if k in (i,j):continue
            if n.hand==a.hand and n.start<b.end-1e-6 and n.end>a.start+1e-6:
                reject("同手还有持音、和弦或中间音符")
            if n.hand!=a.hand and n.pitch in pitches:
                u=pitches.index(n.pitch)
                if n.start<(ts[u+1] if u+1<len(ts) else b.end) and n.end>ts[u]:
                    reject("另一手占用滑奏琴键")
        chain=[]
        for u,(pitch,tick,t) in enumerate(zip(pitches,ticks,ts)):
            last = u==len(ts)-1
            if last and handoff:
                meta[j]=dict(tail,afterGlide=run)
                continue
            n = replace(b if last else a,pitch=pitch,start=t,
                        end=b.end if last else ts[u+1],gliss=True,glide_id=run)
            m = dict(tail if last else head,glide=run,slideFinger=finger,
                     travelMM=5.6 if not a.is_black and finger in (1,3) else 10.,
                     slideLead=.30*(t-ts[u-1]) if u else .042,
                     slideEnd=b.end if last else t+(.49 if handoff and u==len(ts)-2 else .70)*(ts[u+1]-t),
                     tick=tick,bar=int(np.searchsorted([x[1] for x in bars],tick,'right')-1))
            if u and not last:
                m.update(id=None,given=None)
                extra.append((n,m))
            else:
                ix=j if last else i
                notes[ix],meta[ix]=n,m
            chain.append(n)
        if not glissando.is_string(chain):reject("无法构成连续同色键")
    rows=sorted(list(zip(notes,meta))+extra,key=lambda r:(r[0].start,r[0].pitch))
    return [n for n,m in rows],[m for n,m in rows]


def slide_frame(rig, finger, black=False):
    """Construct a support pose in wrist space, then find actual skin support."""
    from rig import align,axisrot,unit,tr
    s=rig.sign
    I=np.eye(3)
    # White-key study. 3 = supinated, trailing middle nail; 1 =
    # radial tilt with the four long fingers carried above the thumb.
    # The angle values are model fits, not measurements of a pianist.
    if finger==3:
        angles=[[22,21,17,-34,33],[1,8,4,-6,0],[0,5,3,0,0],
                [10,14,7,6,0],[17,19,10,13,0]]
        yaw,roll,tilt=38,-142,-32
    elif finger==2:
        angles=[[30,21,19,-16,46],[2,12,6,-4,0],[5,21,14,1,0],
                [7,24,19,6,0],[8,28,16,12,0]]
        yaw,roll,tilt=20,120,-28
    else:
        angles=[[14,9,6,-47,30],[4,15,9,-4,0],[5,16,10,0,0],
                [6,17,12,5,0],[8,21,14,11,0]]
        yaw,roll,tilt=-33,58,-6
        if black:
            angles=[[10,7,8,-54,27],[3,54,35,-8,0],[6,56,32,-2,0],
                    [8,55,32,7,0],[7,53,36,15,0]]
            yaw,roll,tilt=-10,42,-7
    root=axisrot(I[1],np.radians(yaw*s))@axisrot(I[0],np.radians(tilt))@axisrot(I[2],np.radians(roll*s))
    q=np.radians(angles)
    flex=q[:,:3].cumsum(1)
    turn=s*(q[:,3:]@np.array([[1,1,1],[0,1,1]]))
    d=np.stack((np.cos(flex)*np.sin(turn),-np.sin(flex),-np.cos(flex)*np.cos(turn)),-1)
    mats=align(unit(rig.rel),d)
    local=tr(np.concatenate((np.tile(I,(5,1,1,1)),mats[:,:2]),axis=1))@mats
    r=np.concatenate((root[None],local.reshape(-1,3,3),I[None],I[None]))
    v,j=rig.skin(np.zeros((1,3)),r[None])
    pad=v[0,rig.ids==3+4*(finger-1)]
    return r,pad


def white_sweep(rig,f,pose,pad,u,start,stop,centers,x,y,target):
    """One travelling wrist per sweep. Contact deflection is solved in
    the leading digit while the other digits share the slow arm frame."""
    from rig import axisrot,smooth,tr
    I=np.eye(3)
    n=len(u)
    phase=smooth((u-start)/(stop-start))
    arc=4*phase*(1-phase)
    s=rig.sign
    # Progress is in score time. Separate, mirrored approaches and
    # exits. Positive/negative yaw keeps the contact behind the wrist.
    yaw0,yaw1,roll0,roll1={
        ('R',3):(-4,4,4,-5), ('L',3):(-4,5,3,-5),
        ('R',1):(-3,5,-4,3), ('L',1):(-4,4,-4,4)
    }[rig.h,f]
    yaw=np.radians(s*(yaw0+(yaw1-yaw0)*phase))
    roll=np.radians(s*(roll0+(roll1-roll0)*phase))
    bank=axisrot(I[1],yaw)@axisrot(I[2],roll)
    root=bank@pose[0]
    # Track the same material patch laterally even when two neighbouring
    # vertices trade vertical support. No per-key wrist stop or teleport.
    support=pad[pad[:,1].argmin()]
    nominal=bank@support
    line=np.interp(u,centers,x)
    z=-24-4*arc
    goal=np.stack((line-nominal[:,0]-(1.25*s if f==3 else 0),-5.6-(bank[:,1]@pad.T).min(1)+2*arc,
                   z-nominal[:,2]),axis=1)
    # Rotation about the supporting CMC or MCP. The skin under the distal
    # segment follows rigidly. Only the support height is time discrete.
    joint=pose[0]@rig.b[f-1,0]
    base=bank@joint
    delta=pad-joint
    angle=np.zeros(n)
    for _ in range(5):
        turn=axisrot(I[0],angle)@bank
        proj=turn[:,1]@delta.T
        lowest=proj.argmin(1)
        err=y-goal[:,1]-base[:,1]-proj[np.arange(n),lowest]
        slope=-np.einsum('ni,ni->n',turn[:,2],delta[lowest])
        angle=np.clip(angle+err/np.maximum(30,slope),-.32,.32)
    poses=np.broadcast_to(pose,(n,18,3,3)).copy()
    poses[:,0]=root
    k=1+3*(f-1)
    # Yield laterally at the leading joint as the nail clears the lip.
    # The wrist continues travelling while the contact trails behind.
    tilt=axisrot(I[0],angle)
    ray=(tilt@bank)@(support-joint)
    # Slow glides keep the key down longer before the fixed release ramp.
    dwell=np.clip((np.interp(u,centers[:-1],np.diff(centers))-.18)/.12,0,1)
    trail=np.clip((.77+.30*dwell)*(target-line),-4.8-3.2*dwell,4.8+3.2*dwell)
    lateral=np.clip(trail/np.minimum(-30,ray[:,2]),-.075-.045*dwell,.075+.045*dwell)
    poses[:,k]=tr(root)@axisrot(I[1],lateral)@tilt@root@pose[k]
    for other in range(5):
        if other==f-1:continue
        # Only once per sweep, not once per note.
        bend=np.radians((1+other*.45)*(arc-.35))
        idx=1+other*3
        poses[:,idx]=axisrot(I[0],-bend)@pose[idx]
    return poses,goal


def transitions(events):
    """Budget entry/exit together, before a streamed import can start."""
    for h in ('L','R'):
        hand=[e for e in events if e['h']==h]
        groups=defaultdict(list)
        for e in hand:
            if e.get('glide'):groups[e['glide']].append(e)
        for number,run in groups.items():
            head,tail=run[0],run[-1]
            a,b=head['a'],tail['release']
            pre=post=.24
            for e in hand:
                if e.get('glide')==number:continue
                if e['release']<=a+1e-7:
                    gap=a-e['release']
                    pre=min(pre,gap*.5 if e.get('glide') else gap)
                if e['a']>=b-1e-7:
                    gap=e['a']-b
                    post=min(post,gap*.5 if e.get('glide') else gap-.042)
            if pre<.065 or post<.045:
                raise ValueError(f"第 {head['bar']+1} 小节 · {a:.3f}s 滑奏前后同手换位时间不足，请检查连奏和持音")
            head['turnIn']=pre
            tail['turnOut']=post


def animate(rig,w,r,p,events,t):
    from rig import smooth,unit
    from motion import quaternion
    groups=defaultdict(list)
    for e in events:
        if e.get('glide'):groups[e['glide']].append(e)
    for run in groups.values():
        first,last=run[0],run[-1]
        a,b=first['a'],last['b']
        other=[e for e in events if e.get('glide')!=first['glide']]
        # After the last slide there may be no ordinary note to guide the
        # idle hand. Relax at the exit key instead of travelling to C4.
        if not any(e['a']>=b-1e-7 for e in other):
            tail=t>=b
            w[tail,0]=KEYS[last['p']-21]['x']+rig.sign*30
            w[tail,1]=np.maximum(w[tail,1],53)
        if a>t[-1]+.25 or b<t[0]-.25:continue
        pre,post=first['turnIn'],last['turnOut']
        ix=np.where((t>=a-pre)&(t<=b+post))[0]
        if not len(ix):continue
        u=t[ix]
        key=KEYS[first['p']-21]
        f=first['f']
        pose,pad=slide_frame(rig,f,key["b"])
        travel=np.array([e['a'] for e in run])
        x=np.array([KEYS[e['p']-21]['x'] for e in run])
        # Two opposed ramps per boundary. Use the actual spacing between
        # black caps. At maximum depth the support is on the key centre.
        dx=np.diff(travel)
        centers=travel.copy()
        centers[:-1]+=.20*dx
        centers[-1]+=.20*min(dx[-1],last['b']-last['a'])
        line=np.interp(u,centers,x)
        target=line.copy()
        for k,dt in enumerate(dx):
            mid=travel[k]+.70*dt
            if not key["b"] and f in (1,3):mid+=.13*dt*min(1,max(0,(dt-.18)/.12))
            mask=(u>=centers[k])&(u<=centers[k+1])
            target[mask]=x[k]+(x[k+1]-x[k])*smooth((u[mask]-mid)/(.50*dt)+.5)
        load=np.zeros(len(u))
        for e in run:
            on,off=e['a'],e['b']
            hold=(u>=on-1e-7)&(u<off-1e-7)
            p[ix[hold],f-1]=e['p']
            load=np.maximum(load,smooth((u-on+e['lead'])/e['lead'])*smooth((off-u)/min(.05,.35*(off-on))))
        blend=smooth((u-a+pre)/(pre-.042))*smooth((b+post-u)/post)
        y=(12 if key['b'] else 0)-np.maximum(0,(first['travelMM']+6)*load-6)
        y+=6*np.maximum(smooth((a-u)/.042),smooth((u-b)/.045))
        # Roll over the keyboard at an almost constant wrist height. Tilt
        # the chain about the wrist until the skinned pad reaches the key.
        from rig import axisrot
        if not key['b'] and f in (1,3):
            poses,goal=white_sweep(rig,f,pose,pad,u,a,last['a'],centers,x,y,target)
        else:
            # Pronation follows the sweep, independent of the discrete key
            # depressions. Use a smooth, signed arc, mirrored about the thumb.
            phase=smooth((u-a)/(last['a']-a))
            arc=4*phase*(1-phase)
            roll=rig.sign*np.radians((phase-.5)*(7 if f==2 else -5))
            bank=axisrot(np.eye(3)[2],roll)
            angle=np.zeros(len(ix))
            low=pad[:,1].min()
            rise=y-(12 if key['b'] else 0)+10
            for _ in range(4):
                turn=axisrot(np.eye(3)[0],angle)@bank
                contact=turn[:,1]@pad.T
                tip=pad[contact.argmin(1)]
                angle+=(low+rise-contact.min(1))/np.maximum(20,-(turn[:,2]*tip).sum(1))
            # The wrist continues moving between attacks. A small yaw allows
            # the pad to dwell near the centre of each descending key.
            # Use the envelope only in Y. A support vertex can switch across
            # the nail; do not teleport the wrist sideways to chase that switch.
            support=pad[pad[:,1].argmin()]
            point=turn@support
            point[:,1]=contact.min(1)
            yaw=np.clip((target-line)/np.minimum(-40,point[:,2]),-.115,.115)
            for _ in range(2):
                actual=point[:,0]*np.cos(yaw)+point[:,2]*np.sin(yaw)
                yaw=np.clip(yaw+(target-line+point[:,0]-actual)/np.minimum(-40,point[:,2]),-.115,.115)
            turn=axisrot(np.eye(3)[1],yaw)@turn
            # Use the envelope only in Y. A support vertex can switch across
            # the nail; do not teleport the wrist sideways to chase that switch.
            support=pad[pad[:,1].argmin()]
            point=turn@support
            point[:,1]=contact.min(1)
            poses=np.broadcast_to(pose,(len(ix),18,3,3)).copy()
            poses[:,0]=turn@pose[0]
            for digit in range(1,5):
                if digit==f-1:continue
                bend=np.radians((2+digit)*(arc-.35)*(1 if f==2 else -1))
                k=1+digit*3
                poses[:,k]=axisrot(np.eye(3)[0],-bend)@pose[k]
                poses[:,k+1]=axisrot(np.eye(3)[0],-.55*bend)@pose[k+1]
            depth=(-69.-2*arc if key['b'] else -24.-5*arc)
            goal=np.column_stack((target,y,depth))-point
        # Interpolate rotation in SO(3), preserving link lengths.
        q=quaternion(r[ix]).reshape(len(ix),18,4)
        to=quaternion(poses).reshape(len(ix),18,4)
        to=np.where((q*to).sum(2,keepdims=True)<0,-to,to)
        q=unit(q+(to-q)*blend[:,None,None])
        from rig import skew
        k=skew(q[:,:,:3])
        r[ix]=np.eye(3)+2*(q[:,:,3:,None]*k+k@k)
        w[ix]+=(goal-w[ix])*blend[:,None]
        w[ix,1]+=4*blend*(1-blend)*36
    # During a short rest between two sweeps, carry the hand directly
    # between supports. The unloaded hand only rises once. Source notes,
    # including the final release tail, remain unchanged.
    runs=list(groups.values())
    for prev,nxt in zip(runs,runs[1:]):
        out=prev[-1]['b']
        start=nxt[0]['a']-.042
        if not .085<=start-out<=.63:continue
        if any(not e.get('glide') and e['a']-.042<start and e['b']>out for e in events):continue
        i,j=np.searchsorted(t,[out-1e-8,start-1e-8])
        if i==0 or j>=len(t) or t[i]>out+1e-6 or t[j]>start+1e-6:continue
        mix=smooth((t[i:j]-out)/(start-out))
        q,z=quaternion(r[[i,j]]).reshape(2,18,4)
        z=np.where((q*z).sum(1,keepdims=True)<0,-z,z)
        qu=unit(q+(z-q)*mix[:,None,None])
        # A thumb-to-middle change must unwind through neutral rather
        # than taking the mathematically shorter path behind the wrist.
        if 3 in (prev[-1]['f'],nxt[0]['f']):
            from rig import axisrot
            mid=axisrot(np.eye(3)[0],np.array(.045))
            q0=quaternion(mid[None,None]).reshape(4)
            for mask,src,dst,amount in ((mix<=.5,q[0],q0,2*mix),
                                       (mix>.5,q0,z[0],2*mix-1)):
                if src@dst<0:dst=-dst
                qu[mask,0]=unit(src+(dst-src)*amount[mask,None])
        from rig import skew
        k=skew(qu[:,:,:3])
        r[i:j]=np.eye(3)+2*(qu[:,:,3:,None]*k+k@k)
        w[i:j]=w[i]+(w[j]-w[i])*mix[:,None]
        w[i:j,1]+=4*mix*(1-mix)*(64 if 3 in (prev[-1]["f"],nxt[0]["f"]) else 44)
