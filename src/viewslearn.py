"""
Learning from views (docs/plans/learning-from-views.md §7, §8.3, §8.4, §10; clip-intelligence-primary.md Phase 6).

How your posted Shorts did against your own usual, as samples to learn from, and what can honestly be said about them.

  samples()               one sample per Short with a true 7-day reading: "better than N%" (pct), its label (y, w),
                          and what the moment and its render were: feat, streamer (merged), labels, game, opts, length,
                          where the title came from, its grade
  insights(...)           What's working: at most 3 differences between groups of your posts that hold up (§4.6, §7.3)
  best_times(platform)    When your posts did best, by the hour they went up (§8.4), for Results and scheduled posting

Which readings count (§7, and the primary plan's "What the 6.2 to 6.6 releases change"): only a Short's 7-day
milestone reading, taken inside its window. A late total (read after the window was missed), an older post's one total
from Studio, a TikTok Content report's total and account-day report figures never do, and VOD and Segments uploads are
never samples. So each sample's pct is worked out here from those readings alone, against the same account's earlier
samples (the newest SPAN, at least WARMUP of them): Results' own numbers also use older posts' late totals.

Samples come from the ledger, so a post made before the ledger and linked to a moment in Phase 2 carries that moment's
signals too. performance.json stays the source of truth for whether a post still counts (stopped, gone, forgotten).

Ground rule: nothing here is in the way of finding, keeping, rendering or posting. Everything is worked out when asked,
kept until the ledger or performance.json changes, and an error gives "nothing yet", never an exception.
"""

from __future__ import annotations

import bisect
import json
import os
import sqlite3
import statistics
import threading
import time
import zlib
from datetime import datetime
from typing import Optional

import numpy as np

import ledger

SPAN = 60                   # §7.1: a post is compared with the newest this many of the account's earlier posts
WARMUP = 5                  # ... and needs at least this many: an account's first posts set its usual
MIN_POSTS = 20              # §4.3: insights and best times need this many samples
MIN_GROUP = 8               # §7.3: each side of a split needs this many posts
CLEAR_GROUP = 15            # ... and this many for a "clear pattern"
MIN_GAP = 10                # §7.3: medians this many points apart, or the split isn't shown
CLEAR_P = 0.05              # Holm-corrected p for "clear pattern"
EARLY_P = 0.10              # Holm-corrected p for "early sign" (see _sure)
SHUFFLES = 2000             # §7.3: permutation test
MOSTLY = 0.7                # §4.6 rule 5: this share of the better group one streamer's: "(mostly X's clips)"
MAX_INSIGHTS = 3
SETTING_MIN = 2 * MIN_GROUP     # a streamer needs this many posts on an account before its edit settings are compared
OUT = ("gone", "private", "stopped")

# §8.3: each moment signal's top third against the rest, in plain words (past tense, about the moment)
SIGNALS = (("chat", "chat reacted hard"), ("laugh", "the streamer laughed"), ("scream", "someone screamed"),
           ("cheer", "there was cheering"), ("clipreq", 'chat asked to "clip it"'), ("emotes", "chat sent a wave of emotes"),
           ("audio", "the stream got loud"))
TITLE_WORDS = {"said": "a line said on stream", "viewer": "viewers' own clip title", "chat": "chat's phrase",
               "mood": "a mood line", "yours": "your own words"}
PLATFORM_WORD = {"tiktok": "TikTok", "youtube": "YouTube Shorts"}
FOOTER = ("These are patterns in your own posts, not proof. A clip can do well for reasons Clip Radar can't see (the "
          "sound, the thumbnail, what else was trending), so treat them as hints. They get surer as more posts reach "
          "a week.")
# §4.6 rule 1: never about cause. Checked by the tests on every sentence a template can make.
BANNED = ("gets you", "get you", "makes", "make ", "causes", "cause ", "boost", "secret", "best", "will ", "guarantee")

_lock = threading.Lock()
_cache: dict = {"sig": None, "samples": [], "memo": {}}


# ------------------------------------------------------------------------------------------------- samples

