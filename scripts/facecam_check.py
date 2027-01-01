"""
The facecam boxes two versions of Clip Radar find on the same real clips, and a picture of every clip whose box changed:
the version before on the left in red, the one after on the right in green. Started by:

  python scripts/dev.py facecams BEFORE [AFTER]

The clips folder is only read: what the app remembers of a video goes to a temporary folder, and so do the pictures. Like
the owner's app, and unlike a clean setup, it has the box shapes learned on other videos (camlearn.json, a copy). Boxes
corrected by hand aren't used: they'd hide what the version finds.

The hand-checked clips are scored too: 50 real clips, each with the webcams that are really there. They have a folder of
their own, which neither the app nor dev.py clean touches, since they can't be made again: copies of the clips,
clips.json ([{"video": file name, "start", "end", "who", "stream", "right": [[x, y, w, h]]}], the boxes at the clip's
middle as shares of the picture) and the box shapes learned when they were checked (camlearn.json), so a score never changes
because the app learned something. To add a clip, copy it there and add its row. Not in the repository: they're other
people's streams, and 2 GB.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

MOVED = 0.005            # a side that's off by more than this share of the picture (10 pixels of 1920) is another box
CHECKED = r"D:\clipradar-facecams"
FRESH = 600              # seconds: a clip written since may still be being made


def clips(folder: str, streams: int, per: int, now: float) -> list:
    """Some clips of the newest live streams: [{"video", "start", "end", "who", "stream"}]."""
    got = []
    dirs = [d for d in glob.glob(os.path.join(glob.escape(folder), "live_*")) if os.path.isfile(os.path.join(d, "moments.json"))]
    for d in sorted(dirs, key=os.path.getmtime, reverse=True):
        try:
            with open(os.path.join(d, "moments.json"), encoding="utf-8") as f:
                rows = json.load(f)
        except (OSError, ValueError):
            continue                                    # being saved right now
        have = []
        for m in rows.get("moments", []) if isinstance(rows, dict) else rows:
            v = os.path.join(d, "moments", f"moment_{int(m.get('moment') or m['id']):04d}.mp4")
            if os.path.isfile(v) and now - os.path.getmtime(v) > FRESH:
                have.append({"video": v, "start": float(m["start"]), "end": float(m["end"]), "who": os.path.basename(d).split("_")[1],
                             "stream": os.path.basename(d)})
        if have:
            step = max(1, len(have) // per)
            got.append(have[step // 2::step][:per])
        if len(got) == streams:
            break
    return [c for some in got for c in some]


def newest(folder: str, streams: int, per: int) -> list:
    rows = clips(folder, streams, per, time.time())
    if not rows:
        raise SystemExit(f"No clips in {folder}.")
    return rows


def learned_here() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA") or "", "ClipRadar", "camlearn.json")


def checked(folder: str = CHECKED) -> list:
    """The hand-checked clips, like clips, with "right": their webcams. [] when the folder isn't on this PC."""
    try:
        with open(os.path.join(folder, "clips.json"), encoding="utf-8") as f:
            return [dict(c, video=os.path.join(folder, c["video"])) for c in json.load(f)]
    except FileNotFoundError:
        return []


def right(c: dict) -> bool:
    """Whether the boxes found at the clip's middle are its webcams: one on each, and no other."""
    def same(a: list, b: list) -> bool:             # 90% of the two together is in both
        w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
        h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
        both = max(w, 0) * max(h, 0)
        return both >= 0.9 * (a[2] * a[3] + b[2] * b[3] - both)
    got = boxes_at(c.get("segs") or [], (c["end"] - c["start"]) / 2)
    return len(got) == len(c["right"]) and all(any(same(r, g) for g in got) for r in c["right"])


def find(src: str, todo: str, to: str) -> None:
    """In a process of its own, with one version's modules: the boxes of each clip, as the Cam + game layout asks for them."""
    sys.path.insert(0, src)
    import engine
    import framecams
    import framing
    import render
    if not framing.available():
        sys.exit("The face finder isn't there (src/models/face, onnxruntime).")
    with open(todo, encoding="utf-8") as f:
        rows = json.load(f)
    o = render.RenderOpts(layout="split", cam_track="auto")
    for c in rows:
        try:
            info = engine.probe(c["video"])
            w, h = float(info["width"]), float(info["height"])
            cache = os.path.join(to + ".looks", re.sub(r"\W", "_", c["stream"]))        # one for all of a stream's clips, as in the app
            os.makedirs(cache, exist_ok=True)
            raw = framecams.looks(c["video"], c["start"], c["end"], float(info["duration"]), cache)
            c["segs"] = framecams.resolve(raw, c["start"], c["end"], None, c["who"], want=lambda n: render.cam_shape(o, n) * h / w)
        except Exception as e:      # noqa: BLE001  one clip that can't be read: said, and the others go on
            c["error"] = f"{type(e).__name__}: {e}"[:200]
    with open(to, "w", encoding="utf-8") as f:
        json.dump(rows, f)


