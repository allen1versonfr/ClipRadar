"""
YouTube for clips (5.1): Moments' "YouTube too" makes two edits of one moment (the TikTok one as set, and a 16:9
YouTube one with no title card), Exports lists which is which, and the YouTube one goes to YouTube with Settings ›
YouTube's ready-made choices: the pass-through (Open YouTube Studio) and the title and description from templates.

  python tests/test_youtube_clips.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_ytc_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_ytc_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


import render_queue  # noqa: E402
import ytclips  # noqa: E402

# ---- the YouTube edit's settings
o = render_queue.youtube_opts({"layout": "cam", "aspect": "9:16", "track": "auto", "punch": "beat", "caption_size": 120}, {"width": 1920, "height": 1080})
check("the YouTube edit is 16:9, the whole picture, nothing followed or zoomed, captions as set",
      o == {"layout": "full", "aspect": "16:9", "track": "off", "punch": "off", "caption_size": 120}, o)
check("a stream that isn't 16:9 is shown whole on a blurred background",
      render_queue.youtube_opts({}, {"width": 1440, "height": 1080})["layout"] == "blur")

# ---- Settings › YouTube: ready-made, changeable
cfg = ytclips.load()
check("ready-made: public, not made for kids, published (6.31.0)", cfg["visibility"] == "public" and cfg["kids"] is False
      and cfg["publish"] is True and "{title}" in cfg["title"], cfg)
cfg = ytclips.save({"visibility": "unlisted", "tags": " stream,  funny ,, clips", "publish": True, "nonsense": 1, "kids": "yes"})
check("changed and kept, tidied", cfg["visibility"] == "unlisted" and cfg["tags"] == "stream, funny, clips" and cfg["publish"] is True
      and cfg["kids"] is False and "nonsense" not in ytclips.load(), cfg)
check("an unknown visibility goes back to public", ytclips.save({"visibility": "everyone"})["visibility"] == "public")
# 6.31.0: Press Post for me publishes with the choices as they are (it was public, whatever was set)
opts = ytclips.upload_opts(ytclips.clean({"visibility": "private", "kids": True, "publish": True, "tags": "a, b"}))
check("Press Post for me: published, with the choices as they are", opts == {"kids": True, "tags": "a, b", "visibility": "private",
      "publish": True}, opts)
opts = ytclips.upload_opts(ytclips.clean({"visibility": "unlisted", "kids": True, "publish": False}))
check("off: Settings › YouTube's choices as they are, Publish left to you", opts == {"kids": True, "tags": "",
      "visibility": "unlisted", "publish": False}, opts)
ytclips.save({"visibility": "private", "kids": True})
sched = ytclips.prepare_upload(type("S", (), {"save_queue_soon": staticmethod(lambda *a: None)}), {"id": "s1", "path": "x"}, {"id": "j"}, True, "scheduled")
check("a scheduled post goes out as Public, as agreed", sched["visibility"] == "public" and sched["kids"] is False and sched["publish"], sched)
ytclips.save(dict(ytclips.DEFAULTS))
clean = ytclips.texts({"title": "The dog walked in", "post": "From Jason's stream\n\n#twitch",
                      "link": "https://twitch.tv/videos/1", "name_fields": {"streamer": "Jason"}})
check("a source-only auto caption uses the moment's title for Shorts and gives credit once",
      clean["title"] == "The dog walked in" and clean["description"] == "From Jason's stream: https://twitch.tv/videos/1\n\n#twitch", clean)
it = {"title": "He did NOT see that coming", "post": "No way 😂 #gaming #fail", "link": "https://twitch.tv/videos/1?t=1h2m3s",
      "name_fields": {"streamer": "Jason"}}
t = ytclips.texts(it)
check("the title and description come from the templates", t["title"] == "No way 😂"
      and t["description"] == "No way 😂 #gaming #fail\n\nFrom Jason's stream: https://twitch.tv/videos/1?t=1h2m3s", t)
# 5.8.2: a TikTok clip goes up as a Short called by the caption you wrote, not by the hook on its cover
short = {"platform": "tiktok", "title": "OME", "name_fields": {"streamer": "jasontheween"},
         "post": "Jason blitez the lobby in valorant\n\n#jasontheween #funnymoments #twitch"}
check("a Short is called by your caption, not by the yellow title on its cover",
      ytclips.texts(short)["title"] == "Jason blitez the lobby in valorant", ytclips.texts(short))
check("a caption that's only hashtags: the title on the video",
      ytclips.texts(dict(short, post="#jasontheween #twitch"))["title"] == "OME")
check("no caption at all: the title on the video", ytclips.texts(dict(short, post=""))["title"] == "OME")
t = ytclips.texts(dict(short, post="when the #1 fan gets #blitzed lol #twitch"))
check("hashtags inside the caption go, a number like #1 stays", t["title"] == "when the #1 fan gets lol", t)
check("the YouTube edit (16:9, no title card) keeps the title you gave it",
      ytclips.texts(dict(short, platform="youtube", title="Jason vs the lobby"))["title"] == "Jason vs the lobby")
check("what you typed in Exports still wins over the caption",
      ytclips.texts(dict(short, yt_text={"title": "Typed in Exports", "description": ""}))["title"] == "Typed in Exports")
check("with no streamer or link, no empty 'From' line", ytclips.texts({"title": "T", "post": "P"})["description"] == "P")
it["yt_text"] = {"title": "My own <title>", "description": "Typed for this clip"}
t = ytclips.texts(it)
check("what you typed for a clip wins, made a title YouTube takes", t == {"title": "My own title", "description": "Typed for this clip"}, t)

if not shutil.which("ffmpeg"):
    print("[skip] no ffmpeg here")
else:
    import server  # noqa: E402
    import studio  # noqa: E402
    srv, url = server.start(7988)

    def api(path, body=None):
        req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=20).read())
        except urllib.error.HTTPError as e:
            return {"status": e.code, **json.loads(e.read() or b"{}")}

    vod = os.path.join(tempfile.mkdtemp(prefix="vc_ytc_v_"), "stream.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=30", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=30", "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", vod], check=True)
    job = api("/api/analyze", {"source": vod, "count": 3, "events": False})["job"]
    end = time.time() + 120
    while time.time() < end and api(f"/api/job/{job}")["status"] == "running":
        time.sleep(0.3)
    pid = api(f"/api/job/{job}")["result"]["pid"]
    clip = {"id": 1, "rank": 1, "start": 5, "end": 11, "title": "Big moment", "post": "Big moment #clip"}
    r = api("/api/queue/add", {"pid": pid, "clip": clip, "opts": {"layout": "full", "captions": False, "hw_encode": False}, "youtube": True})
    check("keeping with YouTube too queues the clip", r.get("id") and r.get("platform") == "tiktok", r)
    end = time.time() + 240
    items = []
    while time.time() < end:
        items = api("/api/queue")["items"]
        if len(items) == 2 and all(x["status"] in ("done", "error") for x in items):
            break
        time.sleep(0.5)
    by = {x.get("platform"): x for x in items}
    check("and its YouTube edit: two renders of the one moment", sorted(by) == ["tiktok", "youtube"]
          and all(x["status"] == "done" for x in items), [(x.get("platform"), x["status"], x.get("error")) for x in items])
    if len(by) == 2 and all(x["status"] == "done" for x in items):
        import engine  # noqa: E402
        a, b = (engine.probe(os.path.join(by[k]["folder"], by[k]["name"])) for k in ("tiktok", "youtube"))
        check("the TikTok edit is 9:16", (a["width"], a["height"]) == (1080, 1920), (a["width"], a["height"]))
        check("the YouTube edit is standard YouTube, 1920 x 1080", (b["width"], b["height"]) == (1920, 1080), (b["width"], b["height"]))
        check("named apart in the same folder", "(YouTube)" in by["youtube"]["name"] and by["tiktok"]["name"] != by["youtube"]["name"],
              (by["tiktok"]["name"], by["youtube"]["name"]))
        check("the list says Clip Radar can upload, from the first answer", isinstance(api("/api/queue").get("uploads"), dict))
        # Open YouTube Studio: the file shown, the upload page opened, the title and description given to copy
        del studio.opened[:]
        r = api("/api/yt_handoff", {"item": by["youtube"]["id"], "title": "Typed title", "description": "Typed description"})
        check("Open YouTube Studio shows the file and opens YouTube's upload page",
              ("url", ytclips.UPLOAD_URL) in studio.opened and any(k == "reveal" for k, _ in studio.opened), studio.opened)
        check("with the title and description to paste", r.get("title") == "Typed title" and r.get("description") == "Typed description", r)
        yt = next(x for x in api("/api/queue")["items"] if x["id"] == by["youtube"]["id"])
        check("and the clip says YouTube Studio was opened", (yt.get("yt") or {}).get("url") == ytclips.UPLOAD_URL, yt.get("yt"))
    # 5.4: the YouTube edit worked on in Moments like the TikTok one: its own cut, title, description and settings
    api("/api/queue/clear", {})
    r = api("/api/clip_state", {"pid": pid, "id": 1, "yt": {"start": 2, "end": 14, "userTrim": True, "title": "YouTube <title>",
                                                            "userTitle": True, "postText": "For YouTube", "userPost": True,
                                                            "gain": 3, "userGain": True, "title_junk": 1}})
    saved = next((x for x in api(f"/api/project/{pid}").get("clips", []) if x.get("id") == 1), {})
    check("the YouTube edit is kept with the clip", (saved.get("yt") or {}).get("start") == 2 and saved["yt"].get("end") == 14
          and saved["yt"].get("title") == "YouTube <title>" and saved["yt"].get("userGain") and "title_junk" not in saved["yt"], saved.get("yt"))
    api("/api/clip_state", {"pid": pid, "id": 1, "yt": {"userTrim": True, "start": 3, "end": 3.5}})
    saved = next((x for x in api(f"/api/project/{pid}").get("clips", []) if x.get("id") == 1), {})
    check("a YouTube cut under a second isn't kept, and nothing changed means no YouTube edit", "yt" not in saved, saved.get("yt"))
    ytclip = dict(clip, start=2, end=14, title="YouTube <title>")
    r = api("/api/queue/add", {"pid": pid, "clip": clip, "opts": {"layout": "full", "captions": False, "hw_encode": False},
                               "youtube": {"clip": ytclip, "opts": {"layout": "blur", "captions": False, "hw_encode": False, "aspect": "9:16"},
                                           "text": {"title": "YouTube <title>", "description": "For YouTube"}}})
    end = time.time() + 240
    items = []
    while time.time() < end:
        items = api("/api/queue")["items"]
        if len(items) == 2 and all(x["status"] in ("done", "error") for x in items):
            break
        time.sleep(0.5)
    by = {x.get("platform"): x for x in items}
    check("both edits rendered", sorted(by) == ["tiktok", "youtube"] and all(x["status"] == "done" for x in items),
          [(x.get("platform"), x["status"], x.get("error")) for x in items])
    if len(by) == 2 and all(x["status"] == "done" for x in items):
        import engine  # noqa: E402
        a, b = (engine.probe(os.path.join(by[k]["folder"], by[k]["name"])) for k in ("tiktok", "youtube"))
        check("each edit has its own cut (6 s for TikTok, 12 s for YouTube)",
              abs(a["duration"] - 6) < 0.6 and abs(b["duration"] - 12) < 0.6, (a["duration"], b["duration"]))
        check("the YouTube edit is 16:9 whatever its settings said", (b["width"], b["height"]) == (1920, 1080), (b["width"], b["height"]))
        inner = next(x for x in server.queue if x["id"] == by["youtube"]["id"])
        check("its settings are the ones made for it (blurred background)", inner["opts"].get("layout") == "blur", inner["opts"])
        check("its title and description are the ones written for it",
              ytclips.texts(inner) == {"title": "YouTube title", "description": "For YouTube"}, ytclips.texts(inner))
    # 5.6: Moments › No captions and No watermark, for one clip
    api("/api/queue/clear", {})
    import exports  # noqa: E402
    exports.save({"watermark": {"on": True, "marks": [{"kind": "text", "text": "@me", "pos": "br"}]}})
    api("/api/queue/add", {"pid": pid, "clip": dict(clip, no_captions=True, no_watermark=True),
                           "opts": {"layout": "full", "captions": True, "hw_encode": False}})
    api("/api/queue/add", {"pid": pid, "clip": dict(clip, id=2), "opts": {"layout": "full", "captions": True, "hw_encode": False}})
    inner = [x for x in server.queue]
    bare = next(x for x in inner if x["clip_id"] == 1)
    plain = next(x for x in inner if x["clip_id"] == 2)
    check("a clip with No captions renders without them, and with No watermark without the watermark",
          bare["opts"].get("captions") is False and not bare["export"]["watermark"]["on"], (bare["opts"].get("captions"), bare["export"]["watermark"]))
    check("the clips without them pressed keep both", plain["opts"].get("captions") is True and plain["export"]["watermark"]["on"],
          (plain["opts"].get("captions"), plain["export"]["watermark"]))
    check("and No captions is kept with the clip in Moments", (api("/api/clip_state", {"pid": pid, "id": 1, "noCaptions": True, "noWatermark": True}) or {}).get("ok")
          and next(x for x in api(f"/api/project/{pid}")["clips"] if x["id"] == 1).get("noCaptions") is True)
    api("/api/queue/clear", {})
    exports.save({"watermark": {"on": False, "marks": []}})
    check("a clip that isn't rendered can't go", api("/api/yt_handoff", {"item": "nope"}).get("status") == 400)
    r = api("/api/youtube", {"visibility": "private"})
    check("Settings › YouTube is saved through the app", r.get("visibility") == "private" and api("/api/youtube")["visibility"] == "private", r)

print(f"\n{len(failures)} failed" if failures else "\nall passed")
os._exit(1 if failures else 0)
