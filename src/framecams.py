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
your correction on this video, the box you drew in Layout when the camera is in it, how you've cut boxes for this streamer
before (camlearn.py), else head and shoulders, held inside the camera's own edges.

Nothing found: the boxes in Layout, as before. Only keyframes are read, so it costs a second or two per clip, once.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import threading
from typing import Optional

import numpy as np

import camlearn
import engine
import framing
import keyframes
import persist
import procjob

VERSION = 5
MAX_CAMS = 4
MAX_SEGS = 8
LEAD = 5.0                  # 6.40.2: at least this much before a clip is looked at too, so where its camera starts is known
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
                ref = tuple(np.median(np.array(p["all"][-5:]), axis=0))
                if same_place(c, ref):
                    far = abs(c[0] - ref[0]) + abs(c[1] - ref[1])
                    if best is None or far < best[0]:
                        best = (far, k)
            if best is not None:
                places[best[1]]["at"].append(i)
                places[best[1]]["all"].append(c)
                taken.add(best[1])
            elif f[4] >= framing.MIN_SCORE:
                places.append({"at": [i], "all": [c]})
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
    poster, a paused video), not someone in front of a camera (6.40.2). Measured on a 1.5 to 8 Mbit/s stream, a picture
    changes by 3 at most and someone sitting as still as they can by 12 or more. None: too small or too plain to say."""
    p, q = _inner(a, face), _inner(b, face)
    if not p.size or p.shape != q.shape or min(float(p.std()), float(q.std())) < 8:
        return None
    d = p - q
    return float(np.percentile(np.abs(d - np.median(d)), 90)) < STILL


def _picture(gray: np.ndarray, ts: list, p: dict) -> bool:
    """This place in a clip is a picture, not a camera: the same in most looks a second and a half or more apart."""
    at, said, j = p["at"], [], 0
    for i in at:
        while j < len(at) and ts[at[j]] - ts[i] < 1.5:
            j += 1
        if j == len(at):
            break
        s = is_still(gray[i], gray[at[j]], p["face"])
        if s is not None:
            said.append(s)
    return len(said) >= 1 and sum(said) >= 0.5 * len(said)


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
            q = {"at": p["at"][part], "all": p["all"][part]}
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


def cameras(ts: list, dets: list, across: list, gray: Optional[np.ndarray] = None, known: Optional[list] = None) -> tuple:
    """(places that are cameras, the look-by-look list of which are on). across: faces seen here and there in the
    whole video, [[(cx, cy, w, h)...] per look]. gray: the looks themselves, and known: the video's cameras (homes); with
    them a camera is known by its room too, so one that's moved and put back is followed there and back, one whose
    streamer looks away is still found, and a face in a video being watched isn't taken for it (6.27.0)."""
    n = len(ts)
    if not n:
        return [], []
    out = []
    places = group(ts, dets)
    if gray is not None:
        # 6.40.2: a thumbnail beside a video never moves; nor is a camera known from the rest of the video one of these
        pictures = [p for p in places if _picture(gray, ts, p)]
        places = _split([p for p in places if not any(p is q for q in pictures)], gray)
        known = [h for h in known or [] if not any(_alike(h["face"], q["face"]) for q in pictures)]
        rooms = [(h, _same_room(_around(gray, h["face"]), *_home_room(h)) >= THERE) for h in known]
    for p in places:
        a, b = p["at"][0], p["at"][-1]
        p["span"] = (a, b)
        p["cover"] = len(p["at"]) / (b - a + 1)
        p["hits"] = sum(1 for fs in across if any(same_place(f, p["face"]) for f in fs))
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
        for p in out:
            home = next((h for h, _ in rooms if _alike(h["face"], p["face"])), None)
            shown = gray[np.flatnonzero(p["here"])[:24]]
            # what this clip shows, then what the rest of the video showed, and only then a line that may be a shelf
            p["edges"] = _fill(_edges(shown, p["face"], lines=False), home, gray[p["at"]], p["face"]) or _edges(shown, p["face"])
            p["own"] = _own(p["edges"], p["face"])
        out = _join(out)
        for p in out:
            home = next((h for h, _ in rooms if _alike(h["face"], p["face"])), None)
            there = home["there"] if home else 0.8 * p["hits"] / max(1, len(across))
            p["weight"] = _worth(p["face"], there, p["own"]) * p["cover"] * min(1.0, float(p["here"].sum()) / 4)
    on: list = []
    top = max((p["weight"] for p in out), default=0.0)
    for i in range(n):
        near = slice(max(0, i - 1), i + 2)
        act = [k for k, p in enumerate(out) if (p["here"][i] or (0 < i < n - 1 and p["here"][near].sum() == 2))]
        if gray is not None:
            # just nudged along: some of its room still looks the same, but the face says which place it is now
            act = [k for k in act if i in out[k]["at"] or not any(
                j != k and i in out[j]["at"] and same_place(out[j]["face"], out[k]["face"]) for j in act)]
            # the camera covered for a moment, or gone: hardly ever is a face in the video it instead
            act = [k for k in act if out[k]["own"] or out[k]["weight"] >= 0.3 * top]
        if not act:
            on.append([])
            continue
        main = max(act, key=lambda k: out[k]["weight"])
        keep = [main]
        for k in sorted(act, key=lambda k: -out[k]["weight"]):
            p = out[k]
            long = ts[p["span"][1]] - ts[p["span"][0]]
            if (k != main and len(p["at"]) >= GUEST_LOOKS and long >= GUEST_S and p["cover"] >= 0.6 and p["steady"]
                    and p["hits"] >= 2 and p["face"][2] >= 0.45 * out[main]["face"][2]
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
    for p in sorted(places, key=lambda p: -len(p["at"])):
        def same(q) -> bool:
            sides = [(a, b) for a, b in zip(p["edges"] or [None] * 4, q["edges"] or [None] * 4)]
            both = [abs(a - b) <= 0.012 for a, b in sides if a is not None and b is not None]
            return (len(both) >= 2 and all(both) and p["own"] and q["own"] and same_place(p["face"], q["face"])
                    and not set(p["at"]) & set(q["at"]))
        twin = next((q for q in out if same(q)), None)
        if twin is None:
            out.append(p)
            continue
        rows = sorted(zip(twin["at"] + p["at"], twin["all"] + p["all"]))
        twin["at"], twin["all"] = [i for i, _ in rows], [f for _, f in rows]
        twin["face"] = tuple(float(v) for v in np.median(np.array(twin["all"]), axis=0))
        twin["here"] = twin["here"] | p["here"]
        twin["span"] = (twin["at"][0], twin["at"][-1])
        twin["hits"] = max(twin["hits"], p["hits"])
        twin["cover"] = max(twin["cover"], p["cover"], float(twin["here"][twin["span"][0]:twin["span"][1] + 1].mean()))
        twin["steady"] = twin["steady"] and p["steady"]
    return out


def _guest(p: dict, main: dict) -> bool:
    """Someone beside the streamer is a guest: in the same camera, or in one of their own where cameras go. Someone in the
    middle of the picture, or much bigger, is in the video they're watching (6.27.0)."""
    if main["own"] and _in(p["face"], main["edges"]):
        return True
    if not main["own"] and not p["own"] and 0.6 < p["face"][2] / main["face"][2] < 1.7:
        return True                          # two people on one full-screen camera
    return _corner(p["face"]) >= (0.6 if p["own"] else 0.9)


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
    # 6.40.2: and it goes on changing further out, as a game does. Someone who sways makes a narrow band of change along
    # their own outline, with the still room past it: that was taken for the camera's border, and cut them off on one side
    out_, in_ = _beyond(moves), _beyond(moves[::-1])[::-1]
    return np.where(peak & (after > times * before + 4.0) & (out_[1:] > 0.4 * after), sharp,
                    np.where(peak & (before > times * after + 4.0) & (in_[:-1] > 0.4 * before), -sharp, 0.0))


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
    """(the faces here and there in the whole video, its cameras, the boxes Auto-frame drew for it)."""
    try:
        r = framing.suggest(video, duration, cache_dir=cache_dir)
        return ([[tuple(f) for f in fs] for fs in r.get("faces") or []], r.get("homes") or [],
                [b for b in (r.get("cam"), *(r.get("was") or [])) if b])
    except engine.Cancelled:
        raise
    except Exception:
        return [], [], []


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
    across, known, auto = _across(video, duration, cache_dir)
    if not gray or not (any(dets) or known):
        return {"v": VERSION, "cams": [], "segs": []}
    g = np.concatenate(gray)
    places, on = cameras(ts, dets, across, g, known)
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
    cams = [{"face": [round(v, 4) for v in places[c]["face"]], "edges": places[c]["edges"] or [None] * 4}
            for c in used]
    return {"v": VERSION, "auto": auto, "cams": cams, "segs": [[t, [used.index(c) for c in on_]] for t, on_, _ in out]}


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


def fix(workdir: str, streamer: str, act: dict) -> dict:
    """One correction, kept and learned from. act: {"do": "move", "face", "box"} | {"do": "remove", "face"} |
    {"do": "add", "box", "a", "b"} | {"do": "change" or "drop", "i", "box"} (an added box) | {"do": "follow", "t", "x",
    "y"} | {"do": "unfollow", "t"} | {"do": "reset", "what": "boxes" or "follow"}. Raises ValueError when it says nothing."""
    do, vid = str(act.get("do") or ""), os.path.basename(os.path.normpath(workdir))
    with _fix_lock:
        d = fixes(workdir)
        if do in ("move", "remove"):
            face, box = _face(act.get("face")), _box(act.get("box")) if do == "move" else None
            if face is None or (do == "move" and box is None):
                raise ValueError("Drag a box around the camera.")
            d["boxes"] = [x for x in d["boxes"] if not same_place(x["face"], face)] + [{"face": face, "box": box}]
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
    # nearly at the picture's edge: up to it. The other side stays (6.40.2: the whole box was moved over, off the person)
    # (not around a cut-out camera: what's beside it there is the game)
    near = 0.0 if bare else 0.03
    x2, y2 = 1.0 if x + w > 1 - near else x + w, 1.0 if y + h > 1 - near else y + h
    x, y = 0.0 if x < near else x, 0.0 if y < near else y
    if edges and not shape:
        x, y = max(x, edges[0] or 0.0), max(y, edges[1] or 0.0)
        x2, y2 = min(x2, edges[2] or 1.0), min(y2, edges[3] or 1.0)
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


def _drawn(face, boxes: list) -> Optional[list]:
    """The box you drew that this camera is in, sized for it."""
    for b in boxes:
        if whole(b):
            continue                         # an older Auto-frame's whole-screen box, not a camera
        s = camlearn.shape_of(face, b)
        if s and 1.2 <= s["kw"] <= 7 and 0.15 <= s["ox"] <= 0.85:
            return b
    return None


def _overlap(a: list, b: list) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h) / max(1e-9, min(a[2] * a[3], b[2] * b[3]))


