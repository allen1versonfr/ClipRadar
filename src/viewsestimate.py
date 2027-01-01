"""
Views estimate (7.0.0): what a posted Short is heading for at 7 days, guessed from its first day, and how good those
guesses have been.

  estimate(post, key)     the post's range at its newest check (1, 3, 6, 12 hours or 1 day), the guess at each check
                          it has had, and, once its week is done, whether the 7-day views landed in the range
  accuracy(platform)      how the last ACC_N guesses at each check did: how many landed in their range, and how far
                          off the middle one typically was
  refresh()               work it all out again now (tests; the app does it when performance.json changes)

How it guesses. At a check, a post has views v (and likes, comments, shares). Every earlier post of the same account
with a 7-day reading says how many times its views grew from that point to 7 days. A weighted least-squares fit of
that growth (in logs) on the views so far, how many people liked, commented and shared, and how late the reading was,
gives the middle guess; recent posts count more (HALF). The range comes from the same fit's own misses on posts it
hadn't seen yet (the rolling check below): the middle 80% of how far off it was, so a range that keeps missing widens
by itself, and one that's too careful narrows.

How it learns. Each post that reaches 7 days is one more row, and it's refitted whenever performance.json changes.
Its misses are kept as the rolling check: for each of the newest posts, the fit from only the posts whose week was
done before that post reached the check (no peeking), and where the real 7-day views fell. That's also where
accuracy() comes from, so what it says about itself is what it really would have said at the time.

Older posts were read at 1 hour and 1 day only (3, 6 and 12 hours came with 7.0.0), so a check between two readings
is filled in along the line between them (in logs) for fitting, and counts half. Old posts found in Studio, VOD,
Segments and Compilations uploads, posts taken down and posts you stopped are left out.

Ground rule, as for viewslearn: nothing here is in the way of collecting, finding, rendering or posting. It's worked out
when asked, in the background after the first time, and an error gives no estimate, never an exception.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Optional

import numpy as np

CHECKS = ((1.0, "1h", "1 hour"), (3.0, "3h", "3 hours"), (6.0, "6h", "6 hours"), (12.0, "12h", "12 hours"),
          (24.0, "1d", "1 day"))
READ = ("1h", "3h", "6h", "12h", "1d", "3d")    # the readings a post's curve is made of (7d is what's guessed)
FINAL = "7d"
LOW_Q, HIGH_Q = 0.1, 0.9        # the range: where the middle 80% of its misses fell
HALF = 60                       # a post this many posts older than the newest counts half as much
WINDOW = 400                    # fitted on the newest this many posts at most
OWN = 40                        # an account with this many posts at a check gets its own fit; else the platform's
MIN_FIT = 15                    # fewer posts than this at a check: no estimate yet
SURE = 50                       # fewer than this: the estimate is marked early
RIDGE = 1.0
BACK = 60                       # the rolling check covers the newest this many posts of each group (ACC_N + MIN_BACK at least)
MIN_BACK = 12                   # a range from the rolling check needs this many earlier misses; else the fit's own, wider
WIDER = 1.25
ACC_N = 30                      # accuracy(): the last this many guesses at each check
LATE = 1.25                     # a reading this much after a check (3.6 h for 3 h) is that check's, as it is
INTERP_W = 0.5
OUT_STATES = ("stopped",)
LONG = ("vod", "segment", "compilation")

_lock = threading.Lock()
_cache: dict = {"sig": None, "groups": {}, "busy": False, "at": 0.0, "ms": 0.0}


# ------------------------------------------------------------------------------------------------- one post's curve

def _usable(post: dict) -> bool:
    if not isinstance(post, dict) or post.get("old") or post.get("state") in OUT_STATES:
        return False
    if isinstance(post.get("takedown"), dict) and post["takedown"].get("verdict") in ("removed", "restricted"):
        return False
    clip = post.get("clip") if isinstance(post.get("clip"), dict) else {}
    return clip.get("kind") not in LONG and post.get("platform") in ("tiktok", "youtube")


def _points(post: dict) -> list:
    """[(hours old, views, likes, comments, shares)] of its readings in the first 3 days, oldest first."""
    pts = []
    for s in post.get("snaps") or []:
        if s.get("m") in READ and s.get("views") is not None and s.get("age_h") is not None:
            try:
                pts.append((float(s["age_h"]), float(s["views"]), s.get("likes"), s.get("comments"), s.get("shares")))
            except (TypeError, ValueError):
                continue
    return sorted(p for p in pts if p[0] > 0)


def final(post: dict) -> Optional[float]:
    for s in post.get("snaps") or []:
        if s.get("m") == FINAL and s.get("views") is not None:
            return float(s["views"])
    return None


def _final_t(post: dict) -> Optional[float]:
    for s in post.get("snaps") or []:
        if s.get("m") == FINAL and s.get("t") is not None:
            return float(s["t"])
    t0 = float(post.get("posted_at") or 0)
    return t0 + 168 * 3600 if t0 else None


def _rates(p: tuple) -> tuple:
    v = max(p[1], 1.0)
    return tuple(min(float(x) / v, 0.5) if isinstance(x, (int, float)) else None for x in p[2:5])


def _at(pts: list, c: float, for_fit: bool) -> Optional[tuple]:
    """(views, lag, rates, weight) of the post at check c hours: the first reading at c or up to LATE after it as it is
    (lag = how late, in logs); for fitting, else the line between the readings around it, half weight. None when it
    can't be said."""
    after = [p for p in pts if p[0] >= c]
    before = [p for p in pts if p[0] <= c]
    nxt = next((cc for cc, _m, _w in CHECKS if cc > c), c * 2)
    if after and after[0][0] <= min(c * LATE, nxt):
        p = after[0]
        return p[1], math.log(p[0] / c), _rates(p), 1.0
    if not for_fit:
        return None
    if before and after:
        a, b = before[-1], after[0]
        if b[0] <= a[0]:
            return None
        f = (math.log(c) - math.log(a[0])) / (math.log(b[0]) - math.log(a[0]))
        v = math.exp(math.log1p(a[1]) + f * (math.log1p(b[1]) - math.log1p(a[1]))) - 1
        return v, 0.0, _rates(b if f > 0.5 else a), INTERP_W
    if after and after[0][0] <= nxt:
        p = after[0]
        return p[1], math.log(p[0] / c), _rates(p), INTERP_W
    return None


