"""
6.8.0, Phase 3 of docs/plans/clip-intelligence-primary.md: Studio data and YouTube uploads.

Built from anonymised copies of the owner's TikTok Studio downloads (tests/fixtures/tiktok_reports: TikTok's columns
and formats, made-up titles, links, ids and numbers).

  - every TikTok Studio report is recognised by its columns, without picking a type, also several in one zip
    (Followers holds four); the year TikTok leaves out comes from the export day or the date you enter
  - "undefined" cells are left out; a LIVE report is refused by name; an unknown layout is refused naming the columns
  - a Content report's totals are kept on each post as report totals (ledger reading kind report_total), never a
    milestone; it links a post by its video id and re-runs the matcher
  - account and audience figures never enter a post's readings; importing leaves every YouTube post and earlier
    reading in place; forgetting the account removes them
  - the Shorts read leaves Export VOD and Segments uploads alone (no longer retired as "not posted")
  - Upload all to YouTube: segments in order, one failing without stopping the rest, an uploaded one skipped
  - chapters for the full VOD from a Segments edit, and left out with YouTube's reason

  python tests/test_studio_phase3.py
"""

from __future__ import annotations

import base64
import copy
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
DATA = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402
import performance  # noqa: E402
import studio_reports  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "tiktok_reports")
EXPORTED = (2026, 12, 16, 23, 24, 0)          # when the fixtures were "downloaded"
failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def raises(fn, *parts):
    try:
        fn()
    except ValueError as e:
        return all(p in str(e) for p in parts) or str(e)
    return "accepted"


def text(name):
    return open(os.path.join(FIX, name), "rb").read()


