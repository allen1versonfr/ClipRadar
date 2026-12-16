"""
Platform-native scheduling (5.13.0, scheduled posting phase B): TikTok Studio's and YouTube Studio's own schedule,
against stand-ins for their pages (tests/fake_studio.py, tests/fake_youtube.py) in a real, headless browser. Nothing
reaches a real account.

  - the dates and times the boxes show, written and read back in each form (pure: native_schedule)
  - TikTok, in English (12/01/2026, 6:30 PM) and Spanish (01/12/2026, 18:30): Schedule chosen, the date and time
    written, read back, then Schedule pressed; TikTok has it for that time, and it wasn't posted now
  - TikTok without a Schedule option, or a time box that puts its own time back: refused before anything final is
    pressed (ScheduleRefused), recorded with what the page looked like; nothing posted, nothing scheduled
  - YouTube, in English (Dec 1, 2026, 6:30 PM) and German (01.12.2026, 18:30): the visibility step's Schedule, the
    date and time, read back, then Schedule; never published now
  - YouTube without a Schedule section, or with a time box that keeps its own: refused, nothing scheduled or published
  - check_page with schedule=True: TikTok's schedule boxes are checked, nothing scheduled

  python tests/test_native_schedule.py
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
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_STUDIO_HEADLESS"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import errorlog  # noqa: E402
import fake_studio  # noqa: E402
import fake_youtube  # noqa: E402
import native_schedule as ns  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402
# 6.6.5: an upload's tab is kept aside while it sends the video. These checks read what the upload set from that same
# tab, so it isn't kept aside here (tests/test_youtube_auto.py checks the keeping aside itself).
youtube_auto._mark_sending = lambda page, path: None

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- the boxes' forms (no browser)
for sample, lang, want in (("2026-11-30", "", "2026-12-01"), ("11/30/2026", "en-US", "12/01/2026"), ("30/11/2026", "es", "01/12/2026"),
                           ("30.11.2026", "de", "01.12.2026"), ("Nov 30, 2026", "en", "Dec 1, 2026")):
    got = ns.date_text("2026-12-01", sample, lang)
    check(f"date written as the box writes it ({sample})", got == want, got)
    check(f"and read back ({want})", ns.parse_date(got, lang) == "2026-12-01", ns.parse_date(got, lang))
for sample, want in (("18:00", "18:30"), ("6:00 PM", "6:30 PM"), ("6:00 p.m.", "6:30 PM")):
    got = ns.time_text("18:30", sample)
    check(f"time written as the box writes it ({sample})", got == want, got)
    check(f"and read back ({want})", ns.parse_time(got) == "18:30", ns.parse_time(got))
check("12 AM and 12 PM", (ns.time_text("00:05", "1:00 AM"), ns.time_text("12:05", "1:00 AM"), ns.parse_time("12:05 AM")) == ("12:05 AM", "12:05 PM", "00:05"))
check("a box Clip Radar can't read gives nothing (never a guess)", ns.parse_date("next Tuesday") == "" and ns.parse_time("soon") == "")
now = 1_800_000_000.0
check("TikTok's window: too soon, in range, too far",
      [ns.in_window("tiktok", now + d, now) for d in (20 * 60, 3600, 12 * 86400)] == ["too_soon", "", "too_far"])
check("YouTube schedules much further ahead", ns.in_window("shorts", now + 60 * 86400, now) == "")

# ---------------------------------------------------------------- TikTok, in a real browser
if not studio_auto.find_browser():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        if os.path.isfile(exe):
            os.environ["CLIPRADAR_STUDIO_BROWSER"] = exe
    except Exception:
        pass
check("a browser to drive (Edge, Chrome or Playwright's Chromium)", bool(studio_auto.find_browser()))

clip = os.path.join(tempfile.mkdtemp(prefix="vc_clip_"), "Big play.mp4")
open(clip, "wb").write(os.urandom(40_000))
steps: list = []

for mode, lang_word, shown in (("", "Schedule", "12/02/2026 6:30 PM"), ("sched-es", "Programar", "02/12/2026 18:30")):
    srv = fake_studio.start(mode)
    del steps[:]
    try:
        r = studio_auto.upload(clip, "Big play #fyp", False, srv.url, steps.append, schedule_at="2026-12-02T18:30")
    except Exception as e:      # noqa: BLE001  said in the check
        r = {"error": repr(e)}
    check(f"tiktok {mode or 'en'}: scheduled for that time", r.get("scheduled") is True and r.get("at") == "2026-12-02T18:30", r)
    check(f"tiktok {mode or 'en'}: TikTok has it for the time the boxes showed", srv.posted and srv.posted[-1].get("scheduled_for") == shown,
          srv.posted)
    check(f"tiktok {mode or 'en'}: said as it goes, Pressing Schedule last", "Setting TikTok's schedule" in steps and steps[-1] == "Pressing Schedule", steps)
    srv.shutdown()

for mode, why in (("schedoff", "Schedule option"), ("schedwrong", "instead of")):
    srv = fake_studio.start(mode)
    before = len([e for e in errorlog.recent(100) if e.get("where") == "upload"])
    try:
        studio_auto.upload(clip, "Big play #fyp", False, srv.url, steps.append, schedule_at="2026-12-02T18:30")
        check(f"tiktok {mode}: refused", False)
    except studio_auto.ScheduleRefused as e:
        check(f"tiktok {mode}: refused before anything final, saying why", why in e.why, e.why)
    check(f"tiktok {mode}: nothing posted or scheduled", srv.posted == [], srv.posted)
    logged = [e for e in errorlog.recent(100) if e.get("where") == "upload"]
    check(f"tiktok {mode}: recorded with what the page looked like", len(logged) == before + 1 and logged[0].get("fingerprint"),
          logged[:1])
    srv.shutdown()

srv = fake_studio.start("")
vid = os.path.join(tempfile.mkdtemp(prefix="vc_clip_"), "test.mp4")
open(vid, "wb").write(os.urandom(20_000))
r = studio_auto.check_page("tiktok", srv.url, file=vid, wait=20, schedule=True)
check("check_page --schedule: TikTok's schedule boxes found", r["schedule_results"] and all(ok for _, ok, _ in r["schedule_results"]),
      r["schedule_results"])
check("check_page --schedule: nothing posted or scheduled", srv.posted == [], srv.posted)
srv.shutdown()

# ---------------------------------------------------------------- YouTube, in a real browser
youtube_auto.YT["login"] = "location.pathname === '/signin-page'"
for mode, shown in (("schedule", {"date": "Dec 2, 2026", "time": "6:30 PM"}), ("schedule-de", {"date": "02.12.2026", "time": "18:30"})):
    srv = fake_youtube.start(mode)
    try:
        r = youtube_auto.upload_youtube(clip, "Big play", "", srv.url, steps.append,
                                        opts={"kids": False, "tags": "", "visibility": "public", "publish": True, "schedule_at": "2026-12-02T18:30"})
    except Exception as e:      # noqa: BLE001
        r = {"error": repr(e)}
    page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
    try:
        got = page.eval("window.__scheduled || null")
        published = page.eval("window.__published")
    finally:
        page.close()
    check(f"youtube {mode}: scheduled for that time", r.get("scheduled") is True and r.get("at") == "2026-12-02T18:30", r)
    check(f"youtube {mode}: YouTube has it for the time the boxes showed", got == shown, got)
    check(f"youtube {mode}: not published now", published is False and not r.get("published"), (published, r))
    srv.shutdown()

for mode, why in (("schedule-off", "Schedule"), ("schedule-wrong", "instead of")):
    srv = fake_youtube.start(mode)
    try:
        youtube_auto.upload_youtube(clip, "Big play", "", srv.url, steps.append,
                                    opts={"kids": False, "tags": "", "visibility": "public", "publish": True, "schedule_at": "2026-12-02T18:30"})
        check(f"youtube {mode}: refused", False)
    except studio_auto.ScheduleRefused as e:
        check(f"youtube {mode}: refused before anything final, saying why", why in e.why, e.why)
    page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
    try:
        got, published = page.eval("window.__scheduled || null"), page.eval("window.__published")
    finally:
        page.close()
    check(f"youtube {mode}: nothing scheduled or published", got is None and published is False, (got, published))
    srv.shutdown()

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
