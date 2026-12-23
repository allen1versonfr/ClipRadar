"""
Sound effects on clips (6.28.0, Moments › Sounds).

  SOUNDS                         the ones Clip Radar has, made here from noise and tones (nothing to license)
  plan(an, start, end, words)    where a clip could use one, and which: [{"t": seconds of the video, "s": name}]
  track(cues, length, out)       all of a clip's sounds as one WAV as long as the clip, mixed in by the render

Your own sounds (MP3, WAV, OGG, M4A...) go in the Sound effects folder and are used by hand; Clip Radar doesn't know
what's in them, so it never picks one itself.
"""

from __future__ import annotations

import io
import math
import os
import re
import subprocess
import threading
import wave
from functools import lru_cache
from typing import Optional

import numpy as np

import paths

RATE = 48000
SOUNDS = {"boom": "Boom", "scratch": "Record scratch", "rimshot": "Ba dum tss", "womp": "Womp womp", "ding": "Ding",
          "airhorn": "Air horn", "whoosh": "Whoosh", "riser": "Riser", "buzzer": "Wrong buzzer", "pop": "Pop"}
MODES = ("off", "auto", "manual")
AMOUNTS = {"few": (1, 14.0), "normal": (3, 7.0), "lots": (6, 3.5)}      # at most, and seconds between two
MAX_CUES = 40
MY_MAX = 20.0                    # seconds of one of your own sounds used at most
MY_TYPES = (".wav", ".mp3", ".ogg", ".m4a", ".aac", ".flac", ".opus")
PEAK = 0.6                       # a sound's loudest sample at 100%: heard over a voice at -14 LUFS, not over everything
LOUD = 0.24                      # and its loudest tenth of a second (RMS)


# ---------------------------------------------------------------- the sounds

def _t(dur: float) -> np.ndarray:
    return np.arange(int(RATE * dur)) / RATE


def _sweep(t: np.ndarray, f0: float, f1: float, rate: float) -> np.ndarray:
    """The phase of a tone falling (or rising) from f0 to f1, most of the way in 1/rate seconds."""
    return 2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-rate * t)) / RATE


def _noise(n: int, lo: float, hi: float, seed: int) -> np.ndarray:
    """Noise between two frequencies."""
    f = np.fft.rfft(np.random.default_rng(seed).standard_normal(n))
    hz = np.fft.rfftfreq(n, 1 / RATE)
    f *= 1 / (1 + (lo / np.maximum(hz, 1)) ** 4) / (1 + (hz / hi) ** 4)
    x = np.fft.irfft(f, n)
    return x / max(1e-9, float(np.abs(x).max()))


def _put(length: float, *parts) -> np.ndarray:
    out = np.zeros(int(RATE * length))
    for at, x in parts:
        i = int(RATE * at)
        n = min(x.size, out.size - i)
        out[i:i + n] += x[:n]
    return out


def _room(x: np.ndarray, secs: float, wet: float, seed: int) -> np.ndarray:
    """A little echo, so a sound sits in a space rather than stopping dead."""
    n = int(RATE * secs)
    tail = _noise(n, 150, 5000, seed) * np.exp(-5 * np.arange(n) / n)
    size = x.size + n
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(tail, size), size)
    y = np.concatenate([x, np.zeros(n)]) + wet * y / max(1e-9, float(np.abs(y).max()))
    return y


def _horn(t: np.ndarray, freq, seed: int) -> np.ndarray:
    """A brassy note: a buzz with its overtones."""
    ph = 2 * np.pi * np.cumsum(np.broadcast_to(freq, t.shape)) / RATE
    return np.tanh(1.6 * sum(np.sin(k * ph + 0.3 * k * seed) / k ** 1.1 for k in range(1, 12)))


