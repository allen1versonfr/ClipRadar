"""
Scheduled posting's rules (5.11.0): when Clip Radar may post a scheduled clip, per platform, and the arithmetic of
free times. No threads and no I/O beyond schedule.json; the worker that posts is poster.py.

  load() / save(patch)                    schedule.json in the data folder (Settings › Posting schedule)
  free_times(rules, platform, taken, now, n)   the next n free posting times (epochs), in order
  fits(rules, platform, at, taken)        "" when a time keeps the rules, or why it doesn't
  local_to_epoch("2026-11-30T18:30")      a wall-clock time on this PC as an epoch (DST and time zone from Windows)
  ZONE                                    the zone used: None, this PC's (the app); a zoneinfo.ZoneInfo (tests)
  epoch_to_local(at)                      and back

Times are wall-clock times on this PC ("18:30"): a 6:30 PM post stays at 6:30 PM when the clocks change. The app
converts with the operating system's own time zone rules (time.mktime with isdst=-1), not zoneinfo: Windows has no
IANA database without the tzdata package. ZONE lets the tests use one (tzdata is installed for them in CI), so the
daylight-saving checks run on the Windows runners too. A time that doesn't exist (spring forward) becomes the next one that does;
a time that happens twice (fall back) is the first.

    docs/plans/scheduled-posting.md, section 4
"""

from __future__ import annotations

import datetime as _dt
import os
import re
import threading
import time
from typing import Optional

import paths
import persist

PLATFORMS = ("tiktok", "shorts")
HANDS_FREE = ("off", "tiktok", "shorts", "both")
NAMES = {"tiktok": "TikTok", "shorts": "YouTube Shorts"}
MAX_TIMES = 12
GAPS = (30, 60, 120, 180, 240)                # minutes, Settings › At least apart
EARLIEST = 60.0                               # seconds from now: the soonest a free time can be
AHEAD_DAYS = 60                               # free times are looked for this far ahead
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _platform_defaults() -> dict:
    # who (5.13.0): "clipradar" posts it at the time (phase A); "native" hands it to TikTok's / YouTube's own schedule
    return {"on": False, "times": [], "days": [0, 1, 2, 3, 4, 5, 6], "per_day": 3, "gap_min": 120, "who": "clipradar"}


DEFAULTS = {
    "agreed": 0.0,                # when you agreed that Clip Radar posts for you (the first time you scheduled)
    "paused": False,
    "platforms": {p: _platform_defaults() for p in PLATFORMS},
    "keep_awake": True,
    "missed": "respread",         # posts missed while closed: "respread" (to the next free times) or "ask" (Needs you)
    "discord": "",                # a webhook told when a post needs you
    "hands_free": "off",          # 5.12.0: hands-free clips scheduled as they render: off, tiktok, shorts or both
}

_lock = threading.Lock()


def _file() -> str:
    return os.path.join(str(paths.DATA_DIR), "schedule.json")


def _times(v) -> list:
    out = []
    for t in v if isinstance(v, list) else []:
        m = _TIME.match(str(t).strip())
        if m:
            s = f"{int(m.group(1)):02d}:{m.group(2)}"
            if s not in out:
                out.append(s)
    return sorted(out)[:MAX_TIMES]


