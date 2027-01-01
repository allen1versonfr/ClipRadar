"""
Open with the payoff (Moments › Clip, off by default): a vertical clip starts with a second or two of its reaction, a
short rewind, then plays from its start. The 16:9 YouTube edit never does.

  second(pr, d, a, b)         when the clip's payoff is, in seconds of its video, for a VOD, Live or YouTube moment
  plan(a, b, at, words, most) what to show first and where the clip then ends: ({"a", "b", "end"}, "") or (None, why not)
  for_clip(pr, d, a, b, …)    both, for a clip of an open project (Moments' preview)
  lead(t), length(it)         how much longer it makes a clip, and how long a clip in Exports really is
  spread(items, t, …)         words, muted spans or the followed face moved onto the new timeline (render.render_clip)
"""

from __future__ import annotations

from typing import Optional

import numpy as np

SHORT, USUAL, LONG = 1.5, 2.0, 2.5      # seconds of the payoff shown first
REWIND = 0.3                            # seconds of rewind between it and the clip's start
AFTER = 1.0                             # the reaction is heard about this long after the second the signals peak ...
LATEST = 3.0                            # ... and the teaser never runs on further than this past it
OPENS = 4.0                             # a payoff this soon in the clip already opens it
PAUSE = 0.3                             # a gap in the talk this long ends a phrase
KEEP = 0.5                              # the clip itself always plays on at least this long after its payoff

UNKNOWN = "Clip Radar can't tell where this clip's payoff is."
OPENING = "The payoff is already in this clip's first seconds."
NO_CUT = "There's no gap in the talk to cut around this clip's payoff."
TOO_LONG = "There's no room left within your longest clip length."


def second(pr: dict, d: dict, a: float, b: float) -> Optional[float]:
    """What chat reacted to when chat led the moment (detect.find_trigger), else the second its signals peaked. A clip you
    made or trimmed away from that peak: the strongest second it still has."""
    import detect
    an = pr.get("analysis")
    at = d.get("peak")
    if at is None or d.get("manual") or not a <= float(at) <= b:
        score = getattr(an, "score", None)
        i, j = max(0, int(np.ceil(a))), int(b)
        if score is None or j <= i or i >= len(score) or not float(np.max(score[i:j])) > 0:
            return None
        at = i + int(np.argmax(score[i:j]))
    if an is not None and d.get("kind") != "gem":
        led = detect.find_trigger(an, int(at))
        if led is not None and a <= led <= b:
            at = led
    return float(at)


def _clear(t: float, words: list) -> bool:
    """t isn't in the middle of a word."""
    return not any(w["start"] + 0.01 < t < w["end"] - 0.01 for w in words)


def plan(a: float, b: float, at: Optional[float], words: list, most: float) -> tuple:
    """words: the clip's, in the video's seconds. most: the longest the finished clip may be; its tail is cut for that,
    never its payoff."""
    if at is None:
        return None, UNKNOWN
    if at - a < OPENS:
        return None, OPENING
    ws = sorted((w for w in words if w["end"] > a and w["start"] < b), key=lambda w: w["start"])
    last = min(b, at + LATEST)
    says = [w["end"] for i, w in enumerate(ws) if at <= w["end"] <= last
            and (i + 1 == len(ws) or ws[i + 1]["start"] - w["end"] >= PAUSE or str(w.get("word") or "").strip()[-1:] in ".?!")]
    ends = [w["end"] for w in ws if at <= w["end"] <= last]
    want = min(at + AFTER, last)
    # the end of what's being said, else between two words
    for stop in sorted(says, key=lambda t: abs(t - want)) + sorted([want, *ends], key=lambda t: abs(t - want)):
        starts = [stop - USUAL] + [w["start"] for w in ws if SHORT <= stop - w["start"] <= LONG]
        starts = [t for t in starts if t >= a and _clear(t, ws)]
        if _clear(stop, ws) and starts:
            start = min(starts, key=lambda t: abs(stop - USUAL - t))
            break
    else:
        return None, NO_CUT
    end = min(b, a + most - (stop - start) - REWIND)
    if end < b:
        end = next((w["start"] for w in ws if w["start"] < end < w["end"]), end)
        if end < stop + KEEP:
            return None, TOO_LONG
    return {"a": round(start, 3), "b": round(stop, 3), "end": round(end, 3)}, ""


def most(pr: dict, d: dict, a: float, b: float, preset: Optional[float] = None) -> float:
    """The longest this clip may be: the length you set, the longest you allow, or the site's; a clip you made longer
    than that stays as long as it is."""
    import analysis
    limit = float(d.get("len_mode") or 0) or float((pr.get("detect") or {}).get("max_len") or analysis.MAX_LEN)
    return max(b - a, min(limit, preset or limit))


def for_clip(pr: dict, d: dict, a: float, b: float, preset: Optional[float] = None) -> tuple:
    return plan(a, b, second(pr, d, a, b), d.get("words") or [], most(pr, d, a, b, preset))


def lead(t: Optional[dict]) -> float:
    return t["b"] - t["a"] + REWIND if t else 0.0


def length(it: dict) -> float:
    """How long a clip in Exports is, with what it opens with."""
    t = it.get("teaser")
    return float((t or it).get("end") or 0) - float(it.get("start") or 0) + lead(t)


def spread(items: list, t: tuple) -> list:
    """Things with a "start" and an "end" in seconds into the clip, on the timeline that opens with its stretch t (a, b):
    those in the stretch first (marked "opens", so a caption never runs from one part into the other), then all of them
    after the rewind."""
    a, b = t
    first = [dict(x, start=max(a, x["start"]) - a, end=min(b, x["end"]) - a, opens=True) for x in items if x["end"] > a and x["start"] < b]
    by = b - a + REWIND
    return first + [dict(x, start=x["start"] + by, end=x["end"] + by) for x in items]
