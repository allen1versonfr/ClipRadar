"""
Thumbnails for exported segments and compilations (6.40.0, thumbnail.of_file): the clips a file holds and where, a Short gets
none, one per file (made again under its name is another video), its frames gone with it; then both screens against the real
server in a real browser: Make all thumbnails on Segments, one changed, and one on Compilations.

Needs FFmpeg; the screens also the React build (cd web && npm run build) and Playwright (skipped without them).

  python tests/test_thumbnail_files.py [--shots DIR]      (CLIPRADAR_TEST_CUTOUT=the real cut-out model, to look at the pictures)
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
import urllib.error
import urllib.parse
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
os.environ["CLIPRADAR_STUDIO_HEADLESS"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else ""
failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


if not shutil.which("ffmpeg"):
    print("SKIPPED: FFmpeg isn't on PATH")
    sys.exit(0)

import numpy as np  # noqa: E402

import compilation  # noqa: E402
import cutout  # noqa: E402
import engine  # noqa: E402
import locations  # noqa: E402
import framing  # noqa: E402
import segments  # noqa: E402
import server  # noqa: E402
import thumbnail  # noqa: E402

FACE = os.path.join(HERE, "assets", "face.jpg")
REAL = os.environ.get("CLIPRADAR_TEST_CUTOUT", "")


def matte(rgb):
    a = np.zeros(rgb.shape[:2], np.float32)
    h, w = a.shape
    a[int(h * .08):, int(w * .12):int(w * .8)] = 1
    return a


if REAL:
    os.makedirs(cutout.model_path().parent, exist_ok=True)
    shutil.copy(REAL, cutout.model_path())
else:
    cutout.matte_impl[0] = matte


def make(out, seconds=40, size="1280x720", corner="0:480"):
    os.makedirs(os.path.dirname(out), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=10:duration={seconds}", "-loop", "1", "-i", FACE,
                    "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}", "-filter_complex",
                    f"color=c=0x6b7a80:s=360x240:r=10[room];[1]scale=160:200[f];[room][f]overlay=100+6*sin(t):36:shortest=1[c];[0][c]overlay={corner}[v]",
                    "-map", "[v]", "-map", "2:a", "-t", str(seconds), "-g", "10", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", out], check=True)
    return out


folder = os.path.join(locations.segments_dir(), "Friday stream", "Best bits")
one, two = (make(os.path.join(folder, n + ".mp4")) for n in ("He finally beats the boss", "We got lost"))
tall = make(os.path.join(locations.segments_dir(), "Tall.mp4"), 12, "720x1280")
comp = make(os.path.join(locations.folder("compilations"), "Best of December.mp4"))

# ---- which clips a file holds, and where in it
segments._edits = [{"id": "e1", "pid": "p1", "name": "Best bits", "video": "", "title": "Friday stream", "segments": [], "last_export": {
    "files": [{"path": one, "name": os.path.basename(one), "length": 40.0, "parts": [[100, 120], [200, 220]]},
              {"path": two, "name": os.path.basename(two), "length": 40.0}], "mode": "each", "folder": folder, "at": time.time()}}]
server.projects["p1"] = {"clips": [{"peak": 105.0, "score": 5, "title": "First"}, {"peak": 150.0, "score": 9, "title": "Cut out"}, {"start": 210, "score": 7, "title": "Second"}]}
check("a segment's clips are at their times in it, one in a cut left out", [(c["peak"], c["title"]) for c in segments.clips_in(server, one)] == [(5.0, "First"), (30.0, "Second")],
      segments.clips_in(server, one))
check("one exported before 6.40.0 has none", segments.clips_in(server, two) == [])
del server.projects["p1"]
check("nor while its stream isn't open", segments.clips_in(server, one) == [])
compilation._note("Best of December.mp4", {"bytes": os.path.getsize(comp), "duration": 40.0, "shape": "horizontal", "clips": 2, "moments": [1, 2],
                                          "parts": [[0, 10, "Chat was right"], [10, 30, "Worst luck ever"]]})
check("a compilation's clips, at the middle of each", [(c["peak"], c["title"]) for c in compilation.clips_in("Best of December.mp4")] == [(5, "Chat was right"), (25, "Worst luck ever")])

# ---- only files Segments saved
for bad in ("", os.path.join(locations.segments_dir(), "..", "x.mp4"), FACE, None, os.path.join(folder, "gone.mp4")):
    check(f"not a segment's file: {os.path.basename(bad or '')!r}", segments.exported(bad) == "")

# ---- one file's own
pr = thumbnail.of_file(comp, "Best of December", lambda: compilation.clips_in("Best of December.mp4"), mixed=True)
check("a compilation can have one", not thumbnail.is_short(pr))
check("a short tall video can't: it's a Short", thumbnail.is_short(thumbnail.of_file(tall, "Tall")))
check("a long tall one can", not thumbnail.is_short({"info": {"width": 720, "height": 1280, "duration": 200}}))
check("none is made yet", thumbnail.for_upload(comp) == "" and thumbnail.for_upload(os.path.join(folder, "gone.mp4")) == "")
inside, outside = [.05, .7, .15, .9, .9], [.6, .2, .7, .4, .9]
frame, cam = np.full((180, 320, 3), 120, np.uint8), [0, .66, .28, .34]
second, framing.second_look = framing.second_look, lambda *a: 1.0        # these faces are only boxes
check("a face outside the facecam counts only where clips are of several streams", thumbnail._look(frame, [outside], cam)[1] is None
      and thumbnail._look(frame, [outside], cam, True)[1] == outside[:4] and thumbnail._look(frame, [outside, inside], cam, True)[1] == inside[:4])
framing.second_look = second
JPG = open(FACE, "rb").read()
thumbnail.save(pr, base64.b64encode(JPG).decode(), {"frame": "1"})
check("the upload finds it", open(thumbnail.for_upload(comp), "rb").read() == JPG)
thumbnail._files.clear()
again = thumbnail.of_file(comp, "Best of December")
check("and so it is after a restart", again["tid"] == pr["tid"] and thumbnail.view(again)["file"] == "Best of December thumbnail.jpg")
kept = thumbnail.path_of(again)
os.utime(comp, (time.time() + 60, time.time() + 60))
check("a video made again under its name has none", thumbnail.for_upload(comp) == "")
thumbnail._sweep()
check("the old one's frames are swept away, the picture stays", not os.path.isdir(again["workdir"]) and os.path.isfile(kept))
gone = make(os.path.join(locations.folder("compilations"), "Bye.mp4"), 4)
g = thumbnail.of_file(gone, "Bye")
thumbnail.save(g, base64.b64encode(JPG).decode())
compilation.delete("Bye.mp4")
check("deleting a compilation takes its frames with it", not os.path.isdir(g["workdir"]) and g["tid"] not in thumbnail._files)

# ---- the screens
sync_playwright = None
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIPPED the screens: Playwright isn't installed")
if sync_playwright and not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED the screens: the React UI isn't built")
    sync_playwright = None
if sync_playwright:
    from browser import launch
    srv, url = server.start(7996)

    def status(path):
        try:
            with urllib.request.urlopen(url + path) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, {}
    q = urllib.parse.quote
    check("another file on the PC isn't served", status(f"/api/thumbnail?file={q(FACE)}")[0] == 404 and status("/api/thumbnail?made=../x.mp4")[0] == 404)
    code, v = status(f"/api/thumbnail?file={q(tall)}")
    check("a Short is said to be one", code == 200 and v["short"] is True, v)
    with sync_playwright() as p:
        browser = launch(p)
        if browser is None:
            print("SKIPPED the screens: no browser for Playwright")
        else:
            page = browser.new_page(viewport={"width": 1536, "height": 960})
            errors: list = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            t = page.get_by_test_id

            def shot(name):
                if SHOTS:
                    page.wait_for_timeout(300)
                    page.screenshot(path=os.path.join(SHOTS, name + ".png"))

            def fits(what):
                for width in (1536, 1280, 390):
                    page.set_viewport_size({"width": width, "height": 960})
                    page.wait_for_timeout(200)
                    wide = page.evaluate("[document.documentElement.scrollWidth, document.querySelector('.main').scrollWidth - document.querySelector('.main').clientWidth]")
                    check(f"{what} fits a window {width} wide", wide[0] <= width and wide[1] <= 0, wide)
                page.set_viewport_size({"width": 1536, "height": 960})

            page.goto(url + "/#segments")
            t("segv-thumbs-all").wait_for()
            t("thumb-find").nth(1).wait_for()          # each panel loads by itself: with only the first there, the count was 1
            check("each segment's box has its own thumbnail panel", t("thumb-find").count() == 2, t("thumb-find").count())
            t("segv-thumbs-all").click()
            t("segv-thumbs-step").wait_for()
            check("Upload all waits for them", t("segv-upload-all-go").is_disabled())
            page.goto(url + "/#compilations")           # another screen meanwhile: it goes on
            page.wait_for_timeout(300)
            page.goto(url + "/#segments")
            page.wait_for_function("document.querySelectorAll('[data-testid=thumb-using] canvas[data-ready]').length === 2", timeout=90_000)
            t("segv-thumbs-step").wait_for(state="detached")
            check("Make all thumbnails puts one on every segment", all(thumbnail.for_upload(x) for x in (one, two)) and thumbnail.for_upload(one) != thumbnail.for_upload(two))
            i = engine.probe(thumbnail.for_upload(one))
            check("each a 1280x720 picture", (i["width"], i["height"]) == (1280, 720), i)
            check("Upload all can be pressed again", t("segv-upload-all-go").is_enabled())
            t("segv-upload-all").scroll_into_view_if_needed()
            shot("seg-all")
            t("thumb-panel").first.scroll_into_view_if_needed()
            shot("seg-boxes")
            was = open(thumbnail.for_upload(one), "rb").read()
            t("thumb-open").first.click()
            page.wait_for_function("document.querySelectorAll('[data-testid=thumb-editor] canvas[data-ready]').length === 7", timeout=60_000)
            t("thumb-words").fill("no *way*")
            shot("seg-editor")
            t("thumb-use").click()
            t("thumb-editor").wait_for(state="detached")
            check("one is changed in its own box, the other isn't", open(thumbnail.for_upload(one), "rb").read() != was)
            changed = open(thumbnail.for_upload(one), "rb").read()
            t("segv-thumbs-all").click()
            page.wait_for_timeout(1500)
            t("segv-thumbs-step").wait_for(state="detached")
            check("Make all again leaves the ones there are", open(thumbnail.for_upload(one), "rb").read() == changed)
            fits("Segments")

            page.goto(url + "/#compilations")
            page.get_by_role("button", name="Made").or_(page.get_by_role("tab", name="Made")).or_(page.get_by_role("radio", name="Made")).first.click()
            t("thumb-find").wait_for()
            t("thumb-find").scroll_into_view_if_needed()
            shot("comp-start")
            t("thumb-find").click()
            page.wait_for_function("document.querySelectorAll('[data-testid=thumb-editor] canvas[data-ready]').length === 7", timeout=90_000)
            seen = t("thumb-pick").all_inner_texts()
            check("a compilation's are around its clips", any("Chat was right" in x for x in seen) and any("Worst luck ever" in x for x in seen), seen)
            shot("comp-editor")
            t("thumb-use").click()
            t("thumb-using").wait_for()
            check("and it goes on its upload", thumbnail.for_upload(comp).endswith("Best of December thumbnail (2).jpg"), thumbnail.for_upload(comp))
            t("thumb-using").scroll_into_view_if_needed()
            shot("comp-used")
            t("thumb-grab").click()
            t("thumb-editor").wait_for()
            check("the moment on screen is one more", "Your moment" in " ".join(t("thumb-pick").all_inner_texts()))
            t("thumb-close").click()
            fits("Compilations")
            shot("comp-phone")
            check("no page errors", not errors, errors)
            browser.close()
    srv.shutdown()

print("FAILED: " + ", ".join(failures) if failures else "PASSED")
sys.exit(1 if failures else 0)