def _int(v, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def clean_platform(d) -> dict:
    d = d if isinstance(d, dict) else {}
    base = _platform_defaults()
    days = sorted({int(x) for x in d.get("days", base["days"]) if isinstance(x, (int, float)) and 0 <= int(x) <= 6}) \
        if isinstance(d.get("days", base["days"]), list) else base["days"]
    return {"on": bool(d.get("on", base["on"])), "times": _times(d.get("times", [])), "days": days,
            "per_day": _int(d.get("per_day"), 1, 12, base["per_day"]),
            "gap_min": _int(d.get("gap_min"), 0, 24 * 60, base["gap_min"]),
            "who": "native" if d.get("who") == "native" else "clipradar"}


def clean(d) -> dict:
    d = d if isinstance(d, dict) else {}
    plats = d.get("platforms") if isinstance(d.get("platforms"), dict) else {}
    hook = str(d.get("discord") or "").strip()
    if hook:
        import discordhook
        if not discordhook.valid_webhook(hook):
            hook = ""
    try:
        agreed = float(d.get("agreed") or 0)
    except (TypeError, ValueError):
        agreed = 0.0
    return {"agreed": agreed, "paused": bool(d.get("paused", False)),
            "platforms": {p: clean_platform(plats.get(p)) for p in PLATFORMS},
            "keep_awake": bool(d.get("keep_awake", True)),
            "missed": "ask" if d.get("missed") == "ask" else "respread",
            "discord": hook,
            "hands_free": d.get("hands_free") if d.get("hands_free") in HANDS_FREE else "off"}


def load() -> dict:
    """The rules. A file that can't be read (half-written by something else, or damaged) falls back to the copy kept
    beside it (schedule.json.bak), then to the defaults: never an error. Writes are atomic (persist.write_json), so
    Clip Radar closing, crashing or losing power mid-save leaves the old file or the new one."""
    d = persist.read_json(_file())
    if not isinstance(d, dict):
        d = persist.read_json(_file() + ".bak")
        if isinstance(d, dict) and os.path.exists(_file()):
            print("  The posting schedule's file couldn't be read; using its backup copy.", flush=True)
    return clean(d if isinstance(d, dict) else {})


def save(patch: dict) -> dict:
    """Merge a patch (a platform's fields can be patched alone) and save. Returns the rules as saved. A Discord link
    that isn't a Discord webhook raises ValueError."""
    with _lock:
        d = load()
        for k, v in (patch or {}).items():
            if k == "platforms" and isinstance(v, dict):
                for p, pv in v.items():
                    if p in PLATFORMS and isinstance(pv, dict):
                        d["platforms"][p] = clean_platform(dict(d["platforms"][p], **pv))
            elif k == "discord":
                hook = str(v or "").strip()
                if hook:
                    import discordhook
                    if not discordhook.valid_webhook(hook):
                        raise ValueError("That isn't a Discord webhook link.")
                d["discord"] = hook
            elif k in DEFAULTS:
                d[k] = v
        d = clean(d)
        persist.write_json(_file(), d)
        persist.write_json(_file() + ".bak", d)
        return d


# ---------------------------------------------------------------- wall-clock time

# The time zone posting times are in. None (always, in the app): this PC's own, through the operating system's rules
# (time.mktime / localtime), so no IANA database is needed on Windows. Tests set a zoneinfo.ZoneInfo here ("Europe/
# Paris", with the tzdata package on Windows) to check daylight saving on any machine, Windows included.
ZONE: list = [None]


def _wall(at: float) -> _dt.datetime:
    """The wall-clock time (no zone attached) at an epoch."""
    z = ZONE[0]
    return _dt.datetime.fromtimestamp(at, z).replace(tzinfo=None) if z is not None else _dt.datetime.fromtimestamp(at)


def _guess(t: _dt.datetime) -> float:
    z = ZONE[0]
    if z is not None:
        return t.replace(tzinfo=z, fold=0).timestamp()          # fold=0: the first of a time shown twice
    return time.mktime((t.year, t.month, t.day, t.hour, t.minute, 0, 0, 0, -1))


def offset(at: float) -> int:
    """The zone's offset from UTC at an epoch, in seconds (it changes with daylight saving and with the PC's zone)."""
    z = ZONE[0]
    if z is not None:
        return int(_dt.datetime.fromtimestamp(at, z).utcoffset().total_seconds())
    return int(time.localtime(at).tm_gmtoff)


def local_to_epoch(local: str) -> float:
    """'2026-11-30T18:30' on this PC's clock, as an epoch. A time skipped by DST becomes the next one that exists; a time
    shown twice is the first."""
    t = _dt.datetime.strptime(local[:16], "%Y-%m-%dT%H:%M")
    at = _guess(t)
    if _wall(at).replace(second=0, microsecond=0) != t:
        # a time the clock skips (02:30 on the spring-forward night): the first minute the clock shows at or after it
        probe = (at // 60) * 60 - 3 * 3600
        while probe < at + 3 * 3600:
            if _wall(probe) >= t:
                return float(probe)
            probe += 60
    # a time the clock shows twice (fall back): the first time it shows it
    if _wall(at - 3600).replace(second=0, microsecond=0) == t:
        return float(at - 3600)
    return float(at)


def epoch_to_local(at: float) -> str:
    return _wall(at).strftime("%Y-%m-%dT%H:%M")


def day_of(at: float) -> str:
    return _wall(at).strftime("%Y-%m-%d")


def label(at: float, now: Optional[float] = None) -> str:
    """'today 6:30 PM', 'tomorrow 9:00 PM', 'Wed 6:30 PM', 'Dec 8, 6:30 PM': for messages."""
    now = time.time() if now is None else now
    lt = _wall(at)
    hm = lt.strftime("%I:%M %p").lstrip("0")
    days = (lt.date() - _wall(now).date()).days
    if days == 0:
        return f"today {hm}"
    if days == 1:
        return f"tomorrow {hm}"
    if days == -1:
        return f"yesterday {hm}"
    if 1 < days < 7:
        return f"{lt.strftime('%a')} {hm}"
    return f"{lt.strftime('%b')} {lt.day}, {hm}"


# ---------------------------------------------------------------- free times

def _slots(pr: dict, start: float, days: int):
    """Every posting time from start's day on, in order (epochs)."""
    d0 = _wall(start).date()
    for i in range(days):
        d = d0 + _dt.timedelta(days=i)
        if d.weekday() not in pr["days"]:
            continue
        for t in pr["times"]:
            yield local_to_epoch(f"{d.isoformat()}T{t}")


def gap_words(minutes: int) -> str:
    if minutes and minutes % 60 == 0:
        h = minutes // 60
        return f"{h} hour{'s' if h != 1 else ''}"
    return f"{minutes} min"


def fits(rules: dict, platform: str, at: float, taken: list) -> str:
    """'' when a post at `at` keeps the platform's cap per day and gap, given the posts already there (taken: their
    times, epochs); else why not, in words."""
    pr = rules["platforms"][platform]
    day = day_of(at)
    same_day = [t for t in taken if day_of(t) == day]
    if len(same_day) >= pr["per_day"]:
        return f"{NAMES[platform]} already has {len(same_day)} post{'s' if len(same_day) != 1 else ''} that day; your most is {pr['per_day']}."
    gap = pr["gap_min"] * 60
    near = [t for t in taken if abs(t - at) < gap]
    if near:
        mins = int(round(abs(min(near, key=lambda t: abs(t - at)) - at) / 60))
        return f"That's {mins} min from another {NAMES[platform]} post; your gap is {gap_words(pr['gap_min'])}."
    return ""


def free_times(rules: dict, platform: str, taken: list, now: Optional[float] = None, n: int = 5) -> list:
    """The next n free posting times on a platform (epochs): a posting time on an allowed day, not past, that keeps
    the cap per day and the gap from every post in taken (and from the ones before it in this list)."""
    now = time.time() if now is None else now
    pr = rules["platforms"].get(platform)
    if not pr or not pr["times"] or not pr["days"]:
        return []
    out: list = []
    have = list(taken)
    for at in _slots(pr, now, AHEAD_DAYS):
        if at < now + EARLIEST:
            continue
        if fits(rules, platform, at, have):
            continue
        out.append(at)
        have.append(at)
        if len(out) >= n:
            break
    return out


# ---------------------------------------------------------------- the interface with learning from views (phase C)

_suggester = [None]


def hands_free_platforms(rules: dict) -> list:
    """The platforms a hands-free clip is scheduled on as it renders (5.12.0), from Settings › Posting schedule."""
    hf = rules.get("hands_free", "off")
    return list(PLATFORMS) if hf == "both" else [hf] if hf in PLATFORMS else []


def set_suggester(fn) -> None:
    """Phase C (not built): the learning module hands its best posting times here (performance.best_times, see
    docs/plans/learning-from-views.md §8.4)."""
    _suggester[0] = fn


def suggested_times(platform: str) -> dict:
    """performance.best_times' answer for the platform ('shorts' is YouTube there), or {"basis": "not_enough"}."""
    fn = _suggester[0]
    if fn is None:
        return {"basis": "not_enough", "windows": []}
    try:
        return fn("youtube" if platform == "shorts" else platform)
    except Exception:
        return {"basis": "not_enough", "windows": []}
