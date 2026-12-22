"""
The gaming benchmark's one-job-at-a-time script (scripts/bench_sources.py), without the card.

  - where in the video each go is taken from: inside it, the same every time
  - the recorder it starts stops when its stdin closes, instead of after its --seconds

  python tests/test_bench_sources.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import bench_gaming as bg  # noqa: E402
import bench_sources as bs  # noqa: E402

failures = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  got: {got!r}"))
    if not ok:
        failures.append(name)


at = bs.places(3600, 10)
check("ten places, in order, each with room for its whole clip", len(at) == 10 and at == sorted(set(at)) and at[0] > 0
      and at[-1] + bs.LENGTH < 3600, at)
check("the same every time", at == bs.places(3600, 10))
check("a video shorter than a clip starts at 0", bs.places(12, 2) == [0.0, 0.0], bs.places(12, 2))

if sys.platform == "win32":
    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.Popen([sys.executable, bg.__file__, "record", "--out", os.path.join(tmp, "r"), "--seconds", "600",
                              "--app-pid", str(os.getpid()), "--until-closed"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, errors="replace")
        try:
            said = p.communicate(timeout=60)[0]        # closes its stdin
            check("the recorder stops when its stdin closes, and saves its run", p.returncode == 0
                  and os.path.isfile(os.path.join(tmp, "r", "run.json")), (p.returncode, said[-600:]))
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            check("the recorder stops when its stdin closes, and saves its run", False, "still running after 60 s")

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
