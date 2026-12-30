"""
5.8.1: a live session's moments come back with the saved stream. Each moment is kept in the session's folder
(moments.json) as it's found and as you change it; opening the saved stream (Recent, Home) the first time gives it
those moments as its clips, at their place in the stream, kept, skipped and titled as you left them, instead of
finding new ones. Dates are written the American way.

  python tests/test_live_moments.py      (or: pytest tests/test_live_moments.py)
"""

from __future__ import annotations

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
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_test_"))
os.environ.setdefault("CLIPRADAR_WORK", tempfile.mkdtemp(prefix="vc_test_"))
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import engine  # noqa: E402
import exports  # noqa: E402
import livemoments  # noqa: E402


def moment(n, abs_start, start=2.0, end=12.0, **kw):
    """A live moment's clip dict as the server keeps it: times in its own short video, which starts 2 s early."""
    d = {"id": n, "moment": n, "start": start, "end": end, "peak": 7.0, "orig": [2.0, 12.0], "abs_start": abs_start,
         "abs_end": abs_start + 10.0, "at": abs_start + 5.0, "score": 3.5, "quality": 80, "reason": "chat spike",
         "title": f"moment {n}", "state": "todo", "words": [{"start": 3.0, "end": 3.4, "word": "hi"}],
         "live": "abcd", "pid": "p1", "vod": "/vod/p1", "thumb": "/files/p1/thumbs/t.jpg"}
    d.update(kw)
    return d


def test_to_vod_places_each_moment_in_the_stream():
    ms = livemoments.to_vod([moment(2, 300.0, state="kept", title="He did it", userTitle=True),
                             moment(1, 100.0, start=4.0, end=10.0, userTrim=True)], 3600)
    assert [m["live_moment"] for m in ms] == [1, 2], "in stream order"
    a, b = ms
    # trimmed while live: the short video began at 98 s, so 4..10 in it is 102..108 in the stream
    assert (a["start"], a["end"], a["peak"]) == (102.0, 108.0, 105.0), a
    assert (b["start"], b["end"], b["peak"]) == (300.0, 310.0, 305.0), b
    assert b["state"] == "kept" and b["title"] == "He did it" and b["userTitle"] is True and a["userTrim"] is True
    assert "words" not in b and "live" not in b and "pid" not in b, "nothing timed against the short video carries"


def test_moments_past_the_end_of_a_short_saved_stream():
    # the disk filled up, so the saved stream stops at 105 s
    ms = livemoments.to_vod([moment(1, 50.0), moment(2, 98.0), moment(3, 102.0), moment(4, 102.0, state="kept"),
                             moment(5, 200.0, state="kept")], 105.0)
    got = {m["live_moment"]: (m["start"], m["end"], m["peak"]) for m in ms}
    assert got[1] == (50.0, 60.0, 55.0), "a moment inside is untouched"
    assert got[2] == (98.0, 105.0, 103.0), "one that runs past the end is cut short there"
    assert 3 not in got, "3 s left isn't a moment"
    assert got[4] == (102.0, 105.0, 105.0), "a moment you kept stays while any of it is left"
    assert 5 not in got, "after the end: not in the saved stream"


def test_save_and_load():
    d = tempfile.mkdtemp(prefix="vc_live_")
    livemoments.save(d, [moment(2, 50.0), moment(1, 10.0)])
    got = livemoments.load(d)
    assert [m["moment"] for m in got] == [1, 2] and "vod" not in got[0] and "pid" not in got[0]
    assert livemoments.load("") == [] and livemoments.load(tempfile.mkdtemp()) == []
    with open(os.path.join(d, livemoments.FILE), "w", encoding="utf-8") as f:
        f.write("{broken")
    assert livemoments.load(d) == [], "a broken file is no moments, not an error"


def test_server_keeps_every_moment_of_the_session():
    import server
    d = tempfile.mkdtemp(prefix="vc_live_")
    server.projects.update({
        "m1": {"live": "s1", "workdir": d, "clips": [moment(1, 10.0)]},
        "m2": {"live": "s1", "workdir": d, "clips": [moment(2, 40.0, state="skipped")]},
        "o1": {"live": "s2", "workdir": d, "clips": [moment(9, 90.0)]},       # another session
    })
    try:
        server.save_project("m2")                # an edit to one moment saves the whole session
        got = livemoments.load(d)
        assert [m["moment"] for m in got] == [1, 2] and got[1]["state"] == "skipped", got
    finally:
        for k in ("m1", "m2", "o1"):
            server.projects.pop(k, None)


