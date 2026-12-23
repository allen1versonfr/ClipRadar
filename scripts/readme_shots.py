"""
Retakes the README screenshots (docs/images/*.png) and redraws its banner, from the real app: the real server and
UI, in a real browser, on a real VOD you have permission to show (--video, with its chat replay as --chat),
or else on a sample stream drawn for it: the mock-ups' cartoon scenes (docs/images/plans/fresh-look/mockups/mock.js),
with a made-up chat. Nothing is staged in the page: the clips, titles, flags and renders are what Clip Radar made
of that video. Results is the one screen that needs posts, so its posts and numbers are made up (results_sample).

Whisper isn't run (no model download): the clips are marked as listened to, as they are once Whisper has
found no speech, and the captions are typed in on the Captions tab, as a user would. Live clipping isn't
pictured: without a real stream it could only show a session still connecting.

Needs FFmpeg on PATH, the React build (cd web && npm run build) and Playwright.

  python scripts/readme_shots.py            # writes docs/images
  python scripts/readme_shots.py <folder>   # or somewhere else, to compare first
  python scripts/readme_shots.py --video "NMS BOXING 5.mp4" --chat chat.json   # a real VOD and its chat
  python scripts/readme_shots.py --video FRIENDSGIVING.mp4 --streamer jasontheween --count 14   # no chat: name the streamer

The video's file name is the project's title in the pictures. The chat is a TwitchDownloader-style JSON
(its "streamer" names the channel).
"""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import argparse  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_ap = argparse.ArgumentParser()
_ap.add_argument("out", nargs="?", default=os.path.join(ROOT, "docs", "images"))
_ap.add_argument("--video", help="a real video to show instead of the generated sample")
_ap.add_argument("--chat", help="its chat replay (TwitchDownloader JSON)")
_ap.add_argument("--count", type=int, default=6, help="how many clips to ask for (more shows weaker ones too: green, yellow and red scores)")
_ap.add_argument("--streamer", help="the streamer's name for titles and captions, as typed under Title B (no chat file names it)")
_ap.add_argument("--scores-only", action="store_true",
                 help="print the clips' scores and colours, and take no pictures (to try a stretch or a --count)")
_ap.add_argument("--banner-only", action="store_true", help="redraw banner.png and take no pictures")
ARGS = _ap.parse_args()
OUT = os.path.abspath(ARGS.out)
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_shots_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_shots_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"     # no update check in the pictures
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "src"))

from playwright.sync_api import sync_playwright  # noqa: E402

import shot_scores  # noqa: E402  (next to this script)
import safety  # noqa: E402
import server  # noqa: E402
import listening  # noqa: E402
from browser import launch  # noqa: E402

VIEW = {"width": 1440, "height": 900}
safety.save_config({"custom": ["door"]})         # one of the sample chat's words gets a flag to show


def _no_whisper(pid, order, model, lang):
    job = server.new_job("listen")
    server.projects[pid]["listen_job"] = job["id"]
    return job


listening.start_listening = _no_whisper


MOCK = os.path.join(ROOT, "docs", "images", "plans", "fresh-look", "mockups", "mock.js")
SCENE = 45                                            # seconds of each scene in the sample stream
SAID = [("that sunset drift", "the timing is insane"), ("ONE TAP", "across the whole map"), ("diamonds on the last block", "CLIP THAT"),
        ("he dropped the turkey", "LMAOOO"), ("the whole city heard that", "KEKW"), ("RUN RUN RUN", "do not open that door")]


def scenes(page, folder: str, kind: str, w: int, h: int) -> list:
    """The mock-ups' six cartoon scenes as pictures: "h" a stream with its facecam, "v" a finished clip."""
    with open(MOCK, encoding="utf-8") as fh:
        js = fh.read()
    page.set_viewport_size({"width": w, "height": h})
    page.set_content(f"<style>*{{margin:0}}body>svg{{display:block;width:{w}px;height:{h}px}}</style><body></body>")
    page.add_script_tag(content=js + ";window.drawScene = scene")
    out = []
    for k in range(6):
        page.evaluate("([i, k]) => { document.body.innerHTML = drawScene(i, k) }", [k, kind])
        out.append(os.path.join(folder, f"{kind}{k}.jpg"))
        page.screenshot(path=out[-1], type="jpeg", quality=92)
    return out


