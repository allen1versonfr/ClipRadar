"""
Cancel stops things within seconds (5.24.0). Each place that used to run on after Cancel is started here with a slow stand-in
(a tool that sleeps, a Whisper whose sentences come slowly, a model run that takes a long time, a 6-hour VOD's frames),
cancelled, and has to end as cancelled within a couple of seconds, with no tool left running.

  python tests/test_cancel.py
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)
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

import numpy as np  # noqa: E402
import engine  # noqa: E402
import procjob  # noqa: E402
import whisper  # noqa: E402
import server  # noqa: E402
import listening  # noqa: E402
import vodexport  # noqa: E402
import segscan  # noqa: E402
import songerase  # noqa: E402
import voicekeep  # noqa: E402
import render_queue  # noqa: E402
import acquire  # noqa: E402
import cdp  # noqa: E402
import autoexport  # noqa: E402

failures = []
FAST = limit(2.5)   # seconds: "within about 2 seconds of Cancel", with a little room for a slow CI machine


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


TMP = tempfile.mkdtemp(prefix="vc_cancel_")
SLEEPER = os.path.join(TMP, "slow_tool.py")
with open(SLEEPER, "w", encoding="utf-8") as f:
    # a stand-in for FFmpeg / yt-dlp: says its pid, starts a child of its own (as yt-dlp starts FFmpeg), then sleeps
    f.write("import os, subprocess, sys, time\n"
            "pids = [os.getpid()]\n"
            "if len(sys.argv) > 3:\n"
            "    pids.append(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']).pid)\n"
            "open(sys.argv[1], 'w').write(' '.join(map(str, pids)))\n"
            "time.sleep(float(sys.argv[2]))\n")


def slow_tool(seconds: float = 60.0, child: bool = False):
    pidfile = os.path.join(TMP, f"pid_{time.monotonic_ns()}")
    return [sys.executable, SLEEPER, pidfile, str(seconds)] + (["child"] if child else []), pidfile


def pids_of(pidfile: str, wait: float = 5.0) -> list:
    end = time.time() + wait
    while time.time() < end:
        try:
            with open(pidfile) as fh:
                txt = fh.read().strip()
            if txt:
                return [int(x) for x in txt.split()]
        except OSError:
            pass
        time.sleep(0.05)
    return []


def alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().split()[2] != "Z"         # a zombie has ended
    except OSError:
        return False


def gone(pids: list, wait: float = 3.0) -> bool:
    end = time.time() + wait
    while time.time() < end:
        if not any(alive(p) for p in pids):
            return True
        time.sleep(0.05)
    return False


def job_running(fn, kind="test"):
    job = server.new_job(kind)
    server.run_job(job, lambda: fn(job))
    return job


def wait_status(job, statuses=("cancelled", "done", "error"), timeout=10.0) -> float:
    t0 = time.time()
    while job["status"] not in statuses and time.time() - t0 < timeout:
        time.sleep(0.02)
    return time.time() - t0


def cancel_and_time(job) -> float:
    t0 = time.time()
    server.cancel_job(job)
    wait_status(job)
    return time.time() - t0


# ---------------------------------------------------------------- 1. a tool run to the end (subprocess.run) ends at once

cmd, pidfile = slow_tool(60, child=True)
job = job_running(lambda j: engine.run(cmd))
pids = pids_of(pidfile)
check("the stand-in tool started (and a child of its own)", len(pids) == 2, pids)
took = cancel_and_time(job)
check("a tool run with engine.run: Cancel ends the job as cancelled at once", job["status"] == "cancelled" and took < FAST,
      (job["status"], round(took, 2), job.get("error")))
check("... and the tool is gone", gone(pids[:1]), pids)
if os.name == "nt":
    check("... and what it started itself (yt-dlp's FFmpeg)", gone(pids[1:]), pids)

# procjob.run outside a job is subprocess.run as before
r = procjob.run([sys.executable, "-c", "print('hi')"], capture_output=True, text=True)
check("procjob.run outside a job runs the tool to the end", r.returncode == 0 and r.stdout.strip() == "hi", r)
r = procjob.run([sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read().upper())"], input="abc",
                capture_output=True, text=True)
check("procjob.run passes input", r.stdout == "ABC", r.stdout)
try:
    procjob.run(slow_tool(30)[0], timeout=0.5)
    check("procjob.run's timeout", False)
except subprocess.TimeoutExpired:
    check("procjob.run's timeout", True)

# a tool started after Cancel doesn't get to run
cmd, pidfile = slow_tool(60)
st = {"cancel": True}
with procjob.scope("late", lambda: st["cancel"]):
    t0 = time.time()
    try:
        procjob.run(cmd)
        outcome = "ran"
    except engine.Cancelled:
        outcome = "cancelled"
check("a tool started after Cancel is ended at once", outcome == "cancelled" and time.time() - t0 < FAST, (outcome, time.time() - t0))

# a tool started with Popen + adopt (the way every long one is) ends at once too, even if nothing reads it
cmd, pidfile = slow_tool(60)


def popen_job(j):
    p = subprocess.Popen(cmd)
    procjob.adopt(p)
    p.wait()                    # waits on the tool without ever looking at Cancel
    server.job_check(j)()


job = job_running(popen_job)
pids = pids_of(pidfile)
took = cancel_and_time(job)
check("a tool started with Popen and adopt(): Cancel ends it, and the job", job["status"] == "cancelled" and took < FAST and gone(pids),
      (job["status"], round(took, 2)))

# a tool that fails because Cancel killed it reads as cancelled, not as an error ("FFmpeg failed")
cmd, pidfile = slow_tool(60)


def fails_after(j):
    try:
        engine.run(cmd, check=lambda: None)      # its own check never says cancelled
    except RuntimeError:
        raise RuntimeError("ffmpeg failed: killed")


job = job_running(fails_after)
pids_of(pidfile)
cancel_and_time(job)
check("a tool ended by Cancel that then 'fails' still ends the job as cancelled, not an error", job["status"] == "cancelled",
      (job["status"], job.get("error")))

# ---------------------------------------------------------------- 2. the step says what it's finishing when it can't stop at once

server.CANCEL_SLOW = 0.3
stuck = threading.Event()


def uncancellable(j):
    server.job_step(j)("Erasing the song at 1:02:03")
    stuck.wait(3.0)             # one run of a model: nothing looks at Cancel
    server.job_check(j)()


job = job_running(uncancellable)
time.sleep(0.1)
server.cancel_job(job)
check("Cancel says Cancelling straight away", job["step"] == "Cancelling" and job["cancelling"] is True, job["step"])
check("the job's public fields say it's cancelling", server.job_public(job).get("cancelling") is True)
server.job_step(job)("Next step")       # the job moving on doesn't hide that it's cancelling
check("a step said after Cancel doesn't replace Cancelling", job["step"] == "Cancelling", job["step"])
time.sleep(0.6)
check("still going: it says what it's finishing", job["step"].startswith("Cancelling — finishing the current step")
      and "Next step" in job["step"], job["step"])
stuck.set()
wait_status(job)
check("and ends as cancelled, no longer cancelling", job["status"] == "cancelled" and job["cancelling"] is False, job)
server.CANCEL_SLOW = 2.0

# 5.29.1: a step that never ends on its own: Cancel stops waiting for it, the job ends as cancelled, and what the step
# gives back later is thrown away
server.CANCEL_GIVEUP = 0.8
forever = threading.Event()


def never_looks(j):
    forever.wait(10.0)
    return {"late": True}


job = job_running(never_looks)
time.sleep(0.1)
server.cancel_job(job)
took = wait_status(job, timeout=5.0)
check("a step that never stops: the job ends as cancelled anyway, soon after", job["status"] == "cancelled"
      and job["cancelling"] is False and took < 2.0, (job["status"], took))
check("... and its thread is still finishing, so Resume waits for it", server.job_thread_alive(job))
forever.set()
job["_thread"].join(3)
check("... and what it finished later is thrown away (it stays cancelled)", job["status"] == "cancelled"
      and job.get("result") is None, job)
check("a job that ended says when", isinstance(job.get("ended"), float))
server.CANCEL_GIVEUP = 20.0

# the same for a render: cancelled, it leaves Exports even if its step never stops
render_queue.RENDER_CANCEL_GIVEUP = 0.5
it = {"id": "rq1", "status": "rendering", "title": "x"}
with server.queue_lock:
    server.queue.append(it)
render_queue.cancel_item(it)
time.sleep(1.0)
with server.queue_lock:
    left = it in server.queue
check("a render whose step never stops leaves Exports after Cancel anyway", not left and it.get("detached") is True, it)
render_queue.RENDER_CANCEL_GIVEUP = 20.0

# ---------------------------------------------------------------- 3. jobs that aren't running: paused ones, and a job gone

job = server.new_job("analyze")
job.update(status="paused", step="Paused")
server.cancel_job(job)
check("Cancel on a paused job ends it as cancelled", job["status"] == "cancelled", job["status"])
job = server.new_job("x")
job["status"] = "done"
check("Cancel on a finished job does nothing", server.cancel_job(job) is False and job["status"] == "done")

# waiting for a turn: the download slot, another export's model, the upload before it
lock = threading.Lock()
lock.acquire()
said = []
job = job_running(lambda j: procjob.acquire(lock, server.job_check(j), lambda w: said.append(w)))
time.sleep(0.8)
took = cancel_and_time(job)
check("a job waiting for its turn (a lock) ends as cancelled at once", job["status"] == "cancelled" and took < 1.5, (job["status"], took))
check("... and said it was waiting", said == [True], said)
lock.release()

# ---------------------------------------------------------------- 4. Whisper on the processor stops at once


class SlowSeg:
    def __init__(self, end):
        self.end, self.text, self.no_speech_prob, self.avg_logprob = end, "hello there", 0.0, 0.0
        self.words = [types.SimpleNamespace(start=end - 1, end=end - 0.5, word=" hello")]


heard_segments = []


class SlowModel:
    """faster-whisper's model: segments come out of a generator, one sentence every 1.5 s (the processor)."""

    def transcribe(self, audio, **kw):
        def gen():
            for k in range(200):
                time.sleep(1.5)
                heard_segments.append(k)
                yield SlowSeg(k * 3.0 + 3.0)
        return gen(), None


