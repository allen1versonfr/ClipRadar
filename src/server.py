"""
Clip Radar local server. Run:  python server.py
Opens http://127.0.0.1:7860 in your browser. Everything stays on your PC.

Where things live (hardening phase 5). This module holds the state the whole app shares: projects, jobs, the render
queue (queue, queue_lock, queue_wake), live_sessions, WORKROOT, MODE, SHUTTING_DOWN, and the job helpers (new_job,
run_job, job_logger...). The work is split out by what it does:

  render_queue.py   the render queue's workers, rendering a clip, its checks, why a render failed
  listening.py      what's said: transcripts, ensure_words, listening to clips, the deep scan
  live_glue.py      live sessions started and their moments turned into clips, Home › Sources, the hotkey
  previews.py       the preview copy of a video, Auto-frame, a clip's preview extras, the exact preview render
  routes.py         the HTTP request handler

Those modules read the shared state and helpers as server.<name> (import server as S) when they run, never as a copy
(from server import x): WORKROOT is rebound when Settings › Storage changes, and tests swap functions and settings
on this module, so a copy would go stale. This module calls what moved out where it lives now (render_queue.queue_add),
and re-exports those names at its end, so server.<name> still works for scripts and older code.
"""

from __future__ import annotations

import sys

if __name__ == "__main__":
    # routes.py does `import server`: make that this module, not a second copy with its own state
    sys.modules["server"] = sys.modules[__name__]

# Windows consoles default to cp1252; stream titles and chat are full of emoji.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import bisect
import glob
import hashlib
import json
import math
import mimetypes
import os
import re
import shutil
import threading
import time
import traceback
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Optional

import numpy as np

import autopilot
import autopilot_steps
import engine
import procjob
import analysis
import render
import paths
import studio
import ledger
import titlelearn
import titles
import hotkey
import safety
import samestream
import screenchat
import updater
import chatsignal
import chattitles
import ytextra
import twitchclips
import cleanup
import checkflow
import detect
import livefind
import livemoments
import missed
import emotes
import errorlog
import diagnostics
import exports
import framing
import outcome
import sources
import hashtags
import learning
import persist
import session
import obs_import
import sfx
import speakers
import timing
import twitchauth
import watermarks

from version import VERSION  # noqa: F401  (read as server.VERSION by app.py and the tests)
HERE = paths.RES_DIR

# The HTTP API the window talks to. Bump when a response shape or route changes in a way an
# already-open UI can't cope with; the UI reads it from /api/status.
API_VERSION = 1
MAX_BODY = 16 << 20       # largest POST body accepted (requests carry paths and settings, never files)

# The UI is the React build (`npm run build` in web/ writes it to src/web), at / and at /next/ (the
# address 4.25 to 4.42 used for it, kept so old links still open). src/ui holds what it loads from
# /ui/: the Inter fonts, the caption fonts the renderer shares, and the icons. The previous page that
# lived there was removed in 4.43.0.
WEB_DIR = HERE / "web"
# mimetypes reads the Windows registry, where .js is sometimes text/plain: module scripts (what a
# Vite build emits) are then refused by the browser. Pin the types the UI depends on.
for _ext, _type in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"),
                    (".json", "application/json"), (".svg", "image/svg+xml"), (".woff", "font/woff"),
                    (".woff2", "font/woff2"), (".ttf", "font/ttf"), (".otf", "font/otf"),
                    (".wasm", "application/wasm"), (".map", "application/json"), (".webp", "image/webp")):
    mimetypes.add_type(_type, _ext)
_UI_PREFIXES = ("/api/", "/ui/", "/files/", "/vod/", "/export/", "/wmimg/", "/assets/", "/next/")


def web_available() -> bool:
    """The React build is there to serve (a source checkout has none until `npm run build`)."""
    return (WEB_DIR / "index.html").is_file()


def ui_mode() -> str:
    """For /api/status: "web", or "missing" when there's no build."""
    return "web" if web_available() else "missing"
import locations  # noqa: E402
import storage  # noqa: E402
WORKROOT = locations.path("projects")        # where new projects go (Settings › Storage › Projects)
PORT = int(os.environ.get("CLIPRADAR_PORT", "7860"))
paths.ensure_dirs()
obs = obs_import.Watcher(str(paths.DATA_DIR / "obs-imports.json"))
os.makedirs(WORKROOT, exist_ok=True)


def _set_workroot():
    global WORKROOT
    WORKROOT = locations.path("projects")
    os.makedirs(WORKROOT, exist_ok=True)


def _storage_all() -> dict:
    """Storage use across every Projects folder (now and before it was moved)."""
    tot = {"vods": {"count": 0, "bytes": 0}, "clips": {"count": 0, "bytes": 0}, "other_bytes": 0, "workroot": WORKROOT}
    for root in locations.project_roots() or [WORKROOT]:
        st = engine.storage_summary(root)
        for k in ("vods", "clips"):
            tot[k]["count"] += st[k]["count"]
            tot[k]["bytes"] += st[k]["bytes"]
        tot["other_bytes"] += st["other_bytes"]
    for k in (*locations.SUBFOLDERS, "segments"):
        tot[k] = storage.folder_use(locations.folder(k))
    return tot


def _allowed_roots() -> list:
    out = list(locations.project_roots()) + [WORKROOT]
    for k in ("downloads", "clips", "vods", "segments", "temp", "logs"):
        p_ = locations.folder(k)
        if p_:
            out.append(p_)
    return [os.path.realpath(x) for x in out if x]

MODE = {"window": False}          # True when shown in Clip Radar's own app window
last_ping = [time.time()]


_shutdown_lock = threading.Lock()


def shutdown_all(wait: float = 6.0):
    """_shutdown, once. 6.23.1: Quit in the app closes the window, and the closed window shuts down as well: two at a time,
    and the second found the live recordings already stopping, didn't wait for them, and ended the process before the first
    had saved them. Now it waits for the first, which ends the process."""
    with _shutdown_lock:
        _shutdown(wait)


def _shutdown(wait: float):
    """Cancel running jobs (stops ffmpeg/downloads cleanly), save what's open, then exit the process.
    Renders that didn't finish stay in the queue and start again next time."""
    SHUTTING_DOWN[0] = True
    for j in list(jobs.values()):
        if j["status"] == "running":
            cancel_job(j)
    recordings = [sess for sess in list(live_sessions.values()) if not sess._finished and not sess.stop_flag.is_set()]
    for sess in recordings:
        sess.pause_for_restart = not sess.replay and bool(sess.recording_of)
        threading.Thread(target=sess.stop, daemon=True).start()
    for sess in recordings:
        sess.restart_ready.wait(20)
    for it in list(queue):
        if it["status"] == "rendering":
            render_queue.cancel_item(it)
    end = time.time() + wait
    while time.time() < end and (any(j["status"] == "running" for j in list(jobs.values()))
                                 or any(it["status"] == "rendering" for it in queue)):
        time.sleep(0.2)
    flush_saves()
    ledger.stop(3.0)                 # 6.1.0: what the ledger was handed is written before the process ends
    diagnostics.stop()
    os._exit(0)


SHUTTING_DOWN = [False]
autopilot.shutting_down = lambda: SHUTTING_DOWN[0]
autopilot_steps.register()       # here, not in start(): tests and tools drive this module without starting it


shutdown_hook = [shutdown_all]
show_hook = [lambda: None]     # 5.41.0: bring the window to the front (app.run_window sets it)

projects: dict = {}
jobs: dict = {}


# --------------------------------------------------------------------------
# memory (4.36): what a session holds on to
# --------------------------------------------------------------------------

class ChatStore:
    """A project's chat, [(seconds, text, user, kind)] in time order, that goes to disk while the project isn't
    used and comes back the moment anything reads it. Every video opened stayed in memory with all its chat
    until Clip Radar closed: a big stream's chat is a few hundred MB, and opening a few in a sitting added up.
    Reads like a list (len, [i], [a:b], iteration, bisect), so the code using a project's chat doesn't change."""

    IDLE = 600                     # seconds unused before it goes to disk
    FILE = "chat.session.json"     # in the project's folder (not the temp folder: Clear temporary files)

    def __init__(self, msgs, folder: str = ""):
        self._msgs = list(msgs)
        self._n = len(self._msgs)
        self._path = os.path.join(folder or locations.temp_dir("chat"), self.FILE)
        self._written = False
        self._lock = threading.Lock()
        self.used = time.time()
        try:
            os.remove(self._path)          # from the last time Clip Radar ran: this session writes its own
        except OSError:
            pass

    def _get(self) -> list:
        self.used = time.time()
        m = self._msgs
        if m is None:
            with self._lock:
                if self._msgs is None:
                    try:
                        with open(self._path, encoding="utf-8") as f:
                            self._msgs = [tuple(x) for x in json.load(f)]
                    except (OSError, ValueError) as e:
                        raise RuntimeError("This video's chat was set aside to save memory and its file is gone "
                                           f"({os.path.basename(self._path)}). Open the video again.") from e
                m = self._msgs
        return m

    def __len__(self):
        return self._n

    def __bool__(self):
        return self._n > 0

    def __getitem__(self, i):
        return self._get()[i]

    def __iter__(self):
        return iter(self._get())

    @property
    def loaded(self) -> bool:
        return self._msgs is not None

    def unload(self) -> bool:
        """To disk (once: chat doesn't change). False when it's in use, empty, or can't be written."""
        with self._lock:
            if self._msgs is None or not self._n:
                return False
            if not self._written or not os.path.exists(self._path):
                try:
                    with open(self._path + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(self._msgs, f, ensure_ascii=False, separators=(",", ":"))
                    os.replace(self._path + ".tmp", self._path)
                except (OSError, TypeError, ValueError):
                    return False
                self._written = True
            self._msgs = None
            return True


MEMORY_EVERY = 60          # seconds between looks
KEEP_LOADED = 2            # the projects used last keep their chat in memory whatever
JOB_KEEP = 3600            # a finished job's result is there this long


def trim_memory(now: Optional[float] = None) -> dict:
    """Let go of what nothing is using: chat of projects idle for ChatStore.IDLE (not the KEEP_LOADED used last,
    not one being worked on), finished jobs after JOB_KEEP (only cleared when a new job started, before), and the
    small projects rebuilt to render a clip after a restart once nothing queued needs them (kept for good)."""
    now = now or time.time()
    out = {"chat": 0, "jobs": 0, "render_projects": 0}
    stores = [(pid, pr["chat"]) for pid, pr in list(projects.items()) if isinstance(pr.get("chat"), ChatStore)]
    busy = {j.get("pid") for j in list(jobs.values()) if j.get("status") == "running"}
    for pid, pr in list(projects.items()):
        for k in ("listen_job", "deep_job"):
            if (jobs.get(pr.get(k, "")) or {}).get("status") == "running":
                busy.add(pid)
    recent = {pid for pid, _ in sorted(stores, key=lambda x: -x[1].used)[:KEEP_LOADED]}
    for pid, st in stores:
        if st.loaded and pid not in recent and pid not in busy and now - st.used > ChatStore.IDLE and st.unload():
            out["chat"] += 1
    for jid, j in list(jobs.items()):
        # 6.6.6: an hour after it ended (it was after it started, so a long export's result went soon after it finished)
        if j.get("status") != "running" and now - float(j.get("ended") or j.get("started") or now) > JOB_KEEP and not _opened(j):
            jobs.pop(jid, None)
            out["jobs"] += 1
    with queue_lock:
        needed = {it.get("pid") for it in queue if it.get("status") in ("queued", "rendering")}
    for pid in list(render_queue._render_projects):
        if pid not in needed:
            render_queue._render_projects.pop(pid, None)
            out["render_projects"] += 1
    return out


def _memory_keeper():
    while not SHUTTING_DOWN[0]:
        time.sleep(MEMORY_EVERY)
        try:
            trim_memory()
        except Exception:
            pass


_keeper = threading.Thread(target=_memory_keeper, name="memory", daemon=True)


# --------------------------------------------------------------------------
# jobs
# --------------------------------------------------------------------------

def _opened(j: dict) -> bool:
    """The job that opened a video that's still open: Review lists the video by it, so it's kept (6.52.0)."""
    return j["kind"] == "analyze" and j["status"] == "done" and (j["result"] or {}).get("pid") in projects


def new_job(kind: str) -> dict:
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "kind": kind, "status": "running", "step": "Starting", "progress": 0.0,
           "log": [], "result": None, "error": None, "cancel": False, "started": time.time()}
    jobs[jid] = job
    diagnostics.event("job_created", job_id=jid, feature=kind)
    # forgotten an hour after it ended (5.29.1: it was an hour after it started, so a long download that had just
    # finished was gone, from Running now and Review's list of open videos, as soon as anything else started)
    # 6.52.0: not the one that opened a video that's still open, as Review lists it by that
    for old in [k for k, j in list(jobs.items()) if j["status"] != "running"
                and time.time() - float(j.get("ended") or j["started"]) > 3600
                and not _opened(j)]:
        jobs.pop(old, None)
    return job


