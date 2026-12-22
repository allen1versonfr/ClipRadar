"""
Clip Radar beside a game (docs/plans/background-clipping.md, phase 1): what each of its programs does on the graphics
card every 100 ms, lined up with the game's frame times. Only measures: it changes nothing in Clip Radar or the game.

  python scripts/bench_gaming.py record --out gaming_runs/alone --seconds 600 --game Cyberpunk2077.exe --presentmon PM.exe
  python scripts/bench_gaming.py record --out gaming_runs/live  --seconds 600 --game Cyberpunk2077.exe --presentmon PM.exe
  python scripts/bench_gaming.py report gaming_runs/live --alone gaming_runs/alone

record writes, all on one clock (QueryPerformanceCounter, in ms):
  gpu.csv      t, who, engine, percent     only rows above 0. who: game, clipradar, ffmpeg, whisper, window, other
  vram.csv     t, who, mb                  once a second: the card's own memory each holds
  procs.csv    start, end, pid, who        Clip Radar's programs as they came and went, to the nearest 100 ms
  frames.csv   PresentMon's own file, a row per frame (needs --game and --presentmon)
  run.json     what was asked for, and how well the sampling kept up

Without PresentMon there are no frame times: the report says so rather than guessing them from the load.
PresentMon needs admin rights or the Performance Log Users group. Windows only; no packages needed.
"""

from __future__ import annotations

import argparse
import csv
import ctypes as C
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time

EVERY = 0.1                # seconds between readings
SPIKE_MS = 50.0            # the plan's §2: a frame longer than this is a spike
NEAR_MS = 100.0            # work on the card this close to a spike counts as beside it
WORKING = 5.0              # percent of an engine: less isn't work worth naming
APP = "clipradar.exe"
KINDS = {"whisper-cli.exe": "whisper", "whisper-server.exe": "whisper", "ffmpeg.exe": "ffmpeg", "msedgewebview2.exe": "window"}
OURS = ("clipradar", "ffmpeg", "whisper", "window")
_ENGINE = re.compile(r"pid_(\d+)_luid_(\w+?)_phys_(\d+)_eng_(\d+)_engtype_(.*)", re.I)
_MEMORY = re.compile(r"pid_(\d+)_luid_", re.I)


# ---- working things out (no Windows needed: tests/test_bench_gaming.py) ------

def who_is(procs: dict, game: str = "", app: str = APP, root: int = 0) -> dict:
    """{pid: who} from {pid: (parent, name)}. FFmpeg, Whisper and WebView2 count as Clip Radar's only when Clip Radar
    started them: OBS runs FFmpeg too, and half of Windows runs WebView2. root: go by this process instead of the
    name, for bench_replay.py's copy of the app (and the owner's own Clip Radar is then "other")."""
    def is_app(pid):
        return pid == root if root else procs[pid][1].lower() == app
    out = {}
    for pid, (_, name) in procs.items():
        n = name.lower()
        if game and n == game.lower():
            out[pid] = "game"
            continue
        at, seen = pid, set()
        while at in procs and at not in seen and not is_app(at):
            seen.add(at)
            at = procs[at][0]
        ours = at in procs and is_app(at)
        out[pid] = KINDS.get(n, "clipradar") if ours else "other"
    return out


def percents(before: dict, now: dict, ms: float) -> dict:
    """{(pid, engine): percent} between two readings of {instance: running time in 100 ns}. A counter that went
    backwards belongs to a new process under an old number, so it's left out."""
    out: dict = {}
    for name, v in now.items():
        m = _ENGINE.match(name)
        if not m or name not in before or v <= before[name] or ms <= 0:
            continue
        pct = 100.0 * (v - before[name]) / (ms * 10_000)
        key = (int(m[1]), (m[5] or "engine " + m[4]).lower())
        out[key] = max(out.get(key, 0.0), min(100.0, pct))      # the busiest engine of a kind, as Task Manager does
    return out


