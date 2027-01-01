"""Restricted MuseScore piano reader. No external programs, resource or file extraction."""

from fractions import Fraction
import xml.etree.ElementTree as E

S = E.SubElement


def put(p, k, v):
    n = S(p, k)
    n.text = str(v)
    return n


def ticks(s):
    v = Fraction(s) * 1920
    if v.denominator != 1:
        raise ValueError("MSCZ 时值不支持，请导出 MusicXML")
    return int(v)


def _scope(x):
    # The track on which a symbol is engraved is independent of its range.
    assignment = x.findtext('voiceAssignment')
    if assignment == 'currentVoiceOnly':
        return 'voice'
    if assignment == 'allInStaff' or (assignment is None and x.findtext('dynType') == '0'):
        return 'staff'
    return 'part'


def _direction(node, staff, voice, scope, change=0):
    dr = E.Element('direction')
    dr.append(node)
    # other-direction is a standard, non-printing extension point. A
    # <staff> alone is still needed for engraving even on part-wide marks.
    if scope == 'staff' or change:
        info = S(S(dr, 'direction-type'), 'other-direction', {'print-object':'no'})
        info.text = f'HandPractice:{scope}:{change}'
    if scope == 'voice':
        put(dr, 'voice', voice)
    put(dr, 'staff', staff)
    return dr


def _dynamic(m, x, staff, voice):
    if x.findtext('play') == '0':
        return
    mark = x.findtext('subtype','')
    dt = E.Element('direction-type')
    symbols = S(dt, 'dynamics')
    if mark in ('p','pp','ppp','pppp','ppppp','pppppp','mp','mf','f','ff','fff','ffff',
                'fffff','ffffff','fp','pf','sf','sfp','sfpp','sfz','sffz','fz','rf','rfz','n'):
        S(symbols, mark)
    else:
        put(symbols,'other-dynamics',mark)
    dr = _direction(dt,staff,voice,_scope(x))
    v = int(x.findtext('velocity','-1'))
    if v > 0:
        # MusicXML expresses dynamics as a percent of forte, not 0..127.
        S(dr,'sound',dynamics=format(min(127,v)*100/90,'.8f'))
    m.append(dr)


def _hairpins(part, spans, lengths):
    from bisect import bisect_right
    bounds = [0]
    for size in lengths:
        bounds.append(bounds[-1]+size)
    measures = part.findall('measure')
    ends = {}
    inserted = {}
    # Resolve next/location relative to the start's in-measure offset.
    # A negative fraction may end inside the following irregular measure.
    for i, pos, staff, voice, sp in spans:
        hp = sp.find('HairPin')
        dest = sp.find('next/location')
        if hp is None or dest is None or hp.findtext('play')=='0':
            continue
        typ = hp.findtext('subtype','0')
        if typ not in ('0','1','2','3'):
            continue
        bar = i + int(dest.findtext('measures','0'))
        if not 0 <= bar < len(bounds):
            raise ValueError('MSCZ 渐变范围越界，请导出 MusicXML')
        a = bounds[i]+pos
        b = bounds[bar]+pos+ticks(dest.findtext('fractions','0'))
        if not a < b <= bounds[-1]:
            raise ValueError('MSCZ 渐变起止位置异常，请导出 MusicXML')
        scope = _scope(hp)
        change = int(hp.findtext('veloChange','0'))
        kind = 'crescendo' if typ in ('0','2') else 'diminuendo'
        key = (a,b,scope,staff if scope!='part' else 0,voice if scope=='voice' else 0,kind,change)
        # Duplicated engraved wedges must not double the change.
        if key not in ends:
            ends[key] = 1 + len(ends)
        for t, action in ((a,kind),(b,'stop')):
            k = min(len(measures)-1,bisect_right(bounds,t)-1)
            dt = E.Element('direction-type')
            S(dt,'wedge',type=action,number=str(ends[key]))
            dr = _direction(dt,staff,voice,scope,change)
            off = t-bounds[k]
            if off:
                pos_tag = E.Element('offset', sound='yes')
                pos_tag.text = str(off)
                dr.insert(len(dr.findall('direction-type')),pos_tag)
            inserted.setdefault(k,[]).append((t,action!='stop',dr))
    for k,items in inserted.items():
        m=measures[k]
        idx=next((i for i,x in enumerate(m) if x.tag not in ('attributes','barline')),len(m))
        for _,_,dr in sorted(items,key=lambda u:u[:2]):
            m.insert(idx,dr)
            idx+=1


