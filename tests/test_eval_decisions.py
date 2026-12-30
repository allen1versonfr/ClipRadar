"""
The replay test of keep/skip learning (scripts/eval_decisions.py, docs/plans/ledger-full-use.md) on made-up decisions.

  python tests/test_eval_decisions.py
"""

from __future__ import annotations

import os
import random
import sqlite3
import sys
import tempfile

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "src"))

import eval_decisions as ed  # noqa: E402
import learning  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


rng = random.Random(1)
rows = []
for s in range(20):
    for i in range(20):
        f = {k: rng.random() for k in learning.FEATURES}
        rows.append({"k": len(rows), "stream": f"s{s}", "name": "jason", "who": "jason", "f": f, "y": float(f["laugh"] > 0.6),
                     "w": 1.0, "t": s * 1000.0 + i, "score": rng.random(), "bulk": False, "words": set()})
rep = ed.evaluate(rows, learning, resamples=200)
r = rep["rankings"]
check("a stream is ranked once 100 decisions came before it", rep["streams"] == 15, rep["streams"])
check("a taste for laughter is learned: today's learning beats a random score",
      r[ed.TODAY]["ahead"] > 0.85 and r["score alone"]["high"] < 0 and 0.4 < r["score alone"]["ahead"] < 0.6, r)
rows[-1]["score"] = None
check("a stream with a clip whose shift isn't known is left out", ed.evaluate(rows, learning, 10)["streams"] == 14)
check("nothing to rank isn't an error", ed.evaluate([], learning)["streams"] == 0)

c = sqlite3.connect(":memory:")
c.executescript("CREATE TABLE moments(moment_id, decision); CREATE TABLE moment_aliases(alias, moment_id);"
                "INSERT INTO moments VALUES (1,'kept'),(2,''),(3,'kept');"
                "INSERT INTO moment_aliases VALUES ('k:a',1),('k:b',2),('k:c',3);")
got = ed.agreement(c, {"profiles": {"x": {"samples": [{"k": k, "y": y} for k, y in (("a", 1.0), ("b", 0.0), ("c", 0.0), ("d", 1.0))]}}})
check("learned decisions against the ledger's", dict(got) == {"agree": 1, "undecided": 1, "opposite": 1, "absent": 1}, got)

print("FAILED" if failures else "PASSED")
sys.exit(1 if failures else 0)
