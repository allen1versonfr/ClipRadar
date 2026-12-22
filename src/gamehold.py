"""
Heavy work waits while a game is in front (docs/plans/background-clipping.md, phase 2), so the game doesn't stutter.

What waits: queued renders, captions heard ahead, titles, Deep scan, Suggest segments' listening, the song eraser, pulling
music out to name a song or check it's gone, compilations, and an Export VOD or the next stretch of a Segments export. What
doesn't: recording, finding moments, cutting and saving their footage, and what's already rendering, its captions included
(they have a time limit, and a render left standing would fail on it).

Settings › Performance › While rendering decides:
  responsive (the default)   waits while a game is in front, and until none has been for AFTER seconds
  gaming                     always waits, for a game the check doesn't see (one in a window)
  fast                       never waits

  why(task)         "game", "gaming" or "" (nothing waits). task "titles": "" too, with Make titles while I play on
  wait(check, say)  stand still while it isn't ""
  held[0]           how many times something has stood still: a step it went up during took longer than its work does,
                    so its speed isn't kept for the next time estimate
  start(changed)    look every few seconds; changed(why) when it starts or ends
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from typing import Callable

AFTER = 60.0               # seconds without a game before work goes on: alt-tabbing out for a moment isn't closing it
LOOK = 2.0
SAYS = {"game": "the game to close", "gaming": "Gaming mode to be turned off"}      # after "Waiting for "
# A full-screen video looks like a game to Windows (gpu.game_up). Nothing stutters for one, so work goes on.
NOT_GAMES = {"chrome.exe", "firefox.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe", "zen.exe", "librewolf.exe",
             "vlc.exe", "mpv.exe", "mpc-hc64.exe", "mpc-be64.exe", "microsoft.media.player.exe", "potplayermini64.exe",
             "powerpnt.exe", "clipradar.exe"}

mode = ["responsive"]                  # render_queue.apply_perf sets it from Settings
_seen = [None]                         # when a game was last in front (time.monotonic)
_started = [False]
held = [0]
titles_too = [False]                   # Settings › Performance › Make titles while I play (6.20.0)
_noop = lambda *a: None  # noqa: E731


def front_program() -> str:
    """The program whose window is in front ("chrome.exe"), or "" when Windows won't say."""
    if sys.platform != "win32":
        return ""
    try:
        from ctypes import wintypes as W
        user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        user.GetForegroundWindow.restype = W.HWND
        user.GetWindowThreadProcessId.argtypes = (W.HWND, ctypes.POINTER(W.DWORD))
        kernel.OpenProcess.restype = W.HANDLE
        kernel.OpenProcess.argtypes = (W.DWORD, W.BOOL, W.DWORD)
        kernel.QueryFullProcessImageNameW.argtypes = (W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD))
        kernel.CloseHandle.argtypes = (W.HANDLE,)
        pid = W.DWORD(0)
        user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(pid))
        h = kernel.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf, n = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
            ok = kernel.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
            return os.path.basename(buf.value).lower() if ok else ""
        finally:
            kernel.CloseHandle(h)
    except (OSError, AttributeError):
        return ""


def game_in_front() -> bool:
    import gpu
    # asked afresh: a reading from before the game closed, matched with the program in front now, took that for a game
    return gpu.game_up(0) and front_program() not in NOT_GAMES


def why(task: str = "") -> str:
    """What work is waiting for now: "game" (one is in front, or was a moment ago), "gaming" (the mode), "" (nothing)."""
    if task == "titles" and titles_too[0]:
        return ""
    if mode[0] == "gaming":
        return "gaming"
    if mode[0] != "responsive":
        return ""
    now = time.monotonic()
    if game_in_front():
        _seen[0] = now
    return "game" if _seen[0] is not None and now - _seen[0] < AFTER else ""


def says(task: str = "") -> str:
    """What a waiting job is waiting for, after "Waiting for "."""
    return SAYS.get(why(task), "")


def wait(check: Callable[[], None] = _noop, say: Callable[[str], None] = _noop, task: str = "") -> bool:
    """Return once work may go on; True if it had to wait. check() is called meanwhile, so Stop and Cancel work."""
    waited = False
    while what := says(task):
        check()
        say(what)
        if not waited:
            waited = True
            held[0] += 1
        time.sleep(0.5)
    return waited


def let_go() -> None:
    """A game started: give back the memory of models nobody is using, instead of after 10 minutes. Only modules
    already loaded are looked at: one that isn't holds nothing."""
    whisper, songerase = sys.modules.get("whisper"), sys.modules.get("songerase")
    if whisper is not None:
        whisper.release_whisper()
    if songerase is not None and not songerase._run_lock.locked():
        songerase.release()


def start(changed: Callable[[str], None] = _noop) -> None:
    if _started[0]:
        return
    _started[0] = True

    def loop():
        was = ""
        while True:
            try:
                now = why()
                if now != was:
                    was = now
                    if now == "game":
                        print("  A game is in front: renders, titles and other heavy work wait until it's closed.", flush=True)
                        let_go()
                    elif not now:
                        print("  Heavy work goes on.", flush=True)
                    changed(now)
            except Exception as e:      # noqa: BLE001  never the end of the loop: work would wait for good, or never
                print(f"  Couldn't tell whether a game is in front ({str(e)[:120]}).", flush=True)
            time.sleep(LOOK)
    threading.Thread(target=loop, name="game-hold", daemon=True).start()
