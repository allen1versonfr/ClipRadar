"""
What Home shows (6.21.0): your streams, each with its picture and loudness line, and how many clips are at each step.

  recent()     the last videos opened, newest first, with "thumb", the address of its picture
  cover(pid)   the picture file for one of them
  overview()   clips ready to post, scheduled, and posts in the last 7 days
"""

from __future__ import annotations

import os
import time

import locations
import performance
import poster
import storage

import server as S  # noqa: E402  shared state, read as S.<name> at call time

SHOWN = 8
WEEK = 7 * 86400
_folders: dict = {}          # project id -> (its folder, its cover), from the last list sent: which files cover() may send


def recent() -> list:
    rows = [r for root in (locations.project_roots() or [S.WORKROOT]) for r in storage.recent_projects(root)]
    rows = sorted(rows, key=lambda r: -r["updated"])[:SHOWN]
    for r in rows:
        folder, named = r.pop("workdir"), r.pop("cover")
        pid = S._pid_for(folder)
        _folders[pid] = (folder, named)
        pic = storage.cover_file(folder, named)
        # the file's name is in the address, so a new best clip isn't hidden by the window's cache
        r["thumb"] = f"/api/recent/thumb/{pid}?{os.path.basename(pic)}" if pic else ""
    return rows


def cover(pid: str) -> str:
    if pid not in _folders:
        recent()                 # the window kept its page over a restart of the app
    folder, named = _folders.get(pid, ("", ""))
    return storage.cover_file(folder, named) if folder else ""


def _unposted(it: dict) -> bool:
    """A finished clip that hasn't gone anywhere yet and isn't due to."""
    gone = any(p for p in (it.get("posts") or {}).values()) or (it.get("tiktok") or {}).get("state") == "done"
    return it.get("status") == "done" and not gone and not any(
        p.get("state") != "removed" for p in (it.get("sched") or {}).values() if isinstance(p, dict))


def overview() -> dict:
    now = time.time()
    with S.queue_lock:
        items = list(S.queue)
    waiting = poster.PENDING + (poster.HANDED,)
    return {"ready": sum(_unposted(it) for it in items),
            "scheduled": sum(p.get("state") in waiting for _, _, p in poster.posts(S)),
            "posted": performance.posted_since(now - WEEK)}
