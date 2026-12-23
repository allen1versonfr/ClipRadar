"""
A caption colour for each person (6.28.0, speakers.py): voices told apart, the same person the same colour in every clip, who the
main one is, and the captions the render draws. The voice model is stood in for by one that tells tones apart.

  python tests/test_speakers.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
TMP = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = os.path.join(TMP, "data")
os.environ["CLIPRADAR_WORK"] = os.path.join(TMP, "work")
os.makedirs(os.environ["CLIPRADAR_DATA"])
os.makedirs(os.environ["CLIPRADAR_WORK"])
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import engine  # noqa: E402,F401
import previews  # noqa: E402
import render  # noqa: E402
import server  # noqa: E402
import speakers  # noqa: E402
import whisper  # noqa: E402

fails = 0
SR = speakers.SR


def check(name, ok, got=""):
    global fails
    fails += not ok
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {got}" if not ok else ""))


def voice(x):
    """Stands in for the model: how much of the sound is at each person's own tone."""
    f = np.abs(np.fft.rfft(x))
    v = np.array([f[int(hz * speakers.WIN) - 6:int(hz * speakers.WIN) + 7].sum() for hz in (200, 400, 800, 1600)])
    return v / max(1e-9, np.linalg.norm(v))


speakers.embed_impl[0] = voice
TONE = {"a": 200, "b": 400, "c": 800}
said: list = []                 # the whole video: (start, end, who, words)


def talk(who, start, secs, n=6):
    d = secs / n
    ws = [{"start": round(start + i * d, 2), "end": round(start + (i + 1) * d - .03, 2), "word": "word" + ("." if i == n - 1 else "")} for i in range(n)]
    said.append((start, start + secs, who, ws))
    return ws


for i in range(5):              # the streamer (a) in every clip; b in the first two and the last; c in the third
    t = i * 30
    talk("b" if i == 0 else "a", t, 6)
    talk("a" if i in (0, 3) else "c" if i == 2 else "b", t + 7, 5)
    talk("a", t + 13, 6)


def audio(_path, start, length):
    t = np.arange(int(length * SR)) / SR + start
    out = np.zeros(t.size, dtype=np.float32)
    for s, e, who, _w in said:
        m = (t >= s) & (t < e)
        out[m] = np.sin(2 * np.pi * TONE[who] * t[m]) * .3
    return out


whisper.extract_audio = audio
clips = [{"id": i + 1, "start": i * 30.0, "end": i * 30.0 + 20, "listened": True,
          "words": [w for s, _e, _p, ws in said if i * 30 <= s < i * 30 + 20 for w in ws]} for i in range(5)]
pr = {"workdir": TMP, "video": "v.mp4", "clips": clips, "info": {"has_audio": True}}
who = lambda i: [t[2] for t in speakers.turns(pr, clips[i]["start"], clips[i]["end"], clips[i]["words"])]  # noqa: E731

check("the person heard most in the stream is the main one, even when someone else talks first", who(0) == [1, 0], who(0))
check("the same person has the same colour in the next clip", who(1) == [0, 1, 0], who(1))
check("someone new gets the next colour", who(2) == [0, 2, 0], who(2))
check("one person on their own: one colour", who(3) == [0], who(3))
check("remembered: asking again listens to nothing", (whisper.__setattr__("extract_audio", None), who(4) if speakers.known(pr, 120, 140) else who(2))[1] == [0, 2, 0])
check("a trimmed clip uses what's known", speakers.known(pr, 32.0, 45.0) is not None and speakers.known(pr, 25.0, 45.0) is None)
whisper.extract_audio = audio
speakers.make_main(pr, 1)
check("This is the streamer: the two swap, in every clip", who(0) == [0, 1] and who(1) == [1, 0, 1], (who(0), who(1)))
speakers.make_main(pr, 1)
speakers.make_main(pr, 9)
check("and back; a person who isn't there changes nothing", who(0) == [1, 0])
rel = [dict(w, start=w["start"] - 30, end=w["end"] - 30) for w in clips[1]["words"]]
rel[0]["sp"] = 3
got = [w["sp"] for w in speakers.tag(rel, speakers.known(pr, 30, 50), 30.0)]
check("each word gets its person; one you chose yourself keeps it", got == [3] + [0] * 5 + [1] * 6 + [0] * 6, got)
it = {"start": 36.0, "end": 41.0, "whole": (30.0, 50.0), "clip_id": 2}
got = previews.tag_words(it, pr, [{"start": 2.0, "end": 2.4, "word": "x"}])
check("an exact preview of a part has the same colours as the whole clip", got[0]["sp"] == 1, got)
check("no speech at all: nobody", speakers.turns(pr, 21, 28, []) == [])
keep = server._clean_words([{"start": 1, "end": 2, "word": "hi", "sp": 2}, {"start": 2, "end": 3, "word": "yo", "sp": 99}])
check("who says it is kept with your caption edits", keep[0].get("sp") == 2 and "sp" not in keep[1], keep)

# ---- what's drawn
o = server._ropts({"speakers": True, "speaker_colors": ["#112233", "bad"], "caption_style": "pop", "caption_color": "#ffe600"})
check("the colours reach the render; one that isn't a colour is the usual one", o.speaker_colors == ("#112233", "#FF8AD8", "#7CF29A"), o.speaker_colors)
ws = [{"start": 0.0, "end": .3, "word": "you", "sp": 0}, {"start": .3, "end": .6, "word": "did", "sp": 0},
      {"start": .6, "end": .9, "word": "not", "sp": 1}, {"start": .9, "end": 1.2, "word": "me", "sp": 1}]
off = server._ropts({"caption_style": "pop", "caption_color": "#ffe600"})
check("two people are never in one caption", [len(c) for c in render._chunks(ws, o, 5)] == [2, 2], render._chunks(ws, o, 5))
check("switched off: the captions are as they were", [len(c) for c in render._chunks(ws, off, 5)] == [len(c) for c in render._chunks([{k: v for k, v in w.items() if k != "sp"} for w in ws], off, 5)])
ass = lambda w, o_: render.build_ass(w, o_, 900.0, 5.0)  # noqa: E731
bare = [{k: v for k, v in w.items() if k != "sp"} for w in ws]
check("and drawn exactly the same", ass(ws, off) == ass(bare, off))
for style in ("pop", "karaoke", "box", "glow", "clean"):
    o.caption_style = off.caption_style = style
    mine, plain = ass([dict(w, sp=0) for w in ws], o), ass(bare, off)
    theirs = [ln for ln in ass(ws, o).splitlines() if ln.startswith("Dialogue")]
    check(f"{style}: the main person's look doesn't change", mine == plain)
    # &H332211 is #112233 in the caption file
    check(f"{style}: the other person's words are in their colour", "332211" in "".join(theirs[2:]) and "332211" not in "".join(theirs[:2]), theirs)

o.caption_style, o.caption_emph = "glow", True
line = [ln for ln in ass([dict(w, word="insane" if i == 0 else w["word"]) for i, w in enumerate(ws)], o).splitlines() if ln.startswith("Dialogue")][1]
check("glow: a strong word isn't drawn in the colour of its own glow", "INSANE" in line.upper() and "\\c&H" not in line.upper().split("INSANE")[0].replace("\\3C", "").replace("\\C", "\\c"), line)

shutil.rmtree(TMP, ignore_errors=True)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
