"""
One Clip Radar at a time (5.41.0): a second copy on the same data folder can't take the lock, and asks the first to
show its window instead. The lock goes with the process, so a copy that ended leaves nothing in the way.

  python tests/test_instance.py
"""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")

import instance  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


SRC = os.path.join(HERE, "..", "src")
OTHER = ("import sys; sys.path.insert(0, sys.argv[1]); import instance; print(instance.claim(), flush=True); "
         "sys.stdin.readline()")


def other_copy():
    return subprocess.Popen([sys.executable, "-c", OTHER, SRC], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, env=dict(os.environ))


check("the first copy takes the lock", instance.claim())
check("taking it again in the same copy is fine", instance.claim())

p = other_copy()
got = p.stdout.readline().strip()
p.stdin.write("\n")
p.stdin.flush()
p.wait(timeout=10)
check("a second copy can't take it", got == "False", got)

# the running copy is asked to show its window
shown = []


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        shown.append(self.path)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
instance.announce(srv.server_address[1])
with open(os.path.join(os.environ["CLIPRADAR_DATA"], instance.INFO_FILE), encoding="utf-8") as f:
    check("the port is written down for a second launch", json.load(f)["port"] == srv.server_address[1])
check("a second launch reaches the running copy", instance.wake_other())
check("and asks it to show its window", shown == ["/api/window/show"], shown)
srv.shutdown()
check("no running copy to reach: False, not an error", not instance.wake_other(timeout=0.5))

# 6.54.1: the copy holding the lock never answers (Windows couldn't finish ending it): one launch says so, not each
ask = OTHER.replace("instance.claim()", "instance.other_stuck(1.0)")
ps = [subprocess.Popen([sys.executable, "-c", ask, SRC], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                       env=dict(os.environ)) for _ in range(3)]
said = [p.stdout.readline().strip() for p in ps]
for p in ps:
    p.communicate("\n", timeout=10)
check("a stuck copy is reported, once for three launches", sorted(said) == ["False", "False", "True"], said)

srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
threading.Timer(1.0, lambda: instance.announce(srv.server_address[1])).start()
check("a copy still starting isn't called stuck", not instance.other_stuck(15))
srv.shutdown()

instance.release()
p = other_copy()
got = p.stdout.readline().strip()
p.stdin.write("\n")
p.stdin.flush()
p.wait(timeout=10)
check("once the first copy is gone, the next one starts", got == "True", got)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