JOB_PUBLIC = ("id", "kind", "status", "step", "progress", "eta", "eta_note", "held", "log", "result", "error", "started",
              "cancelling")


def job_public(job: dict) -> dict:
    """What /api/job/{id} sends: the job's progress and outcome. The rest (cancel and pause flags,
    the request it was started with, timing internals) stays in the app."""
    return {k: job.get(k) for k in JOB_PUBLIC}


def job_logger(job):
    def log(msg: str):
        diagnostics.event("job_log", job_id=job["id"], feature=job.get("kind"), message=str(msg)[:3000])
        job["log"].append(f"{time.strftime('%H:%M:%S')}  {msg}")
        job["log"] = job["log"][-300:]
        try:
            print(f"  {msg}", flush=True)
        except Exception:
            pass
    return log


def job_progress(job, lo: float, hi: float):
    def p(x: float):
        v = round(lo + (hi - lo) * max(0.0, min(1.0, x)), 4)
        job["progress"] = v
        # time left from how fast it's actually going (only once there's enough to go on)
        now = time.time()
        if "_t0" not in job or v < job.get("_p0", 0):
            job["_t0"], job["_p0"] = now, v
            job.pop("eta", None)
            return
        el, done = now - job["_t0"], v - job["_p0"]
        if el >= 4 and done >= 0.03:
            eta = (1 - v) / (done / el)
            job["eta"] = round(eta if "eta" not in job else 0.7 * job["eta"] + 0.3 * eta, 1)
    return p


def job_check(job):
    def c():
        if job["cancel"]:
            raise engine.Cancelled()
    return c


def job_step(job):
    def s(text: str):
        if job.get("cancel"):
            job["_doing"] = text            # Cancel pressed: the step stays "Cancelling", this is what it's finishing
            return
        if job.get("step") != text:
            diagnostics.event("job_step", job_id=job["id"], feature=job.get("kind"), step=str(text)[:500])
        job["step"] = text
    return s


CANCEL_SLOW = 2.0       # seconds: a job still going this long after Cancel says what it's finishing (5.24.0)
CANCEL_GIVEUP = 20.0    # seconds: a job still going this long after Cancel ends as cancelled anyway (5.29.1)


def cancel_job(job: dict, pause: bool = False) -> bool:
    """Cancel (or pause) a job: the flag its code looks at, and every tool it started ended at once (procjob.kill).
    A job not running yet ends as cancelled straight away. If it's still going CANCEL_SLOW seconds later (one run of a
    model that can't be interrupted), its step says what it's finishing, so it never looks frozen. True if it did
    anything."""
    word = "Pausing" if pause else "Cancelling"
    if job["status"] == "paused" and not pause:
        job.update(status="cancelled", step="Cancelled", cancel=True, ended=time.time())   # paused: nothing running to stop
        job_logger(job)("Cancelled.")
        return True
    if job["status"] != "running":
        return False
    if pause:
        job["pause"] = True
    if not job.get("cancel"):
        job["_doing"] = job.get("step") or ""
        job["cancel_at"] = time.time()
    job["cancel"] = job["cancelling"] = True
    job["step"] = word
    procjob.kill(job["id"])

    def slow():
        if job["status"] == "running":
            doing = job.get("_doing") or ""
            job["step"] = f"{word} — finishing the current step" + (f" ({doing})" if doing else "")
            procjob.kill(job["id"])          # anything started since

    def give_up():
        # 5.29.1: still going (a step that never looks at Cancel, a tool that won't die): the job ends as cancelled
        # (or paused) for you now, and whatever that step finishes is thrown away. Before, it could say "Cancelling —
        # finishing the current step" for good, stuck in Home › Running now.
        if job["status"] == "running" and job.get("cancel"):
            procjob.kill(job["id"])
            job["detached"] = True
            w = "Paused" if job.get("pause") else "Cancelled"
            job.update(status=w.lower(), step=w, cancelling=False, ended=time.time())
            job_logger(job)(f"{w}. The step it was on is finishing in the background; what it makes is thrown away.")
    for delay, fn in ((CANCEL_SLOW, slow), (CANCEL_GIVEUP, give_up)):
        t = threading.Timer(delay, fn)
        t.daemon = True
        t.start()
    return True


def job_thread_alive(job: dict) -> bool:
    """The job's own thread is still going (a job Cancel gave up waiting for is finishing a step on its own)."""
    t = job.get("_thread")
    return bool(t is not None and t.is_alive())


def run_job(job, fn):
    def target():
        try:
            render_queue.background_priority()     # Keep the PC responsive: background work below normal (5.4.2)
            # 5.24.0: every tool the job starts is its own, so Cancel ends them at once (procjob)
            with procjob.scope(job["id"], lambda: bool(job.get("cancel"))):
                res = fn()
            if job.get("detached"):
                return                             # Cancel gave up waiting (5.29.1): it stays cancelled
            job["result"] = res
            job["status"] = "done"
            job["progress"] = 1.0
            job["step"] = "Done"
            job["ended"] = time.time()
            _export_alert(job, True)
        except Exception as e:
            if job.get("detached"):
                return
            if job.get("cancel") and not isinstance(e, engine.Cancelled):
                # a tool ended by Cancel fails the way a killed tool does ("FFmpeg failed"): it was cancelled
                e = engine.Cancelled()
            _job_ended(job, e)
        finally:
            job["cancelling"] = False
            diagnostics.event("job_finished", job_id=job["id"], feature=job.get("kind"), status=job.get("status"),
                              step=job.get("step"), seconds=round(time.time() - job["started"], 2))
            if job.get("status") == "done":
                diagnostics.duration("job:" + str(job.get("kind")), time.time() - job["started"], job_id=job["id"])
    t = threading.Thread(target=target, daemon=True)
    job["_thread"] = t
    t.start()


def _export_alert(job: dict, ok: bool) -> None:
    """5.46.0: a notification when an Export VOD or Segments export ends (notify.export_ended says when)."""
    import notify
    if job.get("kind") not in notify.LONG:
        return
    try:
        res = job.get("result") if isinstance(job.get("result"), dict) else {}
        name = job.get("name") or os.path.basename(str(res.get("path") or res.get("folder") or ""))
        notify.export_ended(job["kind"], name, ok, str(job.get("error") or ""), path=str(res.get("path") or res.get("folder") or ""))
    except Exception:
        pass


def _job_ended(job, e: Exception):
    """How a job that didn't finish ends: paused, cancelled, or an error said in its own words."""
    job["ended"] = time.time()
    if isinstance(e, engine.Cancelled):
        word = "Paused" if job.get("pause") else "Cancelled"
        job["status"] = word.lower()        # paused: Resume starts it again; downloads carry on where they stopped
        job["step"] = word
        job_logger(job)(word + ".")
        return
    job["status"] = "error"
    mem = memory_error(e)
    job["error"] = mem[1] if mem else str(e) or type(e).__name__
    _export_alert(job, False)
    job_logger(job)(f"Error: {job['error'].splitlines()[0]}")
    if not isinstance(e, RuntimeError):
        traceback.print_exception(e)
    # the job's last steps say what it was doing when it failed
    errorlog.record(f"job:{job.get('kind', '')}", job["error"], exc=e, step=job.get("step", ""),
                    log=" | ".join(job.get("log", [])[-8:]), job_id=job["id"])


# --------------------------------------------------------------------------
# project helpers
# --------------------------------------------------------------------------

def curve_preview(score, points: int = 1400) -> list:
    s = np.asarray(score, dtype=np.float32)
    if len(s) <= points:
        return s.round(2).tolist()
    edges = np.linspace(0, len(s), points + 1).astype(int)
    return [round(float(s[a:b].max()), 2) for a, b in zip(edges[:-1], edges[1:])]


SIGNAL_POINTS = 120


def home_signal(score, duration: float, clips: list) -> dict:
    """6.21.0: how loud a video was from start to end, small enough to keep in its meta.json for Home › Your streams:
    {"v": 120 levels 0-100, "clips": which of them hold a found clip that wasn't skipped}. {} when there's nothing to draw."""
    levels = curve_preview(np.nan_to_num(np.asarray(score, dtype=np.float32), posinf=0.0, neginf=0.0), SIGNAL_POINTS)
    if len(levels) < 2 or duration <= 0:
        return {}
    low, high = float(np.percentile(levels, 5)), max(levels)
    span = max(high - low, 1e-6)
    at = {min(len(levels) - 1, max(0, int((c["start"] + c["end"]) / 2 / duration * len(levels))))
          for c in clips if c.get("kind", "hype") != "gem" and c.get("state") != "skipped" and "start" in c and "end" in c}
    return {"v": [int(round(100 * min(1.0, max(0.0, (x - low) / span)))) for x in levels], "clips": sorted(at)}


def home_cover(clips: list) -> str:
    """The thumbnail that stands for the video on Home: its best clip's, by file name."""
    named = [(float(c.get("quality") or 0), m.group(1)) for c in clips
             if (m := re.match(r"^/files/\w+/thumbs/([\w.-]+\.jpg)$", c.get("thumb") or ""))]
    return max(named)[1] if named else ""


# ---- saving: your review of each VOD (project.json) and the render queue (queue.json)

QUEUE_FILE = str(paths.DATA_DIR / "queue.json")
_save_timers: dict = {}
_save_lock = threading.Lock()


def _pid_for(workdir: str) -> str:
    """The same VOD gets the same project id every time it's opened."""
    key = os.path.normcase(os.path.realpath(workdir)).encode("utf-8", "replace")
    return hashlib.sha1(key).hexdigest()[:8]


def save_project(pid: str):
    pr = projects.get(pid)
    if pr and pr.get("live"):
        save_live_moments(pr["live"], pr.get("workdir", ""))
        return
    if not pr or "analysis" not in pr:
        return
    try:
        data = json.loads(json.dumps(persist.project_payload(pr, _project_sig(pr))))
        data["missed"] = missed.explain(pr["analysis"], data, twitchclips.load(pr["workdir"]))
    except RuntimeError:            # a background job changed a clip mid-copy: try again in a moment
        save_project_soon(pid)
        return
    except (TypeError, ValueError) as e:
        print(f"  Couldn't save the project: {e}", flush=True)
        return
    try:
        persist.write_kept(os.path.join(pr["workdir"], "project.json"), data)      # 6.64.0: with a backup
        an = pr["analysis"]
        engine._save_meta(pr["workdir"], review=persist.summary(data["clips"]), cover=home_cover(data["clips"]),
                          signal=home_signal(an.score, an.duration, data["clips"]))
    except OSError as e:
        print(f"  Couldn't save the project: {e}", flush=True)
        return
    ledger.folder_saved(pr["workdir"])      # 6.1.0: the ledger reads the folder it just saved


# 6.45.0: one queue save at a time, from reading the queue to writing the file. Two at once (the usual delayed save
# and the one right before Post or Publish is pressed) could write in the wrong order, so an older copy landed last
# and the "Post may have been pressed" step was lost: after a crash in the next few seconds, the clip could post twice
_queue_save_lock = threading.Lock()


def save_queue():
    with _queue_save_lock:
        for i in range(3):
            try:
                with queue_lock:
                    data = json.loads(persist._dumps(persist.queue_payload(queue)))
                break
            except RuntimeError:      # 5.29.1: a render changed a clip while it was read: read it again, not lose the save
                if i == 2:
                    raise
                time.sleep(0.05)
        try:
            persist.write_kept(QUEUE_FILE, data)         # 6.63.0: with a backup, for a list that can't be read at the start
        except OSError as e:
            print(f"  Couldn't save the render queue: {e}", flush=True)


def _run_save(key, fn):
    with _save_lock:
        _save_timers.pop(key, None)
    try:
        fn()
    except Exception:
        errorlog.exc("save", what=key)


def _save_later(key, fn, delay: float):
    with _save_lock:
        old = _save_timers.pop(key, None)
        if old:
            old.cancel()
        t = threading.Timer(delay, _run_save, args=(key, fn))
        t.daemon = True
        _save_timers[key] = t
        t.start()


