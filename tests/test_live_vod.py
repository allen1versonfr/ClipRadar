"""
Save the whole stream (live clipping): every recorded piece is kept instead of the rolling buffer, and when the
session ends they're joined into one MP4 (stream copy) in a project folder of its own, which Export VOD lists and
opens like a downloaded VOD. The raw pieces go after. A nearly full disk stops the keeping (what was kept is still
saved), a failed join keeps the pieces, and the server checks for room before it starts.

  python tests/test_live_vod.py      (or: pytest tests/test_live_vod.py)
"""

from __future__ import annotations

import collections
import hashlib
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_test_"))
os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="vc_test_"))
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402
import live  # noqa: E402
import paths  # noqa: E402
import locations  # noqa: E402
import vodexport  # noqa: E402

WORK = str(paths.WORKROOT)
Usage = collections.namedtuple("Usage", "total used free")


def session(save_vod: bool, **kw) -> live.LiveSession:
    s = live.LiveSession(os.urandom(4).hex(), "twitch.tv/vodtester", WORK, temp_root=tempfile.mkdtemp(prefix="vc_tmp_"),
                         events=False, save_vod=save_vod, **kw)
    s.buffer_s = 0.5                 # trim as hard as possible: anything kept is kept on purpose
    return s


def piece(s: live.LiveSession, secs: float = 2.0) -> str:
    """A real MPEG-TS piece, recorded the way the HLS reader writes them (seg_000000.ts, ...)."""
    path = os.path.join(s.seg_dir, f"seg_{s._seg_number:06d}.ts")
    s._seg_number += 1
    engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=30",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(secs),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-f", "mpegts", path], timeout=60)
    s._add_segment(path, secs)
    s._cleanup()
    return path


def fake_server(projects: dict):
    return types.SimpleNamespace(
        WORKROOT=WORK, projects=projects, _load_transcripts=lambda pr: None,
        _pid_for=lambda wd: hashlib.sha1(os.path.normcase(os.path.realpath(wd)).encode()).hexdigest()[:8])


def test_keeps_every_piece_and_saves_one_video():
    s = session(True)
    ps = [piece(s) for _ in range(3)]
    assert all(os.path.exists(p) for p in ps), "every piece is kept while the whole stream is saved"
    assert s.public()["vod"]["state"] == "keeping" and s.public()["save_vod"] is True
    s.status = "ended"
    s._finish_recording()
    v = s.vod
    assert v["state"] == "saved", v
    assert os.path.isfile(v["path"])
    # 5.7.1: saved with every other whole video, named after the stream, not a hidden vod.mp4; 5.33.0: in VODs ›
    # Recorded streams, apart from the exports
    assert os.path.normcase(os.path.dirname(v["path"])) == os.path.normcase(os.path.abspath(locations.recorded_dir())), v["path"]
    assert os.path.basename(v["path"]).startswith("vodtester stream ") and v["path"].endswith(".mp4"), v["path"]
    assert not [f for f in os.listdir(locations.recorded_dir()) if f.endswith(".part")], "nothing half-written left"
    assert abs(engine.probe(v["path"])["duration"] - 6.0) < 0.6
    assert not os.path.exists(s.seg_dir), "the raw pieces are deleted once the video is saved"
    wd = engine.local_workdir(WORK, v["path"])
    meta = engine._meta(wd)
    assert meta.get("local") and meta.get("source") == v["path"] and not meta.get("live") and meta.get("recorded_live")
    assert meta["title"].startswith("vodtester stream ")
    # opening the file again (Home, recent) lands in the same project, not a new one
    assert os.path.normcase(os.path.dirname(wd)) == os.path.normcase(WORK) and os.path.isdir(wd)
    # Export VOD lists it and opens it like any downloaded VOD
    S = fake_server({})
    row = next((r for r in vodexport.library(S) if r["title"] == meta["title"]), None)
    assert row, vodexport.library(S)
    pid = vodexport.open_video(S, pid=row["pid"])
    assert vodexport.usable(S.projects[pid]) and S.projects[pid]["video"] == v["path"]
    # a second stream saved at the same minute doesn't replace the first
    s2 = session(True)
    s2.started = s.started
    piece(s2)
    s2.status = "ended"
    s2._finish_recording()
    assert s2.vod["state"] == "saved" and s2.vod["path"] != v["path"] and os.path.isfile(v["path"]), s2.vod


