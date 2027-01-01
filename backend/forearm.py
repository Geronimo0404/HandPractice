"""Wrist-driven GNM elbow chain. All transforms are rigid, in millimetres."""
import numpy as np
from rig import ASSET, unit, norm, rotate, align, axisrot, tr, smooth, blur
from pivot import envelope


def axes(pair,raw,t,flight=None):
    # Soft shoulder lanes plus the pianist's predicted arm direction. Keep
    # each elbow on its own sphere about the *solved* wrist. Shoulder lanes
    # are a preference, not a fixed torso or a second wrist translation.
    aim={}
    sweeping=np.zeros(len(t))
    for h,(rig,w,r,p,evs) in pair.items():
        s=rig.sign
        hint=unit(raw[h][:,26]-raw[h][:,24:26].mean(1))
        anchor=611+s*192
        side=.53*np.tanh((anchor-w[:,0])/420)+.28*hint[:,0]+.16*r[:,0,0,2]
        up=np.clip((58-w[:,1])/350,-.32,.28)
        if flight is not None:
            up += flight[h][:,6]
        aim[h]=np.stack([side,up,np.ones(len(t))],1)
        # In a sweep the elbow anticipates the forearm plane. Keep the
        # support behind the travelling wrist instead of kinking sideways
        # towards a stationary shoulder. Fade to the ordinary stroke outside.
        import itertools
        for gid,items in itertools.groupby(evs,key=lambda e:e.get("glide")):
            if not gid:continue
            line=list(items)
            first,last=line[0],line[-1]
            u=smooth((t-first['a']+first['turnIn'])/first['turnIn'])
            u*=smooth((last['b']+last['turnOut']-t)/last['turnOut'])
            sweeping=np.maximum(sweeping,u)
            ray=r[:,0,:,2]
            guide=np.stack((np.clip(ray[:,0]*1.16,-.84,.84),
                            .20*ray[:,1]-.16,np.ones(len(t))),axis=1)
            aim[h]+=u[:,None]*(guide-aim[h])
    if len(pair)==2:
        l,r=(pair[h][1] for h in 'LR')
        # Predict a crossing of the two forearm axes. Lift the higher
        # elbow and splay both outwards, without displacing loaded pads.
        dx=r[:,0]-l[:,0]
        # Reserve space for two approaching forearms up to the elbow.
        # Diverge smoothly before wrist boxes themselves would touch.
        overlap=aim['L'][:,0]-aim['R'][:,0]-(dx-100.)/268.
        bias=.5*envelope(sweeping*np.maximum(0,overlap)*smooth((dx-10)/45),t,.16)
        aim['L'][:,0]-=bias
        aim['R'][:,0]+=bias
        close=smooth((135-dx)/115)
        diff=l[:,1]-r[:,1]
        # When both wrists return to key height the elbows still cross.
        # Propagate the approach side through the hold, with bounded
        # lookahead so out-of-order blocks reach the same decision.
        past=envelope(np.maximum(diff,0),t,.53)-envelope(np.maximum(-diff,0),t,.53)
        reverse=smooth((-dx+15)/95)
        above=np.tanh((diff+.13*(r[:,2]-l[:,2])+2*reverse*past)/16)
        for sign,h in ((1,'L'),(-1,'R')):
            amt=envelope(close*np.maximum(0,sign*above),t,.15)
            aim[h][:,1]+=.56*amt+.38*sign*above*reverse
            aim[h][:,0]-=sign*(.18*close-.34*reverse)
    result={}
    for h,(rig,w,r,*_) in pair.items():
        a=ASSET[h]['arm']
        d=unit(blur(blur(blur(aim[h]))))
        ref=unit(np.asarray(a['elbow']))
        swing=align(np.broadcast_to(ref,d.shape),d)
        # Extract the twist component of the hand relative to this swing.
        from motion import quaternion
        q=quaternion(tr(swing)@r[:,0])
        turn=2*np.arctan2(q[:,:3]@ref,q[:,3])
        turn=blur((turn+np.pi)%(2*np.pi)-np.pi)
        fractions=.18+.82*np.array(a['frac'])
        result[h]=swing[:,None]@axisrot(ref,turn[:,None]*fractions)
    return result


def skin(h,w,hand,turns,verts):
    """Append the actual forearm vertices, replacing wrist influence at seam."""
    arm=ASSET[h]['arm']
    n=len(verts[0])
    rest=np.r_[np.asarray(ASSET[h]['v']),arm['v']].reshape(-1,3)
    out=np.empty((len(w),len(rest),3))
    out[:,:n]=verts
    out[:,n:]=w[:,None]
    table=np.array(arm['w'])
    for b in range(4):
        rows=table[table[:,1]==b]
        ii=rows[:,0].astype(int)
        a=rest[ii]@tr(turns[:,b])
        seam=ii<n
        a[:,seam]-=rest[ii[seam]]@tr(hand)
        out[:,ii]+=a*rows[:,2,None]
    return out


def check(pair,mesh,arms,t):
    """Sample the surface along the two arms and against the other hand."""
    if len(pair)!=2:return []
    from crossing import clearance
    from contact3d import intersects
    out=[]
    for offset in range(0,len(t),48):
        sl=slice(offset,offset+48)
        def body(h):
            a,w,r,*_=pair[h]
            full=skin(h,w[sl],r[sl,0],arms[h][sl],mesh[h][0][sl])
            return full,full[:,len(a.v):]
        l,la=body('L')
        r,ra=body('R')
        for i in range(len(l)):
            if intersects(l[i],r[i]):
                out.append((i+offset,"双手或前臂三维网格相交"))
            for arm,other in [(la[i],r[i]),(ra[i],l[i])]:
                if (arm.min(0)>other.max(0)).any() or (arm.max(0)<other.min(0)).any():continue
                if min(clearance(arm,other))>0:
                    out.append((i+offset,'前臂网格包络重叠，需复核'))
                    break
    return out


def coordinate(pair,raw,t,mesh,issues,details,flight=None):
    """Solve the arm orientation once. Report residual overlap without
    translating an already fitted palm or moving fingertips off their keys."""
    turns=axes(pair,raw,t,flight)
    return turns,issues+check(pair,mesh,turns,t)
