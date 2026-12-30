"""
6.1.0, Phase 1 of docs/plans/clip-intelligence-primary.md: the ledger (src/ledger.py).

  - each hook writes the right event; a hook and a catch-up that see the same thing give one row
  - importing twice adds nothing; a crash part way through an import resumes where it stopped
  - a render whose hook was lost is recovered by catch_up
  - re-analysis with a peak 2 s away makes an alias, not a moment; a moved local file keeps its moments
  - every migration path; a ledger made by a newer Clip Radar is only read
  - a damaged ledger is restored from its backup and caught up
  - 8 threads writing at once; the 50,000-moment speed test (100 ms); a keep is no more than 5 ms slower
  - a ledger error inside a hook doesn't fail the keep or the render; switched off, everything works as before
  - Delete VODs and Delete all clips keep the history (audit item 5); started_at (audit item 4); live-to-VOD (item 8)

  python tests/test_ledger.py
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)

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

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ------------------------------------------------------------------------------------------------- helpers

class Box:
    """A data folder and a projects folder of their own, and the ledger started on them."""

    def __init__(self, start=True, **kw):
        self.data = tempfile.mkdtemp(prefix="vc_ledger_")
        self.root = os.path.join(self.data, "projects")
        os.makedirs(self.root)
        if start:
            self.start(**kw)

    def start(self, first_import=True, wait=20):
        ok = ledger.start(data_dir=self.data, roots=[self.root], first_import=first_import, wait=wait, network=False)
        ledger.flush(30)
        if first_import and ledger.status()["mode"] == "ok":
            wait_for(lambda: ledger.status()["import"]["state"] in ("done", "failed"), 30)
        return ok

    def stop(self):
        ledger.stop(10)

    def db(self):
        return sqlite3.connect(os.path.join(self.data, "ledger.db"))

    def one(self, q, *args):
        c = self.db()
        try:
            return c.execute(q, args).fetchone()[0]
        finally:
            c.close()

    def rows(self, q, *args):
        c = self.db()
        try:
            return c.execute(q, args).fetchall()
        finally:
            c.close()

    def folder(self, name, meta, clips=None, gems=None, source=None, moments=None):
        wd = os.path.join(self.root, name)
        os.makedirs(wd, exist_ok=True)
        with open(os.path.join(wd, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)
        if clips is not None or gems is not None:
            with open(os.path.join(wd, "project.json"), "w", encoding="utf-8") as f:
                json.dump({"v": 1, "video": "sig", "source": source or meta.get("source", ""), "title": "t",
                           "streamer": meta.get("streamer", ""), "clips": clips or [], "gems": gems or [],
                           "removed": [], "book": {}}, f)
        if moments is not None:
            with open(os.path.join(wd, "moments.json"), "w", encoding="utf-8") as f:
                json.dump({"v": 1, "moments": moments}, f)
        return wd

    def queue(self, items):
        with open(os.path.join(self.data, "queue.json"), "w", encoding="utf-8") as f:
            json.dump({"v": 1, "items": items}, f)

    def perf(self, posts):
        with open(os.path.join(self.data, "performance.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "posts": posts, "accounts": {}, "sites": {}}, f)

    def catch_up(self, pdir=None):
        return ledger.catch_up(pdir, wait=True, timeout=60)


def clip(i, peak, state=None, title="", kind="hype", words="", **kw):
    d = {"id": i, "start": peak - 10, "end": peak + 10, "peak": peak, "kind": kind, "title": title or f"clip {i}",
         "reason": "Loud moment", "score": 50, "feat": {"a": 1.0},
         "words": [{"start": peak, "end": peak + 1, "word": w} for w in words.split()]}
    if state:
        d["state"] = state
    d.update(kw)
    return d


TW = {"source": "https://www.twitch.tv/videos/123456789", "title": "A stream", "streamer": "jason", "local": False,
      "platform": "twitch", "kind": "vod"}


def wait_for(fn, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


# ------------------------------------------------------------------------------------------------- identity

def t_identity():
    sid, _ = ledger.stream_identity(TW)
    check("a Twitch VOD is twitch:<id>", sid == "twitch:123456789", sid)
    sid, _ = ledger.stream_identity(dict(TW, source="https://www.twitch.tv/videos/123456789?t=1h2m3s"))
    check("a link with ?t= is the same stream", sid == "twitch:123456789", sid)
    sid, _ = ledger.stream_identity({"source": "https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=10"})
    check("a YouTube link on the mobile host is youtube:<id>", sid == "youtube:dQw4w9WgXcQ", sid)
    sid, _ = ledger.stream_identity({"source": "https://www.twitch.tv/jason", "live": True, "streamer": "jason",
                                     "started_at": 1_790_000_000.4})
    check("a live session is live:twitch:<channel>:<started_at>", sid == "live:twitch:jason:1790000000", sid)
    d = tempfile.mkdtemp(prefix="vc_ledger_")
    f = os.path.join(d, "stream.mp4")
    with open(f, "wb") as fh:
        fh.write(b"x" * 1234)
    sid, _ = ledger.stream_identity({"source": f, "local": True, "duration": 1729.2})
    check("a local file is file:<size>:<duration ms>", sid == "file:1234:1729200", sid)


# ------------------------------------------------------------------------------------------------- hooks

def t_hooks():
    b = Box()
    wd = b.folder("vod1", TW, clips=[clip(1, 100.0, words="hello chat"), clip(2, 300.0)])
    pr = {"workdir": wd, "source": TW["source"], "streamer": "jason", "live": ""}
    c1 = clip(1, 100.0)
    ledger.decision(pr, c1, "keep")
    ledger.flush()
    mid = b.one("SELECT moment_id FROM moment_aliases WHERE alias=?", "k:" + TW["source"] + "|100")
    check("keep: the moment is made from the hook", mid is not None)
    check("keep: a kept event by you",
          b.rows("SELECT kind, origin, by FROM events WHERE subject=? AND kind<>'found'", f"m:{mid}")
          == [("kept", "you", "you")])
    check("keep: a found event", b.one("SELECT count(*) FROM events WHERE subject=? AND kind='found'", f"m:{mid}") == 1)
    ledger.decision(pr, c1, "keep")
    ledger.flush()
    check("keeping again adds nothing",
          b.one("SELECT count(*) FROM events WHERE subject=? AND kind='kept'", f"m:{mid}") == 1)
    ledger.decision(pr, c1, "undo")
    ledger.decision(pr, c1, "skip")
    ledger.decision(pr, c1, "post")
    ledger.flush()
    kinds = [r[0] for r in b.rows("SELECT kind FROM events WHERE subject=? ORDER BY id", f"m:{mid}")]
    check("undo, skip and post each add their event", kinds == ["found", "kept", "undone", "skipped", "post_chosen"],
          kinds)
    check("the moment's decision is the latest", b.one("SELECT decision FROM moments WHERE moment_id=?", mid) == "skipped")

    # project save: the folder is read (it says what the last decision did: skipped)
    b.folder("vod1", TW, clips=[clip(1, 100.0, "skipped", words="hello chat"), clip(2, 300.0)])
    ledger.folder_saved(wd)
    ledger.flush()
    check("a saved project adds its other moment", b.one("SELECT count(*) FROM moments") == 2)
    check("the hook and the folder give one moment for clip 1",
          b.one("SELECT count(*) FROM moment_aliases WHERE moment_id=?", mid) == 2)   # learn key + clip number
    check("words are kept on the moment", "hello chat" in b.one("SELECT words FROM moments WHERE moment_id=?", mid))

    # render done
    it = {"id": "v1", "status": "done", "learn_key": TW["source"] + "|100", "workdir": wd, "start": 92.0, "end": 108.0,
          "opts": {"layout": "split"}, "path": os.path.join(wd, "c.mp4"), "platform": "tiktok", "title": "x",
          "streamer": "jason", "created": 1000.0}
    ledger.version_done(it)
    ledger.flush()
    check("a finished render is a version of its moment",
          b.rows("SELECT moment_id, platform FROM versions WHERE version_id='v1'") == [(mid, "tiktok")])
    check("a rendered event", b.one("SELECT count(*) FROM events WHERE subject='v:v1' AND kind='rendered'") == 1)
    ledger.version_done(dict(it, status="rendering", id="v2"))
    ledger.flush()
    check("an unfinished render isn't a version", b.one("SELECT count(*) FROM versions") == 1)

    # posts: added, read, taken down
    post = {"platform": "tiktok", "video_id": "7300000000000000001", "url": "https://www.tiktok.com/@me/video/7300000000000000001",
            "account": "", "how": "upload", "posted_at": 2000.0, "item": "v1",
            "clip": {"key": TW["source"] + "|100", "streamer": "jason", "title": "x", "length": 16.0}, "snaps": []}
    k = "tiktok:7300000000000000001"
    ledger.post_changed(k, post)
    ledger.flush()
    check("a post belongs to its version and moment",
          b.rows("SELECT version_id, moment_id FROM posts WHERE post_id=?", k) == [("v1", mid)])
    check("a posted event", b.one("SELECT count(*) FROM events WHERE subject=? AND kind='posted'", "p:" + k) == 1)
    post2 = dict(post, account="tiktok:me", snaps=[{"m": "1h", "t": 5600, "views": 120, "likes": 3, "via": "page"}])
    ledger.post_changed(k, post2)
    ledger.flush()
    check("a reading is kept", b.rows("SELECT milestone, views FROM readings WHERE post_id=?", k) == [("1h", 120)])
    check("the account fills in", b.one("SELECT account FROM posts WHERE post_id=?", k) == "tiktok:me")
    check("still one posted event", b.one("SELECT count(*) FROM events WHERE subject=? AND kind='posted'", "p:" + k) == 1)
    post3 = dict(post2, snaps=post2["snaps"] + [{"m": "1h", "t": 5700, "views": 999}],
                 takedown={"verdict": "removed", "why": "", "how": "you", "at": 9000})
    ledger.post_changed(k, post3)
    ledger.post_changed(k, post3)
    ledger.flush()
    check("a reading is never rewritten (append-only)", b.one("SELECT views FROM readings WHERE post_id=?", k) == 120)
    check("a takedown by you, once",
          b.rows("SELECT origin, by FROM events WHERE subject=? AND kind='takedown'", "p:" + k) == [("you", "you")])
    ledger.post_changed(k, dict(post2))
    ledger.flush()
    check("the takedown taken back is a new event",
          b.one("SELECT count(*) FROM events WHERE subject=? AND kind='takedown'", "p:" + k) == 2)

    # hook and catch-up together: one row each
    b.queue([it])
    b.perf({k: dict(post3, takedown=dict(post3["takedown"], at=9500))})
    before = b.one("SELECT count(*) FROM events")
    b.catch_up()
    check("catch-up after the hooks adds no moment, version or post",
          (b.one("SELECT count(*) FROM moments"), b.one("SELECT count(*) FROM versions"),
           b.one("SELECT count(*) FROM posts")) == (2, 1, 1))
    added = b.rows("SELECT subject, kind, origin FROM events WHERE id > ?", before)
    check("catch-up after the hooks adds only what changed since (the takedown in the file)",
          added == [("p:" + k, "takedown", "you")], added)
    s = ledger.status()
    check("status: ok, with counts", s["mode"] == "ok" and s["counts"].get("moments") == 2, s)
    b.stop()


def t_older_file():
    """A project file saved before you decided, read after it (issue 325): your decision stays."""
    b = Box()
    wd = b.folder("vod", TW, clips=[clip(1, 100.0), clip(2, 300.0), clip(3, 500.0)])
    pr = {"workdir": wd, "source": TW["source"], "streamer": "jason", "live": ""}
    b.catch_up(wd)
    saved = os.path.join(wd, "project.json")
    os.utime(saved, (time.time() - 60, time.time() - 60))
    ledger.decision(pr, clip(1, 100.0), "skip")
    ledger.decision(pr, clip(2, 300.0), "keep")
    ledger.folder_saved(wd)                 # the save from before the decisions, read after them
    ledger.flush()
    decided = "SELECT decision FROM moments ORDER BY peak"
    check("a file saved before a skip or a keep doesn't take it back",
          b.rows(decided) == [("skipped",), ("kept",), ("",)], b.rows(decided))
    check("... nor adds an undo", b.one("SELECT count(*) FROM events WHERE kind='undone'") == 0)
    b.folder("vod", TW, clips=[clip(1, 100.0, "skipped"), clip(2, 300.0), clip(3, 500.0, "kept")])
    os.utime(saved, (time.time() + 60, time.time() + 60))
    b.catch_up(wd)
    check("a file saved after it still counts: an undo, and a keep the hook missed",
          b.rows(decided) == [("skipped",), ("",), ("kept",)], b.rows(decided))

    # what older versions left: your skip is the newest event, but the moment lost it. The next pass puts it back
    ledger.write(lambda c: c.execute("UPDATE moments SET decision=''"))
    b.catch_up()
    check("a decision of yours that was taken back this way is restored; one you undid isn't",
          b.rows(decided)[:2] == [("skipped",), ("",)], b.rows(decided))
    b.stop()


def t_import_twice_and_resume():
    b = Box(start=False)
    for i in range(6):
        b.folder(f"v{i}", dict(TW, source=f"https://www.twitch.tv/videos/{1000 + i}"),
                 clips=[clip(1, 50.0, "kept"), clip(2, 90.0, "skipped"), clip(3, 200.0)])
    calls = []

    def boom(wd):
        calls.append(wd)
        if len(calls) == 4:
            raise RuntimeError("power cut")
    ledger.ON_STEP = boom
    b.start()
    ledger.flush()
    n = b.one("SELECT count(*) FROM streams")
    check("a crash part way: the folders before it are in", n == 3, n)
    ledger.ON_STEP = None
    b.catch_up()
    check("the next catch-up finishes the import", b.one("SELECT count(*) FROM streams") == 6)
    check("... with every moment once", b.one("SELECT count(*) FROM moments") == 18)
    events = b.one("SELECT count(*) FROM events")
    check("kept and skipped from the files",
          (b.one("SELECT count(*) FROM moments WHERE decision='kept'"),
           b.one("SELECT count(*) FROM moments WHERE decision='skipped'")) == (6, 6))
    calls.clear()
    ledger.ON_STEP = calls.append
    b.catch_up()
    check("a folder that didn't change isn't read again", calls == [], calls)
    ledger.ON_STEP = None
    b.stop()
    # imports forgotten: everything read again, nothing added
    c = b.db()
    c.execute("DELETE FROM imports")
    c.commit()
    c.close()
    b.start()
    b.catch_up()
    check("import twice adds nothing",
          (b.one("SELECT count(*) FROM moments"), b.one("SELECT count(*) FROM events")) == (18, events))
    b.stop()


def t_lost_render_hook():
    b = Box(start=False)
    wd = b.folder("vod", TW, clips=[clip(1, 100.0, "kept")])
    b.queue([{"id": "r9", "status": "done", "learn_key": TW["source"] + "|100", "workdir": wd, "start": 90, "end": 110,
              "path": "", "opts": {}, "history": [{"outcome": "done", "ended": 1234.5}]},
             {"id": "r10", "status": "queued", "learn_key": TW["source"] + "|100", "workdir": wd, "start": 90,
              "end": 110}])
    b.start()
    got = b.rows("SELECT version_id, rendered_at FROM versions")
    check("a render whose hook was lost is recovered by catch_up", got == [("r9", 1234.5)], got)
    check("... on its moment", b.one("SELECT moment_id FROM versions") == b.one("SELECT moment_id FROM moments"))
    check("... its file marked deleted (it has none)", b.one("SELECT file_state FROM versions") == "deleted")
    b.stop()


def t_alias_not_moment():
    b = Box()
    wd = b.folder("vod", TW, clips=[clip(1, 100.0), clip(2, 103.0)])
    b.catch_up(wd)
    check("two clips the project numbered apart stay two moments, though 3 s apart",
          b.one("SELECT count(*) FROM moments") == 2)
    b.folder("vod", TW, clips=[clip(1, 102.0), clip(2, 103.0)])
    b.catch_up(wd)
    check("re-analysis with a peak 2 s away makes an alias, not a moment", b.one("SELECT count(*) FROM moments") == 2)
    check("... the new key is an alias",
          b.one("SELECT moment_id FROM moment_aliases WHERE alias=?", "k:" + TW["source"] + "|102")
          == b.one("SELECT moment_id FROM moment_aliases WHERE alias=?", "k:" + TW["source"] + "|100"))
    # a key the ledger hasn't seen, without a clip number (a decision from another copy of the VOD)
    other = b.folder("vod_copy", TW)
    ledger.decision({"workdir": other, "source": TW["source"], "streamer": "jason"},
                    {"start": 95.0, "end": 115.0, "peak": 101.0}, "keep")
    ledger.flush()
    check("same_moment finds it on the same stream", b.one("SELECT count(*) FROM moments") == 2)
    b.stop()


def t_moved_file():
    b = Box()
    vids = tempfile.mkdtemp(prefix="vc_ledger_")
    f1 = os.path.join(vids, "My stream.mp4")
    with open(f1, "wb") as fh:
        fh.write(b"v" * 5000)
    meta = {"source": f1, "local": True, "duration": 1800.0, "title": "My stream", "streamer": "jason"}
    wd1 = b.folder("My stream", meta, clips=[clip(1, 100.0, "kept"), clip(2, 400.0, "skipped")])
    b.catch_up(wd1)
    f2 = os.path.join(vids, "renamed", "Other name.mp4")
    os.makedirs(os.path.dirname(f2))
    shutil.move(f1, f2)
    wd2 = b.folder("Other name", dict(meta, source=f2, title="Other name"),
                   clips=[clip(1, 101.0), clip(2, 400.0), clip(3, 900.0)])
    b.catch_up(wd2)
    check("a moved and renamed file is the same stream", b.one("SELECT count(*) FROM streams") == 1)
    check("... and keeps its moments (two known, one new)", b.one("SELECT count(*) FROM moments") == 3)
    check("... and what you decided about them (a new review in a new folder isn't an undo)",
          b.one("SELECT count(*) FROM moments WHERE decision IN ('kept','skipped')") == 2)
    old_key = f"{f1}|100"
    check("the old path's key is still an alias", b.one("SELECT count(*) FROM moment_aliases WHERE alias=?",
                                                         "k:" + old_key) == 1)
    b.stop()


def t_migrations():
    for frm in range(0, ledger.SCHEMA):
        d = tempfile.mkdtemp(prefix="vc_ledger_")
        path = os.path.join(d, "ledger.db")
        c = sqlite3.connect(path)
        for i in range(frm):
            ledger.MIGRATIONS[i](c)
        was = ledger.migrate(c)
        v = c.execute("PRAGMA user_version").fetchone()[0]
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        c.close()
        need = {"streams", "moments", "moment_aliases", "versions", "posts", "readings", "events", "streamers",
                "agreements", "streamer_log", "labels", "imports", "moments_fts"}
        check(f"migration from version {frm} reaches {ledger.SCHEMA}", was == frm and v == ledger.SCHEMA
              and need <= tables, (was, v, need - tables))
    # a migration that fails part way leaves the old version
    c = sqlite3.connect(":memory:")
    try:
        ledger._script(c, "CREATE TABLE a(x); CREATE TABLE a(x);", 1)
    except sqlite3.Error:
        pass
    try:
        c.execute("ROLLBACK")
    except sqlite3.Error:
        pass
    check("a migration is all or nothing", c.execute("PRAGMA user_version").fetchone()[0] == 0
          and not c.execute("SELECT name FROM sqlite_master").fetchall())
    # newer
    b = Box(start=False)
    c = sqlite3.connect(os.path.join(b.data, "ledger.db"))
    c.execute(f"PRAGMA user_version = {ledger.SCHEMA + 1}")
    c.commit()
    c.close()
    b.start()
    s = ledger.status()
    check("a ledger from a newer Clip Radar is only read, and says so", s["mode"] == "readonly" and s["readonly"], s)
    ledger.decision({"workdir": b.root, "source": "x"}, {"peak": 1}, "keep")
    check("... and hooks don't touch it", ledger.status()["queued"] == 0)
    b.stop()


def t_damaged():
    b = Box()
    b.folder("vod", TW, clips=[clip(1, 100.0, "kept"), clip(2, 300.0)])
    b.catch_up()
    b.stop()
    b.start()           # opening a healthy ledger backs it up
    b.stop()
    check("a backup is kept", os.path.exists(os.path.join(b.data, "ledger.db.bak1")))
    b.folder("vod2", dict(TW, source="https://www.twitch.tv/videos/999"), clips=[clip(1, 10.0)])
    with open(os.path.join(b.data, "ledger.db"), "r+b") as fh:
        fh.seek(0)
        fh.write(b"not a database at all, sorry" * 200)
    b.start()
    s = ledger.status()
    check("a damaged ledger is set aside", any(f.startswith("ledger.db.broken-") for f in os.listdir(b.data)))
    check("... restored from its backup, and says so", "Restored its backup" in s["recovered"], s["recovered"])
    b.catch_up()
    check("... and caught up from the files", b.one("SELECT count(*) FROM moments") == 3
          and b.one("SELECT count(*) FROM moments WHERE decision='kept'") == 1)
    b.stop()


def t_threads():
    b = Box()
    wd = b.folder("vod", TW)
    pr = {"workdir": wd, "source": TW["source"], "streamer": "jason"}
    errors = []

    def work(n):
        try:
            for i in range(150):
                peak = n * 10000 + i * 30
                ledger.decision(pr, {"id": n * 1000 + i, "start": peak - 5, "end": peak + 5, "peak": peak}, "keep")
                ledger.post_changed(f"tiktok:{n}-{i}", {"platform": "tiktok", "video_id": f"{n}-{i}", "snaps": [],
                                                        "clip": {"key": f"{TW['source']}|{peak}"}})
        except Exception as e:      # noqa: BLE001
            errors.append(e)
    ts = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    ledger.flush(60)
    check("8 threads writing at once: no hook raised", not errors, errors)
    check("... every moment written once", b.one("SELECT count(*) FROM moments") == 1200)
    check("... every post, on its moment", b.one("SELECT count(*) FROM posts WHERE moment_id IS NOT NULL") == 1200)
    check("... every keep", b.one("SELECT count(*) FROM events WHERE kind='kept'") == 1200)
    b.stop()


def t_speed():
    b = Box()
    b.stop()
    c = b.db()
    now = time.time()
    words = ["clutch", "insane", "chat", "pog", "what", "no", "way", "ace", "dragon", "boss", "laugh", "scream"]
    with c:
        c.executemany("INSERT INTO streams(stream_id, streamer, first_seen, last_seen) VALUES (?,?,?,?)",
                      [(f"twitch:{s}", f"streamer{s % 40}", now, now) for s in range(500)])
        c.executemany("""INSERT INTO moments(stream_id, kind, start, "end", peak, streamer, game, title, reason, words,
                         first_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      [(f"twitch:{i % 500}", "hype", i, i + 20, i + 10, f"streamer{(i % 500) % 40}", "VALORANT",
                        f"moment {i} {words[i % 12]}", "Loud moment",
                        " ".join(words[(i * k) % 12] for k in range(1, 40)) + f" w{i}", now) for i in range(50_000)])
    c.close()
    check("a 50,000-moment ledger", b.one("SELECT count(*) FROM moments") == 50_000)
    b.start(first_import=False)
    qs = {"search words": lambda: ledger.query_moments(text="dragon boss"),
          "search a rare word": lambda: ledger.query_moments(text="w49999"),
          "one streamer": lambda: ledger.query_moments(streamer="streamer7"),
          "one stream": lambda: ledger.query_moments(stream_id="twitch:42"),
          "words and streamer": lambda: ledger.query_moments(text="clutch", streamer="streamer3"),
          "status": ledger.status}
    for name, q in qs.items():
        q()
        t0 = time.perf_counter()
        out = q()
        ms = (time.perf_counter() - t0) * 1000
        check(f"{name} under {limit(100):.0f} ms at 50,000 moments ({ms:.1f} ms)", ms < limit(100) and out, ms)
    check("search finds the rare word", [r["title"] for r in ledger.query_moments(text="w49999")]
          == [f"moment 49999 {words[49999 % 12]}"])
    # a keep with the ledger on is no more than 5 ms slower than with it off
    pr = {"workdir": b.root, "source": TW["source"], "streamer": "jason"}
    d = clip(1, 100.0)
    t0 = time.perf_counter()
    for _ in range(200):
        ledger.decision(pr, d, "keep")
    each = (time.perf_counter() - t0) * 1000 / 200
    check(f"the keep hook costs under {limit(5):.0f} ms ({each:.3f} ms)", each < limit(5), each)
    b.stop()


