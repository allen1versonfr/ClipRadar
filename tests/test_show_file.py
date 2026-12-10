"""
Show in folder (5.45.0): File Explorer opens with the file selected, not only its folder; and only a file inside the
folder asked for can be shown.

  python tests/test_show_file.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_show_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_show_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import server  # noqa: E402
import studio  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


srv, url = server.start(7993)


def api(path, body):
    req = urllib.request.Request(url + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=20).read())


shown = os.path.join(server.WORKROOT, "Shown clip.mp4")
with open(shown, "wb") as f:
    f.write(b"video")
studio.opened.clear()
api("/api/open_folder", {"folder": "root", "name": "Shown clip.mp4"})
check("Show in folder selects the file", ("reveal", shown) in studio.opened, studio.opened)
studio.opened.clear()
api("/api/open_folder", {"folder": "root", "name": "../../Windows/win.ini"})
check("only a file in that folder (a path in the name is cut to its last part)",
      not any(k == "reveal" for k, _ in studio.opened), studio.opened)
studio.opened.clear()
api("/api/open_folder", {"folder": "root", "name": "Gone.mp4"})
check("a file that isn't there: its folder opens instead", studio.opened == [("folder", server.WORKROOT)], studio.opened)

# 5.45.0: an Exports row whose thumbnail went with its recorded VOD gets a frame of the clip itself
import shutil  # noqa: E402
import subprocess  # noqa: E402
import urllib.error  # noqa: E402


def status(path):
    try:
        return urllib.request.urlopen(url + path, timeout=30).status
    except urllib.error.HTTPError as e:
        return e.code


check("no such export: not found", status("/api/queue/thumb/nope1234") == 404)
if shutil.which("ffmpeg"):
    clip = os.path.join(server.WORKROOT, "Rendered.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x568:rate=30:duration=3",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", clip], check=True)
    with server.queue_lock:
        server.queue.append({"id": "abcd1234", "status": "done", "path": clip, "thumb": "/files/gone/thumbs/t_1.jpg"})
    check("a done export: a frame of its clip", status("/api/queue/thumb/abcd1234") == 200
          and os.path.isfile(os.path.join(os.environ["CLIPRADAR_DATA"], "export_thumbs", "abcd1234.jpg")))
else:
    print("[skip] no ffmpeg here")

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.stdout.flush()
os._exit(1 if failures else 0)
