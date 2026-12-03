"""A live moment found in the saved stream by its sound (5.17.0).

Before 5.8.1 a live session kept its moments in memory only: what's left on disk is each moment's short video
(<live folder>/moments/moment_0001.mp4 ...), cut from the same recording the saved stream was joined from, with no
note of where. Its sound is the stream's sound, sample for sample, so it's found by matching: both are heard as
16 loudness bands every 32 ms, and the moment sits where its bands line up with the stream's (normalised
correlation, averaged over the bands). On real streams the right place scores 0.95 to 1.0 and the next best under
0.65 (checked on a 4.3-hour recording, 2026-12-02), so MATCH is a wide margin.

  bands(pcm)                      the loudness bands of mono 8 kHz sound
  locate(stream, moment)          (seconds into the stream, how well it matched), or None
  recover(live_dir, video, ...)   the session's moments as livemoments.py keeps them, placed by their sound

Hearing the whole stream takes about half a second a minute of stream, once, and only for those older sessions.
"""
import os
import re
import subprocess
from typing import Callable, Optional

import numpy as np

import engine

SR = 8000           # samples a second heard
HOP = 256           # 32 ms a step
WIN = 512
NB = 16             # loudness bands
MATCH = 0.8         # a moment found with less than this isn't placed
MARGIN = 12.0       # seconds of stream around a moment in its short video (live.LiveSession._make_moment)
CHUNK = SR * 60     # samples heard at a time
_EDGES = np.geomspace(4, WIN // 2 + 1, NB + 1).astype(int)
_HANN = np.hanning(WIN).astype(np.float32)


def _noop(*_a, **_k):
    return None


def _cmd(path: str) -> list:
    return [engine.ffmpeg(), "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "1", "-ar", str(SR),
            "-f", "s16le", "-"]


def bands(x: np.ndarray) -> np.ndarray:
    """(steps, NB) log loudness of each band, a step every HOP samples."""
    x = np.asarray(x, dtype=np.float32)
    n = (len(x) - WIN) // HOP + 1
    if n <= 0:
        return np.zeros((0, NB), np.float32)
    out = np.empty((n, NB), np.float32)
    for a in range(0, n, 8192):
        b = min(n, a + 8192)
        idx = np.arange(WIN)[None, :] + HOP * np.arange(a, b)[:, None]
        p = np.abs(np.fft.rfft(x[idx] * _HANN, axis=1)) ** 2
        c = np.concatenate([np.zeros((b - a, 1), p.dtype), np.cumsum(p, axis=1)], axis=1)
        out[a:b] = np.log1p(c[:, _EDGES[1:]] - c[:, _EDGES[:-1]])
    return out


def hear(path: str, check: Callable = _noop) -> np.ndarray:
    """The bands of a whole file, heard a minute at a time (a long stream's sound never sits in memory whole)."""
    p = subprocess.Popen(_cmd(path), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=engine.CREATE_NO_WINDOW)
    import procjob
    procjob.adopt(p)
    parts, tail = [], np.zeros(0, np.float32)
    try:
        while True:
            check()
            raw = p.stdout.read(CHUNK * 2)
            if not raw:
                break
            x = np.concatenate([tail, np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32)])
            n = (len(x) - WIN) // HOP + 1
            if n > 0:
                parts.append(bands(x[:(n - 1) * HOP + WIN]))
                tail = x[n * HOP:]
            else:
                tail = x
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
    return np.concatenate(parts) if parts else np.zeros((0, NB), np.float32)


def locate(stream: np.ndarray, moment: np.ndarray) -> Optional[tuple]:
    """Where moment's bands line up with stream's: (seconds, match 0..1), or None when it's longer than the stream
    or silent."""
    m, L = len(moment), len(stream) - len(moment) + 1
    if m < 8 or L <= 0:
        return None
    nfft = 1 << int(np.ceil(np.log2(len(stream) + m)))
    total, used = np.zeros(L), 0
    for k in range(NB):
        q = moment[:, k].astype(np.float64)
        q = q - q.mean()
        qn = float(np.sqrt((q * q).sum()))
        if qn < 1e-6:
            continue                          # a band with nothing in it says nothing
        h = stream[:, k].astype(np.float64)
        num = np.fft.irfft(np.fft.rfft(h, nfft) * np.conj(np.fft.rfft(q, nfft)), nfft)[:L]
        c1 = np.concatenate([[0.0], np.cumsum(h)])
        c2 = np.concatenate([[0.0], np.cumsum(h * h)])
        s1, s2 = c1[m:] - c1[:-m], c2[m:] - c2[:-m]
        total += num / (np.sqrt(np.maximum(s2 - s1 * s1 / m, 1e-9)) * qn)
        used += 1
    if not used:
        return None
    total /= used
    i = int(np.argmax(total))
    return round(i * HOP / SR, 2), float(total[i])


def moment_files(live_dir: str) -> list:
    """[(number, path)] of the session's moment videos, in order."""
    try:
        names = os.listdir(os.path.join(live_dir, "moments"))
    except OSError:
        return []
    out = []
    for f in names:
        m = re.fullmatch(r"moment_(\d+)\.mp4", f)
        if m:
            out.append((int(m.group(1)), os.path.join(live_dir, "moments", f)))
    return sorted(out)


def recover(live_dir: str, video: str, score=None, known: Optional[dict] = None, check: Callable = _noop,
            log: Callable = _noop) -> list:
    """The moments of a session that kept no times, as livemoments.load gives them: each moment video found in
    the saved stream by its sound. Where the moment was in its video isn't known, so it's the video less the room
    left around it (MARGIN), peaking where the stream scores highest (score, a value a second); a moment you
    rendered (known: its queue item, by video path) keeps its cut, title and post text."""
    files = moment_files(live_dir)
    if not files:
        return []
    log(f"Finding the {len(files)} live moment{'s' if len(files) != 1 else ''} in the recording by their sound")
    stream = hear(video, check)
    known = {os.path.normcase(os.path.abspath(k)): v for k, v in (known or {}).items()}
    out = []
    for n, path in files:
        check()
        try:
            mb = hear(path, check)
        except OSError:
            continue
        hit = locate(stream, mb)
        if not hit or hit[1] < MATCH:
            continue
        at, _ = hit
        dur = ((len(mb) - 1) * HOP + WIN) / SR
        it = known.get(os.path.normcase(os.path.abspath(path))) or {}
        if isinstance(it.get("start"), (int, float)) and isinstance(it.get("end"), (int, float)) and it["end"] > it["start"]:
            start, end = float(it["start"]), float(it["end"])
        elif dur > 2 * MARGIN + 5:
            start, end = MARGIN, dur - MARGIN
        else:
            start, end = 0.0, dur
        peak = (start + end) / 2
        if score is not None and len(score):
            a, b = int(at + start), int(np.ceil(at + end))
            seg = np.asarray(score[max(0, a):max(0, min(b, len(score)))], dtype=np.float32)
            if len(seg):
                peak = float(max(0, a) + int(np.argmax(seg))) - at
        d = {"moment": n, "start": round(start, 2), "end": round(end, 2), "peak": round(peak, 2),
             "orig": [round(start, 2), round(end, 2)], "abs_start": round(at + start, 2), "found_by": "sound"}
        for k in ("title", "post", "postText", "userTitle", "userPost", "hashtags", "description"):
            if it.get(k):
                d[k] = it[k]
        if it:
            d["state"] = "kept"
        out.append(d)
    log(f"Found {len(out)} of the {len(files)} live moments in the recording.")
    return out
