"""
6.15.0 (F10 of docs/plans/clip-intelligence-future.md): compilations (src/compilation.py). Real FFmpeg, short made-up clips.

  - clips of different sizes, frame rates and sound (or none) join into one video as long as all of them together, that
    plays to its end, in the order asked for
  - its shape is most of the clips', or the one you pick; the clips themselves aren't touched
  - a moment whose render is gone is left out and named; fewer than 2 clips is refused
  - Delete waits for a file that's let go shortly after (6.44.2); one that stays open is refused and kept
  - cancelled, or broken: nothing half-made is left; a name already there isn't overwritten

  python tests/test_compilation.py
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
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
DATA = tempfile.mkdtemp(prefix="vc_test_")
WORK = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = WORK
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import compilation  # noqa: E402
import engine  # noqa: E402
import ledger  # noqa: E402
import locations  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def refused(fn, exc=ValueError):
    try:
        fn()
    except exc as e:
        return str(e) or type(e).__name__
    return ""


def clip(name, colour, size, fps, secs, sound=True):
    out = os.path.join(WORK, name)
    snd = ["-f", "lavfi", "-i", f"sine=f=440:r=44100:d={secs}", "-ac", "1", "-c:a", "aac"] if sound else []
    subprocess.run([engine.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color={colour}:s={size}:r={fps}:d={secs}", *snd,
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", out], check=True)
    return out


def colour_at(path, t):
    """The middle pixel's strongest channel, "red", "green" or "blue"."""
    p = subprocess.run([engine.ffmpeg(), "-v", "error", "-ss", str(t), "-i", path, "-frames:v", "1", "-vf",
                        "crop=2:2:(iw-2)/2:(ih-2)/2,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True)
    r, g, b = p.stdout[:3]
    return {r: "red", g: "green", b: "blue"}[max(r, g, b)]


def ledger_on():
    ledger.start(data_dir=DATA, roots=[], first_import=True, wait=20, network=False)
    end = time.time() + 20
    while time.time() < end and ledger.status()["import"]["state"] not in ("done", "failed"):
        time.sleep(0.05)
    ledger.flush(30)


def main():
    red = clip("red.mp4", "red", "360x640", 30, 2)
    green = clip("green.mp4", "0x00ff00", "360x640", 60, 1.5, sound=False)
    blue = clip("blue.mp4", "blue", "640x360", 25, 1)
    ledger_on()
    ledger.stop(10)
    c = sqlite3.connect(os.path.join(DATA, "ledger.db"))
    with c:
        for i, (at, q, path) in enumerate(((3000, 60, red), (1000, 90, green), (2000, 70, blue), (4000, 80, os.path.join(WORK, "gone.mp4"))), 1):
            c.execute("INSERT INTO streams(stream_id, started_at, first_seen, last_seen) VALUES (?,?,1,1)", (f"s{i}", at))
            c.execute('INSERT INTO moments(moment_id, stream_id, start, "end", title, quality, first_seen) VALUES (?,?,0,5,?,?,1)',
                      (i, f"s{i}", f"m{i}", q))
            c.execute("INSERT INTO versions(version_id, moment_id, path, rendered_at) VALUES (?,?,?,1)", (f"v{i}", i, path))
    c.close()
    ledger_on()
    sizes = [os.path.getsize(x) for x in (red, green, blue)]
    order = lambda o: [x["moment_id"] for x in compilation.plan([1, 2, 3, 4], o)["clips"]]      # noqa: E731
    check("oldest, newest and best first", order("oldest") == [2, 3, 1] and order("newest") == [1, 3, 2] and order("best") == [2, 3, 1],
          [order(o) for o in compilation.ORDERS])
    check("a render that's gone is left out, by name", compilation.plan([1, 4])["missing"] == ["m4"])
    seen = []
    r = compilation.make([1, 2, 3, 4], "Best: of/December", "oldest", progress=seen.append)
    out = os.path.join(r["folder"], r["name"])
    info = engine.probe(out)
    check("three clips, one video, as long as all of them", r["clips"] == 3 and abs(info["duration"] - 4.5) < 0.25, info["duration"])
    check("most are vertical, so it is", (info["width"], info["height"]) == (1080, 1920) and r["shape"] == "vertical", r)
    check("it has sound, though one clip had none", info["has_audio"])
    got = [colour_at(out, t) for t in (0.7, 2.0, 3.5)]
    check("in the order they happened", got == ["green", "blue", "red"], got)
    check("saved in VODs, Compilations, with a name Windows takes",
          r["folder"] == locations.folder("compilations") and not set('<>:"/\\|?*') & set(r["name"]), r)
    check("progress goes up to the end", seen == sorted(seen) and seen[-1] > 0.9, seen)
    r2 = compilation.make([1, 3], "Best: of/December", "newest", "horizontal")
    info2 = engine.probe(os.path.join(r2["folder"], r2["name"]))
    check("the shape you pick; the first one isn't overwritten", (info2["width"], info2["height"]) == (1920, 1080)
          and r2["name"] != r["name"] and os.path.exists(out), r2)
    check("the clips are untouched", sizes == [os.path.getsize(x) for x in (red, green, blue)])
    check("one clip isn't a compilation", "at least 2" in refused(lambda: compilation.make([1, 4], "x", "oldest")))
    check("nonsense is refused", refused(lambda: compilation.plan(["a"])) and refused(lambda: compilation.plan([1], "shuffled")))

    # 6.34.0: no most (60 before), past what SQLite takes one by one too
    many = compilation.plan([1, 2, 3, *range(100, 40100)], "picked")
    check("any number of clips can be asked for", [x["moment_id"] for x in many["clips"]] == [1, 2, 3], len(many["clips"]))
    c = sqlite3.connect(os.path.join(DATA, "ledger.db"))
    with c:
        for i in range(1000, 1300):
            c.execute('INSERT INTO moments(moment_id, stream_id, start, "end", title, quality, first_seen) VALUES (?,?,0,5,?,50,1)', (i, "s3", f"n{i}"))
            c.execute("INSERT INTO versions(version_id, moment_id, path, rendered_at) VALUES (?,?,?,1)", (f"n{i}", i, blue))
    c.close()
    check("the list gives all of them for 0, or as many as asked", (len(compilation.clips(limit=0)["clips"]), len(compilation.clips(limit=250)["clips"]))
          == (303, 250))
    picks = lambda n, **k: [x["moment_id"] for x in compilation.clips(limit=0, least=n, **k)["clips"]]      # noqa: E731
    check("only those scored at least what's asked", (sorted(picks(70)), picks(60, sort="best"), len(picks(0))) == ([2, 3], [2, 3, 1], 303),
          (picks(70), picks(60, sort="best")))
    c = sqlite3.connect(os.path.join(DATA, "ledger.db"))
    at = lambda *d: time.mktime((*d, 0, 0, 0, 0, 0, -1))      # noqa: E731  this PC's clock, as the months are
    with c:
        for i, when in ((1, at(2026, 12, 1)), (2, at(2026, 11, 30)), (3, None)):
            c.execute("UPDATE streams SET started_at = ? WHERE stream_id = ?", (when, f"s{i}"))
        c.execute("UPDATE moments SET streamer = 'meily' WHERE moment_id IN (1, 2)")
        c.execute("UPDATE versions SET rendered_at = ? WHERE moment_id = 3", (at(2026, 10, 5),))
    c.close()
    of = lambda **k: [x["moment_id"] for x in compilation.clips(limit=0, **k)["clips"]]      # noqa: E731
    check("one month's, by when the stream was, else when it was rendered",
          (of(month="2026-12"), of(month="2026-11"), of(month="2026-10")) == ([1], [2], [3]))
    check("the months there are, of one streamer, whichever is picked",
          compilation.clips(streamer="meily", month="2026-12")["months"] == [{"month": "2026-12", "clips": 1}, {"month": "2026-11", "clips": 1}])
    check("a month that isn't one is refused", refused(lambda: compilation.clips(month="december")))
    lots = compilation.make(list(range(1000, 1070)), "Seventy", "picked")
    check("70 clips make one video", lots["clips"] == 70 and abs(lots["duration"] - 70) < 1, lots)
    os.remove(os.path.join(lots["folder"], lots["name"]))

    def stop():
        raise engine.Cancelled()
    # 6.38.0: more words to censor than fit on a command line go in a file beside the part
    import render
    n = render.SPANS_INLINE + 20
    long = clip("long.mp4", "red", "360x640", 30, 8)
    for mode in ("mute", "bleep"):
        part = os.path.join(WORK, f"many_{mode}.mp4")
        compilation._one(long, engine.probe(long), part, (1080, 1920), lambda: None, [(k * 6 / n, k * 6 / n + 0.01, mode) for k in range(n)], level=True)
        i = engine.probe(part)
        check(f"many words to {mode}", i["has_audio"] and abs(i["duration"] - 8) < 0.2, i)
    check("cancel stops it", refused(lambda: compilation.make([1, 2], "stopped", "oldest", check=stop), engine.Cancelled))
    left = os.listdir(r["folder"])
    check("nothing half-made is left", sorted(left) == sorted([r["name"], r2["name"]]), left)

    # 6.44.2: Delete pressed while the file is being read (its cover being made). Only Windows refuses to delete an open file
    busy = os.path.join(r["folder"], "Busy.mp4")
    shutil.copy(blue, busy)
    held = open(busy, "rb")
    let_go = threading.Timer(1, held.close)
    let_go.start()
    said = refused(lambda: compilation.delete("Busy.mp4"))
    let_go.join()
    check("a file let go of a second after Delete is deleted", not said and not os.path.exists(busy), said)
    if sys.platform == "win32":
        shutil.copy(blue, busy)
        compilation.LET_GO = 0.5
        with open(busy, "rb"):
            said = refused(lambda: compilation.delete("Busy.mp4"))
        check("one another program keeps open is refused, and kept", "another program has it open" in said and os.path.isfile(busy), said)
        os.remove(busy)
    ledger.stop(10)
    print("PASSED" if not failures else f"FAILED ({len(failures)}): {failures}")
    sys.exit(1 if failures else 0)


main()
