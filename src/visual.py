"""
What a clip's picture shows (6.32.0), for the content check (safety.py): a real gun, smoking or vaping, nudity.
screen.py reads the words on screen; this looks at the picture itself.

A frame every EVERY seconds of the clip is looked at, on this PC (nothing is uploaded):

  - SigLIP 2 (Google, Apache 2.0) turns a picture into 768 numbers. It's shown the whole frame and three closer squares of
    it. A small classifier (models/visual_heads.npz, made by scripts/visual_heads.py) says from each one's numbers whether
    there's a real gun or smoking in it (6.60.0: before, the frame was compared with descriptions, which caught far less).
  - The descriptions (models/visual_prompts.npz, made by scripts/visual_prompts.py) still say which frames are close to
    nudity, and which are a game or a drawing.
  - Nudity needs two more models to agree: Marqo's (Apache 2.0) and Freepik's (MIT), which tells nudity from bare arms and
    legs. Each is asked only about what the one before it found. Without the last, white clothes in a white room were nudity.

Something is flagged once it's in two frames in a row, so one odd frame isn't. How often it's right and wrong is in
docs/audits/picture-check-2026-12-31.md. It misses small things: a gun held across a room, a cigarette far from the camera.
It doesn't look for blood, fights or pills: fights were tried and calm security-camera videos were taken for them, and
there was nothing sound to test the others on. Credits: models/CREDITS-visual.txt.

It's off until switched on in Settings › Content check, which downloads the models (209 MB).
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path
from typing import Callable, Optional

import numpy as np

import paths

EVERY = 2.0             # seconds between two frames looked at (as screen.EVERY)
MOST = 60               # frames of one clip at most (a longer clip is looked at further apart)
TIMEOUT = 180
IN_A_ROW = 2            # frames in a row something has to be in
VERSION = 2             # raise it when the models, descriptions or limits change: clips are looked at again
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

SEE, NUDE, LEVELS = 256, 384, 448       # the size of picture each model takes
CROPS = 3               # closer squares of a frame: left, middle, right (top to bottom when it's tall)
SCALE = 100.0           # how sharply the closest description wins

KINDS = ("gun", "smoke", "nude")
LIMITS = {"gun": 2.0, "smoke": 1.8}     # what the classifier has to give the whole frame or one of its squares
NUDE_NEAR = 0.3         # nudity: the share of the frame's likeness to its descriptions,
NUDE_SURE = 0.9         # how sure Marqo's model has to be,
NUDE_LEVEL = 0.4        # and Freepik's, of its highest level (bare arms and legs are the one below)
NOT_GAME = 0.3          # a frame this much like a game or a drawing is never nudity

_HF = "https://huggingface.co/"
_OURS = "https://github.com/allen1versonfr/ClipRadar/releases/download/models-v1/"
# file -> (where to get it, first to last, its SHA-256, its size in MB)
MODELS = {
    "visual_siglip2.onnx": (
        [_OURS + "visual_siglip2.onnx",
         _HF + "onnx-community/siglip2-base-patch32-256-ONNX/resolve/7efccb86b5b6601bfe9e14326e1c11b40b68d44c/onnx/vision_model_uint8.onnx"],
        "82b3e1153198db893a275b0bf08c787e88b60e3213379b2cef2efc31f9e91b9a", 96),
    "visual_nudity.onnx": (
        [_OURS + "visual_nudity.onnx",
         _HF + "KanariKanaru/nsfw-image-detection-384-onnx/resolve/8edc47eedf74b30fd379673bc202fe3b754b1538/model.onnx"],
        "e9350e576608afe4b57a089ffeb0ebafa1389cdcea4882dd61df28c45f1c24d2", 22),
    "visual_levels.onnx": (
        [_OURS + "visual_levels.onnx",
         _HF + "sitatech/freepik_nsfw_detector_onnx/resolve/250a86051c7302bc6943ea35b9d778765ca13452/onnx/model_int8.onnx"],
        "fb601c3c3521b065f694bf46e6effffdf7b35642dd0837b6360e0c282233e410", 91),
}
SIZE_MB = sum(m[2] for m in MODELS.values())

# a stand-in for the models, for tests: LOOKER(frames) -> [{kind: seen or not} for each frame]
LOOKER: Optional[Callable[[list], list]] = None

_lock = threading.Lock()            # the models: one clip at a time
_sessions: dict = {}
_groups: list = [None]
_heads: list = [None]
_dl_lock = threading.Lock()
_dl: dict = {"on": False, "part": 0.0, "error": ""}


# ---------------------------------------------------------------- the models

def _folder() -> Path:
    return Path(paths.DATA_DIR) / "models"


def model_path(name: str) -> Optional[Path]:
    for d in (Path(paths.RES_DIR) / "models", _folder()):
        p = d / name
        if p.is_file() and p.stat().st_size > 1_000_000:
            return p
    return None


def _shipped(name: str) -> Optional[Path]:
    for d in (Path(paths.RES_DIR) / "models", Path(__file__).resolve().parent / "models"):
        if (d / name).is_file():
            return d / name
    return None


def ready() -> bool:
    return LOOKER is not None or (all(_shipped(n) for n in ("visual_prompts.npz", "visual_heads.npz"))
                                  and all(model_path(n) for n in MODELS))


def _fetch(name: str, progress: Callable[[int], None]) -> None:
    urls, want, _mb = MODELS[name]
    dest = _folder() / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    err: Optional[Exception] = None
    for url in urls:
        h, got = hashlib.sha256(), 0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ClipRadar"})
            with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
                while True:
                    chunk = r.read(1 << 18)
                    if not chunk:
                        break
                    h.update(chunk)
                    f.write(chunk)
                    got += len(chunk)
                    progress(got)
            if h.hexdigest() != want:
                raise RuntimeError("the download was damaged")
            os.replace(tmp, dest)
            return
        except Exception as e:      # noqa: BLE001  the next place is tried
            err = e
            tmp.unlink(missing_ok=True)
    raise RuntimeError(str(err) or "the download failed")


def download() -> None:
    """Get the models that aren't here yet. Raises when one can't be had from anywhere."""
    need = [n for n in MODELS if not model_path(n)]
    total, done = max(1, sum(MODELS[n][2] for n in need)) * 1e6, 0.0
    for n in need:
        def step(got: int, before: float = done):
            _dl["part"] = min(1.0, (before + got) / total)
        _fetch(n, step)
        done += MODELS[n][2] * 1e6


def download_soon() -> None:
    """download() on a thread of its own, once at a time; state() says how far it is."""
    with _dl_lock:
        if _dl["on"] or ready():
            return
        _dl.update(on=True, part=0.0, error="")

    def go():
        try:
            download()
        except Exception as e:      # noqa: BLE001  said in Settings
            _dl["error"] = str(e)[:160]
        finally:
            _dl["on"] = False
    threading.Thread(target=go, name="visual-download", daemon=True).start()


def state() -> dict:
    """For Settings: {"ready", "downloading", "part": 0 to 1, "error", "mb"}."""
    return {"ready": ready(), "downloading": bool(_dl["on"]), "part": round(float(_dl["part"]), 3),
            "error": str(_dl["error"]), "mb": SIZE_MB}


def _session(name: str):
    s = _sessions.get(name)
    if s is None:
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = min(2, max(1, (os.cpu_count() or 2) - 1))      # few: it can run beside a game
        so.add_session_config_entry("session.intra_op.allow_spinning", "0")
        s = _sessions[name] = ort.InferenceSession(str(model_path(name)), so, providers=["CPUExecutionProvider"])
    return s


def _load_groups() -> tuple:
    """(the descriptions as unit vectors, the group each is in)."""
    if _groups[0] is None:
        with np.load(_shipped("visual_prompts.npz"), allow_pickle=False) as z:
            vecs, groups = z["vectors"].astype(np.float32), z["groups"].astype(str)
        _groups[0] = (vecs / np.linalg.norm(vecs, axis=1, keepdims=True), groups)
    return _groups[0]


def _load_heads() -> tuple:
    """The classifier: (the kinds, a row of weights for each, what's added to each)."""
    if _heads[0] is None:
        with np.load(_shipped("visual_heads.npz"), allow_pickle=False) as z:
            _heads[0] = ([str(k) for k in z["kinds"]], z["weights"], z["bias"])
    return _heads[0]


# ---------------------------------------------------------------- the frames

def _graph(every: float) -> str:
    """FFmpeg's filters: each frame as one tall RGB picture NUDE wide: the whole frame at SEE x SEE, then CROPS squares of it."""
    crops = "".join(f"[c{i}]crop='min(iw,ih)':'min(iw,ih)':'(iw-min(iw,ih))*{i / (CROPS - 1):g}':"
                    f"'(ih-min(iw,ih))*{i / (CROPS - 1):g}',scale={NUDE}:{NUDE}:flags=bicubic,setsar=1[s{i}];" for i in range(CROPS))
    return (f"[0:v]fps=1/{every:.3f}:start_time=0,split={CROPS + 1}[a]" + "".join(f"[c{i}]" for i in range(CROPS)) + ";"
            f"[a]scale={SEE}:{SEE}:flags=bicubic,setsar=1,pad={NUDE}:{SEE}[whole];" + crops
            + "[whole]" + "".join(f"[s{i}]" for i in range(CROPS)) + f"vstack=inputs={CROPS + 1}[v]")


KEYS_ENOUGH = 0.8       # of the frames wanted, this share has to be a different picture for keyframes alone to do


def _decode(video: str, start: float, end: float, every: float, check, keyframes: bool) -> np.ndarray:
    import engine
    import procjob
    cmd = [engine.ffmpeg(), "-v", "error", "-nostdin", "-skip_frame", "nokey" if keyframes else "noref",
           "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.1, end - start):.3f}", "-i", video, "-an",
           "-filter_complex", _graph(every), "-map", "[v]", "-frames:v", str(MOST), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    raw = procjob.run(cmd, check=check, capture_output=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL,
                      creationflags=CREATE_NO_WINDOW).stdout or b""
    h = SEE + CROPS * NUDE
    n = len(raw) // (h * NUDE * 3)
    return np.frombuffer(raw, np.uint8, n * h * NUDE * 3).reshape(n, h, NUDE, 3)


def _frames(video: str, start: float, end: float, every: float, check=None) -> list:
    """[(the whole frame, [its squares])] of start..end, one every `every` seconds, as uint8 RGB. Keyframes only when the
    video has one that often (a Twitch VOD has, every 2 s), several times faster. When it hasn't, a frame between two
    keyframes would repeat the last one, and one odd frame would count as two in a row: then the frames between are read."""
    a = _decode(video, start, end, every, check, True)
    want = min(MOST, max(1, int((end - start) / every)))
    new = sum(1 for i in range(len(a)) if i == 0 or not np.array_equal(a[i], a[i - 1]))
    if new < want * KEYS_ENOUGH:
        a = _decode(video, start, end, every, check, False)
    return [(f[:SEE, :SEE], [f[SEE + i * NUDE:SEE + (i + 1) * NUDE] for i in range(CROPS)]) for f in a]


def _input(img: np.ndarray) -> np.ndarray:
    return (img.astype(np.float32) / 127.5 - 1.0).transpose(2, 0, 1)[None]


def _resized(img: np.ndarray, size: int) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.fromarray(img).resize((size, size), Image.Resampling.BICUBIC))


# ---------------------------------------------------------------- looking

def _numbers(whole: np.ndarray, squares: list) -> np.ndarray:
    """SigLIP's numbers for a frame and each of its squares, as unit vectors."""
    x = np.concatenate([_input(whole)] + [_input(_resized(s, SEE)) for s in squares])
    v = _session("visual_siglip2.onnx").run(["pooler_output"], {"pixel_values": x})[0]
    return v / np.maximum(1e-9, np.linalg.norm(v, axis=1, keepdims=True))


def likeness(v: np.ndarray) -> dict:
    """How much a whole frame (its numbers) is like each group of descriptions; they add up to 1."""
    vecs, groups = _load_groups()
    x = SCALE * (vecs @ v)
    p = np.exp(x - x.max())
    p /= p.sum()
    return {g: float(p[groups == g].sum()) for g in sorted(set(groups))}


def objects(v: np.ndarray) -> dict:
    """What the classifier gives each kind, at its best over the frame and its squares."""
    kinds, weights, bias = _load_heads()
    return dict(zip(kinds, (v @ weights.T + bias).max(axis=0).tolist()))


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()


_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)[:, None, None]       # what Freepik's model was trained with
_STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)[:, None, None]