def _make(name: str) -> np.ndarray:
    if name == "boom":
        t = _t(1.6)
        x = np.sin(_sweep(t, 150, 42, 14)) * np.exp(-2.6 * t) + 0.5 * np.sin(_sweep(t, 300, 84, 18)) * np.exp(-6 * t)
        x = np.tanh(2.2 * x) + 0.35 * _noise(t.size, 60, 1400, 1) * np.exp(-26 * t)
        return _room(x, 0.9, 0.22, 2)
    if name == "scratch":
        # a record dragged back, then forward: noise whose pitch follows the hand
        t = _t(0.62)
        hand = np.abs(np.interp(t, [0, .07, .16, .24, .34, .46, .62], [0, 1, .15, .95, .1, 1.25, 0]))
        src = _noise(RATE, 300, 5200, 3) + 0.7 * np.sign(np.sin(2 * np.pi * 190 * _t(1.0)))
        pos = np.cumsum(hand) * 1.5 % (src.size - 1)
        return np.interp(pos, np.arange(src.size), src) * np.minimum(1, hand * 2.2) ** 1.3
    if name == "rimshot":
        def drum(f, dur, seed):
            t = _t(dur)
            return np.sin(_sweep(t, f * 1.6, f, 40)) * np.exp(-16 * t) + 0.5 * _noise(t.size, 250, 6500, seed) * np.exp(-24 * t)
        t = _t(1.2)
        crash = _noise(t.size, 4200, 15000, 6) * np.exp(-4.2 * t) + 0.4 * _noise(t.size, 1500, 7000, 7) * np.exp(-11 * t)
        return _room(_put(1.75, (0, drum(200, .3, 4)), (.2, .95 * drum(150, .35, 5)), (.52, .8 * drum(95, .3, 8)), (.52, .85 * crash)), .3, .1, 9)
    if name == "womp":
        out = []
        for i, (f, dur) in enumerate(((311, .30), (294, .30), (277, .30), (262, 1.05))):
            t = _t(dur)
            f = f * (1 + (0.012 * np.sin(2 * np.pi * 5.6 * t) * np.minimum(1, t * 3) - 0.05 * np.maximum(0, t - .5) if i == 3 else 0 * t))
            wah = 0.55 + 0.45 * np.sin(np.pi * np.minimum(1, t / min(dur, .45)))
            out.append(_horn(t, f / 2, 1) * wah * np.minimum(1, t / .02) * np.minimum(1, (dur - t) / .06))
        return _room(np.concatenate(out), .35, .12, 10)
    if name == "ding":
        t = _t(1.5)
        return sum(a * np.sin(2 * np.pi * f * t) * np.exp(-d * t) for f, a, d in ((1568, 1, 3.6), (3136, .35, 6), (4704, .18, 9), (6590, .1, 14)))
    if name == "airhorn":
        def blast(dur):
            t = _t(dur)
            f = 466 * (1 - 0.06 * np.exp(-30 * t))
            return (_horn(t, f, 1) + _horn(t, f * 1.189, 2) + .8 * _horn(t, f * 1.498, 3)) * np.minimum(1, t / .012) * np.minimum(1, (dur - t) / .04)
        return _room(_put(1.35, (0, blast(.13)), (.17, blast(.13)), (.34, blast(.95))), .3, .12, 11)
    if name == "whoosh":
        t = _t(.7)
        lo = _noise(t.size, 250, 1100, 12) * np.exp(-((t - .28) / .14) ** 2)
        return lo + .7 * _noise(t.size, 1400, 6500, 13) * np.exp(-((t - .38) / .11) ** 2)
    if name == "riser":
        t = _t(1.8)
        up = (t / t[-1]) ** 2
        tone = np.sin(2 * np.pi * np.cumsum(180 * 2 ** (2.4 * t / t[-1])) / RATE)
        return (tone * .5 + _noise(t.size, 700, 9000, 14) * .6) * up * np.minimum(1, (t[-1] - t) / .02)
    if name == "buzzer":
        t = _t(.75)
        return (np.sign(np.sin(2 * np.pi * 116 * t)) + np.sign(np.sin(2 * np.pi * 155 * t))) * np.minimum(1, t / .005) * np.minimum(1, (t[-1] - t) / .05)
    if name == "pop":
        t = _t(.14)
        return np.sin(2 * np.pi * np.cumsum(420 + 900 * (1 - np.exp(-45 * t))) / RATE) * np.exp(-34 * t) * np.minimum(1, t / .002)
    raise ValueError(f"no sound called {name!r}")