def _perf_posts() -> tuple:
    """(performance.json's posts, a signature that changes when the file does)."""
    import performance
    path = performance._path()
    try:
        st = os.stat(path)
        sig = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        sig = (path, 0, 0)
    with performance._lock:
        posts = dict(performance._load().get("posts") or {})
    return posts, sig


def _ledger_sig() -> Optional[tuple]:
    try:
        import history
        return history._ledger_version()
    except Exception:       # noqa: BLE001
        return None


def label(pct: float) -> tuple:
    """§7.2: (y, w). y = 1 if the post beat its usual; w = 0.5 for an ordinary post up to 1.0 at the top or bottom."""
    return (1.0 if pct > 50 else 0.0), 0.5 + abs(pct - 50) / 100.0


def score_group(rows: list) -> dict:
    """§7.1 on one account: rows of (posted_at, key, views at 7 days). {key: pct} for the posts with at least WARMUP
    earlier ones; each against the newest SPAN of those, ties counting half."""
    out = {}
    rows = sorted(rows)
    for i, (_t, k, v) in enumerate(rows):
        base = sorted(r[2] for r in rows[max(0, i - SPAN):i])
        if len(base) >= WARMUP:
            below, at_most = bisect.bisect_left(base, v), bisect.bisect_right(base, v)
            out[k] = 50.0 * (below + at_most) / len(base)
    return out


def _json(s) -> dict:
    try:
        d = json.loads(s) if s else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _feat(raw) -> Optional[dict]:
    import learning
    if not isinstance(raw, dict) or not raw:
        return None
    return {k: float(raw.get(k) or 0.0) if isinstance(raw.get(k), (int, float)) else 0.0 for k in learning.FEATURES}


def _read(posts: dict) -> list:
    c = ledger._read_conn()
    if c is None:
        return []
    try:
        rows = c.execute(
            "SELECT p.post_id, p.platform, p.account, p.posted_at, p.moment_id, p.version_id, p.streamer, p.length, "
            "p.learn_key, r.views FROM posts p JOIN readings r ON r.post_id = p.post_id AND r.milestone = '7d' "
            "AND r.kind = 'milestone' WHERE p.kind = 'short' AND r.views IS NOT NULL AND p.posted_at IS NOT NULL").fetchall()
        rows = [r for r in rows if r[1] in PLATFORM_WORD and isinstance(posts.get(r[0]), dict)
                and posts[r[0]].get("state") not in OUT]
        mids = sorted({r[4] for r in rows if r[4] is not None})
        vids = sorted({r[5] for r in rows if r[5]})
        moments, labels, versions = {}, {}, {}
        for i in range(0, len(mids), 500):
            part = mids[i:i + 500]
            q = ",".join("?" * len(part))
            sql = (f"SELECT m.moment_id, coalesce(nullif(m.streamer, ''), s.streamer, ''), m.game, m.feat, m.quality "
                   f"FROM moments m LEFT JOIN streams s ON s.stream_id = m.stream_id WHERE m.moment_id IN ({q})")
            try:
                got = c.execute(sql, part).fetchall()
            except sqlite3.OperationalError:     # a ledger from before 6.11.0 (opened read-only): no grade kept
                got = c.execute(sql.replace("m.quality", "NULL"), part).fetchall()
            for mid, who, game, feat, quality in got:
                moments[mid] = (who or "", game or "", feat, quality)
            for mid, lb in c.execute(f"SELECT moment_id, label FROM labels WHERE removed = 0 AND moment_id IN ({q})",
                                     part):
                labels.setdefault(mid, []).append(lb)
        for i in range(0, len(vids), 500):
            part = vids[i:i + 500]
            q = ",".join("?" * len(part))
            for vid, opts, s0, e0 in c.execute(
                    f'SELECT version_id, opts, start, "end" FROM versions WHERE version_id IN ({q})', part):
                versions[vid] = (_json(opts), (e0 - s0) if s0 is not None and e0 is not None and e0 > s0 else None)
        merged = ledger.merged(c)
    finally:
        c.close()
    groups: dict = {}
    for r in rows:
        groups.setdefault(r[2] or f"?:{r[1]}", []).append((float(r[3]), r[0], float(r[9])))
    pct = {}
    for g in groups.values():
        pct.update(score_group(g))
    out = []
    for pid, platform, account, posted_at, mid, vid, pstreamer, plen, lkey, views in rows:
        if pid not in pct:
            continue
        clip = posts[pid].get("clip") if isinstance(posts[pid].get("clip"), dict) else {}
        who, game, feat, quality = moments.get(mid, ("", "", "", None))
        k = ledger.streamer_key(who or pstreamer or clip.get("streamer") or "")
        opts, vlen = versions.get(vid, ({}, None)) if vid else ({}, None)
        if clip.get("payoff"):
            vlen = None             # the version is the cut alone: the post also has what it opened with
        length = vlen if vlen is not None else plen if isinstance(plen, (int, float)) else clip.get("length")
        score = clip.get("score") if isinstance(clip.get("score"), (int, float)) else quality
        y, w = label(pct[pid])
        out.append({"k": pid, "key": lkey or str(clip.get("key") or ""), "moment": mid, "platform": platform,
                    "account": account or f"?:{platform}", "t": float(posted_at), "views": views,
                    "pct": round(pct[pid], 2), "y": y, "w": round(w, 4),
                    "f": _feat(_json(feat) if feat else clip.get("feat")),
                    "streamer": merged.get(k, k), "labels": sorted(labels.get(mid, [])), "game": game,
                    "opts": opts, "length": float(length) if isinstance(length, (int, float)) else None,
                    "title_from": str(clip.get("title_from") or ""), "payoff": clip.get("payoff"),
                    "score": float(score) if isinstance(score, (int, float)) else None})
    out.sort(key=lambda s: (s["t"], s["k"]))
    return out


