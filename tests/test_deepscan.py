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
check("titles still going don't hold the scan back for ever", st["state"] == "done" and time.time() - t0 < 5, (st, time.time() - t0))
slow_titles["status"] = "done"
listening.LISTEN_WAIT = 120.0

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
