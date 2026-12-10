"""
Live moments stay at or above the lowest score they were kept for (5.41.0). A session on "Score 50+" listed moments
at 44 and 46: each new moment scores every earlier one again against more of the stream, and that pushed early ones
under the minimum they had passed. A moment you clipped yourself has no minimum.

  python tests/test_live_floor.py
"""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_test_"))
os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="vc_work_"))

import autopilot  # noqa: E402
import engine  # noqa: E402
import live_glue  # noqa: E402
import server  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# no video work: only the scores matter here
engine.probe = lambda v: {}
server.clip_dicts = lambda pid, clips, *a, **k: [dict(score=c.score, quality=c.quality) for c in clips]
server.save_project_soon = lambda *a, **k: None
autopilot.moment_found = lambda *a, **k: None


class Sess:
    id, title, dir, chat_delay, source, channel, length = "s1", "stream", tempfile.mkdtemp(), 0.0, "x", "bob", 0.0
    min_quality = 50

    def __init__(self):
        self.moments = []
        self.regrade = []

    def grades(self, ranks):
        return list(self.regrade)


sess = Sess()


def moment(n, quality, manual=False):
    live_glue.live_on_moment(sess, {"video": "v.mp4", "chat": [], "analysis": None, "number": n, "manual": manual,
                                    "offset": 100.0 * n, "lat": {}, "aired": None,
                                    "clip": engine.Clip(1, 5.0, 20.0, 10.0, 1.0, "test", quality=quality)})


def scores():
    return [server.projects[m]["clips"][0]["quality"] for m in sess.moments]


sess.regrade = [62]
moment(1, 62)
sess.regrade = [44, 91]           # a much stronger moment came along: the first one scored again, lower
moment(2, 91)
check("a moment kept on Score 50+ doesn't sink under 50 when scored again", scores() == [50, 91], scores())
sess.regrade = [70, 91]
moment(3, 70)
sess.regrade = [70, 91, 80]
check("scored higher again, it goes up as before", scores()[0] >= 50, scores())

sess.regrade = [70, 91, 80, 30]
moment(4, 30, manual=True)
check("one you clipped yourself keeps the score it gets, however low", scores()[-1] == 30, scores())

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
