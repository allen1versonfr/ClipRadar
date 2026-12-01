"""
Scheduled posting's rules (5.11.0, schedule.py): free posting times keep the times, the days, the cap per day and the
gap; wall-clock times survive DST (a time the clock skips moves to the next one that exists, a time it shows twice
is the first); bad settings are cleaned; a Discord link must be a Discord webhook.

  python tests/test_schedule.py
"""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import schedule  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

failures = []


def zone(name: str):
    """Posting times in this zone (schedule.ZONE): IANA zones need the tzdata package on Windows (CI installs it)."""
    schedule.ZONE[0] = ZoneInfo(name)


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def at(s):
    return schedule.local_to_epoch(s)


def loc(t):
    return schedule.epoch_to_local(t)


# ---- defaults: nothing posts until you set times
d = schedule.load()
check("defaults: both platforms off, no times", all(not d["platforms"][p]["on"] and d["platforms"][p]["times"] == [] for p in schedule.PLATFORMS), d)
check("defaults: no free times without posting times", schedule.free_times(d, "tiktok", [], at("2026-11-30T10:00")) == [])

# ---- cleaning
c = schedule.clean({"platforms": {"tiktok": {"on": 1, "times": ["18:30", "7:05", "25:00", "18:30", "x"], "days": [0, 9, 3],
                                             "per_day": 99, "gap_min": -5}}, "missed": "nope", "discord": "http://example.com"})
tt = c["platforms"]["tiktok"]
check("clean: times kept as HH:MM, sorted, without bad ones or doubles", tt["times"] == ["07:05", "18:30"], tt)
check("clean: days 0 to 6 only", tt["days"] == [0, 3], tt)
check("clean: at most 12 a day, gap not negative", tt["per_day"] == 12 and tt["gap_min"] == 0, tt)
check("clean: missed falls back to moving them", c["missed"] == "respread")
check("clean: a link that isn't a Discord webhook is dropped", c["discord"] == "")
try:
    schedule.save({"discord": "https://example.com/hook"})
    check("save: a link that isn't a Discord webhook is refused", False)
except ValueError as e:
    check("save: a link that isn't a Discord webhook is refused", "Discord" in str(e))
r = schedule.save({"platforms": {"tiktok": {"on": True, "times": ["12:30", "18:30", "21:00"], "per_day": 2, "gap_min": 120}}})
check("save: a platform's fields can be patched alone", r["platforms"]["tiktok"]["times"] == ["12:30", "18:30", "21:00"]
      and r["platforms"]["shorts"]["on"] is False, r)

# ---- free times
zone("Europe/Paris")
rules = schedule.clean({"platforms": {"tiktok": {"on": True, "times": ["12:30", "18:30", "21:00"], "days": [0, 1, 2, 3, 4, 5, 6],
                                                 "per_day": 2, "gap_min": 120}}})
now = at("2026-11-30T13:00")           # a Monday
free = [loc(t) for t in schedule.free_times(rules, "tiktok", [], now, 5)]
check("free: past times are skipped; at most 2 a day", free == ["2026-11-30T18:30", "2026-11-30T21:00", "2026-12-01T12:30",
                                                               "2026-12-01T18:30", "2026-12-02T12:30"], free)
free = [loc(t) for t in schedule.free_times(rules, "tiktok", [at("2026-11-30T18:30")], now, 2)]
check("free: a taken time is skipped, and the day's cap counts it", free == ["2026-11-30T21:00", "2026-12-01T12:30"], free)
free = [loc(t) for t in schedule.free_times(rules, "tiktok", [at("2026-11-30T20:00")], now, 2)]
check("free: the gap keeps 2 hours from a post placed by hand", free == ["2026-12-01T12:30", "2026-12-01T18:30"], free)
r2 = schedule.clean(dict(rules, platforms={"tiktok": dict(rules["platforms"]["tiktok"], days=[5, 6])}))
free = [loc(t) for t in schedule.free_times(r2, "tiktok", [], now, 3)]
check("free: only the days allowed (Sat, Sun)", free == ["2026-12-05T12:30", "2026-12-05T18:30", "2026-12-06T12:30"], free)
check("fits: the gap is said in words", "your gap is 2 hours" in schedule.fits(rules, "tiktok", at("2026-11-30T19:30"), [at("2026-11-30T18:30")]))
check("fits: the cap is said in words", "your most is 2" in schedule.fits(rules, "tiktok", at("2026-11-30T23:00"),
                                                                          [at("2026-11-30T12:30"), at("2026-11-30T18:30")]))