def nudity(squares: list) -> bool:
    """Both nudity models say so: Marqo's of the surest square, then Freepik's of that same one."""
    s = _session("visual_nudity.onnx")
    sure = [float(_softmax(s.run(["logits"], {"input": _input(sq)})[0][0])[0]) for sq in squares]
    best = int(np.argmax(sure))
    if sure[best] <= NUDE_SURE:
        return False
    x = ((_input(_resized(squares[best], LEVELS)) + 1.0) / 2.0 - _MEAN) / _STD
    levels = _softmax(_session("visual_levels.onnx").run(["logits"], {"pixel_values": x.astype(np.float32)})[0][0])
    return float(levels[3]) > NUDE_LEVEL                # neutral, low, medium, high


def judge(found: dict) -> set:
    """What the classifier sees in a frame."""
    return {k for k, limit in LIMITS.items() if found.get(k, -99.0) > limit}


def near_nudity(like: dict) -> bool:
    return like.get("nude", 0.0) > NUDE_NEAR and like.get("game", 0.0) < NOT_GAME


def in_pairs(n: int, look: Callable[[int, set], set]) -> list:
    """What's in each of n frames, for merge(). look(i, kinds) says which of those kinds frame i shows, which is slow.
    Every other frame is looked at first: something has to be in two in a row (IN_A_ROW), so a frame between only matters
    for what one beside it shows."""
    seen = [look(i, set(KINDS)) if i % 2 == 0 else set() for i in range(n)]
    for i in range(1, n, 2):
        beside = seen[i - 1].union(*seen[i + 1:i + 2])
        if beside:
            seen[i] = look(i, beside)
    return seen


