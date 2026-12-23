"""
Sound effects and a caption colour for each person (6.28.0) in a real browser: Moments › Sounds finds, adds, changes, plays and
undoes sounds; Text › A colour for each person colours the preview as the export does, and a line given to someone else stays theirs;
a clip kept with both has them. The voice model is stood in for by one that tells tones apart.

Needs FFmpeg, the React build (cd web && npm run build) and Playwright; skipped without them.

  python tests/test_web_sounds.py        (SHOTS=<folder> keeps screenshots)
"""

from __future__ import annotations

import base64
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

import server  # noqa: E402
import speakers  # noqa: E402
import targets  # noqa: E402
import listening  # noqa: E402
import whisper  # noqa: E402

if not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED: the React UI isn't built (cd web && npm ci && npm run build)")
    sys.exit(0)

from browser import launch  # noqa: E402

srv, url = server.start(7993)
SHOTS = os.environ.get("SHOTS", "")


def call(path, body=None):
    rq = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(rq) as r:
        return json.load(r)


def voice(x):
    f = np.abs(np.fft.rfft(x))
    v = np.array([f[int(hz * speakers.WIN) - 6:int(hz * speakers.WIN) + 7].sum() for hz in (200, 400)])
    return v / max(1e-9, np.linalg.norm(v))


speakers.embed_impl[0] = voice
# the streamer (200 Hz) until 17 s, a friend (400 Hz) until 23 s, the streamer again; on a plain grey picture
vod = os.path.join(tempfile.mkdtemp(prefix="vc_rv_"), "two_people.mp4")
tone = "0.2*sin(2*PI*t*if(between(t,17,23),400,200))"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x505050:s=640x360:r=15:d=60", "-f", "lavfi", "-i",
                f"aevalsrc='{tone}':d=60:s=48000", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", vod],
               check=True, stdin=subprocess.DEVNULL)
job = call("/api/analyze", {"source": vod, "count": 3})["job"]
deadline = time.time() + 180
while time.time() < deadline and (j := call("/api/job/" + job))["status"] == "running":
    time.sleep(0.3)
check("the video is analysed", j["status"] == "done", j.get("error"))
pid = j["result"]["pid"]
pr = server.projects[pid]
if not pr["clips"]:
    call("/api/add_clip", {"pid": pid, "start": 10, "end": 30})
clip = pr["clips"][0]


def said(text, at):
    return [{"start": round(at + i * .5, 2), "end": round(at + i * .5 + .45, 2), "word": w} for i, w in enumerate(text.split())]


clip.update(start=10.0, end=30.0, orig=[10.0, 30.0], listened=True, title="Two people",
            words=said("so I went over there and then I saw a big wait what?", 10.5) + said("yes that was me over there with the big green hat.", 17.5) + said("oh okay then that makes sense now.", 24.0))
END = said("so I went over there and then I saw a big wait what?", 10.5)[-1]["end"]
del pr["clips"][1:]
# hearing the clip for its export gives the same words
whisper.whisper_available = lambda: True
listening.ensure_words = lambda pr_, a, b, *x, **k: [w for w in clip["words"] if w["end"] > a and w["start"] < b]
COLOURS = """() => { const c = document.querySelector('[data-testid=clip-preview]'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data, n = { cyan: 0, yellow: 0, white: 0 }
  for (let i = 0; i < d.length; i += 4) { const [r, g, b] = [d[i], d[i + 1], d[i + 2]]
    if (r < 130 && g > 180 && b > 220) n.cyan++; else if (r > 220 && g > 200 && b < 80) n.yellow++; else if (r > 240 && g > 240 && b > 240) n.white++ }
  return { cyan: n.cyan / d.length * 4e3, yellow: n.yellow / d.length * 4e3, white: n.white / d.length * 4e3 } }"""


RAW = ["-frames:v", "1", "-vf", "scale=1080:1920", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]


