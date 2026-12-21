"""
Background tools end with Clip Radar (Windows).

FFmpeg, yt-dlp and TwitchDownloader run as separate processes. If Clip Radar crashes or is ended
from Task Manager, Windows leaves them running: a render keeps writing a file nobody will use, a
recording keeps the drive busy, and the leftovers can't be cleaned up on the next start because
they're still open.

adopt(p) puts one such process in a job object that Windows closes when Clip Radar's process ends,
for any reason, and closing it ends everything in it (KILL_ON_JOB_CLOSE). Processes they start
themselves (yt-dlp's FFmpeg) are in the job too. Clip Radar itself is deliberately NOT in the job:
the update installer, File Explorer and the browser windows it opens must outlive it.

Elsewhere, and if Windows refuses (very old versions), adopt() does nothing: a tool then just isn't
tied to the app, as before.
"""

from __future__ import annotations

import sys
import threading

_job = [None]
_lock = threading.Lock()


def _make_job():
    import ctypes
    from ctypes import wintypes

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes", "OtherBytes")]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = EXTENDED()
    info.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):   # ExtendedLimitInformation
        k32.CloseHandle(job)
        return None
    # never closed: Windows closes it when this process ends, which is the point
    return (k32, job)


def adopt(p) -> bool:
    """Tie a started subprocess.Popen to Clip Radar's lifetime. True if it was.
    5.24.0: also to the job that started it (scope()), so Cancel ends it at once."""
    if p is None:
        return False
    sc = current()
    import diagnostics
    diagnostics.tool_started(p, sc.key if sc is not None else None)
    if sc is not None:
        sc.add(p)
    if sys.platform != "win32":
        return False
    try:
        with _lock:
            if _job[0] is None:
                _job[0] = _make_job() or False
        if not _job[0]:
            return False
        k32, job = _job[0]
        return bool(k32.AssignProcessToJobObject(job, int(p._handle)))
    except Exception:
        return False


# ---------------------------------------------------------------- watched pipes (5.7.2)

STUCK = 120.0       # seconds a read from (or a write to) a tool may wait before the tool counts as hung


class Watch:
    """A tool's pipes watched from the side, so Stop works and a hung tool can't hold a job at one percent for good.

    Reading a pipe blocks until the tool writes, and the loop around it only checks for Stop between reads: an FFmpeg
    that stalled (a disk asleep, a network drive gone, a file it chokes on) kept the music scan, the song eraser or a
    recognised song's erase at the same percent forever, with Stop doing nothing (5.7.2). This thread checks for Stop
    every second and ends the tools at once; and when a read or write has waited STUCK seconds it ends them too.
    Only time spent waiting on the tool counts (`with w.waiting():` around each read and write), never the time Clip
    Radar spends working between reads, however long a block through the model takes.

        w = Watch([dec, enc], check)
        try:
            with w.waiting():
                data = dec.stdout.read(n)
            ...
        except Exception:
            w.raise_if()          # Stop, or the tool hung: said as that, not as the broken pipe it caused
            raise
        finally:
            w.close()
        w.raise_if()              # a tool ended early by the watch reads as the end of its output
    """

    def __init__(self, procs: list, check=lambda: None, stuck: float = 0.0, what: str = "FFmpeg"):
        import time as _t
        self._t = _t
        self.procs = [p for p in procs if p is not None]
        self.check, self.stuck, self.what = check, float(stuck or STUCK), what
        self.since = 0.0
        self.why = ""
        self.cancelled = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        import engine
        while not self._stop.wait(1.0):
            try:
                self.check()
            except engine.Cancelled:
                self.cancelled = True
                self._kill()
                return
            except Exception:        # noqa: BLE001  a check that fails is no reason to stop the tool
                pass
            since = self.since
            if since and self._t.monotonic() - since > self.stuck:
                self.why = (f"{self.what} stopped responding (nothing for {int(self.stuck)} seconds) and was stopped. "
                            "If this keeps happening, check the drive the video is on.")
                self._kill()
                return

    def _kill(self):
        for p in self.procs:
            try:
                if p.poll() is None:
                    p.kill()
            except OSError:
                pass

    class _Waiting:
        def __init__(self, w):
            self.w = w

        def __enter__(self):
            self.w.since = self.w._t.monotonic()

        def __exit__(self, *exc):
            self.w.since = 0.0
            return False

    def waiting(self):
        return Watch._Waiting(self)

    def raise_if(self):
        if self.cancelled:
            import engine
            raise engine.Cancelled()
        if self.why:
            raise RuntimeError(self.why)
        # 5.24.0: a tool ended by Cancel (procjob.kill) before this watch looked: its output just stops, which reads as
        # its end; the job's own check says it was cancelled
        self.check()

    def close(self):
        self._stop.set()


