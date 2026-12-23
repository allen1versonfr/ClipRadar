"""
Who's talking (6.28.0): Text › Captions › A colour for each person. Tells the voices in a clip apart, so its captions can
give everyone but the main person a colour of their own.

  turns(pr, a, b, words) -> [[start, end, person]]     absolute seconds; person 0 is the stream's main voice
  tag(words, turns, offset)                            each word with "sp", the person who said it

A small model (CAM++ from 3D-Speaker, trained on VoxCeleb; Apache 2.0, credited in src/models/CREDITS-speakers.txt;
28 MB as ONNX, downloaded the first time it's used) turns a second and a half of speech into 512 numbers that are
close together for the same voice. Those are taken through the words Whisper heard, grouped, and each word goes to the
voice around it. Nothing leaves the PC.

The voices of a stream are kept in its project folder (voices.json) with the turns of each clip, so a person keeps
their colour from clip to clip, and the preview and the export always agree.
"""

from __future__ import annotations

import hashlib
import os
import threading
import urllib.request
from pathlib import Path
from typing import Callable, Optional

import numpy as np

import paths
import persist

MODEL_NAME = "speakers.onnx"
MODEL_URL = os.environ.get("CLIPRADAR_SPEAKER_MODEL_URL",
                           "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
                           "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx")
MODEL_SHA256 = "98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5"
MODEL_MB = 28

SR = 16000
WIN, HOP = 1.5, 0.5         # seconds of speech looked at in one go, and how far apart
APART = 0.25                # voices less alike than this (cosine, group against group) are two people
KNOWN = 0.45                # a group this like a voice the stream already has is that person
SHORT = 2.0                 # seconds: a person heard for less than this in a clip isn't one (a shout, a sound effect)
MAX_PEOPLE = 4              # captions have this many looks; anyone past it shares the last
VERSION = 1

_session = None
_lock = threading.Lock()            # the model
_book_lock = threading.RLock()      # voices.json
embed_impl: list = [None]           # tests: a stand-in for the model, f(samples) -> vector


# ---------------------------------------------------------------- the model

def model_path() -> Optional[Path]:
    for d in (Path(paths.RES_DIR) / "models", Path(paths.DATA_DIR) / "models"):
        p = d / MODEL_NAME
        if p.is_file() and p.stat().st_size > 1_000_000:
            return p
    return None


def ready() -> bool:
    return embed_impl[0] is not None or model_path() is not None


def download(progress: Callable[[float], None] = lambda f: None) -> Path:
    """Fetch the model into the data folder, checked against its known hash."""
    dest = Path(paths.DATA_DIR) / "models" / MODEL_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "ClipRadar"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
        total, got = int(r.headers.get("Content-Length") or 0), 0
        while True:
            chunk = r.read(1 << 18)
            if not chunk:
                break
            h.update(chunk)
            f.write(chunk)
            got += len(chunk)
            if total:
                progress(got / total)
    if h.hexdigest() != MODEL_SHA256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("the download was damaged; try again")
    os.replace(tmp, dest)
    return dest


def _load():
    global _session
    with _lock:
        if _session is None:
            if model_path() is None:
                download()
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = min(4, max(1, (os.cpu_count() or 2) - 1))
            so.add_session_config_entry("session.intra_op.allow_spinning", "0")
            _session = ort.InferenceSession(str(model_path()), so, providers=["CPUExecutionProvider"])
        return _session