def t_never_fails():
    import server
    b = Box()
    wd = b.folder("vod", TW, clips=[clip(1, 100.0)])
    pr = {"workdir": wd, "source": TW["source"], "streamer": "jason", "clips": [clip(1, 100.0)], "gems": []}
    server.projects["p1"] = pr
    learned = []
    real_record = server.learning.record
    server.learning.record = lambda *a: learned.append(a)
    real_put = ledger._put

    def bad(*a):
        raise RuntimeError("ledger is broken")
    ledger._put = bad
    try:
        try:
            server.record_feedback("p1", 1, "keep")
            ok = True
        except Exception:       # noqa: BLE001
            ok = False
        check("the ledger raising inside the keep hook doesn't fail the keep", ok and len(learned) == 1)
        try:
            ledger.version_done({"id": "x", "status": "done"})
            ledger.post_changed("tiktok:1", {"platform": "tiktok"})
            ledger.folder_saved(wd)
            ok = True
        except Exception:       # noqa: BLE001
            ok = False
        check("... nor the render's, the post's or the save's", ok)
    finally:
        ledger._put = real_put
        server.learning.record = real_record
    check("... and the failure is counted", ledger.status()["failures"] >= 4)
    # a job that fails in the writer: logged, and the writer goes on
    ledger._q.put(("_raise",))
    ledger.decision(pr, clip(1, 100.0), "keep")
    ledger.flush()
    check("a job failing in the writer doesn't stop the next", b.one("SELECT count(*) FROM events WHERE kind='kept'") == 1)
    # a render whose item can't even be copied
    try:
        ledger.version_done({"id": "y", "status": "done", "opts": {"x": object()}})
        ok = True
    except Exception:       # noqa: BLE001
        ok = False
    check("an item that can't be copied doesn't fail the render", ok)
    server.projects.pop("p1", None)
    b.stop()


