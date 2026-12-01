"""
Platform-native scheduling (5.13.0, scheduled posting phase B): the dates and times TikTok Studio's and YouTube Studio's
own schedule boxes show, written and read back. Pure functions; the page work is in studio_auto (TikTok) and
youtube_auto (YouTube).

The boxes show a date and a time in the page's language. Clip Radar writes a time in the same form as what the box
showed before (its value or placeholder), then reads back what it shows and only goes ahead when that is exactly the
time it meant (read_back == wanted). Anything it can't write or read back, or that comes back different, falls back
to Clip Radar posting it itself at the time (phase A): a post is never lost to a picker Clip Radar misread.

  date_text(day, sample, lang)    "2026-12-01" as the box writes it: 2026-12-01, 12/01/2026, 01/12/2026, 01.12.2026, Dec 1, 2026
  time_text(hm, sample)           "18:30" as the box writes it: 18:30 or 6:30 PM
  parse_date(text, lang)          back to "2026-12-01", or ""
  parse_time(text)                back to "18:30", or ""

The selectors that find the boxes on the real pages are guesses until `scripts/studio_check.py --schedule` has been
run on a signed-in PC: Who posts it therefore starts on Clip Radar, and the platform's own scheduling is opt-in.
"""

from __future__ import annotations

import re

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

# TikTok lets a post be scheduled from 15 minutes to 10 days ahead (checked when this was written; TikTok has changed it
# before). Clip Radar hands a post over only inside that window, with room to spare at both ends: a post further out
# waits until it's in range, and one too close is posted by Clip Radar itself.
WINDOW = {"tiktok": (30 * 60, 9 * 86400), "shorts": (30 * 60, 300 * 86400)}
HANDOFF_LEAD = 45 * 60          # a post is handed over at least this long before its time (the upload takes a while)

# The page's script that writes a value into a box (React-controlled inputs need the native setter and the events),
# and the one that reads it back.
SET_VALUE = ("((e, v) => { if (!e) return null; e.focus && e.focus(); "
             "const d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value'); d.set.call(e, v); "
             "e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); "
             "e.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true})); e.blur && e.blur(); return e.value })")
READ_VALUE = "(e => e ? (e.value || e.getAttribute('placeholder') || e.innerText || '') : null)"


def _day_mdy(lang: str) -> bool:
    """Whether a short date with slashes is month first (US English) or day first (most others)."""
    return str(lang or "").lower().startswith("en-us") or str(lang or "").lower() == "en"


def date_text(day: str, sample: str, lang: str = "") -> str:
    """The date (YYYY-MM-DD) written the way the box writes its own (sample: what it showed)."""
    y, m, d = day.split("-")
    s = (sample or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return day
    if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", s):
        return f"{d}.{m}.{y}"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", s):
        return f"{m}/{d}/{y}" if _day_mdy(lang) else f"{d}/{m}/{y}"
    if re.fullmatch(r"[A-Za-z]{3,}\.? \d{1,2}, \d{4}", s):
        return f"{MONTHS[int(m) - 1].title()} {int(d)}, {y}"
    return day


def parse_date(text: str, lang: str = "") -> str:
    """What a date box shows, as YYYY-MM-DD; '' when it can't be read."""
    s = (text or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)
    if m:
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        a, b = (m[1], m[2]) if _day_mdy(lang) else (m[2], m[1])
        return f"{m[3]}-{int(a):02d}-{int(b):02d}"
    m = re.fullmatch(r"([A-Za-z]{3,})\.? (\d{1,2}), (\d{4})", s)
    if m and m[1][:3].lower() in MONTHS:
        return f"{m[3]}-{MONTHS.index(m[1][:3].lower()) + 1:02d}-{int(m[2]):02d}"
    return ""


def time_text(hm: str, sample: str) -> str:
    """The time (HH:MM, 24 h) written the way the box writes its own: 12-hour when it shows AM/PM."""
    h, m = (int(x) for x in hm.split(":"))
    if re.search(r"[ap]\.?\s*m\.?", (sample or ""), re.I):
        return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
    return f"{h:02d}:{m:02d}"


def parse_time(text: str) -> str:
    """What a time box shows, as HH:MM (24 h); '' when it can't be read."""
    s = (text or "").strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*([ap])\.?\s*m\.?", s, re.I)
    if m:
        h = int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0)
        return f"{h:02d}:{m[2]}"
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", s)
    if m and int(m[1]) < 24:
        return f"{int(m[1]):02d}:{m[2]}"
    return ""


def in_window(platform: str, at: float, now: float) -> str:
    """'' when a post at `at` can be handed to the platform now, else why not ('too_soon', 'too_far')."""
    lo, hi = WINDOW[platform]
    if at - now < max(lo, HANDOFF_LEAD):
        return "too_soon"
    if at - now > hi:
        return "too_far"
    return ""
