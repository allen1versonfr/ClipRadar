"""
YouTube Studio's upload dialog when it doesn't go smoothly (6.52.0), against the stand-in in fake_youtube_page.py: the
question about its checks as YouTube asks it now (Publish anyway in the other button's place, or only Got it), a
thumbnail it doesn't take or lets go, a dialog that closes, the day's limit, and the date in a title.

  python tests/test_youtube_dialog.py
"""

from __future__ import annotations

import os
import shutil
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
os.environ["CLIPRADAR_STUDIO_HEADLESS"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import errorlog  # noqa: E402
import fake_youtube_page  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)




if not studio_auto.find_browser():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        if os.path.isfile(exe):
            os.environ["CLIPRADAR_STUDIO_BROWSER"] = exe
    except Exception:
        pass
if not studio_auto.find_browser():
    print("SKIPPED: no Edge, Chrome or Playwright Chromium here")
    sys.exit(0)
print("browser:", studio_auto.find_browser())

choices = {"kids": False, "visibility": "public", "publish": True}
tmp = tempfile.mkdtemp(prefix="vc_yt_")
video, thumb = os.path.join(tmp, "Friday stream (full VOD).mp4"), os.path.join(tmp, "Friday thumbnail.jpg")
with open(video, "wb") as f:
    f.write(b"\0" * 2048)
shutil.copy(os.path.join(HERE, "assets", "face.jpg"), thumb)
srv = fake_youtube_page.start()

try:
    # ---- 6.52.0: put in isn't enough: YouTube has to show it
    youtube_auto.THUMB_SHOW = 2
    for mode, want in (("drops", "Friday thumbnail.jpg"), ("loses", "Friday thumbnail.jpg"), ("never", "")):
        srv.shutdown()
        srv = fake_youtube_page.start(send=0.3, thumb=mode)
        youtube_auto._sending.clear()
        r = youtube_auto.upload_youtube(video, "T", "", srv.url, lambda s: None, opts=dict(choices, thumbnail=thumb))
        check(f"6.52.0: a thumbnail YouTube {mode}: " + ("put in again" if want else "said to be missing"),
              r.get("published") is True and srv.videos_[0]["thumb"] == want and bool(r["thumbnail"]) == (not want), (r, srv.videos_))
    rec = next((x for x in errorlog.recent(20) if (x.get("context") or {}).get("step") == "thumbnail"), {})
    check("6.52.0: ... with what the page looked like in the error log", bool((rec.get("fingerprint") or {}).get("dialogs")), rec)

    # ---- 6.52.0: YouTube's question about its checks, as it asks it now
    youtube_auto.CHECKS_AGAIN, youtube_auto.CHECKS_WAIT = 3, 20
    for mode, out_, words in (("swap", True, ""), ("gotit", True, ""), ("gotit-closes", False, "still checking")):
        srv.shutdown()
        srv = fake_youtube_page.start(send=0.3, checks=mode)
        youtube_auto._sending.clear()
        r = youtube_auto.upload_youtube(video, "T", "", srv.url, lambda s: None, opts=choices)
        v = srv.videos_[0]
        check(f"6.52.0: YouTube's checks, {mode}: " + ("published, once" if out_ else "not said to be out"),
              r["published"] is out_ and v.get("times", 0) == int(out_) and words in r["left"] and srv.gotit == 0
              and bool(r.get("got_it")) == (mode != "swap"), (r, v, srv.gotit))

    # ---- 6.52.0: it stops at once, with why
    for mode, step_ in (("vanish", "details"), ("limit", "limit")):
        srv.shutdown()
        srv = fake_youtube_page.start(send=0.3, next=mode)
        youtube_auto._sending.clear()
        t0 = time.time()
        try:
            got = youtube_auto.upload_youtube(video, "T", "", srv.url, lambda s: None, opts=choices)
        except studio_auto.StudioError as e:
            got = e.step
        check(f"6.52.0: Next, {mode}: said at once, not after 90 s", got == step_ and time.time() - t0 < 30, (got, time.time() - t0))
    youtube_auto.clear_limit()                 # 6.66.0: the limit is remembered; the uploads here are tests

    # ---- 6.52.0: the date in a title
    long = youtube_auto.youtube_title("word " * 30 + "12\u221514\u22152026")
    check("6.52.0: a title's date is written with real slashes, and kept when the title is too long",
          youtube_auto.youtube_title("Lunch 12\u221514\u22152026") == "Lunch 12/14/2026" and len(long) <= 100 and long.endswith("word 12/14/2026"), long)
finally:
    studio_auto._close_profile_browser()

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