def t_off_and_missing():
    os.environ["CLIPRADAR_LEDGER"] = "0"
    try:
        b = Box()
        check("switched off: it doesn't start", ledger.status()["mode"] == "off"
              and not os.path.exists(os.path.join(b.data, "ledger.db")))
        ledger.decision({"workdir": b.root}, {"peak": 1}, "keep")
        check("... hooks and catch_up do nothing", ledger.catch_up(b.root, wait=True) is False)
        import storage
        wd = b.folder("vod", TW, clips=[clip(1, 100.0)])
        with open(os.path.join(wd, "vod.mp4"), "wb") as fh:
            fh.write(b"v")
        r = storage.delete_vods(b.root)
        check("... and Delete VODs works as before", r["deleted"] == 1 and not os.path.exists(wd))
    finally:
        os.environ.pop("CLIPRADAR_LEDGER", None)
    # the data folder can't hold a database: broken, and everything still works
    b = Box(start=False)
    b.data = os.path.join(b.data, "a file")             # the data folder is a file: nothing can be made in it
    with open(b.data, "w") as fh:
        fh.write("x")
    b.start()
    check("a ledger that can't open is broken, not an error", ledger.status()["mode"] == "broken")
    check("... and hooks return at once", ledger.flush(1) is True)
    ledger.decision({"workdir": b.root}, {"peak": 1}, "keep")
    b.stop()


