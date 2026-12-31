"""
Scheduled posting's worker (5.11.0, poster.py), on a fake clock with the uploads stubbed: nothing here posts anywhere.

  - a post goes out at its time (plus or minus up to 4 minutes), after a sign-in check 10 minutes before, with Post
    pressed for that post only
  - signed out: checked again 5 minutes later, then Needs you, with nothing uploaded, and Discord told
  - a failure before Post: tried again 15 minutes later, then Needs you; after Post: Needs you at once, never again
  - two posts due at once go one after the other; paused posts go to Needs you when their time passes
  - a restart: a post missed by less than a day moves to the next free time (never all at once), by more: Needs you;
    one that was posting when Clip Radar closed is never posted again on its own
  - a time zone change keeps the wall-clock time; the PC is kept awake only around a post
  - a clip still rendering is waited for; a clip whose file is gone needs you

  python tests/test_poster.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import discordhook  # noqa: E402
import poster  # noqa: E402
import schedule  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

schedule.ZONE[0] = ZoneInfo("Europe/Paris")            # tzdata on Windows (CI installs it)

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


class FakeS:
    def __init__(self):
        self.queue, self.queue_lock, self.jobs = [], threading.RLock(), {}

    def new_job(self, kind):
        j = {"id": f"j{len(self.jobs)}", "kind": kind, "status": "running", "step": "", "result": None, "error": None, "cancel": False}
        self.jobs[j["id"]] = j
        return j

    def run_job(self, job, fn):
        try:
            job["result"] = fn()
            job["status"] = "done"
        except Exception as e:
            job["status"], job["error"] = "error", str(e)

    def save_queue_soon(self, delay=0.3):
        pass

    def job_step(self, job):
        return lambda s: job.__setitem__("step", s)

    def job_check(self, job):
        return lambda: None


clipdir = tempfile.mkdtemp(prefix="vc_clip_")
n_items = [0]


def item(S, title="Big play"):
    n_items[0] += 1
    path = os.path.join(clipdir, f"c{n_items[0]}.mp4")
    open(path, "wb").write(b"x" * 1000)
    it = {"id": f"it{n_items[0]}", "pid": "p", "clip_id": n_items[0], "title": title, "post": title + " #fyp", "path": path,
          "status": "done", "start": 0.0, "end": 20.0, "platform": "tiktok", "created": n_items[0]}
    S.queue.append(it)
    return it


# the stand-ins: what the PC would do, recorded
log = {"checks": [], "uploads": [], "yt": [], "discord": []}
mode = {"signed_in": True, "upload": "ok", "yt": "ok"}


def fake_check(site, url, file="", wait=60, step=lambda s: None, check=lambda: None):
    log["checks"].append((site, T[0]))
    return {"signed_in": mode["signed_in"], "ok": mode["signed_in"]}


def fake_upload(path, caption, press_post, url, step, check=lambda: None):
    log["uploads"].append((caption, press_post, T[0]))
    if mode["upload"] == "fail":
        raise studio_auto.StudioError("upload", "TikTok didn't finish taking the video in time.")
    if mode["upload"] == "after_post":
        raise studio_auto.StudioError("post", "Lost Clip Radar's TikTok window after pressing Post.")
    return {"posted": True, "pressed": True}


def fake_yt(path, title, description, url, step, check=lambda: None, opts=None):
    log["yt"].append((title, (opts or {}).get("publish"), T[0]))
    if mode.get("yt") == "after_publish":
        raise studio_auto.StudioError("publish", "Lost the YouTube Studio window after pressing Publish.")
    if mode.get("yt") == "limit":
        lifted[0] = T[0] + 20 * 3600                 # as youtube_auto.note_limit: YouTube lifts it 24 hours after
        raise studio_auto.StudioError("limit", "YouTube says this channel has reached its upload limit for today.")
    return {"ready": True, "published": True}


lifted = [0.0]                                       # when YouTube's day's limit lifts (poster._limit_until)
poster._limit_until = lambda: lifted[0] if lifted[0] > T[0] else 0.0
studio_auto.available = lambda: True
studio_auto.check_page = fake_check
studio_auto.upload = fake_upload
youtube_auto.upload_youtube = fake_yt
discordhook.send = lambda hook, content, *a, **k: log["discord"].append(content) or {}
poster.INLINE[0] = True
T = [schedule.local_to_epoch("2026-11-30T12:00")]       # Monday noon


def clock(local=None, plus=0.0):
    T[0] = schedule.local_to_epoch(local) if local else T[0] + plus
    poster.NOW[0] = T[0]


def run(S, minutes, step=60):
    """Tick every `step` seconds for `minutes`."""
    for _ in range(int(minutes * 60 / step)):
        clock(plus=step)
        poster.tick(S)


def reset():
    for k in log:
        log[k].clear()
    mode.update(signed_in=True, upload="ok", yt="ok")
    poster.events.clear()
    poster.missed_note.clear()


clock("2026-11-30T12:00")
schedule.save({"agreed": 1.0, "platforms": {"tiktok": {"on": True, "times": ["18:30", "21:00"], "per_day": 3, "gap_min": 120},
                                            "shorts": {"on": True, "times": ["19:00"], "per_day": 1, "gap_min": 60}}})

# ---- a post goes out at its time, after a sign-in check
S = FakeS()
a = item(S, "Clutch")
p = poster.schedule_post(S, a, "tiktok")
check("schedule: the next free time", p["local"] == "2026-11-30T18:30", p)
check("schedule: goes out within 4 minutes of it", abs(p["go"] - p["slot"]) <= 240, p["go"] - p["slot"])
run(S, 6 * 60 + 15)          # to 18:15
check("nothing before the check", not log["checks"] and not log["uploads"], log)
run(S, 30)                   # to 18:45
check("a sign-in check before the post", len(log["checks"]) == 1 and log["checks"][0][1] <= p["go"] - 9 * 60, log["checks"])
check("then the upload, with Post pressed", len(log["uploads"]) == 1 and log["uploads"][0][1] is True, log["uploads"])
check("at its time, not before", log["uploads"][0][2] >= p["go"], (log["uploads"][0][2], p["go"]))
check("posted", a["sched"]["tiktok"]["state"] == "posted" and a["handoff"]["auto"] == "posted", a["sched"]["tiktok"])
check("Settings › TikTok's Press Post for me is as it was", studio_auto.load_settings()["press_post"] is True)
check("posted shows as an event", any(e["kind"] == "posted" for e in poster.events), poster.events)
check("its record says what happened", any(x.get("step") == "scheduled_post" for x in a.get("auto_log", [])), a.get("auto_log"))

poster.JITTER = 0                     # the rest on exact times

# ---- Shorts: Publish pressed, for this post only
reset()
clock("2026-11-30T12:00")
S = FakeS()
b = item(S, "Funny bit")
p = poster.schedule_post(S, b, "shorts")
run(S, 7 * 60 + 10)
check("shorts: published with Publish pressed", log["yt"] and log["yt"][0][1] is True and b["sched"]["shorts"]["state"] == "posted",
      (log["yt"], b["sched"]["shorts"]))

# ---- signed out: a second check, then Needs you; nothing uploaded; Discord told
reset()
schedule.save({"discord": "https://discord.com/api/webhooks/123456789012345678/abcDEFghi123jklMNOpqr_stu-vwx"})
clock("2026-11-30T12:00")
S = FakeS()
c = item(S, "Rage quit")
p = poster.schedule_post(S, c, "tiktok")
mode["signed_in"] = False
run(S, 7 * 60)
pc = c["sched"]["tiktok"]
check("signed out: checked twice, 5 minutes apart", len(log["checks"]) == 2 and 290 <= log["checks"][1][1] - log["checks"][0][1] <= 360, log["checks"])
check("signed out: Needs you, saying why", pc["state"] == "needs" and "signed out of TikTok" in pc["why"], pc)
check("signed out: nothing uploaded", not log["uploads"], log["uploads"])
check("signed out: Discord told", len(log["discord"]) == 1 and "Rage quit" in log["discord"][0], log["discord"])
check("signed out: a needs-you event for a toast", any(e["kind"] == "needs" for e in poster.events))
mode["signed_in"] = True
run(S, 60)
check("needs you: never posted on its own afterwards", not log["uploads"] and pc["state"] == "needs")
schedule.save({"discord": ""})

# ---- an upload that fails before Post: tried again 15 minutes later, then Needs you
reset()
clock("2026-11-30T12:00")
S = FakeS()
d = item(S)
p = poster.schedule_post(S, d, "tiktok")
mode["upload"] = "fail"
run(S, 6 * 60 + 40)
check("fails: tried once at its time", len(log["uploads"]) == 1 and d["sched"]["tiktok"]["state"] == "retry", d["sched"]["tiktok"])
run(S, 20)
check("fails: tried again 15 minutes later", len(log["uploads"]) == 2 and 14 * 60 <= log["uploads"][1][2] - log["uploads"][0][2] <= 16 * 60,
      [x[2] for x in log["uploads"]])
check("fails twice: Needs you", d["sched"]["tiktok"]["state"] == "needs", d["sched"]["tiktok"])

# ---- a failure after Post was pressed: never tried again
reset()
clock("2026-11-30T12:00")
S = FakeS()
e = item(S)
poster.schedule_post(S, e, "tiktok")
mode["upload"] = "after_post"
run(S, 8 * 60)
check("after Post: one try only, Needs you", len(log["uploads"]) == 1 and e["sched"]["tiktok"]["state"] == "needs"
      and "check your profile" in e["sched"]["tiktok"]["why"], e["sched"]["tiktok"])

# ---- 6.45.0: a YouTube Short that failed after Publish was pressed: never tried again (its step is "publish")
reset()
clock("2026-11-30T12:00")
S = FakeS()
ey = item(S)
poster.schedule_post(S, ey, "shorts")
mode["yt"] = "after_publish"
run(S, 8 * 60)
check("after Publish: one try only, Needs you", len(log["yt"]) == 1 and ey["sched"]["shorts"]["state"] == "needs"
      and "check your profile" in ey["sched"]["shorts"]["why"], (log["yt"], ey["sched"]["shorts"]))
run(S, 30)
check("after Publish: still never uploaded again", len(log["yt"]) == 1, log["yt"])
mode["yt"] = "ok"

# ---- 6.66.0: YouTube's day's limit: tried again once YouTube lifts it, not twice in half an hour and then Needs you
reset()
clock("2026-11-30T12:00")
S = FakeS()
el = item(S)
poster.schedule_post(S, el, "shorts")
mode["yt"] = "limit"
run(S, 8 * 60)
pl = el["sched"]["shorts"]
check("limit: one try, then waiting for the limit to lift", len(log["yt"]) == 1 and pl["state"] == "retry" and pl["go"] >= lifted[0],
      (log["yt"], pl))
mode["yt"] = "ok"
run(S, 60)
check("limit: nothing more is put in while it holds", len(log["yt"]) == 1, log["yt"])
clock(plus=lifted[0] - T[0] - 120)
run(S, 10)
check("limit: posted once it's lifted", len(log["yt"]) == 2 and pl["state"] == "posted" and log["yt"][1][2] >= lifted[0],
      (log["yt"], pl))
lifted[0] = 0.0

# ---- two posts due at once: one after the other, TikTok first
reset()
clock("2026-11-30T12:00")
S = FakeS()
f = item(S, "Both")
pt = poster.schedule_post(S, f, "tiktok", at=schedule.local_to_epoch("2026-11-30T19:00"), force=True)
ps = poster.schedule_post(S, f, "shorts", at=schedule.local_to_epoch("2026-11-30T19:00"), force=True)
pt["go"] = ps["go"] = schedule.local_to_epoch("2026-11-30T19:00")
clock("2026-11-30T18:45")
poster.tick(S)
run(S, 30)
check("same time: each is checked, one after the other", [x[0] for x in log["checks"]] == ["tiktok", "youtube"], log["checks"])
check("same time: both go out", f["sched"]["tiktok"]["state"] == "posted" and f["sched"]["shorts"]["state"] == "posted",
      (f["sched"]["tiktok"]["state"], f["sched"]["shorts"]["state"]))
check("same time: TikTok first", log["uploads"][0][2] <= log["yt"][0][2], (log["uploads"], log["yt"]))

# ---- rules when scheduling by hand
reset()
clock("2026-11-30T12:00")
S = FakeS()
g, h = item(S), item(S)
poster.schedule_post(S, g, "tiktok")
try:
    poster.schedule_post(S, h, "tiktok", at=schedule.local_to_epoch("2026-11-30T19:30"))
    check("by hand: a time inside the gap is refused", False)
except ValueError as x:
    check("by hand: a time inside the gap is refused, saying why", "your gap is 2 hours" in str(x), x)
p = poster.schedule_post(S, h, "tiktok", at=schedule.local_to_epoch("2026-11-30T19:30"), force=True)
check("by hand: Schedule anyway", p["local"] == "2026-11-30T19:30")
try:
    poster.schedule_post(S, h, "tiktok")
    check("a clip can't be scheduled twice on one platform", False)
except ValueError as x:
    check("a clip can't be scheduled twice on one platform", "already scheduled" in str(x), x)
yt16 = dict(item(S), platform="youtube")
try:
    poster.schedule_post(S, yt16, "shorts")
    check("the 16:9 YouTube edit can't be scheduled", False)
except ValueError as x:
    check("the 16:9 YouTube edit can't be scheduled", "vertical" in str(x), x)
moved = poster.move(S, p["id"], schedule.local_to_epoch("2026-12-01T21:00"))
check("move: a new time", moved["local"] == "2026-12-01T21:00")
r = poster.remove(S, p["id"])
check("remove: gone", "sched" not in h and r["ok"], h.get("sched"))

# ---- paused: posts whose time passes go to Needs you
reset()
clock("2026-11-30T12:00")
S = FakeS()
k = item(S)
poster.schedule_post(S, k, "tiktok")
schedule.save({"paused": True})
run(S, 7 * 60)
check("paused: nothing checked or uploaded", not log["checks"] and not log["uploads"])
check("paused: Needs you once its time passes", k["sched"]["tiktok"]["state"] == "needs" and "paused" in k["sched"]["tiktok"]["why"])
schedule.save({"paused": False})

# ---- a restart: missed posts
reset()
clock("2026-11-30T12:00")
S = FakeS()
m1, m2, m3 = item(S, "m1"), item(S, "m2"), item(S, "m3")
q1 = poster.schedule_post(S, m1, "tiktok", at=schedule.local_to_epoch("2026-11-30T18:30"))
q2 = poster.schedule_post(S, m2, "tiktok", at=schedule.local_to_epoch("2026-11-30T21:00"))
q3 = poster.schedule_post(S, m3, "tiktok", at=schedule.local_to_epoch("2026-11-29T21:00") + 0 if False else schedule.local_to_epoch("2026-12-01T21:00"))
q3.update(slot=schedule.local_to_epoch("2026-11-28T21:00"), go=schedule.local_to_epoch("2026-11-28T21:00"), local="2026-11-28T21:00")
clock("2026-11-30T23:00")            # Clip Radar was closed all evening
note = poster.restore(S)
q1, q2 = m1["sched"]["tiktok"], m2["sched"]["tiktok"]
check("restart: missed by under a day, moved to the next free times, in order",
      (q1["local"], q2["local"]) == ("2026-12-01T18:30", "2026-12-01T21:00") and q1["state"] == q2["state"] == "scheduled", (q1, q2))
check("restart: and they say where they were", q1["moved_from"] == "2026-11-30T18:30", q1)
check("restart: missed by over a day, Needs you", m3["sched"]["tiktok"]["state"] == "needs", m3["sched"]["tiktok"])
check("restart: the notice", poster.missed_note.get("count") == 2, poster.missed_note)
check("restart: nothing posted at once", not log["uploads"])
n = poster.ask_missed(S)
check("Leave them for me instead: Needs you", n == 2 and m1["sched"]["tiktok"]["state"] == "needs")

reset()
clock("2026-11-30T12:00")
S = FakeS()
w = item(S)
pw = poster.schedule_post(S, w, "tiktok")
pw["state"] = "posting"
w["handoff"] = {"auto": "working", "at": T[0], "step": "post"}
poster.WENT_UP[0] = lambda it, plat: ("absent", "")
poster.restore(S)
check("restart while posting, after Post: Needs you, never again on its own", pw["state"] == "needs" and "may have posted" in pw["why"], pw)
w2 = item(S)
pw2 = poster.schedule_post(S, w2, "tiktok", at=schedule.local_to_epoch("2026-12-02T18:30"))
pw2["state"] = "posting"
w2["handoff"] = {"auto": "working", "at": T[0], "step": "caption box"}
poster.restore(S)
check("restart while posting, before Post: scheduled again (it can't have gone out)", pw2["state"] == "scheduled" and not log["uploads"], pw2)

# ---- a time zone change keeps the wall-clock time
reset()
clock("2026-11-30T12:00")
S = FakeS()
z = item(S)
pz = poster.schedule_post(S, z, "tiktok")
poster.tick(S)
before = pz["slot"]
schedule.ZONE[0] = ZoneInfo("America/New_York")
poster.tick(S)
check("time zone change: still 18:30 on the clock", pz["local"] == "2026-11-30T18:30"
      and schedule.epoch_to_local(pz["slot"]) == "2026-11-30T18:30" and pz["slot"] - before == 6 * 3600, (pz, before))
schedule.ZONE[0] = ZoneInfo("Europe/Paris")
poster.tick(S)
pz["state"] = "needs"

# ---- the PC is kept awake only around a post
reset()
clock("2026-11-30T12:00")
S = FakeS()
aw = item(S)
pa = poster.schedule_post(S, aw, "tiktok")
poster.AWAKE.clear()
poster._state["awake"] = False
poster.tick(S)
check("awake: not hours before", poster.AWAKE == [], poster.AWAKE)
run(S, 6 * 60 + 20)
check("awake: from 15 minutes before", poster.AWAKE == [True], poster.AWAKE)
run(S, 20)
check("awake: and let go once it's posted", poster.AWAKE == [True, False] and pa["state"] == "posted", (poster.AWAKE, pa["state"]))

# ---- a clip still rendering is waited for; a file gone needs you
reset()
clock("2026-11-30T12:00")
S = FakeS()
rr = item(S)
pr = poster.schedule_post(S, rr, "tiktok")
rr["status"] = "rendering"
run(S, 6 * 60 + 45)
check("rendering: waited for", pr["state"] == "scheduled" and "rendering" in pr["step"], pr)
rr["status"] = "done"
run(S, 3)
check("rendering: posted once it's done", pr["state"] == "posted", pr)
reset()
clock("2026-11-30T12:00")
S = FakeS()
gone = item(S)
pg = poster.schedule_post(S, gone, "tiktok")
os.remove(gone["path"])
run(S, 7 * 60)
check("file gone: Needs you, nothing uploaded", pg["state"] == "needs" and "file" in pg["why"] and not log["uploads"], pg)

# ---- the screen's view
v = poster.view(S)
check("view: posts with labels and free times", v["posts"] and v["labels"] and "tiktok" in v["free"], list(v))
wk = v["free_week"]["tiktok"]
check("view: every free time in the next 7 days, for the week (6.23.0)",
      wk[:len(v["free"]["tiktok"])] == [x for x in v["free"]["tiktok"] if x < v["now"] + 7 * 86400] and all(v["now"] < x < v["now"] + 7 * 86400 for x in wk), wk)

# ---- the notification-area icon: when it can't be shown, closing falls back to asking (app.py)
import tray  # noqa: E402
sys.modules["pystray"] = None
check("tray: no icon possible, show says so instead of raising", tray.show(lambda: None, lambda: None) is False)
del sys.modules["pystray"]

# ---- 6.63.0: Post now twice at the same moment uploads once
reset()
clock("2026-11-30T12:00")
S = FakeS()
two = item(S)
pid2 = poster.schedule_post(S, two, "tiktok")["id"]
real_find, both = poster.find, threading.Barrier(2)


def slow_find(*a):
    got = real_find(*a)
    try:
        both.wait(0.5)               # both clicks get here before either goes on, unless one has to wait for the other
    except threading.BrokenBarrierError:
        pass
    return got


def click():
    try:
        poster.post_now(S, pid2)
    except ValueError:
        pass


poster.find = slow_find
clicks = [threading.Thread(target=click) for _ in range(2)]
[c.start() for c in clicks]
[c.join() for c in clicks]
poster.find = real_find
check("Post now twice at once: one upload", len(log["uploads"]) == 1, log["uploads"])

poster.NOW[0] = None
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
