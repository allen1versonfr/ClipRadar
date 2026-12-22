"""
6.13.0: once a saved stream is exported on its own (autoexport.py), the finished video takes the untouched recording's
place on Export VOD's list (vodexport.put_in_place): same length, its suggested segments, what was heard (muted words
masked), streamer and date carried over, the recording left on disk and under On this PC. Real files, made with FFmpeg.

  python tests/test_finished_vod.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_fin_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_fin_w_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import autoexport  # noqa: E402
import engine  # noqa: E402
import exports  # noqa: E402
import segments  # noqa: E402
import server as S  # noqa: E402
import session  # noqa: E402
import vodexport  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


FILES = tempfile.mkdtemp(prefix="vc_fin_f_")
MASTER = os.path.join(FILES, "master.mp4")
subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:r=10:d=20", "-f", "lavfi",
                "-i", "sine=d=20", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", MASTER], check=True)
OLD = time.time() - 9 * 86400
PARTS = [{"start": 0, "end": 9, "name": "plays chess", "on": True, "quiet": False},
         {"start": 9, "end": 20, "name": "talks", "on": True, "quiet": False}]


def recording(name):
    """A saved stream open on Export VOD, its segments suggested and its words heard, and its finished export."""
    rec, out = os.path.join(FILES, f"{name}.mp4"), os.path.join(FILES, f"{name} (full VOD).mp4")
    shutil.copy(MASTER, rec)
    shutil.copy(MASTER, out)
    os.utime(rec, (OLD, OLD))
    wd = engine.local_workdir(S.WORKROOT, rec)
    os.makedirs(wd, exist_ok=True)
    engine._save_meta(wd, source=rec, local=True, title=name, duration=20.0, streamer="yugi2x")
    pid = vodexport.open_known(S, wd, rec, name)
    pr = S.projects[pid]
    vodexport._write_json(vodexport._segfind_file(pr), {"parts": PARTS, "at": 5.0, "heard": "all", "picture": True,
                                                        "video": vodexport._sig(pr)})
    pr["tx"] = {"small|en": {"words": [{"start": 1.0, "end": 1.4, "word": "hello"}, {"start": 3.0, "end": 3.4, "word": "darn"}],
                             "covered": [(0.0, 20.0)]}}
    return rec, out, wd, pid


def entry(rec, out, wd, **kw):
    e = autoexport.add(rec, wd, os.path.basename(rec), dict({"on": True, "segments": True}, **kw.pop("choices", {})))
    return autoexport._set(e["id"], state="done", out=out, parts=2, **kw)


rec, out, wd, pid = recording("friday")
date = segments.stream_date(S.projects[pid])
e = entry(rec, out, wd, muted=[[2.9, 3.5]])
r = autoexport.swap(S, e["id"], pid)
v = vodexport.view(S)
check("the finished video is the only one on the list", [x["title"] for x in v["videos"]] == ["friday"]
      and S.projects[v["videos"][0]["pid"]]["video"] == out, v["videos"])
new = v["videos"][0]
check("it says which recording it replaces, and is ready to upload", new["cleaned"] == pid and new["exported"]
      and not new["original"], new)
check("its suggested segments came along", [p["name"] for p in (new["found"] or {}).get("parts", [])] == ["plays chess", "talks"], new["found"])
check("the banner is its own now", (new["auto"] or {}).get("id") == e["id"], new["auto"])
npr = S.projects[new["pid"]]
check("what was heard came along, the muted word masked", [w["word"] for w in npr["tx"]["small|en"]["words"]][0] == "hello"
      and npr["tx"]["small|en"]["words"][1]["word"] != "darn", npr.get("tx"))
check("so did the streamer and the stream's own date", vodexport.streamer_of(npr) == "yugi2x"
      and segments.stream_date(npr) == date != "", (segments.stream_date(npr), date))
check("the recording is untouched, and on On this PC as the original", os.path.isfile(rec)
      and [x["original"] for x in v["library"] if x["pid"] == pid] == [True], v["library"])
check("swapping again does nothing", autoexport.swap(S, e["id"], pid) == r)

# segments from it are cut from the finished file; an older edit of the recording doesn't put the recording back
ed = segments.add_many(S, new["pid"], new["found"]["parts"], name="friday segments")
check("segments are made from the finished video", ed["video"] == out and len(ed["segments"]) == 2)
old = {"id": "old1", "name": "older", "pid": pid, "video": rec, "title": "friday", "duration": 20.0, "ver": 1,
       "segments": [{"id": "a", "name": "intro", "start": 0.0, "end": 5.0, "on": True}], "created": 1.0}
segments._load().append(old)
check("segments you made on the recording still count for it", {s["name"] for s in vodexport.your_segments(npr)} >= {"intro"})
segments.ensure_open(S, old)
check("opening an older edit of the recording works, and leaves it off the list", vodexport.usable(S.projects.get(pid))
      and [x["pid"] for x in vodexport.view(S)["videos"]] == [new["pid"]])

# closed and opened again
S.projects.clear()
session.restore(S, wait_job=lambda j: None)
v = vodexport.view(S)["videos"]
check("after a restart: the finished video, not the recording", [S.projects[x["pid"]]["video"] for x in v] == [out]
      and v[0]["cleaned"] == pid and v[0]["found"], v)
check("opened from On this PC, the recording is back, and marked as the original",
      vodexport.open_video(S, pid=pid) == pid and [x["original"] for x in vodexport.view(S)["videos"] if x["pid"] == pid] == [True])

# the YouTube watermark isn't drawn on it twice
exports.long_watermark = lambda prefs=None: [{"kind": "text", "text": "@me"}]
rec2, out2, wd2, pid2 = recording("saturday")
autoexport.swap(S, entry(rec2, out2, wd2)["id"], pid2)
m = next(p for p in S.projects.values() if p["video"] == out2)
check("a finished video with the watermark on it doesn't get it again", vodexport.options_for(m, {})["marks"] == []
      and vodexport.options_for({"workdir": wd2, "video": rec2, "duration": 20}, {})["marks"] != [])
exports.long_watermark = lambda prefs=None: []

# when the recording stays
rec3, out3, wd3, pid3 = recording("sunday")
e3 = entry(rec3, out3, wd3, choices={"size": "720"})
autoexport.swap(S, e3["id"], pid3)
check("exported smaller, with segments to cut: the recording stays, so they keep its full size", vodexport.listed(S.projects.get(pid3)))
rec4, out4, wd4, pid4 = recording("monday")
e4 = entry(rec4, out4, wd4)
S.projects[pid4]["vod_preview_job"] = "busy"
S.jobs["busy"] = {"id": "busy", "status": "running"}
autoexport.swap(S, e4["id"], pid4)
check("something running on it: it stays for now", vodexport.listed(S.projects.get(pid4)))
S.jobs["busy"]["status"] = "done"
check("... and gives its place up the next time Clip Radar opens", autoexport.tidy(S) == 1 and pid4 not in S.projects)
rec5, out5, wd5, pid5 = recording("tuesday")
subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-i", MASTER, "-t", "8", "-c", "copy", out5], check=True)
autoexport.swap(S, entry(rec5, out5, wd5)["id"], pid5)
check("an export of another length never replaces it", vodexport.listed(S.projects.get(pid5)))
rec6, out6, wd6, pid6 = recording("wednesday")
os.remove(out6)
autoexport.swap(S, entry(rec6, out6, wd6)["id"], pid6)
check("nor does one that isn't there", vodexport.listed(S.projects.get(pid6)))

S.SHUTTING_DOWN[0] = True
print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.stdout.flush()
os._exit(1 if failures else 0)
