"""
A notification on the desktop (5.23.0): a target went live. Windows shows it as a toast in the corner of the screen
(and in the notification centre), even with Clip Radar's window hidden in the notification area.

  desktop(title, body) -> bool     started (the toast itself is shown on a thread of its own; never raises)

Windows (6.16.0): Clip Radar's own notification: its name and icon (register()), a picture of what was exported, and a
button (Open folder, Watch). Windows only shows a program's name and icon for an app it knows, so Clip Radar tells it who
it is in the registry, for this user only. Before, the toast was sent in PowerShell's name and said "Windows PowerShell".
PowerShell still hands it over (built into Windows 10 and 11, nothing to install), unseen. The notification goes to it as
an environment variable, with every text escaped, so a stream title can't run or add anything. If that fails, the icon in
the notification area says it. macOS: osascript. Linux: notify-send.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

SENT: list = []           # (title, body) when CLIPRADAR_FAKE_NOTIFY is set, for the tests
# 5.46.0: only the app itself shows notifications (app.main and server.main turn this on). Tests that ran an export
# brought up a real Windows notification for each one, through PowerShell, again and again.
ENABLED = [False]

APP_ID = "ClipRadar.App"          # how Windows knows Clip Radar's notifications (register)

_PS = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($env:CR_TOAST)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:CR_APP).Show((New-Object Windows.UI.Notifications.ToastNotification $x))
"""


def icon_path() -> str:
    """The icon on the notification: a file, as Windows reads it when it shows one."""
    import paths
    for d in (str(paths.RES_DIR), os.path.dirname(os.path.abspath(__file__))):
        p = os.path.join(d, "ui", "notify-icon.png")
        if os.path.isfile(p):
            return os.path.abspath(p)
    return ""


def register() -> bool:
    """Tell Windows Clip Radar's name and icon for its notifications (this user only, no administrator). Written each
    time: the icon's folder changes when Clip Radar is moved. False when it can't be (not Windows, a locked registry)."""
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Software\\Classes\\AppUserModelId\\" + APP_ID) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_EXPAND_SZ, "Clip Radar")
            icon = icon_path()
            if icon:
                winreg.SetValueEx(k, "IconUri", 0, winreg.REG_EXPAND_SZ, icon)
            winreg.SetValueEx(k, "IconBackgroundColor", 0, winreg.REG_SZ, "FF0E0F11")
        return True
    except (ImportError, OSError):
        return False


def _uri(path: str) -> str:
    try:
        return Path(os.path.abspath(path)).as_uri()
    except ValueError:
        return ""


def toast_xml(title: str, body: str, picture: str = "", wide: bool = False, link: str = "", button: str = "") -> str:
    """Windows' description of the notification. picture: an image file, across the top when it's wide, else a small
    square by the text. link: opened by clicking the notification, or its button (a web page, or a folder)."""
    def q(v: str) -> str:
        # characters XML can't hold at all (a control character in a title) would lose the whole notification
        v = "".join(c for c in v if c >= " " and not 0xD800 <= ord(c) <= 0xDFFF and c not in "\ufffe\uffff")
        return escape(v, {'"': "&quot;"})
    pic = _uri(picture) if picture else ""
    img = f'<image placement="{"hero" if wide else "appLogoOverride"}" src="{q(pic)}"/>' if pic else ""
    go = f' activationType="protocol" launch="{q(link)}"' if link else ""
    acts = (f'<actions><action content="{q(button)}" activationType="protocol" arguments="{q(link)}"/></actions>'
            if link and button else "")
    return (f'<toast{go}><visual><binding template="ToastGeneric"><text hint-maxLines="1">{q(title)}</text>'
            f'<text>{q(body)}</text>{img}</binding></visual>{acts}</toast>')


