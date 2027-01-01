"""
Unit tests for 3.9 framing: finding faces, following one smoothly (no jitter, no whip pans, holding
through a moment it's hidden, falling back when unsure), picking who to follow, spotting a facecam,
the crop expression ffmpeg gets, captions moving off the face, and saved framings.

  python tests/test_framing.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import engine  # noqa: E402
import exports  # noqa: E402
import framing  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


FPS = framing.SAMPLE_FPS


def face_at(cx, cy=0.4, w=0.12, h=0.2, sc=0.99):
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, sc)


# ---------------------------------------------------------------- the detector itself
face = np.load(os.path.join(HERE, "assets", "face96.npz"))["face"]
rng = np.random.default_rng(1)


def frame_with(x, y):
    f = rng.integers(60, 120, (framing.IN_H, framing.IN_W, 3), dtype=np.uint8)
    f[y:y + face.shape[0], x:x + face.shape[1]] = face
    return f


if framing.available():
    d = framing.detect(np.stack([frame_with(20, 60), frame_with(200, 60), rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)]))
    check("finds a face", len(d[0]) == 1 and d[0][0][4] > 0.9, d[0])
    cx0, cx1 = (d[0][0][0] + d[0][0][2]) / 2 if d[0] else 0, (d[1][0][0] + d[1][0][2]) / 2 if d[1] else 0
    check("in the right place", 0.1 < cx0 < 0.3 and 0.65 < cx1 < 0.85, (cx0, cx1))
    check("nothing in noise", d[2] == [], d[2])
    big = np.zeros((1, framing.IN_H * 2, framing.IN_W * 2, 3), dtype=np.uint8) + 90
    big[0, 30:30 + face.shape[0] // 2, 560:560 + face.shape[1] // 2] = face[::2, ::2]   # a small face, top right
    fine = framing.detect_fine(big)
    check("small faces found by looking at each quarter", len(fine[0]) == 1 and fine[0][0][0] > 0.8, fine[0])
else:
    check("face model is bundled", False, "src/models/face missing")

# ---------------------------------------------------------------- following
# the streamer walks from left to right over 10 s, then stands still
dets = [[face_at(0.2 + min(i / FPS, 10) * 0.05)] for i in range(int(20 * FPS))]
r = framing.follow(dets, FPS, crop_frac=0.32)
xs = [x for _, x in r["path"]]
check("follows the face", r["path"] and abs(xs[-1] - 0.7) < 0.05 and xs[0] < 0.3, (xs[0], xs[-1]))
speed = max(abs(b - a) / (tb - ta) for (ta, a), (tb, b) in zip(r["path"], r["path"][1:]))
check("never pans faster than the limit", speed <= framing.MAX_SPEED + 1e-6, speed)
check("high confidence", r["confidence"] > 0.8, r["confidence"])

# jitter: a face that wobbles a little doesn't move the crop
wob = [[face_at(0.5 + 0.015 * np.sin(i))] for i in range(80)]
r = framing.follow(wob, FPS, crop_frac=0.32)
xs = [x for _, x in r["path"]]
check("small wobbles don't move the crop", max(xs) - min(xs) < 0.01, (min(xs), max(xs)))

# a false detection for one frame doesn't yank the crop
spike = [[face_at(0.3)] for _ in range(40)]
spike[20] = [face_at(0.9, sc=0.8)]
r = framing.follow(spike, FPS, crop_frac=0.32)
check("a one-frame glitch is ignored", max(x for _, x in r["path"]) < 0.33, r["path"])

# hidden for 1.5 s: holds where it was
hid = [[face_at(0.3)] for _ in range(20)] + [[] for _ in range(6)] + [[face_at(0.3)] for _ in range(20)]
r = framing.follow(hid, FPS, crop_frac=0.32)
check("holds still while the face is hidden", all(abs(x - 0.3) < 0.02 for _, x in r["path"]), r["path"])

# gone for good: eases back to your focus point, not a jump
gone = [[face_at(0.25)] for _ in range(30)] + [[] for _ in range(40)]
r = framing.follow(gone, FPS, fallback=0.6, crop_frac=0.32)
xs = [x for _, x in r["path"]]
check("face gone: eases back to the focus point", abs(xs[-1] - 0.6) < 0.05 and max(abs(b - a) for a, b in zip(xs, xs[1:])) < 0.12, xs[-4:])

# low confidence: no path, crop stays put
few = [[face_at(0.5)] if i % 6 == 0 else [] for i in range(60)]
r = framing.follow(few, FPS, crop_frac=0.32)
check("face seen too rarely: crop stays put", r["path"] == [] and "stays put" in r["reason"], r["reason"])
check("no faces: says so", framing.follow([[] for _ in range(20)], FPS)["reason"] == "No face found")

# a facecam face (small, never moves) is not followed
cam = [[(0.86, 0.05, 0.92, 0.15, 0.99)] for _ in range(40)]
r = framing.follow(cam, FPS, crop_frac=0.32)
check("doesn't crop to a facecam in the corner", r["path"] == [] and "facecam" in r["reason"], r["reason"])

# crop never goes past the edge
edge = [[face_at(0.02)] for _ in range(20)]
r = framing.follow(edge, FPS, crop_frac=0.32)
check("crop stays inside the frame", all(x >= 0.16 - 1e-6 for _, x in r["path"]), r["path"][:2])

# who to follow
two = [[face_at(0.2, w=0.08), face_at(0.75, w=0.15)] for _ in range(20)]
pick = lambda t, pt=(0.5, 0.4): framing.follow(two, FPS, target=t, point=pt, crop_frac=0.32)["path"][-1][1]  # noqa: E731
check("automatic: the biggest face", abs(pick("auto") - 0.75) < 0.05)
check("left-most and right-most person", abs(pick("left") - 0.2) < 0.05 and abs(pick("right") - 0.75) < 0.05, (pick("left"), pick("right")))
check("nearest to the focus point", abs(pick("point", (0.1, 0.4)) - 0.2) < 0.05)

# several people
duo = [[face_at(0.42, w=0.08), face_at(0.58, w=0.08)] for _ in range(24)]
r = framing.follow(duo, FPS, crop_frac=0.32)
check("two people side by side are framed together", abs(r["path"][-1][1] - 0.5) < 0.03 and "both" in r["reason"],
      (r["path"][-1], r["reason"]))
apart = [[face_at(0.15, w=0.1), face_at(0.85, w=0.1)] for _ in range(24)]
r = framing.follow(apart, FPS, crop_frac=0.32)
xs = [x for _, x in r["path"]]
check("too far apart to fit: stays on one person, no swapping", max(xs) - min(xs) < 0.02 and "both" not in r["reason"], xs)
# a speaker change: A talks alone, then B is there too and A is missed now and then, then A leaves
a_, b_ = face_at(0.25, w=0.1), face_at(0.78, w=0.1)
seq = [[a_] for _ in range(16)] + [[a_, b_] if i % 3 else [b_] for i in range(16)] + [[b_] for _ in range(24)]
r = framing.follow(seq, FPS, crop_frac=0.32)
mid = framing.path_at(r["path"], 31 / FPS)
check("a second person and a missed frame don't pull the crop away", mid < 0.35, round(mid, 3))
check("once the first person has gone, the crop moves to the other", r["path"][-1][1] > 0.7, r["path"][-1])
check("and never whips across", max(abs(b - a) for (_, a), (_, b) in zip(r["path"], r["path"][1:])) <= framing.MAX_SPEED * 0.5 + 1e-6)

# ---------------------------------------------------------------- cuts, turned heads (4.41)
# an edited video: the face on the left for 4 s, then a cut to a shot with them on the right
shots = [[face_at(0.25)] for _ in range(int(4 * FPS))] + [[face_at(0.75)] for _ in range(int(4 * FPS))]
panned = framing.follow(shots, FPS, crop_frac=0.32)
r = framing.follow(shots, FPS, crop_frac=0.32, cuts=[4.1])
at = lambda res, t: framing.path_at(res["path"], t)  # noqa: E731
check("without the cut the crop pans across, the face out of it for a while",
      abs(at(panned, 4.1) - 0.75) > 0.16, round(at(panned, 4.1), 3))
check("the crop jumps at the cut, as the video does", abs(at(r, 4.08) - 0.25) < 0.02 and abs(at(r, 4.1) - 0.75) < 0.02,
      (round(at(r, 4.08), 3), round(at(r, 4.1), 3)))
check("and says so", r["cuts"] == 1 and "cut" in r["reason"], r["reason"])
check("each shot holds still on its face", all(abs(x - (0.25 if t < 4.1 else 0.75)) < 0.02 for t, x in r["path"]), r["path"])
nobody = [[face_at(0.3)] for _ in range(int(4 * FPS))] + [[] for _ in range(int(3 * FPS))]
r = framing.follow(nobody, FPS, fallback=0.6, crop_frac=0.32, cuts=[4.0])
check("a shot with nobody in it goes to the focus point at the cut", abs(at(r, 4.5) - 0.6) < 0.01, round(at(r, 4.5), 3))
# a turned head scores lower: it keeps the face followed, but a weak face elsewhere isn't followed
turned = [[face_at(0.3)] for _ in range(8)] + [[face_at(0.3, sc=0.65)] for _ in range(40)]
check("a weaker detection keeps the face followed", framing.follow(turned, FPS, crop_frac=0.32)["coverage"] == 1.0)
stray = [[face_at(0.3)] for _ in range(8)] + [[face_at(0.8, sc=0.65)] for _ in range(40)]
check("a weak face somewhere else isn't followed", framing.follow(stray, FPS, crop_frac=0.32)["coverage"] < 0.2)
# cuts: the picture and its colours both change at once; a camera moving keeps its colours
calm = np.random.default_rng(4).integers(0, 255, (9, 16, 3), dtype=np.uint8)
other = np.random.default_rng(9).integers(0, 255, (9, 16, 3), dtype=np.uint8)
big_ = lambda small: np.kron(small, np.ones((27, 20, 1), dtype=np.uint8))[:240, :320]  # noqa: E731
frames = np.stack([big_(calm)] * 6 + [big_(other)] * 6)
# Exercise every bin boundary, including black and white, against the original histogram.
ramp = np.repeat(np.arange(256, dtype=np.uint8), 8).reshape(1, 256, 8, 1).repeat(8, axis=1).repeat(3, axis=3)
for test_frames in (frames, ramp):
    check("cut histograms and brightness agree exactly with the float path",
          all(np.array_equal(a, b) and np.array_equal(c, d)
              for (a, c), (b, d) in zip(framing.thumbs(test_frames), framing.thumbs(test_frames.astype(np.float32)))))
check("a cut is found", framing.find_cuts(framing.thumbs(frames)) == [6], framing.find_cuts(framing.thumbs(frames)))
moving = np.stack([np.roll(big_(calm), 24 * k, axis=1) for k in range(12)])
check("a camera moving isn't a cut", framing.find_cuts(framing.thumbs(moving)) == [])
check("nor is a still shot", framing.find_cuts(framing.thumbs(np.stack([big_(calm)] * 12))) == [])

# ---------------------------------------------------------------- ffmpeg expression and paths
e = framing.x_expr([(0, 0.5), (1, 0.6), (2, 0.6)], 1920, 608)
check("crop expression moves between keyframes, held after the last, inside the frame",
      "656.0+192.0000*(t-0.000)" in e and "if(gte(t,2.000),848.0" in e and e.startswith("'clip(") and e.endswith(",0,1312)'"), e)
# FFmpeg 8+ refuses expressions nested over ~100 levels: an hour of keyframes stays far below that
long_e = framing.x_expr([(i * 0.5, 0.5 + 0.4 * ((i % 7) / 7 - 0.5)) for i in range(7200)], 1920, 608)
check("a long path's expression stays shallow", framing.expr_depth(long_e) <= 20, framing.expr_depth(long_e))
check("malformed keyframes are dropped", framing.clean_path([(0, 0.5), (1, None), ("x", 1), (2, float("nan")), (3,),
                                                             (float("inf"), 0.2), (4, 1.7), (4, 0.9)]) == [(0.0, 0.5), (4.0, 0.9)])
check("a path with nothing usable: no expression", framing.x_expr([(0, float("nan"))], 1920, 608) is None)
check("repeated times don't divide by zero", "inf" not in framing.x_expr([(0, 0.2), (0, 0.4), (1, 0.6), (1, 0.6)], 1920, 608))
check("one keyframe: a fixed crop", framing.x_expr([(0, 0.5)], 1920, 608) == "656")
p = [(0, 0.2), (2, 0.4), (4, 0.4)]
check("position at a time", abs(framing.path_at(p, 1) - 0.3) < 1e-9 and framing.path_at(p, 9) == 0.4)
sh = framing.shift(p, 1.0, 2.0)
check("part of a path, from 0", sh[0] == (0.0, 0.3) and sh[-1][0] == 2.0 and abs(sh[-1][1] - 0.4) < 1e-9, sh)
o = engine.RenderOpts(layout="full")
f, _ = engine.build_filter({"width": 1920, "height": 1080}, o, [(0, 0.3), (1, 0.4)])
check("the render crops along the path", "crop=608:1080:'clip(if(" in f, f[:80])
f, _ = engine.build_filter({"width": 1920, "height": 1080}, engine.RenderOpts(layout="cam", cam=(0.8, 0.0, 0.2, 0.35)))
check("facecam only fills the frame with the camera", f.startswith("[0:v]scale=1920:1080,crop=384:378:1536:0,scale=1080:1920"), f[:60])
# a live recording that crosses a Twitch ad break changes resolution part-way: every layout first brings
# frames back to the size its crops were worked out for, or the render fails ("Error reinitializing filters")
lay = {k: engine.build_filter({"width": 1920, "height": 1080}, engine.RenderOpts(layout=k), [(0, 0.3), (1, 0.4)] if k == "full" else None)[0]
       for k in ("split", "full", "cam", "blur", "square", "square_cam")}
check("every layout scales frames to the probed size first", all(v.startswith("[0:v]scale=1920:1080,") and v.count("[0:v]") == 1
                                                                 for v in lay.values()), {k: v[:40] for k, v in lay.items()})
f, _ = engine.build_filter({"width": 1920, "height": 1080}, engine.RenderOpts(layout="square", game_x=0.5))
check("Square blur crops a centred square and lays it on the blurred copy", "crop=1080:1080:420:0,scale=1080:1080" in f
      and "boxblur" in f and "overlay=(W-w)/2:(H-h)/2" in f, f)
check("crop width for the shape", abs(framing.crop_frac({"width": 1920, "height": 1080}, o) - 0.3164) < 0.001)

# ---------------------------------------------------------------- facecam and captions
cam_dets = [[(0.86 + rng.normal(0, 0.003), 0.05, 0.92, 0.15, 0.99)] for _ in range(20)]
fc = framing.find_facecam(cam_dets)
check("spots a facecam and boxes head and shoulders", fc and fc["cam"][0] + fc["cam"][2] > 0.99 and fc["cam"][1] == 0.0
      and fc["cam"][2] < 0.3, fc)
filling = [[(0.5 - 0.08 + rng.normal(0, 0.004), 0.2, 0.5 + 0.08, 0.58, 0.99)] for _ in range(20)]
check("6.26.0: a person whose camera fills the screen isn't a facecam", framing.find_facecam(filling) is None, framing.find_facecam(filling))
gaming = [[(0.86, 0.05, 0.92, 0.15, 0.8), (0.3 + 0.03 * i, 0.3, 0.42 + 0.03 * i, 0.5, 0.99)] if i % 2 else [(0.86, 0.05, 0.92, 0.15, 0.8)] for i in range(20)]
check("a surer face in the game doesn't hide the facecam", (framing.find_facecam(gaming) or {"cam": [0]})["cam"][0] > 0.7, framing.find_facecam(gaming))
quick = [[face_at(0.25)] for _ in range(24)] + [[face_at(0.7)] for _ in range(24)]
q_ = framing.follow(quick, FPS, crop_frac=0.32)["path"]
check("6.26.0: the same person moving fast is followed at once, not 1.5 s later", abs(framing.path_at(q_, 24 / FPS + 1.4) - 0.7) < 0.16,
      round(framing.path_at(q_, 24 / FPS + 1.4), 3))
check("a moving face isn't a facecam", framing.find_facecam([[face_at(0.1 + i * 0.04)] for i in range(20)]) is None)
check("captions move off the face", framing.caption_y(0.7, 0.2, 1920, 1344) != 1344)
check("captions stay put when the face is elsewhere", framing.caption_y(0.2, 0.15, 1920, 1344) == 1344)
_, cy = engine.build_filter({"width": 1920, "height": 1080}, o, [(0, 0.5)], {"face_y": 0.68, "face_h": 0.25})
top, bot = (0.68 - 0.25 * 0.7) * 1920, (0.68 + 0.25 * 0.9) * 1920
check("render captions avoid the face", cy <= top - 140 or cy >= bot + 140, (cy, top, bot))

# ---------------------------------------------------------------- a real video: a cut and a wide shot (needs FFmpeg)
try:
    _ff = engine.ffmpeg()
except Exception:
    _ff = None
if _ff and framing.available():
    vid = os.path.join(tempfile.mkdtemp(prefix="vc_framing_"), "shots.mp4")
    W_, H_ = 960, 540
    p = subprocess.Popen([_ff, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W_}x{H_}", "-r", "15",
                          "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", vid], stdin=subprocess.PIPE)
    truth = []
    # a close shot on the left, a cut to the right, then a wide shot: a face 1/11 of the picture's height on the left
    for secs, cx_, scale, seed in ((3, 0.25, 1.0, 1), (3, 0.72, 1.0, 2), (3, 0.22, 0.5, 3)):
        bg = np.kron(np.random.default_rng(seed).integers(0, 255, (9, 16, 3), dtype=np.uint8),
                     np.ones((60, 60, 1), dtype=np.uint8))
        f_ = face if scale == 1.0 else face[::2, ::2]
        im = bg.copy()
        x0, y0 = int(cx_ * W_ - f_.shape[1] / 2), int(H_ * 0.35)
        im[y0:y0 + f_.shape[0], x0:x0 + f_.shape[1]] = f_
        for _ in range(secs * 15):
            p.stdin.write(im.tobytes())
            truth.append((cx_, f_.shape[1] / W_))
    p.stdin.close()
    p.wait()
    info_ = {"width": W_, "height": H_}
    o_ = engine.RenderOpts(layout="full", track="auto")
    cf_ = framing.crop_frac(info_, o_)
    res = framing.track(vid, 0.0, 9.0, info_, o_)
    inside = sum(1 for k, (c_, w_) in enumerate(truth)
                 if abs(framing.path_at(res["path"], k / 15) - c_) + w_ / 2 <= cf_ / 2) / len(truth) if res["path"] else 0
    check("both cuts are found, to the frame or so", res.get("cuts") == 2
          and all(abs(a - b) < 0.1 for a, b in zip([t2 for (t, _), (t2, _) in zip(res["path"], res["path"][1:]) if t2 - t < 0.025],
                                                    [3.0, 6.0])), res["path"])
    check("the whole face is in the crop in nearly every frame (48% before 4.41: it panned across cuts, and the wide "
          "shot's face was too small to find)", inside > 0.95, round(inside, 3))
else:
    print("[skip] no FFmpeg: framing a real video not checked")

# ---------------------------------------------------------------- Auto-frame for the layout you're on (4.42)
CAM_FOUND = {"layout": "split", "cam": [0.8, 0.0, 0.2, 0.35], "track": "off", "confidence": 1.0, "reason": "Found a facecam"}
PERSON = {"layout": "full", "track": "auto", "confidence": 0.9, "face_x": 0.31, "face_y": 0.4, "reason": "A person fills the frame"}
NOBODY = {"layout": "full", "track": "off", "confidence": 1.0, "reason": "No face on screen"}
DEF = list(framing.DEFAULT_CAM)
check("nobody chose a layout: Auto-frame picks it (as before)",
      framing.fit(CAM_FOUND, "split", DEF, picked=False)["set"] == {"layout": "split", "layout_auto": True, "cam": CAM_FOUND["cam"],
                                                                   "cams": [], "track": "off"}
      and framing.fit(PERSON, "split", DEF, picked=False)["set"]["layout"] == "full")
check("... and a wide frame becomes tall for Cam + game", framing.fit(CAM_FOUND, "split", DEF, picked=False, aspect="16:9")["set"]["aspect"] == "9:16")
check("untouched: picked by Auto-frame, or Cam + game with the box in its corner",
      framing.untouched("full", None, True) and framing.untouched("split", DEF) and not framing.untouched("split", [0.7, 0, 0.3, 0.3])
      and not framing.untouched("cam", DEF) and not framing.untouched("blur", DEF))
r = framing.fit(CAM_FOUND, "square_cam", DEF)
check("Square blur cam only keeps the layout and boxes the camera", r["set"] == {"cam": CAM_FOUND["cam"], "cams": []}, r)
r = framing.fit(CAM_FOUND, "cam", DEF)
check("Cam only stays Cam only, with the facecam boxed (it switched to Cam + game)", r["set"] == {"cam": CAM_FOUND["cam"], "cams": []}, r)
check("Cam + game you chose: boxed, the layout kept", "layout" not in framing.fit(CAM_FOUND, "split", [0.7, 0.1, 0.2, 0.2])["set"])
r = framing.fit(PERSON, "cam", DEF)
check("Cam only with no facecam: nothing changes, and it says why", r["set"] == {} and "No facecam" in r["note"], r)
check("Whole frame: follows a person", framing.fit(PERSON, "full")["set"] == {"track": "auto"})
check("Whole frame: a facecam stream doesn't switch layout", framing.fit(CAM_FOUND, "full")["set"] == {})
for lay in ("blur", "square"):
    check(f"{lay}: centred on the person", framing.fit(PERSON, lay)["set"] == {"game_x": 0.31})
    check(f"{lay}: nobody, nothing changes", framing.fit(NOBODY, lay)["set"] == {} and framing.fit(NOBODY, lay)["note"])
# opening a video runs it by itself: it only fills in what nobody set
check("opening a video: a facecam box still in its corner is boxed (Cam only too)",
      framing.fit(CAM_FOUND, "cam", DEF, auto=True)["set"] == {"cam": CAM_FOUND["cam"], "cams": []})
check("opening a video: a box you drew is kept", framing.fit(CAM_FOUND, "cam", [0.7, 0.1, 0.2, 0.2], auto=True)["set"] == {})
check("opening a video: Follow face and your focus point are left alone",
      framing.fit(PERSON, "full", auto=True)["set"] == {} and framing.fit(PERSON, "square", auto=True)["set"] == {})
check("nothing to suggest says why", framing.fit({"layout": "", "reason": "Face finding isn't available"}, "cam")["note"]
      == "Face finding isn't available")

if _ff and framing.available():
    # a long video's frames: a few FFmpegs at once, each decoding only the keyframe it lands on (4.42; one at a
    # time, each decoding up to 2 s of frames to reach the exact moment, took seconds on a long VOD)
    import time
    vid = os.path.join(tempfile.mkdtemp(prefix="vc_spread_"), "cam.mp4")
    subprocess.run([_ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=60", "-loop", "1", "-i",
                    os.path.join(HERE, "assets", "face.jpg"), "-filter_complex",
                    "[1]scale=160:200[f];[0][f]overlay=x='W-w-30+8*sin(2*t)':y='30+5*sin(1.3*t)':eval=frame:shortest=1[v]", "-map", "[v]", "-t", "60",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-pix_fmt", "yuv420p", vid], check=True, timeout=300)
    t0 = time.time()
    fr = framing.read_spread(vid, 60.0)
    took = time.time() - t0
    check("a facecam is found from 24 frames read at once", fr.shape[0] == 24
          and (framing.find_facecam(framing.detect_fine(fr)) or {}).get("cam", [0])[0] > 0.7, (fr.shape, took))
    real_run = framing.procjob.run
    fast_tries = []

    def no_keyframes(cmd, **kw):           # as for a file whose keyframes aren't marked: the fast read gives nothing
        if "-skip_frame" in cmd:
            fast_tries.append(1)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        return real_run(cmd, **kw)
    framing.procjob.run = no_keyframes
    try:
        got = framing.read_spread(vid, 60.0, 4)
    finally:
        framing.procjob.run = real_run
    check("a file whose keyframes can't be found the fast way is read exactly", got.shape[0] == 4 and len(fast_tries) == 4,
          (got.shape, len(fast_tries)))
    d = tempfile.mkdtemp(prefix="vc_suggest_")
    first = framing.suggest(vid, 60.0, cache_dir=d)
    check("Auto-frame's look is saved (with where the person and other faces are)", first.get("v") == framing.LOOK_V and first.get("layout") == "split"
          and framing.suggest(vid, 60.0, cache_dir=d) == first, first)
    # 6.69.1: a live stream's moments are videos in one folder: each has its own facecam, not the first one's
    other = os.path.join(d, "moment_0002.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", vid, "-vf", "hflip", "-c:v", "libx264", "-preset", "ultrafast", other], check=True)
    second = framing.suggest(other, 60.0, cache_dir=d)
    check("another video in the same folder gets its own look", second.get("cam") and abs(second["cam"][0] - (1 - first["cam"][0] - first["cam"][2])) < 0.03
          and framing.suggest(vid, 60.0, cache_dir=d) == first, (first.get("cam"), second.get("cam")))

# ---------------------------------------------------------------- saved framings
saved = exports.clean({"frame_presets": [{"name": "Cam right", "opts": {"layout": "split", "cam": [0.8, 0, 0.2, 0.35], "bad": 1,
                                                                        "track": "off"}}, {"name": "x", "opts": {"cam": [1, 2]}}]})
check("saved framings keep only framing settings", saved["frame_presets"][0] == {"name": "Cam right", "opts": {
    "layout": "split", "cam": [0.8, 0.0, 0.2, 0.35], "track": "off"}} and saved["frame_presets"][1]["opts"] == {}, saved["frame_presets"])

# 4.49: every scene cut's exact moment in one FFmpeg run, the same as one run per cut
if _ff:
    _cv = os.path.join(tempfile.mkdtemp(prefix="vc_cuts_"), "cuts.mp4")
    subprocess.run([_ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3",
                    "-f", "lavfi", "-i", "color=c=red:s=640x360:r=30:d=2.37", "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=30",
                    "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=30:d=2.1", "-filter_complex",
                    "[2:v]trim=duration=2.53,setpts=PTS-STARTPTS[m];[0:v][1:v][m][3:v]concat=n=4:v=1[v]", "-map", "[v]",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-pix_fmt", "yuv420p", _cv], check=True)
    _th = []
    for _fr in framing.stream_frames(_cv, 0.5, 9.5):
        _th += framing.thumbs(_fr)
    _idx = framing.find_cuts(_th)
    _one = [framing.cut_time(_cv, 0.5, i) for i in _idx]
    _launches = []
    _real_run = framing.procjob.run


    def _counting_run(cmd, *a, **kw):
        _launches.append(cmd)
        return _real_run(cmd, *a, **kw)


    framing.procjob.run = _counting_run
    _many = framing.cut_times(_cv, 0.5, _idx)
    framing.procjob.run = _real_run
    check("three cuts found", len(_idx) == 3, _idx)
    check("their moments in one FFmpeg run", len(_launches) == 1, len(_launches))
    check("the same moments as one run per cut", _many == _one, (_many, _one))
    check("within a frame or two of the real cuts", all(abs(t - want) < 0.1 for t, want in zip(_many, (2.5, 4.87, 7.4))), _many)
else:
    print("[skip] no FFmpeg: cut moments in one run not checked")

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
