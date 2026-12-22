"""
Save picture (6.17.0, Moments › Save picture): the moment you're paused at as a picture file at the video's full size,
for a YouTube thumbnail or a post. With the clip's Look if it has one, and without the title, captions or watermark.

  save(pr, t, title, opts)      -> {"folder", "name"}

One frame, only when you ask for it: nothing here runs while clips are found or rendered. The pictures go in a folder of
their own next to the projects, so Delete VODs and Delete all clips leave them alone.
"""

from __future__ import annotations

import math
import os
import threading

import engine
import exports
import locations
import render

FOLDER = "Pictures"
_lock = threading.Lock()


def folder() -> str:
    return os.path.join(locations.path("projects"), FOLDER)


def _matrix(video: str, height: int) -> str:
    """How the video's colours are stored: what it says, or the usual for its size when it doesn't."""
    try:
        said = engine.run([engine.ffprobe(), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space",
                           "-of", "csv=p=0", video], timeout=30).stdout.strip().strip(",")
    except Exception:       # noqa: BLE001  the usual, then
        said = ""
    return {"bt709": "bt709", "smpte170m": "bt601", "bt470bg": "bt601", "bt2020nc": "bt2020"}.get(said, "bt709" if height >= 720 else "bt601")


def save(pr: dict, t: float, title: str, look: render.RenderOpts) -> dict:
    """The frame shown at t seconds, saved as a JPG; its folder and file name."""
    info = engine.probe(pr["video"])
    t = t if math.isfinite(t) else 0.0
    end = float(info.get("duration") or 0)
    t = max(0.0, min(t, end - 0.1) if end else t)
    at = engine.fmt_ts(t).replace(":", "-")
    name = exports.safe(title, 80) or exports.safe(pr.get("title") or "", 80) or "Picture"
    out = folder()
    os.makedirs(out, exist_ok=True)
    with _lock:                       # two saved at once don't pick the same name
        base, n = f"{name} {at}", 1
        while os.path.exists(os.path.join(out, base + (f" ({n})" if n > 1 else "") + ".jpg")):
            n += 1
        file = base + (f" ({n})" if n > 1 else "") + ".jpg"
        path = os.path.join(out, file)
        tmp = path + ".part.jpg"
        try:
            # a JPG's colours are always read as BT.601, full range; an HD video's are BT.709, so they're converted
            engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-ss", f"{t:.3f}", "-i", pr["video"], "-frames:v", "1",
                        "-vf", f"{render.look_filter(look)}"
                        f"scale=in_color_matrix={_matrix(pr['video'], int(info['height']))}:out_color_matrix=bt601:out_range=pc,format=yuvj420p",
                        "-q:v", "2", tmp], timeout=60)
            if not os.path.isfile(tmp) or not os.path.getsize(tmp):
                raise RuntimeError("There's no picture at this point of the video.")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return {"folder": out, "name": file}
