"""
Upload a clip to TikTok Studio for you (4.18): Clip Radar opens TikTok Studio in a browser window of
its own (Edge, or Chrome), puts the video in, types the caption, and, only when "Press Post for me"
is on, presses Post. You sign in to TikTok in that window once; it keeps its own profile in Clip
Radar's data folder, apart from your everyday browser.

TikTok's page isn't an API: when TikTok changes it, a step here can stop working. Every step waits for
what it needs and says which step failed, and anything that fails leaves the window open with the
video and caption ready for you to finish by hand (the caption is also copied). Clip Radar only says
a clip was posted when it saw TikTok confirm it.

The page is found by what it shows (the file box, the caption box, the button that says Post), kept in
SELECTORS below, so an update to them is one place. CLIPRADAR_STUDIO_BROWSER picks the browser (tests).

The same window uploads an exported VOD to YouTube Studio: that's youtube_auto.py (hardening phase 6), which uses the
browser plumbing here (the window, its tabs, waiting for the page, the fingerprint of a failed upload, one upload at a
time) as studio_auto.<name>. Its names are re-exported at the end of this file.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import procjob  # noqa: E402
import sys
import threading
import time
import unicodedata
import urllib.request
from typing import Callable, Optional

import cdp

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
PROFILE = "studio-browser"
LOGIN_WAIT = 15 * 60          # time to sign in to TikTok the first time
UPLOAD_WAIT = 15 * 60         # a long clip on a slow connection
UPLOAD_BPS = 500e3            # 6.37.0: a big file (a compilation) gets longer: what this many bytes a second would take
CAPTION_MAX = 4000            # TikTok Studio's caption limit (characters); longer ones are shortened to fit
_state: dict = {"proc": None, "port": 0}

# How the upload page is recognised. Each is a JavaScript expression run in the page.
SELECTORS = {
    # the hidden file box TikTok's "Select video" button opens
    "file": "document.querySelector('input[type=file][accept*=video]') || document.querySelector('input[type=file]')",
    # the caption box: a rich text editor (contenteditable), in the caption area when it can be told apart
    "caption": ("(() => { for (const sel of ['[data-e2e=caption_container] [contenteditable=true]', "
                "'.public-DraftEditor-content[contenteditable=true]', '[contenteditable=true]']) { "
                "const e = [...document.querySelectorAll(sel)].find(x => x.getClientRects().length && "
                "getComputedStyle(x).visibility === 'visible'); if (e) return e } return null })()"),
    # the Post button (not "Save draft", not "Discard"), and whether it can be pressed yet. By TikTok's own mark
    # first; by its word in the languages TikTok Studio is in after that (4.36: English only before)
    "post": ("document.querySelector('button[data-e2e=post_video_button]') || [...document.querySelectorAll('button')]"
             ".find(b => /^\\s*(post|publicar|publier|posten|veröffentlichen|pubblica|postar|опубликовать|"
             "投稿|게시|发布|發佈|yayınla|opublikuj|publiceren|đăng|โพสต์|kirim|posting)\\s*$/i.test(b.innerText || ''))"),
    # TikTok asking you to sign in first
    "login": "/\\/login/.test(location.pathname) || !!document.querySelector('[data-e2e=login-modal], #login-modal')",
    # TikTok saying the post went through
    "posted": ("/\\/tiktokstudio\\/content/.test(location.pathname) || /(video|post) (has been|was) "
               "(uploaded|posted|published)|your video is being uploaded/i.test(document.body.innerText || '')"),
    # TikTok saying it couldn't take the video (4.36: before, Clip Radar waited the full 15 minutes for Post)
    "upload_error": ("(() => { const t = document.body.innerText || ''; const m = t.match(/[^\\n]*(upload failed|"
                     "couldn.t upload|could not upload|couldn.t be uploaded|unable to upload|failed to upload|"
                     "file is too (large|big)|exceeds the (maximum|size)|(format|file type) (isn.t|is not) supported|"
                     "unsupported (video|file|format))[^\\n]*/i); return m ? m[0].trim().slice(0, 200) : '' })()"),
}
# the video went in: the caption box is showing (it can be in the page, hidden, before TikTok takes the file)
SHOWN_CAPTION = f"((e) => !!e && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length))({SELECTORS['caption']})"
# TikTok's "Post now", when it asks to confirm a post (in the languages TikTok Studio is in)
POST_NOW = ("[...document.querySelectorAll('button')].find(x => /^\\s*(post now|publicar ahora|publier maintenant|"
            "jetzt posten|jetzt veröffentlichen|pubblica ora|postar agora|publicar agora|опубликовать сейчас|"
            "今すぐ投稿|지금 게시|立即发布|立即發佈|şimdi yayınla|opublikuj teraz|nu publiceren|đăng ngay|"
            "posting sekarang)\\s*$/i.test(x.innerText || ''))")


class StudioError(RuntimeError):
    """A step that couldn't be done; .step names it, for the message and the fallback."""

    def __init__(self, step: str, msg: str):
        super().__init__(msg)
        self.step = step


def find_browser() -> str:
    """Edge (every Windows 10 and 11 PC has it), else Chrome; CLIPRADAR_STUDIO_BROWSER first."""
    env = os.environ.get("CLIPRADAR_STUDIO_BROWSER", "")
    if env:
        return env if os.path.isfile(env) else ""
    if sys.platform == "win32":
        roots = [os.environ.get(k, "") for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            for root in roots:
                p = os.path.join(root, rel) if root else ""
                if p and os.path.isfile(p):
                    return p
        return ""
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return ""


def available() -> bool:
    return bool(find_browser())


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _profile_dir() -> str:
    import paths
    d = os.path.join(str(paths.DATA_DIR), PROFILE)
    os.makedirs(d, exist_ok=True)
    return d


PORT_FILE = "clipradar-port"


def _profile_port() -> int:
    """The DevTools port of a browser already open with Clip Radar's TikTok profile, or 0: the one Clip Radar
    noted in the profile when it opened the window, or the browser's own note (DevToolsActivePort), if it
    still answers."""
    for name in (PORT_FILE, "DevToolsActivePort"):
        try:
            with open(os.path.join(_profile_dir(), name), encoding="utf-8") as f:
                port = int((f.readline() or "0").strip() or 0)
        except (OSError, ValueError):
            continue
        if port and cdp.alive(port):
            return port
    return 0


def _note_port(port: int) -> None:
    try:
        with open(os.path.join(_profile_dir(), PORT_FILE), "w", encoding="utf-8") as f:
            f.write(str(port))
    except OSError:
        pass


def _profile_processes() -> list:
    """(pid, is the main process) of every browser process on Clip Radar's TikTok profile. Told apart by the
    exact profile in their command line, so your everyday Edge or Chrome is never one of them."""
    name = os.path.basename(find_browser())
    if sys.platform == "win32":
        ps = (f"Get-CimInstance Win32_Process -Filter \"Name='{name}'\" | "
              "ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }")
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]
    else:
        cmd = ["ps", "-eo", "pid=,args="]
    try:
        out = procjob.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                             stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    mine = re.compile(r"--user-data-dir=\"?" + re.escape(_profile_dir()) + r"\"?(\s|$)", re.I)
    found = []
    for line in out.splitlines():
        pid, _, rest = line.strip().partition(" ")
        if pid.isdigit() and mine.search(rest):
            found.append((int(pid), "--type=" not in rest))
    return found


def _end_process(pid: int, force: bool) -> bool:
    """Ask a browser process to close (force: end it). False if that couldn't be done."""
    try:
        if sys.platform == "win32":
            cmd = ["taskkill", "/PID", str(pid), "/T"] + (["/F"] if force else [])
            return procjob.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=10,
                                  creationflags=CREATE_NO_WINDOW).returncode == 0
        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _close_profile_browser() -> bool:
    """Close whatever holds the TikTok profile without a DevTools port, so the window can open again. Asked
    nicely first (TikTok stays signed in), then ended: it may have no window to answer with. True if it's gone."""
    found = _profile_processes()
    if not found:
        return False
    mains = [pid for pid, main in found if main] or [pid for pid, _ in found]
    asked = [_end_process(pid, force=False) for pid in mains]
    end = time.time() + (6 if all(asked) else 0)
    while time.time() < end:
        if not _profile_processes():
            return True
        time.sleep(0.5)
    for pid, _ in _profile_processes():
        _end_process(pid, force=True)
    end = time.time() + 5
    while time.time() < end:
        if not _profile_processes():
            return True
        time.sleep(0.5)
    return False


