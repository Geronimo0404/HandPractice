"""MusicXML source -> clock, printed annotations and linked performance events."""

from motion import *
from dataclasses import replace
from collections import defaultdict
import io, zipfile, xml.etree.ElementTree as ET


def require(test, msg):
    if not test:
        raise ValueError(msg)


def unpack(data):
    require(len(data) < 24_000_000, "文件超过 24 MB")
    if data.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            require(
                sum(f.file_size for f in z.infolist()) < 24_000_000,
                "解压内容超过 24 MB",
            )
            scores = [
                f for f in z.namelist() if f.lower().endswith(".mscx") and "/" not in f
            ]
            if len(scores) == 1:
                from mscz import convert

                return unpack(convert(z.read(scores[0]), scores[0][:-5]))
            name = next(
                e.get("full-path")
                for e in ET.fromstring(z.read("META-INF/container.xml")).iter()
                if e.tag.split("}")[-1] == "rootfile"
            )
            data = z.read(name)
    require(
        len(data) < 24_000_000 and b"<!ENTITY" not in data.upper(),
        "不支持自定义实体或过大的 XML",
    )
    root = ET.fromstring(data)
    for e in root.iter():
        e.tag = e.tag.split("}")[-1]
    require(
        root.tag == "score-partwise" and len(root.findall("part")) == 1,
        "请选择单个钢琴 part 的 score-partwise 乐谱，可含两个谱表和多个声部。",
    )
    require(
        not any(
            e.tag
            in ("unpitched", "image", "link", "script", "iframe", "object", "embed")
            for e in root.iter()
        ),
        "不支持无音高音符或外部资源",
    )
    return root


