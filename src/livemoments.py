"""A live session's moments, kept with the session and brought into the saved stream (5.8.1).

A live moment is a small project of its own (its own short video, cut from the recording), held in memory while
Clip Radar runs. With Save the whole stream on, the stream is saved as one video with a project of its own, so
opening it from Recent used to find its moments again from scratch: the moments you had reviewed, titled and kept
while it was live weren't there.

  save(live_dir, clips)   every moment of the session, written to <live folder>/moments.json as they change
  load(live_dir)          those moments again (also after a restart)
  to_vod(clips, dur, gaps) the same moments as clips of the saved stream: where each sits in the stream, and what
                          you did to it (kept or skipped, titles, post text), what was heard and your content flags.
  merge_out(found, live)  5.17.0: the saved stream is scanned as well, and its moments join the live ones; a moment
                          found both ways is the live one (what you did to it while live stays)

The saved stream is the recording's pieces joined, so recording time is its time. A piece that was gone when the
stream was saved left a hole: everything after it is that much earlier in the saved stream (gaps, from
live.LiveSession._save_vod). Moments of sessions before 5.8.1 kept no times at all: livefind.py finds those by
their sound.
"""
import os
from typing import Optional

import persist

FILE = "moments.json"
V = 1
MIN_LEFT = 5.0     # seconds: a moment cut short by the end of the saved stream, with less than this left, is dropped

# what carries over from a live moment to the same moment in the saved stream as it is; what's timed against the
# moment's own video (sounds, words, content fixes) is moved in to_vod
CARRY = ("state", "title", "titles", "description", "hashtags", "emoji", "post", "postText", "reason", "quality",
         "vibe", "manual", "userTrim", "userTitle", "userPost", "title_a", "title_b", "title_b_named", "gain",
         "noCaptions", "noWatermark", "payoff", "score", "feat", "parts", "kind", "skipWhy", "foundBy", "auto_title", "title_src")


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


def _shift(t: float, gaps) -> float:
    """Recording time t in the saved stream, which lacks the pieces in gaps ([at, length] in recording time)."""
    out = t
    for at, length in gaps or ():
        if t >= at + length:
            out -= length
        elif t > at:
            out -= t - at           # inside a missing piece: where the stream picks up again
    return out


def to_vod(clips: list, duration: float, gaps=()) -> list:
    """The live moments as clips of the saved stream (dicts with start, end, peak and what carries over), in
    stream order. The saved stream starts where the recording did, so stream time is its time, less any piece
    that was missing when it was saved (gaps)."""
    out = []
    for d in clips:
        span = _span(d)
        if not span:
            continue
        start, end, peak = (_shift(t, gaps) for t in span)
        if end - start < 1.0:
            continue                # all of it was in a missing piece
        # the disk filled up and the saved stream stops early: a moment after its end isn't in it; one that runs
        # past the end is cut short there, unless too little is left (a moment you kept stays while any is)
        if duration and end > duration:
            end = float(duration)
            if end - start < (1.0 if d.get("state") == "kept" else MIN_LEFT):
                continue
        out.append(dict({k: d[k] for k in CARRY if k in d}, start=round(start, 2), end=round(end, 2),
                        peak=round(min(max(peak, start), end), 2), live_moment=d.get("moment")))
        if isinstance(d.get("sfx"), list):      # 6.28.0: sounds you placed, in the moment's own video: moved with it
            off = span[0] - float(d["start"])
            out[-1]["sfx"] = [dict(c, t=round(_shift(float(c["t"]) + off, gaps), 2)) for c in d["sfx"]]
        if d.get("listened") and d.get("words"):
            # 6.52.0: what was heard, and what you decided about its content flags, moved the same way: they were heard
            # again when the clip was, and until then a flagged moment said nothing was flagged, with its mutes gone
            import checkflow
            to = lambda t, off=span[0] - float(d["start"]): _shift(float(t) + off, gaps)      # noqa: E731
            for k in ("words", "words_edit"):
                if d.get(k):
                    out[-1][k] = [dict(w, start=round(to(w["start"]), 3), end=round(to(w["end"]), 3)) for w in d[k]]
            out[-1].update(listened=True, wordsEdited=bool(d.get("wordsEdited")), check=checkflow.moved(d, to))
    out.sort(key=lambda c: c["start"])
    return out


SAME_OVERLAP = 0.5   # two clips are one moment when they share at least this much of the shorter one,
SAME_PEAK = 8.0      # or their peaks are this close (seconds)


def _times(c) -> tuple:
    if isinstance(c, dict):
        return float(c["start"]), float(c["end"]), float(c.get("peak", (c["start"] + c["end"]) / 2))
    return float(c.start), float(c.end), float(c.peak)


def same(a, b) -> bool:
    """a and b (clip dicts or analysis.Clips) are the same moment of the stream."""
    s1, e1, p1 = _times(a)
    s2, e2, p2 = _times(b)
    shorter = max(0.1, min(e1 - s1, e2 - s2))
    return min(e1, e2) - max(s1, s2) >= SAME_OVERLAP * shorter or abs(p1 - p2) <= SAME_PEAK


def merge_out(found: list, have: list) -> list:
    """The clips of found that aren't a moment already in have (the live moments, or a project's clips)."""
    return [c for c in found if not any(same(c, h) for h in have)]