def current(post: dict) -> Optional[tuple]:
    """(check hours, its name, views, lag, rates) the post is estimated at now: the newest check it has a reading for,
    up to 1 day (the estimate locks in there)."""
    pts = _points(post)
    if not pts:
        return None
    for c, m, _w in reversed(CHECKS):
        got = _at(pts, c, False)
        if got:
            return c, m, got[0], got[1], got[2]
    # the only reading was late for its check (the app was closed): counted at the check it was nearest after
    p = pts[0]
    for c, m, _w in reversed(CHECKS):
        if p[0] >= c and p[0] <= c * 2:
            return c, m, p[1], math.log(p[0] / c), _rates(p)
    return None


# ------------------------------------------------------------------------------------------------- the fit

def _x(v: float, lag: float, rates: tuple, fill: tuple) -> list:
    r = [rates[i] if rates[i] is not None else fill[i] for i in range(3)]
    return [1.0, math.log1p(max(v, 0.0)), lag, r[0] * 10, r[1] * 100, r[2] * 100]


def _fit(rows: list) -> Optional[dict]:
    """Weighted ridge fit of growth on the features. rows: dicts with v, lag, rates, y, w, order (newer is bigger)."""
    rows = sorted(rows, key=lambda r: r["order"])[-WINDOW:]
    if len(rows) < MIN_FIT:
        return None
    fill = []
    for i in range(3):
        got = [r["rates"][i] for r in rows if r["rates"][i] is not None]
        fill.append(float(np.median(got)) if got else 0.0)
    fill = tuple(fill)
    X = np.array([_x(r["v"], r["lag"], r["rates"], fill) for r in rows])
    y = np.array([r["y"] for r in rows])
    age = np.arange(len(rows))[::-1]
    w = np.array([r["w"] for r in rows]) * (0.5 ** (age / HALF))
    mu = np.average(X[:, 1:], axis=0, weights=w)
    sd = np.sqrt(np.average((X[:, 1:] - mu) ** 2, axis=0, weights=w))
    sd[sd < 1e-9] = 1.0
    Z = np.column_stack([np.ones(len(rows)), (X[:, 1:] - mu) / sd])
    W = np.sqrt(w)
    A = Z * W[:, None]
    reg = np.eye(Z.shape[1]) * RIDGE
    reg[0, 0] = 0.0
    try:
        beta = np.linalg.solve(A.T @ A + reg, A.T @ (y * W))
    except np.linalg.LinAlgError:
        return None
    res = y - Z @ beta
    return {"beta": beta, "mu": mu, "sd": sd, "fill": fill, "n": len(rows), "res": res.tolist(), "w": w.tolist()}