def _picture(video: str) -> tuple:
    """(a small picture of a finished export, is it a wide one). ("", False) when there's none to show."""
    try:
        import analysis
        import engine
        if not video or not os.path.isfile(video):
            return "", False
        info = engine.probe(video)
        wide = info["width"] >= 1.5 * info["height"]
        folder = os.path.join(tempfile.gettempdir(), "clipradar_notify")
        os.makedirs(folder, exist_ok=True)
        for old in sorted((os.path.join(folder, f) for f in os.listdir(folder)), key=os.path.getmtime)[:-9]:
            os.remove(old)                     # Windows reads the picture when it shows it: the last few are kept
        out = os.path.join(folder, f"{uuid.uuid4().hex[:12]}.jpg")
        analysis.make_thumb(video, min(1.0, info["duration"] / 2), out, 728 if wide else 192, exact=False)
        return out, wide
    except Exception:
        return "", False


def _windows(title: str, body: str, video: str, link: str, button: str) -> None:
    """The toast, or the notification area icon's own message when that didn't work."""
    ps = shutil.which("powershell") or shutil.which("powershell.exe")
    if ps and register():
        pic, wide = _picture(video)
        env = dict(os.environ, CR_APP=APP_ID, CR_TOAST=toast_xml(title, body, pic, wide, link, button))
        cmd = [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", _PS]
        if _run(cmd, env):
            return
    _tray(title, body)


def _tray(title: str, body: str) -> bool:
    try:
        import tray
        icon = tray._state.get("icon")
        if icon is None or not getattr(icon, "HAS_NOTIFICATION", True):
            return False
        icon.notify(body, title)
        return True
    except Exception:
        return False


def _run(cmd: list, env: dict | None = None) -> bool:
    try:
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        return subprocess.run(cmd, env=env, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                              **kw).returncode == 0
    except Exception:
        return False


def desktop(title: str, body: str, video: str = "", link: str = "", button: str = "") -> bool:
    """Show a notification on the desktop. False when there's no way to here. video: a finished export, for its
    picture. link, button: what clicking it opens, and the button's words (Windows)."""
    title, body = str(title or "Clip Radar")[:120], str(body or "")[:300]
    if not str(link).lower().startswith(("https://", "http://", "file:///")):
        link = ""                        # Windows opens whatever it's given: only web pages and folders are
    if os.environ.get("CLIPRADAR_FAKE_NOTIFY"):
        SENT.append((title, body))
        return True
    if not ENABLED[0] or os.environ.get("CLIPRADAR_NO_BROWSER") == "1":
        SENT.append((title, body))       # not the app (a test, a script) or a quiet run: nothing on the screen
        return False
    if sys.platform == "win32":
        if not (shutil.which("powershell") or shutil.which("powershell.exe")):
            return _tray(title, body)
        threading.Thread(target=_windows, args=(title, body, video, link, button), daemon=True, name="notify").start()
        return True
    if sys.platform == "darwin":
        cmd = ["osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
               "-e", "end run", title, body]
        env = None
    else:
        if not shutil.which("notify-send"):
            return False
        cmd, env = ["notify-send", "--app-name=Clip Radar", title, body], None
    threading.Thread(target=_run, args=(cmd, env), daemon=True, name="notify").start()
    return True


LONG = {"vodexport": "Export VOD", "segexport": "Segments"}


def export_ended(kind: str, name: str, ok: bool, error: str = "", path: str = "") -> bool:
    """5.46.0: tell you an export ended, as Settings › Export format › Tell me when exports end says. kind is "clip"
    (a clip in the render queue), "vodexport" or "segexport". Off, failures only, long exports and failures (the
    default: clips in a live session finish all the time), or every export. True when a notification went out.
    path: the finished file or folder, for its picture and Open folder."""
    try:
        import exports
        how = exports.load().get("export_alerts", "long")
    except Exception:
        how = "long"
    if how == "off" or (ok and how == "failed") or (ok and how == "long" and kind not in LONG):
        return False
    where = LONG.get(kind, "Exports")
    name = (name or "Your video").strip()[:80]
    if ok:
        folder = path if path and os.path.isdir(path) else os.path.dirname(path) if path and os.path.isfile(path) else ""
        return desktop(f"Exported: {name}", f"Ready in {where}.", video=path, link=_uri(folder) if folder else "",
                       button="Open folder")
    why = ((error or "").strip().splitlines() or ["Something went wrong"])[0][:160].rstrip(". ")
    return desktop(f"Export failed: {name}", f"{why}. See {where}.")
