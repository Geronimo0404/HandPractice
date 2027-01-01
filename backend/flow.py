"""Short contact changes. Keyboard coordinates in mm, time in seconds."""
import numpy as np
from rig import KEYS, smooth


def group(notes, free):
    """Recognise an exposed white middle to raised index transition.
    Only the two physical release/attack neighbours qualify. Preserve
    the chromatic planner and never override holds or glissandi.
    """
    for i,(a,b) in enumerate(zip(notes,notes[1:])):
        if not (free[i] and free[i+1]) or abs(a['b']-b['a'])>1e-6:continue
        if a.get('offset') or b.get('offset'):continue
        if (a['f']==3 and b['f']==2 and abs(a['p']-b['p'])==1
                and KEYS[b['p']-21]['b'] and not KEYS[a['p']-21]['b']):
            b['ringFollow']=True
            a['fine']=b['fine']=True


def release(q,notes,t,active,lo,hi):
    # Restore order gradually only when the unloaded fourth is being
    # overtaken by a withdrawing third. Never borrow an active joint.
    strength=np.zeros(len(t))
    for e in notes:
        if not e.get('ringFollow') or not t[0]-.125<e['a']<t[-1]+.08:continue
        dt=t-e['a']
        strength=np.maximum(strength,smooth((dt+.08)/.065)*smooth((.125-dt)/.10))
    if strength.any():
        free=strength*(1-active[:,3])**2
        gap=np.maximum(0,q[:,2,3]-q[:,3,3])
        q[:,3,3]=np.clip(q[:,3,3]+.55*free*gap,lo[3,3],hi[3,3])


def neighbors(contacts):
    """An exposed three-note turn often sits inside a longer broken chord.
    Include both edges of the turn and the concurrent key returns in the
    sampling budget. Keep references in the physical plan, never the score.
    """
    edge=[]
    for notes in contacts.values():
        for i,n in enumerate(notes):
            if not n.get("ringFollow"):continue
            a=notes[i-1]
            edge.extend((a['a'],n['b']))
            if i>1 and notes[i-2]['f']==4 and abs(notes[i-2]['b']-a['a'])<1.e-6:
                edge.append(notes[i-2]['a'])
            if i+1<len(notes) and notes[i+1]['f']==1 and abs(notes[i+1]['a']-n['b'])<1.e-6:
                edge.append(notes[i+1]['b'])
    if not edge:return
    near=np.sort(edge)
    for notes in contacts.values():
        for n in notes:
            if n.get('glide') or n.get('rolled'):continue
            for time in (n['a'],n['b']):
                i=np.searchsorted(near,time-.05)
                if i<len(near) and near[i]<=time+.05:
                    n['fine']=True
                    break


def relays(contacts):
    """A long rest ends on the other side of a departing thumb. The
    incoming index can use the back of its raised key while the thumb
    holds the front of the white key and withdraws toward the player.
    Only solo contacts, no re-fingering, slurs into another voice or holds.
    """
    if len(contacts)!=2:return
    for h,other,s in [('R','L',1),('L','R',-1)]:
        starts=contacts[h]
        ends=contacts[other]
        by_end={round(n['b'],6):n for n in ends if n['f']==1}
        last=-np.inf
        for e in starts:
            t=e['a']
            gap=t-last
            last=max(last,e['b'])
            a=by_end.get(round(t,6))
            if not a or gap<.44 or e['f']!=2 or not KEYS[e['p']-21]['b']:continue
            if KEYS[a['p']-21]['b'] or min(t-a['a'],e['b']-t)<.18:continue
            if any(n.get(k) for n in (a,e) for k in ('rolled','glide','graceAttack','transfer')):continue
            dx=s*(KEYS[a['p']-21]['x']-KEYS[e['p']-21]['x'])
            if not 3.5*23.5<=dx<=4.9*23.5:continue
            if any(n is not a and n['a']-n['lead']<t+.56 and n['b']>a['a']+1.e-6 for n in ends):continue
            if any(n is not e and n['a']-n['lead']<t+.15 and n['b']>t-.32 for n in starts):continue
            yield t,h,other,s


