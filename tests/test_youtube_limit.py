"""
6.66.0: YouTube's daily upload limit is remembered for 24 hours (youtube_auto.note_limit, limit_until, limit_wait).
On Dec 29 only the upload that met it stopped: Upload all pressed again five minutes later put six more videos in,
and the four YouTube wouldn't publish were left as drafts in Studio. No browser is opened and nothing is uploaded here.

  python tests/test_youtube_limit.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import studio_auto  # noqa: E402
import youtube_auto as ya  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def raised(fn):
    try:
        fn()
    except studio_auto.StudioError as e:
        return e
    return None


now = time.time()
ya.clear_limit()
check("no limit met: uploads go ahead", ya.limit_until() == 0 and raised(ya.limit_wait) is None)

ya.note_limit(now - 3600)
until = ya.limit_until(now)
check("met an hour ago: uploads wait 23 more hours", abs(until - (now - 3600 + 24 * 3600)) < 1, until - now)
e = raised(lambda: ya.limit_wait(now))
check("... an upload stops at once with the \"limit\" step", e is not None and e.step == "limit", e)
check("... saying when YouTube said so and when uploads start again, and how to go before then",
      e is not None and ya._clock(now - 3600) in str(e) and ya._clock(until) in str(e) and "Upload again now" in str(e), str(e))
check("24 hours later: uploads go ahead", ya.limit_until(now - 3600 + 24 * 3600 + 1) == 0)

ya.note_limit(now + 5 * 3600)
check("a time ahead of the PC's clock (the clock went back) doesn't hold uploads for days", ya.limit_until(now) == 0)

ya.note_limit(now)
ya.clear_limit()
check("Upload again now: uploads go ahead before the 24 hours are up", ya.limit_until(now) == 0)
with open(ya._limit_path(), "w", encoding="utf-8") as f:
    f.write("{not json")
check("an unreadable file doesn't stop uploads", ya.limit_until(now) == 0)
with open(ya._limit_path(), "w", encoding="utf-8") as f:
    json.dump({"at": "soon"}, f)
check("... nor one with a time that isn't a number", ya.limit_until(now) == 0)


class Page:
    """Studio's upload dialog, saying what's wrong with the upload."""
    def __init__(self, says):
        self.says = says

    def eval(self, js, timeout=0):
        return self.says


ya.clear_limit()
e = raised(lambda: ya._refused(Page("Daily upload limit reached"), only_limit=True))
check("YouTube saying so in its dialog stops the upload, with the \"limit\" step", e is not None and e.step == "limit", e)
check("... and is remembered for the next uploads", ya.limit_until() > time.time() + 23.9 * 3600, ya.limit_until() - time.time())
ya.clear_limit()
e = raised(lambda: ya._refused(Page("Something else went wrong"), only_limit=True))
check("anything else isn't taken for the limit", e is None and ya.limit_until() == 0, e)

# the next upload: stopped before Studio is opened or the file is put in
ya.note_limit()
opened = []
studio_auto.open_browser = lambda url: opened.append(url) or 1
video = os.path.join(tempfile.mkdtemp(), "clip.mp4")
open(video, "wb").write(b"x" * 100)
e = raised(lambda: ya.upload_youtube(video, "A title", "", ya.UPLOAD_URL if hasattr(ya, "UPLOAD_URL") else "https://studio.youtube.com",
                                     lambda s: None, opts={"publish": True}))
check("an upload while it holds stops before anything opens: no draft is made", e is not None and e.step == "limit" and not opened,
      (e, opened))
ya.clear_limit()

if failures:
    print(f"\n{len(failures)} failed: {failures}")
    sys.exit(1)
print("\nAll passed.")