def test_rolling_buffer_without_the_setting():
    s = session(False)
    ps = [piece(s) for _ in range(3)]
    assert not os.path.exists(ps[0]), "only the last few minutes are kept, as before"
    s.status = "stopped"
    s._finish_recording()
    assert s.vod["state"] == "off" and not os.path.exists(s.seg_dir)


def test_disk_nearly_full_stops_keeping_but_saves_what_was_kept():
    s = session(True)
    real = live.shutil.disk_usage
    piece(s)
    piece(s)
    live.shutil.disk_usage = lambda p: Usage(10**12, 10**12 - 10**8, 10**8)     # 100 MB left
    try:
        late = [piece(s), piece(s), piece(s)]           # the newest one is always inside the buffer
    finally:
        live.shutil.disk_usage = real
    # the check runs after each piece arrives, so the piece that found the disk full is still kept
    assert s.vod["state"] == "stopped" and s.vod["upto"] == 6.0, s.vod
    assert os.path.exists(late[0]) and not os.path.exists(late[1]), "later pieces go back to the rolling buffer"
    assert any("disk is nearly full" in ln for ln in s.log_lines)
    s.status = "ended"
    s._finish_recording()
    assert s.vod["state"] == "saved" and abs(engine.probe(s.vod["path"])["duration"] - 6.0) < 0.6


def test_failed_join_keeps_the_pieces():
    s = session(True)
    ps = [piece(s), piece(s)]
    real = engine.run

    def broken(cmd, **kw):
        if "concat" in cmd:
            raise RuntimeError("disk error")
        return real(cmd, **kw)
    engine.run = broken
    try:
        s.status = "error"
        s._finish_recording()
    finally:
        engine.run = real
    assert s.vod["state"] == "failed" and "disk error" in s.vod["note"] and s.seg_dir in s.vod["note"]
    assert all(os.path.exists(p) for p in ps), "the stream isn't lost when joining fails"
    # 6.63.0: nor by Clear temporary files, or the automatic cleanup, now or after a restart (nothing but the disk says so)
    real_path = locations.path
    locations.path = lambda k: os.path.dirname(os.path.dirname(s.seg_dir)) if k == "temp" else real_path(k)
    try:
        r = locations.clear_temp()
        assert all(os.path.exists(p) for p in ps) and r["kept"] > 0 and r["freed"] == 0, r
        s.delete_buffer()
        assert not os.path.exists(os.path.dirname(s.seg_dir)), "let go once it isn't needed"
    finally:
        locations.path = real_path
    assert not any(f.startswith("vod") for _r, _d, fs in os.walk(WORK) for f in fs if "saving" in f)


def test_stalled_ffmpeg_reconnects():
    """6.64.0: a stream FFmpeg reads that stops sending: FFmpeg is stopped and the recording goes on to reconnect."""
    import socket
    s = session(False)
    s.STALL = 1
    with socket.create_server(("127.0.0.1", 0)) as quiet:          # answers, and never sends anything
        s._run_ffmpeg(f"tcp://127.0.0.1:{quiet.getsockname()[1]}")
    assert not s.stop_flag.is_set() and s._proc.poll() is not None
    real = live.subprocess.Popen.poll                  # Windows can take a moment to say a killed program is gone
    s = session(False)
    s.STALL = 1
    late = [3]

    def slow(p):
        got = real(p)
        if got is not None and late[0]:
            late[0] -= 1
            return None
        return got
    live.subprocess.Popen.poll = slow
    try:
        with socket.create_server(("127.0.0.1", 0)) as quiet:
            s._run_ffmpeg(f"tcp://127.0.0.1:{quiet.getsockname()[1]}")
    finally:
        live.subprocess.Popen.poll = real
    assert not s.stop_flag.is_set(), "the recording isn't ended by it"