def _playback(n, note, chord, profiles):
    # Read the instrument's articulation multipliers once per chord note.
    # Absolute velocities suppress accent boosts, percent offsets follow them.
    tags = ' '.join((u.text or '').lower() for u in chord.findall('Articulation/subtype'))
    accent = 'marcato' if 'marcato' in tags else 'accent' if 'accent' in tags else ''
    gate = next((key for key in ('staccatissimo','staccato','tenuto','portato') if key in tags),'')
    combo = accent+gate.capitalize() if accent and gate else ''
    profile = profiles.get(combo or gate or accent)
    if profile is None:
        profile = profiles.get(gate) or profiles.get(accent) or profiles.get('')
    info = {}
    if chord.find("Arpeggio") is not None:
        info["roll_scale"] = round(1000*float(chord.findtext("Arpeggio/timeStretch","1")))
    # MIDI export takes the shorter of the base gate and the articulation.
    # A plain tenuto therefore does not override the unslurred piano gate.
    if '' in profiles and profiles[''].find('gateTime') is not None:
        info['base_gate'] = int(profiles[''].findtext('gateTime'))
    if profile is not None and profile is not profiles.get('') and profile.find('gateTime') is not None:
        info['gate'] = int(profile.findtext('gateTime'))
    gain = profiles.get(combo or accent)
    if gain is None and accent:
        gain = profiles.get(accent)
    if gain is not None and gain.find('velocity') is not None:
        info['gain'] = int(gain.findtext('velocity'))
    elif accent == 'accent':
        # An ordinary accent is not the instrument's separate sforzato.
        info['gain'] = 120
    if note.find('velocity') is not None:
        v=int(note.findtext('velocity'))
        if note.findtext('veloType','offset') in ('user','1'):
            n.set('dynamics',format(max(1,min(127,v))*100/90,'.8f'))
        else:
            info['offset']=v
    if info:
        play=n.find('play')
        if play is None:play=S(n,'play')
        for key,value in info.items():
            S(play,'other-play',type='HandPractice:'+key).text=str(value)



