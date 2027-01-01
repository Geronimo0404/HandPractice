"""Resolve physical key occupancy independently from the sounding durations."""

from dataclasses import replace
from itertools import groupby
from planner import KEYS, note_name

MAX_HAND_MM=219


def arrange(notes, mapping, written, bars, warnings, locked=frozenset()):
    def span(ids):
        x = [KEYS[notes[i].pitch - 21]["x"] for i in ids]
        return max(x) - min(x)

    def fits(ids):
        return len(ids) <= 5 and span(ids) <= MAX_HAND_MM

    # An outer note of an explicitly rolled, oversized chord can pass to
    # the other hand if the whole overlap fits both hands without crossing.
    for _, run in groupby(
        sorted(range(len(notes)), key=lambda i: (written[i], notes[i].hand)),
        key=lambda i: (written[i], notes[i].hand),
    ):
        chord = list(run)
        if (
            len(chord) < 2
            or fits(chord)
            or not all(mapping[i]["rolled"] for i in chord)
        ):
            continue
        hand = notes[chord[0]].hand
        outer = (max if hand == "L" else min)(chord, key=lambda i: notes[i].pitch)
        n = notes[outer]
        if n.finger or mapping[outer].get('id') in locked or not fits([i for i in chord if i != outer]):
            continue
        other = [
            i
            for i, y in enumerate(notes)
            if y.hand != hand and y.start < n.end and y.end > n.start
        ]
        if not other or not fits(other + [outer]):
            continue
        if any(
            (notes[i].pitch - n.pitch) * (1 if hand == "L" else -1) <= 0 for i in other
        ):
            continue
        new = "R" if hand == "L" else "L"
        notes[outer] = replace(n, hand=new)
        mapping[outer]["staffHand"] = hand
        warnings.append(
            [
                n.start,
                note_name(n.pitch)
                + " · 超跨度琶音由"
                + ("右" if new == "R" else "左")
                + "手接奏，保留原谱表",
            ]
        )
    # When a second voice continues the accompaniment across a staff,
    # move its complete contiguous phrase within the bar, not single notes.
    by_bar = {}
    for i, m in enumerate(mapping):
        by_bar.setdefault(m["bar"], []).append(i)
    for ids in by_bar.values():
        for hand, other, sign in [("R", "L", 1), ("L", "R", -1)]:
            voices = {mapping[i]["voice"] for i in ids if notes[i].hand == hand}
            if len(voices) < 2:
                continue
            for voice in sorted(voices):
                phrase = [
                    i
                    for i in ids
                    if notes[i].hand == hand and mapping[i]["voice"] == voice
                ]
                if not phrase or any(
                    notes[i].finger or mapping[i].get("id") in locked or "staffHand" in mapping[i] for i in phrase
                ):
                    continue
                begin = min(notes[i].start for i in phrase)
                end = max(notes[i].end for i in phrase)
                window = [
                    i for i, n in enumerate(notes) if n.end > begin and n.start < end
                ]
                if not any(
                    n.hand == other and n.end >= begin - 0.15 and n.start < end
                    for n in notes
                ):
                    continue
                need = False
                safe = True
                for t in sorted(
                    {begin}
                    | {notes[i].start for i in window if notes[i].start >= begin}
                ):
                    sounding = [i for i in window if notes[i].start <= t < notes[i].end]
                    moving = [i for i in sounding if i in phrase]
                    if not moving:
                        continue
                    stay = [
                        i for i in sounding if notes[i].hand == hand and i not in moving
                    ]
                    dest = [i for i in sounding if notes[i].hand == other] + moving
                    if not fits(moving + stay):
                        need = True
                    if not fits(dest) or (
                        stay
                        and (
                            not fits(stay)
                            or max(sign * notes[i].pitch for i in dest)
                            >= min(sign * notes[i].pitch for i in stay)
                        )
                    ):
                        safe = False
                        break
                if safe and need:
                    for i in phrase:
                        notes[i] = replace(notes[i], hand=other)
                        mapping[i]["staffHand"] = hand
                    warnings.append(
                        [
                            begin,
                            "声部 "
                            + voice
                            + " 在本小节改由"
                            + ("左" if other == "L" else "右")
                            + "手接奏，保留原谱表",
                        ]
                    )
    for hand, label in [("R", "右手"), ("L", "左手")]:
        held = []
        for t, attack in groupby(
            (i for i, n in enumerate(notes) if n.hand == hand),
            key=lambda i: notes[i].start,
        ):
            group = list(attack)
            # Some exports omit roll marks. A new voice can re-strike
            # several notes from a still ringing chord. Only release the
            # old chord when two or more of its keys are actually re-used.
            struck = {notes[j].pitch for j in group}
            reused = {}
            for i in held:
                if (
                    notes[i].pitch in struck
                    and abs(notes[i].end - t) < 1e-6
                    and mapping[i]["voice"] not in {mapping[j]["voice"] for j in group}
                ):
                    reused.setdefault((written[i], mapping[i]["voice"]), set()).add(
                        notes[i].pitch
                    )
            held = [i for i in held if notes[i].end > t + 1e-6]
            ids = held + group
            bar = bars[mapping[group[0]]["bar"]][0] + 1
            if not fits(ids):
                # First try lifting only the previous rolled chord (or the preceding
                # group before a grace attack). Never partition a simultaneous attack.
                starts = {written[i] for i in group}
                candidates = [
                    i
                    for i in held
                    if written[i] not in starts
                    and (
                        len(reused.get((written[i], mapping[i]["voice"]), ())) >= 2
                        or mapping[i]["rolled"]
                        or any(mapping[j]["graceAttack"] for j in group)
                    )
                ]
                keep = [i for i in ids if i not in candidates]
                if candidates and fits(keep):
                    lift = candidates
                elif fits(group) and all(mapping[i]["rolled"] for i in ids):
                    lift = []
                    for i in held:
                        if fits([k for k in ids if k not in lift]):
                            break
                        lift.append(i)
                else:
                    lift = []
                if not lift or any(t - notes[i].start < 0.026 for i in lift):
                    names = "、".join(note_name(notes[i].pitch) for i in ids)
                    reason = []
                    if len(ids) > 5:
                        reason.append(f"{len(ids)} 个键同时占用")
                    if span(ids) > MAX_HAND_MM:
                        reason.append(f"跨度 {span(ids):.0f} mm 超过模型上限 {MAX_HAND_MM} mm")
                    raise ValueError(
                        f"选段第 {bar} 小节 · {t:.2f}s {label} "
                        + "，".join(reason)
                        + "（"
                        + names
                        + "，含持音）。请核对声部与分手。"
                    )
                for i in lift:
                    n = notes[i]
                    notes[i] = replace(
                        n,
                        end=max(n.start + 0.026, t - min(0.085, (t - n.start) * 0.33)),
                    )
                    mapping[i]["soundEnd"] = n.end
                warnings.append(
                    [
                        t,
                        label
                        + "换位提前离键，声音按原演奏时值保留 · "
                        + "、".join(note_name(notes[i].pitch) for i in lift),
                    ]
                )
                ids = [i for i in ids if i not in lift]
            fixed = [notes[i].finger for i in ids if notes[i].finger]
            if len(fixed) != len(set(fixed)):
                raise ValueError(f"选段第 {bar} 小节 · {t:.2f}s {label}原谱指法冲突")
            held = ids


