"""
Suggest segments that doesn't get stuck (5.32.0): a picture read that stops giving frames ends in minutes (it waited up to
half the video's length) and isn't kept as the whole video; Suggest segments and a Deep scan on the same video don't each
hear every stretch the other just heard; the Whisper size it finishes with is the quickest to finish, not any size that
heard half of it; and Whisper failing part way splits with what was heard instead of ending in an error.
FFmpeg and Whisper are stood in for, so this runs in seconds.

  python tests/test_segfind_stuck.py
"""

from __future__ import annotations

import os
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
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402
import engine  # noqa: E402
import segscan  # noqa: E402
import whisper  # noqa: E402
import server  # noqa: E402
import listening  # noqa: E402
import vodexport  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


FRAME = segscan.W * segscan.H * 3


class FakeFFmpeg:
    """Gives `frames` frames, then nothing more until it's killed (a damaged file, a network drive gone), or ends."""
    made: list = []

    def __init__(self, frames: int, then: str = "hang"):
        self.left, self.then, self.killed = frames, then, threading.Event()
        self.stdout = self
        self.returncode = None
        FakeFFmpeg.made.append(self)

    def read(self, n):
        if self.left > 0:
            self.left -= 1
            return bytes(n)
        if self.then == "hang":
            self.killed.wait(30)
        return b""

    def kill(self):
        self.killed.set()

    def poll(self):
        return 0 if self.killed.is_set() else None

    def wait(self, timeout=None):
        self.returncode = 0
        return 0


real_popen = segscan.subprocess.Popen
plan: list = []
segscan.subprocess.Popen = lambda cmd, **kw: FakeFFmpeg(*plan.pop(0))
engine.ffmpeg = lambda: "ffmpeg"

# 1. FFmpeg stops giving frames part way: the read ends soon, says so, and doesn't decode every frame after it
old_stall = segscan.READ_STALL
segscan.READ_STALL = 1.0
FakeFFmpeg.made.clear()
plan[:] = [(100, "hang")]
info: dict = {}
seen: list = []
t0 = time.time()
got = segscan.read("x.mp4", 3600.0, seen.append, info=info)
took = time.time() - t0
check("a read that stops giving frames ends in a few seconds (it waited half the video's length: 30 minutes here)",
      took < limit(10), f"{took:.1f} s")
check("... with what it got, and says it got stuck", len(got) == 100 and info.get("stalled") is True, (len(got), info))
check("... and doesn't then decode every frame of a file FFmpeg can't get through", len(FakeFFmpeg.made) == 1, len(FakeFFmpeg.made))

# 2. a stuck read isn't kept as the whole video: the next Suggest segments reads it again
work = tempfile.mkdtemp(prefix="vc_ss_")
pr = {"workdir": work, "video": "x.mp4", "duration": 3600.0, "info": {"duration": 3600.0}}
plan[:] = [(100, "hang")]
said: list = []
segscan.frames_for(pr, "sig1", check=None, log=said.append)
check("a stuck read is used once and not kept as the whole video", segscan.load(work, "sig1") is None)
check("... and the log says where the picture stopped", any("Couldn't read the picture past 3:20" in m for m in said), said)
plan[:] = [(1801, "end")]
segscan.frames_for(pr, "sig1")
check("a whole read is kept", segscan.load(work, "sig1") is not None and len(segscan.load(work, "sig1")) == 1801)
check("... and used the next time, nothing read", not plan and segscan.frames_for(pr, "sig1") is not None and not plan)

# 3. a video that just ends sooner than its length said is kept (reading it again would end at the same place)
work2 = tempfile.mkdtemp(prefix="vc_ss_")
plan[:] = [(1500, "end")]
segscan.frames_for({"workdir": work2, "video": "x.mp4", "duration": 3600.0}, "sig2")
check("a video that ends early is kept", segscan.load(work2, "sig2") is not None)

# 4. a keyframe read that only got part way without getting stuck still falls back to every frame, the bar carrying on
FakeFFmpeg.made.clear()
plan[:] = [(300, "end"), (1801, "end")]
seen.clear()
got = segscan.read("x.mp4", 3600.0, seen.append)
check("keyframes not marked: every frame is decoded instead", len(FakeFFmpeg.made) == 2 and len(got) == 1801, len(got))
check("... and the bar never goes back to the start", seen == sorted(seen) and seen[-1] == 1.0, seen[:3])
segscan.READ_STALL = old_stall
segscan.subprocess.Popen = real_popen

