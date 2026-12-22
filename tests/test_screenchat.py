"""
The chat in the picture (6.16.0): a chat box left in a reposted VOD is found and followed when it's moved and made
bigger, the moments it speeds up are the ones it did, and a video without one is ranked exactly as before.

  python tests/test_screenchat.py       (reading a real file needs FFmpeg)
"""

from __future__ import annotations

import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import time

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

import numpy as np  # noqa: E402

import analysis  # noqa: E402
import detect  # noqa: E402
import engine  # noqa: E402
import screenchat as sc  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail != "" and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


W, H, STEP, SECS = sc.W, sc.H, 4, 900
BURSTS = (200, 380, 700)
LEFT, RIGHT = (12, 60, 120, 168), (320, 20, 150, 210)      # x, y, w, h: moved, and a quarter bigger, half way


def arrivals(per_s=0.3, burst=6.0, seed=3) -> np.ndarray:
    rng, out, t = np.random.default_rng(seed), [], 0.0
    while t < SECS:
        t += rng.exponential(1 / (per_s * (burst if any(b <= t < b + 16 for b in BURSTS) else 1)))
        out.append(t)
    return np.array(out)


def line(i: int) -> np.ndarray:
    """One message, 8 rows tall: made-up letters, the same each time it's drawn."""
    rng = np.random.default_rng(1000 + i)
    px = np.zeros((8, LEFT[2]), np.float32)
    n = int(rng.integers(6, LEFT[2] // 4 - 1))
    letters = np.kron(rng.random((6, n, 3)) > 0.45, np.ones((1, 1, 1)))
    px[1:7, 2:2 + 4 * n] = np.pad(letters, ((0, 0), (0, 0), (0, 1))).reshape(6, -1) * 230
    return px


def picture(t: float, msgs, mode: str) -> np.ndarray:
    rng = np.random.default_rng(int(t // 60))
    world = rng.integers(20, 200, (H // 10 + 60, W // 10 + 60)).astype(np.float32).repeat(10, 0).repeat(10, 1)
    dx, dy = int(280 + 280 * np.sin(t * 0.7)), int(280 + 280 * np.cos(t * 0.43))
    f = world[dy:dy + H, dx:dx + W].copy()
    if mode == "none":
        return f.astype(np.uint8)
    n = int(np.searchsorted(msgs, t))
    x, y, w, h = LEFT if mode == "fixed" or t < SECS / 2 else RIGHT
    box = np.zeros((LEFT[3], LEFT[2]), np.float32)
    for k in range(min(n, LEFT[3] // 8)):
        box[LEFT[3] - 8 * (k + 1):LEFT[3] - 8 * k] = line(n - 1 - k)
    if w != LEFT[2]:
        yy = np.clip((np.arange(h) + 0.5) * LEFT[3] / h - 0.5, 0, LEFT[3] - 1)
        xx = np.clip((np.arange(w) + 0.5) * LEFT[2] / w - 0.5, 0, LEFT[2] - 1)
        y0, x0 = yy.astype(int), xx.astype(int)
        y1, x1 = np.minimum(y0 + 1, LEFT[3] - 1), np.minimum(x0 + 1, LEFT[2] - 1)
        fy, fx = (yy - y0)[:, None], (xx - x0)[None]
        box = (box[y0][:, x0] * (1 - fx) + box[y0][:, x1] * fx) * (1 - fy) + (box[y1][:, x0] * (1 - fx) + box[y1][:, x1] * fx) * fy
    f[y:y + h, x:x + w] = np.maximum(f[y:y + h, x:x + w] * 0.35, box)
    return f.astype(np.uint8)


def looked(msgs, mode: str) -> dict:
    look = sc._Looks()
    for a in range(0, SECS, STEP * 25):
        ts = [float(t) for t in range(a, min(SECS, a + STEP * 25), STEP)]
        look.add(ts, np.stack([picture(t, msgs, mode) for t in ts]))
    return sc.measure(np.array(look.t0), np.array(look.t1), *look.arrays(), SECS)


msgs = arrivals()
t0 = time.time()
d = looked(msgs, "move")
print(f"  {SECS // STEP} pictures in {time.time() - t0:.1f} s")
check("the chat box is found", d["found"], d.get("why"))
near = lambda b, box: all(abs(p - q) < 0.09 for p, q in zip(b[1:], (box[0] / W, box[1] / H, box[2] / W, box[3] / H)))  # noqa: E731
check("where it was at first", near(d["boxes"][0], LEFT), d["boxes"])
check("and where it was moved to, when: one move, not a flicker of them", len(d["boxes"]) == 2 and near(d["boxes"][-1], RIGHT) and abs(d["boxes"][-1][0] - SECS / 2) < 60, d["boxes"])
true = np.array([np.searchsorted(msgs, b) - np.searchsorted(msgs, a) for a, b in zip(d["t0"], d["t1"])])
got = [(r / 8, n) for a, r, n in zip(d["t1"], d["rows"], true) if r is not None and a < SECS / 2 - 10]
check("the lines it scrolled are the messages sent", np.mean([abs(r - n) <= 0.5 for r, n in got]) > 0.9, got)
sig = sc.signal(d, SECS)
hits = [float(sig[b - 12:b + 14].max()) for b in BURSTS]
check("each burst stands out", min(hits) > 0.4, hits)
rest = np.ones(SECS, bool)
for b in BURSTS:
    rest[b - 25:b + 35] = False
check("and little else does", float((sig[rest] > 0.4).mean()) < 0.04, float((sig[rest] > 0.4).mean()))
nothing = looked(msgs, "none")
check("a video without a chat box: nothing found", not nothing["found"] and sc.signal(nothing, SECS) is None, nothing.get("boxes"))
racing = looked(arrivals(per_s=9, burst=1.0), "fixed")
check("chat too fast to measure is left alone", sc.signal(racing, SECS) is None or float(sc.signal(racing, SECS).max()) < 0.4, racing.get("why"))

# ---------------------------------------------------------------- what the ranking does with it
rng = np.random.default_rng(1)
need = [p.name for p in inspect.signature(analysis.Analysis).parameters.values() if p.default is inspect._empty]
base = {k: np.zeros(SECS, np.float32) for k in need}
base.update({k: v for k, v in {"duration": float(SECS), "audio_z": rng.normal(0, 0.6, SECS).astype(np.float32), "has_chat": False,
                               "has_audio": True, "chat_delay": 0.0}.items() if k in inspect.signature(analysis.Analysis).parameters})
an = analysis.Analysis(**base)
an.combine(50, detect.preset("any"))
before = an.score.copy()
sc.apply(an, nothing)
an.combine(50, detect.preset("any"))
check("nothing found: the scores are exactly what they were", an.screen_chat is None and np.array_equal(an.score, before))
sc.apply(an, d)
an.combine(50, detect.preset("any"))
check("found: only adds, and most at the bursts", (an.score - before).min() > -1e-5
      and min(float((an.score - before)[b - 12:b + 14].max()) for b in BURSTS) > 0.4 * sc.GAIN - 0.01)
an.has_chat = True
sc.apply(an, d)
check("a video with a chat replay uses that instead", an.screen_chat is None)

# ---------------------------------------------------------------- from a file
if shutil.which("ffmpeg"):
    path = os.path.join(TMP, "repost.mp4")

    def write(mode):
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", f"1/{STEP}", "-i", "-",
                              "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-g", "1", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
        for t in range(0, SECS, STEP):
            p.stdin.write(picture(float(t), msgs, mode).tobytes())
        p.stdin.close()
        p.wait()

    write("move")
    wd = os.path.join(TMP, "work", "v")
    os.makedirs(wd)
    logs = []
    t0 = time.time()
    f = sc.ensure(wd, path, SECS, logs.append)
    print(f"  read from the file in {time.time() - t0:.1f} s")
    check("the same from a video file", f["found"] and len(f["boxes"]) >= 2 and any("it moved" in m for m in logs), logs)
    t0 = time.time()
    check("and kept: opening it again doesn't look again", sc.ensure(wd, path, SECS) == f and time.time() - t0 < 0.2)
    check("a different file isn't given its answer", (os.truncate(path, os.path.getsize(path) - 100), sc.load(wd, path))[1] is None)
    logs.clear()
    check("a file that can't be read doesn't stop the video opening",
          (sc.ensure(os.path.join(TMP, "work"), os.path.join(TMP, "gone.mp4"), SECS, logs.append) or {}).get("found") in (None, False), logs)

    def cancel():
        raise engine.Cancelled()

    write("move")
    try:
        sc.ensure(os.path.join(TMP, "work"), path, SECS, check=cancel)
        check("Cancel ends it", False)
    except engine.Cancelled:
        check("Cancel ends it", True)
else:
    print("(no FFmpeg here: reading a file is skipped)")

shutil.rmtree(TMP, ignore_errors=True)
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