def open_browser(url: str) -> int:
    """The DevTools port of Clip Radar's TikTok window, opening it (at url) if it isn't open."""
    port = _state["port"]
    if port and cdp.alive(port) and not _windowless(port):
        return port
    # 4.36: the window may still be open from before Clip Radar restarted. Starting the browser again with the
    # same profile only hands the link to that window and exits, so the new port never answered and it failed
    port = _profile_port()
    if port and _windowless(port):
        # 6.31.1: Edge can go on running with its window closed. It answered, so nothing was opened and nothing showed
        print("  The browser is running without a window; opening it again", flush=True)
        _close_profile_browser()
        port = 0
    if port:
        _state["port"] = port
        return port
    exe = find_browser()
    if not exe:
        raise StudioError("browser", "Clip Radar needs Microsoft Edge or Google Chrome to upload for you.")
    # 4.38: a browser can hold the profile with no DevTools port (nothing Clip Radar can drive, often nothing
    # on screen either), and every start is handed to it and lost until it goes. It's closed, then started again
    for attempt in range(2):
        port = _start_browser(exe, url, recovering=bool(attempt))
        if port:
            _state["port"] = port
            return port
        if attempt:
            break
        if not _close_profile_browser() and _profile_processes():
            break
    code = _state["proc"].poll() if _state["proc"] else None
    print(f"  TikTok window: the browser didn't open a DevTools port (exit code {code})", flush=True)
    raise StudioError("browser", "The browser wouldn't open Clip Radar's TikTok window.")


def _windowless(port: int) -> bool:
    """6.31.1: the browser answers but has no tab open at all, so no window, and nothing in it to lose."""
    try:
        return not any(t.get("type") == "page" for t in cdp.targets(port))
    except (OSError, ValueError):
        return False


_here = threading.local()
_shown_at = [0.0]
RAISE_AGAIN = 120.0         # seconds: an upload this soon after another (a batch) doesn't come in front of you again


@contextlib.contextmanager
def in_background(on: bool):
    """Uploads started in here (scheduled posts) leave the window where it is: you may be in a game."""
    before, _here.background = getattr(_here, "background", False), bool(on)
    try:
        yield
    finally:
        _here.background = before


def show_window(page: cdp.Page) -> None:
    """6.31.1: an upload you started shows its window: opened up when it was minimised, and in front of Clip Radar the
    first time. Reused while minimised or behind another window, it looked as if nothing happened. Never raises."""
    if getattr(_here, "background", False):
        return
    first = time.monotonic() - _shown_at[0] > RAISE_AGAIN or not _shown_at[0]
    _shown_at[0] = time.monotonic()
    try:
        w = page.call("Browser.getWindowForTarget", timeout=5)
        if (w.get("bounds") or {}).get("windowState") == "minimized":
            page.call("Browser.setWindowBounds", timeout=5, windowId=w["windowId"], bounds={"windowState": "normal"})
        page.call("Page.bringToFront", timeout=5)
    except (cdp.CDPError, OSError, KeyError):
        pass
    if first and sys.platform == "win32" and os.environ.get("CLIPRADAR_STUDIO_HEADLESS") != "1":
        try:
            _raise_window(_browser_pid(_state["port"]))
        except Exception as e:      # noqa: BLE001  a window left behind others isn't worth an upload
            print(f"  Couldn't bring the browser window to the front ({e})", flush=True)


def _browser_pid(port: int) -> int:
    """The browser's own process, as it says itself."""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3) as r:
        ws = json.loads(r.read().decode())["webSocketDebuggerUrl"]
    b = cdp.Page(ws)
    try:
        return next(int(p["id"]) for p in b.call("SystemInfo.getProcessInfo", timeout=5)["processInfo"] if p["type"] == "browser")
    finally:
        b.close()


def _raise_window(pid: int) -> None:
    """Windows: that process's windows opened up, moved back if they're off every screen, and put in front."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = [proc, wintypes.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    for f in (u.IsWindowVisible, u.IsIconic, u.SetForegroundWindow, u.GetWindowTextLengthW):
        f.argtypes = [wintypes.HWND]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HANDLE
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    found = []

    def each(h, _):
        owner, name = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        u.GetWindowThreadProcessId(h, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h):
            u.GetClassNameW(h, name, 64)
            if name.value.startswith("Chrome_WidgetWin"):
                found.append(h)
        return True
    u.EnumWindows(proc(each), 0)
    for h in found[:1]:
        if u.IsIconic(h):
            u.ShowWindow(h, 9)                          # SW_RESTORE
        if not u.MonitorFromWindow(h, 0):
            u.SetWindowPos(h, None, 60, 60, 0, 0, 0x0001 | 0x0004)      # SWP_NOSIZE | SWP_NOZORDER
        u.SetForegroundWindow(h)


def _start_browser(exe: str, url: str, recovering: bool = False) -> int:
    """Start the TikTok window; its DevTools port, or 0 if it never gave one."""
    port = _free_port()
    args = [exe, f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={_profile_dir()}", "--no-first-run", "--no-default-browser-check",
            # 6.31.0: videos go on being sent, and pages go on working, while the window is behind a game or minimised
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows", "--new-window", url]
    if os.environ.get("CLIPRADAR_STUDIO_HEADLESS") == "1":          # tests only
        args[1:1] = ["--headless=new", "--no-sandbox"]
    # not tied to Clip Radar (procjob): closing Clip Radar mustn't cut off an upload in progress
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    _state["proc"] = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      creationflags=flags if sys.platform == "win32" else 0)
    if os.environ.get("CLIPRADAR_STUDIO_HEADLESS") == "1":
        procjob.adopt(_state["proc"])       # tests: 15 hidden browsers were still open days later, holding 5 GB (6.54.1)
    end = time.time() + 30
    while time.time() < end:
        if cdp.alive(port):
            _note_port(port)
            return port
        if _state["proc"].poll() is not None:
            # it handed over to a window already open with this profile, or restarted itself (a browser update):
            # either takes a moment to show, so look for a few seconds, not once
            # Edge's launcher can exit before the replacement process finishes restoring the profile.
            end = min(end, time.time() + (15 if recovering else 4))
            got = _profile_port()
            if got:
                return got
        time.sleep(0.3)
    return 0


def _answer_dialogs(page: cdp.Page) -> bool:
    """Answer a question the page put up ("Leave site?", an alert): it stops the page, and every script run in
    it, until someone clicks. True if there was one."""
    asked = [e for e in page.events if e.get("method") == "Page.javascriptDialogOpening"]
    if not asked:
        return False
    page.events = [e for e in page.events if e.get("method") != "Page.javascriptDialogOpening"]
    try:
        page.call("Page.handleJavaScriptDialog", timeout=5, accept=True)
    except cdp.CDPError:
        pass                                        # already gone
    return True


def _clear_dialog(page: cdp.Page) -> None:
    """A question left open on the page from before (it stops every script, and even Page.enable): answered."""
    try:
        page.call("Page.handleJavaScriptDialog", timeout=3, accept=True)
    except cdp.CDPError:
        pass                                        # none showing: the usual case


def _navigate(page: cdp.Page, url: str, check: Callable, seconds: float = 30) -> None:
    """Open url in the tab. Started from inside the page, so a "Leave site?" question (a clip left in TikTok's
    editor) can be answered as soon as it shows: Page.navigate doesn't return until someone answers it, and
    answering only after it gave up left the page half-way (4.36)."""
    page.eval("window.__clipradar_old = true", timeout=5)
    page.eval(f"setTimeout(() => location.assign({json.dumps(url)}), 0), true", timeout=5)
    end = time.time() + seconds
    while time.time() < end:
        check()
        _answer_dialogs(page)
        try:
            if page.eval("!window.__clipradar_old && document.readyState !== 'loading'", timeout=1.5):
                return
        except cdp.CDPError:
            pass                                    # navigating, or held by a question (answered next time round)
        time.sleep(0.2)
    raise cdp.CDPError(f"The Studio page didn't open ({url}).")


def _shown(what: str) -> str:
    """A control in the current step. Studio keeps inactive steps in the DOM."""
    return (f"(e => !!e && e.isConnected && e.getClientRects().length > 0 && "
            f"getComputedStyle(e).visibility === 'visible')({what})")


def _enabled(what: str) -> str:
    return (f"(e => {_shown('e')} && !e.disabled && !e.matches(':disabled, [disabled], [aria-disabled=true], .disabled') "
            f"&& !/disabled/i.test(e.className) && !e.closest('[inert]') && !e.querySelector('button:disabled, button[aria-disabled=true]'))({what})")


def _click_ready(page: cdp.Page, what: str, check: Callable, seconds: float) -> bool:
    """Re-resolve and check in the same script as the click. Never retry an ambiguous click."""
    end = time.monotonic() + seconds
    while True:
        check()
        if page.eval(f"(() => {{ const e = {what}; if (!({_enabled('e')})) return false; "
                     "e.scrollIntoView({block:'center'}); e.click(); return true })()", timeout=10):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.2)


def _wait(page: cdp.Page, what: str, seconds: float, check: Callable, every: float = 0.25) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        check()
        _answer_dialogs(page)
        try:
            if page.eval(f"!!({what})", timeout=10):
                return True
        except cdp.CDPError as e:
            if "browser window was closed" in str(e).lower():
                raise
            # The page may be navigating; try again.
        time.sleep(every)
    return False


def _first(page: cdp.Page, whats: dict, seconds: float, check: Callable, every: float = 0.25) -> str:
    """Which of several things the page shows first (its key), or "" if none in time. Waiting for the upload
    box OR the sign-in page answers "signed in?" as soon as the page is up, instead of always waiting 4 s
    for a sign-in page that isn't coming."""
    expr = "(() => {" + "".join(f"if ({w}) return {json.dumps(k)};" for k, w in whats.items()) + "return ''})()"
    end = time.time() + seconds
    while time.time() < end:
        check()
        _answer_dialogs(page)
        try:
            got = page.eval(expr, timeout=10)
            if got:
                return got
        except cdp.CDPError as e:
            if "browser window was closed" in str(e).lower():
                raise
        time.sleep(every)
    return ""