whisper._load_whisper = lambda size, log: SlowModel()
audio = np.zeros(16000 * 600, dtype=np.float32)          # a whole 10-minute stretch
pick = {"engine": "cpu", "task": "scan"}
job = job_running(lambda j: whisper.transcribe(audio, "small", "en", lambda m: None, pick=pick, check=server.job_check(j)))
time.sleep(2.0)
took = cancel_and_time(job)
check("Whisper on the processor: Cancel ends the job as cancelled within a second or two", job["status"] == "cancelled" and took < 1.0,
      (job["status"], round(took, 2)))
time.sleep(2.0)
n = len(heard_segments)
time.sleep(2.0)
check("... and Whisper itself stops at its next sentence (not the whole stretch)", len(heard_segments) == n and n < 6, (n, len(heard_segments)))
check("... and lets go of the model", whisper._whisper_lock.acquire(timeout=1.0))
whisper._whisper_lock.release()
check("... and isn't counted as busy (so the model can be let go later)", whisper._whisper_busy[0] == 0, whisper._whisper_busy)

# the segments loop looks at Cancel itself (whatever runs _hear)
calls = {"n": 0}


def stop_at_3():
    calls["n"] += 1
    if calls["n"] >= 3:
        raise engine.Cancelled()


heard_segments.clear()
whisper._load_whisper = lambda size, log: types.SimpleNamespace(transcribe=lambda a, **kw: (iter([SlowSeg(3.0 * k + 3) for k in range(50)]), None))
try:
    whisper._hear(whisper._load_whisper("x", None), audio, "en", "", lambda f: None, False, stop_at_3)
    check("_hear looks at Cancel at each sentence", False)
