"""
The upload window can be seen (6.31.1): Upload to YouTube and Upload to TikTok seemed to do nothing when the browser was
still running with its window closed, or its window was minimised or behind Clip Radar. No browser is needed.

  python tests/test_studio_window.py
"""

from __future__ import annotations

import os
import sys
import tempfile

os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ.pop("CLIPRADAR_STUDIO_HEADLESS", None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import cdp  # noqa: E402
import studio_auto  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


did: list = []
tabs = {1: [], 2: [{"type": "page", "url": "about:blank"}], 3: [{"type": "service_worker", "url": "x"}]}
cdp.targets = lambda port, timeout=3.0: tabs[port]
studio_auto.find_browser = lambda: "browser"
studio_auto._close_profile_browser = lambda: did.append("closed") or True
studio_auto._start_browser = lambda exe, url, recovering=False: did.append("started") or 2

for port, what in ((1, "nothing open"), (3, "only a worker")):
    del did[:]
    studio_auto._state["port"] = port
    studio_auto._profile_port = lambda p=port: p
    got = studio_auto.open_browser("u")
    check(f"a browser running with {what} is closed and opened again", (got, did) == (2, ["closed", "started"]), (got, did))
del did[:]
check("one with a tab is used as it is", studio_auto.open_browser("u") == 2 and not did, did)


class Page:
    def __init__(self, state="normal", fail=False):
        self.state, self.fail, self.calls = state, fail, []

    def call(self, method, timeout=20.0, **kw):
        if self.fail:
            raise cdp.CDPError("gone")
        self.calls.append((method, kw))
        return {"windowId": 7, "bounds": {"windowState": self.state}} if method == "Browser.getWindowForTarget" else {}


raised: list = []
raise_window = studio_auto._raise_window
studio_auto._raise_window, studio_auto._browser_pid = raised.append, lambda port: 42
real, sys.platform = sys.platform, "win32"
try:
    p = Page("minimized")
    studio_auto.show_window(p)
    check("a minimised window is opened up", ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "normal"}}) in p.calls, p.calls)
    check("and put in front of Clip Radar", raised == [42], raised)
    p = Page()
    studio_auto.show_window(p)
    check("the rest of a batch doesn't come in front again", raised == [42] and "Browser.setWindowBounds" not in [c[0] for c in p.calls], (raised, p.calls))
    studio_auto._shown_at[0] = 0.0
    p = Page("minimized")
    with studio_auto.in_background(True):
        studio_auto.show_window(p)
    check("a scheduled post leaves the window where it is", not p.calls and raised == [42], (p.calls, raised))
    studio_auto.show_window(Page(fail=True))
    check("a window that can't be shown doesn't stop the upload", True)
finally:
    sys.platform = real
if real == "win32":
    raise_window(os.getpid())
    check("Windows: a program with no browser window is left alone", True)

print()
print("ALL STUDIO WINDOW CHECKS PASSED" if not failures else f"{len(failures)} FAILED: " + "; ".join(failures))
sys.exit(1 if failures else 0)