def compile_score(data, changes=None, deferred=False, progress=lambda *a:None):
    root = unpack(data)
    changes = changes or {}
    require(len(root.findall("part/measure")) <= 500, "小节数量超出范围")
    require(
        not root.findall(".//repeat")
        and not root.findall(".//ending")
        and not any(
            set(x.attrib) & {"dacapo", "dalsegno", "tocoda", "fine"}
            for x in root.iter("sound")
        ),
        "请先在制谱软件中展开反复、跳转与不同房子，避免循环定位错误。",
    )
    nodes = []
    orig = []
    edited_hands={}
    staffs = set()
    warnings = []
    for n in root.findall("./part/measure/note"):
        if n.find("pitch") is None:
            continue
        require(
            n.findtext("pitch/step", "").strip() in list("CDEFGAB")
            and n.findtext("pitch/octave", "").strip().isdigit(),
            "音高标记缺失",
        )
        require(
            n.findtext("pitch/alter", "0")
            in ("0", "1", "-1", "2", "-2", "0.0", "1.0", "-1.0"),
            "不支持微分音",
        )
        staff = n.findtext("staff", "1")
        staffs.add(staff)
        require(staff in ("1", "2"), "仅支持一或两个谱表")
        f = next(
            (
                f
                for f in n.findall("notations/technical/fingering")
                if f.get("alternate") != "yes" and f.get("substitution") != "yes"
            ),
            None,
        )
        orig.append(f.text if f is not None else "")
        new = changes.get(str(len(nodes)))
        if isinstance(new,dict):
            require(new.get('hand') in ('L','R'),"编辑的手别无效")
            edited_hands[len(nodes)]=new['hand']
            new=new.get('finger')
        if new is not None:
            require(str(new) in list("12345"), "指号必须是 1 到 5")
            setfinger(n, new)
        if n.find("notations/tied") is not None and n.find("tie") is None:
            for tie in n.findall("notations/tied"):
                ET.SubElement(n, "tie", type=tie.get("type", "stop"))
        nodes.append(n)
    require(nodes, "没有读到带音高的音符")
    require(len(nodes) <= (3200 if deferred else 1600), f"所选区间有 {len(nodes)} 个音符，请缩小选段")
    # MusicXML permits voice numbers reused across staves. Preserve the source voice numbers separately.
    xml = ET.tostring(root, encoding="utf-8")
    data_text = ET.tostring(unpack(data), encoding="unicode")
    working = ET.fromstring(xml)
    for n in working.findall("./part/measure/note"):
        staff = n.findtext("staff", "1")
        voice = n.find("voice")
        if voice is None:
            voice = ET.SubElement(n, "voice")
        voice.text = staff + ":" + (voice.text or "1")
    score = musicxml.read(ET.tostring(working, encoding="utf-8"))
    part = score["parts"][0]
    src = [n for m in part for n in m.notes]
    require(
        len(src) == len(nodes), "源谱含静音、越界或未支持的音符，未省略这些音继续播放。"
    )
    muse=any((el.text or "").strip().startswith("MuseScore") for el in
             root.findall("identification/encoding/software"))
    marks = performance_marks(nodes,src,part if muse else None)
    if muse:
        if hasattr(data,"links"):
            for n,linked in zip(src,data.links,strict=True):
                n.playback["linked"]=linked
        for el,n,art in zip(nodes,src,marks):
            n.playback['muse']=True
            if el.find('notations/fermata') is not None:
                stretch=el.findtext("play/other-play[@type='HandPractice:fermata']","2")
                n.playback["fermata"]=musicxml._float(stretch) or 2
            # A played arpeggio takes priority over a simultaneous trill
            # in this exporter. Preserve both symbols in the score.
            if n.arp:
                n.orn=None
                n.playback.setdefault("roll_scale",1000)
            if "strong-accent" in art or "accent" in art:
                n.playback.setdefault("gain",120)
            base=100 if n.playback.get("linked") else n.playback.get("base_gate",95)
            gate = (33 if "staccatissimo" in art else
                    50 if "staccato" in art or "detached-legato" in art else
                    67 if "strong-accent" in art else 100)
            n.playback["gate"]=min(base,n.playback.get("gate",gate))
    if hasattr(data, "expression"):
        score["excerpt_expression"] = data.expression
    order = musicxml.play(score)
    perf = order["notes"]
    bars = score["bars"]
    require(len(perf) > 0 and len(perf) <= (4200 if deferred else 2400), "演奏事件为空或超出演奏事件上限")
    tempo = order["tempos"]
    start = 0
    segments = []
    for i, (tick, bpm) in enumerate(tempo):
        if i:
            start += (tick - tempo[i - 1][0]) / 480 * 60 / tempo[i - 1][1]
        segments.append([tick, float(start), float(60 / bpm / 480)])

    def seconds(t):
        a, b, r = segments[bisect.bisect_right(tempo, (t, math.inf)) - 1]
        return b + (t - a) * r

    end = seconds(order["end"])
    require(0 < end <= (480 if deferred else 180), "超出演奏时长上限，请选择较短的乐段")
    require(len(bars) and all(b > a for _, a, b in bars), "存在空小节，无法确定时间线")
    byid = {id(n): i for i, n in enumerate(src)}
    lookup = {}
    raw = []
    times = [a for i, a, b in bars]
    for m, (idx, a, b) in enumerate(bars):
        for n in part[idx].notes:
            sid = byid[id(n)]
            pos = a + round(n.start * 480)
            lookup[(pos, n.pitch, n.voice)] = sid
            raw.append(
                dict(
                    id=sid,
                    bar=m,
                    p=n.pitch,
                    tick=pos,
                    end=pos + round(n.dur * 480),
                    staff=n.staff,
                    voice=n.voice.split(":", 1)[1],
                    given=orig[sid],
                    tie=n.tie_stop,
                )
            )
    notes = []
    mapping = []
    for e in perf:
        h = (
            ("R" if e.voice.startswith("1:") else "L")
            if len(staffs) > 1 or "2" in staffs
            else e.hand
        )
        require(21 <= e.pitch <= 108, "音高超出 88 键范围")
        a, b = seconds(e.start), seconds(e.end)
        require(b - a >= 0.026 or (e.subattack and b>a), "存在不足 26 ms 的音符，无法可靠演示")
        n = Note(e.pitch, a, b, e.vel, 0, h, e.finger)
        notes.append(n)
        sid = (byid[id(e.source)] if e.source is not None else
               lookup.get((e.written,e.pitch,e.voice)))
        mapping.append(
            dict(
                id=sid,
                bar=bisect.bisect_right(times, e.start) - 1,
                tick=e.start,
                voice=e.voice.split(":")[-1],
                given=e.finger,
                rolled=sid is not None and bool(src[sid].arp),
                graceAttack=e.is_grace,
                **({"ornamentAttack":True} if e.subattack else {}),
            )
        )
    articulate(notes,mapping,src,marks)
    from reach import arrange,MAX_HAND_MM

    from routing import route,reserve,check_reservations
    # Protect explicit hand directions, ties and techniques. A marked
    # division is preferable to silently changing a pianist's choice.
    import re
    locked=set()
    marked={}
    for idx,n in enumerate(nodes):
        if n.find("tie") is not None or n.find("notations/glissando") is not None or n.find("notations/slide") is not None:
            locked.add(idx)
        for tech in n.findall("notations/technical/other-technical"):
            if tech.text in ("HandPractice:L","HandPractice:R"):
                marked[idx]=tech.text[-1]
    marked.update(edited_hands)
    for i,m in enumerate(mapping):
        if m['id'] in marked:
            h=marked[m['id']]
            if notes[i].hand!=h:m["staffHand"]=notes[i].hand
            notes[i]=replace(notes[i],hand=h)
    locked.update(marked)
    # An instruction can extend past the containing measure. Default to
    # preserving the original division if its endpoint is not encoded.
    labels=r"左手|右手|(?<![a-z])(?:[rl]\.? *h|m\.? *[sdg])\.?(?![a-z])|(?:left|right) hand|交叉"
    if any(re.search(labels,w.text or "",re.I) for w in root.iter("words")):
        locked.update(range(len(nodes)))
        locked.add(None)
    # A grace attack now on the beat may be unreachable together with
    # a simultaneous attack in a different voice. Do not feed a known
    # impossible grace to IK or silently delete it from the audio track.
    written=[e.written for e in perf]
    audio_only=[]
    for i in reversed(range(len(notes))):
        m,n=mapping[i],notes[i]
        if not m['graceAttack'] or not muse:continue
        if not any(o.hand==n.hand and o.start==n.start and not meta['graceAttack']
                   and abs(KEYS[n.pitch-21]['x']-KEYS[o.pitch-21]['x'])>MAX_HAND_MM
                   for o,meta in zip(notes,mapping)):continue
        audio_only.append(dict(**m,a=n.start,b=n.end,release=n.end,p=n.pitch,
                               h=n.hand,v=n.velocity,f=n.finger,lead=0.,audioOnly=True))
        warnings.append([n.start,n.hand+" · 倚音与同手其他声部超出跨度，保留声音"])
        del notes[i],mapping[i],written[i]
    arrange(notes, mapping, written, bars, warnings,locked)
    from glides import expand
    for tick, pitch, reason in score.get("overlaps", []):
        warnings.append([seconds(tick), note_name(pitch) + " · " + reason])
    # A failed candidate must not turn a playable file into an import error.
    # Both attempts start from the same post-occupancy event list.
    for automatic in (True,False):
        trial=notes.copy()
        info=[dict(m) for m in mapping]
        extra=[]
        if automatic:
            progress("检查双手分配")
            route(trial,info,locked,extra)
            reserve(trial,info)
        try:
            trial,info=expand(nodes,trial,info,seconds,bars,extra,4200 if deferred else 2400)
            progress("生成指法")
            plan=prepare(trial,info,end,notify=progress,stream=deferred)
            check_reservations(plan.data["events"])
        except ValueError as exc:
            if not automatic or not any(m.get('rerouted') for m in info):raise
            warnings.append([0,"保留原分手，候选未通过检查 · "+str(exc)])
            continue
        warnings+=extra
        break
    result=plan.data
    if not deferred:
        block=plan.render(0,len(plan.times)-1)
        block['warnings']=incidents(result['warnings']+block['warnings'])
        result={**result,**block}
    if audio_only:
        for ev in audio_only:
            ev['eventId']=len(result['events'])
            result.setdefault('failed',[]).append(ev['eventId'])
            result['events'].append(ev)
        result['events'].sort(key=lambda e:(e['a'],e['p']))
    # Keep audio note-offs independent of physical key return, including
    # when hand routing or a reattack has shortened a finger's occupancy.
    releases={(e.start,e.pitch):e.audio_off for e in perf if e.audio_off is not None}
    for event in result["events"]:
        end=event.pop("soundEnd",event["b"])
        event["b"]=event.pop("writtenEnd",end)
        if not event.get("glide"):
            off=releases.get((event["tick"],event["p"]))
            if off is not None:
                event["artEnd"]=seconds(off)
    added = {}
    for e in result["events"]:
        sid = e["id"]
        if sid is None or e.get("audioOnly"):
            continue
        if sid in added and added[sid] != e["f"]:
            warnings.append([e["a"], "反复段指法不同，谱面保留首次指法"])
        if sid not in added:
            added[sid] = e["f"]
            if not e["given"]:
                setfinger(nodes[sid], e["f"])
            if e.get('staffHand'):
                nt=nodes[sid].find("notations")
                if nt is None:nt=ET.SubElement(nodes[sid],"notations")
                te=nt.find("technical")
                if te is None:te=ET.SubElement(nt,"technical")
                if not any(u.text=="HandPractice:"+e["h"] for u in te.findall("other-technical")):
                    ET.SubElement(te,"other-technical",{"print-object":"no"}).text="HandPractice:"+e["h"]
    if any(e["id"] is None and not e.get("glide") for e in result["events"]):
        warnings.append([0, "装饰音或琶音按实际时间展开，部分指号仅在演奏事件里显示"])
    if root.find(".//fingering[@substitution='yes']") is not None:
        warnings.append([0, "保留换指标记，暂不模拟持音中途换指"])
    if order["pedals"]:
        warnings.append([0, "谱面保留踏板，合成音不模拟踏板"])
    result["warnings"] += warnings
    result.update(
        original=data_text,
        xml=ET.tostring(root, encoding="unicode"),
        source=raw,
        bars=[[i, seconds(a), seconds(b), a, b] for i, a, b in bars],
        tempo=segments,
        title=order["title"] or "",
    )
    return plan if deferred else result