def _predict(m: dict, v: float, lag: float, rates: tuple) -> float:
    x = np.array(_x(v, lag, rates, m["fill"]))
    z = np.concatenate([[1.0], (x[1:] - m["mu"]) / m["sd"]])
    return float(max(z @ m["beta"], 0.0))       # views don't go down: at least what it has


def _wq(vals: list, weights: list, q: float) -> float:
    order = np.argsort(vals)
    v = np.asarray(vals, dtype=float)[order]
    w = np.asarray(weights, dtype=float)[order]
    cw = np.cumsum(w) - 0.5 * w
    return float(np.interp(q * w.sum(), cw, v))


def _band(misses: list) -> Optional[tuple]:
    """(low, high) log offsets from a list of (order, miss), newer counting more."""
    if not misses:
        return None
    misses = sorted(misses)[-BACK:]
    age = np.arange(len(misses))[::-1]
    w = (0.5 ** (age / HALF)).tolist()
    vals = [m for _o, m in misses]
    return _wq(vals, w, LOW_Q), _wq(vals, w, HIGH_Q)


# ------------------------------------------------------------------------------------------------- the groups

def _rows(posts: dict) -> dict:
    """{check: [row]} of every usable post with a 7-day reading."""
    out: dict = {m: [] for _c, m, _w in CHECKS}
    for k, p in posts.items():
        if not _usable(p):
            continue
        v7 = final(p)
        ft = _final_t(p)
        if v7 is None or ft is None:
            continue
        pts = _points(p)
        t0 = float(p.get("posted_at") or 0)
        for c, m, _w in CHECKS:
            got = _at(pts, c, True)
            if got is None:
                continue
            v, lag, rates, w = got
            out[m].append({"k": k, "v": v, "lag": lag, "rates": rates, "w": w, "order": t0, "seen": t0 + c * 3600,
                           "done": ft, "y": math.log1p(max(v7, v)) - math.log1p(v), "v7": v7,
                           "platform": p.get("platform"), "account": p.get("account") or f"?:{p.get('platform')}"})
    return out


def _group_rows(rows: list, platform: str, account: str) -> tuple:
    own = [r for r in rows if r["account"] == account]
    if len(own) >= OWN:
        return account, own
    return platform, [r for r in rows if r["platform"] == platform]


def _rolling(rows: list) -> list:
    """The rolling check on one group: for each of its newest BACK posts, the fit from the posts whose week was done
    before it reached the check, its range from the misses before it, and where it landed."""
    rows = sorted(rows, key=lambda r: r["order"])
    out = []
    misses: list = []
    for r in rows[-BACK:]:
        known = [x for x in rows if x["done"] < r["seen"] and x["k"] != r["k"]]
        m = _fit(known)
        if m is None:
            continue
        g = _predict(m, r["v"], r["lag"], r["rates"])
        miss = r["y"] - g
        earlier = [(o, x) for o, x in misses if o < r["seen"]]
        band = _band(earlier) if len(earlier) >= MIN_BACK else None
        if band is None:
            band = _band(list(zip(range(len(m["res"])), m["res"])))
            band = (band[0] * WIDER, band[1] * WIDER) if band else None
        if band and r["w"] == 1.0:
            out.append({"k": r["k"], "order": r["order"], "v": r["v"], "v7": r["v7"],
                        "mid": math.expm1(math.log1p(r["v"]) + g),
                        "lo": math.expm1(math.log1p(r["v"]) + g + min(band[0], 0)),
                        "hi": math.expm1(math.log1p(r["v"]) + g + max(band[1], 0)), "miss": miss})
        misses.append((r["done"], miss))
    return out


