"""Read daily account totals from local Studio exports. No network or workbook evaluation."""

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
    return csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), None


def _tables(name, blob, platform):
    suffix = PurePosixPath(name.lower()).suffix
    if suffix == ".xlsx":
        yield from _xlsx(blob)
    elif suffix in (".csv", ".tsv"):
        yield _csv(blob)
    elif suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            wanted = ("overview.xlsx", "overview.csv") if platform == "tiktok" else ("totals.csv", "chart data.csv")
            for base in wanted:
                for member in archive.namelist():
                    if PurePosixPath(member).name.lower() == base:
                        yield from _tables(base, _member(archive, member), platform)


def _day(value, epoch, anchor):
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date(), False
        except ValueError:
            continue
    if epoch and value.isascii() and value.isdigit() and 1 <= int(value) <= 100000:
        return epoch + timedelta(days=int(value)), False
    for fmt in ("%B %d", "%b %d", "%m/%d"):
        try:
            parsed = datetime.strptime(f"{value} 2000", f"{fmt} %Y").date()
        except ValueError:
            continue
        if not anchor:
            raise ValueError("This report omits the year. Enter the last date shown in the report.")
        for year in (anchor.year, anchor.year - 1):
            try:
                candidate = parsed.replace(year=year)
                if candidate <= anchor:
                    return candidate, True
            except ValueError:
                continue
        break
    raise ValueError("The report contains a date Clip Radar could not read.")


def _daily(rows, epoch, anchor, platform):
    rows = iter(rows)
    header = [v.strip().lower() for v in next(rows, [])]
    metric = "video views" if platform == "tiktok" else "views"
    if "date" not in header or metric not in header or {"content", "video title", "video id"}.intersection(header):
        return {}
    date_col, views_col = header.index("date"), header.index(metric)
    daily = {}
    yearless = False
    for n, row in enumerate(rows):
        if n >= MAX_ROWS:
            raise ValueError("The report contains too many rows.")
        if not any(row):
            continue
        if len(row) <= max(date_col, views_col):
            raise ValueError("The report has an incomplete daily row.")
        raw_day, raw_views = row[date_col].strip(), row[views_col].strip()
        if raw_day.lower() in ("total", "totals"):
            continue
        day, omitted_year = _day(raw_day, epoch, anchor)
        yearless |= omitted_year
        if not date(2005, 1, 1) <= day <= date.today():
            raise ValueError("The report contains a date outside the supported range.")
        if not raw_views or raw_views in ("-", "—"):
            continue
        if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", raw_views):
            raise ValueError("The report must contain nonnegative whole view counts.")
        if day.isoformat() in daily:
            raise ValueError("The report has more than one row per day. Export daily account totals.")
        views = int(raw_views.replace(",", ""))
        if views > 10**12:
            raise ValueError("The report contains an unsupported view count.")
        daily[day.isoformat()] = views
    if daily and yearless and max(daily) != anchor.isoformat():
        raise ValueError("The last date you entered must match the last daily count in the report.")
    return daily


def read_report(name: str, encoded: str, platform: str, end_date: str = "") -> dict[str, int]:
    if len(encoded) > (MAX_FILE + 2) // 3 * 4:
        raise ValueError("Choose a report of 2 MB or smaller.")
    try:
        blob = base64.b64decode(encoded, validate=True)
        anchor = date.fromisoformat(end_date) if end_date else None
        if len(blob) > MAX_FILE:
            raise ValueError("Choose a report of 2 MB or smaller.")
        for rows, epoch in _tables(name, blob, platform):
            daily = _daily(rows, epoch, anchor, platform)
            if daily:
                return daily
    except (binascii.Error, UnicodeError, zipfile.BadZipFile, ElementTree.ParseError, csv.Error,
            KeyError, IndexError, OverflowError, RuntimeError, NotImplementedError) as e:
        raise ValueError("Clip Radar could not read that report. Export it again from Studio.") from e
    raise ValueError("Choose a TikTok Overview or YouTube daily account report with views.")
