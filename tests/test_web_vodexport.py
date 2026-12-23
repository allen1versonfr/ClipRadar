"""
Export VOD in the new UI against the real server, in a real browser, on generated videos: the open video
is listed, a file on this PC opened only to export is too, the copyright scan's music stretches are shown and
each can be kept, the flagged words queue is shown, the exact preview renders and plays, the export runs and its
file is the whole video with the music muted, and the screen fits a narrow window. The scan's and the flagged words
check's results are put in directly (the sound model and Whisper aren't needed); the previews and export are real.

Needs FFmpeg, the React build (cd web && npm run build) and Playwright; skipped without them.

  python tests/test_web_vodexport.py [--shots DIR]
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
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
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

failures = []
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else ""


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
    print("SKIPPED: FFmpeg isn't on PATH")
    sys.exit(0)

import numpy as np  # noqa: E402

import engine  # noqa: E402
import whisper  # noqa: E402
import server  # noqa: E402

if not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED: the React UI isn't built (cd web && npm ci && npm run build)")
    sys.exit(0)

from browser import launch  # noqa: E402

whisper.whisper_available = lambda: False          # captions aren't what this checks; the flagged words check is put in
srv, url = server.start(7994)


def call(path, body=None):
    rq = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(),
                                headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(rq) as r:
        return json.load(r)


vod = os.path.join(tempfile.mkdtemp(prefix="vc_vx_"), "vod_export_test.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=60",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=60",
                "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", vod], check=True)
job = call("/api/analyze", {"source": vod, "count": 3})["job"]
deadline = time.time() + 180
while time.time() < deadline:
    j = call("/api/job/" + job)
    if j["status"] != "running":
        break
    time.sleep(0.5)
check("the video is analysed", j["status"] == "done", j.get("error"))
pid = j["result"]["pid"]
server.projects[pid]["copyright"] = {"spans": [{"start": 5.0, "end": 15.0, "confidence": 0.92, "speech": 0.0},
                                               {"start": 40.0, "end": 50.0, "confidence": 0.55, "speech": 0.0}], "at": 1.0, "how": "test"}
server.projects[pid]["vod_flags"] = {"flags": [{"id": "x", "start": 20.0, "end": 20.4, "text": "f***", "label": "Swearing",
                                                "cat": "profanity", "context": "oh f*** no", "on": True}],
                                     "at": 2.0, "rules": __import__("safety").rules_sig()}
# a file somewhere else on this PC, opened only to export
other = os.path.join(tempfile.mkdtemp(prefix="vc_vx_other_"), "Other drive stream.mp4")
shutil.copy(vod, other)
opened = call("/api/vodexport/open", {"path": other})["pid"]
check("a file on this PC opens for export", opened in server.projects and server.projects[opened].get("light"))

with sync_playwright() as p:
    browser = launch(p)
    if browser is None:
        print("SKIPPED: no browser for Playwright")
        sys.exit(0)
    page = browser.new_page(viewport={"width": 1366, "height": 860})
    errors: list = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url + "/#vod")
    page.get_by_test_id("vodx-video").first.wait_for()
    check("the open video is listed", "vod_export_test" in page.get_by_test_id("vodx-video").first.inner_text()
          or page.get_by_test_id("vodx-video").count() == 1)
    check("the nav has Export VOD", page.get_by_test_id("nav-vod").get_attribute("aria-current") == "page")
    summary = page.get_by_test_id("vodx-music-summary").inner_text()
    check("the music found is summed up", summary == "2 music stretches, 0:20 in all. All muted.", summary)
    check("both videos are listed", page.get_by_test_id("vodx-video").count() == 2, page.get_by_test_id("vodx-video").count())
    page.get_by_test_id("vodx-video").filter(has_text="vod_export_test").click()
    page.get_by_test_id("vodx-music-summary").wait_for()
    page.get_by_role("radiogroup", name="Music at 0:40").get_by_role("radio", name="Keep").click()
    check("a stretch can be kept", "1 muted, 1 kept" in page.get_by_test_id("vodx-music-summary").inner_text())
    check("the flagged words queue is shown, ticked", page.get_by_test_id("vodx-flag").first.is_checked()
          and "1 flagged word, 1 muted" in page.get_by_test_id("vodx-flag-summary").inner_text())
    page.get_by_role("button", name="0:05 to 0:15 (0:10)").click()
    page.get_by_test_id("vodx-exact-btn").click()
    page.get_by_test_id("vodx-exact").wait_for(timeout=120_000)
    page.wait_for_function("document.querySelector('[data-testid=vodx-exact]').readyState >= 2", timeout=20_000)
    dur = page.evaluate("document.querySelector('[data-testid=vodx-exact]').duration")
    check("the exact preview renders and plays", 9 < dur < 11, dur)
    page.get_by_role("button", name="Back to the video").click()
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, "vodx-preview.png"), full_page=True)
    page.get_by_role("radio", name="480p").click()
    page.get_by_role("radio", name="Fast").click()
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, "vodx-desktop.png"), full_page=True)
    page.get_by_test_id("vodx-export").click()
    page.get_by_test_id("vodx-done").wait_for(timeout=120_000)
    check("the export finishes", "Saved" in page.get_by_test_id("vodx-done").inner_text())
    ex = server.jobs[server.projects[pid]["vodexport_job"]]
    r = ex.get("result") or {}
    info = engine.probe(r.get("path", vod))
    check("the file is the whole video", abs(info["duration"] - 60) < 0.6, info)

    def rms(at, ln=0.5):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at}", "-t", f"{ln}", "-i", r["path"], "-ac", "1",
                              "-f", "f32le", "-"], capture_output=True).stdout
        x = np.frombuffer(raw[: len(raw) // 4 * 4], dtype=np.float32)
        return float(np.sqrt((x ** 2).mean())) if x.size else -1.0
    check("the muted music is silent", rms(8) < 0.005, rms(8))
    check("the kept music plays", rms(44) > 0.05, rms(44))
    check("the ticked flagged word is silent", rms(20.05, 0.3) < 0.005, rms(20.05, 0.3))
    page.get_by_test_id("vodx-youtube").wait_for()
    check("YouTube Studio is offered once it's exported", page.get_by_test_id("vodx-yt-open").is_visible())
    for width, height in ((1920, 1009), (1536, 790), (1280, 650)):
        page.set_viewport_size({"width": width, "height": height})
        hint = page.get_by_text("Shift and drag marks", exact=True).bounding_box()
        widths = page.evaluate("""() => {
            const main = document.querySelector('.main')
            return [document.documentElement.scrollWidth, main.scrollWidth - main.clientWidth]
        }""")
        check(f"VOD timeline hint and upload panel fit at {width}x{height}",
              hint is not None and hint["height"] < 23 and widths == [width, 0], (hint, widths))
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(200)
    wide = page.evaluate("[document.documentElement.scrollWidth, document.querySelector('.main').scrollWidth]")
    check("fits a narrow window", wide[0] <= 390 and wide[1] <= 390, wide)
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, "vodx-phone.png"), full_page=True)
    trim_panel = page.get_by_test_id("vodx-trim")
    trim_panel.get_by_role("button", name="Edit cuts").click()
    page.get_by_test_id("vodx-trim-player").wait_for()
    page.wait_for_function("document.querySelector('[data-testid=vodx-trim-player]').readyState >= 1", timeout=20_000)
    wide = page.evaluate("[document.documentElement.scrollWidth, document.querySelector('.main').scrollWidth]")
    check("cut editor and exported video preview fit the narrow window", wide[0] <= 390 and wide[1] <= 390, wide)
    original = server.projects[pid]["vod_out"]
    trim_panel.get_by_label("Start (seconds)").fill("2.3")
    trim_panel.get_by_label("End (seconds)").fill("5.1")
    trim_panel.get_by_role("button", name="Add cut").click()
    trim_panel.get_by_role("button", name="Save trimmed VOD").click()
    page.wait_for_function("document.querySelectorAll('[data-testid=vodx-done]').length >= 2", timeout=120_000)
    new = server.projects[pid]["vod_out"]
    check("cut editor saves a shorter separate video, keeping the already cleaned export", new != original and os.path.isfile(original)
          and abs(engine.probe(new)["duration"] - (engine.probe(original)["duration"] - 2.8)) < 0.4)
    trim_panel.get_by_role("button", name="Edit cuts").click()
    player = page.get_by_test_id("vodx-trim-player")
    page.wait_for_function("document.querySelector('[data-testid=vodx-trim-player]').readyState >= 2", timeout=20_000)
    player.evaluate("v => { v.currentTime = 2; }")
    page.wait_for_function("""(() => { const v = document.querySelector('[data-testid=vodx-trim-player]');
        return v.readyState >= 2 && !v.seeking && v.currentTime >= 1.9 })()""", timeout=20_000)
    player.evaluate("v => { v.muted = true; return v.play(); }")
    page.wait_for_function("document.querySelector('[data-testid=vodx-trim-player]').currentTime >= 3.5", timeout=20_000)
    check("the new trimmed video plays straight through the cut", player.evaluate("v => !v.error && v.videoWidth > 0"))

    # ---- Split (6.29.0): right-click a segment on the real timelines
    def wait_until(fn, timeout=10):
        end = time.time() + timeout
        while time.time() < end and not fn():
            page.wait_for_timeout(100)
        return fn()

    def right_click(t, row):
        tl = page.get_by_test_id("vodx-timeline")
        tl.scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        a, b, w = tl.evaluate("e => [Number(e.dataset.a), Number(e.dataset.b), e.getBoundingClientRect().width]")
        tl.click(button="right", position={"x": (t - a) / (b - a) * w, "y": row})
        return page.get_by_test_id("ctx-menu")

    def shot(name):
        if os.environ.get("SHOTS"):
            page.screenshot(path=os.path.join(os.environ["SHOTS"], name + ".png"))
    server.projects[pid]["vod_found"] = {"at": 9.0, "heard": "all", "picture": True, "parts": [
        {"start": 0.0, "end": 30.0, "name": "Lunch", "on": True, "quiet": False}, {"start": 30.0, "end": 60.0, "name": "League", "on": True, "quiet": False}]}
    page.set_viewport_size({"width": 1366, "height": 860})
    page.goto(url + "/#home")
    page.goto(url + "/#vod/" + pid)
    page.get_by_test_id("vodx-part").nth(1).wait_for()
    menu = right_click(40, 90)
    shot("split-1-vod")
    menu.get_by_role("menuitem").first.click()
    check("Export VOD: right-click a suggested segment splits it there", wait_until(lambda: page.get_by_test_id("vodx-part").count() == 3)
          and abs(server.projects[pid]["vod_found"]["parts"][1]["end"] - 40) < .3, server.projects[pid]["vod_found"]["parts"])
    check("the new part has a name of its own", wait_until(lambda: page.get_by_role("textbox", name="Name of part 3").input_value() == "League part 2"))
    edit = call("/api/segments/add_many", {"pid": pid, "name": "Splits", "parts": [{"start": 5, "end": 55, "name": "Boss fight"}]})["id"]
    page.goto(url + "/#segments/" + edit)
    page.get_by_test_id("segv-seg").first.wait_for()
    saved = lambda: next(e for e in call("/api/segments")["edits"] if e["id"] == edit)["segments"]  # noqa: E731
    menu = right_click(25, 60)
    box, near = menu.bounding_box(), page.viewport_size
    shot("split-2-segments")
    check("the menu is inside the window", box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= near["width"] and box["y"] + box["height"] <= near["height"], box)
    page.keyboard.press("Escape")
    check("Escape closes it and nothing is split", menu.count() == 0 and page.get_by_test_id("segv-seg").count() == 1)
    right_click(25, 60).get_by_role("menuitem").first.click()
    check("Segments: split where it was right-clicked, and saved", wait_until(lambda: len(saved()) == 2)
          and [s["name"] for s in saved()] == ["Boss fight", "Boss fight part 2"] and saved()[0]["end"] == saved()[1]["start"]
          and abs(saved()[0]["end"] - 25) < .3 and saved()[1]["end"] == 55, saved())
    shot("split-3-done")
    page.keyboard.press("Control+z")
    check("Ctrl+Z puts it back", wait_until(lambda: [(s["start"], s["end"]) for s in saved()] == [(5, 55)]), saved())
    page.get_by_test_id("segv-player").evaluate("v => { v.currentTime = 45 }")
    wait_until(lambda: "0:45" in page.get_by_test_id("segv-split").inner_text())
    page.get_by_test_id("segv-split").click()
    check("the Split button splits at the playhead", wait_until(lambda: len(saved()) == 2) and abs(saved()[1]["start"] - 45) < .3, saved())
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    check("Segments fits a narrow window", page.evaluate("document.documentElement.scrollWidth") <= 390)

    check("no errors in the page", not errors, errors)
    browser.close()

srv.shutdown()
print(f"\n{len(failures)} failed" if failures else "\nPASSED")
sys.exit(1 if failures else 0)
