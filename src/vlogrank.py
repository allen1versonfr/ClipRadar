"""
Which seconds of a video without chat viewers go back to (6.48.0, issue 206).

Without chat, moments were ranked mostly by how loud they are, which on real vlogs is little better than chance. This
is a small fixed formula (a logistic regression, no model file) over what's already known about the video: comments that
name a time, how much is being said, YouTube's captions, the sound detector and how far in it is. It was fitted to
YouTube's Most replayed graphs of 31 vlogs and checked on 26 others (docs/audits/vlog-picks-2026-12-28.md).

The formula only changes the ORDER of the moments: its values are swapped for the video's own scores, best for best,
so 0-100 scores, how many clips are suggested and the lowest score you set mean what they did.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

MIN_WORDS = 300                 # fewer captions than this don't say where nobody is talking
HOUR = 3600
MAX_S = 5 * HOUR                # per-second features, at most 18,000 rows
FEATURES = ("comment", "near_comment", "quiet", "captions", "loud", "scream", "laugh", "speech", "music", "chapter", "time")
# fitted by fit() in scripts/eval_vlogs.py: each feature's usual value, its spread, and its weight
MEAN = (0.05407, 0.3874, 0.1325, 0.1443, -0.0954, 0.03188, 0.01777, 0.02651, 0.08864, 0.1218, 0.5079)
SPREAD = (0.1416, 0.4872, 0.2178, 0.1957, 0.6746, 0.1112, 0.0832, 0.03386, 0.1179, 0.327, 0.2737)
WEIGHT = (0.2106, 0.2385, 0.2088, 0.1484, 0.1614, 0.08653, 0.07363, -0.2333, -0.1317, 0.1133, 0.2688)


def _peak(x, w: int) -> np.ndarray:
    """The highest value within w seconds around each second."""
    x = np.pad(np.asarray(x, np.float32), w // 2, mode="edge")
    return np.lib.stride_tricks.sliding_window_view(x, w).max(1)


def features(an, d: dict) -> Optional[np.ndarray]:
    """One row a second, one column for each of FEATURES. None when there's too little to go on."""
    import analysis
    import ytextra
    n = len(an.audio_z)
    words = d.get("words") or []
    if an.has_chat or not an.has_audio or not an.has_events or len(words) < MIN_WORDS or not 60 <= an.duration <= MAX_S:
        return None

    def usual(x, w):
        return analysis._rolling(np.asarray(x, np.float32), w, "mean")
    said = np.zeros(n, np.float32)
    for w in words:
        if 0 <= w["start"] < n:
            said[int(w["start"])] += 1
    # The fit covered short edited uploads. On longer ones, require caption activity in
    # at least half the seconds so a captioned intro cannot stand for a whole stream.
    if an.duration > HOUR and np.count_nonzero(said) < n / 2:
        return None
    said = usual(said, 31)
    comments = ytextra.comment_signal(d, n)[0]
    comments = np.zeros(n, np.float32) if comments is None else comments
    chapter = np.zeros(n, np.float32)
    for a, _b, _title in d.get("chapters") or []:
        chapter[int(max(0, a)):int(max(0, a)) + 30] = 1
    lines = an.captions if an.captions is not None else np.zeros(n, np.float32)
    return np.stack([
        _peak(comments, 9),
        (_peak(comments, 25) > 0).astype(np.float32),
        np.clip(1 - said / max(0.5, float(np.median(said))), 0, 1),
        _peak(lines, 9),
        usual(an.audio_z, 30),
        _peak(an.event_level("scream"), 9),
        _peak(an.event_level("laugh"), 9),
        usual(an.event_level("speech"), 15),
        usual(an.event_level("music"), 15),
        chapter,
        np.arange(n, dtype=np.float32) / n], 1)


