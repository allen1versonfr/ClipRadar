"""
6.76.0: what a result of the whole-stream search can do, through the app's own routes, on a made-up video.

  - /api/search and its next lines; the stream's video plays from any second (a range), and only an indexed stream's
  - a clip at a line: the closed stream is opened first, the clip covers that second, is in the ledger, and asking again
    gives the same clip, not a second one
  - several lines: each heard before they're handed back, one that can't be made is said and the rest still are
  - a stream whose video is gone is refused, and nothing is downloaded
  - Hear the rest opens the stream and starts its Deep scan
  - a compilation says which of its clips are still rendering

  python tests/test_streamsearch_clips.py     (needs FFmpeg)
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

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import acquire  # noqa: E402
import compilation  # noqa: E402
import engine  # noqa: E402
import ledger  # noqa: E402
import listening  # noqa: E402
import server as S  # noqa: E402
import streamsearch as ss  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


srv, url = S.start()


def ask(path, body=None, headers=None):
    req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(),
                                 headers=dict(headers or {}, **({"Content-Type": "application/json"} if body is not None else {})))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def get(path, **q):
    return json.loads(ask(path + "?" + urllib.parse.urlencode(q))[1])


def done(started, limit=120):
    jid = json.loads(started[1])["job"]
    end = time.time() + limit
    while S.jobs[jid]["status"] == "running" and time.time() < end:
        time.sleep(0.1)
    return S.jobs[jid]


video = os.path.join(os.environ["CLIPRADAR_DATA"], "stream.mp4")
subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=240", "-f", "lavfi", "-i",
                "anoisesrc=d=240:a=0.1", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", video], check=True)
opened = done(ask("/api/analyze", {"source": video, "emotes": False}))
pid = (opened["result"] or {}).get("pid")
check("the made-up stream opens", opened["status"] == "done", opened["error"])
wd = S.projects[pid]["workdir"]
S.save_project(pid)
with open(os.path.join(wd, "transcripts.json"), "w", encoding="utf-8") as f:
    json.dump({"video": "", "tx": {"small|": {"covered": [[0, 200]], "words": [
        {"start": at + i * 0.3, "end": at + i * 0.3 + 0.2, "word": w} for at, text in ((40, "the secret word is pineapple."), (150, "pineapple again."))
        for i, w in enumerate(text.split())]}}}, f)
ledger.flush(30)
ss.fill(pace=0)
S.projects.pop(pid)             # closed, as after a restart

# ------------------------------------------------------------------------------------------------- search and play
r = get("/api/search", q="pineapple")
st = (r["streams"] or [{}])[0]
check("the route finds what was said", [x["t"] for x in st.get("lines", [])] == [40.0, 150.0] and st["video"] is True and st["heard"] == 200, r)
n = st["id"]
check("chat only: nothing", get("/api/search", q="pineapple", where="chat")["streams"] == [])
more = get("/api/search", q="pineapple", stream=n, where="said", after=st["lines"][0]["id"])
check("the next lines of one stream", [x["t"] for x in more["lines"]] == [150.0] and more["more"] is None, more)
check("a made-up cursor is refused, not an error", ask("/api/search?q=x&cursor=zzz")[0] == 400)
check("its status", get("/api/search/status")["streams"] == 1 and get("/api/search/status")["partly"] == 1)
code, data = ask(f"/api/search/video/{n}", headers={"Range": "bytes=100-199"})
with open(video, "rb") as f:
    check("its video plays from anywhere", code == 206 and data == f.read()[100:200])
check("no other file is given out", ask("/api/search/video/999")[0] == 404 and ask("/api/search/video/abc")[0] == 404)

# ------------------------------------------------------------------------------------------------- clips
j = done(ask("/api/search/clips", {"items": [{"stream": n, "t": 40}]}))
made = (j["result"] or {}).get("clips") or [{}]
d = made[0].get("clip") or {}
check("a clip at the line, in a stream that was closed", j["status"] == "done" and made[0]["pid"] == pid and d["start"] <= 40 <= d["end"], j["error"] or made)
check("it's in the history, so a compilation can hold it", isinstance(made[0].get("moment_id"), int), made)
count = len(S.projects[pid]["clips"])

heard = []


def listen(p, order, model, lang):
    job = S.new_job("listen")
    S.projects[p]["listen_job"] = job["id"]

    def go():
        for c in S.projects[p]["clips"]:
            if c["id"] in order:
                c.update(listened=True, title="Pineapple")
                heard.append(c["id"])
        while not job["cancel"]:            # the rest of the stream's clips: not asked for
            time.sleep(0.05)
    S.run_job(job, go)
    return job


listening.start_listening = listen
j = done(ask("/api/search/clips", {"items": [{"stream": n, "t": 41}, {"stream": n, "t": 150, "where": "said"}, {"stream": 999, "t": 5}], "hear": True}))
res = j["result"] or {"clips": [], "failed": []}
check("a line inside a clip that's there uses it", j["status"] == "done" and res["clips"][0]["clip"]["id"] == d["id"]
      and len(S.projects[pid]["clips"]) <= count + 1, j["error"] or [c["clip"]["id"] for c in res["clips"]])
check("each is heard before it's handed back, and only those", all(c["clip"]["title"] == "Pineapple" for c in res["clips"])
      and sorted(heard) == sorted(c["clip"]["id"] for c in res["clips"]), heard)
time.sleep(1)
check("and the listening stops there", S.jobs[S.projects[pid]["listen_job"]]["status"] != "running")
check("one that can't be made is said, the others still are", len(res["failed"]) == 1 and len(res["clips"]) == 2, res["failed"])
for bad in ({}, {"items": []}, {"items": [{"stream": "x", "t": 1}]}, {"items": [{"stream": n, "t": 1}] * 51}, {"items": "abc"},
            {"items": [{"stream": n, "t": "nan"}]}):
    check(f"refused: {str(bad)[:50]}", ask("/api/search/clips", bad)[0] == 400)

mid = res["clips"][0]["moment_id"]
key = ledger.moment_key(S.projects[pid], res["clips"][0]["clip"])
check("a compilation knows which of its clips are still rendering", compilation.rendering([mid], [{"learn_key": key, "status": "rendering"}]) == [mid]
      and compilation.rendering([mid], [{"learn_key": key, "status": "done"}]) == [] and compilation.rendering([], []) == [])

# ------------------------------------------------------------------------------------------------- hear the rest
asked = []
listening.start_deep_scan = lambda p, model, lang: asked.append((p, model, lang)) or {"id": "deep"}
S.projects.pop(pid)
j = done(ask("/api/search/hear", {"stream": n, "language": "en"}))
check("Hear the rest opens the stream and starts its Deep scan", j["status"] == "done" and asked == [(pid, "auto", "en")], j["error"])
check("no stream: refused", ask("/api/search/hear", {})[0] == 400)

# ------------------------------------------------------------------------------------------------- the video gone
S.projects.pop(pid)
os.remove(video)
fetched = []
acquire.download = lambda *a, **k: fetched.append(a)
j = done(ask("/api/search/clips", {"items": [{"stream": n, "t": 40}]}))
check("its video gone: said so, nothing opened or downloaded", j["status"] == "error" and "isn’t on this PC" in j["error"] and not fetched
      and pid not in S.projects, j["error"])
check("the line is still found, without a video to play", get("/api/search", q="pineapple")["streams"][0]["video"] is False
      and ask(f"/api/search/video/{n}")[0] == 404)

ledger.stop(10)
if failures:
    print("FAILED: " + ", ".join(failures))
sys.stdout.flush()
os._exit(1 if failures else 0)