def samples() -> list:
    """Every sample (see the module's note), oldest first. Worked out again only when the ledger or performance.json
    changes; [] while neither can be read. Callers must not change what comes back."""
    try:
        posts, psig = _perf_posts()
        lsig = _ledger_sig()
        sig = (lsig, psig) if lsig is not None else None
        with _lock:
            if sig is not None and _cache["sig"] == sig:
                return _cache["samples"]
        got = _read(posts)
    except Exception as e:      # noqa: BLE001  views can't be read: nothing to learn from yet
        ledger._failed("views samples", e)
        return []
    with _lock:
        _cache.update(sig=sig, samples=got, memo={})
    return got


def _memo(name: tuple, make):
    """make(), kept with the samples it was worked out from."""
    s = samples()
    with _lock:
        if _cache["samples"] is s and name in _cache["memo"]:
            return _cache["memo"][name]
    got = make(s)
    with _lock:
        if _cache["samples"] is s:
            _cache["memo"][name] = got
    return got


def reset_cache():
    with _lock:
        _cache.update(sig=None, samples=[], memo={})


# ------------------------------------------------------------------------------------------------- certainty (§7.3)

FIRST = 200                 # shuffles tried first ...
PLAINLY = 0.3               # ... and a p this high after them is kept: it can't reach EARLY_P with the rest


