"""
The offline check of learning from views (scripts/viewsmetrics.py, scripts/eval_views.py; docs/plans/learning-from-views.md
§10.2) on made-up posts: concordance, Spearman and the top-half hit rate; rolling origin never learning from a post
whose week wasn't over; the bootstrap interval; the bar for the default; and sanity (shuffled labels near 0.5, a planted
signal found, a dumb baseline beaten).

  python tests/test_eval_views.py
"""

from __future__ import annotations

import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
ROOT = os.path.normpath(os.path.join(HERE, ".."))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "src"))

import eval_views  # noqa: E402
import learning  # noqa: E402
import viewsmetrics as vm  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def close(a, b, tol=1e-9):
    return abs(a - b) <= tol


DAY = 86400.0


def posts(n, seed, signal=True):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        f = {k: rng.random() * 3 for k in learning.FEATURES}
        pct = min(99.0, f["chat"] * 30 + rng.random() * 15) if signal else rng.random() * 100
        out.append({"t": i * DAY, "pct": pct, "y": 1.0 if pct > 50 else 0.0, "w": 0.5 + abs(pct - 50) / 100, "f": f,
                    "score": rng.randint(40, 99), "length": 10 + rng.random() * 40})
    return out


def t_metrics():
    check("concordance: the same order is 1, the reverse 0", vm.concordance([1, 2, 3], [10, 20, 30]) == 1.0
          and vm.concordance([3, 2, 1], [10, 20, 30]) == 0.0)
    check("... a constant prediction is a coin toss (ties count half)", vm.concordance([5, 5, 5], [1, 2, 3]) == 0.5)
    check("... pairs with the same truth don't count", close(vm.concordance([1, 2, 3], [10, 10, 30]), 1.0))
    check("... by hand: 2 of 3 pairs", close(vm.concordance([1, 3, 2], [10, 20, 30]), 2 / 3))
    check("spearman: perfect and reversed", close(vm.spearman([1, 2, 3, 4], [5, 6, 7, 9]), 1.0)
          and close(vm.spearman([4, 3, 2, 1], [5, 6, 7, 9]), -1.0))
    check("top half: of the two put first, one beat the usual", vm.top_half([4, 3, 2, 1], [90, 40, 80, 10]) == 0.5)
    check("the default bar: 60 posts, 0.05 better than the grade, interval above 0",
          vm.verdict(60, 0.62, 0.55, 0.01) == "little" and vm.verdict(59, 0.7, 0.5, 0.1) == "off"
          and vm.verdict(80, 0.58, 0.55, 0.01) == "off" and vm.verdict(80, 0.7, 0.55, -0.01) == "off")


def t_rolling_origin():
    ps = posts(40, 1)
    seen = []

    def spy(train, p):
        seen.append((max(x["t"] for x in train), p["t"], len(train)))
        return 0.0
    run = vm.rolling_origin(ps, {"spy": spy})
    check("predictions start at the 21st post", run["index"][0] == 20, run["index"][:3])
    check("no post is learned from before its week is over (7 days before the one predicted)",
          all(last <= t - vm.LAG for last, t, _n in seen), seen[:3])
    check("... and a post is never learned from when it's the one predicted",
          all(k not in used for k, used in zip(run["index"], run["trained_on"])))
    check("each later post learns from more", seen[-1][2] > seen[0][2], (seen[0], seen[-1]))


def t_bootstrap():
    rng = random.Random(2)
    truth = [rng.random() * 100 for _ in range(80)]
    good = [t + rng.random() * 10 for t in truth]
    coin = [0.0] * 80
    lo, hi = vm.bootstrap_diff(good, coin, truth, resamples=300)
    check("a good predictor's interval against a coin is above 0", lo > 0.2 and hi <= 0.5 + 1e-9, (lo, hi))
    lo, hi = vm.bootstrap_diff(coin, coin, truth, resamples=100)
    check("the same predictor against itself: 0 to 0", lo == 0 and hi == 0, (lo, hi))


def t_evaluate():
    rep = eval_views.evaluate(posts(140, 3), learning, None, resamples=300)
    m = rep["methods"]
    check("a planted signal: the views model beats a coin toss clearly", m["views"]["concordance"] > 0.7, m["views"])
    check("... and beats the clip's grade and shorter-first on these posts", m["views"]["concordance"]
          > max(m["score"]["concordance"], m["length"]["concordance"]) + 0.1, m)
    check("... so the default would be A little", rep["default"] == "little", rep["default"])
    check("the coin toss is 0.5", m["coin"]["concordance"] == 0.5)
    check("sanity: shuffled labels give about 0.5", abs(rep["sanity"]["shuffled_concordance"] - 0.5) < 0.12,
          rep["sanity"])
    check("sanity: nothing learned from after it was predicted", rep["sanity"]["no_overlap"] is True)
    check("ablation: leaving chat out costs the most", min(rep["ablation"], key=rep["ablation"].get) == "chat",
          rep["ablation"])
    rep = eval_views.evaluate(posts(140, 4, signal=False), learning, None, resamples=300)
    check("noise: the default is Off", rep["default"] == "off", rep["methods"]["views"])
    md = eval_views.report_md(rep, {"date": "2026-12-17"})
    check("the report says what it can't show", "can't know how the moments you skipped would have done" in md)
    check("... and the default", "Default for Use views when ranking clips: Off" in md)
    check("posts without signals aren't measured", eval_views.evaluate([dict(p, f=None) for p in posts(30, 5)],
                                                                         learning, None, 50)["posts"] == 0)


def main():
    for t in (t_metrics, t_rolling_origin, t_bootstrap, t_evaluate):
        print(f"--- {t.__name__}", flush=True)
        try:
            t()
        except Exception as e:      # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(f"{t.__name__} ran", False, repr(e))
    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