def boxes_at(segs: list, t: float) -> list:
    """The boxes t seconds into the clip, [[x, y, w, h]], also where one glides."""
    now = [s for s in segs if s["t"] <= t][-1:]
    out = []
    for i, r in enumerate(now[0]["rects"] if now else []):
        path = (now[0].get("moves") or [[]] * (i + 1))[i]
        if path:
            a = ([p for p in path if p[0] <= t] or path[:1])[-1]
            b = next((p for p in path if p[0] > t), a)
            k = (t - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0
            r = [a[1] + k * (b[1] - a[1]), a[2] + k * (b[2] - a[2]), *r[2:]]
        out.append(list(r))
    return sorted(out)


def changed(a: list, b: list, length: float) -> list:
    """The seconds of the clip where the two versions' boxes aren't the same."""
    def same(x: list, y: list) -> bool:
        return len(x) == len(y) and all(abs(p - q) <= MOVED for r, s in zip(x, y) for p, q in zip(r, s))
    return [t for t in range(max(1, int(length))) if not same(boxes_at(a, t), boxes_at(b, t))]


def draw(boxes: list, colour: str) -> str:
    return "".join(f",drawbox=x=iw*{x:.4f}:y=ih*{y:.4f}:w=iw*{w:.4f}:h=ih*{h:.4f}:color={colour}:t=4" for x, y, w, h in boxes)


def picture(c: dict, t: float, a: list, b: list, to: str) -> bool:
    graph = (f"[0:v]scale=960:-2,split[l][r];[l]null{draw(boxes_at(a, t), 'red')}[a];[r]null{draw(boxes_at(b, t), 'lime')}[b];[a][b]hstack")
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{c['start'] + t:.2f}", "-i", c["video"], "-filter_complex", graph, "-frames:v", "1",
                        "-q:v", "3", to], capture_output=True)
    return p.returncode == 0 and os.path.isfile(to)


def compare(before: str, after: str, rows: list, learned: str, env: dict) -> int:
    os.environ["PATH"] = env["PATH"]                    # its FFmpeg, for the pictures
    made = tempfile.mkdtemp(prefix="cr_facecams_")
    got = []
    with tempfile.TemporaryDirectory(prefix="cr_facecams_data_") as tmp:
        todo = os.path.join(tmp, "clips.json")
        with open(todo, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        t0, jobs = time.monotonic(), []
        for name, path in (("before", before), ("after", after)):           # both at once: about half the time
            data, to = os.path.join(tmp, name, "data"), os.path.join(tmp, name + ".json")
            os.makedirs(data)
            if os.path.isfile(learned):
                shutil.copy2(learned, data)
            jobs.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), os.path.join(path, "src"), todo, to],
                                         env=dict(env, CLIPRADAR_DATA=data, CLIPRADAR_WORK=os.path.join(tmp, name, "work"), PYTHONUTF8="1")))
        codes = [p.wait() for p in jobs]
        for name, path, code in zip(("before", "after"), (before, after), codes):
            if code:
                raise SystemExit(f"The boxes of the version {name} ({path}) couldn't be found.")
            with open(os.path.join(tmp, name + ".json"), encoding="utf-8") as f:
                got.append(json.load(f))
        print(f"{len(rows)} clips with both versions in {time.monotonic() - t0:.0f} s", flush=True)
    other = errors = failed = 0
    for a, b in zip(*got):
        label = f"{a['who']} {os.path.basename(a['video'])[:-4]} ({a['stream']})"
        if "error" in a or "error" in b:
            errors += 1
            print(f"[not compared] {label}: {a.get('error') or b.get('error')}")
            continue
        when = changed(a["segs"], b["segs"], a["end"] - a["start"])
        if when:
            other += 1
            t = when[len(when) // 2]
            to = os.path.join(made, f"{other:02d} {a['who']} {os.path.basename(a['video'])[:-4]}.jpg")
            drawn = picture(a, t, a["segs"], b["segs"], to)
            failed += not drawn
            print(f"[changed] {label}, {len(when)} s of it: {to if drawn else 'NO PICTURE, FFmpeg failed'}")
    print(f"{other} of {len(rows)} clips have another box" + (f", {errors} couldn't be compared" if errors else "") + "."
          + (f" Before is red, after is green: {made}" if other else ""))
    worse = 0
    if "right" in rows[0]:
        for name, done in zip(("before", "after"), got):
            wrong = [os.path.basename(c["video"])[:-4] for c in done if not right(c)]
            print(f"{name}: {len(done) - len(wrong)} of {len(done)} right" + (f". Wrong: {', '.join(wrong)}" if wrong else ""))
        worse = sum(right(a) and not right(b) for a, b in zip(*got))
        if worse:
            print(f"[WORSE] {worse} that the version before had right")
    return 1 if errors or failed or worse else 0


if __name__ == "__main__":
    find(*sys.argv[1:4])
    sys.stdout.flush()
    os._exit(0)             # the app's own background threads don't hold it up
