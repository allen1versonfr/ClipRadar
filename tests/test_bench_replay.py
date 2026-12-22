"""
The gaming benchmark's replay (scripts/bench_replay.py), without starting the app.

  - when clips are asked for: spread out, inside the run, the same every time
  - clearing the test copy's folder removes the links to your models, never what they point at

  python tests/test_bench_replay.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import audit_speed  # noqa: E402
import bench_replay as br  # noqa: E402

failures = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  got: {got!r}"))
    if not ok:
        failures.append(name)


t = br.times("auto", 1200)
check("20 minutes: eight clips, from 2 minutes in, the last with time for its title", len(t) == 8 and t[0] == 120 and t[-1] == 1110, t)
t = br.times("auto", 60)
check("a short try: still inside the run", len(t) == 8 and 0 < t[0] < t[-1] < 60, t)
check("none", br.times("none", 1200) == [])
check("chosen times: sorted, and those outside the run left out", br.times("300,60,5000", 1200) == [60, 300], br.times("300,60,5000", 1200))

with tempfile.TemporaryDirectory() as d:
    real, tmp = Path(d, "real"), Path(d, "copy")
    (real / "models").mkdir(parents=True)
    (real / "models" / "big.bin").write_text("keep me")
    (tmp / "data").mkdir(parents=True)
    (tmp / "work").mkdir()
    (tmp / "work" / "clip.mp4").write_text("x")
    linked = audit_speed.link_dir(real / "models", tmp / "data" / "models")
    check("the models are linked, not copied", bool(linked) and (tmp / "data" / "models" / "big.bin").is_file(), linked)
    br.clear(tmp)
    check("the copy's folder is gone", not tmp.exists())
    check("your models are still there", (real / "models" / "big.bin").read_text() == "keep me")

    (tmp / "data").mkdir(parents=True)
    audit_speed.link_dir(real / "models", tmp / "data" / "unexpected")
    br.clear(tmp)
    check("a link it doesn't know: the folder is left alone", tmp.exists() and (real / "models" / "big.bin").is_file())

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
