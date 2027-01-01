"""
Horizontal backups (6.35.0, Settings › Export format › Save horizontal backups): a wide copy (16:9, the whole picture) of
every clip that renders, kept in VODs > Horizontal backups, so a horizontal compilation can still show the whole picture
once the stream it came from is deleted.

A backup is the clip's own cut and nothing else (6.36.0): nothing bleeped or muted, no captions, title, sounds, watermark or
colours, and the stream's own volume. Compilations are made of them, and checked for words to censor afresh (6.38.0,
compilation.py). In 6.35.0 the clip's mutes and the rest were in the backup itself: one of those is made again while its stream is
there. Every clip gets one, wide ones and YouTube edits too (6.38.0). They're made one at a time, after the clips waiting in
Exports and never while heavy work waits for a game.

  want(it)              a render finished (render_queue): its backup is queued. Returns at once, never raises
  files()               {render id: its backup's file}, those on the disk
  waiting(folder)       how many are still to be made (from videos in a folder): Delete VODs and the cleanup wait for them
  source(vid, …)        what a wide copy of an older render can be made from now, None when its stream is gone
  save(item, …)         makes and keeps a backup; make(item, out, …) is one that isn't kept

What's made and what's waiting is kept in wide_backups.json in the data folder.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

import errorlog
import exports
import gamehold
import locations
import paths
import persist

KEEP = ("id", "pid", "clip_id", "start", "end", "title", "gain", "video", "workdir", "live", "opts", "fix_spans", "keep_fps", "sfx",
        "source_title", "streamer")
# Settings › Export format › Save horizontal backups › Quality: the encoder's constant quality and effort
QUALITY = {"small": {"crf": 25, "speed": "balanced"}, "balanced": {"crf": 21, "speed": "balanced"},
           "high": {"crf": 18, "speed": "high"}}
TRIES = 2
_lock = threading.RLock()               # wide_backups.json, and the thread
_making = threading.Lock()              # one wide copy at a time, a compilation's too
_wake = threading.Event()
_thread: list = [None]
_tries: dict = {}
_on = [0.0, True]                       # when the setting was read, and what it was: asked many times a second


def _file() -> str:
    return os.path.join(str(paths.DATA_DIR), "wide_backups.json")


def _read() -> dict:
    with _lock:             # read while it's being saved, Windows refuses it, and that looked like nothing waiting
        d = persist.read_json(_file())
    d = d if isinstance(d, dict) else {}
    made, want_ = d.get("made"), d.get("want")
    return {"made": {k: v for k, v in made.items() if isinstance(v, dict) and v.get("name")} if isinstance(made, dict) else {},
            "want": [x for x in want_ if isinstance(x, dict) and x.get("id")] if isinstance(want_, list) else []}


def _write(d: dict):
    persist.write_json(_file(), d)


def folder() -> str:
    return locations.folder("backups")


def on() -> bool:
    if time.monotonic() - _on[0] > 1 or not _on[0]:
        _on[:] = [time.monotonic(), exports.load()["wide_backup"]["on"]]
    return _on[1]


def settings_changed():
    """The setting was saved: off, nothing waits any more, and the one being made stops."""
    _on[0] = 0.0
    if not on():
        with _lock:
            d = _read()
            if d["want"]:
                _write(dict(d, want=[]))
    _wake.set()


CLEAN = '["clean"'                      # how the note of a backup with none of the clip's edits in it starts


def _sig(it: dict) -> str:
    """What decides a backup: the cut. Renders of the same cut share it."""
    return json.dumps(["clean", os.path.normcase(str(it.get("video") or "")), it.get("clip_id"), round(float(it["start"]), 2),
                       round(float(it["end"]), 2)], default=str)


def _sig_635(it: dict) -> str:
    """The same in 6.35.0, when the edits were in the file."""
    return json.dumps([os.path.normcase(str(it.get("video") or "")), it.get("clip_id"), round(float(it["start"]), 2), round(float(it["end"]), 2),
                       it.get("gain") or 0, it.get("fix_spans") or [], it.get("keep_fps") or [], it.get("sfx")], default=str)


def _queue() -> list:
    S = sys.modules.get("server")
    return list(S.queue) if S else []


def want(it: dict):
    try:
        if not on():
            return
        item = json.loads(json.dumps({k: it.get(k) for k in KEEP}, default=str))
        with _lock:
            d = _read()
            d["want"] = [x for x in d["want"] if x["id"] != item["id"]] + [item]
            _write(d)
        start()
    except Exception:       # noqa: BLE001  a backup never stops a clip
        errorlog.exc("wide-backup")


def _path(m: dict) -> str:
    return os.path.join(m.get("folder") or folder(), m["name"])


def _there(m: dict) -> bool:
    return os.path.isfile(_path(m))


def _clean(m: dict) -> bool:
    return str(m.get("sig")).startswith(CLEAN)


def files(clean: bool = False) -> dict:
    """clean: not 6.35.0's, which have the clip's edits in them."""
    return {k: _path(m) for k, m in _read()["made"].items() if (_clean(m) or not clean) and _there(m)}


def waiting(under: str = "") -> int:
    if not on():
        return 0
    root = os.path.normcase(os.path.realpath(under)) + os.sep if under else ""
    inside = lambda p: bool(p) and (os.path.normcase(os.path.realpath(p)) + os.sep).startswith(root)      # noqa: E731
    return sum(1 for x in _read()["want"] if os.path.exists(x.get("video") or "")
               and (not root or inside(x["video"]) or inside(x.get("workdir"))))


# ---------------------------------------------------------------- making one

def make(item: dict, out: str, check=lambda: None, progress=lambda x: None):
    """The clip's cut in YouTube's shape, saved as out: the stream's picture and sound as they were, at the size and quality
    picked. Never bigger than the stream."""
    import server as S
    import render
    import render_queue as Q
    pr = Q._render_project(item)
    info, prefs = pr["info"], exports.load()
    b = prefs["wide_backup"]
    small = b["size"] == 720 or 0 < (info.get("height") or 0) <= 720
    ex = dict(exports.settings(dict(prefs, preset="youtube", custom={})), **QUALITY[b["quality"]], vbitrate=0, fps=0,
              scale=0.6667 if small else 1.0, denoise=False, voice=False, loudness=0, watermark={"on": False, "marks": []})
    ro = S._ropts(dict(Q.youtube_opts(item.get("opts") or {}, info), captions=False, look="none", sfx="off"), ex)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    Q._validate_render(dict(item, id=f"wide-{item['id']}"), pr, os.path.dirname(out))
    Q._check_space(os.path.dirname(out), item["end"] - item["start"])
    render.render_clip(pr["video"], item["start"], item["end"], out, ro, title="", words=[], check=check, progress=progress,
                       log=lambda m: None)
    expect = min(item["end"], info["duration"] or item["end"]) - max(0.0, item["start"])
    Q._check_output(out, expect, want_audio=bool(info.get("has_audio")))


def save(item: dict, check=lambda: None, progress=lambda x: None) -> str:
    """Makes a clip's backup and keeps it. Returns its file. One that's there already is used."""
    while not _making.acquire(timeout=0.5):
        check()
    try:
        sig = _sig(item)
        have = next((m for m in _read()["made"].values() if m.get("sig") == sig and _there(m)), None)
        if have is None:
            where = folder()
            part = os.path.join(where, f".making_{item['id']}.mp4")
            try:
                make(item, part, check, progress)
                with _lock:
                    out = _free_name(where, item.get("title") or "")
                    os.replace(part, out)
                have = {"name": os.path.basename(out), "folder": where, "sig": sig, "clip": _clip(item), "at": time.time()}
            finally:
                if os.path.exists(part):
                    os.remove(part)
        with _lock:
            d = _read()
            # a clip cut again: the backup of its old cut goes, once the new one is there
            old = {k: m for k, m in d["made"].items() if m.get("clip") == _clip(item) and m.get("sig") != sig}
            same = {k for k, m in old.items() if m.get("sig") == _sig_635(item)}      # 6.35.0's, shared by renders of this cut
            for m in old.values():
                try:
                    os.remove(_path(m))
                except OSError:
                    pass
            d["made"] = {k: m for k, m in d["made"].items() if k not in old or _there(m)}
            d["made"].update({k: have for k in (*same, item["id"])})
            d["want"] = [x for x in d["want"] if x["id"] != item["id"]]
            _write(d)
        return _path(have)
    finally:
        _making.release()


def _clip(item: dict) -> str:
    return f"{os.path.normcase(str(item.get('video') or ''))}|{item.get('clip_id')}"


def _free_name(where: str, title: str) -> str:
    base = exports.safe(title, 60) or "Clip"
    n, k = f"{base}.mp4", 2
    while os.path.exists(os.path.join(where, n)):
        n, k = f"{base} ({k}).mp4", k + 1
    return os.path.join(where, n)


# ---------------------------------------------------------------- the ones waiting, made in the background

def renew():
    """At the start: 6.35.0's backups, with the edits in them, are made again from the streams still on this PC."""
    try:
        for it in _queue():
            m = _read()["made"].get(it.get("id")) if it.get("status") == "done" else None
            if m and not _clean(m) and os.path.exists(it.get("video") or ""):
                want(it)
    except Exception:       # noqa: BLE001
        errorlog.exc("wide-backup")


