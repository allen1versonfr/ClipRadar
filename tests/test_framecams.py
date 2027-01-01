"""
Facecams that keep up by themselves (6.16.0): the box follows a camera that's moved and made bigger, at that moment, in
the preview's answer and in the rendered file; a guest gets a box and a face in a watched video doesn't; corrections hold
for the video and are learned from; picking who to follow; and nothing found leaves your boxes alone.

  python tests/test_framecams.py        (the rendering part needs FFmpeg)
"""

from __future__ import annotations

import os
from unittest import mock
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

import camlearn  # noqa: E402
import engine  # noqa: E402
import framecams as fc  # noqa: E402
import framing  # noqa: E402
import previews  # noqa: E402
import render  # noqa: E402
import server as S  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail != "" and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def face(cx, cy, w=0.06, h=0.11, sc=0.95):
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, sc)


def inside(box, f):
    return box[0] <= f[0] <= box[0] + box[2] and box[1] <= f[1] <= box[1] + box[3]


# ---------------------------------------------------------------- which faces are cameras
ts = [2.0 * i for i in range(20)]
A, B, G = (0.1, 0.8, 0.06, 0.11), (0.85, 0.2, 0.1, 0.18), (0.9, 0.8, 0.055, 0.1)
F = lambda c: face(*c)  # noqa: E731
places, on = fc.cameras(ts, [[F(A)] if i < 9 else [F(B)] for i in range(20)], [])
check("a camera that moves is two places, one after the other", len(places) == 2 and on[8] != on[9] and all(len(c) == 1 for c in on), on)
lean = [[face(0.1 + 0.02 * np.sin(i), 0.8 + 0.01 * np.cos(i), 0.06 + 0.008 * (i % 2))] for i in range(20)]
check("someone leaning about is one camera", len(fc.cameras(ts, lean, [])[0]) == 1)
duo = [[F(A), F(G)] for _ in range(20)]
video_wide = [[A, G]] * 5 + [[A]] * 10
check("a guest seen elsewhere in the video too gets a box", len(fc.cameras(ts, duo, video_wide)[1][5]) == 2)
check("a face in a video being watched doesn't", len(fc.cameras(ts, duo, [[A]] * 15)[1][5]) == 1)
gone = [[F(A)] if i % 3 else [] for i in range(20)]
check("a face hidden now and then keeps its box", {tuple(c) for c in fc.cameras(ts, gone, [])[1]} == {(0,)})
check("no faces, no cameras", fc.cameras(ts, [[] for _ in ts], [])[0] == [] and fc.cameras([], [], []) == ([], []))

# ---------------------------------------------------------------- the boxes
raw = {"cams": [{"face": list(A), "edges": None}, {"face": list(B), "edges": None}], "segs": [[100.0, [0]], [118.0, [1]]]}
segs = fc.resolve(raw, 103.0, 140.0)
check("the box changes when the camera does, in the clip's own time", [s["t"] for s in segs] == [0.0, 15.0]
      and inside(segs[0]["rects"][0], A) and inside(segs[1]["rects"][0], B), segs)
check("a clip after the move has only the new place", len(fc.resolve(raw, 125.0, 140.0)) == 1)
mine = [0.02, 0.62, 0.2, 0.36]
check("nothing found: no boxes, so Layout's are used", fc.resolve({"cams": [], "segs": []}, 0, 30) == [])
# 6.26.0: never the whole screen as a facecam
CLOSE = (0.5, 0.45, 0.3, 0.6)
for nm, c_ in (("close", CLOSE), ("sitting back", (0.5, 0.4, 0.16, 0.36)), ("off to a side", (0.2, 0.5, 0.25, 0.5))):
    b_ = fc.auto_box(c_)
    check(f"a full-screen camera, {nm}: a box around the person, not the whole screen", not fc.whole(b_) and b_[2] <= 0.55
          and b_[0] <= c_[0] - 0.6 * c_[2] and b_[0] + b_[2] >= c_[0] + 0.6 * c_[2], b_)
check("how you cut a small camera isn't put on a face filling the picture", not fc.whole(fc.auto_box(CLOSE, {"kw": 5, "kh": 4, "ox": .5, "oy": .4})))
pair = fc.resolve({"cams": [{"face": [0.35, 0.45, 0.24, 0.5]}, {"face": [0.65, 0.45, 0.2, 0.45]}], "segs": [[0.0, [0, 1]]]}, 0, 30)[0]["rects"]
check("nor two people filling it", not any(fc.whole(r_) for r_ in pair), pair)
yours = {"boxes": [{"face": list(CLOSE), "box": [0, 0, 1, 1]}], "added": []}
check("unless you drew it so on this video", fc.resolve({"cams": [{"face": list(CLOSE)}], "segs": [[0.0, [0]]]}, 0, 30, yours)[0]["rects"] == [[0, 0, 1, 1]])
rng_ = np.random.default_rng(3)
gray_ = np.stack([rng_.integers(0, 255, (24, 32), dtype=np.uint8).repeat(20, 0).repeat(20, 1) for _ in range(12)])
gray_[:, 300:, :200] = 90
gray_[:, 300:, 150:158] = 150                     # a shelf in the room behind them
e_ = fc._edges(gray_, (0.14, 0.8, 0.07, 0.16))
check("a camera's border is found where the game starts, whatever its colours, and not at a shelf in the room",
      e_ is not None and e_[0] == 0.0 and e_[3] == 1.0 and abs(e_[1] - 300 / 480) < 0.006 and abs(e_[2] - 200 / 640) < 0.005, e_)
rare = [[F(A)] if i % 4 == 0 else [] for i in range(20)]
check("a streamer who looks away a lot keeps their box, where their face usually is", len(fc.cameras(ts, rare, [[A]] * 8)[0]) == 1
      and fc.cameras(ts, rare, [])[0] == [])
both = {"cams": [{"face": [0.4, 0.5, 0.1, 0.2]}, {"face": [0.55, 0.5, 0.1, 0.2]}], "segs": [[0.0, [0, 1]]]}
one = fc.resolve(both, 0, 30)[0]["rects"]
check("two people in one camera share a box around both", len(one) == 1 and inside(one[0], (0.4, 0.5)) and inside(one[0], (0.55, 0.5)), one)
edged = fc.auto_box(A, None, [0.03, 0.7, 0.17, None])
check("held inside the camera's own border", edged[0] == 0.03 and edged[1] == 0.7 and abs(edged[0] + edged[2] - 0.17) < 1e-6, edged)
hair = face(0.85, 0.12, 0.06, 0.05, 0.9)
check("a 'face' in someone's hair isn't a second person", fc.people([F(B), hair]) == [F(B)] and len(fc.people([F(A), F(B), F(G)])) == 3)
check("one camera found as two is one box", len(fc.resolve({"cams": [{"face": list(B)}, {"face": [0.86, 0.16, 0.08, 0.15]}], "segs": [[0.0, [0, 1]]]}, 0, 30,
                                                        {"boxes": [{"face": list(B), "box": [0.7, 0, 0.3, 0.4]}], "added": []})[0]["rects"]) == 1)