def save_live_moments(sid: str, workdir: str):
    """Every moment of live session sid, kept in its folder (livemoments.py): the saved stream brings them back."""
    if not sid or not workdir:
        return
    try:
        ds = [pr["clips"][0] for pr in list(projects.values()) if pr.get("live") == sid and pr.get("clips")]
        ds = json.loads(json.dumps(ds))
    except RuntimeError:            # a background job changed a clip mid-copy: try again in a moment
        _save_later(("live", sid), lambda: save_live_moments(sid, workdir), 1.0)
        return
    except (TypeError, ValueError) as e:
        print(f"  Couldn't save the live moments: {e}", flush=True)
        return
    try:
        livemoments.save(workdir, ds)
    except OSError as e:
        print(f"  Couldn't save the live moments: {e}", flush=True)
        return
    ledger.folder_saved(workdir)            # 6.1.0


def _live_dir_for(workdir: str, video: str, duration: float) -> str:
    """The live session a saved stream was recorded by ('' when it wasn't). Moved or copied somewhere else, the file
    opens with a project folder of its own (acquire.local_workdir) that doesn't know: the folder its first place
    had (the same file name) does, when it was a stream of the same length. The link is copied over then."""
    meta = engine._meta(workdir)
    if meta.get("live_dir"):
        return _live_folder(str(meta["live_dir"]))
    v = Path(video)
    name = v.parent.name if v.stem.lower() == "vod" and v.parent.name else v.stem
    here = os.path.normcase(os.path.abspath(workdir))
    full = samestream.FULL_VOD.fullmatch(v.stem)
    roots = locations.project_roots() or [WORKROOT]
    if full:
        # an Export VOD of it ("<title> (full VOD).mp4"): the whole stream from start to end, only its sound changed
        # (songs erased, words muted), so its moments are where the recording's are. Named after the project's title
        # as it was then ("11/30/2026" became "11302026"), so it's matched on letters and digits, and on length
        key = samestream.alnum(full.group(1))
        cands = [os.path.join(r, d) for r in roots for d in _listdir(r)]
    else:
        cands = [os.path.join(r, engine._slug(name)) for r in roots]
    for wd in cands:
        if os.path.normcase(os.path.abspath(wd)) == here:
            continue
        m = engine._meta(wd)
        live_dir = _live_folder(str(m.get("live_dir") or "")) if m.get("recorded_live") else ""
        if not live_dir:
            continue
        if full:
            names = {samestream.alnum(str(m.get("title") or "")), samestream.alnum(Path(str(m.get("source") or "")).stem)}
            if key not in names or not duration:
                continue
        elif os.path.basename(str(m.get("source") or "")).lower() != v.name.lower():
            continue
        if duration and abs(float(m.get("duration") or 0) - duration) > 2.0:
            continue
        engine._save_meta(workdir, recorded_live=True, live_dir=live_dir, vod_gaps=m.get("vod_gaps") or [])
        return live_dir
    return ""


def _same_stream(workdir: str, video: str) -> str:
    """6.52.0: the video being opened and the others of its stream (a VOD or recording, and its Export VOD) are one: what
    you did to the moments in whichever was used last comes along. Returns the stream: its own video's folder."""
    try:
        root, others = samestream.twins(locations.project_roots() or [WORKROOT], workdir, video,
                                        float(engine.probe(video).get("duration") or 0))
        if not others:
            return root
        for wd in others:
            if ("project", _pid_for(wd)) in _save_timers:
                save_project(_pid_for(wd))
        if samestream.norm(root) != samestream.norm(workdir) and not engine._meta(workdir).get("cleaned_from"):
            engine._save_meta(workdir, cleaned_from=root)
        came = samestream.take_review(workdir, others, _project_sig({"video": video}))
        if came:
            pid, old = _pid_for(workdir), _pid_for(came)
            with queue_lock:         # its finished clips are this one's now: not offered again as not rendered
                for it in queue:
                    if it.get("pid") == old and it.get("status") == "done":
                        it["pid"] = pid
            save_queue_soon()
        return root
    except Exception:       # noqa: BLE001  the video still opens, as a stream of its own
        errorlog.exc("samestream", what=os.path.basename(workdir))
        return workdir


def _live_folder(path: str) -> str:
    """A live session's folder, also after the Projects folder moved (Settings › Storage): the same folder name in
    one of the project folders. '' when it's gone."""
    if not path:
        return ""
    if os.path.isdir(path):
        return path
    for root in locations.project_roots() or [WORKROOT]:
        p = os.path.join(root, os.path.basename(os.path.normpath(path)))
        if os.path.isdir(p):
            return p
    return ""


def _listdir(root: str) -> list:
    try:
        return os.listdir(root)
    except OSError:
        return []


def _queued_moments(live_dir: str) -> dict:
    """The render queue's items for a live session's moment videos, by video path (what livefind.recover keeps)."""
    key = os.path.normcase(os.path.abspath(live_dir))
    with queue_lock:
        return {it["video"]: dict(it) for it in queue if it.get("video") and it.get("workdir")
                and os.path.normcase(os.path.abspath(it["workdir"])) == key}


def _live_clips(pid: str, workdir: str, taken: Optional[set] = None, check=lambda: None, log=lambda m: None) -> list:
    """A saved live stream: the moments found while it was live, as its clips (live_moment: the moment's number in
    the session). Sessions before 5.8.1 kept no times, so their moments are found in the stream by their sound."""
    pr = projects[pid]
    an = pr["analysis"]
    live_dir = _live_dir_for(workdir, pr["video"], float(an.duration or 0))
    if not live_dir:
        return []
    raw, gaps = livemoments.load(live_dir), engine._meta(workdir).get("vod_gaps") or ()
    if not raw:
        try:
            raw = livefind.recover(live_dir, pr["video"], getattr(an, "score", None), _queued_moments(live_dir),
                                   check=check, log=log)
        except engine.Cancelled:
            raise
        except Exception:
            errorlog.exc("live:recover", what=live_dir)
            raw = []
        gaps = ()                   # found in the saved stream itself
    ms = livemoments.to_vod(raw, an.duration, gaps)
    if not ms:
        return []
    score = getattr(an, "score", None)

    def score_at(m: dict) -> float:
        if m.get("score") is not None or score is None or not len(score):
            return float(m.get("score") or 0)
        return float(score[min(max(int(m["peak"]), 0), len(score) - 1)])
    clips = [analysis.Clip(0, m["start"], m["end"], m["peak"], score_at(m), m.get("reason") or "Found while it was live",
                           m.get("feat"), quality=int(m.get("quality") or 0), parts=m.get("parts")) for m in ms]
    _number(pr, clips, taken=set(taken or ()))
    ds = clip_dicts(pid, clips)
    for d, m in zip(ds, ms):
        d.update({k: v for k, v in m.items() if k not in ("start", "end", "peak", "score")})
        d["orig"] = [d["start"], d["end"]]
        if d.get("listened"):       # 6.52.0: heard while it was live, so its content flags are there at once
            checkflow.check(d, None, pr["info"].get("has_audio", True))
    return ds


def _live_found(pid: str, have: list, count: int, length: float, progress=None) -> list:
    """5.17.0: the saved stream's own scan, less the moments already in have (the live ones win: a moment found
    both ways keeps what you did to it while it was live)."""
    pr = projects[pid]
    found = livemoments.merge_out(_pick(pr, count, length), have)
    _number(pr, found, taken={d["id"] for d in have if d.get("id") is not None})
    return clip_dicts(pid, found, progress=progress) if found else []


def _merge_live_into_saved(pid: str, workdir: str, count: int, length: float, check, log):
    """A saved live stream reviewed before 5.17.0 had either its live moments or a scan of its own, never both:
    the other half joins once, as clips to review. Nothing you did to a clip changes, and a clip you removed stays
    removed."""
    pr = projects[pid]
    pr["live_merged"] = True
    if not _live_dir_for(workdir, pr["video"], float(pr["analysis"].duration or 0)):
        return
    have = list(pr["clips"]) + list(pr.get("removed") or [])
    live = livemoments.merge_out(_live_clips(pid, workdir, taken={d["id"] for d in pr["clips"]}, check=check, log=log),
                                 have)
    found = _live_found(pid, have + live, int(pr.get("count") or count), float(pr.get("length") or length))
    for d in live + found:
        d["len_mode"] = pr.get("length", length)
    if live or found:
        pr["clips"] = sorted(pr["clips"] + live + found, key=lambda d: d["start"])
        regrade(pr)
        log(f"Added {len(live)} moment{'s' if len(live) != 1 else ''} found while it was live and "
            f"{len(found)} more from scanning the recording, to review.")


def save_project_soon(pid: str, delay: float = 1.0):
    live = (projects.get(pid) or {}).get("live")        # a live session's moments are in one file: one save for them all
    _save_later(("live", live) if live else ("project", pid), lambda: save_project(pid), delay)


def save_queue_soon(delay: float = 0.3):
    _save_later(("queue",), save_queue, delay)


def flush_saves():
    """Write everything that's waiting to be saved, right now (used when quitting)."""
    with _save_lock:
        pending = list(_save_timers.values())
        _save_timers.clear()
    for t in pending:
        t.cancel()
        _run_save(*t.args)
    save_queue()


TX_MARGIN = 8.0   # seconds transcribed around each clip: trims keep captions, and cuts can move to a sentence


def _chat_near(pr: dict, start: float, end: float) -> list:
    """The real chat (no bots, commands or notices) reacting to start..end. Chat is in time order, so
    only that stretch is looked at: filtering all of a long stream's chat for every clip took 0.15 s
    a clip twice over (measured: 67k messages, 60 clips, 18 s of the scan)."""
    chat = pr.get("chat") or []
    d = pr.get("chat_delay", 6.0)
    a = bisect.bisect_left(chat, start + d - 2, key=lambda m: m[0])
    b = bisect.bisect_right(chat, end + d + 8, key=lambda m: m[0])
    return [m for m in chatsignal.human(chat[a:b]) if isinstance(m[1], str)]


def _chat_title(pr: dict, start: float, end: float) -> str:
    """Settings › Titles: a title from a phrase many chatters typed around the clip ('' if none)."""
    msgs = [(m[1], m[2] if len(m) > 2 else "") for m in _chat_near(pr, start, end)]
    es = getattr(pr.get("analysis"), "_emotes", None)
    names = set(getattr(es, "lower", None) or {}) if es else set()
    # titles-v2: the stream's title and game typed back ("NMSBoxing") aren't about the moment
    meta = engine._meta(pr["workdir"]) if pr.get("workdir") else {}
    avoid = (meta.get("title") or pr.get("title", ""), engine.game_at(meta, start), _streamer_name(pr))
    return chattitles.find(msgs, names | set(analysis.HYPE), _streamer_name(pr), avoid)["title"]


TITLE_PREFS = str(paths.DATA_DIR / "titles.json")


def title_prefs() -> dict:
    """Settings › Titles and captions: which title goes on new clips, and hashtags on or off."""
    d = persist.read_json(TITLE_PREFS, {}) or {}
    return {"pick": d.get("pick") if d.get("pick") in ("a", "b") else "a", "hashtags": bool(d.get("hashtags", True)),
            "chat_titles": bool(d.get("chat_titles", True))}


def set_title_prefs(body: dict) -> dict:
    cur = title_prefs()
    if body.get("pick") in ("a", "b"):
        cur["pick"] = body["pick"]
    if "hashtags" in body:
        cur["hashtags"] = bool(body["hashtags"])
    if "chat_titles" in body:
        cur["chat_titles"] = bool(body["chat_titles"])
    try:
        persist.write_json(TITLE_PREFS, cur)
    except OSError:
        pass
    return cur


def _streamer_name(pr: dict) -> str:
    """Who this is, for titles, captions and hashtags: the name you typed, else the streamer. A YouTube channel of a
    streamer Clip Radar knows is that streamer (6.13.0), so their videos get the same name and tags as their streams."""
    return pr.get("streamer_display") or _channel_owner(pr) or pr.get("streamer") or ""


def _channel_owner(pr: dict) -> str:
    """The streamer whose YouTube channel this video is from, '' for any other video. Looked up once per video."""
    source = str(pr.get("source") or "")
    handle = str(pr.get("streamer") or "")
    if "youtu" not in source.lower() and not handle.startswith("@"):
        return ""
    import streamers
    had = pr.get("_owner")
    if had and had[0] == streamers.VERSION[0]:
        return had[1]
    if not handle:                      # a stream clipped live from youtube.com/@name/live
        m = re.search(r"youtube\.com/(@[\w.\-]+)", source, re.I)
        handle = m.group(1) if m else ""
    uploader = str(engine._meta(pr["workdir"]).get("uploader") or "") if pr.get("workdir") else ""
    version = streamers.VERSION[0]
    who = streamers.creator(handle, uploader, str(pr.get("title") or "")) if handle or uploader else ""
    pr["_owner"] = (version, who)
    return who


