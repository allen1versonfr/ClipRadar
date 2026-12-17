"""
6.9.0, Phase 4 of docs/plans/clip-intelligence-primary.md: streamer pages (streamers.py).

  - the status is a label: a streamer marked declined is posted as before (no warning, no hold, caption untouched)
  - a page's numbers: moments found, kept and posted, posts (made here and matched), median views and median pct,
    takedowns, games, from the ledger and performance.json, against a count by hand
  - every streamer is listed, with targets; the status and median pct are there to sort by
  - average VOD views: asked at most once a day, a refusal keeps the last value and isn't asked again that day
  - Forget a streamer (§9): status, notes and log; with "also their history", their moments, versions, posts and
    readings too, which reading the files again doesn't bring back
  - schema 3 opens a schema 2 ledger and keeps what's in it

On a fake clock with the uploads stubbed: nothing posts anywhere, Twitch isn't asked.

  python tests/test_streamers.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import statistics
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
DATA = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402
import performance  # noqa: E402
import streamers  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def raises(fn, *parts):
    try:
        fn()
    except ValueError as e:
        return all(p in str(e) for p in parts) or str(e)
    return "accepted"



# ---------------------------------------------------------------- data: two streamers, posts, a project on disk

ROOT = os.path.join(DATA, "projects")
NOW = time.time()
DAY = 86400
SRC = "https://www.twitch.tv/videos/2900000001"


def project(folder, src, streamer, clips, games):
    wd = os.path.join(ROOT, folder)
    os.makedirs(wd, exist_ok=True)
    json.dump({"source": src, "title": f"{streamer} stream", "streamer": streamer, "started_at": NOW - 60 * DAY,
               "game": games[0][2], "games": [{"start": a, "end": b, "game": g} for a, b, g in games]},
              open(os.path.join(wd, "meta.json"), "w", encoding="utf-8"))
    json.dump({"v": 1, "video": "sig", "source": src, "title": "t", "streamer": streamer, "clips": clips, "gems": [],
               "removed": [], "book": {}}, open(os.path.join(wd, "project.json"), "w", encoding="utf-8"))
    return wd


def clip(i, at, state, title):
    return {"id": i, "start": at - 10, "end": at + 15, "peak": at, "at": at, "state": state, "title": title,
            "score": 70, "kind": "hype"}


JWD = project("jason1", SRC, "jason", [clip(1, 100, "kept", "the floor gives way under him"),
                                       clip(2, 900, "kept", "chat votes him out of the lobby"),
                                       clip(3, 2000, "skipped", "nothing much here"),
                                       clip(4, 4000, "kept", "he finally beats the boss on stream")],
              [(0, 1500, "Just Chatting"), (1500, 9000, "Elden Ring")])
project("jason2", "https://www.twitch.tv/videos/2900000002", "jason", [clip(1, 300, "kept", "jason rage quits again")],
        [(0, 9000, "Elden Ring")])
project("mira1", "https://www.twitch.tv/videos/2900000003", "mira", [clip(1, 50, "kept", "mira trips over the cable")],
        [(0, 9000, "Minecraft")])


def snap(views, t):
    return [{"m": "7d", "t": t + 7 * DAY, "age_h": 168.0, "views": views, "likes": 1, "comments": 0, "via": "post"}]


def post(vid, posted, views, streamer="", key="", caption="", takedown=None, account="tiktok:A"):
    p = {"platform": "tiktok", "video_id": vid, "url": f"https://www.tiktok.com/@me/video/{vid}", "account": account,
         "how": "studio" if key else "studio_list", "posted_at": posted, "item": "", "snaps": snap(views, posted),
         "state": "done", "next": 0.0, "tries": 0, "confirm": 0, "fails": [], "missed": [],
         "clip": {"streamer": streamer, "source": SRC if key else "", "key": key, "title": caption, "title_from": "",
                  "length": None, "score": None, "feat": {}, "thumb": ""}}
    if takedown:
        p["takedown"] = {"verdict": takedown, "why": "", "how": "you", "at": round(posted)}
    return p


# 12 posts on one account, oldest first: the first five have nothing before them to be compared with (WARMUP)
POSTS = {}
plan = [("f1", 3000, "", "", "an old post about nothing"), ("f2", 5000, "", "", "another one"),
        ("f3", 1000, "mira", "", "mira trips over the cable"), ("f4", 8000, "", "", "filler"),
        ("f5", 2000, "", "", "more filler"),
        ("j1", 12000, "jason", f"{SRC}|100", "the floor gives way under him"),
        ("j2", 4000, "jason", f"{SRC}|900", "chat votes him out of the lobby"),
        ("m1", 1500, "mira", "", "mira again"),
        ("j3", 30000, "jason", f"{SRC}|4000", "he finally beats the boss on stream"),
        ("o1", 6000, "", "", "Nobody saw this coming #jason #fyp"),          # older post: the matcher's streamer link
        ("j4", 900, "jason", f"{SRC}|100", "the floor gives way (again)"),
        ("f6", 2500, "", "", "a post of nobody")]
for i, (vid, views, who, key, cap) in enumerate(plan):
    POSTS[f"tiktok:{vid}"] = post(vid, NOW - (40 - i) * DAY, views, who, key, cap,
                                  takedown="removed" if vid == "j2" else None)
json.dump({"version": 1, "enabled": True, "posts": POSTS, "sites": {}, "external": {}, "studio_reports": {},
           "accounts": {"tiktok:A": {"platform": "tiktok", "name": "@me", "handles": ["me"]},
                        "tiktok:B": {"platform": "tiktok", "name": "@second", "handles": ["second"]}}},
          open(os.path.join(DATA, "performance.json"), "w", encoding="utf-8"))
performance.reset_cache()
json.dump({"targets": [{"id": "t1", "source": "https://www.twitch.tv/jason", "on": True},
                       {"id": "t2", "source": "https://www.twitch.tv/neverclipped", "on": True}]},
          open(os.path.join(DATA, "targets.json"), "w", encoding="utf-8"))

ledger.start(data_dir=DATA, roots=[ROOT], first_import=True, wait=20, network=False)
ledger.flush(30)
end = time.time() + 30
while ledger.status()["import"]["state"] not in ("done", "failed") and time.time() < end:
    time.sleep(0.05)
ledger.match_posts(wait=True, timeout=60)


def rows(q, *args):
    c = sqlite3.connect(os.path.join(DATA, "ledger.db"))
    try:
        return c.execute(q, args).fetchall()
    finally:
        c.close()


check("schema 3 or later (6.11.0 is 4)", rows("PRAGMA user_version")[0][0] >= 3, rows("PRAGMA user_version"))

# ---------------------------------------------------------------- a page's numbers, against a count by hand
pg = streamers.page("jason")
pct = performance.scored(performance._load(), performance.USUAL_SPAN)[0]
mine = ["tiktok:j1", "tiktok:j2", "tiktok:j3", "tiktok:o1", "tiktok:j4"]
by_hand_views = statistics.median([POSTS[k]["snaps"][0]["views"] for k in mine])
by_hand_pct = int(round(statistics.median([pct[k] for k in mine if pct.get(k) is not None])))
st = pg["stats"]
check("posts: four from clips made here and one older post matched by its hashtag",
      (st["posts"], st["made_here"], st["matched"]) == (5, 4, 1), st)
check("median views match a count by hand", st["median_views"] == by_hand_views, (st["median_views"], by_hand_views))
check("median pct is the median of each post's 'better than N%' in Results", st["median_pct"] == by_hand_pct
      and st["pct_n"] == 5, (st["median_pct"], by_hand_pct, st["pct_n"]))
check("moments found, kept and posted", pg["moments"] == {"found": 5, "kept": 4, "streams": 2, "posted": 3}, pg["moments"])
check("takedowns", st["takedowns"] == {"removed": 1, "restricted": 0}, st["takedowns"])
check("games, by how many of their streams", [(g["game"], g["streams"]) for g in pg["games"]][:2]
      == [("Elden Ring", 2), ("Just Chatting", 1)], pg["games"])
check("channels: the Twitch target", [(c["platform"], c["channel"], c["target"]) for c in pg["channels"]]
      == [("twitch", "jason", True)], pg["channels"])
check("what Clip Radar learned for them comes along", isinstance(pg["learned"], dict) and "facts" in pg["learned"],
      pg["learned"])
check("nothing filled in yet", (pg["status"], pg["status_word"], pg["notes"], pg["log"])
      == ("", "Not contacted", "", []), pg)
check("nothing about agreements on the page or the list", "agreements" not in pg and "agreement" not in pg)
try:
    streamers.page("nobodyatall")
    check("a streamer Clip Radar never saw is refused", False)
except KeyError:
    check("a streamer Clip Radar never saw is refused", True)
check("a name that isn't one is refused", raises(lambda: streamers.page("../x"), "name") is True)

lst = streamers.streamer_list()["rows"]
names = [r["name"] for r in lst]
check("every streamer is listed: with posts, moments, or a target", {"jason", "mira", "neverclipped"} <= set(names)
      and names[0] == "jason", names)
mira = next(r for r in lst if r["name"] == "mira")
check("... each with what to sort by: status and median pct", {"status", "status_word", "median_pct", "posts"} <= set(mira)
      and mira["posts"] == 2 and next(r for r in lst if r["name"] == "neverclipped")["target"], mira)

# ---------------------------------------------------------------- what you fill in
pg = streamers.update("jason", {"status": "contacted", "notes": "Emailed on the 2nd", "collaborators": "mira",
                                "others": "@jasonclipsdaily"})
check("status, notes, collaborators and who else clips them are kept",
      (pg["status"], pg["status_word"], pg["notes"], pg["collaborators"], pg["others"])
      == ("contacted", "Contacted", "Emailed on the 2nd", "mira", "@jasonclipsdaily"), pg)
check("a status that isn't one is refused", raises(lambda: streamers.update("jason", {"status": "best friends"}),
                                                   "status") is True)
pg = streamers.add_log("jason", "Sent the first email", "2026-12-02")
pg = streamers.add_log("jason", "He replied: send the clips", "2026-12-05")
check("the log, newest first, with its dates", [e["note"] for e in pg["log"]] == ["He replied: send the clips",
                                                                                  "Sent the first email"]
      and time.localtime(pg["log"][1]["at"])[:3] == (2026, 12, 2), pg["log"])
pg = streamers.remove_log("jason", pg["log"][1]["id"])
check("a log entry can be removed", [e["note"] for e in pg["log"]] == ["He replied: send the clips"])
check("an empty log entry is refused", raises(lambda: streamers.add_log("jason", "  "), "Write") is True)

# ---------------------------------------------------------------- Exports and Schedule
import poster  # noqa: E402
import server  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402
import ytclips  # noqa: E402

poster.INLINE[0] = True
poster.JITTER = 0
import schedule  # noqa: E402
T = [schedule.local_to_epoch("2026-12-16T12:00")]
poster.NOW[0] = T[0]
log = {"uploads": [], "yt": []}
studio_auto.available = lambda: True
studio_auto.check_page = lambda site, url, **k: {"signed_in": True, "ok": True}
studio_auto.upload = lambda path, caption, press, url, step, check=lambda: None, **k: log["uploads"].append(caption) or {
    "posted": True, "pressed": True}
youtube_auto.upload_youtube = lambda path, title, desc, *a, **k: log["yt"].append(desc) or {"ready": True, "published": True}
clips = tempfile.mkdtemp(prefix="vc_clip_")


def item(i, streamer="jason", post_text=None):
    path = os.path.join(clips, f"{i}.mp4")
    open(path, "wb").write(b"x" * 1000)
    it = {"id": i, "pid": "p", "clip_id": 1, "title": i, "post": post_text if post_text is not None else f"{i} #fyp",
          "path": path, "status": "done", "start": 0.0, "end": 25.0, "platform": "tiktok", "created": 1,
          "learn_key": f"{SRC}|{9000 + len(server.queue)}", "thumb": "", "history": [], "streamer": streamer,
          "safety": {"level": "clean", "flags": []}}
    with server.queue_lock:
        server.queue.append(it)
    return it


def run(minutes, step=60):
    for _ in range(int(minutes * 60 / step)):
        T[0] += step
        poster.NOW[0] = T[0]
        poster.tick(server)


# the status is a label for you: declined changes nothing about posting
streamers.update("jason", {"status": "declined"})
it = item("declined")
pv = poster.posted_view(server, "declined")
check("Exports' check says nothing about the streamer's status", "permission" not in (pv.get("tiktok") or {})
      and "permission" not in (pv.get("shorts") or {}), pv)
ps = poster.schedule_post(server, it, "tiktok", at=T[0] + 30 * 60, force=True)
sv = next(x for x in poster.view(server)["posts"] if x["id"] == ps["id"])
check("... nor does Schedule", "perm_warn" not in (sv.get("already") or {}), sv.get("already"))
run(40)
check("a scheduled post of a streamer marked declined goes out, its caption as you wrote it",
      ps["state"] == "posted" and log["uploads"][-1] == "declined #fyp", (ps, log["uploads"]))
desc = ytclips.texts(dict(it, yt_text={"description": "From jason's stream"}))["description"]
check("... and YouTube's description is left as it is", desc == "From jason's stream", desc)
poster.NOW[0] = None
streamers.update("jason", {"status": "approved"})

# ---------------------------------------------------------------- Forget a streamer (§9)
streamers.update("mira", {"status": "replied", "notes": "nice"})
streamers.add_log("mira", "talked", "2026-12-01")
before = rows("SELECT count(*) FROM moments")[0][0]
out = streamers.forget("mira")
pg = streamers.page("mira")
check("Forget: status, notes and log deleted", (pg["status"], pg["notes"], pg["log"]) == ("", "", [])
      and out["log"] == 1, (out, pg))
check("... moments stay", rows("SELECT count(*) FROM moments")[0][0] == before and pg["moments"]["found"] == 1)
out = streamers.forget("jason", history=True)
check("... also their history: their moments, versions, posts and readings", out["moments"] == 5 and out["posts"] == 5
      and out["streams"] == 2 and rows("SELECT count(*) FROM moments WHERE streamer='jason'") == [(0,)]
      and rows("SELECT count(*) FROM posts WHERE post_id IN ('tiktok:j1','tiktok:o1')") == [(0,)]
      and rows("SELECT count(*) FROM readings WHERE post_id='tiktok:j3'") == [(0,)], out)
check("... others' are left alone", rows("SELECT count(*) FROM moments WHERE streamer='mira'") == [(1,)]
      and rows("SELECT count(*) FROM posts WHERE post_id='tiktok:f3'") == [(1,)])
os.utime(os.path.join(JWD, "project.json"))
d = performance._load()
d["posts"]["tiktok:j3"]["snaps"].append({"m": "late", "t": NOW, "views": 31000, "via": "profile"})
performance._save()
ledger.catch_up(wait=True, timeout=60)
ledger.post_changed("tiktok:j3", d["posts"]["tiktok:j3"])
ledger.flush(30)
check("reading the files again doesn't bring them back", rows("SELECT count(*) FROM moments WHERE streamer='jason'") == [(0,)]
      and rows("SELECT count(*) FROM streams WHERE streamer='jason'") == [(0,)]
      and rows("SELECT count(*) FROM posts WHERE post_id='tiktok:j3'") == [(0,)], rows("SELECT streamer FROM streams"))
check("a new stream of theirs is recorded as usual", project("jason3", "https://www.twitch.tv/videos/2900000099", "jason",
                                                             [clip(1, 10, "kept", "new day new stream")],
                                                             [(0, 99, "Fortnite")]) and ledger.catch_up(wait=True)
      and rows("SELECT count(*) FROM moments WHERE streamer='jason'") == [(1,)])

# ---------------------------------------------------------------- the ledger off: pages say so, posting is untouched
ledger.stop(10)
try:
    streamers.update("mira", {"notes": "x"})
    check("with the ledger off, an edit is refused with a sentence", False)
except ledger.Unavailable as e:
    check("with the ledger off, an edit is refused with a sentence", "history" in str(e), str(e))

# ---------------------------------------------------------------- schema 2 to 3 keeps what's there
old = os.path.join(tempfile.mkdtemp(prefix="vc_m_"), "ledger.db")
c = sqlite3.connect(old)
ledger.MIGRATIONS[0](c)
ledger.MIGRATIONS[1](c)
c.execute("INSERT INTO streamers(name, first_seen) VALUES ('kept', 1)")
c.commit()
was = ledger.migrate(c)
check("schema 2 to 3: the streamer kept, the new columns empty", was == 2
      and c.execute("SELECT name, status, notes, vod_views FROM streamers").fetchall() == [("kept", "", "", "")]
      and c.execute("SELECT count(*) FROM forgotten").fetchone() == (0,))
c.close()

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
