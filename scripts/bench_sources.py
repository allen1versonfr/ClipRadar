"""
One thing Clip Radar does on the graphics card, by itself, again and again (docs/plans/background-clipping.md §3.3,
run 5). Beside a game it gives that one thing's own spikes, without the others mixed in.

  python scripts/bench_sources.py title VIDEO --out gaming_runs/title --game Cyberpunk2077.exe --presentmon PM.exe

  title     Whisper on the card for 30 s of sound, a new whisper-cli each time (--model, large-v3 by default)
  render    a 30 s clip, decoded and encoded on the card, with a title and no captions
  cpudecode the same clip decoded on the processor (the plan's FFmpeg test, way 2)
  paced     the same clip as render, FFmpeg reading it at --pace times real time instead of as fast as it can
  cpuencode the same clip made without the card at all
  eraser    the song eraser on the card, one 10 s block after another
  reading   typeperf, as diagnostics and gpu.py start it
  probe     the encoder check of a session's first render

It runs the app's own code in this process, with your settings and models and a throwaway data folder. sources.json has when
each go started and ended. The window behind the game isn't here: record that with bench_gaming.py and the app open.
Like the other tests, it won't start while the installed Clip Radar is busy.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import audit_speed
import bench_gaming as bg
import bench_replay

SRC = Path(__file__).resolve().parent.parent / "src"
SOURCES = ("title", "render", "cpudecode", "paced", "cpuencode", "eraser", "reading", "probe")
LENGTH = 30.0


def places(duration: float, n: int) -> list:
    """Where in the video each go is taken from: spread over its middle, the same every time."""
    room = max(0.0, duration - LENGTH)
    return [round(room * (0.1 + 0.8 * i / max(1, n - 1)), 1) for i in range(n)]


def _sound(engine, video: str, at: float, rate: int, channels: int, seconds: float):
    import numpy as np
    p = subprocess.run([engine.ffmpeg(), "-v", "error", "-nostdin", "-ss", str(at), "-t", str(seconds), "-i", video, "-vn", "-ac", str(channels),
                        "-ar", str(rate), "-f", "f32le", "-"], stdout=subprocess.PIPE, check=True)
    x = np.frombuffer(p.stdout, dtype=np.float32)
    return x if channels == 1 else x.reshape(-1, channels).T


def make(source: str, a, work: Path):
    """(go, times): go(i) does it once. What it needs is read first, so only the thing itself is measured."""
    import engine
    import render
    at = places(float(engine.probe(a.video)["duration"]), a.times)
    if source == "title":
        import whispercpp
        if not whispercpp.has_model(a.model):
            sys.exit(f"Whisper '{a.model}' for the card isn't here.")
        heard = [_sound(engine, a.video, t, 16000, 1, LENGTH) for t in at]
        return lambda i: whispercpp.transcribe(heard[i], a.model, "en", print)
    if source in ("render", "cpudecode", "paced", "cpuencode"):
        if source == "cpudecode":
            render.HW_DECODE = []
        if source == "paced":
            render.HW_DECODE = [*render.HW_DECODE, "-readrate", str(a.pace)]
        opts = render.RenderOpts(layout="full", captions=False, hw_encode=source != "cpuencode")
        if source != "cpuencode" and render.video_encoder(opts)[0] == "libx264":
            sys.exit("The card's encoder doesn't work here, so this would measure the processor.")
        return lambda i: render.render_clip(a.video, at[i], at[i] + LENGTH, str(work / f"{i}.mp4"), opts, title="Test", words=[])
    if source == "eraser":
        import numpy as np
        import songerase
        if songerase.model_path() is None:
            sys.exit("The song eraser isn't installed.")
        songerase.prepare()
        blocks = [_sound(engine, a.video, t, songerase.SR, 2, songerase.SEG / songerase.SR + 0.1)[:, :songerase.SEG].astype(np.float32) for t in at]
        songerase.erase_block(blocks[0])        # setting it up on the card isn't what's measured
        if songerase.status().get("where") != "gpu":
            sys.exit(f"The song eraser isn't on the card: {songerase.status().get('why')}")
        return lambda i: songerase.erase_block(blocks[i])
    if source == "reading":
        import diagnostics
        return lambda i: diagnostics._gpu_metrics()

    def probe(i):
        render._encoder_cache.clear()
        render.video_encoder(render.RenderOpts())
    return probe


def main() -> int:
    p = argparse.ArgumentParser(description="Run one of Clip Radar's jobs on the graphics card by itself, and measure it.")
    p.add_argument("source", choices=SOURCES)
    p.add_argument("video")
    p.add_argument("--out", required=True)
    p.add_argument("--times", type=int, default=10)
    p.add_argument("--gap", type=float, default=10, help="seconds between goes")
    p.add_argument("--model", default="large-v3")
    p.add_argument("--pace", type=float, default=1.5, help="paced: how many times real time")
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
    tmp = Path(tempfile.mkdtemp(prefix="clipradar_source_"))
    data = audit_speed.fresh_data(tmp)
    (tmp / "work").mkdir()
    os.environ.update(CLIPRADAR_DATA=data["data"], CLIPRADAR_WORK=str(tmp / "work"), CLIPRADAR_NO_BROWSER="1")
    sys.path.insert(0, os.path.abspath(a.src))
    rec, goes = None, []
    try:
        go = make(a.source, a, tmp / "work")
        rec = subprocess.Popen([sys.executable, bg.__file__, "record", "--out", a.out, "--seconds", "86400", "--app-pid", str(os.getpid()),
                                "--game", a.game, "--presentmon", a.presentmon, "--until-closed"], stdin=subprocess.PIPE)
        time.sleep(a.gap)
        for i in range(a.times):
            start = bg._now()
            go(i)
            goes.append({"start": round(start, 1), "end": round(bg._now(), 1)})
            time.sleep(a.gap)
        rec.stdin.close()
        rec.wait(30)
    finally:
        if rec and rec.poll() is None:
            rec.terminate()
        with open(os.path.join(a.out, "sources.json"), "w", encoding="utf-8") as f:
            json.dump({"source": a.source, "model": a.model if a.source == "title" else "", "gap": a.gap, "goes": goes}, f, indent=1)
        bench_replay.clear(tmp)
    took = sorted((g["end"] - g["start"]) / 1000 for g in goes)
    print(f"{a.source}: {len(goes)} goes, median {took[len(took) // 2]:.1f} s, longest {took[-1]:.1f} s")
    return bg.main(["report", a.out])


if __name__ == "__main__":
    sys.exit(main())
