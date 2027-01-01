"""
Facecam boxes that keep up by themselves (6.16.0): where each camera is through a clip, for Cam + game, Cam only and
Square blur cam only. The streamer moves their camera, makes it bigger, switches scenes or has a guest on: the boxes
change with it, at that moment, instead of being drawn again for every clip.

  looks(video, start, end)        the faces on a clip's keyframes, and the cameras they're in (kept next to the video)
  resolve(raw, start, end, ...)   the boxes over the clip: [{"t", "rects", "faces", "src"}]
  fixes(workdir), fix(...)        your corrections, kept with the video

A camera is a face that stays in one place for a while. Someone besides the main person counts as a camera only when a
face is in that place at other times in the video too (framing.suggest's look across it), so people in a video being
watched aren't given a box. Two people in one camera share a box. Where a box goes, first that applies:
your correction on this video, the whole webcam when its border was measured, how you've cut boxes for this streamer before
(camlearn.py), else head and shoulders; both held inside the camera's own edges. The box drawn in Layout isn't one of them: it's
one setting for every video, so it landed on other streamers' games (6.70.1). Someone who walks about in front of
a camera that fills the picture, or a camera that slides over it, is followed: their box glides after them (glide).

Nothing found: the boxes in Layout, as before. Only keyframes are read, so it costs a second or two per clip, once.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import threading
from statistics import median
from typing import Optional, Sequence

import numpy as np

import camlearn
import engine
import framing
import keyframes
import persist
import procjob

VERSION = 16
MAX_CAMS = 4
MAX_SEGS = 8
LEAD = 5.0                  # 6.40.3: at least this much before a clip is looked at too, so where its camera starts is known
GRID = 10.0                 # clips are looked at in whole tens of seconds: trimming one a little asks nothing again
SPARSE = 8.0                # keyframes further apart than this: ordinary frames instead, one every 2 s
FAR_W, FAR_H = 5.0, 3.0      # a camera's border is looked for this many faces away
MIN_SEG = 2.5               # a change shorter than this isn't one
GUEST_S, GUEST_LOOKS = 8.0, 3
SW, SH = framing.IN_W * 2, framing.IN_H * 2
FACE_W, FACE_H, FACE_Y = 3.0, 2.6, 0.42        # head and shoulders around a face
BARE_W, BARE_H = 2.4, 2.2    # ... and closer without a border to stop at (a cut-out camera), so less of the game is in it
MOST_W, MOST_H = 0.5, 0.7    # 6.26.0: a found box is at most this much of the picture ...
LEAST = 1.7                  # ... and at least this many faces: someone filling the picture is boxed closer, not whole
CELLS = 24                   # 6.27.0: the picture around a face is kept as this many squares each way (_around)
THERE = 0.8                  # this much of a camera's room is as it was: the camera is there, face or no face
MOST_HOMES = 4
STILL = 7.0                  # a face that changes less than this between looks is a picture of one (is_still)
TINY = 0.016                 # 6.41.0: a face narrower than this share of the picture is an avatar in a list of people, not a facecam
PINNED = 0.035               # a face that shifts less than this share of its size is a picture (measured: 0.03 at most; people 0.05 or more)
ALIVE = 0.004                # 6.70.1: between looks, this share of a webcam changes at least (0.8% measured; a photo or a thumbnail: 0.01%)
TAKES_OVER = 1.8             # ... and one this many times the facecam's, while the facecam is gone, is them on a bigger camera
STRAYS = (0.1, 0.5)          # ... and someone this many faces from where their box has them is followed there: less in a tight box
WHOLE_W, WHOLE_H = 0.7, 0.8  # a box past both of these is the whole picture, not a camera in it

_locks: dict = {}
_lock = threading.Lock()


def _c(f) -> tuple:
    return (f[0] + f[2]) / 2, (f[1] + f[3]) / 2, f[2] - f[0], f[3] - f[1]


def same_place(a, b) -> bool:
    """Two faces (cx, cy, w, h) in the same camera: someone leaning about, not a camera somewhere else or resized."""
    w, h = max(a[2], b[2]), max(a[3], b[3])
    return (abs(a[0] - b[0]) <= max(0.03, 1.1 * w) and abs(a[1] - b[1]) <= max(0.04, 0.9 * h)
            and 0.55 < a[2] / max(1e-6, b[2]) < 1.8)


def people(faces: list) -> list:
    """The faces that are people of their own: what's found on a bigger, surer face's own head (its hair, its hat, a
    logo on it) isn't a second person."""
    def on(f, g) -> bool:
        a, b = _c(f), _c(g)
        return (b[2] * b[3] > a[2] * a[3] and g[4] >= f[4] and abs(a[0] - b[0]) <= 0.5 * b[2] and abs(a[1] - b[1]) <= 1.0 * b[3])
    return [f for f in faces if not any(on(f, g) for g in faces if g is not f)]


def _read(video: str, a: float, b: float) -> tuple:
    ts, fr = [], []
    for t, f in keyframes.read(video, SW, SH, a, b, rgb=True):
        ts += t
        fr.append(f)
    gaps = np.diff([a, *ts, b]) if ts else [b - a]
    if len(ts) < 3 or max(gaps) > SPARSE:
        ts, fr = [], []
        n = 0
        for f in framing.stream_frames(video, a, b, fps=0.5, w=SW, h=SH):
            ts += [a + (n + i) * 2.0 for i in range(len(f))]
            n += len(f)
            fr.append(f)
    return ts, fr


def group(ts: list, dets: list) -> list:
    """The places faces stay in: [{"at": [look...], "face": (cx, cy, w, h), "all": [...]}]."""
    places: list = []
    for i, faces in enumerate(dets):
        taken = set()
        for f in sorted(faces, key=lambda f: -f[4]):
            c = _c(f)
            best = None
            for k, p in enumerate(places):
                if k in taken:
                    continue
                # Four coordinates over at most five looks. Avoid allocating a
                # NumPy array and sorting it on every candidate comparison.
                ref = tuple(median(coords) for coords in zip(*p["all"][-5:]))
                if same_place(c, ref):
                    far = abs(c[0] - ref[0]) + abs(c[1] - ref[1])
                    if best is None or far < best[0]:
                        best = (far, k)
            if best is not None:
                places[best[1]]["at"].append(i)
                places[best[1]]["all"].append(c)
                places[best[1]]["scores"].append(f[4])
                taken.add(best[1])
            elif f[4] >= framing.MIN_SCORE:
                places.append({"at": [i], "all": [c], "scores": [f[4]]})
                taken.add(len(places) - 1)
    for p in places:
        p["face"] = tuple(float(v) for v in np.median(np.array(p["all"]), axis=0))
    return places