def _work(posts: dict) -> dict:
    """{(group, check): {"fit", "band", "rolling"}} for every group a post can be estimated in."""
    rows = _rows(posts)
    groups: dict = {}
    keys = set()
    for p in posts.values():
        if _usable(p):
            keys.add((p.get("platform"), p.get("account") or f"?:{p.get('platform')}"))
    todo = []
    for platform, account in keys:
        todo += [(platform, account), (platform, "")]      # the platform's own too, for a new account's first posts
    for _c, m, _w in CHECKS:
        for platform, account in todo:
            g, rr = _group_rows(rows[m], platform, account) if account else \
                (platform, [r for r in rows[m] if r["platform"] == platform])
            if (g, m) in groups:
                continue
            same = next((v for (g2, m2), v in groups.items() if m2 == m and v["keys"] == {r["k"] for r in rr}), None)
            if same:                    # one account on the platform: its fit is the platform's
                groups[(g, m)] = same
                continue
            fit = _fit(rr)
            if fit is None:
                continue
            roll = _rolling(rr)
            misses = [(x["order"], x["miss"]) for x in roll]
            band = _band(misses) if len(misses) >= MIN_BACK else None
            if band is None:
                b = _band(list(zip(range(len(fit["res"])), fit["res"])))
                band = (b[0] * WIDER, b[1] * WIDER) if b else (0.0, 0.0)
            groups[(g, m)] = {"fit": fit, "band": band, "rolling": roll, "n": fit["n"], "keys": {r["k"] for r in rr}}
    return groups


# ------------------------------------------------------------------------------------------------- the cache

def _sig() -> tuple:
    import performance
    path = performance._path()
    try:
        st = os.stat(path)
        return path, st.st_mtime_ns, st.st_size
    except OSError:
        return path, 0, 0


def _posts() -> dict:
    import performance
    with performance._lock:
        return {k: dict(p, snaps=list(p.get("snaps") or [])) for k, p in (performance._load().get("posts") or {}).items()
                if isinstance(p, dict)}


def _compute(sig) -> None:
    t = time.perf_counter()
    try:
        groups = _work(_posts())
    except Exception:       # noqa: BLE001
        groups = None
    with _lock:
        if groups is not None:
            _cache.update(sig=sig, groups=groups, at=time.time(), ms=round((time.perf_counter() - t) * 1000))
        _cache["busy"] = False


def _groups() -> dict:
    """The fits as last worked out. When performance.json has changed since, they're worked out again in the
    background (the caller gets the last ones, or none the very first time): no request ever waits for a fit."""
    try:
        sig = _sig()
    except Exception:       # noqa: BLE001
        return {}
    with _lock:
        groups = _cache["groups"]
        if _cache["sig"] == sig or _cache["busy"]:
            return groups
        _cache["busy"] = True
    threading.Thread(target=_compute, args=(sig,), name="views-estimate", daemon=True).start()
    return groups


def warm_soon(delay: float = 60.0) -> None:
    """Work the fits out once start-up has settled, so Results has estimates when it's first opened."""
    t = threading.Timer(delay, _groups)
    t.daemon, t.name = True, "views-estimate-warm"
    t.start()


def refresh() -> dict:
    """Work everything out again now, waiting for it (tests, and the dev tool's report)."""
    with _lock:
        _cache["busy"] = True
    _compute(_sig())
    with _lock:
        return _cache["groups"]


def reset():
    with _lock:
        _cache.update(sig=None, groups={}, busy=False)


def groups() -> dict:
    """The fits as they are now, for a caller estimating many posts at once (Results)."""
    return _groups()


