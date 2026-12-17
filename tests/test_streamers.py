"""
6.9.0, Phase 4 of docs/plans/clip-intelligence-primary.md: streamer pages (streamers.py).

  - the agreement rules: in force, expired, revoked, not started yet, another platform, another account; saving one
    that makes no sense is refused with a sentence
  - the permission check: no agreement is a quiet note, declined or none covering warns (naming why), one in force
    covering the platform and account is fine and gives its credit text
  - the credit text is added to the caption once (TikTok's caption, YouTube's description)
  - Exports' check (/api/posted-before) carries the permission; Schedule shows it
  - a scheduled post that would go out unseen (a new warning since you scheduled it) is held under Needs you; one you
    were shown goes out; Post now posts it anyway
  - a page's numbers: moments found, kept and posted, posts (made here and matched), median views and median pct,
    takedowns, games, from the ledger and performance.json, against a count by hand
  - every streamer is listed, with targets; the status and median pct are there to sort by
  - average VOD views: asked at most once a day, a refusal keeps the last value and isn't asked again that day
  - Forget a streamer (§9): notes, log and agreements; with "also their history", their moments, versions, posts and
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
from datetime import date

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


TODAY = date(2026, 12, 16)

# ---------------------------------------------------------------- the agreement rules
A = {"platforms": ["tiktok"], "accounts": [], "start": "2026-12-01", "end": "2027-01-31", "credit": "Clip of @jason"}
check("in force between its start and end", streamers.in_force(A, TODAY) and streamers.covers(A, "tiktok", "tiktok:A", TODAY))
check("not before it starts", not streamers.in_force(dict(A, start="2026-12-20"), TODAY))
check("expired: past its end date", not streamers.in_force(dict(A, end="2026-12-15"), TODAY)
      and streamers.in_force(dict(A, end="2026-12-16"), TODAY))
check("revoked: from the day it was revoked", not streamers.in_force(dict(A, revoked="2026-12-16"), TODAY)
      and streamers.in_force(dict(A, revoked="2026-12-17"), TODAY))
check("another platform isn't covered", not streamers.covers(A, "youtube", "", TODAY))
check("another account isn't covered; no account named covers all of yours",
      not streamers.covers(dict(A, accounts=["tiktok:B"]), "tiktok", "tiktok:A", TODAY)
      and streamers.covers(dict(A, accounts=["tiktok:A"]), "tiktok", "tiktok:A", TODAY)
      and streamers.covers(A, "tiktok", "tiktok:Z", TODAY))
check("an agreement with no platform is refused", raises(lambda: streamers.clean_agreement({"start": "2026-12-01"}),
                                                         "at least one platform") is True)
check("... with no start date", raises(lambda: streamers.clean_agreement({"platforms": ["tiktok"]}), "starts") is True)
check("... ending before it starts", raises(lambda: streamers.clean_agreement(dict(A, end="2026-11-01")), "before") is True)
check("... with a date that isn't one", raises(lambda: streamers.clean_agreement(dict(A, end="soon")), "day") is True)
check("credit text is added once, whatever its case",
      streamers.add_credit("Nobody saw this coming", "Clip of @jason") == "Nobody saw this coming Clip of @jason"
      and streamers.add_credit("lol clip of @JASON #fyp", "Clip of @jason") == "lol clip of @JASON #fyp"
      and streamers.add_credit("desc", "Clip of @jason", "\n\n") == "desc\n\nClip of @jason"
      and streamers.add_credit("", "Clip of @jason") == "Clip of @jason"
      and streamers.add_credit("text", "") == "text")

# ---------------------------------------------------------------- data: two streamers, posts, a project on disk
check("no ledger yet: no permission to say, no credit, nothing raised",
      streamers.permission("jason", "tiktok") == {} and streamers.credit_for("jason", "tiktok") == "")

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


check("schema 3", rows("PRAGMA user_version") == [(3,)])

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
check("nothing filled in yet", (pg["status"], pg["status_word"], pg["notes"], pg["log"], pg["agreements"],
                                pg["agreement"]) == ("", "Not contacted", "", [], [], "none"), pg)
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

# ---------------------------------------------------------------- the permission check
p = streamers.permission("jason", "tiktok", today=TODAY)
check("no agreement: a quiet note, not a warning", p["level"] == "note" and p["text"] == "No agreement with jason on file.", p)
check("no streamer on the clip: nothing", streamers.permission("", "tiktok") == {})
today = date.today().isoformat()
pg = streamers.save_agreement("jason", dict(A, start="2020-01-01", end="", credit="Clip of @jason"))
aid = pg["agreements"][0]["id"]
check("an agreement saved, in force", pg["agreement"] == "current" and pg["agreements"][0]["in_force"]
      and pg["agreements"][0]["state"] == "In force", pg["agreements"])
p = streamers.permission("jason", "tiktok")
check("in force, covering TikTok: fine, with its credit text", p["level"] == "ok" and p["credit"] == "Clip of @jason", p)
p = streamers.permission("jason", "shorts")
check("Shorts is YouTube: not covered, a warning that says why",
      p["level"] == "warn" and p["text"] == "Your agreement with jason doesn't cover YouTube.", p)
p = streamers.permission("jason", "tiktok", account="tiktok:B")
check("... another account is fine when the agreement names no account", p["level"] == "ok", p)
pg = streamers.save_agreement("jason", dict(A, start="2020-01-01", end="", accounts=["tiktok:A"],
                                            credit="Clip of @jason"), aid)
p = streamers.permission("jason", "tiktok", account="tiktok:B")
check("an agreement for one account: another account warns", p["level"] == "warn"
      and "doesn't cover this account" in p["text"], p)
pg = streamers.save_agreement("jason", dict(A, start="2020-01-01", end="2026-01-31", accounts=[]), aid)
p = streamers.permission("jason", "tiktok")
check("expired: a warning naming when it ended", p["level"] == "warn" and p["text"].startswith(
    "Your agreement with jason: ended on 31 Jan") and pg["agreement"] == "ended", p)
pg = streamers.save_agreement("jason", dict(A, start="2020-01-01", end="", revoked="2026-02-01"), aid)
p = streamers.permission("jason", "tiktok")
check("revoked: a warning naming when", p["level"] == "warn" and "revoked on 1 Feb" in p["text"], p)
try:
    streamers.save_agreement("jason", dict(A, start="2020-01-01"), 99999)
    check("changing an agreement that isn't there is refused", False)
except KeyError:
    check("changing an agreement that isn't there is refused", True)

# back to one in force, with credit, for the posting tests
pg = streamers.save_agreement("jason", dict(A, start="2020-01-01", end="", revoked="", credit="Clip of @jason"), aid)
check("in force again", streamers.permission("jason", "tiktok")["level"] == "ok")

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


streamers._changed()
ok_item = item("credited")
pv = poster.posted_view(server, "credited")
check("Exports' check carries the permission and the credit text",
      pv["tiktok"]["permission"] == {"level": "ok", "text": "Your agreement with jason covers TikTok.",
                                     "credit": "Clip of @jason", "streamer": "jason"}
      and pv["shorts"]["permission"]["level"] == "warn", pv)
po = poster.schedule_post(server, ok_item, "tiktok", at=T[0] + 30 * 60, force=True)
run(40)
check("posted with the credit text added to its caption, once", po["state"] == "posted"
      and log["uploads"][-1] == "credited #fyp Clip of @jason", log["uploads"])
twice = item("twice", post_text="already credited, Clip of @jason #fyp")
pt = poster.schedule_post(server, twice, "tiktok", at=T[0] + 30 * 60, force=True)
run(40)
check("a caption that already has it isn't given it again", log["uploads"][-1] == "already credited, Clip of @jason #fyp",
      log["uploads"][-1])
desc = ytclips.texts(dict(ok_item, yt_text={"description": "From jason's stream"}))["description"]
check("YouTube: no agreement covers it, so nothing is added", desc == "From jason's stream", desc)
pg = streamers.save_agreement("jason", dict(A, platforms=["tiktok", "youtube"], start="2020-01-01", end="",
                                            credit="Clip of @jason"), aid)
streamers._changed()
desc = ytclips.texts(dict(ok_item, yt_text={"description": "From jason's stream"}))["description"]
check("... once it does, the description gets the credit on its own line", desc == "From jason's stream\n\nClip of @jason",
      desc)
check("... once", ytclips.texts(dict(ok_item, yt_text={"description": desc}))["description"] == desc)

# a post scheduled while fine, then the streamer declines: held
held = item("held")
ph = poster.schedule_post(server, held, "tiktok", at=T[0] + 30 * 60, force=True)
check("scheduled while an agreement covers it: no warning noted", ph.get("perm_seen") == [], ph)
streamers.update("jason", {"status": "declined"})
n_up = len(log["uploads"])
run(40)
check("the streamer declined since: held under Needs you, nothing uploaded", ph["state"] == "needs"
      and "You marked jason as declined." in ph["why"] and len(log["uploads"]) == n_up, (ph, log["uploads"][n_up:]))
check("... and its record says it was held", any(e.get("outcome") == "held" for e in held.get("auto_log") or []),
      held.get("auto_log"))
poster.post_now(server, ph["id"])
run(2)
check("Post now posts it anyway", ph["state"] == "posted" and len(log["uploads"]) == n_up + 1
      and "declined" in ph["perm_seen"], ph)

# scheduled while declined: you were shown it, so it goes out
seen = item("seen")
ps = poster.schedule_post(server, seen, "tiktok", at=T[0] + 30 * 60, force=True)
check("scheduling notes the warning you were shown", ps.get("perm_seen") == ["declined"], ps)
waiting = item("waiting")
pw = poster.schedule_post(server, waiting, "tiktok", at=T[0] + 3 * 3600, force=True)
sv = next(x for x in poster.view(server)["posts"] if x["id"] == pw["id"])
check("the Schedule screen shows a waiting post's permission warning",
      sv["already"]["perm_warn"] == "You marked jason as declined.", sv.get("already"))
run(40)
check("you were shown it when you scheduled it: it goes out", ps["state"] == "posted", ps)
nobody = item("nobody", streamer="mira")
pn = poster.schedule_post(server, nobody, "tiktok", at=T[0] + 30 * 60, force=True)
run(40)
check("no agreement on file is only a note: it goes out", pn["state"] == "posted", pn)
poster.NOW[0] = None
streamers.update("jason", {"status": "approved"})

# ---------------------------------------------------------------- average VOD views (§5)
asked = []
streamers.VOD_ASK = lambda login: asked.append(login) or (5400, 20)
v = streamers.vod_views("jason", now=NOW)
check("asked once when the page opens", v["avg"] == 5400 and v["n"] == 20 and asked == ["jason"], v)
v = streamers.vod_views("jason", now=NOW + 3600)
check("not asked again within a day: the saved value", v["avg"] == 5400 and asked == ["jason"], asked)
check("the page shows it with its date", streamers.page("jason")["vod_views"]["at"] == NOW)


def refuse(login):
    asked.append(login)
    raise OSError("refused")


streamers.VOD_ASK = refuse
v = streamers.vod_views("jason", now=NOW + DAY + 1)
check("a day later it's asked again; a refusal keeps the last value and says so", v["avg"] == 5400 and v["at"] == NOW
      and "didn't answer" in v["error"] and asked == ["jason", "jason"], v)
v = streamers.vod_views("jason", now=NOW + DAY + 60)
check("... and isn't retried that day", asked == ["jason", "jason"], asked)
streamers.update("ytonly", {"notes": "a YouTube streamer"})
n_asked = len(asked)
check("a streamer with no Twitch channel isn't asked", streamers.vod_views("ytonly", now=NOW + 5 * DAY) == {
    "twitch": "", "error": ""} and len(asked) == n_asked, asked)
streamers.VOD_ASK = None
check("Twitch's answer read: the average of the past broadcasts",
      streamers.twitch_vod_views("jason", gql=lambda q: {"data": {"user": {"videos": {"edges": [
          {"node": {"viewCount": 100}}, {"node": {"viewCount": 300}}]}}}}) == (200, 2))
check("... no such channel: nothing", streamers.twitch_vod_views("jason", gql=lambda q: {"data": {"user": None}}) == (None, 0))

# ---------------------------------------------------------------- Forget a streamer (§9)
streamers.update("mira", {"status": "replied", "notes": "nice"})
streamers.add_log("mira", "talked", "2026-12-01")
streamers.save_agreement("mira", dict(A, start="2020-01-01", end=""))
before = rows("SELECT count(*) FROM moments")[0][0]
out = streamers.forget("mira")
pg = streamers.page("mira")
check("Forget: notes, log and agreements deleted, the status too", (pg["status"], pg["notes"], pg["log"], pg["agreements"])
      == ("", "", [], []) and out["agreements"] == 1 and out["log"] == 1, (out, pg))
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
check("... and the caption is left as it is", streamers.with_credit({"streamer": "jason"}, "tiktok", "cap") == "cap")

# ---------------------------------------------------------------- schema 2 to 3 keeps what's there
old = os.path.join(tempfile.mkdtemp(prefix="vc_m_"), "ledger.db")
c = sqlite3.connect(old)
ledger.MIGRATIONS[0](c)
ledger.MIGRATIONS[1](c)
c.execute("INSERT INTO streamers(name, first_seen) VALUES ('kept', 1)")
c.execute("INSERT INTO agreements(streamer, detail, at) VALUES ('kept', '{}', 1)")
c.commit()
was = ledger.migrate(c)
check("schema 2 to 3: the streamer and its agreement kept, the new columns empty", was == 2
      and c.execute("SELECT name, status, notes, vod_views FROM streamers").fetchall() == [("kept", "", "", "")]
      and c.execute("SELECT count(*) FROM agreements").fetchone() == (1,)
      and c.execute("SELECT count(*) FROM forgotten").fetchone() == (0,))
c.close()

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
