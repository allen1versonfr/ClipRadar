"""
Learns what you like, per streamer.

Every time you keep, skip or post a suggested clip, Clip Radar remembers what
that moment's signals looked like (chat surge, loudness, laughter, screams,
cheering, speech, length, "clip it" requests, how far into the stream). Once
there are enough decisions it fits a small logistic model per streamer and
nudges the ranking: if you always keep the moments where the streamer laughs
and skip the loud-but-empty ones, laughter moves up and loudness moves down.

Stored in learning.json in Clip Radar's data folder. Nothing leaves the PC.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Optional

import numpy as np

import paths
import persist

FEATURES = ("chat", "audio", "laugh", "scream", "cheer", "speech", "length", "clipreq", "pos", "emotes")
MAX_SAMPLES = 600
MIN_DECISIONS = 8          # before this many keeps + skips, ranking isn't changed
FULL_TRUST = 40            # decisions needed for the full effect
MAX_SHIFT = 2.5            # most a clip can move, in score points (strong moments score 3 to 8)
ALL = "_all"               # every streamer together, used until one streamer has enough
# learning from views (learning-from-views.md §8.1; clip-intelligence-primary.md Phase 6): a second model, fitted on how
# your posts did against your own usual (viewslearn.samples), blended with the first and capped with it
VIEWS_MIN = 20             # samples with a moment's signals before views move anything
VIEWS_FULL = 100           # ... and for the full effect
VIEWS_LAM = 3.0            # stronger smoothing than keeps and skips: "beat your usual" is a noisier label
VIEWS_GATE = 0.55          # the self-check: concordance on the newest posts needed to be used at all
VIEWS_NEWEST = 8           # ... checked on the newest quarter of the posts, at least this many
VMAX = {"off": 0.0, "little": 1.5, "more": 2.5}     # Settings › Views › Use views when ranking clips

_lock = threading.RLock()     # re-entrant: summary() asks trim_offsets() while holding it
_cache: dict = {}


def _path() -> str:
    return os.path.join(str(paths.DATA_DIR), "learning.json")


def _load() -> dict:
    if _cache.get("data") is not None:
        return _cache["data"]
    data = {"enabled": True, "profiles": {}}
    got = persist.read_kept(_path(), "What Clip Radar learned (learning.json)")
    if isinstance(got, dict):
        data.update(got)
    _cache["data"] = data
    return data


def _save(data: dict):
    """Atomic and flushed to disk (persist.write_json), with a backup copy beside it (6.0.0, audit items 1 and 7)."""
    try:
        os.makedirs(os.path.dirname(_path()), exist_ok=True)
        persist.write_kept(_path(), data)
    except (OSError, RuntimeError):
        pass


def set_enabled(on: bool):
    with _lock:
        d = _load()
        d["enabled"] = bool(on)
        _save(d)


def _name(streamer: str) -> str:
    return (streamer or "").strip().lower() or "unknown"


def record(streamer: str, key: str, feat: Optional[dict], action: str):
    """action: keep | skip | post | undo (forget the decision for this clip)."""
    if not feat or not key:
        return
    with _lock:
        d = _load()
        for prof in {_name(streamer), ALL}:
            p = d["profiles"].setdefault(prof, {"samples": [], "updated": 0})
            p["samples"] = [s for s in p["samples"] if s.get("k") != key]
            if action in ("keep", "skip", "post"):
                y = 0.0 if action == "skip" else 1.0
                w = 2.0 if action == "post" else 1.0
                p["samples"].append({"k": key, "f": {k: float(feat.get(k, 0.0)) for k in FEATURES},
                                     "y": y, "w": w, "t": time.time()})
                p["samples"] = p["samples"][-MAX_SAMPLES:]
            p["updated"] = time.time()
            p.pop("model", None)
        _save(d)


def _taste(samples: list) -> list:
    """The decisions that say what you like: all but skips for a NOT_TASTE reason."""
    return [s for s in samples if s.get("why") not in NOT_TASTE]


def _fit(samples: list, lam: float = 1.0) -> Optional[dict]:
    """A small L2 logistic regression. lam: smoothing; 1.0 keeps a handful of decisions from swinging things wildly."""
    ys = np.array([s["y"] for s in samples], dtype=np.float64)
    if len(samples) < MIN_DECISIONS or ys.sum() < 2 or (1 - ys).sum() < 2:
        return None
    X = np.array([[s["f"].get(k, 0.0) for k in FEATURES] for s in samples], dtype=np.float64)
    sw = np.array([s.get("w", 1.0) for s in samples], dtype=np.float64)
    mu, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd < 1e-6] = 1.0
    Z = (X - mu) / sd
    w = np.zeros(Z.shape[1])
    b = 0.0
    lr = 0.5
    for _ in range(300):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        g = (p - ys) * sw
        gw = Z.T @ g / sw.sum() + lam * w / len(ys)
        gb = g.sum() / sw.sum()
        w -= lr * gw
        b -= lr * gb
    return {"w": w.tolist(), "b": float(b), "mu": mu.tolist(), "sd": sd.tolist(), "n": len(samples),
            "keep_rate": float(ys.mean())}


def _model(streamer: str) -> tuple:
    """(model, profile name actually used) or (None, '')."""
    d = _load()
    for prof in (_name(streamer), ALL):
        p = d["profiles"].get(prof)
        if not p:
            continue
        if "model" not in p:
            p["model"] = _fit(_taste(p["samples"]))
        if p["model"]:
            return p["model"], prof
    return None, ""


def _prob(m: dict, X: np.ndarray) -> np.ndarray:
    z = ((X - np.array(m["mu"])) / np.array(m["sd"])) @ np.array(m["w"]) + m["b"]
    return 1 / (1 + np.exp(-z))


def adjuster(streamer: str):
    """A function features -> score shifts for pick_clips, or None while there's nothing learned.
    Phase 6: keep_shift (unchanged) + views_shift, clamped to ±MAX_SHIFT together, so a moment never moves further
    than keeps and skips alone could move it. Views off or not trusted: exactly the keep/skip shifts."""
    with _lock:
        m, prof = _model(streamer) if _load().get("enabled", True) else (None, "")
    v = _views_use(fresh=False)        # a keep refreshes live sessions' adjusters: this never waits on views
    if not m and not v:
        return None
    trust = min(1.0, m["n"] / FULL_TRUST) * (1.0 if prof != ALL else 0.6) if m else 0.0

    def adjust(feats: list) -> list:
        X = np.array([[f.get(k, 0.0) for k in FEATURES] for f in feats], dtype=np.float64)
        keep = np.zeros(len(feats))
        if m:
            # centre on this streamer's usual keep rate, so learning reorders rather than inflates
            base = min(0.9, max(0.1, m["keep_rate"]))
            keep = [trust * MAX_SHIFT * math.tanh(2.2 * (pi - base)) for pi in _prob(m, X)]
        if not v:
            return [round(float(k), 3) for k in keep]
        # centred on 0.5: "beat your usual" is true for half the posts by construction
        views = [v["trust"] * v["vmax"] * math.tanh(2.2 * (pi - 0.5)) for pi in _prob(v["model"], X)]
        return [round(float(max(-MAX_SHIFT, min(MAX_SHIFT, k + w))), 3) for k, w in zip(keep, views)]
    return adjust


# ------------------------------------------------------------------------------------------------- the views model

_vlock = threading.Lock()
_vcache: dict = {"samples": None, "state": None, "use": None, "busy": False}


def views_setting() -> str:
    """Settings › Views › Use views when ranking clips: off | little | more (kept in performance.json)."""
    try:
        import performance
        return performance.use_setting()
    except Exception:       # noqa: BLE001
        return "off"


def _views_fit(samples: list) -> dict:
    """The views model and its self-check (§8.1), from samples with a moment's signals. The check: fitted on the older
    posts, it ranks the newest quarter (at least VIEWS_NEWEST); concordance is the share of pairs of those where the
    one it put higher did better against your usual. Below VIEWS_GATE it isn't used: that stops a model that learned
    noise from moving anything."""
    import viewslearn
    data = sorted((s for s in samples if s.get("f")), key=lambda s: (s["t"], s["k"]))
    n = len(data)
    st = {"posts": n, "needed": max(0, VIEWS_MIN - n), "model": None, "check": None, "passed": False}
    if n < VIEWS_MIN:
        return st
    k = max(VIEWS_NEWEST, math.ceil(n / 4))
    train, test = data[:-k], data[-k:]
    older = _fit(train, VIEWS_LAM)
    if older:
        X = np.array([[s["f"].get(f, 0.0) for f in FEATURES] for s in test], dtype=np.float64)
        conc, pairs = viewslearn.concordance([float(p) for p in _prob(older, X)], [s["pct"] for s in test])
        st["check"] = {"pairs": pairs, "concordance": round(conc, 3), "newest": k}
        st["passed"] = conc >= VIEWS_GATE
    else:
        st["check"] = {"pairs": 0, "concordance": None, "newest": k}
    st["model"] = _fit(data, VIEWS_LAM)
    st["passed"] = bool(st["passed"] and st["model"])
    return st


def views_state(compute: bool = True) -> Optional[dict]:
    """The views model's state (_views_fit), worked out again only when the samples change. compute=False: what's
    known already, or None (for keeping a clip and the review screen, which mustn't wait on it)."""
    if not compute:
        with _vlock:
            return _vcache["state"]
    import viewslearn
    use = views_setting()
    ss = viewslearn.samples()
    with _vlock:
        _vcache["use"] = use
        if _vcache["samples"] is ss and _vcache["state"] is not None:
            return _vcache["state"]
    st = _views_fit(ss)
    with _vlock:
        _vcache.update(samples=ss, state=st)
    return st


def note_use(use: str):
    """Use views when ranking clips was changed (performance.set_use): the next adjuster follows it at once."""
    with _vlock:
        _vcache["use"] = use


def _refresh_views():
    """Work the views model out again in the background (below normal priority), once at a time. It's quick when
    nothing changed: the samples are kept until the ledger or performance.json is written."""
    with _vlock:
        if _vcache["busy"]:
            return
        _vcache["busy"] = True

    def run():
        try:
            import ledger
            ledger._below_normal()
            views_state()
        except Exception:       # noqa: BLE001
            pass
        finally:
            with _vlock:
                _vcache["busy"] = False
    threading.Thread(target=run, name="views-learn", daemon=True).start()


def _views_use(fresh: bool = True) -> Optional[dict]:
    """{"model", "trust", "vmax"} when views move rankings, else None. Never raises. fresh=False: from what's known
    already (nothing is read or fitted; a refresh is started in the background), so ranking never waits on it."""
    try:
        if fresh:
            use = views_setting()
            st = views_state() if VMAX.get(use, 0.0) > 0 else None
        else:
            with _vlock:
                use, st = _vcache["use"], _vcache["state"]
            _refresh_views()
    except Exception:       # noqa: BLE001  views can't be read: ranking is the keeps and skips alone
        return None
    if VMAX.get(use or "off", 0.0) <= 0 or not st or not st["passed"] or st["posts"] < VIEWS_MIN:
        return None
    return {"model": st["model"], "trust": min(1.0, st["posts"] / VIEWS_FULL), "vmax": VMAX[use]}


def views_summary(compute: bool = True) -> Optional[dict]:
    """{"status": off | not_enough | failed_check | on, "use", "posts", "needed", "trust", "check", "min", "full"}:
    the Ranking uses views tile, and the views line in What it learned. None when compute=False and nothing's known
    (then nothing is read: the review screen asks this way)."""
    if compute:
        use = views_setting()
    else:
        with _vlock:
            use = _vcache["use"] or "off"
    try:
        st = views_state(compute)
    except Exception:       # noqa: BLE001
        st = {"posts": 0, "needed": VIEWS_MIN, "model": None, "check": None, "passed": False}
    if st is None:
        return None
    trust = min(1.0, st["posts"] / VIEWS_FULL) if st["passed"] and st["posts"] >= VIEWS_MIN else 0.0
    status = ("off" if VMAX.get(use, 0.0) <= 0 else "not_enough" if st["posts"] < VIEWS_MIN
              else "failed_check" if not st["passed"] else "on")
    return {"status": status, "use": use, "posts": st["posts"], "needed": st["needed"],
            "trust": round(trust if status == "on" else 0.0, 2), "check": st["check"], "min": VIEWS_MIN,
            "full": VIEWS_FULL}


def _views_explain() -> dict:
    """§8.1's views block for What it learned."""
    v = views_summary() or {}
    st = views_state(False) or {}
    learned = []
    m = st.get("model")
    if m and v.get("status") == "on":       # what it learned is only said while it moves anything
        top = max((abs(w) for w in m["w"]), default=0.0) or 1.0
        for k, w in sorted(zip(FEATURES, m["w"]), key=lambda kw: -abs(kw[1])):
            rel = abs(w) / top
            if rel < 0.15:
                continue
            learned.append({"key": k, "label": LABELS[k], "direction": "up" if w > 0 else "down",
                            "strength": "strongly" if rel > 0.66 else "clearly" if rel > 0.33 else "slightly"})
    chk = v.get("check") or {}
    conc = chk.get("concordance")
    pct = f"{round(conc * 100)}%" if conc is not None else "half"
    status = v.get("status", "not_enough")
    if status == "off":
        text = ("Use views when ranking clips is Off (Settings › Views), so ranking ignores them. They're still "
                "collected and shown in Results.")
    elif status == "not_enough":
        text = (f"Views start counting once {VIEWS_MIN} posts have a week of views and the moment's signals "
                f"({v.get('posts', 0)} so far).")
    elif status == "failed_check":
        text = (f"Views didn't help predict which of your newest posts did better ({pct} of pairs, a coin toss is "
                "50%), so ranking doesn't use them yet. It checks again as more posts reach a week.")
    else:
        text = (f"At {round(v['trust'] * 100)}% of its full effect; full at {VIEWS_FULL} posts. Checked on your "
                f"{chk.get('newest')} newest posts: it put the better-viewed one first in {pct} of pairs (a coin "
                "toss is 50%).")
    return {"status": status, "use": v.get("use", "off"), "posts": v.get("posts", 0), "needed": v.get("needed", 0),
            "trust": v.get("trust", 0.0), "check": chk or None, "learned": learned if status != "not_enough" else [],
            "text": text}


REASONS = {"boring": "Not interesting", "cut": "Bad start or end", "context": "Needs context",
           "duplicate": "Same as another clip", "noise": "Just a loud noise", "other": "Something else"}
# 6.14.0: these say nothing against the kind of moment it was (it was cut badly, or you had it already), so a skip for
# one of them isn't learned from. It still counts as a skip everywhere else.
NOT_TASTE = ("cut", "duplicate")
TRIM_MIN = 5          # trims needed before clips start shifting
TRIM_MAX_SHIFT = 6.0  # seconds


def _stats(p: dict) -> dict:
    return p.setdefault("stats", {"reasons": {}, "added": 0, "trims": []})


def record_reason(streamer: str, reason: str, key: str = "", was: str = ""):
    """Why you skipped a clip (optional, from the buttons after Skip). key: the clip's moment (6.14.0), so a skip for a
    NOT_TASTE reason is left out of what's learned. was: the reason it had, when you change your mind."""
    if reason not in REASONS or reason == was:
        return
    with _lock:
        d = _load()
        for prof in {_name(streamer), ALL}:
            st = _stats(d["profiles"].setdefault(prof, {"samples": [], "updated": 0}))
            st["reasons"][reason] = st["reasons"].get(reason, 0) + 1
            if st["reasons"].get(was):
                st["reasons"][was] -= 1
                if not st["reasons"][was]:
                    del st["reasons"][was]
            p = d["profiles"][prof]
            for s in p["samples"]:
                if key and s.get("k") == key and s["y"] == 0:
                    s["why"] = reason
                    p.pop("model", None)
        _save(d)


def record_added(streamer: str):
    """You made a clip by hand: a moment the finder missed."""
    with _lock:
        d = _load()
        for prof in {_name(streamer), ALL}:
            st = _stats(d["profiles"].setdefault(prof, {"samples": [], "updated": 0}))
            st["added"] = st.get("added", 0) + 1
        _save(d)


def record_trim(streamer: str, key: str, d_start: float, d_end: float):
    """How far you moved a clip's start and end before keeping it (negative = earlier)."""
    if abs(d_start) > 60 or abs(d_end) > 60:
        return
    with _lock:
        d = _load()
        for prof in {_name(streamer), ALL}:
            st = _stats(d["profiles"].setdefault(prof, {"samples": [], "updated": 0}))
            st["trims"] = [t for t in st.get("trims", []) if t.get("k") != key][-59:]
            st["trims"].append({"k": key, "s": round(float(d_start), 2), "e": round(float(d_end), 2)})
        _save(d)


def trim_offsets(streamer: str) -> dict:
    """The start/end shift learned from your trims ({start, end, n}); zero until there are enough."""
    with _lock:
        d = _load()
        if not d.get("enabled", True):
            return {"start": 0.0, "end": 0.0, "n": 0}
        p = d["profiles"].get(_name(streamer)) or {}
        tr = (p.get("stats") or {}).get("trims", [])[-30:]
    if len(tr) < TRIM_MIN:
        return {"start": 0.0, "end": 0.0, "n": len(tr)}
    ms = float(np.median([t["s"] for t in tr]))
    me = float(np.median([t["e"] for t in tr]))
    clip = lambda v: 0.0 if abs(v) < 0.5 else max(-TRIM_MAX_SHIFT, min(TRIM_MAX_SHIFT, round(v, 1)))  # noqa: E731
    return {"start": clip(ms), "end": clip(me), "n": len(tr)}


def describe(streamer: str) -> dict:
    """For the UI: is ranking tuned for this streamer, and from how many decisions."""
    with _lock:
        d = _load()
        on = bool(d.get("enabled", True))
        p = d["profiles"].get(_name(streamer)) or {}
        n = len(p.get("samples", []))
        m, prof = _model(streamer) if on else (None, "")
    return {"enabled": on, "streamer": _name(streamer) if streamer else "", "decisions": n,
            "active": bool(m), "using": "this streamer" if prof and prof != ALL else ("all your picks" if prof else ""),
            "needed": max(0, MIN_DECISIONS - n), "trim": trim_offsets(streamer), "views": views_summary(False)}


def summary() -> dict:
    with _lock:
        d = _load()
        profs = []
        for name, p in d["profiles"].items():
            if name == ALL:
                continue
            s = p.get("samples", [])
            st = p.get("stats") or {}
            kept = int(sum(1 for x in s if x["y"] > 0))
            reasons = sorted((st.get("reasons") or {}).items(), key=lambda kv: -kv[1])[:3]
            profs.append({"streamer": name, "decisions": len(s), "kept": kept,
                          "posted": int(sum(1 for x in s if x.get("w", 1) > 1)),
                          "accept": round(100 * kept / len(s)) if s else None,
                          "added": int(st.get("added", 0)), "trim": trim_offsets(name),
                          "reasons": [{"key": k, "label": REASONS.get(k, k), "n": v} for k, v in reasons],
                          "updated": p.get("updated", 0)})
        profs.sort(key=lambda x: -x["updated"])
        total = len(d["profiles"].get(ALL, {}).get("samples", []))
        return {"enabled": bool(d.get("enabled", True)), "profiles": profs, "total": total,
                "min_decisions": MIN_DECISIONS}


LABELS = {"chat": "Chat reaction", "audio": "Loudness", "laugh": "Laughter", "scream": "Screaming",
          "cheer": "Cheering", "speech": "Talking", "length": "Clip length", "clipreq": '"Clip it" in chat',
          "pos": "How far into the stream", "emotes": "Emote reactions"}
# what every clip is scored on before anything is learned (analysis.score_signals, detect.py)
RULES = [
    "Chat reacting harder than usual for this stream (bots, commands, sub notices, raids, one person "
    "spamming, copypasta and F-spam count little or nothing)",
    "The stream getting louder than the last few minutes",
    "Laughter, screaming and cheering, when the sound detector is installed",
    "Chat speeding up suddenly, emote waves, and \"clip it\" requests",
    "A sudden reaction right after a quiet stretch counts a bit more; a lone loud noise nobody reacted to counts less",
    "Gunfire and explosions in the game count for less: the game being loud isn't the streamer reacting "
    "(when the sound detector is installed)",
    "A small stream's chat (a few messages a minute) counts for up to half, and laughter and screams for a bit "
    "more; without chat they count a quarter more",
    "A quiet moment doesn't pull down one that chat or the sound detector reacted to",
    "IRL / Just Chatting: a long loud stretch nobody laughed or screamed in (a busy street, a club, wind) counts "
    "for less",
    "The stream type you choose (Gaming, Just chatting, ...) sets how much each of these counts",
]


def explain(streamer: str) -> dict:
    """Settings › Clip ranking › What it learned: the stored decisions (facts), how kept and skipped
    clips differed (facts), what the fitted model shifts (learned), and the fixed rules (built in)."""
    with _lock:
        d = _load()
        on = bool(d.get("enabled", True))
        name = _name(streamer)
        p = d["profiles"].get(name) or {}
        samples = list(p.get("samples", []))
        st = dict(p.get("stats") or {})
        m, prof = _model(streamer) if on else (None, "")
    kept = [x for x in samples if x["y"] > 0]
    skipped = [x for x in samples if x["y"] <= 0]
    facts = {"decisions": len(samples), "kept": len(kept), "skipped": len(skipped),
             "posted": sum(1 for x in kept if x.get("w", 1) > 1), "added": int(st.get("added", 0)),
             "reasons": [{"label": REASONS.get(k, k), "n": v}
                         for k, v in sorted((st.get("reasons") or {}).items(), key=lambda kv: -kv[1])],
             "trim": trim_offsets(streamer),
             "first": min((x.get("t", 0) for x in samples), default=0), "updated": p.get("updated", 0)}
    compare = []
    if kept and skipped:
        for k in FEATURES:
            a = float(np.mean([x["f"].get(k, 0.0) for x in kept]))
            b = float(np.mean([x["f"].get(k, 0.0) for x in skipped]))
            spread = float(np.std([x["f"].get(k, 0.0) for x in samples])) or 1.0
            diff = (a - b) / spread
            compare.append({"key": k, "label": LABELS[k], "kept": round(a, 2), "skipped": round(b, 2),
                            "says": "higher in clips you kept" if diff > 0.3 else
                                    "lower in clips you kept" if diff < -0.3 else "about the same"})
    learned = []
    trust = 0.0
    if m:
        trust = min(1.0, m["n"] / FULL_TRUST) * (1.0 if prof != ALL else 0.6)
        top = max((abs(w) for w in m["w"]), default=0.0) or 1.0
        for k, w in sorted(zip(FEATURES, m["w"]), key=lambda kw: -abs(kw[1])):
            rel = abs(w) / top
            if rel < 0.15:
                continue
            learned.append({"key": k, "label": LABELS[k], "direction": "up" if w > 0 else "down",
                            "strength": "strongly" if rel > 0.66 else "clearly" if rel > 0.33 else "slightly"})
    need_keep = max(0, 2 - len(kept))
    need_skip = max(0, 2 - len(skipped))
    need = max(0, MIN_DECISIONS - len(samples))
    if not on:
        status, text = "off", "Learning is switched off. Clips are ranked by the fixed rules only."
    elif m and prof != ALL:
        status, text = "tuned", (f"Ranking for {name} is adjusted from {m['n']} of your decisions "
                                 f"({round(trust * 100)}% of the full effect; full at {FULL_TRUST}).")
    elif m:
        status, text = "using_all", ("Not enough decisions for this streamer yet, so ranking uses what you picked "
                                     f"across all streamers, at reduced strength ({round(trust * 100)}%).")
    else:
        bits = []
        if need:
            bits.append(f"{need} more decision{'s' if need != 1 else ''}")
        if need_keep:
            bits.append(f"{need_keep} more kept clip{'s' if need_keep != 1 else ''}")
        if need_skip:
            bits.append(f"{need_skip} more skipped clip{'s' if need_skip != 1 else ''}")
        status, text = "not_enough", ("Not enough data yet: ranking isn't changed. Needs "
                                      + (", ".join(bits) or "a mix of keeps and skips") + ".")
    return {"streamer": name if streamer else "", "status": status, "status_text": text, "facts": facts,
            "compare": compare, "learned": learned, "trust": round(trust, 2), "rules": RULES,
            "views": _views_explain(),
            "method": ("A small statistical model (logistic regression) worked out on this PC from your keeps "
                       "and skips. It isn't an AI and nothing is sent anywhere. It can only move a clip up or down "
                       f"by up to {MAX_SHIFT:g} points; it never adds or removes moments. Views: a second model of "
                       "the same kind, fitted on how your posts did against your own usual. It only counts once it "
                       "beats a coin toss on your newest posts, and together with the first it can't move a clip more "
                       f"than {MAX_SHIFT:g} points.")}


def forget(streamer: str = ""):
    """Forget one streamer (or everything when streamer is empty)."""
    with _lock:
        d = _load()
        if not streamer:
            d["profiles"] = {}
        else:
            name = _name(streamer)
            gone = {s["k"] for s in d["profiles"].pop(name, {}).get("samples", [])}
            allp = d["profiles"].get(ALL)
            if allp:
                allp["samples"] = [s for s in allp["samples"] if s["k"] not in gone]
                allp.pop("model", None)
        _save(d)
