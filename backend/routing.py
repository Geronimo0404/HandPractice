"""Search short two-hand phrase redistributions before per-hand fingering.
All times are in score seconds. No event is split, shortened, or transposed.
"""
from collections import Counter
from functools import lru_cache
from itertools import combinations, groupby
from dataclasses import replace
import math
from planner import KEYS
from fingering import BASE_MAX_SPAN

def x(p):
    return KEYS[p-21]['x']

@lru_cache(None)
def envelope(hand):
    # Lateral reach at a relaxed wrist. Use the extracted skeleton, not
    # the screen-space scale. Leave room for vertical and depth components.
    from rig import Rig
    rig=Rig(hand)
    return [(float(rig.sign*b[0]),float(length.sum())) for b,length in zip(rig.b[:,0],rig.length)]

@lru_cache(4096)
def grip(hand,pitches):
    if len(pitches)>5:return math.inf
    if len(pitches)<2:return 0.
    side=1 if hand=='R' else -1
    keys=sorted(side*x(p) for p in pitches)
    joints=envelope(hand)
    best=math.inf
    for comb in combinations(range(5),len(keys)):
        cost=0.
        for i,j in combinations(range(len(keys)),2):
            l,r=comb[i],comb[j]
            limits=23.5*BASE_MAX_SPAN[l+1,r+1]+3
            available=joints[r][0]-joints[l][0]+.80*(joints[l][1]+joints[r][1])
            ratio=(keys[j]-keys[i])/min(limits,available)
            if ratio>1:break
            cost+=40*max(0,ratio-.55)**2
        else:best=min(best,cost)
    return best

def route(notes,meta,protected,warnings):
    if not notes or len({n.hand for n in notes})<2:return
    ids=sorted(range(len(notes)),key=lambda i:notes[i].start)
    source=Counter(m['id'] for m in meta)
    fixed={i for i,n in enumerate(notes) if n.finger or n.gliss or meta[i]['id'] is None
           or meta[i]['id'] in protected or meta[i].get('staffHand') or meta[i].get('rolled')
           or meta[i].get('graceAttack') or source[meta[i]['id']]>1}
    groups=[(a,list(g)) for a,g in groupby(ids,key=lambda i:notes[i].start)]
    # A conflict lasts as long as the two lines overlap, including notes
    # sounding across a barline. Also find unloaded hands returning from
    # a long excursion when the other hand is available for the summit.
    live=[]; runs=[]; leaps=[]
    prev={}
    for k,(a,on) in enumerate(groups):
        live=[i for i in live if notes[i].end>a+1e-6]+on
        l=[notes[i].pitch for i in live if notes[i].hand=='L']
        r=[notes[i].pitch for i in live if notes[i].hand=='R']
        if l and r and max(l)>min(r):
            if runs and a-groups[runs[-1][1]][0]<=.34:runs[-1][1]=k
            else:runs.append([k,k])
        for h,s in [('L',1),('R',-1)]:
            row=[i for i in on if notes[i].hand==h]
            if not row:continue
            center=sum(x(notes[i].pitch) for i in row)/len(row)
            if h in prev:
                j,last,end=prev[h]
                if (last-center)*s>300 and a-end<.16:
                    leaps.append([j,j])
            prev[h]=k,center,max(notes[i].end for i in row)
    for start,stop in sorted(runs+leaps):
        if stop-start>24 or groups[stop][0]-groups[start][0]>2.4:continue
        # Offer several phrase boundaries, never divide a sounding note.
        begin=max(0,start-6)
        while groups[start][0]-groups[begin][0]>.86:begin+=1
        end=min(len(groups)-1,stop+2)
        low=groups[begin][0]-.65
        high=max(notes[i].end for _,g in groups[begin:end+1] for i in g)+.55
        if high-low>7:continue
        window=[i for i in ids if notes[i].start<high and notes[i].end>low]
        if len(window)>130:continue
        frames=[];live=[]
        for t,on in groupby(window,key=lambda i:notes[i].start):
            on=list(on);live=[i for i in live if notes[i].end>t+1e-6]+on
            frames.append((t,on,live))
        def loss(swap):
            hand={i:notes[i].hand if i not in swap else ('L' if notes[i].hand=='R' else 'R') for i in window}
            score=17*len(swap)
            last={};line={};order=False
            for t,on,live in frames:
                rows={'L':[],'R':[]}
                for i in live:rows[hand[i]].append(notes[i].pitch)
                # Do not crowd the moving line onto a hand already holding
                # the accompaniment while its partner is free.
                if len(live)>=2 and not all(rows.values()) and len({notes[i].hand for i in live})==2:
                    score+=100 if len(live)>=3 else 23
                for h in 'LR':
                    if len(rows[h])>=3:score+=32*(len(rows[h])-2)
                if rows['L'] and rows['R']:
                    dx=x(max(rows['L']))-x(min(rows['R']))
                    if dx>0:score+=55+dx
                    else:score+=1.6*max(0.,60.+dx)
                    if (dx>0)!=order:score+=68
                    order=dx>0
                for i in on:
                    lane=(notes[i].hand,meta[i]['voice'])
                    if lane in line and line[lane]!=hand[i]:score+=32
                    line[lane]=hand[i]
                for h in {hand[i] for i in on}:
                    ps=tuple(sorted(rows[h]))
                    cost=grip(h,ps)
                    if not math.isfinite(cost):
                        if any(i in swap for i in live):return math.inf
                        cost=120.
                    score+=cost
                    # A palm can remain still while adjacent fingers play.
                    # Charge motion of the feasible wrist interval and
                    # penalise a short outward move immediately reversed.
                    margin=max(4,49-(x(ps[-1])-x(ps[0]))*.32)
                    center=.5*(x(ps[-1])+x(ps[0]))
                    if h in last:
                        old,when,d=last[h]
                        pos=min(center+margin,max(center-margin,old))
                        jump=pos-old
                        score+=abs(jump)+max(0,abs(jump)-600*max(.06,t-when))*.95
                        if jump*d<0 and t-when<.5:score+=.7*min(abs(jump),abs(d))
                        last[h]=(pos,t,jump if abs(jump)>1 else d)
                    else:last[h]=(center,t,0)
            return score
        initial=loss(set());best=initial-65;choice=None;seen=set()
        for left in range(begin,start+1):
            for right in range(stop,end+1):
                section=[i for _,g in groups[left:right+1] for i in g]
                for split in sorted({notes[i].pitch for i in section}|{20}):
                    swap=frozenset(i for i in section if (notes[i].pitch<=split)!=(notes[i].hand=='L'))
                    if not swap or swap in seen or swap&fixed:continue
                    seen.add(swap)
                    if len(swap)<2 or len(swap)>22:continue
                    if not any(start<=k<=stop and swap.intersection(groups[k][1]) for k in range(left,right+1)):continue
                    cost=loss(swap)
                    if cost<best:
                        best,choice=cost,swap
        if not choice:continue
        for i in sorted(choice):
            h=notes[i].hand
            meta[i].update(staffHand=h,rerouted=True)
            notes[i]=replace(notes[i],hand='L' if h=='R' else 'R')
        fixed.update(choice)
        warnings.append([min(notes[i].start for i in choice),f'乐句分手调整 · {len(choice)} 音，保留谱表与发声时值'])