def test_a_decision_after_the_stream_ended_is_saved():
    """Issue 325: a live moment kept or skipped once its stream was over was only written when another moment came."""
    import json
    import urllib.request
    import server
    d = tempfile.mkdtemp(prefix="vc_live_")
    srv = server.make_server("127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"

    def post(pid, state):
        req = urllib.request.Request(url + "/api/clip_state", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"pid": pid, "id": int(pid[1:]), "state": state, "delay": 0.05}).encode())
        assert json.loads(urllib.request.urlopen(req, timeout=20).read())["ok"]
    server.projects.update({f"m{n}": {"live": "s1", "workdir": d, "clips": [moment(n, 10.0 * n)]} for n in (1, 2)})
    try:
        post("m1", "kept")
        post("m2", "skipped")
        end = time.time() + 5
        while time.time() < end and [m["state"] for m in livemoments.load(d)] != ["kept", "skipped"]:
            time.sleep(0.05)
        assert [m["state"] for m in livemoments.load(d)] == ["kept", "skipped"], livemoments.load(d)
    finally:
        srv.shutdown()
        for k in ("m1", "m2"):
            server.projects.pop(k, None)


def test_saved_stream_opens_with_the_live_moments():
    import server
    import test_live_vod as tv
    s = tv.session(True)
    for _ in range(4):
        tv.piece(s)                                     # 8 s recorded
    livemoments.save(s.dir, [moment(1, 1.0, start=2.0, end=6.0, orig=[2.0, 6.0], at=3.0, state="kept",
                                    title="Kept while live")])
    s.status = "ended"
    s._finish_recording()
    assert s.vod["state"] == "saved", s.vod
    wd = engine.local_workdir(tv.WORK, s.vod["path"])
    assert engine._meta(wd).get("live_dir") == s.dir
    pid = "t" + os.urandom(3).hex()
    an = type("An", (), {"duration": 8.0, "score": [0.0] * 8})()
    server.projects[pid] = {"video": s.vod["path"], "chat": [], "workdir": wd, "analysis": an, "title": "x",
                            "info": engine.probe(s.vod["path"]), "clips": [], "source": s.vod["path"],
                            "streamer": "vodtester", "tx_lock": threading.Lock(), "book": {"next": 1, "moments": []}}
    try:
        ds = server._live_clips(pid, wd)
    finally:
        server.projects.pop(pid, None)
    assert len(ds) == 1, ds
    c = ds[0]
    assert (c["start"], c["end"]) == (1.0, 5.0) and c["state"] == "kept" and c["title"] == "Kept while live", c
    assert c["orig"] == [1.0, 5.0] and c["pid"] == pid and c["vod"] == f"/vod/{pid}" and c["words"] == []


def test_a_missing_piece_moves_later_moments_earlier():
    # 5.17.0: the piece from 100 s to 110 s was gone when the stream was saved
    ms = livemoments.to_vod([moment(1, 50.0), moment(2, 200.0), moment(3, 103.0)], 3600, gaps=[[100.0, 10.0]])
    got = {m["live_moment"]: (m["start"], m["end"]) for m in ms}
    assert got[1] == (50.0, 60.0), "before the hole: where it was"
    assert got[2] == (190.0, 200.0), "after the hole: 10 s earlier"
    assert got[3] == (100.0, 103.0), "starting inside the hole: from where the stream picks up again"
    assert livemoments.to_vod([moment(4, 100.0, start=2.0, end=2.5)], 3600, gaps=[[99.0, 10.0]]) == [], \
        "all of it in the hole: not in the saved stream"


def test_save_vod_notes_the_pieces_it_lacks():
    import test_live_vod as tv
    s = tv.session(True)
    ps = [tv.piece(s) for _ in range(4)]
    os.remove(ps[1])                             # 2 s to 4 s is gone
    s.status = "ended"
    s._finish_recording()
    assert s.vod["state"] == "saved", s.vod
    wd = engine.local_workdir(tv.WORK, s.vod["path"])
    assert engine._meta(wd).get("vod_gaps") == [[2.0, 2.0]], engine._meta(wd)


def test_a_moment_found_both_ways_is_the_live_one():
    import analysis
    live = [{"start": 100.0, "end": 130.0, "peak": 110.0}, {"start": 500.0, "end": 520.0, "peak": 505.0}]
    found = [analysis.Clip(1, 105.0, 140.0, 112.0, 3.0),      # mostly the same stretch
             analysis.Clip(2, 80.0, 101.0, 95.0, 3.0),        # touches it, but another moment
             analysis.Clip(3, 470.0, 500.5, 499.0, 3.0),      # peaks 6 s from it
             analysis.Clip(4, 900.0, 930.0, 910.0, 3.0)]
    assert [c.id for c in livemoments.merge_out(found, live)] == [2, 4]
    assert livemoments.same(found[0], live[0]) and not livemoments.same(found[3], live[1])


