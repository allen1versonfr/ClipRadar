"""
6.0.0 removes campaigns and hands-free clipping. These are the features that stay and run through the same code; each
is pinned here, written before the removal and passing before and after it (docs/plans/clip-intelligence-primary.md,
Phase 0). Scheduled posting has its own suites (test_poster, test_posting, test_schedule*), which also run before and
after.

  1. live detection and review: a moment found live is titled and checked, waits for you (nothing renders on its own),
     and the whole way is timed when it's ready to look at
  2. a clip you render yourself: the ready sound, then the cleanup, in that order; nothing leaves the PC
  3. Keep watching: a stream that ends by itself starts the next session with the same settings
  4. export when saved (autoexport.py): runs when a live session with it on ends, and not when it's off
  5. the content check (safety.py) and the gate: a high-risk flag holds a clip; a clean one passes
  6. a post Clip Radar scheduled on its own is checked against the gate again before it posts (poster.regate)
  7. go-live alerts: a Windows notification, a message in Clip Radar and one in Discord
  8. the automation steps that stay are registered, in order

  python tests/test_kept_features.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_FAKE_DISCORD"] = "1"
os.environ["CLIPRADAR_FAKE_NOTIFY"] = "1"
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import autoexport  # noqa: E402
import autopilot  # noqa: E402
import cleanup  # noqa: E402
import discordhook  # noqa: E402
import engine  # noqa: E402
import analysis  # noqa: E402
import whisper  # noqa: E402
import framing  # noqa: E402
import notify  # noqa: E402
import poster  # noqa: E402
import safety  # noqa: E402
import server  # noqa: E402
import live_glue  # noqa: E402
import listening  # noqa: E402
import render_queue  # noqa: E402
import targets  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


EVENTS: list = []


def names(kinds=None) -> list:
    return [e[0] for e in EVENTS if kinds is None or e[0] in kinds]


# ---------------------------------------------------------------- stubs (as tests/test_autopilot_pin.py)

class InlineThread:
    def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, daemon=None):
        self._target, self._args, self._kwargs = target, args, kwargs or {}
        self.daemon, self.name = daemon, name

    def start(self):
        if self._target:
            self._target(*self._args, **self._kwargs)

    def join(self, timeout=None):
        pass

    def is_alive(self):
        return False


class _Threading:
    def __getattr__(self, k):
        return getattr(threading, k)


inline_threading = _Threading()
inline_threading.Thread = InlineThread
server.threading = inline_threading

WORDS = ["that", "was", "the", "craziest", "play", "i", "have", "ever", "seen"]
RISKY = ["oh", "no", "pineapple", "that", "was", "wild", "chat"]
SAY = {"words": WORDS}


def fake_words(pr, a, b, model, lang, check=lambda: None, stats=None, task="captions", timer=None, waiting=None):
    EVENTS.append(("whisper", task))
    t = max(0.0, a + 8.5)
    return [{"start": round(t + i * 0.4, 2), "end": round(t + i * 0.4 + 0.35, 2), "word": w} for i, w in enumerate(SAY["words"])]


listening.ensure_words = fake_words
whisper.whisper_available = lambda: True
engine.probe = lambda path: {"duration": 60.0, "has_audio": True, "fps": 30.0, "width": 1920, "height": 1080}
analysis.make_thumb = lambda *a, **k: None
framing.available = lambda: False
render_queue.play_sound = lambda event, it: EVENTS.append(("sound", event))
cleanup.sweep = lambda *a, **k: EVENTS.append(("cleanup",))

OUT = tempfile.mkdtemp(prefix="vc_out_")


def fake_render(it):
    EVENTS.append(("render", it.get("id")))
    path = os.path.join(OUT, f"{it['id']}.mp4")
    with open(path, "wb") as f:
        f.write(b"x" * 1000)
    it["path"], it["name"], it["folder"] = path, os.path.basename(path), OUT


render_queue._render_item = fake_render


class _StopWorker(Exception):
    pass


class OneRound:
    def __init__(self):
        self.waits = 0

    def wait(self, timeout=None):
        self.waits += 1
        if self.waits > 1:
            raise _StopWorker()
        return True

    def set(self):
        pass

    def clear(self):
        pass

    def is_set(self):
        return False


def run_worker():
    real = server.queue_wake
    server.queue_wake = OneRound()
    try:
        server.queue_worker(0)
    except _StopWorker:
        pass
    finally:
        server.queue_wake = real


class FakeSession:
    """A live session as the server sees it. Its settings carry no hands-free switch: what a session has from 6.0.0."""

    def __init__(self, **extra):
        self.id = "s" + os.urandom(3).hex()
        self.title, self.channel, self.source = "kai (live)", "kai", "https://www.twitch.tv/kai"
        self.dir = tempfile.mkdtemp(prefix="vc_live_")
        self.seg_dir = os.path.join(self.dir, "segments")
        self.chat_delay, self.length, self.moments = 6.0, 0, []
        self.status, self.frequency, self.min_quality = "recording", "normal", 0
        self.extra = {"opts": {}, "model": "small", "language": "", "keep_watching": False,
                      "params": {"source": self.source}, "user_stopped": False, **extra}
        self.lat = {"title": [], "render": [], "total": []}
        self.last_lat: dict = {}
        self.logged: list = []
        server.live_sessions[self.id] = self

    def grades(self, ranks):
        return [77 for _ in ranks]

    def note_latency(self, stage, seconds):
        EVENTS.append(("note_latency", stage))
        self.lat[stage].append(seconds)

    def log(self, msg):
        EVENTS.append(("log", msg))
        self.logged.append(msg)


def moment(sess, number=1, words=WORDS, aired=True):
    SAY["words"] = words
    video = os.path.join(sess.dir, f"moment_{number}.mp4")
    with open(video, "wb") as f:
        f.write(b"\0" * 100)
    clip = engine.Clip(id=0, start=10.0, end=40.0, peak=20.0, score=0.8, feat={"chat": 1.0, "loud": 0.5})
    m = {"video": video, "chat": [], "number": number, "manual": False, "offset": 600.0, "clip": clip,
         "analysis": types.SimpleNamespace(duration=60.0), "lat": {"cut": 4.0},
         "aired": time.time() - 30 if aired else None}
    before = set(server.projects)
    server.live_on_moment(sess, m)
    mid = next(p for p in server.projects if p not in before)
    return mid, server.projects[mid]["clips"][0]


def items_for(mid) -> list:
    return [x for x in server.queue if x.get("pid") == mid]


def reset(**cfg):
    EVENTS.clear()
    discordhook.SENT.clear()
    server.queue.clear()
    safety.save_config(dict({"hold": True, "export_flagged": "ask", "custom": ["pineapple"]}, **cfg))


cleanup.save({"vods": True})

# 1. live detection and review ------------------------------------------------------------------------
reset()
sess = FakeSession()
mid, d = moment(sess)
check("1: a live moment is titled from what was said", d.get("listened") is True and names(["whisper"]) == ["whisper"], EVENTS)
check("1: and checked: a clean clip has no flags", (d.get("safety") or {}).get("level") == "clean", d.get("safety"))
check("1: it waits for you in Review: nothing queued, nothing held", items_for(mid) == [] and not d.get("held")
      and not d.get("auto_queued"), (items_for(mid), d.get("held")))
check("1: the whole way is timed when it's ready to look at", isinstance(d["lat"].get("total"), float)
      and isinstance(d["lat"].get("title"), float) and d["lat"].get("cut") == 4.0, d.get("lat"))
check("1: the session noted title, then total", [e[1] for e in EVENTS if e[0] == "note_latency"] == ["title", "total"], EVENTS)
check("1: and shows it as the last one", sess.last_lat.get("total") == d["lat"]["total"], sess.last_lat)
reset()
sess = FakeSession()
mid, d = moment(sess, words=RISKY)
check("1: a risky moment is flagged for you to look at, and still waits in Review",
      (d.get("safety") or {}).get("level") == "high" and items_for(mid) == [] and not d.get("auto_queued"), d.get("safety"))
reset()
sess = FakeSession()
mid, d = moment(sess, aired=False)
check("1: no air time: no total", "total" not in d["lat"] and isinstance(d["lat"].get("title"), float), d.get("lat"))

# 2. a clip you render yourself ----------------------------------------------------------------------
reset()
sess = FakeSession()
mid, d = moment(sess)
it = server.queue_add(mid, dict(d, rank=1), {})
EVENTS.clear()
run_worker()
check("2: rendered", it.get("status") == "done" and os.path.isfile(it.get("path", "")), it.get("status"))
check("2: then the ready sound and the cleanup, in that order", names(["render", "sound", "cleanup"]) == ["render", "sound", "cleanup"],
      EVENTS)
check("2: nothing leaves the PC", not discordhook.SENT and "discord" not in it, discordhook.SENT)
check("2: it's yours: not marked as rendered on its own", not it.get("auto"), it.get("auto"))
check("2: the moment's key, as learning knows it", it.get("learn_key") == f"{server.projects[mid].get('live') or server.projects[mid].get('source', '')}|{int(d.get('at', d.get('peak', 0)))}",
      it.get("learn_key"))

# 3. Keep watching ------------------------------------------------------------------------------------
STARTED: list = []
_real_start = live_glue.start_live_session


def fake_start(src, body):
    STARTED.append((src, dict(body)))
    return types.SimpleNamespace(id="next1")


live_glue.start_live_session = fake_start
try:
    reset()
    sess = FakeSession(keep_watching=True, opts={"layout": "full"}, model="medium", language="en",
                       params={"source": "https://www.twitch.tv/kai", "chat_weight": 70, "preset": "gaming"})
    sess.status = "ended"
    autopilot.session_ended(sess)
    src, body = STARTED[0] if STARTED else ("", {})
    check("3: a stream that ends by itself: the next session starts", len(STARTED) == 1 and src == "https://www.twitch.tv/kai", STARTED)
    check("3: with the same settings, waiting for the stream to go live",
          body.get("chat_weight") == 70 and body.get("preset") == "gaming" and body.get("wait_for_live") is True
          and body.get("opts") == {"layout": "full"} and body.get("model") == "medium" and body.get("language") == "en"
          and body.get("frequency") == "normal" and body.get("min_quality") == 0, body)
    check("3: and it doesn't render on its own", not body.get("hands_free") and not body.get("auto_render"), body)
    for label, change in (("stopped by you", {"user_stopped": True}), ("Keep watching turned off", {"keep_watching": False})):
        STARTED.clear()
        sess = FakeSession(keep_watching=True)
        sess.extra.update(change)
        sess.status = "ended"
        autopilot.session_ended(sess)
        check(f"3: {label}: no next session", STARTED == [] and "next" not in sess.extra, STARTED)
finally:
    live_glue.start_live_session = _real_start

# 4. export when saved --------------------------------------------------------------------------------
RAN: list = []
_real_from = autoexport.from_session
autoexport.from_session = lambda S, s: (RAN.append(s.id), ("ran", ""))[1]
try:
    reset()
    sess = FakeSession(auto_export={"on": True})
    sess.status = "ended"
    autopilot.session_ended(sess)
    check("4: on: the saved stream is exported when the session ends", RAN == [sess.id], RAN)
    RAN.clear()
    sess = FakeSession(auto_export={"on": False})
    sess.status = "ended"
    autopilot.session_ended(sess)
    check("4: off: nothing", RAN == [], RAN)
finally:
    autoexport.from_session = _real_from

# 5. the content check and the gate --------------------------------------------------------------------
reset()
risky = {"start": 0.0, "end": 20.0, "safety": {"level": "high", "status": "needs_review",
                                                "flags": [{"severity": 3, "label": "Your blocked word", "text": "pineapple"}]}}
hold = autopilot.gate(risky)
check("5: a high-risk flag holds a clip, saying which", hold is not None and hold.rule == "content_check"
      and hold.why == "Held for review: Your blocked word (pineapple)", hold)
check("5: a clean clip passes", autopilot.gate({"start": 0.0, "end": 20.0, "safety": {"level": "clean", "flags": []}}) is None)
reset(hold=False, export_flagged="block")
check("5: unreviewed flags block it when Settings says so", (autopilot.gate(risky) or autopilot.Hold("", "")).rule == "unreviewed",
      autopilot.gate(risky))
reset()
scanned = safety.scan([{"start": 1.0, "end": 1.4, "word": "pineapple"}, {"start": 1.5, "end": 1.8, "word": "chat"}])
check("5: the content check finds your blocked word, high risk", scanned.get("level") == "high"
      and any(f.get("text") == "pineapple" for f in scanned.get("flags", [])), scanned)

# 6. a post scheduled on its own is checked again before it posts --------------------------------------
NEEDS: list = []
_real_needs = poster._needs
poster._needs = lambda S, it, plat, p, why: NEEDS.append(why)
try:
    reset()
    it_ = {"id": "q1", "start": 0.0, "end": 20.0, "title": "t", "safety": scanned}
    held = poster.regate(server, it_, "tiktok", {"id": "p1"})
    check("6: a held clip goes to Needs you instead of out", held is True and NEEDS and "pineapple" in NEEDS[0], NEEDS)
    NEEDS.clear()
    it_["safety"] = safety.scan([{"start": 1.0, "end": 1.4, "word": "chat"}])
    check("6: a clean one goes ahead", poster.regate(server, it_, "tiktok", {"id": "p1"}) is False and not NEEDS, NEEDS)
finally:
    poster._needs = _real_needs

# 7. go-live alerts -----------------------------------------------------------------------------------
HOOK = "https://discord.com/api/webhooks/123456789012/" + "a" * 68
notify.SENT.clear()
discordhook.SENT.clear()
targets.recent.clear()
out = targets.alert({"id": "t1", "name": "kai", "platform": "twitch", "source": "https://www.twitch.tv/kai"}, "900",
                    {"desktop": True, "app": True, "discord": HOOK})
for _ in range(50):
    if discordhook.SENT:
        break
    time.sleep(0.05)
check("7: a Windows notification", any(x[0] == "kai is live" for x in notify.SENT), notify.SENT)
check("7: a message in Clip Radar", any(x["name"] == "kai" for x in targets.recent), targets.recent)
check("7: and in Discord, with the stream's link", any("twitch.tv/kai" in str(x) for x in discordhook.SENT) and out.get("discord") is True,
      discordhook.SENT)

# 8. the steps that stay -------------------------------------------------------------------------------
registered = [s.name for s in autopilot._steps] if hasattr(autopilot, "_steps") else []
kept = ["title_moment", "latency_title", "ready_sound", "cleanup_vods", "keep_watching", "auto_export", "auto_export_start",
        "cleanup_start", "views_start"]
check("8: every kept step is registered, in this order", [n for n in registered if n in kept] == kept, registered)

server.queue.clear()
server.flush_saves()
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