def convert(data, title):
    if b"<!ENTITY" in data.upper() or b"<!DOCTYPE" in data.upper() or b"\x00" in data:
        raise ValueError("MSCZ 不支持该 XML 声明")
    r = E.fromstring(data).find("Score")
    if r.find(".//Glissando") is not None or r.find('.//Spanner[@type="Glissando"]') is not None:
        raise ValueError("MSCZ 滑奏请先导出带 glissando 起止标记的 MusicXML")
    staffs = r.findall("Staff")
    if (
        len(staffs) != 2
        or len(r.findall("Part")) != 1
        or any(
            r.find(".//" + k) != None
            for k in [
                "Tuplet",
                "Jump",
                "MeasureRepeat",
                "StaffTypeChange",
                "staffMove",
                "move",
                "Ottava",
                "Tremolo",
                "transposeChromatic",
            ]
        )
    ):
        raise ValueError("仅支持基础双谱表钢琴 MSCZ，请在 MuseScore 导出 MusicXML")
    rows = [s.findall("Measure") for s in staffs]
    if not 0 < len(rows[0]) == len(rows[1]) <= 500:
        raise ValueError("MSCZ 小节数量异常")
    root = E.Element("score-partwise", version="4.0")
    put(root, "movement-title", title)
    put(S(S(root,"identification"),"encoding"),"software","MuseScore (MSCZ)")
    put(S(S(root, "part-list"), "score-part", id="P1"), "part-name", "Piano")
    profiles = {a.get("name",""):a for a in r.findall("Part/Instrument/Articulation")}
    spans,lengths=[],[]
    part = S(root, "part", id="P1")
    stops = {}
    for i, pair in enumerate(zip(*rows), 1):
        m = S(part, "measure", number=str(i))
        if pair[0].get("len"):
            m.set("implicit", "yes")
        a = S(m, "attributes")
        if i == 1:
            put(a, "divisions", 480)
        key = pair[0].findtext("voice/KeySig/concertKey")
        if key:
            put(S(a, "key"), "fifths", key)
        ts = pair[0].find("voice/TimeSig")
        if ts != None:
            t = S(a, "time")
            put(t, "beats", ts.findtext("sigN"))
            put(t, "beat-type", ts.findtext("sigD"))
        if i == 1:
            put(a, "staves", 2)
        for j, staff in enumerate(pair, 1):
            clef = staff.findtext("voice/Clef/concertClefType")
            if clef or i == 1:
                c = S(a, "clef", number=str(j))
                sign = clef or "GF"[j - 1]
                put(c, "sign", sign)
                put(c, "line", 2 if sign == "G" else 4)
        ms = pair[0]
        start = ms.find("startRepeat") != None
        volta = ms.find("voice/Spanner/Volta")
        if start or volta != None:
            b = S(m, "barline", location="left")
            if volta != None:
                num = volta.findtext("endings")
                S(b, "ending", type="start", number=num)
                sp = next(
                    x for x in ms.findall("voice/Spanner") if x.find("Volta") != None
                )
                stops[i + int(sp.findtext("next/location/measures", "1")) - 1] = num
            if start:
                S(b, "repeat", direction="forward")
        pos = 0
        longest = 0
        for j, staff in enumerate(pair, 1):
            for v, voice in enumerate(staff.findall("voice"), 1):
                if pos:
                    put(S(m, "backup"), "duration", pos)
                pos = 0
                fermata = None
                for x in voice:
                    if x.tag == 'Fermata' and x.findtext('play')!='0':
                        fermata=x
                    if x.tag == "location":
                        d = ticks(x.findtext("fractions", "0"))
                        if d:
                            put(
                                S(m, "forward" if d > 0 else "backup"),
                                "duration",
                                abs(d),
                            )
                            pos += d
                    if x.tag == "Tempo":
                        S(
                            m,
                            "sound",
                            tempo=str(round(float(x.findtext("tempo")) * 60, 3)),
                        )
                    if x.tag == "Dynamic":
                        _dynamic(m,x,j,v+(j-1)*4)
                    if x.tag == "Spanner" and x.get("type")=="HairPin" and x.find('HairPin') is not None:
                        spans.append((i-1,pos,j,v+(j-1)*4,x))
                    if x.tag not in ("Rest", "Chord"):
                        if x.tag not in (
                            "location",
                            "Tempo",
                            "Dynamic",
                            "Spanner",
                            "Clef",
                            "KeySig",
                            "TimeSig",
                            "BarLine",
                            "Fermata",
                            "Beam",
                            "StaffText",
                            "SystemText",
                            "RehearsalMark",
                        ):
                            raise ValueError(
                                f"第 {i} 小节不支持 {x.tag}，请导出 MusicXML"
                            )
                        continue
                    typ = x.findtext("durationType")
                    dots = int(x.findtext("dots", "0"))
                    grace = any(x.find(tag) is not None for tag in
                                ('acciaccatura','appoggiatura','grace4','grace16','grace32'))
                    if typ == "measure":
                        d = ticks(x.findtext("duration", "1"))
                    else:
                        unit = {
                            "whole": 1920,
                            "half": 960,
                            "quarter": 480,
                            "eighth": 240,
                            "16th": 120,
                            "32nd": 60,
                            "64th": 30,
                        }.get(typ)
                        if not unit or not 0 <= dots <= 3:
                            raise ValueError("不支持的 MSCZ 时值")
                        d = unit * 2 - (unit >> dots)
                    if not grace:
                        pos += d
                        longest=max(longest,pos)
                    if x.tag == "Chord" and not x.findall("Note"):
                        raise ValueError("MSCZ 空和弦")
                    for k, y in enumerate(x.findall("Note") or [None]):
                        n = S(m, "note")
                        if grace:
                            S(n, "grace", slash="yes" if x.find("acciaccatura") is not None else "no")
                        if k:
                            S(n, "chord")
                        if y == None:
                            S(n, "rest")
                        else:
                            p = int(y.findtext("pitch"))
                            tpc = int(y.findtext("tpc"))
                            step = "FCGDAEB"[(tpc + 1) % 7]
                            alt = (tpc + 1) // 7 - 2
                            if (p - alt) % 12 != [0, 2, 4, 5, 7, 9, 11][
                                "CDEFGAB".index(step)
                            ]:
                                raise ValueError("MSCZ 移调谱请先导出 MusicXML")
                            pitch = S(n, "pitch")
                            put(pitch, "step", step)
                            if alt:
                                put(pitch, "alter", alt)
                            put(pitch, "octave", (p - alt) // 12 - 1)
                        if not grace:
                            put(n, "duration", d)
                        ties = (
                            []
                            if y == None
                            else [
                                kind
                                for path, kind in [("prev", "stop"), ("next", "start")]
                                if y.find('Spanner[@type="Tie"]/' + path) != None
                            ]
                        )
                        for kind in ties:
                            S(n, "tie", type=kind)
                        put(n, "voice", v + (j - 1) * 4)
                        if typ != "measure":
                            put(n, "type", typ)
                        for _ in range(dots):
                            S(n, "dot")
                        if (
                            y != None
                            and y.find("Accidental") != None
                            and alt in (-1, 0, 1)
                        ):
                            put(n, "accidental", ["flat", "natural", "sharp"][alt + 1])
                        put(n, "staff", j)
                        nt = S(n, "notations")
                        for kind in ties:
                            S(nt, "tied", type=kind)
                        if y != None:
                            digit = y.findtext("Fingering/text")
                            if digit and digit in ("1", "2", "3", "4", "5"):
                                put(S(nt, "technical"), "fingering", digit)
                        if x.find("Arpeggio") is not None and x.findtext("Arpeggio/play")!="0":
                            if x.findtext("Arpeggio/subtype", "0") != "0":
                                raise ValueError("请导出带方向琶音的 MusicXML")
                            S(nt, "arpeggiate")
                        if not k and fermata is not None and not grace:
                            shape=fermata.findtext("subtype","fermataAbove").lower()
                            if shape in ("fermataabove","fermatabelow","fermata"):
                                S(nt,"fermata",type="inverted" if "below" in shape else "upright")
                                if fermata.find("timeStretch") is not None:
                                    put(S(n,"play"),"other-play",fermata.findtext("timeStretch")).set("type","HandPractice:fermata")
                            fermata=None
                        if not k:
                            for sp in x.findall('Spanner[@type="Slur"]'):
                                if sp.find('next') is not None:S(nt,'slur',type='start')
                                if sp.find('prev') is not None:S(nt,'slur',type='stop')
                            for ornament in x.findall("Ornament"):
                                kind = {"ornamentShortTrill":"inverted-mordent",
                                        "ornamentMordent":"mordent", "ornamentTrill":"trill-mark",
                                        "ornamentTurn":"turn","ornamentTurnInverted":"inverted-turn"}.get(ornament.findtext("subtype"))
                                if kind and ornament.findtext('play')!='0' and ornament.findtext('playArticulation')!='0':
                                    S(S(nt,"ornaments"),kind)
                            for art in x.findall("Articulation/subtype"):
                                for label in [
                                    "accent",
                                    "tenuto",
                                    "staccato",
                                    "staccatissimo",
                                    "marcato",
                                ]:
                                    if label in art.text.lower():
                                        S(
                                            S(nt, "articulations"),
                                            (
                                                "strong-accent"
                                                if label == "marcato"
                                                else label
                                            ),
                                        )
                        if not len(nt):
                            n.remove(nt)
                        if y is not None:
                            _playback(n,y,x,profiles)
        lengths.append(ticks(ms.get("len")) if ms.get("len") else longest)
        if i in stops or ms.find("endRepeat") != None:
            b = S(m, "barline", location="right")
            if i in stops:
                S(b, "ending", number=stops[i], type="stop")
            if ms.find("endRepeat") != None:
                S(b, "repeat", direction="backward", times=ms.findtext("endRepeat"))
    _hairpins(part,spans,lengths)
    return E.tostring(root, encoding="utf-8")
