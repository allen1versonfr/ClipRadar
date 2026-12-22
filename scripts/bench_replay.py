"""
A recorded stream played through live clipping at real speed, for the gaming benchmark (docs/plans/background-clipping.md
§3.2). It starts a separate copy of the app with your settings and Whisper models but none of your projects, and
replays the video in it. Moments are clipped at the same seconds every run, on top of the ones it finds itself, so every
run has the same work.

  python scripts/bench_replay.py VIDEO --seconds 1200 --out gaming_runs/live
  python scripts/bench_replay.py VIDEO --seconds 1200 --out gaming_runs/live --game Cyberpunk2077.exe --presentmon PM.exe
  ... --moments none       recording and detection only, with no titles: the steady cost (run 2 of the plan)
  ... --render             each clip is rendered too, as when you keep it

It records with bench_gaming.py at the same time and writes its report. replay.json has when each moment was asked for,
when it arrived and when its title was ready. The copy's own folder is deleted at the end; your video, projects, queue
and schedule aren't touched. It won't start while the installed Clip Radar is live, rendering or listening.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import audit_speed
import bench_gaming as bg

SRC = Path(__file__).resolve().parent.parent / "src"
LENGTH = 30                # seconds each asked-for clip covers
CHILD = """
import os, sys, threading
sys.path.insert(0, sys.argv[1])
import server
srv, url = server.start(int(sys.argv[2]))
print("READY " + url, flush=True)
sys.stdin.read()                       # until bench_replay.py closes it, or is gone
server.SHUTTING_DOWN[0] = True
os._exit(0)
"""


def times(spec: str, seconds: float) -> list:
    """When clips are asked for: "none", "120,300", or "auto": eight, spread out, from two minutes in (live clipping is
    still learning the stream before that) and early enough for the last one's title."""
    if spec == "none":
        return []
    if spec != "auto":
        return sorted(float(x) for x in spec.split(",") if 0 < float(x) < seconds)
    first, last = min(120.0, seconds * 0.4), seconds - min(90.0, seconds * 0.3)
    return [round(first + i * (last - first) / 7, 1) for i in range(8)]


def clear(tmp: Path) -> None:
    """Delete the copy's folder. The links to your own models go first, by themselves, so nothing can follow them."""
    data = tmp / "data"
    for name in audit_speed.LINKED_DIRS:
        link = data / name
        if os.path.isjunction(link):
            os.rmdir(link)                  # the link only
        elif os.path.islink(link):
            os.unlink(link)
    if any(os.path.isjunction(p) or os.path.islink(p) for p in data.iterdir()):
        print(f"Left {tmp} in place: it still has links to your own files.")
        return
    shutil.rmtree(tmp, ignore_errors=True)