def _project(server, video, wd, dur, **kw):
    import numpy as np
    pid = "t" + os.urandom(3).hex()
    an = type("An", (), {"duration": dur, "score": np.zeros(int(dur) + 1, np.float32)})()
    server.projects[pid] = dict({"video": video, "chat": [], "workdir": wd, "analysis": an, "title": "x",
                                 "info": {"fps": 30.0, "has_audio": True}, "clips": [], "source": video,
                                 "streamer": "vodtester", "tx_lock": threading.Lock(), "book": {"next": 1, "moments": []}},
                                **kw)
    return pid


def _fake_pick(clips):
    import analysis
    return lambda pr, count, length, det=None: [analysis.Clip(0, *c, 2.0) for c in clips]


def test_opening_brings_live_moments_and_the_scan_together():
    import server
    live_dir = tempfile.mkdtemp(prefix="vc_live_")
    livemoments.save(live_dir, [moment(1, 100.0, state="kept", title="Kept while live"), moment(2, 400.0)])
    wd = tempfile.mkdtemp(prefix="vc_vod_")
    engine._save_meta(wd, recorded_live=True, live_dir=live_dir, source="x.mp4")
    pid = _project(server, os.path.join(wd, "x.mp4"), wd, 900.0)
    pick, thumbs = server._pick, server.analysis.make_thumb
    # the scan finds moment 1 again (same stretch), and two the live session didn't clip
    server._pick = _fake_pick([(99.0, 112.0, 104.0), (250.0, 270.0, 260.0), (700.0, 720.0, 705.0)])
    server.analysis.make_thumb = lambda *a, **k: None
    try:
        live = server._live_clips(pid, wd)
        found = server._live_found(pid, live, 0, 0)
    finally:
        server._pick, server.analysis.make_thumb = pick, thumbs
        server.projects.pop(pid, None)
    assert [(d["start"], d["live_moment"]) for d in live] == [(100.0, 1), (400.0, 2)], live
    assert live[0]["state"] == "kept" and live[0]["title"] == "Kept while live"
    assert [d["start"] for d in found] == [250.0, 700.0] and not any("live_moment" in d for d in found), found
    ids = [d["id"] for d in live + found]
    assert len(set(ids)) == len(ids), f"every clip its own number: {ids}"


def test_a_project_reviewed_before_gets_the_other_half_once():
    import server
    live_dir = tempfile.mkdtemp(prefix="vc_live_")
    livemoments.save(live_dir, [moment(1, 100.0), moment(2, 400.0)])
    wd = tempfile.mkdtemp(prefix="vc_vod_")
    engine._save_meta(wd, recorded_live=True, live_dir=live_dir, source="x.mp4")
    # 5.16: opened with its live moments only; you skipped one and removed the other
    old = [dict(moment(1, 100.0), id=1, start=100.0, end=110.0, peak=105.0, state="skipped", live_moment=1)]
    removed = [dict(moment(2, 400.0), id=2, start=400.0, end=410.0, peak=405.0, live_moment=2)]
    pid = _project(server, os.path.join(wd, "x.mp4"), wd, 900.0, clips=old, removed=removed,
                   book={"next": 3, "moments": [{"num": 1, "start": 100.0, "end": 110.0, "peak": 105.0, "kind": "hype"},
                                                {"num": 2, "start": 400.0, "end": 410.0, "peak": 405.0, "kind": "hype"}]})
    pick, thumbs, regrade = server._pick, server.analysis.make_thumb, server.regrade
    server._pick = _fake_pick([(101.0, 109.0, 104.0), (402.0, 409.0, 405.0), (600.0, 620.0, 610.0)])
    server.analysis.make_thumb = lambda *a, **k: None
    server.regrade = lambda pr: None                 # scores need a real scan; not what's tested here
    said = []
    try:
        server._merge_live_into_saved(pid, wd, 0, 0, lambda: None, said.append)
        pr = server.projects[pid]
        got = [(d["start"], d.get("state")) for d in pr["clips"]]
        assert got == [(100.0, "skipped"), (600.0, None)], got
        assert pr["live_merged"] is True and said, said
        assert server.persist.project_payload(pr, "")["live_merged"] is True, "kept in project.json"
    finally:
        server._pick, server.analysis.make_thumb, server.regrade = pick, thumbs, regrade
        server.projects.pop(pid, None)


