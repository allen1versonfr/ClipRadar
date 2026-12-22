"""The website's release data (docs/releases.js), made from CHANGELOG.md: python scripts/site_data.py

The site's timeline draws one bar a day, as tall as the number of versions released that day.
tests/test_site.py fails when the file is behind the changelog.
"""
import collections
import datetime
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "releases.js"


def day(version: tuple, text: str) -> datetime.date:
    """The changelog's dates come three ways: 2026-10-12, then month first (12/1/2026), then day first from 6.2.0."""
    if "-" in text:
        return datetime.date.fromisoformat(text)
    a, b, year = (int(x) for x in text.split("/"))
    return datetime.date(year, b, a) if version >= (6, 2, 0) else datetime.date(year, a, b)


def releases(changelog: str) -> list:
    """[(version, date)], oldest first."""
    found = re.findall(r"(?m)^## \[(\d+)\.(\d+)\.(\d+)\] - ([\d/-]+)", changelog)
    return [((int(a), int(b), int(c)), day((int(a), int(b), int(c)), d)) for a, b, c, d in reversed(found)]


def build() -> str:
    rel = releases((ROOT / "CHANGELOG.md").read_text(encoding="utf-8-sig"))
    per = collections.Counter(d for _, d in rel)
    last = {d: ".".join(map(str, v)) for v, d in rel}
    first, end = rel[0][1], rel[-1][1]
    days = [first + datetime.timedelta(n) for n in range((end - first).days + 1)]
    data = {"total": len(rel), "latest": last[end], "first": first.isoformat(), "last": end.isoformat(),
            "days": [[d.isoformat(), per[d], last.get(d, "")] for d in days]}
    return "// Made by scripts/site_data.py from CHANGELOG.md. Don't edit by hand.\nwindow.RELEASES = " + json.dumps(data) + ";\n"


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8", newline="\n")
    print("wrote", OUT)
