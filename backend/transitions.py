"""Hand-local contact planning on narrow targets (keyboard mm, seconds).

Modify only solver copies of individual notes. The original event list,
sounding and physical intervals, fingering and GNM bind pose stay intact.
The offsets below are soft pose priors calibrated with the validation clips.
They do not define anatomical ranges or weaken any audit.
"""
import numpy as np
from rig import KEYS, smooth

def annotate(notes):
    # A free (one-voice) passage has no other pad to hold on this hand.
    # Keep the original note descriptors, including all sound events, intact.
    ends = np.maximum.accumulate([-np.inf]+[n['b'] for n in notes])
    free = []
    for i,n in enumerate(notes):
        free.append(ends[i]<=n['a']+1e-6 and
                (i+1==len(notes) or notes[i+1]['a']>=n['b']-1e-6) and
                not any(n.get(k) for k in ('glide','rolled','transfer','graceAttack','singleTurn','mixEdges')))
    # Require an actual chromatic run. A lone semitone in a broken
    # chord can have the other fingers travelling in the opposite direction.
    chromatic=set()
    for i,(a,b,c) in enumerate(zip(notes,notes[1:],notes[2:])):
        if (all(free[i:i+3]) and abs(b['p']-a['p'])==1
            and c['p']-b['p']==b['p']-a['p']
            and abs(a['b']-b['a'])<1e-6 and abs(b['b']-c['a'])<1e-6):
            chromatic.update((i,i+1))
    for i,(a,b) in enumerate(zip(notes,notes[1:])):
        if not (free[i] and free[i+1]) or abs(a['b']-b['a'])>1e-6:continue
        delta=abs(a['p']-b['p'])
        fingers={a['f'],b['f']}
        if a['f']==b['f']:continue
        if delta==0 and a['lead']==b['lead']==.018 and fingers<={1,2,3}:
            a['rapidPad']=b['rapidPad']=True
            if KEYS[a['p']-21]['b']:
                a['raisedRepeat']=b['raisedRepeat']=True
            a['toDigit']=b['f']
            b['fromDigit']=a['f']
            a['fine']=b['fine']=True
        elif i in chromatic and KEYS[a['p']-21]['b']!=KEYS[b['p']-21]['b']:
            a['fine']=b['fine']=True
            if fingers in ({2,3},{3,4}):
                # An outgoing white-key index must also clear the middle
                # phalanx of the incoming third finger on the raised cap.
                edge=7.5 if a['f']==2 and b['f']==3 and KEYS[b['p']-21]['b'] else 6.
                for n in (a,b):
                    n['offset']=(1 if n['f']==max(fingers) else -1)*(2. if KEYS[n['p']-21]['b'] else edge)
        elif delta<=2 and fingers=={2,3} and b['a']-a['a']<.18:
            a['fine']=b['fine']=True

    from flow import group
    group(notes,free)

def samples(contacts,times,extra):
    out=set()
    for notes in contacts.values():
        annotate(notes)
        thumbs(notes)
    from flow import neighbors, after_relay
    neighbors(contacts)
    after_relay(contacts)
    for notes in contacts.values():
        for n in notes:
            if not n.get('fine'):continue
            start,end=n['a'],n['b']
            if n.get('hop'):
                out.update(end+np.arange(-5,6)*.005)
            for d,t in ((n['lead'],start),(min(.05,(end-start)*.35),end)):
                out.update(t-d*u for u in (.25,.5,.75,1.))
    base=np.union1d(times,np.round(extra,6))
    # Densify the short instant in which the white key rises and
    # the new black key descends, including both flanks of the motion.
    for notes in contacts.values():
        for n in notes:
            if not n.get('apron') or n['b']-n['a']<.3:continue
            for u in n['b']+np.arange(-24,25)*.005:
                i=np.searchsorted(base,u)
                if 0<i<len(base) and min(base[i]-u,u-base[i-1])>.0018:
                    out.add(u)
    for u in sorted(out):
        i=np.searchsorted(base,u)
        if 0<i<len(base) and min(base[i]-u,u-base[i-1])>.0009:yield u

def pad(note,s,x,z,force,t):
    if not (note.get('rapidPad') or note.get('offset') or note.get('hop')):return x,z
    landing=smooth((force-.26)/.65)
    if note.get('rapidPad'):
        f=note['f']-1
        direction = np.ones(len(z))
        if f==1:
            if note.get("toDigit")==1:direction-=1.5*smooth((t-note['a'])/(note['b']-note['a'])*1.5)
            if note.get("fromDigit")==1:direction=np.minimum(direction,1-1.5*smooth((note['b']-t)/(note['b']-note['a'])*1.5))
        dx=s*direction*((1-landing)*(-4.,-10.,9.)[f]+landing*(-1.,-4.,4.)[f])
        if note.get('raisedRepeat'):
            # Approach above opposite edges of the black cap. Draw inward
            # under load, and stagger contacts along its narrower surface.
            x=x+dx*1.30*(1.-(.46 if f==1 else .34)*landing)
            z[:]=(-63.,-70.,-73.)[f]
        else:
            x=x+dx
            z[:]=(-7.,-27.,-43.)[f]
    else:
        x=x+s*note.get('offset',0.)*(1.-.34*landing)
    if note.get("hop"):
        g=smooth((t-note["b"]+.143)/.079)
        x=x-s*g*.42
        z+=g*(-4.8-z)
    return x,z

