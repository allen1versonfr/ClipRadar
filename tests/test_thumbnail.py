"""
Make a thumbnail in Export VOD (6.39.0, thumbnail.py and web/src/features/thumbnail): the frames it finds (with a facecam, the
face in it, really there in the picture that's saved; apart from each other; others the next time; from the cut video once parts are cut out), the words, the saved
picture; then the screen itself against the real server in a real browser: six made, one changed, saved and taken back.

Needs FFmpeg; the screen also the React build (cd web && npm run build) and Playwright (skipped without them).

  python tests/test_thumbnail.py [--shots DIR]      (CLIPRADAR_TEST_CUTOUT=the real cut-out model, to look at the pictures)
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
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

import cutout  # noqa: E402
import engine  # noqa: E402
import framing  # noqa: E402
import server  # noqa: E402
import thumbnail  # noqa: E402
import whisper  # noqa: E402

whisper.whisper_available = lambda: False
FACE = os.path.join(HERE, "assets", "face.jpg")
tmp = tempfile.mkdtemp(prefix="vc_thumb_")


def matte(rgb):
    """A stand-in for the model (13 MB, not downloaded here): someone in the middle, and someone else at the edge."""
    h, w = rgb.shape[:2]
    y, x = np.mgrid[:h, :w]
    wave = 6 * np.sin(x / 5) + 6 * np.sin(y / 5)        # as hair is: a straight outline is a TV's
    a = ((y > h * .08 + wave) & (x > w * .12 + wave) & (x < w * .8 + wave)).astype(np.float32)
    a[int(h * .5):, :int(w * .05)] = 1
    return a


REAL = os.environ.get("CLIPRADAR_TEST_CUTOUT", "")      # the real model's file, to look at the pictures (--shots)
if REAL:
    os.makedirs(cutout.model_path().parent, exist_ok=True)
    shutil.copy(REAL, cutout.model_path())
else:
    cutout.matte_impl[0] = matte

# ---- the words
_two = np.zeros((720, 1280, 3), np.uint8)
_first = [.1, .2, .3, .6]
_was = thumbnail.framing.second_look
thumbnail.framing.second_look = lambda frame, f, shape=16 / 9: 0.9
check("another person in the frame is found, for a call", thumbnail._second(_two, [[*_first, .99], [.6, .2, .8, .55, .9]], _first) == [.6, .2, .8, .55])
check("not the same face again, nor a tiny picture of one", thumbnail._second(_two, [[*_first, .99], [.12, .22, .28, .58, .9], [.8, .1, .85, .2, .9]], _first) is None)
check("nor faces in a web page on the screen, however alike", thumbnail._second(_two, [[.1, .2, .16, .31, .99], [.6, .2, .66, .3, .9]], [.1, .2, .16, .31]) is None)
thumbnail.framing.second_look = _was
check("a title becomes a few words, the last one starred", thumbnail.short_words("He finally beats the boss 😭 #fyp") == "finally beats *boss*", thumbnail.short_words("He finally beats the boss 😭 #fyp"))
check("a short title stays whole", thumbnail.short_words("We got lost") == "We got *lost*", thumbnail.short_words("We got lost"))
check("a price stays whole", thumbnail.short_words("Wins $5,000, no way.") == "$5,000 no *way*", thumbnail.short_words("Wins $5,000, no way."))
check("no words, nothing", thumbnail.short_words("😭 #fyp") == "")


def make(name, faces, seconds=60):
    out = os.path.join(tmp, name)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=10:duration={seconds}", "-loop", "1", "-i", FACE,
                    "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}", "-filter_complex", faces, "-map", "[v]", "-map", "2:a",
                    "-t", str(seconds), "-g", "10", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", out], check=True)
    return out


# a facecam in the bottom left corner (its own room behind it), and a stream that is the camera
cam_vod = make("cam stream.mp4", "color=c=0x6b7a80:s=360x240:r=10[room];[1]scale=160:200[f];[room][f]overlay=100+6*sin(t):36:shortest=1[c];[0][c]overlay=0:480[v]")
irl_vod = make("irl stream.mp4", "[1]scale=400:500[f];[0]drawbox=c=0x59646b:t=fill[b];[b][f]overlay=760+8*sin(t):120:shortest=1[v]")


def project(name, video):
    wd = os.path.join(tmp, name)
    os.makedirs(wd, exist_ok=True)
    return {"video": video, "workdir": wd, "title": "Friday stream", "info": engine.probe(video), "clips": []}


faces_on = framing.available()
pr = project("a", cam_vod)
pr["clips"] = [{"start": 10, "end": 20, "peak": 15.0, "score": 9, "title": "He finally beats the boss"},
               {"start": 40, "end": 50, "peak": 45.0, "score": 8, "title": "Skipped one", "state": "skipped"}]
r = thumbnail.find(pr)
v = thumbnail.view(pr)
check("six frames are found", r["found"] == 6 and len(v["frames"]) == 6 and v["round"] == 1, v)
ts = sorted(f["t"] for f in v["frames"])
check("they're apart from each other", all(b - a >= 3 for a, b in zip(ts, ts[1:])), ts)
check("the best clip's moment is the first, with its words", abs(v["frames"][0]["t"] - 15) < 2 and "*" in v["frames"][0]["words"]
      and v["frames"][0]["title"] == "He finally beats the boss", v["frames"][0])
check("a skipped clip isn't used", all(f["title"] != "Skipped one" for f in v["frames"]))
check("the frames are full size", engine.probe(thumbnail.frame_path(pr, v["frames"][0]["id"]))["width"] == 1280)
if faces_on:
    f = v["frames"][0]
    check("the face in the facecam is found", bool(f["face"]) and f["face"][0] < .28 and f["face"][1] > .6, f)
    p, cut = f["person"], thumbnail.frame_path(pr, f["id"], True)
    check("and the streamer is cut out", bool(p) and os.path.isfile(cut), f)
    size = engine.probe(cut)
    rgba = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", cut, "-f", "rawvideo", "-pix_fmt", "rgba", "-"], capture_output=True).stdout,
                         np.uint8).reshape(size["height"], size["width"], 4)
    check("it's them that's kept", rgba[size["height"] // 2, size["width"] // 2, 3] > 250 and (not REAL or rgba[2, 2, 3] == 0), rgba[:, :, 3].mean())
    check("the cut-out isn't cut off at the sides", REAL or (p["left"], p["right"]) == (False, False), p)
    jpg = thumbnail.frame_path(pr, f["id"])
    x_, y_, w_, h_ = f["cam"]
    narrow = [x_ + .03, y_, w_ - .055, h_]             # the whole webcam is found since 6.51.0: this is one found too narrow
    if not REAL:
        # the stand-in's someone is 68 % of the facecam wide and to its bottom; the one at the edge is another person
        c, b = f["cam"], p["box"]
        check("only the part the streamer is in is kept", abs(b[2] / c[2] - .68) < .06 and abs(b[1] + b[3] - c[1] - c[3]) < .02, (c, b))
        seen = []

        def cut_off(rgb):                       # the first look is cut off on the left, the wider one isn't
            a = matte(rgb)
            seen.append(rgb.shape)
            if len(seen) == 1:
                a[:, :int(a.shape[1] * .3)] = 1
            return a
        cutout.matte_impl[0] = cut_off
        wide = cutout.person(jpg, 1280, 720, f["face"], narrow, os.path.join(tmp, "wide.png"))
        check("a facecam found too narrow is looked at wider", len(seen) == 2 and seen[1][1] / seen[1][0] > seen[0][1] / seen[0][0] and not wide["left"], (seen, wide))
        cutout.matte_impl[0] = matte
    was, cutout.matte_impl[0] = cutout.matte_impl[0], lambda rgb: np.zeros(rgb.shape[:2], np.float32)
    check("a cut-out that misses the face isn't used", cutout.person(jpg, 1280, 720, f["face"], f["cam"], os.path.join(tmp, "no.png")) is None)
    cutout.matte_impl[0] = lambda rgb: np.ones(rgb.shape[:2], np.float32)
    check("nor one that kept everything", cutout.person(jpg, 1280, 720, f["face"], f["cam"], os.path.join(tmp, "no.png")) is None)

    # 6.40.2: dark hair in front of a dark TV, and the model takes a corner of the TV for hair
    def by_a_tv(rgb):
        a = matte(rgb)
        h, w = a.shape
        a[int(h * .1):int(h * .6), int(w * .7):int(w * .88)] = 1
        return a
    cutout.matte_impl[0] = matte
    check("a cut-out with a wavy outline is used", cutout.person(jpg, 1280, 720, f["face"], narrow, os.path.join(tmp, "yes.png")) is not None)
    cutout.matte_impl[0] = by_a_tv
    check("one with a piece of a TV on it isn't", cutout.person(jpg, 1280, 720, f["face"], narrow, os.path.join(tmp, "no.png")) is None)

    # 6.40.2: a face has to be in the picture that's saved, not in the keyframe seconds before it
    cutout.matte_impl[0] = matte
    now_and_then = os.path.join(tmp, "now and then.mp4")        # a face for 1 second in every 5, from each keyframe on
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x59646b:size=1280x720:rate=10:duration=60", "-loop", "1", "-i", FACE,
                    "-filter_complex", "[1]scale=400:500[f];[0][f]overlay=760:120:shortest=1:enable='lt(mod(t,5),1)'[v]", "-map", "[v]", "-t", "60", "-g", "50",
                    "-keyint_min", "50", "-sc_threshold", "0", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", now_and_then], check=True)
    coming = project("coming", now_and_then)
    thumbnail.find(coming)
    got = thumbnail.view(coming)["frames"]
    wrong = [x["t"] for x in got if bool(x["face"]) != (x["t"] % 5 < .95)]
    check("a face is in the frame that's saved", any(x["face"] for x in got) and not wrong, [(x["t"], x["face"]) for x in got])

    # 6.40.2: something that only looks like a face at first
    big = framing._spread_frame(irl_vod, 5.0, False)
    real = max(framing.detect_fine(big[None])[0], key=lambda b: b[4])
    check("a second look at a real face agrees", framing.second_look(big, real) > .8, framing.second_look(big, real))
    check("and at a wall it doesn't", framing.second_look(big, [.05, .2, .3, .6]) < .3, framing.second_look(big, [.05, .2, .3, .6]))
    parcel = [.02, .1, .5, .95, .99]
    check("so the real one is picked, not a bigger parcel", thumbnail._look(big, [parcel, list(real)], None)[1] == [round(float(v), 4) for v in real[:4]])
    check("and a parcel alone is no face", thumbnail._look(big, [parcel], None)[1] is None)
    check("a face that sticks out of the facecam isn't cut out of it", thumbnail._entry("1", 1, "", [.4, .1, .6, .5], [.35, .2, .3, .5], 1, "")["cam"] is None
          and thumbnail._entry("1", 1, "", [.4, .25, .6, .5], [.35, .2, .3, .5], 1, "")["cam"] == [.35, .2, .3, .5])
    tall = big[:, 200:]
    check("in a tall video too", framing.second_look(np.ascontiguousarray(tall), [(real[0] * 640 - 200) / 440, real[1], (real[2] * 640 - 200) / 440, real[3]], 440 * 2 / 720) > .8)
    cutout.matte_impl[0] = None
    if not REAL:
        import http.server
        import threading

        class Broken(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"x" * 2_000_000)

            def log_message(self, *a):
                pass
        web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Broken)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        cutout.MODEL_URL = f"http://127.0.0.1:{web.server_address[1]}/m"
        off = project("offline", irl_vod)
        thumbnail.find(off)
        seen = thumbnail.view(off)
        check("without the model there are still six, in boxes, and it says why", len(seen["frames"]) == 6 and "couldn't be downloaded" in seen["note"]
              and not any(x["person"] for x in seen["frames"]) and not cutout.ready(), seen["note"])
        web.shutdown()
    cutout.matte_impl[0] = was
thumbnail.find(pr)
v2 = thumbnail.view(pr)
new = [f["t"] for f in v2["frames"] if f["round"] == 2]
check("Make 6 more gives other moments, and keeps the first ones", len(new) >= 3 and v2["round"] == 2 and not set(new) & set(ts) and len(v2["frames"]) == 6 + len(new), (ts, new))
f = thumbnail.add_frame(pr, 33.3)
check("the moment on screen is one more", f["t"] == 33.3 and f["round"] == 0 and os.path.isfile(thumbnail.frame_path(pr, f["id"])))
check("a frame's id can't name another file", thumbnail.frame_path(pr, "../../x") == "" and thumbnail.frame_path(pr, "") == "")

# ---- the picture
JPG = open(FACE, "rb").read()
s = thumbnail.save(pr, "data:image/jpeg;base64," + base64.b64encode(JPG).decode(), {"frame": "1", "words": "A *B*"})
path = thumbnail.path_of(pr)
check("the picture is saved in Pictures", s["file"] == "Friday stream thumbnail.jpg" and open(path, "rb").read() == JPG
      and os.path.basename(os.path.dirname(path)) == "Pictures", s)
pr.pop("yt_thumb")
check("it's still there after a restart, with how it was made", thumbnail.path_of(pr) == path and thumbnail.view(pr)["design"]["words"] == "A *B*")
thumbnail.save(pr, base64.b64encode(JPG).decode())
check("saving again replaces it", thumbnail.path_of(pr) == path)
for bad, why in (("data:image/png;base64,aGVsbG8=", "not a picture"), ("%%%", "nonsense"), (base64.b64encode(b"\xff\xd8" + b"0" * 2_000_001).decode(), "over 2 MB")):
    try:
        thumbnail.save(pr, bad)
        check(f"refused: {why}", False)
    except ValueError:
        check(f"refused: {why}", True)
thumbnail.forget(pr)
check("not used any more, and the picture stays", thumbnail.path_of(pr) == "" and os.path.isfile(path))

# ---- parts cut out of the export: frames only from what's left
cut = os.path.join(tmp, "cut.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", cam_vod, "-t", "20", "-c", "copy", cut], check=True)
pr.update(vod_out=cut, vod_trimmed=True, vod_out_duration=20.0)
check("after a cut, only the moment you chose yourself is left", [f["round"] for f in thumbnail.view(pr)["frames"]] == [0])
thumbnail.find(pr)
got = [f for f in thumbnail.view(pr)["frames"] if f["round"]]
check("and new frames come from the cut video", bool(got) and all(f["id"].startswith("x") and f["t"] <= 20 for f in got), got)
gone = project("gone", os.path.join(tmp, "gone.mp4").replace("gone.mp4", "cut.mp4"))
gone["video"] = os.path.join(tmp, "missing.mp4")
try:
    thumbnail.find(gone)
    check("a deleted video says so", False)
except RuntimeError as e:
    check("a deleted video says so", "isn't on this PC" in str(e), e)

# ---- the screen
sync_playwright = None
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIPPED the screen: Playwright isn't installed")
if sync_playwright and not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED the screen: the React UI isn't built")
    sync_playwright = None
if sync_playwright:
    from browser import launch
    srv, url = server.start(7996)

    def call(path, body=None):
        rq = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(rq) as r:
            return json.load(r)

    pids = {}
    for name, video in (("cam", cam_vod), ("irl", irl_vod)):
        pids[name] = call("/api/vodexport/open", {"path": video})["pid"]
        server.projects[pids[name]]["vod_out"] = video              # as if it had been exported
    server.projects[pids["cam"]]["clips"] = [
        {"start": k * 9.0, "end": k * 9.0 + 8, "peak": k * 9.0 + 4, "score": 9 - k, "title": w} for k, w in enumerate(
            ["He finally beats the boss", "This is impossible", "We got lost", "Chat was right", "Worst luck ever", "$5,000 spin"])]
    with sync_playwright() as p:
        browser = launch(p)
        if browser is None:
            print("SKIPPED the screen: no browser for Playwright")
        else:
            page = browser.new_page(viewport={"width": 1536, "height": 960})
            errors: list = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def shot(name):
                if SHOTS:
                    page.wait_for_timeout(300)
                    page.screenshot(path=os.path.join(SHOTS, name + ".png"))

            def pixels():
                return page.get_by_test_id("thumb-big").evaluate("c => c.toDataURL('image/jpeg', .5).length + ':' + c.toDataURL().slice(-400)")

            def ready(n):
                page.wait_for_function(f"document.querySelectorAll('[data-testid=thumb-editor] canvas[data-ready]').length === {n}", timeout=90_000)
            for name in ("irl", "cam"):
                page.goto(url + "/#vod/" + pids[name])
                page.get_by_test_id("vodx-video").filter(has_text=name + " stream").click()
                page.get_by_test_id("thumb-find").click()
                ready(7)
                shot("thumb-" + name)
                check(f"{name}: six to pick from, and the big one", page.get_by_test_id("thumb-pick").count() == 6)
                if name == "irl":
                    page.get_by_test_id("thumb-close").click()
            before = pixels()
            page.get_by_test_id("thumb-words").fill("this is *crazy*")
            page.wait_for_timeout(200)
            words = pixels()
            check("the words change the picture", words != before)
            page.get_by_test_id("thumb-arrow").check()
            page.wait_for_timeout(200)
            arrow = pixels()
            check("the arrow is drawn", arrow != words)
            page.get_by_test_id("thumb-big").scroll_into_view_if_needed()
            box = page.get_by_test_id("thumb-big").bounding_box()
            page.mouse.move(box["x"] + box["width"] * .5, box["y"] + box["height"] * .15)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] * .3, box["y"] + box["height"] * .8, steps=4)
            page.mouse.up()
            page.wait_for_timeout(200)
            check("and goes where it's dragged", pixels() != arrow)
            page.get_by_role("radiogroup", name="Words go").get_by_role("radio", name="Right").click()
            page.get_by_role("radiogroup", name="Lettering").get_by_role("radio", name="Montserrat").click()
            page.get_by_role("radiogroup", name="Colour").get_by_role("radio", name="Pink").click()
            page.get_by_test_id("thumb-frame").nth(3).click()
            ready(7)
            shot("thumb-edited")
            for name in ("In a box", "Whole picture", "Cut out"):
                was = pixels()
                page.get_by_role("radio", name=name).click()
                page.wait_for_timeout(200)
                check(f"{name} is another picture", pixels() != was)
            page.get_by_test_id("thumb-pick").nth(1).click()
            other = page.get_by_test_id("thumb-words").input_value()
            page.get_by_test_id("thumb-pick").nth(0).click()
            check("each choice keeps its own changes", other != "this is *crazy*" and page.get_by_test_id("thumb-words").input_value() == "this is *crazy*")
            page.get_by_test_id("thumb-use").click()
            page.get_by_test_id("thumb-using").wait_for(timeout=20_000)
            made = thumbnail.path_of(server.projects[pids["cam"]])
            info = engine.probe(made)
            check("the thumbnail is a 1280x720 picture under 2 MB", (info["width"], info["height"]) == (1280, 720) and os.path.getsize(made) < 2_000_000, info)
            if SHOTS:
                shutil.copy(made, os.path.join(SHOTS, "thumb-saved.jpg"))
            page.reload()
            page.get_by_test_id("thumb-open").wait_for()
            page.get_by_test_id("thumb-panel").scroll_into_view_if_needed()
            shot("thumb-panel")
            page.get_by_test_id("thumb-open").click()
            ready(7)
            check("it's as you left it after a reload", page.get_by_test_id("thumb-words").input_value() == "this is *crazy*"
                  and page.get_by_test_id("thumb-use").inner_text() == "In use", page.get_by_test_id("thumb-use").inner_text())
            page.get_by_test_id("thumb-more").click()
            page.wait_for_function("document.querySelectorAll('[data-testid=thumb-frame]').length > 6", timeout=60_000)
            check("Make 6 more shows new ones", page.get_by_test_id("thumb-pick").count() >= 3)
            for width in (1280, 390):
                page.set_viewport_size({"width": width, "height": 844})
                page.wait_for_timeout(200)
                wide = page.evaluate("[document.documentElement.scrollWidth, document.querySelector('.main').scrollWidth - document.querySelector('.main').clientWidth]")
                seg = page.get_by_role("radiogroup", name="Lettering").bounding_box()
                check(f"the lettering fits a window {width} wide", seg["x"] + seg["width"] <= width, seg)
                check(f"fits a window {width} wide", wide[0] <= width and wide[1] <= 0, wide)
                over = page.get_by_test_id("thumb-editor").evaluate("e => e.scrollWidth - e.clientWidth")
                check(f"the editor fits a window {width} wide", over <= 0, over)
            shot("thumb-phone")
            page.keyboard.press("Escape")
            check("Escape closes the editor", page.get_by_test_id("thumb-editor").count() == 0)
            page.get_by_test_id("thumb-forget").click()
            page.get_by_test_id("thumb-using").wait_for(state="detached")
            check("Don't use it takes it off the upload", thumbnail.path_of(server.projects[pids["cam"]]) == "" and os.path.isfile(made))
            check("no page errors", not errors, errors)
            browser.close()
    try:
        urllib.request.urlopen(f"{url}/api/thumbnail/frame?video={pids['cam']}&id=../../project")
        check("the frame address serves frames only", False)
    except urllib.error.HTTPError as e:
        check("the frame address serves frames only", e.code == 404, e.code)
    srv.shutdown()

shutil.rmtree(tmp, ignore_errors=True)
print("FAILED: " + ", ".join(failures) if failures else "PASSED")
sys.exit(1 if failures else 0)
