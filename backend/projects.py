"""Local .xmlhp v1 container. Work only in memory and never extract members to disk."""
import base64
import hashlib
import io
import json
import math
import stat
import zipfile
from pathlib import PurePosixPath

FORMAT = "HandPractice.Project"
FEATURES = {"note-ref-v1", "playback-position-v1"}
VERSION = "07017"
MAX_SOURCE = 24_000_000
MAX_ARCHIVE = 30_000_000


def require(ok, message="工程文件格式不正确"):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def dumps(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def name_only(name):
    require(isinstance(name, str) and 0 < len(name) < 512)
    require(not any(ord(c) < 32 or c in "/\\:" for c in name))
    return name


def kind(name):
    k = name.lower().rsplit(".", 1)[-1]
    require(k in ("mxl", "xml", "mscz", "musicxml"), "工程原谱类型不受支持")
    return "musicxml" if k == "xml" else k


def score_index(original, selection):
    # Index written and performed bars independently. In particular, two
    # occurrences of the same bar need not share a performed note ID.
    from sections import unpack, musicxml, ET
    from fractions import Fraction
    root = unpack(original)
    part = root.find("part")
    measures = part.findall("measure")
    parsed = musicxml.read(ET.tostring(root, encoding="utf-8"))["parts"][0]
    order = musicxml.play_order([(m.fwd, m.bwd, m.endings, m.jumps) for m in parsed])
    first, last = 1, len(order)
    if selection is not None:
        require(type(selection) is list and len(selection)==2 and all(type(x) is int for x in selection))
        first, last = selection
    require(1 <= first <= last <= len(order) and last-first < 500, "工程选段与原谱不匹配")
    occurrence = {}
    refs, locations = [], []
    for index, m in enumerate(order[:last], 1):
        occurrence[m] = occurrence.get(m, 0) + 1
        if index < first:
            continue
        loc = [m, occurrence[m]]
        locations.append(loc)
        notes = iter(parsed[m].notes)
        for ordinal, n in enumerate(measures[m].findall("note")):
            pitch = n.find("pitch")
            if pitch is None:
                continue
            note = next(notes)
            require(len(refs)<3200)
            beat = Fraction(note.start).limit_denominator(100000)
            refs.append([part.get("id"), *loc, ordinal, n.findtext("staff","1"), n.findtext("voice","1"),
                         beat.numerator, beat.denominator, pitch.findtext("step"),
                         pitch.findtext("alter","0"), pitch.findtext("octave")])
    return refs, locations, ET.tostring(root, encoding="utf-8", xml_declaration=True)


def validate_edits(changes, size):
    require(isinstance(changes, dict) and len(changes)<=size)
    for k,v in changes.items():
        require(k.isascii() and k.isdecimal() and 0<=int(k)<size and str(int(k))==k)
        require(type(v) is dict and v.get("hand") in ("L","R") and
                type(v.get("finger")) is int and 1<=v["finger"]<=5, "工程指法条目无效")


def write_project(req, source):
    name = name_only(req["name"])
    k = kind(name)
    require(0<len(source)<MAX_SOURCE, "原谱文件过大")
    practice = req["practice"]
    refs,bars,working = score_index(source, practice.get("selection"))
    require(len(refs)==req["noteCount"], "谱面音符编号不一致，请重新打开原谱")
    validate_edits(req["changes"], len(refs))
    original = "source/original."+k
    score = original if k=="musicxml" else "score/working.musicxml"
    members = {original: source}
    if score!=original:
        members[score] = working
    practice["bars"] = bars
    fingers = dict(planner=VERSION, scoreDigest=digest(members[score]), refs=refs,
                   edits=req["changes"], snapshot=req["snapshot"], selection=practice.get("selection"))
    members["fingering.json"] = dumps(fingers)
    members["practice.json"] = dumps(practice)
    manifest = dict(format=FORMAT, version=dict(major=1,minor=0), requiredFeatures=sorted(FEATURES),
                    source=dict(kind=k,name=name,path=original,sha256=digest(source)),
                    score=dict(path=score,sha256=digest(members[score])),
                    fingering="fingering.json",practice="practice.json",
                    checksums={path:digest(v) for path,v in members.items()})
    if k=="mscz":
        manifest["converter"]="HandPractice MSCZ 0.7.0.4 (partial notation)"
    stream = io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        z.writestr("manifest.json",dumps(manifest))
        for path,data in members.items():
            z.writestr(path,data)
    require(len(stream.getvalue())<=MAX_ARCHIVE,"工程过大，请改用 MusicXML 导出")
    return dict(file=encoded(stream.getvalue()))


def read_project(data):
    require(len(data)<=MAX_ARCHIVE,"工程文件超过大小限制")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = z.infolist()
        require(1<=len(members)<=256 and sum(i.file_size for i in members)<=54_000_000)
        unique=set()
        for item in members:
            path=item.filename
            require(path.casefold() not in unique and item.orig_filename==path and
                    not PurePosixPath(path).is_absolute() and not any(x in path for x in ("\\",":","..")) and
                    not stat.S_ISLNK(item.external_attr>>16) and not item.flag_bits&1)
            unique.add(path.casefold())
        def member(path,limit=2_000_000):
            entry=z.getinfo(path)
            require(entry.file_size<=limit)
            with z.open(entry) as stream:
                b=stream.read(limit+1)
            require(len(b)==entry.file_size)
            return b
        manifest=json.loads(member("manifest.json",65536))
        require(manifest["format"]==FORMAT,"请选择 HandPractice 工程")
        require(manifest["version"]["major"]==1 and set(manifest.get("requiredFeatures",[]))<=FEATURES,
                "当前版本不支持此工程，请使用对应版本打开")
        meta=manifest["source"]
        name=name_only(meta["name"])
        k=kind(name)
        require(meta["kind"]==k and meta["path"]=="source/original."+k)
        original=member(meta["path"], MAX_SOURCE)
        require(digest(original)==meta["sha256"],"工程中的原谱校验失败")
        result=dict(name=name,source=encoded(original))
        sums=manifest.get("checksums",{})
        def payload(key):
            path=key+".json"
            require(manifest[key]==path)
            raw=member(path)
            require(path not in sums or sums[path]==digest(raw))
            return json.loads(raw,parse_constant=lambda x:None)
        try:
            score=manifest["score"]
            require(score["path"]==(meta["path"] if k=="musicxml" else "score/working.musicxml"))
            require(digest(member(score["path"],MAX_SOURCE))==score["sha256"])
            finger=payload("fingering")
            require(finger["scoreDigest"]==score["sha256"])
            selection=finger.get("selection")
            refs,bars,_=score_index(original,selection)
            require(refs==finger["refs"])
            validate_edits(finger["edits"],len(refs))
            result.update(changes=finger["edits"],snapshot=finger.get("snapshot",[]),selection=selection)
        except Exception:
            result["recover"]="工程指法或工作谱校验失败，未应用保存的设置。"
            return result
        try:
            practice=payload("practice")
            require(practice["bars"]==bars and practice.get("selection")==selection)
            require(all(type(practice["enabled"][h]) is bool for h in "LR") and
                    any(practice["enabled"][h] for h in "LR"))
            require(0<practice["rate"]<1e5 and 0<=practice["time"]<=480 and
                    math.isfinite(practice["time"]) and practice["view"] in (0,1))
            interval=practice.get("loop")
            require(interval is None or (isinstance(interval,list) and len(interval)==2 and 0<=interval[0]<interval[1]<=480))
            dumps(practice)
            result["practice"]=practice
        except Exception:
            result["notice"]="工程练习设置无法恢复，已使用默认设置。"
        return result


def dispatch(path,req):
    try:
        payload=base64.b64decode(req["file"],validate=True)
        return write_project(req,payload) if path=="/save-project" else read_project(payload)
    except (zipfile.BadZipFile, KeyError, IndexError, AttributeError, TypeError, UnicodeError,
            StopIteration, OverflowError, RuntimeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("工程内容不完整或文件已损坏") from exc