# ---------------------------------------------------------------- Cancel reaches every tool a job started (5.24.0)
#
# Cancel only set a flag, and a job only saw it the next time its code asked (check()). A tool run with subprocess.run
# (an FFmpeg cutting the sound out, an ffprobe, yt-dlp asking for a VOD's details, the browser Studio uploads go
# through) wasn't asked anything until it finished, and Whisper on the processor finished a whole 5 or 10 minute stretch
# first. Now each job runs in a scope(): every tool it starts (adopt(), which every Popen in Clip Radar goes through,
# and run() below) is listed there, and Cancel (kill()) ends them all at once, with whatever they started themselves.
# What can't be interrupted (one run of a model) is waited for with detach(): the job ends as cancelled right away and
# what the run gives back is thrown away.

_tls = threading.local()
_scopes: dict = {}
_scopes_lock = threading.Lock()


class Scope:
    """One job's (or one render's) tools, and how to tell it was cancelled."""

    def __init__(self, key: str, cancelled):
        self.key, self.cancelled = key, cancelled
        self.procs: list = []
        self.lock = threading.Lock()

    def add(self, p):
        with self.lock:
            self.procs = [q for q in self.procs if q.poll() is None] + [p]
        if self.cancelled():
            kill_tree(p)            # started after Cancel: it doesn't get to run

    def kill_all(self) -> int:
        with self.lock:
            live = [q for q in self.procs if q.poll() is None]
        for q in live:
            kill_tree(q)
        return len(live)

    def check(self):
        if self.cancelled():
            import engine
            raise engine.Cancelled()


class scope:
    """with procjob.scope(job_id, lambda: job["cancel"]): ...  The tools started in it (in this thread, or one started
    with bind()) are this job's."""

    def __init__(self, key: str, cancelled):
        self.s = Scope(str(key), cancelled)

    def __enter__(self) -> Scope:
        self.prev = getattr(_tls, "scope", None)
        _tls.scope = self.s
        with _scopes_lock:
            _scopes[self.s.key] = self.s
        return self.s

    def __exit__(self, *exc):
        _tls.scope = self.prev
        with _scopes_lock:
            if _scopes.get(self.s.key) is self.s:
                del _scopes[self.s.key]
        return False


def current():
    return getattr(_tls, "scope", None)


def current_check():
    """The running job's check (raises engine.Cancelled once it's cancelled); does nothing outside a job."""
    sc = current()
    return sc.check if sc is not None else (lambda: None)


def bind(fn):
    """fn, to run in another thread as part of the job this thread is running (its tools are the job's too)."""
    sc = current()
    if sc is None:
        return fn

    def run_bound(*a, **k):
        prev = getattr(_tls, "scope", None)
        _tls.scope = sc
        try:
            return fn(*a, **k)
        finally:
            _tls.scope = prev
    return run_bound


def kill(key: str) -> int:
    """End every tool the job `key` started (Cancel). How many were still running."""
    with _scopes_lock:
        sc = _scopes.get(str(key))
    return sc.kill_all() if sc is not None else 0


def kill_tree(p):
    """Stop a process and everything it started (yt-dlp.exe is a launcher, FFmpeg runs under it)."""
    try:
        if p.poll() is not None:
            return
    except Exception:       # noqa: BLE001
        return
    import os
    import subprocess
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=30,
                           creationflags=0x08000000)
        elif os.getpgid(p.pid) != os.getpgid(0):        # its own group (start_new_session): the whole group
            import signal
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except Exception:       # noqa: BLE001
        pass
    try:
        p.kill()
    except OSError:
        pass


