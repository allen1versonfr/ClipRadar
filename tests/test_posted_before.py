"""
6.7.2 (docs/plans/clip-intelligence-primary.md §8): "Already posted" in Exports and Schedule (ledger.posted_before).

  - the same moment on the same account warns, with the date and views of that post
  - the same moment on another account or platform is a note, not a warning; a post deleted since is a note
  - a different moment of the same stream says nothing; a live moment and its VOD moment are one moment
  - the moment is found by the clip's key or by its render; no ledger: nothing, never an error
  - a scheduled post that would go out unseen (the moment posted on that account since you scheduled it) is held under
    Needs you, as risky clips are; one you were shown when you scheduled it goes out; Post now posts it anyway
  - the Exports item check (/api/posted-before) answers for TikTok and Shorts

On a fake clock with the uploads stubbed: nothing posts anywhere.

  python tests/test_posted_before.py
"""

from __future__ import annotations

import os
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
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from zoneinfo import ZoneInfo  # noqa: E402

import ledger  # noqa: E402
import poster  # noqa: E402
import schedule  # noqa: E402
import server  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402
from ci_slack import limit  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


TT, TT2, YT = "tiktok:ACCOUNT1", "tiktok:ACCOUNT2", "youtube:UC1"
DEC3 = time.mktime((2026, 12, 3, 20, 0, 0, 0, 0, -1))
NOW = time.mktime((2026, 12, 16, 12, 0, 0, 0, 0, -1))

check("no ledger yet: nothing to say, no error", ledger.posted_before("tiktok", learn_key="vod|100") == {})

c = ledger._connect(ledger.db_path())
ledger.migrate(c)
now = time.time()
c.execute("INSERT INTO streams(stream_id, first_seen, last_seen) VALUES ('twitch:1', ?, ?)", (now, now))
c.execute("INSERT INTO streams(stream_id, kind, first_seen, last_seen) VALUES ('live:twitch:x:1', 'live', ?, ?)", (now, now))
for mid, sid, peak in ((1, "twitch:1", 100), (2, "twitch:1", 500), (3, "live:twitch:x:1", 100), (4, "twitch:1", 900),
                       (5, "twitch:1", 1200)):
    c.execute("INSERT INTO moments(moment_id, stream_id, peak, first_seen) VALUES (?,?,?,?)", (mid, sid, peak, now))
    c.execute("INSERT INTO moment_aliases(alias, moment_id, at) VALUES (?,?,?)", (f"k:vod|{peak}" if mid != 3 else "k:live|100", mid, now))
c.execute("INSERT INTO moment_links(a, b, how, origin, at) VALUES (3, 1, 'started_at', 'import', ?)", (now,))
c.execute("INSERT INTO versions(version_id, moment_id, rendered_at) VALUES ('v1', 1, ?)", (now,))


def post(pid, platform, account, mid, at, views=None, state="done"):
    c.execute("INSERT INTO posts(post_id, platform, video_id, account, posted_at, moment_id, state, first_seen) "
              "VALUES (?,?,?,?,?,?,?,?)", (pid, platform, pid, account, at, mid, state, at))
    if views is not None:
        c.execute("INSERT INTO readings(post_id, milestone, t, views) VALUES (?, '1d', ?, ?)", (pid, at + 86400, views * 0.6))
        c.execute("INSERT INTO readings(post_id, milestone, t, views) VALUES (?, '7d', ?, ?)", (pid, at + 7 * 86400, views))


post("tiktok:P1", "tiktok", TT, 1, DEC3, 41_200)
post("youtube:P2", "youtube", YT, 3, DEC3 - 86400, 2_150)
post("tiktok:P3", "tiktok", TT2, 1, DEC3 - 30 * 86400, 900)
post("tiktok:P4", "tiktok", TT, 5, DEC3 - 5 * 86400, 120, state="gone")
c.commit()
c.close()

# ---- the check
r = ledger.posted_before("tiktok", learn_key="vod|100", now=NOW)
check("same moment, same account: a warning with that post's date and views",
      [p["post_id"] for p in r["warn"]] == ["tiktok:P1"] and r["text"] == "Posted on this account on 3 Dec, 41k views", r)