def perm_p(a, b, seed: int = 0, shuffles: int = SHUFFLES) -> float:
    """Two-sided permutation test on the difference of medians: the share of shuffles of the two groups' posts whose
    medians are at least as far apart as the real ones (counting the real split, so never 0). Most splits are
    nowhere near a pattern, so FIRST shuffles are tried first and a p plainly above every bar stops there (at
    n = 400 a full test is about 30 ms). A p that's used is always from all the shuffles."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    x = np.concatenate([a, b])
    obs = abs(float(np.median(a)) - float(np.median(b))) - 1e-9
    rng = np.random.default_rng(seed)
    hits = done = 0
    for batch in (min(FIRST, shuffles), shuffles - min(FIRST, shuffles)):
        if batch <= 0:
            break
        sh = rng.permuted(np.tile(x, (batch, 1)), axis=1)
        d = np.abs(np.median(sh[:, :len(a)], axis=1) - np.median(sh[:, len(a):], axis=1))
        hits += int((d >= obs).sum())
        done += batch
        if (1 + hits) / (done + 1) > PLAINLY:
            break
    return float((1 + hits) / (done + 1))


def holm(ps: list) -> list:
    """Holm-adjusted p values, in the same order: the smallest times m, the next times m - 1, ..., never going down."""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    out = [1.0] * m
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i]))
        out[i] = run
    return out


def _sure(adj: float, na: int, nb: int) -> str:
    """§7.3, with both bars after Holm's correction across every split tried at once: "clear" below CLEAR_P with both
    groups CLEAR_GROUP or more, "early" below EARLY_P, else nothing. (The plan's "early: uncorrected p < 0.1" would
    show an early sign on most accounts with no pattern at all once 20 or so splits are tried; §10.4 asks for under
    a quarter, and the corrected bar keeps it under a tenth.)"""
    if adj < CLEAR_P and na >= CLEAR_GROUP and nb >= CLEAR_GROUP:
        return "clear"
    if adj < EARLY_P:
        return "early"
    return ""


def _seed(name: str) -> int:
    return zlib.crc32(name.encode("utf-8"))


def test_splits(splits: list) -> list:
    """Each split {"name", "a": [pct...], "b": [pct...], ...} gains "ma", "mb" (medians), "p", "adj" and "sure". A split
    is tried when both sides have MIN_GROUP posts; Holm's correction runs over every split tried. One whose medians
    are under MIN_GAP apart is never shown, so its test isn't run (its p is 1: that keeps the others' bars as they'd
    be with it tested and failing)."""
    tried = [s for s in splits if len(s["a"]) >= MIN_GROUP and len(s["b"]) >= MIN_GROUP]
    for s in tried:
        s["ma"], s["mb"] = float(statistics.median(s["a"])), float(statistics.median(s["b"]))
        s["p"] = perm_p(s["a"], s["b"], _seed(s["name"])) if abs(s["ma"] - s["mb"]) >= MIN_GAP else 1.0
    for s, adj in zip(tried, holm([s["p"] for s in tried])):
        s["adj"] = adj
        s["sure"] = _sure(adj, len(s["a"]), len(s["b"])) if abs(s["ma"] - s["mb"]) >= MIN_GAP else ""
    return tried


# ------------------------------------------------------------------------------------------------- insights (§8.3)

def _filter(ss: list, account: str = "", platform: str = "", days: int = 0, now: Optional[float] = None) -> list:
    now = now or time.time()
    return [s for s in ss if (not account or s["account"] == account) and (not platform or s["platform"] == platform)
            and (not days or now - s["t"] <= days * 86400)]


def _splits(ss: list) -> list:
    """Every split §8.3 tries, plus Phase 6's from History's analytics panel (label, game, edit settings), as
    {"kind", "name", "a", "b" (sample lists), "text" (a word or two per side)}."""
    out = []

    def add(kind, name, a, b, **kw):
        out.append(dict(kind=kind, name=name, a=a, b=b, **kw))

    with_f = [s for s in ss if s["f"]]
    for key, words in SIGNALS:
        vals = np.array([s["f"][key] for s in with_f]) if with_f else np.zeros(0)
        if len(vals) and vals.max() > 0:
            thr = float(np.quantile(vals, 2 / 3))
            top = [s for s, v in zip(with_f, vals) if v >= thr and v > 0]
            ids = {id(s) for s in top}
            add("signal", f"signal:{key}", top, [s for s in with_f if id(s) not in ids], words=words, key=key)
    with_len = [s for s in ss if s["length"] is not None]
    add("length", "length:30", [s for s in with_len if s["length"] < 30], [s for s in with_len if s["length"] >= 30],
        words="under 30 s", other="longer ones")
    tt = [s for s in with_len if s["platform"] == "tiktok" and s["length"] < 30]
    add("length", "length:20:tiktok", [s for s in tt if s["length"] < 20], [s for s in tt if s["length"] >= 20],
        words="under 20 s", other="20 to 30 s ones", only="tiktok")
    with_title = [s for s in ss if s["title_from"] in TITLE_WORDS]
    for tf, words in TITLE_WORDS.items():
        add("title", f"title:{tf}", [s for s in with_title if s["title_from"] == tf],
            [s for s in with_title if s["title_from"] != tf], words=words, key=tf)
    add("payoff", "payoff", [s for s in ss if s.get("payoff") is True], [s for s in ss if s.get("payoff") is False])
    graded = [s for s in ss if s["score"] is not None]
    add("grade", "grade:80", [s for s in graded if s["score"] >= 80], [s for s in graded if s["score"] < 80])
    named = [s for s in ss if s["streamer"]]
    who = sorted({s["streamer"] for s in named})
    if len(who) > 1:
        for w in who:
            add("streamer", f"streamer:{w}", [s for s in named if s["streamer"] == w],
                [s for s in named if s["streamer"] != w], who=w)
    with_moment = [s for s in ss if s["moment"] is not None]
    for lb in sorted({lb for s in with_moment for lb in s["labels"]}):
        add("label", f"label:{lb}", [s for s in with_moment if lb in s["labels"]],
            [s for s in with_moment if lb not in s["labels"]], words=lb)
    with_game = [s for s in ss if s["game"]]
    games = sorted({s["game"] for s in with_game})
    if len(games) > 1:
        for g in games:
            add("game", f"game:{g}", [s for s in with_game if s["game"] == g],
                [s for s in with_game if s["game"] != g], words=g)
    # edit settings: only within one streamer and one account (§7 "Confounding")
    import history
    by: dict = {}
    for s in named:
        if s["opts"]:
            by.setdefault((s["streamer"], s["account"]), []).append(s)
    for (w, acct), group in sorted(by.items()):
        if len(group) < SETTING_MIN:
            continue
        for key, (title, words) in history.EDIT_SETTINGS.items():
            vals: dict = {}
            for s in group:
                v = s["opts"].get(key)
                if v is None or isinstance(v, (list, dict)):
                    continue
                vals.setdefault(words.get(str(v)) or str(v).replace("_", " ").capitalize(), []).append(s)
            if len(vals) < 2:
                continue
            for opt, have in sorted(vals.items()):
                rest = [s for o, xs in vals.items() if o != opt for s in xs]
                add("setting", f"setting:{w}:{acct}:{key}:{opt}", have, rest, who=w, account=acct, title=title,
                    words=opt)
    return out


def _sentence(sp: dict, better: bool, account_names: dict) -> str:
    did = "did better" if better else "did worse"
    k = sp["kind"]
    if k == "signal":
        return f"Clips where {sp['words']} {did} than the rest."
    if k == "length":
        return f"Clips {sp['words']} {did} than {sp['other']}."
    if k == "title":
        return f"Titles from {sp['words']} {did} than other titles."
    if k == "payoff":
        return f"Clips that opened with the payoff {did} than clips that played from their start."
    if k == "grade":
        return f"Clips Clip Radar graded 80 or more {did} than lower-graded ones."
    if k == "streamer":
        return f"{sp['who']}'s clips {did} than your other clips."
    if k == "label":
        return f"{sp['words']} moments {did} than the rest."
    if k == "game":
        return f"Clips from {sp['words']} {did} than clips from other games."
    name = account_names.get(sp["account"]) or ""
    on = f" on {name}" if name else ""
    return f"For {sp['who']}'s clips{on}, {sp['title'].lower()} {sp['words']} {did} than the other choices."


def _detail(ma: float, mb: float, na: int, nb: int) -> str:
    return (f"Usually better than {round(ma)}% of your posts, against {round(mb)}% for the rest · "
            f"{na} and {nb} posts")


def _mostly(group: list) -> str:
    """§4.6 rule 5: the streamer most of a group's posts are of, when that's MOSTLY or more of them."""
    names = [s["streamer"] for s in group if s["streamer"]]
    if not names:
        return ""
    top = max(set(names), key=names.count)
    return top if names.count(top) >= MOSTLY * len(group) else ""


def _platform_only(sp: dict) -> str:
    """§4.6 rule 6: the one platform a pattern holds on, when the posts are from both and it holds on just one."""
    if sp.get("only"):
        return sp["only"]
    sides = {}
    for plat in PLATFORM_WORD:
        a = [s["pct"] for s in sp["a"] if s["platform"] == plat]
        b = [s["pct"] for s in sp["b"] if s["platform"] == plat]
        if len(a) < MIN_GROUP or len(b) < MIN_GROUP:
            return ""
        sides[plat] = statistics.median(a) - statistics.median(b)
    want = 1 if sp["ma"] > sp["mb"] else -1
    holds = [p for p, d in sides.items() if d * want >= MIN_GAP]
    return holds[0] if len(holds) == 1 else ""


def _account_names() -> dict:
    try:
        import performance
        with performance._lock:
            acc = dict(performance._load().get("accounts") or {})
        return {k: (v or {}).get("name") or "" for k, v in acc.items()}
    except Exception:       # noqa: BLE001
        return {}


def insights(account: str = "", platform: str = "", days: int = 90, now: Optional[float] = None) -> dict:
    """What's working (§4.1, §4.6, §8.3) for Results' filters: {"status": "not_enough" | "ok", "posts": n, "min",
    "items": [at most 3, clearest first], "footer"}. Each item: {"kind", "text", "detail", "sure": "early" | "clear",
    "a": {"pct", "n"}, "b": {"pct", "n"}, "platform", "mostly"}. "a" is the group the sentence is about."""
    def make(ss):
        mine = _filter(ss, account, platform, days, now)
        out = {"status": "not_enough", "posts": len(mine), "min": MIN_POSTS, "items": [], "footer": FOOTER}
        if len(mine) < MIN_POSTS:
            return out
        out["status"] = "ok"
        tried = [{**sp, "a_s": sp["a"], "b_s": sp["b"], "a": [s["pct"] for s in sp["a"]],
                  "b": [s["pct"] for s in sp["b"]]} for sp in _splits(mine)]
        shown = [sp for sp in test_splits(tried) if sp["sure"]]
        shown.sort(key=lambda sp: (sp["sure"] != "clear", sp["adj"], -abs(sp["ma"] - sp["mb"]), sp["name"]))
        names = _account_names()
        for sp in shown[:MAX_INSIGHTS]:
            better = sp["ma"] > sp["mb"]
            view = dict(sp, a=sp["a_s"], b=sp["b_s"])
            plat = "" if platform else _platform_only(view)      # with a platform picked, it goes without saying
            mostly = "" if sp["kind"] in ("streamer", "setting") else _mostly(sp["a_s"] if better else sp["b_s"])
            text = _sentence(sp, better, names)
            if plat:
                text = text[:-1] + f" on {PLATFORM_WORD[plat]}."
            if mostly:
                text = text[:-1] + f" (mostly {mostly}'s clips)."
            out["items"].append({"kind": sp["kind"], "key": sp["name"], "text": text,
                                 "detail": _detail(sp["ma"], sp["mb"], len(sp["a"]), len(sp["b"])),
                                 "sure": sp["sure"], "a": {"pct": round(sp["ma"]), "n": len(sp["a"])},
                                 "b": {"pct": round(sp["mb"]), "n": len(sp["b"])}, "platform": plat,
                                 "mostly": mostly, "better": better})
        return out
    try:
        return _memo(("insights", account, platform, int(days or 0), None if now is None else int(now // 3600)), make)
    except Exception as e:      # noqa: BLE001
        ledger._failed("views insights", e)
        return {"status": "not_enough", "posts": 0, "min": MIN_POSTS, "items": [], "footer": FOOTER}


# ------------------------------------------------------------------------------------------------- best times (§8.4)

WINDOW = 3
MAX_WINDOWS = 3


def _tz() -> str:
    try:
        return datetime.now().astimezone().tzname() or ""
    except Exception:       # noqa: BLE001
        return ""


def _hour(t: float) -> int:
    return datetime.fromtimestamp(t).hour


def best_times(platform: str, account: Optional[str] = None) -> dict:
    """When this account's posts (all accounts on the platform, without one) did best, in the PC's local time.
    {"basis": "yours" | "not_enough", "n", "windows": [{"start", "end" (exclusive, can wrap midnight), "pct", "n",
    "sure"}] best first and at most 3, "hours": 24 x {"hour", "pct" (smoothed over the hour either side) | None, "n"},
    "tz"}. A window is WINDOW hours against all the others, under §7.3's rules; "not_enough" below MIN_POSTS posts or
    when no window passes the early-sign bar, and then windows is empty."""
    def make(ss):
        mine = [s for s in ss if s["platform"] == platform and (not account or s["account"] == account)]
        by_h: dict = {h: [] for h in range(24)}
        for s in mine:
            by_h[_hour(s["t"])].append(s["pct"])
        hours = []
        for h in range(24):
            near = by_h[(h - 1) % 24] + by_h[h] + by_h[(h + 1) % 24]
            hours.append({"hour": h, "n": len(by_h[h]),
                          "pct": round(statistics.median(near)) if by_h[h] else None})
        out = {"basis": "not_enough", "n": len(mine), "windows": [], "hours": hours, "tz": _tz()}
        if len(mine) < MIN_POSTS:
            return out
        splits = []
        for h in range(24):
            inside = {(h + i) % 24 for i in range(WINDOW)}
            splits.append({"name": f"hours:{platform}:{h}", "start": h,
                           "a": [p for x in inside for p in by_h[x]],
                           "b": [p for x in range(24) if x not in inside for p in by_h[x]]})
        good = [sp for sp in test_splits(splits) if sp["sure"] and sp["ma"] > sp["mb"]]
        good.sort(key=lambda sp: (sp["sure"] != "clear", -sp["ma"], sp["start"]))
        taken: set = set()
        for sp in good:
            span = {(sp["start"] + i) % 24 for i in range(WINDOW)}
            if span & taken:
                continue
            taken |= span
            out["windows"].append({"start": sp["start"], "end": (sp["start"] + WINDOW) % 24, "pct": round(sp["ma"]),
                                   "n": len(sp["a"]), "sure": sp["sure"]})
            if len(out["windows"]) >= MAX_WINDOWS:
                break
        if out["windows"]:
            out["basis"] = "yours"
        return out
    if platform not in PLATFORM_WORD:
        return {"basis": "not_enough", "n": 0, "windows": [], "hours": [{"hour": h, "pct": None, "n": 0}
                                                                         for h in range(24)], "tz": _tz()}
    try:
        return _memo(("best_times", platform, account or ""), make)
    except Exception as e:      # noqa: BLE001
        ledger._failed("views best times", e)
        return {"basis": "not_enough", "n": 0, "windows": [], "hours": [{"hour": h, "pct": None, "n": 0}
                                                                         for h in range(24)], "tz": _tz()}


def best_times_kept(platform: str, account: Optional[str] = None) -> Optional[dict]:
    """best_times' last answer if it's still kept (None if it was never worked out or the samples changed since), with
    no reading and no tests: the Schedule screen's answer while a clip renders."""
    with _lock:
        return _cache["memo"].get(("best_times", platform, account or ""))


def concordance(pred: list, truth: list) -> tuple:
    """(share of pairs with different truth where the higher prediction had the higher truth, ties in prediction
    counting half; number of such pairs). §8.1's self-check and eval_views' headline."""
    good = 0.0
    pairs = 0
    n = len(pred)
    for i in range(n):
        for j in range(i + 1, n):
            if truth[i] == truth[j]:
                continue
            pairs += 1
            d = (pred[i] - pred[j]) * (truth[i] - truth[j])
            good += 1.0 if d > 0 else 0.5 if d == 0 else 0.0
    return (good / pairs if pairs else 0.5), pairs