check("fits: a time that keeps the rules", schedule.fits(rules, "tiktok", at("2026-11-30T21:00"), [at("2026-11-30T12:30")]) == "")

# ---- DST (Europe/Paris: 29 March 2026 02:00 -> 03:00; 25 October 2026 03:00 -> 02:00)
skip = at("2026-03-29T02:30")
check("DST: a time the clock skips becomes the next one that exists", loc(skip) == "2026-03-29T03:00", loc(skip))
twice = at("2026-10-25T02:30")
check("DST: a time shown twice is the first (still summer time)", schedule.offset(twice) == 7200 and loc(twice) == "2026-10-25T02:30",
      (schedule.offset(twice), loc(twice)))
check("DST: the second showing is an hour later", schedule.offset(twice + 3600) == 3600 and loc(twice + 3600) == "2026-10-25T02:30")
a, b = at("2026-03-28T18:30"), at("2026-03-29T18:30")
check("DST: 6:30 PM stays 6:30 PM across spring forward (23 hours apart)", b - a == 23 * 3600, b - a)
a2, b2 = at("2026-10-24T18:30"), at("2026-10-25T18:30")
check("DST: and across fall back (25 hours apart)", b2 - a2 == 25 * 3600, b2 - a2)
rules_dst = schedule.clean({"platforms": {"tiktok": {"on": True, "times": ["02:30", "18:30"], "per_day": 3, "gap_min": 60}}})
free = [loc(t) for t in schedule.free_times(rules_dst, "tiktok", [], at("2026-03-28T20:00"), 3)]
check("DST: free times through spring forward (02:30 doesn't exist that night: 03:00)",
      free == ["2026-03-29T03:00", "2026-03-29T18:30", "2026-03-30T02:30"], free)
paris = at("2026-11-30T18:30")
zone("America/New_York")
check("time zone change: the same wall-clock time, a different moment", at("2026-11-30T18:30") - paris == 6 * 3600,
      at("2026-11-30T18:30") - paris)

# ---- labels
zone("UTC")
n = at("2026-11-30T10:00")
check("label: today / tomorrow / weekday / date",
      [schedule.label(at(x), n) for x in ("2026-11-30T18:30", "2026-12-01T09:00", "2026-12-03T12:30", "2026-12-20T21:00")]
      == ["today 6:30 PM", "tomorrow 9:00 AM", "Thu 12:30 PM", "Dec 20, 9:00 PM"],
      [schedule.label(at(x), n) for x in ("2026-11-30T18:30", "2026-12-01T09:00", "2026-12-03T12:30", "2026-12-20T21:00")])

# ---- phase C's interface
check("suggested: not enough by default", schedule.suggested_times("tiktok")["basis"] == "not_enough")
schedule.set_suggester(lambda plat: {"basis": "yours", "platform": plat, "windows": [{"start": 18, "end": 21}]})
check("suggested: Shorts asks for YouTube's best times", schedule.suggested_times("shorts")["platform"] == "youtube")
schedule.set_suggester(None)
schedule.ZONE[0] = None
check("the app's own zone (the PC's): a time goes there and back", loc(at("2026-11-30T18:30")) == "2026-11-30T18:30")

# ---- Open Clip Radar when Windows starts
import autostart  # noqa: E402
check("autostart: starts in the notification area", autostart.command().endswith("--tray"), autostart.command())
check("autostart: off where it can't be (not Windows)", sys.platform == "win32" or (not autostart.can() and not autostart.enabled()
                                                                                   and autostart.set(True) is False))

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