def resolve(raw: dict, start: float, end: float, drawn: Optional[list] = None, fixed: Optional[dict] = None,
            streamer: str = "", want=None) -> list:
    """The boxes through a clip: [{"t": seconds into it, "rects", "faces", "src"}], [] when there's nothing to go on.
    src says where each box came from: "auto", "learned", "yours" (drawn in Layout), "fixed", or "added:<i>".
    want: number of facecams -> the shape each is shown in (width / height, in shares of the picture): a found box is
    made wider or taller towards it as far as its camera goes, so less of the head is cut off."""
    fixed = fixed or {"boxes": [], "added": []}
    shape = camlearn.shape(streamer)
    # a box Auto-frame put in Layout for the whole video isn't one you drew: this clip's own look is closer (6.27.0)
    drawn = [b for b in drawn or [] if not any(max(abs(float(p) - float(q)) for p, q in zip(a, b)) < 0.002 for a in raw.get("auto") or [])]
    got: list = []
    for c in raw.get("cams") or []:
        face = c["face"]
        mine = next((x for x in fixed["boxes"] if same_place(x["face"], face)), None)
        if mine is not None:
            got.append(("fixed", mine["box"]))
            continue
        d = _drawn(face, drawn or [])
        if d is not None:
            got.append(("yours", [round(float(v), 4) for v in d]))
        else:
            got.append(("learned" if shape else "auto", auto_box(face, shape, c.get("edges"))))
    skip = [src not in ("fixed", "yours") and camlearn.skipped(streamer, c["face"]) for c, (src, _) in zip(raw.get("cams") or [], got)]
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
            src, box = got[c]
            face = raw["cams"][c]["face"]
            if any(x["rect"] == box for x in cells):
                continue                                               # one camera, found as two
            twin = next((x for x in cells if _overlap(x["rect"], box) > 0.35), None)
            if twin is not None and "fixed" not in (src, twin["src"]):
                if src != twin["src"] or twin["rect"] != box:          # two people in one camera: a box around both
                    x, y = min(twin["rect"][0], box[0]), min(twin["rect"][1], box[1])
                    x2 = max(twin["rect"][0] + twin["rect"][2], box[0] + box[2])
                    y2 = max(twin["rect"][1] + twin["rect"][3], box[1] + box[3])
                    if whole((x, y, x2 - x, y2 - y)):              # not the whole screen: the nearer person's box
                        if face[2] * face[3] > twin["face"][2] * twin["face"][3]:
                            twin.update(rect=list(box), face=face, src=src, edges=None)
                        continue
                    twin["rect"] = [round(v, 4) for v in (x, y, x2 - x, y2 - y)]
                    twin["edges"] = None
                continue
            cells.append({"rect": list(box), "face": face, "src": src, "edges": raw["cams"][c].get("edges") if src == "auto" else None})
        for i, x in enumerate(fixed["added"]):
            a, b = max(t, start), min(stop, end)
            if min(b, x["b"]) - max(a, x["a"]) >= 0.5 * (b - a):
                cells.append({"rect": _box(x["box"]), "face": None, "src": f"added:{i}"})
        cells = sorted(cells[:MAX_CAMS], key=lambda x: (x["rect"][0] + x["rect"][2] / 2))
        if want and cells:
            shape_ = want(len(cells))
            for x in cells:
                if x.get("edges"):
                    x["rect"] = widen(x["rect"], x["edges"], shape_)
        if not cells:
            if not out:
                continue
            cells = [{"rect": r, "face": f, "src": s} for r, f, s in zip(out[-1]["rects"], out[-1]["faces"], out[-1]["src"])]
        row = {"t": round(max(0.0, t - start), 3), "rects": [x["rect"] for x in cells], "faces": [x["face"] for x in cells],
               "src": [x["src"] for x in cells]}
        if out and out[-1]["rects"] == row["rects"]:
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
            out.append(dict(s, t=round(max(0.0, s["t"] - offset), 3)))
    return out


def reason(segs: list) -> str:
    """What was found, for Layout and the export's details."""
    if not segs:
        return "No face found in this clip, so the boxes stay where you put them"
    most = max(len(s["rects"]) for s in segs)
    out = "Following the facecam" if most == 1 else f"Following {most} facecams"
    if len(segs) > 1:
        out += f", which change{'s' if most == 1 else ''} {len(segs) - 1} time{'s' if len(segs) > 2 else ''} in this clip"
    return out