POLL = 0.25         # seconds between looks at Cancel while waiting


def run(cmd, *, check=None, timeout=None, input=None, capture_output=False, **kw):
    """subprocess.run, but a cancelled job ends the tool at once (engine.Cancelled) instead of waiting for it to finish.
    check: what says it was cancelled (default: the running job's). Same arguments and result as subprocess.run."""
    import os
    import subprocess
    import time
    chk = check or current_check()
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    if os.name != "nt":
        kw.setdefault("start_new_session", True)        # its own group: kill_tree ends what it starts too
    import diagnostics
    started = time.monotonic()
    p = subprocess.Popen(cmd, **kw)
    adopt(p)
    end = time.monotonic() + timeout if timeout else None
    first = True
    while True:
        try:
            out, err = p.communicate(input if first else None, timeout=POLL)
            break
        except subprocess.TimeoutExpired:
            first = False
            if p.poll() is not None and p.returncode != 0:
                # ended by Cancel, but its pipes are still open: something it started holds them
                _end(p)
                out = err = None
                break
            try:
                chk()
            except BaseException:
                _end(p)
                diagnostics.event("tool_interrupted", process_id=p.pid, seconds=round(time.monotonic() - started, 3))
                raise
            if end is not None and time.monotonic() > end:
                _end(p)
                diagnostics.event("tool_timeout", level="warning", process_id=p.pid, timeout_seconds=timeout)
                raise subprocess.TimeoutExpired(cmd, timeout)
    if p.returncode != 0:
        chk()               # ended by Cancel (kill()): it was cancelled, not a tool that failed
    sc = current()
    diagnostics.event("tool_finished", scope=sc.key if sc is not None else None, process_id=p.pid,
                      exit_code=p.returncode, seconds=round(time.monotonic() - started, 3))
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def _end(p) -> None:
    """End a tool and stop waiting on it: its pipes are let go after a moment even if something it started still has
    them open (the wait on them was for good, and Cancel with it)."""
    import subprocess
    kill_tree(p)
    try:
        p.communicate(timeout=2)
    except (subprocess.TimeoutExpired, ValueError, OSError):
        for f in (p.stdin, p.stdout, p.stderr):
            try:
                if f:
                    f.close()
            except OSError:
                pass
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def acquire(lock, check=None, waiting=None) -> None:
    """lock.acquire(), looking at Cancel twice a second while it waits. waiting(True) once if it has to wait,
    waiting(False) when it gets its turn."""
    chk = check or current_check()
    said = False
    while not lock.acquire(timeout=0.5):
        chk()
        if waiting is not None and not said:
            said = True
            waiting(True)
    if said:
        waiting(False)


class held:
    """with procjob.held(lock, check): ...  acquire() as a with block."""

    def __init__(self, lock, check=None, waiting=None):
        self.lock, self.check, self.waiting = lock, check, waiting

    def __enter__(self):
        acquire(self.lock, self.check, self.waiting)
        return self

    def __exit__(self, *exc):
        self.lock.release()
        return False


def detach(fn, check=None, limit: float = 0.0, what: str = "", left=None):
    """fn() in its own thread, waited for while looking at Cancel: a cancelled job ends at once (engine.Cancelled) and
    whatever fn gives back later is thrown away. For a call that can't be interrupted (one run of a model). limit:
    seconds before it counts as hung (TimeoutError). left: a list the thread is put in when Cancel stops the wait
    while it's still running (so the next run can wait for it). Returns fn's result or raises what it raised."""
    import time
    chk = check or current_check()
    box: dict = {}
    done = threading.Event()

    def go():
        try:
            box["out"] = fn()
        except BaseException as e:      # noqa: BLE001  handed to the caller
            box["err"] = e
        finally:
            done.set()
    th = threading.Thread(target=bind(go), daemon=True, name=what or "detached")
    th.start()
    end = time.monotonic() + limit if limit else None
    while not done.wait(POLL):
        try:
            chk()
        except BaseException:
            if left is not None:
                left.append(th)
            raise
        if end is not None and time.monotonic() > end:
            raise TimeoutError(f"{what or 'it'} didn't finish in {int(limit)} seconds")
    if "err" in box:
        raise box["err"]
    return box.get("out")
