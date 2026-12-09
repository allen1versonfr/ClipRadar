"""
5.39.0: Moments' delay counters, while live clipping.

  - a forming moment says when its clip should be in the list: when it happened plus how long the last moments took
  - no timing yet (no moment made this session): no countdown, never a guess
  - how far behind the stream Clip Radar is reading: from Twitch's clock on each segment when it has one, else how much
    recorded stream isn't read yet; nothing during an ad break or when not recording

  python tests/test_live_delay.py
"""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import live  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


NOW = [10_000.0]
live._now = lambda: NOW[0]
s = live.LiveSession("d1", "https://www.twitch.tv/kai", tempfile.mkdtemp(prefix="vc_live_"), events=False)

check("no moment made yet: no countdown", s.ready_at(100.0) is None)
for k, v in (("ingest", 6.0), ("detect", 1.0), ("context", 12.0), ("cut", 3.0), ("title", 8.0)):
    s.note_latency(k, v)
s._cand[100] = {"aired": 9_990.0, "arrived": 9_996.0, "found": 9_997.0}
s.forming[100] = {"at": 100.0, "quality": 70, "since": 9_997.0, "early": False}
check("a forming moment is due when it aired plus the stages to the list", s.ready_at(100.0) == 9_990.0 + 30.0, s.ready_at(100.0))
s._arrive = [(120.0, 9_995.0, 1.0)]
check("one not a candidate yet goes by when its piece arrived", s.ready_at(110.0) == round(9_995.0 - 10.0 - 1.0 + 30.0, 2),
      s.ready_at(110.0))

s.status = "recording"
s._air = [(118.0, 9_985.0), (120.0, 9_987.0)]
check("behind live, by Twitch's clock on the segment last read", s.behind_live() == 13.0, s.behind_live())
s._air = []
s._anchor, s._slack = (NOW[0] - 4.0, 126.0), 30.0
check("no clock on the stream: the recorded stream not read yet", s.behind_live() == 10.0, s.behind_live())
s.in_ad = True
check("during an ad break: nothing to say", s.behind_live() is None)
s.in_ad, s.status = False, "ended"
check("not recording: nothing to say", s.behind_live() is None)
s.status = "recording"
view = s.public()
check("the live view carries the server clock, behind live and each forming moment's ready time",
      view["now"] == NOW[0] and view["behind"] == 10.0 and all("ready_at" in f for f in view["forming"]), view.get("behind"))

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