@lru_cache(maxsize=32)
def samples(name: str) -> np.ndarray:
    """One of Clip Radar's sounds at full volume, with no click at either end."""
    x = np.asarray(_make(name), dtype=np.float32)
    n = int(RATE * .004)
    x[:n] *= np.linspace(0, 1, n)
    x[-4 * n:] *= np.linspace(1, 0, 4 * n)
    return _even(x)


def _even(x: np.ndarray) -> np.ndarray:
    """At 100% volume: no peak over PEAK, and no tenth of a second louder than LOUD, so a buzzer isn't far louder
    than a pop."""
    n = RATE // 10
    y = np.pad(x, (0, -x.size % n)).reshape(-1, n)
    top = float(np.sqrt((y ** 2).mean(axis=1)).max())
    return x * min(PEAK / max(1e-9, float(np.abs(x).max())), LOUD / max(1e-9, top))


def folder() -> str:
    d = os.path.join(str(paths.DATA_DIR), "sound effects")
    os.makedirs(d, exist_ok=True)
    return d


def readme() -> str:
    """The note in that folder, for the folder to be opened on (studio.reveal shows a file inside its folder)."""
    p = os.path.join(folder(), "Put your sounds here.txt")
    if not os.path.isfile(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write("Put MP3 or WAV files in this folder. They show up in Clip Radar under Moments, Sounds.\n"
                    "Up to 20 seconds of each is used. Only use sounds you're allowed to post.\n")
    return p


def mine() -> list:
    """Your own sounds: the files in the Sound effects folder, as "my:<file name>"."""
    try:
        names = sorted((f for f in os.listdir(folder()) if f.lower().endswith(MY_TYPES)), key=str.lower)
    except OSError:
        return []
    return [f"my:{f}" for f in names[:200] if len(f) <= 120]


def _my_path(key: str) -> str:
    """A sound of yours as a file, only ever one inside the folder."""
    name = key[3:]
    p = os.path.join(folder(), name)
    return p if name and os.path.basename(name) == name and name.lower().endswith(MY_TYPES) and os.path.isfile(p) else ""


_mine: dict = {}
_mine_lock = threading.Lock()


def load(key: str) -> Optional[np.ndarray]:
    """Any sound as samples; None when it's gone or can't be read."""
    if key in SOUNDS:
        return samples(key)
    p = _my_path(key) if key.startswith("my:") else ""
    if not p:
        return None
    st = os.stat(p)
    sig = (p, st.st_size, st.st_mtime)
    with _mine_lock:
        if sig in _mine:
            return _mine[sig]
    import engine
    r = subprocess.run([engine.ffmpeg(), "-v", "error", "-nostdin", "-i", p, "-t", str(MY_MAX), "-map", "0:a:0", "-ac", "1", "-ar", str(RATE),
                        "-f", "f32le", "-"], capture_output=True, timeout=60, stdin=subprocess.DEVNULL, creationflags=engine.CREATE_NO_WINDOW)
    x = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], dtype=np.float32)
    peak = float(np.abs(x).max()) if x.size else 0.0
    if peak < 1e-4 or not math.isfinite(peak):
        return None
    x = _even(x)
    with _mine_lock:
        if len(_mine) > 30:
            _mine.clear()
        _mine[sig] = x
    return x


def _wav(x: np.ndarray) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()


def wav(key: str) -> Optional[bytes]:
    """A sound for the preview to play."""
    x = load(key)
    return None if x is None else _wav(x)


# ---------------------------------------------------------------- a clip's sounds

def clean(cues) -> Optional[list]:
    """Sounds placed on a clip, checked: [{"t", "s"}] in order. None when it isn't a list (never placed by hand)."""
    if not isinstance(cues, list):
        return None
    out = []
    for c in cues[:MAX_CUES]:
        try:
            t, s = float(c["t"]), str(c["s"])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(t) and t >= 0 and (s in SOUNDS or (s.startswith("my:") and 3 < len(s) <= 123)):
            out.append({"t": round(t, 2), "s": s})
    return sorted(out, key=lambda c: c["t"])


