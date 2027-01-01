"""
Scheduled posting end to end (5.11.0): in a real browser, the real server, and Clip Radar's TikTok window (a second,
headless browser) on the stand-in for TikTok Studio (tests/fake_studio.py). Nothing here reaches a real account.

  - Settings › Posting schedule: a time added, the day toggles, every setting's hover explanation is there
  - Exports: Schedule asks once that Clip Radar may post for you, then takes the next free time; the Posted column
    says when; Schedule all fills the next free times
  - the rail's Schedule, between Exports and Results; the Schedule screen's rows by day
  - the clock moved to the posting time: the sign-in check, then the upload with Post pressed, then Posted, while
    Settings › TikTok's Press Post for me stays off
  - signed out at the check: Needs you, the rail's badge and the toast

Needs the React build (cd web && npm run build) and Playwright; skipped without them.

  python tests/test_web_schedule.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
os.environ["CLIPRADAR_STUDIO_HEADLESS"] = "1"
os.environ["CLIPRADAR_TEST"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIPPED: Playwright isn't installed (pip install playwright)")
    sys.exit(0)

import fake_studio  # noqa: E402

FAKE = fake_studio.start()
os.environ["CLIPRADAR_STUDIO_URL"] = FAKE.url                # before studio is imported
import autostart  # noqa: E402
import poster  # noqa: E402
import schedule  # noqa: E402
import server  # noqa: E402
import studio_auto  # noqa: E402
from browser import launch  # noqa: E402

if not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED: the React UI isn't built (cd web && npm ci && npm run build)")
    sys.exit(0)

PORT = 7989
# Windows' list of programs started at sign-in, stood in for: the question about it is asked on every platform (it's
# what made this test wait for nothing on Windows), and the real one is never touched
RUN_KEY = {"on": False, "sets": []}
autostart.can = lambda: True
autostart.enabled = lambda: RUN_KEY["on"]
autostart.set = lambda on: (RUN_KEY["sets"].append(bool(on)), RUN_KEY.update(on=bool(on)))[1] or RUN_KEY["on"]


def posting_time(at: float) -> str:
    """The posting time the test adds: at least about six hours from `at` either way, on a quarter hour. A fixed time
    (it was 18:30) failed when the test ran within half an hour of it, because the first post was already in its
    sign-in check window. Six hours ahead, or eighteen when that lands from 1:00 to 12:59, so the time is never one
    whose 24-hour and 12-hour forms look alike ('09:30' is inside '09:30 AM') and the 12-hour check still means something."""
    hm = schedule.epoch_to_local(at + 6 * 3600)[11:]
    if 1 <= int(hm[:2]) <= 12:
        hm = schedule.epoch_to_local(at + 18 * 3600)[11:]
    q = int(hm[:2]) * 60 + int(hm[3:]) // 15 * 15
    return f"{q // 60:02d}:{q % 60:02d}"


def twelve_hour(hm: str) -> str:
    """'18:30' as the UI shows it, '6:30 PM' (the UI pads the hour, '06:30 PM', so this is looked for inside it)."""
    h, m = int(hm[:2]), hm[3:]
    return f"{h % 12 or 12}:{m} {'AM' if h < 12 else 'PM'}"


POST_AT = posting_time(poster.now())           # the scheduler's clock, which a test may have set
POST_AT_12 = twelve_hour(POST_AT)


def post(path, body):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode(), method="POST",
                               headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{PORT}"})
    with urllib.request.urlopen(r, timeout=30) as f:
        return json.loads(f.read() or b"{}")


def find(iid):
    with server.queue_lock:
        return next(x for x in server.queue if x["id"] == iid)


with sync_playwright() as pw:
    if not studio_auto.find_browser() and os.path.isfile(pw.chromium.executable_path):
        os.environ["CLIPRADAR_STUDIO_BROWSER"] = pw.chromium.executable_path
    browser = launch(pw)
    if browser is None or not studio_auto.find_browser():
        print("SKIPPED: no Chromium-based browser here")
        sys.exit(0)

    tmp = tempfile.mkdtemp(prefix="vc_sched_")
    with server.queue_lock:
        for i, title in enumerate(("Chat lost it", "The jump scare", "Best callout")):
            clip = os.path.join(tmp, f"{title}.mp4")
            with open(clip, "wb") as f:
                f.write(os.urandom(150_000))
            server.queue.append({"id": f"s{i}", "pid": "p1", "clip_id": i + 1, "rank": i + 1, "start": 0.0, "end": 12.0,
                                 "title": title, "post": f"{title} #twitch", "thumb": "", "status": "done", "platform": "tiktok",
                                 "stage": "done", "progress": 1.0, "step": "Done", "error": "", "path": clip,
                                 "name": os.path.basename(clip), "folder": tmp, "created": time.time() + i, "opts": {}})
    srv, url = server.start(PORT)
    PORT = srv.server_address[1]      # the one it got: another run may have 7989
    studio_auto.save_settings(press_post=False)
    page = browser.new_page(viewport={"width": 1366, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(url + "/#home")
        page.get_by_test_id("nav-schedule").wait_for()
        names = page.eval_on_selector_all("nav.rail a", "as => as.map(a => a.querySelector('span').textContent)")
        check("Schedule is in the rail, between Exports and Results", names[2:5] == ["Exports", "Schedule", "Results"], names)

        # ---- empty
        page.get_by_test_id("nav-schedule").click()
        page.get_by_test_id("sched-empty").wait_for()
        check("empty: says how to start", "Pick your posting times" in page.get_by_test_id("sched-empty").inner_text())

        # ---- Settings › Posting schedule
        page.goto(url + "/#settings/schedule")
        card = page.get_by_test_id("sched-card-tiktok")
        card.wait_for()
        panel = page.get_by_test_id("set-schedule")
        helps = panel.locator(".help-dot").evaluate_all("bs => bs.map(b => b.dataset.help)")
        check("settings: every setting that isn't obvious explains itself",
              all(x in helps for x in ("Post at", "At most a day", "At least apart", "Posts missed while Clip Radar was closed", "Also tell me on Discord")), helps)
        bubbles = panel.locator(".tip-bubble").evaluate_all("bs => bs.map(b => b.textContent)")
        check("settings: the gap's explanation", any("never go out closer than this" in b for b in bubbles), bubbles)
        with page.expect_response(lambda r: r.url.endswith("/api/schedule/rules")):
            page.get_by_test_id("sched-on-tiktok").check()
        page.get_by_test_id("sched-add-time-tiktok").click()
        page.get_by_test_id("sched-time-input-tiktok").fill(POST_AT)
        with page.expect_response(lambda r: r.url.endswith("/api/schedule/rules")):
            page.get_by_test_id("sched-time-ok-tiktok").click()
        page.wait_for_function("document.querySelectorAll('[data-testid=sched-time-tiktok]').length === 1")
        check("settings: a time added", schedule.load()["platforms"]["tiktok"]["times"] == [POST_AT], schedule.load()["platforms"]["tiktok"])
        with page.expect_response(lambda r: r.url.endswith("/api/schedule/rules")):
            card.get_by_role("button", name="Sunday").click()
        check("settings: a day turned off", 6 not in schedule.load()["platforms"]["tiktok"]["days"])
        with page.expect_response(lambda r: r.url.endswith("/api/schedule/rules")):
            card.get_by_role("button", name="Sunday").click()
        page.wait_for_timeout(500)
        check("settings: and on again (a later change wins over an earlier read)", schedule.load()["platforms"]["tiktok"]["days"] == [0, 1, 2, 3, 4, 5, 6],
              schedule.load()["platforms"]["tiktok"]["days"])
        check("settings: the page agrees", card.get_by_role("button", name="Sunday").get_attribute("aria-pressed") == "true")
        page.get_by_test_id("sched-free-tiktok").wait_for()
        check("settings: the next free times follow", "Next free times" in page.get_by_test_id("sched-free-tiktok").inner_text())

        # ---- Exports: Schedule on a clip, the one-time question first
        page.goto(url + "/#exports")
        page.locator("[data-testid=export-row]", has_text="Chat lost it").first.click()
        box = page.get_by_test_id("sched-box")
        box.wait_for()
        hints = box.locator(".tip-bubble").evaluate_all("bs => bs.map(b => b.textContent)")
        check("exports: TikTok, Shorts and Both explain themselves", len(hints) == 3 and "next free TikTok time" in hints[0], hints)
        box.get_by_role("radio", name="TikTok").click()
        page.get_by_test_id("tt-caption").fill("Typed just now #fyp")        # and Schedule pressed straight after (6.63.0)
        page.get_by_test_id("sched-add").click()
        page.get_by_test_id("confirm-yes").wait_for()
        check("exports: the caption typed in the panel is the one scheduled", find("s0")["post"] == "Typed just now #fyp", find("s0")["post"])
        check("exports: the first time, it asks that Clip Radar may post for you",
              "even though Press Post for me is off" in page.locator(".modal").inner_text())
        page.get_by_test_id("confirm-yes").click()
        # then, where Clip Radar can start with Windows, whether it should: "Not now" leaves Windows alone
        page.locator(".modal", has_text="Open Clip Radar when Windows starts?").wait_for(timeout=10000)
        check("exports: then it asks whether to open Clip Radar when Windows starts", True)
        page.get_by_role("button", name="Not now").click()
        page.wait_for_function("document.querySelector('[data-testid=export-sched]')?.textContent.startsWith('TikTok')", timeout=15000)
        check("exports: Not now leaves Windows' startup list alone", RUN_KEY["sets"] == [] and not RUN_KEY["on"], RUN_KEY)
        it = find("s0")
        p0 = it["sched"]["tiktok"]
        check("exports: scheduled at the next free time", p0["local"].endswith("T" + POST_AT) and p0["state"] == "scheduled", p0)
        check("exports: the Posted column says when", POST_AT not in page.get_by_test_id("export-sched").first.inner_text()
              and POST_AT_12 in page.get_by_test_id("export-sched").first.inner_text(), page.get_by_test_id("export-sched").first.inner_text())

        # ---- Schedule all
        sa = page.get_by_test_id("schedule-all")
        sa.wait_for()
        check("exports: Schedule all counts the clips left", "(2)" in sa.inner_text(), sa.inner_text())
        sa.click()
        page.get_by_test_id("confirm-yes").click()
        page.wait_for_function("document.querySelectorAll('[data-testid=export-sched]').length === 3", timeout=15000)
        days = sorted(find(x)["sched"]["tiktok"]["local"] for x in ("s0", "s1", "s2"))
        check("Schedule all: one a day at the only posting time, never two at once", len({d[:10] for d in days}) == 3, days)

        # ---- the Schedule screen
        page.get_by_test_id("nav-schedule").click()
        page.get_by_test_id("sched-list").wait_for()
        rows = page.get_by_test_id("sched-row")
        check("schedule: a row per post", rows.count() == 3, rows.count())

        # 6.23.0: the week: a post dragged to a free time with the mouse goes there, and Undo brings it back
        check("schedule: opens on the week, seven days", page.get_by_test_id("wk-day").count() == 7)
        last = rows.last
        moved, was = last.get_attribute("data-id"), sorted(find(x)["sched"]["tiktok"]["local"] for x in ("s0", "s1", "s2"))[-1]
        slot = page.get_by_test_id("wk-free").last
        to = slot.get_attribute("data-at")
        last.drag_to(slot)
        page.locator(".toast", has_text="Moved to").wait_for(timeout=10000)
        now_at = {find(x)["sched"]["tiktok"]["id"]: find(x)["sched"]["tiktok"]["local"] for x in ("s0", "s1", "s2")}
        check("schedule: dragged to a free time, it's there", now_at[moved] == to, (now_at, moved, to))
        page.get_by_role("button", name="Undo").click()
        deadline = time.time() + 10
        while time.time() < deadline and was not in [find(x)["sched"]["tiktok"]["local"] for x in ("s0", "s1", "s2")]:
            time.sleep(0.2)
        check("schedule: Undo puts it back", was in [find(x)["sched"]["tiktok"]["local"] for x in ("s0", "s1", "s2")], was)
        page.locator(".view-head").get_by_role("radio", name="List").click()
        check("schedule: the first is next, with its sign-in check", "Sign-in check at" in rows.first.inner_text(), rows.first.inner_text())
        check("schedule: Pause posting explains itself", "Stops every scheduled post" in " ".join(page.locator(".view-head .tip-bubble").all_text_contents()))

        # ---- the clock at the posting time: checked, posted, Press Post for me still off
        slot = p0["slot"]
        p0["go"] = slot                                     # no random minutes for the test
        post("/api/test/clock", {"now": slot - 9 * 60})
        deadline = time.time() + 90
        while time.time() < deadline and not p0.get("checked"):
            time.sleep(0.5)
        check("the sign-in check ran (nothing typed, nothing pressed)", p0.get("checked") and not FAKE.posted, (p0, FAKE.posted))
        post("/api/test/clock", {"now": slot + 5})
        deadline = time.time() + 150
        while time.time() < deadline and p0["state"] != "posted":
            time.sleep(1)
            post("/api/test/clock", {"now": slot + 5 + (150 - (deadline - time.time()))})
        check("at its time: posted on TikTok", p0["state"] == "posted" and len(FAKE.posted) == 1, (p0, FAKE.posted))
        check("with its caption", FAKE.posted and "Typed just now #fyp" in json.dumps(FAKE.posted[0]), FAKE.posted)
        check("Settings › TikTok's Press Post for me is still off", studio_auto.load_settings()["press_post"] is False)
        check("the item says Posted, for Exports", find("s0")["handoff"]["auto"] == "posted", find("s0").get("handoff"))
        page.wait_for_function("[...document.querySelectorAll('[data-testid=sched-row]')].some(r => r.dataset.state === 'posted')", timeout=15000)
        check("schedule: the row says Posted", True)

        # ---- signed out at the check: Needs you, the badge, the toast
        p1 = find("s1")["sched"]["tiktok"]
        p1["go"] = p1["slot"]
        real_check = studio_auto.check_page
        studio_auto.check_page = lambda site, url, **k: {"signed_in": False, "ok": False}
        post("/api/test/clock", {"now": p1["slot"] - 9 * 60})
        time.sleep(1)
        post("/api/test/clock", {"now": p1["slot"] - 3 * 60})
        deadline = time.time() + 30
        while time.time() < deadline and p1["state"] != "needs":
            time.sleep(0.5)
            post("/api/test/clock", {"now": p1["slot"] - 2 * 60})
        studio_auto.check_page = real_check
        check("signed out: Needs you, nothing uploaded", p1["state"] == "needs" and "signed out" in p1["why"] and len(FAKE.posted) == 1, p1)
        page.wait_for_selector("[data-testid=badge-schedule]", timeout=15000)
        check("the rail's Schedule shows a red badge", "err" in page.get_by_test_id("badge-schedule").get_attribute("class")
              and page.get_by_test_id("badge-schedule").get_attribute("aria-label") == "1 post needs you")
        page.get_by_test_id("sched-needs").wait_for(timeout=15000)
        check("schedule: Needs you at the top, saying why", "signed out of TikTok" in page.get_by_test_id("sched-needs").inner_text())
        page.wait_for_selector(".toast.err", timeout=20000)
        check("a toast says a post needs you", "needs you" in page.locator(".toast.err").first.inner_text())
        shots = os.environ.get("CLIPRADAR_SHOT_DIR")
        if shots:
            page.screenshot(path=os.path.join(shots, "schedule_needs.png"))

        # ---- Unschedule, from the keyboard
        page.get_by_test_id("sched-list").focus()
        n0 = page.get_by_test_id("sched-row").count()
        page.keyboard.press("Delete")
        page.wait_for_function(f"document.querySelectorAll('[data-testid=sched-row]').length === {n0 - 1}", timeout=10000)
        check("Delete unschedules the selected post, with Undo", page.locator(".toast", has_text="Unscheduled").count() >= 1)

        # ---- 6.0.0: hands-free scheduling is gone: no setting, and a clip that renders isn't scheduled on its own
        page.goto(url + "/#settings/schedule")
        page.get_by_test_id("sched-discord").wait_for()
        check("hands-free: no setting in Settings > Schedule", page.get_by_test_id("sched-handsfree").count() == 0
              and "hands-free" not in page.get_by_test_id("set-schedule").inner_text().lower())
        import autopilot  # noqa: E402
        tmp2 = tempfile.mkdtemp(prefix="vc_hf_")

        def rendered(iid, title, **kw):
            clip = os.path.join(tmp2, f"{iid}.mp4")
            with open(clip, "wb") as f:
                f.write(os.urandom(50_000))
            it = dict({"id": iid, "pid": "p9", "clip_id": 90 + len(iid), "rank": 1, "start": 0.0, "end": 12.0, "title": title,
                       "post": f"{title} #twitch", "thumb": "", "status": "done", "platform": "tiktok", "stage": "done",
                       "progress": 1.0, "step": "Done", "error": "", "path": clip, "name": f"{iid}.mp4", "folder": tmp2,
                       "created": time.time(), "opts": {}, "auto": True, "history": [], "safety": {"level": "clean", "flags": []}}, **kw)
            with server.queue_lock:
                server.queue.append(it)
            autopilot.render_done(it)
            return it
        ok_it = rendered("hf1", "Rendered win")
        check("hands-free: a clip that renders waits for you to schedule it", not ok_it.get("sched"), ok_it.get("sched"))
        page.goto(url + "/#schedule")
        page.get_by_test_id("sched-rules").wait_for(timeout=10000)
        check("schedule: no hands-free line or held list", page.get_by_test_id("sched-hf").count() == 0
              and page.get_by_test_id("sched-held").count() == 0)

        # ---- 5.13.0: Who posts it: TikTok's own schedule, set in Clip Radar's TikTok window on the stand-in page
        page.goto(url + "/#settings/schedule")
        who = page.get_by_test_id("sched-who-tiktok")
        who.wait_for()
        check("who posts it: Clip Radar by default", who.get_by_role("radio", name="Clip Radar").get_attribute("aria-checked") == "true")
        whints = who.locator(".tip-bubble").evaluate_all("bs => bs.map(b => b.textContent)")
        check("who posts it: TikTok's own schedule is explained, and says it's new", any("New in 5.13" in h for h in whints), whints)
        with page.expect_response(lambda r: r.url.endswith("/api/schedule/rules")):
            who.get_by_role("radio", name="TikTok (new)").click()
        check("who posts it: TikTok, saved", schedule.load()["platforms"]["tiktok"]["who"] == "native")
        nat = rendered("nat1", "Native one", auto=False)
        when = schedule.epoch_to_local(poster.now() + 2 * 86400)[:11] + POST_AT
        post("/api/schedule/add", {"item": "nat1", "where": "tiktok", "at": when, "force": True})
        pn = find("nat1")["sched"]["tiktok"]
        n_posted = len(FAKE.posted)
        post("/api/test/clock", {"now": poster.now() + 60})
        deadline = time.time() + 120
        while time.time() < deadline and pn["state"] != "handed":
            time.sleep(1)
            post("/api/test/clock", {"now": poster.now() + 1})
        check("handed to TikTok's own schedule, set in Clip Radar's TikTok window", pn["state"] == "handed", pn)
        # (Who posts it applies to every TikTok post not handed over yet: earlier ones in this test move too; only this
        # clip's is checked here)
        got = [x for x in FAKE.posted[n_posted:] if x["name"] == "nat1.mp4"]
        hm = when[11:16]
        want_time = twelve_hour(hm)
        check("TikTok has it for that day and time, and it wasn't posted now",
              len(got) == 1 and got[0].get("scheduled_for", "").endswith(want_time) and got[0]["scheduled_for"].startswith(f"{when[5:7]}/{when[8:10]}/"),
              got)
        check("the clip's record says it's in TikTok's schedule", find("nat1")["handoff"]["auto"] == "scheduled", find("nat1").get("handoff"))
        page.goto(url + "/#schedule/" + pn["id"])
        page.locator("[data-testid=sched-row][data-state=handed]").first.wait_for(timeout=15000)
        check("schedule: the row says it's in TikTok's schedule", "TikTok\u2019s schedule" in page.locator("[data-testid=sched-row][data-state=handed]").first.inner_text())
        page.locator("[data-testid=sched-row][data-state=handed]").first.click()
        check("schedule: only Forget it here, saying TikTok still posts it",
              page.get_by_test_id("sched-forget").count() == 1 and page.get_by_test_id("sched-post-now").count() == 0
              and "won't post it itself" in page.get_by_test_id("sched-handed").inner_text())
        n_posted = len(FAKE.posted)
        post("/api/test/clock", {"now": pn["slot"] + 5 * 60})
        time.sleep(2)
        check("at its time, Clip Radar doesn't post it itself",
              not [x for x in FAKE.posted[n_posted:] if x["name"] == "nat1.mp4"] and pn["state"] == "handed", (pn, FAKE.posted[n_posted:]))
        check("no errors in the page", not errors, errors)
    finally:
        poster.NOW[0] = None
        page.close()
        browser.close()

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
