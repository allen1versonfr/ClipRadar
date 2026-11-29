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


def test_dates_are_american():
    t = time.mktime((2026, 11, 21, 20, 5, 0, 0, 0, -1))
    assert engine.us_datetime(t) == "11/21/2026 8:05 PM"
    assert engine.us_datetime(time.mktime((2026, 3, 4, 0, 30, 0, 0, 0, -1))) == "03/04/2026 12:30 AM"
    import test_live_vod as tv
    s = tv.session(False)
    s.started = t
    assert s._vod_title() == "vodtester stream 11/21/2026 8:05 PM"
    assert os.path.basename(s._vod_target()[1]) == "vodtester stream 11-21-2026 8-05 PM.mp4", "no / in a file name"
    assert time.strftime("%m-%d-%Y") in os.path.basename(s.dir), s.dir
    assert exports.fields_for({}, {}, "tiktok")["date"] == time.strftime("%m-%d-%Y")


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