def _fresh_page(page: cdp.Page, url: str, check: Callable) -> bool:
    """Whether the tab already shows an empty upload page (4.40): the window just opened on it, or nothing was put
    in since it loaded. Loading TikTok Studio again would only cost a few seconds. Still loading counts: waited for,
    up to 15 s. TikTok sending it to sign in counts too (the next step waits for that). A clip in TikTok's editor,
    or any other page, is not fresh."""
    path = json.dumps(re.sub(r"[?#].*$", "", url))
    try:
        if not page.eval(f"(location.origin + location.pathname) === {path}", timeout=5):
            return False
    except cdp.CDPError:
        return False
    # the editor first: a page with a clip in it can still have a file box
    got = _first(page, {"editor": SHOWN_CAPTION, "file": SELECTORS["file"], "login": SELECTORS["login"]}, 15, check)
    return got in ("file", "login")


_left_for_you: set = set()           # tabs with a video in and Post left to you (Press Post for me off)


def _tab(port: int, url: str) -> cdp.Page:
    """Do not navigate away from a YouTube upload when no TikTok tab exists. 6.31.0: nor from a clip that's waiting for
    you to press Post: opening the upload page there threw it away."""
    prefix = url.split("/tiktokstudio")[0]
    for t in cdp.targets(port):
        if t.get("type") == "page" and t.get("webSocketDebuggerUrl") and t.get("url", "").startswith(prefix):
            page = cdp.Page(t["webSocketDebuggerUrl"], t.get("id", ""))
            if page.id in _left_for_you:
                try:
                    if page.eval(SHOWN_CAPTION, timeout=5):
                        page.close()
                        continue
                except cdp.CDPError:
                    page.close()
                    continue
                _left_for_you.discard(page.id)
            return page
    t = cdp.new_tab(port, url)
    return cdp.Page(t["webSocketDebuggerUrl"], t.get("id", ""))


def _prepare_tab(port: int, page: cdp.Page, url: str, check: Callable, fresh: Callable) -> cdp.Page:
    """Recover a stalled tab only before the file is attached. Never replay a submission."""
    try:
        _clear_dialog(page)
        page.call("Page.enable")
        page.call("Page.bringToFront")
        if not fresh():
            _navigate(page, url, check, seconds=12)
        return page
    except cdp.CDPError:
        page.close()
        check()
        t = cdp.new_tab(port, url)
        page = cdp.Page(t["webSocketDebuggerUrl"], t.get("id", ""))
        try:
            page.call("Page.enable")
            page.call("Page.bringToFront")
            return page
        except Exception:
            page.close()
            raise


def _attach_file(page: cdp.Page, selector: str, path: str, check: Callable) -> bool:
    """Both Studios can replace the file picker while loading. Only retry a missing or detached node."""
    for _ in range(3):
        check()
        try:
            page.call("DOM.getDocument", depth=0)
            node = page.call("Runtime.evaluate", expression=selector)["result"]
            if node.get("objectId") and node.get("subtype") != "null":
                page.call("DOM.setFileInputFiles", files=[os.path.abspath(path)], objectId=node["objectId"])
                return True
        except cdp.CDPError as e:
            if not re.search("detached|could not find (object|node)|no node with given id", str(e), re.I):
                raise
        time.sleep(0.2)
    return False


def _set_file(page: cdp.Page, path: str, check: Callable) -> None:
    """Put the clip in TikTok's file box, and make sure TikTok took it: once in a while the page ignores
    the first file (its box was swapped while it loaded), so it's put in again, once."""
    for attempt in range(2):
        if not _wait(page, SELECTORS["file"], 60 if attempt == 0 else 10, check):
            raise StudioError("file box", "Couldn't find TikTok Studio's upload box. TikTok may have changed the page.")
        if not _attach_file(page, SELECTORS["file"], path, check):
            raise StudioError("file box", "Couldn't find TikTok Studio's upload box. TikTok may have changed the page.")
        states = {"error": SELECTORS["upload_error"], "caption": SHOWN_CAPTION}
        got = _first(page, states, 12 if attempt == 0 else 120, check)
        if got == "error":
            _upload_refused(page)
        if got == "caption":
            return
        # Only reselect a file when the picker explicitly reset. A slow upload may already be in progress.
        if not attempt and not page.eval(f"(e => !!e && e.files?.length === 0)({SELECTORS['file']})"):
            got = _first(page, states, 108, check)
            if got == "error":
                _upload_refused(page)
            if got == "caption":
                return
            break
    raise StudioError("caption box", "The video went in, but the caption box didn't appear.")


def _key(page: cdp.Page, key: str, code: str, vk: int, text: str = "", modifiers: int = 0, commands=None) -> None:
    down = dict(type="keyDown", key=key, code=code, windowsVirtualKeyCode=vk, modifiers=modifiers)
    if text:
        down["text"] = text
    if commands:
        down["commands"] = commands
    page.call("Input.dispatchKeyEvent", **down)
    page.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=vk, modifiers=modifiers)


def _box_empty(page: cdp.Page, seconds: float) -> bool:
    end = time.time() + seconds
    while True:
        if not _caption_words(_read_caption(page)):
            return True
        if time.time() >= end:
            return False
        time.sleep(0.05)


_NO_CAPTION_BOX = ("TikTok's caption box went away while Clip Radar was typing (TikTok's page may have shown an error). "
                   "Check the TikTok window, then paste the caption yourself (it's copied).")


def _clear_caption(page: cdp.Page) -> None:
    """Empty the caption box, and make sure it's empty before anything is typed (4.50.2). TikTok's editor can learn
    about a select-all a moment late, and Backspace then deletes one letter: the caption went in after what was
    there, once per try, and a clip was posted with its title three times. Ctrl+A with a longer pause each time,
    then the box's contents selected directly; if it still isn't empty, nothing is typed."""
    # 6.2.4: never execCommand('delete') here (6.2.1 did): TikTok's editor (Draft.js) breaks on a delete it didn't
    # handle itself, and the page falls back to its error screen (only Upload and Retry left). Keys only.
    focus = f"(() => {{ const e = {SELECTORS['caption']}; if (!e) return false; e.focus(); return true }})()"
    for pause in (0.0, 0.15, 0.5):
        if not page.eval(focus):
            raise StudioError("caption", _NO_CAPTION_BOX)
        _key(page, "a", "KeyA", 65, modifiers=2, commands=["selectAll"])
        if pause:
            time.sleep(pause)                       # let the editor take in the selection
        _key(page, "Backspace", "Backspace", 8)
        if _box_empty(page, 0.4):
            return
    if not page.eval(f"(() => {{ const e = {SELECTORS['caption']}; if (!e) return false; e.focus(); "
                     "getSelection().selectAllChildren(e); return true })()"):
        raise StudioError("caption", _NO_CAPTION_BOX)
    time.sleep(0.5)
    _key(page, "Backspace", "Backspace", 8)
    if _box_empty(page, 0.5):
        return
    # 6.2.4: Backspace ignored (TikTok's editor does that at times): a space typed over the selection replaces it as
    # ordinary typing, which the editor handles itself. A lone space counts as empty (words are compared).
    page.eval(focus)
    _key(page, "a", "KeyA", 65, modifiers=2, commands=["selectAll"])
    time.sleep(0.15)
    page.call("Input.insertText", text=" ")
    if not _box_empty(page, 0.5):
        raise StudioError("caption", "Couldn't empty TikTok's caption box, so the caption wasn't typed (it would have "
                                     "gone in after what's there). Clear the box and paste it yourself (it's copied).")


