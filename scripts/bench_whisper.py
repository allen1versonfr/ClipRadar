"""
Lighter Whisper models for titles on this PC's graphics card (docs/plans/background-clipping.md §5): time, time spent
loading the model, and the card memory it takes, for the same sound with each model at beam 5 and beam 1.

  python scripts/bench_whisper.py CLIPS --models gaming_runs/models --out gaming_runs/whisper --clips 20

CLIPS is a folder with rendered clips in it (searched). Nothing in it is changed. It uses the installed Clip Radar's
whisper-cli and large-v3, one run at a time, every setting on one clip before the next, and the order turned round from
clip to clip, so a busy moment on the PC doesn't fall on one model. It waits while a full-screen program is in front, or
Clip Radar is live, rendering or listening, and does a run again when that started partway. Run it again to go on where
it stopped. "Differs" is how far the words are from large-v3 at
beam 5: that's agreement, not accuracy. Which titles are better is scripts/eval_titles.py's question.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import bench_gaming as bg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
MODELS = {"large-v3": "ggml-large-v3.bin", "turbo": "ggml-large-v3-turbo.bin", "turbo-q8": "ggml-large-v3-turbo-q8_0.bin",
          "turbo-q5": "ggml-large-v3-turbo-q5_0.bin"}
RUNS = [(m, b) for m in MODELS for b in (5, 1)]
BASE = ("large-v3", 5)


def pick(folder: str, n: int) -> list:
    """n clips, taken in turn from each stream so one doesn't fill the list; the same ones every time."""
    by: dict = {}
    for p in sorted(Path(folder).rglob("*.mp4")):
        if p.parent.name == "tiktok":
            by.setdefault(str(p.parent), []).append(str(p))
    rnd, out = random.Random(1), []
    for v in by.values():
        rnd.shuffle(v)
    while len(out) < n and any(by.values()):
        for v in by.values():
            if v and len(out) < n:
                out.append(v.pop())
    return out


def plain(text: str) -> list:
    return re.findall(r"[\w']+", text.lower())


def differs(a: list, b: list) -> float:
    """Words changed, missing or added to turn a into b, as a share of a's length (word error rate)."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        was, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            was, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, was + (x != y))
    return row[-1] / max(1, len(a))


def _taken(mine: int = 0) -> str:
    import gpu
    return "a full-screen program is in front" if gpu.game_up() else bg.installed_at_work(mine)


def _free() -> None:
    """Wait until the card is nobody else's. On 2026-12-22 this test ran beside a live session and slowed its titles."""
    said = ""
    while why := _taken():
        if why != said:
            print(f"  waiting: {why}", flush=True)
            said = why
        time.sleep(10)


def run(exe: str, model: str, vad: str, wav: str, beam: int, out: str) -> dict:
    """One title's Whisper, as whispercpp.command() runs it."""
    cmd = [exe, "-m", model, "-f", wav, "-of", out, "-oj", "-l", "en", "-bs", str(beam), "-mc", "0", "-ml", "1", "-sow", "-t",
           str(max(1, min(4, (os.cpu_count() or 2) - 1))), "--vad", "-vm", vad, "-vsd", "400", "-vspd", "0", "-vp", "400"]
    top, over, mem = [0], threading.Event(), bg.Counter(r"\GPU Process Memory(*)\Dedicated Usage")
    began = time.perf_counter()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def watch():
        while not over.is_set():
            held = sum(v for k, v in mem.read().items() if k.startswith(f"pid_{p.pid}_"))
            top[0] = max(top[0], held)
            time.sleep(0.05)
    t = threading.Thread(target=watch)
    t.start()
    said = p.communicate()[0]
    took = time.perf_counter() - began
    over.set()
    t.join()
    load = re.search(r"load time =\s*([\d.]+) ms", said)
    if p.returncode or "using Vulkan" not in said or not load:
        raise RuntimeError(f"whisper-cli stopped with code {p.returncode}, or wasn't on the card: {said[-400:]}")
    with open(out + ".json", encoding="utf-8") as f:
        text = " ".join(s["text"].strip() for s in json.load(f)["transcription"] if s["text"].strip())
    return {"seconds": round(took, 2), "load": round(float(load[1]) / 1000, 2), "mb": round(top[0] / 2 ** 20), "text": text}


def table(rows: list) -> str:
    done: dict = {}
    for r in rows:
        done.setdefault(r["clip"], {})[(r["model"], r["beam"])] = r
    full = [c for c in done.values() if len(c) == len(RUNS)]
    out = [f"{len(full)} clips, {sum(c[BASE]['length'] for c in full):.0f} s of sound. Medians per title.", "",
           "| Model | Beam | Time | Of it loading | Slowest | Card memory, highest | Differs from large-v3 beam 5 |", "|---|---|---|---|---|---|---|"]
    for k in RUNS:
        rs = [c[k] for c in full]
        if rs:
            words = sum(len(plain(c[BASE]["text"])) for c in full)
            off = sum(differs(plain(c[BASE]["text"]), plain(c[k]["text"])) * len(plain(c[BASE]["text"])) for c in full) / max(1, words)
            out.append(f"| {k[0]} | {k[1]} | {statistics.median(r['seconds'] for r in rs):.1f} s | {statistics.median(r['load'] for r in rs):.1f} s "
                       f"| {max(r['seconds'] for r in rs):.1f} s | {max(r['mb'] for r in rs)} MB | {100 * off:.0f}% |")
    return "\n".join(out) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description="Time lighter Whisper models for titles on the graphics card.")
    p.add_argument("folder")
    p.add_argument("--models", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--clips", type=int, default=20)
    p.add_argument("--ffmpeg", default="ffmpeg")
    a = p.parse_args()
    import engine
    app = Path(os.environ["LOCALAPPDATA"]) / "ClipRadar" / "whisper-vulkan"
    vad = str(app / "ggml-silero-v6.2.0.bin")
    where = {m: str((app if m == "large-v3" else Path(a.models)) / f) for m, f in MODELS.items()}
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    log = out / "runs.jsonl"
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []
    have = {(r["clip"], r["model"], r["beam"]) for r in rows}
    for i, clip in enumerate(pick(a.folder, a.clips)):
        wav = str(out / f"{i:02}.wav")
        if not os.path.isfile(wav):
            subprocess.run([a.ffmpeg, "-v", "error", "-y", "-i", clip, "-vn", "-ac", "1", "-ar", "16000", wav], check=True, stdin=subprocess.DEVNULL)
        length = float(engine.probe(clip)["duration"])
        for m, b in RUNS[i % len(RUNS):] + RUNS[:i % len(RUNS)]:
            if (i, m, b) in have:
                continue
            while True:
                _free()
                r = {"clip": i, "model": m, "beam": b, "length": round(length, 1),
                     **run(str(app / "whisper-cli.exe"), where[m], vad, wav, b, str(out / "words"))}
                if not _taken():
                    break
            rows.append(r)
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(r) + "\n")
        print(f"clip {i + 1}: done", flush=True)
    text = table(rows)
    (out / "SUMMARY.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
