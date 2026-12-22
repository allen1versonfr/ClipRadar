"""
The page told when Clip Radar's window can't be seen (6.12.3, window_vis.py), on a fake pywebview window: no window
opens here.

  - hiding: the WebView2 control is hidden before the window (a control in a window already hidden counts as hidden,
    so hiding it then wouldn't tell WebView2); showing: the window first, then the control
  - minimized: the page hidden; restored or maximized (how a maximized window comes back): shown
  - no control (another backend, not created yet) or one that throws: the window still hides and shows, nothing raises

  python tests/test_window_vis.py
"""

from __future__ import annotations

import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
sys.path.insert(0, os.path.join(HERE, "..", "src"))

# pythonnet's System.Action, faked: it wraps the function and Invoke runs it
sys.modules["System"] = types.SimpleNamespace(Action=lambda fn: fn)

import window_vis  # noqa: E402

failures: list[str] = []


def check(name: str, ok: bool, extra=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({extra})" if extra and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


class Event:
    def __init__(self):
        self.items = []

    def __iadd__(self, fn):
        self.items.append(fn)
        return self

    def fire(self):
        for fn in self.items:
            fn()


class Window:
    def __init__(self, log, control=True, broken=False):
        self.log = log
        outer = self

        class Control:
            @property
            def Visible(self):
                return True

            @Visible.setter
            def Visible(self, on):
                if broken:
                    raise RuntimeError("control gone")
                outer.log.append(f"control {'shown' if on else 'hidden'}")

        def invoke(fn):
            outer.log.append("invoke")
            fn()
        browser = types.SimpleNamespace(webview=Control()) if control else None
        self.native = types.SimpleNamespace(browser=browser, Invoke=invoke)
        self.events = types.SimpleNamespace(minimized=Event(), restored=Event(), maximized=Event())

    def hide(self):
        self.log.append("window hidden")

    def show(self):
        self.log.append("window shown")


def steps(log):
    return [s for s in log if s != "invoke"]


log: list[str] = []
w = Window(log)
window_vis.hide(w)
check("hide: the control first, then the window", steps(log) == ["control hidden", "window hidden"], log)
check("hide: the control is changed on the window's own thread", "invoke" in log, log)
log.clear()
window_vis.show(w)
check("show: the window first, then the control", steps(log) == ["window shown", "control shown"], log)

log.clear()
window_vis.follow_minimize(w)
w.events.minimized.fire()
check("minimized: the page hidden", steps(log) == ["control hidden"], log)
log.clear()
w.events.restored.fire()
check("restored: the page shown", steps(log) == ["control shown"], log)
log.clear()
w.events.minimized.fire()
w.events.maximized.fire()
check("back from minimized into maximized: the page shown", steps(log) == ["control hidden", "control shown"], log)

# a game over the window (6.18.1): each reason to hide the page is kept apart
log.clear()
window_vis._because(w, "game", True)
check("a game over the window: the page hidden", steps(log) == ["control hidden"], log)
window_vis._because(w, "game", True)
w.events.minimized.fire()
check("minimized as well: nothing more to tell it", steps(log) == ["control hidden"], log)
window_vis._because(w, "game", False)
check("the game goes, the window still minimized: the page stays hidden", steps(log) == ["control hidden"], log)
w.events.restored.fire()
check("restored: shown", steps(log) == ["control hidden", "control shown"], log)
log.clear()
window_vis._because(w, "game", True)
window_vis.show(w)
check("opened from the notification area or a second start: shown, whatever hid it", steps(log)
      == ["control hidden", "window shown", "control shown"] and not window_vis._hidden, log)

# picked at the moment the look decided to hide it: the last word is what's true when the window's thread gets to it
log.clear()
invoke = w.native.Invoke
w.native.Invoke = lambda fn: (window_vis._hidden.discard("game"), invoke(fn))
window_vis._because(w, "game", True)
w.native.Invoke = invoke
check("picked while it was being hidden: not left blank", steps(log) == ["control shown"], log)

# the look itself: it hides and shows as the game comes and goes, and stops with the window
import time  # noqa: E402
over, there, picked = [False], [True], Event()
w.native.Handle = types.SimpleNamespace(ToInt64=lambda: 5)
w.native.Activated = picked
window_vis.covered, window_vis.LOOK = (lambda handle: there[0]), 0.01
log.clear()
window_vis.follow_game(w, lambda: over[0])
time.sleep(0.2)
there[0] = False
time.sleep(0.2)
over[0] = True
check("a game comes and goes: hidden, then shown, once each", steps(log) == ["control hidden", "control shown"], log)
time.sleep(0.05)
log.clear()
window_vis._because(w, "game", True)
w.native.Activated.items[-1]()
check("the window picked: shown at once", steps(log) == ["control hidden", "control shown"], log)

log.clear()
w = Window(log, control=False)
check("no control: page_visible says so", window_vis.page_visible(w, False) is False)
window_vis.hide(w)
window_vis.show(w)
check("no control: the window still hides and shows", steps(log) == ["window hidden", "window shown"], log)

log.clear()
w = Window(log, broken=True)
try:
    window_vis.hide(w)
    raised = False
except Exception:
    raised = True
check("a control that throws: nothing raises, the window still hides", not raised and steps(log) == ["window hidden"],
      log)
check("a control that throws: page_visible says so", window_vis.page_visible(w, True) is False)

w = types.SimpleNamespace(hide=lambda: None)
check("no native window at all (another backend): page_visible says so", window_vis.page_visible(w, False) is False)

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