def _ends_on_tag(text: str) -> bool:
    """Whether the text ends on a #hashtag or @mention: TikTok's suggestion list is open there."""
    return bool(re.search(r"[#@][^\s#@]+$", text))


# The ways the caption is put in, one per try (4.50.1). Trying the same way three times failed the same way three
# times. Each ends with a space after a closing hashtag or mention, so TikTok's suggestion list closes without
# picking from it: left open, leaving the box picks its top suggestion ("#fyp" became another tag), and Escape
# doesn't close TikTok's list.
def _put_typed(page: cdp.Page, caption: str) -> None:
    """All at once, as typing (an input method committing the text)."""
    page.call("Input.insertText", text=caption + (" " if _ends_on_tag(caption) else ""))


def _put_pasted(page: cdp.Page, caption: str) -> None:
    """As a paste: TikTok's editor (Draft.js) puts pasted text in itself, line breaks kept, where typed line breaks
    can be dropped and glue the hashtags to the words before them."""
    page.eval("(() => { const e = " + SELECTORS["caption"] + "; if (!e) return false; const d = new DataTransfer(); "
              f"d.setData('text/plain', {json.dumps(caption)}); "
              "e.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); "
              "return true })()")
    if _ends_on_tag(caption):
        page.call("Input.insertText", text=" ")


def _put_lines(page: cdp.Page, caption: str) -> None:
    """A line at a time, with Enter between lines, as a person types it. A line ending on a hashtag gets its space
    first, or Enter would pick from the suggestion list."""
    for i, line in enumerate(caption.split("\n")):
        if i:
            _key(page, "Enter", "Enter", 13, text="\r")
        if line:
            page.call("Input.insertText", text=line + (" " if _ends_on_tag(line) else ""))


PUT_CAPTION = (_put_typed, _put_pasted, _put_lines)


def _type_caption(page: cdp.Page, caption: str) -> None:
    """Replace TikTok's caption (it starts with the file name) with ours. TikTok's editor sometimes drops
    or doubles typed text while it's still setting up, picks a hashtag suggestion, or drops line breaks, so the
    result is read back and put in again, a different way each time (PUT_CAPTION), until it's exactly the caption."""
    want = _caption_words(caption)
    for put in PUT_CAPTION:
        _clear_caption(page)
        put(page, caption)
        # Escape closes a hashtag or mention list without picking from it (where it does); then leave the box
        _key(page, "Escape", "Escape", 27)
        page.eval("document.activeElement && document.activeElement.blur && document.activeElement.blur(), true")
        # the editor settles a moment after typing (and can still change it): right for half a second in a row
        end, since = time.time() + 2.0, None
        while time.time() < end:
            if _caption_ok(page, want):
                since = since or time.time()
                if time.time() - since >= 0.5:
                    return
            else:
                since = None
            time.sleep(0.1)
    # what TikTok's box held, for the log: the next difference to allow for is in it (4.40)
    try:
        # ascii(): escaped, since an emoji can't be printed where the log isn't UTF-8 (and it's the emoji that matter)
        print(f"  TikTok caption: typed {ascii(caption)}, the box shows {ascii(_read_caption(page)[:300])}", flush=True)
    except (cdp.CDPError, OSError):
        pass
    raise StudioError("caption", "The caption didn't go in as written. Paste it yourself (it's copied).")


def fit_caption(caption: str, limit: Optional[int] = None) -> str:
    """The caption within TikTok's limit: the words before the hashtags are shortened (ending on a whole word,
    with '…'), the hashtags kept; only when the hashtags alone don't fit do the last ones go. TikTok's editor
    cuts a longer caption off wherever it hits the limit, and the caption then never read back as written."""
    limit = limit or CAPTION_MAX
    caption = (caption or "").strip()
    if len(caption) <= limit:
        return caption
    words = caption.split(" ")
    tags_at = len(words)
    while tags_at > 0 and words[tags_at - 1].lstrip("\n").startswith("#"):
        tags_at -= 1
    head, tags = " ".join(words[:tags_at]).rstrip(), " ".join(words[tags_at:]).strip()
    sep = "\n\n" if tags and "\n" in caption else " "
    room = limit - (len(tags) + len(sep) if tags else 0) - 1
    if room < 10:                                   # the hashtags alone don't fit: drop the last ones
        keep = []
        for t in tags.split():
            if len(" ".join(keep + [t])) > limit:
                break
            keep.append(t)
        return " ".join(keep)
    cut = head[:room].rsplit(" ", 1)[0].rstrip(" ,.;:-") if " " in head[:room] else head[:room]
    return (cut + "…" + (sep + tags if tags else "")).strip()


_INVISIBLE = set("\u200b\u200c\u200d\u2060\ufeff\ufe0e\ufe0f")


def _caption_words(text: str) -> list:
    """The caption's words, as compared between what was typed and what TikTok's box shows (4.40). TikTok's editor
    doesn't give back exactly what went in, and every difference that isn't a real one stopped an upload at
    "The caption didn't go in as written". Not differences: invisible characters (around hashtags), how a letter
    is encoded, and emoji, which an editor can draw as pictures that its text leaves out. Words and hashtags are."""
    text = unicodedata.normalize("NFC", text or "")
    text = "".join(ch for ch in text if ch not in _INVISIBLE and unicodedata.category(ch) not in ("So", "Sk", "Cs"))
    return text.split()


def _read_caption(page: cdp.Page) -> str:
    return page.eval(f"((({SELECTORS['caption']}) || {{}}).innerText || '').trim()") or ""


def _caption_ok(page: cdp.Page, want: list) -> bool:
    return _caption_words(_read_caption(page)) == want


# 5.9.0 (docs/plans/learning-from-views.md): after TikTok says a clip was posted it shows the list of your posts
# (/tiktokstudio/content), newest first, each with a link to the post. Kept apart from SELECTORS because the saved
# fingerprints of TikTok's real page were taken before this was looked for (as YouTube's YT_DIALOG): a fingerprint
# records it (_site_selectors), and the next one saved on the owner's PC shows whether TikTok's page has it.
POST_LINK = {
    "post_link": """[...document.querySelectorAll('a[href*="/video/"]')].find(a => /\\/video\\/\\d{8,}/.test(a.href))""",
}
# 5.13.0 (scheduled posting, phase B): TikTok Studio's own scheduling, "When to post: Now / Schedule", then a date and
# a time. GUESSES until scripts/studio_check.py --file … --schedule has been run on a signed-in PC (its fingerprint
# records each of these): Settings › Posting schedule's Who posts it starts on Clip Radar, so nothing relies on them
# unless you choose TikTok, and anything that doesn't match falls back to Clip Radar posting it at the time.
_SCHED_WORDS = ("schedule|programar|programmer|planifier|planen|zeitplan|programmare|pianifica|agendar|agendamento|"
                "запланировать|スケジュール|予約投稿|예약|定时发布|定時發佈|預約|zamanla|zaplanuj|inplannen|lên lịch|ตั้งเวลา|jadwalkan")
SCHEDULE = {
    # the "Schedule" choice under When to post: TikTok's own mark, a radio with that value, or a label with the word
    "schedule_option": ("document.querySelector('[data-e2e=schedule_radio] input, input[type=radio][value=schedule i]') || "
                        "[...document.querySelectorAll('label, [role=radio]')].find(e => new RegExp('^\\s*(" + _SCHED_WORDS +
                        ")\\s*$', 'i').test(e.innerText || ''))"),
    "schedule_date": ("document.querySelector('[data-e2e=schedule-date-input] input, input[data-e2e=schedule-date-input], "
                      "[class*=scheduled-picker] input[class*=date i], [class*=date-picker] input')"),
    "schedule_time": ("document.querySelector('[data-e2e=schedule-time-input] input, input[data-e2e=schedule-time-input], "
                      "[class*=scheduled-picker] input[class*=time i], [class*=time-picker] input')"),
    # the final button once Schedule is chosen (it says Schedule instead of Post)
    "schedule_button": ("document.querySelector('button[data-e2e=post_video_button]') || [...document.querySelectorAll('button')]"
                        ".find(b => new RegExp('^\\s*(" + _SCHED_WORDS + ")\\s*$', 'i').test(b.innerText || ''))"),
}


