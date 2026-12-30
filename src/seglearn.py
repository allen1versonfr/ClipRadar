"""
Suggest segments learns from your segments (5.22.0).

Every segment you make in Segments, or send there from Suggest segments and fix (moved edges, joined parts, a name you
typed), is how you'd have split that stream. Two things are learned from them:

  - Where parts change. At each edge of your segments, what Suggest segments sees there (the picture switching to
    something new, the topic, a pause, a new game: segfind.FEATS) is a place that should be cut; inside your segments,
    every half minute, a place that shouldn't. A small logistic model is fitted to those, starting from segfind.PRIOR
    and moving away from it only as far as your segments show (so a handful of them nudges it, dozens steer it).
  - What parts are called. A segment you named ("plays Valorant", "scrolls TikTok") is kept as a few of
    its frames (segscan.signature). A part found later that looks like it takes that name.

Only segments at least segfind.MINE_MIN long count: a 30-second highlight isn't a part of the stream.

What's needed to learn from a segment is what Suggest segments saw on its video (segscan.npz and segev.json in the video's
folder). A segment made on a video that hasn't been through Suggest segments waits (pending) until it has.

Stored in seglearn.json in Clip Radar's data folder. Nothing leaves the PC.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Optional

import numpy as np

import paths
import segfind
import segscan

MAX_RECORDS = 300           # edits remembered
MAX_NAMES = 6               # signatures kept per name (the newest)
PRIOR_STRENGTH = 4.0        # how hard the model holds to segfind.PRIOR: a few dozen edges outweigh it
_AUTO = re.compile(r"^(segment|part)\s*\d+$", re.I)

_lock = threading.RLock()
_cache: dict = {}


def _path() -> str:
    return os.path.join(str(paths.DATA_DIR), "seglearn.json")


def _load() -> dict:
    if _cache.get("data") is not None:
        return _cache["data"]
    data = {"enabled": True, "records": {}}
    try:
        with open(_path(), encoding="utf-8") as f:
            got = json.load(f)
        if isinstance(got, dict) and isinstance(got.get("records"), dict):
            data.update(got)
    except (OSError, ValueError):
        pass
    _cache["data"] = data
    return data


def _save(data: dict) -> None:
    _cache.pop("model", None)
    tmp = _path() + ".tmp"
    try:
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, _path())
    except OSError:
        pass


def evidence_file(workdir: str) -> str:
    return os.path.join(workdir, "segev.json")


def save_evidence(workdir: str, sig: str, ev: "segfind.Evidence") -> None:
    """What Suggest segments knew about this video, kept so the segments made on it later can be learned from."""
    tmp = evidence_file(workdir) + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(ev.to_dict(), sig=sig), f)
        os.replace(tmp, evidence_file(workdir))
    except OSError:
        pass


def load_evidence(workdir: str, sig: str) -> Optional["segfind.Evidence"]:
    try:
        with open(evidence_file(workdir), encoding="utf-8") as f:
            d = json.load(f)
        if d.get("sig") != sig:
            return None
    except (OSError, ValueError, AttributeError):
        return None
    frames = segscan.load(workdir, sig)
    return segfind.Evidence.from_dict(d, segscan.describe(frames) if frames is not None and len(frames) else None)


# ---------------------------------------------------------------- what you made

def typed(name: str, auto: set) -> bool:
    """A name you gave (or kept from what was learned), not one Suggest segments made up from the words or the game."""
    n = " ".join(str(name or "").split())
    if re.search(r" part \d+$", n, re.I):      # 6.29.0: the second half of a split segment, named by Split
        return False
    return bool(n) and not _AUTO.match(n) and n not in auto


def _video_segments(pr: dict, skip: str) -> list:
    """The segments of this video in the other edits in Segments."""
    try:
        import segments
        vid = os.path.normcase(os.path.abspath(pr.get("video") or ""))
        return [s for e in segments._load() if e.get("id") != skip and pr.get("video")
                and os.path.normcase(os.path.abspath(e.get("video") or "")) == vid for s in e.get("segments") or []]
    except Exception:
        return []


def remember(edit: dict, pr: Optional[dict], sig: str, streamer: str = "") -> None:
    """An edit as it is now (made, sent from Suggest segments, or saved in Segments), to learn from."""
    if not pr or not edit.get("id"):
        return
    found = (pr.get("vod_found") or {}).get("parts") or []
    # 5.25.0: a learned name with what the part's about added ("Just chatting: lunch") was made up too, not typed: it
    # was learned as a name of its own, and the next stream's parts all got some "Just chatting: ..."
    auto = {str(p.get("name") or "") for p in found if not p.get("named")
            or (p.get("named") != "mine" and p.get("name") != p.get("named"))}
    # 5.23.0: a smaller part inside a segment (one round of the game) isn't where an activity starts or ends
    every = list(edit.get("segments") or []) + _video_segments(pr, edit["id"])
    segs = [{"start": float(s["start"]), "end": float(s["end"]), "name": str(s.get("name") or ""),
             "typed": typed(s.get("name") or "", auto)}
            for s in edit.get("segments") or [] if float(s["end"]) - float(s["start"]) >= segfind.MINE_MIN
            and not segfind.inside(s, every)]
    with _lock:
        data = _load()
        if not data.get("enabled", True):
            return
        recs = data["records"]
        old = recs.get(edit["id"]) or {}
        if old.get("sig") == sig and old.get("segments") == segs:
            return
        recs[edit["id"]] = {"workdir": pr["workdir"], "sig": sig, "streamer": (streamer or "").lower(),
                            "duration": float(edit.get("duration") or pr.get("duration") or 0), "segments": segs,
                            "at": time.time(), "rows": None, "names": None}
        if not segs:
            recs.pop(edit["id"])
        while len(recs) > MAX_RECORDS:
            recs.pop(min(recs, key=lambda k: recs[k].get("at", 0)))
        _save(data)
    resolve(only=pr["workdir"])


def _rows(ev: "segfind.Evidence", segs: list) -> tuple:
    """(features, labels, weights) learned from one video's segments."""
    d = ev.duration
    edges = sorted({round(t, 1) for s in segs for t in (s["start"], s["end"]) if 30 <= t <= d - 30})
    pos = []
    for b in edges:
        # you put an edge within a few seconds of where the switch is: the clearest moment near it is the one you meant
        near = ev.features_at(np.arange(b - 16, b + 17, 4.0))
        p = segfind.chance(near)
        pos.append(near[int(np.argmax(p))])
    neg_t = []
    for s in segs:
        a, b = s["start"] + 60, s["end"] - 60
        if b > a:
            ts = np.arange(a, b, 30.0)
            neg_t += list(ts[np.linspace(0, len(ts) - 1, num=min(len(ts), 30)).astype(int)])
    neg = ev.features_at(neg_t) if neg_t else np.zeros((0, len(segfind.FEATS)), np.float32)
    x = np.concatenate([np.asarray(pos, np.float32).reshape(-1, len(segfind.FEATS)), neg], 0)
    y = np.concatenate([np.ones(len(pos)), np.zeros(len(neg))])
    # as much weight on the few edges as on the many moments inside
    w = np.concatenate([np.ones(len(pos)), np.full(len(neg), min(1.0, max(1, len(pos)) / max(1, len(neg))))])
    return x, y, w