def t_delete_keeps_history():
    import storage
    b = Box(start=False)
    wd = b.folder("vod", TW, clips=[clip(1, 100.0, "kept"), clip(2, 200.0, "skipped")])
    with open(os.path.join(wd, "vod.mp4"), "wb") as fh:
        fh.write(b"v" * 100)
    b.start(first_import=False)
    r = storage.delete_vods(b.root)
    check("Delete VODs removed the folder", r["deleted"] == 1 and not os.path.exists(wd))
    check("... after the ledger read it (audit item 5)", b.one("SELECT count(*) FROM moments") == 2
          and b.one("SELECT count(*) FROM moments WHERE decision='kept'") == 1)
    wd2 = b.folder("vod2", dict(TW, source="https://www.twitch.tv/videos/55"), clips=[clip(1, 10.0, "kept")])
    os.makedirs(os.path.join(wd2, "tiktok"))
    with open(os.path.join(wd2, "tiktok", "c.mp4"), "wb") as fh:
        fh.write(b"c")
    storage.delete_clips(b.root)
    n = b.one("SELECT count(*) FROM moments")
    check("Delete all clips reads the folder first", not os.path.exists(wd2) and n == 3, (os.path.exists(wd2), n))
    b.catch_up()
    got = b.rows("SELECT stream_id, file_state FROM streams")
    check("a deleted folder's stream is marked so", [s for s, f in got if f == "deleted"] == [s for s, _ in got]
          and len(got) == 2, got)
    b.stop()


