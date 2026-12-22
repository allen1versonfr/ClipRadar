"""
The chat in the picture (6.16.0): a VOD reposted to YouTube, or a recording, has no chat replay, but the streamer's chat
box is often still in the video. This finds that box, follows it when it's moved or resized, and measures how fast it
scrolls. Chat speeding up is what chat reacting looks like, so those moments rank higher.

It reads speed, not words: messages scroll the box up, and how many rows they moved it between two pictures says how many
arrived. Nothing is recognised, sent anywhere or shown.

  scan(video, duration) -> dict        rows scrolled, when; {"found": False} without a chat box
  apply(an, d)                         an.screen_chat, 0..1 per second (analysis.Analysis.combine mixes it in)
  ensure(workdir, video, ...)          scan, kept in screenchat.json next to the video

What it costs: only a video's keyframes are read (keyframes.py), the box is looked for in a few short stretches first,
and a video without one stops there.

How the box is told from the rest: between two pictures a few seconds apart, chat's lines are the same lines higher up.
A stretch of the picture that keeps doing that, by the same amount across its width, in the same place, is a chat box.
Gameplay, a camera or a menu doesn't. When every line is new (chat faster than the box is tall) the speed can't be read:
it counts as the fastest that can, and when that's most of the time the video is left as it was, ranked by its sound.
"""

from __future__ import annotations

import os
from typing import Optional

import numpy as np

import keyframes
import persist