def _viewer_titles(pr: dict, start: float, end: float) -> list:
    """4.47: the titles viewers gave their clips of this stretch of a Twitch VOD (twitchclips.titles_near).
    The saved list is read once per change of the file, not once per clip."""
    wd = pr.get("workdir")
    if not wd:
        return []
    path = os.path.join(wd, twitchclips.FILE)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return []
    cache = pr.get("_vclip_titles")
    if not cache or cache[0] != mt:
        cache = (mt, twitchclips.load(wd))
        pr["_vclip_titles"] = cache
    meta = engine._meta(wd)
    return twitchclips.titles_near(cache[1], start, end, _streamer_name(pr), meta.get("title") or pr.get("title", ""))


def _title_clip(pr: dict, d: dict, words_abs: list, used: set):
    rel = [{"start": w["start"] - d["start"], "end": w["end"] - d["start"], "word": w["word"]}
           for w in words_abs if d["start"] - 0.2 <= w["start"] <= d["end"]]
    tp = title_prefs()
    ct = _chat_title(pr, d["start"], d["end"]) if tp["chat_titles"] else ""
    if not ct and tp["chat_titles"] and pr.get("yt"):
        ct = ytextra.comment_title(pr["yt"], d["start"], d["end"], _streamer_name(pr))   # a YouTube video's comments
    vt = _viewer_titles(pr, d["start"], d["end"]) if tp["chat_titles"] else []
    meta = engine._meta(pr["workdir"]) if pr.get("workdir") else {}
    # who said what (each chatter counts once for the mood and the topic), and the game at the clip (4.36)
    info = titles.generate(rel, _chat_near(pr, d["start"], d["end"]),
                           peak_rel=d.get("peak", d["start"]) - d["start"], used=used,
                           streamer=_streamer_name(pr), with_tags=tp["hashtags"], pick=tp["pick"], chat_title=ct,
                           platform=_origin(pr)["platform"] if pr.get("workdir") else "twitch",
                           game=engine.game_at(meta, float(d.get("peak", d["start"]))), category=meta.get("category", ""),
                           viewer_titles=vt)
    # 5.23.0: written the way you write yours (titlelearn.py: from how you changed the titles and captions it gave)
    info = titlelearn.apply(info, _streamer_name(pr), used)
    cfg = safety.load_config()
    if not d.get("user_title") and not d.get("userTitle"):
        d["title"] = safety.mask_text(info["title"], cfg)
        d["post"] = safety.mask_text(info["post"], cfg)
    # both title options, the description and the tags are kept with the clip (and saved with the VOD)
    d["title_a"] = safety.mask_text(info["title_a"], cfg)
    d["title_b"] = safety.mask_text(info["title_b"], cfg)
    d["title_b_named"] = info["title_b_named"]
    d["description"] = safety.mask_text(info["description"], cfg)
    # Settings › Hashtags › In post captions: the clip's own tags plus your defaults (all posts, this
    # streamer, this platform)
    d["hashtags"] = hashtags.post_tags(info["hashtags"], _streamer_name(pr), exports.load()["preset"])
    if not d.get("user_title") and not d.get("userTitle"):
        d["post"] = safety.mask_text(titles.compose(info["description"], d["hashtags"], tp["hashtags"]), cfg)
    d["titles"] = [safety.mask_text(t, cfg) for t in info["titles"]]
    d["auto_title"] = safety.mask_text(info["title"], cfg)        # what it gave, to learn from what you keep (5.23.0)
    # 5.9.0: where the titles came from, so a posted clip records whether its title was a line said on stream,
    # viewers' or chat's (performance.title_from)
    d["title_src"] = {"said": safety.mask_text(info["quote"], cfg) if info["quote"] else "",
                      "viewer": safety.mask_text(info["viewer_title"], cfg) if info["viewer_title"] else "",
                      "chat": safety.mask_text(info["chat_title"], cfg) if info["chat_title"] else ""}
    d["vibe"] = info["vibe"]
    d["emoji"] = info["emoji"]
    if cfg.get("auto", True) or d.get("safety"):
        checkflow.check(d, cfg, pr["info"].get("has_audio", True))
    # 4.36: the titles and the caption, so the next clips get others (only the title on the video was, and
    # every clip of one mood got the same title B and caption).
    # B only when it's a title with the streamer's name in it: that's its own pool, while an unnamed B is one of
    # title A's and used them up twice as fast (a video without chat or words repeated its titles)
    used.update(t.lower() for t in (d["title"], info["title_a"], info["title_b"] if info["title_b_named"] else "",
                                    info["description"]) if t)


def rescan_all():
    """Content-check settings changed: check every clip that was checked before again.
    Decisions made under different rules come back for review (checkflow handles that)."""
    cfg = safety.load_config()
    for pid, pr in list(projects.items()):
        for d in pr.get("clips", []) + pr.get("gems", []):
            if d.get("listened") and (d.get("safety") or cfg.get("auto", True)):
                checkflow.check(d, cfg, pr["info"].get("has_audio", True))
        save_project_soon(pid)


THUMB_WORKERS = 4


def clip_dicts(pid: str, clips: list, kind: str = "hype", progress=None) -> list:
    pr = projects[pid]
    tdir = os.path.join(pr["workdir"], "thumbs")
    os.makedirs(tdir, exist_ok=True)
    ds = [asdict(c) if not isinstance(c, dict) else dict(c) for c in clips]
    at = [d["start"] + (d["end"] - d["start"]) * 0.6 for d in ds]
    names = [f"t_{pr.get('thumb_prefix', '')}{int(t)}.jpg" for t in at]

    def thumb(job: tuple):
        name, t = job
        path = os.path.join(tdir, name)
        if not os.path.exists(path):
            try:
                analysis.make_thumb(pr["video"], t, path, exact=False)
            except Exception:
                pass
    # each FFmpeg spends most of its time opening the video (a long VOD's index), not decoding, so a few
    # at once go much faster (measured: 60 thumbnails of a 9-hour VOD, 24 s one by one, 11 s four at once).
    # One job per file name: two clips can share a thumbnail
    todo = dict(zip(names, at)).items()
    made = [0]
    lock = threading.Lock()

    def thumb_counted(job: tuple):
        thumb(job)
        if progress:
            with lock:
                made[0] += 1
                progress(made[0] / max(1, len(todo)))
    with ThreadPoolExecutor(THUMB_WORKERS) as ex:
        list(ex.map(thumb_counted, todo))
    out, used = [], set()
    for d, name in zip(ds, names):
        d["thumb"] = f"/files/{pid}/thumbs/{name}"
        d["pid"] = pid
        d["vod"] = f"/vod/{pid}"
        d.setdefault("words", [])
        d.setdefault("listened", False)
        d.setdefault("kind", kind)
        d.setdefault("foundBy", VERSION)        # 6.14.0: which version found it, for History › How they did
        d.setdefault("orig", [d["start"], d["end"]])       # the cut as found, for "Restore original cut"
        d["fps"] = pr["info"].get("fps", 30.0)
        # quick first title from chat alone; replaced once the clip has been listened to
        _title_clip(pr, d, [], used)
        if not d["listened"] and pr["info"].get("has_audio", True):
            d.pop("safety", None)       # 6.52.0: nothing was heard yet: "Nothing flagged" would be a guess
        out.append(d)
    return out


def _origin(pr: dict) -> dict:
    """Where the video came from: platform, what kind of video, who made it, and links back to it."""
    m = engine._meta(pr.get("workdir", ""))
    c = sources.classify(m.get("source") or pr.get("source") or "")
    plat = m.get("platform") or c["platform"]
    return {"platform": plat, "platform_label": sources.PLATFORMS.get(plat, "Web"),
            "kind": m.get("kind") or c["kind"], "label": m.get("label") or c["label"],
            "uploader": m.get("uploader", ""), "uploaded": m.get("uploaded", ""),
            "url": m.get("source") or pr.get("source", ""), "start": float(m.get("start") or 0),
            "link": sources.link_template(m)}


def project_view(pid: str) -> dict:
    pr = projects[pid]
    an = pr["analysis"]
    return {
        "pid": pid, "title": pr["title"], "source": pr["source"], "duration": an.duration,
        "width": pr["info"]["width"], "height": pr["info"]["height"],
        "has_chat": an.has_chat, "has_audio": an.has_audio, "chat_count": len(pr["chat"]),
        "chat_weight": an.chat_weight_pct, "chat_stats": an.chat_stats or {},
        "events": an.has_events, "estimate": analysis.estimate(an),
        "streamer": pr.get("streamer", ""), "streamer_name": _streamer_name(pr),
        "learning": learning.describe(pr.get("streamer", "")),
        "curve": curve_preview(an.score), "clips": pr["clips"], "gems": pr.get("gems", []),
        "deep": listening.deep_status(pr), "length_mode": pr.get("length", 0),
        "vod": f"/vod/{pid}", "vcodec": pr["info"].get("vcodec", ""),
        "ext": os.path.splitext(pr["video"])[1].lower(),
        "settings": {"count": pr.get("count", 0), "length": pr.get("length", 0),
                     "chat_weight": an.chat_weight_pct},
        "restored": bool(pr.get("restored")),
        "pick_note": pr.get("pick_note", ""),
        "review": persist.summary(pr["clips"]),
        "detect": pr.get("detect") or detect.settings({}),
        "detect_text": detect.describe(pr.get("detect") or {}, an.chat_delay if getattr(an, "delay_sure", False) else None,
                                       an.has_chat),
        "chat_delay": an.chat_delay,
        "origin": _origin(pr),
        "emotes_known": getattr(an, "emotes_known", 0),
        "presets": [{"key": k, "label": v["label"], "hint": v["hint"], "chat": v["chat"], "min": v["min"], "max": v["max"]}
                    for k, v in detect.PRESETS.items()],
    }


def _pick(pr: dict, count: int, length: float, det: Optional[dict] = None) -> list:
    an = pr["analysis"]
    pr["count"] = count
    det = det or pr.get("detect") or detect.settings({})
    tr = learning.trim_offsets(pr.get("streamer", ""))
    clips = analysis.pick_clips(an, count=count, length=length, chat=pr["chat"], chat_delay=pr["chat_delay"],
                              adjust=learning.adjuster(pr.get("streamer", "")),
                              min_len=det["min_len"], max_len=det["max_len"], sensitivity=det["sensitivity"],
                              back=detect.preset(det["preset"])["back"], offsets=(tr["start"], tr["end"]))
    # a number you chose is never cut short quietly
    pr["pick_note"] = (f"Found {len(clips)} of the {count} clips you asked for: that's every separate moment "
                       "in this video that stands out at all." if 0 < len(clips) < count else "")
    return clips


def regrade(pr: dict):
    """Score every clip in the list against the stream and each other (analysis.grades): run whenever the
    list changes, and on reopening a project saved before the scores were graded this way."""
    cs = [c for c in pr.get("clips", []) if c.get("kind", "hype") == "hype" and not c.get("whole")]   # a whole video has no score
    if cs and pr.get("analysis") is not None:
        for c, q in zip(cs, analysis.grades(pr["analysis"], [float(c.get("score") or 0) for c in cs])):
            c["quality"] = q


def _number(pr: dict, clips: list, kind: str = "hype", taken: Optional[set] = None):
    """Give engine.Clips their lasting numbers (the same moment keeps its number for good)."""
    taken = set() if taken is None else taken
    book = pr.setdefault("book", {"next": 1, "moments": []})
    for c in clips:
        c.id = persist.number_for(book, c.start, c.end, c.peak, kind, taken)
        taken.add(c.id)


def add_clip(pid: str, t: float, length: float = 0) -> dict:
    """A clip around second t, as long as asked or (0) ending where the moment does (Moments' timeline, History's search)."""
    pr = projects[pid]
    an = pr.get("analysis")
    if an is None:
        raise RuntimeError("This video has no saved moment analysis. Open the recording with Find clips first.")
    if length > 0:
        length = min(length, an.duration)
        start = max(0.0, min(t - length * 0.5, an.duration - length))
        end = min(an.duration, start + length)
    else:
        bounds = pr.get("detect") or detect.settings({})
        start, end, _ = analysis.smart_bounds(an, t, min_len=bounds["min_len"], max_len=bounds["max_len"])
    sc = an.score[int(min(max(t, 0), len(an.score) - 1))]
    clip = analysis.Clip(0, round(start, 2), round(end, 2), t, round(float(sc), 2), "Added by you",
                       analysis.clip_features(an, start, end, t, pr["chat"], engine.chat_times(pr["chat"]),
                                            pr["chat_delay"]))
    _number(pr, [clip], "hype", {c["id"] for c in pr["clips"] + pr.get("gems", [])})
    d = clip_dicts(pid, [clip])[0]
    d["manual"] = True
    d["kind"] = "hype"
    d["parts"] = detect.breakdown(an, t)
    pr["clips"].append(d)
    regrade(pr)
    learning.record_added(pr.get("streamer", ""))
    save_project_soon(pid)
    return d