w_ = fc.widen([0.8, 0.1, 0.1, 0.2], [0.7, 0.0, 1.0, 0.4], 1.0)
check("a box is widened to fill its place, inside the camera", w_ == [0.75, 0.1, 0.2, 0.2], w_)
w_ = fc.widen([0.8, 0.1, 0.1, 0.2], [0.78, 0.0, None, 0.4], 1.0)
check("never past the camera's border, or where it isn't known", w_ == [0.78, 0.1, 0.12, 0.2], w_)
w_ = fc.widen([0.8, 0.1, 0.1, 0.2], [0.7, 0.05, 1.0, 0.4], 0.25)
check("or made taller", w_[1] == 0.05 and w_[3] == 0.35 and w_[0] == 0.8, w_)
check("the shapes are the render's", [round(render.cam_shape(render.RenderOpts(layout=k), n), 2) for k, n in (("split", 1), ("split", 2), ("cam", 1), ("cam", 2), ("square_cam", 2))]
      == [1.7, 0.85, 0.56, 1.12, 2.0])
sh = fc.shift(fc.resolve(raw, 100.0, 140.0), 16.0, 6.0)
check("a stretch of the clip has its own times", [s["t"] for s in sh] == [0.0, 2.0], sh)

# ---------------------------------------------------------------- 6.27.0: told by their room
SW_, SH_ = fc.SW, fc.SH


def room_(seed, w, h):
    r_ = np.random.default_rng(seed)
    out_ = np.full((h, w), 90.0)
    for _ in range(4):
        x_ = int(r_.integers(0, w - 20))
        out_[:, x_:x_ + 18] += r_.choice([-45, 45])
    return out_


def look_(i, cams_, paused=False):
    """One look: a game that changes, with [(x, y, w, h in pixels, room, face or None)] over it, the later ones on top."""
    r_ = np.random.default_rng(5 if paused else 1000 + i)
    f_ = r_.integers(20, 235, (24, 32)).repeat(20, 0).repeat(20, 1).astype(float)
    for x_, y_, w_, h_, rm, fa in cams_:
        f_[y_:y_ + h_, x_:x_ + w_] = rm[:h_, :w_]
        if fa:
            cx_, cy_, fw_, fh_ = fa[0] * SW_, fa[1] * SH_, fa[2] * SW_, fa[3] * SH_
            who = f_[int(cy_ - fh_ * .55):int(cy_ + fh_ * .55), int(cx_ - fw_ / 2 + i % 3):int(cx_ + fw_ / 2 + i % 3)]
            stir = np.random.default_rng(7000 + i).integers(-30, 31, (60, 60)).repeat(8, 0).repeat(8, 1)     # their face moves
            who[:] = 135 + stir[:who.shape[0], :who.shape[1]]
    return f_.clip(0, 255).astype(np.uint8)


def through(video_, clip_):
    """The whole-video look and the clip's, as the app does them, on made-up looks: [(cams, faces seen)...] each."""
    g_, d_ = np.stack([look_(i, c) for i, (c, _) in enumerate(video_)]), [[F(f) for f in fs] for _, fs in video_]
    known_ = fc.homes(d_, g_)
    g2, d2 = np.stack([look_(100 + i, c) for i, (c, _) in enumerate(clip_)]), [[F(f) for f in fs] for _, fs in clip_]
    pl, on_ = fc.cameras([2.0 * i for i in range(len(clip_))], d2, [[fc._c(f) for f in fs] for fs in d_], g2, known_)
    return known_, pl, on_, framing.find_facecam(d_, g_, known_)


ME = (0.12, 0.8, 0.07, 0.16)
mycam = (0, 300, 160, 180, room_(1, 160, 180), ME)
HOST = (0.5, 0.45, 0.17, 0.38)
watched = (0, 0, SW_, SH_, room_(2, SW_, SH_), HOST)
nobody = (*mycam[:5], None)
react = [([watched, mycam], [HOST, ME] if i % 3 else [HOST]) for i in range(20)]
known, pl, on, vid = through([([mycam], [ME])] * 14 + react[:10], react)
check("reacting to a video: the streamer's camera, not the bigger face in the video", all(len(c) == 1 and fc.same_place(pl[c[0]]["face"], ME) for c in on),
      [(p["face"], p["weight"]) for p in pl])
check("and Auto-frame's box is on the streamer too", vid and inside(vid["cam"], ME) and not inside(vid["cam"], HOST), vid)
known, pl, on, vid = through(react, react)
check("even when the whole stream is one video", all(len(c) == 1 and fc.same_place(pl[c[0]]["face"], ME) for c in on)
      and vid and inside(vid["cam"], ME), (vid, [(p["face"], p["weight"]) for p in pl]))
known, pl, on, _ = through([([mycam], [ME])] * 14 + react[:10], [([watched, nobody], [HOST])] * 20)
check("and when the streamer looks away the whole clip: their room is still there", all(len(c) == 1 and fc.same_place(pl[c[0]]["face"], ME) for c in on), on)
YOU = (0.88, 0.2, 0.07, 0.16)
there = (480, 0, 160, 180, room_(3, 160, 180), YOU)
known, pl, on, _ = through([([mycam], [ME])] * 24, [([mycam], [ME])] * 6 + [([there], [YOU])] * 6 + [([mycam], [ME])] * 6)
at_ = ["me" if fc.same_place(pl[c[0]]["face"], ME) else "there" for c in on]
check("a camera moved and put back is followed there and back", at_ == ["me"] * 6 + ["there"] * 6 + ["me"] * 6, at_)
SHIFT = (ME[0] + 0.0625, *ME[1:])
nudged = (40, 300, 160, 180, mycam[4], SHIFT)
known, pl, on, _ = through([([mycam], [ME])] * 24, [([mycam], [ME])] * 9 + [([nudged], [SHIFT])] * 9)
e1, e2 = pl[on[0][0]]["edges"], pl[on[-1][0]]["edges"]
check("a camera nudged along: a box for each place, not one around both", on[0] != on[-1] and on[8] == on[0] and on[9] == on[-1]
      and abs(e1[2] - 160 / SW_) < 0.01 and abs(e2[0] - 40 / SW_) < 0.01, (on, e1, e2))
