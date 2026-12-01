"""
Open Clip Radar when Windows starts (5.11.0, Settings › Posting schedule): so posts scheduled for later still go out
after the PC restarts. Off by default. Kept where Windows keeps it, HKEY_CURRENT_USER's Run key (no admin rights), as
"ClipRadar" = "<ClipRadar.exe>" --tray: started that way Clip Radar opens in the notification area, not a window.

  can()        whether this copy can (Windows, and the packaged app or app.py from source)
  enabled()    whether it's on
  set(on)      turn it on or off; returns enabled()
"""

from __future__ import annotations

import os
import sys

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "ClipRadar"
FLAG = "--tray"


def command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {FLAG}'
    app = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
    exe = sys.executable.replace("python.exe", "pythonw.exe") if sys.executable.lower().endswith("python.exe") else sys.executable
    return f'"{exe}" "{app}" {FLAG}'


def can() -> bool:
    return sys.platform == "win32"


def enabled() -> bool:
    if not can():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            v, _ = winreg.QueryValueEx(k, NAME)
            return FLAG in str(v)
    except OSError:
        return False


def set(on: bool) -> bool:  # noqa: A001 - the module's verb
    if not can():
        return False
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass
    return enabled()