def _project_sig(pr: dict) -> str:
    """Which video a saved review belongs to: its size, so downloading the same VOD again still matches."""
    try:
        return str(os.path.getsize(pr["video"]))
    except OSError:
        return ""


def _revive(pid: str, d: dict) -> dict:
    """A clip from project.json, ready for the app again."""
    d = dict(d)
    d["pid"] = pid
    d["vod"] = f"/vod/{pid}"
    d["thumb"] = re.sub(r"^/files/\w+/", f"/files/{pid}/", d.get("thumb", ""))
    pr = projects[pid]
    m = re.match(r"^/files/\w+/thumbs/([\w.-]+)$", d["thumb"])
    if m and not os.path.exists(os.path.join(pr["workdir"], "thumbs", m.group(1))):
        try:                     # thumbnails go with Delete VODs; make them again
            os.makedirs(os.path.join(pr["workdir"], "thumbs"), exist_ok=True)
            analysis.make_thumb(pr["video"], d["start"] + (d["end"] - d["start"]) * 0.6,
                              os.path.join(pr["workdir"], "thumbs", m.group(1)), exact=False)
        except Exception:
            pass
    d.setdefault("kind", "hype")
    d.setdefault("words", [])
    d["fps"] = pr["info"].get("fps", 30.0)
    if not d.get("listened") and pr["info"].get("has_audio", True):
        d.pop("safety", None)           # saved before 6.52.0 as "Nothing flagged" with nothing heard
    if isinstance(d.get("safety"), dict) and "status" not in d["safety"]:
        checkflow.refresh(d, None, pr["info"].get("has_audio", True))     # saved by 3.2: add statuses
    return d


_dl_cond = threading.Condition()
_dl_running = [0]


class _download_slot:
    """Settings › Performance › Downloads at once: wait for a free slot before downloading (0 = no limit)."""

    def __init__(self, job, step, check):
        self.job, self.step, self.check = job, step, check

    def __enter__(self):
        with _dl_cond:
            while 0 < exports.load()["downloads"] <= _dl_running[0]:
                self.step("Waiting for another download to finish")
                self.check()
                _dl_cond.wait(1.0)
            _dl_running[0] += 1
        self.step("Getting the VOD")
        return self

    def __exit__(self, *a):
        with _dl_cond:
            _dl_running[0] -= 1
            _dl_cond.notify_all()
        return False


# an X post this short is taken as a clip someone already cut (Home › It's already a clip: Automatic)
PRECUT_AUTO_MAX = 180.0
PRECUT_MAX = 15 * 60            # the longest video used whole when you say it's already a clip


def _precut(body: dict, s, an) -> bool:
    """Use the whole video as the one clip? Yes when you say so (Home › It's already a clip), or, by
    default, for a short X video with no chat: X posts are mostly clips cut from a stream already."""
    whole = body.get("whole", "auto")
    if whole is True or whole == "yes":
        if an.duration > PRECUT_MAX:
            raise RuntimeError(f"This video is {engine.fmt_ts(an.duration)} long, too long to be one clip "
                               f"(up to {PRECUT_MAX // 60} minutes). Untick \"It's already a clip\" to find the moments in it.")
        return True
    if whole in (False, "no"):
        return False
    return (s.info or {}).get("platform") == "x" and an.duration <= PRECUT_AUTO_MAX and not s.chat


def _whole_asked(body: dict) -> bool:
    """Home › It's already a clip: Already a clip. There are no moments to find in it."""
    return body.get("whole") is True or body.get("whole") == "yes"


def _screen_chat_soon(workdir: str, video: str, log, check):
    """screenchat.ensure() on a thread of its own, as part of this job (Cancel ends it). 6.20.0: never shared through
    _Soon.start: a video resumed while the paused job's was still stopping took that one over, and was cancelled with it."""
    import acquire
    go = procjob.bind(lambda: screenchat.ensure(workdir, video, float(engine.probe(video)["duration"] or 0), log, check=check))
    soon = acquire._Soon(lambda _s: go())
    soon._t.start()
    return soon


# where each part of opening a video ends on its bar: the download (with joining it), then finding moments;
# thumbnails take the rest. Measured on a 9-hour Twitch VOD: about 13 minutes downloading, 3 finding
# moments (the sound is listened to during the download), 11 s of thumbnails.
ANALYZE_SHARES = (0.78, 0.97)


def _platform(src: str) -> str:
    """twitch, youtube, x, local (a file on this PC) or other: for the Outcome lines."""
    try:
        return sources.classify(src)["platform"] or "other"
    except Exception:
        return "other"


def do_analyze(job, body: dict):
    log, step, check = job_logger(job), job_step(job), job_check(job)
    src = (body.get("source") or "").strip()
    if not src:
        raise RuntimeError("Paste a Twitch, YouTube or X video link, or the path to a video file.")
    timer = timing.Timer("open")
    step = timer.marking(step)
    step("Getting the VOD")
    # The bar: downloading, then finding moments, then thumbnails (ANALYZE_SHARES). A file on this PC or a
    # VOD downloaded before has no download part, so finding moments gets the whole bar instead of
    # jumping straight to 62% and starting from there.
    dl_share, an_end = ANALYZE_SHARES
    downloading = [False]
    dl_bar = job_progress(job, 0.0, dl_share)

    def dl_progress(x: float):
        if x < 1.0:
            downloading[0] = True
        if downloading[0]:
            dl_bar(x)
    platform = _platform(src)
    try:
        with _download_slot(job, step, check), twitchauth.cookie_file() as cookie:
            s = engine.acquire(src, WORKROOT, chat_file=body.get("chat_file") or "",
                               max_height=int(body.get("max_height", 1080)),
                               cookies_browser=body.get("cookies") or "", cookie_file=cookie,
                               log=log, progress=dl_progress, step=step, check=check,
                               early_sound=True, events=bool(body.get("events", True)))
    except Exception as e:
        if platform != "local":         # a file on this PC isn't a download
            outcome.log("download", "cancelled" if isinstance(e, engine.Cancelled) else "failed", platform=platform,
                        step=outcome.step_name(job.get("step", "")))
        raise
    if platform != "local":
        outcome.log("download", "ok", platform=platform, fresh=downloading[0])     # fresh: not downloaded before
    step("Finding the best moments")
    stream = _same_stream(s.workdir, s.video)
    # a VOD you opened before keeps its own detection settings; otherwise use what was asked for
    saved = persist.load_project(os.path.join(s.workdir, "project.json"), _project_sig({"video": s.video}))
    asked = dict(body.get("detect") or {})
    if "chat_delay" in body and "chat_delay" not in asked:
        asked["chat_delay"] = body["chat_delay"]
    det = detect.settings(((saved or {}).get("settings") or {}).get("detect") or asked)
    es = None
    if body.get("emotes", True) and s.chat:
        step("Loading 7TV, BTTV and FFZ emotes")
        es = emotes.for_channel(engine._meta(s.workdir).get("streamer_id", ""), s.streamer, log)
        step("Finding the best moments")
    # 6.16.0: no chat of its own (a VOD reposted to YouTube): the chat left in its picture, looked for while the sound is
    # listened to. A video opened before keeps the ranking its clips were found with
    onscreen = None
    if not s.chat and not saved and body.get("screen_chat", True) and not _whole_asked(body):
        onscreen = _screen_chat_soon(s.workdir, s.video, log, check)
    an = analysis.analyze_cached(s.workdir, s.video, s.chat, chat_delay=det["chat_delay"],
                               chat_weight_pct=float(body.get("chat_weight", detect.preset(det["preset"])["chat"])),
                               log=log, progress=job_progress(job, dl_share if downloading[0] else 0.0, an_end), check=check,
                               events=bool(body.get("events", True)), emote_set=es,
                               weights=detect.preset(det["preset"]), sound=s.sound)
    if onscreen is not None:
        if not onscreen.done():
            step("Reading the chat in the picture")
        found = onscreen.wait(check)
        if found and found.get("found"):
            step("Finding the best moments")
            screenchat.apply(an, found)
            an.combine(an.chat_weight_pct)
    delay = an.chat_delay
    pid = _pid_for(s.workdir)
    old = projects.get(pid)
    if old:      # opened again while it was still open: stop its background work first
        for k in ("listen_job", "deep_job"):
            j = jobs.get(old.get(k, ""))
            if j and j["status"] == "running":
                cancel_job(j)
    info = engine.probe(s.video)
    length = float(body.get("length", 0) or 0)
    count = int(body.get("count", 0) or 0)
    projects[pid] = {"video": s.video, "chat": ChatStore(s.chat, s.workdir),
                     "title": s.title, "workdir": s.workdir,
                     "analysis": an, "info": info, "clips": [], "chat_delay": delay,
                     "source": src, "clips_ver": 0, "streamer": s.streamer, "length": length,
                     "count": count, "tx_lock": threading.Lock(), "gems": [], "detect": det,
                     "book": {"next": 1, "moments": []}, "stream": samestream.norm(stream)}
    pr = projects[pid]
    pr["streamer_display"] = engine._meta(s.workdir).get("streamer_display", "")
    if s.streamer.startswith("@") and _channel_owner(pr):
        import streamers
        streamers.link_soon(s.streamer, str(engine._meta(s.workdir).get("uploader") or ""))     # one person on Streamers too
    pr["yt"] = ytextra.load(s.workdir)        # a YouTube video: Most replayed, comments, captions
    engine._save_meta(s.workdir, duration=an.duration)
    listening._load_transcripts(pr)
    est = analysis.estimate(an)
    if saved:
        # opened before: bring back the clips, their numbers and everything you did to them
        st = saved.get("settings") or {}
        pr["count"] = int(st.get("count", count) or 0)
        pr["length"] = float(st.get("length", length) or 0)
        an.combine(float(st.get("chat_weight", an.chat_weight_pct)), detect.preset(det["preset"]))
        pr["book"] = saved.get("book") or pr["book"]
        pr["clips"] = [_revive(pid, d) for d in saved["clips"]]
        regrade(pr)
        pr["gems"] = [_revive(pid, d) for d in saved.get("gems", [])]
        pr["removed"] = [dict(d, pid=pid) for d in saved.get("removed", [])]
        pr.update(deep_done=bool(saved.get("deep_done")), deep_model=saved.get("deep_model", ""),
                  deep_lang=saved.get("deep_lang", ""), restored=True)
        r = persist.summary(pr["clips"])
        log(f"Picked up where you left off: {r['kept']} kept, {r['skipped']} skipped, {r['todo']} to review.")
        if not saved.get("live_merged"):
            _merge_live_into_saved(pid, s.workdir, count, length, check, log)
        else:
            pr["live_merged"] = True
    elif _precut(body, s, an):
        # already a clip (an X post someone cut, a clip you saved): the whole video is the one clip, ready
        # for captions and a layout; nothing to find
        sc = round(float(an.score.max()) if len(an.score) else 0.0, 2)
        clips = [analysis.Clip(0, 0.0, round(an.duration, 2), round(an.duration / 2, 2), sc, "The whole video (already a clip)",
                             analysis.clip_features(an, 0.0, an.duration, an.duration / 2))]
        _number(pr, clips)
        step("Making thumbnails")
        pr["clips"] = clip_dicts(pid, clips, progress=job_progress(job, an_end, 1.0))
        for d in pr["clips"]:
            d.update(len_mode=0, manual=True, whole=True)
        pr["precut"] = True
        pr["pick_note"] = ("This video is already a clip, so it's one clip from start to end. "
                           "Add captions and pick a layout, then Keep and render.")
        log(f"Already a clip ({engine.fmt_ts(an.duration)}): using the whole video, no moments to find.")
    elif live_ds := _live_clips(pid, s.workdir, check=check, log=log):
        # a stream saved while it was live: the moments it found then, kept, skipped and titled as you left them,
        # and the ones this scan finds that it didn't (5.17.0)
        timer.mark("Picking clips")
        step("Making thumbnails")
        found = _live_found(pid, live_ds, count, length, progress=job_progress(job, an_end, 1.0))
        pr["clips"] = sorted(live_ds + found, key=lambda d: d["start"])
        for d in pr["clips"]:
            d["len_mode"] = length
        regrade(pr)
        pr["live_merged"] = True
        log(f"Brought back the {len(live_ds)} moment{'s' if len(live_ds) != 1 else ''} found while it was live"
            + (f", and found {len(found)} more." if found else "."))
    else:
        timer.mark("Picking clips")
        clips = _pick(pr, count, length)
        _number(pr, clips)
        step("Making thumbnails")
        pr["clips"] = clip_dicts(pid, clips, progress=job_progress(job, an_end, 1.0))
        for d in pr["clips"]:
            d["len_mode"] = length
        if clips:
            log(f"Found {len(clips)} clip{'s' if len(clips) != 1 else ''} worth a look "
                f"(about {est['strong']} strong moment{'s' if est['strong'] != 1 else ''} in this stream).")
        else:
            log("Nothing stood out strongly. Click the timeline to add clips yourself.")
        tuned = sum(1 for c in clips if abs(c.tuned) > 0.05)
        if tuned:
            log(f"Ranking tuned to what you kept and skipped before ({learning.describe(s.streamer)['using']}).")
    pr["live_dir"] = samestream.norm(_live_dir_for(s.workdir, s.video, float(an.duration or 0)))
    save_project_soon(pid, 0.1)
    if not saved:
        previews._warm_framing(pr)
    model, lang = listening._deep_model(body.get("deep_model") or "auto"), body.get("language") or ""
    if saved and pr["deep_done"] and pr["gems"]:
        pass                                    # quiet gems came back with the project
    elif listening._covered(pr, model, lang) >= 0.98:
        listening._update_gems(pid, model, lang)          # deep scanned before: the quiet gems are ready right away
        pr.update(deep_done=True, deep_model=model, deep_lang=lang)
    elif body.get("deep_scan"):
        try:
            listening.start_deep_scan(pid, model, lang)
        except RuntimeError as e:
            log(f"Deep scan skipped: {e}")
    timer.name = s.title
    timer.done()
    # Export VOD's Clear list (5.8.8): a video taken off its list stays off when it comes back after a restart;
    # opened on Home again, it's back on the list
    if body.get("restored") and session.vodx_hidden(s.workdir):
        pr["vodx_hidden"] = True
    elif not body.get("restored"):
        session.unhide_vodx(s.workdir)
    if "obs_version" not in job:  # automatic imports are in Recent; never reopen unattended outside the writer guard
        session.remember_vod(body, s.video, s.workdir)
    return project_view(pid)