def t_started_at():
    import acquire
    import twitchclips
    check("started_at: a Twitch VOD's timestamp", acquire.started_at({}, {"timestamp": 1_790_000_000}) == 1_790_000_000)
    check("... a stream's release_timestamp first", acquire.started_at(
        {}, None, {"release_timestamp": 1_790_000_100, "timestamp": 1_790_000_900}) == 1_790_000_100)
    check("... what's saved stays", acquire.started_at({"started_at": 5.0e9 / 5}, {"timestamp": 1_790_000_000}) == 1e9)
    check("... nothing when nobody said", acquire.started_at({}, {"upload_date": "20261210"}) is None)
    check("createdAt as a Unix time", twitchclips.created_epoch("2026-12-10T10:00:00Z") == 1796896800.0)
    b = Box()
    b.folder("a", dict(TW, source="https://www.twitch.tv/videos/111"))
    b.folder("b", dict(TW, source="https://www.twitch.tv/videos/222"))
    b.folder("c", dict(TW, source="https://www.twitch.tv/videos/333", started_at=1_790_000_000))
    b.catch_up()
    b.stop()
    asked = []

    def ask(vid):
        asked.append((vid, time.time()))
        if vid == "222":
            raise OSError("Twitch said no")
        return 1_790_001_000.0
    ledger.ASK_EVERY, old = 0.3, ledger.ASK_EVERY
    try:
        c = sqlite3.connect(os.path.join(b.data, "ledger.db"))
        ledger._fill_started_at(c, None, ask)
        ledger._fill_started_at(c, None, ask)
        c.close()
    finally:
        ledger.ASK_EVERY = old
    check("an older Twitch VOD is asked about once, never again", sorted(v for v, _ in asked) == ["111", "222"], asked)
    check("... at most one request every ASK_EVERY seconds",
          len(asked) == 2 and abs(asked[1][1] - asked[0][1]) >= 0.29)
    check("... the answer is kept, a refusal marked asked",
          dict(b.rows("SELECT stream_id, started_from FROM streams")) ==
          {"twitch:111": "twitch", "twitch:222": "asked", "twitch:333": "meta"})