# 5. Whisper's turn: a stretch another job heard while this one waited isn't heard again
lock = threading.Lock()
lock.acquire()
threading.Timer(0.8, lock.release).start()
try:
    with whisper.turn(lock, "cpu", "Suggest segments", still=lambda: False):
        check("after a wait, a stretch that isn't needed any more is skipped", False)
except whisper.Unneeded:
    check("after a wait, a stretch that isn't needed any more is skipped", True)
check("... and the turn is let go", lock.acquire(timeout=0.1))
lock.release()
asked: list = []
with whisper.turn(lock, "cpu", "Suggest segments", still=lambda: asked.append(1) or False):
    pass
check("without a wait it isn't asked: nothing could have heard it meanwhile", not asked)


def project(duration: float) -> dict:
    return {"info": {"has_audio": True}, "analysis": types.SimpleNamespace(duration=duration), "tx_lock": threading.Lock(),
            "video": "x.mp4", "clips": [], "workdir": tempfile.mkdtemp()}


# 6. Suggest segments and a Deep scan on the same video: the stretch the Deep scan hears while Suggest segments waits
whisper.extract_audio = lambda video, a, n: np.zeros(int(16000 * 2), np.float32)
loaded: list = []
whisper._load_whisper = lambda size, log: loaded.append(size) or (_ for _ in ()).throw(RuntimeError("not in this test"))
pr = project(600.0)
tx = listening._tx(pr, "base", "en")
has_it = threading.Event()


def deep_scan_hears():
    whisper._whisper_lock.acquire()          # the Deep scan has Whisper, hearing 0:00 to 5:00
    has_it.set()
    # held until Suggest segments is waiting for it (it says so through waiting()), not for a set time: on a busy CI
    # runner Suggest segments got to its turn after 0.6 s, found Whisper free, never waited, and heard it itself
    end = time.time() + 20
    while not waits and time.time() < end:
        time.sleep(0.05)
    time.sleep(0.2)
    with pr["tx_lock"]:
        tx["covered"].append((0.0, 300.0))
        tx["rough"] = [(0.0, 300.0)]
        tx["words"].append({"start": 10.0, "end": 10.3, "word": "dragon"})
    whisper._whisper_lock.release()


waits: list = []
threading.Thread(target=deep_scan_hears).start()
has_it.wait(5)
stats: dict = {}
words = listening.ensure_words(pr, 0.0, 300.0, "base", "en", lambda: None, stats, task="scan", who="Suggest segments",
                               waiting=waits.append)
check("Suggest segments waiting for the Deep scan's stretch doesn't hear it again", not loaded, loaded)
check("... uses the Deep scan's words", [w["word"] for w in words] == ["dragon"], words)
check("... and counts it as heard by another job (not this PC's speed)", stats.get("shared") == 300.0, stats)
check("... having said it waited", len(waits) >= 1)

# 7. the Whisper size Suggest segments finishes with: the one done soonest, counting what each has heard
listening._where = lambda: "cpu"
listening._deep_model = lambda choice: "base"
pr = project(6 * 3600.0)
pr["tx"] = {"large-v3|en": {"words": [], "covered": [(0.0, 0.6 * 6 * 3600)]}}
check("captions heard in a slow size over 60% aren't finished in that size (hours on the processor)",
      vodexport.topic_model(pr, "en") == "base", vodexport.topic_model(pr, "en"))
pr["tx"]["small|en"] = {"words": [], "covered": [(0.0, 0.95 * 6 * 3600)]}
check("... a size that has heard nearly all of it is finished", vodexport.topic_model(pr, "en") == "small",
      vodexport.topic_model(pr, "en"))
pr["tx"]["tiny|en"] = {"words": [], "covered": [(0.0, 6 * 3600.0)]}
check("... and one that heard all of it is used as it is", vodexport.topic_model(pr, "en") == "tiny")
pr["tx"]["tiny|de"] = pr["tx"].pop("tiny|en")
check("... in the language asked for", vodexport.topic_model(pr, "en") == "small")
check("nothing heard: Deep scan's size for this PC", vodexport.topic_model(project(3600.0), "en") == "base")

# 8. Whisper failing part way: the parts are found with what was heard, not an error with nothing
FPID = "stuck1"
fwork = tempfile.mkdtemp(prefix="vc_sgf_")
said_words = [{"start": k * 0.5, "end": k * 0.5 + 0.3, "word": ("nyc trip pizza" if k < 1800 else "boss sword dragon").split()[k % 3]}
              for k in range(0, 1800)]
server.projects[FPID] = {"workdir": fwork, "video": os.path.join(fwork, "v.mp4"), "title": "S", "light": True, "live": "",
                         "info": {"has_audio": True, "duration": 1800.0}, "duration": 1800.0, "tx_lock": threading.Lock(),
                         "tx": {"base|": {"words": said_words, "covered": [(0.0, 900.0)]}}}
