"""Score-time clearance before IK. All displacements are in mm."""
import numpy as np
from rig import KEYS, smooth, P
from fingering import travel_time
import phrasing


def handoff(raw, contacts, t, rigs):
    """Wait to enter a shared range if the other hand is about to leave.
    Only the free hand is translated. True crossings stay with the geometric
    clearance pass, which can lift either hand according to its freedom.
    """
    releases=set()
    if len(raw)!=2:return releases
    for h,other,s in [('R','L',1),('L','R',-1)]:
        m=raw[h]
        hand=rigs[h]
        breadth=np.ptp(hand.b[1:,0,0])
        separation=2*breadth+P
        previous=-np.inf
        for e in contacts[h]:
            stop=e['a']-e['lead']
            start=previous
            previous=max(previous,e['b'])
            if (e.get('glide') or stop-start<2*travel_time(separation/P)
                or stop<t[0] or stop>t[-1]+1.45):continue
            # The arriving key is within the other hand's held span.
            x=KEYS[e['p']-21]['x']
            held=[n for n in contacts[other] if not n.get('glide')
                  and stop-0.5<n['b']<=stop and n['b']>start
                  and abs(KEYS[n['p']-21]['x']-x)<separation]
            if not held:continue
            end=max(n['b'] for n in held)
            edge=max(s*KEYS[n['p']-21]['x'] for n in held)
            departing=[s*KEYS[n['p']-21]['x'] for n in contacts[other]
                       if n['a']>=end-1e-7 and n['a']<=e['a']+.042]
            if not departing or max(departing)>s*x-breadth:continue
            if any(n['a']<stop and n['b']>end+1e-6 for n in contacts[other]):continue
            # Derive the retreat and the approach from the score's free time.
            # Do not chase the departing hand while it still bears a key.
            horizon=max(start,stop-1.1)
            if end-horizon<.11:continue
            if any(n.get('glide') and n['a']<stop and n['b']>horizon
                   for n in contacts[other]+contacts[h]):continue
            finish=stop-.03
            depart=min(end-.025,finish-2*travel_time(separation/P))
            if depart<=horizon:continue
            # Preserve a stable one-note support frame instead of letting
            # the approaching hand push the sustaining wrist off-axis.
            supporting=[n for n in contacts[other] if n['a']<end and n['b']>horizon]
            if len(supporting)==1 and supporting[0]['a']<horizon-.10 and t[0]<=horizon:
                stable=raw[other]
                anchor=stable[np.searchsorted(t,horizon)].copy()
                keep=smooth((t-horizon)/.16)*smooth((end+.043-t)/.130)
                stable+=keep[:,None,None]*(anchor-stable)
                releases.add((other,end))
                releases.add((h,end))
            wrist=s*m[:,24:26,0].mean(1)
            guard=edge+breadth+2*P
            weight=smooth((t-horizon)/.16)*smooth((finish-t)/(finish-depart))
            correction=np.maximum(0.,guard-wrist)
            m[:,:,0]+=s*(weight*correction)[:,None]
    return sorted(releases)


def ease_release(pair,t,releases):
    """At a very short event substep use time, not frame number, to
    interpolate the unloaded wrist. Never change a sounding contact."""
    for hand,end in releases:
        _,w,_,p,events=pair[hand]
        i=np.searchsorted(t,end-1e-7)
        if i<1 or i+1>=len(t) or abs(t[i]-end)>1e-6 or p[i].any():continue
        dt=t[i]-t[i-1]
        if dt>=t[i+1]-t[i]:continue
        if any(e['a']-e['lead']<=t[i+1] and e['b']>end+1e-6 for e in events):continue
        w[i]=w[i-1]+(w[i+1]-w[i-1])*dt/(t[i+1]-t[i-1])


def ease_departure(pair,t):
    """Resample a free pose just after release on an irregular frame grid.
    Frame-based smoothing can otherwise move an unloaded wrist several mm
    within a fraction of one millisecond. Keep both surrounding poses fixed.
    """
    if len(t)<3:return
    dt=np.diff(t)
    for _,w,r,p,events in pair.values():
        speed=np.linalg.norm(np.diff(w,axis=0),axis=1)/dt
        for prev in np.flatnonzero((speed[:-1]>1800)&(dt[:-1]<.25*dt[1:])):
            i=prev+1
            if p[i:i+2].any():continue
            if p[prev].any():
                # A simultaneous release can fall almost on top of
                # the last still-loaded sample. Resample only the first
                # FREE pose and leave the held side of that interval intact.
                released=np.flatnonzero(p[prev])+1
                release=t[i]
                if not all(any(e['f']==f and e.get('fine')
                               and abs(e['b']-release)<1.e-6
                               and not e.get('glide') and not e.get('rolled')
                               for e in events) for f in released):continue
            else:
                release=t[prev]
                if not any(abs(e['b']-release)<1e-6 for e in events):continue
            if any(e['a']-e['lead']<=t[i+1] and e['b']>release+1e-6 for e in events):continue
            f=dt[prev]/(dt[prev]+dt[i])
            # Project interpolated local frames back to rotations.
            u,_,v=np.linalg.svd((1-f)*r[prev]+f*r[i+1])
            rot=u@v
            if np.any(np.linalg.det(rot)<0):continue
            r[i]=rot
            w[i]=(1-f)*w[prev]+f*w[i+1]

