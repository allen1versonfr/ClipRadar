"""
What Clip Radar does on its own today, pinned before it moved into one place (issue 50, phase 1), and kept up to
date since. 6.0.0 removed hands-free clipping and campaigns, and their cases with them (cases 1 to 4, 6, 8 and 9
pinned a live moment rendering on its own, the campaign's Discord and deleting a hands-free render you skipped).

The real server module, in process: a live moment is handed to server.live_on_moment, titled by the real
start_listening (Whisper stubbed: fixed words), and a clip you render is rendered by the real queue_worker (the
render itself stubbed). Sounds and the cleanup sweep are stubbed too. Every stub writes to one list, so each case
checks the order things happen in as well as the flags the UI and the saved files read:

  5. a live moment: titled, not queued, the whole way's latency set when titled
  7. a render that fails: no sound, no cleanup
 10. Keep watching: a stream ending by itself starts the next session with the same settings; stopping it doesn't
 11. shutting down mid-render: no sound, no cleanup
 12. a clip the content check flags, rendered by you: rendered; the sound and the cleanup run; nothing is sent

Background threads (the titling job, the cleanup sweep) run inline here, so the order is the order the code starts
them in.

  python tests/test_autopilot_pin.py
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
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import autopilot  # noqa: E402
import cleanup  # noqa: E402
import engine  # noqa: E402
import analysis  # noqa: E402
import whisper  # noqa: E402
import framing  # noqa: E402
import safety  # noqa: E402
import server  # noqa: E402
import live_glue  # noqa: E402
import listening  # noqa: E402
import render_queue  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


EVENTS: list = []          # every side effect, in order


def names(kinds=None) -> list:
    return [e[0] for e in EVENTS if kinds is None or e[0] in kinds]


# ---------------------------------------------------------------- stubs

class InlineThread:
    """threading.Thread for server.py only: runs its target when started, so the order is fixed."""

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
server.threading = inline_threading     # Locks, Events and Timers stay real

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
RENDER = {"mode": "ok"}


def fake_render(it):
    EVENTS.append(("render", it.get("id")))
    if RENDER["mode"] == "fail":
        raise RuntimeError("FFmpeg exited with code 1")
    if RENDER["mode"] == "shutdown":
        server.SHUTTING_DOWN[0] = True             # the app is closing while this clip renders
        raise engine.Cancelled()
    path = os.path.join(OUT, f"{it['id']}.mp4")
    with open(path, "wb") as f:
        f.write(b"x" * 1000)
    it["path"], it["name"], it["folder"] = path, os.path.basename(path), OUT


render_queue._render_item = fake_render


class _StopWorker(Exception):
    pass


class OneRound:
    """queue_wake for one pass of queue_worker: it works through what's queued, then stops when it would wait."""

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


# ---------------------------------------------------------------- a live session, as live.LiveSession looks to the server

class FakeSession:
    def __init__(self, **extra):
        self.id = "s" + os.urandom(3).hex()
        self.title, self.channel, self.source = "kai (live)", "kai", "https://www.twitch.tv/kai"
        self.dir = tempfile.mkdtemp(prefix="vc_live_")
        self.seg_dir = os.path.join(self.dir, "segments")
        self.chat_delay, self.length, self.moments = 6.0, 0, []
        self.status, self.frequency, self.min_quality = "recording", "normal", 0
        self.extra = {"opts": {}, "model": "small", "language": "",
                      "keep_watching": False, "params": {"source": self.source}, "user_stopped": False, **extra}
        self.lat = {"title": [], "render": [], "total": []}
        self.last_lat: dict = {}
        self.logged: list = []
        self._finished = False
        server.live_sessions[self.id] = self

    def grades(self, ranks):
        return [77 for _ in ranks]

    def note_latency(self, stage, seconds):
        EVENTS.append(("note_latency", stage))
        self.lat[stage].append(seconds)

    def log(self, msg):
        EVENTS.append(("log", msg))
        self.logged.append(msg)


