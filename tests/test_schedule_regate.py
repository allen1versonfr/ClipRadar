"""
6.0.0: nothing schedules a post on its own any more (hands-free clipping, which did, was removed). Posts it scheduled
before the update are still checked against the gate before they post; posts you schedule yourself aren't, as before.
On a fake clock with the uploads stubbed: nothing posts anywhere.

  - a render (even one marked as rendered on its own by an older version) schedules nothing and records nothing
  - an old schedule.json that had the hands-free setting loads without it
  - a post scheduled on its own before 6.0.0 (by="hands_free"): the gate again before it posts; a flag reopened since
    sends it to Needs you; a clean one goes out with Post pressed for it only; it survives a restart
  - a post you scheduled yourself isn't re-gated
  - the Schedule screen's view has no list of clips held back any more

  python tests/test_schedule_regate.py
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

import autopilot  # noqa: E402
import persist  # noqa: E402
import poster  # noqa: E402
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


def last(it, step):
    return next((e for e in reversed(it.get("auto_log") or []) if e["step"] == step), None)


def run(minutes, step=60):
    for _ in range(int(minutes * 60 / step)):
        T[0] += step
        poster.NOW[0] = T[0]
        poster.tick(server)
        end = time.time() + 20                  # the upload is a job of its own: the clock waits for it, as real minutes would
        while time.time() < end and any(j["status"] == "running" for j in list(server.jobs.values())):
            time.sleep(0.005)


# ---- an old schedule.json with the hands-free setting
with open(schedule._file(), "w", encoding="utf-8") as f:
    f.write('{"agreed": 1.0, "hands_free": "both", "platforms": {"tiktok": {"on": true, "times": ["18:30", "21:00"], '
            '"per_day": 2, "gap_min": 120}, "shorts": {"on": true, "times": ["19:00"], "per_day": 1, "gap_min": 60}}}')
rules = schedule.load()
check("an old schedule.json loads, without the hands-free setting", "hands_free" not in rules and rules["agreed"] == 1.0
      and rules["platforms"]["tiktok"]["times"] == ["18:30", "21:00"], rules)

# ---- a render schedules nothing on its own
a = render()
check("a clip marked as rendered on its own isn't scheduled, and nothing is recorded", not a.get("sched")
      and last(a, "schedule_post") is None, a.get("auto_log"))

# ---- a post scheduled on its own before 6.0.0
SLUR = {"severity": 3, "label": "Hate slur", "text": "xx", "source": "speech", "cat": "slur", "term": "xx", "start": 4.0, "end": 4.5}
old = render("Clutch")
po = poster.schedule_post(server, old, "tiktok", by="hands_free")
old2 = render("Later")
po2 = poster.schedule_post(server, old2, "tiktok", by="hands_free")
check("posts scheduled on their own before the update are kept as they were", po["by"] == "hands_free" and po["local"] == "2026-11-30T18:30"
      and po2["local"] == "2026-11-30T21:00", (po, po2))
run(6 * 60 + 40)                    # to 18:40
check("at its time: posted, with Post pressed", po["state"] == "posted" and log["uploads"][0] == ("Clutch #fyp", True), log)
check("Settings › TikTok's Press Post for me is still off", studio_auto.load_settings()["press_post"] is False)
old2["safety"] = {"level": "high", "flags": [SLUR]}
n_up = len(log["uploads"])
run(2 * 60 + 30)                    # past 21:00
check("the gate again: a clip that would now be held goes to Needs you, not out",
      po2["state"] == "needs" and "Held for review" in po2["why"] and len(log["uploads"]) == n_up, (po2, log["uploads"][n_up:]))
check("and its record says so", (last(old2, "scheduled_post") or {}).get("outcome") == "held"
      and last(old2, "scheduled_post")["event"] == "post_due", last(old2, "scheduled_post"))

# ---- after a restart: still checked
po2.update(state="scheduled", go=T[0] + 3 * 3600, slot=T[0] + 3 * 3600)
server.save_queue()
saved = [x for x in persist.restore_queue(persist.read_json(server.QUEUE_FILE)) if x["id"] == old2["id"]]
check("a restart keeps who scheduled it", saved and saved[0]["sched"]["tiktok"]["by"] == "hands_free", saved)

# ---- a post you scheduled yourself isn't re-gated
by_hand = render("By hand", safety={"level": "high", "flags": [SLUR]})
ph = poster.schedule_post(server, by_hand, "shorts", at=T[0] + 30 * 60, force=True)
ph["go"] = ph["slot"]
n_yt = len(log["yt"])
run(40)
check("a post you scheduled yourself isn't re-gated", ph["state"] == "posted" and len(log["yt"]) == n_yt + 1, ph)

v = poster.view(server)
check("the Schedule screen's view: no list of clips held back", "held" not in v and "reach" in v, list(v))

poster.NOW[0] = None
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