def t_live_to_vod():
    b = Box()
    live_meta = {"source": "https://www.twitch.tv/jason", "live": True, "streamer": "jason", "live_id": "ab12cd34",
                 "started_at": 1_790_000_000.0, "title": "jason (live)"}
    moments = [{"id": n, "moment": n, "live": "ab12cd34", "start": 5, "end": 25, "peak": 15, "at": at,
                "abs_start": at - 10, "abs_end": at + 10, "orig": [0, 30], "created": 1_790_000_000 + at + 20,
                "state": st, "title": f"live {n}"} for n, at, st in ((1, 600.0, "kept"), (2, 1800.0, None))]
    live_dir = b.folder("live_jason_12-10-26 10-00", live_meta, moments=moments)
    # the saved stream (5.8.1): its clips carry live_moment, its meta live_dir
    vids = tempfile.mkdtemp(prefix="vc_ledger_")
    f = os.path.join(vids, "jason stream.mp4")
    with open(f, "wb") as fh:
        fh.write(b"s" * 999)
    saved = b.folder("jason stream", {"source": f, "local": True, "duration": 3600.0, "streamer": "jason",
                                      "recorded_live": True, "live_dir": live_dir},
                     clips=[clip(1, 600.0, "kept", live_moment=1), clip(2, 1000.0)])
    # the broadcast's Twitch VOD started 120 s before Clip Radar began recording
    vod = b.folder("vod", dict(TW, source="https://www.twitch.tv/videos/777", started_at=1_790_000_000.0 - 120),
                   clips=[clip(1, 1922.5), clip(2, 2400.0)])
    b.catch_up()
    check("a live session is its own stream with its moments",
          b.one("SELECT count(*) FROM moments WHERE stream_id='live:twitch:jason:1790000000'") == 2)
    lm = {k: b.one("SELECT moment_id FROM moment_aliases WHERE alias=?", f"k:ab12cd34|{k}") for k in (600, 1800)}
    sm = b.one("SELECT moment_id FROM moment_aliases WHERE alias=?", f"k:{f}|600")
    vm = b.one("SELECT moment_id FROM moment_aliases WHERE alias=?", "k:https://www.twitch.tv/videos/777|1922")
    links = set(b.rows("SELECT a, b, how FROM moment_links"))
    check("the saved stream's moment is linked to the live one (live_moment, 5.8.1)", (lm[600], sm, "saved_stream") in links,
          links)
    check("the VOD's moment is linked by started_at + offset", (lm[1800], vm, "started_at") in links, links)
    check("nothing else is linked", len(links) == 2, links)
    check("the live moment kept its key and decision",
          b.one("SELECT decision FROM moments WHERE moment_id=?", lm[600]) == "kept")
    b.stop()
    _ = (saved, vod)


