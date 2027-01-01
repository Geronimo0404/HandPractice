"""Local posture constraints, millimetres, radians."""
import numpy as np


def arch(rig,q,w,root,base,active,spread,lo,hi,forward):
    """Let unloaded fingers share flexion without inheriting key separation."""
    from rig import rotate
    from synergy import MED
    if not spread.any():return
    # Same local resting arch as release_lanes. A neighbour can influence
    # the arch, but cannot pull a free finger out to a virtual key.
    neutral=np.radians([[-4,51,31,-3],[-4,53,32,0],[-3,51,30,2],[1,49,28,6]])
    desired=np.broadcast_to(neutral,(len(q),4,4)).copy()
    for j in range(3):
        for f,g in ((j,j+1),(j+1,j)):
            diff=q[:,g+1,:4]-neutral[g]
            desired[:,f]+=.5*active[:,g+1,None]*np.clip(diff,-MED[j],MED[j])
    # Distribute clearance across the chain. A tilted palm can put
    # the outer knuckles close to the key bed. Avoid spending the
    # whole height correction on backward MCP rotation.
    gain=spread[:,None,None]*(1-active[:,1:,None])**2
    start=q[:,1:,:4].copy()
    q[:,1:,:4]+=gain*(desired-start)
    for _ in range(3):
        _,seg,_=forward(q)
        arm=rotate(root[:,None],seg[:,1:].sum(2))
        height=w[:,None,1]+base[:,1:,1]+arm[:,:,1]
        correction=np.minimum(0.,height-18)/np.maximum(35,abs(arm[:,:,2]))
        curl=q[:,1:,:3]
        curl+=correction[:,:,None]*[.65,.65,.39]
        np.clip(curl,lo[1:,:3],hi[1:,:3],out=curl)
    q[:,1:,:4]=start+gain*(q[:,1:,:4]-start)


