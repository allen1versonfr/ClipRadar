"""
6.13.0: a streamer's YouTube channel is that streamer (streamers.creator, streamers.link_channels): the same name, hashtags
and per-streamer tags as their Twitch streams, and one row on Streamers. Not the same and Split are never undone.

  python tests/test_youtube_owner.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import exports  # noqa: E402
import hashtags  # noqa: E402
import ledger  # noqa: E402
import server as S  # noqa: E402
import streamers  # noqa: E402
import titles  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


ROOT = os.path.join(DATA, "projects")
TW, YT = "https://www.twitch.tv/videos/29000000{:02d}", "https://www.youtube.com/watch?v=abcdefgh{:03d}"


def project(folder, source, streamer, **meta):
    wd = os.path.join(ROOT, folder)
    os.makedirs(wd, exist_ok=True)
    clip = {"id": 1, "start": 90, "end": 115, "peak": 100, "at": 100, "state": "kept", "title": f"{folder} moment", "score": 70, "kind": "hype"}
    json.dump(dict({"source": source, "title": f"{folder} video", "streamer": streamer, "started_at": time.time() - 9 * 86400,
                    "platform": "youtube" if "youtu" in source else "twitch"}, **meta), open(os.path.join(wd, "meta.json"), "w"))
    json.dump({"v": 1, "video": "sig", "source": source, "title": "t", "streamer": streamer, "clips": [clip], "gems": [],
               "removed": [], "book": {}}, open(os.path.join(wd, "project.json"), "w"))
    return {"workdir": wd, "source": source, "streamer": streamer, "title": meta.get("title", f"{folder} video")}


for i, n in enumerate(("jasontheween", "yugi2x", "cinna", "nova", "novatv", "kai", "marlon")):
    twitch = project(n, TW.format(i), n)
json.dump({"targets": [{"id": "t1", "source": "https://www.twitch.tv/kai", "on": True}]}, open(os.path.join(DATA, "targets.json"), "w"))
yt = project("jyt", YT.format(1), "@jasontheweenvods", uploader="JasonTheWeen VODs")
other = project("oyt", YT.format(2), "@geminitay", uploader="GeminiTay")
marlon = project("myt", YT.format(3), "@marlonlive", uploader="Marlon Live")
hub = project("hyt", YT.format(4), "@streamervods", uploader="Streamer VODs", title="YUGI2X reacts to the worst takes")
ledger.start(data_dir=DATA, roots=[ROOT], first_import=True, wait=20, network=False)
ledger.flush(30)
end = time.time() + 30
while ledger.status()["import"]["state"] not in ("done", "failed") and time.time() < end:
    time.sleep(0.05)

C = streamers.creator
check("a VOD channel is its streamer", C("@JasonTheWeenVODs") == "jasontheween" and C("@jasontheween") == "jasontheween")
check("found by the channel's name when the handle doesn't say", C("@jtw_archive99", "Jason The Ween VODs") == "jasontheween")
check("a channel of nobody known is nobody", C("@geminitay", "GeminiTay") == "" and C("", "") == "")
check("a name two streamers share goes to the one it's exactly", C("@novaclips") == "nova", C("@novaclips"))
check("a short name only counts for a target", C("@kaiclips") == "kai")
check("a VOD channel of nobody known: the streamer its title names", C("@streamervods", "Streamer VODs", "Yugi2x reacts") == "yugi2x")
check("... not when it names two", C("@streamervods", "", "Yugi2x and Marlon react") == "")
check("... and an ordinary channel naming a guest stays its own", C("@geminitay", "GeminiTay", "with yugi2x") == "")

hashtags.save({"file": {"streamers": {"jasontheween": ["#WeenArmy"]}}, "post": {"streamers": {"yugi2x": ["#Yugi"]}}})
name = S._streamer_name(yt)
f = exports.fields_for({"title": "t"}, dict(yt, streamer_display=name), "tiktok")
check("its clips' file tags are the streamer's, with YouTube's tag", hashtags.file_tags(f["streamer"], platform=f["platform"])
      == ["#jasontheween", "#WeenArmy", "#YouTubeClips"], hashtags.file_tags(f["streamer"], platform=f["platform"]))
tags = titles.generate([], [], streamer=name, platform="youtube")["hashtags"]
check("so are its post tags", tags[0] == "#jasontheween" and not any("vods" in t for t in tags), tags)
check("the video found by its title gets that streamer's too", hashtags.post_tags([], S._streamer_name(hub), "tiktok") == ["#Yugi"])
check("tags typed for the streamer's other channel are used too", hashtags._for({"JasonTheWeenVODs": ["#x"]}, "jasontheween") == ["#x"]
      and hashtags._for({"kaiclips": ["#x"]}, "xqc") == [])
tags = titles.generate([], [], streamer=S._streamer_name(other), platform="youtube")["hashtags"]
check("a channel of nobody known gets its own name as a tag", tags[0] == "#geminitay", tags)
check("a Twitch stream's name is as it was", S._streamer_name(twitch) == "marlon" and "_owner" not in twitch)
check("the name you typed wins", S._streamer_name(dict(yt, streamer_display="Jason")) == "Jason")
check("a stream live on YouTube, by its link", S._streamer_name({"source": "https://www.youtube.com/@cinnalive/live", "streamer": ""}) == "cinna")

streamers.not_same(["marlon", "marlonlive"])
check("Not the same is your word", C("@marlonlive", "Marlon Live") == "" and S._streamer_name(marlon) == "@marlonlive")
check("Streamers: the channel is merged on its own, nobody else is", streamers.link_channels() == 1)
rows = {r["name"]: r for r in streamers.streamer_list()["rows"]}
check("... one row, both counted", "jasontheweenvods" not in rows and rows["jasontheween"]["moments"] == 2 and
      {"geminitay", "marlonlive", "streamervods", "nova", "novatv"} <= set(rows), sorted(rows))
check("... once", streamers.link_channels() == 0)
streamers.split("jasontheweenvods")
check("Split stays split", streamers.link_channels() == 0 and C("@jasontheweenvods") == "" and S._streamer_name(yt) == "@jasontheweenvods",
      S._streamer_name(yt))
streamers.merge(["jasontheween", "jasontheweenvods"], "jasontheweenvods")
check("merged by you, whichever name you kept: the Twitch name goes on the tags", S._streamer_name(yt) == "jasontheween", S._streamer_name(yt))
t0 = time.perf_counter()
for _ in range(1000):
    S._streamer_name(yt)
check("looked up once per video", time.perf_counter() - t0 < 0.2)

ledger.stop(10)
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.stdout.flush()
os._exit(1 if failures else 0)
