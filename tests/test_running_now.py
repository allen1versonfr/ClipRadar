"""
Home › Running now (5.29.1): only what's going on now; the rest under Finished and stopped, with Clear all.

- a finished one leaves the list half an hour after it ended (not after it started);
- Hide on a ready video takes it off Home only (Review still lists it); on a failed one, forgets it;
- Clear all does that for every one that isn't running, and ends the list of streams that ended;
- a GET that fails answers with the error instead of closing the connection;
- opening a video again right after Cancel starts it afresh instead of handing back the job being cancelled.

  python tests/test_running_now.py
"""

from __future__ import annotations

import http.client
import json
import os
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
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import server  # noqa: E402
import live_glue  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


srv, url = server.start(7994)
PORT = srv.server_address[1]      # the one it got: another run may have 7994


def call(method, path, obj=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
    c.request(method, path, json.dumps(obj).encode() if obj is not None else None,
              {"Content-Type": "application/json", "Host": f"127.0.0.1:{PORT}"})
    r = c.getresponse()
    data = json.loads(r.read() or b"{}")
    c.close()
    return r.status, data


def job(status, source, **kw):
    j = server.new_job("analyze")
    j.update(status=status, body={"source": source}, **kw)
    return j


def ids(view):
    return [x["id"] for x in view["items"] if x["type"] == "vod"]


now = time.time()
long_done = job("done", "https://www.twitch.tv/videos/11", started=now - 3 * 3600, ended=now - 60, result={"pid": "p11"})
old_done = job("done", "https://www.twitch.tv/videos/12", started=now - 3 * 3600, ended=now - 2 * 3600)
failed = job("error", "https://www.twitch.tv/videos/13", error="No space")
running = job("running", "https://www.twitch.tv/videos/14")
v = live_glue.sources_view()
check("a long download that just finished is listed (it's half an hour after it ended, not started)", long_done["id"] in ids(v))
check("one that ended two hours ago isn't", old_done["id"] not in ids(v))

status, v = call("POST", "/api/sources/forget", {"job": long_done["id"]})
row = next((x for x in v["items"] if x["id"] == long_done["id"]), None)
check("Hide on a ready video takes it off Home, but it's still there for Review", status == 200 and row is not None
      and row["hidden"] is True and row["pid"] == "p11", row)
call("POST", "/api/sources/forget", {"job": failed["id"]})
check("Hide on a failed one forgets it", failed["id"] not in server.jobs)

paused = job("paused", "https://www.twitch.tv/videos/15")
cancelled = job("cancelled", "https://www.twitch.tv/videos/16", ended=time.time())
status, v = call("POST", "/api/sources/forget", {"all": True})
check("Clear all forgets every stopped one, and leaves what's running", status == 200 and paused["id"] not in server.jobs
      and cancelled["id"] not in server.jobs and running["id"] in ids(v), ids(v))

# 5.38.0: a VOD opened again shows the title it had (from Recent) while it's opened, not its link
import storage  # noqa: E402
real_recent = storage.recent_projects
storage.recent_projects = lambda root, limit=8: [{"title": "CHRISTMAS DECORATING", "source": "https://www.twitch.tv/videos/17",
                                                         "updated": 1}]
live_glue._titles["at"] = 0.0
try:
    again = job("running", "https://www.twitch.tv/videos/17")
    fresh = job("running", "https://www.twitch.tv/videos/18")
    rows = {x["id"]: x for x in live_glue.sources_view()["items"]}
finally:
    storage.recent_projects = real_recent
    live_glue._titles["at"] = 0.0
check("a VOD opened again is shown by its title while it's being opened", rows[again["id"]]["title"] == "CHRISTMAS DECORATING",
      rows[again["id"]]["title"])
check("one never opened before still shows its link", "videos/18" in rows[fresh["id"]]["title"], rows[fresh["id"]]["title"])
again["status"] = fresh["status"] = "done"

# a GET that fails answers with the error
real = live_glue.sources_view
live_glue.sources_view = lambda: 1 / 0
try:
    status, got = call("GET", "/api/sources")
finally:
    live_glue.sources_view = real
check("a GET that fails answers 500 with what went wrong", status == 500 and "went wrong" in got.get("error", ""), (status, got))

# opened again right after Cancel: a new job, not the one being cancelled
src = "https://www.twitch.tv/videos/77"
gate = threading.Event()
dying = server.new_job("analyze")
dying["body"] = {"source": src}
server.run_job(dying, lambda: gate.wait(1.0))
dying["cancel"] = True
real_analyze = server.do_analyze
server.do_analyze = lambda j, b: time.sleep(0.2)
try:
    status, got = call("POST", "/api/analyze", {"source": src})
finally:
    server.do_analyze = real_analyze
check("opened again right after Cancel: it starts afresh", status == 200 and got.get("job") != dying["id"]
      and not got.get("already"), got)
dup_src = "https://www.twitch.tv/videos/78"
busy = job("running", dup_src)
status, got = call("POST", "/api/analyze", {"source": dup_src})
check("opened again while it's still opening: the same job", got == {"job": busy["id"], "already": True}, got)
busy["status"] = "done"

srv.shutdown()
print("PASSED" if not failures else f"FAILED: {failures}")
os._exit(1 if failures else 0)