def track(cues: list, length: float, out: str) -> int:
    """Write the clip's sounds (t: seconds into the clip) as one WAV as long as it. How many are in it."""
    mix = np.zeros(int(RATE * length) + 1, dtype=np.float32)
    n = 0
    for c in cues:
        i = int(RATE * float(c["t"]))
        x = load(c["s"]) if 0 <= i < mix.size else None
        if x is None:
            continue
        k = min(x.size, mix.size - i)
        mix[i:i + k] += x[:k]
        n += 1
    if n:
        with open(out, "wb") as f:
            f.write(_wav(np.tanh(mix) if float(np.abs(mix).max()) > 1 else mix))
    return n


# ---------------------------------------------------------------- where one fits

# what's said, and the sound that goes with it; the sound lands as the phrase ends
SAID = (
    ("womp", 1.0, r"i (just )?(died|lost|choked|failed|threw)|we (just )?(lost|threw)|oh no+|(that|this) (is|was) (so )?(bad|embarrassing|tragic)|my bad|i'?m (so )?(trash|bad|washed|cooked)|are you kidding( me)?"),
    ("buzzer", .9, r"(that'?s|that is|you'?re|you are|so|dead) wrong|wrong answer|incorrect|nope|absolutely not"),
    ("scratch", 1.0, r"wait,? (what|a minute|a second|hold on)|hold on|hold up|excuse me|what did (you|he|she|they) (just )?say|say that again|pause|what the (hell|heck|fuck)|huh"),
    ("airhorn", .9, r"let'?s (fucking |freaking )?go+|we (just )?(won|did it)|i (just )?(won|did it)|clutch|easy (win|dub)|w chat|champion"),
    ("ding", .7, r"(that'?s|you'?re|you are|exactly|so) (right|correct)|good (idea|point)|i got it|i know"),
    ("boom", 1.0, r"no (fucking |freaking )?way|oh my (god|gosh|days)|holy (shit|cow|moly)|bro what|insane|what just happened"),
)
_SAID = [(s, w, re.compile(rf"(?:^| )(?:{rx})$")) for s, w, rx in SAID]
EDGE = 0.4                      # seconds: not right at a clip's start, or so late that it's cut off
LAND = 0.06                     # how long after the word a sound comes


def _phrases(words: list) -> list:
    """[(end time, sound, how sure)] for the phrases that ask for a sound. The longest match ending at each word."""
    out = []
    plain = [re.sub(r"[^\w' ]", "", str(w["word"]).lower().replace("’", "'")).strip() for w in words]
    for i, w in enumerate(words):
        said = plain[i]
        for back in range(1, 5):
            if i - back < 0 or words[i - back + 1]["start"] - words[i - back]["end"] > 0.6:
                break
            said = plain[i - back] + " " + said
        # the phrase has to end there: followed by a pause, or the end of a sentence
        nxt = words[i + 1]["start"] - w["end"] if i + 1 < len(words) else 9.0
        stop = str(w["word"]).strip()[-1:] in ".?!,"
        if nxt < 0.12 and not stop:
            continue
        for s, sure, rx in _SAID:
            if rx.search(said):
                out.append((float(w["end"]) + LAND, s, sure + min(0.4, max(0.0, nxt) * 0.5) + (0.15 if str(w["word"]).strip()[-1:] in "?!" else 0)))
                break
    return out


def _at(x, i: int) -> float:
    return float(x[i]) if x is not None and 0 <= i < len(x) else 0.0


def _gap(words: list, t: float) -> float:
    """t moved to the end of the word being said there, so a sound doesn't land on top of it."""
    for w in words:
        if w["start"] - 0.02 <= t < w["end"]:
            return float(w["end"]) + LAND
    return t


