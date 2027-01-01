"""
6.35.0: horizontal backups (src/widebackup.py), and horizontal compilations that use them. The real server and queue,
real FFmpeg, and a short made-up stream.

  - on by default; a clip that renders gets a wide copy: 16:9, the clip's own cut, as the stream was (6.36.0): nothing muted,
    no sounds, volume, watermark or colours of the clip in it. Compilations are made of them as they are (6.38.0), then
    listened to and censored afresh; one that can't be listened to isn't made
  - 6.35.0's backups, with the edits in them, are made again
  - the same cut rendered again, or its YouTube edit, shares it; the size picked is used
  - Delete VODs and the cleanup of finished VODs wait for one that's still to be saved; off, nothing waits
  - a horizontal compilation: wide from the backup or from the stream, else a wide render, else on a blurred background
  - a clip deleted since still goes in, from its backup

  python tests/test_wide_backup.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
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
import whisper  # noqa: E402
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
# everything at once on the same cut: black and white, its own mute, a sound, quieter, a watermark
api("/api/export", {"watermark": {"on": True, "marks": [{"kind": "text", "text": "MARK", "pos": "c", "size": 300, "opacity": 100}]}})
pr["clips"][1]["check"] = {"fixes": [{"id": "f1", "kind": "bleep", "span": [10.0, 10.5]}]}
pr["clips"][1].update(gain=-6.0, sfx=[{"t": 8.5, "s": "boom"}])
server.save_project(pid)
busy = render(2, {"look": "bw", "look_amount": 100, "sfx": "manual"})
settled()
raw = widebackup.files().get(busy["id"], "")
check("a render of the same cut with other edits shares the backup", raw == b2, (raw, b2, busy.get("error")))
px = pixel(raw, 1, 0.1, 0.5)
check("no colours, watermark, volume or sound of the clip in it", px[0] > 180 > px[2] + 60 and abs(loud(raw, 0.2, 2.8) - loud(vod, 8.2, 10.8)) < 1.5
      and max(pixel(raw, 1, 0.5, 0.5)[0], pixel(raw, 1, 0.5, 0.5)[2]) < 60, (px, loud(raw, 0.2, 2.8), pixel(raw, 1, 0.5, 0.5)))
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
    d["made"][two["id"]] = dict(d["made"][two["id"]], sig=widebackup._sig_635(two))
    widebackup._write(d)
with open(b2, "wb") as f:
    f.write(b"old")
check("one with the edits in it isn't taken for a clean one", two["id"] in widebackup.files() and two["id"] not in widebackup.files(clean=True))
widebackup.renew()
settled()
b2 = widebackup.files().get(two["id"], "")
check("a backup from 6.35.0 is made again without the clip's edits", b2 and os.path.getsize(b2) > 1000 and abs(loud(b2, 1.2, 1.8) - source_db) < 1.5
      and len(os.listdir(locations.folder("backups"))) == 2, (b2, os.listdir(locations.folder("backups"))))
widebackup.renew()
check("once", widebackup.waiting() == 0)

again = render(1, {"caption_size": 130})
check("the same cut rendered again shares its backup", settled() and widebackup.files().get(again["id"]) == made[one["id"]]
      and len(os.listdir(locations.folder("backups"))) == 2, os.listdir(locations.folder("backups")))
wide = render(3, youtube=True)
settled()
both = [x["id"] for x in server.queue if x["clip_id"] == 3]
check("a clip and its YouTube edit share one", len(both) == 2 and len({widebackup.files().get(x) for x in both}) == 1 and wide["id"] in widebackup.files(), both)

# 6.71.0: read while the list was being saved, Windows refused it, and it looked as if nothing was waiting
read = threading.Thread(target=widebackup.waiting)
with widebackup._lock:
    read.start()
    read.join(0.5)
    check("what's waiting is read after a save, not during one", read.is_alive())
read.join(10)

# ---- waiting for a game, and what waits for it
game, real_make, began = [False], widebackup.make, []


def game_opens(item, out, check, progress):
    began.append(item["id"])
    game[0] = True
    check()


widebackup.make = game_opens
# (only the backups see this game: the clip itself has to render)
was, gamehold.why = gamehold.why, lambda task="": "game" if game[0] and sys._getframe(1).f_code.co_name in ("_loop", "check") else ""
api("/api/export", {"wide_backup": {"on": True, "size": 720, "quality": "small"}})
four = render(4)
until(lambda: began)
time.sleep(1)
widebackup.make = real_make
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
check("those with a backup use it; the other can be made from the stream", how() == ["wide", "wide", "wide", "remake"], how())
p = api("/api/compilation/plan", {"moments": all4, "order": "picked", "shape": "horizontal"})
check("the screen is told", [x["how"] for x in p["clips"]] == how() and "path" not in p["clips"][0]
      and p["shape"] == "horizontal" and p["censor"] == "mute", p)
check("Auto is horizontal when most can be shown as streamed", compilation.pick_shape(all4, "picked") == "horizontal")
tall = [engine.probe(x["path"]) for x in compilation.plan(all4, "picked", "vertical")["clips"]]
check("a vertical one takes the vertical clips", all(x["height"] > x["width"] for x in tall), [(x["width"], x["height"]) for x in tall])
steps = []
r = compilation.make(all4, "Wide", "picked", "horizontal", step=steps.append)
out = os.path.join(r["folder"], r["name"])
sides = [pixel(out, t, 0.1, 0.5) for t in (1, 4, 7, 10)]
check("every clip shows its left side", all(c[0] > 150 > c[1] + 60 for c in sides), sides)
check("it says when it makes one wide", any("wide from its stream (1 of 1)" in s for s in steps), steps)
check("off, that one isn't kept as a backup", four["id"] not in widebackup.files() and not [x for x in os.listdir(r["folder"]) if x.startswith(".")])
check("what was muted in the clip isn't in the compilation", loud(out, 4.3, 4.7) > -40, loud(out, 4.3, 4.7))

# ---- 6.38.0: censored afresh. The words are made up: this checks what's done with what was heard, not the listening
heard, real_hear, real_there = [], whisper.transcribe, whisper.whisper_available


def hear(audio, model, lang, *a, **kw):
    heard.append((round(len(audio) / 16000), model, lang))
    if len(heard) != 2:
        return [{"start": 0.5, "end": 0.9, "word": "hello"}]
    return [{"start": 0.5, "end": 0.9, "word": "what"}, {"start": 2.2, "end": 2.6, "word": "fuck"}]


whisper.transcribe, whisper.whisper_available = hear, lambda: True
r = compilation.make(all4, "Muted", "picked", "horizontal", censor="mute", model="tiny", lang="en")
out = os.path.join(r["folder"], r["name"])
check("every clip is listened to, with the speech model picked", heard == [(3, "tiny", "en")] * 4, heard)
check("the word found is muted, and nothing else", r["censored"] == 1 and loud(out, 5.3, 5.5) < -50 and loud(out, 4.3, 4.7) > -40
      and loud(out, 2.2, 2.6) > -40, (r["censored"], loud(out, 5.3, 5.5), loud(out, 4.3, 4.7)))
heard.clear()
r = compilation.make(all4, "Bleeped", "picked", "horizontal", censor="bleep")
check("or bleeped", r["censored"] == 1 and loud(os.path.join(r["folder"], r["name"]), 5.3, 5.5) > -40)
heard.clear()
r = compilation.make(all4, "All in", "picked", "horizontal", censor="off")
check("Leave in: nothing is listened to", heard == [] and r["censored"] == 0, heard)


def cannot(*a, **kw):
    raise RuntimeError("the model stopped")


whisper.transcribe = cannot
before = sorted(os.listdir(r["folder"]))
try:
    compilation.make(all4, "Unchecked", "picked", "horizontal", censor="mute")
    said = ""
except RuntimeError as e:
    said = str(e)
check("one that can't be listened to isn't made", "Clip 1" in said and "wasn't made" in said and sorted(os.listdir(r["folder"])) == before, said)
whisper.transcribe, whisper.whisper_available = real_hear, real_there

# off the Exports list: put together from its project folder, its mute with it
api("/api/export", {"wide_backup": {"on": True, "size": 720, "quality": "small"}})
os.remove(b2)
with server.queue_lock:
    server.queue.clear()
check("one whose backup was deleted can be made again", how()[1] == "remake", how())
item = compilation._source(compilation.plan([all4[1]], "picked", "horizontal")["clips"][0]["render"])
check("from its project folder", item and item["video"] == vod and item["start"] == 8.0, item)
r = compilation.make(all4, "Wide", "picked", "horizontal")
b2 = widebackup.files().get(busy["id"], "")          # the newest render of that clip
check("on, it's kept as a backup this time, at the size picked", b2 and engine.probe(b2)["height"] == 720 and loud(b2, 1.2, 1.8) > -40, b2)
os.remove(b2)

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
check("Storage counts them", use["count"] == 3 and use["bytes"] > 0, use)
d = api("/api/delete", {"what": "backups"})
check("and deletes them", d.get("deleted") == 3 and widebackup.files() == {}, d)
check("with neither a backup nor the stream, a wide render goes in, and it's said that its edits are on it", how() == ["blur", "edited", "blur"], how())

server.SHUTTING_DOWN[0] = True
srv.shutdown()
ledger.stop(10)
print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