def sample_stream(page, folder: str) -> tuple:
    """(video, chat file): the scenes one after another, a slow push in on each, a loud moment and a burst of chat in each."""
    pics = scenes(page, folder, "h", 1280, 720)
    order = [3, 0, 5, 2, 4, 1]
    loud = [k * SCENE + 24 for k in range(len(order))]
    parts = []
    for k, pic in enumerate(pics):
        parts.append(os.path.join(folder, f"part{k}.mp4"))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-t", str(SCENE), "-i", pic,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", "60", "-pix_fmt", "yuv420p", parts[-1]], check=True)
    listed = os.path.join(folder, "parts.txt")
    with open(listed, "w", encoding="utf-8") as fh:
        fh.writelines(f"file '{parts[k]}'\n" for k in order)
    secs = SCENE * len(order)
    vod = os.path.join(folder, "Sample stream.mp4")
    gain = "+".join(f"between(t,{t},{t + 4})*{34 - 4 * k}" for k, t in enumerate(loud))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listed,
                    "-f", "lavfi", "-i", f"anoisesrc=d={secs}:c=pink:a=0.03:seed=3",
                    "-af", f"volume='1+{gain}':eval=frame", "-shortest", "-c:v", "copy", "-c:a", "aac", vod], check=True)
    says = [(t, "hello") for t in range(3, secs, 9)]
    for k, t in enumerate(loud):
        says += [(t + 1 + n * 0.25, SAID[order[k]][n % 2 if n % 3 else 0]) for n in range(34 - 5 * k)]
    chat = os.path.join(folder, "chat.json")
    with open(chat, "w", encoding="utf-8") as fh:
        json.dump({"streamer": {"name": "nova_plays", "id": 1}, "video": {"title": "Sample stream", "length": secs},
                   "comments": [{"content_offset_seconds": t, "commenter": {"display_name": f"viewer{n % 23}"},
                                 "message": {"body": b, "fragments": [{"text": b}]}} for n, (t, b) in enumerate(sorted(says))]}, fh)
    return vod, chat