def frame_stats(ms: list) -> dict:
    """Average FPS, 1% low (the average over the slowest 1% of frames) and spikes, from frame times."""
    if not ms:
        return {}
    slow = sorted(ms, reverse=True)[:max(1, len(ms) // 100)]
    total = sum(ms)
    spikes = sum(1 for x in ms if x > SPIKE_MS)
    return {"frames": len(ms), "seconds": round(total / 1000, 1), "fps": round(1000 * len(ms) / total, 1),
            "low1": round(1000 * len(slow) / sum(slow), 1), "worst_ms": round(max(ms), 1), "spikes": spikes,
            "spikes_per_hour": round(spikes * 3_600_000 / total, 1)}


def beside(start: float, end: float, work: list) -> list:
    """Clip Radar's work on the card around a spike: [(who, engine, highest percent)], the busiest first."""
    top: dict = {}
    for t, who, engine, pct in work:
        # a reading covers the 100 ms before it
        if who in OURS and pct >= WORKING and t - EVERY * 1000 <= end + NEAR_MS and t >= start - NEAR_MS:
            top[(who, engine)] = max(top.get((who, engine), 0.0), pct)
    return sorted(((w, e, p) for (w, e), p in top.items()), key=lambda x: -x[2])


def read_frames(path: str, game: str = "") -> list:
    """[(start ms, frame ms)] from PresentMon 2.x's CSV, recorded with --qpc_time_ms."""
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        head = rows.fieldnames or []
        at = next((c for c in head if c.lower() in ("cpustartqpctimeinms", "cpustartqpctime")), None)
        took = next((c for c in head if c.lower() == "msbetweenpresents"), None)
        if not at or not took:
            raise ValueError("This isn't a PresentMon file with CPUStartQPCTimeInMs and MsBetweenPresents columns.")
        for r in rows:
            if game and (r.get("Application") or "").lower() != game.lower():
                continue
            try:
                out.append((float(r[at]), float(r[took])))
            except (TypeError, ValueError):
                continue                                # "NA"
    return out


# ---- reading Windows' counters -----------------------------------------------

def _pdh():
    from ctypes import wintypes as W

    class Raw(C.Structure):
        _fields_ = [("status", W.DWORD), ("at", W.FILETIME), ("first", C.c_longlong), ("second", C.c_longlong), ("n", W.DWORD)]

    class Item(C.Structure):
        _fields_ = [("name", W.LPWSTR), ("raw", Raw)]
    dll = C.WinDLL("pdh")
    dll.PdhOpenQueryW.argtypes = (W.LPCWSTR, C.c_size_t, C.POINTER(C.c_void_p))
    dll.PdhAddEnglishCounterW.argtypes = (C.c_void_p, W.LPCWSTR, C.c_size_t, C.POINTER(C.c_void_p))
    dll.PdhCollectQueryData.argtypes = (C.c_void_p,)
    dll.PdhGetRawCounterArrayW.argtypes = (C.c_void_p, C.POINTER(W.DWORD), C.POINTER(W.DWORD), C.c_void_p)
    return dll, W, Item


class Counter:
    """One wildcard counter, read raw. Its English name works on every language of Windows."""
    def __init__(self, path: str):
        self.dll, self.W, self.Item = _pdh()
        self.q, self.h = C.c_void_p(), C.c_void_p()
        if self.dll.PdhOpenQueryW(None, 0, C.byref(self.q)) or self.dll.PdhAddEnglishCounterW(self.q, path, 0, C.byref(self.h)):
            raise RuntimeError(f"Windows doesn't offer the counter {path}")

    def read(self) -> dict:
        if self.dll.PdhCollectQueryData(self.q):
            return {}
        size, n = self.W.DWORD(0), self.W.DWORD(0)
        self.dll.PdhGetRawCounterArrayW(self.h, C.byref(size), C.byref(n), None)
        if not size.value:
            return {}
        buf = C.create_string_buffer(size.value)
        if self.dll.PdhGetRawCounterArrayW(self.h, C.byref(size), C.byref(n), buf):
            return {}
        items = C.cast(buf, C.POINTER(self.Item))
        return {items[i].name: items[i].raw.first for i in range(n.value)}


def processes() -> dict:
    """{pid: (parent, name)}"""
    from ctypes import wintypes as W

    class Entry(C.Structure):
        _fields_ = [("size", W.DWORD), ("usage", W.DWORD), ("pid", W.DWORD), ("heap", C.c_size_t), ("module", W.DWORD),
                    ("threads", W.DWORD), ("parent", W.DWORD), ("pri", C.c_long), ("flags", W.DWORD), ("name", W.WCHAR * 260)]
    k = C.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = W.HANDLE
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = (W.HANDLE, C.POINTER(Entry))
    k.CloseHandle.argtypes = (W.HANDLE,)
    snap, e, out = k.CreateToolhelp32Snapshot(2, 0), Entry(), {}
    e.size = C.sizeof(Entry)
    more = k.Process32FirstW(snap, C.byref(e))
    while more:
        out[e.pid] = (e.parent, e.name)
        more = k.Process32NextW(snap, C.byref(e))
    k.CloseHandle(snap)
    return out


def at_work(status: dict, queue: dict, names: list) -> str:
    """What the installed Clip Radar is doing that a test would slow down, and that would spoil the test ('' for nothing)."""
    if status.get("live"):
        return "Clip Radar is clipping a live stream"
    if any(i.get("status") in ("queued", "rendering") for i in queue.get("items") or []):
        return "Clip Radar has clips to render"
    if status.get("running"):
        return "Clip Radar is downloading or working on a video"
    return "Clip Radar's Whisper is running" if any(n.lower() in ("whisper-cli.exe", "whisper-server.exe") for n in names) else ""


def installed_at_work(mine: int = 0) -> str:
    """at_work() for the Clip Radar that's open now. It only reads. A copy that's open but doesn't answer counts as busy.
    mine: the caller's own whisper-cli, which isn't Clip Radar's."""
    import urllib.request
    names = [n for pid, (_, n) in processes().items() if pid != mine]
    if not any(n.lower() == APP for n in names):
        return at_work({}, {}, names)
    try:
        with open(os.path.join(os.environ["LOCALAPPDATA"], "ClipRadar", "instance.json"), encoding="utf-8") as f:
            port = int(json.load(f)["port"])
        got = []
        for path in ("status", "queue"):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/{path}", timeout=10) as r:
                got.append(json.load(r))
        return at_work(got[0], got[1], names)
    except (OSError, ValueError, KeyError, TypeError):
        return "Clip Radar is open and didn't say what it's doing"


def _now() -> float:
    return time.perf_counter() * 1000       # QueryPerformanceCounter in ms: PresentMon's --qpc_time_ms


def record(a) -> int:
    if sys.platform != "win32":
        sys.exit("This measures Windows' graphics counters, so it only runs on Windows.")
    os.makedirs(a.out, exist_ok=True)
    if os.path.exists(os.path.join(a.out, "run.json")):
        sys.exit(f"{a.out} already holds a run. Pick another folder, so it isn't overwritten.")
    engines, memory = Counter(r"\GPU Engine(*)\Utilization Percentage"), Counter(r"\GPU Process Memory(*)\Dedicated Usage")
    pm, frames, note = None, os.path.join(a.out, "frames.csv"), ""
    if a.presentmon and a.game:
        a.presentmon = os.path.abspath(a.presentmon)        # Windows won't start a relative path written with /
        pm = subprocess.Popen([a.presentmon, "--process_name", a.game, "--output_file", frames, "--qpc_time_ms", "--no_console_stats",
                               "--session_name", "ClipRadarBench", "--timed", str(int(a.seconds)), "--terminate_after_timed"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    else:
        note = "no frame times: --game and --presentmon weren't both given"
    late, seen, reads, over = 0, {}, 0, threading.Event()
    if a.until_closed:                      # bench_sources.py doesn't know beforehand how long its goes take
        threading.Thread(target=lambda: (sys.stdin.read(), over.set()), daemon=True).start()
    with open(os.path.join(a.out, "gpu.csv"), "w", newline="", encoding="utf-8") as g, \
            open(os.path.join(a.out, "vram.csv"), "w", newline="", encoding="utf-8") as v:
        gw, vw = csv.writer(g), csv.writer(v)
        gw.writerow(["t", "who", "engine", "percent"])
        vw.writerow(["t", "who", "mb"])
        before, was = engines.read(), _now()
        began = was
        try:
            while _now() - began < a.seconds * 1000 and not over.is_set():
                reads += 1
                wait = began + reads * EVERY * 1000 - _now()
                if wait > 0:
                    time.sleep(wait / 1000)
                elif wait < -EVERY * 1000:
                    late += 1
                now, at = engines.read(), _now()
                who = who_is(processes(), a.game, root=a.app_pid)
                for pid, w in who.items():
                    if w in OURS or w == "game":
                        seen.setdefault((pid, w), [at, at])[1] = at
                load: dict = {}
                for (pid, engine), pct in percents(before, now, at - was).items():
                    key = (who.get(pid, "other"), engine)
                    load[key] = min(100.0, load.get(key, 0.0) + pct)
                for (w, engine), pct in sorted(load.items()):
                    if pct >= 0.05:
                        gw.writerow([f"{at:.1f}", w, engine, f"{pct:.1f}"])
                before, was = now, at
                if reads % round(1 / EVERY) == 0:
                    held: dict = {}
                    for name, b in memory.read().items():
                        m = _MEMORY.match(name)
                        if m:
                            w = who.get(int(m[1]), "other")
                            held[w] = held.get(w, 0) + b
                    for w, b in sorted(held.items()):
                        vw.writerow([f"{at:.1f}", w, f"{b / 2 ** 20:.0f}"])
        except KeyboardInterrupt:
            note = (note + "; " if note else "") + "stopped early"
            if pm:
                pm.terminate()
    if pm:
        if over.is_set():                   # asked to stop, so its file is finished properly
            subprocess.run([a.presentmon, "--terminate_existing_session", "--session_name", "ClipRadarBench"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15)
        try:
            said = pm.communicate(timeout=15)[0]
        except subprocess.TimeoutExpired:
            pm.kill()
            said = "it didn't finish"
        if not os.path.isfile(frames):
            note = (note + "; " if note else "") + f"no frame times: PresentMon said: {said.strip()[-300:]}"
    with open(os.path.join(a.out, "procs.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["start", "end", "pid", "who"])
        w.writerows([f"{s:.1f}", f"{e:.1f}", pid, who_] for (pid, who_), (s, e) in sorted(seen.items(), key=lambda x: x[1][0]))
    with open(os.path.join(a.out, "run.json"), "w", encoding="utf-8") as f:
        json.dump({"game": a.game, "seconds": round((_now() - began) / 1000, 1), "reads": reads, "late": late, "note": note}, f, indent=1)
    print(f"Wrote {a.out}: {reads} readings, {late} late.{' ' + note + '.' if note else ''}")
    return 0


# ---- the report ----------------------------------------------------------------

def _rows(run: str, name: str) -> list:
    with open(os.path.join(run, name), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _frames(run: str) -> list:
    p = os.path.join(run, "frames.csv")
    with open(os.path.join(run, "run.json"), encoding="utf-8") as f:
        game = json.load(f)["game"]
    return read_frames(p, game) if os.path.isfile(p) else []


def report(run: str, alone: str = "") -> str:
    with open(os.path.join(run, "run.json"), encoding="utf-8") as f:
        info = json.load(f)
    work = [(float(r["t"]), r["who"], r["engine"], float(r["percent"])) for r in _rows(run, "gpu.csv")]
    out = [f"# {os.path.basename(os.path.normpath(run))}", "",
           f"{info['seconds']:.0f} s, {info['reads']} readings, {info['late']} late." + (f" Note: {info['note']}." if info["note"] else ""), ""]
    frames = _frames(run)
    if frames:
        mine, base = frame_stats([x[1] for x in frames]), frame_stats([x[1] for x in _frames(alone)]) if alone else {}
        out += ["| Game | This run |" + (" Alone | Change |" if base else ""), "|---|---|" + ("---|---|" if base else "")]
        for key, label in (("fps", "Average FPS"), ("low1", "1% low FPS"), ("spikes_per_hour", f"Frames over {SPIKE_MS:.0f} ms, an hour"),
                           ("worst_ms", "Longest frame, ms")):
            row = f"| {label} | {mine[key]} |"
            if base:
                row += f" {base[key]} | " + (f"{100 * (mine[key] / base[key] - 1):+.1f}% |" if key in ("fps", "low1") else f"{mine[key] - base[key]:+.1f} |")
            out.append(row)
        out += ["", "## Spikes", ""]
        spikes = sorted(((t, ms) for t, ms in frames if ms > SPIKE_MS), key=lambda x: -x[1])
        first = frames[0][0]
        out += [f"- {ms:.0f} ms at {(t - first) / 1000:.1f} s: " +
                (", ".join(f"{w} {e} {p:.0f}%" for w, e, p in beside(t, t + ms, work)[:4]) or "nothing of Clip Radar's on the card")
                for t, ms in spikes[:20]] or ["None."]
    else:
        out.append("**Frame times weren't measured**, so this says what was on the card, not what the game felt.")
    out += ["", "## On the card", "", "| Who | Engine | Seconds at work | Median while working | Highest |", "|---|---|---|---|---|"]
    by: dict = {}
    for _, who, engine, pct in work:
        if pct >= WORKING:
            by.setdefault((who, engine), []).append(pct)
    out += [f"| {w} | {e} | {len(p) * EVERY:.1f} | {statistics.median(p):.0f}% | {max(p):.0f}% |"
            for (w, e), p in sorted(by.items(), key=lambda x: -len(x[1]))]
    out += ["", "## Card memory", "", "| Who | Median | Highest |", "|---|---|---|"]
    mem: dict = {}
    for r in _rows(run, "vram.csv"):
        mem.setdefault(r["who"], []).append(float(r["mb"]))
    out += [f"| {w} | {statistics.median(m):.0f} MB | {max(m):.0f} MB |" for w, m in sorted(mem.items(), key=lambda x: -max(x[1]))]
    n: dict = {}
    for r in _rows(run, "procs.csv"):
        n.setdefault(r["who"], []).append((float(r["end"]) - float(r["start"])) / 1000)
    out += ["", "## Programs", "", "| Who | Seen | Longest |", "|---|---|---|"]
    out += [f"| {w} | {len(s)} | {max(s):.1f} s |" for w, s in sorted(n.items())]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Measure Clip Radar beside a game (docs/plans/background-clipping.md, phase 1).")
    sub = p.add_subparsers(dest="do", required=True)
    r = sub.add_parser("record")
    r.add_argument("--out", required=True)
    r.add_argument("--seconds", type=float, default=60)
    r.add_argument("--game", default="", help="the game's program, as in Cyberpunk2077.exe")
    r.add_argument("--presentmon", default="", help="PresentMon 2.x's console .exe")
    r.add_argument("--app-pid", type=int, default=0, help="follow this copy of Clip Radar instead of the installed one")
    r.add_argument("--until-closed", action="store_true", help="stop when stdin closes, if that's before --seconds")
    s = sub.add_parser("report")
    s.add_argument("run")
    s.add_argument("--alone", default="", help="the run of the game by itself, to compare with")
    a = p.parse_args(argv)
    if a.do == "record":
        return record(a)
    text = report(a.run, a.alone)
    with open(os.path.join(a.run, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    sys.exit(main())
