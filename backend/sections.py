"""Import the entire notation; materialize only the selected performance bars."""

from score import *
from copy import deepcopy

JUMPS = {"dacapo", "dalsegno", "tocoda", "fine", "segno", "coda", "forward-repeat"}


class Excerpt(bytes):
    """Carry the original performance context without inserting fake score marks."""


def section(data, selection=None):
    root = unpack(data)
    part = root.find("part")
    ms = part.findall("measure")
    require(ms, "没有可读的小节")
    parsed = musicxml.read(ET.tostring(root, encoding="utf-8"))["parts"][0]
    order = musicxml.play_order([(m.fwd, m.bwd, m.endings, m.jumps) for m in parsed])
    require(
        order and len(order) < len(ms) * musicxml.MAX_PLAYED,
        "反复展开异常，请核对跳转标记",
    )
    info = {
        "bars": len(order),
        "measures": len(ms),
        "notes": sum(len(parsed[i].notes) for i in order),
        "expanded": order != list(range(len(ms))),
    }
    if selection is None:
        return info
    a, b = (1,len(order)) if selection=="all" else map(int, selection)
    require(1 <= a <= b <= len(order), "小节范围无效")
    attrs = {}
    tempo = None
    state = []
    for m in ms:
        state.append((dict(attrs), tempo))
        for e in m.findall("attributes/*"):
            if e.tag in (
                "divisions",
                "key",
                "time",
                "staves",
                "clef",
                "transpose",
                "staff-details",
            ):
                attrs[(e.tag, e.get("number", "1"))] = e
        for sound in m.iter("sound"):
            if sound.get("tempo"):
                tempo = sound.get("tempo")
    for m in ms:
        part.remove(m)
    for pos, i in enumerate(order[a - 1 : b]):
        m = deepcopy(ms[i])
        m.set("number", str(a + pos))
        if not pos or i != order[a - 2 + pos] + 1:
            prior, bpm = state[i]
            if prior:
                attr = ET.Element("attributes")
                for item in prior.values():
                    attr.append(deepcopy(item))
                m.insert(0, attr)
            if bpm:
                m.insert(0, ET.Element("sound", tempo=bpm))
        for parent in list(m.iter()):
            for node in list(parent):
                if node.tag in ("repeat", "ending", "segno", "coda", "print"):
                    parent.remove(node)
                if node.tag == "sound":
                    for k in JUMPS:
                        node.attrib.pop(k, None)
        part.append(m)
    xml = ET.tostring(root, encoding="utf-8")
    if a == 1 and b == len(order):
        return xml
    # Include both ends of a hairpin crossing a selection boundary. This
    # transient metadata only travels between the two import steps.
    offsets = [musicxml.Fraction(0)]
    for i in order:
        bar = parsed[i]
        offsets.append(offsets[-1]+musicxml._measure_length(bar.length,bar.nominal))
    result = Excerpt(xml)
    if any((el.text or "").strip().startswith("MuseScore") for el in
           root.findall("identification/encoding/software")):
        pitched=[el for bar in ms for el in bar.findall('note') if el.find('pitch') is not None]
        src=[n for bar in parsed for n in bar.notes]
        if len(src)==len(pitched):
            staff_slurs(pitched,src,parsed)
            result.links=[n.playback['linked'] for i in order[a-1:b] for n in parsed[i].notes]
    result.expression = [(offsets[k]-offsets[a-1]+q,*row) for k,i in enumerate(order)
                         for q,*row in parsed[i].expression]
    return result