def plan(an, start: float, end: float, words: Optional[list], amount: str = "normal") -> list:
    """The moments of a clip that could use a sound, and which: what's said decides first ("wait, what?", "let's go"),
    then what happens (a scream, a bang, everyone laughing at a line). Few on purpose: a clip where nothing stands out
    gets none. words: absolute times. The times are seconds of the video, so trimming the clip moves nothing."""
    most, apart = AMOUNTS.get(amount, AMOUNTS["normal"])
    most = min(most, max(1, int((end - start) / 6)))
    if end - start < 3:
        return []
    ws = sorted((w for w in words or [] if w["end"] > start and w["start"] < end), key=lambda w: w["start"])
    score = getattr(an, "score", None) if an is not None else None
    a, b = max(0, int(start)), int(math.ceil(end))
    seg = np.asarray(score[a:b], dtype=np.float32) if score is not None else np.zeros(0)
    mid, spread = (float(np.median(seg)), max(0.6, float(np.std(seg)))) if seg.size else (0.0, 1.0)

    def lift(t: float) -> float:
        """How much more is going on around t than in the rest of the clip, -0.5 to 1."""
        if not seg.size:
            return 0.0
        i = int(t) - a
        near = seg[max(0, i - 1):i + 4]
        return max(-0.5, min(1.0, (float(near.max()) - mid) / spread / 2)) if near.size else 0.0

    cand = [(t, s, sure + 0.8 * lift(t)) for t, s, sure in _phrases(ws)]
    ev = (getattr(an, "events", None) or {}) if an is not None else {}
    laugh, scream, cheer = ev.get("laugh"), ev.get("scream"), ev.get("cheer")
    for i in range(a, b):
        if _at(laugh, i) >= 0.55 and _at(laugh, i - 1) < 0.35 and _at(laugh, i - 2) < 0.35:
            # laughter starting right after a line: the line was the joke
            line = [w for w in ws if i - 2.0 <= w["end"] <= i + 0.9]
            if line:
                cand.append((float(line[-1]["end"]) + LAND, "rimshot", 0.75 + 0.5 * _at(laugh, i) + 0.4 * lift(i)))
        if _at(scream, i) >= 0.55 and _at(scream, i - 1) < 0.35:
            cand.append((_gap(ws, _onset(an, i)), "boom", 0.7 + 0.4 * _at(scream, i) + 0.6 * lift(i)))
        if _at(cheer, i) >= 0.6 and _at(cheer, i - 1) < 0.35:
            cand.append((_gap(ws, float(i)), "airhorn", 0.5 + 0.4 * _at(cheer, i) + 0.6 * lift(i)))
    for t, up in _bangs(an, start, end):
        cand.append((_gap(ws, t), "boom", 0.35 + min(0.5, up / 40) + 0.7 * lift(t)))
    out: list = []
    need = {"few": 1.15, "normal": 0.95, "lots": 0.75}.get(amount, 0.95)
    used: dict = {}
    for t, s, sure in sorted(cand, key=lambda c: (-c[2], c[0])):
        if sure < need + 0.25 * used.get(s, 0) or not start + EDGE <= t <= end - EDGE:
            continue                    # (the same sound again has to earn it)
        if all(abs(t - o["t"]) >= apart for o in out):
            out.append({"t": round(t, 2), "s": s})
            used[s] = used.get(s, 0) + 1
        if len(out) >= most:
            break
    return sorted(out, key=lambda c: c["t"])


def _onset(an, i: int) -> float:
    """Where in second i (or just before it) the sound jumps the most, to a tenth of a second."""
    fine = getattr(an, "fine", None)
    if fine is None:
        return float(i)
    lo = max(1, i * 10 - 5)
    x = np.asarray(fine[lo - 1:i * 10 + 11], dtype=np.float32)
    return (lo + int(np.argmax(np.diff(x)))) / 10 if x.size > 2 else float(i)


def _bangs(an, start: float, end: float) -> list:
    """[(time, how many dB)] where the stream suddenly gets much louder than the second and a half before."""
    fine = getattr(an, "fine", None) if an is not None else None
    if fine is None:
        return []
    i0, i1 = max(0, int(start * 10)), min(len(fine), int(end * 10))
    x = np.maximum(np.asarray(fine[i0:i1], dtype=np.float32), -60)
    if x.size < 30:
        return []
    top = float(np.percentile(x, 97))
    out: list = []
    for i in range(15, x.size - 2):
        up = float(x[i:i + 3].mean() - np.median(x[i - 15:i]))
        if up >= 14 and x[i:i + 3].max() >= top - 1:
            if out and (i0 + i) / 10 - out[-1][0] < 1.5:
                continue
            out.append(((i0 + i) / 10, up))
    return out
