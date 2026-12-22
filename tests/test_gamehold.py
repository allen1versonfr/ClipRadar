"""
Heavy work waits while a game is in front (src/gamehold.py), and goes on 60 s after it's closed, the strongest moment
first. No game and no Whisper needed: both are stood in for.

  python tests/test_gamehold.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import server  # noqa: E402
import engine  # noqa: E402
import gamehold  # noqa: E402
import gpu  # noqa: E402
import listening  # noqa: E402
import live_glue  # noqa: E402
import render_queue  # noqa: E402
import whisper  # noqa: E402

failures = []
up, front, clock = [False], ["game.exe"], [1000.0]
gpu.game_up = lambda max_age=5: up[0]
gamehold.front_program = lambda: front[0]
real_time = gamehold.time


class Clock:
    """time, with a clock the test moves; sleeping is real, and short."""
    monotonic = staticmethod(lambda: clock[0])
    sleep = staticmethod(lambda s: real_time.sleep(0.01))


gamehold.time = Clock


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def closed():
    """The game is closed, and the minute after it is over."""
    up[0] = False
    clock[0] += gamehold.AFTER + 1


# ---- when it holds
gamehold.mode[0] = "responsive"
check("nothing waits without a game", gamehold.why() == "")
up[0] = True
check("a game in front holds", gamehold.why() == "game")
up[0] = False
clock[0] += 59
check("still held 59 s after the game", gamehold.why() == "game")
clock[0] += 2
check("and on again after 60 s", gamehold.why() == "")
up[0], front[0] = True, "chrome.exe"
check("a full-screen video in a browser doesn't hold", gamehold.why() == "")
front[0] = ""
check("a program Windows won't name counts as a game", gamehold.why() == "game")
closed()
front[0] = "game.exe"
up[0] = True
gamehold.mode[0] = "fast"
check("Finish faster never holds", gamehold.why() == "")
up[0] = False
gamehold.mode[0] = "gaming"
check("Gaming mode holds without a game", gamehold.why() == "gaming")
gamehold.mode[0] = "responsive"

# ---- the queue's numbers
with server.queue_lock:
    server.queue[:] = [{"id": "a", "status": "queued"}, {"id": "b", "status": "rendering"}]
up[0] = True
s = render_queue.queue_summary()
check("the summary says one is held, and why", (s["active"], s["held"], s["why"]) == (2, 1, "game"), s)
closed()
s = render_queue.queue_summary()
check("and nothing once the game is closed", (s["held"], s["why"], s["titles"]) == (0, "", 0), s)
with server.queue_lock:
    server.queue[:] = []

# ---- Whisper's turn
lock, got = threading.Lock(), []


def hear(who):
    with whisper.turn(lock, "card", who):
        got.append(who)


up[0] = True
t = threading.Thread(target=hear, args=("the clips' titles",), daemon=True)
t.start()
t.join(0.4)
check("a title waits while a game is in front", t.is_alive() and not got, got)
hear("captions to finish hearing")
check("captions of a clip already rendering don't", got == ["captions to finish hearing"], got)
closed()
t.join(5)
check("the title is heard after the game", got[-1] == "the clips' titles" and not t.is_alive(), got)


def stop():
    raise engine.Cancelled()


up[0] = True
try:
    with whisper.turn(lock, "card", "the Deep scan", stop):
        stopped = False
except engine.Cancelled:
    stopped = True
check("Stop works while it waits", stopped and not lock.locked())

# ---- live moments: none lost, the strongest first
gate, order = live_glue.PriorityGate(1, hold=lambda: bool(gamehold.why())), []


def moment(prio):
    gate.acquire(prio)
    order.append(prio)
    gate.release()


ts = [threading.Thread(target=moment, args=(p,), daemon=True) for p in (40, 90, 65, 1000)]
for t in ts:
    t.start()
real_time.sleep(0.4)
check("moments found during a game all wait", gate.queued() == 4 and not order, (gate.queued(), order))
clock[0] += 3600
check("for as long as it's in front", gamehold.why() == "game" and not order)
closed()
for t in ts:
    t.join(10)
check("then the strongest goes first, and none is lost", order == [1000, 90, 65, 40], order)

# ---- what a job says, and the models let go
check("a job says what it waits for", listening.waiting_text(gamehold.SAYS["game"]) == "Waiting for the game to close…",
      listening.waiting_text(gamehold.SAYS["game"]))
check("another job's turn reads as before", listening.waiting_text("the Deep scan to finish hearing 0:00 to 0:05")
      == "Waiting for the Deep scan to finish hearing 0:00 to 0:05…")
whisper._whisper_cache["small"] = object()
gamehold.let_go()
check("a game starting lets an idle Whisper model go", not whisper._whisper_cache)
whisper._whisper_cache["small"] = object()
whisper._whisper_busy[0] = 1
gamehold.let_go()
check("but not one that's hearing something", bool(whisper._whisper_cache))
whisper._whisper_busy[0] = 0

# ---- 6.18.2: the YouTube check pulls music out with the eraser's model, so it waits too
import numpy as np  # noqa: E402
import songid  # noqa: E402
songid.GAP, songid._ask = 0.0, lambda sound: None
pulled, told, left = [], [], []
songid.pull_window = lambda x: pulled.append(1) or x * 0.5
sound = np.full((2, 24 * songid.SR), 0.5, dtype=np.float32)
up[0], before = True, gamehold.held[0]
t = threading.Thread(target=lambda: left.append(songid.still_heard(
    lambda a, n: sound[:, int(a * songid.SR):int((a + n) * songid.SR)], [(0.0, 24.0)], waiting=told.append)), daemon=True)
t.start()
for _ in range(100):
    if told:
        break
    real_time.sleep(0.05)
check("the YouTube check waits for a game, and says so", not pulled and told[:1] == [gamehold.SAYS["game"]], (pulled, told[:2]))
check("a wait is counted once, however long, so its step isn't used for estimates", gamehold.held[0] == before + 1)
closed()
t.join(10)
check("then it goes on, and stops saying it waits", bool(pulled) and left == [[]] and told[-1] == "", (pulled, left, told[-1:]))
gamehold.wait()
check("nothing to wait for isn't counted", gamehold.held[0] == before + 1)

# ---- 6.20.0: Make titles while I play
up[0], gamehold.titles_too[0] = True, True
check("titles go on during a game when you ask for it", gamehold.why("titles") == "" and not gamehold.wait(task="titles"))
check("and nothing else does", gamehold.why() == "game", gamehold.why())
check("nor in the queue's own count", live_glue.live_gate.hold() is False)
heard = []
t = threading.Thread(target=lambda: [heard.append("title") for _ in [0] if whisper.turn(threading.Lock(), "t", whisper.LOW_FIRST).__enter__() is None], daemon=True)
t.start()
t.join(5)
check("a title gets Whisper beside the game", heard == ["title"], heard)
gamehold.mode[0] = "gaming"
check("in Gaming mode too", gamehold.why("titles") == "" and gamehold.why() == "gaming")
gamehold.mode[0], gamehold.titles_too[0] = "responsive", False
check("off, titles wait again", gamehold.why("titles") == "game" and live_glue.live_gate.hold() is True)
import exports  # noqa: E402
check("off unless you turn it on, and only a real yes counts", exports.DEFAULTS["game_titles"] is False
      and exports.clean({"game_titles": True})["game_titles"] is True and exports.clean({"game_titles": "no"})["game_titles"] is False)
closed()

# ---- 6.20.0: a full export waits before it starts; one that only copies the picture, and a preview, don't
import types  # noqa: E402
import vodexport  # noqa: E402


class WentOn(Exception):
    pass


def went_on(*a):
    raise WentOn


steps, ended = [], []
fake = types.SimpleNamespace(job_logger=lambda j: print, job_check=lambda j: lambda: None, job_step=lambda j: steps.append,
                             job_progress=lambda j, lo, hi: lambda f: None)
kept = vodexport.engine.probe, vodexport.can_copy, vodexport.locations.temp_dir, vodexport.render_opts
vodexport.render_opts = lambda S, o, info: vodexport.engine.RenderOpts()
vodexport.engine.probe = lambda v: {"has_audio": False, "width": 1920, "height": 1080, "fps": 30.0, "duration": 60.0, "vcodec": "h264"}
vodexport.locations.temp_dir = went_on                       # the first thing it does after the wait


def export(copies, **k):
    vodexport.can_copy = lambda o, info: copies
    try:
        vodexport.render_range(fake, {"id": "j"}, {"video": "x.mp4", "workdir": "w"}, vodexport.clean_options({}, 60.0), 0.0, 60.0, "o.mp4", **k)
    except WentOn:
        ended.append(1)


up[0] = True
export(True, whole=True)
check("an export that copies the picture doesn't wait for a game", ended == [1] and not steps, (ended, steps))
export(False, whole=False)
check("nor does a preview", ended == [1, 1] and not steps, (ended, steps))
t = threading.Thread(target=export, args=(False,), kwargs={"whole": True, "part": True, "label": "Part 2 of 5: "}, daemon=True)
t.start()
for _ in range(100):
    if steps:
        break
    real_time.sleep(0.05)
check("a Segments stretch that's rendered waits, and says so", steps[:1] == ["Part 2 of 5: Waiting for the game to close"]
      and len(ended) == 2, (steps[:2], ended))
closed()
t.join(10)
check("and goes on once the game is closed", len(ended) == 3, ended)
vodexport.engine.probe, vodexport.can_copy, vodexport.locations.temp_dir, vodexport.render_opts = kept

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
