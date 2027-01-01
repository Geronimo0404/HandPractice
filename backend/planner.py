"""Hand-thesia adapter. Right-handed world: X treble, Y up, Z toward player, mm."""

import sys, os, math, json, bisect, time
from pathlib import Path

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent / "engine"))
from common import Rect
import numpy as np
from midi_loader import Note, MidiSong, is_black_key, note_name
from common import Keyboard
from hands import HandAnimator, pair_hands
import anim_check, musicxml

KB = Keyboard(Rect(0, 0, 5200, 620), style="realistic")
P = 23.5
S = P / 100
KEYS = [
    dict(p=p, x=r.centerx * S, w=r.w * S, h=r.h * S, b=is_black_key(p))
    for p, r in sorted(KB.key_rects.items())
]


def solve(notes,notify=lambda *a:None,stream=False,meta=None,reports=None,resolved=None):
    import progress
    song = MidiSong(
        notes, [], max(n.end for n in notes), [0], [], path="score.musicxml"
    )
    song.title = "HandPractice"
    import pianist
    profile=pianist.active().copy()
    # An unmarked rapid scale retains its original fingering.
    profile.behavior["glissando"]="off"
    from reach import approach
    meta_by_id={id(n):m for n,m in zip(notes,meta or [])}
    cache={}
    if reports is None:reports=[]
    def improve(groups,hand,plan,line):
        from synergy import refine
        approach(groups,hand,plan,line)
        from grip import balance
        balance(groups,hand,plan,meta_by_id,notes)
        refine(groups,hand,plan,line,meta_by_id,cache,reports)
    song.approach=improve
    agents={}
    for h in "RL":
        if any(n.hand==h for n in notes):
            label="生成"+("左" if h=="L" else "右")+"手指法"
            notify(label)
            old=progress.report
            try:
                progress.report=lambda f:notify(label,int(f*100),100)
                agents[h]=HandAnimator(song,h,repair=False,pianist=profile,resolved=resolved)
            finally:progress.report=old
    song.approach=approach  # release the per-score preview cache before serializing
    notify("检查指法与持音")
    for a in agents.values():
        a.black_rise_in = 0.5
    pair_hands(agents.values())
    if resolved is not None:return agents, {}
    return agents, check_poses(agents, (0., 0.) if stream else None, notify)


def check_poses(agents, window, notify):
    import progress
    old=progress.report
    try:
        progress.report=lambda f:notify("检查指法与持音",int(f*100),100)
        rep=anim_check.check_song(None,agents,KB,window=window)
    finally:
        progress.report=old
    return rep


def points(a, t):
    st = a.pose(t, KB)["struct"]
    ch = st["chains"]
    pts = (
        [pt for i in range(1, 6) for pt in ch[i]] + list(st["wrist"]) + [st["arm_end"]]
    )
    return np.array([[x * S, z * S, -y * S] for x, y, z in pts]).round(3)