def curve(an, d: dict) -> Optional[np.ndarray]:
    """How likely viewers are to go back to each second, on a scale of its own (only the order matters)."""
    x = features(an, d)
    if x is None:
        return None
    return (((x - np.array(MEAN)) / np.array(SPREAD)) @ np.array(WEIGHT)).astype(np.float32)


def _moments(x: np.ndarray, gap: int, edge: int) -> np.ndarray:
    """The heights of the separate moments in x (at least gap seconds apart), best first."""
    free = np.ones(len(x), bool)
    out = []
    for i in np.argsort(-x, kind="stable"):
        if free[i]:
            free[max(0, i - gap):i + gap + 1] = False
            if edge <= i <= len(x) - 1 - edge:
                out.append(float(x[i]))
    return np.array(out, np.float32)


def reorder(score: np.ndarray, like: np.ndarray, gap: int = 20) -> np.ndarray:
    """score's own values in the order of `like`: its best moment gets the best moment's score, its second best the
    second's, and so on. By moment and not by second: `like` changes more slowly, so second by second its few best
    stretches took all the high scores, and a video was suggested a third fewer clips."""
    like = like + np.arange(len(like), dtype=np.float32) * 1e-9       # no ties: np.interp needs rising values
    edge = min(60, int(len(score) * 0.03))
    a, b = _moments(like, gap, edge), _moments(score, gap, edge)
    k = min(len(a), len(b))
    if k < 3:
        return score.copy()
    a, b = a[:k][::-1], b[:k][::-1]
    lo, hi = float(like.min()), float(like.max())
    xs = np.concatenate([[min(lo, a[0]) - 1e-3], a, [max(hi, a[-1]) + 1e-3]])
    ys = np.concatenate([[min(float(score.min()), b[0])], b, [b[-1]]])
    return np.interp(like, xs, ys).astype(np.float32)


def scene_breaks(d: dict, duration: float) -> list:
    """Chapters and pauses between lines. A silent stretch can be the action, so split at the next line."""
    cuts = {0.0, duration}
    for a, b, _ in d.get("chapters") or []:
        cuts.update((a, b))
    words = d.get("words") or []
    for prev, word in zip(words, words[1:]):
        if word["start"] - prev["end"] >= 2:
            cuts.add(word["start"])
    return sorted(t for t in cuts if 0 <= t <= duration)


def rank(like: np.ndarray, replay: Optional[np.ndarray], comments: Optional[np.ndarray] = None) -> np.ndarray:
    """Give the middle of each distinct replay high its own candidate, even for a quiet scene."""
    if replay is None:
        if comments is None or not comments.any():
            return like
        import analysis

        # Timestamps name the setup as well as the punchline. Prefer a run of support over
        # a single loud second. The old order still gets twice as much say as its context.
        context = analysis._rolling(like, 30, "mean")
        return like + 0.5 * (context + _peak(comments, 45))
    ranked = like.copy()
    # Keep plateaus together. Ignore small bumps below 20% of the way from median to maximum.
    edges = np.flatnonzero(np.diff(replay)) + 1
    ceiling = float(like.max())
    for a, b in zip(edges, edges[1:]):
        level = replay[a]
        if level >= 0.2 and level > replay[a - 1] and level > replay[b]:
            ranked[(a + b) // 2] = ceiling + level
    return ranked


def scene_bounds(cuts, start, end, peak, min_len, max_len):
    """Keep a nearby setup and reaction. Respect the chosen length when scenes are short."""
    k = int(np.searchsorted(cuts, peak, side="right"))
    if k == 0 or k == len(cuts):
        return start, end
    a, b = cuts[k - 1], cuts[k]
    if b - a < min_len:
        return start, end
    # A long chapter may contain many stories. Only move to a break near the original cut.
    left = a if a >= start - 5 and a <= peak - 2 else start
    right = b if b <= end + 5 and b >= peak + 2 else end
    left, right = round(left, 2), round(right, 2)
    if min_len <= right - left <= max_len and right <= cuts[-1]:
        return left, right
    return start, end
