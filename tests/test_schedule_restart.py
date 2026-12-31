"""
Scheduled posting survives Clip Radar closing any way at all (5.11.0): quit, crash, killed, power cut.

  - a process holding a schedule is killed without any shutdown (os._exit, mid-way): the next start has every post,
    the rules, Pause posting, each post's offset, its retries, what needs you and why, and the history of what was
    posted; the Schedule screen shows the same posts in the same states
  - a post that was uploading when Clip Radar closed is never simply started again:
      Post was never pressed (its upload saved each step)   -> scheduled again, checked first
      Post may have been pressed, and it's on the profile  -> Posted, with its link (followed in Results)
      Post may have been pressed, and it isn't there        -> Needs you: may have posted, check
      Post may have been pressed, and the profile can't be read -> Needs you, the same
  - a damaged or half-written schedule.json loads from its backup copy, or the defaults: never an error
  - a clip whose file went while Clip Radar was closed keeps its post, which then says so (Needs you)

Nothing here posts anywhere: the uploads and the profile are stubbed.

  python tests/test_schedule_restart.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "src")
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DATA = tempfile.mkdtemp(prefix="vc_test_")
CLIPS = tempfile.mkdtemp(prefix="vc_clip_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- the first run: a schedule, then a hard kill
CHILD = r'''
import json, os, sys, time
sys.path.insert(0, SRC)
import server, poster, schedule, persist
from zoneinfo import ZoneInfo
schedule.ZONE[0] = ZoneInfo("Europe/Paris")
poster.INLINE[0] = True
poster.JITTER = 240
T = schedule.local_to_epoch("2026-11-30T12:00")
poster.NOW[0] = T
schedule.save({"agreed": 1.0, "missed": "respread", "discord": "",
               "platforms": {"tiktok": {"on": True, "times": ["18:30", "21:00"], "per_day": 3, "gap_min": 120},
                             "shorts": {"on": True, "times": ["19:00"], "per_day": 2, "gap_min": 60}}})
def item(i, title):
    path = os.path.join(CLIPS, f"c{i}.mp4")
    open(path, "wb").write(b"x" * 1000)
    it = {"id": f"it{i}", "pid": "p", "clip_id": i, "rank": i, "title": title, "post": title + " #fyp", "path": path, "status": "done",
          "stage": "done", "start": 0.0, "end": 20.0, "platform": "tiktok", "created": i, "thumb": "", "source_title": "Raid night",
          "history": [], "opts": {}}
    with server.queue_lock:
        server.queue.append(it)
    return it
a, b, c, d, e, f, g = (item(i, t) for i, t in enumerate(("Clutch", "Funny", "Rage quit", "Never pressed", "Found", "Gone", "Unread")))
pa = poster.schedule_post(server, a, "tiktok")                    # tonight 18:30, with its offset
pb = poster.schedule_post(server, b, "shorts")                    # tonight 19:00
pc = poster.schedule_post(server, c, "tiktok")                    # tonight 21:00
pc.update(state="needs", why="You're signed out of TikTok.", tries=[{"t": T, "what": "check", "ok": False, "why": "signed out"}])
# uploads that were going when the process died
pd = poster.schedule_post(server, d, "tiktok", at=schedule.local_to_epoch("2026-12-01T18:30"))
pd.update(state="posting", started=T); d["handoff"] = {"at": T, "auto": "working", "step": "upload"}
pe = poster.schedule_post(server, e, "tiktok", at=schedule.local_to_epoch("2026-12-01T21:00"))
pe.update(state="posting", started=T); e["handoff"] = {"at": T, "auto": "working", "step": "post"}
e["posts"] = {"tiktok": {"state": "needed", "at": T}}
pf = poster.schedule_post(server, f, "shorts", at=schedule.local_to_epoch("2026-12-01T19:00"))
pf.update(state="posting", started=T); f["yt"] = {"at": T, "auto": "working", "step": "publish"}
pg = poster.schedule_post(server, g, "tiktok", at=schedule.local_to_epoch("2026-12-02T18:30"))
pg.update(state="posting", started=T); g["handoff"] = {"at": T, "auto": "pressed"}
# 5.13.0: one handed to TikTok's own schedule (TikTok posts it; Clip Radar never does)
hd = item(8, "Handed")
phd = poster.schedule_post(server, hd, "tiktok", at=schedule.local_to_epoch("2026-12-03T18:30"), force=True)
phd.update(state="handed", handed_at=T, look=phd["slot"] + poster.LOOK_AFTER)
hd["handoff"] = {"at": T, "auto": "scheduled", "for": "2026-12-03T18:30"}
# one queued to go to TikTok's schedule, cut off before Schedule was pressed
hn = item(9, "Handing")
phn = poster.schedule_post(server, hn, "tiktok", at=schedule.local_to_epoch("2026-12-04T18:30"), force=True)
phn.update(state="handing", started=T, prev_rec=None)
hn["handoff"] = {"at": T, "auto": "working", "step": "schedule box"}
# one already posted: the history
h = item(7, "Posted earlier")
ph = poster.schedule_post(server, h, "shorts", at=schedule.local_to_epoch("2026-11-30T13:00"), force=True)
ph.update(state="posted", posted_at=T - 60)
poster._remember(h, "shorts", ph, "https://www.youtube.com/shorts/abcdefghijk")
poster._persist(server)
schedule.save({"paused": False})
json.dump({"view": [{k: x[k] for k in ("id", "local", "state", "platform", "item")} for x in poster.view(server)["posts"]],
           "go": {p["id"]: p["go"] for p in (pa, pb)}, "ids": {"a": pa["id"], "b": pb["id"], "c": pc["id"], "d": pd["id"],
           "e": pe["id"], "f": pf["id"], "g": pg["id"], "h": ph["id"], "hd": phd["id"], "hn": phn["id"]}}, open(os.path.join(DATA, "before.json"), "w"))
os._exit(9)                                    # no shutdown: as a crash, a kill or a power cut
'''
r = subprocess.run([sys.executable, "-c", f"SRC={SRC!r}; CLIPS={CLIPS!r}; DATA={DATA!r}\n" + CHILD], env=os.environ,
                   capture_output=True, text=True, timeout=120)
check("the first run was killed mid-way (no shutdown)", r.returncode == 9, r.stderr[-2000:])
before = json.load(open(os.path.join(DATA, "before.json")))
ids = before["ids"]

# ---------------------------------------------------------------- the next start
sys.path.insert(0, SRC)
import poster  # noqa: E402
import schedule  # noqa: E402
import server  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

schedule.ZONE[0] = ZoneInfo("Europe/Paris")             # the same zone as the first run (tzdata on Windows)
poster.INLINE[0] = True
found = {}


def went_up(it, plat):
    return {"Found": ("found", "https://www.tiktok.com/@nova/video/7714000000000000123"),
            "Gone": ("absent", ""), "Unread": ("unknown", "the profile couldn't be read")}.get(it["title"], ("absent", ""))


poster.WENT_UP[0] = went_up
poster.NOW[0] = schedule.local_to_epoch("2026-11-30T12:05")      # opened again five minutes later
os.remove(os.path.join(CLIPS, "c5.mp4"))                           # the "Gone" clip's file went meanwhile
server.load_queue()
poster.restore(server)


def post(key):
    pid = ids[key]
    return poster.find(server, pid)[2]


rules = schedule.load()
check("rules: kept", rules["platforms"]["tiktok"]["times"] == ["18:30", "21:00"] and rules["platforms"]["shorts"]["on"], rules)
pa, pb, pc = post("a"), post("b"), post("c")
check("posts: every one is back", all(post(k) for k in ids), {k: bool(post(k)) for k in ids})
check("posts: the offset already chosen is kept", (pa["go"], pb["go"]) == (before["go"][ids["a"]], before["go"][ids["b"]]),
      (pa["go"], pb["go"], before["go"]))
check("posts: still scheduled, nothing posted on start", pa["state"] == pb["state"] == "scheduled", (pa["state"], pb["state"]))
check("needs you: kept, with why and what was tried", pc["state"] == "needs" and "signed out" in pc["why"] and pc["tries"], pc)

pd, pe, pf, pg = post("d"), post("e"), post("f"), post("g")
check("uploading, Post never pressed: scheduled again, checked first, counted as a try",
      pd["state"] == "scheduled" and not pd.get("checked") and any(not x["ok"] for x in pd["tries"]), pd)
e = poster.find(server, ids["e"])[0]
check("uploading, Post pressed, on the profile: Posted", pe["state"] == "posted", pe)
check("... with its link, so Results follows its views", (e.get("posts") or {}).get("tiktok", {}).get("key") == "tiktok:7714000000000000123",
      e.get("posts"))
check("uploading, Publish pressed, not on the profile: Needs you, may have posted",
      pf["state"] == "needs" and "may have posted" in pf["why"], pf)
check("uploading, Post pressed, the profile unreadable: Needs you, may have posted",
      pg["state"] == "needs" and "may have posted" in pg["why"] and "couldn't be read" in pg["why"], pg)
f = poster.find(server, ids["f"])[0]
check("a clip whose file went while closed keeps its post", f is not None)

phd, phn = post("hd"), post("hn")
check("handed to TikTok's schedule: still handed after the kill (TikTok posts it)", phd["state"] == "handed", phd)
check("cut off before Schedule was pressed: Clip Radar posts it itself", phn["state"] == "scheduled" and phn.get("fallback"), phn)

hist = {h["id"]: h for h in poster.history()}
check("history: what was posted is kept", ids["h"] in hist and hist[ids["h"]]["url"].endswith("abcdefghijk"), list(hist))
check("history: the post found after the restart is added", ids["e"] in hist, list(hist))

after = {x["id"]: x for x in poster.view(server)["posts"]}
same = [x for x in before["view"] if x["id"] in (ids["a"], ids["b"], ids["c"], ids["h"])]
check("the Schedule screen shows the same posts, at the same times, in the same states",
      all(after[x["id"]]["local"] == x["local"] and after[x["id"]]["state"] == x["state"] for x in same),
      [(x, after.get(x["id"])) for x in same])

# ---- carry on: the worker resumes by itself at the next posting time
log = []
import studio_auto  # noqa: E402

studio_auto.available = lambda: True
studio_auto.check_page = lambda site, url, **k: {"signed_in": True, "ok": True}
studio_auto.upload = lambda path, caption, press, url, step, check=lambda: None: log.append(caption) or {"posted": True, "pressed": True}
t = pa["go"] - 11 * 60
deadline = time.time() + 60
while pa["state"] != "posted" and time.time() < deadline:
    t = min(t + 60, pa["go"] + 5 * 60)
    poster.NOW[0] = t
    poster.tick(server)
    time.sleep(0.05)                           # the upload runs on a job thread of its own
check("carries on: tonight's post goes out at its time", pa["state"] == "posted" and log == ["Clutch #fyp"], (pa["state"], log))
check("and the handed one is never uploaded by Clip Radar", "Handed #fyp" not in log and phd["state"] == "handed", (log, phd["state"]))

# ---- a post moved by Move is on disk at once (no wait for a later save)
poster.move(server, ids["b"], schedule.local_to_epoch("2026-12-03T19:00"))
on_disk = json.load(open(os.path.join(DATA, "queue.json"), encoding="utf-8"))
moved = [it["sched"]["shorts"] for it in on_disk["items"] if (it.get("sched") or {}).get("shorts", {}).get("id") == ids["b"]]
check("a change is on disk at once", moved and moved[0]["local"] == "2026-12-03T19:00", moved)

# ---------------------------------------------------------------- a damaged schedule file
path = os.path.join(DATA, "schedule.json")
open(path, "w").write('{"platforms": {"tiktok": {"on": true, "times": ["18:')     # half-written
r = schedule.load()
check("damaged schedule.json: loads from its backup copy", r["platforms"]["tiktok"]["times"] == ["18:30", "21:00"], r)
open(path + ".bak", "wb").write(b"\x00\xff garbage")
r = schedule.load()
check("both damaged: the defaults, no error", r["platforms"]["tiktok"]["on"] is False and r["platforms"]["tiktok"]["times"] == [], r)
schedule.save({"platforms": {"tiktok": {"on": True, "times": ["09:00"]}}})
check("and it saves again", schedule.load()["platforms"]["tiktok"]["times"] == ["09:00"])
open(path, "w").write("[1, 2, 3]")
check("a file that isn't the right shape: its backup", schedule.load()["platforms"]["tiktok"]["times"] == ["09:00"])

# ---- 6.63.0: an Exports list that can't be read at the start comes back from its backup, its posts as they were
server.flush_saves()                 # nothing left waiting to save over the damaged file
had = [(x["id"], x.get("sched")) for x in server.queue]
with open(server.QUEUE_FILE, "w", encoding="utf-8") as f:
    f.write('{"v": 1, "items": [')            # cut off half-way
server.queue.clear()
server.load_queue()
check("a damaged Exports list: every clip and its posts are back", had and [(x["id"], x.get("sched")) for x in server.queue] == had, (had, server.queue))
check("the damaged one is set aside, not lost", any(f.startswith("queue.json.unreadable-") for f in os.listdir(DATA)), os.listdir(DATA))

poster.NOW[0] = None
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
