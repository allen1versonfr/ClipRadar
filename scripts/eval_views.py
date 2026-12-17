"""
Does learning from views help? The offline check of docs/plans/learning-from-views.md §10.2. A developer tool, not
shipped.

  python scripts/eval_views.py DATA --out views_eval

DATA is a COPY of a Clip Radar data folder (ledger.db, performance.json, learning.json), never the one the app is
using. The samples are the app's own (src/viewslearn.py: Shorts with a true 7-day reading, each "better than N%" of
the same account's earlier ones), read with CLIPRADAR_DATA pointed at DATA; only the ones with a moment's signals
can be learned from, so those are the posts measured.

Rolling origin, no peeking: each post from the 21st on is predicted by a model fitted only on posts whose 7-day
reading existed when it went up. The views model (learning._fit with VIEWS_LAM, as the app fits it) is compared on
the same posts with:
  1. a coin toss (0.5),
  2. the clip's own grade (Clip Radar's score out of 100): "the ranking we already have",
  3. the keep/skip model's probability (learning.json, every streamer together),
  4. clip length alone, shorter first.
Headline: pairwise concordance with pct; also Spearman and the top-half hit rate. A 90% bootstrap interval (2,000
resamples) on each difference with the views model. Ablation: each signal left out in turn. Sanity: shuffled labels
give about 0.5; no post is both learned from and predicted.

The bar for "Use views when ranking clips" being "A little" by default: at least 60 posts measured, concordance
beating baseline 2 by 0.05 or more, and that interval above 0. Otherwise the default is Off.

Writes OUT/report.md and OUT/report.json. Every report says what this can't show (§10.1): only posted clips have
views, so it can't tell how the moments you skipped would have done.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))


def _setup(data: str):
    """Point the app's modules at DATA before importing them (importing them first writes into src/)."""
    os.environ["CLIPRADAR_DATA"] = os.path.abspath(data)
    os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="views_eval_"))
    for p in (os.path.join(ROOT, "src"), HERE):
        if p not in sys.path:
            sys.path.insert(0, p)


LIMIT = ("This measures only clips that were posted: Clip Radar can't know how the moments you skipped would have "
         "done, so it can't prove views find better moments overall. It shows whether, among your posted clips, a "
         "model put the ones that did better above the ones that didn't. Counts are each site's public ones.")


def predictors(learning, keep_model=None, drop: str = "") -> dict:
    import numpy as np

    def vec(p):
        return [p["f"].get(k, 0.0) if k != drop else 0.0 for k in learning.FEATURES]

    def views(train, p):
        data = [dict(s, f={k: (s["f"].get(k, 0.0) if k != drop else 0.0) for k in learning.FEATURES}) for s in train]
        m = learning._fit(data, learning.VIEWS_LAM)
        if not m:
            return 0.5
        return float(learning._prob(m, np.array([vec(p)], dtype=np.float64))[0])

    out = {"views": views}
    if drop:
        return out
    out["coin"] = lambda train, p: 0.0
    out["score"] = lambda train, p: p["score"] if p.get("score") is not None else 50.0
    if keep_model:
        out["keep"] = lambda train, p: float(learning._prob(keep_model, np.array([vec(p)], dtype=np.float64))[0])
    out["length"] = lambda train, p: -(p["length"] if p.get("length") is not None else 30.0)
    return out


