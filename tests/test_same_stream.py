"""
A stream is one stream (6.52.0): the VOD or recording and its Export VOD share their review, and what you did to a stream
is still there in the morning.

- an export is recognised by what it was made from, or by its name and length; Home lists the stream once
- opening the export brings the review done on the original, and the other way round; clips already rendered stay so
- a video open in Review stays listed there; an overnight stream's moments stay after it ends, and after a restart
- a moment's content flags, what you decided about them and its mutes move to the saved stream with it
- a clip nothing was heard of yet doesn't say "Nothing flagged"
- segments.json has a backup

  python tests/test_same_stream.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = WORK = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import checkflow  # noqa: E402
import engine  # noqa: E402
import live  # noqa: E402
import live_glue  # noqa: E402
import livemoments  # noqa: E402
import samestream  # noqa: E402
import segments  # noqa: E402
import server  # noqa: E402
import storage  # noqa: E402
import vodexport  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---- which videos are one stream
metas = {
    "w/vod_1": {"title": "Big stream 11/30/2026", "duration": 3600.0, "source": "https://www.twitch.tv/videos/1"},
    "w/old": {"title": "Big stream 11302026 (full VOD)", "duration": 3601.0, "local": True, "source": "e/Big stream 11302026 (full VOD).mp4"},
    "w/old2": {"title": "x", "duration": 3600.4, "local": True, "source": "e/Big stream 11302026 (full VOD) (2).mp4"},
    "w/short": {"title": "x", "duration": 900.0, "local": True, "source": "e/Big stream 11302026 (full VOD) (3).mp4"},
    "w/trim": {"title": "x", "duration": 3600.0, "local": True, "source": "e/Big stream 11302026 (full VOD) (trimmed).mp4"},
    "w/new": {"title": "Renamed", "duration": 3600.0, "local": True, "source": "e/Renamed.mp4", "cleaned_from": "elsewhere/vod_1"},
}
got = samestream.origins(metas)
check("an export made before 6.52.0 is its VOD's stream, by its name and length", got["w/old"] == got["w/old2"] == "w/vod_1", got)
check("a new one by what it was made from, also after the Projects folder moved", got["w/new"] == "w/vod_1", got)
check("another length is another video", got["w/short"] == "w/short" and got["w/trim"] == "w/trim", got)

# ---- a real video and its export
VIDS = tempfile.mkdtemp(prefix="vc_test_")
video = os.path.join(VIDS, "Night stream.mp4")
subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:r=10:d=90", "-f", "lavfi", "-i",
                "sine=d=90", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", video], check=True)


def open_(path):
    job = server.new_job("analyze")
    job["body"] = {"source": path, "events": False, "screen_chat": False, "count": 3}
    job["result"] = server.do_analyze(job, job["body"])
    job["status"], job["ended"] = "done", time.time()
    server.flush_saves()
    return job["result"]["pid"], job


pid, job = open_(video)
pr = server.projects[pid]
if not pr["clips"]:
    pr["clips"] = server.clip_dicts(pid, [server.analysis.Clip(1, 10.0, 25.0, 15.0, 1.0, "by hand")])
check("a clip nothing was heard of isn't called clean", all(d.get("safety") is None for d in pr["clips"] if not d["listened"]),
      [d.get("safety") for d in pr["clips"]])
d0 = pr["clips"][0]
d0.update(state="kept", title="My title", userTitle=True)
server.queue.append({"id": "q1", "pid": pid, "clip_id": d0["id"], "status": "done", "workdir": pr["workdir"], "path": "x.mp4"})
server.save_project(pid)

one, two = {"status": "running"}, {"status": "running"}
names = [vodexport.output_name(pr, VIDS, one), vodexport.output_name(dict(pr, video="other.mp4"), VIDS, two)]
check("two exports at once of streams with one title get a name each (6.64.0)", names[0] != names[1], names)
one["status"] = two["status"] = "done"
export = os.path.join(VIDS, vodexport.output_name(pr, VIDS))
shutil.copy2(video, export)
with open(export, "ab") as f:
    f.write(b"\0" * 64)            # another file, as an export is
ewd = engine.local_workdir(WORK, export)
pr["vod_flags"] = {"flags": [{"start": 5.0, "end": 5.4}, {"start": 50.0, "end": 50.5}], "at": 1, "rules": "r", "model": "", "language": ""}
engine._save_meta(pr["workdir"], started_at=time.mktime((2026, 12, 14, 20, 0, 0, 0, 0, -1)))
vodexport.carry(pr, ewd, export, 90.0, [(4.9, 5.5)], False)
fl = vodexport.load_flags({"workdir": ewd, "video": export})
check("the export has the flagged words still said in it", fl and [f["start"] for f in fl["flags"]] == [50.0], fl)
rows = storage.recent_projects(WORK)
check("Home lists the stream once, with its review", len(rows) == 1 and rows[0]["review"]["kept"] == 1, rows)

time.sleep(0.05)
epid, ejob = open_(export)
epr = server.projects[epid]
e0 = next((d for d in epr["clips"] if d["id"] == d0["id"]), {})
check("the export opens with what you did to the original", epid != pid and e0.get("state") == "kept" and e0.get("title") == "My title",
      [(d["id"], d.get("state"), d["title"]) for d in epr["clips"]])
check("its rendered clip counts as rendered there", server.queue[-1]["pid"] == epid, server.queue)
rows = [x for x in live_glue.sources_view()["items"] if x["type"] == "vod"]
check("Review lists the stream once: the one opened last", [x["pid"] for x in rows] == [epid], rows)

e0.update(state="skipped")
time.sleep(0.05)
server.save_project(epid)
time.sleep(0.05)
open_(video)
check("and back: the original has what you did on the export", server.projects[pid]["clips"][0]["state"] == "skipped",
      server.projects[pid]["clips"][0]["state"])
storage.hide_recent(WORK, video)
check("Remove on Home takes the whole stream off, not only one of its videos", storage.recent_projects(WORK) == [], storage.recent_projects(WORK))

# both were opened before this version: the export's untouched review is newer than the one you worked in
a, b = os.path.join(WORK, "vod_a"), os.path.join(WORK, "vod_b")
for wd, state in ((a, "kept"), (b, "todo")):
    os.makedirs(wd)
    with open(os.path.join(wd, "project.json"), "w", encoding="utf-8") as f:
        json.dump({"v": samestream.persist.PROJECT_V, "video": 1, "clips": [{"id": 1, "state": state}]}, f)
os.utime(os.path.join(a, "project.json"), (1e9, 1e9))
check("a review you worked in isn't replaced by a newer one with nothing done", samestream.take_review(a, [b], 1) == ""
      and samestream.take_review(b, [a], 1) == a)
shutil.rmtree(a)
shutil.rmtree(b)

# ---- what it's called on YouTube
check("the export's YouTube title is the stream's, with the day it was", vodexport.yt_text(server.projects[epid])["title"] == "Night stream 12/14/2026",
      vodexport.yt_text(server.projects[epid]))
check("and no path of this PC in its description", tempfile.gettempdir()[:8] not in vodexport.yt_text(server.projects[epid])["description"],
      vodexport.yt_text(server.projects[epid]))
_e = segments.add(server, epid, 10, 30, "Lunch")
check("a new edit's segments get the stream's date", segments.dated("Lunch", segments._date_of(_e, server.projects[epid]), _e["add_date"])
      == "Lunch 12\u221514\u22152026", _e)
check("a learned name doesn't keep the date of the stream it was typed on", segments.undated("Lunch 12/01/26") == "Lunch")

# ---- still there in the morning
for j in server.jobs.values():
    j["ended"] = j["started"] = time.time() - 9 * 3600
server.new_job("other")            # old jobs are forgotten when a new one starts
rows = [x for x in live_glue.sources_view()["items"] if x["type"] == "vod"]
check("a video opened last evening is still in Review, not on Home's Running now", [x["pid"] for x in rows] == [pid]
      and rows[0]["hidden"] is True, rows)

with patch.object(live.LiveSession, "start"):
    s = live_glue.start_live_session("twitch.tv/vodtester", {"save_vod": False, "emotes": False, "events": False})
s.started = time.time() - 9 * 3600                 # an overnight stream
mv = os.path.join(s.moment_dir, "moment_0001.mp4")
shutil.copy2(video, mv)
server.projects["mom1"] = {"video": mv, "chat": [], "title": "m", "workdir": s.dir, "info": engine.probe(mv), "live": s.id,
                           "clips": [{"id": 1, "moment": 1, "state": "kept", "title": "Kept at night", "start": 1.0, "end": 9.0}]}
s.moments.append("mom1")
s._set_status("ended")
s._finished = True
s._tell_end()


def lives():
    return [x["id"] for x in live_glue.sources_view()["items"] if x["type"] == "live"]


check("an overnight stream's moments stay in Review when it ends", lives() == [s.id], lives())
clip = server.projects["mom1"]["clips"][0]
clip["state"] = "skipped"
time.sleep(0.05)
server.save_project("mom1")
server.live_sessions.clear()
server.projects.pop("mom1")
with patch.object(live.LiveSession, "start", side_effect=AssertionError("it recorded again")):
    live_glue.restore_ended()
back = server.live_sessions.get(s.id)
check("and after a restart, as you left them, with nothing recording", back is not None and back.status == "ended" and lives() == [s.id]
      and server.projects["mom1"]["clips"][0]["state"] == "skipped" and back.title == s.title, back and back.public())
server.projects[pid]["live_dir"] = samestream.norm(s.dir)
check("not listed twice once its recording is open", lives() == [])
back.ended_at -= 4 * 86400
server.projects[pid]["live_dir"] = ""
check("a stream that ended days ago leaves the list", lives() == [])

# ---- a live moment's flags in the saved stream
m = {"id": 1, "moment": 1, "start": 2.0, "end": 12.0, "peak": 5.0, "orig": [2.0, 12.0], "abs_start": 102.0, "at": 105.0, "state": "kept",
     "title": "t", "listened": True, "words": [{"start": 4.0, "end": 4.4, "word": "fuck"}, {"start": 8.0, "end": 8.4, "word": "shit"}]}
checkflow.check(m)
flags = [f for f in m["safety"]["flags"] if f["source"] == "speech"]
cfg = checkflow.safety.load_config()
checkflow.apply_fix(m, flags[0]["fp"], "mute", cfg)
checkflow.act(m, "dismiss", {"fp": flags[1]["fp"]}, cfg)
v = livemoments.to_vod([m], 3600)[0]
checkflow.check(v)
got = [(f["status"], f["start"]) for f in v["safety"]["flags"] if f["source"] == "speech"]
check("its flags are there, still muted and dismissed", [x[0] for x in got] == ["corrected", "dismissed"], got)
check("the mute is where the word is in the stream", v["check"]["fixes"][0]["span"] == [round(104.0 - checkflow.safety.PAD, 2), round(104.4 + checkflow.safety.PAD, 2)] and v["words"][0]["start"] == 104.0, v["check"])

# ---- segments.json
segments._edits = [{"id": "a", "name": "one", "segments": []}]
segments._save()
with open(segments._file(), "w", encoding="utf-8") as f:
    f.write("{half")
segments._edits = None
check("a segments file that can't be read isn't taken as no segments", [e["id"] for e in segments._load()] == ["a"], segments._load())

print("FAILED: " + "; ".join(failures) if failures else "All good.")
sys.exit(1 if failures else 0)