def call(url: str, path: str, body=None) -> dict:
    req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    p = argparse.ArgumentParser(description="Replay a recorded stream through live clipping and measure it.")
    p.add_argument("video")
    p.add_argument("--out", required=True)
    p.add_argument("--seconds", type=float, default=1200)
    p.add_argument("--moments", default="auto")
    p.add_argument("--render", action="store_true")
    p.add_argument("--model", default="large-v3")
    p.add_argument("--titles-too", action="store_true", help="turn on Make titles while I play in the copy (6.20.0)")
    p.add_argument("--game", default="")
    p.add_argument("--presentmon", default="")
    p.add_argument("--src", default=str(SRC), help="the app version to run (default this checkout's)")
    a = p.parse_args()
    if not os.path.isfile(a.video):
        sys.exit("That video isn't there.")
    if os.path.exists(os.path.join(a.out, "run.json")):
        sys.exit(f"{a.out} already holds a run. Pick another folder, so it isn't overwritten.")
    if why := bg.installed_at_work():
        sys.exit(f"{why}. This would slow it down, and spoil the measurement: run it when that's done.")
    os.makedirs(a.out, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="clipradar_replay_"))
    data = audit_speed.fresh_data(tmp)
    (tmp / "work").mkdir()
    env = dict(os.environ, CLIPRADAR_DATA=data["data"], CLIPRADAR_WORK=str(tmp / "work"), CLIPRADAR_NO_BROWSER="1", CLIPRADAR_FAKE_NOTIFY="1",
               CLIPRADAR_FAKE_DISCORD="1", PYTHONUNBUFFERED="1", CLIPRADAR_UPDATE_API="http://127.0.0.1:9/none")
    log, rec = open(os.path.join(a.out, "app.log"), "w", encoding="utf-8"), None
    app = subprocess.Popen([sys.executable, "-c", CHILD, os.path.abspath(a.src), str(_port())], env=env, cwd=str(tmp), stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    try:
        url = ""
        for line in app.stdout:
            log.write(line)
            if line.startswith("READY "):
                url = line.split()[1].rstrip("/")
                break
        if not url:
            sys.exit(f"The app didn't start: see {log.name}")
        threading.Thread(target=lambda: [log.write(x) for x in app.stdout], daemon=True).start()
        rec = subprocess.Popen([sys.executable, bg.__file__, "record", "--out", a.out, "--seconds", str(a.seconds), "--app-pid", str(app.pid),
                                "--game", a.game, "--presentmon", a.presentmon])
        call(url, "/api/export", {"game_titles": a.titles_too})
        # "none": nothing is found either, or its title would be in the steady cost
        body = {"source": a.video, "replay": 1, "model": a.model, "max_height": 1080}
        if a.moments == "none":
            body["min_quality"] = 100
        sess = call(url, "/api/live/start", body)
        began, asked, seen, todo = bg._now(), [], {}, times(a.moments, a.seconds)
        while rec.poll() is None:
            time.sleep(1)
            at = (bg._now() - began) / 1000
            if todo and at >= todo[0]:
                due = todo.pop(0)
                try:
                    call(url, f"/api/live/{sess['id']}/clip", {"seconds": LENGTH})
                    asked.append({"due": due, "t": round(bg._now(), 1)})
                except urllib.error.HTTPError as e:
                    asked.append({"due": due, "error": e.read().decode(errors="replace")[:200]})
            now = call(url, f"/api/live/{sess['id']}")
            for pid, c in zip(now.get("moments") or [], now.get("clips") or []):
                m = seen.setdefault(pid, {"arrived": round(bg._now(), 1), "manual": bool(c.get("manual")), "titled": None, "rendered": None})
                if c.get("words") and not m["titled"]:
                    m["titled"] = round(bg._now(), 1)
                    if a.render:
                        clip = {k: c.get(k) for k in ("id", "start", "end", "title", "post")}
                        m["item"] = call(url, "/api/queue/add", {"pid": pid, "clip": dict(clip, rank=1), "opts": {"captions": True, "hw_encode": True},
                                                                "sound": False})["id"]
            if a.render and any(m.get("item") and not m["rendered"] for m in seen.values()):
                done = {i["id"] for i in call(url, "/api/queue")["items"] if i["status"] == "done"}
                for m in seen.values():
                    if m.get("item") in done and not m["rendered"]:
                        m["rendered"] = round(bg._now(), 1)
        last = call(url, f"/api/live/{sess['id']}")
        with open(os.path.join(a.out, "replay.json"), "w", encoding="utf-8") as f:
            json.dump({"began": round(began, 1), "status": last.get("status"), "recorded": last.get("recorded"), "asked": asked,
                       "moments": list(seen.values()), "timings": call(url, "/api/timings").get("items", [])}, f, indent=1)
        if not (Path(a.src) / "models" / "audio_events.onnx").is_file():
            print("Laughter detection is off in this copy: src/models/audio_events.onnx is missing.")
        print(f"{len(seen)} moments, {sum(bool(m['titled']) for m in seen.values())} titled, "
              f"{sum(bool(m['rendered']) for m in seen.values())} rendered. {len(asked)} were asked for.")
    finally:
        if rec and rec.poll() is None:
            rec.terminate()
        try:
            app.stdin.close()
            app.wait(20)
        except (OSError, subprocess.TimeoutExpired):
            app.kill()
            app.wait()
        time.sleep(1)                       # its FFmpeg and Whisper end with it (procjob), and let go of their files
        log.close()
        clear(tmp)
    return bg.main(["report", a.out])


if __name__ == "__main__":
    sys.exit(main())
