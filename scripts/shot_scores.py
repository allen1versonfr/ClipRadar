"""The scores readme_shots.py prints before it takes any picture: what colour each clip's score will be in
Review, best first, so a retake can check green, yellow and red really show up (and from real scores)."""

from __future__ import annotations

# the same bands as qClass in web/src/features/review/model.ts
COLOURS = ((80, "green"), (70, "yellow"), (50, "grey"))


def colour(q: float) -> str:
    for low, name in COLOURS:
        if q >= low:
            return name
    return "red"


def report(clips: list, seconds: float) -> list:
    """Lines to print: one per clip, best first, then a count per colour and how long finding them took."""
    ranked = sorted(clips, key=lambda c: -(c.get("quality") or 0))
    lines = [f"{c.get('quality') or 0:5.0f}  {colour(c.get('quality') or 0):6}  {c.get('title') or ''}" for c in ranked]
    counts = {name: 0 for name in ("green", "yellow", "grey", "red")}
    for c in ranked:
        counts[colour(c.get("quality") or 0)] += 1
    lines.append(f"{len(ranked)} clips in {seconds:.0f} s: " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    return lines
