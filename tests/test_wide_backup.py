"""
6.35.0: horizontal backups (src/widebackup.py), and horizontal compilations that use them. The real server and queue,
real FFmpeg, and a short made-up stream.

  - on by default; a clip that renders gets a wide copy: 16:9, the clip's own cut, as the stream was (6.36.0): nothing muted,
    no sounds, volume, watermark or colours of the clip in it. A compilation puts them back on, so its mutes are never lost
  - 6.35.0's backups, with the edits in them, are made again; one whose edits aren't known never goes in a compilation
  - the same cut rendered again shares it; a wide clip, or one with a YouTube edit, gets none; the size picked is used
  - Delete VODs and the cleanup of finished VODs wait for one that's still to be saved; off, nothing waits
  - a horizontal compilation: wide from the backup, from the YouTube edit or from the stream, else on a blurred background
  - a clip deleted since still goes in, from its backup; a render whose project no longer has the clip isn't made wide

  python tests/test_wide_backup.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
DATA = os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
os.environ["CLIPRADAR_TEST"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import cleanup  # noqa: E402
import compilation  # noqa: E402
import engine  # noqa: E402
import exports  # noqa: E402
import gamehold  # noqa: E402
import ledger  # noqa: E402
import locations  # noqa: E402
import server  # noqa: E402
import widebackup  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def until(fn, secs=60):
    end = time.time() + secs
    while time.time() < end and not fn():
        time.sleep(0.1)
    return fn()


def ff(*args):
    return subprocess.run([engine.ffmpeg(), "-v", "info", "-nostdin", *args], capture_output=True, text=True, check=True).stderr


def loud(path, a, b):
    """The loudest sound between two times, in dB."""
    m = re.search(r"max_volume: (-?[\d.]+|-inf) dB", ff("-ss", str(a), "-t", str(b - a), "-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"))
    return -200.0 if not m or m.group(1) == "-inf" else float(m.group(1))


def pixel(path, t, x, y):
    """One pixel's (red, green, blue), x and y as fractions of the frame."""
    p = subprocess.run([engine.ffmpeg(), "-v", "error", "-ss", str(t), "-i", path, "-frames:v", "1", "-vf",
                        f"crop=4:4:iw*{x}:ih*{y},scale=1:1,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return tuple(p.stdout[:3])


# the left third is red and the right third blue, which a tall crop of the middle (green) loses
work = tempfile.mkdtemp(prefix="vc_test_")
vod = os.path.join(work, "stream.mp4")
subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=0x00c000:s=1920x1080:r=30:d=40", "-f", "lavfi", "-i", "sine=f=440:r=44100:d=40",
                "-vf", "drawbox=x=0:w=640:h=1080:color=red:t=fill,drawbox=x=1280:w=640:h=1080:color=blue:t=fill", "-c:v", "libx264",
                "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", vod], check=True)
srv, url = server.start(7989)


