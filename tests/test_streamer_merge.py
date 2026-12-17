"""
6.11.0, Phase 5 of docs/plans/clip-intelligence-primary.md: merging duplicate streamers (streamers.merge / split /
not_same, ledger.merged).

  - "Possibly the same streamer": names with the same stem (jason, jasonvod) and names tied by posts; nothing merged
    on its own; Not the same is remembered
  - a merge counts everything together: moments, posts, median views and pct against a count by hand, channels, the
    log; the kept streamer's status stays, the other's notes are shown with it
  - a merged name's page is the kept streamer's; the list shows one row
  - History's streamer filter, search, facets and analytics use the merged streamer
  - merging into a streamer that was itself merged lands on the last one; merging a streamer with merged names
    brings them along
  - Split puts both back exactly as they were
  - a new post from a merged channel lands on the kept streamer; a caption naming both merged names is linked, not
    left as a tie; a match you rejected stays rejected
  - every name stays as it was written in the ledger (nothing rewritten)
  - a streamer known only by a YouTube handle (@name) has a page, and History's filter finds it

  python tests/test_streamer_merge.py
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

import history  # noqa: E402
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
    except (ValueError, KeyError) as e:
        msg = str(e.args[0]) if e.args else str(e)
        return all(p in msg for p in parts) or msg
    return "accepted"


ROOT = os.path.join(DATA, "projects")
NOW = time.time()
DAY = 86400


def src(n):
    return f"https://www.twitch.tv/videos/29000000{n:02d}"


def project(folder, source, streamer, clips, game="Elden Ring"):
    wd = os.path.join(ROOT, folder)
    os.makedirs(wd, exist_ok=True)
    json.dump({"source": source, "title": f"{streamer} stream", "streamer": streamer, "started_at": NOW - 60 * DAY,
               "game": game, "games": [{"start": 0, "end": 9000, "game": game}]},
              open(os.path.join(wd, "meta.json"), "w", encoding="utf-8"))
    json.dump({"v": 1, "video": "sig", "source": source, "title": "t", "streamer": streamer, "clips": clips, "gems": [],
               "removed": [], "book": {}}, open(os.path.join(wd, "project.json"), "w", encoding="utf-8"))


def clip(i, at, state, title):
    return {"id": i, "start": at - 10, "end": at + 15, "peak": at, "at": at, "state": state, "title": title,
            "score": 70, "kind": "hype"}


# jason streams on Twitch; jasonvod is his VOD channel; mira and miralive the same pattern; zed and zedvod another
project("j1", src(1), "jason", [clip(1, 100, "kept", "the floor gives way under him"),
                                clip(2, 900, "kept", "chat votes him out of the lobby"),
                                clip(3, 2000, "skipped", "nothing much here")])
project("jv1", src(2), "jasonvod", [clip(1, 300, "kept", "jason rage quits in the vod"),
                                    clip(2, 700, "kept", "the vod moment everyone missed")], game="Minecraft")
project("jc1", src(3), "jasonclips", [clip(1, 50, "kept", "a clips channel upload")])
project("m1", src(4), "mira", [clip(1, 50, "kept", "mira trips over the cable")])
project("m2", src(5), "miralive", [clip(1, 60, "kept", "mira live again")])
project("z1", src(6), "zed", [clip(1, 70, "kept", "zed does a thing")])
project("z2", src(7), "zedvod", [clip(1, 80, "kept", "zed's vod thing")])
project("o1", src(8), "otto", [clip(1, 90, "kept", "otto is nobody's duplicate")])
project("k1", src(9), "kai", [clip(1, 40, "kept", "kai's first moment")])            # kai and kaistreams: no rule ties
project("h1", src(11), "@handleonly", [clip(1, 30, "kept", "a youtube handle's moment")])   # a YouTube handle
project("k2", src(10), "kaistreams", [clip(1, 45, "kept", "kai on the other channel")])  # them; only you can merge them


def snap(views, t):
    return [{"m": "7d", "t": t + 7 * DAY, "age_h": 168.0, "views": views, "likes": 1, "comments": 0, "via": "post"}]


def post(vid, posted, views, streamer="", key="", caption=""):
    return {"platform": "tiktok", "video_id": vid, "url": f"https://www.tiktok.com/@me/video/{vid}",
            "account": "tiktok:A", "how": "studio" if key else "studio_list", "posted_at": posted, "item": "",
            "snaps": snap(views, posted), "state": "done", "next": 0.0, "tries": 0, "confirm": 0, "fails": [],
            "missed": [], "clip": {"streamer": streamer, "source": key.split("|")[0] if key else "", "key": key,
                                   "title": caption, "title_from": "", "length": None, "score": None, "feat": {},
                                   "thumb": ""}}


POSTS = {}
plan = [("f1", 3000, "", "", "an old post about nothing"), ("f2", 5000, "", "", "another one"),
        ("f3", 1000, "", "", "filler"), ("f4", 8000, "", "", "more filler"), ("f5", 2000, "", "", "and more"),
        ("j1", 12000, "jason", f"{src(1)}|100", "the floor gives way under him"),
        ("j2", 4000, "jason", f"{src(1)}|900", "chat votes him out of the lobby"),
        ("v1", 9000, "jasonvod", f"{src(2)}|300", "jason rage quits in the vod"),
        ("v2", 700, "jasonvod", f"{src(2)}|700", "the vod moment everyone missed"),
        ("m1", 1500, "mira", f"{src(4)}|50", "mira trips over the cable"),
        ("z1", 2500, "zed", f"{src(6)}|70", "zed does a thing"),
        ("zv", 3500, "zedvod", f"{src(7)}|80", "zed's vod thing"),
        ("t1", 6000, "", "", "Both of them #kai #kaistreams #fyp"),       # a caption naming two names: a tie
        ("r1", 2200, "", "", "Rejected one #jason #fyp")]
for i, (vid, views, who, key, cap) in enumerate(plan):
    POSTS[f"tiktok:{vid}"] = post(vid, NOW - (40 - i) * DAY, views, who, key, cap)
json.dump({"version": 1, "enabled": True, "posts": POSTS, "sites": {}, "external": {}, "studio_reports": {},
           "accounts": {"tiktok:A": {"platform": "tiktok", "name": "@me", "handles": ["me"]}}},
          open(os.path.join(DATA, "performance.json"), "w", encoding="utf-8"))
performance.reset_cache()
json.dump({"targets": [{"id": "t1", "source": "https://www.twitch.tv/jason", "on": True}]},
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


def settle():
    ledger.flush(30)
    ledger.match_posts(wait=True, timeout=60)
    ledger.flush(30)


def shape(pg):
    """What Split must give back exactly."""
    return {k: pg[k] for k in ("name", "status", "notes", "collaborators", "others", "moments", "stats", "games",
                               "channels", "first", "last", "merged")} | {"log": [(e["note"], e["at"]) for e in pg["log"]]}


written = rows("SELECT streamer, count(*) FROM moments GROUP BY streamer ORDER BY 1")
pct = performance.scored(performance._load(), performance.USUAL_SPAN)[0]

# ---------------------------------------------------------------- suggestions
lst = streamers.streamer_list()
same = {tuple(g["names"]) for g in lst["same"]}
check("Possibly the same streamer: names with the same stem", ("jason", "jasonclips", "jasonvod") in same
      and ("mira", "miralive") in same and ("zed", "zedvod") in same, lst["same"])
check("... the plain name is suggested to keep", all(g["keep"] == g["names"][0] for g in lst["same"])
      and next(g for g in lst["same"] if "mira" in g["names"])["keep"] == "mira", lst["same"])
check("... someone else isn't suggested", not any("otto" in g["names"] for g in lst["same"]))
check("... nothing is merged on its own", rows("SELECT count(*) FROM streamer_merges") == [(0,)]
      and {r["name"] for r in lst["rows"]} >= {"jason", "jasonvod", "mira", "miralive"})
check("a caption naming kai and kaistreams is a tie before they're merged: suggestions, no link",
      rows("SELECT streamer FROM posts WHERE post_id='tiktok:t1'") == [("",)]
      and len(rows("SELECT target FROM matches WHERE post_id='tiktok:t1' AND level='streamer' AND state='suggested'")) == 2,
      rows("SELECT target, state FROM matches WHERE post_id='tiktok:t1'"))
lst = streamers.not_same(["mira", "miralive"])
check("Not the same: the suggestion goes", not any("mira" in g["names"] for g in lst["same"]), lst["same"])
check("... and is remembered", not any("mira" in g["names"] for g in streamers.streamer_list()["same"])
      and rows("SELECT a, b FROM streamer_not_same") == [("mira", "miralive")])
check("Not the same needs two names", raises(lambda: streamers.not_same(["mira"]), "two") is True)

# a match you turned down before the merge
history.confirm("tiktok:r1", "streamer", "jason", "rejected")
settle()
rejected = rows("SELECT level, target, state, by FROM matches WHERE post_id='tiktok:r1' ORDER BY 1, 2")

# a streamer known only by a YouTube handle: its page opens and History finds it (both didn't in 6.10.0)
check("a YouTube handle's page opens, by its name with or without @", streamers.page("@handleonly")["moments"]["found"] == 1
      and streamers.page("handleonly")["moments"]["found"] == 1)
check("... and History's streamer filter finds its moments", history.query({"streamer": "@handleonly"})["total"] == 1)
check("... the list shows it with its @", any(r["display"] == "@handleonly" for r in streamers.streamer_list()["rows"]))

# ---------------------------------------------------------------- merge
streamers.update("jason", {"status": "replied", "notes": "his main channel"})
streamers.update("jasonvod", {"status": "declined", "notes": "the vod channel", "others": "@vodclipper"})
streamers.add_log("jason", "emailed jason", "2026-12-02")
streamers.add_log("jasonvod", "the vod channel replied", "2026-12-04")
before_j, before_v = shape(streamers.page("jason")), shape(streamers.page("jasonvod"))
check("merging one streamer into itself is refused", raises(lambda: streamers.merge(["jason"], "jason"), "two") is True)

pg = streamers.merge(["jason", "jasonvod"], "jason")
settle()
pg = streamers.page("jason")
mine = ["tiktok:j1", "tiktok:j2", "tiktok:v1", "tiktok:v2"]
check("merge: posts counted together", pg["stats"]["posts"] == 4 and pg["stats"]["made_here"] == 4, pg["stats"])
check("... median views against a count by hand", pg["stats"]["median_views"]
      == statistics.median([POSTS[k]["snaps"][0]["views"] for k in mine]), pg["stats"])
check("... median pct against a count by hand", pg["stats"]["median_pct"]
      == int(round(statistics.median([pct[k] for k in mine if pct.get(k) is not None]))), (pg["stats"], pct))
check("... moments from both", pg["moments"] == {"found": 5, "kept": 4, "streams": 2, "posted": 4}, pg["moments"])
check("... games from both", {g["game"] for g in pg["games"]} == {"Elden Ring", "Minecraft"}, pg["games"])
check("... both channels listed", {(c["platform"], c["channel"]) for c in pg["channels"]}
      == {("twitch", "jason"), ("twitch", "jasonvod")}, pg["channels"])
check("... the kept streamer's status stays", (pg["status"], pg["notes"]) == ("replied", "his main channel"), pg)
check("... the other's notes and status are shown with it", [(m["name"], m["notes"], m["others"], m["status"])
                                                              for m in pg["merged"]]
      == [("jasonvod", "the vod channel", "@vodclipper", "declined")], pg["merged"])
check("... one log, each entry saying where it came from", [(e["note"], e["from"]) for e in pg["log"]]
      == [("the vod channel replied", "jasonvod"), ("emailed jason", "")], pg["log"])
check("a merged name's page is the kept streamer's", streamers.page("jasonvod")["name"] == "jason")
lst = streamers.streamer_list()
row = next(r for r in lst["rows"] if r["name"] == "jason")
check("the list: one row, saying what was merged in", "jasonvod" not in {r["name"] for r in lst["rows"]}
      and row["merged"] == ["jasonvod"] and row["posts"] == 4 and row["moments"] == 5, row)
check("... and the suggestion now offers only what's left", any(g["names"] == ["jason", "jasonclips"]
                                                                 for g in lst["same"]), lst["same"])
check("a match you rejected stays rejected", rows("SELECT level, target, state, by FROM matches WHERE "
                                                  "post_id='tiktok:r1' ORDER BY 1, 2") == rejected, rejected)
check("nothing rewritten: every moment keeps its streamer",
      rows("SELECT streamer, count(*) FROM moments GROUP BY streamer ORDER BY 1") == written)
pg = streamers.update("jasonvod", {"notes": "edited from the vod name"})
check("editing a merged name edits the kept streamer", pg["name"] == "jason" and pg["notes"] == "edited from the vod name"
      and rows("SELECT notes FROM streamers WHERE name='jasonvod'") == [("the vod channel",)])
streamers.update("jason", {"notes": "his main channel"})

# ---------------------------------------------------------------- History uses the merged streamer
q = history.query({"streamer": "jason"})
check("History's streamer filter: both names' moments", q["total"] == 5
      and {r["streamer"] for r in q["rows"]} == {"jason"}, (q["total"], [r["streamer"] for r in q["rows"]]))
check("... a merged name filters the same", history.query({"streamer": "jasonvod"})["total"] == 5)
check("... searching the kept name finds the merged channel's moments too",
      any(r["title"] == "the vod moment everyone missed" for r in history.query({"q": "jason"})["rows"]))
fc = history.facets()
check("... facets: one streamer", {s["name"]: s["moments"] for s in fc["streamers"]}.get("jason") == 5
      and "jasonvod" not in {s["name"] for s in fc["streamers"]}, fc["streamers"])
an = history.analytics({})
check("... analytics: by the kept streamer", "jasonvod" not in json.dumps(an), an.get("splits"))
check("... the matcher offers the kept name, not the merged one", "jasonvod" not in history.to_confirm()["streamers"])

# ---------------------------------------------------------------- re-merge, chains
pg = streamers.merge(["jasonclips"], "jasonvod")       # into a name that's already merged: lands on jason
check("merging into a merged name merges into the streamer it counts as", pg["name"] == "jason"
      and rows("SELECT name, kept FROM streamer_merges ORDER BY 1") == [("jasonclips", "jason"), ("jasonvod", "jason")]
      and pg["moments"]["found"] == 6)
streamers.merge(["zed", "zedvod"], "zed")
pg = streamers.merge(["jason", "zed"], "jason")        # a streamer with its own merged name comes along with it
check("merging a streamer with merged names brings them along", pg["moments"]["found"] == 8
      and {m["name"] for m in pg["merged"]} == {"jasonvod", "jasonclips", "zed", "zedvod"}
      and next(m for m in pg["merged"] if m["name"] == "zedvod")["into"] == "zed", pg["merged"])
check("... History follows the chain", history.query({"streamer": "zedvod"})["total"] == 8)
pg = streamers.split("zed")
check("Split: zed is back on its own, with its own merged name", pg["name"] == "jason" and pg["moments"]["found"] == 6
      and streamers.page("zed")["moments"]["found"] == 2 and streamers.page("zedvod")["name"] == "zed")
streamers.split("jasonclips")
check("Split a name that isn't merged is refused", raises(lambda: streamers.split("otto"), "isn't merged") is True)

# ---------------------------------------------------------------- Split restores exactly
streamers.split("jasonvod")
settle()
after_j, after_v = shape(streamers.page("jason")), shape(streamers.page("jasonvod"))
check("Split: jason exactly as before", after_j == before_j, {k: (before_j[k], after_j[k]) for k in before_j
                                                               if before_j[k] != after_j[k]})
check("Split: jasonvod exactly as before", after_v == before_v, {k: (before_v[k], after_v[k]) for k in before_v
                                                                  if before_v[k] != after_v[k]})
check("... both in the list again", {"jason", "jasonvod"} <= {r["name"] for r in streamers.streamer_list()["rows"]})
check("... nothing rewritten", rows("SELECT streamer, count(*) FROM moments GROUP BY streamer ORDER BY 1") == written)

# ---------------------------------------------------------------- new posts from a merged channel
streamers.merge(["jasonvod"], "jason")
settle()
n0 = streamers.page("jason")["stats"]["posts"]
d = performance._load()
d["posts"]["tiktok:v3"] = post("v3", NOW - 2 * DAY, 777, "jasonvod", f"{src(2)}|300", "the vod again")
d["posts"]["tiktok:o9"] = post("o9", NOW - 2 * DAY, 555, "", "", "A brand new one #jasonvod #fyp")
performance._save()
ledger.post_changed("tiktok:v3", d["posts"]["tiktok:v3"])
ledger.post_changed("tiktok:o9", d["posts"]["tiktok:o9"])
settle()
pg = streamers.page("jason")
check("a new post from a merged channel lands on the kept streamer", pg["stats"]["posts"] == n0 + 2,
      (n0, pg["stats"]["posts"], rows("SELECT post_id, streamer FROM posts WHERE post_id IN ('tiktok:v3','tiktok:o9')")))
check("... written under its own name, so Split would hand it back",
      rows("SELECT streamer FROM posts WHERE post_id='tiktok:v3'") == [("jasonvod",)])

# ---------------------------------------------------------------- a caption naming two merged names
streamers.merge(["kaistreams"], "kai")
settle()
check("a caption naming two names you merged is linked, not left as a tie",
      rows("SELECT streamer FROM posts WHERE post_id='tiktok:t1'") in ([("kai",)], [("kaistreams",)])
      and streamers.page("kai")["stats"]["posts"] == 1,
      rows("SELECT target, state FROM matches WHERE post_id='tiktok:t1'"))

# ---------------------------------------------------------------- Forget takes everything the page shows
out = streamers.forget("jason")
check("Forget on a merged streamer: both names' notes and the merge go",
      rows("SELECT name FROM streamer_merges WHERE kept='jason' OR name='jason'") == []
      and len(rows("SELECT name FROM streamer_merges")) == 2         # zed's and kai's merges are left alone
      and rows("SELECT notes FROM streamers WHERE name IN ('jason', 'jasonvod')") == [("",), ("",)], out)

ledger.stop(10)
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
