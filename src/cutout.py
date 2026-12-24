"""
The streamer cut out of a frame, for thumbnails (6.39.0): MODNet (portrait matting, Apache 2.0; models/CREDITS-cutout.txt)
says how much of each pixel is the person, hair included. 13 MB, downloaded the first time thumbnails are made, and run on
the processor (about 0.2 s a frame). Only the person whose face was found is kept, not someone behind them.

  person(jpg, w, h, face, cam, out)    writes the cut-out (a PNG with a see-through background); {"box", "left", "right"}
                                       or None when it didn't come out well (the face goes in a box then)
"""

from __future__ import annotations

import hashlib
import os
import struct
import threading
import urllib.request
import zlib
from pathlib import Path
from typing import Callable, Optional

import numpy as np

import engine
import paths
import procjob

MODEL_NAME = "cutout.onnx"
MODEL_URL = os.environ.get("CLIPRADAR_CUTOUT_MODEL_URL",
                           "https://huggingface.co/Xenova/modnet/resolve/fa2fa546052fba4c08921230a26cc69a333fca12/onnx/model_fp16.onnx")
MODEL_SHA256 = "25f165da9bfd30830a575f1f0490f1acd995975cb349bc02f3d79332e1fe5cf6"
MODEL_MB = 13
SIDE = 512              # the short side the model works best at
_session: list = [None]
_lock = threading.Lock()
matte_impl: list = [None]       # tests: a stand-in for the model (an RGB picture -> how much of each pixel is the person, 0-1)


def model_path() -> Path:
    return Path(paths.DATA_DIR) / "models" / MODEL_NAME


def ready() -> bool:
    return matte_impl[0] is not None or (model_path().is_file() and model_path().stat().st_size > 1_000_000)


def download(check: Callable[[], None] = lambda: None):
    dest = model_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(urllib.request.Request(MODEL_URL, headers={"User-Agent": "ClipRadar"}), timeout=30) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 18):
                check()
                h.update(chunk)
                f.write(chunk)
        if h.hexdigest() != MODEL_SHA256:
            raise RuntimeError("the download was damaged")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def release():
    """The model's memory back, once a set is made."""
    with _lock:
        _session[0] = None


def _matte(rgb: np.ndarray) -> np.ndarray:
    if matte_impl[0] is not None:
        return matte_impl[0](rgb)
    with _lock:
        if _session[0] is None:
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.log_severity_level = 3
            so.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))
            _session[0] = ort.InferenceSession(str(model_path()), so, providers=["CPUExecutionProvider"])
        s = _session[0]
        x = rgb.astype(np.float32).transpose(2, 0, 1)[None] / 127.5 - 1
        return s.run(None, {s.get_inputs()[0].name: x})[0][0, 0]


def _read(jpg: str, box: tuple, w: int, h: int) -> np.ndarray:
    x, y, bw, bh = box
    r = procjob.run([engine.ffmpeg(), "-v", "error", "-nostdin", "-i", jpg, "-vf", f"crop={bw}:{bh}:{x}:{y}:exact=1,scale={w}:{h}:flags=lanczos",
                     "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=60, creationflags=engine.CREATE_NO_WINDOW)
    if len(r.stdout or b"") != w * h * 3:
        raise RuntimeError("the frame couldn't be read")
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3)


def _bigger(a: np.ndarray, w: int, h: int) -> np.ndarray:
    """A mask at another size, smoothly."""
    def axis(n, m):
        p = np.clip((np.arange(m) + 0.5) * n / m - 0.5, 0, n - 1)
        i = np.minimum(p.astype(int), max(0, n - 2))
        return i, np.minimum(i + 1, n - 1), (p - i).astype(np.float32)
    y0, y1, fy = axis(a.shape[0], h)
    x0, x1, fx = axis(a.shape[1], w)
    rows = a[y0] * (1 - fy)[:, None] + a[y1] * fy[:, None]
    return rows[:, x0] * (1 - fx) + rows[:, x1] * fx


def _one_person(a: np.ndarray, cx: float, cy: float) -> np.ndarray:
    """Only what's joined to the face at (cx, cy), shares of the picture: not someone else, nor a stray patch."""
    n = 8
    h, w = a.shape[0] // n, a.shape[1] // n
    small = a[:h * n, :w * n].reshape(h, n, w, n).mean(axis=(1, 3)) > 0.3
    on = np.zeros_like(small)
    on[min(h - 1, int(cy * h)), min(w - 1, int(cx * w))] = True
    while True:
        p = np.pad(on, 1)
        more = (p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]) & small
        if (more == on).all():
            break
        on = more
    p = np.pad(on, 1)               # and the soft edge around it
    near = np.zeros_like(on)
    for dy in range(3):
        for dx in range(3):
            near |= p[dy:dy + h, dx:dx + w]
    return a * np.clip(_bigger(near.astype(np.float32), a.shape[1], a.shape[0]) * 2, 0, 1)


