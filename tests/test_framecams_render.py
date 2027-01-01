"""
A facecam's boxes in the rendered file: in each layout with one, the picture changes when the camera does, every frame is
there, and the export's details say so.

  python tests/test_framecams_render.py        (needs FFmpeg)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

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
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402
import engine  # noqa: E402
import framing  # noqa: E402
import previews  # noqa: E402
import render  # noqa: E402
import server as S  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail != "" and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


if not (shutil.which("ffmpeg") and framing.available()):
    print("(no FFmpeg here: skipped)")
    sys.exit(0)
from fake_camera import RATE, stream  # noqa: E402

video = os.path.join(TMP, "stream.mp4")
stream(video)
wdv = os.path.join(TMP, "work", "vid3")
os.makedirs(wdv)
pr = {"video": video, "info": dict(engine.probe(video)), "workdir": wdv, "streamer": "kai", "title": "t", "source": ""}


def frame(path, t, w, h):
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    return np.frombuffer(out, np.uint8).reshape(h, w, 3)

def tint(px):
    """Which camera's background is in the picture: the small one's red, or the big one's blue."""
    r_, g_, b_ = (px[..., i].astype(int) for i in range(3))
    red, blue = int(((r_ > 170) & (g_ < 80) & (b_ < 80)).sum()), int(((b_ > 170) & (r_ < 80) & (g_ < 100)).sum())
    return "red" if red > 20 * blue + 200 else "blue" if blue > 20 * red + 200 else (red, blue)

start = 3.0
clip = previews._framing_for(pr, start, 20.0, S._ropts({"layout": "split", "cam_track": "auto"}))
cutat = clip["cams"][1]["t"]
for lay, extra in (("split", {}), ("split", {"punch": "strong", "punch_at": [4.0]}), ("cam", {}), ("square_cam", {})):
    out, diag = os.path.join(TMP, f"{lay}{len(extra)}.mp4"), {}
    o = render.RenderOpts(layout=lay, cam_track="auto", captions=False, hw_encode=False, speed="fast", **extra)
    render.render_clip(video, start, 20.0, out, o, framing=clip, diag=diag)
    inf = engine.probe(out)
    w, h = inf["width"], inf["height"]
    top, bottom = (0, h * 0.32) if lay == "split" else (h * 0.23, h * 0.77) if lay == "square_cam" else (0, h)
    seen = [tint(frame(out, t, w, h)[int(top):int(bottom)]) for t in (0.0, cutat - 0.15, cutat + 0.15, 16.5)]
    name = lay + (" with punch-in" if extra else "")
    check(f"{name}: the camera before and after it moves, changing at that moment", seen == ["red", "red", "blue", "blue"], seen)
    n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", out],
                       capture_output=True, text=True).stdout.strip().strip(",")
    check(f"{name}: every frame there, once", abs(int(n) - 17 * RATE) <= 1 and abs(inf["duration"] - 17) < 0.15, (n, inf["duration"]))
    check(f"{name}: said in the export's details, with no fallback", "following the facecam" in diag["layout_used"]
          and "failed" not in diag.get("fallback", ""), diag.get("layout_used"))

shutil.rmtree(TMP, ignore_errors=True)
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
