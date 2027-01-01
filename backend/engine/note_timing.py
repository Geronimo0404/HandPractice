"""Performed attacks and audio releases, in the same 480 PPQ as the score.

Only the MuseScore import path uses the per-mille gate profile. A grace
group consumes time once per chord, not once per note in that chord.
"""
from fractions import Fraction
from collections import defaultdict
from bisect import bisect_right


def fermatas(raw,tempos,ppq):
    spans={}
    for q,_,n in raw:
        factor=n.playback.get('fermata',1)
        if 1<factor<=8 and n.dur>0:
            spans[q]=max(spans.get(q,(1,0)),(factor,n.dur))
    if not spans:return tempos
    # Represent the hold in the shared tempo map. Same printed sign on
    # multiple staves is one hold. Never overwrite a later tempo mark.
    points=dict(tempos)
    starts=sorted(points)
    for q,(factor,dur) in sorted(spans.items()):
        i=bisect_right(starts,q)
        base=tempos[i-1][1]
        stop=q+dur-Fraction(1,ppq)
        if stop<=q or base/factor<15:continue
        points[q]=base/factor
        if i==len(starts) or starts[i]>stop:
            points.setdefault(stop,base)
    return sorted(points.items())


def grace_windows(raw,tm,tick,default_seconds):
    pending=defaultdict(list)
    prior={}
    trim={}
    result={}
    for q,k,n in raw:
        lane=n.part,n.staff,n.voice
        if n.grace:
            pending[k,lane,q].append(n)
            continue
        span=tick(q+n.dur)-tick(q)
        group=pending.pop((k,lane,q),[])
        if group:
            head=group[0].playback
            count=max(g.rank for g in group)
            a=tick(q)
            prev,prev_chord,prev_end=prior.get(lane,(span,None,None))
            lead=tm.ticks_for(q,default_seconds)*count
            delay=0
            if 'following' in head:
                delay=round(span*head['following']/100)
            elif 'previous' in head:
                lead=round(prev*head['previous']/100)
            elif head.get('muse'):
                width=head.get('width',240)
                if head.get('slash'):
                    lead=min(prev//2,width)
                else:
                    delay=span*min(500,width*1000//max(1,span))//1000
            # At the beginning of a piece no negative attack is possible.
            # Spread the group rather than stacking every grace at tick 0.
            if not delay and a<count:delay=min(lead,span//2)
            if delay and span>count:
                size=max(count,min(delay,span-1))
                start=a
                result[k,n.chord]=(size,span)
            else:
                size=min(a,max(count,lead))
                start=a-size
            if not delay and prev_end==a and prev and (head.get('slash') or 'previous' in head):
                trim[prev_chord]=min(999,size*1000//prev)
            for g in group:
                i=count-g.rank
                result[k,g.chord]=(start+size*i//count,start+size*(i+1)//count)
        prior[lane]=(span,(k,n.chord),tick(q+n.dur))
    return result,trim


def gated(span,gate,units=1000):
    # Truncation happens twice in the MIDI exporter, first in thousandths
    # of the parent note, then in ticks. The final note-off is exclusive.
    return span*(units*gate//100)//1000


def note_off(n,start,span,delay=0,trim=0):
    if n.trem:return None
    if not 0<n.playback.get('gate',0)<=100:
        # Explicit MusicXML steal-time-previous also shortens a plain
        # note in a file without an instrument gate profile.
        if trim:return start+max(1,span-span*trim//1000-delay)
        return None
    gate=n.playback['gate']
    units=1000-trim
    if delay:
        units-= (delay*1000+span-1)//span
    return start+max(1,gated(span,gate,units)-1)


def ornaments(x,o,Played,ppq):
    """Common signs with a measured thirty-second pulse. Retain a
    specifically marked trill start, accidental or neighbour pitch."""
    m,hi,lo=x.pitch,o.upper,o.lower
    span=x.end-x.start
    if o.kind=='trill':
        first={'upper':hi,'below':lo}.get(o.start,m)
        pair=[first,m if first!=m else hi]
        pulse=min(ppq//8,span//4)
        if not pulse:return
        pairs=max(1,span//(2*pulse))
        if pairs>2100:raise ValueError("装饰音超出演奏事件上限")
        seq=pair*pairs
    elif o.kind in ('mordent','inverted-mordent'):
        seq=[m,lo if o.kind=='mordent' else hi]*(2 if o.long else 1)+[m]
    elif o.kind in ('turn','inverted-turn'):
        seq=[hi,m,lo,m] if o.kind=='turn' else [lo,m,hi,m]
    else:return
    pulse=min(ppq//8,span//len(seq))
    if not pulse:return
    gate=x.source.playback.get('gate',95)
    out=[]
    for i,pitch in enumerate(seq):
        start=(i*pulse*1000//span)*span//1000
        length=span-i*pulse if i==len(seq)-1 else pulse
        end=((i+1)*pulse*1000//span)*span//1000 if i+1<len(seq) else span
        if end<=start:return
        attack=Played(x.start+start,x.start+end,pitch,x.vel,x.hand,
                      x.finger if pitch==m else o.finger,x.voice,x.part)
        if not i and pitch==m:attack.source=x.source
        attack.subattack=True
        attack.audio_off=attack.start+max(1,gated(span,gate,length*1000//span)-1)
        out.append(attack)
    return out


def reattack(prev,x):
    # Repeated key while another voice still sounds it. End the old
    # envelope at the new attack and carry only the remaining duration.
    if prev.audio_off is not None and prev.audio_off>x.start:
        x.audio_off=max(prev.audio_off,x.audio_off or x.end)
        prev.audio_off=x.start
