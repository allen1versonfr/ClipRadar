"""
Room for a slow CI machine in tests that time themselves against a fixed limit (6.12.2).

A shared GitHub runner can take a few times longer than the owner's PC for the same work: History's 100 ms checks
failed there on code that takes about 10 ms here. CI sets CLIPRADAR_TIME_SLACK (3 in .github/workflows/build.yml),
and each limit is multiplied by it. Unset, as on the owner's PC, it's 1: the limits are exactly as written.

Only ceilings on how long something takes are scaled, a budget for a difference (5 ms more with views on) included.
A lower bound (it waited at least 0.3 s) or a comparison that means something (faster than real time, faster than
one by one, quicker than the 12 s it used to take) never is.
"""

from __future__ import annotations

import os


def _factor() -> float:
    try:
        f = float(os.environ.get("CLIPRADAR_TIME_SLACK", "1") or 1)
    except ValueError:
        return 1.0
    return f if f >= 1 else 1.0      # never tighter than written


SLACK = _factor()


def limit(x: float) -> float:
    """A time limit (any unit) with this machine's room: x on the owner's PC, x × CLIPRADAR_TIME_SLACK in CI."""
    return x * SLACK
