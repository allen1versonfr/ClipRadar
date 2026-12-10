"""
A notification on the desktop (5.23.0): a target went live. Windows shows it as a toast in the corner of the screen
(and in the notification centre), even with Clip Radar's window hidden in the notification area.

  desktop(title, body) -> bool     started (the toast itself is shown on a thread of its own; never raises)

Windows: through the Clip Radar icon in the notification area when it's showing (pystray), otherwise a Windows toast
made by PowerShell (built into Windows 10 and 11, nothing to install). The texts go to PowerShell as environment
variables, never as part of the script, so a stream title can't run anything. macOS: osascript. Linux: notify-send.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading

SENT: list = []           # (title, body) when CLIPRADAR_FAKE_NOTIFY is set, for the tests
# 5.46.0: only the app itself shows notifications (app.main and server.main turn this on). Tests that ran an export
# brought up a real Windows notification for each one, through PowerShell, again and again.
ENABLED = [False]

_PS = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml('<toast><visual><binding template="ToastGeneric"><text></text><text></text></binding></visual></toast>')
$t = $x.GetElementsByTagName('text')
$t.Item(0).AppendChild($x.CreateTextNode($env:CR_TITLE)) | Out-Null
$t.Item(1).AppendChild($x.CreateTextNode($env:CR_BODY)) | Out-Null
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show((New-Object Windows.UI.Notifications.ToastNotification $x))
"""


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


def _run(cmd: list, env: dict | None = None) -> None:
    try:
        kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        subprocess.run(cmd, env=env, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, **kw)
    except Exception:
        pass


def desktop(title: str, body: str) -> bool:
    """Show a notification on the desktop. False when there's no way to here."""
    title, body = str(title or "Clip Radar")[:120], str(body or "")[:300]
    if os.environ.get("CLIPRADAR_FAKE_NOTIFY"):
        SENT.append((title, body))
        return True
    if not ENABLED[0] or os.environ.get("CLIPRADAR_NO_BROWSER") == "1":
        SENT.append((title, body))       # not the app (a test, a script) or a quiet run: nothing on the screen
        return False
    if sys.platform == "win32":
        if _tray(title, body):
            return True
        ps = shutil.which("powershell") or shutil.which("powershell.exe")
        if not ps:
            return False
        env = dict(os.environ, CR_TITLE=title, CR_BODY=body)
        cmd = [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", _PS]
    elif sys.platform == "darwin":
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


def export_ended(kind: str, name: str, ok: bool, error: str = "") -> bool:
    """5.46.0: tell you an export ended, as Settings › Export format › Tell me when exports end says. kind is "clip"
    (a clip in the render queue), "vodexport" or "segexport". Off, failures only, long exports and failures (the
    default: clips in a live session finish all the time), or every export. True when a notification went out."""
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
        return desktop(f"Exported: {name}", f"Ready in {where}.")
    why = ((error or "").strip().splitlines() or ["Something went wrong"])[0][:160].rstrip(". ")
    return desktop(f"Export failed: {name}", f"{why}. See {where}.")
