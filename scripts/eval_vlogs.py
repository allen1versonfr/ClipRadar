"""
How well Clip Radar picks a vlog's moments, scored against YouTube's Most replayed graph (issue 206,
docs/audits/vlog-picks-2026-12-28.md). A developer tool, not shipped.

  python scripts/eval_vlogs.py fetch CORPUS ID [ID ...]     # sound, captions, comments and graph (no picture)
  python scripts/eval_vlogs.py score CORPUS                 # this checkout's automatic picks
  python scripts/eval_vlogs.py score CORPUS --src OTHER/src # another checkout's, to compare
  python scripts/eval_vlogs.py score CORPUS --count 5 --length 30   # same clip and time budget
  python scripts/eval_vlogs.py fit CORPUS                   # the numbers for src/vlogrank.py

CORPUS holds a folder a video, and optionally plan.json ([{"id", "creator", "set"}]): `fit` leaves out videos whose set
is "hold". Keep it outside the repository: the sound and comments are other people's.

With --replay the graph is an input too, so the result only measures how much of it the clips cover.
By default the graph is the answer key, so it's taken out before anything is ranked. A rewatched moment is a peak of 0.55 or more,
30 s from any higher one, not in the first 60 s or the last 30 s; it's caught when a clip comes within 3 s of its middle.
A clip is on a rewatched part when it touches one of 0.45 or more. "random" is what as many clips of the same lengths
catch when put anywhere: compare against it, since longer clips catch more by luck alone.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="eval_vlogs_"))      # the user's settings untouched


def peaks(graph: list, dur: float) -> list:
    out: list = []
    for a, b, v in sorted(graph, key=lambda s: -s[2]):
        mid = (a + b) / 2
        if v >= 0.55 and a > 60 and b < dur - 30 and all(abs(mid - o) > 30 for o in out):
            out.append(mid)
    return out


def marks(spans: list, graph: list, dur: float) -> np.ndarray:
    """[moments caught, moments, clips on a rewatched part, clips, seconds]"""
    pk = peaks(graph, dur)
    return np.array([sum(any(s - 3 <= p <= e + 3 for s, e in spans) for p in pk), len(pk),
                     sum(any(min(e, b) > max(s, a) and v >= 0.45 for a, b, v in graph) for s, e in spans), len(spans),
                     sum(e - s for s, e in spans)], float)


def by_luck(spans: list, graph: list, dur: float, tries: int = 100) -> np.ndarray:
    rng, tot, edge = np.random.default_rng(0), np.zeros(5), min(60, dur * 0.03)
    for _ in range(tries):
        put: list = []
        for s, e in spans:
            for _t in range(50):
                a = rng.uniform(edge, max(edge + 1, dur - edge - (e - s)))
                if all(a + e - s <= x or a >= y for x, y in put):
                    break
            put.append((a, a + e - s))
        tot += marks(put, graph, dur)
    return tot / tries


def fetch(corpus: str, ids: list):
    import engine
    import ytextra
    for vid in ids:
        d = os.path.join(corpus, vid)
        os.makedirs(d, exist_ok=True)
        subprocess.run([engine.which("yt-dlp"), "--ignore-config", "--no-playlist", "--no-warnings", "--write-comments",
                        "--write-info-json", "-f", "140/bestaudio", "--extractor-args",
                        f"youtube:max_comments={ytextra.MAX_COMMENTS},{ytextra.MAX_COMMENTS},0,0;comment_sort=top",
                        "-o", os.path.join(d, "audio.%(ext)s"), "https://www.youtube.com/watch?v=" + vid], check=True)
        with open(os.path.join(d, "audio.info.json"), encoding="utf-8") as f:
            info = json.load(f)
        y = ytextra.from_info(info)
        y["comments"], y["words"] = ytextra.comments_from_info(info, y["duration"]), ytextra.fetch_captions(info)
        print(vid, "graph" if y.get("heatmap") else "NO GRAPH: not scored", len(y["comments"]), "comments")
        ytextra.save(d, y)


def videos(corpus: str):
    """(id, Analysis, youtube.json without its graph, the graph) for each video that has one."""
    import analysis
    import audio_events
    if not audio_events.available():
        raise SystemExit("The laughter detector isn't here (src/models/audio_events.onnx): the ranking would be another one.")
    for d in sorted(glob.glob(os.path.join(corpus, "*", ""))):
        try:
            with open(os.path.join(d, "youtube.json"), encoding="utf-8") as f:
                y = json.load(f)
            sound = next(p for p in glob.glob(os.path.join(d, "audio.*")) if not p.endswith((".json", ".part")))
        except (OSError, StopIteration):
            continue
        graph = y.pop("heatmap", None) or []
        if len(graph) < 10:
            continue
        analysis.probe = lambda _v, dur=y["duration"]: {"duration": dur, "has_audio": True}     # there's no picture
        an = analysis.analyze_cached(d, sound, [])        # its sound, kept there
        with tempfile.TemporaryDirectory() as t:
            with open(os.path.join(t, "youtube.json"), "w", encoding="utf-8") as f:
                json.dump(y, f)
            for k in ("replay", "comments", "comment_people", "captions"):
                setattr(an, k, None)
            an = analysis._finish(an, [], None, None, 60, t)
        assert an.replay is None, "the answer key reached the ranking"
        yield os.path.basename(os.path.normpath(d)), an, y, graph


def score(corpus: str, replay: bool = False, count: int = 0, length: float = 0):
    import analysis
    got, luck = np.zeros(5), np.zeros(5)
    if replay:
        import ytextra
        print("Most replayed visible: measuring graph coverage only.")
    for vid, an, y, graph in videos(corpus):
        if replay:
            ytextra.apply(an, {**y, "heatmap": graph})
            an.combine(60)
        # A fixed budget measures the ranking alone. Disable the small silence snap in fixed
        # mode so each version spends exactly the same number of seconds per clip.
        if length:
            an.fine = None
        spans = [(c.start, c.end) for c in analysis.pick_clips(an, count, length)]
        m = marks(spans, graph, an.duration)
        got, luck = got + m, luck + by_luck(spans, graph, an.duration)
        print(f"{vid}  caught {m[0]:.0f}/{m[1]:.0f}, on a rewatched part {m[2]:.0f}/{m[3]:.0f}", flush=True)
    print(f"ALL  caught {got[0]:.0f}/{got[1]:.0f} (random {luck[0]:.0f}), on a rewatched part {got[2]:.0f}/{got[3]:.0f} "
          f"(random {luck[2]:.0f}), {got[4] / max(1, got[3]):.0f} s a clip")


def fit(corpus: str, ridge: float = 30.0):
    import vlogrank
    held: set = set()
    if os.path.exists(os.path.join(corpus, "plan.json")):
        with open(os.path.join(corpus, "plan.json"), encoding="utf-8") as f:
            held = {p["id"] for p in json.load(f) if p.get("set") == "hold"}
    xs, ys = [], []
    for vid, an, y, graph in videos(corpus):
        x = None if vid in held else vlogrank.features(an, y)
        if x is None:
            continue
        near = np.zeros(len(x))
        for p in peaks(graph, an.duration):
            near[int(p - 8):int(p + 9)] = 1
        xs.append(x[60:int(an.duration) - 30])
        ys.append(near[60:int(an.duration) - 30])
    x, y = np.concatenate(xs), np.concatenate(ys)
    mean, spread = x.mean(0), x.std(0) + 1e-6
    x = np.c_[(x - mean) / spread, np.ones(len(x))]
    w, pull = np.zeros(x.shape[1]), np.eye(x.shape[1]) * ridge
    pull[-1, -1] = 0
    for _ in range(12):
        p = 1 / (1 + np.exp(-x @ w))
        w -= np.linalg.solve(x.T @ (x * (p * (1 - p))[:, None]) + pull, x.T @ (p - y) + pull @ w)
    print(f"# {len(xs)} videos")
    for name, v in (("MEAN", mean), ("SPREAD", spread), ("WEIGHT", w[:-1])):
        print(f"{name} = ({', '.join(f'{k:.4g}' for k in v)})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("fetch", "score", "fit"))
    ap.add_argument("corpus")
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--src", default=os.path.join(HERE, "..", "src"))
    ap.add_argument("--replay", action="store_true", help="score with Most replayed visible (measures graph coverage only)")
    ap.add_argument("--count", type=int, default=0, help="picks per upload (0 for automatic)")
    ap.add_argument("--length", type=float, default=0, help="seconds per pick (0 for automatic)")
    a = ap.parse_args()
    if a.count < 0 or a.length < 0 or ((a.count or a.length) and a.what != "score"):
        ap.error("--count and --length are non-negative settings for score")
    if a.replay and a.what != "score":
        ap.error("--replay only applies to score")
    sys.path.insert(0, os.path.abspath(a.src))
    if a.what == "fetch":
        fetch(a.corpus, a.ids)
    elif a.what == "score":
        score(a.corpus, a.replay, a.count, a.length)
    else:
        fit(a.corpus)


if __name__ == "__main__":
    main()
