"""
What's on screen, for Suggest segments (5.22.0): where a stream changes from one activity to the next.

A stream is a run of activities: chatting with the camera, reacting to a video, scrolling TikTok, a game. Each one looks
its own way all the way through (a game fills the screen with its HUD, TikTok is a tall video between black bars, a
react is a browser with a video in it), however long it goes on, so that's what splits it here, with no length limits:
a part is as long as the activity is.

  - The picture is read 1 frame every STEP seconds, decoding keyframes only (a 6-hour VOD in a minute or two), each
    shrunk to 32 x 18. Kept in the video's folder (segscan.npz), so it's read once.
  - Each frame becomes a short description: its layout in grey, its colours, and where on it things move.
  - novelty(): how new the screen after a point is, against the screen before it. Every frame after the point is matched
    with the nearest-looking frame before it, and the other way round; that is compared with how far each side's frames
    are from their own side's (a busy game is far from itself, a still chat close). Over 6 minutes each side, so a game's
    lobby between two matches, a TikTok swiped, or a cut inside a video never counts: what comes after it was there
    before too. Over 30 s each side it catches a short change: the browser's home page between two videos.
  - stretches() (6.33.0): the whole stream cut where the look of it changes and stays changed, all the cuts chosen
    together. This is what finds a camera carried from room to room, or a car, a shop and a kitchen.
  - signature() / likeness(): how alike two stretches look, for the names learned from your segments (seglearn.py).
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from typing import Callable, Optional

import numpy as np

import engine

STEP = 2.0                 # seconds between the frames looked at (Twitch VODs have a keyframe every 2 s)
W, H = 32, 18              # each frame shrunk to this
LONG = 180                 # frames each side (6 minutes): is this another activity? (a lobby, a BRB screen, an
                           # alt-tab shorter than half of it that goes back to the same thing never is)
SHORT = 15                 # frames each side (30 s): did the screen just change?
DIMS = 24                  # what novelty() compares: the main ways the frames of this video differ
_VERSION = 1


# ---------------------------------------------------------------- reading the picture

READ_STALL = 120.0         # 5.32.0: seconds with no new frame from FFmpeg: the read is stuck (a damaged file, a network
                           # drive gone) and ends. A keyframe a frame (2 s of video) never takes this long when it works.
COMPLETE = 0.95            # a read with this share of the frames wanted is the whole video; a shorter one isn't kept


def read(video: str, duration: float, progress: Optional[Callable] = None, check: Optional[Callable] = None,
         step: float = STEP, keyframes: bool = True, info: Optional[dict] = None) -> np.ndarray:
    """The video's frames, one every `step` seconds, as (n, H, W, 3) uint8. Keyframes only (fast): a frame between
    keyframes repeats the last one, which is close enough for telling a game from a browser.
    info: filled with {"stalled": the read stopped because FFmpeg stopped giving frames, "want": frames wanted}."""
    info = info if info is not None else {}
    n_want = max(1, int(duration / step) + 1)
    info["want"] = n_want
    seek = ["-skip_frame", "nokey"] if keyframes else []
    cmd = [engine.ffmpeg(), "-v", "error", "-nostdin", *seek, "-i", video, "-an", "-sn", "-dn",
           "-vf", f"fps=1/{step:g},scale={W}:{H}:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             creationflags=engine.CREATE_NO_WINDOW)
    except OSError:
        return np.zeros((0, H, W, 3), np.uint8)
    try:
        import procjob
        procjob.adopt(p)
    except Exception:       # noqa: BLE001  only for stopping it with Clip Radar
        pass
    # a stuck read ends. 5.32.0: as soon as FFmpeg stops giving frames for READ_STALL seconds; before, only after half
    # the video's length (3 hours on a 6-hour VOD), with Suggest segments sitting at "Looking at the picture" all that time
    limit = max(300.0, duration * (0.5 if keyframes else 3.0))
    last, done, t0 = [time.monotonic()], threading.Event(), time.monotonic()

    def watch():
        while not done.wait(2.0):
            now = time.monotonic()
            if now - last[0] > READ_STALL or now - t0 > limit:
                info["stalled"] = True
                try:
                    p.kill()
                except OSError:
                    pass
                return
    threading.Thread(target=watch, daemon=True, name="segscan-watch").start()
    size, out = W * H * 3, []
    try:
        while len(out) < n_want:
            raw = p.stdout.read(size)
            if len(raw) < size:
                break
            last[0] = time.monotonic()
            out.append(np.frombuffer(raw, dtype=np.uint8).reshape(H, W, 3))
            if check:
                check()
            if progress and len(out) % 60 == 0:
                progress(len(out) / n_want)
    finally:
        done.set()
        try:
            p.kill()
        except OSError:
            pass
        p.wait()
    if check:
        check()             # 5.24.0: FFmpeg ended by Cancel reads short: that's not a reason to read it all again
    if keyframes and len(out) < n_want * 0.5 and n_want > 20 and not info.get("stalled"):
        # keyframes that aren't marked (or none at all): every frame decoded instead, slower but it works.
        # 5.32.0: the bar carries on from where this read got to (it went back to the start). Not after a stuck read:
        # decoding every frame of a file FFmpeg can't get through only sat there again, 3 times as long.
        got = len(out) / n_want
        more = (lambda f: progress(got + (1.0 - got) * f)) if progress else None
        return read(video, duration, more, check, step, keyframes=False, info=info)
    if progress:
        progress(1.0)
    return np.stack(out) if out else np.zeros((0, H, W, 3), np.uint8)


def _cache(workdir: str) -> str:
    return os.path.join(workdir, "segscan.npz")


def load(workdir: str, sig: str) -> Optional[np.ndarray]:
    """The frames read before for this video (sig: its size and time), or None. 5.32.0: not a read that got stuck part
    way (it's read again: the rest of the video looked like its last frame, so nothing after it was ever split)."""
    try:
        with np.load(_cache(workdir), allow_pickle=False) as z:
            whole = bool(z["whole"]) if "whole" in z.files else True      # kept before 5.32.0: as it was
            if str(z["sig"]) == sig and int(z["version"]) == _VERSION and float(z["step"]) == STEP and whole:
                return np.asarray(z["frames"])
    except (OSError, ValueError, KeyError):
        pass
    return None


def save(workdir: str, sig: str, frames: np.ndarray, whole: bool = True) -> None:
    tmp = _cache(workdir) + ".tmp.npz"
    try:
        np.savez_compressed(tmp, frames=frames, sig=np.array(sig), version=np.array(_VERSION), step=np.array(STEP),
                            whole=np.array(bool(whole)))
        os.replace(tmp, _cache(workdir))
    except OSError:
        pass


def frames_for(pr: dict, sig: str, progress=None, check=None, log=None) -> np.ndarray:
    """This video's frames: read before, or read now and kept."""
    got = load(pr["workdir"], sig)
    if got is not None:
        if progress:
            progress(1.0)
        return got
    dur = float(pr.get("duration") or (pr.get("info") or {}).get("duration") or 0)
    info: dict = {}
    got = read(pr["video"], dur, progress, check, info=info)
    if len(got):
        # 5.32.0: a read that got stuck is used this once and read again next time; a video that simply ends sooner
        # than its length said is kept (reading it again would end at the same place)
        save(pr["workdir"], sig, got, whole=not info.get("stalled") or len(got) >= COMPLETE * info.get("want", 1))
    pr["_pic_stalled"] = bool(info.get("stalled"))      # 5.45.0: a read that got stuck isn't a file that's cut off
    if info.get("stalled") and log is not None:
        log(f"Couldn't read the picture past {engine.fmt_ts(len(got) * STEP)}: FFmpeg stopped giving frames. "
            "The rest is split by what's said, pauses and game changes; Suggest again reads it again.")
    return got


# ---------------------------------------------------------------- describing them

def describe(frames: np.ndarray) -> np.ndarray:
    """Each frame as numbers that say what it looks like: its layout in grey (16 x 9), its colours (4 x 3) and where
    on it things move (8 x 6: a game moves everywhere, a react only in the video, a chat hardly at all)."""
    n = len(frames)
    if not n:
        return np.zeros((0, 144 + 36 + 48), np.float32)
    f = frames.astype(np.float32) / 255.0
    grey = f.mean(-1)
    layout = grey.reshape(n, 9, 2, 16, 2).mean((2, 4))
    colour = f.reshape(n, 3, 6, 4, 8, 3).mean((2, 4))
    # where it moves: the change since the frame before, the larger of it and the frame after's (a still frame in a
    # game is still a game), on a coarse grid
    d = np.abs(np.diff(layout, axis=0))
    d = np.concatenate([d[:1], d], 0) if len(d) else np.zeros_like(layout)
    d = np.maximum(d, np.concatenate([d[1:], d[-1:]], 0))
    motion = d.reshape(n, 9, 16)[:, :8, :].reshape(n, 4, 2, 8, 2).mean((2, 4))
    return np.concatenate([layout.reshape(n, -1), 0.8 * colour.reshape(n, -1), 2.0 * motion.reshape(n, -1)], 1).astype(np.float32)


def reduce(desc: np.ndarray, dims: int = DIMS) -> np.ndarray:
    """The descriptions down to their main `dims` directions (principal components), for quick comparing."""
    if len(desc) < 3:
        return desc
    x = desc - desc.mean(0)
    k = min(dims, x.shape[1], len(x) - 1)
    # 5.24.0: kept as an SVD. Taking the directions from the covariance with eigh was quicker (so Cancel answered sooner
    # on a busy PC), but eigh picks each direction's sign its own way, so the reduced screens of two videos stopped
    # lining up and the names learned from your segments weren't found on the next stream (measured: a TikTok part 0.21
    # from your "Scrolls TikTok" instead of 0.05 to 0.09, over the 0.15 limit). One SVD can't look at Cancel; it's a few
    # seconds at most on a 6-hour VOD.
    try:
        _, _, vt = np.linalg.svd(x[:: max(1, len(x) // 4000)], full_matrices=False)
    except np.linalg.LinAlgError:
        return desc
    return (x @ vt[:k].T).astype(np.float32)


def _dist(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    aa, bb = (a * a).sum(1)[:, None], (b * b).sum(1)[None, :]
    return np.sqrt(np.maximum(aa + bb - 2.0 * a @ b.T, 0.0))


def _own(s: np.ndarray, gap: int) -> float:
    """How far a stretch's frames are from their nearest-looking other frame in it, leaving out the `gap` frames next
    to each (a still chat: close; a game, TikTok being swiped: far)."""
    d = _dist(s, s)
    i = np.arange(len(s))
    d[np.abs(i[:, None] - i[None, :]) < min(gap, max(1, len(s) // 3))] = np.inf
    m = d.min(1)
    m = m[np.isfinite(m)]
    return float(np.median(m)) if len(m) else 0.0


def _floor(x: np.ndarray) -> float:
    """How different this video's frames ever are from the next one: a floor, so a still screen (a chat with nothing
    moving) doesn't make the smallest change look huge."""
    return float(np.percentile(np.linalg.norm(np.diff(x, axis=0), axis=1), 50)) + 1e-3


def _check(check):
    """5.24.0: these loops run a long time over a long VOD (every frame of 6 hours): the running job's Cancel is looked
    at every CHECK_EVERY steps."""
    if check is not None:
        return check
    import procjob
    return procjob.current_check()


CHECK_EVERY = 64


_own_memo = threading.local()


def _owns(x: np.ndarray, gap: int):
    """5.33.0: _own of x[i:j], each stretch worked out once. The stretch after one point is the stretch before another,
    and switch() looks at the same stretches from four places: this was most of Suggest segments' time once the video
    was read and heard. Kept for one video at a time, in each thread (two videos can be looked at at once)."""
    memo = getattr(_own_memo, "m", None)
    if memo is None or memo[0] is not x:
        memo = (x, {})
        _own_memo.m = memo
    d = memo[1]

    def own_of(i: int, j: int) -> float:
        key = (i, j, gap)
        v = d.get(key)
        if v is None:
            v = d[key] = _own(x[i:j], gap)
        return v
    return own_of


def novelty(x: np.ndarray, half: int, at: np.ndarray, gap: int = 0, check=None) -> np.ndarray:
    """How new the screen is after each frame index in `at`, against the `half` frames before it: log of (how far the
    frames on one side are from the nearest-looking frame on the other) / (how far they are from their own side's,
    leaving out the `gap` frames next to each). 0: the same activity; 1 and up: something else."""
    out = np.zeros(len(at), np.float32)
    if len(x) < 6:
        return out
    gap = gap or max(2, half // 8)
    floor = _floor(x)
    check = _check(check)
    own_of = _owns(x, gap)
    n = len(x)
    for j, k in enumerate(at):
        if j % CHECK_EVERY == 0:
            check()
        k = int(k)
        a0, b1 = max(0, k - half), min(n, k + half)
        a, b = x[a0:k], x[k:b1]
        if len(a) < 3 or len(b) < 3:
            continue
        cross = _dist(b, a)
        ab = float(np.median(cross.min(1)))
        ba = float(np.median(cross.min(0)))
        own = 0.5 * (own_of(a0, k) + own_of(k, b1))
        out[j] = np.log((0.5 * (ab + ba) + floor) / (own + floor))
    return np.maximum(out, 0.0)


def arrival(x: np.ndarray, at: np.ndarray, short: int = SHORT, long: int = LONG, check=None) -> np.ndarray:
    """How new the `short` frames after each index in `at` are against the `long` frames before it: log of the distance
    to the nearest-looking frame before, over how far the frames of the minutes either side are from each other (so a
    TikTok swiped to a video not seen before is TikTok's usual, and a game arriving isn't). Something new arriving."""
    out = np.zeros(len(at), np.float32)
    if len(x) < 6:
        return out
    gap = max(2, long // 8)
    floor = _floor(x)
    check = _check(check)
    own_of = _owns(x, gap)
    n = len(x)
    for j, k in enumerate(at):
        if j % CHECK_EVERY == 0:
            check()
        k = int(k)
        a0 = max(0, k - long)
        a, b = x[a0:k], x[k:k + short]
        if len(a) < 3 or len(b) < 3:
            continue
        nb = float(np.median(_dist(b, a).min(1)))
        own = 0.5 * (own_of(a0, k) + own_of(k, min(n, k + long)))
        out[j] = np.log((nb + floor) / (own + floor))
    return np.maximum(out, 0.0)


def switch(x: np.ndarray, at: np.ndarray, check=None) -> np.ndarray:
    """Where one activity switches to another, exactly: the screen for minutes after is new against the minutes before
    (novelty, LONG), something new arrives right here (arrival), and nothing had in the minute and a half before (a shot
    changing inside a video, or the first minutes of an activity, aren't a switch: the screen was already new then)."""
    at = np.asarray(at, int)
    check = _check(check)
    new = novelty(x, LONG, at, check=check)
    here = arrival(x, at, check=check)
    # the minute and a half before (the middle of three looks back, so one real change in it doesn't hide this one): in
    # the first minutes of an activity each new shot still arrives as "new" against the minutes before, but so did the
    # ones before it
    before = np.median([arrival(x, np.maximum(0, at - k * SHORT), check=check) for k in (1, 2, 3)], axis=0)
    return np.maximum(0.0, np.minimum(new, here) - before).astype(np.float32)


# ---------------------------------------------------------------- the stream's stretches, all at once (6.33.0)

UNIT = 5                   # frames looked at as one (10 s)
UNITS = 3500               # at most this many of them (9.7 hours at 10 s; a longer video in longer ones)
SHORTEST = 120.0           # seconds a stretch lasts at least
CUT_COST = 12.0            # what a cut has to save, in 10 s of picture that's nothing like the rest of its stretch. On three
                           # real streams out and about: 10 found 25 of 29 changes with 6 cuts too many, 12 found 24 with 4
ENDS, ENDS_COST = 900.0, 0.3   # 6.41.0: a cut in the first or last 15 minutes costs less (worth): a stream's hello and its
                           # goodbye are short, and parts of their own
ALIKE = 1.0                # the least two frames of a stream are taken to differ, so a stream that hardly changes isn't
                           # cut on its noise


def looks(frames: np.ndarray) -> np.ndarray:
    """What each frame's colours are (how much of it is how bright, how red, how blue), its rough layout, and where it
    moves. Not where exactly things are: a camera in someone's hand never stands still, but a car, a shop and a kitchen
    keep their light and colours."""
    n = len(frames)
    out = np.zeros((n, 24 + 12 + 12), np.float32)
    for s in range(0, n, 4000):                 # a few thousand at a time: a long VOD's frames as numbers are big
        f = frames[s:s + 4000].astype(np.float32) / 255.0
        m = len(f)
        r, g, b = f[..., 0], f[..., 1], f[..., 2]
        grey = f.mean(-1)

        def share(v, lo, hi):
            k = np.clip((v - lo) / (hi - lo) * 8, 0, 7.999).astype(np.int8).reshape(m, -1)
            return np.stack([(k == i).mean(1) for i in range(8)], 1)
        colours = np.sqrt(np.concatenate([share(grey, 0, 1), share(r - g, -0.3, 0.3), share(b - (r + g) / 2, -0.4, 0.4)], 1) / 3)
        first = frames[s - 1:s].astype(np.float32).mean(-1) / 255.0 if s else grey[:1]
        moves = np.abs(np.diff(grey, axis=0, prepend=first))
        cells = lambda v: v.reshape(m, 3, 6, 4, 8).mean((2, 4))         # noqa: E731
        rough = np.concatenate([cells(grey), 2.0 * cells(moves)], 2).reshape(m, -1)
        out[s:s + m] = np.concatenate([colours, rough], 1)
    return out


def _alikeness(look: np.ndarray, unit: int) -> np.ndarray:
    """How alike the units (`unit` frames each) of a stream are, summed up so any stretch's is one look-up:
    total[b, b] - 2 total[a, b] + total[a, a] for units a..b."""
    n = len(look) // unit
    y = look[:n * unit].reshape(n, unit, -1).mean(1).astype(np.float64)
    sq = (y * y).sum(1)
    far = np.maximum(sq[:, None] + sq[None] - 2.0 * y @ y.T, 0.0)
    same = np.exp(-far / max(ALIKE, float(np.median(far))))
    total = np.zeros((n + 1, n + 1))
    total[1:, 1:] = same.cumsum(0).cumsum(1)
    return total


def worth(look: np.ndarray, cuts: list, keep: Optional[set] = None, check=None, half: Optional[set] = None) -> list:
    """Which of these cuts (seconds) are worth making for the stream as a whole, the way stretches() pays for its own
    (CUT_COST): each has to leave the stretches either side more like themselves by more than it costs. keep: cuts that
    stay whatever the picture says. half: cuts something else speaks for as well, at half the price. 6.41.0: each cut was
    only ever judged on the 6 minutes around it, so a 3-hour giveaway going between a wheel, a list and a chat window all
    along was cut at every one of them, into 33 parts."""
    check = _check(check)
    unit = max(UNIT, int(np.ceil(len(look) / UNITS)))
    n = len(look) // unit
    keep = keep or set()
    if n < 2 or not cuts:
        return sorted(cuts)
    total = _alikeness(look, unit)
    check()
    at = [0.0] + sorted(cuts)
    end = len(look) * STEP
    b_ = [min(n, int(round(t / (unit * STEP)))) for t in at] + [n]
    cost = CUT_COST * UNIT / unit
    price = [0.0] + [cost * (0.5 if t in (half or ()) else 1.0) * (ENDS_COST if t < ENDS or t > end - ENDS else 1.0) for t in at[1:]]
    best, came = [0.0] + [np.inf] * len(at), [0] * (len(at) + 1)
    first = 0                                   # nothing reaches back over a cut that stays
    for j in range(1, len(b_)):
        for i in range(first, j):
            a, b = b_[i], b_[j]
            unlike = (b - a) - (total[b, b] - 2.0 * total[a, b] + total[a, a]) / (b - a) if b > a else 0.0
            if best[i] + unlike + price[i] < best[j]:
                best[j], came[j] = best[i] + unlike + price[i], i
        if j < len(at) and at[j] in keep:
            first = j
    out, j = [], came[len(at)]
    while j:
        out.append(at[j])
        j = came[j]
    return out[::-1]


BACK = 600.0               # seconds since it was last on for a scene to count as the same one again (returns)
BACK_ALIKE = 0.15          # and at most this much as unlike it as what's on in between


SAME_ROOM = 0.3            # less unlike than this either side of a cut: the same room (measured 0.1 to 0.3; real changes 0.42 up)


def returns(look: np.ndarray, cuts: list, same: float = 0.0) -> list:
    """6.57.0 (issue 348): the cuts (seconds) where the picture only goes back to what was on a few minutes before: a chat
    between two matches, a giveaway's window and back. The way out can be a part of its own, the way back isn't. On four
    recordings: 5 of 30 cuts too many gone, none of the 21 right ones; 10 to 12 minutes and 0.1 to 0.2 gave the same.
    same: 6.58.0: cuts with less than this between their two sides go as well (SAME_ROOM)."""
    def mean(a, b):
        i = int(a / STEP)
        return look[i:max(i + 1, int(b / STEP))].mean(0)

    def unlike(x, y):
        return float(((x - y) ** 2).sum())
    at, end, out, i = [0.0] + sorted(cuts), len(look) * STEP, [], 1
    while i < len(at):
        t = at[i]
        now, last = mean(t, min(at[i + 1] if i + 1 < len(at) else end, t + BACK)), mean(max(at[i - 1], t - BACK), t)
        # the parts before the last one, while they ended recently enough
        olds = [mean(max(at[j - 1], at[j] - BACK), at[j]) for j in range(i - 1, 0, -1) if t - at[j] <= BACK]
        if unlike(last, now) < same or any(unlike(old, now) < BACK_ALIKE * min(unlike(last, now), unlike(last, old)) for old in olds):
            out.append(at.pop(i))
        else:
            i += 1
    return out


def stretches(look: np.ndarray, check=None) -> list:
    """Where the stream's look changes and stays changed, as frame indexes: the cuts that leave each stretch most like
    itself, with every cut paid for (CUT_COST), found all together rather than one point at a time (kernel change-point
    detection). A react goes from a face to a video and back all the time, so that mix is what it looks like; a point
    looked at alone can't know that. Each cut is then put on the frame where one side's look gives way to the other's."""
    check = _check(check)
    unit = max(UNIT, int(np.ceil(len(look) / UNITS)))
    n = len(look) // unit
    least = max(2, int(round(SHORTEST / (unit * STEP))))
    if n < 2 * least:
        return []
    total = _alikeness(look, unit)
    check()
    diag = np.diag(total).copy()
    cost = CUT_COST * UNIT / unit
    best, came = np.full(n + 1, np.inf), np.zeros(n + 1, int)
    best[0] = -cost
    for b in range(least, n + 1):
        if b % CHECK_EVERY == 0:
            check()
        a = np.arange(0, b - least + 1)
        c = best[a] + cost + (b - a) - (total[b, b] - 2.0 * total[a, b] + diag[a]) / (b - a)
        came[b] = int(c.argmin())
        best[b] = c[came[b]]
    cuts, b = [], n
    while b > 0:
        b = int(came[b])
        cuts.append(b * unit)
    cuts = sorted(cuts)[1:]
    out, near = [], int(60 / STEP)
    for a, k, b in zip([0] + cuts, cuts, cuts[1:] + [len(look)]):
        lo, hi = max(a + 1, k - near), min(b - 1, k + near)
        w = look[lo:hi]
        left = ((w - look[a:k].mean(0)) ** 2).sum(1) - ((w - look[k:b].mean(0)) ** 2).sum(1)      # over 0: like what's after
        out.append(lo + int(np.argmin(np.concatenate([[0.0], np.cumsum(left)]))))
    return out


# ---------------------------------------------------------------- how alike two stretches look

SIG_FRAMES = 12


def signature(desc: np.ndarray, a: int, b: int, k: int = SIG_FRAMES) -> list:
    """A stretch (frames a..b) kept as `k` of its frames' descriptions, spread through it: what learning stores."""
    a, b = max(0, int(a)), min(len(desc), int(b))
    if b - a < 1:
        return []
    idx = np.unique(np.linspace(a, b - 1, num=min(k, b - a)).astype(int))
    return [[round(float(v), 3) for v in desc[i]] for i in idx]


def likeness(desc: np.ndarray, a: int, b: int, sig: list) -> float:
    """How far frames a..b are from a stored signature: the typical distance from one of its frames to the nearest
    frame of the signature, per number (so it doesn't grow with the description's size). About 0.05 to 0.15 for the
    same kind of screen (a game against another day's game), 0.2 and up for another kind (a game against TikTok)."""
    a, b = max(0, int(a)), min(len(desc), int(b))
    s = np.asarray(sig, np.float32)
    if b - a < 1 or not len(s) or s.shape[1] != desc.shape[1]:
        return float("inf")
    idx = np.unique(np.linspace(a, b - 1, num=min(40, b - a)).astype(int))
    d = _dist(desc[idx], s).min(1) / np.sqrt(desc.shape[1])
    return float(np.median(d))