def resolve(only: str = "", check=None) -> int:
    """Learn from the edits waiting for their video's Suggest segments (only: those of that video folder). How many did.
    check: Cancel (5.24.0; the running job's when not given)."""
    check = segscan._check(check)
    did = 0
    with _lock:
        data = _load()
        todo = [(k, r) for k, r in data["records"].items() if r.get("rows") is None and (not only or r["workdir"] == only)]
    for key, r in todo:
        check()
        ev = load_evidence(r["workdir"], r["sig"])
        if ev is None:
            continue
        x, y, w = _rows(ev, r["segments"])
        names = []
        if ev.desc is not None:
            for s in r["segments"]:
                if s["typed"]:
                    sig = segscan.signature(ev.desc, s["start"] / segscan.STEP, s["end"] / segscan.STEP)
                    if sig:
                        names.append({"name": s["name"], "sig": sig})
        with _lock:
            rec = _load()["records"].get(key)
            if rec is None or rec.get("sig") != r["sig"] or rec.get("segments") != r["segments"]:
                continue
            rec["rows"] = {"x": np.round(x, 3).tolist(), "y": y.tolist(), "w": np.round(w, 4).tolist()}
            rec["names"] = names
            did += 1
    if did:
        with _lock:
            _save(_load())
    return did


# ---------------------------------------------------------------- what's been learned