lit = [((*mycam[:4], mycam[4] + (35 if i % 4 == 0 else 0), ME), ME) for i in range(18)]
known, pl, on, _ = through([([mycam], [ME])] * 24, [([c], [f]) for c, f in lit])
check("lights changing in the room don't move the box", len({tuple(c) for c in on}) == 1, on)
half = np.stack([look_(i, [mycam], paused=True) for i in range(18)])
known = fc.homes([[F(ME)]] * 24, np.stack([look_(i, [mycam]) for i in range(24)]))
pl, on = fc.cameras([2.0 * i for i in range(18)], [[F(ME)]] * 18, [[ME]] * 24, half, known)
e_ = pl[on[0][0]]["edges"]
check("a paused game: the camera's border comes from the rest of the video", e_ and abs(e_[1] - 300 / SH_) < 0.01 and abs(e_[2] - 160 / SW_) < 0.01, e_)
bare = fc.auto_box(A, None, [None] * 4)
check("a cut-out camera with no border gets a closer box, head and all", bare[2] < fc.auto_box(A)[2] * 0.85 and bare[0] <= A[0] - 0.6 * A[2]
      and bare[1] <= A[1] - 0.65 * A[3] and bare[1] + bare[3] >= A[1] + 0.7 * A[3], bare)

# 6.40.3: a picture of a face, told from a face
rs_ = np.random.default_rng(8)
photo = rs_.integers(40, 210, (24, 20)).repeat(4, 0).repeat(4, 1).astype(np.uint8)
g_ = np.full((2, 480, 640), 60, np.uint8)
g_[:, 100:196, 100:180] = photo
PF = (140 / 640, 148 / 480, 80 / 640, 96 / 480)
check("a face that's exactly as it was is a picture", fc.is_still(g_[0], g_[1], PF) is True)
noisy = (g_[1] + rs_.normal(0, 2, g_[1].shape)).clip(0, 255).astype(np.uint8)
check("and so with a stream's noise on it, or the screen a bit darker", fc.is_still(g_[0], noisy, PF) is True and fc.is_still(g_[0], (g_[1] * .95).astype(np.uint8), PF) is True)
check("someone who moved a little isn't", fc.is_still(g_[0], np.roll(g_[1], (1, 2), (0, 1)), PF) is False)
check("too small or too plain: it can't say", fc.is_still(g_[0], g_[1], (.2, .3, .01, .01)) is None and fc.is_still(g_[0], g_[1], (.8, .8, .1, .1)) is None)
check("looks too close together say nothing", not fc._picture(g_, [0.0, 0.5], {"at": [0, 1], "face": PF})
      and fc._picture(np.stack([g_[0], noisy]), [0.0, 2.0], {"at": [0, 1], "face": PF}))