except engine.Cancelled:
    check("_hear looks at Cancel at each sentence", calls["n"] == 3, calls)

# waiting for Whisper while something else has it
whisper._load_whisper = lambda size, log: SlowModel()
whisper._whisper_lock.acquire()
job = job_running(lambda j: whisper.transcribe(audio, "small", "en", lambda m: None, pick=pick, check=server.job_check(j)))
time.sleep(1.0)
took = cancel_and_time(job)
whisper._whisper_lock.release()
check("waiting for Whisper (a render has it): Cancel ends the job at once", job["status"] == "cancelled" and took < 1.0, (job["status"], took))
time.sleep(0.5)
check("... and the wait doesn't take the model afterwards", whisper._whisper_lock.acquire(timeout=1.0))
whisper._whisper_lock.release()

# ---------------------------------------------------------------- 5. listening: waiting for the transcript, and the bar moving


def project(duration: float) -> dict:
    return {"info": {"has_audio": True, "duration": duration}, "analysis": types.SimpleNamespace(duration=duration),
            "tx_lock": threading.Lock(), "video": os.path.join(TMP, "x.mp4"), "clips": [], "workdir": tempfile.mkdtemp()}


listening._vocab = lambda pr: ""
listening._save_transcripts = lambda pr: None
real_extract, real_transcribe = whisper.extract_audio, whisper.transcribe
whisper.extract_audio = lambda video, start, length: np.zeros(int(16000 * min(length, 2)), dtype=np.float32)
pr = project(3600.0)
pr["tx_lock"].acquire()             # a caption being saved, a render's captions being merged
job = job_running(lambda j: listening.ensure_words(pr, 0, 600, "small", "en", server.job_check(j)))
time.sleep(0.8)
took = cancel_and_time(job)
pr["tx_lock"].release()
check("waiting for the transcript (another listening has it): Cancel ends the job at once", job["status"] == "cancelled" and took < 1.0,
      (job["status"], took))