def windows(notes):
    """Union all voices on this hand, including the downstroke. No gap
    inside a held chord, roll or tie. Empty ranges have no prescribed lift."""
    return [[a,b] for a,b,_,_ in phrasing.support(notes)]


def trajectory(raw,contacts,t,rigs,releases=None):
    """One pre-IK plan for rests, articulation, phrasing and crossings.
    Retiming precedes handoff so it cannot undo a necessary delay.
    Only the render tile copy of raw is edited; cached samples are immutable.
    """
    blocks={h:phrasing.support(contacts[h]) for h in raw}
    result={h:phrasing.build(m,t,blocks[h],np.ptp(rigs[h].b[1:,0,0]))
            for h,m in raw.items()}
    if len(t)<2:return result
    delayed=handoff(raw,contacts,t,rigs)
    if releases is not None:releases.extend(delayed)
    wrists={h:m[:,24:26].mean(1) for h,m in raw.items()}
    avail={};cost={};travel={}
    for h,notes in contacts.items():
        span=np.ptp(rigs[h].b[1:,0,0])
        ramp=travel_time((span+P)/P)
        # Allow room to descend as well as to clear the other hand.
        ramp*=2.2
        free=np.ones(len(t))
        for a,b,_,_ in blocks[h]:
            if a>t[-1]+ramp:break
            if b>=t[0]-ramp:
                free=np.minimum(free,smooth(np.maximum(a-t,t-b)/ramp))
        avail[h]=free
        task=np.zeros(len(t))
        for e in notes:
            if e['b']<t[0]-.4 or e['a']>t[-1]+.4:continue
            # Preserve the comfortable plane for the more demanding entry.
            # Accents and slurred approaches make the coming task less mobile.
            distance=np.maximum(e['a']-t,t-e['b'])
            task+=smooth(1-distance/.32)*(1+e['v']/127+('legato' in e.get('art',())))
        cost[h]=task
        x=wrists[h][:,0]
        travel[h]=np.interp(t+.24,t,x)-np.interp(t-.24,t,x)
    if len(raw)<2:return result
    reach=np.mean([np.ptp(rig.v[rig.ids==0,0]) for rig in rigs.values()])
    clearance=reach+P
    dx=wrists['R'][:,0]-wrists['L'][:,0]
    # Sweep the future wrist and proximal forearm lanes. The last portion
    # of the forearm stays in the elbow solver, not the fingertip solver.
    fore={h:.75*wrists[h][:,0]+.25*m[:,26,0] for h,m in raw.items()}
    ax=fore['R']-fore['L']
    gap=np.minimum(abs(dx),np.where(dx*ax<0,0.,abs(ax)))
    rows=np.flatnonzero((gap<clearance)&(np.maximum(avail['L'],avail['R'])>0))
    if not len(rows):return result
    # One preferred overpass per encounter. Bound the horizon for random
    # access and keep all decisions in score time, including irregular grids.
    for cluster in np.split(rows,np.flatnonzero(np.diff(t[rows])>.14)+1):
        if not len(cluster):continue
        peak=cluster[gap[cluster].argmin()]
        win=(abs(t-t[peak])<=.38)
        before=dx[np.searchsorted(t,t[peak]-.34)]
        after=dx[min(len(t)-1,np.searchsorted(t,t[peak]+.34))]
        cross=(before*after<0 or dx[win].min()<-reach*.4)
        def mobility(h):
            duty=avail[h][cluster]
            displacement=abs(travel[h][cluster])/clearance
            weight=(1.+displacement)/(1.+cost[h][cluster])
            return np.max(duty*weight)
        leader=max(raw,key=mobility)
        for h in raw:
            other='L' if h=='R' else 'R'
            free=avail[h]
            choice=free if h==leader else free*(1.-avail[other])
            if not np.any(free[cluster]):continue
            if cross:
                # One uninterrupted arc covering the swept collision zone.
                # Height depends on both observed palm envelopes and wrists.
                envelope=smooth((t-t[cluster[0]]+.16)/.16)*smooth((t[cluster[-1]]+.16-t)/.16)
                depth=smooth((clearance-gap[peak])/reach)
                thickness=np.mean([np.ptp(r.v[r.ids==0,1]) for r in rigs.values()])
                elevation=max(0.,wrists[other][peak,1]-wrists[h][peak,1]+thickness+P*.5)
                arc=choice*envelope*depth
                phrasing.clearance(result[h],elevation*arc)
            else:
                # Let the departing voice finish before entering its space.
                # First make time by staying on our own side, then allow
                # a small retreat towards the key lip for the free palm.
                envelope=smooth((t-t[cluster[0]]+.14)/.14)*smooth((t[cluster[-1]]+.14-t)/.14)
                # Two resting hands can each use their own side. Avoid an
                # unnecessary overpass while waiting for a nearby chord.
                share=free*(1.-.5*avail[other])
                amount=share*envelope*np.clip(clearance+P-dx,0.,reach)
                s=rigs[h].sign
                result[h][:,0]=s*np.maximum(abs(result[h][:,0]),amount)
                result[h][:,2]=np.maximum(result[h][:,2],amount*.24)
    return result