def reserve(notes, meta):
    """Reserve loaded fingers across an entire connected overlap component.
    Only constrain a passage where a new hand allocation touches a sustain.
    States are assignments to still-depressed keys at an attack, plus
    the preceding attack to price repeated strokes. The ordinary planner
    still solves isolated runs, turns and articulations.
    """
    for h in 'LR':
        side=1 if h=='R' else -1
        seq=sorted((i for i,n in enumerate(notes) if n.hand==h),key=lambda i:notes[i].start)
        chunks=[]
        end=-1
        for i in seq:
            if notes[i].start>=end-1e-6:chunks.append([])
            chunks[-1].append(i)
            end=max(end,notes[i].end)
        for ids in chunks:
            if len(ids)>96 or not any(meta[i].get('rerouted') for i in ids):continue
            if not any(notes[i].end-notes[i].start>.35 for i in ids):continue
            # An ordinary block chord does not need reservations.
            if len({notes[i].start for i in ids})<2:continue
            if any(meta[i].get('rolled') or meta[i].get('graceAttack') or notes[i].gliss for i in ids):continue
            states=[(0.,{},None)]
            for t,g in groupby(ids,key=lambda i:notes[i].start):
                on=sorted(g,key=lambda i:side*notes[i].pitch)
                candidates={}
                for cost,history,prev in states:
                    held={i:f for i,f in history.items() if notes[i].end>t+1e-6}
                    for combo in combinations(sorted(set(range(1,6))-set(held.values())),len(on)):
                        if any(notes[i].finger and notes[i].finger!=f for i,f in zip(on,combo)):continue
                        gripmap={**held,**dict(zip(on,combo))}
                        line=sorted(gripmap,key=lambda i:side*notes[i].pitch)
                        val=cost
                        for i,j in combinations(line,2):
                            f,k=gripmap[i],gripmap[j]
                            if f>=k:break
                            gap=abs(x(notes[i].pitch)-x(notes[j].pitch))
                            ratio=gap/(23.5*BASE_MAX_SPAN[f,k]+3)
                            if ratio>1:break
                            val+=3*ratio**3+.26*abs(k-f-gap/27)
                        else:
                            for i,f in zip(on,combo):
                                if notes[i].is_black and f in (1,5):val+=.6
                                if prev is not None and len(on)==1:
                                    gap=side*(x(notes[i].pitch)-x(notes[prev].pitch))
                                    df=f-history[prev]
                                    val+=.12*abs(df-gap/26)+2*(df*gap<0)+4*(df==0 and gap!=0)
                            key=tuple(sorted(gripmap.items()))
                            if key not in candidates or candidates[key][0]>val:
                                candidates[key]=(val,{**history,**gripmap},on[-1])
                states=sorted(candidates.values(),key=lambda s:s[0])[:64]
                if not states:break
            if states:
                for i,f in states[0][1].items():
                    if not notes[i].finger:
                        notes[i]=replace(notes[i],finger=f)


def check_reservations(events):
    """A transfer may not steal an occupied finger from a held line."""
    if not any(e.get("rerouted") for e in events):return
    held={'L':[],'R':[]}
    for e in events:
        t=e['a'];h=e['h']
        held[h]=[a for a in held[h] if a['b']>t+.00001]
        for a in held[h]:
            if (e.get("rerouted") or a.get("rerouted")) and a['release']<=t+1e-6 and a['p']!=e['p']:
                raise ValueError(f"{t:.3f}s 换手占用了持音")
        held[h].append(e)