def test_server_checks_for_room_first():
    import server
    import render_queue
    assert server.live_vod_setting({"save_vod": False}) == (False, "")
    real = server._check_space
    render_queue._check_space = lambda d, secs: (_ for _ in ()).throw(OSError(28, "No space left on device (900 MB free, about 5600 MB needed)"))
    try:
        on, note = server.live_vod_setting({})
    finally:
        render_queue._check_space = real
    assert on is False and note.startswith("Not saving the full stream: No space left on device (900 MB free")
    asked = []
    render_queue._check_space = lambda d, secs: asked.append(d)
    try:
        server.live_vod_setting({})
    finally:
        render_queue._check_space = real
    assert asked and os.path.normcase(asked[0]) == os.path.normcase(locations.recorded_dir()), "room checked where it's saved (5.7.1)"
    s = session(on, save_vod_note=note)
    assert s.public()["vod"] == dict(s.vod) and s.vod["state"] == "off" and s.vod["note"] == note


def test_resume_same_broadcast():
    first = session(True)
    before = piece(first)
    saved = dict(dir=first.dir, seg_dir=first.seg_dir, started=first.started, segments=first.segments,
                 loud=first.loud, fine=first.fine, broadcast_id="1234", run=1,
                 seg_number=first._seg_number, moment_n=3, seq=41)
    resumed = live.LiveSession(first.id, first.source, WORK, events=False, save_vod=True, resume=saved)
    assert resumed._media == 2 and resumed._moment_n == 3 and resumed._resume_seq == 41

    def resolve():
        resumed.broadcast_id = "1234"
        return "https://example.test/playlist.m3u8"

    def capture(_):
        assert piece(resumed) != before
        return "ended"

    resumed._resolve = resolve
    resumed._run_hls = capture
    resumed._record_loop_inner()
    assert resumed.vod["state"] == "saved"
    assert abs(engine.probe(resumed.vod["path"])["duration"] - 4.0) < 0.5


def test_resume_different_broadcast_saves_old_parts_only():
    first = session(True)
    piece(first)
    saved = dict(dir=first.dir, seg_dir=first.seg_dir, started=first.started, segments=first.segments,
                 loud=first.loud, fine=first.fine, broadcast_id="1234", run=1,
                 seg_number=first._seg_number, moment_n=0)
    resumed = live.LiveSession(first.id, first.source, WORK, events=False, save_vod=True, resume=saved)

    def resolve():
        resumed.broadcast_id = "5678"
        return "https://example.test/playlist.m3u8"

    resumed._resolve = resolve
    resumed._run_hls = lambda _: (_ for _ in ()).throw(AssertionError("different broadcast was recorded"))
    resumed._record_loop_inner()
    assert resumed.vod["state"] == "saved"
    assert abs(engine.probe(resumed.vod["path"])["duration"] - 2.0) < 0.5


def _glued():
    """A real session through live_glue, not started, with a moment in it."""
    import server
    import live_glue
    from unittest.mock import patch
    with patch.object(live.LiveSession, "start"):
        s = live_glue.start_live_session("twitch.tv/vodtester", {"save_vod": False, "emotes": False, "events": False})
    s.broadcast_id = "1234"
    vid = piece(s)
    server.projects["mom1"] = {"video": vid, "chat": [(1.0, "wow", "a", "")], "title": "m", "workdir": s.dir, "info": {},
                               "live": s.id, "clips": [{"id": 1, "moment": 1, "state": "todo", "title": "Old", "at": 1.0, "abs_start": 0.5, "abs_end": 1.5}]}
    s.moments.append("mom1")
    s._moment_n = 1
    return server, live_glue, s


def test_crash_keeps_the_clips():
    """6.23.1: the app dies without closing: the next start has the session and its clips, with what was done to them."""
    from unittest.mock import patch
    import livemoments
    server, glue, s = _glued()
    s._safe_detect()
    path = os.path.join(s.dir, "resume-live.json")
    assert os.path.isfile(path), "its place is kept while it records, not only when it closes"
    at = os.path.getmtime(path)
    os.remove(path)
    s._safe_detect()
    assert not os.path.exists(path), "not after every piece"
    s._moment_n = 2
    s._safe_detect()
    assert os.path.isfile(path), "but right after a new moment"
    livemoments.save(s.dir, [{"id": 1, "moment": 1, "state": "kept", "title": "Mine"}])
    os.utime(os.path.join(s.dir, livemoments.FILE), (at + 100, at + 100))
    server.live_sessions.clear()
    server.projects.clear()
    with patch.object(live.LiveSession, "start"):
        glue.restore_recordings()
    back = server.live_sessions[s.id]
    clip = server.projects["mom1"]["clips"][0]
    assert back.recorded == s.recorded and back._moment_n == 2 and back.moments == ["mom1"]
    assert (clip["state"], clip["title"]) == ("kept", "Mine"), clip
    assert back.taken == [(0.5, 1.5)] and back.auto_peaks == [1.0], "6.64.0: it isn't clipped a second time"
    # closed again before it reached the stream: still the same broadcast, still there next time
    assert back.broadcast_id == "" and back.recording_of == "1234"
    back.pause_for_restart = True
    back.stop_flag.set()
    back._record_loop()
    assert back.restart_saved and os.path.isfile(path)
    server.live_sessions.clear()
    os.remove(path)