def results_sample(page) -> None:
    """Made-up posts for the Results picture: names, titles and numbers alike."""
    import performance
    performance.READER = lambda key, url: (None, "no network")
    os.makedirs(performance.thumb_dir(), exist_ok=True)
    scenes(page, performance.thumb_dir(), "v", 180, 320)
    titles = [["That sunset drift", "He took the long way home"], ["One tap across the map", "He never saw it coming"],
              ["Diamonds on the last block", "He dug straight down"], ["He dropped the turkey", "Dinner did not go to plan"],
              ["The whole city heard that", "Lights out at midnight"], ["Do not open that door", "RUN RUN RUN"]]      # one pair a scene
    now, day, rnd = time.time(), 86400, random.Random(4)
    d = performance._load()
    d["accounts"]["tiktok:A"] = {"platform": "tiktok", "ids": ["A"], "handles": ["sample"], "name": "@sample", "first": now - 90 * day}
    d["accounts"]["youtube:B"] = {"platform": "youtube", "ids": ["B"], "handles": ["S"], "name": "Sample", "first": now - 90 * day}
    for i in range(46):
        views, age = int(1500 * 2.718 ** rnd.gauss(1.1, 1.1)), 1.5 + i * 1.5
        for pl, acc, share in (("tiktok", "tiktok:A", 1.0), ("youtube", "youtube:B", 0.33)):
            if pl == "youtube" and i % 3:
                continue
            vid = f"771400000000000{i:04d}" if pl == "tiktok" else f"Qx81abc{i:04d}"
            snaps = [{"m": m, "age_h": h, "views": int(views * share * f), "likes": int(views * share * f) // 11,
                      "comments": int(views * share * f) // 260, "t": now}
                     for m, h, f in (("1h", 1, 0.08), ("1d", 24, 0.5), ("3d", 72, 0.85), ("7d", 168, 1.0)) if h / 24 <= age]
            d["posts"][f"{pl}:{vid}"] = {
                "platform": pl, "video_id": vid, "url": "https://example.com/" + vid, "account": acc, "item": f"it{i}",
                "posted_at": now - age * day, "state": "done" if age > 7 else "collecting", "missed": [], "how": "studio", "snaps": snaps,
                "clip": {"title": titles[i % 6][i // 6 % 2], "streamer": ["nova_plays", "jessjams", "rhinogg"][i % 3], "length": 27, "title_from": "said",
                         "score": 60 + i % 38, "feat": {"chat": 2.0, "laugh": 0.9}, "thumb": f"/files/_views/v{i % 6}.jpg"}}


BANNER = """<style>
@font-face {{ font-family: Inter; font-weight: 400; src: url({url}/ui/fonts/Inter-Regular.woff) }}
@font-face {{ font-family: Inter; font-weight: 700; src: url({url}/ui/fonts/Inter-Bold.woff) }}
* {{ margin: 0; box-sizing: border-box }}
body {{ width: 1280px; height: 420px; overflow: hidden; background: #0e1411; color: #bdc8c1; font: 400 25px/1.4 Inter; position: relative }}
.words {{ position: absolute; left: 72px; top: 112px; width: 600px }}
.name {{ display: flex; align-items: center; gap: 22px; font-size: 76px; font-weight: 700; line-height: 1; letter-spacing: -.03em; color: #f0f5f2; margin-bottom: 30px }}
.name img {{ width: 84px; height: 84px; border-radius: 18px }}
b {{ color: #2fe36f }}
.p {{ position: absolute; width: 156px; height: 277px; border-radius: 18px; overflow: hidden }}
.p svg {{ display: block; width: 100%; height: 100% }}
</style><div class="words"><div class="name"><img src="{url}/ui/icon.svg" alt="">Clip Radar</div>
Find the best moments in your Twitch streams and turn them into <b>ready-to-post TikToks</b>.</div>
<div class="p" style="left:712px;top:96px"></div><div class="p" style="left:882px;top:46px"></div><div class="p" style="left:1052px;top:96px"></div>"""


def banner(browser, url: str) -> None:
    """The README's banner: the logo, the name and three of the mock-ups' clips, in the app's colours (tokens.css)."""
    page = browser.new_page(viewport={"width": 1280, "height": 420}, device_scale_factor=2)
    page.goto(url + "/ui/icon.svg")      # the app's own address, so its fonts load
    page.goto(url + "/#home")
    page.set_content(BANNER.format(url=url))
    with open(MOCK, encoding="utf-8") as fh:
        page.add_script_tag(content=fh.read() + ";document.querySelectorAll('.p').forEach((e, i) => { e.innerHTML = scene([0, 2, 4][i], 'v') })")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(500)
    page.screenshot(path=os.path.join(OUT, "banner.png"))
    page.close()


def call(url, path, body=None):
    rq = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(),
                                headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(rq) as r:
        return json.load(r)


def wait(fn, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.3)
    raise TimeoutError(getattr(fn, "__name__", "condition"))


def main() -> None:
    if not shutil.which("ffmpeg") or not (server.WEB_DIR / "index.html").is_file():
        sys.exit("Needs FFmpeg on PATH and the React build (cd web && npm run build).")
    os.makedirs(OUT, exist_ok=True)
    if ARGS.banner_only:
        srv, url = server.start(7989)
        with sync_playwright() as pw:
            browser = launch(pw)
            banner(browser, url)
            browser.close()
        server.SHUTTING_DOWN[0] = True
        srv.shutdown()
        return
    tmp = tempfile.mkdtemp(prefix="vc_shots_media_")
    if ARGS.video:
        vod = os.path.abspath(ARGS.video)
    else:
        with sync_playwright() as pw:
            drawer = launch(pw)
            vod, ARGS.chat = sample_stream(drawer.new_page(), tmp)
            drawer.close()
    srv, url = server.start(7989)
    try:
        body = {"source": vod, "count": ARGS.count}
        if ARGS.chat:
            body["chat_file"] = os.path.abspath(ARGS.chat)
        job = call(url, "/api/analyze", body)["job"]
        wait(lambda: call(url, "/api/job/" + job)["status"] != "running", 1800)
        done = call(url, "/api/job/" + job)
        if done["status"] != "done":
            sys.exit(f"Analysis {done['status']}: {done.get('error')}")
        print("\n".join(done.get("log") or []))
        pid = done["result"]["pid"]
        for d in server.projects[pid]["clips"]:          # as after Whisper found no speech: titles are final
            d["listened"] = True
        if ARGS.streamer:                                 # as typed in "Add the streamer's name for title B"
            call(url, "/api/streamer", {"pid": pid, "name": ARGS.streamer})
        took = (server.jobs[job].get("ended") or time.time()) - server.jobs[job]["started"]
        print("\n".join(shot_scores.report(server.projects[pid]["clips"], took)))
        if ARGS.scores_only:
            return

        with sync_playwright() as pw:
            browser = launch(pw)
            page = browser.new_page(viewport=VIEW, device_scale_factor=2)      # sharp on any screen

            def shot(name: str, top: bool = True) -> None:
                # passing notices ("Auto-frame: no face on screen") would cover the picture: they're cleared,
                # and the screen is shown from its top unless the shot is about something further down
                # hidden, not removed: React owns those elements
                page.evaluate("document.querySelector('[data-testid=toasts]').style.visibility = 'hidden'")
                if top:
                    page.evaluate("document.querySelector('.main').scrollTo(0, 0)")
                page.wait_for_timeout(300)
                page.screenshot(path=os.path.join(OUT, name))
                page.evaluate("document.querySelector('[data-testid=toasts]').style.visibility = ''")

            page.goto(url + "/#home")
            page.wait_for_selector("[data-testid=running-now]")
            page.wait_for_timeout(800)
            shot("home.png")

            page.goto(url + f"/#review/{pid}")
            page.wait_for_selector("[data-testid=rv-row]")
            page.locator("[data-testid=rv-row]").first.click()
            page.wait_for_function("document.querySelector('[data-testid=rv-video]')?.readyState >= 2", timeout=60000)
            page.wait_for_timeout(1200)
            shot("review.png")

            # red scores below the visible list get a picture of their own: the first red clip selected, the
            # list scrolled to it, so the yellow, grey and red ones above it show together
            rows = page.locator("[data-testid=rv-row]")
            red = rows.filter(has=page.locator(".qpill.low"))
            box = red.first.bounding_box() if red.count() else None
            if red.count() and (box is None or box["y"] + box["height"] > VIEW["height"]):
                red.first.scroll_into_view_if_needed()
                red.first.click()
                page.wait_for_function("document.querySelector('[data-testid=rv-video]')?.readyState >= 2", timeout=60000)
                page.evaluate("el => el.scrollIntoView({block: 'end'})", red.first.element_handle())
                page.wait_for_timeout(1200)
                shot("review-scores.png", top=False)
                rows.first.scroll_into_view_if_needed()
                rows.first.click()
                page.wait_for_timeout(1200)

            page.get_by_role("tab", name="Text", exact=True).click()
            page.get_by_label("Captions on the video").check()
            page.wait_for_timeout(600)
            shot("text.png")

            page.get_by_role("tab", name="Captions", exact=True).click()
            for words in ("no way he actually hit that", "chat is losing it"):
                page.get_by_role("button", name="+ Add caption at playhead").click()
                line = page.get_by_test_id("rv-captions").locator("input[value='New caption']").element_handle()
                line.fill(words)
                line.press("Enter")
                page.evaluate("(() => { const v = document.querySelector('[data-testid=rv-video]'); v.currentTime += 2 })()")
                page.wait_for_timeout(500)
            page.wait_for_timeout(800)
            shot("captions.png")

            page.get_by_role("tab", name="Clip", exact=True).click()
            for n in range(1, 5):                # keeping one opens the next
                page.get_by_role("button", name="Keep and render").last.click()
                wait(lambda: len(server.queue) >= n, 30)
                page.wait_for_timeout(600)
                if n == 1:                       # nothing was heard in the others: no captions on them
                    page.get_by_role("tab", name="Text", exact=True).click()
                    page.get_by_label("Captions on the video").uncheck()
                    page.wait_for_timeout(400)
            wait(lambda: sum(q.get("status") == "done" for q in server.queue) >= 4, 300)
            call(url, "/api/schedule/rules", {"agreed": time.time(), "platforms": {
                "tiktok": {"on": True, "times": ["12:00", "18:15"]}, "shorts": {"on": True, "times": ["15:30"]}}})
            page.goto(url + "/#exports")
            page.wait_for_selector("[data-testid=export-row]")
            page.locator("[data-testid=export-row]").first.click()
            page.wait_for_timeout(4000)          # the status bar catches up with the finished render
            page.mouse.move(5, VIEW["height"] - 5)          # off the poster, whose tick box shows under the pointer
            shot("exports.png")

            call(url, "/api/schedule/add", {"where": "both", "items": [q["id"] for q in server.queue]})
            page.goto(url + "/#schedule")
            page.wait_for_selector("[data-testid=sched-row]")
            page.wait_for_timeout(1500)
            shot("schedule.png")

            page.goto(url + "/#compilations")
            page.wait_for_selector("[data-testid=cp-clip]")
            page.get_by_test_id("cp-best").click()
            page.wait_for_selector("[data-testid=cp-item]")
            page.get_by_test_id("cp-name").fill("Best of December")
            page.wait_for_timeout(2500)
            shot("compilations.png")

            page.goto(url + "/#history")
            page.wait_for_timeout(2500)
            shot("history.png")

            page.goto(url + "/#settings/safety")
            page.wait_for_selector("[data-testid=sf-table]")
            page.wait_for_timeout(800)
            page.get_by_test_id("set-safety").scroll_into_view_if_needed()
            page.evaluate("document.querySelector('[data-testid=set-safety]').scrollIntoView({block: 'start'})")
            shot("content-check.png", top=False)

            page.goto(url + f"/#review/{pid}")
            page.wait_for_selector("[data-testid=rv-row]")
            page.locator("[data-testid=rv-row]").first.click()
            page.get_by_role("tab", name="Layout", exact=True).click()
            page.wait_for_timeout(1200)
            shot("layout.png")

            drawer = browser.new_page()
            results_sample(drawer)
            drawer.close()
            page.goto(url + "/#results")
            page.wait_for_selector("[data-testid=results-row]")
            page.wait_for_timeout(1000)
            shot("results.png")
            banner(browser, url)
            browser.close()
    finally:
        server.SHUTTING_DOWN[0] = True
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("Screenshots written to", OUT)


if __name__ == "__main__":
    main()
