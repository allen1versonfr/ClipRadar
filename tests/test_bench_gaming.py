"""
The gaming benchmark's sums (scripts/bench_gaming.py), on made-up readings: no game, graphics card or Windows needed.

  - whose program is whose: FFmpeg and WebView2 are Clip Radar's only when it started them
  - the card's load between two readings; a counter that went backwards is left out
  - average FPS, 1% low and spikes; which of Clip Radar's work sat beside a spike
  - PresentMon's file, and a report with and without frame times

  python tests/test_bench_gaming.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import bench_gaming as bg  # noqa: E402

failures = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  got: {got!r}"))
    if not ok:
        failures.append(name)


procs = {1: (0, "explorer.exe"), 10: (1, "ClipRadar.exe"), 11: (10, "ffmpeg.exe"), 12: (10, "msedgewebview2.exe"),
         13: (12, "msedgewebview2.exe"), 14: (10, "whisper-cli.exe"), 15: (10, "ClipRadar.exe"), 20: (1, "obs64.exe"),
         21: (20, "ffmpeg.exe"), 22: (1, "msedgewebview2.exe"), 30: (1, "Game.exe"), 40: (41, "a.exe"), 41: (40, "b.exe")}
who = bg.who_is(procs, "game.exe")
check("Clip Radar's own programs", [who[p] for p in (10, 11, 12, 13, 14, 15)] ==
      ["clipradar", "ffmpeg", "window", "window", "whisper", "clipradar"], who)
check("another program's FFmpeg and WebView2 aren't Clip Radar's", who[21] == who[22] == "other", who)
check("the game", who[30] == "game", who)
mine = bg.who_is({**procs, 50: (1, "python.exe"), 51: (50, "ffmpeg.exe")}, "game.exe", root=50)
check("a copy of the app followed by its process: its programs only, not the installed one's",
      [mine[p] for p in (50, 51, 10, 11, 30)] == ["clipradar", "ffmpeg", "other", "other", "game"], mine)
check("two processes naming each other as parent: no endless loop", who[40] == who[41] == "other", who)

E = "pid_{}_luid_0x0_0x1_phys_0_eng_{}_engtype_{}"
a = {E.format(5, 0, "3D"): 0, E.format(5, 1, "Compute 0"): 0, E.format(5, 2, "Compute 0"): 0, E.format(6, 0, "3D"): 900, E.format(7, 3, ""): 0}
b = {E.format(5, 0, "3D"): 500_000, E.format(5, 1, "Compute 0"): 250_000, E.format(5, 2, "Compute 0"): 750_000,
     E.format(6, 0, "3D"): 100, E.format(7, 3, ""): 9_000_000, E.format(8, 0, "3D"): 500_000}
got = bg.percents(a, b, 100.0)
check("load over 100 ms", got.get((5, "3d")) == 50.0, got)
check("the busiest engine of a kind", got.get((5, "compute 0")) == 75.0, got)
check("a counter that went backwards, or wasn't there before, is left out", (6, "3d") not in got and (8, "3d") not in got, got)
check("never over 100, and an engine without a name gets its number", got.get((7, "engine 3")) == 100.0, got)

check("Clip Radar live, rendering or listening: a test waits", all((bg.at_work({"live": "ab12"}, {}, []),
      bg.at_work({"live": ""}, {"items": [{"status": "queued"}]}, []), bg.at_work({"running": True}, {}, []), bg.at_work({}, {}, ["Whisper-CLI.exe"]))))
check("Clip Radar open with nothing to do: a test may run",
      bg.at_work({"live": ""}, {"items": [{"status": "done"}, {"status": "error"}]}, ["ClipRadar.exe", "ffmpeg.exe"]) == "")

s = bg.frame_stats([10.0] * 198 + [60.0, 100.0])
check("average FPS counts time, not frames", s["fps"] == round(1000 * 200 / 2140, 1), s)
check("1% low is the slowest 1% of frames", s["low1"] == 12.5, s)
check("spikes", s["spikes"] == 2 and s["worst_ms"] == 100.0, s)
check("no frames: no numbers", bg.frame_stats([]) == {})

work = [(1000.0, "whisper", "compute 0", 90.0), (1000.0, "game", "3d", 99.0), (1000.0, "window", "3d", 2.0), (5000.0, "ffmpeg", "copy", 50.0)]
check("beside a spike: Clip Radar's work near it, not the game's, nor what's too small or too far away",
      bg.beside(950, 1010, work) == [("whisper", "compute 0", 90.0)], bg.beside(950, 1010, work))
check("nothing beside a spike", bg.beside(3000, 3060, work) == [])

with tempfile.TemporaryDirectory() as d:
    def run(name, times, frames=True):
        r = os.path.join(d, name)
        os.makedirs(r)
        files = {"gpu.csv": "t,who,engine,percent\n1100.0,whisper,compute 0,90.0\n", "vram.csv": "t,who,mb\n1000.0,whisper,3100\n",
                 "procs.csv": "start,end,pid,who\n1000.0,3000.0,14,whisper\n",
                 "run.json": json.dumps({"game": "Game.exe", "seconds": 2, "reads": 20, "late": 0, "note": ""})}
        if frames:
            t, rows = 1000.0, ["Application,ProcessID,CPUStartQPCTimeInMs,MsBetweenPresents", "other.exe,2,1000,500", "Game.exe,3,NA,NA"]
            for ms in times:
                rows.append(f"Game.exe,3,{t},{ms}")
                t += ms
            files["frames.csv"] = "\n".join(rows) + "\n"
        for f, text in files.items():
            with open(os.path.join(r, f), "w", encoding="utf-8") as h:
                h.write(text)
        return r
    alone, live, bare = run("alone", [10.0] * 100), run("live", [10.0] * 9 + [80.0] + [10.0] * 90), run("bare", [], False)
    got = bg.read_frames(os.path.join(live, "frames.csv"), "game.exe")
    check("PresentMon's file: the game's frames only, NA left out", len(got) == 100 and got[0] == (1000.0, 10.0), got[:3])
    text = bg.report(live, alone)
    check("the report names what was beside the spike", "80 ms at 0.1 s: whisper compute 0 90%" in text, text)
    check("the report compares with the game alone", "| Average FPS | 93.5 | 100.0 | -6.5% |" in text, text)
    check("no frame times: the report says so", "Frame times weren't measured" in bg.report(bare), bg.report(bare))
    with open(os.path.join(bare, "frames.csv"), "w", encoding="utf-8") as h:
        h.write("Application,Nope\nGame.exe,1\n")
    try:
        bg.report(bare)
        check("another program's CSV is refused", False)
    except ValueError:
        check("another program's CSV is refused", True)

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