def moment(sess, number=1, manual=False, aired=True, words=WORDS):
    SAY["words"] = words
    video = os.path.join(sess.dir, f"moment_{number}.mp4")
    with open(video, "wb") as f:
        f.write(b"\0" * 100)
    clip = engine.Clip(id=0, start=10.0, end=40.0, peak=20.0, score=0.8, feat={"chat": 1.0, "loud": 0.5})
    m = {"video": video, "chat": [], "number": number, "manual": manual, "offset": 600.0, "clip": clip,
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
    server.queue.clear()
    RENDER["mode"] = "ok"
    safety.save_config(dict({"hold": True, "export_flagged": "ask", "custom": ["pineapple"]}, **cfg))


cleanup.save({"vods": True})

# 5. a live moment waits for you ------------------------------------------------------------------
reset()
sess = FakeSession()
mid, d = moment(sess)
check("5: titled", d.get("listened") is True and names(["whisper"]) == ["whisper"])
check("5: not queued", items_for(mid) == [] and not d.get("auto_queued") and not d.get("held"))
check("5: the whole way is timed when it's ready to look at", isinstance(d["lat"].get("total"), float)
      and isinstance(d["lat"].get("title"), float), d.get("lat"))
check("5: the session noted title, then total", [e[1] for e in EVENTS if e[0] == "note_latency"] == ["title", "total"], EVENTS)
check("5: and shows it as the last one", sess.last_lat.get("total") == d["lat"]["total"], sess.last_lat)
reset()
sess = FakeSession()
mid, d = moment(sess, aired=False)
check("5: no air time: no total", "total" not in d["lat"] and isinstance(d["lat"].get("title"), float), d.get("lat"))

# 7. a render that fails --------------------------------------------------------------------------
reset()
sess = FakeSession()
mid, d = moment(sess)
it = server.queue_add(mid, dict(d, rank=1), {})
EVENTS.clear()
RENDER["mode"] = "fail"
run_worker()
check("7: the item failed", it.get("status") == "error" and it.get("error"), (it.get("status"), it.get("error")))
check("7: no sound, no cleanup", names() == ["render"], EVENTS)

# 10. Keep watching -------------------------------------------------------------------------------
STARTED: list = []
_real_start = server.start_live_session


def fake_start(src, body):
    STARTED.append((src, dict(body)))
    return types.SimpleNamespace(id="next1")


live_glue.start_live_session = fake_start
try:
    reset()
    sess = FakeSession(keep_watching=True, opts={"layout": "full"}, model="medium", language="en",
                       params={"source": "https://www.twitch.tv/kai", "chat_weight": 70, "preset": "gaming"})
    sess.status = "ended"
    autopilot.session_ended(sess)       # was server._watch_for_next(sess), before issue 50 phase 5
    src, body = STARTED[0] if STARTED else ("", {})
    check("10: a stream that ends by itself: the next session starts", len(STARTED) == 1 and src == "https://www.twitch.tv/kai", STARTED)
    check("10: with the same settings, waiting for the stream to go live",
          body.get("chat_weight") == 70 and body.get("preset") == "gaming" and body.get("wait_for_live") is True
          and body.get("opts") == {"layout": "full"} and body.get("model") == "medium"
          and body.get("language") == "en" and body.get("frequency") == "normal" and body.get("min_quality") == 0, body)
    check("10: the session points at the next one and says so", sess.extra.get("next") == "next1"
          and ("log", "Waiting for the next stream.") in EVENTS, (sess.extra.get("next"), EVENTS))
    for label, change in (("stopped by you", {"user_stopped": True}), ("Keep watching turned off", {"keep_watching": False})):
        STARTED.clear()
        sess = FakeSession(keep_watching=True)
        sess.extra.update(change)
        sess.status = "ended"
        autopilot.session_ended(sess)
        check(f"10: {label}: no next session", STARTED == [] and "next" not in sess.extra, STARTED)
    for status in ("stopped", "error"):
        STARTED.clear()
        sess = FakeSession(keep_watching=True)
        sess.status = status
        autopilot.session_ended(sess)
        check(f"10: a session that {'was stopped' if status == 'stopped' else 'failed'}: no next session", STARTED == [], STARTED)
finally:
    live_glue.start_live_session = _real_start

# 11. shutting down mid-render --------------------------------------------------------------------
reset()
sess = FakeSession()
mid, d = moment(sess)
it = server.queue_add(mid, dict(d, rank=1), {})
EVENTS.clear()
RENDER["mode"] = "shutdown"
try:
    server.queue_worker(0)                       # it stops by itself: the app is closing
finally:
    server.SHUTTING_DOWN[0] = False
check("11: no sound, no cleanup", names() == ["render"], EVENTS)
check("11: the clip waits in the queue for next time", it.get("status") == "queued" and it in server.queue, it.get("status"))
check("11: the try is marked interrupted", [a.get("outcome") for a in it.get("history", [])] == ["interrupted"], it.get("history"))

# 12. a flagged clip you render yourself ----------------------------------------------------------
reset()
sess = FakeSession()
mid, d = moment(sess, words=RISKY)
check("12: the flag is high risk and nothing renders on its own", (d.get("safety") or {}).get("level") == "high"
      and items_for(mid) == [], d.get("safety"))
it = server.queue_add(mid, dict(d, rank=1), {})             # you render it yourself, from Review
EVENTS.clear()
run_worker()
check("12: rendered", it.get("status") == "done", it.get("status"))
check("12: the sound and the cleanup run, in order; nothing is sent", names(["sound", "cleanup"]) == ["sound", "cleanup"]
      and "discord" not in it, EVENTS)

server.queue.clear()
server.flush_saves()
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
