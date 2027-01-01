"""Paired clearance in mm. Positive Y points away from the keyboard."""
import numpy as np
from rig import smooth, norm, P

from pivot import swivel, settle


def surfaces(pair,progress=lambda *a:None):
    # Small batches keep working memory bounded. Root turns are rigid,
    # so they commute with both skinning and rest-length projection.
    output = {}
    done = 0
    total = sum(len(a[1]) for a in pair.values())
    for h,(rig,w,r,*_) in pair.items():
        v = np.empty((len(w),len(rig.v),3))
        j = np.empty((len(w),len(rig.j),3))
        for start in range(0,len(w),48):
            progress("计算手部网格",done+start,total)
            sl = slice(start,start+48)
            v[sl], j[sl] = rig.skin(w[sl],r[sl])
        output[h] = v,j
        done += len(w)
    progress("计算手部网格",done,total)
    return output


def clearance(l,r):
    # Two staggered 9 mm X/Z grids. Same cell implies horizontal proximity,
    # not a claim of triangle/triangle penetration.
    if (l[:,0].max()+5<r[:,0].min() or r[:,0].max()+5<l[:,0].min()):
        return -999., -999.
    origin=np.minimum(l.min(0),r.min(0))
    gap=[-999.,-999.]
    for offset in (0.,.5):
        def bins(v):
            ix=((v[:,0]-origin[0])/9+offset).astype(int)
            iz=((v[:,2]-origin[2])/9+offset).astype(int)
            h=ix*128+iz
            return h, v[:,1]
        li,ly=bins(l)
        ri,ry=bins(r)
        n=max(li.max(),ri.max())+1
        lo=np.full(n,1e4)
        hi=np.full(n,-1e4)
        np.minimum.at(lo,li,ly)
        np.maximum.at(hi,li,ly)
        gap[0]=max(gap[0],(ry-lo[ri]).max())
        gap[1]=max(gap[1],(hi[ri]-ry).max())
    return gap


def projected(pair, mesh=None):
    if mesh is None:mesh=surfaces(pair)
    l,j=mesh['L']
    r,k=mesh['R']
    gaps=np.full((len(l),2),-999.)
    bone=np.full(len(l),999.)
    for i in np.where(abs(j[:,0,0]-k[:,0,0])<350)[0]:
        gaps[i]=clearance(l[i],r[i])
        bone[i]=norm(j[i,1:,None]-k[i,None,1:]).min()
    return gaps,bone


def freedom(evs,t):
    # Entire downstroke, hold and key return are protected. Never translate
    # the wrist vertically while its fingertip is attached to a key.
    dt=np.full(len(t),np.inf)
    for e in evs:
        if e['a']>t[-1]+.55 or e['b']<t[0]-.55:continue
        dt=np.minimum(dt,np.maximum(e['a']-e['lead']-t,t-e['b']))
    return smooth(dt/.109)


def coordinate(pair,t,mesh=None,progress=lambda *a:None):
    if mesh is None:mesh=surfaces(pair)
    settle(pair,t,mesh)
    if len(pair)!=2:return [],{}
    gaps,bone=projected(pair,mesh)
    # Elevation is planned once, before IK. Keep the geometric checks
    # and the contact-preserving wrist pivot, never translate solved hands.
    lift=np.zeros_like(gaps)
    after,dist=gaps,bone
    if ((dist<13)|(after.min(1)>0)).any():
        swivel(pair,t,after,dist,mesh,clearance,progress)
        after,dist=projected(pair,mesh)
    from pivot import room
    if room(pair,t,mesh,after,dist,clearance):
        after,dist=projected(pair,mesh)
    return [(i,'双手距离过近' if dist[i]<13 else '双手网格包络重叠，需复核') for i in range(len(t)) if dist[i]<13 or after[i].min()>0],dict(before=(bone<13),after=(dist<13),volumeBefore=gaps.min(1)>0,volumeAfter=after.min(1)>0,lift=lift)

def steer_idle(pair,t,raw,flight=None):
    """Second IK pass. Repel only idle digits, protect the held hand."""
    if len(pair)!=2:return
    l,r=[pair[h] for h in 'LR']
    if np.min(abs(l[1][:,0]-r[1][:,0]))>285:return
    both = (1-freedom(l[4],t))*(1-freedom(r[4],t))
    bones=[rig.skin(w,rot,True)[:,1:] for rig,w,rot,*_ in (l,r)]
    for k,h in enumerate('LR'):
        rig,w,rot,p,evs=pair[h]
        own,other=bones[k],bones[1-k]
        avoid=np.zeros((len(t),5,3))
        for i in np.flatnonzero(abs(l[1][:,0]-r[1][:,0])<285):
            sep=own[i,:,None]-other[i,None,:]
            ds=norm(sep)[:,:,0].reshape(5,4,20)
            for f in np.where(ds[:,1:].min((1,2))<32)[0]:
                if p[i,f]:continue
                close=1-smooth((ds[f,1:].min()-15)/17)
                if not close:continue
                # The thumb passes a scalar proximity request to the palm-frame solver.
                z=abs(t-t[i])
                shape=close*smooth(1-z/.136)
                if f==0:
                    avoid[:,0,0]=np.maximum(avoid[:,0,0],shape*P)
                    continue
                avoid[:,f,0]=rig.sign*np.maximum(abs(avoid[:,f,0]),shape*(10+5*both[i]))
                avoid[:,f,1]=np.maximum(avoid[:,f,1],shape*(24+12*both[i]))
        from flow import steer_weight
        avoid*=steer_weight(evs,t)[:,None,None]
        if not avoid.any():continue
        mask=np.any(avoid!=0,axis=(1,2))
        idx=np.where(mask)[0]
        for group in np.split(idx,np.where(np.diff(idx)>44)[0]+1):
            i,j=group[0],group[-1]+1
            sl=slice(max(0,i-22),min(len(t),j+22))
            from posture import clearance_weight
            ww,rr,_,_=rig.solve(raw[h][sl],evs,t[sl],avoid[sl],clearance_weight(raw)[sl],
                                    flight[h][sl] if flight is not None else None)
            w[sl],rot[sl]=ww,rr
