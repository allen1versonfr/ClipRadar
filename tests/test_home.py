"""
Home's list and counts (src/home.py, 6.21.0): the loudness line and picture saved with a video, the picture route, which
finished clips count as ready to post, scheduled posts, and posts in the last 7 days.

  python tests/test_home.py
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import home  # noqa: E402
import performance  # noqa: E402
import server  # noqa: E402
import storage  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- the signal and the picture
score = np.zeros(3600, dtype=np.float32)
score[1800:1810] = 9.0
clips = [{"start": 1795, "end": 1815, "quality": 70, "thumb": "/files/ab/thumbs/t_1.jpg"},
         {"start": 100, "end": 130, "quality": 90, "thumb": "/files/ab/thumbs/t_2.jpg", "state": "skipped"},
         {"start": 3590, "end": 3610, "quality": 40, "thumb": "", "state": "kept"},
         {"start": 900, "end": 910, "kind": "gem"}]
sig = server.home_signal(score, 3600, clips)
check("the signal is 120 levels from 0 to 100, loudest where the stream was", len(sig["v"]) == 120 and max(sig["v"]) == 100
      and sig["v"].index(100) == 60 and min(sig["v"]) == 0, sig["v"][55:65])
check("clips are marked where they are; skipped ones and quiet gems aren't, and one past the end stays inside",
      sig["clips"] == [60, 119], sig["clips"])
check("it survives being saved as JSON", json.loads(json.dumps(sig)) == sig)
check("a silent stream is flat, not broken", set(server.home_signal(np.zeros(500), 500, [])["v"]) == {0})
check("a score that isn't a number doesn't break it", len(server.home_signal(np.array([np.nan, 1, 2, np.inf]), 4, [])["v"]) == 4)
check("nothing to draw for an empty analysis", server.home_signal(np.zeros(0), 0, []) == {})
check("the picture is the best clip's", server.home_cover(clips) == "t_2.jpg", server.home_cover(clips))
check("no clips, no picture named", server.home_cover([]) == "")

# ---------------------------------------------------------------- the list and the picture route
srv, url = server.start(7993)
PORT = srv.server_address[1]      # the one it got: another run may have 7993


def get(path):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
    c.request("GET", path, headers={"Host": f"127.0.0.1:{PORT}"})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, r.getheader("content-type") or "", data


root = server.WORKROOT


def project(name, thumbs=(), **meta):
    d = os.path.join(root, name)
    os.makedirs(os.path.join(d, "thumbs"))
    src = os.path.join(d, "v.mp4")
    open(src, "wb").close()
    for i, t in enumerate(thumbs):
        with open(os.path.join(d, "thumbs", t), "wb") as f:
            f.write(b"\xff\xd8" + bytes([i]))
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(dict({"title": name, "source": src, "local": True, "duration": 60, "updated": time.time()}, **meta), f)
    return d


try:
    project("new", ["t_1.jpg", "t_2.jpg"], cover="t_2.jpg", signal=sig)
    project("old", ["frame_1.jpg", "t_5.jpg"])
    project("bare")
    project("odd", ["t_9.jpg"], cover="../meta.json")
    rows = {r["title"]: r for r in json.loads(get("/api/recent")[2])}
    check("every video is listed, its folder on this PC not sent", len(rows) == 4 and not any("workdir" in r or "cover" in r for r in rows.values()), rows)
    check("the signal comes with it, and an older video says it has none", rows["new"]["signal"] == sig and rows["old"]["signal"] is None)
    code, kind, data = get(rows["new"]["thumb"])
    check("the picture is the named one", code == 200 and kind == "image/jpeg" and data == b"\xff\xd8\x01", (code, kind))
    check("a video from before uses a clip's picture, not a full frame", get(rows["old"]["thumb"])[2] == b"\xff\xd8\x01")
    check("no pictures: none offered", rows["bare"]["thumb"] == "")
    check("a name that points outside the pictures folder is never used", get(rows["odd"]["thumb"])[2] == b"\xff\xd8\x00", rows["odd"]["thumb"])
    home._folders.clear()                    # the app restarted under an open page
    check("the picture still comes after a restart", get(rows["new"]["thumb"])[0] == 200)
    check("one that isn't there is a 404", get("/api/recent/thumb/deadbeef")[0] == 404)

    # ------------------------------------------------------------ the counts
    now = time.time()
    with server.queue_lock:
        server.queue.extend([
            {"id": "a", "status": "done"},
            {"id": "b", "status": "done", "posts": {"tiktok": {"state": "needed"}}},
            {"id": "c", "status": "done", "tiktok": {"state": "done"}},
            {"id": "d", "status": "done", "sched": {"tiktok": {"id": "p1", "state": "scheduled", "slot": now + 60, "go": now + 60}}},
            {"id": "e", "status": "done", "sched": {"tiktok": {"id": "p2", "state": "removed", "slot": now}}},
            {"id": "f", "status": "queued"},
            {"id": "g", "status": "done", "sched": {"shorts": {"id": "p3", "state": "handed", "slot": now + 60}}},
            {"id": "h", "status": "error"}])
    try:
        performance._load()["posts"].update({f"tiktok:{i}": {"platform": "tiktok", "posted_at": now - d * 86400} for i, d in enumerate((1, 6, 8, 40))})
        got = home.overview()
    finally:
        with server.queue_lock:
            server.queue.clear()
    check("ready to post: finished, not sent anywhere, and not due to be", got["ready"] == 2, got)
    check("scheduled: waiting here or already handed to the site", got["scheduled"] == 2, got)
    check("posted: the last 7 days only", got["posted"] == 2, got)
    check("storage.cover_file says nothing for a folder that's gone", storage.cover_file(os.path.join(root, "nope"), "t_1.jpg") == "")
finally:
    server.SHUTTING_DOWN[0] = True
    srv.shutdown()

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.stdout.flush()
os._exit(1 if failures else 0)