# A changing recommendations grid can replace every image before the old 1.5s comparison.
cards = np.stack([look_(i, []) for i in range(12)])
for i in range(len(cards)):
    cards[i, 100:196, 100:180] = np.roll(photo, 5 * (i // 3), axis=1)
check("a slideshow of thumbnails is not a moving person", fc._picture(cards, [0.5 * i for i in range(12)], {"at": list(range(12)), "face": PF}))
# Make the same choice when following in a full-frame crop, even with a larger still face.
# Regularly spaced samples can line up with a streamer's movement. Here the face
# comes back to its original position every other second but plainly moves between.
sway = np.stack([np.roll(g_[0], 8 * ((i // 2) % 2), axis=1) for i in range(24)])
seen_sway = [[F((PF[0] + 8 * ((i // 2) % 2) / 640, *PF[1:]))] for i in range(24)]
check("periodic head movement survives the video-wide layout check", framing.find_facecam(seen_sway, sway) is not None)

card_faces = [[F(PF), F(ME)] for _ in cards]
samples_ = [(i, g) for i, g in enumerate(cards)]
check("only the thumbnail is suppressed in automatic full-frame tracking",
      framing._static_faces(card_faces, samples_) == [[i, 0] for i in range(len(cards))])
check("the final unsampled frame also stays with the moving face",
      framing._static_faces(card_faces * 2, [(i * 2, frame) for i, frame in samples_]) == [[i, 0] for i in range(2 * len(cards))])

# The full-frame tracker keeps a tuple of sampled planes to avoid a second full-size copy.
frozen_ = [(i, g_[0]) for i in range(12)]
check("a frozen feed leaves both targets available", framing._static_faces(card_faces, frozen_) == [])


# A pale toy can be too plain for is_still. The stream around it moves, its own pixels do not.
toy = np.stack([look_(i, []) for i in range(12)])
toy[:, 100:196, 100:180] = 123 + photo // 16
check("a fixed low-contrast prop beside moving content is ignored", fc._picture(toy, list(range(12)), {"at": list(range(12)), "face": PF}))
check("a frozen whole video alone is inconclusive", not fc._picture(np.repeat(g_[:1], 8, axis=0), list(range(8)),
                                                                   {"at": list(range(8)), "face": PF}))
# Same face twice, once in a persistent webcam and once in an inset reaction video.
reacting = [([mycam, there], [ME, YOU]) for _ in range(18)]
_, ps, active, _ = through([([mycam], [ME])] * 20 + reacting[:4], reacting)
check("a short-lived reaction inset does not become the streamer's guest",
      all(len(ii) == 1 and fc.same_place(ps[ii[0]]["face"], ME) for ii in active), active)
_, ps, active, _ = through(reacting, reacting)
check("two persistent corner cameras still work", all(len(ii) == 2 for ii in active), active)
# Only one side has enough contrast to verify both perpendicular seams.
# The other guest has an independent motion border in the paused room.
primary = {"face": (0.1, 0.81, 0.04, 0.08), "panel": True, "steady": True, "own": True,
           "edges": [0, 0.64, 0.2, 1], "at": list(range(13)), "hits": 17, "presence": 0.46}
recurring = {"face": (0.82, 0.26, 0.07, 0.16), "steady": True, "own": True,
             "edges": [0.65, 0, 1, 0.56], "at": list(range(15)), "hits": 18, "presence": 0.75}
check("an established guest survives when only the opposite inset has two clear seams", fc._guest(recurring, primary))
check("a brief reaction panel stays out", not fc._guest(dict(recurring, at=[1, 2, 3, 4], hits=2, presence=0.1), primary))
check("a few weak hits on a prop do not outrank a persistent face",
      not fc._inset(dict(primary, scores=[0.77, 0.82, 0.85], panel=False)))

# A square camera in a corner and a wide camera midway down the side.
# Faces move inside the room while the desktop stays paused. The vertical
# stripe in the room is a shelf, not the end of the camera.
samples = np.full((10, SH_, SW_), 26, dtype=np.uint8)
samples[:, 316:, :126] = 172
samples[:, 316:, 100:102] = 104
for i, sample in enumerate(samples):
    sample[350:425, 24 + i:60 + i] = 90 + i * 9
points = list(range(len(samples)))
bounds = fc._panel(samples, (0.07, 0.82, 0.04, 0.09), points)
check("the whole inset, including the space above the head", bounds and np.allclose(bounds, [0, 316 / SH_, 126 / SW_, 1], atol=0.003), bounds)
check("a desk with no camera edges has no inset", fc._panel(np.full_like(samples, 28), ME, points) is None)
sample_ = np.full_like(samples, 24)
sample_[:, 170:308, -180:] = 182
mid_ = (0.84, 0.49, 0.043, 0.09)
side_ = fc._panel(sample_, mid_, points)
check("a side camera stops at both seams", side_ and np.allclose(side_, [460 / SW_, 170 / SH_, 1, 308 / SH_], atol=0.003), side_)
sample_[6:] = 24
check("the camera's two seams leave with it", side_ and fc._visible_panel(sample_, side_).tolist() == [True] * 6 + [False] * 4)
# Desktop sharing can leave a taskbar below the webcam. A mic cuts
# through part of its left side, but the inset reaches the screen edge.
shared = np.full_like(samples, 32)
shared[:, 290:437, :180] = 184
shared[:, 290:350, :12] = 70
shared[:, 459:] = 93
floating = fc._panel(shared, (0.15, 0.76, 0.06, 0.12), points)
check("a floating webcam stops above the desktop taskbar",
      floating and np.allclose(floating, [0, 290 / SH_, 180 / SW_, 437 / SH_], atol=0.003), floating)
# A thin black strip between a webcam and the screen's edge, beside a room full of other lines (6.51.1).
lined = np.zeros_like(samples)
lined[:, :150, :430] = 80
lined[:, 150:, 430:600] = 80
lined[:, :75, 430:634] = 12 + (np.arange(204) % 2 * 9).astype(np.uint8)
lined[:, 75:150, 430:634] = 2 + (np.arange(204) % 2 * 9).astype(np.uint8)
strip_ = fc._panel(lined, (0.83, 0.15, 0.045, 0.1), points)
check("a thin strip beside the webcam isn't part of it", strip_ and np.allclose(strip_, [430 / SW_, 0, 634 / SW_, 150 / SH_], atol=0.004), strip_)
# An outline that sways with the person is on one line in only some looks: it isn't where the webcam starts.
swaying = np.full_like(samples, 32)
swaying[:, 320:, :180] = 184
for i in range(len(swaying)):
    swaying[i, 330:470, :48 + (0, 3, 6, 3)[i % 4]] = 110
whole_ = fc._panel(swaying, (0.15, 0.82, 0.06, 0.12), points)
check("a swaying outline inside a webcam isn't its border", whole_ and whole_[0] == 0 and abs(whole_[2] - 180 / SW_) < 0.003, whole_)
# The same keyframe looked at several times isn't a person holding still.
rng_ = np.random.default_rng(3)
busy_ = rng_.integers(0, 255, (SH_, SW_), np.uint8)
again = np.stack([np.roll(busy_, 9 * (i // 4), axis=1) for i in range(16)])
spot = {"at": list(range(16)), "face": (0.5, 0.5, 0.1, 0.15), "all": [(0.5, 0.5, 0.1, 0.15)] * 16}
check("a moving person seen in repeated keyframes isn't a picture", not fc._picture(again, list(range(16)), spot))
# 6.70.1: webcams in each corner, small, usual and large, over a game: the whole webcam and no more.
def inset(box, people=True, door=None, n=10):
    """Looks at a game with a webcam at box [x1, y1, x2, y2]; door: a line down the room, this far across it."""
    r_ = np.random.default_rng(12)
    tiles = r_.integers(15, 70, (SH_ // 16, SW_ // 16), np.uint8).repeat(16, 0).repeat(16, 1)
    x1, y1, x2, y2 = [round(e * n_) for e, n_ in zip(box, (SW_, SH_, SW_, SH_))]
    fw, fh = (x2 - x1) // 5, (y2 - y1) // 3
    who = r_.integers(60, 130, (fh, fw), np.uint8)
    out = []
    for i in range(n):
        m = np.roll(tiles, 37 * i, axis=1).copy()
        m[y1:y2, x1:x2] = 170
        if door:
            m[y1:y2, x1 + round(door * (x2 - x1)):x2] = 225
        mx, my = (x1 + x2 - fw) // 2 + (i % 3 * 2 if people else 0), (y1 + y2 - fh) // 2
        m[my:my + fh, mx:mx + fw] = who
        out.append(m)
    return np.stack(out), ((x1 + x2) / 2 / SW_, (y1 + y2) / 2 / SH_, fw / SW_, fh / SH_)


for size, (w_, h_) in {"small": (0.17, 0.25), "usual": (0.23, 0.32), "large": (0.3, 0.4)}.items():
    for corner, (x_, y_) in {"top left": (0, 0), "top right": (1 - w_, 0), "bottom left": (0, 1 - h_), "bottom right": (1 - w_, 1 - h_)}.items():
        true_ = [x_, y_, x_ + w_, y_ + h_]
        got_ = fc._panel(*inset(true_), points)
        check(f"a {size} webcam, {corner}: the whole webcam", got_ and np.allclose(got_, true_, atol=0.006), (got_, true_))
# the room's door is as tall as the webcam, and the webcam goes on past it to the edge of the screen
true_ = [0.63, 0.0, 1.0, 0.375]
got_ = fc._panel(*inset(true_, door=0.87), points)
check("a door behind the streamer isn't the webcam's side", got_ and np.allclose(got_, true_, atol=0.006), got_)
# someone who barely moves: their webcam still does, a photo on a page doesn't
g_, f_ = inset([0, 0.68, 0.23, 1.0], people=False, n=16)
still_ = {"at": list(range(16)), "face": f_, "all": [f_] * 16}
check("a photo on a page is a picture", fc._picture(g_, [2.0 * i for i in range(16)], still_))
breathing = g_.copy()
breathing[::2, 340:352, 40:100] = 120
check("someone sitting very still in their webcam isn't", not fc._picture(breathing, [2.0 * i for i in range(16)], still_))
# 6.70.2: what the webcam finder got wrong on real clips, one of each.
def page(cams, n=16, back=30):
    """A still page with webcams on it, and the faces found: cams are (box, room's shade, [(face centre per look, face size)])."""
    r_ = np.random.default_rng(21)
    g = np.full((n, SH_, SW_), back, np.uint8)
    found = [[] for _ in range(n)]
    for box, shade, people_ in cams:
        x1, y1, x2, y2 = [round(e * n_) for e, n_ in zip(box, (SW_, SH_, SW_, SH_))]
        g[:, y1:y2, x1:x2] = shade
        for centres, (w, h) in people_:
            who = r_.integers(60, 130, (round(h * SH_), round(w * SW_)), np.uint8)
            for i, (cx, cy) in enumerate(centres):
                a, b = round((cy - h / 2) * SH_), round((cx - w / 2) * SW_)
                g[i, a:a + who.shape[0], b:b + who.shape[1]] = who
                found[i].append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, 0.99))
    return g, found


def boxes(g, found, often=True):
    wide = [[fc._c(f) for f in fs] if often else [] for fs in found]
    places, on = fc.cameras([2.0 * i for i in range(len(g))], found, wide, g, [], None)
    return [sorted(places[c]["edges"] for c in cams) for cams in on]


def near(got, true):
    return all(len(b) == len(true) and None not in sum(b, []) and np.allclose(b, sorted(true), atol=0.008) for b in got)


def sway(cx, cy, by=0.008):
    return [(cx + by * (i % 3 - 1), cy) for i in range(16)]


far = [0.706, 0.0, 1.0, 0.292]
row = [(sway(0.06, 0.9, 0.0015), (0.03, 0.06)), (sway(0.14, 0.9, 0), (0.03, 0.06)), (sway(0.22, 0.9, 0), (0.03, 0.06))]
got_ = boxes(*page([(far, 150, [(sway(0.85, 0.1), (0.024, 0.048))]), ([0.0, 0.7, 0.284, 1.0], 120, row)]))
check("a row of profile pictures isn't a webcam, the one across the page is", near(got_, [far]), got_[0])
main_, guest_ = [0.0, 0.73, 0.284, 1.0], [0.706, 0.229, 1.0, 0.521]
got_ = boxes(*page([(main_, 150, [(sway(0.09, 0.9), (0.034, 0.08))]), (guest_, 180, [(sway(0.855, 0.385)[:9] + sway(0.875, 0.45)[9:], (0.022, 0.046))])]))
check("a second webcam is found with the person far back in it", near(got_, [main_, guest_]), got_[0])
walks = [(0.78 + 0.004 * (i % 3), 0.1) if i < 8 else (0.87 + 0.004 * (i % 3), 0.13) for i in range(16)]
got_ = boxes(*page([(far, 150, [(walks, (0.034, 0.07))])]))
check("someone who crosses the room keeps one box on the same webcam", near(got_, [far]), got_)
halves = [[0.0, 0.25, 0.497, 0.747], [0.503, 0.25, 1.0, 0.747]]
got_ = boxes(*page([(halves[0], 120, [(sway(0.23, 0.5), (0.075, 0.136))]), (halves[1], 160, [(sway(0.766, 0.53), (0.035, 0.062))])], back=0), often=False)
check("a video call's two halves are both boxed whole, in the stream's only call", near(got_, halves), got_[0])
dark = [0.0, 0.28, 0.336, 0.646]
g_, found_ = page([(dark, 20, [(sway(0.15, 0.48), (0.045, 0.09))])], back=0)
g_[:, 100:134, :] = 8                             # the page above it is nearly as dark as the room
got_ = fc._panel(g_, (0.15, 0.48, 0.045, 0.09), list(range(16)))
check("a dark room on a dark page: the whole webcam", got_ and np.allclose(got_, dark, atol=0.006), got_)
# A stream that switches between a full-screen camera and a webcam in the corner (6.51.1).
rng2 = np.random.default_rng(5)
part, seen_ = [], []
for i in range(24):
    look = rng2.integers(20, 60, (SH_, SW_), np.uint8)
    corner = i % 4 == 0
    if corner:
        look[320:, :180] = 184
    x_, y_, w_, h_ = (0.14 + 0.002 * (i % 3), 0.82, 0.05, 0.11) if corner else (0.5, 0.45, 0.16, 0.36)
    fx, fy = int((x_ - w_ / 2) * SW_), int((y_ - h_ / 2) * SH_)
    look[fy:fy + int(h_ * SH_), fx:fx + int(w_ * SW_)] = rng2.integers(90, 160, (int(h_ * SH_), int(w_ * SW_)), np.uint8)
    part.append(look)
    seen_.append([(x_ - w_ / 2, y_ - h_ / 2, x_ + w_ / 2, y_ + h_ / 2, 0.99)])
part = np.stack(part)
some_ = framing.part_time_webcam(seen_, part)
check("a webcam that's only there part of the time is found, whole", some_ and np.allclose(some_["cam"], [0, 320 / SH_, 180 / SW_, 160 / SH_], atol=0.004)
      and some_["seen"] < 0.5, some_)
check("and isn't there when no look has one", framing.part_time_webcam([s for s in seen_ if s[0][0] > 0.3], part[[i for i in range(24) if i % 4]]) is None)
mostly = {"layout": "full", "track": "auto", "cam_some": [0, 0.6, 0.3, 0.4], "confidence": 1.0, "reason": ""}
check("Cam + game takes that box when you pick it", framing.fit(mostly, "split")["set"].get("cam") == [0, 0.6, 0.3, 0.4])
check("and Auto-frame still follows the person by itself", framing.fit(mostly, "split", picked=False)["set"].get("layout") == "full"
      and "cam" not in framing.fit(mostly, "split", picked=False)["set"])
panel_raw = {"cams": [{"face": list(mid_), "panel": True, "edges": side_, "track": []}], "segs": [[0.0, [0]]]}
panel_clip = fc.resolve(panel_raw, 0, 16, want=lambda n: 0.55)
check("the picker and export receive the whole webcam even in a narrow cell",
      side_ and panel_clip[0]["rects"] == [fc.panel_box(side_)] and "moves" not in panel_clip[0], panel_clip)
crop_ = [round(mid_[0] - mid_[2], 4), round(mid_[1] - mid_[3], 4), round(2 * mid_[2], 4), round(2 * mid_[3], 4)]
check("a correction made on this video still wins inside a detected webcam",
      fc.resolve(panel_raw, 0, 16, {"boxes": [{"face": list(mid_), "box": crop_}], "added": []})[0]["rects"] == [crop_])
# 6.70.1: what you drew on other videos used to cut the webcam, as soon as anything had been learned
for who_ in ("one", "two", "three"):
    camlearn.learn_box(who_, f"other {who_}", A, [0.0, 0.7, 0.16, 0.25])
check("the whole webcam, whatever boxes drawn on other videos taught", camlearn.shape("somebody new") is not None
      and fc.resolve(panel_raw, 0, 16, None, "somebody new", want=lambda n: 0.55)[0]["rects"] == [fc.panel_box(side_)])
for who_ in ("one", "two", "three"):
    camlearn.forget(f"other {who_}")
# a door in the room taken for the webcam's side in some looks; a toolbar above it isn't the webcam's top
check("a webcam has one width: the widest measured", fc._widest([0.63, 0, 0.9, 0.375], [[0.63, 0, 1.0, 0.375]]) == [0.63, 0, 1.0, 0.375]
      and fc._widest([0.74, 0, 1, 0.29], [[0.71, 0, 1.0, 0.29]])[0] == 0.71)
check("but not a page's line above or below it", fc._widest([0, 0.09, 0.29, 0.39], [[0, 0.06, 0.29, 0.39], [0, 0.3, 0.17, 0.6]]) == [0, 0.09, 0.29, 0.39])

# A browser player can carry a second, temporary inset while the
# streamer's own webcam is off. Neither should fill the rest of the clip.
page = {"face": (0.5, 0.5, 0.1, 0.22), "edges": [0.06, 0.16, 0.77, 0.87]}
short_panel = (0.82, 0.4, 0.05, 0.10)
small = np.full((16, SH_, SW_), 24, dtype=np.uint8)
small[:5, 96:325, 450:] = 149
for i, look in enumerate(small):
    look[182:241, 290:340] = 80 + 8 * i
    if i < 5:
        look[175:220, 511:540] = 72 + 12 * i
with mock.patch.object(fc, "_edges", side_effect=lambda frames, face, **kw: page["edges"] if face[0] < 0.6 else None):
    pl, on = fc.cameras([2 * i for i in range(16)], [[F(page["face"])] + ([F(short_panel)] if i < 5 else []) for i in range(16)],
                        [[] for _ in range(20)], small, [])
check("a temporary sidebar player does not become the webcam on an embedded video", not any(on), on)

# ---------------------------------------------------------------- 6.41.0: the camera's size, a bigger scene, a call, moving
SIZED = {"kw": 5.5, "kh": 4.5, "ox": 0.5, "oy": 0.45}         # how someone cuts a whole camera
b_ = fc.auto_box((0.12, 0.8, 0.05, 0.1), SIZED, [0.0, 0.62, 0.22, 1.0])
check("6.41.0: a box cut your way stays inside the camera's border", b_[0] >= 0 and b_[1] >= 0.62 and b_[0] + b_[2] <= 0.2201 and b_[1] + b_[3] <= 1.0001, b_)
b_ = fc.auto_box((0.5, 0.5, 0.05, 0.1), SIZED, [None] * 4)
check("and is as you cut it where there's no border", abs(b_[2] - 0.275) < 1e-6 and abs(b_[3] - 0.45) < 1e-6, b_)
side = {"cams": [{"face": [0.27, 0.5, 0.05, 0.1], "edges": [0.0, 0.3, 0.3, 0.7]}], "segs": [[0.0, [0]]]}
r_ = fc.resolve(side, 0, 30, want=lambda n: 0.3)[0]["rects"][0]
check("a box cut down to a tall cell keeps the face in the middle, not the box", abs(r_[2] / r_[3] - 0.3) < 0.01
      and r_[0] <= 0.27 - 0.025 and r_[0] + r_[2] >= 0.27 + 0.025, r_)
r_ = fc.resolve({"cams": [{"face": [0.6, 0.56, 0.24, 0.54], "edges": None}], "segs": [[0.0, [0]]]}, 0, 30, want=lambda n: 0.79)[0]["rects"][0]
check("nor is a close face's hair or chin cut off", r_[1] <= 0.56 - 0.27 and r_[1] + r_[3] >= 0.56 + 0.27, r_)
tiny = (0.05, 0.5, 0.01, 0.018)
check("a face the size of an avatar isn't a facecam", fc.cameras(ts, [[F(tiny)] for _ in ts], [[tiny]] * 9)[0] == [])

BIG = (0.55, 0.4, 0.2, 0.42)
bigcam = (0, 0, SW_, SH_, room_(9, SW_, SH_), BIG)
known, pl, on, _ = through([([mycam], [ME])] * 24, [([mycam], [ME])] * 8 + [([bigcam], [BIG])] * 8)
at_ = ["me" if fc.same_place(pl[c[0]]["face"], ME) else "big" for c in on]
check("a scene with the camera filling the picture: the box goes to them, not the empty corner", at_ == ["me"] * 8 + ["big"] * 8, at_)
poster = [([bigcam], [BIG, ME] if i % 4 == 0 else [BIG]) for i in range(16)]
known, pl, on, _ = through([([mycam], [ME])] * 24, poster)
check("a poster where the facecam usually is, behind a full-screen camera, isn't the facecam", all(fc.same_place(pl[c[0]]["face"], BIG) for c in on), on)
g_ = np.stack([look_(i, [mycam]) for i in range(12)])
check("a border from the rest of the video that would go through the face isn't used", fc._fill(None, {"edges": [None, ME[1] - 0.4 * ME[3], None, 1.0]}, g_, ME)
      == [None, None, None, 1.0])
LEFT, RIGHT = (0.27, 0.45, 0.08, 0.17), (0.73, 0.47, 0.07, 0.15)
call = [(30, 100, 260, 250, room_(11, 260, 250), LEFT), (350, 100, 260, 250, room_(12, 260, 250), RIGHT)]
known, pl, on, _ = through([([mycam], [ME])] * 20 + [(call, [LEFT, RIGHT])] * 4, [(call, [LEFT, RIGHT])] * 14)
check("a call, two cameras side by side: both of them", all(len(c) == 2 for c in on), on)

walk = {"cams": [{"face": [0.4, 0.4, 0.1, 0.2], "edges": [None] * 4, "track": [[100 + 2 * i, round(0.3 + 0.02 * i, 3), 0.4] for i in range(11)]}],
        "segs": [[90.0, [0]]]}
s_ = fc.resolve(walk, 100, 120)
m_ = s_[0]["moves"][0]
at_m = lambda t: float(np.interp(t, [p[0] for p in m_], [p[1] for p in m_]))  # noqa: E731
wide_ = s_[0]["rects"][0][2]
check("someone walking about stays in their box", all(at_m(2 * i) + 0.05 <= 0.3 + 0.02 * i <= at_m(2 * i) + wide_ - 0.05 for i in range(11)), m_)
check("gliding, never jumping", max(abs(at_m(t + 1 / 30) - at_m(t)) for t in np.arange(0, 20, 1 / 30)) < 0.003 and m_[0][0] == 0.0 and m_[-1][0] <= 20.0)
half_ = fc.resolve(walk, 110, 120)[0]["moves"][0]
check("a clip from later on starts where they are by then", abs(half_[0][1] - at_m(10)) < 0.001, (half_[0], at_m(10)))
cutout = fc.shift(s_, 5.0, 4.0)[0]["moves"][0]
check("and so does a stretch of it", abs(float(np.interp(0, [p[0] for p in cutout], [p[1] for p in cutout])) - at_m(5)) < 0.001)
still_ = {"cams": [dict(walk["cams"][0], track=[[100 + 2 * i, 0.4 + 0.03 * (i % 2), 0.4] for i in range(11)])], "segs": [[90.0, [0]]]}
check("someone leaning about doesn't move it", "moves" not in fc.resolve(still_, 100, 120)[0])
held = {"cams": [dict(walk["cams"][0], edges=[0.2, 0.1, 0.6, 0.8])], "segs": [[90.0, [0]]]}
check("it never leaves the camera", all(0.2 - 1e-6 <= p[1] and p[1] + s["rects"][0][2] <= 0.6 + 1e-3 for s in fc.resolve(held, 100, 120)
                                        for p in (s.get("moves") or [[]])[0]))

# ---------------------------------------------------------------- corrections, and learning from them
wd0 = os.path.join(TMP, "work", "vid0")
os.makedirs(wd0)
off = [0.5, 0.5, 0.3, 0.4]                      # not around the face it was dragged for
fc.fix(wd0, "", {"do": "move", "face": A, "box": off, "a": 100, "b": 107})
check("6.41.0: a box that isn't around the face is for the clip it was drawn on", fc.resolve(raw, 100, 107, fc.fixes(wd0))[0]["rects"] == [off]
      and fc.resolve(raw, 107, 114, fc.fixes(wd0))[0]["src"] == ["auto"])
around = [0.0, 0.6, 0.25, 0.4]
fc.fix(wd0, "", {"do": "move", "face": A, "box": off, "a": 200, "b": 230})
fc.fix(wd0, "", {"do": "move", "face": A, "box": around, "a": 100, "b": 107})
check("a right box after it takes its place on that clip, and is used on the others", fc.resolve(raw, 100, 107, fc.fixes(wd0))[0]["rects"] == [around]
      and [x.get("a") for x in fc.fixes(wd0)["boxes"]] == [200, None], fc.fixes(wd0))
fc.fix(wd0, "", {"do": "remove", "face": A})
check("and a camera taken away is gone from every clip", [x["box"] for x in fc.fixes(wd0)["boxes"]] == [None], fc.fixes(wd0))
camlearn.forget("vid0")
check("one kept from before that says nothing", fc.resolve(raw, 100, 114, {"boxes": [{"face": list(A), "box": off}], "added": []})[0]["src"] == ["auto"])
bigger = {"cams": [{"face": [A[0], A[1], A[2] * 1.5, A[3] * 1.5], "edges": None}], "segs": [[0.0, [0]]]}
r_ = fc.resolve(bigger, 0, 30, {"boxes": [{"face": list(A), "box": [A[0] - .05, A[1] - .1, .1, .2]}], "added": []})[0]
check("a camera made bigger since: your box is made bigger with it", r_["src"] == ["fixed"] and .149 < r_["rects"][0][2] < .18 and .299 < r_["rects"][0][3] < .33, r_)
wd = os.path.join(TMP, "work", "vid1")
wd2 = os.path.join(TMP, "work", "vid2")
os.makedirs(wd)
os.makedirs(wd2)
wide = [0.0, 0.55, 0.3, 0.45]
fc.fix(wd, "Kai", {"do": "move", "face": A, "box": wide})
segs = fc.resolve(raw, 100.0, 140.0, fc.fixes(wd), "Kai")
check("a corrected box wins, for every clip where the camera's there", segs[0]["rects"] == [wide] and segs[0]["src"] == ["fixed"], segs)
check("the camera's next place is cut the same way", segs[1]["src"] == ["learned"]
      and abs(segs[1]["rects"][0][2] - min(1, B[2] * wide[2] / A[2])) < 0.02, segs[1])
check("another streamer isn't changed by one correction", camlearn.shape("someone") is None and camlearn.shape("@kai") is not None)
fc.fix(wd, "Kai", {"do": "move", "face": A, "box": mine})
check("moving it again is one correction, not two", len(camlearn._load()["shapes"]) == 1)
fc.fix(wd, "Kai", {"do": "remove", "face": G})
r2 = {"cams": [{"face": list(A)}, {"face": list(G)}], "segs": [[0.0, [0, 1]]]}
check("a camera taken away is gone", len(fc.resolve(r2, 0, 30, fc.fixes(wd), "Kai")[0]["rects"]) == 1)
check("and stays away on their next video", len(fc.resolve(r2, 0, 30, fc.fixes(wd2), "Kai")[0]["rects"]) == 1)
check("but not on another streamer's", len(fc.resolve(r2, 0, 30, fc.fixes(wd2), "Other")[0]["rects"]) == 2)
r3 = {"cams": [{"face": list(G)}], "segs": [[0.0, [0]]]}
check("never nobody because of an older video", len(fc.resolve(r3, 0, 30, fc.fixes(wd2), "Kai")[0]["rects"]) == 1)
fc.fix(wd, "Kai", {"do": "add", "box": [0.4, 0.4, 0.2, 0.2], "a": 100, "b": 118})
segs = fc.resolve(raw, 100.0, 140.0, fc.fixes(wd), "Kai")
check("an added box shows for its stretch", [len(s["rects"]) for s in segs] == [2, 1], segs)
check("and works where no face is ever found", fc.resolve({"cams": [], "segs": []}, 100, 118, fc.fixes(wd), "Kai")[0]["src"] == ["added:0"])
fc.fix(wd, "Kai", {"do": "reset", "what": "boxes"})
check("Back to automatic: the corrections and what they taught are gone", fc.fixes(wd)["boxes"] == [] and fc.fixes(wd)["added"] == []
      and camlearn.shape("kai") is None and not camlearn.skipped("kai", G))
for bad in ({"do": "move", "face": A, "box": [0, 0, 0, 0]}, {"do": "move", "box": mine}, {"do": "drop", "i": 5}, {"do": "add", "box": mine},
            {"do": "follow", "t": 1}, {"do": "x"}):
    try:
        fc.fix(wd, "Kai", bad)
        check(f"refused: {bad}", False)
    except ValueError:
        pass
with open(os.path.join(wd2, "cams.json"), "w") as fh:
    fh.write('{"boxes": [3, {"face": "x"}], "added": {"a": 1}, "follow": [{"t": null}], "n": null}')
check("a damaged corrections file is no corrections", fc.fixes(wd2) == {"boxes": [], "added": [], "follow": [], "n": 0})

# ---------------------------------------------------------------- who to follow
FPS = framing.SAMPLE_FPS
L, R = face(0.2, 0.4, 0.1, 0.18), face(0.8, 0.4, 0.12, 0.2)
two = [[L, R] for _ in range(int(20 * FPS))]
end = lambda r: r["path"][-1][1]  # noqa: E731
check("on its own: the biggest", abs(end(framing.follow(two, FPS)) - 0.8) < 0.03)
r = framing.follow(two, FPS, picks=((10.0, 0.21, 0.4),))
check("6.16.0: the person you click is followed from there on", abs(framing.path_at(r["path"], 5) - 0.8) < 0.05
      and abs(end(r) - 0.2) < 0.05 and r["reason"].startswith("Following who you picked"), (r["path"][:3], end(r)))
check("jumping to them, not sliding over the game", framing.path_at(r["path"], 9.9) > 0.75 and framing.path_at(r["path"], 10.05) < 0.25 and r["cuts"] == 0,
      [p for p in r["path"] if 9 < p[0] < 12])
away = [[L, R] if i < 40 else [R] for i in range(80)]
check("and isn't swapped for someone else while they're hidden", max(x for _, x in framing.follow(away, FPS, picks=((0, 0.2, 0.4),))["path"]) < 0.55)
check("a click where no face is seen holds there", framing.follow([[] for _ in range(40)], FPS, picks=((0, 0.7, 0.5),))["path"] != [])
cut = framing.follow(two, FPS, picks=((0, 0.2, 0.4),), cuts=(10.0,))
check("a new shot is framed on its own again", abs(framing.path_at(cut["path"], 5) - 0.2) < 0.05 and abs(end(cut) - 0.8) < 0.05)
check("who you usually follow comes first when there are several", abs(end(framing.follow(two, FPS, prefer=(0.2, 0.4))) - 0.2) < 0.05)
near = [[face(0.45, 0.3, 0.1, 0.18), face(0.45 + 0.1 * np.cos(i / 10), 0.7, 0.05, 0.09)] for i in range(80)]
check("someone passing below doesn't take over", max(abs(x - 0.45) for _, x in framing.follow(near, FPS, crop_frac=0.3, target="point", point=(0.45, 0.3))["path"]) < 0.04)
check("one click isn't a habit, two in the same place are", camlearn.prefer("ana") is None)
fc.fix(wd, "Ana", {"do": "follow", "t": 5, "x": 0.2, "y": 0.4})
fc.fix(wd2, "Ana", {"do": "follow", "t": 9, "x": 0.24, "y": 0.4})
check("learned who to follow", camlearn.prefer("ana") is not None and abs(camlearn.prefer("ana")[0] - 0.22) < 0.01, camlearn.prefer("ana"))
fc.fix(wd, "Ana", {"do": "unfollow", "t": 5})
check("taking a pick back forgets it", camlearn.prefer("ana") is None and fc.fixes(wd)["follow"] == [])

# ---------------------------------------------------------------- the filter
info = {"width": 1280, "height": 720, "fps": 30, "duration": 40}
one_seg = {"cams": [{"t": 0, "rects": [[0.7, 0.0, 0.3, 0.3]]}]}
plain = render.build_filter(info, render.RenderOpts(layout="split", cam=(0.7, 0.0, 0.3, 0.3)))
check("a camera that doesn't move renders exactly as a drawn box", render.build_filter(info, render.RenderOpts(layout="split"), None, one_seg) == plain)
for lay in ("split", "cam", "square_cam", "full", "blur"):
    o = render.RenderOpts(layout=lay)
    if render.build_filter(info, o, None, {"cams": []}) != render.build_filter(info, o):
        check(f"{lay}: nothing found changes nothing", False)
two_seg = {"cams": [{"t": 0, "rects": [[0.7, 0, 0.3, 0.3]]}, {"t": 5, "rects": [[0, 0, 0.3, 0.3]]}]}
same = {"cams": [{"t": 0, "rects": [[0, 0, 0.1, 0.1]]}, {"t": 0.01, "rects": [[0.7, 0.0, 0.3, 0.3]]}]}
check("two changes on one frame are the later one", render.build_filter(info, render.RenderOpts(layout="split"), None, same) == plain)
gliding = {"cams": [{"t": 0, "rects": [[0.2, 0.1, 0.3, 0.5]], "moves": [[[0, 0.2, 0.1], [5, 0.4, 0.1], [10, 0.4, 0.3]]]}]}
for lay in ("split", "cam", "square_cam"):
    f_ = render.build_filter(info, render.RenderOpts(layout=lay), None, gliding)[0]
    check(f"6.41.0: {lay}: a box that glides is one FFmpeg crop that moves", f_.count("'clip(") == 2 and "crop=384:360:'clip(" in f_, f_[:200])
check("Whole frame has no boxes to follow", render.build_filter(info, render.RenderOpts(layout="full"), None, two_seg)
      == render.build_filter(info, render.RenderOpts(layout="full")))

# ---------------------------------------------------------------- a real video, looked at and rendered
if not (shutil.which("ffmpeg") and framing.available()):
    print("(no FFmpeg here: the rendering part is skipped)")
else:
    W, H, RATE, SECS, MOVE = 1280, 720, 15, 24, 11.4
    img = np.load(os.path.join(HERE, "assets", "face96.npz"))["face"]
    big = img.repeat(2, axis=0).repeat(2, axis=1)
    rng = np.random.default_rng(4)
    game = [rng.integers(30, 220, (H // 40, W // 40, 3), dtype=np.uint8).repeat(40, 0).repeat(40, 1) for _ in range(6)]

    def cam(frame, x, y, w, h, f, tint, t=None):
        frame[y:y + h, x:x + w] = tint
        fy, fx = y + (h - f.shape[0]) // 2, x + (w - f.shape[1]) // 2
        if t is not None:                      # someone in front of a camera, not a photo of them (6.40.3)
            fx, fy = fx + round(6 * np.sin(1.7 * t)), fy + round(4 * np.sin(1.1 * t))
        frame[fy:fy + f.shape[0], fx:fx + f.shape[1]] = f

    video = os.path.join(TMP, "stream.mp4")
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(RATE), "-i", "-",
                          "-f", "lavfi", "-i", "sine=f=300:r=48000", "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-g", str(RATE * 2),
                          "-pix_fmt", "yuv420p", "-c:a", "aac", video], stdin=subprocess.PIPE)
    RED, BLUE = (200, 40, 40), (40, 60, 210)
    for i in range(SECS * RATE):
        t = i / RATE
        fr = np.roll(game[int(t / 2) % 6], (i * 7) % W, axis=1).copy()
        if t < MOVE:
            cam(fr, 0, 500, 220, 220, img, RED, t)              # small, bottom left
        else:
            cam(fr, 840, 0, 440, 400, big, BLUE, t)             # twice the size, top right
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    p.wait()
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