class ScheduleRefused(Exception):
    """The platform's own schedule couldn't be set, or read back as something else: nothing was pressed, so the post
    falls back to Clip Radar posting it at the time (phase A). .why says what happened."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def set_schedule(page: cdp.Page, local: str, sels: dict, check: Callable[[], None], lang: str = "") -> str:
    """Choose Schedule and write the date and time (local: 'YYYY-MM-DDTHH:MM') into the boxes, as they write their own;
    then read them back. Returns what the page shows (as local). Raises ScheduleRefused when a box isn't there or what
    it shows isn't the time asked for. Presses nothing final."""
    import native_schedule as ns
    if not page.eval(f"!!({sels['schedule_option']})", timeout=10):
        raise ScheduleRefused("its Schedule option wasn't on the page")
    page.eval(f"(e => {{ e.click(); return true }})({sels['schedule_option']})", timeout=10)
    if not _wait(page, f"!!({sels['schedule_date']}) && !!({sels['schedule_time']})", 10, check):
        raise ScheduleRefused("its date and time boxes didn't appear")
    day, hm = local[:10], local[11:16]
    for which, text in (("schedule_date", lambda smp: ns.date_text(day, smp, lang)), ("schedule_time", lambda smp: ns.time_text(hm, smp))):
        sample = page.eval(f"{ns.READ_VALUE}({sels[which]})", timeout=10) or ""
        page.eval(f"{ns.SET_VALUE}({sels[which]}, {json.dumps(text(sample))})", timeout=10)
    time.sleep(0.3)
    shown_d = ns.parse_date(page.eval(f"{ns.READ_VALUE}({sels['schedule_date']})", timeout=10) or "", lang)
    shown_t = ns.parse_time(page.eval(f"{ns.READ_VALUE}({sels['schedule_time']})", timeout=10) or "")
    shown = f"{shown_d}T{shown_t}" if shown_d and shown_t else ""
    if shown != local[:16]:
        raise ScheduleRefused(f"it showed {shown or 'something Clip Radar couldn’t read'} instead of {local[:16]}")
    return shown


# the newest few post links on that page, each with the text around it (its caption), to find the one just posted.
# 5.10.0: up to 3 pinned posts come first on that list (seen on the owner's PC, #155), so 9 are read, not 6
_POST_LINKS_JS = """[...document.querySelectorAll('a[href*="/video/"]')].filter(a => /\\/video\\/\\d{8,}/.test(a.href))
  .slice(0, 9).map(a => { let e = a, t = ''; for (let i = 0; i < 6 && e; i++) { t = e.innerText || ''; if (t.length > 12) break;
  e = e.parentElement } return {href: a.href, text: t.slice(0, 600)} })"""
POST_LINK_WAIT = 30          # seconds TikTok's list of posts gets to show the new one (5.16.0: was 20)
POST_LINK_SLACK = 15 * 60    # a post on the list made this long before the upload started can still be it (clock skew)


def tiktok_time(vid) -> Optional[float]:
    """When a TikTok post was made, from its id: TikTok's ids start with the Unix time in their top 32 bits
    (7714741545034861855 >> 32 is 2 Dec 2026, 11:17). None for something that isn't one."""
    try:
        t = int(str(vid)) >> 32
    except (TypeError, ValueError):
        return None
    return float(t) if 1.45e9 < t < time.time() + 2 * 86400 else None


def _same_caption(caption: str, text: str) -> bool:
    """Whether a post's text on TikTok's list is the caption that was typed: most of its first words are there."""
    want = [w.lower().strip("#") for w in _caption_words(caption)][:8]
    have = {w.lower().strip("#") for w in _caption_words(text)}
    return bool(want) and sum(w in have for w in want) >= max(1, round(0.75 * len(want)))


def _video_id(href: str) -> str:
    m = re.search(r"/video/(\d{8,25})", href or "")
    return m.group(1) if m else ""


def post_link(page: cdp.Page, caption: str, check: Callable[[], None], seconds: float = POST_LINK_WAIT,
              after: float = 0.0) -> str:
    """The new post's link from TikTok Studio's list of posts, once the caption that was typed shows there; '' if it
    doesn't in time (the post is then found or pasted later). Only reads the page: never clicks or navigates.
    5.16.0: a post made before `after` (the upload's start, less POST_LINK_SLACK) is never it, however alike its
    caption: a pinned or older post with the same hashtags was taken for the new one. Of several that match, the
    newest is picked."""
    end = time.time() + seconds
    while time.time() < end:
        check()
        try:
            rows = page.eval(_POST_LINKS_JS, timeout=10) or []
        except cdp.CDPError:
            rows = []
        best, best_t = "", -1.0
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict) or not _same_caption(caption, str(r.get("text") or "")):
                continue
            href = str(r.get("href") or "")
            made = tiktok_time(_video_id(href))
            if after and made is not None and made < after - POST_LINK_SLACK:
                continue
            if (made or 0.0) > best_t:
                best, best_t = href, made or 0.0
        if best:
            return best
        time.sleep(1.0)
    return ""


_one_at_a_time = threading.Lock()


class Watch:
    """6.31.0: how long each step of an upload takes, wrapped around its step function. took() is Clip Radar's own
    time: waiting for the video to be sent, for you to sign in or for the upload before it isn't in it."""
    OUT = ("Uploading the video", "Waiting for", "Sign in", "YouTube is still receiving")

    def __init__(self, step: Callable[[str], None]):
        self.step, self.steps, self.at = step, [], None

    def __call__(self, text: str):
        self._end()
        self.at = (text, time.monotonic())
        self.step(text)

    def _end(self):
        if self.at:
            self.steps.append((self.at[0], time.monotonic() - self.at[1]))
            self.at = None

    def took(self, site: str) -> float:
        self._end()
        own = sum(s for t, s in self.steps if not t.startswith(self.OUT))
        rest = sum(s for t, s in self.steps) - own
        print(f"  {site} upload: {own:.1f} s, and {rest:.1f} s waiting for the video to be sent or for you ("
              + ", ".join(f"{t.split('.')[0]} {s:.1f}" for t, s in self.steps) + ")", flush=True)
        return round(own, 1)


def upload(path: str, caption: str, press_post: bool, url: str, step: Callable[[str], None],
           check: Callable[[], None] = lambda: None, schedule_at: str = "") -> dict:
    """Drive TikTok Studio's upload page. Returns {"posted": bool, "pressed": bool, "url": the new post's link or ''};
    raises StudioError.
    One upload at a time (two would fight over the same tab). If the window or its tab goes away before
    selecting the file, it starts again once; after selection or a refused step, it never uploads a duplicate.
    A failure is recorded in the error log with what the page looked like (fingerprint)."""
    at: dict = {}
    watch = Watch(step)
    try:
        r = _upload(path, caption, press_post, url, watch, check, at, schedule_at)
        took = watch.took("TikTok")
        return dict(r, took=took) if watch.steps else r
    except StudioError as e:
        _record_failure("tiktok", e, at.get("fingerprint"))
        raise
    except ScheduleRefused as e:
        # 5.13.0: recorded like a failed step, with what the page looked like: it shows which schedule box was missing
        _record_failure("tiktok", StudioError("schedule box", f"TikTok's schedule: {e.why}"), at.get("fingerprint"))
        raise


def _upload(path: str, caption: str, press_post: bool, url: str, step: Callable[[str], None],
            check: Callable[[], None], at: dict, schedule_at: str = "") -> dict:
    if not os.path.isfile(path):
        raise StudioError("file", "That clip's file isn't there any more. Render it again first.")
    caption = fit_caption(caption)
    if not _one_at_a_time.acquire(blocking=False):
        step("Waiting for the upload before it to finish")
        while not _one_at_a_time.acquire(timeout=1.0):
            check()
    try:
        for attempt in range(2):
            at.clear()
            at.update(step="browser", pressed=False)        # how far it got, for what a failure means

            def where(s: str):
                at["step"] = STEP_OF.get(s, at["step"])
                step(s)
            try:
                return _upload_once(path, caption, press_post, url, where, check, at,
                                    **({"schedule_at": schedule_at} if schedule_at else {}))
            except (cdp.CDPError, OSError) as e:
                if at["pressed"]:
                    # 4.45: Post was pressed. Starting again would upload, and maybe post, the clip a second time
                    raise StudioError("post", "Lost Clip Radar's TikTok window after pressing Post. Check your TikTok "
                                              "profile before uploading it again: it may have been posted.") from None
                if str(e).startswith(PAGE_SCRIPT):
                    # 4.45: TikTok's page didn't have what a step looks for. That isn't the window going away: starting
                    # again uploaded the video a second time, then said the window was lost and opened TikTok in
                    # your own browser too
                    raise StudioError(at["step"], f"TikTok Studio's page didn't respond as expected while "
                                                  f"{STEP_WORDS.get(at['step'], 'uploading')}. TikTok may have changed "
                                                  "the page: finish it in the TikTok window.") from None
                if at.get("file_requested"):
                    raise StudioError(at["step"], "Lost contact with TikTok after selecting the video. "
                                      "Check Studio for the upload before trying again.") from None
                if attempt:
                    raise StudioError("browser", f"Lost Clip Radar's TikTok window ({e}). Try again.") from None
                step("The TikTok window went away; opening it again")
                _state["port"] = 0 if not cdp.alive(_state["port"]) else _state["port"]
    finally:
        _one_at_a_time.release()
    raise StudioError("browser", "Lost Clip Radar's TikTok window. Try again.")