def _mel_bank(n_fft: int = 512, bins: int = 80, lo: float = 20.0, hi: float = SR / 2) -> np.ndarray:
    def mel(f):
        return 1127.0 * np.log(1.0 + np.asarray(f, dtype=np.float64) / 700.0)
    edges = np.linspace(mel(lo), mel(hi), bins + 2)
    m = mel(np.arange(n_fft // 2) * SR / n_fft)
    up = (m[None, :] - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
    down = (edges[2:, None] - m[None, :]) / (edges[2:] - edges[1:-1])[:, None]
    return np.maximum(0.0, np.minimum(up, down)).astype(np.float32)


_BANK: list = [None]


def features(x: np.ndarray) -> np.ndarray:
    """What the model hears: 80 log mel bands every 10 ms, each band's average taken out (as Kaldi makes them)."""
    size, step = 400, 160
    if x.size < size:
        x = np.pad(x, (0, size - x.size))
    n = 1 + (x.size - size) // step
    fr = np.lib.stride_tricks.sliding_window_view(x, size)[::step][:n].astype(np.float32)
    fr = fr - fr.mean(axis=1, keepdims=True)
    fr = np.concatenate([fr[:, :1] * (1 - 0.97), fr[:, 1:] - 0.97 * fr[:, :-1]], axis=1)
    win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(size) / (size - 1))) ** 0.85
    p = np.abs(np.fft.rfft(fr * win.astype(np.float32), 512)[:, :256]) ** 2
    if _BANK[0] is None:
        _BANK[0] = _mel_bank()
    f = np.log(np.maximum(p @ _BANK[0].T, 1e-10)).astype(np.float32)
    return f - f.mean(axis=0, keepdims=True)


def _embed(chunks: list) -> np.ndarray:
    """One unit vector for each chunk of samples (all the same length)."""
    if embed_impl[0] is not None:
        v = np.stack([np.asarray(embed_impl[0](c), dtype=np.float32) for c in chunks])
    else:
        s = _load()
        name = s.get_inputs()[0].name
        v = np.concatenate([s.run(None, {name: np.stack([features(c) for c in chunks[i:i + 16]])})[0]
                            for i in range(0, len(chunks), 16)])
    return v / np.maximum(1e-9, np.linalg.norm(v, axis=1, keepdims=True))


# ---------------------------------------------------------------- one clip

def _speech(words: list, a: float, b: float) -> list:
    """The stretches of [a, b] with words in them, joined over short gaps."""
    out: list = []
    for w in sorted(words, key=lambda w: w["start"]):
        s, e = max(a, float(w["start"])), min(b, float(w["end"]))
        if e <= s:
            continue
        if out and s - out[-1][1] < 0.35:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def _windows(spans: list, a: float, b: float) -> list:
    """Where to listen: every HOP through each stretch; one a bit shorter than a window is widened to one."""
    out = []
    for s, e in spans:
        if e - s <= WIN:
            m = min(max((s + e) / 2, a + WIN / 2), max(a + WIN / 2, b - WIN / 2))
            out.append((m - WIN / 2, min(1.0, (e - s) / WIN)))
            continue
        n = max(2, int(np.ceil((e - s - WIN) / HOP)) + 1)
        out += [(float(t), 1.0) for t in np.linspace(s, e - WIN, n)]
    return out


def group(v: np.ndarray, weight: np.ndarray, apart: float = APART) -> np.ndarray:
    """Which voice each vector is: the two most alike groups are joined until none are as alike as `apart`
    (average linkage: the mean likeness between everything in one and everything in the other)."""
    n = len(v)
    lab = np.arange(n)
    if n < 2:
        return np.zeros(n, dtype=int)
    sums = v * weight[:, None]
    w = weight.astype(np.float64).copy()
    sim = (sums @ sums.T) / np.maximum(1e-9, np.outer(w, w))
    np.fill_diagonal(sim, -2)
    alive = np.ones(n, dtype=bool)
    while alive.sum() > 1:
        i, j = divmod(int(np.argmax(sim)), n)
        if sim[i, j] < apart:
            break
        sums[i] += sums[j]
        w[i] += w[j]
        lab[lab == j] = i
        alive[j] = False
        row = (sums @ sums[i]) / np.maximum(1e-9, w * w[i])
        row[~alive] = -2
        row[i] = -2
        sim[i], sim[:, i] = row, row
        sim[j], sim[:, j] = -2, -2
    return np.unique(lab, return_inverse=True)[1]


def _hear(audio: np.ndarray, a: float, b: float, words: list) -> tuple:
    """([(start, end, voice)] for each word, {voice: (vector, seconds)}) for the clip's sound from a to b."""
    ws = sorted((w for w in words if w["end"] > a and w["start"] < b), key=lambda w: w["start"])
    at = _windows(_speech(ws, a, b), a, b)
    if not at or audio is None or audio.size < SR // 2:
        return [], {}
    size = int(WIN * SR)
    chunks = []
    for t, _w in at:
        i = max(0, int((t - a) * SR))
        c = audio[i:i + size]
        chunks.append(np.pad(c, (0, size - c.size)) if c.size < size else c)
    v = _embed(chunks)
    weight = np.array([max(0.15, w) for _t, w in at])
    lab = group(v, weight)
    mid = np.array([t + WIN / 2 for t, _w in at])

    def seconds(k):
        own = np.array([lab[int(np.argmin(np.abs(mid - (w["start"] + w["end"]) / 2)))] == k for w in ws])
        return float(sum(w["end"] - w["start"] for w, o in zip(ws, own) if o))

    # someone heard for a moment only (a shout, a laugh, game sound under a word) is whoever they're most like
    keep = [k for k in range(int(lab.max()) + 1) if seconds(k) >= SHORT]
    if not keep:
        keep = [int(np.argmax(np.bincount(lab, weights=weight)))]
    cen = {k: _unit((v[lab == k] * weight[lab == k, None]).sum(axis=0)) for k in keep}
    c = np.stack([cen[k] for k in keep])
    like = v @ c.T                          # each window against each person
    out = []
    for line in _lines(ws):
        each = []
        for w in line:                      # what's heard around the word, nearest most
            near = np.exp(-((mid - (w["start"] + w["end"]) / 2) / 0.45) ** 2)
            each.append((like * near[:, None]).sum(axis=0) / max(1e-9, near.sum()))
        out += [(w["start"], w["end"], k) for w, k in zip(line, _path(np.array(each)))]
    secs: dict = {}
    for s, e, k in out:
        secs[k] = secs.get(k, 0.0) + e - s
    return out, {k: (c[k], secs[k]) for k in secs}


def _unit(x: np.ndarray) -> np.ndarray:
    return x / max(1e-9, float(np.linalg.norm(x)))


def _lines(ws: list) -> list:
    """Words in runs: a new one after a sentence ends or a pause."""
    out: list = []
    for w in ws:
        p = out[-1][-1] if out else None
        if p is None or w["start"] - p["end"] > 0.6 or str(p["word"]).strip()[-1:] in ".?!":
            out.append([w])
        else:
            out[-1].append(w)
    return out


SWITCH = 0.55               # how much surer another voice has to be, added up over words, for a line to change hands


def _path(each: np.ndarray) -> list:
    """Who says each word of one line: the likeliest way through, where changing person part way costs SWITCH
    (a sentence is mostly one person's)."""
    n, k = each.shape
    best, back = each[0].copy(), []
    for i in range(1, n):
        stay, jump = best, best.max() - SWITCH
        src = np.where(stay >= jump, np.arange(k), int(best.argmax()))
        back.append(src)
        best = np.maximum(stay, jump) + each[i]
    at = int(best.argmax())
    out = [at]
    for src in reversed(back):
        at = int(src[at])
        out.append(at)
    return out[::-1]


def merge(said: list) -> list:
    """Each word's person as turns [start, end, person], the same person's joined."""
    out: list = []
    for s, e, k in said:
        if out and out[-1][2] == k:
            out[-1][1] = round(max(out[-1][1], e), 3)
        else:
            out.append([round(s, 3), round(e, 3), int(k)])
    return out


# ---------------------------------------------------------------- the stream's voices, kept in its folder

def _file(pr: dict) -> str:
    return os.path.join(pr["workdir"], "voices.json")


def _book(pr: dict) -> dict:
    """{"voices": [[512 numbers], ...], "clips": [{"f", "a", "b", "turns"}]}: person k is voices[k]."""
    d = persist.read_json(_file(pr), {}) if pr.get("workdir") else {}
    if not isinstance(d, dict) or d.get("v") != VERSION or not isinstance(d.get("voices"), list) or not isinstance(d.get("clips"), list):
        return {"v": VERSION, "voices": [], "clips": []}
    return d


def _save(pr: dict, book: dict) -> None:
    try:
        persist.write_json(_file(pr), book)
    except OSError:
        pass


def _name(pr: dict) -> str:
    """The video a clip's times are in: the moments of a live session share a folder, each with a file of its own."""
    return os.path.basename(pr.get("video") or "")


def _kept(book: dict, name: str, a: float, b: float) -> Optional[list]:
    """The turns of [a, b], when a clip listened to before covers it (a trim, a few seconds of a clip)."""
    for c in reversed(book["clips"]):
        if c.get("f") == name and c["a"] <= a + 0.25 and c["b"] >= b - 0.25:
            return [t for t in c["turns"] if t[1] > a and t[0] < b]
    return None


def known(pr: dict, a: float, b: float) -> Optional[list]:
    """The turns of [a, b] if they've been worked out already."""
    with _book_lock:
        return _kept(_book(pr), _name(pr), a, b)


SAMPLE_CLIPS, SAMPLE_SECS = 6, 10.0


def _main_voice(pr: dict, audio_of, check) -> Optional[np.ndarray]:
    """The voice heard most across a few of the stream's clips: whose stream it is, nearly always, and so the person
    whose captions keep your own style. None before there's anything to go on."""
    vecs = []
    for c in [c for c in pr.get("clips") or [] if c.get("words")][:SAMPLE_CLIPS]:
        check()
        a = float(c["start"])
        b = min(float(c["end"]), a + SAMPLE_SECS)
        spans = _speech(c["words"], a, b)
        audio = audio_of(a, b) if spans else None
        if audio is None or audio.size < SR:
            continue
        size = int(WIN * SR)
        got = [audio[int((t - a) * SR):int((t - a) * SR) + size] for t, w in _windows(spans, a, b)[::2] if w > 0.6]
        got = [x for x in got if x.size == size]
        if got:
            vecs.append(_embed(got))
    if len(vecs) < 2:
        return None
    v = np.concatenate(vecs)
    lab = group(v, np.ones(len(v)))
    return _unit(v[lab == int(np.argmax(np.bincount(lab)))].mean(axis=0))


def turns(pr: dict, a: float, b: float, words: list, check=lambda: None) -> list:
    """Who talks when in [a, b] of the video (words: absolute times): worked out once, then read from the project."""
    import whisper
    got = known(pr, a, b)
    if got is not None:
        return got

    def audio_of(x, y):
        return whisper.extract_audio(pr["video"], x, y - x)

    said, people = _hear(audio_of(a, b), a, b, words)
    check()
    first = None
    if people:
        with _book_lock:
            fresh = not _book(pr)["voices"]
        first = _main_voice(pr, audio_of, check) if fresh else None
    with _book_lock:
        book = _book(pr)
        got = _kept(book, _name(pr), a, b)             # the same clip listened to twice at once: the first one's answer
        if got is not None:
            return got
        voices = [np.asarray(x, dtype=np.float32) for x in book["voices"]]
        if first is not None and not voices:
            voices.append(first)
        who: dict = {}
        order = sorted(people, key=lambda k: -people[k][1])
        pairs = sorted(((float(people[k][0] @ x), k, i) for k in order for i, x in enumerate(voices)), reverse=True)
        for like, k, i in pairs:            # the surest match first; two people in a clip are never the same voice
            if like >= KNOWN and k not in who and i not in who.values():
                who[k] = i
        for k in order:
            if k not in who:
                who[k] = len(voices)
                voices.append(people[k][0])
        out = merge([(s, e, who[k]) for s, e, k in said])
        book["voices"] = [[round(float(x), 4) for x in v] for v in voices]
        book["clips"] = (book["clips"] + [{"f": _name(pr), "a": round(a, 3), "b": round(b, 3), "turns": out}])[-400:]
        _save(pr, book)
        return out


def make_main(pr: dict, person: int) -> None:
    """This person is the main one (Captions › This is the streamer): they swap places, in every clip."""
    with _book_lock:
        book = _book(pr)
        if not 0 < person < len(book["voices"]):
            return
        v = book["voices"]
        v[0], v[person] = v[person], v[0]
        for c in book["clips"]:
            for t in c["turns"]:
                t[2] = person if t[2] == 0 else 0 if t[2] == person else t[2]
        _save(pr, book)


def tag(words: list, who: list, offset: float = 0.0) -> list:
    """Each word with "sp", who says it: the turn it's in (or nearest to). A word you gave a person yourself keeps it.
    offset: seconds to add to a word's times to get the turns' (a render's words start at 0)."""
    out = []
    for w in words:
        if w.get("sp") is None and who:
            m = (w["start"] + w["end"]) / 2 + offset
            t = min(who, key=lambda t: max(t[0] - m, m - t[1], 0.0))
            w = dict(w, sp=int(t[2]))
        out.append(w)
    return out
