import base64
import io
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from studio_reports import read_report  # noqa: E402


def zip_bytes(files, when=(2026, 1, 5, 9, 0, 0)):
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        for name, body in files.items():
            z.writestr(ZipInfo(name, when), body)       # the day it was exported: dates without a year end there
    return out.getvalue()


def encoded(blob):
    return base64.b64encode(blob).decode()


yt = zip_bytes({"Chart data.csv": "Date,Content,Views\n2026-12-12,abc,42\n",
                "Totals.csv": "Date,Views\n2026-12-12,23000\n2026-12-13,0\n"})
assert read_report("youtube.zip", encoded(yt), "youtube") == {"2026-12-12": 23000, "2026-12-13": 0}
xlsx = zip_bytes({
    "xl/workbook.xml": "<workbook/>",
    "xl/worksheets/sheet1.xml": '<worksheet><sheetData>'
    '<row><c r="A1" t="str"><v>Date</v></c><c r="B1" t="str"><v>Video Views</v></c></row>'
    '<row><c r="A2" t="str"><v>December 31</v></c><c r="B2"><v>23000</v></c></row>'
    '<row><c r="A3" t="str"><v>January 1</v></c><c r="B3"><v>4</v></c></row>'
    '</sheetData></worksheet>',
})
tiktok = encoded(zip_bytes({"Overview.xlsx": xlsx}))
assert read_report("tiktok.zip", tiktok, "tiktok", "2026-01-01") == {"2025-12-31": 23000, "2026-01-01": 4}
# 6.8.0: a zipped report without a year takes it from the day its file was written (the export day)
assert read_report("tiktok.zip", tiktok, "tiktok") == {"2025-12-31": 23000, "2026-01-01": 4}
loose = encoded(b"Date,Video Views\nDecember 31,23000\nJanuary 1,4\n")
for name, blob, platform, message in (
    ("overview.csv", loose, "tiktok", "omits the year"),
    ("yt.csv", encoded(b"Date,Views\n2026-01-01,1\n2026-01-01,2"), "youtube", "one row per day"),
    ("yt.csv", encoded(b"Date,Content,Views\n2026-01-01,x,5"), "youtube", "account report"),
):
    try:
        read_report(name, blob, platform)
    except ValueError as e:
        assert message in str(e), e
    else:
        raise AssertionError("Invalid report accepted")
print("Studio report format checks passed")