def start():
    """The thread that makes them, while there are any."""
    with _lock:
        _wake.set()
        if (_thread[0] is None or not _thread[0].is_alive()) and _read()["want"]:
            _thread[0] = threading.Thread(target=_loop, name="wide-backups", daemon=True)
            _thread[0].start()


def _closing() -> bool:
    S = sys.modules.get("server")
    return bool(S and S.SHUTTING_DOWN[0])


def _loop():
    import render_queue as Q
    _sweep()
    while not _closing():
        with _lock:
            todo = _read()["want"]
            if not todo:
                _thread[0] = None
                return
        if not on() or gamehold.why() or Q.queue_busy():
            _wake.wait(3)
            _wake.clear()
            continue
        _one(todo[0])


def _sweep():
    """Half-made ones left by a Clip Radar that was closed or crashed."""
    with _making:
        where = folder()
        for n in os.listdir(where) if os.path.isdir(where) else []:
            if n.startswith(".making_"):
                try:
                    os.remove(os.path.join(where, n))
                except OSError:
                    pass


def _one(item: dict):
    import engine
    import procjob
    import render_queue as Q

    game = []

    def check():
        if gamehold.why():                      # a game opened: it stops, and starts again once the game is closed
            game.append(1)
        if game or _closing() or not on():
            raise engine.Cancelled()
    try:
        if not os.path.exists(item.get("video") or ""):
            now = next((x for x in _queue() if x.get("id") == item["id"] and os.path.exists(x.get("video") or "")), None)
            if now is None:
                return _drop(item)              # its stream is gone: nothing to make it from
            item = json.loads(json.dumps({k: now.get(k) for k in KEEP}, default=str))
        free = locations.free_space(folder())
        if free is not None and free < locations.LOW_SPACE:
            raise OSError(28, "under 5 GB free, so no horizontal backup was made")
        with procjob.scope(f"wide:{item['id']}", lambda: bool(game) or _closing() or not on()):
            save(item, check)
        _tries.pop(item["id"], None)
        print(f"  Saved a horizontal backup of \"{item.get('title') or 'a clip'}\".", flush=True)
        Q._after_render(item)                   # the cleanup of a finished VOD waited for this
    except Exception as e:      # noqa: BLE001  a backup never stops anything else
        if game or _closing() or not on():
            return
        _tries[item["id"]] = _tries.get(item["id"], 0) + 1
        if _tries[item["id"]] >= TRIES or getattr(e, "errno", None) in (28, 112):
            _tries.pop(item["id"], None)
            _drop(item)
            errorlog.record("wide-backup", "A horizontal backup couldn't be made", str(e)[-800:], clip=item.get("title", ""))
            print(f"  No horizontal backup of \"{item.get('title') or 'a clip'}\": {str(e)[:200]}", flush=True)


