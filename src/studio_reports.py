"""Read the reports TikTok Studio and YouTube Studio let you download. No network or workbook evaluation.

6.6.4 read daily account views (TikTok's Overview, YouTube's daily totals). 6.8.0 (Phase 3) reads every report TikTok
Studio offers, each file recognised by its columns, so you never pick the report type. A download is a zip that can
hold several of them (Followers holds four):

  Overview             Date, Video Views, Profile Views, Likes, Comments, Shares          account figures per day
  Viewers              Date, Total Viewers, New Viewers, Returning Viewers                account figures per day
  FollowerHistory      Date, Followers, Difference in followers from previous day         account figures per day
  FollowerGender       Gender, Distribution                                               audience
  FollowerTopTerritories  Top territories, Distribution                                   audience
  FollowerActivity     Date, Hour, Active followers                                       audience (the last 7 days)
  Content              Time, Video title, Video link, Post time, Total likes, ... views   one total per post

TikTok leaves the year out of its dates ("December 16"). The year comes from the last date you enter, else from the
day the file in the zip was written (the export day). A table's dates run oldest to newest, so they are given years
from the newest back. TikTok writes "undefined" for a day it has no figure for: that figure is left out.

There is no LIVE report to read: one is refused by name. A file that matches no known layout is refused with a message
naming the columns Clip Radar reads.
"""

import base64
import binascii
import csv
import io
import re
import zipfile
from datetime import date, datetime, timedelta
from pathlib import PurePosixPath
from xml.etree import ElementTree

MAX_FILE = 2 * 1024 * 1024
MAX_MEMBER = 4 * 1024 * 1024
MAX_ROWS = 4000
MAX_MEMBERS = 20
EARLIEST = date(2005, 1, 1)


def _member(archive, name):
    info = archive.getinfo(name)
    if info.file_size > MAX_MEMBER:
        raise ValueError("The report is too large.")
    return archive.read(info)


def _xml(archive, name):
    data = _member(archive, name)
    if b"<!DOCTYPE" in data.upper() or b"\0" in data:
        raise ValueError("Unsupported workbook XML.")
    return ElementTree.fromstring(data)


def _xlsx(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as book:
        workbook = _xml(book, "xl/workbook.xml")
        props = workbook.find("{*}workbookPr")
        epoch = date(1904, 1, 1) if props is not None and props.get("date1904") in ("1", "true") else date(1899, 12, 30)
        names = book.namelist()
        strings = []
        if "xl/sharedStrings.xml" in names:
            strings = ["".join(node.text or "" for node in item.findall(".//{*}t"))
                       for item in _xml(book, "xl/sharedStrings.xml")]
        for name in names:
            if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
                continue
            rows = []
            for row in _xml(book, name).findall(".//{*}sheetData/{*}row"):
                cells = {}
                for cell in row.findall("{*}c"):
                    ref = re.match(r"[A-Z]{1,2}", cell.get("r", ""))
                    if not ref:
                        continue
                    col = 0
                    for letter in ref[0]:
                        col = col * 26 + ord(letter) - 64
                    value = cell.findtext("{*}v", "")
                    kind = cell.get("t")
                    if kind == "s":
                        value = strings[int(value)]
                    elif kind == "inlineStr":
                        value = "".join(x.text or "" for x in cell.findall("./{*}is//{*}t"))
                    cells[col - 1] = value
                rows.append([cells.get(i, "") for i in range(max(cells, default=-1) + 1)])
                if len(rows) > MAX_ROWS:
                    raise ValueError("The report contains too many rows.")
            yield rows, epoch


def _csv(blob):
    text = blob.decode("utf-8-sig")
    delimiter = "\t" if "\t" in text.partition("\n")[0] else ","
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)), None


def _stamp(info) -> date | None:
    """The day a file in the zip was written: the day TikTok exported it. None when it can't be right."""
    try:
        day = date(*info.date_time[:3])
    except (TypeError, ValueError):
        return None
    return min(day, date.today()) if day >= date(2016, 1, 1) else None


