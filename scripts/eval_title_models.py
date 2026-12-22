"""
Do titles get worse with a lighter Whisper? (docs/plans/background-clipping.md §5: turbo for titles.)

  python scripts/eval_title_models.py SESSIONS --models gaming_runs/models --out gaming_runs/titles --clips 60
  python scripts/eval_title_models.py --score gaming_runs/titles/turbo-q5-b5 RATINGS_A.json RATINGS_B.json

SESSIONS is a folder of live session folders (moments.json and moments/moment_0001.mp4 ...). Each moment's sound, with the
margin the app hears around it, goes through large-v3 at beam 5 (what titles use today) and each candidate, then through the
app's own title code. Chat isn't kept with a session, so these titles rest on the words alone: a harder test of the words
than real use, where chat has a say too.

For each candidate it writes a blind page (rate.html, eval_titles.py's) of the titles that differ, and key.json. A lighter
model is there to be lighter, not better, so the ship rule is turned round: it ships if large-v3's titles win fewer than
60% of the comparisons that aren't "Same", over two raters. Nothing in SESSIONS is changed. Run it again to go on.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import bench_whisper as bw
import eval_titles as et           # a throwaway data folder, before anything of the app's is loaded

BASE = ("large-v3", 5)
CANDIDATES = [("turbo-q5", 5), ("turbo-q5", 1)]
LIMIT = 0.60
BATCH = 7                             # clips to one start of whisper-cli


def pick(root: str, n: int) -> list:
    """n moments [(id, video, moment, streamer, title)], in turn from each session; the same ones every time."""
    rnd, by = random.Random(2), []
    for d in sorted(Path(root).iterdir()):
        data = et._read(str(d / "moments.json")) or {}
        meta = et._read(str(d / "meta.json")) or {}
        rows = []
        for m in data.get("moments", []) if isinstance(data, dict) else []:
            v = d / "moments" / f"moment_{int(m.get('moment') or 0):04d}.mp4"
            if v.is_file() and float(m.get("end") or 0) - float(m.get("start") or 0) >= 5:
                rows.append((f"{d.name}#{m['moment']}", str(v), m, meta.get("streamer", ""), meta.get("title", "")))
        rnd.shuffle(rows)
        if rows:
            by.append(rows)
    rnd.shuffle(by)
    out = []
    while len(out) < n and any(by):
        for rows in by:
            if rows and len(out) < n:
                out.append(rows.pop())
    return out


def sound(video: str, m: dict) -> tuple:
    """(where it starts, the moment's sound), as listening.ensure_words asks for it."""
    import whisper
    a = max(0.0, float(m["start"]) - 9.0)              # server.TX_MARGIN and a second of overlap
    return a, whisper.extract_audio(video, a, float(m["end"]) + 9.0 - a)


def hear(clips: list, model: str, beam: int, where: dict, app: Path):
    """Yields (id, words) for clips [(id, video, moment)]. One start of whisper-cli hears them all, one after another: the
    model loads once, not once a clip. It stops when a game or the app wants the card, and what's done is kept."""
    import whisper
    import whispercpp
    with tempfile.TemporaryDirectory(prefix="titles_") as work:
        begins, files = {}, []
        for n, (cid, video, m) in enumerate(clips):
            a, audio = sound(video, m)
            if audio is None or audio.size < 1600:
                yield cid, []
                continue
            whispercpp._write_wav(os.path.join(work, f"{n}.wav"), audio)
            begins[n] = (cid, a)
            files += ["-f", f"{n}.wav", "-of", str(n)]
        if not begins:
            return
        c = whispercpp.command("large-v3", "en")
        c[0], c[c.index("-m") + 1] = str(app / whispercpp.BIN_NAME), where[model]
        c[c.index("-bs") + 1], c[c.index("-vm") + 1] = str(beam), str(app / whispercpp.VAD[0])
        k = c.index("-f")
        c[k:k + 4] = files
        with open(os.path.join(work, "log.txt"), "w+", encoding="utf-8", errors="replace") as log:
            p = subprocess.Popen(c, cwd=work, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            stopped = ""
            try:
                while p.poll() is None and not stopped:
                    time.sleep(1)
                    stopped = bw._taken(p.pid)
            finally:
                if p.poll() is None:
                    p.kill()
                p.wait()
            log.seek(0)
            said = log.read()
        if stopped:
            print(f"  stopped: {stopped}", flush=True)
        elif p.returncode or "using Vulkan" not in said:
            raise RuntimeError(f"whisper-cli didn't finish on the card (code {p.returncode}): {said[-300:]}")
        for n, (cid, a) in begins.items():
            try:
                with open(os.path.join(work, f"{n}.json"), encoding="utf-8") as f:
                    got = whispercpp._words(json.load(f), whisper._HALLUCINATION)
            except (OSError, ValueError):
                if stopped:
                    continue                           # not heard yet, or cut off while it was being written
                raise
            yield cid, [{"start": round(w["start"] + a, 3), "end": round(w["end"] + a, 3), "word": w["word"]} for w in got]


def title(words: list, m: dict, streamer: str, stream: str) -> str:
    import server
    pr = {"workdir": "", "chat": [], "chat_delay": 6.0, "info": {"has_audio": True}, "streamer": streamer, "title": stream, "source": streamer}
    d = {k: float(m[k]) for k in ("start", "end", "peak") if k in m}
    server._title_clip(pr, d, words, set())
    return d["title"]


def verdict(folder: str, ratings: list) -> dict:
    """score_pairs turned round: how often large-v3 won."""
    t = et.score_pairs(et._read(os.path.join(folder, "key.json")), ratings)["title"]
    told = t["wins"] + t["losses"]
    rate = t["losses"] / told if told else 0.0
    return {"large-v3 won": t["losses"], "lighter won": t["wins"], "same": t["same"], "same title": t["auto_same"],
            "large-v3's share": round(rate, 3), "raters": t["raters"], "ship": rate < LIMIT and len(ratings) >= 2}


def main() -> int:
    p = argparse.ArgumentParser(description="Blind test of titles from a lighter Whisper against today's.")
    p.add_argument("folder", nargs="?")
    p.add_argument("--models")
    p.add_argument("--out", default="gaming_runs/titles")
    p.add_argument("--clips", type=int, default=60)
    p.add_argument("--score", nargs="+", metavar="FILE", help="a candidate's folder, then each rater's ratings .json")
    a = p.parse_args()
    if a.score:
        print(json.dumps(verdict(a.score[0], a.score[1:]), indent=1))
        return 0
    if not a.folder or not a.models:
        p.error("SESSIONS and --models are needed")
    app = Path(os.environ["LOCALAPPDATA"]) / "ClipRadar" / "whisper-vulkan"
    where = {m: str(((app if m == "large-v3" else Path(a.models)) / f).resolve()) for m, f in bw.MODELS.items()}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "words.jsonl"
    have = {}
    for x in log.read_text(encoding="utf-8").splitlines() if log.is_file() else []:
        r = json.loads(x)
        have[r["id"], r["model"], r["beam"]] = r["words"]
    clips, runs = pick(a.folder, a.clips), [BASE, *CANDIDATES]
    while left := [(r, c[:3]) for r in runs for c in clips if (c[0], *r) not in have]:
        bw._free()
        model, beam = left[0][0]
        for cid, words in hear([c for r, c in left if r == left[0][0]][:BATCH], model, beam, where, app):
            have[cid, model, beam] = words
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"id": cid, "model": model, "beam": beam, "words": words}) + "\n")
        print(f"{len(have)} of {len(clips) * len(runs)} listens", flush=True)
    for model, beam in CANDIDATES:
        pairs = []
        for n, (cid, _v, m, who, stream) in enumerate(clips, 1):
            base, new = have[cid, *BASE], have[cid, model, beam]
            said = " ".join(w["word"] for w in base if m["start"] - 0.2 <= w["start"] <= m["end"])
            other = " ".join(w["word"] for w in new if m["start"] - 0.2 <= w["start"] <= m["end"])
            # what was said, from both: with only one model's words shown, its titles would look right by themselves
            heard = said if re.sub(r"\W", "", said.lower()) == re.sub(r"\W", "", other.lower()) else \
                " / OR: ".join(sorted((said or "(nothing)", other or "(nothing)")))
            pairs.append({"id": cid, "project": f"Clip {n}", "n": n, "game": "", "ctx": {"transcript": heard, "chat": []},
                          "title": {"baseline": title(base, m, who, stream), "new": title(new, m, who, stream)},
                          "caption": {"baseline": "", "new": ""}})
        folder = out / f"{model}-b{beam}"
        folder.mkdir(exist_ok=True)
        (folder / "results.json").write_text(json.dumps(pairs, indent=1), encoding="utf-8")
        key = et.write_pair_page(pairs, str(folder), random.Random(49))
        print(f"{model} beam {beam}: {len(key['items'])} titles differ, {key['auto_same']['title']} the same")
    return 0


if __name__ == "__main__":
    sys.exit(main())
