"""
The Results screen (5.10.0, docs/plans/learning-from-views.md phase 2) against the real server in a real browser: the
rail entry and its badge for a link that's needed, picking the post Clip Radar found on the profile, a post's chart and
numbers, Stop tracking, Change link, the platform filter, and Exports' See its views in Results. No network: the collector's
yt-dlp is swapped for one that reads nothing.

Needs the React build (cd web && npm run build) and Playwright; skipped without them.

  python tests/test_web_results.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from datetime import date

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

import performance  # noqa: E402
import server  # noqa: E402
from browser import launch  # noqa: E402

if not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED: the React UI isn't built (cd web && npm ci && npm run build)")
    sys.exit(0)

performance.READER = lambda kind, url: (None, "no network in the test")
srv, url = server.start(7997)
NOW = time.time()
D = 86400

d = performance._load()
d["accounts"]["tiktok:A"] = {"platform": "tiktok", "ids": ["A"], "handles": ["nova"], "name": "@nova", "first": NOW - 30 * D}
d["accounts"]["youtube:B"] = {"platform": "youtube", "ids": ["B"], "handles": ["NovaClips"], "name": "Nova Clips", "first": NOW - 30 * D}
for i in range(7):
    v = 1000 * (i + 1)
    d["posts"][f"tiktok:771400000000000{i:04d}"] = {
        "platform": "tiktok", "video_id": f"771400000000000{i:04d}", "url": f"https://www.tiktok.com/@nova/video/771400000000000{i:04d}",
        "account": "tiktok:A", "posted_at": NOW - (20 - i) * D, "state": "done", "missed": [], "how": "studio",
        "snaps": [{"m": m, "age_h": h, "views": int(v * f), "likes": int(v * f) // 10, "comments": 3, "t": NOW}
                  for m, h, f in (("1h", 1, 0.1), ("1d", 24, 0.5), ("3d", 72, 0.9), ("7d", 168, 1.0))],
        "clip": {"title": f"Clip number {i}", "streamer": "nova_plays", "length": 27, "title_from": "said", "score": 80,
                 "feat": {"chat": 2.0, "laugh": 0.9}}}
d["posts"]["youtube:Qx81abcdefg"] = {"platform": "youtube", "video_id": "Qx81abcdefg", "url": "https://www.youtube.com/shorts/Qx81abcdefg",
                                      "account": "youtube:B", "posted_at": NOW - 2 * D, "state": "collecting", "missed": [],
                                      "snaps": [{"m": "1d", "age_h": 24, "views": 3100, "likes": 90, "comments": 4, "t": NOW}],
                                      "clip": {"title": "A Short", "streamer": "jessjams", "length": 40}}
needed = {"id": "need1", "pid": "p", "status": "done", "stage": "done", "start": 0.0, "end": 33.0, "history": [], "platform": "tiktok",
          "title": "When the lag hits", "post": "#rhinogg", "streamer": "rhinogg", "source_title": "finals",
          "handoff": {"at": NOW - 3600},
          "posts": {"tiktok": {"state": "needed", "at": NOW - 3600, "why": "by_hand", "finds": 1, "searched": NOW - 600,
                               "candidates": [{"video_id": "7714999999999999999", "caption": "When the lag hits #rhinogg", "at": NOW - 3000,
                                               "length": 33, "sim": 1.0, "sure": True}]}}}
posted = {"id": "pst1", "pid": "p", "status": "done", "stage": "done", "start": 0.0, "end": 27.0, "history": [], "platform": "tiktok",
          "title": "Clip number 6", "streamer": "nova_plays", "handoff": {"at": NOW - 14 * D, "auto": "posted"},
          "posts": {"tiktok": {"state": "found", "key": "tiktok:7714000000000000006", "how": "studio",
                               "url": "https://www.tiktok.com/@nova/video/7714000000000000006"}}}
with server.queue_lock:
    server.queue.extend([needed, posted])
performance.ITEMS = lambda: list(server.queue)

try:
    with sync_playwright() as pw:
        browser = launch(pw)
        if not browser:
            print("SKIPPED: no Chromium-based browser (set CLIPRADAR_BROWSER)")
            sys.exit(0)
        page = browser.new_page(viewport={"width": 1366, "height": 860})
        lost = []       # a stylesheet that failed to load once showed up on CI as a wrong layout, far below
        page.on("requestfailed", lambda r: lost.append((r.url, r.failure)) if "/assets/" in r.url else None)
        page.on("response", lambda r: lost.append((r.url, r.status)) if "/assets/" in r.url and r.status >= 400 else None)
        page.goto(url + "/next/#home")
        rail = page.get_by_test_id("nav-results")
        rail.wait_for()
        check("the page's script and stylesheet loaded", not lost and page.evaluate("document.styleSheets.length") > 0, lost)
        names = page.eval_on_selector_all("nav.rail a", "as => as.map(a => a.querySelector('span').textContent)")
        check("Results is in the rail, after Exports and Schedule", names[:5] == ["Home", "Moments", "Exports", "Schedule", "Results"], names)
        page.wait_for_function("document.querySelector('[data-testid=nav-results] .badge')?.textContent === '1'", timeout=15000)
        check("its badge counts the links needed", rail.locator(".badge").get_attribute("aria-label") == "1 links needed")

        rail.click()
        # 5.29.1: Results doesn't open on a needed link by itself while there are posts to show; the notice's Show does
        page.wait_for_selector("[data-testid=results-needed]")
        if not page.query_selector("[data-testid=results-need]"):
            page.get_by_test_id("results-needed").get_by_role("button", name="Show").click()
        page.wait_for_selector("[data-testid=results-need]")
        check("a link needed is shown from the notice, with what was found on the profile",
              "When the lag hits #rhinogg" in page.get_by_test_id("results-candidates").inner_text())
        page.get_by_test_id("results-candidates").get_by_role("button", name="This one").click()
        page.wait_for_function("!document.querySelector('[data-testid=results-need]')", timeout=15000)
        with server.queue_lock:
            ln = needed["posts"]["tiktok"]
        check("'This one' links the post", ln.get("state") == "found" and ln.get("key") == "tiktok:7714999999999999999", ln)
        check("... and it's tracked from then on", "tiktok:7714999999999999999" in performance._load()["posts"])

        page.goto(url + "/next/#results/tiktok:7714000000000000006")
        page.wait_for_selector("[data-testid=results-chart]")
        label = page.get_by_test_id("results-chart").get_attribute("aria-label")
        check("#results/<key> opens that post, its chart said in words", label.startswith("Views in the first week: 700 after 1 hour")
              and "7k after 7 days" in label, label)
        row = page.locator("[data-testid=results-row][data-key='tiktok:7714000000000000006']")
        check("the 7th post is compared with the 6 before it", "Better than 100%" in row.inner_text(), row.inner_text())
        first = page.locator("[data-testid=results-row][data-key='tiktok:7714000000000000000']")
        check("an account's first posts aren't compared yet", "Week done" in first.inner_text(), first.inner_text())

        # 6.25.0: one big number, then the posts from best to worst; picked from the keyboard too, nothing cut off at any size
        rows = page.eval_on_selector_all("[data-testid=results-row]", "rs => rs.map(r => r.dataset.key)")
        check("the list is best first", rows[:2] == ["tiktok:7714000000000000006", "tiktok:7714000000000000005"], rows)
        check("the big number adds up the posts listed", "31.1k" in page.get_by_test_id("results-total").inner_text(),
              page.get_by_test_id("results-total").inner_text())
        page.get_by_role("button", name="Clip number 3").focus()
        page.keyboard.press("Enter")
        page.wait_for_function("location.hash === '#results/tiktok:7714000000000000003'")
        check("a row opens from the keyboard", "Clip number 3" in page.get_by_test_id("results-detail").inner_text())
        page.get_by_role("radio", name="Newest first").click()
        page.get_by_test_id("results-day").first.wait_for()
        rows = page.eval_on_selector_all("[data-testid=results-row]", "rs => rs.map(r => r.dataset.key)")
        check("newest first goes by day", rows.index("youtube:Qx81abcdefg") < rows.index("tiktok:7714000000000000006"), rows)
        page.get_by_role("radio", name="Best first").click()
        for w, h in ((1920, 1080), (1366, 768), (1024, 680), (390, 844)):
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(150)
            over = page.evaluate("""() => { const m = document.querySelector('.main'); return [m.scrollWidth - m.clientWidth,
                [...document.querySelectorAll('.rs-row')].filter(r => r.scrollWidth > r.clientWidth + 1).length] }""")
            check(f"nothing sticks out at {w} wide", over == [0, 0], over)
        page.set_viewport_size({"width": 1366, "height": 860})
        first_box = page.locator(".rs-row").last.bounding_box()
        page.locator(".rs-row").last.click()
        panel_box = page.get_by_test_id("results-detail").bounding_box()
        check("the picked post stays in view beside a row far down", first_box is not None and panel_box is not None
              and 0 <= panel_box["y"] < 400, panel_box)
        page.get_by_role("button", name="Clip number 6").click()
        page.wait_for_function("document.querySelector('[data-testid=results-detail]')?.textContent.includes('Clip number 6')")

        page.set_viewport_size({"width": 1920, "height": 1080})
        search = page.get_by_role("searchbox", name="Search your posts")
        daily = page.get_by_test_id("results-daily-activity")
        for zoom in (1, 1.25):
            page.locator("body").evaluate("(body, zoom) => { body.style.zoom = zoom }", zoom)
            search.scroll_into_view_if_needed()
            box = search.bounding_box()
            check(f"the search fits at 1080p with {zoom:.0%} scaling",
                  box is not None and box["x"] >= 0 and box["x"] + box["width"] <= 1920)
            chart = daily.get_by_role("img").bounding_box()
            panel = daily.bounding_box()
            check(f"daily activity fits at 1080p with {zoom:.0%} scaling",
                  chart is not None and panel is not None and chart["width"] <= panel["width"] + 1)
        page.locator("body").evaluate("body => { body.style.zoom = '' }")
        daily.get_by_text("Daily numbers and coverage").click()
        check("daily view coverage lists every calendar date", daily.locator("tbody tr").count() == 30)
        daily.get_by_text("Daily numbers and coverage").click()
        search.fill("zzzzz")
        page.get_by_text("No posts match your search.").wait_for()
        check("search hides the rows and keeps the report open",
              not page.get_by_test_id("results-row").count() and page.get_by_test_id("results-chart").is_visible())
        search.fill("")
        first.wait_for()
        page.set_viewport_size({"width": 1366, "height": 860})

        page.get_by_role("button", name="Change link").click()
        page.get_by_label("The link to the post").fill("https://www.youtube.com/shorts/Qx81abcdefg")
        page.get_by_role("button", name="Save link").click()
        page.wait_for_selector("[data-testid=results-detail] [role=alert]")
        check("Change link refuses a link from the other site", "YouTube link" in page.locator("[data-testid=results-detail] [role=alert]").inner_text())
        page.get_by_label("The link to the post").fill("https://www.tiktok.com/@nova/video/7714000000000000777")
        page.get_by_role("button", name="Save link").click()
        page.wait_for_function("location.hash === '#results/tiktok:7714000000000000777'", timeout=15000)
        check("Change link moves the post and its clip's link", "tiktok:7714000000000000777" in performance._load()["posts"]
              and posted["posts"]["tiktok"]["key"] == "tiktok:7714000000000000777", posted["posts"])

        page.get_by_test_id("results-stop").click()
        page.wait_for_function("[...document.querySelectorAll('[data-testid=results-row]')].some(r => r.textContent.includes('Not tracked'))",
                               timeout=15000)
        check("Stop tracking", performance._load()["posts"]["tiktok:7714000000000000777"]["state"] == "stopped")

        page.get_by_role("radio", name="YouTube Shorts").click()
        page.wait_for_function("[...document.querySelectorAll('[data-testid=results-row]')].every(r => r.dataset.key.startsWith('youtube:'))",
                               timeout=15000)
        check("the platform filter shows YouTube Shorts only", page.locator("[data-testid=results-row]").count() == 1)
        page.get_by_role("radio", name="Both").click()

        page.goto(url + "/next/#exports")
        page.locator("[data-testid=export-row][data-id=pst1]").click()
        page.get_by_role("link", name="See its views in Results").click()     # 5.14.0: in the post's link box
        page.wait_for_selector("[data-testid=results-detail]")
        check("Exports › See its views in Results opens the post", page.evaluate("location.hash") == "#results/tiktok:7714000000000000777",
              page.evaluate("location.hash"))
        page.set_viewport_size({"width": 1920, "height": 1080})
        page.locator("body").evaluate("body => { body.style.zoom = 1.25 }")
        page.get_by_text("Import a Studio report", exact=True).click()
        page.get_by_label("Report account").select_option("tiktok:A")
        today = date.fromtimestamp(NOW).isoformat()
        page.get_by_label("Report file").set_input_files({
            "name": "Overview.csv", "mimeType": "text/csv",
            "buffer": f"Date,Video Views\n{today},23000\n".encode(),
        })
        rows_before = page.locator("[data-testid=results-row]").count()
        page.get_by_role("button", name="Import report").click()
        page.get_by_text("Imported Overview: 1 day of account figures").wait_for()   # 6.8.0: names the report
        check("importing a report keeps every post in view, YouTube's too (6.6.6)",
              page.locator("[data-testid=results-row]").count() == rows_before
              and page.locator("[data-testid=results-row][data-key^='youtube:']").count() >= 1
              and page.get_by_test_id("results-account").input_value() == "", rows_before)
        page.get_by_test_id("results-account").select_option("tiktok:A")
        daily.get_by_text("Daily numbers and coverage").click()
        daily.get_by_text("23,000 (Studio)", exact=True).wait_for()
        check("Studio report replaces the daily estimate in Results",
              daily.locator("tbody tr").first.get_by_text("23,000", exact=True).count() == 1)
        check("Studio import saves by account", performance._load()["studio_reports"]["tiktok:A"][today] == 23000)
        importer = page.get_by_label("Report account")
        importer.select_option("youtube:B")
        page.get_by_label("Report file").set_input_files({
            "name": "Totals.csv", "mimeType": "text/csv", "buffer": f"Date,Views\n{today},0\n".encode(),
        })
        page.get_by_role("button", name="Import report").click()
        page.get_by_test_id("results-account").select_option("youtube:B")
        daily.get_by_text("0 (Studio)", exact=True).wait_for()
        check("YouTube's reported zero stays distinct from missing data",
              performance._load()["studio_reports"]["youtube:B"][today] == 0)
        browser.close()
finally:
    performance.STOPPED.set()
    server.SHUTTING_DOWN[0] = True
    srv.shutdown()

print("PASSED" if not failures else f"FAILED: {len(failures)}: " + "; ".join(failures))
sys.exit(1 if failures else 0)