def fit(x: np.ndarray, y: np.ndarray, w: np.ndarray, prior: Optional[dict] = None, strength: float = PRIOR_STRENGTH) -> dict:
    """Logistic weights for segfind.FEATS fitted to (x, y), pulled towards `prior` (a Gaussian prior: the fewer the
    rows, the closer it stays)."""
    prior = dict(segfind.PRIOR, **(prior or {}))
    keys = ("bias",) + segfind.FEATS
    th0 = np.array([prior[k] for k in keys], np.float64)
    if not len(x):
        return dict(zip(keys, th0.tolist()))
    xx = np.concatenate([np.ones((len(x), 1)), np.asarray(x, np.float64)], 1)
    th = th0.copy()
    for _ in range(60):                       # Newton's method: a handful of steps is plenty
        p = 1.0 / (1.0 + np.exp(-np.clip(xx @ th, -30, 30)))
        g = xx.T @ (w * (p - y)) + (th - th0) / strength
        hess = (xx * (w * p * (1 - p))[:, None]).T @ xx + np.eye(len(th)) / strength
        try:
            step = np.linalg.solve(hess, g)
        except np.linalg.LinAlgError:
            break
        th -= step
        if np.abs(step).max() < 1e-6:
            break
    return {k: round(float(v), 4) for k, v in zip(keys, th)}


def model() -> Optional[dict]:
    """The learned weights (None: nothing learned yet, segfind.PRIOR is used)."""
    with _lock:
        if "model" in _cache:
            return _cache["model"]
        data = _load()
        xs, ys, ws = [], [], []
        if data.get("enabled", True):
            for r in data["records"].values():
                rows = r.get("rows")
                if rows and rows["x"]:
                    xs.append(np.asarray(rows["x"], np.float64).reshape(-1, len(segfind.FEATS)))
                    ys.append(np.asarray(rows["y"], np.float64))
                    ws.append(np.asarray(rows["w"], np.float64))
        m = fit(np.concatenate(xs), np.concatenate(ys), np.concatenate(ws)) if xs else None
        _cache["model"] = m
        return m


def bank(streamer: str = "") -> list:
    """The segments you named, newest first, as [{"name", "sig"}]: this streamer's (or, for a video with no streamer
    known, those made on videos with none)."""
    who = (streamer or "").lower()
    import segments
    out, per = [], {}
    with _lock:
        data = _load()
        if not data.get("enabled", True):
            return []
        for r in sorted(data["records"].values(), key=lambda r: -r.get("at", 0)):
            if (r.get("streamer") or "") != who:
                continue
            for n in r.get("names") or []:
                # 6.52.0: a name you typed a date in is what the part's called, not that day: it kept today's date off it
                n = dict(n, name=segments.undated(n["name"]))
                if n["name"] and per.get(n["name"], 0) < MAX_NAMES:
                    per[n["name"]] = per.get(n["name"], 0) + 1
                    out.append(n)
    return out


def summary() -> dict:
    """What the Suggest segments panel says: how many of your segments it learned from, and the names it knows."""
    with _lock:
        data = _load()
        done = [r for r in data["records"].values() if r.get("rows") is not None]
        waiting = [r for r in data["records"].values() if r.get("rows") is None]
        names = sorted({n["name"] for r in done for n in r.get("names") or []})
        return {"enabled": data.get("enabled", True), "segments": sum(len(r["segments"]) for r in done),
                "waiting": sum(len(r["segments"]) for r in waiting), "names": names[:50]}


def forget() -> dict:
    """Suggest segments › Forget what it learned."""
    with _lock:
        data = _load()
        data["records"] = {}
        _save(data)
    return summary()
