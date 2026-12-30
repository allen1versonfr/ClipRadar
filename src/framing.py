"""
Framing (3.9): find faces in the video, follow the streamer smoothly in vertical crops, spot a
facecam in a corner, and suggest a layout.

Faces come from a small face detector (UltraFace RFB-320, MIT licence, about 1 MB as ONNX) run
on onnxruntime, which Clip Radar already ships for the laughter detector. Frames are read with
ffmpeg at a few per second, small, so a 60 s clip takes a few seconds.

Everything degrades gracefully: no model, no faces or low confidence means the crop stays where
you put it (Layout › Focus).
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import procjob  # noqa: E402
import threading
from pathlib import Path
from typing import Optional

import numpy as np

import engine

import render
import paths

MODEL = "ultraface-rfb-320.onnx"
IN_W, IN_H = 320, 240
MIN_SCORE = 0.75
SAMPLE_FPS = 4.0              # frames looked at per second while following a face
HOLD_S = 2.0                  # a face that disappears (turned away, covered) is held this long
MAX_SPEED = 0.22              # fastest pan, in source widths per second
DEADZONE = 0.035              # the crop doesn't move for wiggles smaller than this (source widths)
MIN_COVERAGE = 0.3            # under this share of frames with the face, don't follow (fall back)
GROUP_SIZE = 0.4              # another face at least this big (vs the biggest) counts as a second person
GROUP_FIT = 0.92             # people are framed together when they span under this share of the crop
SWITCH_S = 1.5               # someone else is followed only after the person followed is gone this long
TARGETS = ("auto", "largest", "left", "right", "point")
MOVED_LOOKS = 2              # ... but the only face there, where nobody was before, is the same person after this many looks
KEEP_SCORE = 0.6              # a weaker detection still counts when it's the face already followed (a turned head)
FINE_BELOW = 0.9              # the first look found the face in fewer frames than this: look again at twice the size
SECOND_ZOOMS = (2, 3, 4.5, 6.5)     # how much bigger than the face the picture around it is, in a second look
CHUNK = 32                    # frames read and looked at together (a long clip never sits in memory whole)
CUT_DIFF = 28.0               # a new shot: the picture changes this much (mean, 0-255) ...
CUT_HIST = 0.12               # ... and its colours this much (0-2; within a shot, 0.01 to 0.03), from one look to the next
CUT_FPS = 30.0                # how finely a cut's moment is found
MAX_CUTS = 24

_lock = threading.Lock()
_session = [None, False]      # (session, tried)


def model_path() -> Optional[Path]:
    for d in (Path(paths.RES_DIR) / "models" / "face", Path(__file__).resolve().parent / "models" / "face"):
        p = d / MODEL
        if p.is_file():
            return p
    return None


def available() -> bool:
    if model_path() is None:
        return False
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _sess():
    with _lock:
        if not _session[1]:
            _session[1] = True
            try:
                import onnxruntime as ort
                so = ort.SessionOptions()
                so.log_severity_level = 3
                so.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))
                _session[0] = ort.InferenceSession(str(model_path()), so, providers=["CPUExecutionProvider"])
            except Exception:
                _session[0] = None
        return _session[0]


def _nms(boxes: np.ndarray, scores: np.ndarray, iou: float = 0.3) -> list:
    order = np.argsort(-scores)
    keep = []
    while order.size:
        i = order[0]
        keep.append(int(i))
        if order.size == 1:
            break
        r = order[1:]
        xx1 = np.maximum(boxes[i, 0], boxes[r, 0])
        yy1 = np.maximum(boxes[i, 1], boxes[r, 1])
        xx2 = np.minimum(boxes[i, 2], boxes[r, 2])
        yy2 = np.minimum(boxes[i, 3], boxes[r, 3])
        inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        area = lambda b: (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])  # noqa: E731
        o = inter / (area(boxes[i]) + area(boxes[r]) - inter + 1e-9)
        order = r[o <= iou]
    return keep


def detect(frames: np.ndarray, min_score: float = 0.0) -> list:
    """Faces in frames (N x 240 x 320 x 3, RGB uint8). Per frame: [(x1, y1, x2, y2, score)] as
    fractions of the frame, scored at least min_score (MIN_SCORE when not given)."""
    s = _sess()
    if s is None or not len(frames):
        return [[] for _ in range(len(frames))]
    min_score = min_score or MIN_SCORE
    out = []
    for frame in frames:
        # one frame at a time, as the model takes them (a whole clip turned to float32 at once was 4x its size)
        one = ((frame.astype(np.float32) - 127.0) / 128.0).transpose(2, 0, 1)[None]
        sc, bx = s.run(None, {"input": one})
        sc, bx = sc[0, :, 1], bx[0]
        m = sc >= min_score
        if not m.any():
            out.append([])
            continue
        b, c = np.clip(bx[m], 0, 1), sc[m]
        out.append([(*map(float, b[k]), float(c[k])) for k in _nms(b, c)])
    return out


def stream_frames(video: str, start: float, end: float, fps: float = SAMPLE_FPS, w: int = IN_W, h: int = IN_H,
                  chunk: int = CHUNK):
    """Frames of start..end at fps, stretched to w x h (the boxes are fractions, so they map back), as arrays of up
    to `chunk` frames: a long clip is looked at a piece at a time instead of held in memory whole."""
    n_want = max(1, int((end - start) * fps) + 1)
    cmd = [engine.ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.1, end - start):.3f}",
           "-i", video, "-an", "-vf", f"fps={fps},scale={w}:{h}:flags=bilinear", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             creationflags=engine.CREATE_NO_WINDOW)
    except OSError:
        return
    try:
        import procjob
        procjob.adopt(p)
    except Exception:
        pass
    # a stuck read (a damaged file, a network drive gone) ends after as long as the old one-shot read allowed
    timer = threading.Timer(max(60.0, (end - start) * 3 * (w * h) / (IN_W * IN_H)), p.kill)
    timer.daemon = True
    timer.start()
    size, got, buf = w * h * 3, 0, []
    try:
        while got < n_want:
            raw = p.stdout.read(size)
            if len(raw) < size:
                break
            buf.append(np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3))
            got += 1
            if len(buf) >= chunk:
                yield np.stack(buf)
                buf = []
        import procjob
        procjob.current_check()()       # 5.24.0: FFmpeg ended by Cancel stops short: not the clip's last frames
        if buf:
            yield np.stack(buf)
    finally:
        timer.cancel()
        try:
            p.kill()
        except OSError:
            pass
        p.wait()


SPREAD_WORKERS = 4


def _spread_frame(video: str, t: float, fast: bool = True) -> Optional[np.ndarray]:
    """One double-size frame near t. Fast: the keyframe at or before t, decoded alone (the moment doesn't have to
    be exact for spotting a facecam); else the frame at t, decoded up from that keyframe (a file whose keyframes
    aren't marked gives nothing the fast way)."""
    seek = ["-noaccurate_seek", "-skip_frame", "nokey"] if fast else []
    cmd = [engine.ffmpeg(), "-v", "error", "-nostdin", *seek, "-ss", f"{float(t):.3f}", "-i", video, "-frames:v", "1",
           "-an", "-sn", "-dn", "-vf", f"scale={IN_W * 2}:{IN_H * 2}:flags=bilinear", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    try:
        raw = procjob.run(cmd, capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                             creationflags=engine.CREATE_NO_WINDOW).stdout
    except Exception:
        raw = b""
    if len(raw) < IN_W * IN_H * 12:
        return _spread_frame(video, t, False) if fast else None
    return np.frombuffer(raw[: IN_W * IN_H * 12], dtype=np.uint8).reshape(IN_H * 2, IN_W * 2, 3)


def _spread_times(duration: float, count: int = 24) -> list:
    return [float(t) for t in np.linspace(duration * 0.05, duration * 0.95, count)]


def read_spread(video: str, duration: float, count: int = 24) -> np.ndarray:
    """A few frames spread across a whole video, at twice the detector's size (for spotting a facecam:
    webcam faces are small). Each FFmpeg spends most of its time opening the video (a 9-hour VOD's index is tens
    of MB) and, seeking exactly, decoding up to 2 s of frames it throws away; so a few run at once, and each
    decodes only the keyframe it lands on."""
    from concurrent.futures import ThreadPoolExecutor
    ts = _spread_times(duration, count)
    with ThreadPoolExecutor(SPREAD_WORKERS) as ex:
        frames = [f for f in ex.map(lambda t: _spread_frame(video, t), ts) if f is not None]
    return np.stack(frames) if frames else np.zeros((0, IN_H * 2, IN_W * 2, 3), dtype=np.uint8)


def detect_fine(big: np.ndarray, min_score: float = 0.0) -> list:
    """Faces in double-size frames: the whole frame plus each quarter, so small faces are found too."""
    whole = big[:, ::2, ::2]
    out = [list(f) for f in detect(np.ascontiguousarray(whole), min_score)]
    for qy in (0, 1):
        for qx in (0, 1):
            tile = np.ascontiguousarray(big[:, qy * IN_H:(qy + 1) * IN_H, qx * IN_W:(qx + 1) * IN_W])
            for i, faces in enumerate(detect(tile, min_score)):
                for x1, y1, x2, y2, sc in faces:
                    out[i].append(((x1 + qx) / 2, (y1 + qy) / 2, (x2 + qx) / 2, (y2 + qy) / 2, sc))
    res = []
    for faces in out:                            # the same face found twice: keep one
        if not faces:
            res.append([])
            continue
        b = np.array([f[:4] for f in faces])
        c = np.array([f[4] for f in faces])
        res.append([faces[k] for k in _nms(b, c, 0.3)])
    return res


def second_look(frame: np.ndarray, face, shape: float = 16 / 9) -> float:
    """How sure it is that this really is a face, 0-1 (6.40.2). Looked at again nearer, from further away and mirrored, a
    face is still found; a crumpled parcel, a sleeve or a bottle that looked like one (scored up to 0.99) mostly isn't. shape: the video's width / height, as frame is stretched."""
    H, W = frame.shape[:2]
    fw, fh = max(1.0, (face[2] - face[0]) * W), max(1.0, (face[3] - face[1]) * H)
    cx, cy = (face[0] + face[2]) / 2 * W, (face[1] + face[3]) / 2 * H
    looks, wants = [], []
    for zoom in SECOND_ZOOMS:
        # the face is 1/zoom of the picture's height, and has its real proportions in it
        h = fh * zoom
        w = h * (IN_W / IN_H) * (W / H) / shape
        # rows first, then columns: outside the frame is black
        rows = _weights(cy, h, IN_H, H) @ frame.reshape(H, -1).astype(np.float32)
        pic = np.einsum("xw,ywc->yxc", _weights(cx, w, IN_W, W), rows.reshape(IN_H, W, 3), optimize=True).astype(np.uint8)
        looks += [pic, pic[:, ::-1]]
        wants += [(0.5 - fw / w / 2, 0.5 - 0.5 / zoom, 0.5 + fw / w / 2, 0.5 + 0.5 / zoom)] * 2
    return float(np.mean([max((f[4] for f in found if _overlap(f, want) > 0.3), default=0.0)
                          for found, want in zip(detect(np.stack(looks), 0.3), wants)]))


def _weights(mid: float, size: float, n: int, full: int) -> np.ndarray:
    """How much each of a frame's `full` pixels counts in each of n, spread over `size` pixels around mid. Several samples
    for each of the n, so a big part is averaged down and not skipped through."""
    k = max(1, int(np.ceil(size / n)))
    at = mid - size / 2 + (np.arange(n * k) + 0.5) * size / (n * k) - 0.5
    i = np.floor(at).astype(int)
    out = np.zeros((n, full), np.float32)
    for j, part in ((i, 1 - (at - i)), (i + 1, at - i)):
        ok = (j >= 0) & (j < full)
        np.add.at(out, (np.arange(n * k)[ok] // k, j[ok]), part[ok] / k)
    return out


def _overlap(a, b) -> float:
    both = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both + 1e-9)


# ---------------------------------------------------------------- following a face

def _group(faces: list, crop_frac: float) -> Optional[tuple]:
    """Two or more people of similar size who fit in the crop together: one box around them all."""
    size = lambda f: (f[2] - f[0]) * (f[3] - f[1])  # noqa: E731
    big = max(size(f) for f in faces)
    people = [f for f in faces if size(f) >= GROUP_SIZE * big]
    if len(people) < 2:
        return None
    x1, x2 = min(f[0] for f in people), max(f[2] for f in people)
    if x2 - x1 > crop_frac * GROUP_FIT:
        return None
    return (x1, min(f[1] for f in people), x2, max(f[3] for f in people), min(f[4] for f in people), "group")


def _pick(faces: list, prev: Optional[float], target: str, point: tuple, crop_frac: float = 0.0,
          was: Optional[tuple] = None) -> Optional[tuple]:
    """The face to follow in one frame. In automatic mode, people sitting together (a duo stream,
    a guest) are framed as a group when they fit in the crop. was: the face followed last (6.16.0), so when two people
    are close or pass each other it stays with the one of the same height and size."""
    if not faces:
        return None
    cx = lambda f: (f[0] + f[2]) / 2  # noqa: E731
    size = lambda f: (f[2] - f[0]) * (f[3] - f[1])  # noqa: E731
    if target == "auto" and len(faces) > 1 and 0 < crop_frac < 1:
        g = _group(faces, crop_frac)
        if g is not None:
            return g
    if prev is not None and target in ("auto", "point"):
        if was is None or len(was) > 5:
            near = min(faces, key=lambda f: abs(cx(f) - prev))
        else:
            close = [f for f in faces if abs(cx(f) - prev) < 0.12] or faces
            near = min(close, key=lambda f: abs(cx(f) - prev) + 0.5 * abs(f[1] + f[3] - was[1] - was[3]) / 2
                       + 0.5 * abs((f[2] - f[0]) - (was[2] - was[0])))
        if abs(cx(near) - prev) < 0.12:
            return near                          # keep following the same person
    if target == "left":
        return min(faces, key=cx)
    if target == "right":
        return max(faces, key=cx)
    if target == "point":
        return min(faces, key=lambda f: (cx(f) - point[0]) ** 2 + ((f[1] + f[3]) / 2 - point[1]) ** 2)
    return max(faces, key=size)                  # auto / largest: the biggest face is usually the streamer


def thumbs(frames: np.ndarray) -> list:
    """What cut finding keeps of each frame: a tiny grey picture and a colour histogram (a few KB, not the frame)."""
    out = []
    for f in frames:
        small = f[::8, ::8].astype(np.float32)
        # The decoder sends uint8 RGB. The top four bits give exactly the
        # original 16 bins per channel without rebuilding three sets of edges.
        if f.dtype == np.uint8:
            bins = f[::8, ::8] >> 4
            hist = np.concatenate([np.bincount(bins[..., c].ravel(), minlength=16) for c in range(3)])
        else:
            hist = np.concatenate([np.histogram(small[..., c], bins=16, range=(0, 256))[0] for c in range(3)])
        out.append((small.mean(axis=2), hist / max(1.0, hist.sum() / 3)))
    return out


def _change(a, b) -> tuple:
    return float(np.abs(a[0] - b[0]).mean()), float(np.abs(a[1] - b[1]).sum() / 3)


def find_cuts(th: list) -> list:
    """Frame numbers where a new shot starts (an edited video's cuts, a stream switching scenes): the picture and
    its colours both change at once. A camera that moves or turns changes the picture, but keeps its colours."""
    if len(th) < 2:
        return []
    ch = [_change(a, b) for a, b in zip(th, th[1:])]
    pix = np.array([c[0] for c in ch])
    cuts = []
    for k, (d, hd) in enumerate(ch):
        near = np.delete(pix[max(0, k - 4):k + 5], min(k, 4))
        if d >= CUT_DIFF and hd >= CUT_HIST and d >= 2.5 * max(4.0, float(np.median(near)) if near.size else 0.0):
            cuts.append(k + 1)
    return cuts[:MAX_CUTS]


CUT_W, CUT_H = 64, 36


def _cut_window(start: float, i: int, fps: float) -> tuple:
    return start + (i - 1) / fps, start + i / fps


def _cut_from(raw: bytes, start: float, i: int, fps: float) -> float:
    a, b = _cut_window(start, i, fps)
    w, h = CUT_W, CUT_H
    k = len(raw) // (w * h * 3)
    if k < 2:
        return (i - 0.5) / fps
    f = np.frombuffer(raw[: k * w * h * 3], dtype=np.uint8).reshape(k, h, w, 3).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2, 3))
    # the new shot's first frame is read at most a step after the cut: its middle is closest
    return round(min(b, max(a, a + (int(np.argmax(d)) + 1.5) / CUT_FPS)) - start, 3)


def _cut_input(video: str, start: float, i: int, fps: float) -> list:
    a, b = _cut_window(start, i, fps)
    return ["-ss", f"{max(0.0, a):.3f}", "-t", f"{b - a + 1 / CUT_FPS:.3f}", "-i", video]


CUT_VF = f"fps={CUT_FPS},scale={CUT_W}:{CUT_H}:flags=bilinear"


def cut_time(video: str, start: float, i: int, fps: float = SAMPLE_FPS) -> float:
    """When the cut found between looks i-1 and i really happens (seconds from start), to a frame or so: the
    crop jumps there, not up to a quarter second early or late."""
    cmd = [engine.ffmpeg(), "-v", "error", "-nostdin", *_cut_input(video, start, i, fps), "-an", "-vf", CUT_VF,
           "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    try:
        raw = procjob.run(cmd, capture_output=True, timeout=30, stdin=subprocess.DEVNULL,
                             creationflags=engine.CREATE_NO_WINDOW).stdout
    except Exception:
        raw = b""
    return _cut_from(raw, start, i, fps)


def cut_times(video: str, start: float, idx: list, fps: float = SAMPLE_FPS) -> list:
    """cut_time for several cuts in one FFmpeg run: each cut's window is its own input, seeked the same way, and written
    to its own file, so every window gets the same frames as cut_time's. Before 4.49 this was one run per cut, one
    after another: 9 launches and 1.9 s of a 4.2 s face step on a cut-heavy clip (efficiency audit 2026-11-08, F5)."""
    if len(idx) < 2:
        return [cut_time(video, start, i, fps) for i in idx]
    import tempfile
    tmp = tempfile.mkdtemp(prefix="vc_cuts_")
    try:
        cmd = [engine.ffmpeg(), "-v", "error", "-nostdin"]
        for i in idx:
            cmd += _cut_input(video, start, i, fps)
        outs = [os.path.join(tmp, f"{n}.rgb") for n in range(len(idx))]
        for n, out in enumerate(outs):
            cmd += ["-map", f"{n}:v:0", "-an", "-vf", CUT_VF, "-pix_fmt", "rgb24", "-f", "rawvideo", out]
        try:
            ok = procjob.run(cmd, capture_output=True, timeout=30 + 5 * len(idx), stdin=subprocess.DEVNULL,
                                creationflags=engine.CREATE_NO_WINDOW).returncode == 0
        except Exception:
            ok = False
        if not ok:
            return [cut_time(video, start, i, fps) for i in idx]         # one at a time, as before
        res = []
        for i, out in zip(idx, outs):
            try:
                with open(out, "rb") as f:
                    raw = f.read()
            except OSError:
                raw = b""
            res.append(_cut_from(raw, start, i, fps))
        return res
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def _steady(x: np.ndarray, fps: float) -> np.ndarray:
    """One shot's face positions as a camera would move: no single-frame jumps, no chasing small wiggles,
    smooth both ways (no lag), and never faster than MAX_SPEED."""
    n = len(x)
    k = 5
    pad = np.pad(x, (k // 2, k // 2), mode="edge")
    x = np.array([np.median(pad[i:i + k]) for i in range(n)])
    cam = np.empty(n)
    cam[0] = x[0]
    for i in range(1, n):
        d = x[i] - cam[i - 1]
        cam[i] = cam[i - 1] + (d - np.sign(d) * DEADZONE if abs(d) > DEADZONE else 0.0)
    a = 0.35
    for rng in (range(1, n), range(n - 2, -1, -1)):
        for i in rng:
            j = i - 1 if rng.step == 1 else i + 1
            cam[i] = cam[j] + a * (cam[i] - cam[j])
    # 6.26.0: at most MAX_SPEED, setting off a little before a quick move and arriving a little after it: halfway between
    # the slowest-turning paths above and below. (Only ever chasing it, the face was out of the crop until it caught up.)
    step = MAX_SPEED / fps
    over, under = cam.copy(), cam.copy()
    for i in range(1, n):
        over[i], under[i] = min(over[i], over[i - 1] + step), max(under[i], under[i - 1] - step)
    for i in range(n - 2, -1, -1):
        over[i], under[i] = min(over[i], over[i + 1] + step), max(under[i], under[i + 1] - step)
    return (over + under) / 2


def follow(detections: list, fps: float = SAMPLE_FPS, target: str = "auto", point: tuple = (0.5, 0.4),
           fallback: float = 0.5, crop_frac: float = 0.3164, cuts: tuple = (), picks: tuple = (),
           prefer: Optional[tuple] = None) -> dict:
    """Turn per-frame faces into a smooth path for the crop's centre.
    crop_frac: crop width as a fraction of the source width (how much of the frame shows).
    cuts: seconds where a new shot starts. The crop jumps there, as the video does, instead of panning across
    (a face in the new shot was out of the crop for a second or two), and each shot is framed on its own.
    picks: [(seconds, x, y)] people you clicked (6.16.0): that person is followed from there until the shot changes.
    prefer: (x, y) where the one you follow usually is (camlearn): who automatic starts with when there are several.
    Returns {"path": [(t, x)], "confidence": 0-1, "coverage", "face_y", "face_h", "reason", "cuts"}."""
    n = len(detections)
    cx = lambda f: (f[0] + f[2]) / 2  # noqa: E731
    cuts = sorted({round(float(t), 3) for t in cuts if 0 < float(t) * fps < n - 0.5})
    first_of = {min(n - 1, max(1, int(np.ceil(t * fps - 1e-6)))): t for t in cuts}
    raw = np.full(n, np.nan)
    ys, hs, ws = [], [], []
    prev = None
    away, switch, groups = 0, max(1, int(SWITCH_S * fps)), 0
    was, held = None, False
    pending, others = [], []       # looks at a face that's somewhere new; and where other people have been seen lately
    # a pick in the clip's first second is from its start
    chosen, chose_at = {}, {}
    for t, x, y in sorted(picks) if n else ():
        i = 0 if t < 1 else min(n - 1, int(round(t * fps)))
        chosen[i], chose_at[i] = (x, y), float(t)
    for i, faces in enumerate(detections):
        if i in first_of:
            prev, away, was, held = None, 0, None, False     # a new shot: whoever is in it, from its first frame
            pending, others = [], []
        if i in chosen:
            if i and i not in first_of and prev is not None and abs(chosen[i][0] - prev) > crop_frac / 2:
                first_of[i] = chose_at[i]        # someone out of the crop: it jumps to them, not slides over the game
            prev, away, was, held = chosen[i][0], 0, None, True
            pending, others = [], []
        # a weak detection only keeps the face already followed (a turned head, a hand in front)
        faces = [f for f in faces if f[4] >= MIN_SCORE or (prev is not None and abs(cx(f) - prev) < 0.12)]
        if i in chosen:
            f = min(faces, key=lambda f: abs(cx(f) - chosen[i][0]) + 0.5 * abs((f[1] + f[3]) / 2 - chosen[i][1]), default=None)
            if f is None or abs(cx(f) - prev) >= 0.12:
                raw[i], f = prev, None           # nobody seen where you clicked: there, until they are
        elif held:
            f = _pick(faces, prev, "point", (prev, was[1] if was else 0.4), 0.0, was)
            f = f if f is not None and abs(cx(f) - prev) < 0.12 else None      # only the one you picked
        elif prefer and prev is None and target == "auto" and len(faces) > 1:
            big = max((g[2] - g[0]) * (g[3] - g[1]) for g in faces)
            f = min((g for g in faces if (g[2] - g[0]) * (g[3] - g[1]) >= GROUP_SIZE * big),
                    key=lambda g: abs(cx(g) - prefer[0]) + 0.5 * abs((g[1] + g[3]) / 2 - prefer[1]))
        else:
            f = _pick(faces, prev, target, point, 0.0 if prefer else crop_frac, was)
        if f is not None and prev is not None and i not in chosen and abs(cx(f) - prev) >= 0.12:
            # someone else: only move over once the person followed has really gone (not when
            # they're missed for a moment while a second person is in view)
            away += 1
            # 6.26.0: or once it's plain that it's them, moved fast: the only face in the picture, about the same size, and
            # nobody has been seen over there (they were taken for someone else, and out of the crop for 1.5 s)
            same = (target == "auto" and not held and len(faces) == 1 and was is not None and len(was) <= 5
                    and 0.6 < (f[2] - f[0]) / max(1e-6, was[2] - was[0]) < 1.6 and abs(f[1] + f[3] - was[1] - was[3]) / 2 < 0.2
                    and not any(abs(cx(f) - x) < 0.12 for _, x in others))
            if same and pending and i - pending[-1][0] <= 2:
                pending.append((i, cx(f)))
            else:
                pending = [(i, cx(f))] if same else []
            if len(pending) >= MOVED_LOOKS:
                for k, x in pending[:-1]:
                    raw[k] = x
            elif away < switch:
                f = None
        elif f is not None:
            pending = []
            # who else is about, for the next few seconds
            others = [o for o in others if i - o[0] <= 4 * switch] + [(i, cx(g)) for g in faces if g is not f and abs(cx(g) - cx(f)) >= 0.12]
        if f is not None:
            away, pending = 0, []
            groups += len(f) > 5
            raw[i] = prev = cx(f)
            was = f
            ys.append((f[1] + f[3]) / 2)
            hs.append(f[3] - f[1])
            ws.append(f[2] - f[0])
    starts = sorted({0, *first_of})
    have = ~np.isnan(raw)
    cov = float(have.mean()) if n else 0.0
    out = {"coverage": round(cov, 2), "face_y": round(float(np.median(ys)), 3) if ys else None,
           "face_h": round(float(np.median(hs)), 3) if hs else None, "cuts": len(cuts)}
    if n == 0 or (cov < MIN_COVERAGE and not chosen) or not have.any():
        return dict(out, path=[], confidence=round(cov, 2),
                    reason="No face found" if cov == 0 else "Face only seen now and then, so the crop stays put")
    if not chosen and np.median(ws) < 0.07 and float(np.ptp(raw[have])) < 0.06:
        # a small face that never moves is a facecam overlay: following it would crop to the corner
        return dict(out, path=[], confidence=round(cov, 2), reason="Only a facecam face, so the crop stays put")
    half = crop_frac / 2
    hold = int(HOLD_S * fps)
    every = max(1, int(round(fps / 2)))       # keyframes every half second: the crop moves in straight lines between
    path, jit = [], []
    for s, a in enumerate(starts):
        b = starts[s + 1] if s + 1 < len(starts) else n
        seg, got = raw[a:b], have[a:b]
        if got.any():
            # fill gaps: hold the last position for a while, then ease back to your focus point
            x = seg.copy()
            last, gap, first = None, 0, float(seg[got][0])
            for i in range(len(x)):
                if got[i]:
                    last, gap = seg[i], 0
                    continue
                gap += 1
                base = last if last is not None else first
                x[i] = base if gap <= hold else base + (fallback - base) * min(1.0, (gap - hold) / (fps * 2))
            cam = _steady(x, fps)
            if got.sum() > 2:
                jit.extend(np.abs(np.diff(seg[got])).tolist())
        else:
            cam = np.full(b - a, fallback)    # a shot with nobody in it: your focus point
        cam = np.clip(cam, half, 1 - half) if crop_frac < 1 else np.full(b - a, 0.5)
        if s and path:
            t = first_of[a]
            if t - 0.02 > path[-1][0]:
                path.append((round(t - 0.02, 3), path[-1][1]))     # the old shot's framing up to the cut ...
            path.append((round(t, 3), round(float(cam[0]), 4)))   # ... and the new one's from it
        idx = list(range(a, b, every)) + ([b - 1] if (b - 1 - a) % every else [])
        for i in idx:
            t = round(i / fps, 3)
            if not path or t > path[-1][0]:
                path.append((t, round(float(cam[i - a]), 4)))
    jitter = float(np.median(jit)) if jit else 0.0
    conf = cov * float(np.clip(1 - jitter * 10, 0.5, 1.0))     # a face that jumps around is less certain
    reason = ("Following who you picked" if chosen else "Keeping both people in frame" if groups > 0.5 * have.sum()
              else "Following the face")
    if cuts:
        reason += f", cutting with the video ({len(cuts)} cut{'s' if len(cuts) > 1 else ''})"
    return dict(out, path=path, confidence=round(conf, 2), reason=reason)


# FFmpeg's expression parser refuses expressions nested deeper than about 100 levels (FFmpeg 8 and later;
# 6.1 had no limit), and the crop that uses one then fails to configure. One term per keyframe in a flat
# sum is one level per keyframe: a face path over about 48 s (a keyframe every 0.5 s) went past it, and the
# clip fell back to blur-fit. x_expr picks the segment with a balanced if() tree instead: log2(keyframes)
# levels, so even an hour's path stays far below the limit.
EXPR_MAX_DEPTH = 40


def clean_path(path) -> list:
    """The keyframes of a face path that can be used: (t, centre) pairs of finite numbers, in time order,
    one per time (a repeated time keeps the later keyframe), centres 0..1. Anything else (a stale or
    hand-edited cache, None, NaN, a short entry) is dropped."""
    pts = {}
    for p in path or []:
        try:
            t, c = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if np.isfinite(t) and np.isfinite(c):
            pts[round(t, 3)] = min(max(c, 0.0), 1.0)
    return sorted(pts.items())


def x_expr(path: list, sw: int, cw: int) -> Optional[str]:
    """ffmpeg expression for the crop's left edge over time, from (t, centre) keyframes: straight lines
    between keyframes, held before the first and after the last, always inside 0..sw-cw.
    None when the path has no usable keyframe."""
    hi = max(0, sw - cw)
    pts = [(t, round(min(max(c * sw - cw / 2, 0.0), hi), 1)) for t, c in clean_path(path)]
    if not pts:
        return None
    if len(pts) == 1 or all(x == pts[0][1] for _, x in pts):
        return str(int(pts[0][1]))

    def seg(i: int) -> str:
        (t0, a), (t1, b) = pts[i], pts[i + 1]
        return f"{a:.1f}" if a == b else f"{a:.1f}+{(b - a) / (t1 - t0):.4f}*(t-{t0:.3f})"

    def pick(lo: int, n: int) -> str:
        """The segment for t among segments lo..lo+n-1 (t is already inside their span)."""
        if n == 1:
            return seg(lo)
        mid = lo + n // 2
        return f"if(lt(t,{pts[mid][0]:.3f}),{pick(lo, mid - lo)},{pick(mid, lo + n - mid)})"

    body = (f"if(lt(t,{pts[0][0]:.3f}),{pts[0][1]:.1f},if(gte(t,{pts[-1][0]:.3f}),{pts[-1][1]:.1f},"
            f"{pick(0, len(pts) - 1)}))")
    return f"'clip({body},0,{hi})'"


def expr_depth(expr: str) -> int:
    """How deeply one of x_expr's expressions nests: its brackets (its sums are of two terms, so they add no
    levels of their own the way a long flat sum does)."""
    d = top = 0
    for ch in expr:
        d += ch == "("
        d -= ch == ")"
        top = max(top, d)
    return top


def path_at(path: list, t: float) -> Optional[float]:
    if not path:
        return None
    if t <= path[0][0]:
        return path[0][1]
    for (t0, a), (t1, b) in zip(path, path[1:]):
        if t0 <= t < t1:
            return a + (b - a) * (t - t0) / (t1 - t0)
    return path[-1][1]


def shift(path: list, offset: float, length: float) -> list:
    """The part of a path from offset to offset + length, with times starting at 0."""
    path = clean_path(path)
    if not path:
        return []
    ts = [0.0] + [t - offset for t, _ in path if 0 < t - offset < length] + [length]
    return [(round(t, 3), round(float(path_at(path, t + offset)), 4)) for t in ts]


def crop_frac(info: dict, o) -> float:
    """How much of the source width a full-frame crop shows, for this shape and zoom."""
    W, H = render.out_size(o)
    sw, sh = info["width"], info["height"]
    return min(1.0, min(sw, sh * W / H) / max(1.0, float(getattr(o, "game_zoom", 1.0))) / sw)


def _static_faces(dets: list, samples: list) -> list:
    """Static overlays in full-frame tracking. Use decoded samples and keep manual targets selectable."""
    import framecams
    if len(samples) < 5 or not any(dets):
        return []
    indices, frames = zip(*samples)
    times = [i / SAMPLE_FPS for i in indices]
    places = framecams.group(times, [dets[i] for i in indices])
    photos = [p for p in places if len(p["at"]) >= len(times) * 0.4 and framecams._picture(frames, times, p)]
    if not photos:
        return []
    return [[i, j] for i, fs in enumerate(dets) for j, f in enumerate(fs)
            if any(indices[p["at"][0]] <= i <= indices[p["at"][-1]] + (indices[1] - indices[0] - 1) and framecams._alike(framecams._c(f), p["face"])
                   for p in photos)]


def _faces_of(video: str, start: float, end: float, cpath: str = "", automatic: bool = True) -> tuple:
    """(the faces in each look at a clip, when its shots change, how it was looked at), kept in cpath."""
    def filtered(faces, still):
        if automatic and still:
            ignore = {(i, j) for i, j in still}
            return [[f for j, f in enumerate(fs) if (i, j) not in ignore] for i, fs in enumerate(faces)]
        return faces

    if cpath and os.path.isfile(cpath):
        try:
            with open(cpath, encoding="utf-8") as f:
                d = json.load(f)
            return filtered([[tuple(x) for x in faces] for faces in d["faces"]], d["still"]), d["cuts"], d["looks"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    dets, th, samples = [], [], []
    # Two monochrome frames per second, bounded even for long trims.
    stride = max(1, round(SAMPLE_FPS / 2), int(np.ceil((end - start) * SAMPLE_FPS / 120)))
    for frames in stream_frames(video, start, end):
        first = len(dets)
        dets += detect(frames, KEEP_SCORE)
        for i in range((-first) % stride, len(frames), stride):
            samples.append((first + i, frames[i, ..., 1].copy()))
        th += thumbs(frames)
    cuts = cut_times(video, start, find_cuts(th))
    seen = lambda ds: sum(1 for d in ds if any(f[4] >= MIN_SCORE for f in d)) / max(1, len(ds))  # noqa: E731
    looks = "first look"
    if dets and seen(dets) < FINE_BELOW:
        # Faces under about an eighth of the picture's height (someone standing back, a wide shot) are too small at
        # 320x240 (measured: 1 to 3 of 16 frames with a face 90 px tall in 1080p, 15 to 16 looking at each quarter at
        # twice the size). That's about 5x the work, so only when the first look missed the face in some frames.
        fine = []
        for big in stream_frames(video, start, end, w=IN_W * 2, h=IN_H * 2):
            fine += detect_fine(big, KEEP_SCORE)
        if len(fine) == len(dets) and seen(fine) > seen(dets):
            dets, looks = fine, "looked again closer"
    still = _static_faces(dets, samples)
    if cpath and dets:
        try:
            os.makedirs(os.path.dirname(cpath), exist_ok=True)
            from persist import write_json
            write_json(cpath, {"faces": [[[round(float(v), 4) for v in f] for f in d] for d in dets], "cuts": list(cuts), "looks": looks, "still": still})
        except OSError:
            pass
    return filtered(dets, still), cuts, looks


def track(video: str, start: float, end: float, info: dict, o, cache_dir: str = "", log=lambda m: None,
          picks: tuple = (), prefer: Optional[tuple] = None) -> dict:
    """Follow the face through start..end for a full-frame crop. Cached next to the video, and so are the faces, so
    picking someone else to follow (picks: [(second of the video, x, y)], prefer) doesn't look at the clip again."""
    if not available():
        return {"path": [], "confidence": 0.0, "reason": "Face finding isn't available"}
    target = getattr(o, "track_target", "auto")
    point = (float(getattr(o, "game_x", 0.5)), float(getattr(o, "focus_y", 0.4)))
    cf = crop_frac(info, o)
    picks = tuple((round(max(0.0, t - start), 2), x, y) for t, x, y in picks if start - 0.5 <= t < end)
    clip = [os.path.basename(video), os.path.getsize(video) if os.path.exists(video) else 0, round(start, 2), round(end, 2)]
    sha = lambda v: hashlib.sha1(json.dumps(v).encode()).hexdigest()[:16]  # noqa: E731
    key = sha([*clip, target, point, round(cf, 3), 9, *([picks, prefer] if picks or prefer else [])])
    cpath = os.path.join(cache_dir, f"track_{key}.json") if cache_dir else ""
    if cpath and os.path.isfile(cpath):
        try:
            with open(cpath, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    dets, cuts, looks = _faces_of(video, start, end, os.path.join(cache_dir, f"faces_{sha(clip)}.json") if cache_dir else "",
                                  automatic=target == "auto" and not picks and not prefer)
    res = follow(dets, SAMPLE_FPS, target, point, fallback=point[0], crop_frac=cf, cuts=cuts, picks=picks, prefer=prefer)
    log(f"Framing: {res['reason'].lower()} ({int(res['coverage'] * 100)}% of frames, {looks})")
    if cpath:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            from persist import write_json
            write_json(cpath, res)
        except OSError:
            pass
    return res


# ---------------------------------------------------------------- facecam and layout

def find_facecam(detections: list, gray: Optional[np.ndarray] = None, homes: Optional[list] = None) -> Optional[dict]:
    """A webcam overlay: a smallish face that sits in the same place across the video. gray: the looks themselves (N x
    480 x 640), so the box is held inside the camera's own border (framecams._edges). A person whose camera fills the
    screen isn't one (6.26.0: the box around them was nearly the whole picture)."""
    import framecams
    n = len(detections)
    best, need = None, max(4, n * 0.4)
    for p in framecams.group(list(range(n)), [framecams.people(fs) for fs in detections]):
        w = p["face"][2]
        if w <= 0.2 and len(p["at"]) >= 3 and gray is not None and framecams._picture(gray, list(range(n)), p):
            continue
        home = next((h for h in homes or [] if framecams.same_place(h["face"], p["face"])), None)
        # 6.27.0: there by its room counts as seen, and a camera is chosen over a bigger face in a video being watched
        seen = max(len(p["at"]), home["there"] * n) if home and len(p["at"]) >= 3 else len(p["at"])
        worth = home["worth"] if home else len(p["at"]) / n * w ** 0.5 * (0.1 if homes else 1.0)
        if seen >= need and w <= 0.2 and (best is None or worth > best["worth"]):
            best = dict(p, worth=worth, home=home, seen=seen)
    if best is None:
        return None
    b = np.array(best["all"])
    if best["home"]:
        # moved part way through the video: where it is most of the time
        mine = [f for f in best["all"] if framecams._alike(best["home"]["face"], f)]
        b = np.array(mine) if len(mine) >= 4 else b
    mx, my = float(np.median(b[:, 0])), float(np.median(b[:, 1]))
    still = (np.abs(b[:, 0] - mx) < 0.04) & (np.abs(b[:, 1] - my) < 0.05)
    if still.mean() < 0.7:
        return None
    face = (mx, my, float(np.median(b[still, 2])), float(np.median(b[still, 3])))
    panel = framecams._panel(gray, face, best["at"])
    edges = panel or (framecams._edges(gray[best["at"]], face) if gray is not None else None)
    if edges is None and best["home"]:
        edges = best["home"]["edges"]
    if panel:
        box = framecams.panel_box(panel)
    else:
        box = framecams.auto_box(face, None, edges or ([None] * 4 if gray is not None else None))
    if edges is None:
        # no border anywhere: someone in the middle, or as tall as the picture, is the picture, not a camera in it
        middle = face[2] >= 0.1 and box[0] > 0.0 and box[0] + box[2] < 1.0 and abs(mx - 0.5) < 0.25
        if middle or face[3] * framecams.FACE_H > 0.95:
            return None
    if framecams.whole(box):
        return None
    return {"cam": box, "seen": round(best["seen"] / n, 2), "steady": round(float(still.mean()), 2), "face_w": face[2]}


def part_time_webcam(detections: list, gray: np.ndarray) -> Optional[dict]:
    """A webcam with a border of its own, in only part of a video: many streams switch between it and a full-screen camera
    (6.51.1). Its two seams are the proof a face in the same place for most of the video is otherwise."""
    import framecams
    n, best = len(detections), None
    ts = list(range(n))
    for p in framecams.group(ts, [framecams.people(fs) for fs in detections]):
        if len(p["at"]) < 4 or p["face"][2] < framecams.TINY or framecams._picture(gray, ts, p):
            continue
        # it can be moved or resized a little during a stream: the looks that agree on where it is
        xy, (_, _, w, h) = np.asarray(p["all"]), p["face"]
        near = (np.abs(xy[:, None, :2] - xy[None, :, :2]) < (0.5 * w, 0.35 * h)).all(axis=2)
        mine = near[near.sum(axis=1).argmax()]
        at = [i for i, m in zip(p["at"], mine) if m]
        panel = framecams._panel(gray, tuple(np.median(xy[mine], axis=0).tolist()), at)
        if not panel:
            continue
        # someone in it, not only its lines: a busy picture has lines everywhere
        seen = round(sum(any(framecams._in(framecams._c(f), panel) for f in framecams.people(fs)) for fs in detections) / n, 2)
        if best is None or seen > best["seen"]:
            best = {"cam": framecams.panel_box(panel), "seen": seen, "steady": 1.0}
    return best


def pictures(video: str, duration: float, frames: np.ndarray, homes: list) -> list:
    """Which of a video's likely cameras (framecams.homes) are pictures: thumbnails beside a video, a poster (6.40.3).
    A few of the looks they're in are compared with the video some seconds later: a picture is just the same."""
    from concurrent.futures import ThreadPoolExecutor

    import framecams
    ts = _spread_times(duration)
    if len(frames) != len(ts) or not homes:
        return []                                    # a look is missing: which moment each is from isn't known
    need, looks = [2] * len(homes), []
    while len(looks) < 6 and any(need):
        k = max((i for i in range(len(ts)) if i not in looks), key=lambda i: sum(1 for n, h in zip(need, homes) if n and i in h["at"]))
        if not any(n and k in h["at"] for n, h in zip(need, homes)):
            break
        looks.append(k)
        need = [max(0, n - (k in h["at"])) for n, h in zip(need, homes)]
    with ThreadPoolExecutor(SPREAD_WORKERS) as ex:
        later = dict(zip(looks, ex.map(lambda k: _spread_frame(video, min(ts[k] + 8.0, max(ts[k], duration - 0.5))), looks)))
    out = []
    for h in homes:
        said = []
        for k in looks:
            f = later[k]
            if k in h["at"] and f is not None and not np.array_equal(f, frames[k]):     # the very same frame says nothing
                said.append(framecams.is_still(frames[k][..., 1], f[..., 1], h["face"]))
        said = [s for s in said if s is not None]
        if said and sum(said) > 0.5 * len(said):
            out.append(h)
    return out


LOOK_V = 9                    # what a saved look holds, and how it was worked out
_suggest_locks: dict = {}


def suggest(video: str, duration: float, cache_dir: str = "") -> dict:
    """What layout fits this video: a facecam in a corner (Cam + game), a person filling the frame
    (follow the face), or neither (whole frame). Cached next to the video. Opening a video starts this in the
    background (warm), so pressing Auto-frame usually finds it done; one look per video at a time."""
    cpath = os.path.join(cache_dir, "framing.json") if cache_dir else ""
    with _lock:
        lk = _suggest_locks.setdefault(cpath or video, threading.Lock())
    with lk:
        return _suggest(video, duration, cpath)


def _suggest(video: str, duration: float, cpath: str) -> dict:
    was: list = []
    if cpath and os.path.isfile(cpath):
        try:
            with open(cpath, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("v") == LOOK_V:
                return d
            # the box an older version drew: still not one of yours (framecams.resolve)
            was = [b for b in (d.get("cam"), *(d.get("was") or [])) if isinstance(b, list) and len(b) == 4][:4]
        except (OSError, ValueError, AttributeError):
            pass
    if not available():
        return {"v": LOOK_V, "layout": "", "reason": "Face finding isn't available", "confidence": 0.0}
    frames = read_spread(video, duration)
    dets = detect_fine(frames)
    import framecams
    homes = framecams.homes(dets, frames[..., 1], 8)
    flat = pictures(video, duration, frames, homes)
    if flat:
        dets = [[f for f in d if not any(framecams._alike(framecams._c(f), h["face"]) for h in flat)] for d in dets]
        homes = [h for h in homes if not any(h is q for q in flat)]
    homes = homes[:framecams.MOST_HOMES]
    for h in homes:
        h.pop("at", None)
    seen = sum(1 for d in dets if d) / max(1, len(dets))
    cam = find_facecam(dets, frames[..., 1], homes)
    some = None
    if not cam or cam["face_w"] < framecams.TINY:
        some = part_time_webcam(dets, frames[..., 1])
        if some and (cam or some["seen"] >= 0.5):         # half the video, or instead of a box on an avatar
            cam, some = some, None
    del frames
    if cam:
        res = {"v": LOOK_V, "layout": "split", "cam": cam["cam"], "track": "off", "confidence": cam["steady"],
               "reason": "Found a facecam: camera on top, gameplay below"}
    elif seen >= 0.5:
        big = [max(d, key=lambda f: (f[2] - f[0])) for d in dets if d]
        res = {"v": LOOK_V, "layout": "full", "track": "auto", "confidence": round(seen, 2),
               "face_w": round(float(np.median([f[2] - f[0] for f in big])), 3),
               "face_x": round(float(np.median([(f[0] + f[2]) / 2 for f in big])), 3),
               "face_y": round(float(np.median([(f[1] + f[3]) / 2 for f in big])), 3),
               "reason": "A person fills the frame: following their face"}
    else:
        res = {"v": LOOK_V, "layout": "full", "track": "off", "confidence": round(1 - seen, 2),
               "reason": "No face on screen: showing the middle of the frame"}
    if some:
        res["cam_some"] = some["cam"]                        # for Cam + game when you pick it: the video is mostly without it
    res["homes"], res["was"] = homes, was                    # 6.27.0: its cameras, and their rooms
    res["faces_seen"] = round(seen, 2)
    # 6.16.0: where faces were, look by look (centre and size): a guest's camera is told from a face in a video by it
    res["faces"] = [[[round((f[0] + f[2]) / 2, 3), round((f[1] + f[3]) / 2, 3), round(f[2] - f[0], 3), round(f[3] - f[1], 3)]
                     for f in d] for d in dets]
    if cpath:
        try:
            os.makedirs(os.path.dirname(cpath), exist_ok=True)
            from persist import write_json
            write_json(cpath, res)
        except OSError:
            pass
    return res


DEFAULT_CAM = (0.0, 0.0, 0.25, 0.25)       # RenderOpts.cam: the box nobody has moved


def _is_default_cam(cam) -> bool:
    try:
        return len(cam) == 4 and all(abs(float(a) - b) < 1e-6 for a, b in zip(cam, DEFAULT_CAM))
    except (TypeError, ValueError):
        return False


def untouched(layout: str, cam=None, layout_auto: bool = False) -> bool:
    """Nobody chose the layout: Auto-frame picked it before, or it's still Cam + game with the box in its
    default corner (which on a stream without a facecam shows the chat or a corner of the game)."""
    return bool(layout_auto) or (layout == "split" and _is_default_cam(cam))


def fit(r: dict, layout: str, cam=None, picked: bool = True, auto: bool = False, aspect: str = "9:16") -> dict:
    """What Auto-frame changes, for the layout you're on: {"set": {option: value}, "note": what it did}.
    picked: you chose this layout (Layout › Cam + game, Whole frame, ...); otherwise Auto-frame picks the layout too.
    auto: run by itself on opening a video, not by pressing the button. Then it only fills in what nobody set:
    a facecam box still in its default corner. A box you drew, Follow face turned off, or a focus point you
    moved stay as they are.
    Before 4.42 Auto-frame always switched to Cam + game or Whole frame, so on Cam only, Blur fit or Square blur
    it threw your layout away, and opening a new video only framed it when you were on Cam + game."""
    if not r.get("layout"):
        return {"set": {}, "note": r.get("reason") or "Nothing to suggest."}
    sure = "" if float(r.get("confidence", 1)) >= 0.6 else " (not sure: check it)"
    found_cam, person = r.get("cam"), r.get("layout") == "full" and r.get("track") == "auto"
    if not picked:
        out = {"layout": r["layout"], "layout_auto": True}
        if found_cam:
            out.update(cam=found_cam, cams=[])
        if r.get("track"):
            out["track"] = r["track"]
        if r["layout"] == "split" and aspect == "16:9":
            out["aspect"] = "9:16"           # Cam + game needs a tall frame
        return {"set": out, "note": r.get("reason", "") + sure}
    if layout in ("split", "cam", "square_cam"):
        found_cam = found_cam or r.get("cam_some")
        if found_cam:
            import framecams
            if auto and not _is_default_cam(cam) and not framecams.whole(cam):
                return {"set": {}, "note": "Kept the facecam box you drew."}
            return {"set": {"cam": found_cam, "cams": []}, "note": "Found the facecam: boxed it" + sure}
        tip = ": Whole frame can follow the person instead" if person else ""
        return {"set": {}, "note": "No facecam found, so the box stays where it is" + tip}
    if layout == "full":
        if person:
            return {"set": {} if auto else {"track": "auto"}, "note": "Following the person's face" + sure}
        if found_cam:
            return {"set": {}, "note": "Only a facecam on screen, so the crop stays at the focus point: Cam + game shows it on top"}
        return {"set": {}, "note": "No face on screen, so the crop stays at the focus point"}
    if layout in ("blur", "square"):
        what = "square" if layout == "square" else "picture"
        if person and r.get("face_x") is not None:
            if auto:
                return {"set": {}, "note": ""}
            return {"set": {"game_x": round(min(max(float(r["face_x"]), 0.0), 1.0), 3)},
                    "note": f"Centred the {what} on the person" + sure}
        if found_cam:
            return {"set": {}, "note": "Found a facecam: Cam + game or Cam only show it bigger"}
        return {"set": {}, "note": f"No person on screen, so the {what} stays at the focus point"}
    return {"set": {}, "note": r.get("reason", "")}


def caption_y(face_y: Optional[float], face_h: Optional[float], H: int, default: float) -> float:
    """Captions that would cover the face move below it, or above it if there's no room."""
    if face_y is None or face_h is None:
        return default
    top, bot = (face_y - face_h * 0.7) * H, (face_y + face_h * 0.9) * H
    if top - 140 <= default <= bot + 140:
        below = bot + 230
        return below if below <= H * 0.86 else max(260.0, top - 230)
    return default