def approach(groups, hand, plan, notes):
    """A one-hand run into an occupied register should finish thumb-side.
    Enumerate monotone four-note alternatives only on free, unmarked runs.
    Preserve upstream results outside that phrase, including the next grip.
    """
    from itertools import combinations
    s=1 if hand=="L" else -1
    other=[n for n in notes if n.hand!=hand]
    if not other:return
    used=set()
    for end in range(3,len(groups)):
        seq=groups[end-3:end+1]
        if any(len(g)!=1 for _,g in seq):continue
        line=[g[0] for _,g in seq]
        if any(id(n) in used or n.gliss or n.finger or not plan.get(id(n)) for n in line):continue
        a,z=line[0],line[-1]
        if z.start-a.start>2 or z.start-a.start<.32:continue
        if any(n.end>a.start+.0001 for _,g in groups[:end-3] for n in g):continue
        if any(x.end>y.start+.0001 or y.start-x.end>.12 for x,y in zip(line,line[1:])):continue
        if end+1<len(groups) and groups[end+1][0]<z.end-.0001:continue
        dx=[s*(KEYS[y.pitch-21]['x']-KEYS[x.pitch-21]['x']) for x,y in zip(line,line[1:])]
        if min(dx)<=0 or sum(dx)>219 or z.is_black:continue
        held=[n for n in other if n.start<=z.start-.06 and n.end>z.start+.08]
        if len(held)<2 or min(s*(n.pitch-z.pitch) for n in held) not in (1,2):continue
        fs=[plan[id(n)] for n in line]
        if fs[-1]==1 or fs[-2]>fs[-1]:continue
        before=groups[end-4][1] if end>=4 else []
        after=groups[end+1][1] if end+1<len(groups) else []
        if any(plan.get(id(n))==1 and n.start-z.end<.08 for n in after):continue
        options=[]
        from fingering import MAX_SPAN
        # Comfortable adjacent distances, measured in keyboard mm.
        for combo in combinations((5,4,3,2),3):
            fingers=combo+(1,)
            if any(plan.get(id(n))==fingers[0] and a.start-n.end<.08 for n in before):continue
            nominal=[sum((0,0,58,36,30,34)[i] for i in range(y+1,x+1))
                     for x,y in zip(fingers,fingers[1:])]
            if any(u>23.5*MAX_SPAN[(y,x)]+6 for u,x,y in zip(dx,fingers,fingers[1:])):continue
            loss=sum(((u-v)/v)**2 for u,v in zip(dx,nominal))
            options.append((loss,fingers))
        if not options:continue
        for n,f in zip(line,min(options)[1]):
            plan[id(n)]=f
            used.add(id(n))
