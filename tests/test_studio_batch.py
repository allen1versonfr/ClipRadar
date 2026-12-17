"""
6.9.0, Phase 4 of docs/plans/clip-intelligence-primary.md: Import a Studio report takes several files at once
(performance.import_studio_reports).

Built from the anonymised TikTok Studio downloads of tests/fixtures/tiktok_reports (as test_studio_phase3.py).

  - the four zips (Overview, Viewers, Followers, Content) in one import give the same result as one at a time:
    Results' account figures, audience, per-post report totals, and the ledger's readings
  - one refused file among good ones is listed with why and doesn't stop the others
  - the same file twice is read and saved once
  - the matcher runs once after the batch, not once per file
  - nothing readable at all is refused with each file's reason

  python tests/test_studio_batch.py
"""

from __future__ import annotations

import base64
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402
import performance  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "tiktok_reports")
EXPORTED = (2026, 12, 16, 23, 24, 0)
failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def text(name):
    return open(os.path.join(FIX, name), "rb").read()


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body in files.items():
            z.writestr(zipfile.ZipInfo(name, EXPORTED), body)
    return base64.b64encode(out.getvalue()).decode()


FILES = [("Overview_2025-12-16_1_miraclips.zip", zipped({"Overview.csv": text("Overview.csv")})),
         ("Content_miraclips.zip", zipped({"Content.csv": text("Content.csv")})),
         ("Viewers_miraclips.zip", zipped({"Viewers.csv": text("Viewers.csv")})),
         ("Followers_miraclips.zip", zipped({n: text(n) for n in ("FollowerHistory.csv", "FollowerGender.csv",
                                                                  "FollowerTopTerritories.csv", "FollowerActivity.csv")}))]
NOW = time.time()


def post(vid, account, title, views):
    return {"platform": "tiktok", "video_id": vid, "url": f"https://www.tiktok.com/@miraclips_77/video/{vid}",
            "account": account, "how": "studio_list", "posted_at": NOW - 40 * 86400, "posted_at_from": "studio",
            "item": "", "snaps": [{"m": "7d", "t": NOW - 33 * 86400, "age_h": 168.0, "views": views, "via": "post"}],
            "state": "done", "next": 0.0, "tries": 0, "confirm": 0, "fails": [], "missed": [],
            "clip": {"streamer": "", "source": "", "key": "", "title": title, "title_from": "", "length": None,
                     "score": None, "feat": {}, "thumb": ""}}


def fresh():
    """A data folder with Results' accounts and two posts, and its ledger running. Returns the folder."""
    ledger.stop(10)
    d = tempfile.mkdtemp(prefix="vc_batch_")
    os.makedirs(os.path.join(d, "projects"))
    json.dump({"version": 1, "enabled": True, "external": {}, "studio_reports": {}, "sites": {},
               "posts": {"tiktok:7600000000000000001": post("7600000000000000001", "tiktok:A",
                                                            "Mira trips over the cable live", 5100),
                         "tiktok:7600000000000000002": post("7600000000000000002", "tiktok:Z", "chat votes", 900)},
               "accounts": {"tiktok:A": {"platform": "tiktok", "name": "miraclips_77", "handles": ["miraclips_77"]},
                            "tiktok:Z": {"platform": "tiktok", "name": "other", "handles": ["other"]}}},
              open(os.path.join(d, "performance.json"), "w", encoding="utf-8"))
    performance.DATA_DIR = d
    performance._path = lambda: os.path.join(d, "performance.json")
    performance.reset_cache()
    ledger.start(data_dir=d, roots=[os.path.join(d, "projects")], first_import=True, wait=20, network=False)
    ledger.flush(30)
    end = time.time() + 30
    while ledger.status()["import"]["state"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.05)
    return d


def state(d):
    """What an import leaves: Results' figures (without when the audience was saved) and the ledger's readings."""
    ledger.flush(30)
    ledger.match_posts(wait=True, timeout=60)
    p = json.load(open(os.path.join(d, "performance.json"), encoding="utf-8"))
    aud = {a: {k: v for k, v in x.items() if k != "at"} for a, x in p["studio_audience"].items()}
    posts = {k: (x.get("reports"), x.get("how"), x["clip"].get("title")) for k, x in p["posts"].items()}
    c = sqlite3.connect(os.path.join(d, "ledger.db"))
    try:
        readings = c.execute("SELECT post_id, milestone, views, kind FROM readings ORDER BY 1, 2").fetchall()
        posts_l = c.execute("SELECT post_id, kind FROM posts ORDER BY 1").fetchall()
    finally:
        c.close()
    return {"reports": p["studio_reports"], "days": p["studio_days"], "audience": aud, "posts": posts,
            "readings": readings, "ledger_posts": posts_l}


