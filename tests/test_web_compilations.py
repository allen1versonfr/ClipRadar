"""
The Compilations screen (6.24.0) in a real browser, on the real server, with real FFmpeg and short made-up clips.

  - only clips whose file is on this PC are offered; search, streamer and Add the best 10 pick among them
  - Select all adds every clip that matches, once each (6.34.0)
  - picked clips are numbered, moved with the arrows and by dragging, and still there after a reload
  - Make the video joins them in that order; leaving the screen meanwhile and coming back finds it again
  - Made lists it with its length and clips; Change clips brings the clips back; Delete deletes that file only
  - History's Pick for a compilation adds to the same video
  - Best of last month fills a video in, its chapters go up with it, and broken ones don't; clips used before are named (6.61.0)
  - a file is only served or deleted by its name in the Compilations folder

Needs the React build (cd web && npm run build) and Playwright; skipped without them.

  python tests/test_web_compilations.py
"""

from __future__ import annotations

import json
import os
import sqlite3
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
DATA = os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
WORK = os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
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

import compilation  # noqa: E402
import engine  # noqa: E402
import ledger  # noqa: E402
import locations  # noqa: E402
import server  # noqa: E402
from browser import launch  # noqa: E402

if not (server.WEB_DIR / "index.html").is_file():
    print("SKIPPED: the React UI isn't built (cd web && npm ci && npm run build)")
    sys.exit(0)

NAMES = ["He walks into the wrong lobby", "Chat makes him sing", "The jump scare", "Loses to a bot", "Deleted one"]
COLOURS = ["0x7a4dd8", "0xd8584d", "0x2f8fd8", "0xd8a63a"]
SECS = [1.5, 2, 1, 1.2]


def ledger_on():
    ledger.start(data_dir=DATA, roots=[], first_import=True, wait=20, network=False)
    end = time.time() + 20
    while time.time() < end and ledger.status()["import"]["state"] not in ("done", "failed"):
        time.sleep(0.05)
    ledger.flush(30)


files = []
for i, (c, s) in enumerate(zip(COLOURS, SECS)):
    out = os.path.join(WORK, f"c{i}.mp4")
    subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color={c}:s=360x640:r=30:d={s}", "-f", "lavfi", "-i",
                    f"sine=f=440:r=44100:d={s}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", out], check=True)
    files.append(out)
ledger_on()
ledger.stop(10)
db = sqlite3.connect(os.path.join(DATA, "ledger.db"))
now = time.time()
with db:
    for i, name in enumerate(NAMES, 1):
        who = "nova" if i % 2 else "jason"
        db.execute("INSERT INTO streams(stream_id, started_at, first_seen, last_seen) VALUES (?,?,1,1)", (f"s{i}", now - 86400 * i))
        db.execute('INSERT INTO moments(moment_id, stream_id, start, "end", title, quality, first_seen, streamer, decision) VALUES (?,?,0,?,?,?,?,?,?)',
                   (i, f"s{i}", 2, name, 50 + 10 * i, now, who, "kept"))
        db.execute('INSERT INTO versions(version_id, moment_id, path, rendered_at, start, "end") VALUES (?,?,?,?,0,?)',
                   (f"v{i}", i, files[i - 1] if i <= 4 else os.path.join(WORK, "gone.mp4"), now - 3600 * i, SECS[i - 1] if i <= 4 else 9))
db.close()
ledger_on()
srv, url = server.start(7996)