open(server.projects[FPID]["video"], "wb").close()
real_frames, real_hear, real_avail = segscan.frames_for, vodexport.hear_topics, whisper.whisper_available
segscan.frames_for = lambda pr, sig, progress=None, check=None, log=None: np.zeros((0, segscan.H, segscan.W, 3), np.uint8)


def hear_fails(S, job, pr, lang, lo, hi):
    raise RuntimeError("CUDA out of memory\nmore lines")


vodexport.hear_topics = hear_fails
whisper.whisper_available = lambda: True
job = vodexport.start_segfind(server, FPID, {})
end = time.time() + 30
while job["status"] == "running" and time.time() < end:
    time.sleep(0.05)
segscan.frames_for, vodexport.hear_topics, whisper.whisper_available = real_frames, real_hear, real_avail
found = vodexport.load_found(server.projects[FPID]) or {}
check("Whisper failing part way still finds the parts", job["status"] == "done" and len(found.get("parts") or []) >= 1,
      (job["status"], job.get("error")))
check("... says it couldn't listen to all of it", any("Couldn't listen to all of it (CUDA out of memory)" in m
                                                     for m in job.get("log", [])), job.get("log"))
check("... and that it wasn't all heard", found.get("heard") == "some", found.get("heard"))

# 9. 5.33.0: Suggest segments in the background (after a target's export): clips go first. Before each stretch it waits
#    while a clip is rendering or waiting to, says so, and hears shorter stretches
pr = project(600.0)
pr["duration"] = 600.0
heard_at: list = []
busy = {"on": True}
real_ensure, real_busy, real_wait = listening.ensure_words, vodexport.clips_busy, vodexport.BG_WAIT


def fake_ensure(pr_, a, b, model, lang, check, stats, **kw):
    heard_at.append((round(a), round(b), busy["on"]))
    with pr_["tx_lock"]:
        listening._tx(pr_, model, lang)["covered"].append((a, b))
    return []


listening.ensure_words = fake_ensure
listening._save_transcripts = lambda pr_: None
vodexport.clips_busy = lambda S: busy["on"]
vodexport.BG_WAIT = 0.05
job = server.new_job("segfind")
steps: list = []
real_step = server.job_step
server.job_step = lambda j: (lambda st: (steps.append(st), real_step(j)(st)))
out: dict = {}
t = threading.Thread(target=lambda: out.setdefault("r", vodexport.hear_topics(server, job, pr, "en", 0.0, 0.93, background=True)))
t.start()
time.sleep(0.5)
check("5.33.0: in the background, nothing is heard while clips render", not heard_at, heard_at)
check("... and it says clips go first", any("clips go first" in st for st in steps), steps[-3:])
busy["on"] = False
t.join(10)
check("... then it hears all of it once they're done, never while one renders", heard_at and not any(b for *_, b in heard_at)
      and heard_at[-1][1] == 600, heard_at)
check("... in shorter stretches (a clip's title waits less for Whisper)",
      all(b - a <= vodexport.TOPIC_STEP_BG for a, b, _ in heard_at) and len(heard_at) == 5, heard_at)
# not in the background (pressed on Export VOD): it never waits for clips
busy["on"], heard_at[:] = True, []
pr = project(600.0)
pr["duration"] = 600.0
vodexport.hear_topics(server, server.new_job("segfind"), pr, "en", 0.0, 0.93)
check("pressed by you: it doesn't wait for clips, and hears 5 minutes at a time", len(heard_at) == 2, heard_at)
# 5.45.0: loading Whisper comes first on any length: a 10-minute stream said "under a minute" and took 2:43
heard_at[:] = []
pr = project(600.0)
pr["duration"] = 600.0
j2 = server.new_job("segfind")
lines: list = []
real_log = server.job_logger
server.job_logger = lambda j: (lambda m: (lines.append(m), real_log(j)(m)))
real_speed, listening.speed = listening.speed, lambda m, w="": 20.0
j2_eta: list = []
real_ensure2 = listening.ensure_words
listening.ensure_words = lambda *a, **k: (j2_eta.append(j2.get("eta")), real_ensure2(*a, **k))[1]
vodexport.hear_topics(server, j2, pr, "en", 0.0, 0.93)
listening.speed, server.job_logger, listening.ensure_words = real_speed, real_log, real_ensure2
said = next((m for m in lines if "Listening for the topics" in m), "")
check("5.45.0: the time it says counts starting Whisper (10 min at 20x is 30 s, plus loading)",
      "about 1 min" in said, said)