def _inner(frame: np.ndarray, face) -> np.ndarray:
    """The middle of a face in one look, two pixels averaged into one each way."""
    cx, cy, w, h = face
    sh, sw = frame.shape
    x1, x2 = int(max(0.0, cx - 0.36 * w) * sw), int(min(1.0, cx + 0.36 * w) * sw)
    y1, y2 = int(max(0.0, cy - 0.38 * h) * sh), int(min(1.0, cy + 0.38 * h) * sh)
    p = frame[y1:y1 + (y2 - y1) // 2 * 2, x1:x1 + (x2 - x1) // 2 * 2].astype(np.float32)
    return p.reshape(p.shape[0] // 2, 2, p.shape[1] // 2, 2).mean(axis=(1, 3)) if p.shape[0] >= 8 and p.shape[1] >= 8 else p[:0]


def is_still(a: np.ndarray, b: np.ndarray, face) -> Optional[bool]:
    """A face looks exactly the same in two looks some seconds apart: it's a picture (a thumbnail beside a video, a
    poster, a paused video), not someone in front of a camera (6.40.3). Measured on a 1.5 to 8 Mbit/s stream, a picture
    changes by 3 at most and someone sitting as still as they can by 12 or more. None: too small or too plain to say."""
    p, q = _inner(a, face), _inner(b, face)
    if not p.size or p.shape != q.shape or min(float(p.std()), float(q.std())) < 8:
        return None
    d = p - q
    return float(np.percentile(np.abs(d - np.median(d)), 90)) < STILL


def _shift(p: dict) -> float:
    """How much a face moves about, as a share of its size."""
    return float((np.std(np.asarray(p["all"])[:, :2], axis=0) / np.asarray(p["face"][2:])).max())


def _crowd(gray: np.ndarray, p: dict, places: list) -> bool:
    """One of a row of profile pictures: it hardly moves, and another face beside it in the same border is frozen. Someone
    sitting still has only themselves moving as little as that (6.72.1)."""
    if len(p["at"]) < 5 or _shift(p) >= 2 * PINNED:
        return False
    panel = _panel(gray, p["face"], p["at"])
    return bool(panel) and any(q is not p and len(q["at"]) >= 5 and _in(q["face"], panel) and _shift(q) < PINNED for q in places)


def _picture(gray: Sequence[np.ndarray], ts: list, p: dict) -> bool:
    """This place in a clip is a picture, not a camera: the same in most looks a second and a half or more apart."""
    at, face = p["at"], p["face"]
    # The very same frame again (a frozen feed, or two looks at one keyframe) says nothing about the person.
    fresh = [k for k, i in enumerate(at) if not k or not np.array_equal(gray[i][::12, ::12], gray[at[k - 1]][::12, ::12])]
    at = [at[k] for k in fresh]
    if len(at) < 2 or len(gray) != len(ts) or ts[at[-1]] - ts[at[0]] < 1.5:
        return False
    panel = _panel(gray, face, at) if isinstance(gray, np.ndarray) else None
    if panel:
        # its border is known: whether anything in it moves says more than a small face does, for someone sitting still (6.70.1)
        x1, y1, x2, y2 = [round(e * n) for e, n in zip(panel, (SW, SH, SW, SH))]
        inside = gray[at, y1 + 4:y2 - 4, x1 + 4:x2 - 4].astype(np.int16)
        return float(np.percentile((np.abs(np.diff(inside, axis=0)) > 15).mean(axis=(1, 2)), 25)) < ALIVE
    # Compare neighbouring looks as well. A thumbnail grid can replace every card
    # before the next long comparison. Reuse the small patches for both tests.
    patches = [_inner(gray[i], face) for i in at]
    if not patches[0].size:
        return False
    samples = np.stack(patches).reshape(len(at), -1)
    detail = samples.std(axis=1)
    times = np.asarray(ts)[at]
    pairs = np.searchsorted(times, times + 1.5)
    a = np.flatnonzero(pairs < len(at))
    b = pairs[a]
    valid = (detail[a] >= 8) & (detail[b] >= 8)
    if valid.any():
        diff = samples[a[valid]] - samples[b[valid]]
        delta = np.abs(diff - np.median(diff, axis=1, keepdims=True))
        # The sample interval can line up with a repeated head movement.
        # Let real changes in position outweigh a bare majority of quiet pairs.
        quiet = np.percentile(delta, 90, axis=1) < STILL
        share = quiet.mean()
        if 0.5 <= share < 0.8 and p.get("all"):
            # A hand passing a fixed prop can shift the detector for one
            # look. Check motion during the quiet pairs themselves.
            centres = np.asarray(p["all"])[fresh, :2]
            steps = np.abs(centres[b[valid]] - centres[a[valid]])
            if np.any(steps[quiet] > 0.06 * np.asarray(face[2:])):
                return False
        if share >= 0.5:
            return True
    if len(at) < 5:
        return False
    # A toy or thumbnail stays registered to the same pixels, even when lighting
    # changes. Demand repeated holds and independent movement elsewhere on screen.
    diff = np.diff(samples, axis=0)
    fixed = np.mean(np.abs(diff - np.median(diff, axis=1, keepdims=True)) < 3, axis=1) >= 0.95
    if fixed.mean() < 0.6 or np.median(detail) < 1.5:
        return False
    background = np.asarray([gray[i][::16, ::16] for i in at], dtype=np.int16)
    changing = (np.abs(np.diff(background, axis=0)) > 12).mean(axis=(1, 2)) > 0.02
    return bool(np.count_nonzero(fixed & changing) >= 3)



def _around(gray: np.ndarray, face) -> np.ndarray:
    """The picture around a face, person and all, in every look: looks x CELLS x CELLS of average brightness."""
    cx, cy, w, h = face
    n, sh, sw = gray.shape
    x = np.linspace(min(max(cx - 2.2 * w, 0), 1) * sw, min(max(cx + 2.2 * w, 0), 1) * sw, CELLS + 1).astype(int)
    y = np.linspace(min(max(cy - 1.5 * h, 0), 1) * sh, min(max(cy + 1.6 * h, 0), 1) * sh, CELLS + 1).astype(int)
    if x[-1] - x[0] < CELLS or y[-1] - y[0] < CELLS:
        return np.zeros((n, CELLS, CELLS), np.float32)
    part = gray[:, y[0]:y[-1], x[0]:x[-1]].astype(np.float32)
    out = np.add.reduceat(np.add.reduceat(part, y[:-1] - y[0], axis=1), x[:-1] - x[0], axis=2)
    return out / (np.diff(y)[None, :, None] * np.diff(x)[None, None, :])


def _room(cells: np.ndarray, at: list) -> tuple:
    """(how the room around a face looks, which squares of it stay the same) over the looks the face was seen in. The
    person moves and a game or a video behind the camera changes, so neither is in it."""
    ref = np.median(cells[at], axis=0)
    still = np.median(np.abs(cells[at] - ref), axis=0) < 7
    mid = np.arange(CELLS)
    still[np.ix_((mid + 0.5) / CELLS > 0.25, np.abs((mid + 0.5) / CELLS - 0.5) < 0.17)] = False
    return ref, still


def _same_room(cells: np.ndarray, ref: np.ndarray, still: np.ndarray) -> np.ndarray:
    """How much of the room is as it was, look by look (0 to 1); 0 where there's too little of it to say."""
    if still.sum() < 0.1 * CELLS * CELLS:
        return np.zeros(len(cells))
    return (np.abs(cells - ref)[:, still] < 14).mean(axis=1)


def _split(places: list, gray: np.ndarray) -> list:
    """A camera nudged along or made a bit bigger keeps the face in the same place, near enough, but not the room: that's
    two places, one after the other (6.27.0). The box around both was too big for either."""
    out = []
    todo = list(places)
    while todo:
        p = todo.pop()
        n = len(p["at"])
        best = None
        if n >= 5 and len(out) + len(todo) < 24:
            # If even the extremes cannot pass the movement test, no split
            # of the medians can. Don't copy full frames or scan a stationary room.
            positions = np.asarray(p["all"])
            x, y, w, _ = positions.min(axis=0)
            right, bottom, widest, _ = positions.max(axis=0)
            if right - x < 0.35 * w and bottom - y < 0.35 * positions[:, 3].min() and widest < 1.2 * w:
                out.append(p)
                continue
            cells = _around(gray[p["at"]], p["face"])
            for k in range(2, n - 1):
                a, b = list(range(k)), list(range(k, n))
                fa, fb = (np.median(np.array([p["all"][i] for i in q]), axis=0) for q in (a, b))
                if (abs(fa[0] - fb[0]) < 0.35 * fa[2] and abs(fa[1] - fb[1]) < 0.35 * fa[3]
                        and 1 / 1.2 < fa[2] / max(1e-6, fb[2]) < 1.2):
                    continue                 # the room's lights changed, not the camera
                ra, rb = _room(cells, a), _room(cells, b)
                aa, bb, ab, ba = (_same_room(cells[x], *y) for x, y in ((a, ra), (b, rb), (b, ra), (a, rb)))
                if min(np.median(aa), np.median(bb)) >= 0.93 and max(np.median(ab), np.median(ba)) < 0.86:
                    fits = float(aa.sum() + bb.sum()) / n              # every look on its own side: that's when it moved
                    if best is None or fits > best[0]:
                        best = (fits, k)
        if best is None:
            out.append(p)
            continue
        for part in (slice(0, best[1]), slice(best[1], n)):
            q = {"at": p["at"][part], "all": p["all"][part], "scores": p["scores"][part]}
            q["face"] = tuple(float(v) for v in np.median(np.array(q["all"]), axis=0))
            todo.append(q)
    return sorted(out, key=lambda p: p["at"][0])


def _corner(face) -> float:
    """1 for a face where facecams go, towards a corner of the picture; less the nearer it is to the middle."""
    far = lambda v, near: max(0.35, 1 - 4 * max(0.0, min(v, 1 - v) - near))  # noqa: E731
    return far(face[0], 0.25) * far(face[1], 0.35)


def _own(edges: Optional[list], face) -> bool:
    """These edges are a camera's own: a box around one person, not the frame of a video they're in."""
    if not edges or (edges[0] is None and edges[2] is None) or (edges[1] is None and edges[3] is None):
        return False
    w = (1.0 if edges[2] is None else edges[2]) - (edges[0] or 0.0)
    h = (1.0 if edges[3] is None else edges[3]) - (edges[1] or 0.0)
    return w <= 0.5 and h <= 0.75 and w <= 8 * face[2]


def _worth(face, there: float, own: bool) -> float:
    """How likely a place is the streamer's camera: there most of the video, in a corner, with a border of its own."""
    return (0.1 + there) * _corner(face) * (2.5 if own else 1.0) * max(face[2], 0.02) ** 0.25


def homes(dets: list, gray: np.ndarray, most: int = MOST_HOMES) -> list:
    """The places in a whole video that look like cameras, best first: [{"face", "there", "edges", "worth", "room",
    "still"}]. there: the share of the looks across the video it's there in, told by its room as well as the face, so a
    streamer looking away counts and a face in a video they watched for a while doesn't get far (6.27.0)."""
    n = len(dets)
    out = []
    found = [p for p in _split(group(list(range(n)), [people(fs) for fs in dets]), gray) if len(p["at"]) >= 3]
    for p in sorted(found, key=lambda p: -len(p["at"]))[:8]:
        cells = _around(gray, p["face"])
        ref, still = _room(cells, p["at"])
        here = _same_room(cells, ref, still) >= THERE
        here[p["at"]] = True
        there = float(here.mean())
        edges = _edges(gray[np.flatnonzero(here)], p["face"])
        out.append({"face": [round(v, 4) for v in p["face"]], "there": round(there, 3), "edges": edges,
                    "worth": round(_worth(p["face"], there, _own(edges, p["face"])), 4), "seen": len(p["at"]),
                    "room": ref.round().astype(int).ravel().tolist(), "still": still.astype(int).ravel().tolist(), "at": p["at"]})
    return sorted(out, key=lambda h: -h["worth"])[:most]


def _home_room(h: dict) -> tuple:
    return (np.array(h["room"], np.float32).reshape(CELLS, CELLS), np.array(h["still"], bool).reshape(CELLS, CELLS))


def _widest(panel: list, others: list) -> list:
    """A webcam has one size: of measurements that differ only at the left or the right, the widest. A door or a curtain in
    the room can pass for its side in some looks (6.70.1). Not its top or bottom: a line past those is a page's toolbar."""
    for e in others:
        apart = [i for i in range(4) if abs(e[i] - panel[i]) > 0.012]
        if apart in ([0], [2]) and (e[apart[0]] < panel[apart[0]]) == (apart[0] == 0):
            panel = list(e)
    return panel


def cameras(ts: list, dets: list, across: list, gray: Optional[np.ndarray] = None, known: Optional[list] = None,
            cam: Optional[list] = None) -> tuple:
    """(places that are cameras, the look-by-look list of which are on). across: faces seen here and there in the
    whole video, [[(cx, cy, w, h)...] per look]. gray: the looks themselves, and known: the video's cameras (homes); with
    them a camera is known by its room too, so one that's moved and put back is followed there and back, one whose
    streamer looks away is still found, and a face in a video being watched isn't taken for it (6.27.0). cam: the webcam's
    edges in the whole video (framing.suggest)."""
    n = len(ts)
    if not n:
        return [], []
    out = []
    places = [p for p in group(ts, dets) if p["face"][2] >= TINY]
    known = [h for h in known or [] if h["face"][2] >= TINY]
    if gray is not None:
        # 6.40.3: a thumbnail beside a video never moves; nor is a camera known from the rest of the video one of these
        pictures = [p for p in places if _picture(gray, ts, p) or _crowd(gray, p, places)]
        places = _split([p for p in places if not any(p is q for q in pictures)], gray)
        known = [h for h in known if not any(_alike(h["face"], q["face"]) for q in pictures)]
        rooms = [(h, _same_room(_around(gray, h["face"]), *_home_room(h)) >= THERE) for h in known]

    def home_of(p: dict) -> Optional[dict]:
        return None if p.get("other") else next((h for h, _ in rooms if _alike(h["face"], p["face"])), None)
    for p in places:
        a, b = p["at"][0], p["at"][-1]
        p["span"] = (a, b)
        p["cover"] = len(p["at"]) / (b - a + 1)
        p["hits"] = sum(1 for fs in across if any(same_place(f, p["face"]) for f in fs))
        if gray is not None:
            # 6.41.0: where the facecam usually is, but in another room: a face on a poster behind a full-screen camera
            there_ = [here[p["at"]].mean() for h, here in rooms if _own(h["edges"], h["face"])
                      and same_place(h["face"], p["face"]) and sum(h["still"]) >= 0.1 * CELLS * CELLS]
            if there_ and max(there_) < 0.3 and not _own(_edges(gray[p["at"]], p["face"], lines=False), p["face"]):
                p["other"], p["hits"] = True, 0
        xy = np.array(p["all"])
        p["steady"] = float(np.std(xy[:, 0])) < 0.45 * p["face"][2] and float(np.std(xy[:, 1])) < 0.45 * p["face"][3]
        here = np.zeros(n, bool)
        here[a:b + 1] = True
        if gray is not None:
            cells = _around(gray, p["face"])
            ref, still = _room(cells, p["at"])
            here = _same_room(cells, ref, still) >= THERE
            here[p["at"]] = True
            p["cover"] = max(p["cover"], float(here[a:b + 1].mean()))
        p["here"] = here
        # 6.26.0: somewhere the streamer's face usually is, seen less will do (looking away, a hand up, a headset)
        if len(p["at"]) >= min(2, n) and p["cover"] >= (0.2 if p["hits"] >= 4 else 0.4):
            # someone seen a lot, in a place faces usually are, and big: the streamer
            p["weight"] = (len(p["at"]) / n) * (1 + min(p["hits"], 6)) * math.sqrt(p["face"][2])
            out.append(p)
    if gray is not None:
        out = sorted(out, key=lambda p: -p["weight"])[:10]
        for h, here in rooms:
            # the video's camera, there with nobody's face found in it: the streamer looks away, or has a hand up
            if (here.sum() >= max(3, 0.25 * n) and h["there"] >= 0.35 and _corner(h["face"]) >= 0.7
                    and not any(same_place(p["face"], h["face"]) for p in out)):
                at = np.flatnonzero(here).tolist()
                out.append({"at": at, "all": [tuple(h["face"])] * len(at), "face": tuple(h["face"]), "span": (at[0], at[-1]),
                            "cover": 1.0, "hits": h["seen"], "steady": True, "here": here.copy()})
        tiles = _tiles(gray)
        for p in out:
            home = home_of(p)
            shown = gray[np.flatnonzero(p["here"])[:24]]
            # what this clip shows, then what the rest of the video showed, and only then a line that may be a shelf
            p["tile"] = next((t for t in tiles if _in(p["face"], t)), None)
            panel = p["tile"] or _panel(gray, p["face"], p["at"])
            p["panel"] = bool(panel)
            if panel:
                p["edges"] = panel
                visible = _visible_panel(gray, panel)
                p["here"] |= visible
                # The same person can stay put as the inset gets resized.
                # Recheck a sustained loss of both seams against the new
                # scene, without decoding any more source frames.
                changed = [i for i in p["at"] if not visible[i]]
                if len(changed) >= 4 and not visible[changed[0]:changed[-1] + 1].any():
                    other = _panel(gray, p["face"], changed)
                    if other and max(abs(a - b) for a, b in zip(panel, other)) > 0.004:
                        p["resize"] = (changed[0], changed[-1], other)
            else:
                p["edges"] = _fill(_edges(shown, p["face"], lines=False), home, gray[p["at"]], p["face"]) or _edges(shown, p["face"])
            # its border is measured and stays: theirs, however far back they sit
            p["own"] = _own(p["edges"], p["face"]) or bool(panel and visible.mean() >= 0.95)
            # In a room shot, a shelf can look like a border. Leave space
            # to follow someone standing up past a partial border.
            edges = p["edges"]
            if (not panel and not p["steady"] and edges and p["face"][2] >= 0.07
                    and abs(p["face"][0] - 0.5) < 0.2 and (edges[1] is None or edges[3] in (None, 1.0))
                    and np.ptp([f[1] for f in p["all"]]) > 0.5 * p["face"][3]):
                p["edges"] = [0.0, 0.0, 1.0, 1.0]
                p["own"] = False
                p["room_shot"] = True
        if any(p["panel"] and p["own"] for p in out):
            # beside a measured webcam, a face with no border of its own that never shifts is a profile picture (6.72.1)
            out = [p for p in out if p["panel"] or len(p["at"]) < 5 or "scores" not in p or _shift(p) >= PINNED]
        sizes = [p["edges"] for p in out if p.get("panel")] + ([cam] if cam else [])
        for p in out:
            if p.get("panel"):
                p["edges"] = _widest(p["edges"], sizes)
        # A brief face in a browser or a game portrait isn't a reason to
        # carry a box through the entire clip. Keep short clips, established
        # cameras, and newly moved webcams with their own visible borders.
        if n >= 10 and len(across) >= 10:
            players = [p["edges"] for p in out if p["hits"] < 2 and not home_of(p) and not p["own"]
                       and p["edges"] and all(e is not None and 0 < e < 1 for e in p["edges"])]

            def supported(p: dict) -> bool:
                if p["hits"] >= 2 or home_of(p):
                    return True
                if not p["hits"] and p["here"].sum() < n / 2 and players:
                    return False  # a second, short-lived player on the same page
                if any(_in(p["face"], edges) for edges in players):
                    return False
                # A shelf and the chat scrolling past it can suggest two
                # edges around a toy. Require repeated confident detections.
                scores = p.get("scores")
                if scores and not p["own"] and p["face"][2] < 0.04 and sum(scores) / len(scores) < 0.95:
                    return False
                if scores and sum(s >= 0.9 for s in scores) < len(scores) / 2:
                    return False
                clear = scores and len(scores) >= GUEST_LOOKS and min(scores) >= 0.95
                return p["own"] or p["here"].sum() >= n / 2 or (clear and not players)
            out = [p for p in out if supported(p)]
        out = _join(out)
        for p in out:
            home = home_of(p)
            there = max(home["there"] if home else 0.0, 0.8 * min(1.0, p["hits"] / max(1, len(across))) if p.get("panel") or not home else 0.0)
            p["presence"] = there
            p["weight"] = _worth(p["face"], there, p["own"]) * p["cover"] * min(1.0, float(p["here"].sum()) / 4)
        # A full-screen conversation has no persistent inset. A passing
        # vertical line behind a participant can look like a camera edge.
        # Prefer the larger sustained face over the background in this case.
        if len(out) > 1 and not any(p["own"] and p["presence"] >= 0.35 for p in out):
            speakers = [p for p in out if not p["own"] and len(p["at"]) >= n / 2 and p["hits"] >= 4]
            if len(speakers) >= 2 and not any(p["steady"] for p in speakers):
                widest = max(p["face"][2] for p in speakers)
                for p in out:
                    p["weight"] *= min(1.0, p["face"][2] / widest)
                    if p["own"] and len(p["at"]) < n / 2:
                        p["weight"] = _worth(p["face"], p["presence"], False) * p["cover"] * min(1.0, p["face"][2] / widest)
        # Split tracks can make a transient guest look present for the
        # entire shot. Prefer the panel with a continuous face in it.
        if any(p["steady"] and len(p["at"]) >= 0.75 * n for p in out):
            for p in out:
                if not p.get("panel"):
                    p["weight"] *= len(p["at"]) / n
    if gray is not None:
        out = [p for p in out if not any(_played(p, q) for q in out)]
        if not any(p.get("panel") for p in out):
            out += _empty(gray, dets, max([p["weight"] for p in out], default=0.1))
    on: list = []
    best = max(out, key=lambda p: p["weight"], default=None)
    top = best["weight"] if best else 0.0

    def takes_over(p: dict, i: int) -> bool:
        """6.41.0: the scene changed to one big camera: the facecam is gone, room and all, and a much bigger face stays in
        one place for a few looks. The box used to stay on the empty corner."""
        around = [j for j in p["at"] if abs(j - i) <= 3]
        return (not best["here"][i] and p["face"][2] >= TAKES_OVER * best["face"][2] and p["cover"] >= 0.6
                and len(around) >= GUEST_LOOKS and ts[p["span"][1]] - ts[p["span"][0]] >= MIN_SEG)
    for i in range(n):
        near = slice(max(0, i - 1), i + 2)
        act = [k for k, p in enumerate(out) if (p["here"][i] or (0 < i < n - 1 and p["here"][near].sum() == 2))]
        if gray is not None:
            # just nudged along: some of its room still looks the same, but the face says which place it is now
            act = [k for k in act if i in out[k]["at"] or not any(
                j != k and i in out[j]["at"] and same_place(out[j]["face"], out[k]["face"]) for j in act)]
            # the camera covered for a moment, or gone: hardly ever is a face in the video it instead
            act = [k for k in act if out[k]["own"] or out[k]["weight"] >= 0.3 * top or takes_over(out[k], i)]
        if not act:
            on.append([])
            continue
        # A small borderless webcam can stay in place while the watched
        # video changes. Its priority ends when the inset leaves the frame.
        insets = [k for k in act if gray is not None and _inset(out[k])]
        main = max(insets or act, key=lambda k: out[k]["weight"])
        keep = [main]
        for k in sorted(act, key=lambda k: -out[k]["weight"]):
            p = out[k]
            long = ts[p["span"][1]] - ts[p["span"][0]]
            if out[main].get("panel") and not p.get("panel") and _in(p["face"], out[main]["edges"]):
                continue                     # someone else in the same webcam, which is boxed whole already
            if (k != main and len(p["at"]) >= GUEST_LOOKS and long >= GUEST_S and p["cover"] >= 0.6 and p["steady"]
                    # the other half of a call counts however far back they sit, and if it's the stream's only call (6.72.1)
                    and ((p.get("tile") and out[main].get("tile"))
                         or ((p["hits"] >= 2 or (gray is not None and _call(p, out[main]))) and p["face"][2] >= 0.45 * out[main]["face"][2]))
                    and (gray is None or _guest(p, out[main]))):
                keep.append(k)
        on.append(sorted(keep[:MAX_CAMS]))
    # nobody seen: whoever was there before, or comes next
    for i in range(1, n):
        on[i] = on[i] or on[i - 1]
    for i in range(n - 2, -1, -1):
        on[i] = on[i] or on[i + 1]
    return out, on


def _join(places: list) -> list:
    """Places with the same border are one camera, and someone who moved about in it: one box, not a jump between two."""
    out: list = []
    for p in sorted(places, key=lambda p: (not p.get("panel"), -len(p["at"]))):
        def same(q) -> bool:
            sides = [(a, b) for a, b in zip(p["edges"] or [None] * 4, q["edges"] or [None] * 4)]
            both = [abs(a - b) <= 0.012 for a, b in sides if a is not None and b is not None]
            if p.get("panel") and q.get("panel") and all(both):
                return True                  # one webcam, whoever's in it and wherever in the room (6.72.1)
            if q.get("panel") and _in(p["face"], q["edges"]) and not set(p["at"]) & set(q["at"]):
                return same_place(p["face"], q["face"]) and (not p.get("panel") or all(both))
            return (len(both) >= 2 and all(both) and p["own"] and q["own"] and same_place(p["face"], q["face"])
                    and not set(p["at"]) & set(q["at"]))
        twin = next((q for q in out if same(q)), None)
        if twin is None:
            out.append(p)
            continue
        was = twin["face"]
        rows = sorted((dict(zip(p["at"], p["all"])) | dict(zip(twin["at"], twin["all"]))).items())
        twin["at"], twin["all"] = [i for i, _ in rows], [f for _, f in rows]
        twin["face"] = tuple(float(v) for v in np.median(np.array(twin["all"]), axis=0))
        twin["here"] = twin["here"] | p["here"]
        twin["span"] = (twin["at"][0], twin["at"][-1])
        twin["hits"] = twin["hits"] + p["hits"] if not same_place(p["face"], was) else max(twin["hits"], p["hits"])
        twin["cover"] = max(twin["cover"], p["cover"], float(twin["here"][twin["span"][0]:twin["span"][1] + 1].mean()))
        twin["steady"] = twin["steady"] and p["steady"]
    return out


def _call(p: dict, main: dict) -> bool:
    """Two cameras side by side, as in a video call (6.41.0): faces as big as each other, level, and the streamer's isn't in
    a corner either, so this isn't someone in a video they're watching from there."""
    a, b = p["face"], main["face"]
    return _corner(b) < 0.9 and 0.6 < a[2] / b[2] < 1.7 and abs(a[1] - b[1]) <= 0.7 * max(a[3], b[3])


def _inset(p: dict) -> bool:
    x, y, w, _ = p["face"]
    if not p.get("panel") and p.get("scores") and sum(p["scores"]) / len(p["scores"]) < 0.9:
        return False
    return (w <= 0.065 and p["steady"] and min(x, 1 - x) < 0.2
            and (min(y, 1 - y) < 0.3 or p["own"] or min(x, 1 - x) < 0.16)
            and (p.get("panel") or p["presence"] >= 0.35 or len(p["at"]) >= 8))


def _guest(p: dict, main: dict) -> bool:
    """Someone beside the streamer is a guest: in the same camera, or in one of their own where cameras go. Someone in the
    middle of the picture, or much bigger, is in the video they're watching (6.27.0)."""
    if (main["own"] and _in(p["face"], main["edges"])) or (main.get("tile") and p.get("tile")):
        return True
    if not _call(p, main) and len(p["at"]) < len(main["at"]) / 2 and p["hits"] < main["hits"]:
        return False
    if main.get("panel") and _inset(main) and not _call(p, main) and not p.get("panel"):
        # Allow a recurring, independently bordered guest. The edge of a
        # video being watched is not enough without repeated sightings.
        if not p["own"] or p["presence"] < 0.25:
            return False
    if _inset(main) and not _inset(p) and not _call(p, main) and not p["own"]:
        return False
    if not main["own"] and not p["own"] and 0.6 < p["face"][2] / main["face"][2] < 1.7:
        return True                          # two people on one full-screen camera
    # A reaction inset can have its own border and even sit in a corner. When
    # the same webcam persists elsewhere in the stream, require the second
    # inset to recur too. Keep shared rooms and side-by-side calls.
    if main.get("presence", 0) >= 0.55 and p.get("presence", 0) < 0.35 * main["presence"] and not _call(p, main):
        return False
    return _call(p, main) or _corner(p["face"]) >= (0.6 if p["own"] else 0.9)


def _played(p: dict, main: dict) -> bool:
    """A webcam in a stream or a video being watched: a webcam on the stream itself is put against the picture's edge, this one is
    away from all four, and it's there less than the one that isn't (6.73.2)."""
    def gap(q: dict) -> float:
        return min(q["edges"][0], q["edges"][1], 1 - q["edges"][2], 1 - q["edges"][3])
    return bool(p is not main and p.get("panel") and main.get("panel") and not p.get("tile") and gap(p) > 0.015 >= gap(main)
                and p["presence"] < 0.75 * main["presence"] and not _call(p, main))


def _empty(gray: np.ndarray, dets: list, weight: float) -> list:
    """A webcam in a corner with nobody in it, as a place like cameras' (none or one): without a face to go by, its two inner sides
    have to be one line each, all along and no further than the corner they meet in, and its picture has to move (6.73.2)."""
    n = len(gray)
    if n < 4 or gray.shape[1:] != (SH, SW):
        return []
    for cx, cy in ((x, y) for x in (0.14, 0.86) for y in (0.14, 0.86)):
        for at in (range(n), range(n // 2), range(n // 2, n)):          # the scene may change halfway
            edges = _panel(gray, (cx, cy, 0.05, 0.09), list(at))
            # a face that sticks out of it is in the scene behind
            if not edges or any(edges[0] - 0.01 <= max(f[0], 0) and edges[1] - 0.01 <= max(f[1], 0) and min(f[2], 1) <= edges[2] + 0.01
                                and min(f[3], 1) <= edges[3] + 0.01 for fs in dets for f in fs):
                continue
            x1, y1, x2, y2 = [round(e * k) for e, k in zip(edges, (SW, SH, SW, SH))]
            x, y = x1 if cx > 0.5 else x2, y1 if cy > 0.5 else y2
            if not (3 <= x <= SW - 3 and 3 <= y <= SH - 3):
                continue
            col = np.abs(np.diff(gray[:, :, x - 3:x + 3].astype(np.int16), axis=2)).max(axis=2) > 8
            row = np.abs(np.diff(gray[:, y - 3:y + 3].astype(np.int16), axis=1)).max(axis=1) > 8
            sides = np.minimum(col[:, y1 + 8:y2 - 8].mean(axis=1), row[:, x1 + 8:x2 - 8].mean(axis=1))
            here = sides >= 0.7
            if here.sum() < max(4, n / 4) or np.median(sides[here]) < 0.85:
                continue
            past = (col[:, max(0, y - 60):y - 6] if cy > 0.5 else col[:, y + 6:y + 60],
                    row[:, max(0, x - 60):x - 6] if cx > 0.5 else row[:, x + 6:x + 60])
            inside = gray[here, y1 + 4:y2 - 4, x1 + 4:x2 - 4].astype(np.int16)
            # shortcut: an empty room where nothing moves looks like a picture on the page, so it isn't found
            if (max(np.median(v[here].mean(axis=1)) for v in past) > 0.35
                    or np.percentile((np.abs(np.diff(inside, axis=0)) > 15).mean(axis=(1, 2)), 25) < ALIVE):
                continue
            looks_ = np.flatnonzero(here).tolist()
            face = ((edges[0] + edges[2]) / 2, (edges[1] + edges[3]) / 2, (edges[2] - edges[0]) / 5, (edges[3] - edges[1]) / 3)
            return [{"at": looks_, "all": [face] * len(looks_), "face": face, "span": (looks_[0], looks_[-1]), "cover": 1.0, "hits": 0,
                     "steady": True, "here": here, "panel": True, "own": True, "edges": edges, "presence": len(looks_) / n, "weight": weight}]
    return []


def _in(face, edges: list) -> bool:
    return ((edges[0] or 0.0) <= face[0] <= (1.0 if edges[2] is None else edges[2])
            and (edges[1] or 0.0) <= face[1] <= (1.0 if edges[3] is None else edges[3]))


def _alike(a, b) -> bool:
    """The same camera at the same size, not only the same place."""
    return same_place(a, b) and 0.8 < a[2] / max(1e-6, b[2]) < 1.25


def _fill(edges: Optional[list], home: Optional[dict], gray: np.ndarray, face) -> Optional[list]:
    """A camera's border, with the sides that don't show in this clip (a paused game or a still page beside it) taken from
    the rest of the video, where the picture has a line there in this clip too (6.27.0)."""
    if not home or not home.get("edges") or not len(gray):
        return edges
    out = list(edges or [None] * 4)
    beside, over = _strips(gray, face)
    for i, (m, n) in enumerate(((beside, SW), (over, SH), (beside, SW), (over, SH))):
        v = home["edges"][i]
        if v is None or (out[i] is not None and abs(out[i] - v) < 0.01):
            continue
        if (1 if i > 1 else -1) * (v - face[i % 2]) < 0.6 * face[2 + i % 2]:
            continue                                                       # through the face here: not this camera's (6.41.0)
        k = int(round(v * n - (1.5 if i < 2 else 0.5)))
        if v in (0.0, 1.0):
            sure = True
        elif 2 <= k < n - 4 and m.shape[1]:
            sure = float(np.median(np.abs(np.diff(m[:, :, k - 2:k + 4], axis=2)).mean(axis=1).max(axis=1))) >= 4
        else:
            sure = False
        # one found in this clip further off than the video's: what's between is the still page, not the room
        if sure and (out[i] is None or (out[i] < v if i < 2 else out[i] > v)):
            out[i] = v
    return out if any(v is not None for v in out) else None


def _strips(gray: np.ndarray, face: tuple) -> tuple:
    """The picture beside a face (rows it's on x every column) and above and below it (columns it's on x every row), one
    per look: where a camera's sides, and its top and bottom, show."""
    cx, cy, w, h = face
    px = lambda v, n: int(min(max(v * n, 0), n - 1))  # noqa: E731
    y1, y2 = px(cy - 0.8 * h, SH), px(cy + 1.0 * h, SH)
    x1, x2 = px(cx - 0.8 * w, SW), px(cx + 0.8 * w, SW)
    return gray[:, y1:y2 + 1, :].astype(np.float32), gray[:, :, x1:x2 + 1].transpose(0, 2, 1).astype(np.float32)


def _beyond(moves: np.ndarray, far: int = 32) -> np.ndarray:
    """How much the picture changes over the next stretch from each column on (its median); against the picture's own edge
    there's too little of it to say, so nothing is held against a border there."""
    n = len(moves)
    rows = np.lib.stride_tricks.sliding_window_view(np.pad(moves, (0, far), mode="edge"), far)
    out = np.full(n, np.inf)
    out[:max(0, n - 11)] = np.median(rows[:max(0, n - 11)], axis=1)
    return out


def _borders(m: np.ndarray, times: float = 2.0) -> np.ndarray:
    """Which side of each step along a strip (looks x across x along) keeps changing: above 0 where what comes after the
    step does and what's before it doesn't, below 0 the other way round, 0 for neither, and further from 0 the sharper it is. A game changes from look to look and a
    room doesn't, so this is where a camera ends, whatever colours are on either side of it (6.26.0)."""
    n = m.shape[2]
    m = m[:, ::max(1, m.shape[1] // 48)]                                    # some 50 to 100 lines across say as much as all
    moves = m.std(axis=0).mean(axis=0)                                      # how much each column changes
    step = np.abs(np.diff(m, axis=2)).mean(axis=1)                          # looks x steps: how sharp each step is
    run = np.concatenate([[0.0], np.cumsum(moves)])
    at = np.arange(1, n)                                                    # step i is between i and i + 1
    before = (run[np.maximum(at - 1, 1)] - run[np.maximum(at - 9, 0)]) / np.maximum(1, np.maximum(at - 1, 1) - np.maximum(at - 9, 0))
    after = (run[np.minimum(at + 9, n)] - run[np.minimum(at + 1, n - 1)]) / np.maximum(1, np.minimum(at + 9, n) - np.minimum(at + 1, n - 1))
    sharp = np.median(step, axis=0)
    peak = sharp >= np.maximum(5.0, 0.999 * np.maximum.reduce([np.roll(sharp, k) for k in (-3, -2, -1, 0, 1, 2, 3)]))
    # 6.40.3: and it goes on changing further out, as a game does. Someone who sways makes a narrow band of change along
    # their own outline, with the still room past it: that was taken for the camera's border, and cut them off on one side
    out_, in_ = _beyond(moves), _beyond(moves[::-1])[::-1]
    return np.where(peak & (after > times * before + 4.0) & (out_[1:] > 0.4 * after), sharp,
                    np.where(peak & (before > times * after + 4.0) & (in_[:-1] > 0.4 * before), -sharp, 0.0))


def _visible_panel(gray: np.ndarray, edges: list) -> np.ndarray:
    """Both seams still visible when someone ducks down or looks away."""
    left, top, right, bottom = [round(e * n) for e, n in zip(edges, (SW, SH, SW, SH))]

    def seam(m: np.ndarray, start: int, stop: int, at: int) -> np.ndarray:
        strip = m[:, start:stop, at - 2 : at + 2].astype(np.int16)
        diff = np.abs(np.diff(strip, axis=2))
        return np.minimum(diff, 36).mean(axis=1).max(axis=1) >= 9

    return seam(gray, top, bottom, left if left > SW - right else right) & seam(
        gray.transpose(0, 2, 1), left, right, top if top > SH - bottom else bottom
    )


def _tiles(gray: np.ndarray) -> list:
    """The cameras of a video call: pictures of one size side by side on a plain background, [[x1, y1, x2, y2]] (6.72.1)."""
    m = np.median(gray[::max(1, len(gray) // 9)], axis=0).astype(np.uint8)
    plain = np.abs(m.astype(np.int16) - int(np.bincount(m.ravel()).argmax())) <= 4

    def runs(on: np.ndarray, least: float) -> list:
        cut = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(np.int8), [0]])))
        return [(int(a), int(b)) for a, b in zip(cut[::2], cut[1::2]) if b - a >= least * len(on)]
    for top, bottom in runs(plain.mean(axis=1) < 0.25, 0.2):
        across = runs(plain[top:bottom].mean(axis=0) < 0.95, 0.15)
        wide = [b - a for a, b in across]
        if (2 <= len(across) <= MAX_CAMS and max(wide) < 1.06 * min(wide) and bottom - top < 0.8 * SH
                and 1.2 < (wide[0] / SW) / ((bottom - top) / SH) * 16 / 9 < 2.0):
            return [[a / SW, top / SH, b / SW, bottom / SH] for a, b in across]
    return []


def _panel(gray: np.ndarray, face: tuple, at: list) -> Optional[list]:
    """Verify two perpendicular seams around an inset on already decoded
    samples. A shelf runs through the room, an inset ends at its other seam."""
    cx, cy, w, h = face
    if gray is None or len(at) < 4 or gray.shape[1:] != (SH, SW) or w > 0.13 or h > 0.27 or min(cx, 1 - cx) > 0.33:
        return None
    # Work from the nearest corner. Bound the number and area of the strips.
    frames = gray[at[:: max(1, len(at) // 5)][:5]]
    if cx > 0.5:
        frames, cx = frames[:, :, ::-1], 1 - cx
    if cy > 0.5:
        frames, cy = frames[:, ::-1], 1 - cy

    def lines(m: np.ndarray, at: float, size: float, across: float, tall: float) -> dict:
        n, z = m.shape[2], m.shape[1]
        a, b = int(n * (at + size * 0.6)), min(n, int(n * (at + 0.28)))
        i, j = max(0, int(z * (across - 0.24))), int(z * (across + tall * 0.7))
        if a + 1 >= b or i + 3 >= j:
            return {}
        delta = np.abs(np.diff(m[:, i:j, a:b].astype(np.int16), axis=2))
        scores = np.minimum(delta, 36).mean(axis=(0, 1))
        # A tiled game can have just as many equally bright grid lines
        # as it has tiles. Fall back to the motion border in that case.
        if np.count_nonzero(scores > 28) >= 5:
            return {}
        choices: dict = {}
        for k in scores.argsort()[::-1]:
            if scores[k] < 6 or len(choices) >= 7:
                break
            edge = int(a + k + 1)
            if any(abs(edge - c) <= 3 for c in choices):
                continue
            strip = m[:, :, edge - 1 : edge + 1].astype(np.int16)
            choices[edge] = np.minimum(np.abs(strip[:, :, 1] - strip[:, :, 0]), 36).mean(axis=0)
        return choices

    cols = lines(frames, cx, w, cy, h)
    if not cols:
        return None
    rows_view = frames.transpose(0, 2, 1)
    rows = lines(rows_view, cy, h, cx, w) if cy <= 0.33 else {}

    def outside(m: np.ndarray, stop: int, centre: float, side: bool = False) -> int:
        hi = int(min(centre * 0.7, 0.16) * m.shape[2])
        if hi < 4:
            return 0
        delta = np.abs(np.diff(m[:, :stop, :hi].astype(np.int16), axis=2))
        v = np.minimum(delta, 48).mean(axis=(0, 1))
        # An inset can sit just above the taskbar. A line on the chair
        # or mic only covers part of its height and must not shrink it.
        for part, level, contrast, faint in ((v, 17, 3.0, False), (v[:15], 15, 2.0, False), *([(v[:15], 15, 1.6, True)] if side else [])):
            floor = max(level, np.median(part) * contrast)
            for k in np.argsort(-part, kind="stable")[:6].tolist():
                if part[k] <= floor:
                    break
                # A seam well inside the picture that runs on past the inset belongs to what's behind it, like a taskbar.
                past = np.minimum(np.abs(np.diff(m[:, stop + 2:stop + stop // 2, k:k + 2].astype(np.int16), axis=2)), 48)
                if k > 0.04 * m.shape[2] and past.size and past.mean() > 0.95 * part[k]:
                    continue
                # A webcam's border stays put. An outline that moves with the person is only on this line in some looks.
                each = np.sort(np.minimum(delta[:, :, k], 48).mean(axis=1))
                if each[1] < 0.5 * part[k]:
                    continue
                # A fainter one, beside a thin strip of the page (a scroll bar), has to be as clear in every look and stop where the webcam does.
                if faint and (each[0] < 0.8 * part[k] or not past.size or past.mean() > 0.2 * part[k]):
                    continue
                # The webcam's far edge runs on past this line to the picture's edge: a door or a mirror in the room (6.70.1).
                far = np.minimum(np.abs(np.diff(m[:, max(0, stop - 3):stop + 3, :].astype(np.int16), axis=1)), 36).mean(axis=0)
                if k >= 6 and far[:, :k].mean(axis=1).max() >= max(9, 0.6 * far[:, k + 2:k + 2 + hi].mean(axis=1).max()):
                    continue
                strength = np.minimum(delta[:, :, k], 48).mean(axis=0)
                ends = min(strength[:stop // 3].mean(), strength[-stop // 3:].mean())
                if ends > 8 and (k < 0.08 * m.shape[2] or strength[:stop // 2].mean() > 13):
                    return k + 1
        return 0

    # Reward a long seam, especially when it stops at the other edge.
    def quality(line: np.ndarray, lo: int, end: int) -> float:
        inner = line[lo:end].mean()
        outer = line[end + 2 : end + 26].mean()
        return inner + 0.34 * (inner - outer)

    # A webcam halfway down the side has a visible top edge too.
    best, score = None, 34.0
    for x, c in cols.items():
        top = 0
        if cy > 0.33:
            lim = int((cy - h * 0.55) * SH)
            lo = int(max(0, cy - 0.24) * SH)
            v = np.abs(np.diff(frames[:, lo:lim, :x].astype(np.int16), axis=1))
            sc = np.minimum(v, 36).mean(axis=(0, 2))
            if not sc.size or sc.max() < 9:
                continue
            faint = sc.max() <= 15
            top = int(lo + sc.argmax() + 1)
            start = int((cy + h * 0.55) * SH)
            v = np.diff(frames[:, start : start + 120, :x].astype(np.int16), axis=1)
            sc = np.minimum(abs(v), 36).mean(axis=(0, 2))
            if not sc.size or sc.max() < 9:
                continue
            bottom = int(start + sc.argmax() + 1)
            if bottom <= top or not 0.5 < x / (bottom - top) < 2.0:
                continue
            # A dark room on a dark page: a faint top will do where the side stops dead at it and at the bottom (6.72.1).
            if faint and max(c[max(0, top - 26):top - 2].mean(), c[bottom + 2:bottom + 26].mean()) > 0.15 * c[top:bottom].mean():
                continue
            weight = quality(c, top, bottom) + sc.max()
            if weight > score:
                score, best = weight, (x, bottom, top)
            continue
        for y, r in rows.items():
            if not 0.4 < x / (y - top) < 2.15:
                continue
            a, b = quality(c, top, y), quality(r, 0, x)
            if min(a, b) < 9 or a + b <= score:
                continue
            score, best = a + b, (x, y, top)
    if not best:
        return None
    # Recheck the complete side now that its endpoints are known.
    right, bottom, top = best
    strip = np.abs(np.diff(frames[:, top:bottom, max(0, right - 4) : right + 4].astype(np.int16), axis=2))
    right += int(np.minimum(strip, 52).mean(axis=(0, 1)).argmax()) - 3
    left = outside(frames[:, top:], bottom - top, cx, side=True)
    if not top:
        top = outside(rows_view, right, cy)
    if (
        bottom <= top
        or not 0.40 <= (right - left) / (bottom - top) <= 1.83
        or (right - left) > 0.45 * SW
        or not left < cx * SW < right
        or not top < cy * SH < bottom
    ):
        return None
    if face[0] > 0.5:
        left, right = SW - right, SW - left
    if face[1] > 0.5:
        top, bottom = SH - bottom, SH - top
    return [round(float(v) / n, 4) for v, n in zip((left, top, right, bottom), (SW, SH, SW, SH))]


def _edges(gray: np.ndarray, face: tuple, lines: bool = True) -> Optional[list]:
    """The camera's own border around a face, [left, top, right, bottom] (None for a side without one): where the
    changing game meets the still room (_borders), else a straight line, there in every look, along the whole height
    (or width) of the person (unless lines is off)."""
    if len(gray) < 4:
        return None
    cx, cy, w, h = face
    beside, over = _strips(gray, face)
    if beside.shape[1] < 8 or over.shape[1] < 8:
        return None
    out: list = [None] * 4
    # the nearest place past the person (past their hair and their chin) where the room stops and the game starts; for a
    # side still missing when others are found, a softer look: someone who moves about a lot blurs it (6.27.0)
    for times in (2.0, 1.25):
        if times < 2 and (all(v is None for v in out) or all(v is not None for v in out)):
            break
        for m, n, at, size, sides in ((beside, SW, cx, w, ((0, 0.6), (2, 0.6))), (over, SH, cy, h, ((1, 0.62), (3, 0.75)))):
            if all(out[i] is not None for i, _ in sides):
                continue
            borders = _borders(m, times)
            for i, near in sides:
                if out[i] is not None:
                    continue
                side = -1 if i < 2 else 1
                steps = side * borders
                found = np.flatnonzero(steps > 0)
                found = found[(side * (found / n - at) >= near * size) & (side * (found / n - at) <= (FAR_W if n == SW else FAR_H) * size)]
                if found.size:
                    # the top of someone's hair can be a few pixels from the border: of those close together, the sharpest
                    close = found[np.abs(found - (found[-1] if i < 2 else found[0])) <= 10]
                    k = close[int(np.argmax(steps[close]))]
                    out[i] = round(float(k + 1.5 if i < 2 else k + 0.5) / n, 4)
    if any(v is not None for v in out):
        return _to_picture(out, face)
    if not lines:
        return None
    if min(1.0, w * FACE_W) > MOST_W or min(1.0, h * FACE_H) > MOST_H:
        return None                  # a person filling the picture: the lines around them are the room's own

    def line(m: np.ndarray) -> np.ndarray:
        d = np.diff(m, axis=2).mean(axis=1)
        return np.maximum((d > 7).mean(axis=0), (d < -7).mean(axis=0)) >= 0.85
    cols, rows = np.flatnonzero(line(beside)), np.flatnonzero(line(over))
    left = cols[(cols < (cx - 0.75 * w) * SW) & (cols > (cx - 1.8 * w) * SW)]
    right = cols[(cols > (cx + 0.75 * w) * SW) & (cols < (cx + 1.8 * w) * SW)]
    top = rows[(rows < (cy - 0.6 * h) * SH) & (rows > (cy - 1.4 * h) * SH)]
    bottom = rows[(rows > (cy + 0.6 * h) * SH) & (rows < (cy + 1.8 * h) * SH)]
    if left.size:
        out[0] = round(float(left[0] + 1.5) / SW, 4)
    if top.size:
        out[1] = round(float(top[0] + 1.5) / SH, 4)
    if right.size:
        out[2] = round(float(right[-1] + 0.5) / SW, 4)
    if bottom.size:
        out[3] = round(float(bottom[-1] + 0.5) / SH, 4)
    # a border further off: the nearest line past where the box goes, so it can be widened up to there (widen)
    for i, (found, at, size, n, near, far) in enumerate((
            (cols[::-1], cx, w, SW, 1.8, FAR_W), (rows[::-1], cy, h, SH, 1.4, FAR_H), (cols, cx, w, SW, 1.8, FAR_W), (rows, cy, h, SH, 1.8, FAR_H))):
        if out[i] is None:
            side = -1 if i < 2 else 1
            beyond = [v for v in found if near * size <= side * (v / n - at) <= far * size]
            if beyond:
                out[i] = round(float(beyond[0] + (1.5 if i < 2 else 0.5)) / n, 4)
    return _to_picture(out, face) if any(v is not None for v in out) else None


def _to_picture(out: list, face: tuple) -> list:
    """A camera in the corner has no line on the picture's own edge: it goes up to it, when its other side has one."""
    cx, cy, w, h = face
    for i, j, at, size, far in ((0, 2, cx, w, FAR_W), (1, 3, cy, h, FAR_H)):
        if out[i] is None and out[j] is not None and at <= far * size:
            out[i] = 0.0
        elif out[j] is None and out[i] is not None and out[i] > 0 and 1 - at <= far * size:
            out[j] = 1.0
    return out


def _change_time(video: str, a: float, b: float, faces: list) -> float:
    """When between a and b the camera moved: the biggest change where it was and where it went."""
    if b - a > 2 * SPARSE:
        return (a + b) / 2
    w, h, fps = 128, 72, 15
    cmd = [engine.ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{max(0.0, a):.3f}", "-t", f"{b - a + 0.1:.3f}", "-i", video, "-an",
           "-vf", f"fps={fps},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"]
    try:
        raw = procjob.run(cmd, capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                          creationflags=engine.CREATE_NO_WINDOW).stdout
    except engine.Cancelled:
        raise
    except Exception:
        raw = b""
    n = len(raw) // (w * h)
    if n < 2:
        return (a + b) / 2
    f = np.frombuffer(raw[:n * w * h], dtype=np.uint8).reshape(n, h, w).astype(np.float32)
    mask = np.zeros((h, w), bool)
    for cx, cy, fw, fh in faces:
        mask[int(max(0, cy - fh) * h):int(min(1, cy + fh) * h) + 1, int(max(0, cx - 1.2 * fw) * w):int(min(1, cx + 1.2 * fw) * w) + 1] = True
    d = np.abs(np.diff(f, axis=0))[:, mask].mean(axis=1)
    return min(b, a + (int(np.argmax(d)) + 1) / fps)


def _across(video: str, duration: float, cache_dir: str) -> tuple:
    """(the faces here and there in the whole video, its cameras, the edges of its facecam)."""
    try:
        r = framing.suggest(video, duration, cache_dir=cache_dir)
        c = r.get("cam")
        return [[tuple(f) for f in fs] for fs in r.get("faces") or []], r.get("homes") or [], c and [c[0], c[1], c[0] + c[2], c[1] + c[3]]
    except engine.Cancelled:
        raise
    except Exception:
        return [], [], None


def looks(video: str, start: float, end: float, duration: float, cache_dir: str = "") -> dict:
    """The cameras through start..end: {"cams": [{"face", "edges"}], "segs": [[second of the video, [camera...]]]}."""
    a = max(0.0, math.floor((start - LEAD) / GRID) * GRID)
    b = min(duration or end, math.ceil(end / GRID) * GRID)
    b = max(b, end)
    none = {"v": VERSION, "cams": [], "segs": []}
    if not framing.available() or b - a < 1:
        return none
    key = hashlib.sha1(json.dumps([os.path.basename(video), os.path.getsize(video) if os.path.exists(video) else 0,
                                   round(a, 1), round(b, 1), VERSION]).encode()).hexdigest()[:16]
    cpath = os.path.join(cache_dir, f"cams_{key}.json") if cache_dir else ""
    with _lock:
        lk = _locks.setdefault(cpath or (video, key), threading.Lock())
    with lk:                    # the preview and a render asking at once: one look
        d = persist.read_json(cpath) if cpath else None
        if isinstance(d, dict) and d.get("v") == VERSION:
            return d
        d = _looks(video, a, b, duration, cache_dir)
        if cpath:
            try:
                os.makedirs(cache_dir, exist_ok=True)
                persist.write_json(cpath, d)
            except OSError:
                pass
        return d


def _looks(video: str, a: float, b: float, duration: float, cache_dir: str) -> dict:
    ts, chunks = _read(video, a, b)
    dets, gray = [], []
    for f in chunks:
        dets += [people(fs) for fs in framing.detect_fine(f, framing.KEEP_SCORE)]
        gray.append(f[..., 1])                  # green is close enough to brightness for finding a border
        procjob.current_check()()
    across, known, whole_cam = _across(video, duration, cache_dir)
    if not gray:
        return {"v": VERSION, "cams": [], "segs": []}
    g = np.concatenate(gray)
    places, on = cameras(ts, dets, across, g, known, whole_cam)
    for k, place in enumerate(places.copy()):
        if place.get("resize"):
            first, last, edges = place["resize"]
            replacement = len(places)
            places.append(dict(place, edges=edges))
            for i in range(first, last + 1):
                on[i] = [replacement if c == k else c for c in on[i]]
    segs: list = []
    for i, cams in enumerate(on):
        if segs and segs[-1][1] == cams:
            continue
        segs.append([ts[i], cams, i])
    # a blip (a look or two) isn't a change
    out: list = []
    for k, (t, cams, i) in enumerate(segs):
        stop = segs[k + 1][0] if k + 1 < len(segs) else b
        if out and (stop - t < MIN_SEG or out[-1][1] == cams):
            continue
        out.append([t, cams, i])
    out = out[:MAX_SEGS]
    for k in range(1, len(out)):
        was, now, i = out[k - 1][1], out[k][1], out[k][2]
        moved = [places[c]["face"] for c in set(was) ^ set(now)]
        out[k][0] = round(_change_time(video, ts[i - 1], ts[i], moved), 3)
    if out:
        out[0][0] = a
    used = sorted({c for _, cams, _ in out for c in cams})
    cams = [{"face": [round(v, 4) for v in places[c]["face"]], "edges": places[c]["edges"] or [None] * 4,
             "panel": places[c].get("panel", False), "room_shot": places[c].get("room_shot", False),
             "track": [] if places[c].get("panel") else _track(ts, places[c])} for c in used]
    return {"v": VERSION, "cams": cams, "segs": [[t, [used.index(c) for c in on_]] for t, on_, _ in out]}


def _track(ts: list, p: dict) -> list:
    """Where the face was, look by look [[second, cx, cy]], when it strays from its usual place; [] when it stays there."""
    xy = np.array([f[:2] for f in p["all"]], float)
    if len(xy) >= 3:                         # one look off on its own is a wrong one
        xy[1:-1] = np.median(np.stack([xy[:-2], xy[1:-1], xy[2:]]), axis=0)
    away = np.abs(xy - np.array(p["face"][:2])) / np.array(p["face"][2:])
    return [[round(ts[i], 2), round(float(x), 4), round(float(y), 4)] for i, (x, y) in zip(p["at"], xy)] if away.max() > STRAYS[0] else []


def glide(track: list, box: list, face, edges: Optional[list], a: float, b: float) -> list:
    """How a box moves to keep up with its face from a to b (seconds of the video): [[seconds after a, x, y]] of its left top
    corner, straight lines between them; [] when it needn't (6.41.0). It holds still while they keep well inside it
    (STRAYS), so someone leaning about doesn't make the picture swim, and never leaves the camera or the picture."""
    left, top, right, bottom = [d if e is None else e for e, d in zip(edges or [None] * 4, (0.0, 0.0, 1.0, 1.0))]
    x, y, w, h = box
    out: list = [[track[0][0], x, y]] if track else []
    at, last = face, out[0][0] if out else 0.0
    # more than half of the room beside the face used up
    far = [size * min(max((side / size - 1) * 0.3, STRAYS[0]), STRAYS[1]) for side, size in ((w, face[2]), (h, face[3]))] if track else []
    for i, (t, cx, cy) in enumerate(track):
        if abs(cx - at[0]) > far[0] or abs(cy - at[1]) > far[1]:
            if t - out[-1][0] > 0:
                out.append([max(out[-1][0], last), *out[-1][1:]])           # held until the look before
            # to where they stay for the next few looks, unless they're only passing through here
            mx, my = (float(v) for v in np.median(np.array([p[1:] for p in track[i:i + 4]]), axis=0))
            at = (mx if abs(mx - cx) <= far[0] else cx, my if abs(my - cy) <= far[1] else cy)
            to = [min(max(v, lo), max(lo, hi - size)) for v, lo, hi, size in
                  ((x + at[0] - face[0], left, right, w), (y + at[1] - face[1], top, bottom, h))]
            out.append([t, *to])
        last = t
    if len({(round(p[1], 3), round(p[2], 3)) for p in out}) < 2:
        return []
    when = [p[0] for p in out]
    here = lambda t: [round(float(np.interp(t, when, [p[k] for p in out])), 4) for k in (1, 2)]  # noqa: E731
    out = [[0.0, *here(a)], *([round(p[0] - a, 3), round(p[1], 4), round(p[2], 4)] for p in out if a < p[0] < b), [round(b - a, 3), *here(b)]]
    return out if any(p[1:] != out[0][1:] for p in out) else []


# ---------------------------------------------------------------- your corrections, kept with the video

def _file(workdir: str) -> str:
    return os.path.join(workdir, "cams.json")


def _box(v) -> Optional[list]:
    try:
        x, y, w, h = [float(q) for q in v]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(q) for q in (x, y, w, h)):
        return None
    x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
    w, h = min(w, 1 - x), min(h, 1 - y)
    return [round(q, 4) for q in (x, y, w, h)] if w >= 0.02 and h >= 0.02 else None


def _face(v) -> Optional[list]:
    try:
        f = [float(q) for q in v]
    except (TypeError, ValueError):
        return None
    return [round(q, 4) for q in f] if len(f) == 4 and all(math.isfinite(q) and 0 <= q <= 1 for q in f) and f[2] > 0 and f[3] > 0 else None


def fixes(workdir: str) -> dict:
    """{"boxes": [{"face", "box" (None: taken away)}], "added": [{"box", "a", "b"}], "follow": [{"t", "x", "y"}], "n"}."""
    d = persist.read_json(_file(workdir), {}) if workdir else {}
    d = d if isinstance(d, dict) else {}
    rows = lambda k: [x for x in d.get(k) or [] if isinstance(x, dict)] if isinstance(d.get(k), list) else []  # noqa: E731
    num = lambda x, *ks: all(isinstance(x.get(k), (int, float)) and math.isfinite(x[k]) for k in ks)  # noqa: E731
    return {"boxes": [x for x in rows("boxes") if _face(x.get("face")) and (x.get("box") is None or _box(x["box"]))],
            "added": [x for x in rows("added") if _box(x.get("box")) and num(x, "a", "b")],
            "follow": [x for x in rows("follow") if num(x, "t", "x", "y")], "n": int(d.get("n") or 0)}


_fix_lock = threading.Lock()


def _holds(box, face) -> bool:
    return box[0] <= face[0] <= box[0] + box[2] and box[1] <= face[1] <= box[1] + box[3]


def _span(row: dict) -> Optional[tuple]:
    """The stretch of the video a corrected box is for, None for all of it."""
    ok = all(isinstance(row.get(k), (int, float)) and math.isfinite(row[k]) for k in ("a", "b"))
    return (row["a"], row["b"]) if ok else None


def _fixed_box(boxes: list, cam: dict, start: float, end: float) -> Optional[dict]:
    """Your correction for this camera in this clip: one made for the clip, else the one for the whole video. One from
    before 6.41.0 that isn't around the face it was kept for says nothing."""
    near = [x for x in boxes if same_place(x["face"], cam["face"])]
    for x in reversed(near):
        s = _span(x)
        if s and min(end, s[1]) - max(start, s[0]) >= 0.5 * (end - start):
            return x
    return next((x for x in reversed(near) if not _span(x) and (x["box"] is None or _holds(x["box"], x["face"]))), None)


def fix(workdir: str, streamer: str, act: dict) -> dict:
    """One correction, kept and learned from. act: {"do": "move", "face", "box", "a", "b" (the clip)} | {"do": "remove", "face"} |
    {"do": "add", "box", "a", "b"} | {"do": "change" or "drop", "i", "box"} (an added box) | {"do": "follow", "t", "x",
    "y"} | {"do": "unfollow", "t"} | {"do": "reset", "what": "boxes" or "follow"}. Raises ValueError when it says nothing."""
    do, vid = str(act.get("do") or ""), os.path.basename(os.path.normpath(workdir))
    with _fix_lock:
        d = fixes(workdir)
        if do in ("move", "remove"):
            face, box = _face(act.get("face")), _box(act.get("box")) if do == "move" else None
            if face is None or (do == "move" and box is None):
                raise ValueError("Drag a box around the camera.")
            row = {"face": face, "box": box}
            if box and not _holds(box, face):
                # 6.41.0: a box that isn't around this face isn't where this camera is: right for the clip you drew it on,
                # wrong for every other one the face is in
                if not all(math.isfinite(float(act.get(k, math.nan))) for k in ("a", "b")):
                    raise ValueError("Drag a box around the camera.")
                row.update(a=round(float(act["a"]), 2), b=round(float(act["b"]), 2))

            def replaced(x: dict) -> bool:
                """A box for one clip leaves the one for all of them; either way those for other clips stay, unless the
                camera's taken away."""
                s, here = _span(x), _span(act)
                if not same_place(x["face"], face) or s is None:
                    return s is None and _span(row) is None and same_place(x["face"], face)
                return do == "remove" or here is None or min(s[1], here[1]) > max(s[0], here[0])
            d["boxes"] = [x for x in d["boxes"] if not replaced(x)] + [row]
            if box:
                camlearn.forget(vid, camlearn._key(face), "skips")
                camlearn.learn_box(streamer, vid, face, box)
            else:
                camlearn.learn_skip(streamer, vid, face)
        elif do == "add":
            box = _box(act.get("box"))
            a, b = float(act.get("a", math.nan)), float(act.get("b", math.nan))
            if box is None or not (math.isfinite(a) and math.isfinite(b) and b > a):
                raise ValueError("Drag a box around the camera.")
            d["added"].append({"box": box, "a": round(a, 2), "b": round(b, 2)})
        elif do in ("change", "drop"):
            i, box = act.get("i"), _box(act.get("box")) if do == "change" else None
            if not isinstance(i, int) or not 0 <= i < len(d["added"]) or (do == "change" and box is None):
                raise ValueError("That box isn't there any more.")
            if box:
                d["added"][i] = dict(d["added"][i], box=box)
            else:
                d["added"].pop(i)
        elif do == "follow":
            t, x, y = (float(act.get(k, math.nan)) for k in ("t", "x", "y"))
            if not all(math.isfinite(v) for v in (t, x, y)):
                raise ValueError("Click someone in the picture.")
            x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
            d["follow"] = sorted([f for f in d["follow"] if abs(f["t"] - t) > 0.5] + [{"t": round(t, 2), "x": round(x, 4), "y": round(y, 4)}],
                                 key=lambda f: f["t"])
            camlearn.learn_follow(streamer, vid, t, x, y)
        elif do == "unfollow":
            t = float(act.get("t", math.nan))
            for f in [f for f in d["follow"] if abs(f["t"] - t) <= 0.5]:
                camlearn.forget(vid, f"{f['t']:.0f}", "follow")
                d["follow"].remove(f)
        elif do == "reset":
            if act.get("what") == "follow":
                d["follow"] = []
                camlearn.forget(vid, None, "follow")
            else:
                d["boxes"], d["added"] = [], []
                camlearn.forget(vid, None, "shapes")
                camlearn.forget(vid, None, "skips")
        else:
            raise ValueError("Unknown change.")
        d["n"] += 1
        persist.write_json(_file(workdir), d)
        return d


# ---------------------------------------------------------------- the boxes

def whole(box) -> bool:
    """This box is (nearly) the whole picture, not a camera in it."""
    return float(box[2]) > WHOLE_W and float(box[3]) > WHOLE_H


def panel_box(edges: list) -> list:
    """The complete source inset, independent of the export cell's aspect ratio."""
    left, top, right, bottom = edges
    return [left, top, round(right - left, 4), round(bottom - top, 4)]


def auto_box(face, shape: Optional[dict] = None, edges: Optional[list] = None) -> list:
    """The box around a face: cut the way you cut them (shape), else head and shoulders inside the camera's edges. Never
    the whole picture (6.26.0): on a full-screen camera it's a closer box around the person."""
    cx, cy, fw, fh = face
    if shape and min(1.0, fw * shape["kw"]) > WHOLE_W and min(1.0, fh * shape["kh"]) > WHOLE_H:
        shape = None                         # how you cut a small camera, on a face that fills the picture
    kw, kh, ox, oy = (shape["kw"], shape["kh"], shape["ox"], shape["oy"]) if shape else (FACE_W, FACE_H, 0.5, FACE_Y)
    bare = not shape and edges is not None and all(v is None for v in edges)            # looked for, and there's none
    if not shape:
        if bare:
            kw, kh = BARE_W, BARE_H
        kw, kh = max(min(kw, MOST_W / fw), min(kw, LEAST)), max(min(kh, MOST_H / fh), min(kh, LEAST))
        oy += 0.08 * (FACE_H - kh) / (FACE_H - LEAST)            # a closer box: the face nearer its middle, hair and all
    w, h = min(1.0, fw * kw), min(1.0, fh * kh)
    x, y = cx - w * ox, cy - h * oy
    x, y = min(max(x, 0.0), 1 - w), min(max(y, 0.0), 1 - h)
    # nearly at the picture's edge: up to it. The other side stays (6.40.3: the whole box was moved over, off the person)
    # (not around a cut-out camera: what's beside it there is the game)
    near = 0.0 if bare else 0.03
    x2, y2 = 1.0 if x + w > 1 - near else x + w, 1.0 if y + h > 1 - near else y + h
    x, y = 0.0 if x < near else x, 0.0 if y < near else y
    if edges:
        left, top = edges[0] or 0.0, edges[1] or 0.0
        right, bottom = 1.0 if edges[2] is None else edges[2], 1.0 if edges[3] is None else edges[3]
        if shape:
            # 6.41.0: cut your way, but never past the camera's border onto the game: moved back in, then cut off there
            dx, dy = max(0.0, left - x) - max(0.0, x2 - right), max(0.0, top - y) - max(0.0, y2 - bottom)
            x, y, x2, y2 = x + dx, y + dy, x2 + dx, y2 + dy
        x, y, x2, y2 = max(x, left), max(y, top), min(x2, right), min(y2, bottom)
    return [round(v, 4) for v in (x, y, x2 - x, y2 - y)]


def widen(box: list, edges: list, want: float) -> list:
    """A found box made wider, or taller, towards the shape it's shown in: only into the camera (up to its border on each
    side that has one), so what would be cut off to fill that shape is the camera's own background, not the head."""
    x, y, w, h = box
    left, top, right, bottom = edges
    if w / h < want:
        more = (h * want - w) / 2
        x1, x2 = x - min(more, x - left if left is not None else 0), x + w + min(more, right - x - w if right is not None else 0)
        return [round(v, 4) for v in (min(x, x1), y, max(x + w, x2) - min(x, x1), h)]
    more = (w / want - h) / 2
    y1, y2 = y - min(more, y - top if top is not None else 0), y + h + min(more, bottom - y - h if bottom is not None else 0)
    return [round(v, 4) for v in (x, min(y, y1), w, max(y + h, y2) - min(y, y1))]


def trim(box: list, face, want: float) -> list:
    """The part of a found box that's shown in a cell of this shape: around the face, where the render would keep the middle
    of the box and could cut the head off at a side (6.41.0)."""
    x, y, w, h = box
    if w / h > want:
        n = h * want
        return [round(v, 4) for v in (min(max(face[0] - n / 2, x), x + w - n), y, n, h)]
    n = w / want
    # a cell with little room above and below a close face: the face in its middle, so neither hair nor chin is cut off
    oy = min(0.5, FACE_Y + 0.08 * max(0.0, FACE_H - n / face[3]) / (FACE_H - LEAST))
    return [round(v, 4) for v in (x, min(max(face[1] - n * oy, y), y + h - n), w, n)]


def _overlap(a: list, b: list) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h) / max(1e-9, min(a[2] * a[3], b[2] * b[3]))


def resolve(raw: dict, start: float, end: float, fixed: Optional[dict] = None, streamer: str = "", want=None) -> list:
    """The boxes through a clip: [{"t": seconds into it, "rects", "faces", "src"}], [] when there's nothing to go on.
    A stretch where a box glides also has "moves": for each box, [[seconds into the clip, x, y]] of its left top corner (glide).
    src says where each box came from: "auto", "learned", "fixed", or "added:<i>".
    want: number of facecams -> the shape each is shown in (width / height, in shares of the picture): a found box is
    made wider or taller towards it as far as its camera goes, so less of the head is cut off."""
    fixed = fixed or {"boxes": [], "added": []}
    shape = camlearn.shape(streamer)
    got: list = []
    for c in raw.get("cams") or []:
        face = c["face"]
        mine = _fixed_box(fixed["boxes"], c, start, end)
        if mine is not None:
            box, cut = mine["box"], None
            if box and not 0.8 < face[2] / mine["face"][2] < 1.25:
                cut = camlearn.shape_of(mine["face"], box)              # the camera's another size now: cut the same way
            got.append(("fixed", auto_box(face, cut, c.get("edges")) if cut else box, mine))
            continue
        if c.get("panel"):
            # measured on all sides: what you've drawn on other videos only guesses at it (6.70.1)
            got.append(("auto", panel_box(c["edges"]), None))
            continue
        if c.get("room_shot") and not shape:
            # Allow for a return from outside the frame between samples.
            # The first face we see may already be sitting down.
            room = {"kw": 7.5, "kh": 3.6, "ox": 0.5, "oy": 0.55}
            got.append(("auto", auto_box(face, room, c["edges"]), None))
            continue
        crop_face = face
        if (not shape and len(raw["cams"]) > 1 and face[2] < 0.04 and _corner(face) < 0.7
                and not any(e is not None for e in c.get("edges") or [])):
            # A distant group in an open shot needs context. Give the
            # crop more room without moving the tracked face itself.
            crop_face = [*face[:2], max(0.07, face[2]), max(0.15, face[3])]
        got.append(("learned" if shape else "auto", auto_box(crop_face, shape, c.get("edges")), None))
    skip = [src != "fixed" and camlearn.skipped(streamer, c["face"]) for c, (src, *_) in zip(raw.get("cams") or [], got)]
    segs = [(float(t), on) for t, on in raw.get("segs") or []] or [(start, [])]
    out: list = []
    for k, (t, on) in enumerate(segs):
        stop = segs[k + 1][0] if k + 1 < len(segs) else end
        if min(stop, end) - max(t, start) < 0.2:
            continue
        cells: list = []
        left = [c for c in on if got[c][1] is not None]
        left = [c for c in left if not skip[c]] or left              # never nobody because of an old video
        for c in left:
            src, box, by = got[c]
            face = raw["cams"][c]["face"]
            if any(x["rect"] == box or (by and x["by"] is by) for x in cells):
                continue                                               # one camera, found as two
            twin = next((x for x in cells if _overlap(x["rect"], box) > 0.35), None)
            if twin is not None and "fixed" not in (src, twin["src"]):
                if src != twin["src"] or twin["rect"] != box:          # two people in one camera: a box around both
                    x, y = min(twin["rect"][0], box[0]), min(twin["rect"][1], box[1])
                    x2 = max(twin["rect"][0] + twin["rect"][2], box[0] + box[2])
                    y2 = max(twin["rect"][1] + twin["rect"][3], box[1] + box[3])
                    if whole((x, y, x2 - x, y2 - y)):              # not the whole screen: the nearer person's box
                        if face[2] * face[3] > twin["face"][2] * twin["face"][3]:
                            twin.update(rect=list(box), face=face, src=src, edges=None, cam=None)
                        continue
                    twin["rect"] = [round(v, 4) for v in (x, y, x2 - x, y2 - y)]
                    twin["edges"] = twin["cam"] = None
                continue
            cells.append({"rect": list(box), "face": face, "src": src, "by": by, "cam": raw["cams"][c] if src in ("auto", "learned") else None,
                          "edges": raw["cams"][c].get("edges") if src in ("auto", "learned") else None})
        for i, x in enumerate(fixed["added"]):
            a, b = max(t, start), min(stop, end)
            if min(b, x["b"]) - max(a, x["a"]) >= 0.5 * (b - a):
                cells.append({"rect": _box(x["box"]), "face": None, "src": f"added:{i}"})
        cells = sorted(cells[:MAX_CAMS], key=lambda x: (x["rect"][0] + x["rect"][2] / 2))
        if want and cells:
            shape_ = want(len(cells))
            for x in cells:
                if x["src"] == "auto" and x.get("cam") and x["cam"].get("panel"):
                    continue  # the same source rectangle as a hand-drawn box
                sides = x.get("edges")
                if x.get("cam") and all(e is None for e in sides or [None]) and x["face"][3] * FACE_H > MOST_H:
                    sides = [0.0, 0.0, 1.0, 1.0]        # 6.41.0: someone close to a camera that fills the picture: it's all theirs
                if sides:
                    x["rect"] = widen(x["rect"], sides, shape_)
                if x.get("cam"):
                    x["rect"] = trim(x["rect"], x["face"], shape_)
        if not cells:
            if not out:
                continue
            cells = [{"rect": r, "face": f, "src": s} for r, f, s in zip(out[-1]["rects"], out[-1]["faces"], out[-1]["src"])]
        row = {"t": round(max(0.0, t - start), 3), "rects": [x["rect"] for x in cells], "faces": [x["face"] for x in cells],
               "src": [x["src"] for x in cells]}
        a, b = max(t, start), min(stop, end)
        moves = [glide(x["cam"].get("track") or [], x["rect"], x["face"], x["edges"], a, b) if x.get("cam") else [] for x in cells]
        if any(moves):
            row["moves"] = [[[round(p[0] + a - start, 3), *p[1:]] for p in m] for m in moves]
        if out and out[-1]["rects"] == row["rects"] and not row.get("moves") and not out[-1].get("moves"):
            continue
        out.append(row)
    if out:
        out[0]["t"] = 0.0
    return out


def shift(segs: list, offset: float, length: float) -> list:
    """The boxes for a stretch of the clip (the exact preview), from offset for length seconds."""
    out = []
    for k, s in enumerate(segs):
        stop = segs[k + 1]["t"] if k + 1 < len(segs) else math.inf
        if stop > offset and s["t"] < offset + length:
            out.append(dict(s, t=round(max(0.0, s["t"] - offset), 3),
                            **({"moves": [[[round(p[0] - offset, 3), *p[1:]] for p in m] for m in s["moves"]]} if s.get("moves") else {})))
    return out


def reason(segs: list) -> str:
    """What was found, for Layout and the export's details."""
    if not segs:
        return "No face found in this clip, so the boxes stay where you put them"
    most = max(len(s["rects"]) for s in segs)
    out = "Following the facecam" if most == 1 else f"Following {most} facecams"
    if len(segs) > 1:
        out += f", which change{'s' if most == 1 else ''} {len(segs) - 1} time{'s' if len(segs) > 2 else ''} in this clip"
    if any(m for s in segs for m in s.get("moves") or []):
        out += ", moving with the person in it"
    return out
