"""
A JavaScript runtime for yt-dlp (6.44.0), so YouTube offers its HD versions.

Since 2025.11.12 yt-dlp works out YouTube's player with a real JavaScript runtime. Without one, YouTube support is
"deprecated": fewer formats are on offer (often only 360p, worse when signed in), and yt-dlp's maintainers expect it
to stop working altogether. Deno is the runtime yt-dlp turns on by default; the scripts it runs (yt-dlp-ejs) already
come with yt-dlp.exe and with the yt_dlp module the app is built with, so Deno is the one piece missing.

Deno (about 45 MB zipped) is fetched once, the first time a YouTube link is opened, and again only when it's missing
(Settings › Downloads and tools › Update downloader also fetches it). It goes into the tools folder next to yt-dlp.exe,
where yt-dlp.exe looks for it, and that folder is put on this process's PATH, where the yt_dlp module (and every
yt-dlp.exe Clip Radar starts) looks for it. Nothing else changes: Twitch and X never needed it, and a PC that can't
get Deno downloads YouTube the way it did before.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Callable, Optional

import paths

Log = Callable[[str], None]

RETRY_AFTER = 3600            # seconds before a failed Deno download is tried again (a PC offline, GitHub down)
_lock = threading.Lock()
_state: dict = {"path_added": "", "failed_at": 0.0}


def deno() -> Optional[str]:
    """deno.exe in Clip Radar's tools folders or on PATH, or None."""
    import engine
    return engine.which("deno")


def on_path() -> Optional[str]:
    """Put the folder holding Deno at the front of this process's PATH (once), so the yt_dlp module and the
    yt-dlp.exe Clip Radar starts both find it. Returns Deno's path, or None when there's none."""
    exe = deno()
    if not exe:
        return None
    folder = os.path.dirname(os.path.abspath(exe))
    with _lock:
        if _state["path_added"] != folder:
            parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
            if os.path.normcase(folder) not in {os.path.normcase(p) for p in parts}:
                os.environ["PATH"] = os.pathsep.join([folder, *parts])
            _state["path_added"] = folder
    return exe


def ensure(log: Log = lambda m: None, check: Callable[[], None] = lambda: None) -> Optional[str]:
    """Deno, fetched first if it's missing (Windows only, where Clip Radar downloads its own tools). Never raises
    for a failed download: YouTube still works without it, with fewer formats, and the log says so."""
    exe = on_path()
    if exe or not paths.IS_WIN:
        return exe
    if time.time() - _state["failed_at"] < RETRY_AFTER:
        return None
    import tools_setup
    try:
        log("Getting Deno, which YouTube needs for its HD versions (about 45 MB, once)...")
        tools_setup.get_deno(log, check=check)
    except Exception as e:      # noqa: BLE001  YouTube still downloads without it
        if "Cancelled" in type(e).__name__ or str(e) == "Cancelled":
            raise
        _state["failed_at"] = time.time()
        log(f"Couldn't get Deno ({str(e)[:120]}); YouTube may offer fewer formats this time.")
        return None
    return on_path()
