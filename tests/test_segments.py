"""
Segments (segments.py): what a segment keeps once stretches are cut out of it, a segment checked as the screen
sent it, edits kept on disk, a save that would overwrite a newer edit refused, a caption line typed by hand as
timed words, and, where FFmpeg is installed: segments of one video exported in their own order as one file,
the cut stretch left out, a segment turned down, the 30-minute limit, and edited captions in the subtitle file.

  python tests/test_segments.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import engine  # noqa: E402
import exports  # noqa: E402
import locations  # noqa: E402
import paths  # noqa: E402
import segments  # noqa: E402

import vodexport as _vx  # noqa: E402
_vx._can_recognise = lambda: False      # no real Shazam in tests (the claim check is tested with a made-up one)
import server  # noqa: E402
import listening  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---- 6.75.0: chapters for an exported segment
import ytclips as _yc  # noqa: E402


def _clip(t, title, state="todo", score=1.0):
    return {"start": t, "peak": t + 5, "end": t + 20, "title": title, "state": state, "score": score}


def _chap(clips, seg, parts=None, **meta):
    wd = tempfile.mkdtemp(prefix="vc_test_")
    found = meta.pop("found", [])
    engine._save_meta(wd, **meta)
    return segments.chapters({"workdir": wd, "clips": clips, "duration": 4000, "vod_found": {"parts": found}}, seg, parts)


_sg = {"name": "Late game 12/14/25", "start": 1000, "end": 2000, "cuts": [[1100, 1300]]}
_r = _chap([_clip(1050, "Before :KEKW: <it>"), _clip(1150, "Cut out", "kept"), _clip(1400, "Kept one", "kept"), _clip(1430, "Too close", score=9),
            _clip(1600, "Turned down", "skipped"), _clip(1700, "Found"), _clip(2100, "After it")], _sg)
check("chapters: times in the segment with its cut taken out, emotes left out, skipped and cut moments too",
      _r == {"text": "0:00 Late game\n0:50 Before it\n3:20 Kept one\n8:20 Found", "why": ""}, _r)
_r = _chap([_clip(1400, "A"), _clip(1600, "B")], _sg, [[1395, 1700]])
check("the stretches the file was made from are what counts, and one in the first 10 seconds opens it at 0:00",
      _r["text"] == "" and "at least 3 chapters, and this segment gives 2" in _r["why"], _r)
_r = _chap([_clip(i * 70, f"M{i}", "kept" if i == 29 else "todo", i) for i in range(1, 30)], {"name": "x", "start": 0, "end": 2200})
_rows = [x.split(" ", 1) for x in _r["text"].split("\n")]
check("12 at most, the kept one in though others fill them, opening with Stream starts at the stream's start",
      len(_rows) == 12 and _rows[0] == ["0:00", "Stream starts"] and _rows[-1][1] == "M29", _r)
check("YouTube takes them as they are", _yc.check_chapters(_r["text"], 2200)["count"] == 12)
_at = [sum(int(x) * 60 ** k for k, x in enumerate(reversed(t.split(":")))) for t, _ in _rows]
check("a minute or more apart", all(b - a >= 60 for a, b in zip(_at, _at[1:])), _at)
_games = [{"start": 0, "game": "Just Chatting"}, {"start": 1200, "game": "Rust"}, {"start": 1700, "game": "Just Chatting"},
          {"start": 1730, "game": "Rust"}, {"start": 1800, "game": "Fortnite"}]
_r = _chap([], _sg, games=_games)
check("game changes: one in a cut is where the cut was, one under a minute is passed over",
      _r["text"] == "0:00 Late game\n1:40 Plays Rust\n10:00 Plays Fortnite", _r)
_r = _chap([], {"name": "x", "start": 100, "end": 1000}, found=[
    {"start": 0, "end": 400, "kind": "talk", "name": "Ann talks about lunch"}, {"start": 400, "end": 700, "kind": "react", "name": "Ann reacts to a video"},
    {"start": 700, "end": 1000, "kind": "game", "name": "Ann plays Minecraft"}])
check("and activity changes from Suggest segments", _r["text"] == "0:00 x\n5:00 Reacts to a video\n10:00 Plays Minecraft", _r)
_wd = tempfile.mkdtemp(prefix="vc_test_")
with open(os.path.join(_wd, "project.json"), "w", encoding="utf-8") as f:
    json.dump({"clips": [_clip(100, "Saved", "kept")], "gems": []}, f)
check("a video opened only for its edit: its saved moments", [c["title"] for c in segments._stream_clips({"workdir": _wd, "clips": [], "light": True})] == ["Saved"])

# ---- what a segment keeps
s = {"start": 0.0, "end": 60.0, "cuts": [[40, 50], [10, 20]]}
check("cuts are left out, in order", segments.kept(s) == [(0.0, 10.0), (20.0, 40.0), (50.0, 60.0)], segments.kept(s))
check("overlapping cuts count once", segments.kept({"start": 0, "end": 60, "cuts": [[10, 30], [20, 40]]}) == [(0, 10), (40, 60)])
check("a sliver a cut leaves isn't kept", segments.kept({"start": 0, "end": 60, "cuts": [[0.2, 60]]}) == [])
check("the length is what's kept", segments.seg_len(s) == 40.0)

# ---- 5.31.0: each stream or VOD's segments in a folder of their own
check("the stream folder is named after the stream", segments.stream_folder({"title": "Late night ranked", "video": "/v/x.mp4"}) == "Late night ranked")
check("a video without a title: its file's name, without .mp4",
      segments.stream_folder({"title": "x 11-21.mp4", "video": "/v/x 11-21.mp4"}) == "x 11-21")
check("characters Windows refuses are left out of the folder's name",
      segments.stream_folder({"title": 'a: b / c?', "video": "/v/x.mp4"}) == "a b c")
check("nothing to go on: Stream", segments.stream_folder({}) == "Stream")

# ---- a segment as the screen sent it
c = segments.clean_segment({"start": -5, "end": 999, "cuts": [[50, 2000], ["x"], [3, 3.05]], "gain_db": 40, "name": "  a \n b ",
                            "lines": [{"start": 1, "end": 2, "text": " hi  there "}, {"start": 500, "end": 600, "text": "late"}]}, 120)
check("times kept inside the video", c and c["start"] == 0 and c["end"] == 120, c)
check("cuts kept inside the segment, junk dropped", c and c["cuts"] == [[50.0, 120.0]], c)
check("volume kept to what the renderer takes", c and c["gain_db"] == 12.0, c)
check("names and lines tidied, lines outside dropped", c and c["name"] == "a b" and c["lines"] == [{"start": 1.0, "end": 2.0, "text": "hi there"}], c)
check("lines not edited stay None (captions from what was heard)", segments.clean_segment({"start": 0, "end": 5}, 10)["lines"] is None)
check("too short is nothing", segments.clean_segment({"start": 3, "end": 3.2}, 10) is None)

# ---- a caption line typed by hand as timed words
ws = segments.line_words({"start": 10.0, "end": 12.0, "text": "no way he did that"})
check("a word for each word typed, in order", [w["word"] for w in ws] == ["no", "way", "he", "did", "that"], ws)
check("inside the line's own time", ws and ws[0]["start"] >= 10.0 and ws[-1]["end"] <= 12.0 + 1e-6, ws)
check("one after another", all(a["end"] <= b["start"] + 1e-6 and a["start"] < a["end"] for a, b in zip(ws, ws[1:])), ws)
check("an empty line has no words", segments.line_words({"start": 1, "end": 2, "text": "  "}) == [])

# ---- edits, kept on disk
PID = "sg1"
work = tempfile.mkdtemp(prefix="vc_sg_")
video = os.path.join(work, "vod.mp4")
an = engine.Analysis(duration=40.0, chat_z=np.zeros(41), audio_z=np.zeros(41), has_chat=False, has_audio=True, events={})
server.projects[PID] = {"workdir": work, "video": video, "title": "My stream", "analysis": an,
                        "info": {"has_audio": True, "duration": 40.0}, "tx_lock": threading.Lock()}
open(video, "wb").close()
e = segments.add(server, PID, 5, 10)
check("sending a part makes an edit named after the video", e["name"] == "My stream edit" and len(e["segments"]) == 1, e)
check("and names the segment", e["segments"][0]["name"] == "Segment 1", e)
e = segments.add(server, PID, 20, 30, "The fight", e["id"])
check("the next part goes on the end of it", [x["name"] for x in e["segments"]] == ["Segment 1", "The fight"], e)
with open(paths.DATA_DIR / "segments.json", encoding="utf-8") as f:
    check("it's on disk", json.load(f)["edits"][0]["id"] == e["id"])
receipt = {}
segments.add(server, PID, 30, 35, "extra", e["id"], receipt=receipt)
undo = segments.undo_add(server, receipt)
check("undo an added segment leaves the original edit intact", len(e["segments"]) == 2 and undo["ver"] == e["ver"])
try:
    segments.undo_add(server, receipt)
    check("a stale undo cannot remove another segment", False)
except segments.Conflict:
    check("a stale undo cannot remove another segment", len(e["segments"]) == 2)
fresh = {}
segments.add(server, PID, 6, 10, receipt=fresh)
segments.undo_add(server, fresh)
check("undo the first addition to a new edit removes the empty edit", all(x["id"] != fresh["id"] for x in segments._load()))

try:
    segments.add(server, PID, 7, 7.2)
    check("a part too short is refused", False)
except ValueError:
    check("a part too short is refused", True)
old = e["ver"]
segs = [dict(x) for x in reversed(e["segments"])]
r = segments.save({"id": e["id"], "ver": old, "name": "Best bits", "segments": segs})
check("a save puts them in the new order", [x["name"] for x in r["segments"]] == ["The fight", "Segment 1"] and r["name"] == "Best bits", r)
try:
    segments.save({"id": e["id"], "ver": old, "name": "stale", "segments": []})
    check("a save from an old version is refused", False)
except segments.Conflict:
    check("a save from an old version is refused", segments._find(e["id"])["name"] == "Best bits")
segments._edits = None
check("edits come back after a restart", segments._find(e["id"])["name"] == "Best bits")
v = segments.view(server)
check("the screen lists it with its length, and no longest an edit can be (5.0)", v["edits"][0]["length"] == 15.0 and "max" not in v, v)

# 6.6.6: an export's files stay on the screen after its job is let go of (an hour after it ends, or a restart)
_kd = tempfile.mkdtemp()
_kf = os.path.join(_kd, "The fight 12\u221514\u221525.mp4")
open(_kf, "wb").close()
segments._keep_export(e["id"], {"path": _kf, "name": os.path.basename(_kf), "folder": _kd, "length": 5.0, "mode": "each",
                                 "files": [{"path": _kf, "name": os.path.basename(_kf), "length": 5.0}]})
segments._edits = None
v = segments.view(server)
kj = v["edits"][0]["export_job"]
check("the last export is still shown with no job left", kj and kj["status"] == "done" and kj["result"]["files"][0]["path"] == _kf, kj)
check("and isn't sent as part of the edit itself", "last_export" not in v["edits"][0])
os.remove(_kf)
check("once its file is gone it isn't shown", segments.view(server)["edits"][0]["export_job"] is None)
_ed = segments._find(e["id"])
_ed.pop("last_export", None)
_od = os.path.join(locations.segments_dir(), segments.stream_folder(_ed), exports.safe(_ed["name"]))
os.makedirs(_od, exist_ok=True)
_seg = _ed["segments"][0]["name"]
_ff = os.path.join(_od, exports.safe(_seg) + ".mp4")
open(_ff, "wb").close()
kj = segments.view(server)["edits"][0]["export_job"]
check("an export from before 6.6.6 is found in its folder", kj and [f["path"] for f in kj["result"]["files"]] == [_ff], kj)
os.remove(_ff)
shutil.rmtree(_kd, ignore_errors=True)
check("a two-digit year keeps its slashes in a file name (6.6.6)", exports.safe("emily plays league 12/14/25") ==
      "emily plays league 12\u221514\u221525", exports.safe("emily plays league 12/14/25"))

# ---- 6.7.2: the stream's date in segment names
SL = "\u2215"
_dw = tempfile.mkdtemp(prefix="vc_sgd_")
_started = time.mktime((2026, 12, 14, 21, 30, 0, 0, 0, -1))         # 14 Dec 2026, 9:30 pm here
engine._save_meta(_dw, started_at=_started, uploaded="2026-12-15")
check("the date is when the stream started, not today", segments.stream_date({"workdir": _dw}) == f"12{SL}14{SL}2026"
      and segments.stream_date({"workdir": _dw}) != engine.date_text(), segments.stream_date({"workdir": _dw}))
engine._save_meta(_dw, started_at=None)
check("no start time: the VOD's own date", segments.stream_date({"workdir": _dw}) == f"12{SL}15{SL}2026",
      segments.stream_date({"workdir": _dw}))
_dw2 = tempfile.mkdtemp(prefix="vc_sgd_")
engine._save_meta(_dw2, source="x", local=False)
check("a download with no date at all: none, never today's",
      segments.stream_date({"workdir": _dw2, "video": os.path.join(_dw2, "vod.mp4")}) == "")
check("a recording's own file name gives its date",
      segments.stream_date({"workdir": _dw2, "video": "D:/rec/2026-11-30 20-03-11.mkv"}) == f"11{SL}30{SL}2026")
D = f"12{SL}14{SL}2026"
check("a name without {date} is unchanged", segments.dated("The fight", D) == "The fight")
check("{date} is filled in where it's written", segments.dated("{date} The fight", D) == f"{D} The fight"
      and segments.dated("The fight {DATE}", D) == f"The fight {D}")
check("{date} with no date known drops out cleanly", segments.dated("The fight {date}", "") == "The fight")
check("the switch adds the date at the end", segments.dated("The fight", D, True) == f"The fight {D}")
check("a date typed in stays as typed (no second one)", segments.dated("The fight 12/14/25", D, True) == "The fight 12/14/25"
      and segments.dated("The fight 12-16-24", D, True) == "The fight 12-16-24")
check("the switch with no date known changes nothing", segments.dated("The fight", "", True) == "The fight")
check("the file name keeps the date readable", exports.safe(segments.dated("The fight", D, True)) == f"The fight {D}")

# the switch is kept with the edit and sent to the screen with the date
_ed = segments._find(e["id"])
_wd0 = server.projects[PID]["workdir"]
engine._save_meta(_wd0, started_at=_started)
r = segments.save({"id": _ed["id"], "ver": _ed["ver"], "name": "Best bits", "segments": _ed["segments"], "add_date": True})
check("Add the stream's date is kept with the edit", r.get("add_date") is True)
r = segments.save({"id": _ed["id"], "ver": r["ver"], "name": "Best bits", "segments": r["segments"]})
check("a save from an older page leaves it as it was", r.get("add_date") is True)
_v = segments.view(server)["edits"][0]
check("the screen gets the switch and the stream's date", _v["add_date"] is True and _v["date"] == D, (_v.get("add_date"), _v.get("date")))

# exports from before 6.7.2 (named as typed) and with the date added are both found
_ed = segments._find(e["id"])
_ed.pop("last_export", None)
_od = os.path.join(locations.segments_dir(), segments.stream_folder(_ed), exports.safe(_ed["name"]))
os.makedirs(_od, exist_ok=True)
_seg = _ed["segments"][0]["name"]
_ff = os.path.join(_od, exports.safe(_seg) + ".mp4")
open(_ff, "wb").close()
kj = segments.view(server)["edits"][0]["export_job"]
check("with the switch on, an export from before it is still found", kj and [f["path"] for f in kj["result"]["files"]] == [_ff], kj)
os.remove(_ff)
_ff = os.path.join(_od, exports.safe(f"{_seg} {D}") + ".mp4")
open(_ff, "wb").close()
kj = segments.view(server)["edits"][0]["export_job"]
check("and one named with the stream's date is found", kj and [f["path"] for f in kj["result"]["files"]] == [_ff], kj)
os.remove(_ff)
_ed["name"] = "Best bits {date}"
_od2 = os.path.join(locations.segments_dir(), segments.stream_folder(_ed), exports.safe(f"Best bits {D}"))
os.makedirs(_od2, exist_ok=True)
_ff = os.path.join(_od2, exports.safe(f"{_seg} {D}") + ".mp4")
open(_ff, "wb").close()
kj = segments.view(server)["edits"][0]["export_job"]
check("an edit named with {date}: its folder has the date filled in", kj and [f["path"] for f in kj["result"]["files"]] == [_ff], kj)
check("the edit folder fills {date} in", segments.edit_folder(_ed, D) == exports.safe(f"Best bits {D}"))
os.remove(_ff)
_ed["name"] = "Best bits"
r = segments.save({"id": _ed["id"], "ver": _ed["ver"], "name": "Best bits", "segments": _ed["segments"], "add_date": False})
engine._save_meta(_wd0, started_at=None)


def wait(job, s=240):
    end = time.time() + s
    while job["status"] == "running" and time.time() < end:
        time.sleep(0.1)
    return job


# ---- Suggest segments (5.0.3): the video split into parts, and the ticked ones sent to a new edit together
import vodexport  # noqa: E402
import whisper  # noqa: E402
FPID = "sgf"
fwork = tempfile.mkdtemp(prefix="vc_sgf_")
fvideo = os.path.join(fwork, "long.mp4")
open(fvideo, "wb").close()
said = []
for k in range(0, 1800 * 2):          # half an hour: a story about a trip, then a game, two words a second
    t_ = k * 0.5
    topic = "nyc trip flight hotel subway pizza" if t_ < 900 else "boss sword dungeon dragon potion armor"
    said.append({"start": t_, "end": t_ + 0.3, "word": topic.split()[k % 6] if k % 3 == 0 else "and"})
server.projects[FPID] = {"workdir": fwork, "video": fvideo, "title": "Big stream", "light": True, "live": "",
                         "info": {"has_audio": True, "duration": 1800.0}, "duration": 1800.0, "tx_lock": threading.Lock()}
heard_ranges = []
real_hear, real_avail = vodexport.hear_topics, whisper.whisper_available
# 5.23.1: Suggest segments listens with hear_topics (Deep scan's quick way, the whole video), not hear_all
vodexport.hear_topics = lambda S, job, pr, lang, lo, hi: (heard_ranges.append((0.0, vodexport._duration(pr))), (said, "base", 0.0))[1]
whisper.whisper_available = lambda: True
job = vodexport.start_segfind(server, FPID, {"length": "short"})
end = time.time() + 30
while job["status"] == "running" and time.time() < end:
    time.sleep(0.05)
vodexport.hear_topics, whisper.whisper_available = real_hear, real_avail
found = vodexport.load_found(server.projects[FPID]) or {}
fparts = found.get("parts") or []
check("Suggest segments listens to the whole video once", heard_ranges == [(0.0, 1800.0)], heard_ranges)
check("and splits it where the topic changes (15:00)", job["status"] == "done" and any(abs(p_["start"] - 900) <= 45 for p_ in fparts),
      (job.get("error"), [(p_["start"], p_["end"], p_["name"]) for p_ in fparts]))
check("each part named from its words", any("trip" in p_["name"] or "nyc" in p_["name"] for p_ in fparts)
      and any("dragon" in p_["name"] or "sword" in p_["name"] or "boss" in p_["name"] for p_ in fparts), [p_["name"] for p_ in fparts])
server.projects[FPID].pop("vod_found")
check("kept with the video, and shown on the screen", (vodexport.load_found(server.projects[FPID]) or {}).get("parts") == fparts
      and [x for x in vodexport.view(server)["videos"] if x["pid"] == FPID][0]["found"]["parts"] == fparts)
ed = segments.add_many(server, FPID, [{"start": p_["start"], "end": p_["end"], "name": p_["name"]} for p_ in fparts[:2]],
                       name="Big stream segments")
check("the ticked parts go to a new edit together, each a segment, in order", ed["name"] == "Big stream segments"
      and [s_["start"] for s_ in ed["segments"]] == [p_["start"] for p_ in fparts[:2]]
      and [s_["name"] for s_ in ed["segments"]] == [p_["name"] for p_ in fparts[:2]], ed)
try:
    segments.add_many(server, FPID, [])
    check("sending nothing is refused", False)
except ValueError:
    check("sending nothing is refused", True)
segments.delete(ed["id"])

# ---- Clear list (5.8.7): every edit deleted but one with something running; the video stays
extra = segments.add(server, PID, 1, 4, "Throwaway")
fake = server.new_job("segexport")
segments._jobs[e["id"]] = {"export": fake["id"]}
check("an edit exporting makes its video busy", segments.busy_video(server, PID))
r = segments.clear(server)
check("Clear list deletes the edits, and keeps the one exporting", r == {"ok": True, "removed": 1, "busy": 1}
      and [x["id"] for x in segments._load()] == [e["id"]], r)
segments._edits = None
check("and that's on disk", [x["id"] for x in segments._load()] == [e["id"]] and extra["id"] != e["id"])
check("the video itself stays", os.path.isfile(video) and PID in server.projects)
fake["status"] = "done"
segments._jobs.pop(e["id"], None)
check("once it's done, the video isn't busy", not segments.busy_video(server, PID))

if shutil.which("ffmpeg"):
    os.remove(video)
    # a picture whose brightness says the second it is (so the order can be checked), and a steady tone
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:size=320x180:rate=30:duration=40",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=40",
                    "-vf", "geq=lum='T*6':cb=128:cr=128", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                    "-shortest", video], check=True)
    server.projects[PID]["info"] = engine.probe(video)
    listening.ensure_words = lambda pr, a, b, *x, **k: []
    listening._save_transcripts = lambda pr: None

    def luma(path, at):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at}", "-i", path, "-frames:v", "1", "-vf", "format=gray",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        return float(np.frombuffer(raw, dtype=np.uint8).mean()) if raw else -1.0

    def rms(path, at, ln=0.5):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at}", "-t", f"{ln}", "-i", path, "-ac", "1",
                              "-f", "f32le", "-"], capture_output=True).stdout
        x = np.frombuffer(raw[: len(raw) // 4 * 4], dtype=np.float32)
        return float(np.sqrt((x ** 2).mean())) if x.size else -1.0

    cur = segments._find(e["id"])
    segs = [{"id": "x", "name": "Late", "start": 30, "end": 36, "cuts": [[32, 34]], "gain_db": -12},
            {"id": "y", "name": "Early", "start": 5, "end": 9, "lines": [{"start": 6, "end": 8, "text": "edited by hand"}]},
            {"id": "z", "name": "Not used", "start": 15, "end": 20, "on": False}]
    segments.save({"id": cur["id"], "ver": cur["ver"], "name": "Best bits", "segments": segs})
    opts = {"captions": "srt", "size": "source", "quality": "fast", "hw_encode": False}
    # 5.0.1: each segment is a video of its own (the default)
    job = wait(segments.start_export(server, e["id"], opts))
    res = job.get("result") or {}
    check("each ticked segment exports as its own video", job["status"] == "done" and [f["name"] for f in res.get("files", [])]
          == ["Late.mp4", "Early.mp4"], (job.get("error"), res.get("files")))
    if job["status"] == "done":
        late, early = (f["path"] for f in res["files"])
        check("in a folder named after the edit, in the stream's folder in the Segments folder (5.31.0)",
              os.path.normcase(res["folder"]) == os.path.normcase(os.path.join(locations.segments_dir(), segments.stream_folder(cur), "Best bits")), res["folder"])
        check("each only as long as what it keeps (Late: 6 s with 2 cut out)", abs(engine.probe(late)["duration"] - 4.0) < 0.35
              and abs(engine.probe(early)["duration"] - 4.0) < 0.35, (engine.probe(late)["duration"], engine.probe(early)["duration"]))
        check("Late's cut stretch is left out", abs(luma(late, 2.5) - 34 * 6 % 256) < 30, luma(late, 2.5))
        srt_ = os.path.splitext(early)[0] + ".srt"
        check("5.45.0: a subtitle file when asked for, with a segment's lines as edited",
              os.path.isfile(srt_) and "edited by hand" in open(srt_, encoding="utf-8").read())
    # ---- 6.7.2: Add the stream's date names the files with the day the stream started
    engine._save_meta(server.projects[PID]["workdir"], started_at=_started)
    cur = segments._find(e["id"])
    segments.save({"id": cur["id"], "ver": cur["ver"], "name": "Best bits", "segments": cur["segments"], "add_date": True})
    job = wait(segments.start_export(server, e["id"], dict(opts, segment="y", captions="off")))
    res = job.get("result") or {}
    check("with the switch on, the file is named with the stream's date", job["status"] == "done"
          and res.get("name") == f"Early {D}.mp4", (job.get("error"), res.get("name")))
    cur = segments._find(e["id"])
    segments.save({"id": cur["id"], "ver": cur["ver"], "name": "Best bits", "segments": cur["segments"], "add_date": False})
    engine._save_meta(server.projects[PID]["workdir"], started_at=None)
    # ---- 5.14.0: music and flagged words dealt with each on its own
    real_sug, real_songs = vodexport.suggested, vodexport.suggested_songs
    vodexport.suggested = lambda pr: ([(1.0, 2.0, "mute")], [(3.0, 3.5)])
    vodexport.suggested_songs = lambda pr: [(1.0, 2.0, "song.m4a")]
    try:
        pr_ = segments.ensure_open(server, segments._find(e["id"]))

        def cleaned(**body):
            o = segments._prepare(server, segments._find(e["id"]), pr_, dict(opts, **body), snap=False)[3]
            return bool(o["music"]), bool(o["songs"]), bool(o["word_spans"])
        check("5.14.0: both on (the default): music and flagged words dealt with", cleaned() == (True, True, True), cleaned())
        check("music only: flagged words left as they are", cleaned(clean_music=True, clean_words=False) == (True, True, False),
              cleaned(clean_music=True, clean_words=False))
        check("flagged words only: music left as it is", cleaned(clean_music=False, clean_words=True) == (False, False, True),
              cleaned(clean_music=False, clean_words=True))
        check("both off: nothing changed", cleaned(clean_music=False, clean_words=False) == (False, False, False))
        check("an older page's cleanup off still turns both off", cleaned(cleanup=False) == (False, False, False))
    finally:
        vodexport.suggested, vodexport.suggested_songs = real_sug, real_songs
    # ---- 5.7.3: stretches made two at a time across the segments, each file whole and in order, the bar only forward
    real_rr, live_, most_, seen_ = vodexport.render_range, [0], [0], []
    lk = threading.Lock()

    def counted(*a, **k):
        with lk:
            live_[0] += 1
            most_[0] = max(most_[0], live_[0])
        try:
            time.sleep(0.4)
            return real_rr(*a, **k)
        finally:
            with lk:
                live_[0] -= 1
    vodexport.render_range = counted
    held_cpu = os.cpu_count
    os.cpu_count = lambda: 8
    try:
        job = segments.start_export(server, e["id"], dict(opts, size="480"))
        while job["status"] == "running":
            seen_.append(job.get("progress", 0))
            time.sleep(0.05)
    finally:
        vodexport.render_range = real_rr
        os.cpu_count = held_cpu
    res = job.get("result") or {}
    check("stretches are made two at a time (5.7.3)", job["status"] == "done" and most_[0] == 2, (most_[0], job.get("error")))
    check("each segment still its own whole video, in order", [f["name"] for f in res.get("files", [])] == ["Late (2).mp4", "Early (2).mp4"]
          and all(abs(engine.probe(f["path"])["duration"] - 4.0) < 0.35 for f in res.get("files", [])), res.get("files"))
    check("the bar only goes forward while they're made together", all(y >= x - 1e-9 for x, y in zip(seen_, seen_[1:])), seen_[-10:])

    # ---- 5.1.3: an exported segment to YouTube (Open YouTube Studio: the file shown, the upload page opened)
    import studio  # noqa: E402
    import ytclips  # noqa: E402
    os.environ["CLIPRADAR_NO_BROWSER"] = "1"
    del studio.opened[:]
    r = segments.to_youtube(server, e["id"], {"file": early, "title": "Early <bit>", "description": "From the stream"})
    check("an exported segment goes to YouTube Studio: the file shown, the upload page opened",
          ("url", ytclips.UPLOAD_URL) in studio.opened and ("reveal", early) in studio.opened, studio.opened)
    check("with the title and description given, made a title YouTube takes", r["title"] == "Early bit" and r["description"] == "From the stream", r)
    check("and the screen shows it was sent", segments.view(server)["youtube"].get(os.path.abspath(early), {}).get("url") == ytclips.UPLOAD_URL)
    r = segments.to_youtube(server, e["id"], {"file": early, "description": "Hi\n\n0:00 A\n0:01 B\n0:02 C"})
    check("6.75.0: chapters YouTube wouldn't take don't go up, what you wrote does", r["description"] == "Hi", r)
    check("and the box is told why", "10 seconds" in segments.check_description(e["id"], early, "0:00 A\n0:01 B\n0:02 C")["why"])
    r = segments.file_chapters(server, e["id"], segments._find(e["id"])["last_export"]["files"][0]["path"])
    check("Add chapters on a file seconds long says what's wrong", r["text"] == "" and "at least 3 chapters" in r["why"], r)
    from unittest.mock import patch
    import studio_auto
    import youtube_auto
    with (patch.object(studio_auto, "available", return_value=True),
          patch.object(youtube_auto, "upload_youtube", return_value={"language": "en", "url": "https://youtu.be/BGQWPY4IigY"}) as upload):
        job = wait(server.jobs[segments.to_youtube(server, e["id"], {"file": early, "auto": True})["job"]])
        check("Segments upload: published, and a missing language list can't stop it (6.31.0)", job["status"] == "done" and upload.call_args.kwargs["opts"]["publish"]
              and "require_english" not in upload.call_args.kwargs["opts"])
        import performance
        check("Segment upload records the watch link in Results", any(p.get("url") == "https://www.youtube.com/watch?v=BGQWPY4IigY"
              and p.get("kind") == "segment" for p in performance.results([])["items"]))
    # 6.64.0: Upload all: one that stopped once Publish was pressed isn't sent again at the end
    sent = []

    def publishes_then_breaks(path, title, desc, url, step, check_, opts=None):
        sent.append(path)
        step("Publishing")
        raise ConnectionResetError("window closed")
    with (patch.object(studio_auto, "available", return_value=True), patch.object(youtube_auto, "wait_sent", return_value=True),
          patch.object(ytclips, "load", return_value=dict(ytclips.DEFAULTS, publish=True)),
          patch.object(segments, "youtube_states", return_value={}), patch.object(youtube_auto, "upload_youtube", side_effect=publishes_then_breaks)):
        job = wait(server.jobs[segments.upload_all(server, e["id"], {"items": []})["job"]])
    check("Upload all doesn't send a segment again after Publish", sent and len(sent) == len(set(sent)), (job.get("error"), sent))
    try:
        segments.to_youtube(server, e["id"], {"file": video})
        check("a file Segments didn't save is refused", False)
    except RuntimeError:
        check("a file Segments didn't save is refused", True)
    # the Segments folder on another drive than the temporary folder: a rename across drives fails (WinError 17)
    real_rename, real_replace = os.rename, os.replace

    def other_drive(real):
        def go(a, b, *x, **k):
            if "part_" in os.path.basename(str(a)):
                raise OSError(18, "The system cannot move the file to a different disk drive")
            return real(a, b, *x, **k)
        return go
    os.rename, os.replace = other_drive(real_rename), other_drive(real_replace)
    try:
        job = wait(segments.start_export(server, e["id"], dict(opts, segment="y")))
    finally:
        os.rename, os.replace = real_rename, real_replace
    check("a segment exports when the Segments folder is on another drive (5.0.2)", job["status"] == "done"
          and os.path.isfile((job.get("result") or {}).get("path", "")), job.get("error"))
    job = wait(segments.start_export(server, e["id"], dict(opts, segment="z")))
    res = job.get("result") or {}
    check("one segment exports on its own, even unticked, straight into the stream's folder (5.31.0)", job["status"] == "done"
          and [f["name"] for f in res["files"]] == ["Not used.mp4"]
          and os.path.normcase(res["folder"]) == os.path.normcase(os.path.join(locations.segments_dir(), segments.stream_folder(cur))), (job.get("error"), res))
    # and joined into one video, as before 5.0.1
    job = wait(segments.start_export(server, e["id"], dict(opts, mode="join")))
    res = job.get("result") or {}
    check("the edit exports", job["status"] == "done" and os.path.isfile(res.get("path", "")), job.get("error"))
    if job["status"] == "done":
        out = res["path"]
        d = engine.probe(out)["duration"]
        check("as long as what's kept: 4 s of Late (2 cut out) and 4 s of Early, not the unticked one", abs(d - 8.0) < 0.35, d)
        check("in the edit's order: Late first", luma(out, 0.5) > luma(out, 5.0) + 40, (luma(out, 0.5), luma(out, 5.0)))
        check("the cut stretch is left out (32 s jumps to 34 s)", abs(luma(out, 2.5) - 34 * 6 % 256) < 30, luma(out, 2.5))
        check("Late is turned down, Early isn't", rms(out, 0.5) < rms(out, 5.5) * 0.5, (rms(out, 0.5), rms(out, 5.5)))
        check("5.45.0: the joined video gets its subtitle file too, when asked", bool(res.get("srt")), res.get("srt"))
        check("named after the edit", res["name"].startswith("Best bits"), res)
        check("saved in the stream's folder in the Segments folder, not with the clips (5.0, 5.31.0)",
              os.path.normcase(res["folder"]) == os.path.normcase(os.path.join(locations.segments_dir(), segments.stream_folder(cur)))
              and os.path.normcase(res["folder"]) != os.path.normcase(locations.clips_dir(server.projects[e["pid"]]["workdir"])), res["folder"])
    check("an edit over 30 minutes isn't refused any more (5.0)", not hasattr(segments, "MAX_LEN"))

    # ---- 5.1.1: nothing drawn on the picture, so it's copied, not made again (a VOD's keyframes: one every 2 s)
    import vodexport  # noqa: E402
    kv = os.path.join(work, "keyed.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=40",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=40",
                    "-vf", "geq=lum='T*6':cb=128:cr=128", "-c:v", "libx264", "-preset", "ultrafast", "-g", "60",
                    "-keyint_min", "60", "-sc_threshold", "0", "-c:a", "aac", "-shortest", kv], check=True)
    kf = vodexport.keyframes(kv, [5.0, 31.0])
    check("the keyframes near each cut are found", [k for k in kf if k <= 12] == [0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0][:len([k for k in kf if k <= 12])]
          and 4.0 in kf and 30.0 in kf, kf)
    snap = vodexport.snap_to_keyframes([(5.0, 9.0), (33.8, 38.0)], kf)
    check("a segment starts on the keyframe before it, after a cut on the one just after", snap == [(4.0, 9.0), (34.0, 38.0)], snap)
    check("5.45.0: but not a whole second more than you cut (cuts skipped about 1 s more)",
          vodexport.snap_to_keyframes([(5.0, 9.0), (33.0, 38.0)], kf)[1] is None)
    check("an edge too far from a keyframe isn't copied", vodexport.snap_to_keyframes([(5.0, 9.0)], [0.0, 10.0]) == [None])
    server.projects[PID]["video"] = kv
    server.projects[PID]["info"] = engine.probe(kv)
    cur = segments._find(e["id"])
    segments.save({"id": cur["id"], "ver": cur["ver"], "name": "Copied",
                   "segments": [{"id": "c1", "name": "Plain", "start": 5, "end": 15},
                                {"id": "c2", "name": "With a cut", "start": 20, "end": 36, "cuts": [[25, 31]]}]})
    t0 = time.time()
    job = wait(segments.start_export(server, e["id"], {"captions": "off", "size": "source", "quality": "balanced", "hw_encode": False}))
    res = job.get("result") or {}
    check("the one without a cut copied; the one whose cut ends 1 s before a keyframe made exactly (5.45.0)",
          job["status"] == "done" and res.get("copied") == 1, (job.get("error"), res.get("copied")))
    if job["status"] == "done":
        plain, cut = (f["path"] for f in res["files"])
        dp, dc = engine.probe(plain)["duration"], engine.probe(cut)["duration"]
        check("each as long as asked, plus at most the keyframe before (Plain: 10 s from 4 s)", abs(dp - 11.0) < 0.3, dp)
        check("5.45.0: the cut exactly as chosen (20-25, then 31-36)", abs(dc - 10.0) < 0.3, dc)
        check("Plain starts at the keyframe before 5 s (4 s in)", abs(luma(plain, 0.2) - luma(kv, 4.2)) < 2, (luma(plain, 0.2), luma(kv, 4.2)))
        check("the cut stretch isn't shown: 25 s jumps to 31 s", abs(luma(cut, 5.5) - luma(kv, 31.5)) < 2, (luma(cut, 5.5), luma(kv, 31.5)))
        sa = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration", "-of", "csv=p=0", cut],
                            capture_output=True, text=True).stdout.strip()
        check("the sound is as long as the picture (in step)", abs(float(sa or 0) - dc) < 0.15, (sa, dc))

    # 5.4: the end of an export never sits at 100% doing a second pass over the file, and joining shows progress and stops
    check("a long export isn't written twice to put its index first; a short one is",
          vodexport.movflags(vodexport.FASTSTART_MAX + 1) == [] and "+faststart" in vodexport.movflags(60))
    jdir = tempfile.mkdtemp(prefix="vc_join_")
    pa, pb = os.path.join(jdir, "a.mp4"), os.path.join(jdir, "b.mp4")
    for pth, ss in ((pa, 0), (pb, 10)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(ss), "-t", "5", "-i", video, "-c", "copy", pth], check=True)
    seen, steps = [], []
    segments.join([pa, pb], os.path.join(jdir, "joined.mp4"), length=10.0, progress=seen.append, step=steps.append)
    check("joining moves the bar", len(seen) >= 1 and max(seen) > 0.5 and os.path.getsize(os.path.join(jdir, "joined.mp4")) > 0, seen[-3:])

    def stop():
        raise engine.Cancelled()
    try:
        segments.join([pa, pb], os.path.join(jdir, "stopped.mp4"), stop, length=10.0)
        stopped = False
    except engine.Cancelled:
        stopped = True
    check("and Stop stops it", stopped)

    # 5.7.1: a join that comes out wrong (short, or without its sound) is made again into one video, not saved as it is
    real_made, calls = vodexport.check_made, []

    def first_wrong(path, expect, audio):
        calls.append(expect)
        return "it came out 0:05 long instead of 0:10" if len(calls) == 1 else real_made(path, expect, audio)
    vodexport.check_made = first_wrong
    steps = []
    try:
        segments.join([pa, pb], os.path.join(jdir, "rejoined.mp4"), length=10.0, step=steps.append)
    finally:
        vodexport.check_made = real_made
    rj = engine.probe(os.path.join(jdir, "rejoined.mp4"))
    check("a join that comes out wrong is made into one video again", len(calls) == 2 and any("came out wrong" in m for m in steps)
          and abs(rj["duration"] - 10) < 0.5 and rj["has_audio"], (calls, steps, rj))
    warned = []
    vodexport.check_made = lambda path, expect, audio: "it came out without sound"
    try:
        segments.join([pa, pb], os.path.join(jdir, "still.mp4"), length=10.0, warn=warned.append)
    finally:
        vodexport.check_made = real_made
    check("still wrong after that: kept, and the export says so", os.path.isfile(os.path.join(jdir, "still.mp4"))
          and warned and "without sound" in warned[0], warned)
    leftover = [d for _, ds, _ in os.walk(locations.segments_dir()) for d in ds if d.startswith(".parts-")]
    check("the parts folder made next to the exports is gone when it's done", not leftover, leftover)
    shutil.rmtree(jdir, ignore_errors=True)

else:
    print("[skip] no ffmpeg here: the edit isn't rendered")

# 6.45.0: a join that stops part way leaves no half-written video under the export's name
_jd = tempfile.mkdtemp(prefix="vc_join_")
_jparts = [os.path.join(_jd, n) for n in ("a.mp4", "b.mp4")]
for _p in _jparts:
    open(_p, "wb").write(b"x" * 2000)
_jout = os.path.join(_jd, "My segment.mp4")
_real_run, _real_audio = _vx._run_ffmpeg, segments._has_audio


def _half_then_full(cmd, *a, **k):
    open(cmd[-1], "wb").write(b"half a video" * 1000)
    raise RuntimeError("ffmpeg failed:\nNo space left on device")


def _half_then_stop(cmd, *a, **k):
    open(cmd[-1], "wb").write(b"half a video" * 1000)
    raise engine.Cancelled()


def _whole(cmd, *a, **k):
    open(cmd[-1], "wb").write(b"a whole video" * 1000)


segments._has_audio = lambda p: False
try:
    for _name, _fake in (("a full drive", _half_then_full), ("Stop", _half_then_stop)):
        _vx._run_ffmpeg = _fake
        try:
            segments.join(_jparts, _jout)
        except (RuntimeError, engine.Cancelled):
            pass
        _left = [f for f in os.listdir(_jd) if f not in ("a.mp4", "b.mp4")]
        check(f"join stopped by {_name}: no half-written video left, under its name or another", not _left, _left)
    _vx._run_ffmpeg = _whole
    segments.join(_jparts, _jout)
    _left = sorted(f for f in os.listdir(_jd) if f not in ("a.mp4", "b.mp4"))
    check("join that works: the video gets its name, nothing else left", _left == ["My segment.mp4"]
          and open(_jout, "rb").read().startswith(b"a whole video"), _left)
finally:
    _vx._run_ffmpeg, segments._has_audio = _real_run, _real_audio

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
