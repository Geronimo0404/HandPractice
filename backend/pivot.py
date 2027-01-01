"""Two-hand clearance around a single depressed key. Right-handed mm."""
import numpy as np
from rig import smooth, axisrot, KEYS


def envelope(signal, times, radius):
    out = np.zeros_like(signal)
    for i in np.flatnonzero(signal):
        a,b = times.searchsorted([times[i]-radius,times[i]+radius])
        win = slice(a,b)
        u = np.abs(times[win]-times[i])/radius
        out[win] = np.maximum(out[win],signal[i]*smooth(1-u))
    return out


def anchor(evs,t):
    # Track downstrokes too. The wrist turn must be back at zero before a
    # second finger touches the keys, regardless of the actual release order.
    load = np.zeros((len(t),5))
    pitches = np.zeros_like(load,dtype=int)
    for e in evs:
        if e['a'] > t[-1]+.2 or e['b'] < t[0]-.2: continue
        distance = np.maximum(e['a']-e['lead']-t,t-e['b'])
        f = e['f']-1
        weight = smooth(1-distance/.093)
        if e.get('glide'):
            load[:] = np.maximum(load,weight[:,None])
            continue
        pitches[weight>load[:,f],f] = e['p']
        load[:,f] = np.maximum(load[:,f],weight)
    amount = np.sort(load,axis=1)
    finger = load.argmax(1)
    return finger,amount[:,-1]-amount[:,-2],pitches[np.arange(len(t)),finger]


# Evaluate pitch, roll and yaw around the supporting finger together. Yaw moves
# the palm sideways, roll opens a passage above the opposite hand.
ANGLES = np.array([[0,0,0],[0,0,.30],[0,0,-.30],[-.32,0,0],
                   [-.27,.39,0],[-.27,-.39,0],[-.25,.36,.37],[-.25,-.36,-.37],
                   [-.25,-.36,.37],[-.25,.36,-.37],[-.44,0,.38],[-.44,0,-.38],
                   [-.14,.53,.20],[-.14,-.53,-.20],[-.44,.31,-.25],[-.44,-.31,.25]])
N = len(ANGLES)
AX = np.eye(3)
X = np.array([k['x'] for k in KEYS])
HALF = np.array([k['w']*.5 for k in KEYS])
BLACK = np.array([k['b'] for k in KEYS])
LENGTH = np.array([k['h'] for k in KEYS])
BW = [np.where(BLACK==b)[0] for b in (False,True)]
MID = [(X[k][1:]+X[k][:-1])*.5 for k in BW]


def rotations(angles):
    return axisrot(AX[1],angles[...,2]) @ axisrot(AX[2],angles[...,1]) @ axisrot(AX[0],angles[...,0])


def penetration(verts, pitch):
    # Penalise new contact on surrounding key caps, not the supporting pad.
    ix, k = np.where((verts[:,:,1]<11)&(verts[:,:,2]<=0))
    x,y,z = verts[ix,k].T
    out = np.zeros(len(verts))
    for b in (0,1):
        key = BW[b][np.searchsorted(MID[b],x)]
        mask = (abs(x-X[key])<HALF[key]-.4) & (key!=pitch-21)
        if b:mask &= z<=-54.05
        np.maximum.at(out,ix[mask],12*b-y[mask]-1.3)
    return out


def options(rig,v,j,f,weight,pitch):
    pad = v[rig.ids==3+4*f]
    point = pad[pad[:,1].argmin()]
    if weight<1e-6:
        return np.broadcast_to(j,(N,*j.shape)),np.zeros(N),point,pad,np.broadcast_to(v,(N,*v.shape))
    mat = rotations(ANGLES*weight)
    off = point-(mat @ point)
    support = pad @ mat.transpose(0,2,1) + off[:,None]
    bottom = support[np.arange(N),support[:,:,1].argmin(1)]
    off[:,1] += point[1]-bottom[:,1]
    # Limit rolling at a black key's lip; prevent exchanging good contact
    # for an apparent improvement in hand separation.
    excess = abs(bottom[:,0]-X[pitch-21])-HALF[pitch-21]+.55
    depth = bottom[:,2]+(54.5 if BLACK[pitch-21] else .5)
    cost = np.maximum(0,np.maximum(excess,depth))*80
    verts = v @ mat.transpose(0,2,1) + off[:,None]
    hit = penetration(verts,pitch)
    cost += np.maximum(0,hit-hit[0])*14 + 14*((hit>0)&(hit[0]<=0))
    pts = j @ mat.transpose(0,2,1)+off[:,None]
    cost += .036*np.linalg.norm(pts[:,0]-j[0],axis=1)+8*np.maximum(0,pts[:,0,1]-124)
    return pts,cost,point,pad,verts