def _drop(item: dict):
    with _lock:
        d = _read()
        d["want"] = [x for x in d["want"] if x["id"] != item["id"]]
        _write(d)


# ---------------------------------------------------------------- an older render, made wide now

def source(vid: str, start: float | None, end: float | None, opts: str, key: str, workdir: str, src: str, title: str = "",
           seen: dict | None = None) -> dict | None:
    """The item to make a wide copy of render `vid` from: the clip as it is in Exports, or, once it's off that list, put
    together from its project folder. None when the video is gone. seen: folders read already."""
    it = next((x for x in _queue() if x.get("id") == vid), None)
    if it:
        return {k: it.get(k) for k in KEEP} if os.path.exists(it.get("video") or "") else None
    if not workdir or start is None or end is None or "|" not in key:
        return None
    seen = {} if seen is None else seen
    if workdir not in seen:
        seen[workdir] = _project(workdir, src)
    video, clips = seen[workdir]
    if not video:
        return None
    sec = key.rpartition("|")[2]
    d = next((c for c in clips if str(int(c.get("at", c.get("peak", 0)) or 0)) == sec), {})
    try:
        o = json.loads(opts or "{}")
    except ValueError:
        o = {}
    return {"id": vid, "pid": f"wide:{workdir}", "clip_id": d.get("id", f"at {sec}"), "start": start, "end": end, "title": title,
            "video": video, "workdir": workdir, "live": "", "opts": o, "source_title": "", "streamer": ""}


def _project(workdir: str, src: str) -> tuple:
    """(the video, its clips) of a project folder. Not a live session's: each of its moments is a file of its own."""
    import engine
    S = sys.modules.get("server")
    meta, pj = persist.read_json(os.path.join(workdir, "meta.json")), persist.read_json(os.path.join(workdir, "project.json"))
    if not isinstance(meta, dict) or not isinstance(pj, dict) or meta.get("live"):
        return "", []
    video = engine.project_video(workdir) or (src if os.path.isabs(src or "") and os.path.isfile(src) else "")
    if video and S and pj.get("video") != S._project_sig({"video": video}):
        return "", []                       # another download of it: the clip's times may not fit
    return video, [c for c in [*(pj.get("clips") or []), *(pj.get("gems") or [])] if isinstance(c, dict)]

