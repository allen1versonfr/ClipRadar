"""
Compilations (6.15.0, F10 of docs/plans/clip-intelligence-future.md): the clips you picked in History, one after another
in one video. "Best of December", every time he rages, a running joke from its first stream to its last.

It joins finished renders, with the captions, layout and title they already have; nothing is cut again. Each is brought to
the same size, frame rate and sound first (a clip of another shape is fitted inside, with bars), then they're joined
without encoding a second time. The result goes in VODs > Compilations and is its own file: the clips aren't touched.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import threading

import engine
import exports
import gamehold
import history
import locations

MIN_CLIPS, MAX_CLIPS = 2, 60
SHAPES = {"vertical": (1080, 1920), "horizontal": (1920, 1080)}
ORDERS = ("oldest", "newest", "best")
FPS = 60
_making = threading.Lock()


def _files(c, ids: list) -> dict:
    """{moment id: its newest render still on the disk, on its own or a linked moment (live and VOD)}"""
    links: dict = {}
    marks = history._in(ids)
    for a, b in c.execute(f"SELECT a, b FROM moment_links WHERE a IN ({marks}) OR b IN ({marks})", ids + ids):
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)
    want = sorted(set(ids) | {x for m in ids for x in links.get(m, ())})
    by: dict = {}
    for mid, path, plat in c.execute(f"SELECT moment_id, path, platform FROM versions WHERE moment_id IN ({history._in(want)}) "
                                     "AND path <> '' ORDER BY rendered_at DESC", want):
        by.setdefault(mid, []).append(path)
    out = {}
    for m in ids:
        for x in [m, *sorted(links.get(m, ()))]:
            p = next((p for p in by.get(x, []) if os.path.isfile(p)), None)
            if p:
                out[m] = p
                break
    return out


def plan(ids, order: str = "oldest") -> dict:
    """What a compilation of these moments would hold: {"clips": [{"moment_id", "title", "path"}] in order, "missing": [titles
    with no render on this PC]}."""
    try:
        ids = list(dict.fromkeys(int(x) for x in ids or []))
    except (TypeError, ValueError):
        raise ValueError("That request isn't complete.")
    if order not in ORDERS:
        raise ValueError("Pick an order: oldest first, newest first or best first.")
    if len(ids) > MAX_CLIPS:
        raise ValueError(f"A compilation holds up to {MAX_CLIPS} clips. Take some out.")
    c = history._conn()
    if c is None:
        raise ValueError("Clip Radar's history is off, so it can't tell which clips these are.")
    try:
        rows = {r[0]: r for r in c.execute(
            f"""SELECT m.moment_id, m.title, coalesce(s.started_at, m.first_seen), m.start, m.quality FROM moments m LEFT JOIN
                streams s ON s.stream_id = m.stream_id WHERE m.moment_id IN ({history._in(ids)})""", ids)} if ids else {}
        files = _files(c, ids) if ids else {}
    finally:
        c.close()
    got = [rows[i] for i in ids if i in rows]
    if order == "best":
        got.sort(key=lambda r: -(r[4] or 0))
    else:
        got.sort(key=lambda r: (r[2] or 0, r[3] or 0), reverse=order == "newest")
    return {"clips": [{"moment_id": r[0], "title": r[1] or "Untitled moment", "path": files[r[0]]} for r in got if r[0] in files],
            "missing": [r[1] or "Untitled moment" for r in got if r[0] not in files]}


def _shape(infos: list) -> str:
    """The shape most of the clips have."""
    tall = sum(1 for i in infos if i["height"] >= i["width"])
    return "vertical" if tall * 2 >= len(infos) else "horizontal"


def _one(src: str, info: dict, out: str, size: tuple, check):
    """One clip at the compilation's size, frame rate and sound (silence where it has none), the same length for both."""
    w, h = size
    vf = (f"[0:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease:flags=bicubic,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
          f"setsar=1,fps={FPS},format=yuv420p[v]")
    dur = max(0.1, float(info["duration"]))
    snd = ["-map", "0:a:0", "-af", "aresample=48000:async=1:first_pts=0,apad"] if info["has_audio"] else ["-map", "1:a:0"]
    quiet = [] if info["has_audio"] else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    name, args = engine.video_encoder(engine.RenderOpts())
    engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-i", src, *quiet, "-filter_complex", vf, "-map", "[v]", *snd,
                "-t", f"{dur:.3f}", *args, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-video_track_timescale", "90000", out], check=check)