# ------------------------------------------------------------------------------------------------- what the UI gets

def _range(groups: dict, post: dict, c: float, m: str, v: float, lag: float, rates: tuple) -> Optional[dict]:
    platform = post.get("platform")
    account = post.get("account") or f"?:{platform}"
    got = groups.get((account, m)) or groups.get((platform, m))
    if not got:
        return None
    g = _predict(got["fit"], v, lag, rates)
    lo_off, hi_off = got["band"]
    base = math.log1p(v)
    lo = max(math.expm1(base + g + min(lo_off, 0)), v)
    hi = max(math.expm1(base + g + max(hi_off, 0)), lo)
    mid = min(max(math.expm1(base + g), lo), hi)
    return {"at": m, "hours": c, "low": int(round(lo)), "mid": int(round(mid)), "high": int(round(hi)),
            "n": got["n"], "early": got["n"] < SURE}


def estimate(post: dict, key: str = "", groups: Optional[dict] = None) -> Optional[dict]:
    """{at, hours, low, mid, high, n, early, steps: [{at, low, mid, high}], final, landed} or None.
    at: the check it's guessed at (1h, 3h, 6h, 12h, 1d); steps: the guess at each check the post has had, so the range
    can be seen narrowing; final/landed once the week is done (landed from the rolling check, None when the post is
    older than it covers)."""
    try:
        if not _usable(post):
            return None
        groups = _groups() if groups is None else groups
        if not groups:
            return None
        pts = _points(post)
        steps = []
        for c, m, _w in CHECKS:
            got = _at(pts, c, False)
            if got:
                r = _range(groups, post, c, m, got[0], got[1], got[2])
                if r:
                    steps.append({x: r[x] for x in ("at", "low", "mid", "high")})
        now = current(post)
        if now is None:
            return None
        out = _range(groups, post, now[0], now[1], now[2], now[3], now[4])
        if out is None:
            return None
        out["steps"] = steps
        v7 = final(post)
        out["final"] = int(v7) if v7 is not None else None
        out["landed"] = None
        if v7 is not None and key:
            platform = post.get("platform")
            account = post.get("account") or f"?:{platform}"
            got = groups.get((account, now[1])) or groups.get((platform, now[1])) or {}
            hit = next((x for x in got.get("rolling", []) if x["k"] == key), None)
            if hit:
                out["landed"] = bool(hit["lo"] <= v7 <= hit["hi"])
                out.update(low=int(round(hit["lo"])), mid=int(round(hit["mid"])), high=int(round(hit["hi"])))
        return out
    except Exception:       # noqa: BLE001
        return None


def accuracy(platform: str = "", account: str = "", groups: Optional[dict] = None) -> list:
    """[{platform, at, words, guesses, landed, off, n}] per platform and check (for one account: its own fit's, when
    it has one): of the last ACC_N guesses it would have made at that check (the rolling check), how many 7-day totals
    landed in the range, and the median of how far off the middle guess was, as a share of the real total. A check with
    no rolling check yet is left out."""
    try:
        groups = _groups() if groups is None else groups
    except Exception:       # noqa: BLE001
        return []
    out = []
    for site in ("tiktok", "youtube"):
        if platform and site != platform:
            continue
        if account and not account.endswith(site) and not account.startswith(site + ":"):
            continue
        for _c, m, w in CHECKS:
            got = (groups.get((account, m)) if account else None) or groups.get((site, m))
            last = sorted((got or {}).get("rolling", []), key=lambda x: x["order"])[-ACC_N:]
            if not last:
                continue
            off = [abs(x["mid"] - x["v7"]) / max(x["v7"], 1.0) for x in last]
            out.append({"platform": site, "at": m, "words": w, "guesses": len(last),
                        "landed": sum(1 for x in last if x["lo"] <= x["v7"] <= x["hi"]),
                        "off": round(float(np.median(off)), 3), "n": got["n"]})
    return out


def timing() -> dict:
    with _lock:
        return {"ms": _cache["ms"], "at": _cache["at"], "groups": len(_cache["groups"])}
