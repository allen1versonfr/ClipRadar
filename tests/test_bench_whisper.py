"""
The Whisper model test's sums (scripts/bench_whisper.py), without Whisper or a graphics card.

  - which clips are picked: rendered ones, spread over the streams, the same ones every time
  - how far two transcripts differ; a clip not yet run with every model stays out of the table

  python tests/test_bench_whisper.py
"""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import bench_whisper as bw  # noqa: E402

failures = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  got: {got!r}"))
    if not ok:
        failures.append(name)


with tempfile.TemporaryDirectory() as d:
    for path in ["a/tiktok/1.mp4", "a/tiktok/2.mp4", "a/tiktok/3.mp4", "b/tiktok/1.mp4", "b/moments/raw.mp4"]:
        os.makedirs(os.path.dirname(os.path.join(d, path)), exist_ok=True)
        open(os.path.join(d, path), "w").close()
    got = [os.path.relpath(p, d).replace("\\", "/") for p in bw.pick(d, 2)]
    check("one from each stream first", sorted(p[0] for p in got) == ["a", "b"], got)
    check("rendered clips only, and no more than there are", len(bw.pick(d, 50)) == 4, bw.pick(d, 50))
    check("the same clips every time", bw.pick(d, 3) == bw.pick(d, 3))

a = bw.plain("Bro, it's OVER now!")
check("case and punctuation don't count", a == ["bro", "it's", "over", "now"], a)
check("the same words", bw.differs(a, bw.plain("bro it's over now")) == 0)
check("one changed, one missing", bw.differs(a, ["bro", "it's", "older"]) == 0.5, bw.differs(a, ["bro", "it's", "older"]))
check("nothing said: no dividing by zero", bw.differs([], []) == 0 and bw.differs([], ["you"]) == 1)

rows = [{"clip": 0, "model": m, "beam": b, "length": 30.0, "seconds": 20.0 if m == "large-v3" else 4.0, "load": 1.0, "mb": 600,
         "text": "one two three four" if (m, b) != ("turbo", 1) else "one two three"} for m, b in bw.RUNS]
text = bw.table(rows + [dict(rows[0], clip=1, seconds=999.0)])
check("a clip without every model is left out", text.startswith("1 clips, 30 s") and "999" not in text, text)
check("the table's numbers", "| turbo | 1 | 4.0 s | 1.0 s | 4.0 s | 600 MB | 25% |" in text, text)

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
