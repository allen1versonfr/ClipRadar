"""
Sound effects on clips (6.28.0, sfx.py): the sounds themselves, where one is put by itself, what's kept of the ones you place,
and that a rendered clip has them where they belong while a clip without any is made exactly as before.

  python tests/test_clip_sounds.py        (the rendering part needs FFmpeg)
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from types import SimpleNamespace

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
import engine  # noqa: E402
import livemoments  # noqa: E402
import previews  # noqa: E402
import render  # noqa: E402
import server  # noqa: E402
import sfx  # noqa: E402

fails = 0


def check(name, ok, got=""):
    global fails
    fails += not ok
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {got}" if not ok else ""))


def words(text: str, at: float = 5.0, gap: float = 0.0, each: float = 0.3) -> list:
    out, t = [], at
    for w in text.split():
        out.append({"start": round(t, 2), "end": round(t + each - 0.05, 2), "word": w})
        t += each + gap
    return out


# ---- the sounds
bad = []
for k in sfx.SOUNDS:
    x = sfx.samples(k)
    if not np.isfinite(x).all() or np.abs(x).max() > sfx.PEAK + 1e-4 or np.abs(x).max() < 0.1 or abs(x[0]) > .01 or abs(x[-1]) > .01:
        bad.append(k)
check("every sound is there, none too loud, none with a click at an end", not bad, bad)
w = wave.open(io.BytesIO(sfx.wav("ding") or b""))
check("a sound can be played in the preview (WAV)", w.getframerate() == 48000 and w.getnframes() > 10000)
check("a sound that doesn't exist, or a file outside the folder: nothing",
      sfx.load("nope") is None and sfx.load("my:../../secret.wav") is None and sfx.load("my:gone.mp3") is None)

# ---- found by itself
one = lambda text, **k: [c["s"] for c in sfx.plan(None, 0, 30, words(text), **k)]  # noqa: E731
check("what's said picks the sound", [one("wait what?"), one("let's go!"), one("oh no I died.")] == [["scratch"], ["airhorn"], ["womp"]],
      [one("wait what?"), one("let's go!"), one("oh no I died.")])
check("ordinary talk gets none", one("so today we are going to look at the new map and see what changed.") == [])
check("a phrase in the middle of a sentence gets none", one("let's go to the shop now then.") == [])
c = sfx.plan(None, 0, 30, words("wait what?"))
check("it lands as the phrase ends, not over it", abs(c[0]["t"] - (words("wait what?")[-1]["end"] + sfx.LAND)) < .02, c)
n = 60
laugh = np.zeros(n)
laugh[12:15] = .9
an = SimpleNamespace(score=np.zeros(n), events={"laugh": laugh}, fine=None)
c = sfx.plan(an, 0, 30, words("and that is my wife", at=10.4))
check("everyone laughing right after a line: a rimshot after the line", [x["s"] for x in c] == ["rimshot"] and 11.5 < c[0]["t"] < 12.2, c)
fine = np.full(600, -40.0)
fine[150:158] = -5
c = sfx.plan(SimpleNamespace(score=np.r_[np.zeros(14), np.full(3, 6.0), np.zeros(43)], events=None, fine=fine), 0, 30, [])
check("a sudden bang: a boom on it", [x["s"] for x in c] == ["boom"] and abs(c[0]["t"] - 15) < .4, c)
busy = sum((words("wait what?", at=t) for t in range(2, 58, 4)), [])
got = {a: sfx.plan(None, 0, 60, busy, a) for a in sfx.AMOUNTS}
check("few, normal, lots: at most 1, 3, 6, and never on top of each other",
      len(got["few"]) <= 1 and 1 <= len(got["normal"]) <= 3 and len(got["normal"]) <= len(got["lots"]) <= 6
      and all(b["t"] - a["t"] >= sfx.AMOUNTS[k][1] for k, g in got.items() for a, b in zip(g, g[1:])), got)
check("nothing cut off at the clip's ends", all(sfx.EDGE <= x["t"] <= 60 - sfx.EDGE for g in got.values() for x in g))

# ---- the ones you place
check("placed sounds are checked and put in order", sfx.clean([{"t": 9, "s": "boom"}, {"t": 2.004, "s": "my:a b.mp3"}, {"t": -1, "s": "ding"},
      {"t": 3, "s": "nope"}, {"t": float("nan"), "s": "ding"}, "x"]) == [{"t": 2.0, "s": "my:a b.mp3"}, {"t": 9.0, "s": "boom"}])
check("never placed (None) isn't the same as none wanted ([])", sfx.clean(None) is None and sfx.clean([]) == [])
o = server._ropts({"sfx": "auto", "sfx_amount": "lots", "sfx_volume": 150})
check("the settings reach the render, off unless turned on", (o.sfx, o.sfx_amount, o.sfx_volume) == ("auto", "lots", 150)
      and server._ropts({}).sfx == "off" and server._ropts({"sfx": "evil"}).sfx == "off")
placed = [{"t": 12.0, "s": "boom"}, {"t": 40.0, "s": "ding"}]
check("times become seconds into the clip, those outside it left out", previews.sound_cues(o, placed, 10, 20) == [{"t": 2.0, "s": "boom"}])
check("switched off: none, even with some placed", previews.sound_cues(server._ropts({}), placed, 10, 20) == [])
v = livemoments.to_vod([{"start": 5.0, "end": 25.0, "peak": 15.0, "orig": [5.0, 25.0], "abs_start": 1000.0, "state": "kept", "moment": 1,
                         "sfx": [{"t": 9.0, "s": "boom"}]}], 5000.0)
check("a live moment's sounds move with it into the saved stream", v and v[0]["sfx"] == [{"t": v[0]["start"] + 4.0, "s": "boom"}], v)

# ---- in a rendered clip
if not shutil.which("ffmpeg"):
    print("[skip] rendering: no FFmpeg")
else:
    run = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True, stdin=subprocess.DEVNULL)  # noqa: E731
    src, mute = os.path.join(TMP, "src.mp4"), os.path.join(TMP, "mute.mp4")
    pic = ["-f", "lavfi", "-i", "color=c=gray:s=320x180:r=30:d=8"]
    run(*pic, "-f", "lavfi", "-i", "sine=f=300:d=8:r=48000", "-af", "volume=0.02", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", src)
    run(*pic, "-c:v", "libx264", "-preset", "ultrafast", mute)
    run("-i", src, "-vn", os.path.join(sfx.folder(), "my own (1).mp3"))
    check("a file in the Sound effects folder is one of yours", sfx.mine() == ["my:my own (1).mp3"] and sfx.load(sfx.mine()[0]) is not None)

    cmds: list = []
    real = subprocess.Popen

    class Seen(real):
        def __init__(self, cmd, *a, **k):
            cmds.append(list(cmd))
            super().__init__(cmd, *a, **k)
    render.subprocess.Popen = Seen

    def make(name, video=src, **k):
        cmds.clear()
        out = os.path.join(TMP, name + ".mp4")
        warn: list = []
        render.render_clip(video, 1.0, 7.0, out, render.RenderOpts(layout="full", hw_encode=False, speed="fast", captions=False, **k), title="",
                           warn=warn.append)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True).stdout
        x = np.frombuffer(raw, dtype=np.float32)
        level = lambda a, b: 20 * np.log10(max(1e-5, float(np.sqrt((x[int(a * 8000):int(b * 8000)] ** 2).mean()))) if x.size else 1e-5)  # noqa: E731
        return level, x.size / 8000, next((c for c in cmds if "-filter_complex" in c), []), warn

    plain, secs, cmd0, _ = make("plain")
    cue = [{"t": 3.0, "s": "airhorn"}]
    boom, secs1, cmd1, warn = make("boom", sfx="manual", sfx_at=cue)
    check("the sound is heard where it's placed", boom(3.4, 4.0) > plain(3.4, 4.0) + 2.5, (boom(3.4, 4.0), plain(3.4, 4.0)))
    check("and nowhere else: the rest is as loud as without it", abs(boom(1, 2.8) - plain(1, 2.8)) < 1.5, (boom(1, 2.8), plain(1, 2.8)))
    check("the clip stays the same length", abs(secs - secs1) < .1 and not warn, (secs, secs1, warn))
    check("a clip with no sounds is made with exactly the command it had before", "amix" not in " ".join(cmd0) and not any("fx.wav" in a for a in cmd0))
    low, *_ = make("low", sfx="manual", sfx_at=cue, sfx_volume=25)
    check("the volume setting works", low(3.4, 4.0) < boom(3.4, 4.0) - 2, (low(3.4, 4.0), boom(3.4, 4.0)))
    q, secs2, *_ = make("mute", video=mute, sfx="manual", sfx_at=cue)
    check("a video with no sound gets the sound effect alone", q(3.4, 4.0) > -30 and q(0.5, 2.5) < -60 and abs(secs2 - secs) < .2, (q(3.4, 4.0), q(.5, 2.5), secs2))
    g, _s, _c, warn = make("gone", sfx="manual", sfx_at=[{"t": 3.0, "s": "my:gone.mp3"}])
    check("a sound that's gone never costs the clip", abs(g(3.4, 4.0) - plain(3.4, 4.0)) < 1.5)
    left = [f for d, _, fs in os.walk(TMP) for f in fs if f.endswith(".fx.wav")]
    check("no sound files left behind", not left, left)
    render.subprocess.Popen = real

shutil.rmtree(TMP, ignore_errors=True)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