def test_over_but_not_saved_is_only_saved():
    """Closed while the ended stream was being joined: next time it's joined, and nothing records."""
    import json
    s = session(True)
    piece(s)
    s.broadcast_id = "1234"
    got = []
    s.on_keep = lambda se, over="": got.append(over)
    s.stop_flag.set()
    s._finish_recording = lambda: None
    s._record_loop_inner()
    assert got[-1] == "stopped", got
    saved = json.loads(json.dumps(dict(dir=s.dir, seg_dir=s.seg_dir, started=s.started, segments=s.segments, loud=[0.0] * 2,
                                       fine=[], broadcast_id="1234", run=1, seg_number=1, moment_n=0, over="stopped")))
    back = live.LiveSession(s.id, s.source, WORK, events=False, save_vod=True, resume=saved)
    back._resolve = lambda: (_ for _ in ()).throw(AssertionError("it recorded again"))
    back._record_loop_inner()
    assert back.status == "stopped" and back.vod["state"] == "saved", (back.status, back.vod)


def test_shutdown_waits_for_the_first():
    """Two shutdowns at once (Quit, and the window it closed): one at a time."""
    import threading
    import time
    import server
    from unittest.mock import patch
    now, most = [0], [0]

    def slow(wait):
        now[0] += 1
        most[0] = max(most[0], now[0])
        time.sleep(0.2)
        now[0] -= 1
    with patch.object(server, "_shutdown", slow):
        ts = [threading.Thread(target=server.shutdown_all) for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    assert most[0] == 1


def test_silent_save_failure_retries():
    from unittest.mock import patch

    recording = session(True)
    piece(recording)
    real = engine.run
    saves = []

    def run(cmd, *args, **kwargs):
        if "concat" in cmd:
            saves.append(cmd[2])
            if len(saves) == 1:
                raise engine.ToolFailed("ffmpeg", 1, "")
        return real(cmd, *args, **kwargs)

    with patch.object(engine, "run", side_effect=run):
        recording._finish_recording()
    assert saves == ["error", "warning"]
    assert recording.vod["state"] == "saved"


def test_tool_failure_exit_code():
    try:
        engine.run([sys.executable, "-c", "import sys; sys.exit(7)"])
        raise AssertionError("Expected a tool failure")
    except engine.ToolFailed as e:
        assert e.returncode == 7 and not e.output and "exit code 7" in str(e)


def test_manual_combine_stream_copy():
    first = session(True)
    parts = [piece(first), piece(first)]
    state = fake_server({})
    state.new_job = lambda kind: {"id": "combine-test"}
    state.job_check = lambda job: lambda: None
    state.job_step = lambda job: lambda message: None
    state.job_progress = lambda job, lo, hi: lambda value: None
    output = []
    state.run_job = lambda job, work: output.append(work())
    from unittest.mock import patch
    with patch.object(vodexport, "open_video", side_effect=lambda server, path: path):
        assert vodexport.combine_recordings(state, parts) == {"job": "combine-test"}
    assert all(os.path.exists(path) for path in parts)
    assert abs(engine.probe(output[0]["pid"])["duration"] - 4.0) < 0.5


if __name__ == "__main__":
    failures = []
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"[ok] {name}", flush=True)
            except Exception as e:
                failures.append(name)
                print(f"[FAIL] {name}: {type(e).__name__}: {e}", flush=True)
    print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
    sys.exit(1 if failures else 0)
