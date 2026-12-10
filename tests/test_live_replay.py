"""
Replay (5.46.0): a video already on this PC read as if it were live, faster than real time, with the live settings,
so you can see what live clipping would have clipped. Its saved chat is read along with it. It ends when the video
does, and nothing is saved again (the video already is).
  python tests/test_live_replay.py
"""
from __future__ import annotations
import json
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
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_test_"))
os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="vc_work_"))
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import engine  # noqa: E402
import live  # noqa: E402
import server  # noqa: E402
import live_glue  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


if not engine.which("ffmpeg"):
    print("[skip] no ffmpeg here")
    print("PASSED")
    sys.exit(0)

folder = tempfile.mkdtemp(prefix="vc_replay_")
video = os.path.join(folder, "old stream.mp4")
SECS = 40
engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-f", "lavfi", "-i", f"testsrc=size=160x90:rate=30:duration={SECS}",
            "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={SECS}",
            "-c:v", "libx264", "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", video], timeout=120)
chat = [{"content_offset_seconds": 5 + i * 0.5, "commenter": {"name": f"u{i}"}, "message": {"body": "LUL"}} for i in range(40)]
with open(os.path.join(folder, "old stream.chat.json"), "w", encoding="utf-8") as f:
    json.dump({"comments": chat}, f)

# a video that isn't on this PC
try:
    live_glue.replay_source("https://www.twitch.tv/videos/1")
    check("a video that isn't on this PC can't be replayed", False)
except ValueError as e:
    check("a video that isn't on this PC can't be replayed, and it says so", "isn't on this PC" in str(e), e)

v, msgs, name = live_glue.replay_source(video)
check("a video file replays with the chat saved next to it", v == video and len(msgs) == 40 and name == "old stream",
      (v, len(msgs), name))

server.save_project_soon = lambda *a, **k: None
t0 = time.time()
sess = live_glue.start_live_session(video, {"replay": 8, "save_vod": True, "keep_watching": True, "events": False,
                                           "hands_free": False, "min_quality": 0})
try:
    check("the speed is one of the offered ones, and nothing is saved again", sess.replay == 8.0 and not sess.save_vod
          and not sess.extra["keep_watching"], (sess.replay, sess.save_vod))
    check("named after the video", sess.title == "old stream (replay 8×)", sess.title)
    while sess.status not in live.LiveSession.ENDED and time.time() - t0 < 90:
        time.sleep(0.5)
    took = time.time() - t0
    check("it ends by itself when the video does", sess.status == "ended"
          and any("Replay finished" in m for m in sess.log_lines), (sess.status, sess.log_lines[-4:]))
    check(f"faster than real time ({SECS} s of video)", took < SECS * 0.6, round(took, 1))
    check("the whole video was read", abs(sum(sg["dur"] for sg in sess.segments) - SECS) < 3,
          sum(sg["dur"] for sg in sess.segments))
    check("its chat came in as it went", sess._chat_count == 40 and sess.chat_state() == "ok", (sess._chat_count, sess.chat_state()))
finally:
    sess.stop()
    server.live_sessions.pop(sess.id, None)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