def t_queue_full():
    b = Box()
    b.stop()
    ledger.MAX_QUEUE, old = 5, ledger.MAX_QUEUE
    ledger._q, old_q = ledger._queue.Queue(maxsize=5), ledger._q
    try:
        # a writer that's busy: started, then blocked by a flush that never ends
        b.start(first_import=False)
        hold = threading.Event()
        real = ledger._apply

        def slow(c, job):
            if job[0] == "_hold":
                hold.wait(10)
                return
            real(c, job)
        ledger._apply = slow
        ledger._q.put(("_hold",))
        wait_for(lambda: ledger._q.qsize() == 0, 5)
        for i in range(20):
            ledger.decision({"workdir": b.root, "source": "s"}, {"peak": i}, "keep")
        check("a full queue drops hook jobs and counts them", ledger.status()["dropped"] >= 10, ledger.status())
        hold.set()
        ledger._apply = real
    finally:
        b.stop()
        ledger._q, ledger.MAX_QUEUE = old_q, old


for t in (t_identity, t_hooks, t_older_file, t_import_twice_and_resume, t_lost_render_hook, t_alias_not_moment, t_moved_file,
          t_migrations, t_damaged, t_threads, t_speed, t_never_fails, t_off_and_missing, t_delete_keeps_history,
          t_started_at, t_live_to_vod, t_queue_full):
    try:
        t()
    except Exception as e:      # noqa: BLE001
        import traceback
        traceback.print_exc()
        check(f"{t.__name__} ran", False, repr(e))
        ledger.stop(5)
        ledger.ON_STEP = None

print("FAILED" if failures else "PASSED", f"({len(failures)} failed)" if failures else "")
sys.exit(1 if failures else 0)
