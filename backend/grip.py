"""Local ergonomics for ordinary attacks. Units are key widths, seconds, mm.
Use the existing hand profile as a prior, never as a test of human ability.
"""
from itertools import combinations
from bisect import bisect_left
from planner import KEYS, P


def balance(groups, hand, plan, meta, score=()):
    from fingering import MAX_SPAN, comfy, _OFF, travel_time
    sign=1 if hand=='R' else -1
    line=sorted((n for _,notes in groups for n in notes),key=lambda n:n.start)
    starts=[n.start for n in line]
    other=sorted((n for n in score if n.hand!=hand),key=lambda n:n.start)
    opposing=[n.start for n in other]
    longest=max((n.duration for n in other),default=0.)

    if not starts:return
    def special(n):
        m=meta.get(id(n),{})
        return n.gliss or any(m.get(k) for k in ('rolled','glide','graceAttack'))
    def x(n):return sign*KEYS[n.pitch-21]['x']/P
    def get(n):return plan.get(id(n))
    def load(ns,fs):
        total=0.
        for i,j in combinations(range(len(fs)),2):
            a,b=fs[i],fs[j]
            d=x(ns[j])-x(ns[i])
            if a>=b or d<=0 or d>MAX_SPAN[a,b]:return float('inf')
            if j!=i+1:continue
            # Reserve lateral travel in proportion to the remaining reach.
            natural=_OFF[b]-_OFF[a]
            excess=max(0.,comfy(d,a,b)-natural)
            cost=excess/max(.25,MAX_SPAN[a,b]-natural)
            total+=cost**2 + max(0.,natural-d)**2 / max(1.,natural**2)
        return total
    # A reattack while another digit holds cannot borrow that digit's
    # wrist motion. Evaluate both sides of that exchange together.
    i=0
    active=[]
    last={}
    horizon=travel_time(52)  # full keyboard, not a tempo cutoff
    def conflicts(u,v):
        # Even after releasing at the earliest supported instant, could
        # the finger arrive? Apply only to new assignments. Never shorten
        # a hold here, or reject an entire score on this lower bound.
        need=travel_time(x(v)-x(u))
        return v.start < u.start+min(u.duration,.035)+need-1.e-6
    while i<len(line):
        a=starts[i]
        j=bisect_left(starts,a+1e-6,i)
        chord=sorted(line[i:j],key=x)
        old=tuple(map(get,chord))
        for u in active:
            if u.end<=a+1.e-6:last[get(u)]=u
        active=[n for n in active if n.end>a+1.e-6]
        anchored=bool(active)
        active.extend(chord)
        i=j
        if anchored or len(chord) not in (2,3,4) or not all(old) or any(map(special,chord)):continue
        if not all(l<r for l,r in zip(old,old[1:])):continue
        stop=max(n.end for n in chord)
        follow=line[j:bisect_left(starts,stop-1.e-6,j)]
        if any(special(n) or not get(n) for n in follow):continue
        # Preserve the beam when there is independent voice movement.
        at={n.pitch:k for k,n in enumerate(chord)}
        if len(at)!=len(chord) or any(n.pitch not in at or abs(chord[at[n.pitch]].end-n.start)>1e-6 for n in follow):continue
        repeats=[(at[n.pitch],get(n)) for n in follow]
        # Reserve a lane for the opposite voice while this grip is fixed.
        # Search unlocked assignments before invoking the trajectory solver.
        # The estimate is in hand coordinates. An intentional crossing or
        # an unoccupied gap is left to the joint travel planner.
        left=bisect_left(opposing,a-longest)
        right=bisect_left(opposing,stop-1.e-6)
        edge=max((x(n) for n in other[left:right] if n.end>a+1e-6),default=-1.e4)
        inner=x(chord[0])
        def obstruction(fs):
            if edge>=inner:return 0.
            # Estimate the wrist from each assigned key and neutral lane.
            # The neutral thumb-to-middle distance leaves room for the
            # relaxed inner edge, including a silent thumb.
            centre=sum(x(u)-_OFF[f]+_OFF[3] for u,f in zip(chord,fs))/len(fs)
            return max(0.,edge+_OFF[3]-centre)**2
        def effort(fs):
            return load(chord,fs)+obstruction(fs)+sum(1. for k,f in repeats if fs[k]!=f)
        score=effort(old)
        # Only reconsider stressed long-finger pairs and competing pads.
        if not obstruction(old) and not any(old[k]!=f for k,f in repeats) and not any(
            l>1 and comfy(x(v)-x(u),l,r)>1.5*(_OFF[r]-_OFF[l])
            for l,r,u,v in zip(old,old[1:],chord,chord[1:])):continue
        next_by_digit={}
        for u in line[j:bisect_left(starts,stop+horizon,j)]:
            next_by_digit.setdefault(get(u),u)
        best=old
        for fs in combinations(range(1,6),len(old)):
            if fs==old or any(n.finger and n.finger!=f for n,f in zip(chord,fs)):continue
            if any(any(fs[k]==get(n) and u.end>n.start+1e-6 for k,u in enumerate(chord)) for n in follow):continue
            if any(any((fs[k]-get(n))*(x(u)-x(n))<=0 and u.end>n.start+1e-6 for k,u in enumerate(chord)) for n in follow):continue
            changed=[k for k,f in enumerate(fs) if f!=old[k]]
            if any((fs[k] in last and conflicts(last[fs[k]],chord[k])) or
                   (fs[k] in next_by_digit and conflicts(chord[k],next_by_digit[fs[k]]))
                   for k in changed):continue
            # Bounded local search: prefer few changes and keep hand travel small.
            cost=effort(fs)+sum((1+abs(old[k]-fs[k])**2)/25 for k in changed)
            if cost<score:
                best,score=fs,cost
        for n,f in zip(chord,best):plan[id(n)]=f
