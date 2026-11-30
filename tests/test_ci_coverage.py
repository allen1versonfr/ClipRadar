"""
Every test file runs in CI (5.8.6): tests/test_live_songs.py was added in 5.8.0 and never listed in
.github/workflows/build.yml, so nothing ran it. A test file CI doesn't name fails this check.

  python tests/test_ci_coverage.py
"""

from __future__ import annotations

import glob
import os
import re
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
workflows = ""
for path in glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")):
    with open(path, encoding="utf-8") as fh:
        workflows += fh.read()
named = set(re.findall(r"tests/(test_\w+\.py)", workflows))
files = {os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "tests", "test_*.py"))}

unrun = sorted(files - named)
gone = sorted(named - files)
print(f"[{'ok' if not unrun else 'FAIL'}] every tests/test_*.py is run by a workflow" + (f": {unrun}" if unrun else ""))
print(f"[{'ok' if not gone else 'FAIL'}] every test a workflow runs exists" + (f": {gone}" if gone else ""))
print("PASSED" if not unrun and not gone else "FAILED")
sys.exit(1 if unrun or gone else 0)