PAGE_SCRIPT = "Page script failed"        # cdp.Page.eval's error when a script on the page throws
# the step names a failure carries (the UI says them: postStatus.ts TT_STEP), from the step lines shown
STEP_OF = {"Opening TikTok Studio": "browser", "Putting the video in": "file box", "Typing the caption": "caption box",
           "Uploading the video to TikTok": "upload", "Setting TikTok's schedule": "schedule box", "Pressing Post": "post",
           "Pressing Schedule": "post"}
STEP_WORDS = {"browser": "opening it", "file box": "putting the video in", "caption box": "typing the caption",
              "upload": "TikTok was taking the video in", "schedule box": "setting TikTok's schedule", "post": "pressing Post"}


# 6.31.0: what TikTok puts over the page that isn't about this post: a tour's "Got it", an offer to turn its checks on
# ("Cancel" there only), its cookie notice. Never a button that posts, discards or changes anything.
_PUT_AWAY = r"""(() => {
  const shown = e => e.getClientRects().length > 0, says = e => (e.innerText || '').replace(/\s+/g, ' ').trim();
  let n = 0;
  for (const d of document.querySelectorAll('[role=dialog], [class*=modal i], [class*=joyride i], [class*=tour i], [class*=tooltip i], tiktok-cookie-banner')) {
    const bs = [...(d.shadowRoot || d).querySelectorAll('button')].filter(shown);
    const b = bs.find(b => /^(got it|not now|skip|maybe later|decline optional cookies)$/i.test(says(b)))
      || (/turn on|automatic(ally)? (content )?check/i.test(says(d)) && !/post now|discard|leave/i.test(says(d)) && bs.find(b => /^cancel$/i.test(says(b))));
    if (b && b.isConnected) { b.click(); n++; }
  }
  return n;
})()"""


def _put_away(page: cdp.Page) -> None:
    """Pop-ups over TikTok's page closed: one kept the caption box from being typed in."""
    try:
        if page.eval(_PUT_AWAY, timeout=5):
            time.sleep(0.4)
    except cdp.CDPError as e:
        if not str(e).startswith(PAGE_SCRIPT):
            raise


def _upload_refused(page: cdp.Page) -> None:
    said = ""
    try:
        said = page.eval(SELECTORS["upload_error"], timeout=5) or ""
    except cdp.CDPError:
        pass
    raise StudioError("upload", f"TikTok couldn't take the video: {said or 'the upload failed'}. "
                                "Render it again, or try it in the window yourself.")


def _upload_once(path: str, caption: str, press_post: bool, url: str, step: Callable[[str], None],
                 check: Callable[[], None], at: Optional[dict] = None, schedule_at: str = "") -> dict:
    """at: filled in as it goes; at["pressed"] once Post has been pressed (upload() never starts again after that).
    schedule_at (5.13.0, 'YYYY-MM-DDTHH:MM'): TikTok's own schedule instead of posting now. Set and read back before
    anything final is pressed; a box that isn't there or a time that reads back different raises ScheduleRefused."""
    at = at if at is not None else {}
    started = time.time()
    step("Opening TikTok Studio")
    port = open_browser(url)
    page = _tab(port, url)
    try:
        page = _prepare_tab(port, page, url, check, lambda: _fresh_page(page, url, check))
        show_window(page)
        # signed in? the first time, TikTok asks; wait for you to sign in, in that window
        first = _first(page, {"file": SELECTORS["file"], "login": SELECTORS["login"]}, 30, check)
        if first == "login":
            step("Sign in to TikTok in the window that opened. Clip Radar carries on when you're in.")
            if not _wait(page, SELECTORS["file"], LOGIN_WAIT, check, every=1.0):
                raise StudioError("sign-in", "TikTok Studio didn't open after signing in. Sign in in Clip Radar's "
                                             "TikTok window, then try again.")
        elif first != "file":
            raise StudioError("file box", "Couldn't find TikTok Studio's upload box. TikTok may have changed the page.")
        step("Putting the video in")
        at["file_requested"] = True  # even a lost reply may mean TikTok has the video
        _set_file(page, path, check)

        step("Typing the caption")
        _put_away(page)
        if caption:
            # TikTok can replace the editor with an upload error while the file is being processed.
            # Inspect that state before trying to type rather than issuing a script to a removed editor.
            got = _first(page, {"error": SELECTORS["upload_error"], "caption": SHOWN_CAPTION}, 10, check)
            if got == "error":
                _upload_refused(page)
            if got != "caption":
                raise StudioError("caption", _NO_CAPTION_BOX)
            _type_caption(page, caption)

        step("Uploading the video to TikTok")
        ready = _enabled(SELECTORS["post"])
        # TikTok keeps Post off until the upload is in, or says it couldn't take the video
        got = _first(page, {"ready": ready, "error": SELECTORS["upload_error"]}, max(UPLOAD_WAIT, os.path.getsize(path) / UPLOAD_BPS), check, every=0.5)
        if got == "error":
            _upload_refused(page)
        _put_away(page)
        if got != "ready":
            raise StudioError("upload", "TikTok didn't finish taking the video in time. Check the window.")
        if caption and not _caption_ok(page, _caption_words(caption)):
            _type_caption(page, caption)            # the page changed the caption while the video went up
        if schedule_at:
            step("Setting TikTok's schedule")
            lang = str(page.eval("document.documentElement.lang || navigator.language || ''", timeout=10) or "")
            try:
                shown = set_schedule(page, schedule_at, SCHEDULE, check, lang)
            except ScheduleRefused:
                at["fingerprint"] = fingerprint(page, "tiktok", private=(caption, path))
                raise
            step("Pressing Schedule")
            at["pressed"] = True                # before the click: once pressed, TikTok may have it
            if not _click_ready(page, SCHEDULE["schedule_button"], check, 15):
                raise ScheduleRefused("TikTok did not enable Schedule")
            got = _first(page, {"done": SELECTORS["posted"], "confirm": _enabled(POST_NOW)}, 90, check, every=0.5)
            if got == "confirm":
                _click_ready(page, POST_NOW, check, 5)
            done = got == "done" or (got == "confirm" and _wait(page, SELECTORS["posted"], 90, check, every=0.5))
            return {"scheduled": bool(done), "posted": False, "pressed": True, "at": shown, "url": ""}
        if not press_post:
            page.call("Page.bringToFront")
            _left_for_you.add(page.id)
            return {"posted": False, "pressed": False}

        step("Pressing Post")
        at["pressed"] = True                    # set before the click: a click that went through can't be undone
        if not _click_ready(page, SELECTORS["post"], check, 15):
            raise StudioError("post", "TikTok did not enable Post. Check the upload in the TikTok window.")
        # TikTok can ask to confirm (for example "Post now" after its content check): pressed as soon as it
        # shows, rather than after a fixed pause
        got = _first(page, {"posted": SELECTORS["posted"], "confirm": _enabled(POST_NOW)}, 90, check, every=0.5)
        if got == "confirm":
            _click_ready(page, POST_NOW, check, 5)
        posted = got == "posted" or (got == "confirm" and _wait(page, SELECTORS["posted"], 90, check, every=0.5))
        link = ""
        if posted:
            try:
                link = post_link(page, caption, check, seconds=5, after=started)   # 5.9.0: where it went, to read its views later
            except (cdp.CDPError, OSError):
                link = ""
        return {"posted": posted, "pressed": True, "url": link}
    except (StudioError, cdp.CDPError) as e:
        # a step the page didn't have: what the page looked like, for the error log (upload() records it)
        if isinstance(e, StudioError) or str(e).startswith(PAGE_SCRIPT):
            at["fingerprint"] = fingerprint(page, "tiktok", private=(caption, path))
        raise
    finally:
        page.close()