moves = []


def fake_transcribe(a, model, lang, log, prompt="", progress=None, check=None, **kw):
    for k in range(1, 5):
        if progress:
            progress(k / 4)
        time.sleep(0.05)
    return [{"start": 1.0, "end": 1.5, "word": "hi"}]


whisper.transcribe = fake_transcribe
pr = project(1300.0)
vodexport.hear_all(server, pr, "small", "en", 0.0, 1300.0, lambda f: moves.append(round(f, 3)), lambda: None, lambda s: None)
inside = [m for m in moves if m not in (1 / 3, 2 / 3, 1.0) and 0 < m < 1]
check("Suggest segments' listening: the bar moves while a stretch is heard, not only between stretches",
      len(inside) >= 6 and moves == sorted(moves), moves)

# a whole Suggest segments listening pass, cancelled in its second stretch
whisper.transcribe = lambda a, *x, check=None, **k: (time.sleep(0.3), check and check(), [])[2]
pr = project(6 * 3600.0)
job = job_running(lambda j: vodexport.hear_all(server, pr, "small", "en", 0.0, 6 * 3600.0, server.job_progress(j, 0, 1),
                                               server.job_check(j), server.job_step(j), "the topics"))
time.sleep(0.5)
took = cancel_and_time(job)
check("Suggest segments' listening (hear_all): Cancel ends it at once", job["status"] == "cancelled" and took < FAST, (job["status"], took))
whisper.extract_audio, whisper.transcribe = real_extract, real_transcribe

# ---------------------------------------------------------------- 6. Suggest segments after listening: a 6-hour VOD's picture

rng = np.random.default_rng(1)
n = int(6 * 3600 / segscan.STEP)
x = rng.normal(size=(n, 24)).astype(np.float32)
job = job_running(lambda j: segscan.novelty(x, segscan.LONG, np.arange(n)))
time.sleep(0.5)
took = cancel_and_time(job)
check("segscan's loops over a 6-hour VOD look at the job's Cancel (no check passed in)", job["status"] == "cancelled" and took < FAST,
      (job["status"], took))
job = job_running(lambda j: segscan.switch(x, np.arange(n), check=server.job_check(j)))
time.sleep(0.5)
took = cancel_and_time(job)
check("segscan.switch with a check passed in: Cancel ends it at once", job["status"] == "cancelled" and took < FAST, (job["status"], took))

# the whole step, as Suggest segments runs it: picture read before, no sound, a long VOD
import segfind  # noqa: E402

frames = rng.integers(0, 255, size=(n, segscan.H, segscan.W, 3), dtype=np.uint8)
pr = project(6 * 3600.0)
pr["info"]["has_audio"] = False
segscan.frames_for = lambda pr, sig, progress=None, check=None, log=None: frames
job = job_running(lambda j: vodexport.find_segments(server, j, pr, {}), "segfind")
# 5.33.0: cancelled as soon as it's working out the parts, not after 1.5 s: it got quicker, and on CI it was done by then
end = time.time() + 30
while job["status"] == "running" and job.get("step") != "Finding where each part starts and ends" and time.time() < end:
    time.sleep(0.01)