def balance(wp,root,notes,t,s):
    from rig import axisrot
    g=np.zeros(len(t))
    black=np.zeros(len(t))
    for n in notes:
        if n.get('rapidPad') and n['a']<t[-1]+.16 and n['b']>t[0]-.16:
            u=smooth((t-n['a']+.14)/.13)*smooth((n['b']+.14-t)/.13)
            g=np.maximum(g,u)
            if n.get('raisedRepeat'):
                black=np.maximum(black,u)
    # Where a sustained ring finger is to be joined by a thumb on
    # another black key, turn the palm around the supporting pad before
    # the idle-finger avoidance pass, instead of only folding the thumb.
    for n in notes:
        if not n.get('entering') or n['a']>t[-1]+.29 or n['a']<t[0]-.19:continue
        dt=t-n['a']
        u=smooth((dt+.29)/.16)*smooth((.19-dt)/.16)
        wp+=u[:,None]*[s*22.,3.,4.]
        root=axisrot(np.eye(3)[1],s*u*.13)@root@axisrot(np.eye(3)[2],-s*u*.06)
    from flow import turn_wrist
    root=turn_wrist(wp,root,notes,t,s)
    if not g.any():return root,g
    wp[:,0]+=s*(g*16+black*6)
    wp[:,2]+=black*6
    root=axisrot(np.eye(3)[1],s*(g-black)*.20)@root
    return root,g

def thumbs(notes):
    by_start={}
    for n in notes:
        by_start.setdefault(n['a'],[]).append(n)
    starts=list(by_start)
    sign = -1 if notes and notes[0].get('h') == 'L' else 1
    last_end=prior_end=-np.inf
    for i,start in enumerate(starts):
        group=by_start[start]
        prev=by_start[starts[i-1]] if i else []
        next_start=starts[i+1] if i+1<len(starts) else np.inf
        older_end=prior_end
        prior_end=last_end
        last_end=max(last_end,max(n['b'] for n in group))
        if not prev or len(group)>3:continue
        # Two sustained pads repeat with a new thumb on a raised key.
        # Keep the white-key pad on the apron as the hand moves in.
        if len(prev)==2 and len(group)==3:
            u={n['f']:n for n in prev}
            v={n['f']:n for n in group}
            after=by_start.get(next_start,[])
            if (set(u)=={2,4} and set(v)=={1,2,4}
                and sign*(v[4]['p']-v[2]['p'])==4
                and sign*(v[2]['p']-v[1]['p'])==3
                and len(after)==1 and after[0]['f']==5
                and sign*(after[0]['p']-v[1]['p'])==12
                and after[0]['b']-next_start>=.2
                and all(abs(e['b']-next_start)<1.e-6 for e in group)
                and (i+2==len(starts) or starts[i+2]>=next_start+.25)
                and all(u[i]['p']==v[i]['p'] and abs(u[i]['b']-start)<1e-6 for i in u)
                and all(KEYS[v[i]['p']-21]['b']==(i!=4) for i in v)
                and u[2]['a']>=older_end-1e-6 and start-u[2]['a']>.25
                and next_start>=start+.2 and min(n['b'] for n in group)>=start+.2
                and not any(n.get(k) for k in ('glide','rolled','transfer') for n in prev+group+after)):
                v[4]['apron']=True
        if len(prev)!=1:continue
        old=prev[0]
        if old['b']-old['a']<.25 or not -.000001<=start-old['b']<.08:continue
        if any(n.get('glide') or n.get('rolled') for n in prev+group):continue
        if not all(KEYS[n['p']-21]['b'] for n in group):continue
        if old['a']<older_end-1e-6 or next_start<start+.20:continue
        digits={n['f']:n for n in group}
        if (set(digits)=={1,4} and old['f']==4 and old['p']==digits[4]['p']
            and 0<sign*(old['p']-digits[1]['p'])<=4):
            digits[1]['entering']=True
        if old['f']!=1:continue
        if (1 in digits and not KEYS[old['p']-21]['b'] and
           abs(old['p']-digits[1]['p'])==1 and start-old['b']>.025):
            old['hop']=start
            old['raised']=digits[1]['p']
            old['fine']=True
        if set(digits)=={2} and KEYS[old['p']-21]['b'] and 0<sign*(digits[2]['p']-old['p'])<=4:
            digits[2]['collect']=True
            if abs(digits[2]['p']-old['p'])==2:
                digits[2]['narrowBlack']=True
            digits[2]['fine']=old['fine']=True

