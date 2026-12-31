"""
Recorded streams and exported VODs on disk (6.56.0, issue 213).

- Settings › Storage lists each video and deletes the one asked for with its subtitles, never anything else, also while live
- a video open in another program, or here, says so; one Clip Radar is working on isn't deleted
- exporting again replaces the last export of the same video once the new one is finished, and only that one
- an export's name keeps the time readable, as the recording's has it

  python tests/test_storage_files.py     (needs FFmpeg)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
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

import engine  # noqa: E402
import live_glue  # noqa: E402
import locations  # noqa: E402
import server  # noqa: E402
import vodexport  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def write(path, data=b"x" * 1000):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


srv, url = server.start()


def api(path, body=None):
    req = urllib.request.Request(url.rstrip("/") + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


locations.save({"vods": tempfile.mkdtemp(prefix="vc_test_")})
rec, out = locations.recorded_dir(), locations.exported_dir()

# ---- one video at a time
a, b = write(os.path.join(rec, "a.mp4")), write(os.path.join(rec, "b.mp4"))
srt, other = write(os.path.join(rec, "a.srt")), write(os.path.join(rec, "a.mkv"))
os.utime(b, (1e9, 1e9))
outside = write(os.path.join(os.path.dirname(rec), "outside.mp4"))
rows = {r["file"]: r for r in api("/api/storage/files?what=recorded")[1]["files"]}
check("every video is listed, with its subtitles in its size", set(rows) == {"a.mp4", "b.mp4", "a.mkv"} and rows["a.mp4"]["bytes"] == 2000
      and rows["b.mp4"]["bytes"] == 1000, rows)
check("the newest is first", api("/api/storage/files?what=recorded")[1]["files"][-1]["file"] == "b.mp4")
check("other folders can't be listed", api("/api/storage/files?what=..")[0] == 400)
for bad in ("../outside.mp4", outside, "a.srt", "none.mp4", "."):
    code, _ = api("/api/delete", {"what": "recorded", "file": bad})
    check(f"only a listed video can be deleted ({os.path.basename(bad)})", code == 404 and os.path.isfile(outside) and os.path.isfile(srt), code)
check("nor one of the clips", api("/api/delete", {"what": "clips", "file": "a.mp4"})[0] == 404 and os.path.isfile(a))

# ---- 6.63.0: what's typed for a clip is kept with it, so scheduling and Post selected send it
server.queue.append({"id": "typed", "pid": "p", "clip_id": 1, "status": "done", "title": "Old", "post": "Old #fyp", "path": outside, "start": 0, "end": 9})
api("/api/post_text", {"item": "typed", "caption": " New words #fyp "})
api("/api/post_text", {"item": "typed", "title": "New title", "description": "About it"})
it = server.queue[-1]
check("a caption typed in Exports is the clip's caption", it["post"] == "New words #fyp" and it["yt_text"] == {"title": "New title", "description": "About it"}, it)
check("a clip that's gone is refused", api("/api/post_text", {"item": "none", "caption": "x"})[0] == 400)
server.queue.pop()

server.projects["p"] = {"video": a, "workdir": os.path.join(WORK, "p"), "clips": [], "title": "a"}
check("one open here says so", api("/api/storage/files?what=recorded")[1]["files"][0]["open"] in (["Clip Radar"], [])
      and {r["file"]: r["open"] for r in api("/api/storage/files?what=recorded")[1]["files"]}["a.mp4"] == ["Clip Radar"])
with patch.object(vodexport, "busy", lambda S, pid, pr: pid == "p"):
    code, r = api("/api/delete", {"what": "recorded", "file": "a.mp4"})
check("one Clip Radar is working on isn't deleted", code == 409 and os.path.isfile(a), (code, r))
with patch.object(live_glue, "live_active", lambda: "live"):
    check("Delete all still waits for live clipping", api("/api/delete", {"what": "recorded"})[0] == 409 and os.path.isfile(a))
    code, r = api("/api/delete", {"what": "recorded", "file": "a.mp4"})
check("one video goes with its subtitles while live, and nothing else does", code == 200 and (r["deleted"], r["freed"]) == (1, 2000)
      and sorted(os.listdir(rec)) == ["a.mkv", "b.mp4"], (code, r, os.listdir(rec)))
check("and it's closed here", "p" not in server.projects)

if sys.platform == "win32":         # elsewhere an open file can be deleted, and which program has it isn't asked
    write(os.path.join(rec, "b.srt"))
    p = subprocess.Popen([sys.executable, "-c", f"f = open({b!r}, 'rb'); print('open', flush=True); input()"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    p.stdout.readline()
    who = {r["file"]: r["open"] for r in api("/api/storage/files?what=recorded")[1]["files"]}
    code, r = api("/api/delete", {"what": "recorded", "file": "b.mp4"})
    check("one open in another program names it, and stays with its subtitles", len(who["b.mp4"]) == 1 and "pid" not in who["b.mp4"][0]
          and r["deleted"] == 0 and r["failed"] and {"b.mp4", "b.srt"} <= set(os.listdir(rec)), (who, r))
    p.communicate("\n")

# ---- exporting again
src = os.path.join(tempfile.mkdtemp(prefix="vc_test_"), "v.mp4")
subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:r=10:d=6", "-f", "lavfi", "-i",
                "sine=d=6", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", src], check=True)


def project(pid, title):
    wd = os.path.join(WORK, pid)
    os.makedirs(wd, exist_ok=True)
    engine._save_meta(wd, source=src, title=title, duration=6.0)
    server.projects[pid] = {"video": src, "workdir": wd, "title": title, "info": engine.probe(src), "clips": [], "chat": [], "duration": 6.0}


def export(pid):
    job = server.new_job("vodexport")
    try:
        r = vodexport.run_export(server, job, pid, vodexport.options_for(server.projects[pid], {"captions": "off"}))
    except BaseException:
        job["status"] = "error"             # as the app's own job runner does: its file name is free again
        raise
    job["status"] = "done"
    return r, "\n".join(job["log"])


T = "meily stream 12/28/2026 10:12 PM"
N = "meily stream 12\u221528\u22152026 10-12 PM (full VOD).mp4"
project("one", T)
r1, _ = export("one")
check("the time in its name reads as the recording's does", r1["name"] == N and os.listdir(out) == [N], r1["name"])
write(os.path.join(out, N), open(r1["path"], "rb").read() + b"\0" * 5000)        # the first one, told apart
before = os.path.getsize(r1["path"])
r2, log = export("one")
check("the second takes the first one's place", os.listdir(out) == [N] and r2["path"] == r1["path"] and r2["name"] == N
      and os.path.getsize(r2["path"]) != before and "replaced the earlier export" in log
      and server.projects["one"]["vod_out"] == r2["path"], (os.listdir(out), r2, log))
project("two", T)
r3, _ = export("two")
two = N.replace(".mp4", " (2).mp4")
check("another stream with the same title replaces nothing", sorted(os.listdir(out)) == sorted([N, two]) and r3["name"] == two, os.listdir(out))
r4, _ = export("two")
check("exported again, it replaces its own", sorted(os.listdir(out)) == sorted([N, two]) and r4["name"] == two, os.listdir(out))
with patch.object(vodexport, "render_range", side_effect=RuntimeError("stopped")):
    try:
        export("one")
    except RuntimeError:
        pass
check("an export that fails leaves the last one", os.path.isfile(r2["path"]) and sorted(os.listdir(out)) == sorted([N, two]), os.listdir(out))
real = os.replace
with patch.object(vodexport.os, "replace", lambda s, d: real(s, d) if d != r2["path"] else (_ for _ in ()).throw(PermissionError("open"))):
    r5, log = export("one")
check("one open in a player stays, and the new one is kept beside it", os.path.isfile(r2["path"]) and r5["name"] == N.replace(".mp4", " (3).mp4")
      and os.path.isfile(r5["path"]) and "open in another program" in log, (r5, log))
time.sleep(0.05)

print("FAILED: " + "; ".join(failures) if failures else "All good.")
sys.stdout.flush()
os._exit(1 if failures else 0)