def setfinger(n, digit):
    nt = n.find("notations")
    if nt is None:
        nt = ET.Element("notations")
        n.insert(
            next(
                (
                    i
                    for i, node in enumerate(n)
                    if node.tag in ("lyric", "play", "listen")
                ),
                len(n),
            ),
            nt,
        )
    tech = nt.find("technical")
    if tech is None:
        tech = ET.SubElement(nt, "technical")
    f = next(
        (
            x
            for x in tech.findall("fingering")
            if x.get("alternate") != "yes" and x.get("substitution") != "yes"
        ),
        None,
    )
    if f is None:
        f = ET.Element("fingering")
        tech.insert(0, f)
    f.text = str(digit)

def performance_marks(nodes,src,part=None):
    """Share a printed chord mark within one voice, never across staves."""
    groups=[]
    connected=Counter()
    for i,(el,n) in enumerate(zip(nodes,src)):
        lane=(n.staff,n.voice)
        if el.find("chord") is None or not groups or groups[-1][0]!=lane:
            groups.append((lane,[],set(),[]))
        _,inds,marks,edges=groups[-1]
        inds.append(i)
        marks.update(x.tag for x in el.findall('notations/articulations/*'))
        for x in el.findall('notations/slur'):
            edges.append((x.get('type'),(lane,x.get('number','1'))))
    result=[None]*len(nodes)
    # Close incoming slurs before opening outgoing ones, including
    # re-used numbers at a shared endpoint. An ending alone is not legato
    # into the *next* note. Keep ordinary MusicXML lanes independent.
    for lane,indices,marks,edges in groups:
        if any(k[0]==lane for k in connected):marks.add('legato')
        for typ,key in edges:
            if typ=='stop':
                connected[key]-=1
                if connected[key]<=0:del connected[key]
        for typ,key in edges:
            if typ=='start':connected[key]+=1
        if any(k[0]==lane for k in connected):
            marks.add('legato')
            for i in indices:src[i].playback['linked']=True
        for i in indices:result[i]=sorted(marks)
    if part is not None:
        # MuseScore piano slurs cover a staff interval, including another
        # voice under the phrase. Resolve positions in score order even
        # if MusicXML serializes a complete voice before the next one.
        staff_slurs(nodes,src,part)
    return result