def _tables(name, blob, platform, stamp=None):
    """(file name, rows, workbook epoch, export day) for each table in the file."""
    suffix = PurePosixPath(name.lower()).suffix
    if suffix == ".xlsx":
        for rows, epoch in _xlsx(blob):
            yield name, rows, epoch, stamp
    elif suffix in (".csv", ".tsv"):
        rows, epoch = _csv(blob)
        yield name, rows, epoch, stamp
    elif suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            members = [i for i in archive.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")
                       and PurePosixPath(i.filename.lower()).suffix in (".csv", ".tsv", ".xlsx")]
            if platform == "youtube":       # Advanced Mode's export: its daily totals, not its per-video tables
                members = [i for i in members if PurePosixPath(i.filename).name.lower() in ("totals.csv", "chart data.csv")]
            if len(members) > MAX_MEMBERS:
                raise ValueError("The report holds too many files.")
            for info in members:
                yield from _tables(PurePosixPath(info.filename).name, _member(archive, info.filename), platform,
                                   _stamp(info))


# ---------------------------------------------------------------- values

MISSING = ("", "-", "—", "undefined", "null", "n/a")


def _count(raw: str):
    """A whole count, or None for a cell TikTok left without one ("undefined")."""
    raw = raw.strip()
    if raw.lower() in MISSING:
        return None
    if not re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", raw):
        raise ValueError("The report must contain whole numbers.")
    n = int(raw.replace(",", ""))
    if abs(n) > 10**12:
        raise ValueError("The report contains an unsupported number.")
    return n


def _share(raw: str):
    """A share of the audience, 0 to 1 ("0.551" or "55.1%"), or None."""
    raw = raw.strip()
    if raw.lower() in MISSING:
        return None
    try:
        x = float(raw[:-1]) / 100 if raw.endswith("%") else float(raw)
    except ValueError:
        raise ValueError("The report contains a share Clip Radar could not read.") from None
    if not 0 <= x <= 1:
        raise ValueError("The report contains a share Clip Radar could not read.")
    return round(x, 4)


def _full_day(value, epoch):
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    if epoch and value.isascii() and value.isdigit() and 1 <= int(value) <= 100000:
        return epoch + timedelta(days=int(value))
    return None


def _month_day(value):
    for fmt in ("%B %d", "%b %d", "%m/%d"):
        try:
            d = datetime.strptime(f"{value} 2000", f"{fmt} %Y").date()       # 2000: Feb 29 parses
            return d.month, d.day
        except ValueError:
            continue
    return None


def _on_or_before(month: int, day: int, limit: date) -> date:
    """The latest date with this month and day that isn't after limit."""
    for year in range(limit.year, limit.year - 8, -1):
        try:
            candidate = date(year, month, day)
        except ValueError:            # Feb 29 in a year without one
            continue
        if candidate <= limit:
            return candidate
    raise ValueError("The report contains a date Clip Radar could not read.")


def _days(values: list, epoch, anchor, newest_first: bool = False) -> list:
    """Each raw date as a date. Dates without a year run oldest to newest, so they get years from the newest back,
    never after anchor (the last date you entered, or the export day)."""
    parsed = []
    for v in values:
        full = _full_day(v, epoch)
        md = None if full else _month_day(v)
        if full is None and md is None:
            raise ValueError("The report contains a date Clip Radar could not read.")
        parsed.append(full or md)
    if all(isinstance(p, date) for p in parsed):
        out = parsed
    else:
        if not anchor:
            raise ValueError("This report omits the year. Enter the last date shown in the report.")
        out = [None] * len(parsed)
        limit = anchor
        order = range(len(parsed)) if newest_first else range(len(parsed) - 1, -1, -1)
        for i in order:
            p = parsed[i]
            out[i] = p if isinstance(p, date) else _on_or_before(p[0], p[1], limit)
            limit = out[i]
    for d in out:
        if not EARLIEST <= d <= date.today():
            raise ValueError("The report contains a date outside the supported range.")
    return out


# ---------------------------------------------------------------- the layouts

# (kind, columns it must have, columns it may have: {column: field}). Matched in order, by the header's names.
DAILY = {
    "overview": ({"date", "video views"}, {"profile views": "profile_views", "likes": "likes", "comments": "comments",
                                           "shares": "shares"}),
    "viewers": ({"date", "total viewers", "new viewers", "returning viewers"},
                {"total viewers": "viewers", "new viewers": "new_viewers", "returning viewers": "returning_viewers"}),
    "followers": ({"date", "followers"}, {"followers": "followers",
                                          "difference in followers from previous day": "follower_change"}),
}
NAMES = {"overview": "Overview", "viewers": "Viewers", "followers": "Followers", "gender": "Follower gender",
         "territories": "Top territories", "activity": "Follower activity", "content": "Content",
         "youtube": "Daily totals"}