took = cancel_and_time(job)
check("Suggest segments on a 6-hour VOD, cancelled while it works out the parts: cancelled at once", job["status"] == "cancelled" and took < FAST,
      (job["status"], round(took, 2), job.get("error")))

# the depth loop and topic changes on hours of words
words = [{"start": float(t), "end": float(t) + 0.3, "word": f"w{t % 997}"} for t in range(0, 6 * 3600, 1)]
job = job_running(lambda j: segfind.topic_shifts(words * 3, 18 * 3600.0))
time.sleep(0.3)
took = cancel_and_time(job)
check("segfind's topic changes over hours of words: Cancel ends it at once", job["status"] in ("cancelled", "done") and took < FAST,
      (job["status"], took))

# reading the picture: FFmpeg ended by Cancel isn't read again "without keyframes"
reads = []
real_popen = subprocess.Popen


class FakeRead:
    """FFmpeg giving a frame every 0.2 s."""

    def __init__(self, *a, **k):
        reads.append(a[0])
        self.killed = False
        self.returncode = None
        frame = b"\0" * (segscan.W * segscan.H * 3)
        outer = self

        class Out:
            def read(self, n):
                time.sleep(0.2)
                return b"" if outer.killed else frame
        self.stdout = Out()

    def kill(self):
        self.killed = True
        self.returncode = -9

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode


segscan.subprocess = types.SimpleNamespace(Popen=FakeRead, PIPE=-1, DEVNULL=-3)
real_ffmpeg, engine.ffmpeg = engine.ffmpeg, lambda: "ffmpeg"      # the CI machine has none; FakeRead stands in for it
job = job_running(lambda j: segscan.read("x.mp4", 6 * 3600.0, check=server.job_check(j)))
time.sleep(0.7)
took = cancel_and_time(job)
check("reading the picture: Cancel stops it at the next frame", job["status"] == "cancelled" and took < 1.0, (job["status"], took))
check("... and doesn't start reading it all again", len(reads) == 1, len(reads))
segscan.subprocess, engine.ffmpeg = subprocess, real_ffmpeg

# ---------------------------------------------------------------- 7. the song eraser and the music remover


class SlowSession:
    def __init__(self, seconds):
        self.seconds, self.runs, self.active, self.most = seconds, 0, 0, 0
        self.lock = threading.Lock()

    def run(self, _outs, feeds):
        with self.lock:
            self.active += 1
            self.most = max(self.most, self.active)
        time.sleep(self.seconds)
        with self.lock:
            self.active -= 1
            self.runs += 1
        return [np.zeros((1, 6, 4, 4), np.float32)]


sess = SlowSession(3.0)
model = songerase._Model(sess, "cpu")
job = job_running(lambda j: model.run(np.zeros((1, 2, 4, 4), np.float32)))
time.sleep(0.5)
took = cancel_and_time(job)
check("the song eraser: one block through the model (can't be interrupted): the job ends as cancelled at once",
      job["status"] == "cancelled" and took < 1.0, (job["status"], took))
check("... and the block's result is thrown away when it comes", job["result"] is None)
t0 = time.time()
model.run(np.zeros((1, 2, 4, 4), np.float32))
check("the next block waits for the one left going (one at a time on the card)", sess.most == 1 and sess.runs == 2,
      (sess.most, sess.runs, round(time.time() - t0, 1)))

# a cancelled block isn't taken for a graphics card that failed (that would switch the eraser to the processor)
fell_back = []
gpu_model = songerase._Model(SlowSession(3.0), "gpu", lambda: fell_back.append(1) or SlowSession(0.01))
job = job_running(lambda j: gpu_model.run(np.zeros((1, 2, 4, 4), np.float32)))
time.sleep(0.3)
cancel_and_time(job)
check("a cancelled block on the card doesn't move the eraser to the processor", not fell_back and gpu_model.where == "gpu",
      (fell_back, gpu_model.where))
time.sleep(3.0)

vk = voicekeep._Model.__new__(voicekeep._Model)
vk.sess, vk.name, vk._left = SlowSession(3.0), "x", []
job = job_running(lambda j: vk.run(np.zeros((1, 4), np.float32)))
time.sleep(0.3)
took = cancel_and_time(job)
check("the music remover: a block cancelled ends at once too", job["status"] == "cancelled" and took < 1.0, (job["status"], took))

