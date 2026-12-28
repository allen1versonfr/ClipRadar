"""
Unit tests for 3.11 storage locations: defaults that change nothing on upgrade, checking a folder
can be used, a drive that isn't plugged in, older project folders still found, downloads and clips
in their own folders, clearing temporary files safely, and memory readings.

  python tests/test_locations.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
BASE = tempfile.mkdtemp(prefix="vc_loc_")
os.environ["CLIPRADAR_DATA"] = os.path.join(BASE, "data")
os.environ["CLIPRADAR_WORK"] = os.path.join(BASE, "projects")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402
import locations as L  # noqa: E402
import paths  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


paths.ensure_dirs()
check("defaults: where things always went", L.path("projects") == str(paths.WORKROOT) and L.path("downloads") == ""
      and L.path("clips") == "" and L.path("logs") == str(paths.DATA_DIR))
wd = os.path.join(L.path("projects"), "vod_1")
check("by default the video and clips stay in the project folder",
      L.download_dir(wd) == wd and L.clips_dir(wd) == os.path.join(wd, "tiktok"))

# checking folders
check("a writable folder is fine", L.check(os.path.join(BASE, "new", "place"))["ok"] and os.path.isdir(os.path.join(BASE, "new", "place")))
check("a relative path is refused", not L.check("clips")["ok"])
ro = os.path.join(BASE, "ro")
os.makedirs(ro)
os.chmod(ro, 0o500)
if os.name != "nt" and os.geteuid() != 0:
    check("a folder it can't write to is refused", not L.check(ro)["ok"] and "can't write" in L.check(ro)["error"])
check("free space is reported", (L.check(BASE)["free"] or 0) > 0)

# saving
dl, cl = os.path.join(BASE, "dl"), os.path.join(BASE, "clips")
r = L.save({"downloads": dl, "clips": cl})
check("downloads and clips can have their own folders", r["ok"] and L.download_dir(wd) == os.path.join(dl, "vod_1")
      and L.clips_dir(wd) == os.path.join(cl, "vod_1"))
r = L.save({"temp": "relative/path"})
check("a bad folder is refused, the rest kept", not r["ok"] and "temp" in r["errors"] and L.path("downloads") == dl)
L.save({"clips": ""})
check("back to the default", L.path("clips") == "")

# a drive that isn't there
real = L._drive_present
L._drive_present = lambda p: not p.startswith(os.path.join(BASE, "usb"))
L.save({"clips": os.path.join(BASE, "fine")})
L._drive_present = lambda p: not p.startswith(os.path.join(BASE, "fine"))
r = L.resolve("clips")
check("a drive that's unplugged: default for now, and says so", r["path"] == "" and not r["ok"] and "isn't available" in r["problem"]
      and L.problems() and L.problems()[0]["key"] == "clips")
L._drive_present = real
check("plugged back in: used again", L.resolve("clips")["ok"] and L.path("clips") == os.path.join(BASE, "fine"))
L.save({"clips": ""})

# moving the Projects folder: older projects are still found
old_root = L.path("projects")
os.makedirs(os.path.join(old_root, "old_project"), exist_ok=True)
new_root = os.path.join(BASE, "projects2")
L.save({"projects": new_root})
check("projects folder moved; the old one is still searched", L.path("projects") == new_root
      and L.project_roots()[:2] == [new_root, old_root], L.project_roots())

# downloads location: found by the engine and counted in storage
pdir = os.path.join(new_root, "yt_abc")
os.makedirs(pdir)
engine._save_meta(pdir, title="x", source="https://youtu.be/abcdefghijk")
os.makedirs(L.download_dir(pdir), exist_ok=True)
with open(os.path.join(L.download_dir(pdir), "vod.mp4"), "wb") as f:
    f.write(b"\0" * 5000)
check("the engine finds a video in the downloads folder", engine.project_video(pdir) == os.path.join(dl, "yt_abc", "vod.mp4"))
st = engine.storage_summary(new_root)
check("storage counts downloads kept elsewhere", st["vods"]["count"] == 1 and st["vods"]["bytes"] == 5000, st)
res = engine.delete_vods(new_root)
check("delete VODs removes them there too", res["deleted"] == 1 and not os.path.exists(os.path.join(dl, "yt_abc", "vod.mp4")), res)

# clearing temporary files
t1 = L.temp_dir("proj", "preview")
open(os.path.join(t1, "p.mp4"), "wb").write(b"\0" * 1000)
busy = L.temp_dir("live_now", "segments")
open(os.path.join(busy, "seg.ts"), "wb").write(b"\0" * 1000)
r = L.clear_temp(keep=(os.path.dirname(busy),))
check("clear temporary files: previews go, a running live buffer stays", r["freed"] >= 1000 and not os.path.exists(t1)
      and os.path.exists(os.path.join(busy, "seg.ts")), r)
part = os.path.join(dl, "yt_old")
os.makedirs(part, exist_ok=True)
pf = os.path.join(part, "vod.mp4.part")
open(pf, "wb").write(b"x")
os.utime(pf, (time.time() - 3 * 86400, time.time() - 3 * 86400))
fresh = os.path.join(part, "vod.f1.mp4.part")
open(fresh, "wb").write(b"x")
check("old half-finished downloads are found, recent ones left", L.stale_partials([dl]) == [pf], L.stale_partials([dl]))
# 6.44.0: and TwitchDownloader's unfinished chat, in a project folder
cproj = os.path.join(dl, "chat_old")
os.makedirs(cproj, exist_ok=True)
cpf = os.path.join(cproj, "chat.part.json")
open(cpf, "w").write("{")
os.utime(cpf, (time.time() - 3 * 86400, time.time() - 3 * 86400))
check("an old unfinished chat download is found too", cpf in L.stale_partials([dl]), L.stale_partials([dl]))

# exported VODs and segment exports: folders of their own, next to the project folders unless chosen (5.0)
proj = L.path("projects")
check("whole streams go to their own folder next to the projects", L.vods_dir() == os.path.join(proj, "VODs"), L.vods_dir())
# 5.33.0: the streams recorded live and the exports, each in a folder of its own inside it
check("5.33.0: streams recorded live go in VODs › Recorded streams", L.recorded_dir() == os.path.join(proj, "VODs", "Recorded streams"), L.recorded_dir())
check("5.33.0: exports go in VODs › Exported VODs", L.exported_dir() == os.path.join(proj, "VODs", "Exported VODs"), L.exported_dir())
check("5.33.0: each can be opened by name", L.folder("recorded") == L.recorded_dir() and L.folder("exported") == L.exported_dir())
check("segment exports go to their own folder next to the projects", L.segments_dir() == os.path.join(proj, "Segments"), L.segments_dir())
check("neither is a clips folder", L.vods_dir() != L.clips_dir(os.path.join(proj, "x")) and L.segments_dir() != L.vods_dir())
os.makedirs(L.vods_dir(), exist_ok=True)
open(os.path.join(L.vods_dir(), "Stream (full VOD).mp4"), "wb").write(b"\0" * 100)
check("the VODs folder isn't taken for a project", all(os.path.basename(p_) != "VODs" for p_ in __import__("storage")._project_dirs(proj)))
mine = os.path.join(BASE, "my_vods")
r = L.save({"vods": mine})
check("VODs can be moved in Settings › Storage", r["ok"] and L.vods_dir() == mine, (r, L.vods_dir()))
check("5.33.0: and its two folders go with it", L.recorded_dir() == os.path.join(mine, "Recorded streams")
      and L.exported_dir() == os.path.join(mine, "Exported VODs"), (L.recorded_dir(), L.exported_dir()))
L.save({"vods": ""})
check("and put back to the default", L.vods_dir() == os.path.join(proj, "VODs"))
vv = {x["key"]: x for x in L.view(sizes=False)["locations"]}
check("Storage shows where they are even when not chosen", vv["vods"]["path"] == L.vods_dir() and not vv["vods"]["set"]
      and vv["segments"]["path"] == L.segments_dir(), vv["vods"])

# a read while a save replaces the file (Windows refuses it for a moment) is tried again, not taken as nothing chosen
L.save({"vods": mine})
import builtins  # noqa: E402
real_open, refused = builtins.open, [0]


def busy_open(f, *a, **k):
    if str(f).endswith("locations.json") and refused[0] < 2:
        refused[0] += 1
        raise PermissionError(13, "Access is denied")
    return real_open(f, *a, **k)


builtins.open = busy_open
try:
    got = L.vods_dir()
finally:
    builtins.open = real_open
check("a read refused for a moment is tried again", got == mine and refused[0] == 2, (got, refused))
L.save({"vods": ""})

v = L.view(sizes=True)
check("storage view lists every folder with free space", [x["key"] for x in v["locations"]] == list(L.KEYS)
      and all(x["free"] for x in v["locations"]))
m = L.memory()
check("memory is read", m["total"] is None or (m["total"] > 0 and 0 <= (m["free"] or 0) <= m["total"]), m)

# 5.45.0: VODs › Recorded streams and Exported VODs can be emptied from Settings › Storage
import storage  # noqa: E402
rec = os.path.join(BASE, "rec")
os.makedirs(os.path.join(rec, "streamer"), exist_ok=True)
for n in ("streamer/a.mp4", "streamer/a.srt", "b.ts", "in use.mp4"):
    with open(os.path.join(rec, n), "wb") as f:
        f.write(b"x" * 1000)
u = storage.folder_use(rec)
check("5.45.0: a folder's videos are counted, and every file's size", u["count"] == 3 and u["bytes"] == 4000, u)
r = storage.delete_folder(rec, keep=[os.path.join(rec, "in use.mp4")])
left = sorted(os.listdir(rec))
check("5.45.0: emptied, all but a video in use, and the empty folders inside it; the folder itself stays",
      r["deleted"] == 2 and r["freed"] == 3000 and left == ["in use.mp4"], (r, left))

# 5.45.0: a Recent row taken off the list stays off until it's opened again; nothing is deleted
rr = os.path.join(BASE, "recent_root")
for name, src in (("vod_a", "https://www.twitch.tv/videos/1"), ("vod_b", "https://www.twitch.tv/videos/2")):
    os.makedirs(os.path.join(rr, name), exist_ok=True)
    with open(os.path.join(rr, name, "vod.mp4"), "wb") as f:
        f.write(b"x" * 2048)
    engine._save_meta(os.path.join(rr, name), source=src, title=name)
before = [r["source"] for r in storage.recent_projects(rr)]
n = storage.hide_recent(rr, "https://www.twitch.tv/videos/1")
after = [r["source"] for r in storage.recent_projects(rr)]
check("5.45.0: Remove takes it off Recent and keeps its files", n == 1 and len(before) == 2
      and after == ["https://www.twitch.tv/videos/2"] and os.path.isfile(os.path.join(rr, "vod_a", "vod.mp4")), (before, after))
time.sleep(1.1)
engine._save_meta(os.path.join(rr, "vod_a"), title="vod_a")       # opened again
check("... and opening it again puts it back", "https://www.twitch.tv/videos/1" in [r["source"] for r in storage.recent_projects(rr)])

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