EXPECTED = ("TikTok Studio's Overview (Date, Video Views), Content (Video link, Total views), Viewers (Date, Total "
            "Viewers), Followers (Date, Followers; Gender; Top territories; Date, Hour, Active followers)")


def _layout(header: list, platform: str) -> str:
    h = set(header)
    if platform == "youtube":
        return "youtube" if {"date", "views"} <= h and not {"content", "video title", "video id"} & h else ""
    if {"video link", "total views"} <= h:
        return "content"
    if {"content", "video title", "video id"} & h:
        return ""
    for kind, (must, _) in DAILY.items():
        if must <= h:
            return kind
    if {"gender", "distribution"} <= h:
        return "gender"
    if {"top territories", "distribution"} <= h:
        return "territories"
    if {"date", "hour", "active followers"} <= h:
        return "activity"
    return ""


def _is_live(name: str, header: list) -> bool:
    return bool(re.search(r"(?<![a-z])live(?![a-z])", PurePosixPath(name.lower()).stem)
                or any(re.search(r"(?<![a-z])live(?![a-z])", c) for c in header))


def _body(rows):
    """The rows after the header, without blank ones and a Totals row."""
    out = []
    for row in rows:
        if not any(str(c).strip() for c in row):
            continue
        if str(row[0]).strip().lower() in ("total", "totals"):
            continue
        out.append([str(c).strip() for c in row])
        if len(out) > MAX_ROWS:
            raise ValueError("The report contains too many rows.")
    return out


def _col(header, name):
    return header.index(name) if name in header else None


def _cell(row, i):
    return row[i] if i is not None and i < len(row) else ""


def _daily(kind, header, rows, epoch, anchor, exact):
    """{day: views} and {day: {field: n}} from an Overview, Viewers, Followers or YouTube totals table."""
    date_col = header.index("date")
    if kind == "youtube":
        fields = {}
    else:
        fields = DAILY[kind][1]
    views_col = _col(header, "video views" if kind == "overview" else "views" if kind == "youtube" else "")
    for row in rows:
        if len(row) <= max(date_col, views_col or 0):
            raise ValueError("The report has an incomplete daily row.")
    days = _days([r[date_col] for r in rows], epoch, anchor)
    if exact and days and any(not isinstance(_full_day(r[date_col], epoch), date) for r in rows) \
            and max(days) != anchor:
        raise ValueError("The last date you entered must match the last daily count in the report.")
    views, figures = {}, {}
    for day, row in zip(days, rows):
        key = day.isoformat()
        if key in views or key in figures:
            raise ValueError("The report has more than one row per day. Export daily account totals.")
        if views_col is not None:
            v = _count(row[views_col])
            if v is not None:
                if v < 0:
                    raise ValueError("The report must contain nonnegative whole view counts.")
                views[key] = v
        got = {}
        for column, field in fields.items():
            n = _count(_cell(row, _col(header, column)))
            if n is not None:
                got[field] = n
        if got:
            figures[key] = got
    return views, figures


def _content(header, rows, epoch, anchor):
    """One total per post: [{video_id, url, caption, posted, views, likes, comments, shares}] and the export day."""
    link, title = header.index("video link"), _col(header, "video title")
    time_col, post_col = _col(header, "time"), _col(header, "post time")
    exported = _days([_cell(r, time_col) for r in rows], epoch, anchor, newest_first=True) if time_col is not None \
        else [anchor or date.today()] * len(rows)
    posts = []
    for row, day in zip(rows, exported):
        m = re.search(r"tiktok\.com/@([\w.-]*)/video/(\d{8,25})", _cell(row, link))
        if not m:
            continue
        posted = None
        raw = _cell(row, post_col)
        if raw:
            posted = _days([raw], epoch, day)[0].isoformat()
        figures = {}
        for column, field in (("total views", "views"), ("total likes", "likes"), ("total comments", "comments"),
                              ("total shares", "shares")):
            n = _count(_cell(row, _col(header, column)))
            if n is not None:
                figures[field] = max(0, n)
        posts.append(dict(figures, video_id=m[2], handle=m[1], url=f"https://www.tiktok.com/@{m[1]}/video/{m[2]}",
                          caption=re.sub(r"\s+", " ", _cell(row, title)).strip()[:300], posted=posted,
                          exported=day.isoformat()))
    return posts