def pass_over(pair,t):
    """Turn the hands about the support surfaces. Compensate changes of
    the lowest mesh vertex under rotation without changing key travel.
    """
    from pivot import rotations
    from rig import rotate
    for _,w,_,_,notes in pair.values():
        coast(w,notes,t)
    for edge,arriving,leaving,s in relays({h:p[4] for h,p in pair.items()}):
        if edge<t[0]-.43 or edge>t[-1]+.32:continue
        dt=t-edge
        def turn(h,f,amount,angles,dz):
            a,w,r,_,_=pair[h]
            mask=amount>0
            if not mask.any():return
            v=a.skin(w[mask],r[mask])[0]
            pad=v[:,a.ids==3+4*(f-1)]
            old=pad[np.arange(len(pad)),pad[:,:,1].argmin(1)]
            m=rotations(np.array(angles)[None]*amount[mask,None])
            offset=old-rotate(m,old)
            moved=pad@m.transpose(0,2,1)+offset[:,None]
            bottom=moved[np.arange(len(pad)),moved[:,:,1].argmin(1)]
            offset[:,1]+=old[:,1]-bottom[:,1]
            offset[:,2]+=dz*amount[mask]
            w[mask]=rotate(m,w[mask])+offset
            r[mask,0]=m@r[mask,0]
        out=smooth((dt+.18)/.095)*smooth((.28-dt)/.137)
        incoming=smooth((dt+.32)/.22)*smooth((.15-dt)/.118)
        turn(leaving,1,out,[.10,s*.19,s*.34],32.)
        turn(arriving,2,incoming,[-.53,s*.32,s*.27],-17.5)
        # Use the rest to travel toward the next free pose only once.
        # Bringing the lower hand back to its old wrist position would
        # send it straight through the newly occupied keys.
        if t[0]>edge or t[-1]<edge+.54:continue
        w=pair[leaving][1]
        a,b=t.searchsorted([edge-1.e-6,edge+.54])
        path=w[a]+(w[b]-w[a])*smooth(dt/.28)[:,None]
        path[:,2]+=94.*smooth(dt/.115)*smooth((.43-dt)/.22)
        path[:,0]-=s*35.*smooth(dt/.16)*smooth((.43-dt)/.26)
        gate=smooth(dt/.065)*smooth((.54-dt)/.066)
        w+=gate[:,None]*(path-w)


def hand_order(pair,t,h):
    """Keep the lower hand in the front channel until it clears the upper
    wrist. This affects planning freedom only, never collision detection.
    """
    allow=np.ones(len(t))
    for edge,arriving,leaving,s in relays({a:p[4] for a,p in pair.items()}):
        if leaving==h:
            dt=t-edge
            allow*=1-smooth((dt+.13)/.08)*smooth((.52-dt)/.13)
    return allow


def transfers(notes,t):
    # The mixed-grip marker is assigned in transitions.thumbs. There must be
    # time for the wrist to settle on BOTH sides. Never adjust a short hold.
    for e in notes:
        if (e.get('apron') and e['b']-e['a']>=.3
                and t[0]-.16<e['b']<t[-1]+.25):
            yield e,t-e['b']


def grip(notes,t,s,wp,root,target,active):
    """Anchor 1/2/4 until the load can pass to the outer black key.
    Position the fourth on the front of its white key, with 1/2 deeper.
    Fit values come from fixed-length GNM trials, not human joint limits.
    """
    from rig import axisrot
    support=np.zeros(len(t))
    for n,dt in transfers(notes,t):
        g=smooth((dt+.25)/.125)*smooth((.146-dt)/.128)
        support=np.maximum(support,g)
        key=KEYS[n['p']-21]
        # Use the white-key centre, not a particular note or bar number.
        anchor=np.array([key['x']-s*49.45,50.4,53.3])
        wp+=g[:,None]*(anchor-wp)
        root=axisrot(np.eye(3)[1],-s*.018*g)@root@axisrot(np.eye(3)[2],s*.008*g)
        u=g*smooth((.0351-dt)/.048)
        target[:,3,2]+=u*(-40.2-target[:,3,2])
        target[:,3,0]+=u*(key['x']-target[:,3,0])
        for f,d in [(0,64.8),(1,68.),(4,64.8)]:
            target[:,f,2]+=g*active[:,f]*(-d-target[:,f,2])
    return root,support


def recoil(q,notes,t,active,lo,hi):
    """Use the same scale for adjacent angles as the original synergy
    solver. Guide the free middle first, then roll the ring off the key.
    Blend toward the post-stroke solution only during key return/flight.
    """
    from synergy import MED
    for _,dt in transfers(notes,t):
        u=smooth((dt+.09)/.055)*smooth((.135-dt)/.11)
        v=smooth((dt+.095)/.058)*smooth((.067-dt)/.067)
        for k,pre,post in [(0,-.63,-1.44),(3,-3.2,-5.55)]:
            follow=q[:,2,k]+u*(pre*MED[1,k]-q[:,2,k])
            follow+=v*(post*MED[1,k]-follow)
            q[:,2,k]+=(1-active[:,2])**2*(follow-q[:,2,k])
        # Give the unloaded little finger room before it starts descending.
        idle=smooth((dt+.265)/.066)*smooth((-.084-dt)/.082)
        q[:,4,3]+=1.21*MED[2,3]*idle*(1-active[:,4])**2
        # The last portion of the stroke loses its load gradually. Start
        # lift before sweeping sideways to clear the raised neighbour.
        out=smooth((dt+.021)/.0112)*smooth((.15-dt)/.12)
        q[:,3,3]+=out*(MED[1,3]-q[:,3,3])
        q[:,3,0]+=out*(-.55*MED[1,0]-q[:,3,0])
        roll=smooth((dt+.023)/.015)*smooth((.058-dt)/.058)
        curl=smooth((dt+.026)/.013)*smooth((.050-dt)/.059)
        q[:,3,3]+=roll*1.23*MED[1,3]
        q[:,3,2]+=(roll*.53+curl*2.35)*MED[1,2]
        q[:,3,0]-=curl*.06*MED[1,0]
        np.clip(q,lo,hi,out=q)
        # Distribute the rotation between actual bracketing frames in time.
        a=dt.searchsorted(-.022,side='right')-1
        b=dt.searchsorted(.032)
        if a<0 or b>=len(t):continue
        phase=np.clip((t-t[a])/(t[b]-t[a]),0,1)
        gate=smooth((dt+.023)/.011)*smooth((.065-dt)/.044)
        for f,gain,exponent in [(1,.32,.82),(3,.62,.68)]:
            aim=q[a,f]+(phase**exponent)[:,None]*(q[b,f]-q[a,f])
            if f==3:
                curve=np.sin(phase*np.pi)
                aim[:,0]-=1.13*MED[1,0]*curve**.75
                aim[:,1]+=1.59*MED[1,1]*curve
                aim[:,2]+=3.35*MED[1,2]*curve
                aim[:,3]-=.70*MED[1,3]*curve
            q[:,f]+=(gate*gain)[:,None]*(aim-q[:,f])
        np.clip(q,lo,hi,out=q)