def _free_name(folder: str, name: str) -> str:
    base = exports.safe(name) or "Compilation"
    n, k = base + ".mp4", 2
    while os.path.exists(os.path.join(folder, n)):
        n, k = f"{base} ({k}).mp4", k + 1
    return os.path.join(folder, n)


def make(ids, name: str, order: str, shape: str = "", progress=lambda x: None, check=lambda: None, step=lambda s: None,
         log=lambda s: None) -> dict:
    p = plan(ids, order)
    clips = p["clips"]
    if len(clips) < MIN_CLIPS:
        raise ValueError("A compilation needs at least 2 clips whose rendered files are still on this PC.")
    infos = [engine.probe(x["path"]) for x in clips]
    shape = shape if shape in SHAPES else _shape(infos)
    total = sum(float(i["duration"]) for i in infos)
    folder = locations.folder("compilations")
    os.makedirs(folder, exist_ok=True)
    # the parts and the joined file are there at the same time, for a moment: about twice the clips' own size
    need = 2.5 * sum(os.path.getsize(x["path"]) for x in clips) + 200e6
    free = shutil.disk_usage(folder).free
    if free < need:
        raise RuntimeError(f"Not enough disk space for the compilation: it needs about {need / 1e9:.1f} GB and "
                           f"{free / 1e9:.1f} GB is free.")
    tmp = tempfile.mkdtemp(prefix=".making_", dir=folder)
    try:
        done = 0.0
        parts = []
        for i, (x, info) in enumerate(zip(clips, infos)):
            check()
            gamehold.wait(check, lambda what: step(f"Waiting for {what}"))
            step(f"Getting clip {i + 1} of {len(clips)} ready")
            part = os.path.join(tmp, f"{i:03d}.mp4")
            _one(x["path"], info, part, SHAPES[shape], check)
            parts.append(part)
            done += float(info["duration"])
            progress(0.95 * done / max(total, 0.1))
        check()
        step("Joining the clips")
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.writelines(f"file '{os.path.basename(x)}'\n" for x in parts)
        whole = os.path.join(tmp, "whole.mp4")
        engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", lst, "-map", "0:v:0",
                    "-map", "0:a:0", "-c", "copy", "-movflags", "+faststart", whole], check=check)
        import render
        got = engine.probe(whole)
        plays, _peak = render.read_through(whole, audio=True)
        if not plays or not got["has_audio"] or abs(got["duration"] - total) > max(1.0, 0.03 * total):
            raise RuntimeError(f"The compilation came out broken ({got['duration']:.1f} s instead of {total:.1f} s), so it wasn't "
                               "saved. Try again.")
        check()
        out = _free_name(folder, name)
        os.replace(whole, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"Saved {os.path.basename(out)}: {len(clips)} clips, {total:.0f} s.")
    return {"name": os.path.basename(out), "folder": folder, "clips": len(clips), "duration": round(total, 1), "shape": shape,
            "missing": p["missing"]}


def start(S, body: dict) -> dict:
    """POST /api/compilation: the job that makes one. One at a time."""
    ids, order = body.get("moments"), str(body.get("order") or "oldest")
    name, shape = str(body.get("name") or "").strip()[:80], str(body.get("shape") or "")
    if len(plan(ids if isinstance(ids, list) else [], order)["clips"]) < MIN_CLIPS:      # said now, not by a job that fails
        raise ValueError("A compilation needs at least 2 clips whose rendered files are still on this PC.")
    if not _making.acquire(blocking=False):
        raise ValueError("A compilation is being made already. Wait for it to finish.")

    def go():
        try:
            return make(ids, name, order, shape, S.job_progress(job, 0, 1), S.job_check(job), S.job_step(job), S.job_logger(job))
        finally:
            _making.release()
    try:
        job = S.new_job("compilation")
        S.run_job(job, go)
    except BaseException:
        _making.release()
        raise
    return job