VERSION = 1
W, H = 480, 270                # the size keyframes are looked at: a line of chat is 5 to 9 rows
BLOCK = 10                     # columns of the picture taken together
ROW, WIN = 6, 5                # a tile is WIN x ROW rows tall ...
COLS, WCOLS = 2, 3             # ... and COLS x WCOLS blocks wide
MAX_UP = 150                   # rows a box can scroll between two pictures and still be followed
MIN_UP = 3
SAME = 0.34                    # how different a tile may be from where its lines were (0 the same, about 0.8 unrelated)
STILL = 0.22
TEXTURE = 3.0                  # a tile flatter than this has no lines in it
MIN_LENGTH = 300.0             # a shorter video isn't looked at
PROBES, PROBE_S = 8, 60.0      # where the box is looked for first
WINDOW, HOP = 300.0, 60.0      # seconds the box is found over, and how often it's found again (it moves, it's resized)
MAX_GAP = 12.0                 # pictures further apart than this say nothing about speed
TOO_FAST = 0.5                 # over this share of the time unreadable: chat is too fast to measure
GAIN = 2.0                     # how much it can add to a second's score, like ytextra.CAPTION_GAIN
THREADS = max(1, min(4, (os.cpu_count() or 2) // 2))       # half the PC at most: renders may be going
DELAY = 6.0                    # seconds chat reacts after the stream, when it can't be worked out


def features(frames: np.ndarray) -> np.ndarray:
    """What's compared of each picture: how much is drawn in each BLOCK of each row (letters are all edges)."""
    f = frames.astype(np.int16)
    g = np.abs(np.diff(f, axis=2, append=f[:, :, -1:])).clip(0, 60).astype(np.float32)
    g = g.reshape(len(f), H, W // BLOCK, BLOCK).mean(axis=3)
    pad = np.pad(g, ((0, 0), (1, 1), (0, 0)), mode="edge")
    return (pad[:, :-2] + 2 * pad[:, 1:-1] + pad[:, 2:]) / 4


_WIDE = np.zeros((W // BLOCK, W // BLOCK // COLS - WCOLS + 1), np.float32)      # blocks -> columns of tiles
for _c in range(_WIDE.shape[1]):
    _WIDE[_c * COLS:(_c + WCOLS) * COLS, _c] = 1.0


def _tiles(x: np.ndarray) -> np.ndarray:
    """Sums over tiles: (..., H, W/BLOCK) -> (..., rows, cols)."""
    c = (x.reshape(-1, W // BLOCK) @ _WIDE).reshape(*x.shape[:-1], _WIDE.shape[1])
    c = np.add.reduceat(c, np.arange(0, H, ROW), axis=-2)
    return sum(c[..., k:c.shape[-2] - WIN + 1 + k, :] for k in range(WIN))


ROWS_N, COLS_N = H // ROW - WIN + 1, W // BLOCK // COLS - WCOLS + 1


def compare(a: np.ndarray, b: np.ndarray) -> tuple:
    """How the lines moved from picture a to b (features), per tile: (rows up, or 0; moved; still). Tiles that moved
    count only when enough of them moved by the same amount."""
    pad = np.concatenate([a, np.zeros((MAX_UP, a.shape[1]), np.float32)])
    up = np.lib.stride_tricks.sliding_window_view(pad, H, axis=0)[:MAX_UP + 1].transpose(0, 2, 1)     # [d] = a, d rows up
    here = _tiles(b)
    diff = _tiles(np.abs(up - b))
    # what's drawn in a where each tile's lines would have come from
    y = np.arange(ROWS_N) * ROW + WIN * ROW
    c = np.cumsum(np.pad(pad @ _WIDE, ((1, 0), (0, 0))), axis=0)
    ys = np.arange(MAX_UP + 1)[:, None] + y[None]
    s = diff / (c[ys] - c[ys - WIN * ROW] + here + 1e-3)
    # a tile whose lines came from below the picture's edge
    s[np.arange(MAX_UP + 1)[:, None] + y[None] > H] = 1.0
    tex = here / (WIN * ROW * WCOLS * COLS) >= TEXTURE
    s0 = s[0]
    k = np.argmin(s[MIN_UP:], axis=0) + MIN_UP
    s1 = np.take_along_axis(s, k[None], axis=0)[0]
    moved = tex & (s1 < SAME) & (s0 > s1 + 0.12)
    still = tex & (s0 < STILL)
    if moved.any():
        votes = np.bincount(k[moved], minlength=MAX_UP + 3).astype(np.float32)
        near = votes[:-2] + votes[1:-1] + votes[2:]
        d = int(np.argmax(near)) + 1
        moved &= (np.abs(k - d) <= 1) & (near[d - 1] >= 4)
    return np.where(moved, k, 0).astype(np.uint8), moved, still


def boxes(up: np.ndarray) -> list:
    """Chat boxes over a run of comparisons: up[pairs, rows, cols] is where lines moved up. [(y1, y2, x1, x2)] in
    tiles, the surest first."""
    any_ = up.any(axis=(1, 2))
    if len(up) < 5 or any_.sum() < max(4, 0.25 * len(up)):
        return []
    heat = up[any_].mean(axis=0)
    on = heat >= max(0.15, 0.35 * float(heat.max()))
    seen = np.zeros_like(on)
    out = []
    for r, c in zip(*np.nonzero(on)):
        if seen[r, c]:
            continue
        todo, cells = [(r, c)], []
        seen[r, c] = True
        while todo:
            y, x = todo.pop()
            cells.append((y, x))
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < on.shape[0] and 0 <= nx < on.shape[1] and on[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    todo.append((ny, nx))
        ys, xs = [p[0] for p in cells], [p[1] for p in cells]
        y1, y2, x1, x2 = min(ys), max(ys) + 1, min(xs), max(xs) + 1
        wide = ((x2 - x1) + WCOLS - 1) * COLS * BLOCK / W
        # a page being scrolled is wider than a chat box; three tiles are a coincidence
        if len(cells) >= 6 and wide <= 0.5:
            out.append((float(sum(heat[p] for p in cells)), (y1, y2, x1, x2)))
    return [b for _, b in sorted(out, reverse=True)[:2]]


def frac(box: tuple) -> list:
    """A box of tiles as shares of the picture: [x, y, w, h]."""
    y1, y2, x1, x2 = box
    return [round(float(v), 3) for v in (x1 * COLS * BLOCK / W, y1 * ROW / H, (x2 - x1 + WCOLS - 1) * COLS * BLOCK / W,
                                         (y2 - y1 + WIN - 1) * ROW / H)]


class _Looks:
    """Comparisons of one picture with the one before it, as they're read."""

    def __init__(self):
        self.last = None
        self.t0, self.t1, self.d, self.up, self.still, self.tex = [], [], [], [], [], []

    def add(self, ts: list, frames: np.ndarray):
        for t, f in zip(ts, features(frames)):
            if self.last is not None and 0.3 < t - self.last[0] <= MAX_GAP:
                d, up, still = compare(self.last[1], f)
                self.t0.append(self.last[0])
                self.t1.append(t)
                self.d.append(d)
                self.up.append(up)
                self.still.append(still)
                self.tex.append(_tiles(f) >= TEXTURE * WIN * ROW * WCOLS * COLS)
            self.last = (t, f)

    def cut(self):
        self.last = None

    def arrays(self) -> tuple:
        shape = (0, ROWS_N, COLS_N)
        return tuple(np.array(x) if x else np.zeros(shape, bool) for x in (self.d, self.up, self.still, self.tex))


def _present(video: str, duration: float, check) -> bool:
    """A chat box somewhere in a few short stretches of the video?"""
    for k in range(PROBES):
        a = duration * (0.06 + 0.88 * k / (PROBES - 1))
        a = min(a, max(0.0, duration - PROBE_S))
        look = _Looks()
        for ts, frames in keyframes.read(video, W, H, a, a + PROBE_S, check=check):
            look.add(ts, frames)
        if look.up and boxes(np.array(look.up)):
            return True
    return False


def scan(video: str, duration: float, progress=lambda f: None, check=lambda: None) -> dict:
    """The chat box and how fast it scrolls: {"found", "t0", "t1", "rows", "boxes": [[second, x, y, w, h]], "why"}."""
    none = {"v": VERSION, "found": False, "why": "no chat in the picture"}
    if duration < MIN_LENGTH or not _present(video, duration, check):
        return none
    progress(0.1)
    look = _Looks()
    for ts, frames in keyframes.read(video, W, H, check=check, threads=THREADS):
        look.add(ts, frames)
        progress(min(0.98, 0.1 + 0.9 * ts[-1] / duration))
    if len(look.t0) < 20:
        return none
    t0, t1 = np.array(look.t0), np.array(look.t1)
    d, up, still, tex = look.arrays()
    return measure(t0, t1, d, up, still, tex, duration)


def measure(t0, t1, d, up, still, tex, duration: float) -> dict:
    """The box over time, and how far it scrolled between each two pictures."""
    mid = (t0 + t1) / 2
    centres = np.arange(HOP / 2, max(HOP, duration), HOP)
    found = [boxes(up[np.abs(mid - c) <= WINDOW / 2]) for c in centres]
    rows = np.full(len(t0), np.nan, np.float32)
    fast = np.zeros(len(t0), bool)
    at = np.zeros(len(t0), int)                            # which place in `where` the box was in
    spots = []                                             # [(which look, the box)] while it scrolled
    ref = None
    for i in range(len(t0)):
        k = int(np.clip(mid[i] // HOP, 0, len(centres) - 1))
        best = None
        for b in found[k]:
            cut = (slice(b[0], b[1]), slice(b[2], b[3]))
            u = up[i][cut]
            n, size = int(u.sum()), u.size
            if n >= max(3, 0.08 * size):
                got = (2, n, float(np.median(d[i][cut][u])), b)
            elif still[i][cut].sum() >= 0.35 * size:
                got = (1, int(still[i][cut].sum()), 0.0, b)
            elif tex[i][cut].mean() >= 0.5:
                got = (0, 0, float((b[1] - b[0]) * ROW), b)          # every line is new
            else:
                continue
            if best is None or got[:2] > best[:2]:
                best = got
        if best is None:
            continue
        kind, _, r, b = best
        wide = frac(b)[2]
        if ref is None:
            ref = wide
        # a box made bigger has bigger lines: the same messages move it further
        rows[i] = r * min(1.6, max(0.6, ref / wide))
        fast[i] = kind == 0
        if kind == 2:
            spots.append((i, frac(b)))
    where = _places(spots, t0, rows, at)
    have = ~np.isnan(rows)
    seen_moving = int((have & ~fast & (rows > 0)).sum())
    if have.sum() < max(20, 0.15 * len(rows)):
        return {"v": VERSION, "found": False, "why": "no chat in the picture"}
    if fast[have].mean() > TOO_FAST and seen_moving >= 3:
        return {"v": VERSION, "found": False, "boxes": where, "why": "too fast"}
    # "every line is new" is chat racing only next to a stretch where it was seen speeding up; else it's the box being
    # moved, emptied or hidden, and says nothing
    tall = max((b[1] - b[0]) * ROW for bs in found for b in bs)
    going = rows[have & ~fast & (rows > 0)]
    much = min(0.3 * tall, 2.0 * float(np.median(going))) if len(going) else 0.3 * tall
    was = rows.copy()
    for i in np.flatnonzero(fast):
        a, z = i, i
        while a > 0 and fast[a - 1]:
            a -= 1
        while z < len(fast) - 1 and fast[z + 1]:
            z += 1
        sides = [j for j in (a - 1, z + 1) if 0 <= j < len(rows) and not np.isnan(was[j])]
        near = max((float(was[j]) for j in sides), default=0.0)
        moved = len({at[j] for j in sides}) > 1
        rows[i] = np.nan if near < much or moved else min(float(was[i]), 3 * near)
    return {"v": VERSION, "found": True, "t0": [round(float(x), 2) for x in t0], "t1": [round(float(x), 2) for x in t1],
            "rows": [None if np.isnan(x) else round(float(x), 1) for x in rows], "boxes": where,
            "seen": round(float(have.mean()), 2), "why": ""}


def _same_spot(a: list, b: list) -> bool:
    """The same box, or a part of it: a chat box fills up, and a quiet stretch shows only some of it."""
    over = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return over >= 0.75 * min(a[2] * a[3], b[2] * b[3]) and abs(a[2] - b[2]) <= 0.08


def _places(spots: list, t0, rows, at) -> list:
    """Where the box was, from when. It has to stay to count: around a move, a look now and then finds it where it no
    longer is (or isn't yet), and says nothing about the speed. Fills in `at`; clears those looks' rows."""
    runs: list = []
    for i, spot in spots:
        if runs and _same_spot(spot, runs[-1][0]):
            runs[-1][1].append(i)
        else:
            runs.append((spot, [i]))
    where: list = []
    for spot, looks in runs:
        same = bool(where) and _same_spot(spot, where[-1][1:])
        if len(looks) < 3 and not same and len(runs) > 1:
            rows[looks] = np.nan
            continue
        if not same:
            where.append([round(float(t0[looks[0]]), 1), *spot])
            at[looks[0]:] = len(where)
    return where


def rate(d: dict, n: int) -> tuple:
    """(rows scrolled per second, for each second of the video; which seconds were seen)."""
    out, seen = np.zeros(n, np.float32), np.zeros(n, bool)
    for a, b, r in zip(d["t0"], d["t1"], d["rows"]):
        if r is None:
            continue
        i, j = int(max(0, round(a))), int(min(n, max(round(a) + 1, round(b))))
        out[i:j] = r / max(0.3, b - a)
        seen[i:j] = True
    return out, seen


def signal(d: Optional[dict], n: int, audio=None, events: Optional[dict] = None) -> Optional[np.ndarray]:
    """0..1 per second: how much faster than usual chat was going, moved back by how late chat reacts."""
    if not d or not d.get("found") or n < 60:
        return None
    import analysis
    import detect
    r, seen = rate(d, n)
    usual = float(np.median(r[seen])) if seen.any() else 0.0
    r = np.where(seen, r, usual)                           # nothing known: as usual, neither fast nor quiet
    lag, sure = detect.estimate_delay(r, audio, events, DELAY) if audio is not None else (DELAY, False)
    r = detect.shift(r, lag if sure else DELAY)
    short, base = analysis._rolling(r, 10, "mean"), analysis._rolling(r, 300, "median")
    z = analysis._robust_z((short - base) / (np.sqrt(np.maximum(base, 0)) + 1.0))
    return np.clip((z - 1.5) / 4.0, 0, 1).astype(np.float32)


def apply(an, d: Optional[dict]):
    """Attach it to an Analysis without a chat of its own."""
    an.screen_chat = None if an.has_chat else signal(d, len(an.audio_z), an.audio_z if an.has_audio else None, an.events)
    return an


def _file(workdir: str) -> str:
    return os.path.join(workdir, "screenchat.json")


def load(workdir: str, video: str = "") -> Optional[dict]:
    """What a scan of this video found, None when it hasn't been scanned (or the file changed since)."""
    d = persist.read_json(_file(workdir))
    if not isinstance(d, dict) or d.get("v") != VERSION:
        return None
    try:
        return d if not video or d.get("size") == os.path.getsize(video) else None
    except OSError:
        return None


def ensure(workdir: str, video: str, duration: float, log=lambda m: None, progress=lambda f: None, check=lambda: None) -> Optional[dict]:
    """scan(), once per video. Never stops the video from opening: a failure is a line in the log (Cancel still cancels)."""
    d = load(workdir, video)
    if d is not None:
        return d
    try:
        d = dict(scan(video, duration, progress, check), size=os.path.getsize(video))
    except engine_cancelled():
        raise
    except Exception as e:
        log(f"Couldn't look for a chat in the picture ({str(e)[:80]}).")
        return None
    try:
        persist.write_json(_file(workdir), d)
    except OSError:
        pass
    if d["found"]:
        moved = len(d["boxes"]) - 1
        log("Found the stream's chat in the picture" + (f" (it moved {moved} time{'s' if moved > 1 else ''})" if moved > 0 else "")
            + ": moments where it speeds up rank higher.")
    elif d["why"] == "too fast":
        log("The chat in the picture goes by too fast to measure; ranking by audio.")
    return d


def engine_cancelled():
    import engine
    return engine.Cancelled
