"""
The new UI's Home screen against the real server and a real video, in a real browser: it's the
default screen, Find clips opens a video with the options you chose, Running now shows it,
and when it's ready the video opens in Review with
its clips. Recent then lists it, and the settings you picked are remembered.

Needs the React build (cd web && npm run build), FFmpeg and Playwright; skipped without them.

  python tests/test_web_home.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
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
if not shutil.which("ffmpeg"):
    print("SKIPPED: FFmpeg isn't installed")
    sys.exit(0)

import server  # noqa: E402

if not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED: the React UI isn't built (cd web && npm ci && npm run build)")
    sys.exit(0)

from browser import launch  # noqa: E402

tmp = tempfile.mkdtemp(prefix="vc_webhome_")
vod = os.path.join(tmp, "home_test.mp4")
# quiet noise with four loud bursts: moments to suggest (the same source tests/test_ui.py uses)
loud = "+".join(f"between(t,{t},{t + 2})" for t in (20, 45, 70, 95))
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=330",
                "-f", "lavfi", "-i", "anoisesrc=d=330:a=0.02", "-af", f"volume='if({loud},40,1)':eval=frame",
                "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", vod], check=True)
srv, url = server.start(7997)

with sync_playwright() as pw:
    browser = launch(pw)
    if browser is None:
        print("SKIPPED: no Chromium-based browser (set CLIPRADAR_BROWSER)")
        server.SHUTTING_DOWN[0] = True
        srv.shutdown()
        sys.exit(0)
    page = browser.new_page(viewport={"width": 1366, "height": 860})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(url + "/next/")
    page.wait_for_selector("[data-testid=find-clips]", timeout=15000)
    check("Home is the new UI's first screen", page.locator("h1", has_text="Drop a stream in").count() == 1)
    bg = page.evaluate("getComputedStyle(document.querySelector('[data-testid=find-clips]')).backgroundColor")
    check("Find clips is the accent green (DESIGN.md)", bg.replace(" ", "") == "rgb(47,227,111)", bg)
    check("one main action on the screen", page.locator(".home .btn.primary").count() == 1)
    # 6.21.0: one box for any link: the switch and the button follow it
    page.fill("[data-testid=source-input]", "twitch.tv/nova")
    check("a channel link turns to live clipping", page.inner_text("[data-testid=find-clips]") == "Start live clipping")
    page.click("[data-testid=home-change]")
    check("with the live settings under Change", page.get_by_role("group", name="Live clipping settings").count() == 1)
    page.click("[data-testid=home-change]")
    page.fill("[data-testid=source-input]", "https://www.twitch.tv/videos/1")
    check("a past stream's link turns back to Find clips", page.inner_text("[data-testid=find-clips]") == "Find clips")
    page.fill("[data-testid=source-input]", "")
    check("a new install isn't shown a row of zeros", page.locator(".counts").count() == 0
          and "Paste a link above" in page.inner_text("[data-testid=streams-empty]"))
    check("no tools banner when the tools are there", page.locator("[data-testid=tools-banner]").count() == 0)

    # choices made here are remembered
    page.click("[data-testid=home-change]")        # folded into one line until opened
    vodcard = page.get_by_role("group", name="Finished video settings")
    vodcard.get_by_label("Clips to suggest").select_option("5")
    vodcard.get_by_label("Stream type").select_option("gaming")
    page.set_viewport_size({"width": 1536, "height": 830})  # 1080p desktop at 125% scaling, minus window chrome
    low = vodcard.get_by_role("slider", name="Minimum clip length")
    high = vodcard.get_by_role("slider", name="Maximum clip length")
    track = high.bounding_box()
    assert track is not None
    page.mouse.move(track["x"] + 12 + (track["width"] - 24) * (117 / 297), track["y"] + track["height"] / 2)
    page.mouse.down()
    page.mouse.move(track["x"] + track["width"] - 12, track["y"] + track["height"] / 2, steps=15)
    page.mouse.up()
    low.press("ArrowRight")
    check("both handles work and five minutes fits at 1080p with scaling",
          low.input_value() == "16" and high.input_value() == "300"
          and vodcard.evaluate("el => el.scrollWidth <= el.clientWidth"),
          (low.input_value(), high.input_value()))
    low.press("End")
    check("the two handles can meet at five minutes", low.input_value() == high.input_value() == "300")
    knob_y = track["y"] + track["height"] / 2
    knob_x = track["x"] + track["width"] - 12
    page.mouse.move(knob_x, knob_y)
    page.mouse.down()
    page.mouse.move(knob_x - 40, knob_y, steps=8)
    page.mouse.up()
    check("dragging matched handles apart moves the correct bound",
          int(low.input_value()) < 300 and high.input_value() == "300")
    low.press("End")

    page.screenshot(path=os.environ.get("CLIPRADAR_SHOT") or os.path.join(tmp, "home.png"), full_page=True)
    page.fill("[data-testid=source-input]", vod)
    page.click("[data-testid=find-clips]")
    page.wait_for_selector("[data-testid=vod-job]", timeout=15000)
    check("Find clips shows its progress", True)
    # 5.29.1: running, or (a quick file) already under Finished and stopped, folded away
    page.wait_for_selector("[data-testid=running-now] [data-testid=source-row]", state="attached", timeout=15000)
    check("and Running now lists the video", "home_test" in (page.locator("[data-testid=running-now]").text_content() or ""))

    # ready: this UI's Review opens with its clips
    page.wait_for_function("location.hash.startsWith('#review/')", timeout=180000)
    page.wait_for_selector("[data-testid=batch-bar]", state="visible", timeout=60000)
    clips = page.evaluate("ClipRadarTest.clips()")
    check("the finished video opens in Review with its clips", 1 <= len(clips) <= 5, clips)
    project = server.projects[page.evaluate("ClipRadarTest.open().id")]
    check("a five-minute automatic clip reaches Moments",
          any(round(c["end"] - c["start"], 2) == 300 for c in project["clips"]))
    check("and it's this UI's Review", "/next/" in page.url and page.evaluate("ClipRadarTest.open().kind") == "vod", page.url)
    stored = page.evaluate("({count: localStorage.getItem('vc_count2'), preset: localStorage.getItem('vc_preset'),"
                           " cw: localStorage.getItem('vc_cw'), src: localStorage.getItem('vc_src')})")
    check("the options picked are remembered",
          stored["count"] == '"5"' and stored["preset"] == '"gaming"' and stored["cw"] == "55"
          and json.loads(stored["src"]) == vod, stored)
    job = next((j for j in server.jobs.values() if j["kind"] == "analyze"), {})
    check("the server was asked with those options", (job.get("body") or {}).get("count") == 5
          and (job.get("body") or {}).get("detect", {}).get("preset") == "gaming", (job.get("body") or {}))
    det = job["body"]["detect"]
    check("Find clips sends the selected range in automatic mode",
          job["body"]["length"] == 0 and (det["min_len"], det["max_len"]) == (300, 300), det)

    # back in the new UI: Recent has it, and a click opens it again (no second download)
    # saved now: the usual save comes a moment later, and Home asks for its list only every 30 s
    server.save_project(page.evaluate("ClipRadarTest.open().id"))
    page.goto(url + "/next/#home")
    page.wait_for_selector("[data-testid=recent-row]", timeout=15000)
    check("Your streams lists the video", "home_test" in page.locator("[data-testid=recent-table]").inner_text())
    pic = page.locator("[data-testid=recent-row] img")
    page.wait_for_function("document.querySelector('[data-testid=recent-row] img')?.naturalWidth > 0", timeout=15000)
    check("with its picture and its signal", pic.count() == 1 and page.locator("[data-testid=recent-row] .sig.hot").get_attribute("d") != "")
    todo = page.locator("[data-testid=count-todo] b").inner_text()
    check("and the clips to go through are counted", todo == str(len(clips)), (todo, len(clips)))
    for width, height in ((1920, 1009), (1280, 650), (650, 510), (2400, 1250)):
        page.set_viewport_size({"width": width, "height": height})
        layout = page.evaluate("""() => {
          const main = document.querySelector('.main'), rail = document.querySelector('.rail');
          const bar = document.querySelector('.status-bar');
          main.scrollTop = main.scrollHeight;
          const rect = bar.getBoundingClientRect(), box = document.querySelector('.app').getBoundingClientRect();
          return {x: document.documentElement.scrollWidth, y: document.documentElement.scrollHeight,
                  rail: rail.getBoundingClientRect().top, bottom: rect.bottom, app: box.bottom, barH: rect.height,
                  menu: innerWidth > 720 ? rail.scrollHeight - rail.clientHeight : 0, side: main.scrollWidth - main.clientWidth};
        }""")
        check(f"Home shell stays in the viewport at {width}x{height}",
              layout["x"] == width and layout["y"] == height and abs(layout["rail"]) < 2
              and abs(layout["bottom"] - height) < 2 and layout["side"] == 0, layout)
        check(f"the whole menu fits at {width}x{height}", layout["menu"] <= 1, layout)
    page.set_viewport_size({"width": 1280, "height": 800})
    page.locator("[data-testid=recent-open]").first.click()
    page.wait_for_function("location.hash.startsWith('#review/')", timeout=60000)
    page.wait_for_selector("[data-testid=batch-bar]", state="visible", timeout=60000)
    check("one of Your streams opens again in Review", len(page.evaluate("ClipRadarTest.clips()")) >= 1)
    check("no errors in the page", not errors, errors[:5])
    browser.close()

server.SHUTTING_DOWN[0] = True
srv.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
