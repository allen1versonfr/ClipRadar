"""
Clip Radar in the notification area (5.11.0): with posts scheduled, closing the window hides Clip Radar there instead
of quitting, so it can still post them. The icon's menu has Open Clip Radar and Quit.

  show(on_open, on_quit, tip) -> bool    the icon, shown; False when it can't be (no pystray, no notification area):
                                         the caller then asks before quitting, as before
  hide()                                 the icon, gone (the window is open again, or Clip Radar is quitting)

pystray (LGPL-3.0, used as it is) draws the icon; Pillow reads src/ui/icon.ico for it.
"""

from __future__ import annotations

import os
import threading

_state: dict = {"icon": None}
_lock = threading.Lock()


def _image():
    from PIL import Image
    import paths
    for p in (os.path.join(str(paths.RES_DIR), "ui", "icon.ico"),
              os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "icon.ico")):
        if os.path.isfile(p):
            return Image.open(p)
    return Image.new("RGBA", (64, 64), (47, 227, 111, 255))


def available() -> bool:
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401
        return True
    except Exception:
        return False


def show(on_open, on_quit, tip: str = "Clip Radar") -> bool:
    """Show the icon (once). on_open: the window back; on_quit: Clip Radar quits. Never raises."""
    with _lock:
        if _state["icon"] is not None:
            try:
                _state["icon"].title = tip[:120]
            except Exception:
                pass
            return True
        try:
            import pystray

            def opened(icon, item=None):
                hide()
                on_open()

            def quitted(icon, item=None):
                hide()
                on_quit()
            menu = pystray.Menu(pystray.MenuItem("Open Clip Radar", opened, default=True),
                                pystray.MenuItem("Quit", quitted))
            icon = pystray.Icon("ClipRadar", _image(), tip[:120], menu)
            icon.run_detached()
            _state["icon"] = icon
            return True
        except Exception as e:
            print(f"  Couldn't show Clip Radar in the notification area ({e}).", flush=True)
            _state["icon"] = None
            return False


def hide():
    with _lock:
        icon, _state["icon"] = _state["icon"], None
    if icon is not None:
        try:
            icon.stop()
        except Exception:
            pass
