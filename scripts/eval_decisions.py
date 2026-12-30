"""
Does learning from keeps and skips help, and would more of the ledger help more? The replay test of
docs/plans/ledger-full-use.md (phases 1 and 5). A developer tool, not shipped.

  python scripts/eval_decisions.py DATA

DATA is a COPY of a Clip Radar data folder (ledger.db and learning.json), never the one the app is using. Project files
are only read, where the ledger says they are, for the shift learning had already put in each saved score ("tuned"): it
is taken out, and a stream with a clip whose shift isn't known is left out.

Each stream's decisions are ranked by a model fitted only on decisions made before its first one, on other streams. The
number is how often a kept clip ranks above a skipped one of the same stream (0.5 is a coin toss), averaged over streams,
with a 90% bootstrap interval on the difference with today's learning. The four streamers with the most decisions are
also shown on their own, because one of them can make the overall number. First it says how many learned decisions the
ledger agrees with.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sqlite3
import sys
import tempfile

import numpy as np

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
MIN_HISTORY = 100           # decisions before a stream needed to rank it
BULK = 3                    # skips made in one second that count as "clear the rest"
TODAY = "today (one name, last 600)"


def _setup(data: str):
    """Point the app's modules at DATA before importing them."""
    os.environ["CLIPRADAR_DATA"] = os.path.abspath(data)
    os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="decisions_eval_"))
    sys.path.insert(0, os.path.join(ROOT, "src"))


def _json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def agreement(c: sqlite3.Connection, learned: dict) -> collections.Counter:
    """The decisions in learning.json against the ledger's: agree, undecided, opposite, absent."""
    samples = {s["k"]: s for p in (learned.get("profiles") or {}).values() for s in p.get("samples") or []}
    out = collections.Counter()
    for k, s in samples.items():
        r = c.execute("SELECT m.decision FROM moment_aliases a JOIN moments m USING(moment_id) WHERE a.alias=?",
                      ("k:" + k,)).fetchone()
        out["absent" if not r else "undecided" if not r[0] else
            "agree" if (r[0] == "kept") == (s["y"] > 0) else "opposite"] += 1
    return out


def shifts(c: sqlite3.Connection, ledger) -> dict:
    """{moment: the shift learning had put in its saved score}, from the project files that are still there."""
    out = {}
    for wd, live in c.execute("SELECT workdir, live_id FROM streams WHERE workdir<>''").fetchall():
        for name in ("project.json", "moments.json"):
            p = _json(os.path.join(wd, name))
            for d in [d for k in ("clips", "gems", "removed", "moments") for d in (p or {}).get(k) or []]:
                if "tuned" not in d:
                    continue
                key = ledger.moment_key({"live": live if name == "moments.json" else "", "source": p.get("source", "")}, d)
                r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", ("k:" + key,)).fetchone()
                if r:
                    out[r[0]] = float(d["tuned"] or 0)
    return out


def load(c: sqlite3.Connection, ledger, learning) -> list:
    """Every keep and skip with its signals, in the order they were made."""
    merged, tuned = ledger.merged(c), shifts(c, ledger)
    at = dict(c.execute("SELECT subject, max(at) FROM events WHERE kind IN ('kept','skipped') GROUP BY subject"))
    second = collections.Counter(int(t) for (t,) in c.execute("SELECT at FROM events WHERE kind='skipped'"))
    twice = {b for (b,) in c.execute("SELECT max(a, b) FROM moment_links")}      # a live moment and its VOD's: once
    posted = {m for (m,) in c.execute("SELECT moment_id FROM posts WHERE moment_id IS NOT NULL")}
    rows = []
    for mid, sid, who, feat, dec, score, text in c.execute(
            "SELECT moment_id, stream_id, streamer, feat, decision, score, title || ' ' || words FROM moments "
            "WHERE decision IN ('kept','skipped') AND feat<>''"):
        t = at.get(f"m:{mid}")
        if t is None or mid in twice:
            continue
        key = ledger.streamer_key(who)
        rows.append({"k": mid, "stream": sid, "name": learning._name(who), "who": merged.get(key, key), "f": json.loads(feat),
                     "y": float(dec == "kept"), "w": 2.0 if dec == "kept" and mid in posted else 1.0, "t": t,
                     "score": None if mid not in tuned else (score or 0) - tuned[mid],
                     "bulk": dec == "skipped" and second[int(t)] >= BULK,
                     "words": set(re.findall(r"[a-z']{3,}", text.lower()))})
    return sorted(rows, key=lambda r: (r["t"], r["k"]))