def test_a_full_vod_export_finds_the_live_session_of_its_recording():
    import server
    import locations
    import vodexport
    live_dir = tempfile.mkdtemp(prefix="vc_live_")
    root = locations.project_roots()[0] if locations.project_roots() else server.WORKROOT
    rec = os.path.join(root, engine._slug("cinna stream 12-01-2026 10-48 PM"))
    os.makedirs(rec, exist_ok=True)
    # the title has changed form since the export was named after it ("12/01/2026 10:48" made "12012026 1048")
    engine._save_meta(rec, recorded_live=True, live_dir=live_dir, duration=16939.3, title="cinna stream 12-01-2026 10-48 PM",
                      source=r"D:\Exported VODs\cinna stream 12-01-2026 10-48 PM.mp4")
    here = tempfile.mkdtemp(prefix="vc_vod_")
    assert server._live_dir_for(here, r"D:\Exported VODs\cinna stream 12012026 1048 PM (full VOD).mp4", 16939.36) == live_dir
    again = tempfile.mkdtemp(prefix="vc_vod_")
    assert server._live_dir_for(again, r"D:\x\cinna stream 12012026 1048 PM (full VOD) (2).mp4", 16939.0) == live_dir
    other = tempfile.mkdtemp(prefix="vc_vod_")
    assert server._live_dir_for(other, r"D:\x\cinna stream 12012026 1048 PM (full VOD).mp4", 900.0) == "", \
        "a Segments-length export isn't the whole stream"
    assert server._live_dir_for(other, r"D:\x\cinna stream 11302026 1048 PM (full VOD).mp4", 16939.3) == ""

    # a new export writes the link itself
    out = os.path.join(tempfile.mkdtemp(prefix="vc_out_"), "cinna stream 12-01-2026 10-48 PM (full VOD).mp4")
    vodexport._link_live(server, {"workdir": rec, "title": "cinna stream"}, rec + ".mp4", out, 16939.3)
    m = engine._meta(engine.local_workdir(server.WORKROOT, out))
    assert m.get("live_dir") == live_dir and m.get("recorded_live") and m.get("source") == out, m
    plain = os.path.join(tempfile.mkdtemp(prefix="vc_out_"), "just a vod (full VOD).mp4")
    vodexport._link_live(server, {"workdir": tempfile.mkdtemp(), "title": "x"}, "just a vod.mp4", plain, 60.0)
    assert not engine._meta(engine.local_workdir(server.WORKROOT, plain)).get("live_dir"), "not a live recording: no link"


def test_a_live_folder_that_moved_with_the_projects_is_found():
    import server
    import locations
    root = locations.project_roots()[0] if locations.project_roots() else server.WORKROOT
    moved = os.path.join(root, "live_meily_2026-11-23 01-17")
    os.makedirs(moved, exist_ok=True)
    wd = tempfile.mkdtemp(prefix="vc_vod_")
    engine._save_meta(wd, recorded_live=True, live_dir=os.path.join(tempfile.gettempdir(), "gone", "live_meily_2026-11-23 01-17"))
    assert server._live_dir_for(wd, "x.mp4", 60.0) == moved
    engine._save_meta(wd, live_dir=os.path.join(tempfile.gettempdir(), "gone", "live_nobody"))
    assert server._live_dir_for(wd, "x.mp4", 60.0) == "", "gone for good: no live moments, no error"


def test_a_moved_recording_still_finds_its_live_session():
    import server
    import locations
    live_dir = tempfile.mkdtemp(prefix="vc_live_")
    root = locations.project_roots()[0] if locations.project_roots() else server.WORKROOT
    first = os.path.join(root, engine._slug("meily stream 11-30-2026 10-51 PM"))
    os.makedirs(first, exist_ok=True)
    engine._save_meta(first, recorded_live=True, live_dir=live_dir, duration=3600.0, vod_gaps=[[10.0, 2.0]],
                      source=r"D:\Exported VODs\meily stream 11-30-2026 10-51 PM.mp4")
    moved = r"E:\Archive\meily stream 11-30-2026 10-51 PM.mp4"
    here = tempfile.mkdtemp(prefix="vc_vod_")
    assert server._live_dir_for(here, moved, 3601.0) == live_dir
    assert engine._meta(here).get("live_dir") == live_dir and engine._meta(here).get("vod_gaps") == [[10.0, 2.0]], \
        "the link is copied, so it's found straight away next time"
    other = tempfile.mkdtemp(prefix="vc_vod_")
    assert server._live_dir_for(other, moved, 1800.0) == "", "a different length is a different video"
    assert server._live_dir_for(other, r"E:\meily stream 11-30-2026 10-51 PM (full VOD).mp4", 3600.0) == live_dir, \
        "its Export VOD too (the whole stream: same times)"