def _look(frames: list, check=None) -> list:
    def look(i: int, kinds: set) -> set:
        if check:
            check()
        v = _numbers(*frames[i])
        got = judge(objects(v))
        if "nude" in kinds and near_nudity(likeness(v[0])) and nudity(frames[i][1]):
            got.add("nude")
        return got & kinds

    with _lock:
        try:
            return in_pairs(len(frames), look)
        finally:
            _sessions.clear()       # about 600 MB, and a clip is only looked at once


def merge(seen: list, start: float, every: float) -> list:
    """[{kinds} for each frame] -> [{"start", "end", "kind"}] (stream times): a kind in IN_A_ROW frames in a row or more."""
    out = []
    for kind in KINDS:
        run = 0
        for i in range(len(seen) + 1):
            if i < len(seen) and kind in seen[i]:
                run += 1
                continue
            if run >= IN_A_ROW:
                out.append({"start": round(start + (i - run) * every, 2), "end": round(start + i * every, 2), "kind": kind})
            run = 0
    return sorted(out, key=lambda x: (x["start"], x["kind"]))


def read(video: str, start: float, end: float, check=None) -> Optional[list]:
    """What the picture shows from start to end: [{"start", "end", "kind"}] in stream time, or None when it couldn't be
    looked at."""
    if not ready() or end <= start:
        return None
    every = max(EVERY, (end - start) / MOST)
    frames = _frames(video, start, end, every, check)
    if not frames:
        return None
    return merge(LOOKER(frames) if LOOKER is not None else _look(frames, check), start, every)