matches = []
real_match = ledger.match_posts
ledger.match_posts = lambda *a, **k: matches.append(1) or real_match(*a, **k)

# ---- one at a time
d1 = fresh()
singles = [performance.import_studio_report("tiktok:A", n, enc) for n, enc in FILES]
n_single = len(matches)
one_by_one = state(d1)

# ---- all four at once
d2 = fresh()
matches.clear()
CONTENT2 = zipped({"Content (1).csv": text("Content.csv")})        # another download of the same report
r = performance.import_studio_reports("tiktok:A", [{"name": n, "content": enc} for n, enc in FILES]
                                      + [{"name": "Content (1).zip", "content": CONTENT2}])
check("the matcher runs once after the batch, not once per file with posts", len(matches) == 1
      and [f["posts"] for f in r["files"]].count(4) == 2, (matches, r["files"]))
r["files"] = r["files"][:4]
together = state(d2)
check("four zips in one import: the same result as one at a time", together == one_by_one,
      {k: (together[k] == one_by_one[k]) for k in together})
check("each file listed with what it held", [(f["name"], f["found"]) for f in r["files"]] == [
    ("Overview_2025-12-16_1_miraclips.zip", ["overview"]), ("Content_miraclips.zip", ["content"]),
    ("Viewers_miraclips.zip", ["viewers"]),
    ("Followers_miraclips.zip", ["followers", "gender", "territories", "activity"])], r["files"])
check("... with its days and posts", r["files"][0]["days"] == 365 and r["files"][1]["posts"] == 4
      and r["files"][2]["account_days"] == 365, r["files"])
check("the totals say what was saved: a post both Content files list counts once as added", r["days"] == 365
      and r["posts"] == 4 and (r["matched"], r["added"], r["other"]) == (1, 2, 1) and sorted(r["found"]) == sorted(["overview", "content", "viewers", "followers", "gender",
                                                     "territories", "activity"]), r)

# ---- one refused file among good ones; the same file twice
d3 = fresh()
matches.clear()
notes = base64.b64encode(b"Remember to post at 6\n").decode()
r = performance.import_studio_reports("tiktok:A", [{"name": FILES[0][0], "content": FILES[0][1]},
                                                   {"name": "notes.txt", "content": notes},
                                                   {"name": "Overview copy.zip", "content": FILES[0][1]},
                                                   {"name": FILES[1][0], "content": FILES[1][1]}])
bad = r["files"][1]
check("a file Clip Radar refuses is listed with why", bad["name"] == "notes.txt" and "doesn't know this report" in
      bad["error"] and not bad["found"], bad)
check("... and doesn't stop the others", r["days"] == 365 and r["posts"] == 4, r)
check("the same file twice is read once, and says which it repeats", r["files"][2]["same_as"] == FILES[0][0]
      and not r["files"][2]["found"], r["files"][2])
p = json.load(open(os.path.join(d3, "performance.json"), encoding="utf-8"))
check("... and saved once", len(p["studio_reports"]["tiktok:A"]) == 365
      and list(p["posts"]["tiktok:7600000000000000001"]["reports"]) == ["2026-12-16"], p["studio_reports"].keys())

# ---- nothing readable
try:
    performance.import_studio_reports("tiktok:A", [{"name": "notes.txt", "content": notes},
                                                   {"name": "empty.zip", "content": ""}])
    check("nothing readable is refused with each file's reason", False)
except ValueError as e:
    check("nothing readable is refused with each file's reason", "notes.txt:" in str(e) and "empty.zip:" in str(e), str(e))
try:
    performance.import_studio_reports("tiktok:NOPE", [{"name": FILES[0][0], "content": FILES[0][1]}])
    check("an account Results doesn't have is refused", False)
except ValueError as e:
    check("an account Results doesn't have is refused", "account" in str(e), str(e))

ledger.stop(10)
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