# the song eraser's whole stretch, with FFmpeg reading and writing (the stand-ins sleep) and the model's lock waited for
songerase._run_lock.acquire()
job = job_running(lambda j: songerase.erase("x.mp4", [(0, 10)], os.path.join(TMP, "o.flac"), check=server.job_check(j),
                                            waiting=lambda w: None))
time.sleep(0.8)
took = cancel_and_time(job)
songerase._run_lock.release()
check("an export waiting for the song eraser (the other stretch has it): cancelled at once", job["status"] == "cancelled" and took < 1.0,
      (job["status"], took))

# ---------------------------------------------------------------- 8. renders: removing one ends every tool it started

cmd, pidfile = slow_tool(60)
it = {"id": "r1", "status": "rendering", "cancel": False}
out = {}


def render_like():
    try:
        with procjob.scope("render:r1", lambda: bool(it.get("cancel"))):
            engine.run(cmd)            # a render's own probe, volume check, thumbnail: subprocess.run until now
        out["r"] = "done"
    except engine.Cancelled:
        out["r"] = "cancelled"
    except Exception as e:          # noqa: BLE001
        out["r"] = repr(e)


th = threading.Thread(target=render_like)
th.start()
pids = pids_of(pidfile)
t0 = time.time()
render_queue.cancel_item(it)
th.join(5)
check("a render's tool run to the end: removing the clip ends it at once", out.get("r") == "cancelled" and time.time() - t0 < FAST
      and gone(pids), (out, time.time() - t0))
check("... and the row says Cancelling meanwhile", it["step"] == "Cancelling", it)

# ---------------------------------------------------------------- 9. downloads: waiting for chat, the sound, YouTube's extras

# 6.20.0: resumed while the paused job's look for a chat in the picture was still stopping: the new job took that one over
# and was cancelled with it
import screenchat  # noqa: E402
real_ensure, looking, let_stop, stop_first = screenchat.ensure, threading.Event(), threading.Event(), [False]


def look(workdir, video, duration, log, check=lambda: None):
    if not looking.is_set():
        looking.set()
        let_stop.wait(10)       # deep in a step when Pause is pressed
        check()
    return {"found": False}


def first_check():
    if stop_first[0]:
        raise engine.Cancelled()


real_probe, engine.probe = engine.probe, lambda v: {"duration": 60.0}
screenchat.ensure = look
with procjob.scope("paused", lambda: stop_first[0]):
    first = server._screen_chat_soon("same video", "x.mp4", print, first_check)
looking.wait(5)
stop_first[0] = True
with procjob.scope("resumed", lambda: False):
    second = server._screen_chat_soon("same video", "x.mp4", print, lambda: None)
let_stop.set()
try:
    got = second.wait(lambda: None)
except engine.Cancelled:
    got = "cancelled with the paused one"
check("a resumed video isn't cancelled by what the paused job left running", got == {"found": False}, got)
screenchat.ensure, engine.probe = real_ensure, real_probe

slow = acquire._Soon(lambda s: time.sleep(30))
slow._t.start()
job = job_running(lambda j: slow.wait())
time.sleep(0.5)
took = cancel_and_time(job)
check("a download waiting for the chat download: Cancel ends it at once", job["status"] == "cancelled" and took < 1.0, (job["status"], took))
check("... and the chat download goes on (a paused download picks it up)", slow._t.is_alive())

# the download tools themselves, killed with what they started
cmd, pidfile = slow_tool(60, child=True)


def download_like(j):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, **({} if os.name == "nt" else {"start_new_session": True}))
    procjob.adopt(p)
    for _line in p.stdout:         # yt-dlp quiet for minutes while it joins a long VOD: no line, no check
        server.job_check(j)()
    p.wait()
    if p.returncode != 0:
        server.job_check(j)()
        raise RuntimeError("yt-dlp failed")


job = job_running(download_like, "analyze")
pids = pids_of(pidfile)
took = cancel_and_time(job)
check("a download that's quiet (joining): Cancel ends it at once", job["status"] == "cancelled" and took < FAST, (job["status"], took))
check("... with yt-dlp and what it started", gone(pids), pids)

