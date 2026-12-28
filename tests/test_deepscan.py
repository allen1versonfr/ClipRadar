"""
Unit tests for Deep Scan's lifecycle: it finishes, it stops when asked, and it reports errors
instead of hanging or finishing "with no gems" when it couldn't actually listen.
Whisper and FFmpeg are stood in for, so this runs in a second.

  python tests/test_deepscan.py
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
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402
import whisper  # noqa: E402
import server  # noqa: E402
import listening  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


calls = {"extract": 0, "transcribe": 0}
behaviour = {"audio": "ok", "slow": 0.0, "whisper": "ok"}


def fake_extract(video, start, length):
    calls["extract"] += 1
    if behaviour["audio"] == "broken":
        return None
    if behaviour["audio"] == "gap" and start < 170 and start + length > 130:
        return None
    if behaviour["audio"] == "ends" and start + length > behaviour.get("ends_at", 1e9) + 2:
        return None
    return np.zeros(int(16000 * min(length, 2)), dtype=np.float32)


def fake_transcribe(audio, model, lang, log, prompt="", **kw):
    calls["transcribe"] += 1
    calls.setdefault("picks", []).append((kw.get("pick") or {}).get("task"))
    if kw.get("progress"):
        kw["progress"](0.5)
    if behaviour["whisper"] == "fail":
        raise RuntimeError("Couldn't load Whisper. cpu: model download failed")
    time.sleep(behaviour["slow"])
    return [{"start": 0.5, "end": 0.9, "word": "hello"}]


whisper.extract_audio = fake_extract
whisper.transcribe = fake_transcribe
whisper.whisper_available = lambda: True
listening._vocab = lambda pr: ""
saves = []
listening._save_transcripts = lambda pr: saves.append(1)
listening._update_gems = lambda pid, model, lang: server.projects[pid].__setitem__("gems", [])


def project(duration: float) -> str:
    pid = f"p{len(server.projects)}"
    server.projects[pid] = {"info": {"has_audio": True}, "analysis": types.SimpleNamespace(duration=duration),
                            "tx_lock": threading.Lock(), "video": "x.mp4", "clips": [], "workdir": tempfile.mkdtemp()}
    return pid


def wait(pid, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        st = server.deep_status(server.projects[pid])
        if st["state"] != "running":
            return st
        time.sleep(0.02)
    return server.deep_status(server.projects[pid])


# 1. finishes
pid = project(600)
server.start_deep_scan(pid, "tiny", "en")
st = wait(pid)
check("finishes", st["state"] == "done" and st["progress"] == 1.0, st)
check("covers the whole video once", server._covered(server.projects[pid], "tiny", "en") >= 0.99)
check("what it heard (quickly) is marked rough, so a caption hears it again the careful way",
      sum(b - a for a, b in server.projects[pid]["tx"]["tiny|en"].get("rough", [])) == 600, server.projects[pid]["tx"]["tiny|en"].get("rough"))
n = calls["transcribe"]
server.projects[pid]["deep_done"] = False
server.start_deep_scan(pid, "tiny", "en")
wait(pid)
check("running it again transcribes nothing twice", calls["transcribe"] == n, (n, calls["transcribe"]))

# 2. a zero-length video ends at once
pid = project(0)
server.start_deep_scan(pid, "tiny", "en")
check("an empty video ends at once", wait(pid, 3)["state"] == "done")

# 3. stops when asked
behaviour["slow"] = 0.05
pid = project(3600)
job = server.start_deep_scan(pid, "tiny", "en")
time.sleep(0.2)
job["cancel"] = True
st = wait(pid, 5)
check("stops when asked", st["state"] == "cancelled" and job["status"] == "cancelled", (st, job["status"]))
check("and doesn't claim it finished", not server.projects[pid].get("deep_done"))
behaviour["slow"] = 0.0

# 4. sound can't be read: an error, not "done, no gems"
behaviour["audio"] = "broken"
pid = project(900)
server.start_deep_scan(pid, "tiny", "en")
st = wait(pid)
check("unreadable sound is an error", st["state"] == "error" and "sound" in st["error"], st)
check("and nothing is marked as transcribed", server._covered(server.projects[pid], "tiny", "en") == 0.0)

# 5. one unreadable minute is skipped, the rest carries on
behaviour["audio"] = "gap"
pid = project(600)
job = server.start_deep_scan(pid, "tiny", "en")
st = wait(pid)
check("a short unreadable stretch is skipped, not fatal", st["state"] == "done", st)
check("and said in the log", any("skipped" in line for line in job.get("log", [])), job.get("log"))
behaviour["audio"] = "ok"

# 6. Whisper can't load
behaviour["whisper"] = "fail"
pid = project(600)
server.start_deep_scan(pid, "tiny", "en")
st = wait(pid)
check("Whisper failing to load is reported", st["state"] == "error" and "Whisper" in st["error"], st)
behaviour["whisper"] = "ok"

# 7. starting twice joins the running scan
behaviour["slow"] = 0.05
pid = project(3600)
j1 = server.start_deep_scan(pid, "tiny", "en")
j2 = server.start_deep_scan(pid, "tiny", "en")
check("starting twice joins the running scan", j1 is j2)
j1["cancel"] = True
wait(pid, 5)

# ---- 5.21.0: faster, never stuck without saying so, and an ETA
import persist  # noqa: E402

check("Deep scan hears in 5-minute stretches", listening.SCAN_STEP == 300)
check("... with the quick setting (one guess at a time)", __import__("whisper").SCAN_BEAM == 1)
check("... and asks Whisper for the scan task", "scan" in calls["picks"], set(calls["picks"]))

# 8. the sound stops before the end (a VOD still downloading): what's there is scanned, not an error
behaviour.update(audio="ends", ends_at=3000)
pid = project(3600)
job = server.start_deep_scan(pid, "tiny", "en")
st = wait(pid)
check("the sound stopping near the end is skipped, not fatal (it was 'Couldn't read the sound from 4:17:00')",
      st["state"] == "done", st)
check("... and the log says where the sound stops", any("sound stops at" in line for line in job.get("log", [])), job.get("log"))
behaviour["audio"] = "ok"

# 9. an estimate before it starts, from this PC's speed (remembered from earlier scans)
pid = project(3600)
pr = server.projects[pid]
pr["deep_model"] = "tiny"
listening._where = lambda: "cpu"
persist.write_json(listening._speed_file(), {})            # the scans above measured this stand-in Whisper's speed
st = server.deep_status(pr)
check("an estimate before it starts, from a guess on a PC never measured", st["estimate"] == round(3600 / listening.GUESS["cpu"]["tiny"]), st)
persist.write_json(listening._speed_file(), {"cpu|tiny": 10.0})
check("... from this PC's own speed once it's been measured", server.deep_status(pr)["estimate"] == 360, server.deep_status(pr))
listening._remember("tiny", 30.0, "cpu")
check("... which follows newer scans", listening.speed("tiny", "cpu") == 20.0, listening.speed("tiny", "cpu"))
check("time left in words", (listening.fmt_left(20), listening.fmt_left(25 * 60), listening.fmt_left(70 * 60))
      == ("under a minute", "about 25 min", "about 1 h 10 min"))

# 10. while it runs: the time left, the bar moving inside a stretch, and what's heard saved as it goes
behaviour["slow"] = 0.05
listening.SAVE_EVERY = 0.0
saves.clear()
pid = project(3600)
job = server.start_deep_scan(pid, "tiny", "en")
end = time.time() + 5
while time.time() < end and job["progress"] < 0.3:
    time.sleep(0.02)
st = server.deep_status(server.projects[pid])
check("while it runs: the time left, in the step and on its own", st["eta"] is not None and "left" in st["step"], st)
check("... and what's been heard is saved as it goes (a stopped scan carries on from there)", len(saves) >= 2, len(saves))
job["cancel"] = True
wait(pid, 5)
behaviour["slow"] = 0.0
listening.SAVE_EVERY = 120.0

# 11. a scan that hasn't moved for a while says so
pid = project(600)
pr = server.projects[pid]
fake_job = server.new_job("deepscan")
fake_job.update(started=time.time() - 900, moved=time.time() - 400)
pr["deep_job"] = fake_job["id"]
check("no progress for 5 minutes: said", server.deep_status(pr)["stalled"] is True)
fake_job["moved"] = time.time()
check("... and not while it moves", server.deep_status(pr)["stalled"] is False)
fake_job["status"] = "done"

# 12. titles that take for ever don't hold the scan back
listening.LISTEN_WAIT = 0.3
pid = project(600)
pr = server.projects[pid]
slow_titles = server.new_job("listen")
pr["listen_job"] = slow_titles["id"]
t0 = time.time()
server.start_deep_scan(pid, "tiny", "en")
st = wait(pid)
check("titles still going don't hold the scan back for ever", st["state"] == "done" and time.time() - t0 < limit(5), (st, time.time() - t0))
slow_titles["status"] = "done"
listening.LISTEN_WAIT = 120.0

# 12b. 5.30.0: a time left from the very start, while it waits for the titles or gets Whisper ready
persist.write_json(listening._speed_file(), {"cpu|tiny": 10.0})
pid = project(3600)
pr = server.projects[pid]
busy_titles = server.new_job("listen")
pr["listen_job"] = busy_titles["id"]
job = server.start_deep_scan(pid, "tiny", "en")
end = time.time() + 3
while time.time() < end and "titles" not in (job.get("step") or ""):
    time.sleep(0.01)
st = server.deep_status(pr)
check("waiting for the titles: the time left already (from this PC's speed)", st["eta"] == 360, st)
check("... and in the words on screen", st["step"] == "Deep scan: letting the clips' titles finish first · about 6 min left", st["step"])
job["cancel"] = True
busy_titles["status"] = "done"
wait(pid, 5)

# ---- 5.23.1: Suggest segments stuck at 15% (it was hearing a 10-minute stretch the careful way, with nothing moving)
import engine  # noqa: E402
import vodexport  # noqa: E402

# 13. waiting for another job's Whisper: said, with what it's waiting for, and Stop works while waiting
lock, seen = threading.RLock(), []
whisper._holder["cpu"] = ""
release = threading.Event()


def other():
    with whisper.turn(lock, "cpu", "the Deep scan to finish hearing 1:20:00 to 1:25:00"):
        release.wait(5)


t = threading.Thread(target=other)
t.start()
time.sleep(0.05)
whisper.WAIT_POLL, old_poll = 0.02, whisper.WAIT_POLL
stop = {"now": False}


def stop_check():
    if stop["now"]:
        raise engine.Cancelled()


def note(holder):
    seen.append(holder)
    if len(seen) >= 3:
        stop["now"] = True


try:
    with whisper.turn(lock, "cpu", "Suggest segments", stop_check, note):
        got_turn = True
except engine.Cancelled:
    got_turn = False
check("a job waiting for Whisper is told what it waits for", seen and seen[0] == "the Deep scan to finish hearing 1:20:00 to 1:25:00", seen)
check("... and Stop works while it waits (it waited for the other job's whole stretch)", not got_turn)
release.set()
t.join()
with whisper.turn(lock, "cpu", "Suggest segments to finish hearing 0:00:00 to 0:05:00"):
    check("whoever has Whisper is known while they have it", whisper.busy_with("cpu") == "Suggest segments to finish hearing 0:00:00 to 0:05:00")
check("... and not after", whisper.busy_with("cpu") == "")
# 5.45.0: titles let a waiting job go first: the flagged-words check waited behind all 40 titles of another video
order: list = []
first_title = threading.Event()
done_title = threading.Event()


def title(n):
    with whisper.turn(lock, "cpu", f"the clips' titles on x to finish hearing {n}"):
        order.append(f"title {n}")
        if n == 1:
            first_title.set()
            done_title.wait(5)


t1 = threading.Thread(target=title, args=(1,))
t1.start()
first_title.wait(5)
def flagged_words():
    with whisper.turn(lock, "cpu", "the flagged-words check"):
        order.append("flag")


flag = threading.Thread(target=flagged_words)
flag.start()
time.sleep(0.2)
t2 = threading.Thread(target=title, args=(2,))
t2.start()
time.sleep(0.2)
done_title.set()
for th in (t1, flag, t2):
    th.join(5)
check("5.45.0: a job waiting for Whisper goes before the next clip's title", order == ["title 1", "flag", "title 2"], order)
# A caption render gets the next model turn even when a scan has already been waiting.
order.clear()
scan_waiting, caption_waiting = threading.Event(), threading.Event()

def waiting_job(who, ready):
    with whisper.turn(lock, "cpu", who, waiting=lambda _holder: ready.set()):
        order.append(who)

with lock:
    scan = threading.Thread(target=waiting_job, args=("the Deep scan", scan_waiting))
    scan.start()
    scan_waiting.wait(5)
    cap = threading.Thread(target=waiting_job, args=("captions", caption_waiting))
    cap.start()
    caption_waiting.wait(5)
for th in (scan, cap):
    th.join(5)
check("waiting clip captions get the model before the next background scan", order == ["captions", "the Deep scan"], order)
whisper._holder["cpu"] = ""
whisper.WAIT_POLL = old_poll
check("the waiting step in words", listening.waiting_text("the Deep scan to finish hearing 1:20:00 to 1:25:00")
      == "Waiting for the Deep scan to finish hearing 1:20:00 to 1:25:00…"
      and listening.waiting_text("") == "Waiting for another job using the speech model (Whisper) to finish…",
      listening.waiting_text(""))


# 14. Suggest segments hears the quick way, moves inside each stretch, and gives the time left
class FakeS:
    job_check, job_step, job_logger = staticmethod(server.job_check), staticmethod(server.job_step), staticmethod(server.job_logger)


seen_kw: list = []
steps: list = []


def topic_transcribe(audio, model, lang, log, prompt="", **kw):
    seen_kw.append(dict(kw, model=model))
    if len(seen_kw) == 2 and kw.get("waiting"):
        kw["waiting"]("the Deep scan to finish hearing 5:00 to 10:00")
        steps.append((job["progress"], job["step"], job.get("eta")))
    for f in (0.25, 0.5, 0.75):
        if kw.get("progress"):
            kw["progress"](f)
        steps.append((job["progress"], job["step"], job.get("eta")))
    return [{"start": 1.0, "end": 1.4, "word": "pasta"}]


whisper.transcribe = topic_transcribe
listening._deep_model = lambda choice: "base"
pid = project(1800)
pr = server.projects[pid]
job = server.new_job("segfind")
words, size, lost = vodexport.hear_topics(FakeS, job, pr, "en", 0.15, 0.95)
check("Suggest segments hears with the quick setting, as Deep scan (beam 1, not 5)",
      all((k.get("pick") or {}).get("task") == "scan" for k in seen_kw), [(k.get("pick") or {}).get("task") for k in seen_kw])
check("... 5 minutes of the stream at a time (it was 10)", len(seen_kw) == 6, len(seen_kw))
check("... with Deep scan's size for this PC ('base' on the processor), not the captions'", size == "base" and seen_kw[0]["model"] == "base")
inside = [p for p, _, _ in steps[:3]]
check("the bar moves while a stretch is heard (it moved once every 10 minutes)", inside == sorted(inside) and inside[0] > 0.15
      and inside[-1] < 0.15 + 0.8 / 6, inside)
check("... and the step says where in the stream it is", steps[0][1] == "Listening for the topics (1:15 of 30:00)", steps[0])
check("... with the time left", all(e is not None and e > 0 for _, _, e in steps[:3]), steps[:3])
check("... and what it's based on", "hearing quickly" in (job.get("eta_note") or ""), job.get("eta_note"))
check("a wait for another job's Whisper is said in the step",
      any(st == "Waiting for the Deep scan to finish hearing 5:00 to 10:00…" for _, st, _ in steps), [st for _, st, _ in steps])
check("the words come back, the whole video heard", len(words) == 6 and lost == 0.0, (len(words), lost))
check("it says who it is while it has Whisper", seen_kw[0].get("who") == "Suggest segments on x to finish hearing 0:00 to 5:00",
      seen_kw[0].get("who"))
check("its job moved, for the stall warning", time.time() - job["moved"] < 5)
n = len(seen_kw)
vodexport.hear_topics(FakeS, server.new_job("segfind"), pr, "en", 0.15, 0.95)
check("pressed again, nothing is heard twice", len(seen_kw) == n, len(seen_kw) - n)

# 15. a Deep scan's words are used, not heard again (5.22.0 heard them again the careful way, as captions)
pid = project(1800)
pr = server.projects[pid]
pr["tx"] = {"tiny|en": {"words": [{"start": 5.0, "end": 5.3, "word": "dragon"}], "covered": [(0.0, 1800.0)], "rough": [(0.0, 1800.0)]}}
seen_kw.clear()
words, size, _ = vodexport.hear_topics(FakeS, server.new_job("segfind"), pr, "en", 0.15, 0.95)
check("words a Deep scan heard (in another size) are reused", size == "tiny" and not seen_kw and words[0]["word"] == "dragon",
      (size, len(seen_kw)))

# 16. a stalled Suggest segments says so on Export VOD, a moving one doesn't
j = server.new_job("segfind")
j["moved"] = time.time() - 400
check("Suggest segments not moving for 5 minutes: stalled", vodexport._job_view(server, j)["stalled"] is True)
j["moved"] = time.time()
check("... and not while it moves", vodexport._job_view(server, j)["stalled"] is False)
j2 = server.new_job("vodexport")
j2["started"] = time.time() - 900
check("... nor a job that doesn't say how far it's got", vodexport._job_view(server, j2)["stalled"] is False)
for x in (j, j2, job):
    x["status"] = "done"

# 6.44.0: the emotes chat used, counted once per message
_es = types.SimpleNamespace(by_name={"KEKW": 1, "ICANT": 1})
_chat = [(1.0, "KEKW KEKW lol", "a", ""), (2.0, "ICANT", "b", ""), (3.0, "KEKW", "c", ""), (4.0, "hi", "d", "")]
check("emotes chat used: once per message", listening._emotes_used(_chat, _es) == {"KEKW": 2, "ICANT": 1}, listening._emotes_used(_chat, _es))
check("no chat: none", listening._emotes_used([], _es) == {})

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
