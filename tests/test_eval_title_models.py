"""
The blind title test for a lighter Whisper (scripts/eval_title_models.py), without the card: which moments it takes, and its
ship rule, which is the usual one turned round (the lighter model ships unless large-v3 wins 60% or more).

  python tests/test_eval_title_models.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import eval_title_models as e  # noqa: E402

failures = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  got: {got!r}"))
    if not ok:
        failures.append(name)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "sessions"
    for s, count in (("live_a", 6), ("live_b", 2)):
        (root / s / "moments").mkdir(parents=True)
        for n in range(1, count + 1):
            (root / s / "moments" / f"moment_{n:04d}.mp4").touch()
        rows = [{"moment": n, "start": 10.0, "end": 30.0} for n in range(1, count + 2)]      # the last one's video is gone
        rows[0]["end"] = 12.0                                                               # too short to title
        (root / s / "moments.json").write_text(json.dumps({"v": 1, "moments": rows}), encoding="utf-8")
    got = [x[0] for x in e.pick(str(root), 4)]
    check("moments come in turn from each session", len(got) == 4 and sum(x.startswith("live_b") for x in got) == 1, got)
    check("the same ones every time", got == [x[0] for x in e.pick(str(root), 4)])
    every = {x[0] for x in e.pick(str(root), 99)}
    check("none without its video, or too short", every == {f"live_a#{n}" for n in range(2, 7)} | {"live_b#2"}, every)

    items = {f"i{n}": {"kind": "title", "x": "baseline", "y": "new"} for n in range(10)}
    (Path(tmp) / "key.json").write_text(json.dumps({"items": items, "auto_same": {"title": 3, "caption": 0}}), encoding="utf-8")

    def rater(name, big):
        """`big` picks for large-v3, one Same, the rest for the lighter model."""
        f = Path(tmp) / name
        f.write_text(json.dumps({"choices": {f"i{n}": "same" if n == 9 else "x" if n < big else "y" for n in range(10)}}), encoding="utf-8")
        return str(f)
    v = e.verdict(tmp, [rater("a.json", 5), rater("b.json", 5)])
    check("large-v3 winning 10 of 18 ships the lighter one", v["ship"] and v["large-v3 won"] == 10 and v["same"] == 2, v)
    v = e.verdict(tmp, [rater("a.json", 6), rater("b.json", 6)])
    check("12 of 18 doesn't", not v["ship"], v)
    check("one rater isn't enough", not e.verdict(tmp, [rater("a.json", 1)])["ship"])

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