# ---- learning from what you keep, skip and post

def _find_clip(pr: dict, cid) -> Optional[dict]:
    for d in pr.get("clips", []) + pr.get("gems", []):
        if d.get("id") == cid:
            return d
    return None


def autopilot_record(pid: str, cid) -> Optional[list]:
    """What automation did with one clip (/api/autopilot/<pid>/<cid>): the clip's record and its queue items',
    merged by time, oldest first. A project that isn't loaded (after a restart) still has its queue items'.
    None: no such clip, loaded or queued."""
    pr = projects.get(pid)
    d = _find_clip(pr, cid) if pr else None
    out = list((d or {}).get("auto_log") or [])
    with queue_lock:
        its = [it for it in queue if it.get("pid") == pid and it.get("clip_id") == cid]
    if d is None and not its:
        return None
    for it in its:
        out += it.get("auto_log") or []
    out = [e for e in out if isinstance(e, dict)]
    out.sort(key=lambda e: e.get("t") or 0)
    return out


def _media_end(pr: dict) -> Optional[float]:
    """Where a clip may end at the latest: the analysis's length, or the file's when that is shorter.
    A live moment's analysis can run up to ~1 s past its MP4, and a cut ending there stopped the
    Review player short instead of looping (issue 42)."""
    ends = []
    for value in (getattr(pr.get("analysis"), "duration", None),
                  (pr.get("info") or {}).get("duration"), pr.get("duration")):
        try:
            end = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(end) and end > 0:
            ends.append(end)
    return min(ends) if ends else None


_saves: dict = {}             # (project, clip, page) -> the newest save of it that arrived
_saves_lock = threading.Lock()


def _apply_clip_state(pr: dict, d: dict, b: dict):
    """What the app says about a clip, put on it. The page numbers its saves (6.28.0): one that arrives after a newer one
    of the same page and clip is dropped, so an edit isn't undone by the one before it."""
    n = b.get("save")
    if not (isinstance(n, list) and len(n) == 2 and isinstance(n[0], str) and type(n[1]) is int):
        return _put_clip_state(pr, d, b)
    key = (str(b.get("pid")), str(b.get("id")), n[0][:40])
    with _saves_lock:
        if n[1] < _saves.get(key, 0):
            return
        _saves[key] = n[1]
        _put_clip_state(pr, d, b)


def _put_clip_state(pr: dict, d: dict, b: dict):
    if b.get("state") in ("todo", "kept", "skipped"):
        d["state"] = b["state"]
        if d["state"] != "skipped":
            d.pop("skipWhy", None)
    if "start" in b and "end" in b:
        st, en = float(b["start"]), float(b["end"])
        dur = _media_end(pr)
        if dur:
            st, en = max(0.0, st), min(dur, en)
        if en - st >= 1:
            d["start"], d["end"] = round(st, 3), round(en, 3)
    for k in ("userTrim", "userTitle", "userPost", "wordsEdited", "noCaptions", "noWatermark", "payoff"):
        if k in b:
            d[k] = bool(b[k])
    if "title" in b:
        d["title"] = str(b["title"] or "")[:120]
    if "postText" in b:
        d["postText"] = str(b["postText"] or "")[:2200]
    if "gain" in b:
        try:
            d["gain"] = max(-12.0, min(12.0, float(b["gain"] or 0)))
        except (TypeError, ValueError):
            pass
    if "sfx" in b:                      # 6.28.0: the sounds you placed on it; None: back to the ones found for it
        placed = sfx.clean(b["sfx"])
        if placed is None:
            d.pop("sfx", None)
        else:
            d["sfx"] = placed
    if "words_edit" in b:
        ws = _clean_words(b["words_edit"])
        if ws is None:
            d.pop("words_edit", None)
        else:
            d["words_edit"] = ws
    if not d.get("wordsEdited"):
        d.pop("words_edit", None)
    if "yt" in b:
        y = _clean_yt(pr, b["yt"])
        if y:
            d["yt"] = y
        else:
            d.pop("yt", None)
    checkflow.mark_changed(d)


def _clean_yt(pr: dict, y) -> Optional[dict]:
    """A moment's YouTube edit (5.4, Moments › YouTube too), checked: only what was changed for YouTube, each with
    its flag. None when nothing was."""
    if not isinstance(y, dict):
        return None
    out: dict = {}
    if y.get("userTrim"):
        try:
            st, en = float(y["start"]), float(y["end"])
        except (KeyError, TypeError, ValueError):
            st = en = 0.0
        dur = _media_end(pr)
        if dur:
            st, en = max(0.0, st), min(dur, en)
        if en - st >= 1:
            out.update(start=round(st, 3), end=round(en, 3), userTrim=True)
    if y.get("userTitle") and isinstance(y.get("title"), str):
        out.update(title=y["title"][:100], userTitle=True)
    if y.get("userPost") and isinstance(y.get("postText"), str):
        out.update(postText=y["postText"][:5000], userPost=True)
    if y.get("userGain"):
        try:
            out.update(gain=max(-12.0, min(12.0, float(y.get("gain") or 0))), userGain=True)
        except (TypeError, ValueError):
            pass
    for k in ("noCaptions", "noWatermark"):       # Moments › No captions / No watermark for the YouTube edit (5.6)
        if isinstance(y.get(k), bool):
            out[k] = y[k]
    if y.get("wordsEdited"):
        ws = _clean_words(y.get("words_edit"))
        if ws is not None:
            out.update(words_edit=ws, wordsEdited=True)
    return out or None


def _check_view(d: dict) -> dict:
    keys = ("id", "start", "end", "title", "postText", "userPost", "userTitle", "userTrim", "state", "safety", "check")
    return {k: d.get(k) for k in keys}


def _drop_from_queue(pid: str, cid) -> int:
    """Take a clip's unfinished renders out of the queue (finished files stay in Exports)."""
    n = 0
    with queue_lock:
        for it in list(queue):
            if it.get("pid") == pid and it.get("clip_id") == cid and it["status"] != "done":
                if it["status"] == "rendering":
                    render_queue.cancel_item(it)
                else:
                    queue.remove(it)
                n += 1
    if n:
        save_queue_soon()
    return n


def _removed_nums(pr: dict) -> set:
    return {m["num"] for m in (pr.get("book") or {}).get("moments", []) if m.get("removed")}


def record_feedback(pid, cid, action: str):
    pr = projects.get(pid)
    if not pr or action not in ("keep", "skip", "post", "undo"):
        return
    d = _find_clip(pr, cid)
    if not d:
        return
    d.pop("skipWhy", None)                  # a new skip gets its own reason
    ledger.decision(pr, d, action)          # 6.1.0: kept in the ledger; returns at once, never raises
    if not d.get("feat"):
        return
    learning.record(pr.get("streamer", ""), ledger.moment_key(pr, d), d["feat"], action)
    _refresh_live_learning()


def record_skip_reason(pid, cid, reason: str):
    """Why you skipped a clip, from the buttons after Skip (6.14.0: kept with the clip and in History, not only
    counted)."""
    pr = projects.get(pid)
    d = _find_clip(pr, cid) if pr else None
    if not d or reason not in learning.REASONS:
        return
    was, d["skipWhy"] = str(d.get("skipWhy") or ""), reason
    learning.record_reason(pr.get("streamer", ""), reason, ledger.moment_key(pr, d), was)
    ledger.decision(pr, d, "why")           # added to a skip; a clip that isn't skipped any more stays as it is
    _refresh_live_learning()
    save_project_soon(pid)


def _refresh_live_learning():
    for sess in list(live_sessions.values()):
        if sess.status in ("starting", "waiting", "recording", "reconnecting"):
            sess.adjust = learning.adjuster(sess.channel or "")


# ---- render queue: kept clips render one after another in the background

queue: list = []
queue_lock = threading.Lock()
queue_wake = threading.Event()


