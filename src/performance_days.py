"""Calendar-day Results from public cumulative view readings."""

import time
from bisect import bisect_right
from datetime import date, timedelta

DAYS = 30
FIRST_READING_MAX_AGE = 36 * 3600


def _midnight(day: date) -> float:
    return time.mktime(day.timetuple())


def keep_profile_reading(post: dict, now: float, views: int):
    """Keep one daily reading per post from counts already fetched for the profile batch."""
    days = post.setdefault("profile_days", {})
    day = date.fromtimestamp(now).isoformat()
    if now >= (days.get(day) or {}).get("t", 0):
        days[day] = {"t": now, "views": views}
    if len(days) > DAYS + 1:
        del days[min(days)]


def daily_results(posts: list[dict], needed: list[dict], now: float, reports: dict | None = None,
                  through: date | None = None) -> list[dict]:
    """Count posts on their publication day and apportion observed gains across calendar days."""
    today = date.fromtimestamp(now)
    through = min(through or today, today)
    dates = [through - timedelta(days=i) for i in reversed(range(DAYS))]
    starts = [_midnight(day) for day in dates]
    ends = starts[1:] + [now if through == today else _midnight(through + timedelta(days=1))]
    rows = [dict(day=day.isoformat(), posts=0, views=0, sampled=0, tiktok=0, youtube=0,
                 tiktok_sampled=0, youtube_sampled=0, reported=[]) for day in dates]
    reports = reports or {}
    for platform, totals in reports.values():
        for row in rows:
            if row["day"] in totals:
                row[platform] += totals[row["day"]]
                if platform not in row["reported"]:
                    row["reported"].append(platform)

    def count_post(at):
        if at and starts[0] <= at <= now and (through == today or at < ends[-1]):
            rows[bisect_right(starts, at) - 1]["posts"] += 1

    for item in needed:
        count_post(item.get("at"))
    for post in posts:
        posted = post.get("posted_at")
        count_post(posted)
        covered = reports.get(post.get("account"), ("", {}))[1]
        snapshots = post.get("snaps", [])
        sources = [*snapshots, *(post.get("profile_days") or {}).values(), post.get("last") or {}]
        readings = sorted({s["t"]: s["views"] for s in sources
                           if s.get("t") and s["t"] <= now and s.get("views") is not None
                           and (not posted or s["t"] >= posted)}.items())
        if not readings or readings[-1][0] <= starts[0]:
            continue
        if (posted and not post.get("old") and 0 < readings[0][0] - posted <= FIRST_READING_MAX_AGE
                and not any(s.get("m") == "life" for s in snapshots)):
            readings.insert(0, (posted, 0))

        sampled = set()
        high = readings[0][1]
        for (start, _), (end, after) in zip(readings, readings[1:]):
            # A downward recount followed by recovery does not earn the same views twice.
            gain = max(0, after - high)
            high = max(high, after)
            if end <= starts[0]:
                continue
            for i in range(max(0, bisect_right(starts, start) - 1), len(rows)):
                if starts[i] >= end:
                    break
                if rows[i]["day"] in covered:
                    continue
                seconds = min(ends[i], end) - max(starts[i], start)
                if seconds <= 0:
                    continue
                rows[i][post["platform"]] += gain * (seconds / (end - start))
                sampled.add(i)
        for i in sampled:
            rows[i]["sampled"] += 1
            rows[i][post["platform"] + "_sampled"] += 1

    for row in rows:
        row["tiktok"] = round(row["tiktok"])
        row["youtube"] = round(row["youtube"])
        row["views"] = row["tiktok"] + row["youtube"] if row["sampled"] or row["reported"] else None
    return rows
