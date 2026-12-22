"""
What your facecam and Follow face corrections teach Clip Radar (6.16.0).

  - How you frame a camera: a box you drag says how much room you leave around a face (share of the face's own size), so
    the next boxes found for that streamer are cut the same way, wherever the camera is and however big.
  - Who isn't wanted: a camera you take away stays away on that streamer's other videos while it's in the same place.
  - Who to follow: the person you click in Follow face, once you've picked the same place twice.

Corrections made on a video are kept with it (cams.json in its folder) and hold for all its clips. What's learned is in
camlearn.json in Clip Radar's data folder; it goes in a settings backup with the rest of what's learned, and nothing
leaves the PC. Back to automatic takes a video's corrections away again, and what they taught.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Optional

import numpy as np

import paths
import persist

MOST = 200                  # corrections remembered
RECENT = 7                  # the newest of a streamer's that count
EVERYONE = 3                # corrections, on any streamer, before one without any of their own gets them
_lock = threading.RLock()


def _file() -> str:
    return os.path.join(str(paths.DATA_DIR), "camlearn.json")


def _load() -> dict:
    d = persist.read_json(_file(), {})
    d = d if isinstance(d, dict) else {}
    return {k: [x for x in d.get(k) or [] if isinstance(x, dict)] if isinstance(d.get(k), list) else []
            for k in ("shapes", "skips", "follow")}


def _add(kind: str, row: dict) -> None:
    with _lock:
        d = _load()
        # moving the same box again is one correction changed, not two
        d[kind] = [x for x in d[kind] if not (x.get("video") == row["video"] and x.get("key") == row["key"])][-(MOST - 1):]
        d[kind].append(dict(row, at=round(time.time())))
        try:
            persist.write_json(_file(), d)
        except OSError:
            pass


def _who(name: str) -> str:
    return str(name or "").strip().lower().lstrip("@")


def shape_of(face, box) -> Optional[dict]:
    """How box [x, y, w, h] is cut around face [cx, cy, w, h]: its size in faces, and where in it the face sits. None
    when the face isn't really what the box is around."""
    cx, cy, fw, fh = [float(v) for v in face]
    x, y, w, h = [float(v) for v in box]
    if min(fw, fh, w, h) <= 0 or not (x <= cx <= x + w and y <= cy <= y + h):
        return None
    s = {"kw": w / fw, "kh": h / fh, "ox": (cx - x) / w, "oy": (cy - y) / h}
    return {k: round(v, 3) for k, v in s.items()} if 1.0 <= s["kw"] <= 9 and 1.0 <= s["kh"] <= 9 else None


def learn_box(streamer: str, video: str, face, box) -> bool:
    s = shape_of(face, box)
    if s is None:
        return False
    _add("shapes", dict(s, who=_who(streamer), video=video, key=_key(face)))
    return True


def learn_skip(streamer: str, video: str, face) -> None:
    _add("skips", {"who": _who(streamer), "video": video, "key": _key(face), "face": [round(float(v), 4) for v in face]})


def learn_follow(streamer: str, video: str, t: float, x: float, y: float) -> None:
    _add("follow", {"who": _who(streamer), "video": video, "key": f"{t:.0f}", "x": round(x, 3), "y": round(y, 3)})


def _key(face) -> str:
    return f"{float(face[0]):.1f},{float(face[1]):.1f}"


def forget(video: str, key: Optional[str] = None, kind: str = "") -> None:
    """What this video's corrections taught (all of them, or one)."""
    with _lock:
        d = _load()
        for k in d:
            if not kind or k == kind:
                d[k] = [x for x in d[k] if not (x.get("video") == video and (key is None or x.get("key") == key))]
        try:
            persist.write_json(_file(), d)
        except OSError:
            pass


def shape(streamer: str) -> Optional[dict]:
    """How to cut a box around a face for this streamer: the middle of your latest corrections, or None."""
    rows = [r for r in _load()["shapes"] if all(isinstance(r.get(k), (int, float)) and math.isfinite(r[k])
                                                for k in ("kw", "kh", "ox", "oy"))]
    who = _who(streamer)
    mine = [r for r in rows if who and r.get("who") == who][-RECENT:]
    if not mine:
        mine = rows[-RECENT:] if len(rows) >= EVERYONE else []
    return {k: float(np.median([r[k] for r in mine])) for k in ("kw", "kh", "ox", "oy")} if mine else None


def skipped(streamer: str, face) -> bool:
    """You took a camera in this place away on this streamer's videos before."""
    who = _who(streamer)
    for r in _load()["skips"] if who else []:
        f = r.get("face")
        if r.get("who") == who and isinstance(f, list) and len(f) == 4 and abs(f[0] - face[0]) < 0.05 \
                and abs(f[1] - face[1]) < 0.06 and 0.6 < face[2] / max(1e-6, f[2]) < 1.7:
            return True
    return False


def prefer(streamer: str) -> Optional[tuple]:
    """Where the person you follow usually is, once two of your latest picks for this streamer agree."""
    who = _who(streamer)
    rows = [r for r in _load()["follow"] if who and r.get("who") == who and isinstance(r.get("x"), (int, float))][-RECENT:]
    if len(rows) < 2:
        return None
    x, y = float(np.median([r["x"] for r in rows])), float(np.median([r.get("y", 0.4) for r in rows]))
    near = [r for r in rows if abs(r["x"] - x) < 0.12]
    return (round(x, 3), round(y, 3)) if len(near) >= 2 and len(near) > len(rows) / 2 else None
