"""One Clip Radar at a time (5.41.0).

Two copies on the same data folder both watched the targets, so a streamer was recorded twice, a saved stream was
exported twice, and each copy wrote its settings over the other's. Now the first copy holds a lock in the data folder;
opening Clip Radar again asks that copy to show its window and exits.

  claim()        take the lock; False when another copy has it
  announce(port) note the running copy's port, for a second launch to find
  wake_other()   ask the running copy to show its window
  other_stuck()  the running copy never answered, so say so
"""
import json
import os
import time
import urllib.request

import paths

LOCK_FILE = "instance.lock"
INFO_FILE = "instance.json"
ASK_FILE = "instance-ask.lock"
STUCK = ("Clip Radar is already open, but it isn't responding.\n\n"
         "In Task Manager, end every ClipRadar.exe, then open Clip Radar again. If one won't end, restart your PC.\n\n"
         "A recording it was still making stops when you do this.")
_held: list = []              # the open lock file, kept for as long as this copy runs


def _dir() -> str:
    return str(paths.DATA_DIR)


def claim() -> bool:
    """Lock the data folder for this copy. The lock goes with the process, so a crash doesn't leave it stuck; a process
    Windows can't finish ending keeps it (other_stuck)."""
    return bool(_held) or _lock(LOCK_FILE)


def _lock(name: str) -> bool:
    os.makedirs(_dir(), exist_ok=True)
    f = open(os.path.join(_dir(), name), "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _held.append(f)
    return True


def release():
    while _held:
        f = _held.pop()
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        f.close()


def announce(port: int):
    try:
        with open(os.path.join(_dir(), INFO_FILE), "w", encoding="utf-8") as f:
            json.dump({"port": int(port), "pid": os.getpid()}, f)
    except OSError:
        pass


def wake_other(timeout: float = 3.0) -> bool:
    """Ask the copy that holds the lock to bring its window to the front. False if it can't be reached."""
    try:
        with open(os.path.join(_dir(), INFO_FILE), encoding="utf-8") as f:
            port = int(json.load(f)["port"])
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/window/show", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def other_stuck(wait: float = 15.0) -> bool:
    """6.54.1: True when the running copy still doesn't answer after `wait` seconds (one just starting takes a few), so
    the user must be told. Only one of several launches says so: the others leave it to the one already asking."""
    if not _lock(ASK_FILE):
        return False
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if wake_other():
            return False
        time.sleep(0.5)
    return True