def _png(path: str, rgba: np.ndarray):
    h, w = rgba.shape[:2]
    raw = np.concatenate([np.zeros((h, 1), np.uint8), rgba.reshape(h, w * 4)], axis=1).tobytes()

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 4)) + chunk(b"IEND", b""))
    os.replace(tmp, path)


def around(face, cam, w: int, h: int) -> tuple:
    """The part of a w by h frame the person is in, in pixels (x, y, w, h): the facecam, or around the face and down."""
    if cam:
        x1, y1, x2, y2 = cam[0], cam[1], cam[0] + cam[2], cam[1] + cam[3]
    else:
        fw, fh, cx = face[2] - face[0], face[3] - face[1], (face[0] + face[2]) / 2
        x1, y1, x2, y2 = cx - 2.4 * fw, face[1] - 0.8 * fh, cx + 2.4 * fw, face[3] + 2.6 * fh
    x, y = int(max(0, x1) * w), int(max(0, y1) * h)
    return x, y, max(16, int(min(1, x2) * w) - x), max(16, int(min(1, y2) * h) - y)


def _mask(jpg: str, w: int, h: int, face, box: tuple) -> tuple:
    """(how much of each pixel of that part is the person, or None when it didn't come out well; cut off on the left; on
    the right)."""
    x, y, bw, bh = box
    k = SIDE / min(bw, bh)
    mw, mh = (max(SIDE, min(1024, round(v * k / 32) * 32)) for v in (bw, bh))
    a = np.clip((_matte(_read(jpg, box, mw, mh)).astype(np.float32) - 0.12) / 0.76, 0, 1)
    fx1, fx2 = ((f * w - x) / bw for f in (face[0], face[2]))
    fy1, fy2 = ((f * h - y) / bh for f in (face[1], face[3]))
    a = _one_person(a, min(.99, max(0, (fx1 + fx2) / 2)), min(.99, max(0, (fy1 + fy2) / 2)))
    inside = a[int(max(0, fy1) * mh):max(1, int(fy2 * mh)), int(max(0, fx1) * mw):max(1, int(fx2 * mw))]
    side = max(1, mw // 100)
    good = inside.size and inside.mean() >= 0.75 and a.mean() <= 0.93       # no holes in the face, and something taken away
    return a if good else None, bool(a[:, :side].mean() > 0.06), bool(a[:, -side:].mean() > 0.06)


def person(jpg: str, w: int, h: int, face, cam, out: str) -> Optional[dict]:
    box = around(face, cam, w, h)
    a, left, right = _mask(jpg, w, h, face, box)
    if cam and a is not None and (left or right):
        # the facecam was found a little narrower than it is, and that cut them off: look wider
        x1, x2 = (max(0, box[0] - int(left * box[2] * 0.4)), min(w, box[0] + box[2] + int(right * box[2] * 0.4)))
        wide = (x1, box[1], x2 - x1, box[3])
        b, l2, r2 = _mask(jpg, w, h, face, wide)
        if b is not None and l2 + r2 < left + right:
            a, left, right, box = b, l2, r2, wide
    if a is None:
        return None
    # only the part they're in: the thumbnail stands them on its bottom edge
    x, y, bw, bh = box
    rows, cols = np.where(a.max(axis=1) > 0.2)[0], np.where(a.max(axis=0) > 0.2)[0]
    y1, y2, x1, x2 = rows[0] / a.shape[0], (rows[-1] + 1) / a.shape[0], cols[0] / a.shape[1], (cols[-1] + 1) / a.shape[1]
    a = a[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    box = x, y, bw, bh = x + int(x1 * bw), y + int(y1 * bh), max(16, round((x2 - x1) * bw)), max(16, round((y2 - y1) * bh))
    grow = max(1.0, min(2.0, 720 / bh))         # a small facecam is enlarged here, more smoothly than on the canvas
    ow, oh = round(bw * grow), round(bh * grow)
    rgb = _read(jpg, box, ow, oh)
    _png(out, np.dstack([rgb, (np.clip(_bigger(a, ow, oh), 0, 1) * 255).astype(np.uint8)]))
    return {"box": [round(x / w, 5), round(y / h, 5), round(bw / w, 5), round(bh / h, 5)], "left": left, "right": right}