def _shares(header, rows, column):
    out = []
    for row in rows:
        name, share = _cell(row, header.index(column)), _share(_cell(row, header.index("distribution")))
        if name and share is not None:
            out.append([name[:40], share])
    return out


def _activity(header, rows, epoch, anchor):
    """{day: [active followers at hour 0 .. 23]} (None for an hour without a figure)."""
    d, h, n = header.index("date"), header.index("hour"), header.index("active followers")
    days = _days([_cell(r, d) for r in rows], epoch, anchor)
    out: dict = {}
    for day, row in zip(days, rows):
        hour = _count(_cell(row, h))
        if hour is None or not 0 <= hour <= 23:
            raise ValueError("The report contains an hour Clip Radar could not read.")
        out.setdefault(day.isoformat(), [None] * 24)[hour] = _count(_cell(row, n))
    return out


def read_reports(name: str, encoded: str, platform: str, end_date: str = "") -> dict:
    """Everything in a Studio download: {"daily": {day: views}, "days": {day: {field: n}}, "posts": [...],
    "audience": {gender, territories, activity}, "found": [kinds read], "skipped": [files not read]}.
    Raises ValueError with a sentence when nothing in it can be read."""
    if len(encoded) > (MAX_FILE + 2) // 3 * 4:
        raise ValueError("Choose a report of 2 MB or smaller.")
    out: dict = {"daily": {}, "days": {}, "posts": [], "audience": {}, "found": [], "skipped": []}
    columns, live = [], []
    try:
        blob = base64.b64decode(encoded, validate=True)
        typed = date.fromisoformat(end_date) if end_date else None
        if len(blob) > MAX_FILE:
            raise ValueError("Choose a report of 2 MB or smaller.")
        for member, rows, epoch, stamp in _tables(name, blob, platform):
            rows = iter(rows)
            header = [str(v).strip().lower() for v in next(rows, [])]
            kind = _layout(header, platform)
            if not kind:
                if platform == "tiktok" and _is_live(member, header):
                    live.append(member)
                else:
                    columns.append((member, header))
                    out["skipped"].append(member)
                continue
            body = _body(rows)
            anchor = typed or stamp
            if kind in DAILY or kind == "youtube":
                views, figures = _daily(kind, header, body, epoch, anchor, typed is not None)
                for day, v in views.items():
                    if day in out["daily"] and out["daily"][day] != v:
                        raise ValueError("The report has more than one row per day. Export daily account totals.")
                    out["daily"][day] = v
                for day, got in figures.items():
                    out["days"].setdefault(day, {}).update(got)
            elif kind == "content":
                # its Time column is the export day, after the last daily date you'd enter for the other reports
                out["posts"] += _content(header, body, epoch, stamp or typed)
            elif kind == "activity":
                out["audience"]["activity"] = _activity(header, body, epoch, anchor)
            else:
                out["audience"][kind] = _shares(header, body, "gender" if kind == "gender" else "top territories")
            out["found"].append(kind)
    except (binascii.Error, UnicodeError, zipfile.BadZipFile, ElementTree.ParseError, csv.Error,
            KeyError, IndexError, OverflowError, RuntimeError, NotImplementedError) as e:
        raise ValueError("Clip Radar could not read that report. Export it again from Studio.") from e
    if out["found"]:
        out["skipped"] += live
        return out
    if live:
        raise ValueError(f"{', '.join(live)} is a TikTok LIVE report. Clip Radar doesn't read LIVE reports: they say "
                         "nothing about your posts' views.")
    if platform == "youtube":
        raise ValueError("Choose a YouTube Studio daily account report with views (columns Date and Views).")
    seen = "; ".join(f"{m}: {', '.join(h[:6]) or 'no columns'}" for m, h in columns[:3])
    raise ValueError(f"Clip Radar doesn't know this report ({seen}). It reads {EXPECTED}.")


def read_report(name: str, encoded: str, platform: str, end_date: str = "") -> dict[str, int]:
    """Daily account views only (6.6.4): {day: views}."""
    got = read_reports(name, encoded, platform, end_date)
    if not got["daily"]:
        raise ValueError("Choose a TikTok Overview or YouTube daily account report with views.")
    return got["daily"]
