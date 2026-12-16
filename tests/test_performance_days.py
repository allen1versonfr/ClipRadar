"""Regression checks for Results' calendar-day activity."""

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from performance_days import daily_results, keep_profile_reading  # noqa: E402

midnight = datetime(2026, 12, 12)
ts = midnight.timestamp()
now = (midnight + timedelta(hours=12)).timestamp()
posts = [
    {"platform": "tiktok", "posted_at": ts - 40 * 86400, "old": True,
     "snaps": [{"m": "life", "t": ts + 7200, "views": 80000}]},
    {"platform": "tiktok", "posted_at": ts - 3 * 86400,
     "snaps": [{"m": "1d", "t": ts - 3600, "views": 50}, {"m": "3d", "t": ts + 3600, "views": 150}]},
    {"platform": "youtube", "posted_at": ts + 3600, "snaps": [{"m": "1h", "t": ts + 7200, "views": 40}]},
    {"platform": "youtube", "posted_at": ts - 86400,
     "snaps": [{"m": "1h", "t": ts - 3600, "views": 80}, {"m": "1d", "t": ts + 3600, "views": 60}]},
]
day_before, today = daily_results(posts, [{"at": ts + 1800}], now)[-2:]
assert today == {"day": "2026-12-12", "posts": 2, "views": 90, "sampled": 3, "tiktok": 50, "youtube": 40,
                 "tiktok_sampled": 1, "youtube_sampled": 2, "reported": []}, today
assert day_before["views"] == 130 and day_before["posts"] == 1, day_before
assert daily_results(posts[:1], [], now)[-1]["views"] is None
assert daily_results([], [], now)[-1]["views"] is None
keep_profile_reading(posts[0], ts + 10800, 80300)
keep_profile_reading(posts[0], ts + 14400, 80500)
assert len(posts[0]["profile_days"]) == 1
assert daily_results(posts, [], now)[-1]["tiktok"] == 550
posts[-1]["snaps"].append({"m": "3d", "t": ts + 7200, "views": 80})
assert daily_results(posts, [], now)[-1]["youtube"] == 40
posts[1]["account"] = "tiktok:A"
posts[0]["account"] = "tiktok:B"
reported = daily_results(posts, [], now, {"tiktok:A": ("tiktok", {"2026-12-12": 0})})[-1]
assert reported["tiktok"] == 500 and reported["views"] == 540 and reported["reported"] == ["tiktok"], reported
assert daily_results([], [], now, {"youtube:A": ("youtube", {"2026-12-10": 23000})},
                     through=midnight.date() - timedelta(days=2))[-1]["views"] == 23000
print("Daily Results checks passed")
