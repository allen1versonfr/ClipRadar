"""
Handing posts to TikTok's and YouTube's own schedule (5.13.0, scheduled posting phase B), on a fake clock with the
uploads stubbed: nothing here posts anywhere.

  - Who posts it: Clip Radar (the default, phase A) or the platform. Handed over inside the platform's window (TikTok:
    up to 10 days ahead); further out it waits until it's in range; too close, Clip Radar posts it itself
  - handed: Clip Radar never posts it, at its time or later; it's looked for on your profile after its time, and once
    found it's Posted with its link (Results reads its views); not found within two days: Needs you, still not posted
  - the platform refused (no Schedule box, a time that read back different): falls back to phase A, says why, and the
    clip's upload record is as it was; it then goes out at its time with Post pressed, after the sign-in check
  - cut off after Schedule was pressed: followed as handed (may be scheduled), never posted by Clip Radar
  - a restart mid-handoff: Schedule pressed (saved before the click) -> handed; not pressed -> phase A
  - Unschedule, Move and Post now on a handed post say to change it in the platform's Studio; Forget it here works
  - Shorts the same way

  python tests/test_poster_native.py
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

from zoneinfo import ZoneInfo  # noqa: E402

import poster  # noqa: E402
import schedule  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


class FakeS:
    def __init__(self):
        self.queue, self.queue_lock, self.jobs, self.saves = [], threading.RLock(), {}, 0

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

    def save_queue(self):
        self.saves += 1

    def save_queue_soon(self, delay=0.3):
        pass

    def job_step(self, job):
        return lambda s: job.__setitem__("step", s)

    def job_check(self, job):
        return lambda: None


schedule.ZONE[0] = ZoneInfo("Europe/Paris")          # tzdata on Windows (CI installs it)
poster.INLINE[0] = True
poster.JITTER = 0
T = [schedule.local_to_epoch("2026-11-30T12:00")]
clips = tempfile.mkdtemp(prefix="vc_clip_")
n = [0]
log = {"uploads": [], "native": [], "yt": [], "checks": []}
mode = {"tt": "ok", "yt": "ok", "found": "found"}


def item(S, title="Clip"):
    n[0] += 1
    path = os.path.join(clips, f"c{n[0]}.mp4")
    open(path, "wb").write(b"x" * 1000)
    it = {"id": f"i{n[0]}", "pid": "p", "clip_id": n[0], "title": f"{title} {n[0]}", "post": f"{title} #fyp", "path": path, "status": "done",
          "start": 0.0, "end": 20.0, "platform": "tiktok", "created": n[0], "thumb": "", "history": []}
    S.queue.append(it)
    return it


def upload(path, caption, press, url, step, check=lambda: None, schedule_at=""):
    if not schedule_at:
        log["uploads"].append((caption, press, T[0]))
        return {"posted": True, "pressed": True}
    step("Setting TikTok's schedule")
    if mode["tt"] == "refuse":
        raise studio_auto.ScheduleRefused("it showed 2026-12-02T18:35 instead of 2026-12-02T18:30")
    step("Pressing Schedule")
    if mode["tt"] == "lost":
        raise studio_auto.StudioError("post", "Lost Clip Radar's TikTok window after pressing Schedule.")
    log["native"].append((caption, schedule_at, T[0]))
    return {"scheduled": True, "posted": False, "pressed": True, "at": schedule_at, "url": ""}


def yt(path, title, desc, url, step, check=lambda: None, opts=None):
    opts = opts or {}
    if opts.get("schedule_at"):
        log["native"].append((title, opts["schedule_at"], T[0]))
        return {"ready": True, "scheduled": True, "pressed": True, "at": opts["schedule_at"]}
    log["yt"].append(title)
    return {"ready": True, "published": True}


studio_auto.available = lambda: True
studio_auto.check_page = lambda site, url, **k: log["checks"].append(site) or {"signed_in": True, "ok": True}
studio_auto.upload = upload
youtube_auto.upload_youtube = yt
poster.WENT_UP[0] = lambda it, plat: (("found", "https://www.tiktok.com/@nova/video/7714000000000000999") if plat == "tiktok"
                                      else ("found", "https://www.youtube.com/shorts/abcdefghijk")) if mode["found"] == "found" else ("absent", "")


def clock(local):
    T[0] = schedule.local_to_epoch(local)
    poster.NOW[0] = T[0]


def run(S, minutes, step=60):
    for _ in range(int(minutes * 60 / step)):
        T[0] += step
        poster.NOW[0] = T[0]
        poster.tick(S)


def reset():
    for k in log:
        log[k].clear()
    mode.update(tt="ok", yt="ok", found="found")


clock("2026-11-30T12:00")
schedule.save({"agreed": 1.0, "platforms": {"tiktok": {"on": True, "times": ["18:30"], "per_day": 3, "gap_min": 60},
                                            "shorts": {"on": True, "times": ["19:00"], "per_day": 3, "gap_min": 60}}})
check("Who posts it starts on Clip Radar", schedule.load()["platforms"]["tiktok"]["who"] == "clipradar")
schedule.save({"platforms": {"tiktok": {"who": "native"}, "shorts": {"who": "native"}}})

# ---- handed over, then never posted by Clip Radar; found after its time -> Posted, with its link
S = FakeS()
a = item(S, "Native")
p = poster.schedule_post(S, a, "tiktok", at=schedule.local_to_epoch("2026-12-02T18:30"))
poster.tick(S)
check("handed to TikTok's own schedule straight away (in range)", p["state"] == "handing" and S.saves > 0, p)
poster.tick(S)
check("handed: TikTok has it, for its time", p["state"] == "handed" and log["native"] == [("Native #fyp", "2026-12-02T18:30", T[0])], (p, log))
check("handed: the clip's record says scheduled", a["handoff"]["auto"] == "scheduled" and a["handoff"]["for"] == "2026-12-02T18:30", a["handoff"])
check("handed: not pending (the PC can be off)", not poster.has_pending(S))
check("Results will look for it at its time, not when it was handed over", a["posts"]["tiktok"]["at"] == p["slot"], a.get("posts"))
clock("2026-12-02T18:00")
run(S, 60)
check("at its time: Clip Radar posts nothing itself", log["uploads"] == [] and log["checks"] == [], log)
check("found on your profile after its time: Posted", p["state"] == "posted" and p["posted_at"] == p["slot"], p)
check("with its link, for Results", (a.get("posts") or {}).get("tiktok", {}).get("key") == "tiktok:7714000000000000999", a.get("posts"))
check("and in the history of what was posted", any(h["id"] == p["id"] for h in poster.history()))

# ---- further out than TikTok's window: waits until it's in range
reset()
clock("2026-11-30T12:00")
S = FakeS()
b = item(S, "Far")
pb = poster.schedule_post(S, b, "tiktok", at=schedule.local_to_epoch("2026-12-14T18:30"))
poster.tick(S)
check("too far: waits, saying so", pb["state"] == "scheduled" and "within range" in pb["step"] and not log["native"], pb)
clock("2026-12-06T12:00")
poster.tick(S)
poster.tick(S)
check("in range: handed over", pb["state"] == "handed", pb)

# ---- too close to hand over: Clip Radar posts it itself
reset()
clock("2026-11-30T18:10")
S = FakeS()
c = item(S, "Close")
pc = poster.schedule_post(S, c, "tiktok", at=schedule.local_to_epoch("2026-11-30T18:30"))
run(S, 30)
check("too close: Clip Radar posts it itself, with Post pressed", pc["state"] == "posted" and log["uploads"] and log["uploads"][0][1] is True
      and not log["native"], (pc, log))
check("and says why", "too close" in (pc.get("native_why") or ""), pc)

# ---- refused (no box, or a time that read back different): falls back to phase A
reset()
clock("2026-11-30T12:00")
S = FakeS()
d = item(S, "Refused")
d["handoff"] = {"at": 1.0, "url": "x"}                  # opened in Studio earlier, by hand
pd = poster.schedule_post(S, d, "tiktok", at=schedule.local_to_epoch("2026-12-01T18:30"))
mode["tt"] = "refuse"
poster.tick(S)
poster.tick(S)
check("refused: back to Clip Radar posting it, saying why", pd["state"] == "scheduled" and pd.get("fallback")
      and "instead of" in pd["native_why"], pd)
check("refused: the clip's upload record is as it was", d["handoff"] == {"at": 1.0, "url": "x"}, d["handoff"])
check("refused: an event for a toast", any(e["kind"] == "fallback" for e in poster.events))
mode["tt"] = "ok"
clock("2026-12-01T18:00")
run(S, 40)
check("refused: then it goes out at its time, checked first, Post pressed", pd["state"] == "posted" and log["checks"] and log["uploads"]
      and not log["native"], (pd, log))

# ---- lost after Schedule was pressed: may be scheduled; never posted by Clip Radar
reset()
clock("2026-11-30T12:00")
S = FakeS()
e = item(S, "Lost")
pe = poster.schedule_post(S, e, "tiktok", at=schedule.local_to_epoch("2026-12-01T18:30"))
mode["tt"], mode["found"] = "lost", "absent"
poster.tick(S)
poster.tick(S)
check("lost after Schedule: followed as handed (not sure), not posted", pe["state"] == "handed" and pe.get("unsure"), pe)
clock("2026-12-01T18:00")
run(S, 60)
check("at its time: Clip Radar doesn't post it", log["uploads"] == [], log)
clock("2026-12-03T19:00")
poster.tick(S)
check("not on the profile two days later: Needs you, still not posted", pe["state"] == "needs" and "won't post it itself" in pe["why"]
      and log["uploads"] == [], pe)

# ---- Unschedule, Move, Post now on a handed post
reset()
clock("2026-11-30T12:00")
S = FakeS()
f = item(S, "Handed")
pf = poster.schedule_post(S, f, "tiktok", at=schedule.local_to_epoch("2026-12-01T18:30"))
poster.tick(S)
poster.tick(S)
for what, fn in (("Unschedule", lambda: poster.remove(S, pf["id"])), ("Move", lambda: poster.move(S, pf["id"], T[0] + 86400)),
                 ("Post now", lambda: poster.post_now(S, pf["id"]))):
    try:
        fn()
        check(f"{what} on a handed post: says to change it in TikTok Studio", False)
    except ValueError as x:
        check(f"{what} on a handed post: says to change it in TikTok Studio", "TikTok Studio" in str(x), x)
r = poster.remove(S, pf["id"], forget=True)
check("Forget it here: gone from Clip Radar", r["ok"] and "sched" not in f)

# ---- a restart mid-handoff
reset()
clock("2026-11-30T12:00")
S = FakeS()
g, h = item(S, "Pressed"), item(S, "Not pressed")
pg = poster.schedule_post(S, g, "tiktok", at=schedule.local_to_epoch("2026-12-01T18:30"))
ph = poster.schedule_post(S, h, "shorts", at=schedule.local_to_epoch("2026-12-01T19:00"))
pg.update(state="handing", job="gone")
g["handoff"] = {"at": T[0], "auto": "working", "step": "post"}          # Pressing Schedule was saved before the click
ph.update(state="handing", job="gone", prev_rec=None)
h["yt"] = {"at": T[0], "auto": "working", "step": "schedule box"}
poster.restore(S, T[0])
check("restart after Schedule was pressed: followed as handed, never posted by Clip Radar", pg["state"] == "handed" and pg.get("unsure"), pg)
check("restart before it was pressed: Clip Radar posts it itself", ph["state"] == "scheduled" and ph.get("fallback") and "yt" not in h, (ph, h.get("yt")))

pq = poster.schedule_post(S, item(S, "Kept"), "tiktok", at=schedule.local_to_epoch("2026-12-02T18:30"))
pq.update(state="handed", look=pq["slot"] + poster.LOOK_AFTER)
poster.restore(S, T[0])
check("a handed post stays handed after a restart (TikTok has it)", pq["state"] == "handed", pq)

# ---- Shorts the same way
reset()
clock("2026-11-30T12:00")
S = FakeS()
k = item(S, "Short")
pk = poster.schedule_post(S, k, "shorts", at=schedule.local_to_epoch("2026-12-20T19:00"))
poster.tick(S)
poster.tick(S)
check("Shorts: handed to YouTube's schedule (much further ahead allowed)", pk["state"] == "handed" and k["yt"]["auto"] == "scheduled"
      and log["native"] and log["native"][0][1] == "2026-12-20T19:00", (pk, k.get("yt")))
clock("2026-12-20T19:30")
poster.tick(S)
check("Shorts: found after its time, Posted with its link", pk["state"] == "posted" and (k.get("posts") or {}).get("youtube", {}).get("key"),
      (pk, k.get("posts")))
check("Shorts: never published by Clip Radar itself", log["yt"] == [])

# ---- Clip Radar posting again (the default) is untouched
schedule.save({"platforms": {"tiktok": {"who": "clipradar"}}})
reset()
clock("2026-11-30T12:00")
S = FakeS()
m = item(S, "Plain")
pm = poster.schedule_post(S, m, "tiktok", at=schedule.local_to_epoch("2026-11-30T18:30"))
run(S, 6 * 60 + 40)
check("Who posts it: Clip Radar posts it at the time, as in 5.11", pm["state"] == "posted" and log["uploads"] and not log["native"], (pm, log))

poster.NOW[0] = None
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