check("the account is the one the newest TikTok post went to", r["account"] == TT, r["account"])
check("another account of the same platform is a note", "tiktok:P3" in [p["post_id"] for p in r["note"]], r["note"])
check("another platform is a note (a live moment and its VOD moment are one)", "youtube:P2" in [p["post_id"] for p in r["note"]]
      and r["note_text"].startswith("Posted on YouTube on 2 Dec, 2.1k views"), r["note_text"])
r = ledger.posted_before("tiktok", learn_key="vod|500", now=NOW)
check("a different moment of the same stream says nothing", r["moment"] == 2 and not r["warn"] and not r["note"] and r["text"] == "", r)
r = ledger.posted_before("shorts", version_id="v1", now=NOW)
check("found by its render; Shorts is YouTube: YouTube's post warns, TikTok's are notes",
      [p["post_id"] for p in r["warn"]] == ["youtube:P2"] and {p["post_id"] for p in r["note"]} == {"tiktok:P1", "tiktok:P3"}, r)
c = ledger._connect(ledger.db_path())
c.execute("UPDATE posts SET version_id='v1' WHERE post_id='tiktok:P1'")
c.commit()
c.close()
r = ledger.posted_before("tiktok", version_id="v1", now=NOW)
check("a clip posted itself is said as that (this_clip), not as another take of its moment",
      r["this_clip"] is True and r["text"] == "Posted on this account on 3 Dec, 41k views", r)
r = ledger.posted_before("tiktok", learn_key="vod|100", version_id="v9", now=NOW)
check("another render of the same moment: a real repeat", r["this_clip"] is False and r["warn"], r)
r = ledger.posted_before("tiktok", learn_key="live|100", now=NOW)
check("the live moment finds the VOD moment's post", [p["post_id"] for p in r["warn"]] == ["tiktok:P1"], r)
r = ledger.posted_before("tiktok", learn_key="vod|100", account=TT2, now=NOW)
check("on the other account, that account's post warns and yours is a note",
      [p["post_id"] for p in r["warn"]] == ["tiktok:P3"] and r["note_text"].startswith("Posted on another TikTok account on 3 Dec"), r)
check("a year that isn't this one is said", "on 3 Nov" in r["text"] and ledger.day_text(DEC3, NOW + 365 * 86400) == "3 Dec 2026", r["text"])
r = ledger.posted_before("tiktok", learn_key="vod|1200", now=NOW)
check("a post deleted since is a note, not a warning", not r["warn"] and "since deleted" in r["note_text"], r)
r = ledger.posted_before("tiktok", learn_key="vod|9999", now=NOW)
check("a clip the ledger doesn't know: nothing", r["moment"] is None and not r["warn"], r)
check("views said short", [ledger.short_views(x) for x in (950, 1_000, 41_200, 1_250_000, 12_400_000)] == ["950", "1k", "41k", "1.2M", "12M"])

# ---- Schedule: a post that would go out unseen is held
schedule.ZONE[0] = ZoneInfo("Europe/Paris")
poster.INLINE[0] = True
poster.JITTER = 0
T = [schedule.local_to_epoch("2026-12-16T12:00")]
poster.NOW[0] = T[0]
log = {"uploads": []}
studio_auto.available = lambda: True
studio_auto.check_page = lambda site, url, **k: {"signed_in": True, "ok": True}
studio_auto.upload = lambda path, caption, press, url, step, check=lambda: None: log["uploads"].append(caption) or {"posted": True, "pressed": True}
youtube_auto.upload_youtube = lambda *a, **k: {"ready": True, "published": True}
clips = tempfile.mkdtemp(prefix="vc_clip_")


def item(i, key):
    path = os.path.join(clips, f"{i}.mp4")
    open(path, "wb").write(b"x" * 1000)
    it = {"id": i, "pid": "p", "clip_id": 1, "title": i, "post": f"{i} #fyp", "path": path, "status": "done", "start": 0.0,
          "end": 25.0, "platform": "tiktok", "created": 1, "learn_key": key, "thumb": "", "history": [],
          "safety": {"level": "clean", "flags": []}}
    with server.queue_lock:
        server.queue.append(it)
    return it


