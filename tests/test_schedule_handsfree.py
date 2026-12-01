"""
Hands-free clips scheduled as they render (5.12.0, scheduled posting phase A2): the schedule_post automation step on
render_done, the gate before it and again at post time. On a fake clock with the uploads stubbed: nothing posts anywhere.

  - off by default: nothing scheduled, nothing recorded
  - on (TikTok, Shorts or both): a hands-free clip takes the next free time on each, by="hands_free", and its record
    says when; more clips than free times fill the next ones in order, keeping the cap per day and the gap
  - never on its own: a clip the content check holds, one with flags nobody has decided on (when unreviewed flags block
    export), one outside its campaign's length, one you rendered yourself: each records held, with why
  - before its sign-in check and before it posts, the gate again: a flag reopened since sends it to Needs you
  - it goes out like any scheduled post (Post pressed for that post only), and survives a restart
  - the Schedule screen's view: the clips held back, and how far ahead the posts reach

  python tests/test_schedule_handsfree.py
"""

from __future__ import annotations

import os
import sys
import tempfile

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

import autopilot  # noqa: E402
import campaigns  # noqa: E402
import poster  # noqa: E402
import safety  # noqa: E402
import schedule  # noqa: E402
import server  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


schedule.ZONE[0] = ZoneInfo("Europe/Paris")          # tzdata on Windows (CI installs it)
autopilot.EXECUTOR = autopilot.InlineExecutor()
poster.INLINE[0] = True
poster.JITTER = 0
T = [schedule.local_to_epoch("2026-11-30T12:00")]    # a Monday, noon
poster.NOW[0] = T[0]
log = {"uploads": [], "yt": [], "checks": []}
studio_auto.available = lambda: True
studio_auto.check_page = lambda site, url, **k: log["checks"].append(site) or {"signed_in": True, "ok": True}
studio_auto.upload = lambda path, caption, press, url, step, check=lambda: None: log["uploads"].append((caption, press)) or {"posted": True, "pressed": True}
youtube_auto.upload_youtube = lambda path, title, desc, url, step, check=lambda: None, opts=None: log["yt"].append(title) or {"ready": True, "published": True}
clips = tempfile.mkdtemp(prefix="vc_clip_")
n = [0]


def render(title="Clip", auto=True, **kw):
    """A clip rendered, as queue_worker hands it to autopilot: in the queue, then render_done."""
    n[0] += 1
    path = os.path.join(clips, f"c{n[0]}.mp4")
    open(path, "wb").write(b"x" * 1000)
    it = dict({"id": f"h{n[0]}", "pid": "p", "clip_id": 1000 + n[0], "title": f"{title} {n[0]}", "post": f"{title} #fyp", "path": path,
               "status": "done", "start": 0.0, "end": 25.0, "platform": "tiktok", "created": n[0], "auto": auto, "thumb": "",
               "source_title": "Live", "history": [], "safety": {"level": "clean", "flags": []}}, **kw)
    with server.queue_lock:
        server.queue.append(it)
    autopilot.render_done(it)
    return it


def last(it, step="schedule_post"):
    return next((e for e in reversed(it.get("auto_log") or []) if e["step"] == step), None)


def run(minutes, step=60):
    for _ in range(int(minutes * 60 / step)):
        T[0] += step
        poster.NOW[0] = T[0]
        poster.tick(server)


schedule.save({"platforms": {"tiktok": {"on": True, "times": ["18:30", "21:00"], "per_day": 2, "gap_min": 120},
                             "shorts": {"on": True, "times": ["19:00"], "per_day": 1, "gap_min": 60}}})

# ---- off by default
check("off by default", schedule.load()["hands_free"] == "off")
a = render()
check("off: a hands-free clip isn't scheduled, and nothing is recorded", not a.get("sched") and last(a) is None, a.get("auto_log"))

# ---- on, but Clip Radar hasn't been allowed to post for you
schedule.save({"hands_free": "tiktok"})
b = render()
check("not agreed yet: not scheduled, and says why", not b.get("sched") and last(b)["outcome"] == "skipped"
      and "allowed to post" in last(b)["why"], last(b))

# ---- on: the next free times
schedule.save({"agreed": 1.0})
c = render("Clutch")
pc = (c.get("sched") or {}).get("tiktok")
check("on (TikTok): scheduled at the next free time, by hands-free", pc and pc["local"] == "2026-11-30T18:30" and pc["by"] == "hands_free", pc)
check("its record says when", last(c)["outcome"] == "ran" and "TikTok today 6:30 PM" in last(c)["why"], last(c))
check("only TikTok", "shorts" not in c["sched"])

# ---- more clips than free times: the next ones, in order, keeping the cap and the gap
more = [render("More") for _ in range(4)]
locs = [x["sched"]["tiktok"]["local"] for x in more]
check("more clips than free times: the next free times, in order",
      locs == ["2026-11-30T21:00", "2026-12-01T18:30", "2026-12-01T21:00", "2026-12-02T18:30"], locs)
days = {}
for x in [c] + more:
    days[x["sched"]["tiktok"]["local"][:10]] = days.get(x["sched"]["tiktok"]["local"][:10], 0) + 1
check("never more than the cap per day (2)", max(days.values()) <= 2, days)
v = poster.view(server)
check("the Schedule screen says how far ahead the posts reach", v["reach"].get("tiktok") == "2026-12-02T18:30", v["reach"])