def _safe_name(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip(". ")
    return text[:60].rstrip(". ")


def _frac(v, default: float) -> float:
    try:
        return min(1.0, max(0.0, float(v)))
    except (TypeError, ValueError):
        return default


def _int_in(v, default: int, lo: int, hi: int) -> int:
    try:
        return int(min(hi, max(lo, int(float(v)))))
    except (TypeError, ValueError):
        return default


def _clean_words(ws) -> Optional[list]:
    """Caption words edited in the app (absolute times), or None when the clip wasn't edited."""
    if not isinstance(ws, list):
        return None
    out = []
    for w in ws[:5000]:
        try:
            st, en, txt = float(w["start"]), float(w["end"]), str(w["word"]).strip()[:60]
        except (KeyError, TypeError, ValueError):
            continue
        if txt:
            item = {"start": st, "end": max(en, st + 0.05), "word": txt}
            if w.get("g") is not None:
                item["g"] = str(w["g"])[:24]
            if w.get("edited"):
                item["edited"] = True
            if isinstance(w.get("sp"), int) and 0 <= w["sp"] < speakers.MAX_PEOPLE:
                item["sp"] = int(w["sp"])          # 6.28.0: who says it, set by hand in Captions
            out.append(item)
    return sorted(out, key=lambda w: w["start"])


def _wm_opts(w: dict) -> dict:
    """Settings › Export format › Watermark as render options: nothing when
    it's off. Clips queued by older versions carry the single-mark settings; those still work."""
    w = watermarks.clean(w)
    if not w["on"] or not w["marks"]:
        return {}
    return {"wm_marks": w["marks"]}


def _cams(v) -> list:
    """Layout › Facecams beyond the first: up to 3 boxes of four numbers (anything else is left out)."""
    out = []
    for r in (v if isinstance(v, list) else [])[:render.MAX_CAMS - 1]:
        try:
            box = tuple(float(x) for x in r)
        except (TypeError, ValueError):
            continue
        if len(box) == 4 and all(math.isfinite(x) for x in box):
            out.append(box)
    return out


def _speaker_colors(v) -> tuple:
    """The caption colours of everyone but the main person (Text › Captions › A colour for each person)."""
    own = render.RenderOpts.speaker_colors
    v = v if isinstance(v, (list, tuple)) else ()
    return tuple(v[i] if i < len(v) and re.fullmatch(r"#[0-9a-fA-F]{6}", str(v[i])) else c for i, c in enumerate(own))


def _ropts(o: dict, ex: Optional[dict] = None) -> render.RenderOpts:
    ex = ex or {}
    return render.RenderOpts(
        **_wm_opts(ex.get("watermark") or {}),
        fps=int(ex.get("fps", 0)), speed=str(ex.get("speed", "balanced")), crf=int(ex.get("crf", 20)),
        scale=float(ex.get("scale", 1.0)),
        vcodec=str(ex.get("vcodec", "h264")), vbitrate=int(ex.get("vbitrate", 0)), acodec=str(ex.get("acodec", "aac")),
        abitrate=int(ex.get("abitrate", 192)), container=str(ex.get("container", "mp4")),
        loudness=float(ex.get("loudness", -14.0)), denoise=bool(ex.get("denoise")), voice=bool(ex.get("voice")),
        cap_outline=int(o.get("cap_outline", 100)), cap_shadow=int(o.get("cap_shadow", 100)),
        layout=o.get("layout", "split"),
        cam=tuple(float(v) for v in o.get("cam", [0, 0, 0.25, 0.25])),
        cams=_cams(o.get("cams")),
        cam_height=float(o.get("cam_height", 0.33)),
        game_zoom=float(o.get("game_zoom", 1.0)),
        game_x=float(o.get("game_x", 0.5)),
        captions=bool(o.get("captions", True)),
        caption_pos=o.get("caption_pos", "auto"),
        caption_color=o.get("caption_color", "#FFE600"),
        caption_size=_int_in(o.get("caption_size"), 100, 50, render.MAX_TEXT_SIZE["caption"]),
        words_per_line=int(o.get("words_per_line", 3)),
        uppercase=bool(o.get("uppercase", True)),
        title_fit=o.get("title_fit", True) is not False,
        caption_fit=o.get("caption_fit", True) is not False,
        caption_style=str(o.get("caption_style", "pop")),
        caption_font=str(o.get("caption_font", "classic")),
        caption_anim=bool(o.get("caption_anim", True)),
        caption_motion=str(o.get("caption_motion") or ""), caption_speed=int(o.get("caption_speed", 100) or 100),
        caption_emph=bool(o.get("caption_emph", False)), caption_filler=bool(o.get("caption_filler", True)),
        caption_punct=bool(o.get("caption_punct", True)),
        caption_spacing=_int_in(o.get("caption_spacing"), 100, 100, 200),
        caption_offset=_int_in(o.get("caption_offset"), 0, -1000, 1000),
        cap_x=_frac(o.get("cap_x"), 0.5),
        cap_y=_frac(o.get("cap_y"), 0.7),
        title_style=str(o.get("title_style", "box")),
        title_font=str(o.get("title_font", "classic")),
        title_size=_int_in(o.get("title_size"), 100, 50, render.MAX_TEXT_SIZE["title"]),
        title_color=o.get("title_color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(o.get("title_color") or "")) else "#FFFFFF",
        title_outline=_int_in(o.get("title_outline"), 100, 0, 300),
        title_x=_frac(o.get("title_x"), 0.5),
        title_y=_frac(o.get("title_y"), 0.05),
        whisper_model=o.get("whisper_model", "small"),
        language=o.get("language", ""),
        hw_encode=bool(o.get("hw_encode", True)),
        aspect=o.get("aspect") if o.get("aspect") in render.SHAPES else "9:16",
        track="off" if o.get("track") == "off" else "auto",
        cam_track="auto" if o.get("cam_track") == "auto" else "off",
        track_target=o.get("track_target") if o.get("track_target") in framing.TARGETS else "auto",
        focus_y=_frac(o.get("focus_y"), 0.4),
        punch=o.get("punch") if o.get("punch") in render.PUNCH_ZOOM else "off",
        sfx=o.get("sfx") if o.get("sfx") in sfx.MODES else "off",
        sfx_amount=o.get("sfx_amount") if o.get("sfx_amount") in sfx.AMOUNTS else "normal",
        sfx_volume=_int_in(o.get("sfx_volume"), 100, 0, 200),
        speakers=o.get("speakers") is True,
        speaker_colors=_speaker_colors(o.get("speaker_colors")),
        look=o.get("look") if o.get("look") in render.LOOKS else "none",
        look_amount=_int_in(o.get("look_amount"), 100, 0, 100),
    )


def _share_file(pack: dict, name: str) -> dict:
    """Save a shareable file in the projects folder's Shared folder and show it in File Explorer."""
    folder = os.path.join(WORKROOT, "Shared")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    persist.write_json(path, pack)
    studio.reveal(path)
    return {"path": path, "name": name}


def export_view(sample: Optional[dict] = None) -> dict:
    prefs = exports.load()
    st = exports.settings(prefs)
    st["custom_changed"] = bool(prefs.get("custom"))
    smp = sample if isinstance(sample, dict) else {}
    fields = exports.fields_for({"title": smp.get("title") or "Chat could not stop laughing", "hashtags": smp.get("hashtags") or ["#twitch", "#funny"]},
                                {"title": smp.get("source") or "Friday stream", "source": smp.get("url") or "https://www.twitch.tv/videos/1",
                                 "streamer": smp.get("streamer") or "streamer"}, st["preset"], number=smp.get("number") or 7)
    return {"prefs": prefs, "settings": st, "describe": exports.describe(st),
            "presets": [{"key": k, "label": v["label"], "note": v["note"]} for k, v in exports.PRESETS.items()],
            "advanced": {k: list(v) for k, v in exports.ADVANCED.items()}, "tokens": list(exports.TOKENS),
            "quality": [{"key": k, "label": v["label"], "note": v["note"]} for k, v in exports.QUALITY.items()],
            "preview_name": exports.file_name(prefs["template"], fields) + "." + st["container"]}


def hashtags_view(streamer: str = "") -> dict:
    """Settings › Hashtags, with a preview of a file name and each platform's post tags."""
    cfg = hashtags.load()
    who = (streamer or "").strip() or "Kai Cenat"
    prefs = exports.load()
    st = exports.settings(prefs)
    fields = exports.fields_for({"title": "Chat could not stop laughing"}, {"title": "Friday stream", "streamer": who,
                                                                            "source": "https://www.twitch.tv/videos/1"},
                                st["preset"], number=7)
    base = exports.file_name(prefs["template"], fields)
    auto = titles.hashtags("funny", who) if title_prefs()["hashtags"] else []
    return {"config": cfg, "suggestions": hashtags.GENERAL_SUGGESTIONS, "streamer": who,
            "preview": {"file": hashtags.with_tags(base, hashtags.file_tags(who, cfg)) + "." + st["container"],
                        "post": {k: hashtags.post_tags(auto, who, k, cfg) for k in hashtags.PLATFORMS},
                        "platform": st["preset"], "post_on": title_prefs()["hashtags"]}}


def perf_view() -> dict:
    sp = exports.all_speeds()
    enc = render._encoder_cache.get("hw")
    mem = locations.memory()
    return {"cpus": os.cpu_count() or 0, "mem_free": mem["free"], "mem_total": mem["total"],
            "waiting_for_memory": render_queue._mem_short() and render_queue.MAX_WORKERS[0] > 1, "encoder": (enc[0] if enc else "libx264 (CPU)") if "hw" in render._encoder_cache else "not checked yet",
            "speeds": {k: v for k, v in sp.items() if "|" not in k}, "workers": render_queue.MAX_WORKERS[0],
            "priority": exports.load()["priority"]}


def _compare_settings(pr: dict, det: dict, cw: float, count: int, length: float) -> dict:
    """Run the clip finder with other settings without changing anything, and compare."""
    an = pr["analysis"]
    old_cw, old_w = an.chat_weight_pct, an.weights
    try:
        an.combine(cw, detect.preset(det["preset"]))
        clips = _pick(dict(pr), count, length, det)
    finally:
        an.combine(old_cw, old_w)
    cur = [c for c in pr["clips"] if not c.get("manual")]
    same = 0
    matched = set()
    for c in clips:
        hit = next((d for d in cur if d["id"] not in matched and persist.same_moment(d, c.start, c.end, c.peak) is not None), None)
        if hit:
            matched.add(hit["id"])
            same += 1
    return {"count": len(clips), "same": same, "added": len(clips) - same, "dropped": len(cur) - same,
            "text": detect.describe(det, an.chat_delay if getattr(an, "delay_sure", False) else None, an.has_chat),
            "top": [{"start": c.start, "end": c.end, "quality": c.quality, "reason": c.reason} for c in clips[:5]]}


def strip_data(pr: dict, a: float, b: float) -> dict:
    an = pr.get("analysis")
    dur = _media_end(pr)
    a = max(0.0, min(a, dur) if dur is not None else a)
    b = max(a, min(b, dur) if dur is not None else b)
    if b - a > 3600:                       # an hour at most per request: the timeline asks for what it shows
        b = a + 3600
    i0, i1 = int(a), int(math.ceil(b))
    hz = analysis.FINE_HZ
    out = {"a": a, "b": b, "hz": hz, "wave": [], "events": {}, "chat": [], "start": i0}
    if an is None:
        # Restored live moments and export-only projects have video, but no saved signal arrays.
        out["hz"] = 1
        return out
    if an.fine is not None:
        out["wave"] = [round(float(x), 1) for x in an.fine[int(a * hz):int(b * hz)]]
    elif an.loud is not None:
        out["hz"] = 1
        out["wave"] = [round(float(x), 1) for x in an.loud[i0:i1]]
    out["start"] = i0
    if an.has_events:
        for k in ("laugh", "scream", "cheer"):
            out["events"][k] = [round(float(x), 2) for x in an.event_level(k)[i0:i1]]
    if an.has_chat:
        out["chat"] = [round(float(x), 2) for x in an.chat_z[i0:i1]]
    if getattr(an, "emote_z", None) is not None and float(an.emote_z.max() if len(an.emote_z) else 0) > 0:
        out["emotes"] = [round(float(x), 2) for x in an.emote_z[i0:i1]]
    return out


def memory_error(e: BaseException) -> Optional[tuple]:
    """(kind, message) when e is about memory, else None. Only Python's MemoryError, or memory words when the
    PC's free memory really is low, mean "your PC ran out of memory". The graphics card has its own memory,
    which a game, the GPU encoder or Whisper can fill with RAM to spare; and FFmpeg says "Cannot allocate
    memory" for things that aren't memory at all (a hardware decoder's frames running out, a filter it can't
    set up). Both used to say the PC ran out of memory, on PCs with gigabytes free."""
    low = (str(e) or "").lower()
    words = "out of memory" in low or "cannot allocate memory" in low or "surface pool" in low
    if not words and not isinstance(e, MemoryError):
        return None
    free = locations.memory()["free"]
    if isinstance(e, MemoryError) or (free is not None and free < render_queue.RAM_SHORT):
        return "memory", "Your PC ran out of memory. Close some programs (or let other work finish), then retry."
    if render_queue._CARD_WORDS.search(low):
        return "gpu_memory", ("The graphics card ran out of memory (a game, other renders or Whisper can fill it; your "
                              "PC's own memory was fine). Close games or other programs using the graphics card, or turn "
                              "off \"Use the GPU to encode\" in the Layout tab, then retry.")
    gb = f"{free / 1024 ** 3:.1f} GB" if free is not None else "plenty"
    return "ffmpeg_memory", (f"FFmpeg stopped with \"Cannot allocate memory\", but your PC had {gb} free, so it wasn't "
                             "short of memory: FFmpeg says this for other failures too. Retry; if it happens again, turn "
                             "off \"Use the GPU to encode\" in the Layout tab, or press Reset there.")


def run_cleanup(wait: bool = False):
    """Settings › Storage › Clean up automatically: the rules that are on (cleanup.py has them)."""
    def go():
        with queue_lock:
            items = [dict(x) for x in queue]
        open_dirs = {pr["workdir"] for pr in list(projects.values()) if pr.get("workdir")}
        live_dirs = tuple(live_glue.buffers())
        cleanup.sweep(locations.project_roots() or [WORKROOT], items, open_dirs, live_dirs, log=_say)
    if wait:
        go()
    else:
        threading.Thread(target=go, daemon=True).start()


# --------------------------------------------------------------------------
# live mode
# --------------------------------------------------------------------------

live_sessions: dict = {}
SERVER_PORT = [PORT]


# --------------------------------------------------------------------------
# HTTP: the request handler (every route) is in routes.py
# --------------------------------------------------------------------------

def _say(msg: str):
    print(msg, flush=True)


_update_running = threading.Lock()


def _install_update():
    """Download the new installer if needed, start it, then close so it can replace the app. Going back to an older
    version (6.10.0) also copies the data folder and turns off automatic update checks first."""
    before = updater.prefs()
    held = False
    try:
        path = updater.ready_file() or updater.download(log=_say)
        with updater._lock:     # the copy of the data folder, a recording saving: still busy until Setup starts
            updater.state.update(state="preparing")
        if busy(include_live=False):
            raise RuntimeError("Something started while the update downloaded. Update again when it's finished.")
        recordings = [sess for sess in list(live_sessions.values()) if not sess._finished]
        back = bool(updater.state.get("rollback"))
        if back and recordings:
            # an older version may not know how to pick a saved recording up again
            raise RuntimeError("Finish the live recording, then go back.")
        if any(sess.replay or not sess.recording_of or sess.stop_flag.is_set() for sess in recordings):
            raise RuntimeError("Wait for the live broadcast to connect, or finish the recording before updating.")
        if back:
            if path.lower().endswith(".zip"):
                path = updater.unpack_portable(path, log=_say)
            updater.prepare_rollback(log=_say)
            held = True
        for sess in recordings:
            sess.pause_for_restart = True
            threading.Thread(target=sess.stop, daemon=True).start()
        for sess in recordings:
            if not sess.restart_ready.wait(90) or not sess.restart_saved:
                raise RuntimeError("Clip Radar could not save the live recording for restart.")
        updater.launch_installer(path, log=_say)
    except Exception as e:
        if held:                # it didn't go back after all: automatic checks as they were
            updater.restore_prefs(before)
        with updater._lock:
            updater.state.update(state="error", error=str(e))
        _update_running.release()
        return
    time.sleep(1.5)            # let the window show "Installing…"
    shutdown_hook[0]()


def uninstaller_path() -> str:
    """The Inno Setup uninstaller sits next to ClipRadar.exe when it was installed with Setup."""
    if not paths.FROZEN:
        return ""
    for name in ("unins000.exe", "unins001.exe"):
        p = paths.APP_DIR / name
        if p.is_file():
            return str(p)
    return ""


_pick_lock = threading.Lock()
picker_impl = [None]   # app.py swaps in the app window's native dialog when available


def pick_file(kind: str) -> str:
    """Native Windows file dialog. Returns '' if cancelled or unavailable."""
    if picker_impl[0]:
        try:
            return picker_impl[0](kind) or ""
        except Exception:
            pass
    with _pick_lock:
        try:
            import tkinter as tk
            from tkinter import filedialog
        except Exception:
            return ""
        types = ([("Chat logs", "*.json *.json.gz"), ("All files", "*.*")] if kind == "chat" else
                 [("Clip Radar settings", "*.json"), ("All files", "*.*")] if kind == "backup" else
                 [("Images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*.*")] if kind == "image" else
                 [("Clip Radar files and images", "*.json *.png *.jpg *.jpeg *.webp"), ("All files", "*.*")] if kind == "shared" else
                 [("Videos", "*.mp4 *.mkv *.mov *.flv *.ts *.webm *.m4v *.avi"), ("All files", "*.*")])
        try:
            root = tk.Tk()
        except Exception:
            return ""
        root.withdraw()
        try:
            root.attributes("-topmost", True)
            if kind == "folder":
                return filedialog.askdirectory(parent=root, title="Choose a folder") or ""
            return filedialog.askopenfilename(parent=root, title={"chat": "Choose a chat log", "image": "Choose an image",
                                                                  "shared": "Choose a watermark or image"}
                                              .get(kind, "Choose a video"), filetypes=types) or ""
        except Exception:
            return ""
        finally:
            root.destroy()


def _has(mod: str, load: bool = True) -> bool:
    """Is a package there? load=False only looks for it: importing faster_whisper, yt_dlp or
    onnxruntime just to say "installed" costs ~50 MB and a few hundred ms, and the window
    asks every few seconds from the moment it opens."""
    if not load:
        if mod in sys.modules:
            return True
        try:
            import importlib.util
            return importlib.util.find_spec(mod) is not None
        except Exception:
            return False
    try:
        __import__(mod)
        return True
    except Exception:
        return False


class _Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR would let two copies share a port, so only use it elsewhere.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True

    def handle_error(self, request, client_address):
        # the video player drops connections all the time while seeking; that's not an error
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def make_server(host: str, port: int):
    """A server on host:port answering as the app does (server mode's network listener, remote.py)."""
    import routes
    return _Server((host, port), routes.Handler)


def _bind(start: int):
    import routes      # here, not at the top: routes.py imports this module
    for port in range(start, start + 20):
        try:
            return _Server(("127.0.0.1", port), routes.Handler), port
        except OSError:
            continue
    raise SystemExit(f"No free port between {start} and {start + 19}.")


def start(port: int = PORT):
    """Start the server on a background thread. Returns (server, url)."""
    srv, port = _bind(port)
    SERVER_PORT[0] = port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if not _worker_started[0]:
        _worker_started[0] = True
        diagnostics.start(sys.modules[__name__])
        import jsruntime
        jsruntime.on_path()              # 6.44.0: yt-dlp (module and .exe) finds Deno, for YouTube's HD versions
        _forget_tiktok_api()
        _clean_leftovers()
        load_queue()
        live_glue.restore_recordings()
        live_glue.restore_ended()
        session.start(sys.modules[__name__])   # the videos open when Clip Radar closed come back (5.0.2)
        obs_import.start(sys.modules[__name__])
        import remote
        remote.apply(make_server)              # server mode, when it's on (5.2): the network listener
        autopilot.app_started()          # the start-up cleanup sweep: autopilot_steps.cleanup_start
        render_queue.apply_perf()
        import widebackup
        widebackup.start()               # 6.35.0: horizontal backups that were waiting when Clip Radar closed
        widebackup.renew()               # 6.36.0: and those that still have the clip's edits in them
        import gamehold
        gamehold.start(render_queue.hold_changed)     # heavy work waits while a game is in front
        updater.start_background(log=_say)
        import tools_setup
        tools_setup.start_background(log=_say)     # 6.45.0: yt-dlp kept up to date on its own (about once a day)
        hotkey.start(live_glue.on_hotkey)
        import targets
        targets.start(sys.modules[__name__])   # Home › Targets: streamers clipped as soon as they go live (5.5)
        import poster
        poster.start(sys.modules[__name__])    # scheduled posting (5.11.0): missed posts first, then the worker
        _keeper.start()
        ledger.start()          # 6.1.0: the ledger's writer; the first import runs in the background, below normal
        import streamsearch
        streamsearch.start()    # 6.76.0: the words and chat of saved streams, filled by a process of its own
        import streamers
        streamers.link_soon(delay=45.0)        # 6.13.0: YouTube channels of streamers it knows, once start-up has settled
        import viewsestimate
        viewsestimate.warm_soon(delay=60.0)    # 6.73.0: the views estimate's fits, so Results has them when opened
    return srv, f"http://127.0.0.1:{port}"


def load_queue():
    """Bring back Exports and any renders that hadn't finished when Clip Radar last closed."""
    items = persist.restore_queue(persist.read_kept(QUEUE_FILE, "Your Exports list"))
    for it in items:
        if it["status"] == "done":
            it["url"] = f"/export/{it['id']}?v={int(time.time() * 1000)}"
    with queue_lock:
        known = {x["id"] for x in queue}
        queue[:0] = [it for it in items if it["id"] not in known]
    left = sum(1 for it in items if it["status"] == "queued")
    if items:
        print(f"  Render queue restored: {len(items)} clip(s)" + (f", {left} to render" if left else ""), flush=True)
    if left:
        queue_wake.set()


def _forget_tiktok_api():
    """4.4 moved TikTok posting to TikTok Studio: the old developer-app key, secret and sign-in
    (tiktok.dat, encrypted) aren't used by anything any more, so they don't stay on the PC."""
    f = paths.DATA_DIR / "tiktok.dat"
    try:
        if f.exists():
            f.unlink()
            print("  Removed the old TikTok sign-in (posting now goes through TikTok Studio).", flush=True)
    except OSError as e:
        print(f"  Couldn't remove the old TikTok sign-in file ({e}); it isn't used.", flush=True)


def _clean_leftovers():
    """Temporary files a render leaves behind if Clip Radar is closed or crashes mid-render."""
    pats = ("vc_*.part.mp4", "vc_*.ass", "*.mp4.*.tmp", "*.txt.*.tmp")
    folders = [f for root in (locations.project_roots() or [WORKROOT]) for f in glob.glob(os.path.join(root, "*", "tiktok"))]
    if locations.path("clips"):
        folders += glob.glob(os.path.join(locations.path("clips"), "*"))
    for folder in folders:
        for pat in pats:
            for f in glob.glob(os.path.join(folder, pat)):
                try:
                    os.remove(f)
                except OSError:
                    pass
        for d in glob.glob(os.path.join(folder, "vc_fonts_*")):
            shutil.rmtree(d, ignore_errors=True)


def busy(include_live=True) -> bool:
    """A download, tool setup or render is in progress (background listening doesn't count)."""
    return (render_queue.queue_busy() or (include_live and live_glue.live_active() is not None)
            or any(j["status"] == "running" and j["kind"] not in ("listen", "deepscan", "twitchlogin")
                   for j in list(jobs.values())))


_worker_started = [False]


def main():
    import notify
    notify.ENABLED[0] = True             # the app run on its own (server mode): notifications may show (5.46.0)
    srv, url = start()
    print(f"\n  Clip Radar is running at {url}\n"
          f"  Clips are saved under {WORKROOT}\n"
          f"  Keep this window open while you use it. Close it to quit.\n", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


# render_queue.py: re-exported, so server.<name> still works; code calls render_queue.<name>
import render_queue  # noqa: E402
from render_queue import (  # noqa: E402,F401
    _after_render, apply_perf, _attempt_end, _attempt_start, BrokenOutput, _CARD_WORDS, _check_output,
    _check_picture, _check_sound, _check_space, classify_render_error, _file_name, friendly_render_error,
    _HearClock, HEAR_STILL, HOLDER_STILL, HISTORY_KEEP, MAX_WORKERS, MB_PER_SECOND, MEM_RESERVE, _mem_short, _needs_captions, _picture_soon, play_sound,
    _prehear, _prehear_loop, _prehear_one, _prehear_started, _prehear_wake, queue_add, queue_busy, queue_eta, queue_note,
    queue_public, queue_summary, queue_worker, RAM_SHORT, redact, _render_inputs, FIX_NEAR, _open_with_payoff, _render_item, _render_project, _render_projects,
    _render_projects_lock, RETRYABLE, set_stage, SOUND_LOG, start_prehear, TEST_HOOKS, _UNMEASURED,
    _validate_render, _wait_prehear, _workers, youtube_opts, background_priority, _lowered, _set_priority,
    open_priority_gate, hold_changed, _priority_gate, cancel_item, RENDER_CANCEL_GIVEUP, SCREEN_WAIT, _screen_done, _screen_jobs, _look,
)


# listening.py: re-exported, so server.<name> still works; code calls listening.<name>
import listening  # noqa: E402
from listening import (  # noqa: E402,F401
    START_GUESS, note_start, start_seconds, _covered, _deep_model, deep_status, ensure_words, _load_transcripts, _save_transcripts, start_deep_scan,
    start_listening, _heard, _tx, _tx_file, _update_gems, _video_sig, _vocab, _without,
    SCAN_STEP, SMALL_STEP, LISTEN_WAIT, STALL_AFTER, SAVE_EVERY, TOO_MUCH_BAD, GUESS, _where, _speed_file, speed,
    _remember, _left, fmt_left, WHO, waiting_text,
    _emotes_used, _used_cache,
)


# live_glue.py: re-exported, so server.<name> still works; code calls live_glue.<name>
import live_glue  # noqa: E402
from live_glue import (  # noqa: E402,F401
    REPLAY_SPEEDS, replay_source, buffers, live_active, _live_delay, live_gate, live_list, LIVE_ON, live_on_moment, _live_outcome, _live_prio, _session_ended,
    live_view, LIVE_VOD_CHECK, live_vod_setting, on_hotkey, PriorityGate, _same_source,
    _known_title, _titles, sources_view, start_live_session, restore_recordings, keep_place, _newer_edits,
    restore_ended, RESUME, ENDED, HOME_KEEPS, KEEP_ENDED,
)


# previews.py: re-exported, so server.<name> still works; code calls previews.<name>
import previews  # noqa: E402
from previews import (  # noqa: E402,F401
    _auto_layout, _cams_for, cams_view, sound_cues, sounds_of, tag_words, who_talks, _who_jobs, _who_lock, faces_at, fix_framing, follows, _framing_dir, _framing_for, _preview_cache, PREVIEW_CACHE_MAX, preview_extras, PREVIEW_KEYS,
    _preview_lock, preview_path, _previews, start_preview, start_preview_render, _warm_framing,
)


if __name__ == "__main__":
    main()
