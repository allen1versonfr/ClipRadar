"""
Facecams that follow by themselves (6.16.0), in a real browser on a made-up stream whose camera moves and gets bigger and
is joined by a guest: the preview changes with it, a box dragged in Layout › Facecam is kept, used by the export and
learned from, Back to automatic undoes it, Fixed keeps the boxes found, and Follow face lets you click who to follow.

Needs FFmpeg, the React build (cd web && npm run build) and Playwright; skipped without them.

  python tests/test_web_facecams.py        (SHOTS=<folder> keeps screenshots)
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
os.environ["CLIPRADAR_PREVIEW_VP9"] = "1"      # test browsers have no H.264: the preview copy they can play
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail != "" and not ok else ""), flush=True)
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

import camlearn  # noqa: E402
import framecams  # noqa: E402
import framing  # noqa: E402
import server  # noqa: E402

if not (server.WEB_DIR / "index.html").is_file() or not framing.available():
    print("SKIPPED: the React UI isn't built (cd web && npm ci && npm run build)")
    sys.exit(0)

from browser import launch  # noqa: E402

srv, url = server.start(7994)
SHOTS = os.environ.get("SHOTS", "")


def call(path, body=None):
    rq = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(rq) as r:
        return json.load(r)


# the stream: a small red-walled camera bottom left; at 22 s a big blue one top right; from 44 s a guest too (green)
W, H, RATE, SECS, MOVE, GUEST = 1280, 720, 10, 80, 22.0, 44.0
img = np.load(os.path.join(HERE, "assets", "face96.npz"))["face"]
big, rng = img.repeat(2, 0).repeat(2, 1), np.random.default_rng(4)
game = [rng.integers(60, 180, (H // 40, W // 40, 1), dtype=np.uint8).repeat(3, 2).repeat(40, 0).repeat(40, 1) for _ in range(6)]


def cam(frame, x, y, w, h, f, tint, t=None):
    frame[y:y + h, x:x + w] = tint
    fy, fx = y + (h - f.shape[0]) // 2, x + (w - f.shape[1]) // 2
    if t is not None:                      # someone in front of a camera, not a photo of them (6.40.3)
        fx, fy = fx + round(6 * np.sin(1.7 * t)), fy + round(4 * np.sin(1.1 * t))
    frame[fy:fy + f.shape[0], fx:fx + f.shape[1]] = f


vod = os.path.join(tempfile.mkdtemp(prefix="vc_rv_"), "facecam_test.mp4")
loud = "+".join(f"between(t,{t},{t + 2})" for t in (22, 58))
p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(RATE), "-i", "-",
                      "-f", "lavfi", "-i", f"anoisesrc=d={SECS}:a=0.02:seed=7", "-af", f"volume='if({loud},40,1)':eval=frame", "-shortest",
                      "-c:v", "libx264", "-preset", "ultrafast", "-g", str(RATE * 2), "-pix_fmt", "yuv420p", "-c:a", "aac", vod], stdin=subprocess.PIPE)
for i in range(SECS * RATE):
    t = i / RATE
    fr = np.roll(game[int(t / 2) % 6], (i * 7) % W, axis=1).copy()
    if t < MOVE:
        cam(fr, 0, 500, 220, 220, img, (200, 40, 40), t)
    else:
        cam(fr, 840, 0, 440, 400, big, (40, 60, 210), t)
    if t >= GUEST:
        cam(fr, 0, 460, 260, 260, img, (30, 170, 60), t)
    p.stdin.write(fr.tobytes())
p.stdin.close()
p.wait()

job = call("/api/analyze", {"source": vod, "count": 5})["job"]
deadline = time.time() + 180
while time.time() < deadline:
    j = call("/api/job/" + job)
    if j["status"] != "running":
        break
    time.sleep(0.3)
check("the video is analysed", j["status"] == "done", j.get("error"))
pid = j["result"]["pid"]
pr = server.projects[pid]
for c, (a, b) in zip(sorted(pr["clips"], key=lambda c: c["start"]), ((12.0, 32.0), (50.0, 70.0))):
    c["start"], c["end"] = a, b          # one clip over the move, one with both cameras
check("two moments to work on", len(pr["clips"]) >= 2, len(pr["clips"]))

RED, BLUE, GREEN = "red", "blue", "green"
COUNT = """() => { const c = document.querySelector('[data-testid=clip-preview]'), h = Math.round(c.height * .32)
  const d = c.getContext('2d').getImageData(0, 0, c.width, h).data, n = { red: 0, green: 0, blue: 0 }
  for (let i = 0; i < d.length; i += 4) { const [r, g, b] = [d[i], d[i + 1], d[i + 2]]
    if (r > 160 && g < 90 && b < 90) n.red++; else if (b > 160 && r < 90 && g < 110) n.blue++; else if (g > 130 && r < 90 && b < 110) n.green++ }
  return Object.keys(n).filter(k => n[k] > 150).sort() }"""

with sync_playwright() as pw:
    browser = launch(pw)
    if browser is None:
        print("SKIPPED: no Chromium-based browser (set CLIPRADAR_BROWSER)")
        server.SHUTTING_DOWN[0] = True
        srv.shutdown()
        sys.exit(0)
    page = browser.new_page(viewport={"width": 1366, "height": 900}, device_scale_factor=1)
    extractions = []
    page.on("request", lambda r: extractions.append(r.url) if "/api/frame/" in r.url else None)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and not m.text.startswith("Failed to load resource") else None)
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.add_init_script("if (!localStorage.getItem('vc_opts')) localStorage.setItem('vc_opts', JSON.stringify({captions: false}))")

    def shot(name):
        if SHOTS:
            page.screenshot(path=os.path.join(SHOTS, name + ".png"))

    def wait_until(fn, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            if fn():
                return True
            page.wait_for_timeout(100)
        return fn()

    def at(t):
        """Pause on a moment, and give the page time to draw it."""
        page.evaluate("t => { const v = document.querySelector('[data-testid=rv-video]'); v.pause(); v.currentTime = t }", t)
        page.wait_for_function("t => { const v = document.querySelector('[data-testid=rv-video]'); return !v.seeking && v.readyState >= 2 && Math.abs(v.currentTime - t) < .2 }",
                               arg=t, timeout=20000)
        page.wait_for_timeout(500)

    def pick_clip(start):
        c = next(c for c in pr["clips"] if c["start"] == start)
        page.locator("[data-testid=rv-row]").nth([r["id"] for r in rows].index(c["id"])).click()

    page.goto(url + f"/next/#review/{pid}")
    page.wait_for_selector("[data-testid=rv-row]", timeout=15000)
    rows = pr["clips"]
    pick_clip(12.0)
    page.wait_for_function("(() => { const v = document.querySelector('[data-testid=rv-video]'); return v && v.readyState >= 2 })()", timeout=60000)
    at(16)
    # Don't let a cached server thumbnail disguise a slow picker.
    page.get_by_role("tab", name="Layout", exact=True).click()
    note = page.get_by_test_id("rv-cams-note")
    check("the facecam is found by itself, and that it moves is said", wait_until(lambda: "changes" in note.inner_text(), 40), note.inner_text())
    at(16)
    check("the preview shows the camera where it is", wait_until(lambda: page.evaluate(COUNT) == [RED]), page.evaluate(COUNT))
    shot("1-before")
    at(26)
    picker_img = page.get_by_test_id("rv-picker").locator("img")
    check("drawing uses the decoded video on seek without extracting a new JPEG on the server",
          picker_img.evaluate("img => img.src.startsWith('data:image/') && img.naturalWidth > 0") and not extractions, extractions)

    check("and follows it when it's moved and made bigger", wait_until(lambda: page.evaluate(COUNT) == [BLUE]), page.evaluate(COUNT))
    boxes = lambda: page.evaluate("[...document.querySelectorAll('[data-testid=rv-cambox]')].map(b => [b.style.left, b.style.top, b.style.width, b.style.height].map(parseFloat))")  # noqa: E731
    check("the Layout tab's picture has the box at that moment", wait_until(lambda: len(boxes()) == 1 and boxes()[0][0] > 60), boxes())
    shot("2-after")

    # a correction: dragged in the picture, kept with the video, and learned from
    page.evaluate("document.querySelector('[data-testid=rv-picker]').scrollIntoView({block: 'center'})")
    page.wait_for_function("document.querySelector('[data-testid=rv-picker] img').naturalWidth > 0", timeout=15000)
    page.wait_for_timeout(300)
    was = json.loads(page.evaluate("localStorage.getItem('vc_opts')") or "{}").get("cam")

    def drag(x1, y1, x2, y2):
        bb = page.get_by_test_id("rv-picker").bounding_box()
        page.mouse.move(bb["x"] + bb["width"] * x1, bb["y"] + bb["height"] * y1)
        page.mouse.down()
        page.mouse.move(bb["x"] + bb["width"] * x2, bb["y"] + bb["height"] * y2, steps=6)
        page.mouse.up()

    drag(0.67, 0.02, 0.98, 0.52)
    check("a dragged box is kept for this video", wait_until(lambda: len(framecams.fixes(pr["workdir"])["boxes"]) == 1), framecams.fixes(pr["workdir"]))
    seen = [boxes() for _ in range(12) if page.wait_for_timeout(100) is None]
    check("and stays where it was put while the clip is worked out again", all(len(b) == 1 and abs(b[0][0] - 67) < 1.5 and abs(b[0][3] - 50) < 1.5 for b in seen), seen)
    check("your own box is left alone", json.loads(page.evaluate("localStorage.getItem('vc_opts')") or "{}").get("cam") == was)
    who = server._streamer_name(pr)
    check("the export uses it", abs(call("/api/framing/cams", {"pid": pid, "start": 12, "end": 32, "opts": {"layout": "split"}})["cams"][1]["rects"][0][0] - 0.67) < 0.015)
    if who:
        check("and it's learned from", camlearn.shape(who) is not None)
    reset = page.get_by_test_id("rv-cams-reset")
    check("Back to automatic is offered", wait_until(reset.is_visible))
    shot("3-fixed")
    reset.click()
    check("and undoes it", wait_until(lambda: not reset.is_visible() and framecams.fixes(pr["workdir"])["boxes"] == [] and abs(boxes()[0][0] - 67) > 0.5), boxes())

    # two people: two boxes, either can go
    pick_clip(50.0)
    page.get_by_role("tab", name="Layout", exact=True).click()
    check("a guest gets a box too", wait_until(lambda: "2 facecams" in note.inner_text(), 40), note.inner_text())
    at(60)
    check("both are in the preview", wait_until(lambda: page.evaluate(COUNT) == [BLUE, GREEN]), page.evaluate(COUNT))
    shot("4-two")
    page.get_by_role("button", name="Cam 2").click()
    page.get_by_test_id("rv-remove-cam").click()
    check("Remove takes one away", wait_until(lambda: len(boxes()) == 1 and len(page.evaluate(COUNT)) == 1), (boxes(), page.evaluate(COUNT)))
    page.get_by_test_id("rv-add-cam").click()
    check("Add a facecam adds one", wait_until(lambda: len(framecams.fixes(pr["workdir"])["added"]) == 1 and len(boxes()) == 2), boxes())
    wait_until(reset.is_visible)
    reset.click()
    wait_until(lambda: len(boxes()) == 2 and not reset.is_visible())

    # Fixed: the boxes on screen stay, and are yours from then on (6.71.1)
    found = boxes()
    kept = lambda: [b for b in (lambda o: [o.get("cam"), *(o.get("cams") or [])])(json.loads(page.evaluate("localStorage.getItem('vc_opts')") or "{}")) if b]  # noqa: E731
    same = lambda a, b: len(a) == len(b) and all(abs(p - q) < 0.1 for x, y in zip(a, b) for p, q in zip(x, y))  # noqa: E731
    page.get_by_role("radio", name="Fixed").click()
    check("Fixed: starts from the boxes found", wait_until(lambda: same(boxes(), found) and same([[100 * v for v in b] for b in kept()], found)),
          (found, boxes(), kept()))
    page.get_by_role("radio", name="Follow by itself").click()
    check("and back", wait_until(lambda: len(boxes()) == 2), boxes())

    # Follow face: click who to follow
    page.get_by_role("radio", name="Whole frame").click()
    page.get_by_label("Follow the streamer's face").check()          # (Auto-frame turned it off: this video has a facecam)
    tr = page.get_by_test_id("rv-track-note")
    check("Whole frame follows a face", wait_until(lambda: "seen in" in tr.inner_text(), 60), tr.inner_text())
    page.get_by_test_id("rv-pick-face").click()
    people = page.locator(".rv-person")
    check("everyone in the picture can be picked", wait_until(lambda: people.count() == 2), people.count())
    page.evaluate("document.querySelector('[data-testid=rv-people]').scrollIntoView({block: 'center'})")
    page.wait_for_timeout(300)
    shot("5-people")
    xs = [b["x"] for b in (people.nth(i).bounding_box() for i in range(2))]
    people.nth(xs.index(min(xs))).click()
    check("the one you click is followed", wait_until(lambda: tr.inner_text().startswith("Following who you picked"), 30), tr.inner_text())
    LEFT = COUNT.replace("Math.round(c.height * .32)", "c.height")
    check("and the preview goes to them", wait_until(lambda: GREEN in page.evaluate(LEFT) and BLUE not in page.evaluate(LEFT)), page.evaluate(LEFT))
    shot("6-picked")
    page.get_by_role("button", name="Stop following who you picked").click()
    check("taking the pick back", wait_until(lambda: framecams.fixes(pr["workdir"])["follow"] == [] and page.get_by_test_id("rv-picks").count() == 0))

    # a narrow window
    page.get_by_role("radio", name="Cam + game").click()
    page.set_viewport_size({"width": 420, "height": 860})
    page.wait_for_timeout(400)
    check("nothing runs off a narrow window", page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), page.evaluate("document.documentElement.scrollWidth"))
    page.evaluate("document.querySelector('[data-testid=rv-picker]').scrollIntoView({block: 'center'})")
    page.wait_for_timeout(300)
    shot("7-narrow")
    at(60)
    # Move the existing page between monitor scales without reloading or losing a saved box.
    cdp = page.context.new_cdp_session(page)
    for width, height, scale in [(1920, 1080, 1), (2560, 1440, 1.5), (1920, 1080, 2), (1920, 1080, 1)]:
        cdp.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False})
        page.wait_for_function("scale => devicePixelRatio === scale", arg=scale)
        page.wait_for_function("""() => {
          const c = document.querySelector('[data-testid=clip-preview]'), r = c.getBoundingClientRect()
          const goal = Math.min(1920, Math.max(960, Math.max(r.width, r.height) * devicePixelRatio))
          return Math.abs(Math.max(c.width, c.height) - goal) <= 2
        }""", timeout=5000)
        dims = page.get_by_test_id("clip-preview").evaluate("c => [c.width, c.height]")
        check(f"paused preview uses extra pixels on the scaled display ({scale}x)", max(dims) > 960 if scale > 1 else max(dims) == 960, dims)
        shot("dpi-" + str(scale))
        page.wait_for_timeout(100)
        check(f"picker is usable at {width} x {height} scale {scale}", page.evaluate("""() => {
          const p = document.querySelector('[data-testid=rv-picker]'), img = p.querySelector('img')
          return img.naturalWidth > 0 && p.clientWidth > 100 && Math.abs(p.clientHeight - p.clientWidth * img.naturalHeight / img.naturalWidth) <= 2 &&
            document.documentElement.scrollWidth <= innerWidth + 1 && [...p.querySelectorAll('[data-testid=rv-cambox]')].every(b =>
              b.offsetLeft >= -1 && b.offsetTop >= -1 && b.offsetLeft + b.offsetWidth <= p.clientWidth + 1 && b.offsetTop + b.offsetHeight <= p.clientHeight + 1)
        }"""))
    cdp.send("Emulation.clearDeviceMetricsOverride")

    # 6.70.1: as it is for someone who uses the app: a box drawn on another video is still in the settings, other videos have
    # taught shapes, and the layout is one without a facecam. Picking one with a facecam shows the webcam, whole, and the
    # old box never, not even while the clip is looked at.
    stale = [0.4, 0.3, 0.2, 0.3]
    for n_ in range(3):
        camlearn.learn_box(f"someone{n_}", f"other{n_}", [0.5, 0.45, 0.06, 0.12], [0.44, 0.33, 0.12, 0.2])
    webcam = [0, 500 / H * 100, 220 / W * 100, 220 / H * 100]              # the red one, at 16 s
    LOG = """() => { window.seen = []; const look = () => { const b = [...document.querySelectorAll('[data-testid=rv-cambox]')]
      .map(b => [b.style.left, b.style.top, b.style.width, b.style.height].map(parseFloat)); const s = JSON.stringify(b)
      if (b.length && window.seen.at(-1) !== s) window.seen.push(s); requestAnimationFrame(look) }; look() }"""
    near_ = lambda b, want, tol=2.5: all(abs(p - q) < tol for p, q in zip(b, want))  # noqa: E731
    for slow in (False, True):
        for name in ("Cam + game", "Cam only", "Square blur cam only"):
            p2 = browser.new_context(viewport={"width": 1366, "height": 900}).new_page()
            p2.on("pageerror", lambda e: errors.append(str(e)))
            p2.add_init_script("if (!localStorage.getItem('vc_opts')) localStorage.setItem('vc_opts', '"
                               + json.dumps({"captions": False, "layout": "square", "layout_auto": False, "cam_track": "auto", "cam": stale}) + "')")
            held, hold = [], [True]
            if slow:                      # the look isn't done yet when the layout is picked
                p2.route("**/api/framing/cams", lambda r: held.append(r) if hold[0] else r.continue_())
            p2.goto(url + f"/next/#review/{pid}")
            p2.wait_for_selector("[data-testid=rv-row]", timeout=15000)
            p2.locator("[data-testid=rv-row]").nth([r["id"] for r in rows].index(next(c for c in pr["clips"] if c["start"] == 12.0)["id"])).click()
            p2.wait_for_function("(() => { const v = document.querySelector('[data-testid=rv-video]'); return v && v.readyState >= 2 })()", timeout=60000)
            p2.evaluate("() => { const v = document.querySelector('[data-testid=rv-video]'); v.pause(); v.currentTime = 16 }")
            p2.get_by_role("tab", name="Layout", exact=True).click()
            p2.wait_for_timeout(1500)
            p2.evaluate(LOG)
            p2.get_by_role("radio", name=name, exact=True).click()
            got = lambda: [json.loads(s) for s in p2.evaluate("window.seen")]  # noqa: E731
            if slow:
                p2.wait_for_timeout(600)
                check(f"{name}: while the clip is looked at there's no box, rather than one from another video", got() == [], got())
                check(f"{name}: and it says it's looking", "Finding the facecam" in p2.get_by_test_id("rv-cams-note").inner_text())
                hold[0] = False
                for r in held:
                    r.continue_()
            p2.wait_for_function("window.seen.length > 0 && !document.querySelector('[data-testid=rv-cams-note]').innerText.includes('Finding')", timeout=40000)
            p2.wait_for_timeout(300)
            check(f"{name}{' (a slow look)' if slow else ''}: the box is on the webcam, by itself", len(got()[-1]) == 1 and near_(got()[-1][0], webcam), got())
            check(f"{name}{' (a slow look)' if slow else ''}: and was never anywhere else", all(near_(b, webcam) for s in got() for b in s), got())
            check(f"{name}{' (a slow look)' if slow else ''}: so is the preview", RED in p2.evaluate(COUNT.replace("Math.round(c.height * .32)", "c.height")))
            p2.context.close()
    check("no errors in the page", not errors, errors[:4])
    browser.close()

server.SHUTTING_DOWN[0] = True
srv.shutdown()
shutil.rmtree(os.path.dirname(vod), ignore_errors=True)
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
os._exit(1 if failures else 0)
