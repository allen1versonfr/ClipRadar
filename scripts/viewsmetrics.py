"""
The metrics for scripts/eval_views.py (docs/plans/learning-from-views.md §10.2): does a model that learned from your
posts' views put the posts that did better first? A developer tool, not shipped.

numpy only and no Clip Radar imports, so tests/test_eval_views.py checks it on made-up posts.

A post here is {"t": posted_at, "pct": better than N% of your earlier posts, "f": {feature: value}, plus whatever the
predictors read}. A predictor is fn(train posts, test post) -> a number; higher means "this one should do better".

  concordance(pred, truth)       share of pairs with different truth that the prediction orders the same way
                                 (ties in prediction count half): the headline
  spearman(pred, truth)          rank correlation
  top_half(pred, truth)          of the posts put in the top half, the share that beat the usual (pct > 50)
  rolling_origin(posts, preds)   §10.2: each post from the START-th on is predicted from the posts whose 7-day
                                 reading existed when it went up (posted at least LAG before it), never from later ones
  bootstrap_diff(a, b, truth)    a 90% interval on concordance(a) - concordance(b), resampling posts
"""

from __future__ import annotations

from typing import Callable

import numpy as np

START = 21                  # the first post predicted is the 21st scored one (20 to learn from, §8.1's VIEWS_MIN)
LAG = 7 * 86400             # a post's 7-day reading exists a week after it went up
RESAMPLES = 2000
LEVEL = 0.90


def _arr(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float64)


def concordance(pred, truth) -> float:
    p, t = _arr(pred), _arr(truth)
    if len(p) < 2:
        return 0.5
    i, j = np.triu_indices(len(p), 1)
    dt = np.sign(t[i] - t[j])
    keep = dt != 0
    if not keep.any():
        return 0.5
    dp = np.sign(p[i] - p[j])[keep]
    dt = dt[keep]
    return float(np.mean(np.where(dp == 0, 0.5, (dp == dt).astype(np.float64))))


def _ranks(x: np.ndarray) -> np.ndarray:
    """Average ranks (ties share the middle rank)."""
    order = np.argsort(x, kind="mergesort")
    r = np.empty(len(x))
    r[order] = np.arange(len(x), dtype=np.float64)
    for v in np.unique(x):
        m = x == v
        if m.sum() > 1:
            r[m] = r[m].mean()
    return r


def spearman(pred, truth) -> float:
    p, t = _arr(pred), _arr(truth)
    if len(p) < 3:
        return 0.0
    rp, rt = _ranks(p), _ranks(t)
    if rp.std() == 0 or rt.std() == 0:
        return 0.0
    return float(np.corrcoef(rp, rt)[0, 1])


def top_half(pred, truth) -> float:
    """Of the posts the prediction puts in its top half, the share with pct > 50. Ties at the cut go in order of the
    posts (stable), so a constant prediction is the first half's rate: about the overall rate."""
    p, t = _arr(pred), _arr(truth)
    if not len(p):
        return 0.0
    order = np.argsort(-p, kind="mergesort")
    top = order[:max(1, len(p) // 2)]
    return float(np.mean(t[top] > 50))


def rolling_origin(posts: list, predictors: dict, start: int = START, lag: float = LAG) -> dict:
    """{"index": [k...], "truth": [pct...], name: [prediction...], "trained_until": [newest post time learned from],
    "trained_on": [set of indexes learned from]} for each post from the start-th (by time) that has any earlier post to
    learn from. Each predictor sees only the posts posted at least `lag` before the one it predicts (their 7-day
    readings existed then)."""
    ps = sorted(posts, key=lambda p: p["t"])
    out: dict = {"index": [], "truth": [], "trained_until": [], "trained_on": []}
    for name in predictors:
        out[name] = []
    for k in range(start - 1, len(ps)):
        cut = ps[k]["t"] - lag
        used = [i for i in range(k) if ps[i]["t"] <= cut]
        if not used:
            continue
        train = [ps[i] for i in used]
        out["index"].append(k)
        out["truth"].append(ps[k]["pct"])
        out["trained_until"].append(max(p["t"] for p in train))
        out["trained_on"].append(set(used))
        for name, fn in predictors.items():
            out[name].append(float(fn(train, ps[k])))
    return out


def bootstrap_diff(a, b, truth, resamples: int = RESAMPLES, level: float = LEVEL, seed: int = 0) -> tuple:
    """(low, high): the middle `level` of concordance(a) - concordance(b) over resamples of the posts."""
    a, b, t = _arr(a), _arr(b), _arr(truth)
    n = len(t)
    if n < 2:
        return 0.0, 0.0
    rng = np.random.default_rng(seed)
    d = np.empty(resamples)
    for r in range(resamples):
        idx = rng.integers(0, n, n)
        d[r] = concordance(a[idx], t[idx]) - concordance(b[idx], t[idx])
    lo, hi = np.quantile(d, [(1 - level) / 2, 1 - (1 - level) / 2])
    return float(lo), float(hi)


def metrics(pred, truth) -> dict:
    return {"concordance": round(concordance(pred, truth), 4), "spearman": round(spearman(pred, truth), 4),
            "top_half": round(top_half(pred, truth), 4)}


def verdict(n: int, views: float, score: float, low: float, need: int = 60, margin: float = 0.05) -> str:
    """§10.2's bar for "A little" by default: at least `need` scored posts, concordance beating the clip's own score
    by `margin`, and the interval on that difference above 0. Otherwise "off"."""
    return "little" if n >= need and views - score >= margin and low > 0 else "off"


def shuffled(posts: list, seed: int = 0) -> list:
    """The same posts with their pct shuffled among them: a model fitted on these should score about 0.5."""
    rng = np.random.default_rng(seed)
    pcts = [p["pct"] for p in posts]
    rng.shuffle(pcts)
    return [dict(p, pct=v, y=1.0 if v > 50 else 0.0) for p, v in zip(posts, pcts)]


Predictor = Callable[[list, dict], float]