# Pause too
cmd, pidfile = slow_tool(60)
job = job_running(lambda j: engine.run(cmd), "analyze")
pids = pids_of(pidfile)
t0 = time.time()
server.cancel_job(job, pause=True)
wait_status(job, ("paused", "cancelled", "done", "error"))
check("Pause stops a download at once too, as paused", job["status"] == "paused" and time.time() - t0 < FAST and gone(pids),
      (job["status"], time.time() - t0))

# ---------------------------------------------------------------- 10. Studio uploads: a page that doesn't answer


def silent_browser():
    """A browser's DevTools socket that takes the connection and never answers a call."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)

    def go():
        c, _ = s.accept()
        c.recv(4096)
        c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
        time.sleep(30)
    threading.Thread(target=go, daemon=True).start()
    return s.getsockname()[1]


port = silent_browser()
page = cdp.Page.__new__(cdp.Page)
page.ws, page.next, page.events = cdp._Socket(f"ws://127.0.0.1:{port}/devtools/page/x"), 0, []
job = job_running(lambda j: page.eval("document.title"), "studio")
time.sleep(0.5)
took = cancel_and_time(job)
check("an upload waiting on TikTok's page (up to 20 s a call): Cancel ends it within a second", job["status"] == "cancelled" and took < 1.0,
      (job["status"], took))

# a message that comes in halves around a wait still reads whole
a, b = socket.socketpair()
ws = cdp._Socket.__new__(cdp._Socket)
ws.sock, ws.buf, ws._taken = a, b"", []
msg = json.dumps({"id": 1, "result": {"ok": True}}).encode()
frame = bytes([0x81, len(msg)]) + msg
b.sendall(frame[:5])
a.settimeout(0.2)
try:
    ws.recv()
    half = "read"
except socket.timeout:
    half = "waited"
b.sendall(frame[5:])
check("a message cut by the half-second wait isn't lost", half == "waited" and json.loads(ws.recv()) == {"id": 1, "result": {"ok": True}})

# ---------------------------------------------------------------- 11. export when saved: a step you cancel stops it there

stop = threading.Event()
check("a step you cancelled ends the export when saved", autoexport._you_cancelled(server, "cancelled", stop) is True)
stop.set()
check("Clip Radar closing doesn't (it's picked up again next time)", autoexport._you_cancelled(server, "cancelled", stop) is False)
check("a step that failed doesn't", autoexport._you_cancelled(server, "error", threading.Event()) is False)

# ---------------------------------------------------------------- 12. /api/cancel answers with the job, at once

srv, url = server.start(7993)
PORT = srv.server_address[1]      # the one it got: another run may have 7993


def post(path, obj):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", path, json.dumps(obj).encode(), {"Content-Type": "application/json", "Host": f"127.0.0.1:{PORT}"})
    r = c.getresponse()
    data = json.loads(r.read() or b"{}")
    c.close()
    return r.status, data


cmd, pidfile = slow_tool(60)
job = job_running(lambda j: engine.run(cmd))
pids = pids_of(pidfile)
t0 = time.time()
status, got = post("/api/cancel", {"job": job["id"]})
answer = got.get("job") or {}
# the job as the press left it: still stopping, or (Windows' taskkill waits for the tool to go) already cancelled
check("/api/cancel answers with the job, cancelling", status == 200 and got.get("ok") and answer.get("id") == job["id"]
      and ((answer.get("cancelling") is True and answer.get("step") == "Cancelling") or answer.get("status") == "cancelled"), got)
wait_status(job)
check("... and the job ends as cancelled within seconds, its tool gone", job["status"] == "cancelled" and time.time() - t0 < FAST and gone(pids),
      (job["status"], time.time() - t0))
status, got = post("/api/cancel", {"job": "nope"})
check("/api/cancel for a job that isn't there says so", status == 200 and got.get("job") is None and got.get("ok") is False, got)
job = server.new_job("analyze")
job.update(status="paused")
status, got = post("/api/cancel", {"job": job["id"]})
check("/api/cancel on a paused download ends it as cancelled", job["status"] == "cancelled" and got["job"]["status"] == "cancelled", got)
srv.shutdown()

print("PASSED" if not failures else f"FAILED: {failures}")
os._exit(1 if failures else 0)
