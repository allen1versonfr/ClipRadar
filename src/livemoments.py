"""A live session's moments, kept with the session and brought into the saved stream (5.8.1).

A live moment is a small project of its own (its own short video, cut from the recording), held in memory while
Clip Radar runs. With Save the whole stream on, the stream is saved as one video with a project of its own, so
opening it from Recent used to find its moments again from scratch: the moments you had reviewed, titled and kept
while it was live weren't there.

  save(live_dir, clips)   every moment of the session, written to <live folder>/moments.json as they change
  load(live_dir)          those moments again (also after a restart)
  to_vod(clips, dur)      the same moments as clips of the saved stream: where each sits in the stream, and what
                          you did to it (kept or skipped, titles, post text). Captions are heard again, since
                          their word times belong to the moment's own short video.
"""
import os
from typing import Optional

import persist

FILE = "moments.json"
V = 1
MIN_LEFT = 5.0     # seconds: a moment cut short by the end of the saved stream, with less than this left, is dropped

# what carries over from a live moment to the same moment in the saved stream; anything timed against the
# moment's own video (words, captions edits, marks) doesn't
CARRY = ("state", "title", "titles", "description", "hashtags", "emoji", "post", "postText", "reason", "quality",
         "vibe", "manual", "userTrim", "userTitle", "userPost", "title_a", "title_b", "title_b_named", "gain",
         "noCaptions", "noWatermark", "score", "feat", "parts", "kind")


def save(live_dir: str, clips: list):
    """Write the session's moments (clip dicts, one per moment) next to its moment videos."""
    keep = [{k: v for k, v in d.items() if k not in ("vod", "pid", "isNew")} for d in clips]
    keep.sort(key=lambda d: d.get("moment") or 0)
    persist.write_json(os.path.join(live_dir, FILE), {"v": V, "moments": keep})


def load(live_dir: str) -> list:
    if not live_dir:
        return []
    data = persist.read_json(os.path.join(live_dir, FILE))
    if not isinstance(data, dict) or data.get("v") != V or not isinstance(data.get("moments"), list):
        return []
    return [d for d in data["moments"] if isinstance(d, dict)]


def _span(d: dict) -> Optional[tuple]:
    """(start, end, peak) of a live moment in the stream. Its own start/end/peak are in its short video, which
    begins at abs_start - orig[0] in the stream; a trim you made while it was live is kept."""
    try:
        orig = d.get("orig") or [d["start"], d["end"]]
        offset = float(d["abs_start"]) - float(orig[0])
        start, end = offset + float(d["start"]), offset + float(d["end"])
        peak = float(d["at"]) if d.get("at") is not None else offset + float(d.get("peak", d["start"]))
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return start, end, peak


def to_vod(clips: list, duration: float) -> list:
    """The live moments as clips of the saved stream (dicts with start, end, peak and what carries over), in
    stream order. The saved stream starts where the recording did, so stream time is its time."""
    out = []
    for d in clips:
        span = _span(d)
        if not span:
            continue
        start, end, peak = span
        # the disk filled up and the saved stream stops early: a moment after its end isn't in it; one that runs
        # past the end is cut short there, unless too little is left (a moment you kept stays while any is)
        if duration and end > duration:
            end = float(duration)
            if end - start < (1.0 if d.get("state") == "kept" else MIN_LEFT):
                continue
        out.append(dict({k: d[k] for k in CARRY if k in d}, start=round(start, 2), end=round(end, 2),
                        peak=round(min(max(peak, start), end), 2), live_moment=d.get("moment")))
    out.sort(key=lambda c: c["start"])
    return out
