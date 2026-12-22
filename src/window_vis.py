"""
The page inside Clip Radar's window, told when nobody can see it (6.12.3).

pywebview's window.hide() (closing to the notification area) and minimizing only hide the window around the WebView2
control. The page inside still counts as on screen, so it kept drawing every frame, about 180 a second on a 180 Hz
monitor, the whole time Clip Radar sat in the notification area. Videos playing in other apps could stutter or
flicker on another monitor while it did. Hiding the control itself is what tells WebView2 the page is hidden: it then
stops drawing and slows its timers down, like a browser tab in the background.

  hide(window)               the control, then the window (the order matters: a control inside a window that's
                             already hidden counts as hidden, so hiding it then tells WebView2 nothing)
  show(window)               the window, then the control
  page_visible(window, on)   the control alone
  follow_minimize(window)    minimized: hidden; restored: shown
  follow_game(window)        open behind a full-screen game on the same screen: hidden; shown again as soon as it's
                             picked or the game goes. On another screen you can see it, so it stays.

Each has its own reason to hide the page, and it's shown once none is left: a game closing doesn't wake the page of a
window that's minimized. None of them raise: the window then behaves as before.
"""

from __future__ import annotations

import sys
import threading
import time

LOOK = 1.0                  # seconds between looks for a game over the window
_hidden: set = set()        # why the page is hidden now: "tray", "minimized", "game"
_lock = threading.Lock()


def _because(window, reason: str, hide_it: bool) -> None:
    """Add or drop one reason, and tell the page when that changes whether it's seen."""
    with _lock:
        was = bool(_hidden)
        (_hidden.add if hide_it else _hidden.discard)(reason)
        now = bool(_hidden)
    if now != was:
        # worked out again when it's applied: two reasons changing at once on two threads could land in the wrong order,
        # and leave a window you're looking at blank
        _tell(window, lambda: not _hidden)


def _control(window):
    """The WebView2 control in pywebview's WinForms window, or None (another backend, or not created yet)."""
    try:
        return window.native.browser.webview
    except Exception:
        return None


def page_visible(window, on: bool) -> bool:
    """Show or hide the page's control. False when there's no control to tell, or it couldn't be told."""
    return _tell(window, lambda: bool(on))


def _tell(window, on) -> bool:
    """page_visible, with on() asked on the window's own thread."""
    control = _control(window)
    if control is None:
        return False
    try:
        from System import Action

        def apply():
            control.Visible = on()
        window.native.Invoke(Action(apply))     # WinForms controls change on their own thread only
        return True
    except Exception as e:
        print(f"  Couldn't tell the page it's {'shown' if on() else 'hidden'} ({e}).", flush=True)
        return False


def hide(window) -> None:
    _because(window, "tray", True)
    window.hide()


def show(window) -> None:
    """The window, then its page, whatever hid it."""
    window.show()
    with _lock:
        _hidden.clear()
    page_visible(window, True)


def follow_minimize(window) -> None:
    """Minimized: the page hidden. Restored or maximized (which is how a maximized window comes back): shown."""
    window.events.minimized += lambda *a: _because(window, "minimized", True)
    window.events.restored += lambda *a: _because(window, "minimized", False)
    window.events.maximized += lambda *a: _because(window, "minimized", False)


def covered(handle: int) -> bool:
    """A full-screen game is in front, on the screen this window is on."""
    import gamehold
    if sys.platform != "win32" or not gamehold.game_in_front():
        return False
    import ctypes
    from ctypes import wintypes as W
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = W.HWND
    user.MonitorFromWindow.restype = W.HMONITOR
    user.MonitorFromWindow.argtypes = (W.HWND, W.DWORD)
    front = user.GetForegroundWindow()
    return bool(front) and front != handle and user.MonitorFromWindow(front, 2) == user.MonitorFromWindow(handle, 2)      # 2: the nearest


def follow_game(window, over=lambda: False) -> None:
    """Look for a game over the window until over(). Started once the window is up (its handle exists then)."""
    try:
        handle = int(window.native.Handle.ToInt64())
        # picking the window shows its page at once, not at the next look
        window.native.Activated += lambda *a: _because(window, "game", False)
    except Exception as e:      # noqa: BLE001  another backend: the page goes on drawing, as before
        print(f"  Can't tell when a game covers the window ({e}).", flush=True)
        return

    def loop():
        while not over():
            try:
                _because(window, "game", covered(handle))
            except Exception:       # noqa: BLE001  can't tell: the page is shown
                _because(window, "game", False)
            time.sleep(LOOK)
    threading.Thread(target=loop, name="window-behind-game", daemon=True).start()