def _shift(learning, hist: list, g: list, by: str, most: int = 0) -> np.ndarray:
    """What learning.adjuster would move g's clips by, fitted on hist: the streamer's own decisions, else everyone's."""
    for ss, share in (([r for r in hist if r[by] == g[0][by]], 1.0), (hist, 0.6)):
        ss = ss[-most:]
        m = learning._fit(ss)
        if m:
            X = np.array([[r["f"].get(k, 0.0) for k in learning.FEATURES] for r in g])
            base = min(0.9, max(0.1, m["keep_rate"]))
            return (min(1.0, len(ss) / learning.FULL_TRUST) * share * learning.MAX_SHIFT
                    * np.tanh(2.2 * (learning._prob(m, X) - base)))
    return np.zeros(len(g))


def _said(hist: list, g: list) -> np.ndarray:
    """How much g's words sound like kept clips' (naive Bayes)."""
    kept, skipped = collections.Counter(), collections.Counter()
    for r in hist:
        (kept if r["y"] else skipped).update(r["words"])
    n = sum(r["y"] for r in hist)
    w = {x: np.log((kept[x] + 1) / (n + 2)) - np.log((skipped[x] + 1) / (len(hist) - n + 2))
         for x in kept.keys() | skipped.keys() if kept[x] + skipped[x] >= 8}
    return np.array([sum(w.get(x, 0.0) for x in r["words"]) / (len(r["words"]) ** 0.5 or 1) for r in g])


def _z(s: np.ndarray) -> np.ndarray:
    return (s - s.mean()) / (s.std() or 1)


def ahead(s, g: list) -> float:
    """How often a kept clip of g ranks above a skipped one. A tie counts half."""
    kept = np.array([a for a, r in zip(s, g) if r["y"]])[:, None]
    skipped = np.array([a for a, r in zip(s, g) if not r["y"]])[None, :]
    return float(((kept > skipped) + 0.5 * (kept == skipped)).mean())


def evaluate(rows: list, learning, resamples: int = 2000) -> dict:
    streams = collections.defaultdict(list)
    for r in rows:
        streams[r["stream"]].append(r)
    res, who = collections.defaultdict(list), []
    for g in sorted(streams.values(), key=lambda g: g[0]["t"]):
        hist = [r for r in rows if r["t"] < g[0]["t"] and r["stream"] != g[0]["stream"]]
        if len({r["y"] for r in g}) < 2 or len(hist) < MIN_HISTORY or any(r["score"] is None for r in g):
            continue
        sc = np.array([r["score"] for r in g], dtype=float)
        for name, s in (("score alone", sc),
                        (TODAY, sc + _shift(learning, hist, g, "name", learning.MAX_SAMPLES)),
                        ("whole ledger, merged streamers", sc + _shift(learning, hist, g, "who")),
                        ("same, without bulk skips",
                         sc + _shift(learning, [r for r in hist if not r["bulk"]], g, "who")),
                        ("score plus the words said", _z(sc) + 0.5 * _z(_said(hist, g)))):
            res[name].append(ahead(s, g))
        who.append(g[0]["who"])
    if not who:
        return {"streams": 0, "rankings": {}, "biggest": {}}
    pick = np.random.default_rng(0).integers(0, len(who), (resamples, len(who)))
    out = {}
    for name, a in res.items():
        d = np.array(a) - np.array(res[TODAY])
        low, high = np.quantile(d[pick].mean(axis=1), (0.05, 0.95))
        out[name] = {"ahead": float(np.mean(a)), "diff": float(d.mean()), "low": float(low), "high": float(high)}
    big = [n for n, _ in collections.Counter(r["who"] for r in rows).most_common(4)]
    return {"streams": len(who), "rankings": out, "biggest": {
        b: dict({n: float(np.mean([x for x, w in zip(a, who) if w == b])) for n, a in res.items()}, streams=who.count(b))
        for b in big if b in who}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("data", help="a COPY of a Clip Radar data folder")
    a = ap.parse_args(argv)
    _setup(a.data)
    import learning
    import ledger
    c = sqlite3.connect(os.path.join(a.data, "ledger.db"))
    try:
        print("learned decisions in the ledger:", dict(agreement(c, _json(os.path.join(a.data, "learning.json")) or {})))
        rows = load(c, ledger, learning)
    finally:
        c.close()
    rep = evaluate(rows, learning)
    print(f"{len(rows)} decisions ({sum(r['y'] for r in rows):.0f} kept, {sum(r['bulk'] for r in rows)} skipped in bulk), "
          f"{rep['streams']} streams ranked")
    for name, r in rep["rankings"].items():
        print(f"{name:32s} {r['ahead']:.3f}  {r['diff']:+.3f} ({r['low']:+.3f} to {r['high']:+.3f})")
    for who, r in rep["biggest"].items():
        print(f"  {who} ({r.pop('streams')} streams): " + ", ".join(f"{n} {v:.3f}" for n, v in r.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
