"""
Related video on the Shorts you uploaded before (6.71.0, related_old.py): which ones are listed and with what, that only what you
picked is set, one at a time with a pause, never while a stream is recorded, and that a run goes on where it stopped.

  python tests/test_related_old.py
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402
import locations  # noqa: E402
import performance  # noqa: E402
import related_old  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402

failures = []
WORK = tempfile.mkdtemp(prefix="vc_test_")
locations.project_roots = lambda: [WORK]


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


posts = performance._load()["posts"]


def post(vid, account="youtube:me", how="youtube_dialog", **kw):
    posts["youtube:" + vid] = dict({"platform": "youtube", "video_id": vid, "account": account, "how": how, "url": "u/" + vid, "state": "done",
                                    "posted_at": 1000.0 + len(posts), "clip": {"title": "T " + vid, "length": 30.0}}, **kw)


long = performance.external_item(os.path.join(WORK, "a.mp4"), "vod", "Friday", 7200, os.path.join(WORK, "s1"))
long["yt"] = {"auto": "published"}
performance.track(long, "youtube", "https://youtu.be/longAAAAAAA", "youtube_dialog", 900.0)
posts["youtube:longAAAAAAA"]["account"] = "youtube:me"
for n in range(1, 7):
    post(f"shortAAAAA{n}")
post("goneAAAAAAA", state="gone")
post("lengthAAAAA", duration=900.0)
post("pastedAAAAA", account="youtube:else", how="pasted")
post("nolinkAAAAA")
post("otherchAAAA", account="youtube:two")

db = os.path.join(WORK, "l.db")
c = sqlite3.connect(db)
c.executescript('CREATE TABLE posts(post_id, moment_id); CREATE TABLE streams(stream_id, workdir); CREATE TABLE moments(moment_id, stream_id, start, "end");'
                "CREATE TABLE moment_links(a, b);")
c.execute("INSERT INTO streams VALUES('s', ?)", (os.path.join(WORK, "s1"),))
for i, k in enumerate(k for k in posts if k not in ("youtube:longAAAAAAA", "youtube:nolinkAAAAA")):
    c.execute("INSERT INTO posts VALUES(?,?)", (k, i))
    c.execute("INSERT INTO moments VALUES(?, 's', 10, 40)", (i,))
c.commit()
c.close()
ledger._read_conn = lambda: sqlite3.connect(db)

rows = {r["id"]: r for r in related_old.plan()["shorts"]}
check("listed: your Shorts that are up; not a gone one, a long video or someone else's", set(rows) == {f"shortAAAAA{n}" for n in range(1, 7)} | {"nolinkAAAAA", "otherchAAAA"}, set(rows))
check("each with the long video of its stream", rows["shortAAAAA1"]["match"] == "longAAAAAAA" and rows["shortAAAAA1"]["known"], rows["shortAAAAA1"])
check("one whose moment isn't known says so, without a match", rows["nolinkAAAAA"]["match"] == "" and not rows["nolinkAAAAA"]["known"])
check("a Short on your other channel isn't linked across channels", rows["otherchAAAA"]["match"] == "")

asked, waits, answers = [], [], {}
studio_auto.open_browser = lambda url: 1
youtube_auto._related_after = lambda port, url, want, step, chk, keep=False: asked.append((url[-11:], want["id"], keep)) or answers.get(url[-11:], "set")
pause = related_old._wait
related_old._wait = lambda s: waits.append(s) or pause(0)


def run(*shorts):
    asked.clear()
    waits.clear()
    ok = related_old.start({s: "longAAAAAAA" for s in shorts})
    end = time.time() + 20
    while related_old.status()["running"] and time.time() < end:
        time.sleep(0.02)
    return ok, related_old.status()


for bad in ({}, None, {"shortAAAAA1": "notmineAAAA"}, {"notmineAAAA": "longAAAAAAA"}):
    try:
        related_old.start(bad)
        check("only your own Shorts and videos are taken", False, bad)
    except ValueError:
        check("only your own Shorts and videos are taken", not asked)

answers["shortAAAAA2"] = "had"
ok, st = run("shortAAAAA1", "shortAAAAA2")
check("only the ones picked are set, and one that has a video keeps it", ok and asked == [("shortAAAAA1", "longAAAAAAA", True), ("shortAAAAA2", "longAAAAAAA", True)]
      and st["counts"] == {"set": 1, "had": 1} and not st["error"], (asked, st))
check("... with a pause between two", len(waits) == 1 and related_old.PAUSE[0] <= waits[0] <= related_old.PAUSE[1], waits)
answers.update({f"shortAAAAA{n}": "failed" for n in (3, 4, 5)})
_ok, st = run(*(f"shortAAAAA{n}" for n in range(1, 7)))
check("the ones done are skipped, and three failures in a row stop it", [a[0][-1] for a in asked] == ["3", "4", "5"] and "in a row" in st["error"], (asked, st))
answers["shortAAAAA3"] = "missing"
_ok, st = run("shortAAAAA3", "shortAAAAA4")
check("no Related video in Studio: it stops at once and says why", len(asked) == 1 and "advanced features" in st["error"], (asked, st))
answers.clear()

busy = [True, True, False]
related_old.BUSY = lambda: busy.pop(0) if busy else False
_ok, st = run("shortAAAAA3")
check("a stream being recorded is waited for before the window is used", waits == [5, 5] and len(asked) == 1 and not busy, (waits, asked))
related_old.BUSY = lambda: related_old.stop() or True
_ok, st = run("shortAAAAA4")
check("stopped: nothing is opened, and it can go on later", not asked and "Stopped" in st["error"]
      and {r["id"]: r["state"] for r in related_old.plan()["shorts"]}["shortAAAAA4"] == "failed", (asked, st))
check("the window is free again", studio_auto._one_at_a_time.acquire(blocking=False))

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
