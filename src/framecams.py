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

VERSION = 3
MAX_CAMS = 4
MAX_SEGS = 8
GRID = 10.0                 # clips are looked at in whole tens of seconds: trimming one a little asks nothing again
SPARSE = 8.0                # keyframes further apart than this: ordinary frames instead, one every 2 s
FAR_W, FAR_H = 5.0, 3.0      # a camera's border is looked for this many faces away
MIN_SEG = 2.5               # a change shorter than this isn't one
GUEST_S, GUEST_LOOKS = 8.0, 3
SW, SH = framing.IN_W * 2, framing.IN_H * 2
FACE_W, FACE_H, FACE_Y = 3.0, 2.6, 0.42        # head and shoulders around a face
MOST_W, MOST_H = 0.5, 0.7    # 6.26.0: a found box is at most this much of the picture ...
LEAST = 1.7                  # ... and at least this many faces: someone filling the picture is boxed closer, not whole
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


def cameras(ts: list, dets: list, across: list) -> tuple:
    """(places that are cameras, the look-by-look list of which are on). across: faces seen here and there in the
    whole video, [[(cx, cy, w, h)...] per look]."""
    n = len(ts)
    if not n:
        return [], []
    out = []
    for p in group(ts, dets):
        a, b = p["at"][0], p["at"][-1]
        p["span"] = (a, b)
        p["cover"] = len(p["at"]) / (b - a + 1)
        p["hits"] = sum(1 for fs in across if any(same_place(f, p["face"]) for f in fs))
        xy = np.array(p["all"])
        p["steady"] = float(np.std(xy[:, 0])) < 0.45 * p["face"][2] and float(np.std(xy[:, 1])) < 0.45 * p["face"][3]
        # 6.26.0: somewhere the streamer's face usually is, seen less will do (looking away, a hand up, a headset)
        if len(p["at"]) >= min(2, n) and p["cover"] >= (0.2 if p["hits"] >= 4 else 0.4):
            # someone seen a lot, in a place faces usually are, and big: the streamer
            p["weight"] = (len(p["at"]) / n) * (1 + min(p["hits"], 6)) * math.sqrt(p["face"][2])
            out.append(p)
    on: list = []
    for i in range(n):
        act = [k for k, p in enumerate(out) if p["span"][0] <= i <= p["span"][1]]
        if not act:
            on.append([])
            continue
        main = max(act, key=lambda k: out[k]["weight"])
        keep = [main]
        for k in sorted(act, key=lambda k: -out[k]["weight"]):
            p = out[k]
            long = ts[p["span"][1]] - ts[p["span"][0]]
            if (k != main and len(p["at"]) >= GUEST_LOOKS and long >= GUEST_S and p["cover"] >= 0.6 and p["steady"]
                    and p["hits"] >= 2 and p["face"][2] >= 0.45 * out[main]["face"][2]):
                keep.append(k)
        on.append(sorted(keep[:MAX_CAMS]))
    # nobody seen: whoever was there before, or comes next
    for i in range(1, n):
        on[i] = on[i] or on[i - 1]
    for i in range(n - 2, -1, -1):
        on[i] = on[i] or on[i + 1]
    return out, on


def _strips(gray: np.ndarray, face: tuple) -> tuple:
    """The picture beside a face (rows it's on x every column) and above and below it (columns it's on x every row), one
    per look: where a camera's sides, and its top and bottom, show."""
    cx, cy, w, h = face
    px = lambda v, n: int(min(max(v * n, 0), n - 1))  # noqa: E731
    y1, y2 = px(cy - 0.8 * h, SH), px(cy + 1.0 * h, SH)
    x1, x2 = px(cx - 0.8 * w, SW), px(cx + 0.8 * w, SW)
    return gray[:, y1:y2 + 1, :].astype(np.float32), gray[:, :, x1:x2 + 1].transpose(0, 2, 1).astype(np.float32)


def _borders(m: np.ndarray) -> np.ndarray:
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
    return np.where(peak & (after > 2.0 * before + 4.0), sharp, np.where(peak & (before > 2.0 * after + 4.0), -sharp, 0.0))


def _edges(gray: np.ndarray, face: tuple) -> Optional[list]:
    """The camera's own border around a face, [left, top, right, bottom] (None for a side without one): where the
    changing game meets the still room (_borders), else a straight line, there in every look, along the whole height
    (or width) of the person."""
    if len(gray) < 4:
        return None
    cx, cy, w, h = face
    beside, over = _strips(gray, face)
    if beside.shape[1] < 8 or over.shape[1] < 8:
        return None
    out: list = [None] * 4
    # the nearest place past the person where the room stops and the game starts
    for i, m, at, size, n, near, far in ((0, beside, cx, w, SW, 0.6, FAR_W), (1, over, cy, h, SH, 0.5, FAR_H),
                                         (2, beside, cx, w, SW, 0.6, FAR_W), (3, over, cy, h, SH, 0.5, FAR_H)):
        side = -1 if i < 2 else 1
        steps = side * _borders(m)
        found = np.flatnonzero(steps > 0)
        found = found[(side * (found / n - at) >= near * size) & (side * (found / n - at) <= far * size)]
        if found.size:
            # the top of someone's hair can be a few pixels from the border: of those close together, the sharpest
            close = found[np.abs(found - (found[-1] if i < 2 else found[0])) <= 10]
            k = close[int(np.argmax(steps[close]))]
            out[i] = round(float(k + 1.5 if i < 2 else k + 0.5) / n, 4)
    if any(v is not None for v in out):
        return _to_picture(out, face)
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


def _across(video: str, duration: float, cache_dir: str) -> list:
    try:
        r = framing.suggest(video, duration, cache_dir=cache_dir)
        return [[tuple(f) for f in fs] for fs in r.get("faces") or []]
    except engine.Cancelled:
        raise
    except Exception:
        return []


def looks(video: str, start: float, end: float, duration: float, cache_dir: str = "") -> dict:
    """The cameras through start..end: {"cams": [{"face", "edges"}], "segs": [[second of the video, [camera...]]]}."""
    a = max(0.0, math.floor(start / GRID) * GRID)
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
    if not any(dets):
        return {"v": VERSION, "cams": [], "segs": []}
    g = np.concatenate(gray)
    places, on = cameras(ts, dets, _across(video, duration, cache_dir))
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
    cams = [{"face": [round(v, 4) for v in places[c]["face"]], "edges": _edges(g[places[c]["at"][:24]], places[c]["face"])}
            for c in used]
    return {"v": VERSION, "cams": cams, "segs": [[t, [used.index(c) for c in on_]] for t, on_, _ in out]}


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
    if not shape:
        kw, kh = max(min(kw, MOST_W / fw), min(kw, LEAST)), max(min(kh, MOST_H / fh), min(kh, LEAST))
        oy += 0.08 * (FACE_H - kh) / (FACE_H - LEAST)            # a closer box: the face nearer its middle, hair and all
    w, h = min(1.0, fw * kw), min(1.0, fh * kh)
    x, y = cx - w * ox, cy - h * oy
    x, y = min(max(x, 0.0), 1 - w), min(max(y, 0.0), 1 - h)
    # against the picture's edge: up to it, like framing.find_facecam
    x = 0.0 if x < 0.03 else 1 - w if x + w > 0.97 else x
    y = 0.0 if y < 0.03 else 1 - h if y + h > 0.97 else y
    x2, y2 = x + w, y + h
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