# ---- both: each platform at its own next free time
schedule.save({"hands_free": "both"})
d = render("Both")
check("both: TikTok and Shorts, each at its own next free time",
      d["sched"]["tiktok"]["local"] == "2026-12-02T21:00" and d["sched"]["shorts"]["local"] == "2026-11-30T19:00",
      {k: x["local"] for k, x in d["sched"].items()})

# ---- never on its own
SLUR = {"severity": 3, "label": "Hate slur", "text": "xx", "source": "speech", "cat": "slur", "term": "xx", "start": 4.0, "end": 4.5}
held = render("Held", safety={"level": "high", "flags": [SLUR]})
check("the content check holds it: not scheduled, held with why", not held.get("sched") and last(held)["outcome"] == "held"
      and "Held for review: Hate slur" in last(held)["why"], last(held))
safety.save_config({"export_flagged": "block"})
MILD = {"severity": 1, "label": "Swearing", "text": "dang", "source": "speech", "cat": "swear", "term": "dang", "start": 2.0, "end": 2.2}
unrev = render("Unreviewed", safety={"level": "low", "status": "needs_review", "flags": [MILD]})
check("flags nobody has decided on (when they block export): held", not unrev.get("sched") and last(unrev)["outcome"] == "held"
      and "haven't reviewed" in last(unrev)["why"], last(unrev))
safety.save_config({"export_flagged": "allow"})
camp = campaigns.save({"name": "Kai clipping", "max_len": 20})
long_ = render("Too long", campaign={"id": camp["list"][-1]["id"], "name": "Kai clipping"})
check("outside its campaign's length: held", not long_.get("sched") and last(long_)["outcome"] == "held", last(long_))
mine = render("Mine", auto=False)
check("rendered by you: never scheduled on its own, held with why", not mine.get("sched") and last(mine)["outcome"] == "held"
      and "rendered it yourself" in last(mine)["why"], last(mine))
yt16 = render("Wide", platform="youtube")
check("the 16:9 YouTube edit: not a Short, not scheduled", not yt16.get("sched") and last(yt16)["outcome"] == "skipped", last(yt16))
v = poster.view(server)
heldv = {h["item"]: h for h in v["held"]}
check("the Schedule screen lists the clips held back, with why",
      all(x["id"] in heldv for x in (held, unrev, long_, mine)) and "Hate slur" in heldv[held["id"]]["why"], list(heldv))

# ---- it goes out like any scheduled post, with Post pressed for it only
run(6 * 60 + 40)                    # to 18:40
check("at its time: posted, with Post pressed", c["sched"]["tiktok"]["state"] == "posted" and log["uploads"][0] == ("Clutch #fyp", True), log)
check("Settings › TikTok's Press Post for me is still off", studio_auto.load_settings()["press_post"] is False)

# ---- the gate again before it posts: a flag reopened since
more[0]["safety"] = {"level": "high", "flags": [SLUR]}
n_up = len(log["uploads"])
run(2 * 60 + 30)                    # past 21:00
pm = more[0]["sched"]["tiktok"]
check("re-gate: a clip that would now be held goes to Needs you, not out",
      pm["state"] == "needs" and "Held for review" in pm["why"] and len(log["uploads"]) == n_up, (pm, log["uploads"][n_up:]))
check("and its record says so", last(more[0], "scheduled_post")["outcome"] == "held"
      and last(more[0], "scheduled_post")["event"] == "post_due", last(more[0], "scheduled_post"))
check("Shorts at 19:00 went out (both)", d["sched"]["shorts"]["state"] == "posted" and log["yt"], d["sched"]["shorts"])

# ---- Pause posting holds hands-free posts too
schedule.save({"paused": True})
run(24 * 60)
check("paused: nothing more goes out", len(log["uploads"]) == n_up and more[1]["sched"]["tiktok"]["state"] == "needs", more[1]["sched"]["tiktok"])
schedule.save({"paused": False})

# ---- after a restart: hands-free posts are still hands-free (and still re-gated)
it = more[3]
it["sched"]["tiktok"].update(state="scheduled", go=T[0] + 3 * 3600, slot=T[0] + 3 * 3600)
server.save_queue()
saved = [x for x in __import__("persist").restore_queue(__import__("persist").read_json(server.QUEUE_FILE)) if x["id"] == it["id"]]
check("a restart keeps by=hands_free", saved and saved[0]["sched"]["tiktok"]["by"] == "hands_free", saved)

# ---- a post you scheduled yourself isn't re-gated: your choice, as sending to Discord by hand isn't gated
schedule.save({"hands_free": "off"})
by_hand = render("By hand", safety={"level": "high", "flags": [SLUR]})
ph = poster.schedule_post(server, by_hand, "shorts", at=T[0] + 30 * 60, force=True)
ph["go"] = ph["slot"]
n_yt = len(log["yt"])
run(40)
check("a post you scheduled yourself isn't re-gated", ph["state"] == "posted" and len(log["yt"]) == n_yt + 1, ph)

# ---- turning it off again: nothing new scheduled
schedule.save({"hands_free": "off"})
e = render("After off")
check("off again: nothing scheduled", not e.get("sched"))

poster.NOW[0] = None
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
