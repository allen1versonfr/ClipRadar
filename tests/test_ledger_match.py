"""
6.7.0, Phase 2 of docs/plans/clip-intelligence-primary.md: posts made before the ledger (ledger.match_posts, §6).

Built from anonymised copies of real performance.json and project.json records (tests/fixtures/ledger_match.json).

  - each evidence row of §6 links at its confidence: the clip key (certain), length and cover against a rendered file
    (very high), caption + streamer + time (high), a caption alone (a suggestion only), the streamer's hashtag
    (streamer only)
  - two near-equal candidates give suggestions, not a link; two posts sharing a caption are never linked to each other;
    a post text several clips share (Clip Radar's templates) is never matched on
  - a confirmed match survives a re-run; a rejected one stays rejected
  - relink moves the post; forget removes the account's posts and readings and leaves moments (audit item 10)
  - schema 2: posts.kind and readings.kind; VOD and Segments uploads are never matched to a moment; a total read late
    is never a milestone; Studio's account-day report totals never become a post's readings
  - FFmpeg's difference hashes find a cover among a video's frames

  python tests/test_ledger_match.py
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import sqlite3
import subprocess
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
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402

FIX = json.load(open(os.path.join(HERE, "fixtures", "ledger_match.json"), encoding="utf-8"))
failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def wait_for(fn, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


class Box:
    def __init__(self, data=None):
        self.data = data or tempfile.mkdtemp(prefix="vc_match_")
        self.root = os.path.join(self.data, "projects")
        os.makedirs(self.root, exist_ok=True)

    def start(self):
        ledger.start(data_dir=self.data, roots=[self.root], first_import=True, wait=20, network=False)
        ledger.flush(30)
        wait_for(lambda: ledger.status()["import"]["state"] in ("done", "failed"), 30)

    def stop(self):
        ledger.stop(10)

    def rows(self, q, *args):
        c = sqlite3.connect(os.path.join(self.data, "ledger.db"))
        try:
            return c.execute(q, args).fetchall()
        finally:
            c.close()

    def one(self, q, *args):
        r = self.rows(q, *args)
        return r[0][0] if r else None

    def folder(self, name, meta, clips):
        wd = os.path.join(self.root, name)
        os.makedirs(wd, exist_ok=True)
        json.dump(meta, open(os.path.join(wd, "meta.json"), "w", encoding="utf-8"))
        json.dump({"v": 1, "video": "sig", "source": meta["source"], "title": "t", "streamer": meta["streamer"],
                   "clips": clips, "gems": [], "removed": [], "book": {}},
                  open(os.path.join(wd, "project.json"), "w", encoding="utf-8"))
        return wd

    def perf(self, posts, reports=None):
        json.dump({"version": 1, "posts": posts, "accounts": {"tiktok:ACCOUNT1": FIX["account"]}, "sites": {},
                   "external": {}, "studio_reports": reports or {}},
                  open(os.path.join(self.data, "performance.json"), "w", encoding="utf-8"))

    def queue(self, items):
        json.dump({"v": 1, "items": items}, open(os.path.join(self.data, "queue.json"), "w", encoding="utf-8"))

    def match(self):
        return ledger.match_posts(wait=True, timeout=60)

    def match_of(self, pid, level):
        return self.rows("SELECT target, confidence, state, evidence FROM matches WHERE post_id=? AND level=? "
                         "ORDER BY target", pid, level)


def kept(i, peak, title, post="", length=30.0):
    d = copy.deepcopy(FIX["kept_clip"])
    d.update(id=i, peak=peak, start=peak - 10, end=peak - 10 + length, title=title, post=post)
    return d


def studio_post(vid, caption, at, **kw):
    p = copy.deepcopy(FIX["studio_list_post"])
    p.update(video_id=vid, url=f"https://www.tiktok.com/@clipaccount/video/{vid}", posted_at=at)
    p["clip"]["title"] = caption
    p.update(kw)
    return p


T1 = 1_795_000_000.0          # the streamerem stream started
T0 = 1_794_000_000.0          # the streamerjay stream started
JAY_SRC = "https://www.twitch.tv/videos/2900000001"
EM_SRC = "https://www.twitch.tv/videos/2900000002"
COVER = 0x0F0F0F0F0F0F0F0F
TEMPLATE = "Nobody saw this coming 😳 Did you expect that? (streamerem on Twitch)\n\n#streamerem #twitch"


def build(b: Box) -> dict:
    """The case every test starts from: two streams with kept clips, a render on disk, and posts of each kind."""
    b.folder("jay", {"source": JAY_SRC, "title": "A stream", "streamer": "streamerjay", "started_at": T0},
             [kept(1, 310, "The ground shook hard")])
    em = b.folder("em", {"source": EM_SRC, "title": "Another stream", "streamer": "streamerem", "started_at": T1}, [
        kept(4, 310, "The striped shirt is not fine", FIX["kept_clip"]["post"]),
        kept(5, 600, "chat goes wild over the shirt"),
        kept(6, 900, "chat goes wild over the hat"),
        kept(7, 1200, "a quiet moment here", length=30.0),
        kept(8, 1500, "another quiet moment there", length=30.2),
        kept(9, 1800, "W", TEMPLATE), kept(10, 2100, "L", TEMPLATE)])
    files = {}
    for vid, peak, length in (("v7", 1200, 30.0), ("v8", 1500, 30.2)):
        files[vid] = os.path.join(b.data, f"{vid}.mp4")
        open(files[vid], "wb").write(b"not a real video")
    b.queue([{"id": vid, "status": "done", "learn_key": f"{EM_SRC}|{peak}", "workdir": em, "start": peak - 10,
              "end": peak - 10 + length, "path": files[vid], "platform": "tiktok", "title": "t",
              "streamer": "streamerem", "history": [{"outcome": "done", "ended": T1 + 1000}]}
             for vid, peak, length in (("v7", 1200, 30.0), ("v8", 1500, 30.2))])
    os.makedirs(os.path.join(b.data, "performance", "thumbs"), exist_ok=True)
    open(os.path.join(b.data, "performance", "thumbs", "p5.jpg"), "wb").write(b"cover")

    def fake_hashes(path, image):
        if image:
            return [COVER]
        return [0, COVER ^ 0b111] if path == files["v7"] else [~COVER & (2 ** 64 - 1)]
    ledger.FRAME_HASHES = fake_hashes

    certain = copy.deepcopy(FIX["clipradar_post"])
    certain["clip"].update(key=f"{JAY_SRC}|310", streamer="streamerjay", title="Earthquake")
    late = studio_post("7700000000000000010", "late total #streamerjay", T0 + 86400, old=False, missed=["7d"])
    posts = {
        "p1": certain,
        "p2": studio_post("7700000000000000002", "The striped shirt is not fine 😭 #streamerem #streameremclips #twitch",
                          T1 + 2 * 86400),
        "p3": copy.deepcopy(FIX["studio_list_post"]),
        "p4": studio_post("7700000000000000004", "the striped shirt is not fine lol", T1 + 40 * 86400),
        "p5": studio_post("7700000000000000005", "watch this", T1 + 5000, duration=30.1),
        "p6": studio_post("7700000000000000006", "chat goes wild over the shirt and the hat #streamerem",
                          T1 + 86400),
        "p8": studio_post("7700000000000000008", "Earthquake", T0 + 3 * 86400),
        "p9": studio_post("7700000000000000009", "streamerjay disses streamerem and everyone", T0 + 86400),
        "p10": studio_post("7700000000000000011", "who did it better #streamerjay #streamerem", T0 + 86400),
        "p11": studio_post("7700000000000000013", "Nobody saw this coming 😳 Did you expect that? (streamerem on Twitch)",
                           T1 + 86400),
        "late": late,
        "vod": studio_post("7700000000000000012", "The striped shirt is not fine #streamerem", T1 + 86400,
                           how="youtube_dialog", platform="youtube"),
    }
    posts["p5"]["clip"]["thumb"] = "/files/_views/p5.jpg"
    posts["vod"]["clip"].update(kind="vod", workdir=em, streamer="streamerem")
    posts["vod"]["url"] = "https://www.youtube.com/watch?v=abcdefghijk"
    posts["vod"]["video_id"] = "abcdefghijk"
    keyed = {}
    for name, p in posts.items():
        keyed[name] = f"{p['platform']}:{p['video_id']}"
    b.perf({keyed[n]: p for n, p in posts.items()},
           reports={"tiktok:ACCOUNT1": {"2026-12-01": 5000, "2026-12-02": 7000}})
    return keyed


def mid_of(b, peak, streamer="streamerem"):
    return b.one("SELECT moment_id FROM moments WHERE peak=? AND streamer=?", float(peak), streamer)


# ------------------------------------------------------------------------------------------------- the evidence rows

def t_evidence():
    b = Box()
    k = build(b)
    b.start()
    try:
        b.match()
        m1 = b.one("SELECT moment_id FROM moments WHERE streamer='streamerjay'")
        check("the clip key links its moment: certain", b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p1"]) == m1
              and b.match_of(k["p1"], "moment")[0][1:3] == ("certain", "linked"), b.match_of(k["p1"], "moment"))

        v = b.match_of(k["p5"], "version")
        check("length and cover against a rendered file link the version and its moment: very high",
              b.rows("SELECT version_id, moment_id FROM posts WHERE post_id=?", k["p5"]) == [("v7", mid_of(b, 1200))]
              and v and v[0][:3] == ("v7", "very_high", "linked"), (v, b.rows("SELECT * FROM posts WHERE post_id=?",
                                                                               k["p5"])))
        check("... and the moment's streamer", b.one("SELECT streamer FROM posts WHERE post_id=?", k["p5"]) == "streamerem")

        m = b.match_of(k["p2"], "moment")
        check("caption + same streamer + within 14 days: linked, high",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p2"]) == mid_of(b, 310)
              and [r[1:3] for r in m if r[2] == "linked"] == [("high", "linked")], m)
        check("... the evidence is kept with the link", m and json.loads(
            [r for r in m if r[2] == "linked"][0][3]).get("rule") == "caption")

        m = b.match_of(k["p4"], "moment")
        check("a caption alone never links: it's a low suggestion",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p4"]) is None
              and m and all(r[2] == "suggested" for r in m)
              and any(r[0] == str(mid_of(b, 310)) and r[1] == "low" for r in m), m)

        s = b.match_of(k["p3"], "streamer")
        check("the streamer's own hashtag: streamer only, high",
              b.rows("SELECT streamer, moment_id FROM posts WHERE post_id=?", k["p3"]) == [("streamerem", None)]
              and s and s[0][:3] == ("streamerem", "high", "linked"), s)
        check("the caption starts with the channel name: that streamer (a name later in it doesn't count)",
              b.one("SELECT streamer FROM posts WHERE post_id=?", k["p9"]) == "streamerjay", b.match_of(k["p9"], "streamer"))
        s = b.match_of(k["p10"], "streamer")
        check("two streamers named alike: suggestions for both, no link",
              b.one("SELECT streamer FROM posts WHERE post_id=?", k["p10"]) == ""
              and [(r[0], r[2]) for r in s] == [("streamerem", "suggested"), ("streamerjay", "suggested")], s)

        m = b.match_of(k["p6"], "moment")
        check("two near-equal candidates give suggestions, not a link",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p6"]) is None
              and {r[0] for r in m if r[2] == "suggested"} >= {str(mid_of(b, 600)), str(mid_of(b, 900))}, m)

        check("a post text two clips share is a template: nothing is matched or offered on it",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p11"]) is None
              and not b.match_of(k["p11"], "moment")
              and b.one("SELECT streamer FROM posts WHERE post_id=?", k["p11"]) == "streamerem",
              b.match_of(k["p11"], "moment"))
        check("two posts sharing a caption are never linked to each other",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p8"]) is None
              and not b.match_of(k["p8"], "moment"), b.match_of(k["p8"], "moment"))

        check("a VOD upload is a post of kind vod, on its stream's row",
              b.rows("SELECT kind, stream_id FROM posts WHERE post_id=?", k["vod"]) == [("vod", "twitch:2900000002")],
              b.rows("SELECT kind, stream_id FROM posts WHERE post_id=?", k["vod"]))
        check("... and is never matched to a moment, even with a caption that fits",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["vod"]) is None
              and not b.rows("SELECT * FROM matches WHERE post_id=?", k["vod"]))

        kinds = dict(b.rows("SELECT post_id || '/' || milestone, kind FROM readings"))
        check("readings: a milestone, an old post's one total, a late total",
              kinds.get(k["p1"] + "/7d") == "milestone" and kinds.get(k["p3"] + "/life") == "old_total"
              and kinds.get(k["late"] + "/life") == "late_total", kinds)
        n_snaps = 4 + 1 * 11
        check("Studio's account-day report totals never become a post's readings",
              b.one("SELECT count(*) FROM readings") == n_snaps
              and not b.rows("SELECT * FROM readings WHERE views IN (5000, 7000)"),
              b.one("SELECT count(*) FROM readings"))
        cov = ledger.coverage()
        check("coverage counts short posts only",
              cov["posts"] == len(k) - 1 and cov["moment"] + cov["streamer_only"] + cov["none"] == cov["posts"], cov)

        # running it again only fills blanks
        before = b.rows("SELECT post_id, level, target, state FROM matches ORDER BY 1, 2, 3")
        events = b.one("SELECT count(*) FROM events")
        b.match()
        check("running the matcher again changes nothing", b.rows("SELECT post_id, level, target, state FROM matches "
                                                                  "ORDER BY 1, 2, 3") == before
              and b.one("SELECT count(*) FROM events") == events)
    finally:
        b.stop()
        ledger.FRAME_HASHES = None


# ------------------------------------------------------------------------------------------------- your decisions

def t_confirm_reject():
    b = Box()
    k = build(b)
    b.start()
    try:
        b.match()
        # confirm one of the near-equal suggestions
        hat = str(mid_of(b, 900))
        ledger.set_match(k["p6"], "moment", hat, "confirmed")
        ledger.flush(10)
        # reject a link the matcher made, and a streamer link
        shirt = str(mid_of(b, 310))
        ledger.set_match(k["p2"], "moment", shirt, "rejected")
        ledger.set_match(k["p3"], "streamer", "streamerem", "rejected")
        ledger.flush(10)
        check("a confirmed suggestion becomes the post's moment",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p6"]) == int(hat))
        check("a rejected link is taken off the post",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p2"]) is None
              and b.one("SELECT streamer FROM posts WHERE post_id=?", k["p3"]) == "")
        b.match()
        b.match()
        check("a confirmed match survives a re-run",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p6"]) == int(hat)
              and ("confirmed",) in b.rows("SELECT state FROM matches WHERE post_id=? AND level='moment' AND target=?",
                                           k["p6"], hat))
        check("... and the matcher's other suggestions for it are replaced",
              not b.rows("SELECT * FROM matches WHERE post_id=? AND level='moment' AND state='suggested'", k["p6"]))
        check("a rejected one stays rejected",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p2"]) is None
              and b.one("SELECT state FROM matches WHERE post_id=? AND level='moment' AND target=?", k["p2"], shirt)
              == "rejected"
              and b.one("SELECT streamer FROM posts WHERE post_id=?", k["p3"]) == ""
              and b.one("SELECT state FROM matches WHERE post_id=? AND level='streamer' AND target='streamerem'",
                        k["p3"]) == "rejected")
        check("... each decision is an event by you",
              b.one("SELECT count(*) FROM events WHERE kind IN ('match_confirmed','match_rejected') AND by='you'") == 3)
        # a re-read of the files doesn't undo them either
        os.utime(os.path.join(b.data, "performance.json"))
        ledger.catch_up(wait=True, timeout=60)
        check("... nor does a catch-up of the files",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p2"]) is None
              and b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p6"]) == int(hat))
    finally:
        b.stop()
        ledger.FRAME_HASHES = None


# ------------------------------------------------------------------------------------------------- relink, forget

def t_relink_forget():
    b = Box()
    k = build(b)
    b.start()
    try:
        b.match()
        moved = "tiktok:7799999999999999999"
        mid = b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p2"])
        ledger.post_moved(k["p2"], moved)
        ledger.flush(10)
        check("relink moves the post with its moment and streamer",
              b.rows("SELECT moment_id, streamer FROM posts WHERE post_id=?", moved) == [(mid, "streamerem")]
              and not b.rows("SELECT * FROM posts WHERE post_id=?", k["p2"]))
        check("... its links go with it", b.rows("SELECT state FROM matches WHERE post_id=? AND level='moment' AND "
                                                 "state='linked'", moved) == [("linked",)]
              and not b.rows("SELECT * FROM matches WHERE post_id=?", k["p2"]))
        check("... its readings start over, as in performance.json",
              not b.rows("SELECT * FROM readings WHERE post_id IN (?, ?)", k["p2"], moved))
        # onto a post the ledger already has: the two are one post
        ledger.post_moved(moved, k["p4"])
        ledger.flush(10)
        check("relink onto a known post merges into it, filling its blanks",
              b.one("SELECT moment_id FROM posts WHERE post_id=?", k["p4"]) == mid
              and not b.rows("SELECT * FROM posts WHERE post_id=?", moved))

        moments = b.one("SELECT count(*) FROM moments")
        acct = [key for key in k.values()]
        ledger.posts_forgotten(acct)
        ledger.flush(10)
        check("forget removes the account's posts, readings and links",
              b.one("SELECT count(*) FROM posts") == 0 and b.one("SELECT count(*) FROM readings") == 0
              and b.one("SELECT count(*) FROM matches") == 0
              and not [s for (s,) in b.rows("SELECT subject FROM events WHERE subject LIKE 'p:%'")
                       if s[2:] in acct],
              (b.one("SELECT count(*) FROM posts"), b.one("SELECT count(*) FROM readings"),
               b.one("SELECT count(*) FROM matches")))
        check("... and leaves moments", b.one("SELECT count(*) FROM moments") == moments)
    finally:
        b.stop()
        ledger.FRAME_HASHES = None


def t_performance_hooks():
    """performance.relink and forget tell the ledger (audit item 10)."""
    import performance
    calls = []
    real = ledger.post_moved, ledger.posts_forgotten, ledger.post_changed
    ledger.post_moved = lambda a, b: calls.append(("moved", a, b))
    ledger.posts_forgotten = lambda keys: calls.append(("forget", sorted(keys)))
    ledger.post_changed = lambda *a: None
    try:
        p1 = copy.deepcopy(FIX["clipradar_post"])
        p2 = copy.deepcopy(FIX["studio_list_post"])
        p3 = copy.deepcopy(FIX["studio_list_post"])
        p3.update(video_id="7706500000000000003", account="tiktok:OTHER")
        json.dump({"version": 1, "enabled": True, "accounts": {"tiktok:ACCOUNT1": FIX["account"]}, "sites": {},
                   "external": {}, "posts": {"tiktok:7714100000000000002": p1, "tiktok:7706500000000000001": p2,
                                             "tiktok:7706500000000000003": p3}},
                  open(os.path.join(DATA, "performance.json"), "w", encoding="utf-8"))
        performance.reset_cache()
        nk = performance.relink("tiktok:7714100000000000002", "https://www.tiktok.com/@clipaccount/video/7714100000000000099")
        check("performance.relink tells the ledger where the post went",
              ("moved", "tiktok:7714100000000000002", nk) in calls, calls)
        performance.forget("tiktok:OTHER")
        check("performance.forget tells the ledger which posts it removed",
              ("forget", ["tiktok:7706500000000000003"]) in calls, calls)
        it = performance.external_item(os.path.join(DATA, "v.mp4"), "vod", "A VOD", 100.0, workdir="C:/p/em",
                                       streamer="streamerem")
        info = performance.clip_info(it)
        check("a VOD upload's clip info carries its project folder and streamer",
              info["kind"] == "vod" and info.get("workdir") == "C:/p/em" and info["streamer"] == "streamerem", info)
        check("... a short's doesn't carry a folder", "workdir" not in performance.clip_info({"workdir": "x"}))
    finally:
        ledger.post_moved, ledger.posts_forgotten, ledger.post_changed = real


# ------------------------------------------------------------------------------------------------- schema 2

def t_migration():
    d = tempfile.mkdtemp(prefix="vc_ledger_")
    c = sqlite3.connect(os.path.join(d, "ledger.db"))
    ledger.MIGRATIONS[0](c)
    now = time.time()
    c.execute("INSERT INTO posts(post_id, platform, video_id, first_seen) VALUES ('tiktok:1', 'tiktok', '1', ?)", (now,))
    for m in ("1h", "7d", "life"):
        c.execute("INSERT INTO readings(post_id, milestone, t, views) VALUES ('tiktok:1', ?, ?, 10)", (m, now))
    c.execute("INSERT INTO imports(what, sig, at) VALUES ('performance.json', 'old', ?)", (now,))
    c.commit()
    was = ledger.migrate(c)
    v = c.execute("PRAGMA user_version").fetchone()[0]
    cols = {r[1] for r in c.execute("PRAGMA table_info(posts)")}
    kinds = dict(c.execute("SELECT milestone, kind FROM readings"))
    check("schema 1 migrates to 2 (and on to the current one)", was == 1 and v == ledger.SCHEMA
          and {"kind", "stream_id", "cover"} <= cols, (was, v, cols))
    check("... existing posts are shorts", c.execute("SELECT kind FROM posts").fetchone()[0] == "short")
    check("... a total read past the first week is never a milestone",
          kinds == {"1h": "milestone", "7d": "milestone", "life": "late_total"}, kinds)
    check("... every file is read again once, to fill the new columns",
          c.execute("SELECT sig FROM imports WHERE what='performance.json'").fetchone()[0] == "")
    check("... the matches table is there",
          c.execute("SELECT count(*) FROM sqlite_master WHERE name='matches'").fetchone()[0] == 1)
    c.close()


def t_migration_real_shapes():
    """A schema-1 ledger that imported the fixtures, opened by this version: the kinds are filled from the files."""
    b = Box()
    k = build(b)
    real_migrations, real_schema = ledger.MIGRATIONS, ledger.SCHEMA
    ledger.MIGRATIONS, ledger.SCHEMA = real_migrations[:1], 1
    real_do_post, real_match, real_gone = ledger._do_post, ledger._match, ledger.gone
    try:
        ledger.gone = lambda c, what: False         # 6.6.4 had no Forget a streamer (schema 3's forgotten table)
        # a 6.6.4 ledger: no kind, no cover, no matcher
        def old_do_post(c, key, post, origin=None):
            p = dict(post, clip=dict(post.get("clip") or {}, kind="", thumb=""))
            c.execute("INSERT INTO posts(post_id, platform, video_id, first_seen) VALUES (?,?,?,?) ON CONFLICT "
                      "DO NOTHING", (key, p["platform"], p["video_id"], time.time()))
            for s in p.get("snaps") or []:
                c.execute("INSERT INTO readings(post_id, milestone, t) VALUES (?,?,?) ON CONFLICT DO NOTHING",
                          (key, s["m"], s["t"]))
        ledger._do_post = old_do_post
        ledger._match = lambda c, force=False: {}
        b.start()
        b.stop()
    finally:
        ledger.MIGRATIONS, ledger.SCHEMA = real_migrations, real_schema
        ledger._do_post, ledger._match, ledger.gone = real_do_post, real_match, real_gone
    check("a 6.6.4 ledger is at schema 1", b.one("PRAGMA user_version") == 1)
    b.start()
    try:
        check("opened by this version: the current schema", b.one("PRAGMA user_version") == ledger.SCHEMA)
        check("... the VOD upload is a vod post, unmatched",
              b.rows("SELECT kind, moment_id FROM posts WHERE post_id=?", k["vod"]) == [("vod", None)])
        check("... the old post's total is an old_total, the late one a late_total",
              b.one("SELECT kind FROM readings WHERE post_id=? AND milestone='life'", k["p3"]) == "old_total"
              and b.one("SELECT kind FROM readings WHERE post_id=? AND milestone='life'", k["late"]) == "late_total")
        check("... and the matcher ran after the import",
              b.one("SELECT streamer FROM posts WHERE post_id=?", k["p3"]) == "streamerem")
    finally:
        b.stop()
        ledger.FRAME_HASHES = None


# ------------------------------------------------------------------------------------------------- names, hashes

def t_names():
    names = {"jasontheween": "jasontheween", "jasontheweenclips": "jasontheween", "meily": "meily",
             "yusuf7n": "yusuf7n", "lacy": "lacy", "sunnys": "sunnys"}
    f = ledger.streamers_in
    check("#<name>clips beats a guest's hashtag",
          max(f("emily says something to jason #jasontheween #funny #jasontheweenclips #meily", names).items(),
              key=lambda x: x[1][0])[0] == "jasontheween")
    check("'(name on Twitch)' counts", f("sunny reacts 😂 (sunnys on twitch) #justchatting", names) == {
        "sunnys": (3, "on_site")})
    check("a name in the middle of a sentence isn't the streamer", f("jason disses silky and lacy", names) == {})
    check("hashtags joined by underscores are still hashtags",
          max(f("lacy rly got a clown car #jasontheween_#nms_#core", names).items(), key=lambda x: x[1][0])[0]
          == "jasontheween")
    check("a caption that starts with the name is", f("yusuf7n is geeking", names) == {"yusuf7n": (1, "first_word")})
    c = sqlite3.connect(":memory:")
    ledger.MIGRATIONS[0](c)
    for n in ("jasontheween", "@jasontheweenclips", "@astabushvod", "astabush", "ab"):
        c.execute("INSERT INTO streamers(name, first_seen) VALUES (?, 0)", (n,))
    got = ledger._streamer_names(c)
    check("a clips or vod channel belongs to its streamer; very short names are left out",
          got == {"jasontheween": "jasontheween", "jasontheweenclips": "jasontheween", "astabush": "astabush",
                  "astabushvod": "astabush"}, got)


def t_frames_once():
    d = tempfile.mkdtemp(prefix="vc_frames_")
    c = sqlite3.connect(os.path.join(d, "ledger.db"))
    ledger.migrate(c)
    path = os.path.join(d, "clip.mp4")
    open(path, "wb").write(b"video")
    calls = []
    ledger.FRAME_HASHES = lambda p, image: calls.append(p) or [1, 2 ** 63]
    try:
        first = ledger._file_frames(c, path)
        again = ledger._file_frames(c, path)
        check("a rendered file is decoded once; its frame hashes are kept", first == again == [1, 2 ** 63]
              and len(calls) == 1, (first, again, calls))
        time.sleep(0.05)
        open(path, "wb").write(b"another video")
        ledger._file_frames(c, path)
        check("... and again once it changes", len(calls) == 2, calls)
    finally:
        ledger.FRAME_HASHES = None
        c.close()


def _ffmpeg():
    try:
        import engine
        exe = engine.which("ffmpeg")
    except Exception:       # noqa: BLE001
        exe = None
    return exe or shutil.which("ffmpeg")


def t_frame_hashes():
    exe = _ffmpeg()
    if not exe:
        print("[skip] FFmpeg isn't installed: the cover hash test needs it")
        return
    d = tempfile.mkdtemp(prefix="vc_hash_")
    vid, cover, other = (os.path.join(d, n) for n in ("v.mp4", "cover.jpg", "other.jpg"))
    run = lambda *a: subprocess.run([exe, "-v", "error", "-y", *a], capture_output=True, timeout=120)     # noqa: E731
    run("-f", "lavfi", "-i", "testsrc=size=360x640:rate=30:duration=3", "-pix_fmt", "yuv420p", vid)
    run("-ss", "1.5", "-i", vid, "-frames:v", "1", "-vf", "crop=360:480", cover)       # a 3:4 cover, as Studio shows
    run("-f", "lavfi", "-i", "smptebars=size=360x640", "-frames:v", "1", other)
    frames = ledger.frame_hashes(vid, False)
    want = ledger.frame_hashes(cover, True)
    no = ledger.frame_hashes(other, True)
    check("FFmpeg gives a video's frames twice a second", 5 <= len(frames) <= 7, len(frames))
    best = min(bin(want[0] ^ h).count("1") for h in frames) if want and frames else 64
    check("a cropped cover taken from the video matches one of its frames", best <= ledger.COVER_BITS, best)
    worst = min(bin(no[0] ^ h).count("1") for h in frames) if no and frames else 0
    check("another picture doesn't", worst > ledger.COVER_BITS, worst)


for t in (t_evidence, t_confirm_reject, t_relink_forget, t_performance_hooks, t_migration, t_migration_real_shapes,
          t_names, t_frames_once, t_frame_hashes):
    try:
        t()
    except Exception as e:      # noqa: BLE001
        import traceback
        traceback.print_exc()
        check(f"{t.__name__} ran", False, repr(e))
        ledger.stop(5)
        ledger.FRAME_HASHES = None

print("FAILED" if failures else "PASSED", f"({len(failures)} failed)" if failures else "")
sys.exit(1 if failures else 0)