def settle(timeout=20.0):
    """Wait until no post is "posting". The upload is a job on its own thread, in real time, and it's a tick after it
    ends that records how it went: so tick again, with the fake clock where it is. Out of time, the check that follows
    fails on the post's state."""
    end = time.monotonic() + limit(timeout)
    while any(p.get("state") == "posting" for _, _, p in poster.posts(server)):
        if time.monotonic() > end:
            print(f"  still posting after {limit(timeout):g} s", flush=True)
            return
        time.sleep(0.01)
        poster.tick(server)


def run(minutes, step=60):
    """Tick every `step` seconds for `minutes` on the fake clock, then let an upload that started finish."""
    for _ in range(int(minutes * 60 / step)):
        T[0] += step
        poster.NOW[0] = T[0]
        poster.tick(server)
    settle()


seen = item("seen", "vod|100")
ps = poster.schedule_post(server, seen, "tiktok", at=T[0] + 30 * 60, force=True)
check("scheduling it notes the post you were warned about", ps.get("seen") == ["tiktok:P1"], ps)
run(40)
check("you were shown it when you scheduled it: it goes out", ps["state"] == "posted" and log["uploads"] == ["seen #fyp"], (ps, log))

fresh = item("fresh", "vod|900")
pf = poster.schedule_post(server, fresh, "tiktok", at=T[0] + 30 * 60, force=True)
check("nothing posted of its moment when you scheduled it", pf.get("seen") == [], pf)
c = ledger._connect(ledger.db_path())
c.execute("INSERT INTO posts(post_id, platform, video_id, account, posted_at, moment_id, state, first_seen) "
          "VALUES ('tiktok:P5', 'tiktok', 'P5', ?, ?, 4, 'collecting', ?)", (TT, T[0], T[0]))
c.commit()
c.close()
n_up = len(log["uploads"])
run(40)
check("posted on that account since: held under Needs you, nothing uploaded",
      pf["state"] == "needs" and "Posted on this account" in pf["why"] and len(log["uploads"]) == n_up, (pf, log["uploads"][n_up:]))
check("and its record says it was held", any(e.get("outcome") == "held" for e in fresh.get("auto_log") or []), fresh.get("auto_log"))
poster.post_now(server, pf["id"])
settle()
run(2)
check("Post now posts it anyway", pf["state"] == "posted" and len(log["uploads"]) == n_up + 1 and "tiktok:P5" in pf["seen"], pf)

other = item("other", "vod|500")
po = poster.schedule_post(server, other, "shorts", at=T[0] + 30 * 60, force=True)
c = ledger._connect(ledger.db_path())
c.execute("INSERT INTO posts(post_id, platform, video_id, account, posted_at, moment_id, state, first_seen) "
          "VALUES ('tiktok:P6', 'tiktok', 'P6', ?, ?, 2, 'collecting', ?)", (TT, T[0], T[0]))
c.commit()
c.close()
run(40)
check("posted on another platform since: a note, so it isn't held", po["state"] == "posted", po)
waiting = item("waiting", "vod|100")
pw = poster.schedule_post(server, waiting, "tiktok", at=T[0] + 3 * 3600, force=True)
sv = next(x for x in poster.view(server)["posts"] if x["id"] == pw["id"])
check("the Schedule screen shows a waiting post's warning", sv["already"]["warn"] == f"Posted on this account on {ledger.day_text(DEC3, time.time())}, 41k views"
      and sv["already"]["note"], sv.get("already"))

# ---- the Exports item check
r = poster.posted_view(server, "fresh")
check("Exports asks for both platforms at once", set(r) >= {"tiktok", "shorts"} and r["tiktok"]["text"].startswith("Posted on this account"), r)
try:
    poster.posted_view(server, "nope")
    check("an item that isn't in Exports is refused", False)
except KeyError:
    check("an item that isn't in Exports is refused", True)

poster.NOW[0] = None
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