def api(path, body=None):
    req = urllib.request.Request(url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as f:
            return json.loads(f.read())
    except urllib.error.HTTPError as e:
        return {"status": e.code, **json.loads(e.read() or b"{}")}


job = api("/api/analyze", {"source": vod, "count": 3, "events": False})["job"]
until(lambda: api(f"/api/job/{job}")["status"] != "running", 120)
pid = api(f"/api/job/{job}")["result"]["pid"]
pr = server.projects[pid]
# four clips of its own, whatever was found in it: the second has a mute put on it in Moments
pr["clips"][:] = [{"id": i, "rank": i, "start": s, "end": s + 3.0, "at": s, "peak": s, "title": f"Clip {i}", "kind": "hype", "state": "kept", "words": [],
                   "manual": True} for i, s in ((1, 2.0), (2, 8.0), (3, 14.0), (4, 20.0))]
pr["clips"][1]["check"] = {"fixes": [{"id": "f1", "kind": "mute", "span": [9.0, 10.0]}]}
server.save_project(pid)
FULL = {"layout": "full", "captions": False, "hw_encode": False}


seen = []                              # the renders whose backup has been asked for (a moment after the clip says done)
real_want = widebackup.want
widebackup.want = lambda it: (real_want(it), seen.append(it["id"]))


def render(i, opts=None, **more):
    d = pr["clips"][i - 1]
    r = api("/api/queue/add", {"pid": pid, "clip": {k: d[k] for k in ("id", "rank", "start", "end", "title", "gain") if k in d}, "opts": dict(FULL, **(opts or {})), **more})
    until(lambda: all(x["status"] == "error" or x["id"] in seen for x in server.queue), 120)
    return next(x for x in server.queue if x["id"] == r["id"])


settled = lambda: until(lambda: not widebackup._read()["want"], 90)      # noqa: E731
check("on by default, 1080p and balanced", exports.load()["wide_backup"] == {"on": True, "size": 1080, "quality": "balanced"})
check("nonsense is refused", exports.clean({"wide_backup": {"size": 5, "quality": "x", "on": False}})["wide_backup"] == {"on": False, "size": 1080, "quality": "balanced"})

one = render(1)
settled()
made = widebackup.files()
check("a clip that renders gets a backup, in VODs, Horizontal backups", one["status"] == "done" and one["id"] in made
      and os.path.dirname(made[one["id"]]) == locations.folder("backups"), (one.get("error"), made))
i = engine.probe(made[one["id"]])
check("wide, and as long as the clip", (i["width"], i["height"]) == (1920, 1080) and abs(i["duration"] - 3) < 0.2, i)
left, right = pixel(made[one["id"]], 1, 0.1, 0.5), pixel(made[one["id"]], 1, 0.9, 0.5)
check("it shows the sides the vertical clip lost", left[0] > 180 > left[2] + 60 and right[2] > 180 > right[0] + 60, (left, right))
check("it isn't in Exports", len(api("/api/queue")["items"]) == 1)

two = render(2)
settled()
b2 = widebackup.files().get(two["id"], "")
check("what was muted in the clip isn't in its backup", b2 and abs(loud(b2, 1.2, 1.8) - loud(b2, 0.2, 0.8)) < 1.5, b2 and (loud(b2, 1.2, 1.8), loud(b2, 0.2, 0.8)))
source_db = loud(vod, 8.2, 8.8)
check("and it's as loud as the stream", b2 and abs(loud(b2, 0.2, 0.8) - source_db) < 1.5, (loud(b2, 0.2, 0.8), source_db))
e = widebackup.edits(b2, two["id"])
check("the mute is noted beside it", e and [[round(x[0], 1), round(x[1], 1), x[2]] for x in e["censor"]] == [[1.0, 2.0, "mute"]], e)

# everything at once on the same cut: black and white, its own mute, a sound, quieter, a watermark
api("/api/export", {"watermark": {"on": True, "marks": [{"kind": "text", "text": "MARK", "pos": "c", "size": 300, "opacity": 100}]}})
pr["clips"][1]["check"] = {"fixes": [{"id": "f1", "kind": "bleep", "span": [10.0, 10.5]}]}
pr["clips"][1].update(gain=-6.0, sfx=[{"t": 8.5, "s": "boom"}])
server.save_project(pid)
busy = render(2, {"look": "bw", "look_amount": 100, "sfx": "manual"})
settled()
raw = widebackup.files().get(busy["id"], "")
check("a render of the same cut with other edits shares the backup, each with its own noted", raw == b2
      and widebackup.edits(b2, two["id"]) == e and widebackup.edits(raw, busy["id"])["censor"][0][2] == "bleep", (raw, b2, busy.get("error")))
px = pixel(raw, 1, 0.1, 0.5)
check("no colours, watermark, volume or sound of the clip in it", px[0] > 180 > px[2] + 60 and abs(loud(raw, 0.2, 2.8) - loud(vod, 8.2, 10.8)) < 1.5
      and max(pixel(raw, 1, 0.5, 0.5)[0], pixel(raw, 1, 0.5, 0.5)[2]) < 60, (px, loud(raw, 0.2, 2.8), pixel(raw, 1, 0.5, 0.5)))
done = os.path.join(work, "done.mp4")
note = widebackup.edits(raw, busy["id"])
widebackup.finish(raw, note, done)
px = pixel(done, 1, 0.1, 0.5)
check("finished for a compilation, they're on it", max(px) - min(px) < 25 and note["gain"] == -6.0 and bool(note["sfx"])
      and note["export"]["watermark"]["on"], (px, note["gain"], note["sfx"], note["export"]["watermark"]))
api("/api/export", {"watermark": {"on": False, "marks": []}})
with server.queue_lock:
    server.queue.remove(busy)
os.remove(busy["path"])
pr["clips"][1]["check"] = {"fixes": [{"id": "f1", "kind": "mute", "span": [9.0, 10.0]}]}
pr["clips"][1].update(gain=0)
pr["clips"][1].pop("sfx")
server.save_project(pid)

# 6.35.0's, with the edits in it: made again at the next start
with widebackup._lock:
    d = widebackup._read()
    d["made"].pop(busy["id"])
    d["made"][two["id"]] = dict({k: v for k, v in d["made"][two["id"]].items() if k != "edits"}, sig=widebackup._sig_635(two))
    widebackup._write(d)
with open(b2, "wb") as f:
    f.write(b"old")
widebackup.renew()
settled()
b2 = widebackup.files().get(two["id"], "")
check("a backup from 6.35.0 is made again without the clip's edits", b2 and os.path.getsize(b2) > 1000 and abs(loud(b2, 1.2, 1.8) - source_db) < 1.5
      and len(os.listdir(locations.folder("backups"))) == 2, (b2, os.listdir(locations.folder("backups"))))
widebackup.renew()
check("once", widebackup.waiting() == 0)

# what's censored can't be worked out: the backup is kept, and stays out of compilations
real_edits = widebackup._edits


def cannot(*a):
    raise RuntimeError("the speech model couldn't run")


widebackup._edits = cannot
with widebackup._lock:
    was_made = widebackup._read()
item = {k: two.get(k) for k in widebackup.KEEP}
widebackup.save(item)
check("one whose censoring isn't known is kept but not used", two["id"] not in widebackup.files() and os.path.isfile(b2))
widebackup._edits = real_edits
widebackup._write(was_made)
again = render(1, {"caption_size": 130})
check("the same cut rendered again shares its backup", settled() and widebackup.files().get(again["id"]) == made[one["id"]]
      and len(os.listdir(locations.folder("backups"))) == 2, os.listdir(locations.folder("backups")))
wide = render(3, youtube=True)
settled()
check("a clip with a YouTube edit gets none", wide["id"] not in widebackup.files() and not any(
    x["platform"] == "youtube" and x["id"] in widebackup.files() for x in server.queue))

# ---- waiting for a game, and what waits for it
game, real_make, began = [False], widebackup.clean, []


def game_opens(item, out, check, progress):
    began.append(item["id"])
    game[0] = True
    check()


widebackup.clean = game_opens
# (only the backups see this game: the clip itself has to render)
was, gamehold.why = gamehold.why, lambda task="": "game" if game[0] and sys._getframe(1).f_code.co_name in ("_loop", "check") else ""
api("/api/export", {"wide_backup": {"on": True, "size": 720, "quality": "small"}})
four = render(4)
until(lambda: began)
time.sleep(1)
widebackup.clean = real_make
check("it stops when a game opens, and waits for it to close", began == [four["id"]] and widebackup.waiting() == 1 and four["id"] not in widebackup.files())
r = api("/api/delete", {"what": "vods"})
check("Delete VODs says a backup is still to be saved", r.get("status") == 409 and "1 horizontal backup is" in r.get("error", ""), r)
check("and what's in another folder doesn't", widebackup.waiting(tempfile.gettempdir() + "-other") == 0 and widebackup.waiting(pr["workdir"]) == 1)
real_vod = os.path.join(pr["workdir"], "vod.mp4")
with open(real_vod, "wb") as f:
    f.write(b"x" * 2000)
v = lambda: cleanup.vod_verdict(pr["workdir"], [dict(x) for x in server.queue], set(), 0, time.time() + 9)      # noqa: E731
check("the cleanup of finished VODs waits too", v().startswith("horizontal backups"), v())
api("/api/export", {"wide_backup": {"on": False, "size": 720, "quality": "small"}})
check("switched off, nothing waits any more", widebackup.waiting() == 0 and widebackup._read()["want"] == [] and v() == "", v())
os.remove(real_vod)
gamehold.why = was
gamehold.mode[0] = "fast"

# ---- a horizontal compilation
ledger.catch_up(wait=True)
ledger.flush(30)
ids = {c["title"]: c["moment_id"] for c in compilation.clips(limit=0)["clips"]}
check("all four can go in one", sorted(ids) == ["Clip 1", "Clip 2", "Clip 3", "Clip 4"], ids)
all4 = [ids[f"Clip {n}"] for n in (1, 2, 3, 4)]
how = lambda m=all4, s="horizontal": [x["how"] for x in compilation.plan(m, "picked", s)["clips"]]      # noqa: E731
check("backups and a YouTube edit are wide; the other can be made from the stream", how() == ["wide", "wide", "wide", "remake"], how())
p = api("/api/compilation/plan", {"moments": all4, "order": "picked", "shape": "horizontal"})
check("the screen is told", [x["how"] for x in p["clips"]] == how() and "path" not in p["clips"][0], p)
tall = [engine.probe(x["path"]) for x in compilation.plan(all4, "picked", "vertical")["clips"]]
check("a vertical one takes the vertical clips", all(x["height"] > x["width"] for x in tall), [(x["width"], x["height"]) for x in tall])
steps = []
r = compilation.make(all4, "Wide", "picked", "horizontal", step=steps.append)
out = os.path.join(r["folder"], r["name"])
sides = [pixel(out, t, 0.1, 0.5) for t in (1, 4, 7, 10)]
check("every clip shows its left side", all(c[0] > 150 > c[1] + 60 for c in sides), sides)
check("it says when it makes one wide", any("wide from its stream (1 of 1)" in s for s in steps), steps)
check("off, that one isn't kept as a backup", four["id"] not in widebackup.files() and not [x for x in os.listdir(r["folder"]) if x.startswith(".")])
check("the mute is in the compilation", loud(out, 4.3, 4.7) < -50, loud(out, 4.3, 4.7))

# off the Exports list: put together from its project folder, its mute with it
api("/api/export", {"wide_backup": {"on": True, "size": 720, "quality": "small"}})
os.remove(b2)
with server.queue_lock:
    server.queue.clear()
check("one whose backup was deleted can be made again", how()[1] == "remake", how())
item = compilation._source(compilation.plan([all4[1]], "picked", "horizontal")["clips"][0]["render"])
check("from its project folder, with what was muted in it", item and item["video"] == vod and [list(x[:2]) for x in item["fix_spans"]] == [[9.0, 10.0]], item)
r = compilation.make(all4, "Wide", "picked", "horizontal")
b2 = widebackup.files().get(busy["id"], "")          # the newest render of that clip
check("on, it's kept as a backup this time, at the size picked", b2 and engine.probe(b2)["height"] == 720 and loud(b2, 1.2, 1.8) > -40, b2)
out = os.path.join(r["folder"], r["name"])
check("and the mute is still in the compilation", loud(out, 4.3, 4.7) < -50, loud(out, 4.3, 4.7))
os.remove(b2)
kept = pr["clips"].pop(1)
server.save_project(pid)
check("one whose project no longer has the clip isn't made wide: its mutes aren't known", how()[1] == "blur", how())
pr["clips"].insert(1, kept)
server.save_project(pid)

# the stream deleted
os.rename(vod, vod + ".gone")
check("with the stream gone: its backup, or a blurred background", how() == ["wide", "blur", "wide", "wide"], how())
r = compilation.make([all4[1], all4[0]], "Blurred", "picked", "horizontal")
out = os.path.join(r["folder"], r["name"])
edge, mid = pixel(out, 1, 0.1, 0.5), pixel(out, 1, 0.5, 0.5)
check("the vertical clip is on a blurred copy of itself, not black", max(edge) > 60 and max(edge) < max(mid), (edge, mid))
os.remove(one["path"])
os.remove(again["path"])
check("a clip deleted since still goes in, from its backup", ids["Clip 1"] in [c["moment_id"] for c in compilation.clips(limit=0)["clips"]]
      and compilation.clip_path(ids["Clip 1"]) == made[one["id"]])
use = api("/api/storage")["backups"]
check("Storage counts them", use["count"] == 2 and use["bytes"] > 0, use)
d = api("/api/delete", {"what": "backups"})
check("and deletes them", d.get("deleted") == 2 and widebackup.files() == {}, d)

server.SHUTTING_DOWN[0] = True
srv.shutdown()
ledger.stop(10)
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