def separate(rig,q,root,base,active,lo,hi,forward):
    """Project near distal pairs apart using unloaded MCP joints only."""
    from rig import rotate,tr
    s=rig.sign
    free=(1-active)**2
    a,b=np.triu_indices(5,1)
    original=q[:,:,[0,3]].copy()
    for _ in range(4):
        _,seg,_=forward(q)
        arms=seg.cumsum(2)[:,:,1:]
        tips=rotate(tr(root)[:,None],base)[:,:,None]+arms
        d=tips[:,b,:,None]-tips[:,a,None,:]
        ds=(d*d).sum(-1).reshape(len(q),10,4)
        i,k=np.where(ds.min(2)<15**2)
        if not len(i):break
        j=ds[i,k].argmin(1)
        u,v=b[k],a[k]
        delta=d[i,k,j//2,j%2]
        length=np.sqrt(ds[i,k,j])
        unit=delta/np.maximum(length[:,None],1e-5)
        # A 15 mm soft envelope leaves margin over the 11 mm audit.
        dq=np.zeros_like(original)
        for f,tip,sign in ((u,j//2,1),(v,j%2,-1)):
            yaw=s*q[i,f,3]
            axis=np.stack([-np.cos(yaw),yaw*0,-np.sin(yaw)],1)
            jac=np.stack([np.cross(axis,arms[i,f,tip]),np.cross([0,-s,0],arms[i,f,tip])],1)
            g=(jac*unit[:,None]).sum(2)
            # Prefer lateral clearance. Never force an idle digit down.
            g[:,0]=np.where(sign*g[:,0]<0,.55*g[:,0],0.)
            strength=sign*free[i,f]*(15-length)/((g*g).sum(1)+440.)
            np.add.at(dq,(i,f),strength[:,None]*g)
        q[:,:,[0,3]]=np.clip(np.clip(q[:,:,[0,3]]+.72*dq,original-.155,original+.155),
                              lo[:,[0,3]],hi[:,[0,3]])


    # A thumb sitting directly below the index can clip its proximal link
    # while the distal tips clear. Release the CMC laterally during rest.
    # Attacks, holds and their preparation retain the IK solution.
    idle=(1-active[:,0])**2
    open_cmc=idle*np.clip(q[:,0,3]+np.radians(43),0,.27)
    q[:,0,3]-=open_cmc
    q[:,0,0]=np.maximum(lo[0,0],q[:,0,0]-.53*open_cmc)
    q[:,0,4]=np.minimum(hi[0,4],q[:,0,4]+.26*open_cmc)
    lanes(rig,q,root,base,active,lo,hi,forward)

def apron(rig,q,root,base,w,pitches,spread,lo,hi,forward):
    """Retract the pad on front white keys if it would brush a black key."""
    from rig import rotate,tr,KEYS
    rows=np.where(spread>.05)[0]
    if not len(rows):return
    _,seg,R=forward(q)
    black=np.array([k['b'] for k in KEYS])
    for f in (1,2,3):
        pitch=pitches[rows,f]
        ix=rows[(pitch!=0)&~black[np.maximum(pitch-21,0)]]
        if not len(ix):continue
        tip=w[ix]+base[ix,f]+rotate(root[ix],seg[ix,f].sum(1))
        pts=rig.v[rig.ids==3+4*f]-rig.b[f,3]
        pad=tip[:,None]+pts@tr(R[ix,f,2])
        z=pad[np.arange(len(ix)),pad[:,:,1].argmin(1),2]
        rear=np.where(pad[:,:,1]<11,pad[:,:,2],0).min(1)
        move=np.clip(-52-rear,0,8)*spread[ix]*(z>-51)
        if not move.any():continue
        # Damped position refinement. Keep the fingertip height and X,
        # then let the regular loaded-finger pass refit the actual low point.
        yaw=rig.sign*q[ix,f,3]
        axis=np.stack([-np.cos(yaw),yaw*0,-np.sin(yaw)],1)
        dp=np.cross(axis[:,None],seg[ix,f])
        dp=dp[:,::-1].cumsum(1)[:,::-1]
        dy=np.cross([0,-rig.sign,0],seg[ix,f]).sum(1)
        J=root[ix]@tr(np.concatenate((dp,dy[:,None]),axis=1))
        J[:,:,2]*=.5
        dq=rotate(tr(J),np.linalg.inv(J@tr(J)+np.eye(3)*16)[:,:,2]*move[:,None])
        dq[:,2]*=.5
        q[ix,f,:4]=np.clip(q[ix,f,:4]+np.clip(dq,-.105,.105),lo[f,:4],hi[f,:4])


def clearance_weight(raw):
    from rig import smooth
    if len(raw)<2:return np.ones(len(next(iter(raw.values()))))
    dx=(raw["R"][:,24:26,0]-raw["L"][:,24:26,0]).mean(1)
    # In close holds, let the inter-hand clearance pass choose the lanes.
    return smooth((np.abs(dx)-115)/42)

def support_thumb(rig,wp,target,active,space):
    from rig import smooth,blur,P
    s=rig.sign
    available=active[:,0]*(1.-active[:,1:].max(1))**2*space
    if not available.any():return
    # FK of the relaxed arch used below. Only penalise outward travel
    # beyond this neutral reach, never an inward thumb-under gesture.
    rest=relaxed_arc(rig)[0]+rig.b[0,0]
    # Use a neutral lateral distance even when the forearm starts
    # rotating toward a leap. Use the key surface, not the leading edge,
    # to locate the wrist in depth. Allow some variation within one key.
    excess=s*(wp[:,0]-target[:,0,0])-abs(rest[0])
    load=available*smooth(excess/P)
    if not load.any():return
    depth=-rest[2]-54.05/2
    move=np.zeros_like(wp)
    move[:,0]=-s*excess
    move[:,2]=(depth-wp[:,2])*smooth((target[:,0,2]+54.)/12.)
    # Taper the translation into the adjacent free movement. A loaded
    # neighbour always takes precedence over this posture preference.
    delta=blur(blur(blur(load[:,None]*move)))*(1-active[:,1:].max(1))[:,None]
    wp+=delta
    target[:,1:]+=delta[:,None]*(1-active[:,1:,None])


def relaxed_arc(rig):
    s=rig.sign
    flex=np.radians([[12,9,10],[-4,51,31],[-4,53,32],[-3,51,30],[1,49,28]]).cumsum(1)
    yaw=s*np.radians([[-40,-10,-10],[-3]*3,[0]*3,[2]*3,[6]*3])
    dirs=np.stack((np.cos(flex)*np.sin(yaw),-np.sin(flex),-np.cos(flex)*np.cos(yaw)),axis=-1)
    return (dirs*rig.length).sum(1)


def release_lanes(rig,notes,t,active,wp,root,base,target,steer,space,released):
    """Idle digits live in a palm-relative arc. A released finger keeps
    some momentum and a preparing one gradually takes its own target."""
    from rig import rotate,smooth
    load=np.zeros_like(active)
    for e in notes:
        if e.get('glide') or e['b']<t[0]-.21 or e['a']>t[-1]+.26:continue
        j=e['f']-1
        pre=smooth((t-e['a']+.24)/.20)
        post=smooth((e['b']+.115-t)/.14)
        load[:,j]=np.maximum(load[:,j],pre*post)
    free=(1-active)**2*(1-.70*load)*space[:,None]
    free=np.maximum(free,(1-active)*released*space[:,None])
    if steer is not None:
        free*=1-smooth(np.linalg.norm(steer,axis=2)/7)
    # A relaxed arch measured from each digit's MCP, including cup.
    s=rig.sign
    rest=relaxed_arc(rig)
    near=wp[:,None]+base+rotate(root[:,None],rest)
    near[:,:,1]=np.clip(near[:,:,1]-5,14,24)
    near[:,:,1]+=np.maximum(0,19-near[:,:,1])*smooth((-near[:,:,2]-32)/16)
    # Keep unused digits on the correct side of loaded neighbours.
    xx=s*near[:,:,0]
    for j in range(1,5):
        for k in range(1,5):
            if k==j:continue
            step=(j-k)*18.
            d=s*target[:,k,0]+step-xx[:,j]
            xx[:,j]+=np.where(d*step>0,d,0)*active[:,k]
    near[:,:,0]=s*xx
    target+=free[:,:,None]*(near-target)*.78
    return free

def lanes(rig,q,root,base,active,lo,hi,forward):
    """Keep adjacent long fingers ordered along the knuckle row.
    Measure along the proximal links as well as the distal joints.
    Only free joints can yield. Lift from the MCP if a lateral correction
    would run into the neighbouring shaft.
    """
    from rig import rotate,tr
    s=rig.sign
    origin=s*rotate(tr(root)[:,None],base)[:,1:,0]
    free=(1-active[:,1:])**2
    old=q[:,1:,3].copy()
    yaw=old.copy()
    # Gently collect splayed idle digits in the palm frame.
    rest=np.deg2rad([-6,0,4,10])
    yaw+=.24*free*(rest-yaw)
    _,seg,_=forward(q)
    reach=np.hypot(seg[:,1:,:,0],seg[:,1:,:,2])
    reach=np.copysign(reach,-seg[:,1:,:,2]).cumsum(2)
    reach=np.concatenate((reach[:,:,:1]*.60,reach),axis=2)
    gap=np.array([[18.7,19.3,18.,16.],[18.,18.5,17.,15.],[16.,16.8,16.,14.]])
    # Deduct the separation already supplied by flexion. A straight
    # projection onto X alone splays idle fingers across wide chords.
    palm_y=rotate(tr(root)[:,None],base)[:,1:,1,None]
    y=seg[:,1:,:,1].cumsum(2)
    y=palm_y+np.concatenate((y[:,:,:1]*.60,y),2)
    gap=np.sqrt(np.maximum((gap*.5)**2,gap**2-np.diff(y,axis=1)**2))
    for step in range(8):
        x=origin[:,:,None]+reach*np.sin(yaw[:,:,None])
        jac=reach*np.cos(yaw[:,:,None])
        deficiency=gap-np.diff(x,axis=1)
        left=jac[:,:-1];right=jac[:,1:]
        gain=deficiency/(left*left*free[:,:-1,None]+right*right*free[:,1:,None]+65.)
        k=gain.argmax(2)[:,:,None]
        strength=np.maximum(0,np.take_along_axis(gain,k,2)[:,:,0])
        move=np.zeros_like(yaw)
        move[:,:-1]-=np.take_along_axis(left,k,2)[:,:,0]*strength
        move[:,1:]+=np.take_along_axis(right,k,2)[:,:,0]*strength
        yaw=np.clip(yaw+.76*move*free,old-.44*free,old+.44*free)
    q[:,1:,3]=np.clip(yaw,lo[1:,3],hi[1:,3])
    # Closest samples along the bone shafts. At the MCP yaw limit,
    # raise the free neighbour instead of dragging the held pad.
    p0=q[:,1:,0].copy()
    palm=rotate(tr(root)[:,None],base)[:,1:]
    samples=np.array([[.48,0,0],[.72,0,0],[1,0,0],[1,.4,0],[1,.8,0],[1,1,.45],[1,1,1]])
    radius=np.array([10,9.8,9.35,8.8,8.45,8.35,8.])
    for _ in range(7):
        _,seg,_=forward(q)
        arms=samples@seg[:,1:]
        points=palm[:,:,None]+arms
        vec=points[:,1:,None]-points[:,:-1,:,None]
        length=np.maximum(.001,np.linalg.norm(vec,axis=-1))
        miss=(radius[:,None]+radius[None,:]+np.array([3.,.65,.65])[:,None,None]-length).reshape(len(q),3,-1)
        rows,k=np.where((miss.max(2)>0)&((free[:,1:]+free[:,:-1])>.03))
        if not len(rows):break
        z=miss[rows,k].argmax(1)
        l,r=z//7,z%7
        normal=vec[rows,k,l,r]/length[rows,k,l,r,None]
        change=np.zeros((len(q),4,2))
        deriv=[]
        for f,idx,direction in [(k,l,-1),(k+1,r,1)]:
            y=s*q[rows,f+1,3]
            axis=np.stack([-np.cos(y),y*0,-np.sin(y)],1)
            u=arms[rows,f,idx]
            grad=direction*(np.stack([np.cross(axis,u),np.cross([0,-s,0],u)],1)*normal[:,None]).sum(2)
            grad[:,0]=np.minimum(0,grad[:,0])
            grad[:,1]=np.where(grad[:,1]*direction>0,grad[:,1],0)
            deriv.append(grad)
        denom=90+sum((g*g).sum(1)*free[rows,k+i] for i,g in enumerate(deriv))
        for i,g in enumerate(deriv):
            np.add.at(change,(rows,k+i),g*(free[rows,k+i]*miss[rows,k,z]/denom)[:,None])
        q[:,1:,0]=np.maximum(np.maximum(lo[1:,0],p0-.39*free),q[:,1:,0]+.84*change[:,:,0])
        q[:,1:,3]=np.clip(np.clip(q[:,1:,3]+.84*change[:,:,1],old-.55*free,old+.55*free),lo[1:,3],hi[1:,3])
    # Anticipate a constrained neighbour with free MCP rotation.
    from rig import blur
    for f in range(1,5):
        val=q[:,f,:][:,[0,3]]
        target=val
        for _ in range(6):target=blur(target)
        q[:,f,0]+=free[:,f-1]*np.minimum(0,target[:,0]-val[:,0])
        # Keep a computed separation if this neighbour is loaded.
        neighbour=active[:,f-1].copy() if f>1 else np.zeros(len(q))
        if f<4:neighbour=np.maximum(neighbour,active[:,f+1])
        q[:,f,3]+=free[:,f-1]*(1-.93*neighbour*np.clip((active.sum(1)-1.78)/.65,0,1))*(target[:,1]-val[:,1])

def reach_surface(rig,wp,root,target,active,regular):
    """A continuous support prior. Keyboard mm in the common LH/RH frame."""
    from rig import smooth,axisrot,P,KEYS
    s=rig.sign
    # Use measured reach and the distance to the key surface. A fingertip
    # directly underneath its knuckle cannot acquire further horizontal
    # reach by flexing past the joint limit.
    dist=s*(target[:,4,0]-target[:,0,0])
    reach=rig.length[[0,4],:,0].sum()
    g=smooth((dist-(reach-P))/P)*active[:,0]*active[:,4]*regular
    if not g.any():return root,g
    mid=(target[:,0,0]+target[:,4,0])*.5
    thumb=target[:,0,2];little=target[:,4,2]

    goal=np.stack((mid,dist*0+rig.length[0,0,0],dist*0+rig.b[4,0,2]*-.8),1)
    wp+=g[:,None]*(goal-wp)
    lean=np.arctan2(thumb-little,np.maximum(P,dist))
    yaw=np.arctan2(root[:,0,2],root[:,2,2])
    root=axisrot(np.eye(3)[1],g*(-yaw))@root
    root=axisrot(np.eye(3)[2],-s*g*lean)@root
    thumb+=g*np.maximum(0.,-P*.33-thumb)*smooth((thumb+54)/12)
    little+=g*np.maximum(0.,-54.05-P*.35-little)
    target[:,0,0]-=s*g*P*.21*smooth((thumb+54)/12)
    target[:,4,0]-=s*g*P*.12
    centres=np.array([k["x"] for k in KEYS])
    widths=np.array([k["w"] for k in KEYS])
    raised=np.array([k["b"] for k in KEYS])
    for f in range(1,4):
        z=target[:,f,2]
        z+=g*active[:,f]*np.minimum(0.,-.8*abs(rig.b[f,0,2])-z)
        # Use the middle of the effective white-key slot between black keys.
        x=target[:,f,0]
        ix=np.abs(x[:,None]-centres).argmin(1)
        a=np.maximum(ix-1,0); b=np.minimum(ix+1,len(KEYS)-1)
        left=np.where(raised[a],centres[a]+widths[a]/2,centres[ix]-P/2)
        right=np.where(raised[b],centres[b]-widths[b]/2,centres[ix]+P/2)
        x+=g*active[:,f]*(~raised[ix])*((left+right)*.5-x)
        # Free digits should follow the local knuckle arch.
        z+=g*(1-active[:,f])**2*np.maximum(0.,-rig.length[f,:,0].sum()*.7-z)
    return root,g


def thumb_flank(rig,w,q,root,base,pitches,ids,gain,lo,hi,forward):
    from rig import KEYS,rotate,tr,P
    ids=np.array([j for j in ids if not KEYS[pitches[j,0]-21]['b']],int)
    if not len(ids):return
    s=rig.sign
    centres=np.array([KEYS[k-21]['x'] for k in pitches[ids,0]])
    _,seg,R=forward(q)
    tip=rotate(root[ids],seg[ids,0].sum(1))
    pts=rig.v[rig.ids==3]-rig.b[0,-1]
    pad=(w[ids]+base[ids,0]+tip)[:,None]+pts@tr(R[ids,0,2])
    inner=np.max(np.where((pad[:,:,1]<0)&(pad[:,:,2]<=0),s*(pad[:,:,0]-centres[:,None]),0.),axis=1)
    low=pad[np.arange(len(ids)),pad[:,:,1].argmin(1)]
    margin=np.minimum(P/2+s*(low[:,0]-centres)-2.,-low[:,2]-2.)
    need=np.maximum(0.,np.minimum(inner-P/2+1.,margin))*gain[ids]
    # Jacobian for the CMC yaw about the local palm axis.
    tangent=rotate(root[ids],np.cross([0.,-s,0.],seg[ids,0].sum(1)))
    delta=need/np.maximum(abs(tangent[:,0]),abs(tangent[:,2])).clip(1.)
    q[ids,0,3]=np.clip(q[ids,0,3]-delta,lo[0,3],hi[0,3])

    # Redistribute downward pitch to the distal link instead of lowering
    # the entire metacarpal. Net vertical tip displacement is zero to
    # first order. The fitted pad is checked again by the contact pass.
    lever=np.maximum(1.,np.hypot(tip[:,0],tip[:,2]))
    bend=np.arctan2(np.maximum(need,np.maximum(0.,inner-P/2)*gain[ids]),rig.length[0,-1,0])
    bend=np.minimum(bend,hi[0,2]-q[ids,0,2])
    q[ids,0,2]+=bend
    q[ids,0,0]=np.maximum(lo[0,0],q[ids,0,0]-bend*rig.length[0,-1,0]/lever)

def key_load(p,notes,times):
    """Travel of each occupied key in mm, including overlapping attacks.

    A repeated key can be going DOWN again while the outgoing note's own
    envelope is already zero. Use the same pitch/finger maximum as the
    mesh audit. Keep unoccupied preparation targets free.
    """
    from rig import smooth
    down=np.zeros_like(p,float)
    for e in notes:
        lead=e.get('lead',.042)
        if e['b']<=times[0] or e['a']-lead>times[-1]:continue
        i,j=times.searchsorted([e['a']-lead,e['b']])
        f=e['f']-1
        u=times[i:j]
        env=smooth((u-e['a']+lead)/lead)*smooth(
            (e['b']-u)/min(.05,(e['b']-e['a'])*.35))
        travel=(6+e.get('travelMM',10))*env-6
        keys=down[i:j,f]
        np.maximum(keys,travel,out=keys,where=p[i:j,f]==e['p'])
    return down


def load_errors(rig,pose,rows,notes,times):
    """Match the audit's real support point and key travel in mm."""
    from rig import KEYS
    from pivot import WRIST_MIN,WRIST_MAX
    w,r,_,p=pose
    error=np.zeros(p.shape,bool)
    down=key_load(p,notes,times)
    # Count a miss for the IK retry only if the downstream wrist
    # projection cannot seat all active pads together. Do not treat a tiny
    # overhang at a repeated attack like a failed grip.
    low=np.tile(WRIST_MIN,(len(times),1))
    high=np.tile(WRIST_MAX,(len(times),1))
    lateral=np.zeros_like(error)
    for i in range(0,len(rows),48):
        batch=rows[i:i+48]
        v,_=rig.skin(w[batch],r[batch])
        for f in range(5):
            active=np.flatnonzero(down[batch,f]>1.)
            if not len(active):continue
            tips=v[active][:,rig.ids==4*f+3]
            pad=tips[np.arange(len(active)),tips[:,:,1].argmin(1)]
            for j,(x,y,z) in zip(batch[active],pad):
                key=KEYS[p[j,f]-21]
                x0=key['x']-x
                front=-54.05 if key['b'] else 0.
                a=(x0-key['w']/2,-key['h']-z)
                b=(x0+key['w']/2,front-z)
                low[j]=np.maximum(low[j],a)
                high[j]=np.minimum(high[j],b)
                lateral[j,f]=max(a)>0 or min(b)<0
                error[j,f]=abs(y-12*key['b']+down[j,f])>1.3
    return error | (lateral & (low>high).any(1)[:,None])


def seat_thumb(rig,wp,root,target,active,space):
    """Fit the neutral palm arc against the support line in the key plane.

    A raised neighbour can pull the wrist deep while the thumb stays at
    the lip. Use spare key depth and forearm yaw before spending opposition.
    Keep wide reaches and thumb-under gestures on their existing paths.
    """
    from rig import P, smooth, rotate, axisrot, blur
    sign=rig.sign
    rest=rig.b[:,0]+relaxed_arc(rig)
    keys=target[:,1:]-target[:,:1]
    dx=sign*keys[:,:,0]
    quiet=active[:,1:]**2
    weights=quiet*np.maximum(0,dx)
    weights/=np.maximum(1.,weights.sum(1,keepdims=True))
    span=np.maximum(0,dx*quiet).max(1)
    natural=abs(rest[-1,0]-rest[0,0])
    reserve=smooth((natural+P-span)/P)*smooth(span/P)
    radial=sign*(wp[:,0]-target[:,0,0])
    short=rest[0,2]+wp[:,2]-target[:,0,2]
    strain=smooth(np.maximum(radial-abs(rest[0,0]),-short)/P)
    g=active[:,0]*quiet.max(1)*reserve*strain*space*smooth(radial/P)
    if not g.any():return root,g
    # Move within the clear white-key apron, leaving room for the pad.
    z=target[:,0,2]
    z+=g*np.minimum(0.,np.maximum(-39.,z+short)-z)
    line=np.einsum('nf,nfd->nd',weights,target[:,1:]-target[:,:1])
    ref=np.einsum('nf,fd->nd',weights,rest[1:]-rest[0])
    theta=np.arctan2(line[:,0]*ref[:,2]-line[:,2]*ref[:,0],
                     line[:,0]*ref[:,0]+line[:,2]*ref[:,2])
    yaw=np.arctan2(root[:,0,2],root[:,2,2])
    # Filter the *correction* before IK, not the performed attack.
    # A brief glimpse of a second anchor must not snap the wrist round.
    def ease(delta):
        return blur(blur(blur(delta)))
    turn=ease(g*(np.clip(theta,-.31,.31)-yaw))
    root=axisrot(np.eye(3)[1],turn)@root
    # Least squares translation of the two support centres; vertical
    # pressure and finger lengths still belong to the joint solver.
    anchor=target[:,0]+line*.5-rotate(root,rest[0]+ref*.5)
    wp[:,::2]+=ease(g[:,None]*(anchor[:,::2]-wp[:,::2]))
    return root,g