def pair_cost(left,right):
    def cloud(j):
        # Include palm and wrist besides the original joint checks.
        return np.concatenate((j[:,1:],j[:,0:1],(j[:,0:1]+j[:,5::4])/2),axis=1)
    a,b = cloud(left).reshape(-1,3),cloud(right).reshape(-1,3)
    ds = (a*a).sum(1)[:,None]+(b*b).sum(1)-2*(a@b.T)
    ds = np.sqrt(np.maximum(0,ds.reshape(N,-1,N,len(b)//N)))
    closest = ds[:,:20,:,:20].min((1,3))
    radius = np.array([10,9,8,7]*5+[19]*5)
    overlap = np.maximum(0,radius[None,:,None,None]+radius[None,None,None,:]+3-ds)
    return 5*np.maximum(0,16-closest)+2*overlap.max((1,3))+.35*overlap.sum((1,3))


def swivel(pair,t,gaps,bone,mesh,clearance,progress):
    danger = (bone<13)|(gaps.min(1)>0)
    if not danger.any():return
    strength = envelope(danger.astype(float),t,.16)
    state = {h:anchor(pair[h][4],t) for h in 'LR'}
    idx = np.where((strength>0) & (state['L'][1]+state['R'][1]>0))[0]
    if not len(idx):return
    candidates = []
    scores = []
    for step,i in enumerate(idx):
        if step%8 == 0:progress("计算持音避让",step,len(idx))
        poses=[]
        for h in 'LR':
            digit,amount,pitch = state[h]
            v,j = mesh[h]
            poses.append(options(pair[h][0],v[i],j[i],digit[i],amount[i],pitch[i]))
        (l,lc,*_),(r,rc,*_) = poses
        score = pair_cost(l,r)+lc[:,None]+rc[None,:]
        # Use skinned volumes to distinguish promising configurations which
        # look equally safe on the skeletal proxy. A fixed hand has one pose.
        if danger[i]:
            lv,rv = poses[0][-1],poses[1][-1]
            a = N if state['L'][1][i] > 1e-6 else 1
            b = N if state['R'][1][i] > 1e-6 else 1
            shortlist = score[:a,:b]
            for k in shortlist.ravel().argsort(kind="stable")[:5]:
                u,v = divmod(k,b)
                gap = min(clearance(lv[u],rv[v]))
                reward = 10*smooth((6-gap)/8) + 4*smooth((32-gap)/32)
                score[u if a>1 else slice(None),v if b>1 else slice(None)] -= reward
        scores.append(score)
        candidates.append([(q,a) for _,_,q,a,_ in poses])
    progress("计算持音避让",len(idx),len(idx))
    # Finite temporal support for seeking and reverse-order block generation.
    # Vote over adjacent poses, then smooth the selected angles, not positions.
    dt = np.abs(t[idx,None]-t[idx])
    win = smooth(1-dt/.063)
    costs = np.array(scores).reshape(len(idx),-1)
    best = (win @ costs + costs).argmin(1)
    win = smooth(1-dt/.074)
    win /= win.sum(1,keepdims=True)
    for k,h in enumerate('LR'):
        rig,w,rot,*_ = pair[h]
        digit,amount,pitch = state[h]
        a = (win @ ANGLES[best//N if k==0 else best%N])*(amount[idx]*strength[idx])[:,None]
        mats = rotations(a)
        for pos,i in enumerate(idx):
            if not np.any(a[pos]):continue
            point,pad = candidates[pos][k]
            mat = mats[pos]
            off = point - mat@point
            off[1] += point[1] - (pad@mat[1]+off[1]).min()
            w[i] = mat@w[i]+off
            rot[i,0] = mat@rot[i,0]
            for points in mesh[h]:
                points[i] = points[i] @ mat.T + off


WRIST_MIN=(-5.,-15.)
WRIST_MAX=(5.,4.)

def settle(pair,t,mesh):
    """Seat off-edge pads by moving the entire wrist along the keybed.
    Intersect the feasible X/Z rectangles for ALL loaded fingers. A conflicting
    chord keeps its original pose and the audit reports the residual miss.
    """
    for h,(rig,w,rot,p,evs) in pair.items():
        vertices,joints=mesh[h]
        low = np.tile(WRIST_MIN,(len(t),1))
        high = np.tile(WRIST_MAX,(len(t),1))

        # A finger may still belong to the notated duration while already
        # above the returned key. Do not let that finger displace a held note.
        from posture import key_load
        bearing = np.where(key_load(p,evs,t)>0,p,0)
        # Also fit the width of each loaded finger pad. Secondary constraints
        # are advisory and must fit inside the common support rectangle.
        footprint_lo=np.full_like(low,-np.inf)
        footprint_hi=np.full_like(high,np.inf)
        chord=(bearing>0).sum(1)>=3
        for f in range(5):
            rows = np.nonzero(bearing[:,f])[0]
            if not len(rows):continue
            pads = vertices[rows[:,None],np.where(rig.ids==3+4*f)[0]]
            x,y,z = pads[np.arange(len(rows)),pads[:,:,1].argmin(1)].T
            k = p[rows,f]-21
            a = np.column_stack((X[k]-HALF[k]-x, -LENGTH[k]-z))
            b = np.column_stack((X[k]+HALF[k]-x, np.where(BLACK[k],-54.05,0)-z))
            low[rows] = np.maximum(low[rows],a)
            high[rows] = np.minimum(high[rows],b)
            front=chord[rows]&~BLACK[k]&(z>-53)
            if front.any():
                ix=rows[front]
                caps=k[front]
                px,py,pz=pads[front].transpose(2,0,1)
                sunk=(py<y[front,None]+8.8)&(pz<.25)
                left=X[caps]-HALF[caps]-np.where(sunk,px,np.inf).min(1)
                right=X[caps]+HALF[caps]-np.where(sunk,px,-np.inf).max(1)
                footprint_lo[ix,0]=np.maximum(footprint_lo[ix,0],left)
                footprint_hi[ix,0]=np.minimum(footprint_hi[ix,0],right)
                # White fingertips near the apron must clear the taller
                # black caps. Preserve deeper placements between black keys.
                rear=np.where(py<y[front,None]+20.9,pz,np.inf).min(1)
                footprint_lo[ix,1]=np.maximum(footprint_lo[ix,1],np.minimum(-53.9-rear,4.))
        pad_lo=np.maximum(low+.3,footprint_lo)
        pad_hi=np.minimum(high-.3,footprint_hi)
        request=np.minimum(pad_hi,np.maximum(pad_lo,0))
        request[(pad_lo>pad_hi)|~chord[:,None]]=0
        need = np.where(low>0,low+.85,np.where(high<0,high-.85,0.))
        need=np.where(need==0,request,need)
        need[(low>high).any(1)] = 0.
        # Anticipate from both directions; never pull a good pad off its cap.
        shift = np.column_stack([envelope(np.maximum(0,d),t,.084)-
                                 envelope(np.maximum(0,-d),t,.084) for d in need.T])
        shift = np.clip(shift,np.minimum(0,low+.25),np.maximum(0,high-.25))
        # Opposing anticipatory envelopes can cancel at a key edge.
        # Project back into the shared footprint of all loaded pads.
        inset=np.minimum(.15,np.maximum(0,(high-low)*.5))
        shift=np.clip(shift,np.where(low>0,low+inset,low),np.where(high<0,high-inset,high))
        shift[(low>high).any(1)] = 0.
        # Preserve a small interior margin on the raised keys while
        # transferring support. Respect all loaded fingers' common bounds.
        from flow import transfers
        for _,dt in transfers(evs,t):
            margin=.28*smooth((dt+.055)/.019)*smooth((-.017-dt)/.012)
            shift[:,1]-=np.minimum(margin,np.maximum(0.,shift[:,1]-low[:,1]))
        delta = np.column_stack((shift[:,0],np.zeros(len(t)),shift[:,1]))
        w += delta
        vertices += delta[:,None]
        joints += delta[:,None]


def room(pair,t,mesh,gaps,bone,clearance):
    """Use the remaining space on each key after the loaded wrist turns.
    No change in height, finger angles, or key ownership. Bound the final
    translation by intersecting the constraints of all supporting fingers.
    """
    risk=(bone<13)|(gaps.min(1)>0)
    if not risk.any():return False
    weight=envelope(risk.astype(float),t,.11)
    rows=np.flatnonzero(weight>0)
    limits=[]
    for h in 'LR':
        rig,w,r,p,evs=pair[h]
        v=mesh[h][0]
        lo=np.tile([-4.,-8.],(len(t),1))
        hi=np.tile([4.,8.],(len(t),1))
        for f in range(5):
            ix=rows[p[rows,f]!=0]
            if not len(ix):continue
            pad=v[ix[:,None],np.where(rig.ids==3+4*f)[0]]
            x,y,z=pad[np.arange(len(ix)),pad[:,:,1].argmin(1)].T
            k=p[ix,f]-21
            a=np.column_stack((X[k]-HALF[k]+.5-x,-LENGTH[k]+.5-z))
            b=np.column_stack((X[k]+HALF[k]-.5-x,np.where(BLACK[k],-54.55,-.5)-z))
            lo[ix]=np.maximum(lo[ix],np.minimum(0,a))
            hi[ix]=np.minimum(hi[ix],np.maximum(0,b))
        for e in evs:
            if e.get('glide'):
                protect=(t>=e['a']-e['lead'])&(t<=e['b'])
                lo[protect]=hi[protect]=0
        limits.append((lo,hi))
    directions=np.array([[0,0,0],[-3,0,0],[3,0,0],[0,0,6],[0,0,-6],
                          [-3,0,6],[-3,0,-6],[3,0,6],[3,0,-6]],float)
    shifts=np.zeros((len(rows),2,3))
    for pos in np.flatnonzero(risk[rows]):
        i=rows[pos]
        opts=[];cost=[]
        for k,h in enumerate('LR'):
            v,j=mesh[h]
            lo,hi=limits[k]
            d=directions * (4./3.)
            d[:,[0,2]]=np.clip(d[:,[0,2]],lo[i],hi[i])
            opts.append(d)
            # Clip movements that would displace a neighbouring key.
            caps=pair[h][3][i]
            moved=v[i][None]+d[:,None]
            a,b=np.where((moved[:,:,1]<11)&(moved[:,:,2]<=0))
            x,y,z=moved[a,b].T
            penalty=np.zeros(len(d))
            for black in (0,1):
                key=BW[black][np.searchsorted(MID[black],x)]
                mask=(abs(x-X[key])<HALF[key]-.4)&~np.isin(key+21,caps)
                if black:mask&=z<=-54.05
                np.maximum.at(penalty,a[mask],12*black-y[mask]-1.3)
            cost.append(6*np.maximum(0,penalty-penalty[0])+.12*np.linalg.norm(d,axis=1))
        (lv,lj),(rv,rj)=mesh['L'],mesh['R']
        dl,dr=opts
        diff=lj[i,1:,None]-rj[i,None,1:]
        delta=dl[:,None]-dr[None,:]
        sq=(diff**2).sum(2).ravel()+2*(delta@diff.reshape(-1,3).T)
        distance=np.sqrt(np.maximum(0,sq.min(2)+(delta**2).sum(2)))
        loss=cost[0][:,None]+cost[1][None,:]+2*np.maximum(0,16-distance)
        short=loss.ravel().argsort(kind='stable')[:10]
        best=loss[0,0]+np.clip(gaps[i].min()+2,0,14)
        for a,b in zip(*np.unravel_index(short,loss.shape)):
            gap=min(clearance(lv[i]+dl[a],rv[i]+dr[b]))
            value=loss[a,b]+np.clip(gap+2,0,14)
            if value<best-.05:
                best=value
                shifts[pos]=dl[a],dr[b]
    win=smooth(1-abs(t[rows,None]-t[rows])/.055)
    win/=win.sum(1,keepdims=True)
    for k,h in enumerate('LR'):
        lo,hi=limits[k]
        move=win@shifts[:,k]
        move[:,[0,2]]=np.clip(move[:,[0,2]],lo[rows],hi[rows])
        pair[h][1][rows]+=move
        for a in mesh[h]:a[rows]+=move[:,None]
    return True