def relax(q,notes,t,active,lo,hi):
    from synergy import MED
    for n in notes:
        if n.get('raisedRepeat') and n.get('fromDigit')==1 and n['f']==3:
            dt=t-n['a']
            # The resting index must clear the returning thumb. Respect
            # another index preparation when the sequence changes.
            lift=smooth((dt+.07)/.055)*smooth((.073-dt)/.045)
            q[:,1,0]-=1.35*MED[0,0]*lift*(1-active[:,1])**2
            off=smooth((dt+.014)/.018)*smooth((.075-dt)/.042)
            q[:,0,3]-=3.*MED[0,3]*off
        if n.get('apron') and n['b']-n['a']<.3 and t[0]-.13 < n['b'] < t[-1]+.025:
            # Relax yaw during the unloaded part of an octave transfer.
            # MED was measured on adjacent fingers in clean 0.7.0.3 poses.
            g=smooth((t-n['b']+.024)/.032)*smooth((n['b']+.125-t)/.08)
            q[:,3,3]*=1-g
            q[:,3,1]+=.4*g*MED[1,1]
            q[:,2,3]+=g*(-2.5*MED[1,3]-q[:,2,3])
        if not (n.get('entering') or n.get('collect')):continue
        if n['a']<t[0]-.2 or n['a']>t[-1]+.3:continue
        dt=t-n['a']
        if n.get('entering'):
            g=smooth((dt+.22)/.09)*smooth((.06-dt)/.08)
            q[:,1,0]-=g*(1-active[:,1])**2*MED[0,0]*1.1
            q[:,1,3]+=g*(1-active[:,1])**2*MED[0,3]*1.45
            q[:,0,0]+=g*(.45*smooth((-dt-.043)/.064)+.095*smooth((-dt-.025)/.029))*MED[0,0]
            q[:,0,3]+=g*smooth((-dt-.027)/.034)*MED[0,3]*.7
        if n.get('collect'):
            g=smooth((dt+.15)/.1)*smooth((.13-dt)/.13)
            q[:,2,3]-=g*(1-active[:,2])**2*MED[1,3]
    from flow import release,recoil
    recoil(q,notes,t,active,lo,hi)
    release(q,notes,t,active,lo,hi)
    from flow import turn_idle
    turn_idle(q,notes,t,active)
    np.clip(q,lo,hi,out=q)

def landing(notes,t,s,target,active):
    from flow import turn_contacts
    turn_contacts(notes,t,s,target,active)
    for n in notes:
        if n.get('narrowBlack'):
            dt=t-n['a']
            u=smooth((dt+.16)/.095)*smooth((.15-dt)/.095)
            target[:,0,0]-=s*5.2*u*active[:,0]
            target[:,1,2]+=4.*u*active[:,1]
        if n.get('apron'):
            # Let go of the forward preference before the fifth arrives.
            # A hard switch extends the ring through the returning white key.
            u=smooth((t-n['a']+.18)/.08)*smooth((n['b']+.08-t)/.145)*active[:,3]
            target[:,3,0]-=s*2.*u
            target[:,3,2]-=u*(target[:,3,2]+45.)

    for n in notes:
        if not n.get('hop') or n['b']<t[0]-.08 or n['b']>t[-1]+.08:continue
        # From the instant the old white key is level until initial
        # contact on the raised cap. Preserve the two loaded intervals.
        end=n['b']
        start=end-.021
        stop=n['hop']-.025
        sel=(t>=start)&(t<=stop)
        u=(t[sel]-start)/(stop-start)
        g=smooth(u)
        x=KEYS[n['p']-21]['x']-s*4
        new=KEYS[n['raised']-21]['x']
        target[sel,0,0]=x+(new-x)*g
        target[sel,0,2]=-5.-58.5*(.35*g+.65*u)
        target[sel,0,1]=12*g+10*np.sin(u*np.pi)

def even_steps(notes,t,w,r):
    """A frame may almost coincide with a rapid strike. Keep the
    exact times. Replace only the short-step velocity by the secant
    through the surrounding frames. Keep the mean pose of the pair.
    """
    if len(t)<4:return
    rapid=np.zeros(len(t),bool)
    for n in notes:
        if n.get('rapidPad') and n['b']>=t[0] and n['a']-n['lead']<=t[-1]:rapid|=(t>=n['a']-n['lead'])&(t<=n['b'])
    dt=np.diff(t)
    indices=1+np.flatnonzero(rapid[1:-2]&rapid[2:-1]&(dt[1:-1]<.0018))
    if not len(indices):return
    f=dt[indices]/(t[indices+2]-t[indices-1])
    g=.5*smooth(1-dt[indices]/.0018)
    for y in [w,r]:
        expand=(len(f),)+(1,)*(y.ndim-1)
        change=g.reshape(expand)*(y[indices+1]-y[indices]-f.reshape(expand)*(y[indices+2]-y[indices-1]))
        y[indices]+=change
        y[indices+1]-=change
    rows=np.union1d(indices,indices+1)
    u,_,v=np.linalg.svd(r[rows])
    sign=np.linalg.det(u@v)
    u[...,2]*=np.where(sign<0,-1.,1.)[...,None]
    r[rows]=u@v
