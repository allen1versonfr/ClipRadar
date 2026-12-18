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
  page_visible(window, on)   the control alone, for minimizing and restoring

None of them raise: the window then behaves as before.
"""

from __future__ import annotations


def _control(window):
    """The WebView2 control in pywebview's WinForms window, or None (another backend, or not created yet)."""
    try:
        return window.native.browser.webview
    except Exception:
        return None


def page_visible(window, on: bool) -> bool:
    """Show or hide the page's control. False when there's no control to tell, or it couldn't be told."""
    control = _control(window)
    if control is None:
        return False
    try:
        from System import Action

        def apply():
            control.Visible = bool(on)
        window.native.Invoke(Action(apply))     # WinForms controls change on their own thread only
        return True
    except Exception as e:
        print(f"  Couldn't tell the page it's {'shown' if on else 'hidden'} ({e}).", flush=True)
        return False


def hide(window) -> None:
    page_visible(window, False)
    window.hide()


def show(window) -> None:
    window.show()
    page_visible(window, True)


def follow_minimize(window) -> None:
    """Minimized: the page hidden. Restored or maximized (which is how a maximized window comes back): shown."""
    window.events.minimized += lambda *a: page_visible(window, False)
    window.events.restored += lambda *a: page_visible(window, True)
    window.events.maximized += lambda *a: page_visible(window, True)