def text_boxes(raw):
    """Where the title and the captions are on the grey picture: left, top, right, bottom of each, in the export's pixels."""
    ink = (np.abs(np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3).astype(int) - 80) > 60).any(axis=2)
    out = []
    for a, b in ((0, 960), (960, 1920)):
        y, x = np.nonzero(ink[a:b])
        out += [int(x.min()), int(y.min()) + a, int(x.max()), int(y.max()) + a] if x.size else [0] * 4
    return out


def colours(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    p = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(int)
    r, g, b = p[:, 0], p[:, 1], p[:, 2]
    n = len(p) / 1000
    return {"cyan": ((r < 130) & (g > 180) & (b > 220)).sum() / n, "yellow": ((r > 220) & (g > 200) & (b < 80)).sum() / n, "white": ((r > 240) & (g > 240) & (b > 240)).sum() / n}


with sync_playwright() as pw:
    browser = launch(pw)
    if browser is None:
        print("SKIPPED: no Chromium-based browser (set CLIPRADAR_BROWSER)")
        server.SHUTTING_DOWN[0] = True
        srv.shutdown()
        sys.exit(0)
    page = browser.new_page(viewport={"width": 1366, "height": 900}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and not m.text.startswith("Failed to load resource") else None)
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.add_init_script("""if (!localStorage.getItem('vc_opts')) localStorage.setItem('vc_opts', JSON.stringify({layout: 'full', track: 'off', hw_encode: false, caption_motion: 'none', caption_font: 'montserrat', title_font: 'montserrat'}))
      window.heard = []; const s = AudioBufferSourceNode.prototype.start
      AudioBufferSourceNode.prototype.start = function (...a) { const v = document.querySelector('[data-testid=rv-video]'); window.heard.push([v ? v.currentTime : 0, this.buffer.duration]); return s.apply(this, a) }""")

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
        page.evaluate("t => { const v = document.querySelector('[data-testid=rv-video]'); v.pause(); v.currentTime = t }", t)
        page.wait_for_function("t => { const v = document.querySelector('[data-testid=rv-video]'); return !v.seeking && v.readyState >= 2 && Math.abs(v.currentTime - t) < .2 }", arg=t, timeout=20000)
        page.wait_for_timeout(400)

    def picture():
        png = page.evaluate("document.querySelector('[data-testid=clip-preview]').toDataURL().split(',')[1]")
        return subprocess.run(["ffmpeg", "-v", "error", "-i", "-", *RAW], input=base64.b64decode(png), capture_output=True).stdout

    tab = lambda n: page.get_by_role("tab", name=n, exact=True).click()  # noqa: E731
    radio = lambda n: page.get_by_role("radio", name=n, exact=True).click()  # noqa: E731
    cues = lambda: [(li.locator("button").first.inner_text(), li.locator("select").input_value()) for li in page.get_by_test_id("sfx-cue").all()]  # noqa: E731

    page.goto(url + f"/next/#review/{pid}")
    page.wait_for_selector("[data-testid=rv-row]", timeout=15000)
    page.locator("[data-testid=rv-row]").first.click()
    page.wait_for_function("(() => { const v = document.querySelector('[data-testid=rv-video]'); return v && v.readyState >= 2 })()", timeout=60000)

    # ---- Sounds
    tab("Sounds")
    check("off to begin with, and says so", "Off for every clip" in page.get_by_test_id("rv-sounds").inner_text())
    shot("1-sounds-off")
    radio("By itself")
    check("By itself: a scratch on \"wait what?\"", wait_until(lambda: [c[1] for c in cues()] == ["scratch"]), cues())
    shot("2-sounds-auto")
    page.evaluate("t => { const v = document.querySelector('[data-testid=rv-video]'); v.currentTime = t }", END - 1.5)
    page.wait_for_timeout(300)
    page.evaluate("document.querySelector('[data-testid=rv-video]').play()")
    check("the preview plays it when the video gets there", wait_until(lambda: len(page.evaluate("heard")) == 1, 8)
          and abs(page.evaluate("heard")[0][0] - END) < .5, page.evaluate("heard"))
    page.wait_for_timeout(800)
    check("once", len(page.evaluate("heard")) == 1, page.evaluate("heard"))
    at(20.0)
    page.get_by_test_id("sfx-add").select_option("boom")
    check("a sound added at the playhead, with the one that was found kept", wait_until(lambda: [c[1] for c in cues()] == ["scratch", "boom"]) and cues()[1][0] == "0:10.0", cues())
    check("saved with the video", wait_until(lambda: [c["s"] for c in clip.get("sfx") or []] == ["scratch", "boom"]), clip.get("sfx"))
    page.get_by_role("button", name="Undo", exact=True).click()
    check("Undo takes it off again, back to the ones found", wait_until(lambda: [c[1] for c in cues()] == ["scratch"] and "sfx" not in clip), (cues(), clip.get("sfx")))
    page.get_by_role("button", name="Redo", exact=True).click()
    wait_until(lambda: len(cues()) == 2)
    page.get_by_role("button", name="Remove the sound at").first.click()
    check("one removed stays removed", wait_until(lambda: [c[1] for c in cues()] == ["boom"]), cues())
    page.get_by_test_id("sfx-auto").click()
    check("Back to automatic", wait_until(lambda: [c[1] for c in cues()] == ["scratch"]), cues())
    radio("By hand")
    check("By hand: none until you add one", wait_until(lambda: cues() == []) and page.get_by_test_id("sfx-none").is_visible())
    at(20.0)
    page.get_by_test_id("sfx-add").select_option("airhorn")
    wait_until(lambda: len(cues()) == 1)
    shot("3-sounds-hand")

    # ---- a colour for each person
    tab("Text")
    at(18.2)
    before = page.evaluate(COLOURS)
    check("before: the friend's captions are in the normal style", before["cyan"] < .1 and before["yellow"] > .1, before)
    page.get_by_test_id("cap-speakers").check()
    check("the friend's captions get their own colour", wait_until(lambda: page.evaluate(COLOURS)["cyan"] > 1 and page.evaluate(COLOURS)["yellow"] < .1), page.evaluate(COLOURS))
    friend, friend_pic = page.evaluate(COLOURS), picture()
    page.get_by_test_id("cap-speaker-colors").scroll_into_view_if_needed()
    shot("4-colours")
    at(11.2)
    main, main_pic = page.evaluate(COLOURS), picture()
    check("the streamer keeps the normal style", main["cyan"] < .1 and main["yellow"] > .1, main)
    tab("Captions")
    check("Captions says who is who", wait_until(lambda: "Person 2" in page.get_by_test_id("rv-people").inner_text()), page.get_by_test_id("rv-people").inner_text())
    shot("5-captions")
    check("nothing is saved as your edit because of it", not clip.get("wordsEdited"))
    page.get_by_role("button", name="This is the streamer").click()
    at(18.2)
    check("This is the streamer: they swap", wait_until(lambda: page.evaluate(COLOURS)["yellow"] > .1 and page.evaluate(COLOURS)["cyan"] < .1), page.evaluate(COLOURS))
    page.get_by_role("button", name="This is the streamer").click()
    wait_until(lambda: page.evaluate(COLOURS)["cyan"] > 1)
    page.get_by_test_id("cap-who").first.click()
    at(11.0)
    check("a line given to someone else takes their colour, and it's kept", wait_until(lambda: page.evaluate(COLOURS)["cyan"] > 1)
          and wait_until(lambda: [w.get("sp") for w in clip.get("words_edit", [])][:1] == [1]) and [w.get("sp") for w in clip["words_edit"]][-1] is None, clip.get("words_edit"))
    page.get_by_role("button", name="Undo all edits").click()
    check("Undo all edits puts them back", wait_until(lambda: page.evaluate(COLOURS)["cyan"] < .1), page.evaluate(COLOURS))

    # ---- narrow window: nothing cut off
    page.set_viewport_size({"width": 1000, "height": 700})
    for name in ("Sounds", "Captions"):
        tab(name)
        page.wait_for_timeout(300)
        over = page.evaluate("(() => { const p = document.querySelector('.rv-insp'); return p.scrollWidth - p.clientWidth })()")
        tabs = page.evaluate("(() => { const p = document.querySelector('.rv-insp').getBoundingClientRect(), t = [...document.querySelectorAll('.rv-tabs button')].at(-1).getBoundingClientRect(); return t.right - p.right })()")
        check(f"{name}: fits in a small window", over <= 1 and tabs <= 1, (over, tabs))
        shot("6-narrow-" + name)
    page.set_viewport_size({"width": 1366, "height": 900})

    # ---- a recording gone wrong
    targets.recent.append({"id": "rec:1", "target": "", "name": "x", "platform": "", "source": "", "at": time.time(), "test": False,
                           "text": "streamer's recording has stalled. No new video for 3 minutes.", "live": "abc", "bad": True})
    toast = page.locator(".toast.err", has_text="recording has stalled")
    check("a recording gone wrong is said on any screen", wait_until(lambda: toast.count() == 1, 20))
    shot("7-stalled")

    # ---- kept: the file has both
    page.get_by_role("button", name="Keep").first.click()
    done = lambda: next((q for q in call("/api/queue")["items"] if q["status"] in ("done", "error")), None)  # noqa: E731
    wait_until(lambda: done() is not None, 90)
    q = done() or {}
    # (a plain grey picture counts as blurry)
    check("the clip renders, with nothing to warn about", q.get("status") == "done" and "blurry" in (q.get("warning") or "blurry"), {k: q.get(k) for k in ("status", "error", "warning")})
    path = next((os.path.join(d, f) for r in (os.environ["CLIPRADAR_WORK"], os.environ["CLIPRADAR_DATA"], q.get("folder") or "/nope") for d, _, fs in os.walk(r)
                 for f in fs if f.endswith(".mp4") and f == os.path.basename(q.get("path") or q.get("file") or q.get("name") or "")), q.get("path") or "")
    if os.path.isfile(path):
        got = colours(path, 8.2), colours(path, 1.2)
        check("the export's captions are coloured as the preview's", got[0]["cyan"] > 1 and got[0]["yellow"] < .1 and got[1]["yellow"] > .1 and got[1]["cyan"] < .1, got)
        # (a video keeps half the colour detail, so a letter's edges are paler in it)
        shrunk = got[0]["cyan"] / friend["cyan"], got[1]["yellow"] / main["yellow"]
        check("and as much of the picture", .5 < min(shrunk) and max(shrunk) < 1.15, (shrunk, got, friend, main))
        for who, t, seen in (("the friend's", 8.2, friend_pic), ("the streamer's", 1.2, main_pic)):
            file = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", path, *RAW], capture_output=True).stdout
            want, have = text_boxes(seen), text_boxes(file)
            check(f"the title and {who} captions are as big, and where, the preview shows them (6.29.0)",
                  max(abs(a - b) for a, b in zip(want, have)) <= 10, (want, have))
        raw = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True).stdout, np.float32)

        def odd(t):                         # what's there besides the two tones
            f = np.abs(np.fft.rfft(raw[int(t * 8000):int((t + .5) * 8000)]))
            hz = np.arange(f.size) * 2
            return float(np.sqrt((f[(hz > 850)] ** 2).sum()) / max(1e-9, np.sqrt((f ** 2).sum())))
        check("the air horn is in the file where it was placed, and nowhere else", odd(10.5) > .15 and odd(6.9) < .05 and odd(15) < .05, (odd(10.5), odd(6.9), odd(15)))
    else:
        check("the file is there", False, q)
    check("no errors on the page", not errors, errors)
    browser.close()

server.SHUTTING_DOWN[0] = True
srv.shutdown()
print("PASSED" if not failures else f"FAILED: {failures}")
sys.stdout.flush()
os._exit(1 if failures else 0)