def _tone(path, secs, ss=0.0):
    engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-f", "lavfi", "-i", "anoisesrc=d=90:c=pink:seed=7:a=0.4",
                "-f", "lavfi", "-i", "aevalsrc=0.4*sin(2*PI*(300+200*sin(0.7*t))*t)*(0.5+0.5*sin(1.3*t)):s=48000:d=90",
                "-filter_complex", "[0][1]amix=inputs=2,aresample=48000", "-ss", str(ss), "-t", str(secs),
                "-c:a", "aac", path], timeout=120)


def test_old_session_moments_are_found_by_their_sound():
    import livefind
    import numpy as np
    live_dir = tempfile.mkdtemp(prefix="vc_live_")
    os.makedirs(os.path.join(live_dir, "moments"))
    stream = os.path.join(tempfile.mkdtemp(prefix="vc_vod_"), "stream.m4a")
    _tone(stream, 90)
    _tone(os.path.join(live_dir, "moments", "moment_0001.mp4"), 34, ss=41.5)
    _tone(os.path.join(live_dir, "moments", "moment_0002.mp4"), 20, ss=5.0)
    score = np.zeros(91, np.float32)
    score[60] = 5.0
    known = {os.path.join(live_dir, "moments", "moment_0002.mp4"): {"start": 3.0, "end": 15.0, "title": "Rendered"}}
    got = livefind.recover(live_dir, stream, score, known)
    assert [m["moment"] for m in got] == [1, 2], got
    a, b = got
    assert abs((a["abs_start"] - a["start"]) - 41.5) < 0.1, a        # where its video starts in the stream
    assert a["start"] == 12.0 and abs(a["end"] - 22.0) < 0.2, "the video less the room left around the moment"
    assert abs(a["peak"] + 41.5 - 60.0) < 1.0, "peaks where the stream scores highest"
    assert (b["start"], b["end"], b["title"], b["state"]) == (3.0, 15.0, "Rendered", "kept"), b
    ms = {m["live_moment"]: m for m in livemoments.to_vod(got, 90.0)}
    assert abs(ms[1]["start"] - 53.5) < 0.1 and abs(ms[2]["start"] - 8.0) < 0.1, ms
    assert livefind.recover(tempfile.mkdtemp(), stream) == [], "no moment videos: nothing to find"


def test_dates_are_american():
    t = time.mktime((2026, 11, 21, 20, 5, 0, 0, 0, -1))
    assert engine.us_datetime(t) == "11/21/2026 8:05 PM"
    assert engine.us_datetime(time.mktime((2026, 3, 4, 0, 30, 0, 0, 0, -1))) == "03/04/2026 12:30 AM"
    import test_live_vod as tv
    s = tv.session(False)
    s.started = t
    assert s._vod_title() == "vodtester stream 11/21/2026 8:05 PM"
    # 5.30.0: the date keeps its slashes in file names, as the look-alike that Windows allows (a real "/" means a folder)
    assert engine.NAME_SLASH == "\u2215" and engine.NAME_SLASH != "/"
    assert os.path.basename(s._vod_target()[1]) == "vodtester stream 11\u221521\u22152026 8-05 PM.mp4", s._vod_target()[1]
    assert engine.date_text(t) == "11\u221521\u22152026", engine.date_text(t)
    assert engine.date_text() in os.path.basename(s.dir), s.dir
    assert exports.fields_for({}, {}, "tiktok")["date"] == engine.date_text()
    assert exports.file_name("{title} {date}", {"title": "Clip", "date": engine.date_text(t)}) == "Clip 11\u221521\u22152026"


def test_score_lists_match():
    """5.30.0: every "lowest score" list offers Any, then 50 to 90 in fives; older saved values go to the nearest one."""
    import targets
    assert engine.SCORE_STEPS == (50, 55, 60, 65, 70, 75, 80, 85, 90)
    assert [engine.score_floor(v) for v in (0, None, "", "x", -5, 40, 50, 62, 63, 75, 95, 100)] \
        == [0, 0, 0, 0, 0, 50, 50, 60, 65, 75, 90, 90]
    assert targets.clean_settings({"min_quality": 40})["min_quality"] == 50
    assert targets.clean_settings({"min_quality": 85})["min_quality"] == 85
    assert targets.clean_settings({})["min_quality"] == 0
    web = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "src", "components",
                            "ScoreSelect.tsx"), encoding="utf-8").read()
    assert "SCORE_STEPS = [" + ", ".join(map(str, engine.SCORE_STEPS)) + "]" in web, "the page and the server agree"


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