def zipped(files, when=EXPORTED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body in files.items():
            z.writestr(zipfile.ZipInfo(name, when), body)
    return base64.b64encode(out.getvalue()).decode()


def b64(blob):
    return base64.b64encode(blob).decode()


OVERVIEW = zipped({"Overview.csv": text("Overview.csv")})
VIEWERS = zipped({"Viewers.csv": text("Viewers.csv")})
FOLLOWERS = zipped({n: text(n) for n in ("FollowerHistory.csv", "FollowerGender.csv", "FollowerTopTerritories.csv",
                                         "FollowerActivity.csv")})
CONTENT = zipped({"Content.csv": text("Content.csv")})

# ---------------------------------------------------------------- reading the reports
r = studio_reports.read_reports("Overview_2025-12-16_1_miraclips.zip", OVERVIEW, "tiktok")
check("Overview: recognised by its columns, a year of days, years from the export day",
      r["found"] == ["overview"] and len(r["daily"]) == 365 and min(r["daily"]) == "2025-12-16"
      and max(r["daily"]) == "2026-12-15", (r["found"], len(r["daily"]), min(r["daily"] or [""])))
last = r["days"]["2026-12-15"]
check("... with profile views, likes, comments and shares as account figures per day",
      set(last) == {"profile_views", "likes", "comments", "shares"}, last)
r = studio_reports.read_reports("Followers_miraclips.zip", FOLLOWERS, "tiktok")
check("Followers: four files in one zip, each recognised", sorted(r["found"]) == ["activity", "followers", "gender",
                                                                                   "territories"], r["found"])
check("... 'undefined' followers are left out, the day's change kept",
      "followers" not in r["days"]["2025-12-16"] and r["days"]["2025-12-16"]["follower_change"] == 0
      and r["days"]["2026-12-15"]["followers"] > 0, r["days"]["2025-12-16"])
check("... gender and territories as shares, activity by hour for the last 7 days",
      r["audience"]["gender"][0] == ["Male", 0.61] and r["audience"]["territories"][0] == ["US", 0.42]
      and sorted(r["audience"]["activity"]) == [f"2026-12-{d:02d}" for d in range(9, 16)]
      and len(r["audience"]["activity"]["2026-12-15"]) == 24, r["audience"]["gender"])
r = studio_reports.read_reports("Viewers_miraclips.zip", VIEWERS, "tiktok")
check("Viewers: total, new and returning viewers per day", r["found"] == ["viewers"]
      and set(r["days"]["2026-12-15"]) == {"viewers", "new_viewers", "returning_viewers"} and not r["daily"])
r = studio_reports.read_reports("Content_miraclips.zip", CONTENT, "tiktok")
p = r["posts"][0]
check("Content: one total per post, with its video id, caption and the day it went up",
      r["found"] == ["content"] and len(r["posts"]) == 4 and p["video_id"] == "7600000000000000001"
      and p["caption"] == "Mira trips over the cable live #miraclips #twitch #fyp" and p["posted"] == "2026-10-03"
      and p["exported"] == "2026-12-16" and isinstance(p["views"], int), p)
plain = b64(text("Overview.csv"))
check("a report outside a zip needs the last date when it omits the year",
      raises(lambda: studio_reports.read_reports("Overview.csv", plain, "tiktok"), "omits the year") is True)
check("... the date you enter gives the years",
      max(studio_reports.read_reports("Overview.csv", plain, "tiktok", "2026-12-15")["daily"]) == "2026-12-15")
check("... and must be the report's last date", raises(
    lambda: studio_reports.read_reports("Overview.csv", plain, "tiktok", "2026-12-14"), "must match") is True)
live = b'"Date","LIVE duration","LIVE views"\n"December 15","3600","120"\n'
check("a LIVE report is refused by name", raises(
    lambda: studio_reports.read_reports("live.zip", zipped({"LIVE.csv": live}), "tiktok"), "LIVE.csv", "LIVE report")
      is True)
both = studio_reports.read_reports("mixed.zip", zipped({"LIVE.csv": live, "Overview.csv": text("Overview.csv")}), "tiktok")
check("... and skipped when it comes with reports Clip Radar reads", both["found"] == ["overview"]
      and both["skipped"] == ["LIVE.csv"], both["skipped"])
check("an unknown layout is refused, naming its columns and the ones Clip Radar reads", raises(
    lambda: studio_reports.read_reports("x.csv", b64(b"Foo,Bar\n1,2\n"), "tiktok"), "foo, bar", "Video link",
    "Date, Video Views") is True)
check("the daily views 6.6.4 reads are unchanged", studio_reports.read_report(
    "Overview.csv", plain, "tiktok", "2026-12-15") == studio_reports.read_reports(
    "Overview.csv", plain, "tiktok", "2026-12-15")["daily"])

# ---------------------------------------------------------------- importing into Results and the ledger
ROOT = os.path.join(DATA, "projects")
wd = os.path.join(ROOT, "runner")
os.makedirs(wd)
json.dump({"source": "https://www.twitch.tv/videos/2900000009", "title": "A stream", "streamer": "runner",
           "started_at": 1_795_000_000.0}, open(os.path.join(wd, "meta.json"), "w", encoding="utf-8"))
json.dump({"v": 1, "video": "sig", "source": "https://www.twitch.tv/videos/2900000009", "title": "t",
           "streamer": "runner", "clips": [], "gems": [], "removed": [], "book": {}},
          open(os.path.join(wd, "project.json"), "w", encoding="utf-8"))
NOW = time.time()


def snap(m, views, t):
    return {"m": m, "t": t, "age_h": 168.0, "views": views, "likes": 3, "comments": 0, "shares": 0, "via": "post"}


def post(platform, vid, account, title, snaps):
    return {"platform": platform, "video_id": vid, "url": f"https://www.tiktok.com/@miraclips_77/video/{vid}"
            if platform == "tiktok" else f"https://www.youtube.com/shorts/{vid}", "account": account, "how": "studio_list",
            "posted_at": NOW - 40 * 86400, "posted_at_from": "studio", "item": "", "snaps": snaps,
            "state": "done", "next": 0.0, "tries": 0, "confirm": 0, "fails": [], "missed": [],
            "clip": {"streamer": "", "source": "", "key": "", "title": title, "title_from": "", "length": None,
                     "score": None, "feat": {}, "thumb": ""}}


POSTS = {
    "tiktok:7600000000000000001": post("tiktok", "7600000000000000001", "tiktok:A", "Mira trips over the cable live",
                                       [snap("7d", 5100, NOW - 33 * 86400)]),
    "tiktok:7600000000000000002": post("tiktok", "7600000000000000002", "tiktok:Z", "chat votes on pizza",
                                       [snap("7d", 900, NOW - 33 * 86400)]),
    "youtube:yyyyyyyyyy1": post("youtube", "yyyyyyyyyy1", "youtube:B", "A Short", [snap("1d", 40, NOW - 39 * 86400),
                                                                                   snap("7d", 300, NOW - 33 * 86400)]),
}
json.dump({"version": 1, "enabled": True, "posts": POSTS, "sites": {}, "external": {}, "studio_reports": {},
           "accounts": {"tiktok:A": {"platform": "tiktok", "name": "miraclips_77", "handles": ["miraclips_77"]},
                        "tiktok:Z": {"platform": "tiktok", "name": "other", "handles": ["other"]},
                        "youtube:B": {"platform": "youtube", "name": "Mira", "handles": []}}},
          open(os.path.join(DATA, "performance.json"), "w", encoding="utf-8"))
performance.reset_cache()
ledger.start(data_dir=DATA, roots=[ROOT], first_import=True, wait=20, network=False)
ledger.flush(30)
end = time.time() + 30
while ledger.status()["import"]["state"] not in ("done", "failed") and time.time() < end:
    time.sleep(0.05)


def rows(q, *args):
    c = sqlite3.connect(os.path.join(DATA, "ledger.db"))
    try:
        return c.execute(q, args).fetchall()
    finally:
        c.close()


before_readings = rows("SELECT post_id, milestone, t, views, kind FROM readings ORDER BY 1, 2")
before_yt = copy.deepcopy(performance._load()["posts"]["youtube:yyyyyyyyyy1"])
results = [performance.import_studio_report("tiktok:A", n, enc) for n, enc in (
    ("Overview_2025-12-16_1_miraclips.zip", OVERVIEW), ("Viewers_miraclips.zip", VIEWERS),
    ("Followers_miraclips.zip", FOLLOWERS), ("Content_miraclips.zip", CONTENT))]
ledger.flush(30)
ledger.match_posts(wait=True, timeout=60)
check("each download imports without picking a type", [x["found"] for x in results] == [
    ["overview"], ["viewers"], ["followers", "gender", "territories", "activity"], ["content"]], results)
c = results[3]
check("Content: a post linked by its video id, two added, one on another account left alone",
      (c["matched"], c["added"], c["other"], c["exported"]) == (1, 2, 1, "2026-12-16"), c)
d = performance._load()
p1 = d["posts"]["tiktok:7600000000000000001"]
check("... its total kept as a report total, never as a milestone reading",
      p1["snaps"] == POSTS["tiktok:7600000000000000001"]["snaps"] and list(p1["reports"]) == ["2026-12-16"]
      and p1["reports"]["2026-12-16"]["views"] == 7486, p1.get("reports"))
check("... so the post's week of views is what it was", performance.v7(p1) == 5100)
check("... the other account's post has no report", "reports" not in d["posts"]["tiktok:7600000000000000002"])
added = d["posts"]["tiktok:7600000000000000003"]
check("... a post Results didn't have is added from the report", added["how"] == "studio_report"
      and added["clip"]["title"].startswith("the speedrun ends") and added["snaps"] == [], added)
check("account and audience figures never enter a post's readings", all(
    not ({"profile_views", "viewers", "followers", "gender"} & set(s)) for pst in d["posts"].values()
    for s in pst.get("snaps") or []) and set(d["studio_days"]) == {"tiktok:A"} and set(d["studio_audience"]) == {"tiktok:A"})
check("... they're kept per account and day", d["studio_days"]["tiktok:A"]["2026-12-15"].keys() >= {
    "profile_views", "viewers", "followers"} and len(d["studio_reports"]["tiktok:A"]) == 365)
check("importing leaves every YouTube post as it was", d["posts"]["youtube:yyyyyyyyyy1"] == before_yt)
after = rows("SELECT post_id, milestone, t, views, kind FROM readings ORDER BY 1, 2")
check("... and every earlier reading in the ledger", set(before_readings) <= set(after) and before_readings,
      set(before_readings) - set(after))
rep = rows("SELECT milestone, views, kind FROM readings WHERE post_id='tiktok:7600000000000000001' AND kind<>'milestone'")
check("the ledger keeps the Content total as a report_total reading", rep == [("report:2026-12-16", 7486.0, "report_total")],
      rep)
check("... and no reading at all for account or audience figures", {k for (k,) in rows("SELECT DISTINCT kind FROM readings")}
      <= {"milestone", "late_total", "old_total", "report_total"} and rows(
    "SELECT count(*) FROM readings WHERE milestone LIKE 'report:%' AND kind<>'report_total'") == [(0,)])
check("importing a Content report re-runs the matcher: the added post gets its streamer",
      rows("SELECT target, state FROM matches WHERE post_id='tiktok:7600000000000000003' AND level='streamer'")
      == [("runner", "linked")], rows("SELECT * FROM matches WHERE post_id='tiktok:7600000000000000003'"))
again = performance.import_studio_report("tiktok:A", "Content_miraclips.zip", CONTENT)
check("importing the same report again adds nothing", again["added"] == 0 and again["matched"] == 3
      and list(performance._load()["posts"]["tiktok:7600000000000000001"]["reports"]) == ["2026-12-16"], again)
res = performance.results([], account="tiktok:A")
fig = res["studio_figures"][0]
check("Results: the last 30 days of the reports, followers and the audience",
      fig["account"] == "tiktok:A" and fig["through"] == "2026-12-15" and fig["figures"]["followers"] > 0
      and "viewers_a_day" in fig["figures"] and fig["audience"]["gender"][0][0] == "Male"
      and fig["audience"]["busiest_hour"] is not None and fig["content"] == {"exported": "2026-12-16", "posts": 3}, fig)
row1 = next(x for x in res["items"] if x["key"] == "tiktok:7600000000000000001")
check("... and each post's report total", row1["report"] == {"day": "2026-12-16", "views": 7486, "likes": 245,
                                                             "comments": 5, "shares": 1}, row1.get("report"))
performance.forget("tiktok:A")
d = performance._load()
check("forgetting the account removes its report figures", "tiktok:A" not in d["studio_days"]
      and "tiktok:A" not in d["studio_audience"] and "tiktok:A" not in d["studio_reports"])
ledger.stop(10)

# ---------------------------------------------------------------- Shorts read leaves long-form uploads alone
vod = {"id": "vod-x", "result_kind": "vod", "title": "Full stream", "yt": {"at": NOW - 5 * 86400},
       "posts": {"youtube": {"state": "needed", "why": "by_hand", "at": NOW - 5 * 86400}}}
performance.from_studio("youtube", [{"id": "shortaaaaaa", "url": "https://www.youtube.com/shorts/shortaaaaaa",
                                     "caption": "Full stream", "at": NOW - 86400}], items=[vod], now=NOW)
check("Find Shorts links leaves an Export VOD upload waiting (it used to retire it after 3 days)",
      vod["posts"]["youtube"]["state"] == "needed" and "candidates" not in vod["posts"]["youtube"], vod["posts"])

# ---------------------------------------------------------------- Upload all to YouTube
import engine  # noqa: E402
import segments  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402


class S:
    projects: dict = {}
    jobs: dict = {}

    @staticmethod
    def new_job(kind):
        job = {"id": f"j{len(S.jobs)}", "kind": kind, "status": "running", "step": "", "cancel": False}
        S.jobs[job["id"]] = job
        return job

    @staticmethod
    def run_job(job, fn):
        try:
            job["result"], job["status"] = fn(), "done"
        except Exception as e:      # noqa: BLE001
            job["error"], job["status"] = str(e), "error"

    @staticmethod
    def job_check(job):
        def c():
            if job["cancel"]:
                raise engine.Cancelled()
        return c

    @staticmethod
    def job_step(job):
        return lambda t: job.update(step=t)

    @staticmethod
    def save_queue_soon():
        pass


out = os.path.join(DATA, "segs")
os.makedirs(out)
files = []
for i, n in enumerate(("Intro", "Plays League", "Late night", "Ending")):
    path = os.path.join(out, f"{n}.mp4")
    open(path, "wb").write(b"x")
    files.append({"path": path, "name": f"{n}.mp4", "length": 60.0 + i})
segments._edits = [{"id": "e1", "pid": "p1", "name": "Highlights", "video": "", "segments": [],
                    "last_export": {"files": files, "mode": "each", "at": NOW}}]
done = performance.external_item(files[2]["path"], "segment", "Late night")
done["yt"] = {"at": NOW - 60, "auto": "published"}
sent = []


def fake_upload(path, title, desc, url, step, check_, opts=None):
    sent.append((os.path.basename(path), title, opts.get("require_english")))
    if title == "Plays League":
        raise studio_auto.StudioError("details", "YouTube Studio didn't take the title.")
    return {"published": False, "left": "Press Publish in YouTube Studio.", "url": ""}


studio_auto.available = lambda: True
youtube_auto.upload_youtube = fake_upload
got = segments.upload_all(S, "e1", {"items": [{"file": files[0]["path"], "title": "The intro"}]})
job = S.jobs[got["job"]]
states = [(os.path.basename(x["path"]), x["state"]) for x in segments._upload_all["e1"]["files"]]
check("Upload all: the segments go up in order, each one once", [x[0] for x in sent] == [
    "Intro.mp4", "Plays League.mp4", "Ending.mp4"], sent)
check("... with the title from its box, else its name", sent[0][1] == "The intro" and sent[2][1] == "Ending"
      and all(x[2] for x in sent))
check("... one failing doesn't stop the rest, and says why", states == [
    ("Intro.mp4", "ready"), ("Plays League.mp4", "failed"), ("Late night.mp4", "skipped"), ("Ending.mp4", "ready")]
      and "didn't take the title" in segments._upload_all["e1"]["files"][1]["error"], states)
check("... an uploaded one is skipped", job["status"] == "done" and job["result"]["skipped"] == 1
      and job["result"]["failed"] == 1, job)
view = segments.youtube_states()
check("... each upload kept for Results, waiting for its link", view[os.path.abspath(files[0]["path"])]["auto"] == "ready"
      and view[os.path.abspath(files[1]["path"])]["auto"] == "failed")
seg_item = next(x for x in performance.external_items() if x["path"] == os.path.abspath(files[3]["path"]))
check("... with its file's length, for Find YT video links", seg_item["end"] == 63.0, seg_item.get("end"))
sent.clear()
youtube_auto.upload_youtube = lambda path, title, *a, **k: sent.append(os.path.basename(path)) or {"published": True}
segments.upload_all(S, "e1", {})
check("pressed again, only the one that failed goes up", sent == ["Plays League.mp4"], sent)
try:
    segments.upload_all(S, "e1", {})
    said = "accepted"
except RuntimeError as e:
    said = str(e)
check("... and with every segment up, it says so", "in YouTube Studio already" in said, said)

# ---------------------------------------------------------------- chapters
import vodexport  # noqa: E402

pr = {"video": os.path.join(DATA, "stream.mp4"), "info": {"duration": 6000.0}}


def edit(*segs, name="Highlights"):
    return {"id": "c1", "pid": "pX", "name": name, "video": pr["video"], "updated": NOW,
            "segments": [{"id": f"s{i}", "name": n, "start": a, "end": a + 60, "on": True} for i, (a, n) in enumerate(segs)]}


segments._edits = [edit((5.0, "Intro"), (2530.0, "Plays League {date}"), (4000.0, "Late night"))]
ch = vodexport.chapters(pr)
check("chapters from the segments' starts and names, the first at 0:00", ch == {
    "edit": "Highlights", "text": "0:00 Intro\n42:10 Plays League\n1:06:40 Late night", "why": ""}, ch)
segments._edits = [edit((300.0, "Plays League"), (2530.0, "Late night"))]
check("... a first segment later on gets 'Stream starts' at 0:00",
      vodexport.chapters(pr)["text"] == "0:00 Stream starts\n5:00 Plays League\n42:10 Late night")
segments._edits = [edit((0.0, "Intro"), (200.0, "Talk"))]
check("... fewer than three: no chapters, and why", vodexport.chapters(pr)["text"] == ""
      and "at least 3" in vodexport.chapters(pr)["why"])
segments._edits = [edit((0.0, "Intro"), (200.0, "Talk"), (205.0, "Game"))]
check("... two starting under 10 s apart: no chapters, and why", "10 seconds" in vodexport.chapters(pr)["why"]
      and "Talk" in vodexport.chapters(pr)["why"])
segments._edits = [edit((0.0, "Intro"), (200.0, "Talk"), (5995.0, "Outro"))]
check("... one starting in the last 10 s: no chapters", "before the end" in vodexport.chapters(pr)["why"])
segments._edits = []
check("... none without an edit of this video", vodexport.chapters(pr) is None)

print("PASSED" if not failures else f"FAILED: {len(failures)}: " + "; ".join(failures))
sys.exit(1 if failures else 0)