# ---------------------------------------------------------------- what the page looked like (when a step fails)
#
# A failed upload is recorded in errors.jsonl with a fingerprint of the page: which of the selectors above it has
# (and whether each is visible and can be pressed), TikTok's own data-e2e marks, the words on its buttons, its
# path, language and window size. Enough to see what changed on TikTok's (or YouTube's) side without asking what
# the person saw. Nothing personal: the caption, the title, the file's name and the account are never in it.
# Button words that look like a @handle, #hashtag, number or e-mail are blanked, and so is every word that's in
# the caption or title box, the file box, anything marking the account (its name, avatar, profile), or the
# caption, title and file name Clip Radar put in. Taking it never raises and takes at most 2 s.

FINGERPRINT_WAIT = 2.0
FP_MARKS = 200                # data-e2e marks kept
FP_BUTTONS = 40               # buttons kept, each cut to 30 characters
# elements whose words are the account's (its name, avatar, profile link), on TikTok and YouTube
_ACCOUNT = ("[data-e2e*=user i],[data-e2e*=nick i],[data-e2e*=profile i],[data-e2e*=account i],[data-e2e*=avatar i],"
            "[data-e2e*=author i],[class*=avatar i],[class*=nickname i],[class*=username i],[class*=user-name i],"
            "[class*=account i],[class*=profile i],[aria-label*=account i],[aria-label*=profile i],[aria-label*=channel i],"
            "[id*=account i],[id*=channel-name i],[id*=avatar i],ytcp-entity-name,ytd-channel-name")
_FP_JS = r"""(() => {
  const blank = t => String(t || '').replace(/\s+/g, ' ').trim()
    .replace(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g, '…')          // e-mail
    .replace(/[@#][^\s@#]+/g, '…')                         // @handle, #hashtag
    .replace(/\d[\d.,:]*/g, '…');                          // numbers
  const words = t => String(t || '').toLowerCase().split(/[\s,.;:!?"'()\[\]{}<>\/\\|_-]+/).filter(w => w.length >= 3);
  const own = new Set();
  const keep = t => words(t).forEach(w => own.add(w.replace(/^[#@]+/, '')));
  document.querySelectorAll('[contenteditable], textarea, input:not([type=file]):not([type=hidden])')
    .forEach(e => keep(e.innerText || e.value));
  document.querySelectorAll('input[type=file]').forEach(e => [...(e.files || [])].forEach(f => keep(f.name)));
  document.querySelectorAll(%ACCOUNT%).forEach(e => {
    keep(e.innerText); keep(e.getAttribute('aria-label')); keep(e.getAttribute('title')); keep(e.getAttribute('alt'));
    e.querySelectorAll('img').forEach(i => keep(i.alt));
  });
  const scrub = t => blank(t).replace(/[^\s,.;:!?"'()\[\]{}<>\/\\|_-]+/g, w => own.has(w.toLowerCase().replace(/^[#@]+/, '')) ? '…' : w);
  const shown = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const out = {
    path: location.pathname.split('/').map((p, i, all) => all[i - 1] === 'video' || /^@|^(?=.*\d).{12,}$|^UC[\w-]{20,}$/.test(p) ? '…' : p).join('/'),
    lang: document.documentElement.lang || '', window: [innerWidth, innerHeight], selectors: {}, marks: [], buttons: [],
  };
  const SEL = {%SELECTORS%};
  for (const k of Object.keys(SEL)) {
    try {
      const v = SEL[k]();
      out.selectors[k] = v instanceof Element ? { match: true, visible: shown(v),
        enabled: !v.disabled && v.getAttribute('aria-disabled') !== 'true' } : { match: !!v };
    } catch (e) { out.selectors[k] = { match: false, error: true }; }
  }
  try {
    out.marks = [...new Set([...document.querySelectorAll('[data-e2e]')].map(e => scrub(e.getAttribute('data-e2e')).slice(0, 60)))]
      .sort().slice(0, %MARKS%);
  } catch (e) { out.marks_error = true; }
  const says = b => scrub(b.innerText || b.textContent || b.getAttribute('aria-label')).slice(0, 30);
  try {          // 6.52.0: what's open over the page, and what can be pressed in it: a question it can't answer is told apart
    out.dialogs = [...document.querySelectorAll('[role=dialog], [role=alertdialog], tp-yt-paper-dialog, ytcp-dialog, ytcp-prechecks-warning-dialog, ytcp-uploads-dialog')]
      .filter(shown).slice(0, 8).map(d => ({ tag: d.tagName.toLowerCase(), id: d.id, in: d.parentElement ? d.parentElement.tagName.toLowerCase() : '',
        buttons: [...d.querySelectorAll('button, [role=button]')].filter(shown).slice(0, 12).map(b => (b.id ? b.id + ': ' : '') + says(b)) }));
  } catch (e) { out.dialogs_error = true; }
  try {
    out.buttons = [...document.querySelectorAll('button, [role=button]')].filter(b => !b.closest('[contenteditable]'))
      .slice(0, %BUTTONS%).map(says);
  } catch (e) { out.buttons_error = true; }
  return out;
})()"""


def _fingerprint_js(selectors: dict) -> str:
    sel = ", ".join(f"{json.dumps(k)}: () => ({v})" for k, v in selectors.items())
    return (_FP_JS.replace("%SELECTORS%", sel).replace("%ACCOUNT%", json.dumps(_ACCOUNT))
            .replace("%MARKS%", str(FP_MARKS)).replace("%BUTTONS%", str(FP_BUTTONS)))


def _site_selectors(site: str) -> dict:
    if site == "youtube":
        return dict(youtube_auto.YT, **youtube_auto.YT_DIALOG, **youtube_auto.YT_LINK, **youtube_auto.YT_SCHEDULE,
                    **youtube_auto.YT_CHECKS, **youtube_auto.YT_RELATED)
    return dict(SELECTORS, shown_caption=SHOWN_CAPTION, post_now=POST_NOW, **POST_LINK, **SCHEDULE)


_WORD = re.compile(r"[^\s,.;:!?\"'()\[\]{}<>/\\|_-]+")


def _scrub(value, own: set):
    """Every word Clip Radar put in (the caption, the title, the file's name) blanked, wherever it is."""
    if isinstance(value, str):
        return _WORD.sub(lambda m: "…" if m.group(0).lower().lstrip("#@") in own else m.group(0), value)
    if isinstance(value, list):
        return [_scrub(v, own) for v in value]
    if isinstance(value, dict):
        return {k: _scrub(v, own) for k, v in value.items()}
    return value


def fingerprint(page, site: str, private=()) -> Optional[dict]:
    """What the page looks like, without anything personal (see above); None if it couldn't be taken. private:
    the caption, title, description and file path that went in, blanked here too. Never raises."""
    try:
        fp = page.eval(_fingerprint_js(_site_selectors(site)), timeout=FINGERPRINT_WAIT)
        if not isinstance(fp, dict):
            return None
        own = set()
        for text in private:
            text = str(text or "")
            if os.sep in text or "/" in text:
                text = os.path.splitext(os.path.basename(text))[0]
            own.update(w.lower().lstrip("#@") for w in _WORD.findall(text) if len(w.lstrip("#@")) >= 3)
        fp = _scrub(fp, own)
        fp["site"] = site
        try:
            from version import VERSION
            fp["version"] = VERSION
        except Exception:
            pass
        return fp
    except Exception:
        return None


def _record_failure(site: str, err: StudioError, fp: Optional[dict]) -> None:
    """A failed upload in errors.jsonl, with the page's fingerprint when there was a page."""
    try:
        import errorlog
        errorlog.record("upload", str(err), step=err.step, site=site, fingerprint=fp)
    except Exception:
        pass


# ---------------------------------------------------------------- a check of the page that uploads nothing
#
# check_page() opens the upload page in Clip Radar's own browser window, waits for it, takes the fingerprint above
# and says, selector by selector, whether the page still has what an upload looks for (scripts/studio_check.py prints
# it). Nothing is typed and nothing is pressed. With a file (TikTok only: YouTube makes a draft on your channel as
# soon as a file goes in), the video is also put in to see the caption box and Post show up; then the upload page is
# opened again (answering "Leave site?"), so the video is left behind, never posted or saved as a draft.
#
# EXPECT: what an empty upload page shows ("page"), and once a video is in ("file"). True: must be there; False: must
# not be. A selector left out isn't checked (TikTok's "posted" page, its error text, YouTube's title box before a file).
EXPECT = {
    "tiktok": {"page": {"file": True, "login": False, "upload_error": False, "posted": False},
               "file": {"caption": True, "shown_caption": True, "post": True, "login": False, "upload_error": False},
               # 5.13.0: with Schedule chosen under When to post (check_page(..., schedule=True))
               "schedule": {"schedule_date": True, "schedule_time": True, "schedule_button": True, "login": False}},
    "youtube": {"page": {"file": True, "login": False},
                # 6.69.0: a Short's own page, then with Related video's list open (check_page(..., related=its id))
                "related": {"related_field": True, "login": False},
                "related_list": {"related_dialog": True, "related_search": True, "related_card": True}},
}