def staff_slurs(nodes,src,part):
    at=defaultdict(list)
    for bar,measure in enumerate(part):
        for n in measure.notes:at[bar,n.start,n.staff].append(n)
    by_note={id(n):el for el,n in zip(nodes,src)}
    open_slurs=defaultdict(Counter)
    for (_,_,staff),members in sorted(at.items()):
        keys=open_slurs[staff]
        edges={(edge.get("type"),edge.get("number","1")) for n in members
               for edge in by_note[id(n)].findall("notations/slur")}
        for typ,key in edges:
            if typ=='stop' and keys[key]>0:keys[key]-=1
        for typ,key in edges:
            if typ=='start':keys[key]+=1
        for n in members:n.playback['linked']=bool(+keys)


def articulate(notes,mapping,src,marks):
    """Compute one performed gate for animation and sound. Preserve notation,
    tempo, attack and written end separately. Fractions are playback defaults,
    not biomechanical limits. Don't break a tie, grace group or slide."""
    for i,(n,m) in enumerate(zip(notes,mapping)):
        sid=m['id']
        if sid is None or m["graceAttack"]:continue
        source=src[sid]
        art=marks[sid]
        if art:m['art']=art
        strength=2 if 'strong-accent' in art else int('accent' in art)
        if strength:m['accent']=strength
        if source.vel is None:
            v=n.velocity
            gain=source.playback.get('gain')
            if not source.attack_override:
                if gain is not None:
                    v=v*gain//100
                elif strength:
                    v+=round((127-v)*(.28 if strength==1 else .45))
            v+=int(v*source.playback.get('offset',0)/100)
            if v!=n.velocity:
                n=notes[i]=replace(n,velocity=max(1,min(v,127)))
        if source.tie_start or source.tie_stop or n.gliss or source.arp or m.get("ornamentAttack"):continue
        gate=(.32 if 'staccatissimo' in art else
              .76 if 'detached-legato' in art or ('staccato' in art and 'tenuto' in art)
              else .5 if 'staccato' in art else 1.)
        if gate<1.:
            stop=min(n.end,n.start+max(.035,n.duration*gate))
            if stop<n.end:
                m['artEnd']=stop
                m['writtenEnd']=n.end
                notes[i]=replace(n,end=stop)