def _span(d: dict) -> list:
    return [round(float(d["start"]), 2), round(float(d["end"]), 2)]


def _fresh(d: dict) -> bool:
    cur = d.get("visual")
    return isinstance(cur, dict) and cur.get("span") == _span(d) and cur.get("v") == VERSION


def wanted(d: dict, video: str, cfg: dict) -> bool:
    """ensure() would look at the clip now: it's switched on, the models are here, and it wasn't for this start and end."""
    return bool(cfg.get("enabled", True) and cfg.get("picture", False) and video and ready() and not _fresh(d))


def ensure(d: dict, video: str, cfg: Optional[dict] = None, check=None) -> Optional[list]:
    """What the clip's picture shows (d["visual"]), looked at now unless it was for this start and end already. check:
    says it was cancelled (the looking stops). Never raises."""
    try:
        import safety
        cfg = cfg or safety.load_config()
        if not wanted(d, video, cfg):
            return d["visual"].get("seen") if _fresh(d) else None
        if not os.path.exists(video):
            return None
        span = _span(d)
        seen = read(video, span[0], span[1], check)
        if seen is None:
            return None
        d["visual"] = {"span": span, "v": VERSION, "seen": seen}
        return seen
    except Exception as e:      # noqa: BLE001  the rest of the check goes on without it
        try:
            import engine
            if not isinstance(e, engine.Cancelled):
                import errorlog
                errorlog.exc("Looking at a clip's picture")
        except Exception:       # noqa: BLE001
            pass
        return None


def relative(d: dict) -> list:
    """What the clip's picture shows with times from its start (as its words have), for safety.scan."""
    cur = d.get("visual")
    if not isinstance(cur, dict):
        return []
    s, e = float(d["start"]), float(d["end"])
    return [{"start": max(0.0, x["start"] - s), "end": min(e, x["end"]) - s, "kind": x["kind"]}
            for x in cur.get("seen") or [] if x.get("end", 0) > s and x.get("start", 0) < e]