def after_relay(contacts):
    """Identify the incoming 2-3-4-5 walk across alternating key heights.
    The retreat and following turn share one plan. A separate voice, hold
    or change of technique makes the continuation ineligible.
    """
    for edge,upper,_,s in relays(contacts):
        notes=contacts[upper]
        i=next(i for i,e in enumerate(notes) if e['a']==edge)
        run=notes[i:i+4]
        if [e['f'] for e in run]!=[2,3,4,5]:continue
        if any(n.get(k) for n in run for k in
               ('rolled','glide','graceAttack','transfer','offset','singleTurn','mixEdges')):continue
        if any(not .18<=e['b']-e['a']<=.24 for e in run):continue
        if any(abs(a['b']-b['a'])>1.e-6 or s*(b['p']-a['p'])<=0
               for a,b in zip(run,run[1:])):continue
        if i+4<len(notes) and notes[i+4]['a']<run[-1]['b']-1.e-6:continue
        if [bool(KEYS[e['p']-21]['b']) for e in run]!=[True,False,True,False]:continue
        if abs(run[1]['p']-run[2]['p'])!=1 or abs(run[3]['p']-run[0]['p'])>7:continue
        run[2]['relayTurn']=edge


def turns(notes,t):
    for e in notes:
        if 'relayTurn' in e and e['a']<t[-1]+.16 and e['b']>t[0]-.14:
            yield e


def steer_weight(notes,t):
    # The old steering force was estimated BEFORE the other wrist
    # withdrew. Fade it out only for a planned relay. All final surface
    # and key checks still run on the resulting pair of animated meshes.
    weight=np.ones(len(t))
    for e in notes:
        if 'relayTurn' in e:
            dt=t-e['relayTurn']
            weight*=1-smooth((dt-.05)/.08)*smooth((.69-dt)/.10)
    return weight


def turn_wrist(wp,root,notes,t,s):
    from rig import axisrot
    for e in turns(notes,t):
        g=smooth((t-e['a']+.16)/.109)*smooth((e['b']+.14-t)/.106)
        wp[:,0]-=g*s*8.
        wp[:,1]+=g*.9
        root=axisrot(np.eye(3)[1],g*s*.186)@root
    return root


def turn_contacts(notes,t,s,target,active):
    for e in turns(notes,t):
        g=smooth((t-e['a']+.13)/.077)*smooth((e['b']+.08-t)/.069)
        target[:,2,0]-=s*g*active[:,2]*2.85
        target[:,3,0]+=s*g*active[:,3]*1.6


def turn_idle(q,notes,t,active):
    from synergy import MED
    for e in turns(notes,t):
        g=smooth((t-e['a']+.108)/.072)*smooth((e['b']+.135-t)/.065)
        for f,offset in ((1,-1.87),(2,-1.87),(3,1.47)):
            q[:,f,3]+=offset*MED[1,3]*g*(1-active[:,f])**2


def coast(w, notes, t):
    """In a relay, the last unloaded sample before the ring's attack can
    nearly coincide with the attack. Continue the sideways travel across
    the whole preceding interval. Keep both supporting samples fixed.
    """
    for e in turns(notes,t):
        i=t.searchsorted(e['a']-1.e-6)
        if i<2 or i>=len(t) or abs(t[i]-e['a'])>1.e-6:continue
        dt=t[i]-t[i-1]
        span=t[i]-t[i-2]
        if dt>=.25*span or t[i-1]<e['a']-e['lead']:continue
        a,b,c=w[i-2:i+1,0]
        if min(a,c)<=b<=max(a,c) and abs(c-b)*span>abs(c-a)*dt:
            w[i-1,0]=c+(a-c)*(dt/span)