def check_fingerprint(fp: Optional[dict], site: str, stage: str = "page") -> list:
    """[(selector, ok, what the page had)] for a fingerprint, against EXPECT[site][stage]."""
    sel = (fp or {}).get("selectors", {})
    out = []
    for name, want in EXPECT[site][stage].items():
        got = sel.get(name)
        if got is None:
            out.append((name, False, "not in the fingerprint"))
            continue
        ok = bool(got.get("match")) == want and not got.get("error")
        said = "error" if got.get("error") else ("found" if got.get("match") else "not found")
        if got.get("match") and "visible" in got:
            said += (", visible" if got["visible"] else ", hidden") + ("" if got.get("enabled", True) else ", off")
        out.append((name, ok, said))
    return out


def check_page(site: str, url: str, file: str = "", wait: float = 60, step: Callable[[str], None] = lambda s: None,
               check: Callable[[], None] = lambda: None, schedule: bool = False, related: str = "") -> dict:
    """Open site's upload page (url) in Clip Radar's browser window and check it, uploading nothing. Returns
    {"site", "url", "signed_in", "page": fingerprint, "results": [(selector, ok, said)], "file": fingerprint or None,
    "file_results": [...], "ok": bool}. Raises StudioError if the window can't be opened or the page doesn't load."""
    if site not in EXPECT:
        raise ValueError(f"site is one of {', '.join(EXPECT)}")
    if file and site != "tiktok":
        # YouTube makes a draft video on your channel as soon as a file goes in: never for a check
        raise ValueError("A test video is only put in on TikTok's page.")
    if file and not os.path.isfile(file):
        raise StudioError("file", f"{file} isn't there.")
    sels = youtube_auto.YT if site == "youtube" else SELECTORS
    if not _one_at_a_time.acquire(blocking=False):
        step("Waiting for the upload before it to finish")
        while not _one_at_a_time.acquire(timeout=1.0):
            check()
    page = None
    try:
        step(f"Opening the {site} upload page")
        port = open_browser(url)
        page = youtube_auto._yt_tab(port, url)[0] if site == "youtube" else _tab(port, url)
        _clear_dialog(page)
        page.call("Page.enable")
        _navigate(page, url, check)
        page.call("Page.bringToFront")
        first = _first(page, {"file": sels["file"], "login": sels["login"]}, wait, check)
        out = {"site": site, "url": re.sub(r"[?#].*$", "", url), "signed_in": first != "login", "file": None,
               "file_results": [], "schedule_results": []}
        out["page"] = fingerprint(page, site)
        out["results"] = check_fingerprint(out["page"], site, "page")
        if file and first == "file":
            step("Putting the test video in")
            try:
                _set_file(page, file, check)
            except StudioError:
                pass                                # the fingerprint says what's missing
            out["file"] = fingerprint(page, site, private=(file,))
            out["file_results"] = check_fingerprint(out["file"], site, "file")
            if schedule:
                # 5.13.0: Schedule chosen under When to post, to see its date and time boxes and its button. Nothing is
                # typed into them and nothing is pressed but the choice itself; the video is then left behind as above
                step("Choosing Schedule (nothing is scheduled)")
                try:
                    page.eval(f"(e => {{ if (e) e.click(); return !!e }})({SCHEDULE['schedule_option']})", timeout=10)
                    _wait(page, f"!!({SCHEDULE['schedule_date']})", 10, check)
                except cdp.CDPError:
                    pass                            # the fingerprint says what's missing
                out["schedule"] = fingerprint(page, site, private=(file,))
                out["schedule_results"] = check_fingerprint(out["schedule"], site, "schedule")
            step("Leaving the video behind (the upload page again)")
            _navigate(page, url, check)
        if related and out["signed_in"]:
            step("Opening the Short's page and picking a Related video (Save isn't pressed)")
            out["related"], out["related_list"], out["related_elements"], lit, said, out["related_now"] = \
                youtube_auto.check_related(port, related, check)
            out["related_results"] = (check_fingerprint(out["related"], site, "related")
                                      + check_fingerprint(out["related_list"], site, "related_list")
                                      + [("related_pick", lit, said)])
        out["ok"] = out["signed_in"] and all(ok for _, ok, _ in out["results"] + out["file_results"] + out["schedule_results"]
                                             + out.get("related_results", []))
        return out
    except (cdp.CDPError, OSError) as e:
        raise StudioError("browser", f"Couldn't check the page: {e}") from None
    finally:
        if page is not None:
            page.close()
        _one_at_a_time.release()


def describe() -> dict:
    """For Settings and the Exports panel: whether a browser is there, and the window's state."""
    return {"available": available(), "open": bool(_state["port"] and cdp.alive(_state["port"]))}


def settings_path() -> str:
    import paths
    return os.path.join(str(paths.DATA_DIR), "studio.json")


_settings_lock = threading.Lock()


def load_settings() -> dict:
    """Settings › TikTok. A read that meets a save replacing the file (Windows: PermissionError) tries again
    instead of falling back to the defaults, which would read Press Post for me as off."""
    d = {}
    for i in range(5):
        try:
            with open(settings_path(), encoding="utf-8") as f:
                d = json.load(f)
            break
        except PermissionError:
            if i == 4:
                break
            time.sleep(0.05 * (i + 1))
        except (OSError, ValueError):
            break
    # 6.31.0: uploads go all the way by themselves: Post is pressed unless you turn that off. A file saved before (no
    # "v") had it off without anyone choosing so
    return {"press_post": bool(d.get("press_post", True)) if d.get("v") else True}


def save_settings(press_post: Optional[bool] = None) -> dict:
    """Saved the way the app's other files are (persist.write_json): atomically, and retried when Windows
    has the file open for a moment. Before, one os.replace that met a read failed the save (a 500 from
    /api/studio)."""
    import persist
    with _settings_lock:
        d = load_settings()
        if press_post is not None:
            d["press_post"] = bool(press_post)
        persist.write_json(settings_path(), dict(d, v=2))
    return d


# youtube_auto.py: re-exported, so studio_auto.<name> still works; code calls youtube_auto.<name>
import youtube_auto  # noqa: E402
from youtube_auto import (  # noqa: E402,F401
    upload_youtube, youtube_title, YT, _yt_put, _yt_tab, _upload_picker, _dialog_control, _radio_control, YT_TITLE_MAX, VISIBILITY, _click, _finish, YT_DIALOG, _picked, _pick,
    YT_LINK, LINK_WAIT, video_link, YT_SCHEDULE, NEXT_WAIT, NEXT_EVERY, TITLE_BOX, TITLE_SETTLE, _keep_title,
    YT_CHECKS, CHECKS_WAIT, _out_or_anyway, _CHECKS_WORDS, _submit, _set_english,
    SENDING_BPS, SENDING_MARGIN, _sending, OPEN_TRIES, LANGUAGE_WAIT, _still_sending, _mark_sending,
    DESC_BOX, DETAILS_TRIES, PRESS_AGAIN, PRESSES, PICKER, SENT_QUIET, SENT_STALL, STALE, _busy, _used, _ANY_SHOWN, _CLOSE, _CREATE, _LIMIT, _OVER, _PROBLEM, _SENDING,
    _UPLOAD_ITEM, _again, _create_menu, _details, _is_studio, _no_language, _refused, _same_page, sending, wait_sent,
    YT_THUMB, THUMB_WAIT, THUMB_LEFT, _put_thumbnail,
    WIZARD, _IN, _inner, _ANYWAY, _GOT_IT, _GO_BACK, _DIALOGS, _OUT_DIALOGS, _ASKED, _SAYS, _CHECKING, GOT_IT_AFTER, CHECKS_AGAIN, CHECKS_GIVE, THUMB_SHOW, _THUMB_BOXES, _THUMB_SHOWS, _THUMB_DONE, _thumbnail,
    YT_RELATED, _RELATED_BOX, _RELATED_DIALOG, _RELATED_CARDS, _RELATED_DONE, _RELATED_CLOSE, _RELATED_SHOWS, _RELATED_HAS, _RELATED_NOW, EDIT_URL, HAS_WAIT, RELATED_OPEN, RELATED_SAVE, RELATED_WAIT, _pick_related, _try_pick, _edit_page, _drop_tab,
    _related_after, check_related,
    LIMIT_FILE, LIMIT_SECONDS, _clock, _limit_path, clear_limit, limit_until, limit_wait, note_limit,
)