check("5.45.0: and the time left before the first stretch counts it too", j2_eta and j2_eta[0] >= 15, j2_eta)
listening.ensure_words, vodexport.clips_busy, vodexport.BG_WAIT, server.job_step = real_ensure, real_busy, real_wait, real_step

# 10. 5.33.0: pressed by you, the picture is read alongside the listening; in the background, nothing runs alongside:
#     it listens, then reads the picture once no clip is rendering
order: list = []
busy = {"on": False}
real_frames, real_hear, real_avail = segscan.frames_for, vodexport.hear_topics, whisper.whisper_available


def frames_seen(pr_, sig, progress=None, check=None, log=None):
    order.append(("picture", busy["on"], threading.current_thread().name))
    return np.zeros((0, segscan.H, segscan.W, 3), np.uint8)


def hear_seen(S, job, pr_, lang, lo, hi, background=False):
    order.append(("hear", background))
    time.sleep(0.2)
    busy["on"] = background             # a clip starts rendering while it listens in the background
    return [], "base", 0.0


segscan.frames_for, vodexport.hear_topics, whisper.whisper_available = frames_seen, hear_seen, lambda: True
vodexport.clips_busy, vodexport.BG_WAIT = (lambda S: busy["on"]), 0.05
for bg in (False, True):
    FPID = f"bg{int(bg)}"
    fwork = tempfile.mkdtemp(prefix="vc_sgf_")
    server.projects[FPID] = {"workdir": fwork, "video": os.path.join(fwork, "v.mp4"), "title": "S", "light": True, "live": "",
                             "info": {"has_audio": True, "duration": 600.0}, "duration": 600.0, "tx_lock": threading.Lock()}
    open(server.projects[FPID]["video"], "wb").close()
    order.clear()
    job = vodexport.start_segfind(server, FPID, {"background": True} if bg else {})
    if bg:
        time.sleep(0.6)
        check("5.33.0: in the background, the picture waits while a clip renders", not any(o[0] == "picture" for o in order)
              and "clips go first" in (job.get("step") or ""), (order, job.get("step")))
        busy["on"] = False
    end = time.time() + 20
    while job["status"] == "running" and time.time() < end:
        time.sleep(0.05)
    if bg:
        check("... then reads it, after the listening, with no clip rendering", job["status"] == "done"
              and [o[0] for o in order] == ["hear", "picture"] and order[1][1] is False, (job["status"], job.get("error"), order))
    else:
        check("5.33.0: pressed by you, the picture is read on a thread of its own while it listens", job["status"] == "done"
              and {o[0] for o in order} == {"hear", "picture"}
              and next(o for o in order if o[0] == "picture")[2] == "segfind-picture", (job["status"], job.get("error"), order))
segscan.frames_for, vodexport.hear_topics, whisper.whisper_available = real_frames, real_hear, real_avail
vodexport.clips_busy, vodexport.BG_WAIT = real_busy, real_wait

# 11. 5.45.0: a file that stops sooner than its length says: said, and the parts end where it stops
#     (a file saying 30:00 that stopped at 25:42 had its last part run to 30:00, and nothing said so)
CPID = "cutoff"
cwork = tempfile.mkdtemp(prefix="vc_sgf_")
server.projects[CPID] = {"workdir": cwork, "video": os.path.join(cwork, "v.mp4"), "title": "S", "light": True, "live": "",
                         "info": {"has_audio": True, "duration": 1800.0}, "duration": 1800.0, "tx_lock": threading.Lock()}
open(server.projects[CPID]["video"], "wb").close()
rng = np.random.default_rng(3)
short = rng.integers(0, 255, (771, segscan.H, segscan.W, 3), dtype=np.uint8)      # 771 frames, 2 s apart: 25:42
segscan.frames_for = lambda pr_, sig, progress=None, check=None, log=None: short
vodexport.hear_topics = lambda S, job, pr_, lang, lo, hi, background=False: ([], "base", 0.0)
whisper.whisper_available = lambda: True
job = vodexport.start_segfind(server, CPID, {})
end = time.time() + 60
while job["status"] == "running" and time.time() < end:
    time.sleep(0.05)
found = server.projects[CPID].get("vod_found") or {}
check("5.45.0: a cut-off file is said, with where it stops", "stops at 25:42" in (job.get("warning") or ""),
      (job["status"], job.get("error"), job.get("warning")))
check("... and no part runs past where it stops", found.get("parts") and max(p["end"] for p in found["parts"]) <= 1542.0,
      [(p["start"], p["end"]) for p in found.get("parts") or []])
segscan.frames_for, vodexport.hear_topics, whisper.whisper_available = real_frames, real_hear, real_avail

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
