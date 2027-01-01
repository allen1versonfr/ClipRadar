"""
Facecams found by the real face finder in real files (test_framecams.py has the rules on made-up looks): a camera that
moves, a stream reacting to a video, thumbnails beside one, and the preview's boxes.

  python tests/test_framecams_video.py        (needs FFmpeg)
"""

from __future__ import annotations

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
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402
import camlearn  # noqa: E402
import engine  # noqa: E402
import framecams as fc  # noqa: E402
import framing  # noqa: E402
import previews  # noqa: E402
import server as S  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail != "" and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


if not (shutil.which("ffmpeg") and framing.available()):
    print("(no FFmpeg here: skipped)")
    sys.exit(0)
from fake_camera import H, MOVE, SECS, W, big, cam, game, img, stream  # noqa: E402

video = os.path.join(TMP, "stream.mp4")
stream(video)
t0 = time.time()
raw = fc.looks(video, 0, SECS, SECS, os.path.join(TMP, "cache"))
took = time.time() - t0
segs = fc.resolve(raw, 0, SECS)
check("both places found, and when it moved (to a tenth of a second)", len(segs) == 2 and abs(segs[1]["t"] - MOVE) < 0.11, segs)
print(f"  looked at in {took:.1f} s")
t0 = time.time()
fc.looks(video, 1.2, SECS - 0.5, SECS, os.path.join(TMP, "cache"))
check("a trimmed clip doesn't look again", time.time() - t0 < 0.2, time.time() - t0)
late = fc.resolve(fc.looks(video, 10.4, SECS, SECS, os.path.join(TMP, "cache")), 10.4, SECS)
check("6.40.3: a camera that moves in a clip's first second is boxed where it was until then", len(late) == 2
      and late[0]["rects"][0][1] > 0.6 and abs(late[1]["t"] - (MOVE - 10.4)) < 0.11, late)
a, b = segs[0]["rects"][0], segs[1]["rects"][0]
for k, box_ in ((0, a), (1, b)):
    f_ = segs[k]["faces"][0]
    check("6.40.3: someone swaying in their chair isn't taken for the camera's border: the box is as wide on both sides of them "
          + ("(small)" if not k else "(big)"), box_[0] + box_[2] - f_[0] >= 1.1 * f_[2], (box_, f_))
check("the boxes stay inside the camera's border", a[0] + a[2] <= 222 / W and a[1] >= 498 / H and b[0] >= 838 / W and b[1] + b[3] <= 402 / H, (a, b))

# 6.27.0: a stream that reacts to a video, found by the real face finder in a real file
react_mp4 = os.path.join(TMP, "react.mp4")
p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "5", "-i", "-",
                      "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-pix_fmt", "yuv420p", react_mp4], stdin=subprocess.PIPE)
for i in range(40 * 5):
    fr = np.roll(game[int(i / 10) % 6], (i * 7) % W, axis=1).copy()
    if i >= 90:
        fr[:] = (90, 120, 90)
        fr[:, 200:240] = (40, 60, 40)
        on = 560 + round(10 * np.sin(i / 4))
        fr[200:392, on:on + 192] = big[:192, :192]           # the video's own person, twice the size, in the middle
    cam(fr, 0, 500, 220, 220, img, (200, 40, 40), i / 5)
    p.stdin.write(fr.tobytes())
p.stdin.close()
p.wait()
seg_ = fc.resolve(fc.looks(react_mp4, 20, 40, 40, os.path.join(TMP, "cache2")), 20, 40)
check("in a real file: the streamer's box while they watch a video, not the person in it", len(seg_) == 1 and len(seg_[0]["rects"]) == 1
      and seg_[0]["rects"][0][0] < 0.05 and seg_[0]["rects"][0][0] + seg_[0]["rects"][0][2] <= 222 / W and seg_[0]["rects"][0][1] >= 498 / H, seg_)

# 6.40.3: a page of videos with the thumbnails of others down its side, a face on each
side_mp4 = os.path.join(TMP, "side.mp4")
p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "5", "-i", "-",
                      "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-pix_fmt", "yuv420p", side_mp4], stdin=subprocess.PIPE)
for i in range(48 * 5):
    t = i / 5
    fr = np.full((H, W, 3), 24, np.uint8)
    fr[40:560, 240:900] = np.roll(game[int(t / 2) % 6], (i * 7) % W, axis=1)[40:560, 240:900]
    for k in range(4):
        fr[20 + k * 170:170 + k * 170, 980:1260] = [(70, 90, 40), (90, 60, 120), (40, 100, 140), (130, 90, 50)][k]
        fr[35 + k * 170:35 + k * 170 + img.shape[0], 1000 + 30 * k:1000 + 30 * k + img.shape[1]] = img if k % 2 else img[:, ::-1]
    if t < 34:
        cam(fr, 0, 500, 220, 220, img, (200, 40, 40), t)
    p.stdin.write(fr.tobytes())
p.stdin.close()
p.wait()
c3 = os.path.join(TMP, "cache3")
boxes_ = lambda a, b: fc.resolve(fc.looks(side_mp4, a, b, 48, c3), a, b)  # noqa: E731
seg_ = boxes_(6, 30)
check("thumbnails beside a video aren't facecams: only the streamer's box", len(seg_) == 1 and len(seg_[0]["rects"]) == 1
      and seg_[0]["rects"][0][0] < 0.05 and seg_[0]["rects"][0][1] > 0.6, seg_)
look = framing.suggest(side_mp4, 48, c3)
check("nor does Auto-frame take one for the facecam", look["cam"][0] < 0.05 and all(h["face"][0] < 0.5 for h in look["homes"])
      and all(f[0] < 0.6 for fs in look["faces"] for f in fs), (look["cam"], [h["face"] for h in look["homes"]]))
seg_ = boxes_(40, 47)
check("with no camera on screen, a thumbnail isn't boxed instead", all(r_[0] < 0.6 for s_ in seg_ for r_ in s_["rects"]), seg_)

wdv = os.path.join(TMP, "work", "vid3")
os.makedirs(wdv)
pr = {"video": video, "info": dict(engine.probe(video)), "workdir": wdv, "streamer": "kai", "title": "t", "source": ""}
view = previews.cams_view(pr, 0, SECS, {"layout": "split"})
check("the preview gets the export's boxes", view["cams"] == previews._cams_for(pr, 0, SECS, S._ropts({"layout": "split", "cam_track": "auto"}))
      and [s["t"] for s in view["cams"]] == [s["t"] for s in segs] and "change" in view["reason"], view)
check("off: your own boxes, nothing looked for", previews._framing_for(pr, 0, SECS, S._ropts({"layout": "split"})) is None)
check("on, in Whole frame: nothing to follow", previews.follows(S._ropts({"layout": "full", "cam_track": "auto", "track": "off"})) == "")
got = previews.fix_framing(pr, 0, SECS, {"do": "learn", "t": 5, "box": [0.0, 0.69, 0.17, 0.31]})
check("a box drawn with following off teaches too", got["learned"] and camlearn.shape("kai") is not None, got)
camlearn.forget("vid3")

shutil.rmtree(TMP, ignore_errors=True)
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