def ask(path, body=None):
    r = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            return f.status, f.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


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
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    t = page.get_by_test_id
    order = lambda: page.eval_on_selector_all("[data-testid=cp-item]", "xs => xs.map(x => +x.dataset.id)")      # noqa: E731

    def until(fn, want, secs=15):
        end = time.time() + secs
        while time.time() < end and fn() != want:
            page.wait_for_timeout(100)
        return fn()

    page.goto(url + "/next/#home")
    t("nav-compilations").click()
    t("cp-clip").first.wait_for()
    names = page.locator(".rail a span").all_inner_texts()
    check("Compilations is in the menu, with the long videos", names[names.index("Compilations") + 1] == "Export VOD", names)
    check("the clips that are on this PC, newest first", page.eval_on_selector_all("[data-testid=cp-clip]", "xs => xs.map(x => +x.dataset.id)") == [1, 2, 3, 4])
    page.wait_for_function("[...document.querySelectorAll('.cp-wall img')].filter(i => i.complete && i.naturalWidth).length === 4", timeout=10000)
    check("each with its own picture", True)
    fits = page.evaluate("(a => { const r = document.createRange(); r.selectNodeContents(a.querySelector('span')); return a.getBoundingClientRect().width - r.getBoundingClientRect().width })(document.querySelector('[data-testid=nav-compilations]'))")
    check("its name fits its block in the menu", fits >= 0, fits)
    t("cp-search").fill("scare")
    check("search finds one", until(lambda: t("cp-clip").count(), 1) == 1)
    t("cp-search").fill("")
    until(lambda: t("cp-clip").count(), 4)
    t("cp-streamer").select_option("jason")
    check("one streamer's", until(lambda: t("cp-clip").count(), 2) == 2)
    t("cp-best").click()
    check("Add the best 10 takes that streamer's, best first", until(order, [4, 2]) == [4, 2], order())
    t("cp-streamer").select_option("")
    until(lambda: t("cp-clip").count(), 4)
    # 6.34.0: Select all takes what matches, keeps what's in already, and has nothing left to do after
    t("cp-all").click()
    check("Select all adds the rest, in the order shown", until(order, [4, 2, 1, 3]) == [4, 2, 1, 3], order())
    check("and is off once they're all in", until(t("cp-all").is_disabled, True))
    # 6.62.0: Unselect all, beside it, and its Undo
    t("cp-none").click()
    check("Unselect all takes every clip out", until(order, []) == [], order())
    check("and is off then", until(t("cp-none").is_disabled, True))
    t("toast-action").first.click()
    check("Undo puts them back in the same order", until(order, [4, 2, 1, 3]) == [4, 2, 1, 3], order())
    page.get_by_role("button", name="Take all out").click()
    until(order, [])
    t("cp-streamer").select_option("nova")
    until(lambda: t("cp-clip").count(), 2)
    t("cp-all").click()
    check("Select all takes only what the filters match", until(order, [1, 3]) == [1, 3], order())
    page.get_by_role("button", name="Take all out").click()
    until(order, [])
    month = time.strftime("%Y-%m", time.localtime(now - 86400 * 3))
    have = [i for i in (1, 3) if time.strftime("%Y-%m", time.localtime(now - 86400 * i)) == month]
    t("cp-days").select_option(month)
    page.wait_for_function("n => document.querySelectorAll('[data-testid=cp-clip]').length === n", arg=len(have))
    t("cp-all").click()
    check("a streamer's month: Select all takes just those", until(order, have) == have, order())
    page.get_by_role("button", name="Take all out").click()
    until(order, [])
    t("cp-days").select_option("0")
    t("cp-score").select_option("80")
    check("80 and up, of that streamer's", until(lambda: t("cp-clip").count(), 1) == 1)
    t("cp-all").click()
    check("Select all follows the score too", until(order, [3]) == [3], order())
    page.get_by_role("button", name="Take all out").click()
    until(order, [])
    t("cp-score").select_option("0")
    t("cp-streamer").select_option("jason")
    until(lambda: t("cp-clip").count(), 2)
    t("cp-best").click()
    until(order, [4, 2])
    t("cp-streamer").select_option("")
    until(lambda: t("cp-clip").count(), 4)
    page.locator("[data-testid=cp-clip][data-id='1']").click()
    check("a click adds one at the end", until(order, [4, 2, 1]) == [4, 2, 1], order())
    check("its place is on its picture", page.locator("[data-testid=cp-clip][data-id='1'] .cp-n").inner_text() == "3")
    check("how many and how long", t("cp-count").inner_text() == "3 clips · 0:05", t("cp-count").inner_text())
    page.get_by_role("button", name=f"Move {NAMES[0]} up").click()
    check("an arrow moves it", until(order, [4, 1, 2]) == [4, 1, 2], order())
    t("cp-item").nth(2).drag_to(t("cp-item").nth(0))
    check("dragging moves it", until(order, [2, 4, 1]) == [2, 4, 1], order())
    page.get_by_role("radio", name="Oldest first").click()
    check("oldest first", until(order, [4, 2, 1]) == [4, 2, 1], order())
    page.get_by_role("radio", name="Horizontal").click()
    t("cp-how").wait_for()
    check("Horizontal says how the clips will look (6.35.0)", "3 clips on a blurred background" in t("cp-how").inner_text(), t("cp-how").inner_text())
    if os.environ.get("CLIPRADAR_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], "cp-how.png"))
    page.get_by_role("radio", name="Auto").click()
    page.get_by_role("radio", name="Mine").click()
    page.reload()
    t("cp-item").first.wait_for()
    check("still there after a reload", order() == [4, 2, 1], order())
    t("cp-watch").click()
    page.locator("[data-testid=cp-through] video").wait_for()
    check("it can be watched through before it's made", page.locator("[data-testid=cp-through] video").get_attribute("src") == "/api/compilation/clip/4?shape=")
    t("cp-watch").click()
    censor = page.get_by_role("radiogroup", name="Censoring")
    check("censored afresh, muted unless you say (6.38.0)", censor.get_by_role("radio", name="Mute").get_attribute("aria-checked") == "true")
    censor.get_by_role("radio", name="Leave in").click()        # there's no speech model here to listen with

    # made while you're on another screen
    t("cp-name").fill("Best of the week")
    t("cp-make").click()
    t("cp-progress").wait_for()
    t("nav-history").click()
    t("history-compile").wait_for()
    t("history-compile").click()
    page.locator("[data-testid=history-row][data-moment='3'] [data-testid=history-pick]").check()
    check("History adds to the same video", "4 clips in your compilation" in t("history-picking").inner_text(), t("history-picking").inner_text())
    t("history-to-compilations").click()
    folder = locations.folder("compilations")
    out = os.path.join(folder, "Best of the week.mp4")
    until(lambda: os.path.isfile(out) and not compilation._making.locked(), True, 90)
    check("the file is there", os.path.isfile(out), os.listdir(folder) if os.path.isdir(folder) else "")
    page.reload()                       # the screen may have been told already, or been away when it finished
    t("cp-tab-made").click()
    t("cp-made").first.wait_for()
    check("Made lists it", t("cp-made").count() == 1 and "Best of the week" in t("cp-made").inner_text(), t("cp-made").all_inner_texts())
    info = page.locator(".cp-reel").inner_text()
    check("with its length, clips and shape", "3 clips" in info and "0:05" in info and "Vertical" in info, info)
    check("its video plays from the PC", ask("/api/compilation/made/" + urllib.parse.quote("Best of the week.mp4"))[0] == 200)

    # ---- 6.37.0: the upload buttons, as in Exports (the sites themselves are stood in for)
    import performance
    import studio
    import studio_auto
    import youtube_auto
    sent, hold = [], [True]

    def fake_tiktok(path, caption, press_post, url, step, check, **kw):
        step("Uploading the video to TikTok")
        sent.append(("tiktok", path, caption))
        while hold[0]:
            check()
            time.sleep(0.05)
        return {"posted": True, "pressed": True, "url": ""}

    def fake_youtube(path, title, description, url, step, check, opts=None):
        sent.append(("youtube", path, title, description))
        return {"published": True, "url": "https://youtu.be/abcdefghijk"}

    studio_auto.available = lambda: True
    studio_auto.upload, youtube_auto.upload_youtube, youtube_auto.wait_sent = fake_tiktok, fake_youtube, lambda *a: sent.append(("sent",)) or True
    import routes
    routes._uploads_cache["at"] = 0
    page.reload()
    t("cp-tab-made").click()
    t("cp-upload").wait_for()
    check("a vertical one starts on TikTok, with its name as the caption", t("tt-auto").is_visible() and not t("ytb-auto").is_visible()
          and t("tt-caption").input_value().startswith("Best of the week"), t("tt-caption").input_value())
    if os.environ.get("CLIPRADAR_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], "cp-upload.png"))
    t("tt-caption").fill("The week in one video #nova")
    t("tt-auto").click()
    until(lambda: len(sent), 1)
    check("Upload to TikTok sends the file and the caption", sent[:1] == [("tiktok", out, "The week in one video #nova")], sent)
    code, said = ask("/api/compilation/delete", {"name": "Best of the week.mp4"})
    check("it can't be deleted while it's going up", code == 400 and b"being uploaded" in said and os.path.isfile(out), said)
    iid = json.loads(ask("/api/compilation")[1])["made"][0]["upload"]["id"]
    ask("/api/handoff", {"item": iid, "auto": True, "caption": "again"})
    time.sleep(0.3)
    check("asked twice, it goes up once", len(sent) == 1, sent)
    hold[0] = False
    page.get_by_text("Posted at").wait_for()
    check("then it says it's posted", "TikTok confirmed it" in t("tt-status").inner_text(), t("tt-status").inner_text())
    t("cp-up-youtube").click()
    t("ytb-title").fill("Nova's best week")
    t("ytb-auto").click()
    page.get_by_text("Published on YouTube.").first.wait_for()
    check("Upload to YouTube sends the title, and waits for YouTube to have it all", [x[:3] for x in sent[1:]] == [("youtube", out, "Nova's best week"), ("sent",)], sent)
    it = next(x for x in performance.external_items() if x["id"] == iid)
    post = performance._load()["posts"].get("youtube:abcdefghijk") or {}
    check("Results follows it, as a compilation", (post.get("clip") or {}).get("kind") == "compilation" and ledger.post_kind(post) == "compilation"
          and it["posts"]["tiktok"]["state"] == "needed", (post, it.get("posts")))
    del studio.opened[:]
    t("ytb-studio").click()
    until(lambda: any(k == "reveal" for k, _ in studio.opened), True)
    check("Open YouTube Studio shows the file", ("reveal", out) in studio.opened, studio.opened)
    page.reload()
    t("cp-tab-made").click()
    t("cp-upload").wait_for()
    check("what you typed and the tab you were on are kept", until(lambda: t("ytb-title").is_visible(), True) and t("ytb-title").input_value() == "Nova's best week")
    check("one that isn't there is refused", ask("/api/yt_handoff", {"item": "compilation-nope"})[0] == 400)
    it["yt"] = {"at": 1, "auto": "working", "job": "gone"}
    up = json.loads(ask("/api/compilation")[1])["made"][0]["upload"]
    check("one cut off when Clip Radar closed says so", up["yt"]["auto"] == "failed" and "closed" in up["yt"]["error"], up["yt"])
    x = compilation._texts("Best of December.mp4", "horizontal", "nova")
    check("one streamer's: credited, with no empty link", x["yt_texts"]["title"] == "Best of December" and x["yt_texts"]["description"].endswith("From nova's streams"), x)
    check("several streamers': no credit made up", "From" not in compilation._texts("Best of December.mp4", "horizontal", "")["yt_texts"]["description"])
    t("cp-again").click()
    check("Change clips brings its clips back", until(order, [4, 2, 1]) == [4, 2, 1], order())

    # made while you watch
    t("cp-make").click()
    t("cp-done").wait_for(timeout=90000)
    check("the one just made is shown, under a name of its own", "Best of the week (2)" in t("cp-done").inner_text(), t("cp-done").inner_text())
    t("cp-see").click()
    check("and Made opens on it", until(lambda: t("cp-made").count(), 2) == 2 and "(2)" in page.locator(".cp-reel h2").inner_text())
    t("cp-delete").click()
    t("confirm-yes").click()
    check("Delete takes that one", until(lambda: t("cp-made").count(), 1) == 1 and os.listdir(folder) == ["Best of the week.mp4"], os.listdir(folder))
    t("cp-tab-new").click()
    check("and New no longer says it was saved (6.25.0)", until(lambda: t("cp-done").count(), 0) == 0)
    check("and no clip", all(os.path.isfile(f) for f in files))

    # ---- 6.61.0: Best of last month, chapters, and clips used before
    long = [os.path.join(WORK, f"long{k}.mp4") for k in range(3)]
    for k, f in enumerate(long):
        subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color={COLOURS[k]}:s=640x360:r=30:d=11", "-c:v", "libx264",
                        "-preset", "ultrafast", "-pix_fmt", "yuv420p", f], check=True)
    d = time.localtime()
    last = time.mktime((d.tm_year, d.tm_mon - 1, 10, 12, 0, 0, 0, 0, -1))
    db3 = sqlite3.connect(os.path.join(DATA, "ledger.db"), timeout=20)
    with db3:
        for k, f in enumerate(long):
            db3.execute("INSERT INTO streams(stream_id, started_at, first_seen, last_seen) VALUES (?,?,1,1)", (f"m{k}", last + k))
            db3.execute('INSERT INTO moments(moment_id, stream_id, start, "end", title, quality, first_seen, streamer, decision) VALUES (?,?,0,11,?,?,?,?,?)',
                        (50 + k, f"m{k}", f"Month {k}", 90 - k, now, "vesper", "kept"))
            db3.execute('INSERT INTO versions(version_id, moment_id, path, rendered_at, start, "end") VALUES (?,?,?,?,0,11)', (f"m{k}", 50 + k, f, now))
    db3.close()
    import thumbnail
    looked = []
    thumbnail.find = lambda pr, *a, **k: looked.append(pr["video"]) or {}
    page.reload()
    t("cp-last-month").wait_for()
    until(lambda: t("cp-clip").count() > 0, True)
    page.get_by_role("button", name="Take all out").click() if order() else None
    t("cp-last-month").click()
    page.get_by_text("Pick a streamer first.").wait_for()
    check("without a streamer it asks for one, and puts you there", page.evaluate("document.activeElement.dataset.testid") == "cp-streamer")
    t("cp-streamer").select_option("vesper")
    t("cp-last-month").click()
    check("Best of last month: that streamer's, best first", until(order, [50, 51, 52]) == [50, 51, 52], order())
    check("named, horizontal, and nothing made yet", t("cp-name").input_value().startswith("Best of vesper, ")
          and page.get_by_role("radio", name="Horizontal").get_attribute("aria-checked") == "true" and not compilation._making.locked(), t("cp-name").input_value())
    before = len(sent)
    t("cp-make").click()
    t("cp-done").wait_for(timeout=90000)
    t("cp-see").click()
    page.get_by_text("3 chapters, each where its clip starts").wait_for()
    text = t("ytb-desc").input_value()
    check("its description ends with a chapter a clip", text.endswith("0:00 Month 0\n0:11 Month 1\n0:22 Month 2"), text)
    check("its thumbnail is made without asking, once", until(lambda: len(looked), 1) == 1, looked)
    check("nothing went up by itself", len(sent) == before, sent)
    if os.environ.get("CLIPRADAR_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], "cp-chapters.png"))
    t("ytb-desc").fill(text.replace("0:11", "0:03"))
    page.get_by_text("The chapters will be left out when you upload").wait_for()
    if os.environ.get("CLIPRADAR_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], "cp-chapters-bad.png"))
    t("ytb-auto").click()
    until(lambda: any(x[0] == "youtube" for x in sent[before:]), True)
    up = next((x[3] for x in sent[before:] if x[0] == "youtube"), "none")
    check("broken ones don't go up, the rest does", "Month" not in up and "0:0" not in up and up.startswith("Best of vesper"), up)
    big = json.loads(ask("/api/compilation")[1])["made"][0]
    ask("/api/yt_handoff", {"item": big["upload"]["id"], "auto": True, "title": "x", "description": "Hi\n\n0:00 A\n0:02 B\n0:04 C"})
    until(lambda: len([x for x in sent[before:] if x[0] == "youtube"]), 2)
    check("nor when the screen didn't check them", [x[3] for x in sent[before:] if x[0] == "youtube"][-1] == "Hi", sent[before:])
    t("cp-again").click()
    check("Change clips says they were in it", until(lambda: "3 of these clips were in Best of vesper" in " ".join(t("cp-again-warn").all_inner_texts()), True))
    check("and so does each clip in the list", until(lambda: page.locator("[data-testid=cp-clip][data-id='50'] ~ [data-testid=cp-used]").count(), 1) == 1)
    check("it can still be made", t("cp-make").is_enabled())
    if os.environ.get("CLIPRADAR_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], "cp-again.png"))
        page.set_viewport_size({"width": 390, "height": 800})
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], "cp-again-phone.png"), full_page=True)
        page.set_viewport_size({"width": 1366, "height": 860})
    until(lambda: not any(j.get("status") == "running" for j in server.jobs.values()), True)
    page.goto("about:blank")
    ask("/api/compilation/delete", {"name": big["name"]})
    db3 = sqlite3.connect(os.path.join(DATA, "ledger.db"), timeout=20)
    with db3:
        db3.execute("DELETE FROM versions WHERE moment_id BETWEEN 50 AND 52")
    db3.close()
    page.goto(url + "/next/#compilations")
    page.get_by_role("button", name="Take all out").or_(t("cp-clip").first).first.wait_for()

    # any number of clips: the list scrolls on its own and Make the video stays in reach
    db2 = sqlite3.connect(os.path.join(DATA, "ledger.db"), timeout=20)
    with db2:
        for i in range(100, 350):
            db2.execute('INSERT INTO moments(moment_id, stream_id, start, "end", title, quality, first_seen, streamer, decision) VALUES (?,?,0,2,?,50,?,?,?)',
                        (i, "s1", f"Clip {i}", now, "nova", "kept"))
            db2.execute('INSERT INTO versions(version_id, moment_id, path, rendered_at, start, "end") VALUES (?,?,?,?,0,1)', (f"v{i}", i, files[2], now - 90000))
    db2.close()
    page.reload()
    until(lambda: t("cp-clip").count(), 60)
    t("cp-all").click()
    check("Select all takes all 254, on screen or not", until(lambda: t("cp-item").count(), 254) == 254, t("cp-item").count())
    box = t("cp-order").bounding_box()
    check("the picked list scrolls on its own", box["height"] <= 860 / 2 + 1, box)
    if os.environ.get("CLIPRADAR_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], "cp-many.png"))
    t("cp-item").last.get_by_role("button", name="up").click()
    check("its last one can still be moved", until(lambda: order()[-1] != 349 or order()[-2] == 349, True))
    page.get_by_role("button", name="Take all out").click()

    # 6.77.0: the reminder, left due for the sizes below
    t("cp-every").select_option("month")
    t("cp-day").select_option("0")
    check("the reminder says when the next one is", until(lambda: t("cp-next").is_visible(), True) and compilation.reminder()["every"] == "month")
    compilation._kept_reminder(set=1, last=now - 100 * 86400)
    page.reload()
    picked = len(compilation.reminder()["moments"])
    check("due: the clips since the last one are picked already", until(lambda: t("cp-item").count(), picked) == picked > 0, (t("cp-item").count(), picked))
    check("the bar at the bottom says so", until(lambda: page.get_by_role("link", name="Your monthly compilation is due").count(), 1) == 1)

    for w, h in ((1920, 1009), (1100, 700), (650, 700), (390, 800)):
        page.set_viewport_size({"width": w, "height": h})
        for tab in ("new", "made"):
            t(f"cp-tab-{tab}").click()
            page.wait_for_timeout(150)
            wide = page.evaluate("Math.max(document.documentElement.scrollWidth - innerWidth, (m => m.scrollWidth - m.clientWidth)(document.querySelector('main')))")
            check(f"{tab} fits at {w}x{h}", wide <= 0, wide)
            if os.environ.get("CLIPRADAR_SHOTS"):
                page.screenshot(path=os.path.join(os.environ["CLIPRADAR_SHOTS"], f"cp-{tab}-{w}.png"))

    # Settings' diagnostics: its label and its box have a gap (they touched until 6.24.0)
    page.set_viewport_size({"width": 1366, "height": 860})
    page.goto(url + "/next/#settings")
    box = page.get_by_label("Diagnostic journal size")
    box.wait_for(state="attached")
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    gap = box.evaluate("""el => { const r = document.createRange(); r.selectNode(el.closest('label').firstChild)
        const a = r.getBoundingClientRect(), b = el.getBoundingClientRect(); return b.left - a.right }""")
    check("Diagnostic journal size isn't against its box", gap >= 6, gap)
    check("no errors in the page", not errors, errors[:4])
    browser.close()

# only what's in the folder, by its name
with open(os.path.join(DATA, "secret.mp4"), "wb") as f:
    f.write(b"x")
for bad in ("../secret.mp4", "..\\secret.mp4", os.path.join(DATA, "secret.mp4"), "", "compilations.json"):
    code = ask("/api/compilation/made/" + urllib.parse.quote(bad, safe=""))[0]
    gone = ask("/api/compilation/delete", {"name": bad})[0]
    check(f"refused: {os.path.basename(bad) or 'no name'}", code == 404 and gone == 400, (code, gone))
check("nothing outside the folder was deleted", os.path.isfile(os.path.join(DATA, "secret.mp4")))
os.makedirs(os.path.join(folder, ".making_old"))
compilation._sweep()
check("parts left by a crash are cleared", os.listdir(folder) == ["Best of the week.mp4"], os.listdir(folder))
os.remove(os.path.join(DATA, "compilations.json"))
m = compilation.made()
check("one with no note is listed with its length", len(m) == 1 and m[0]["duration"] > 4 and m[0]["clips"] == 0, m)

server.SHUTTING_DOWN[0] = True
srv.shutdown()
ledger.stop(10)
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
