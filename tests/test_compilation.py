"""
6.15.0 (F10 of docs/plans/clip-intelligence-future.md): compilations (src/compilation.py). Real FFmpeg, short made-up clips.

  - clips of different sizes, frame rates and sound (or none) join into one video as long as all of them together, that
    plays to its end, in the order asked for
  - its shape is most of the clips', or the one you pick; the clips themselves aren't touched
  - a moment whose render is gone is left out and named; fewer than 2 clips is refused
  - Delete waits for a file that's let go shortly after (6.44.2); one that stays open is refused and kept
  - its chapters start where the clips do in the finished file, and are left out when YouTube wouldn't take them (6.61.0)
  - a clip in it twice, or in an earlier compilation, is said and still goes in; Best of last month (6.61.0)
  - the reminder (6.77.0): weekly or monthly, due from its day until one is made or it's skipped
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


def cuts(path):
    """Where the picture changes colour, in seconds."""
    raw = subprocess.run([engine.ffmpeg(), "-v", "error", "-i", path, "-vf", "crop=2:2:(iw-2)/2:(ih-2)/2,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    main = [max(range(3), key=lambda k: raw[i + k]) for i in range(0, len(raw), 12)]
    return [i / compilation.FPS for i in range(1, len(main)) if main[i] != main[i - 1]]


def chapters_and_again(red, green, blue):
    """6.61.0"""
    import ytclips
    db = os.path.join(DATA, "ledger.db")

    def moments(rows):
        c = sqlite3.connect(db)
        with c:
            for i, path, title, who, at, q in rows:
                c.execute("INSERT INTO streams(stream_id, started_at, first_seen, last_seen) VALUES (?,?,1,1)", (f"x{i}", at))
                c.execute('INSERT INTO moments(moment_id, stream_id, start, "end", title, quality, first_seen, streamer) VALUES (?,?,0,5,?,?,1,?)',
                          (i, f"x{i}", title, q, who))
                c.execute("INSERT INTO versions(version_id, moment_id, path, rendered_at) VALUES (?,?,?,1)", (f"x{i}", i, path))
        c.close()

    # lengths that aren't whole frames, 40 of them: what each is off by adds up
    odd = [clip(f"odd{k}.mp4", ("red", "0x00ff00", "blue")[k], "360x640", fps, secs) for k, (fps, secs) in enumerate(((24, 0.71), (30, 0.58), (25, 0.83)))]
    moments([(5000 + n, odd[n % 3], f"o{n}", "", 1, 50) for n in range(40)])
    r = compilation.make([5000 + n for n in range(40)], "Odd", "picked")
    parts, seen = compilation._notes()[r["name"]]["parts"], cuts(os.path.join(r["folder"], r["name"]))
    off = max((abs(a - b) for (a, _n, _t), b in zip(parts[1:], seen)), default=9)
    check("where each clip starts is where it starts in the finished file, 40 clips on", len(seen) == 39 and off < 0.1, (len(seen), off))
    check("clips under 10 seconds: no chapters, and why", (lambda c: not c["text"] and "10 seconds" in c["why"])(compilation.chapters(compilation._notes()[r["name"]])))

    long = [clip(f"ch{k}.mp4", c, "360x640", 30, s) for k, (c, s) in enumerate((("red", 10.4), ("0x00ff00", 11.3), ("blue", 10.2)))]
    moments([(6000 + k, p, t, "nova", 1, 50) for k, (p, t) in enumerate(zip(long, ("The <first> one", "Second", "Third")))])
    r = compilation.make([6000, 6001, 6002], "Three", "picked", "horizontal", best=True)
    m = next(x for x in compilation.made() if x["name"] == r["name"])
    want = "0:00 The first one\n0:10 Second\n0:21 Third"
    check("one chapter a clip, by its title", m["chapters"] == {"text": want, "why": ""}, m["chapters"])
    check("Best of last month's is marked, for its thumbnail; others aren't", m["best"] and not any(x["best"] for x in compilation.made() if x["name"] != r["name"]))
    desc = compilation._upload(None, m, "nova", {})["yt_texts"]["description"]
    check("they end its YouTube description", desc.endswith("\n\n" + want) and desc.startswith("Three"), desc)
    look = lambda text: compilation.check_description(r["name"], text)      # noqa: E731
    check("as they are, they stay", look(desc) == {"description": desc, "count": 3, "why": ""}, look(desc))
    for name, text, says in (
            ("a line taken out", desc.replace("0:10 Second\n", ""), "at least 3"), ("too close", desc.replace("0:10", "0:05"), "10 seconds"),
            ("out of order", desc.replace("0:10", "0:25"), "after"), ("not from the start", desc.replace("0:00", "0:01"), "0:00"),
            ("too near the end", desc.replace("0:21", "0:23"), "before the end"), ("no such time", desc.replace("0:21", "0:75"), "isn't a time"),
            ("no name", desc.replace("0:10 Second", "0:10"), "no name")):
        got = look(text)
        check(f"edited, {name}: left out, why, and the rest stays", got["count"] == 0 and says in got["why"] and got["description"] == desc[:-len(want)].strip(), got)
    check("your own names are fine", look(desc.replace("Second", "The fall")) ["count"] == 3)
    check("one time you wrote yourself isn't a chapter", look("Watch this:\n0:21 is the best part") == {"description": "Watch this:\n0:21 is the best part", "count": 0, "why": ""})
    check("no chapters is fine too", look("Hello") == {"description": "Hello", "count": 0, "why": ""})
    many = {"parts": [[k * 12, 12, "A title that is about as long as titles are"] for k in range(200)], "duration": 2400}
    up = compilation._upload(None, dict(m, chapters=compilation.chapters(many)), "nova", {})
    check("too many for a description: all left out, not cut off", "0:00" not in up["yt_texts"]["description"] and "0:12" not in up["yt_texts"]["description"])
    check("over an hour", ytclips.stamp(3723.9) == "1:02:03")
    check("one with no note of its clips says so", "didn't keep" in compilation.chapters({"duration": 60})["why"])

    # in twice, or in an earlier one
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT INTO moment_links(a, b, how, origin, at) VALUES (6000, 6001, 'saved_stream', 'test', 1)")
    c.close()
    p = compilation.plan([6000, 6001, 6002, 6002], "picked")
    check("a clip asked for twice, and one moment found twice, are said, and still go in",
          sorted((t["moment_id"], t["with"]) for t in p["twice"]) == [(6001, "The <first> one"), (6002, "Third")]
          and [x["moment_id"] for x in p["clips"]] == [6000, 6001, 6002], p["twice"])
    check("none said when there are none", compilation.plan([6000, 6002], "picked")["twice"] == [])
    used = lambda *i: [x["used"] for x in compilation.plan(list(i), "picked")["clips"]]      # noqa: E731
    check("the compilation a clip was in is named", used(6002, 1) == [["Three"], used(1)[0]] and "Three" not in used(1)[0], used(6002, 1))
    check("the list of clips says it too", {x["moment_id"]: x["used"] for x in compilation.clips(limit=0)["clips"]}[6002] == ["Three"])
    again = compilation.make([6000, 6002], "Three more", "picked")
    check("and it can go in another", again["clips"] == 2 and used(6002) == [["Three more", "Three"]], used(6002))
    check("the same moment found another way counts", "Three more" in used(6001)[0], used(6001))
    compilation.delete(again["name"])
    check("one deleted without being uploaded is forgotten", used(6002) == [["Three"]], used(6002))

    class S:
        jobs: dict = {}
    import performance
    iid = compilation._post_id(os.path.join(r["folder"], r["name"]))
    compilation.post_item(S, iid)["yt"] = {"auto": "published"}
    check("kept with Results' uploads", any(x["id"] == iid and x.get("yt") for x in performance.external_items()))
    compilation.delete(r["name"], S)
    check("one deleted after it went up is remembered", used(6002) == [["Three"]], used(6002))
    check("and not listed", not any("Three" in x["name"] for x in compilation.made()))

    # Best of last month
    at = lambda *d: time.mktime((*d, 12, 0, 0, 0, 0, -1))      # noqa: E731
    moments([(7000 + k, red, f"n{k}", "zed", at(2026, 12, 1 + k), 50 + k) for k in range(12)]
            + [(7100, blue, "jan", "zed", at(2027, 1, 2), 99), (7101, blue, "other", "yaz", at(2026, 12, 3), 99)])
    got = compilation.last_month("zed", at(2027, 1, 15))
    check("in January, last month is December: the best 10, best first", got == {"month": "2026-12", "name": "Best of zed, December 2026",
          "moments": [7000 + k for k in range(11, 1, -1)]}, got)
    check("the same as picking them by hand", got["moments"] == [x["moment_id"] for x in compilation.clips(streamer="zed", month="2026-12", sort="best", limit=10)["clips"]])
    check("in February, January", compilation.last_month("zed", at(2027, 2, 28))["moments"] == [7100])
    check("a month with none says so", "No clips of zed" in refused(lambda: compilation.last_month("zed", at(2026, 6, 1))))
    check("no streamer is refused", refused(lambda: compilation.last_month("")))

    # 6.77.0: the reminder
    day = lambda *d: time.mktime((*d, 0, 0, 0, 0, 0, -1))      # noqa: E731
    dates = lambda every, n, *d: compilation._dates(every, n, at(*d))      # noqa: E731
    check("weekly: today counts, and across a new year", dates("week", 4, 2027, 1, 1) == (day(2027, 1, 1), day(2027, 1, 8))
          and dates("week", 3, 2027, 1, 1) == (day(2026, 12, 31), day(2027, 1, 7)), dates("week", 3, 2027, 1, 1))
    check("monthly, before and after its day", dates("month", 15, 2027, 1, 10) == (day(2026, 12, 15), day(2027, 1, 15))
          and dates("month", 15, 2026, 12, 20) == (day(2026, 12, 15), day(2027, 1, 15)), dates("month", 15, 2027, 1, 10))
    check("the last day of a month, however long it is", dates("month", 0, 2027, 2, 28) == (day(2027, 2, 28), day(2027, 3, 31))
          and dates("month", 0, 2027, 3, 1) == (day(2027, 2, 28), day(2027, 3, 31)), dates("month", 0, 2027, 3, 1))
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE versions SET rendered_at=? WHERE moment_id=7100", (at(2027, 1, 2),))
    c.close()
    compilation._kept_reminder(last=at(2027, 1, 1))
    got = compilation.set_reminder({"every": "month", "day": 5}, at(2027, 1, 5))
    check("picked on its own day, it starts with the next one", got["due"] == 0 and got["next"] == day(2027, 2, 5) and compilation.due(at(2027, 2, 4)) == "", got)
    got = compilation.reminder(at(2027, 2, 6))
    check("due from its day, with the clips since the last one", compilation.due(at(2027, 2, 6)) == "month" and got["due"] == day(2027, 2, 5)
          and got["moments"] == [7100], got)
    compilation.set_reminder({"skip": True}, at(2027, 2, 6))
    check("Not this time: quiet until the next one", compilation.due(at(2027, 3, 4)) == "" and compilation.due(at(2027, 3, 5)) == "month")
    compilation._kept_reminder(last=at(2027, 3, 6))
    check("one made: quiet until the next one", compilation.due(at(2027, 4, 4)) == "" and compilation.due(at(2027, 4, 5)) == "month")
    check("no clip that's in a compilation already", 6002 not in compilation.reminder(at(2027, 4, 5))["moments"] and compilation.reminder(at(2027, 4, 5))["moments"] == [])
    for bad in ({"every": "day", "day": 1}, {"every": "week", "day": 7}, {"every": "month", "day": 29}, {"every": "month"}, {"every": "week", "day": True}):
        check(f"{bad} is refused", refused(lambda bad=bad: compilation.set_reminder(bad)))
    compilation.set_reminder({"every": "", "day": 0})
    check("Never: never due", compilation.due(at(2030, 1, 1)) == "" and compilation.reminder(at(2030, 1, 1))["moments"] == [])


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
    chapters_and_again(red, green, blue)
    ledger.stop(10)
    print("PASSED" if not failures else f"FAILED ({len(failures)}): {failures}")
    sys.exit(1 if failures else 0)


main()