def evaluate(posts: list, learning, keep_model=None, resamples: int = 2000) -> dict:
    import viewsmetrics as vm
    posts = sorted((p for p in posts if p.get("f")), key=lambda p: p["t"])
    preds = predictors(learning, keep_model)
    run = vm.rolling_origin(posts, preds)
    truth = run["truth"]
    rep: dict = {"posts": len(posts), "measured": len(truth), "start": vm.START, "methods": {}, "vs_views": {},
                 "ablation": {}, "sanity": {}, "limit": LIMIT}
    for name in preds:
        rep["methods"][name] = vm.metrics(run[name], truth)
    if truth:
        for name in preds:
            if name == "views":
                continue
            lo, hi = vm.bootstrap_diff(run["views"], run[name], truth, resamples=resamples)
            rep["vs_views"][name] = {"difference": round(rep["methods"]["views"]["concordance"]
                                                         - rep["methods"][name]["concordance"], 4),
                                     "low": round(lo, 4), "high": round(hi, 4)}
        for k in learning.FEATURES:
            r = vm.rolling_origin(posts, predictors(learning, drop=k))
            rep["ablation"][k] = round(vm.concordance(r["views"], r["truth"]) - rep["methods"]["views"]["concordance"], 4)
        sh = vm.shuffled(posts)
        r = vm.rolling_origin(sh, {"views": preds["views"]})
        rep["sanity"]["shuffled_concordance"] = round(vm.concordance(r["views"], r["truth"]), 4)
    # no peeking: every post learned from went up at least a week before the one predicted, and isn't it
    rep["sanity"]["no_overlap"] = all(last <= posts[k]["t"] - vm.LAG and k not in used
                                      for k, last, used in zip(run["index"], run["trained_until"], run["trained_on"]))
    vs = rep["vs_views"].get("score", {"difference": 0.0, "low": 0.0})
    rep["default"] = vm.verdict(len(truth), rep["methods"]["views"]["concordance"],
                                rep["methods"].get("score", {}).get("concordance", 0.5), vs["low"])
    return rep


NAMES = {"views": "Views model", "coin": "Coin toss", "score": "Clip Radar's grade", "keep": "Keep/skip model",
         "length": "Shorter first"}


def report_md(rep: dict, extra: dict) -> str:
    lines = [f"# Learning from views: offline check ({extra.get('date', '')})", "",
             f"{rep['posts']} Shorts with a true 7-day reading and a moment's signals; {rep['measured']} predicted "
             f"(from the {rep['start']}st on, each from posts a week older or more).", ""]
    for k, v in extra.items():
        if k != "date":
            lines.append(f"- {k}: {v}")
    lines += ["", "| Method | Concordance | Spearman | Top-half hit rate |", "|---|---|---|---|"]
    for name, m in rep["methods"].items():
        lines.append(f"| {NAMES.get(name, name)} | {m['concordance']:.3f} | {m['spearman']:.3f} | {m['top_half']:.3f} |")
    lines += ["", "Views model minus each baseline, concordance, with a 90% bootstrap interval:", "",
              "| Against | Difference | 90% interval |", "|---|---|---|"]
    for name, d in rep["vs_views"].items():
        lines.append(f"| {NAMES.get(name, name)} | {d['difference']:+.3f} | {d['low']:+.3f} to {d['high']:+.3f} |")
    lines += ["", "Each signal left out (change in the views model's concordance; a big drop means it carries it):", ""]
    lines.append(", ".join(f"{k} {v:+.3f}" for k, v in rep["ablation"].items()) or "(none)")
    lines += ["", f"Sanity: shuffled labels give {rep['sanity'].get('shuffled_concordance', 0.5):.3f} (about 0.5 "
              f"expected); no post learned from after it was predicted: {rep['sanity']['no_overlap']}.", "",
              f"**Default for Use views when ranking clips: {'A little' if rep['default'] == 'little' else 'Off'}** "
              "(the bar: 60 posts or more, beating Clip Radar's grade by 0.05 with the interval above 0).", "",
              rep["limit"], ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("data", help="a COPY of a Clip Radar data folder")
    ap.add_argument("--out", default="views_eval")
    ap.add_argument("--resamples", type=int, default=2000)
    a = ap.parse_args(argv)
    _setup(a.data)
    import learning
    import viewslearn
    t0 = time.time()
    ss = viewslearn.samples()
    keep = None
    try:
        allp = (learning._load().get("profiles") or {}).get(learning.ALL) or {}
        keep = learning._fit(allp.get("samples") or [])
    except Exception:       # noqa: BLE001  no keep/skip model: that baseline is left out
        keep = None
    rep = evaluate(ss, learning, keep, a.resamples)
    plats = statistics.mode([s["platform"] for s in ss]) if ss else ""
    extra = {"date": time.strftime("%Y-%m-%d"), "Samples (all, with or without signals)": len(ss),
             "Most posts on": plats, "Seconds": round(time.time() - t0, 1)}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as f:
        json.dump(dict(rep, **extra), f, indent=1)
    with open(os.path.join(a.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(report_md(rep, extra))
    print(report_md(rep, extra))
    return 0


if __name__ == "__main__":
    sys.exit(main())
