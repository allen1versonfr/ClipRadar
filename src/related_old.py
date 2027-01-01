"""
Related video on the Shorts you uploaded before (6.71.0): each one's long video found as for a new one (related.find), listed
for you to look over, and set in YouTube Studio only for the ones you say.

  plan()          every Short of yours on YouTube with the long video it would link to; reads what's on this PC, nothing online
  start(picks)    {Short's id: long video's id}, set one at a time in Clip Radar's Studio window, with a pause between them
  status(), stop()

A Short that has a Related video already is left as it is. Nothing is opened while a live stream is being recorded, and an
upload that's due gets the window between two Shorts. What was done is kept in youtube_related_old.json, so a run that was
stopped goes on where it was.
"""

from __future__ import annotations

import os
import random
import sqlite3
import threading
import time
from typing import Callable

import engine
import performance
import persist
import related

PAUSE = (20.0, 40.0)        # seconds between two Shorts, picked at random: YouTube isn't to be flooded
GIVE_UP = 3                 # this many in a row that fail: something's wrong with the page, and the rest would fail too
DONE = ("set", "had")
BUSY: Callable[[], bool] = lambda: False        # a live stream is being recorded (autopilot_steps sets it)

_lock = threading.Lock()
_stop = threading.Event()
_job: dict = {"running": False}


def _file() -> str:
    import paths
    return os.path.join(str(paths.DATA_DIR), "youtube_related_old.json")


def _done() -> dict:
    got = persist.read_json(_file(), {})
    return got if isinstance(got, dict) else {}


def _shorts() -> list:
    """Your Shorts that are up, newest first: [(the post's key, the post)]. Long videos uploaded before Clip Radar told them apart
    are known by their length."""
    with performance._lock:
        posts = {k: dict(p) for k, p in performance._load()["posts"].items() if p.get("platform") == "youtube" and p.get("video_id")}
    mine = {p["account"] for p in posts.values() if p.get("how") in related.STUDIO and p.get("account")}
    out = [(k, p) for k, p in posts.items()
           if p.get("state") != "gone" and (p.get("clip") or {}).get("kind") not in performance.EXTERNAL
           and (p["account"] in mine if p.get("account") else p.get("how") in related.STUDIO)
           and float(p.get("duration") or (p.get("clip") or {}).get("length") or 0) <= related.SHORT_MOST]
    return sorted(out, key=lambda x: -float(x[1].get("posted_at") or 0))


def _clips(keys: list) -> dict:
    """{post's key: the clip it's of, as related.find takes one} for the posts whose moment the ledger knows."""
    import ledger
    out: dict = {}
    c = ledger._read_conn()
    if c is None:
        return out
    try:
        for k in keys:
            r = c.execute('SELECT p.moment_id, s.workdir, m.start, m."end" FROM posts p JOIN moments m ON m.moment_id = p.moment_id '
                          "JOIN streams s ON s.stream_id = m.stream_id WHERE p.post_id=?", (k,)).fetchone()
            if r:
                out[k] = {"moment_id": r[0], "workdir": r[1] or "", "start": r[2] or 0.0, "end": r[3] or 0.0}
    except sqlite3.Error:
        pass
    finally:
        c.close()
    return out


def plan() -> dict:
    """{"shorts": [{id, title, url, posted_at, views, match, state}], "options": your long videos}. match: "" when none was found;
    known: whether it's known which moment the Short is of; state: what an earlier run did with it."""
    shorts, options, done = _shorts(), related.options(), _done()
    clips, ctx = _clips([k for k, _p in shorts]), related.context()
    channel = {p["video_id"]: p.get("account") for p in performance._load()["posts"].values() if p.get("platform") == "youtube"}
    rows = []
    for k, p in shorts:
        found = related.find(clips[k], ctx) if k in clips else ""
        if found and p.get("account") and channel.get(found) and channel[found] != p["account"]:
            found = ""              # YouTube only links videos of one channel
        rows.append({"id": p["video_id"], "title": str((p.get("clip") or {}).get("title") or ""), "url": p.get("url") or "",
                     "posted_at": p.get("posted_at"), "views": (p.get("last") or {}).get("views"), "match": found, "known": k in clips,
                     "state": (done.get(p["video_id"]) or {}).get("state", "")})
    return {"shorts": rows, "options": options}


def status() -> dict:
    with _lock:
        return dict(_job)


def stop() -> None:
    _stop.set()


def start(picks: dict) -> bool:
    """Set these, in the background. False when a run is going already. Raises ValueError for anything that isn't yours."""
    shorts, options = {p["video_id"] for _k, p in _shorts()}, {o["id"]: o for o in related.options()}
    if not isinstance(picks, dict) or not picks or any(s not in shorts or v not in options for s, v in picks.items()):
        raise ValueError("Pick one of your own long videos for each of your Shorts.")
    done = _done()
    todo = [(s, options[v]) for s, v in picks.items() if (done.get(s) or {}).get("state") not in DONE]
    with _lock:
        if _job["running"]:
            return False
        _job.clear()
        _job.update(running=True, step="Starting", total=len(todo), at=0, counts={}, error="")
    _stop.clear()
    threading.Thread(target=_run, args=(todo,), name="related-old", daemon=True).start()
    return True


def _check() -> None:
    if _stop.is_set():
        raise engine.Cancelled()


def _say(**kw) -> None:
    with _lock:
        _job.update(kw)


def _wait(seconds: float) -> None:
    if _stop.wait(seconds):
        raise engine.Cancelled()


def _one(short: str, want: dict) -> str:
    """One Short, once nothing is being recorded and the Studio window is free."""
    import studio_auto
    import studio_links
    import youtube_auto
    while True:
        while BUSY():
            _say(step="Waiting for the live recording to end")
            _wait(5)
        if studio_auto._one_at_a_time.acquire(timeout=1.0):
            break
        _say(step="Waiting for the upload in the Studio window to finish")
        _check()
    try:
        _say(step="Setting Related video")
        with studio_auto.in_background(True):
            port = studio_auto.open_browser(studio_links.YT_HOME)
            return youtube_auto._related_after(port, f"https://youtube.com/shorts/{short}", want, lambda s: None, _check, keep=True)
    finally:
        studio_auto._one_at_a_time.release()


def _run(todo: list) -> None:
    import studio_auto
    counts: dict = {}
    failed, error = 0, ""
    try:
        for i, (short, want) in enumerate(todo):
            if i:
                _say(step="Pausing before the next one")
                _wait(random.uniform(*PAUSE))
            got = _one(short, want)
            _check()                # stopped halfway: that one is tried again next time
            counts[got] = counts.get(got, 0) + 1
            _say(at=i + 1, counts=dict(counts))
            persist.write_json(_file(), dict(_done(), **{short: {"state": got, "related": want["id"], "at": round(time.time())}}))
            if got == "missing":
                error = ("YouTube Studio didn't show Related video. Check that Clip Radar's window is signed in to the channel these "
                         "Shorts are on, and that the channel has advanced features.")
                break
            failed = failed + 1 if got == "failed" else 0
            if failed >= GIVE_UP:
                error = f"Stopped: {GIVE_UP} Shorts in a row couldn't be changed in YouTube Studio. The others are as they were."
                break
    except engine.Cancelled:
        error = "Stopped. Start again to go on with the rest."
    except studio_auto.StudioError as e:
        error = str(e)
    except Exception as e:      # noqa: BLE001  never left "running"
        error = f"Setting Related video stopped: {e}"
        import errorlog
        errorlog.record("related_old", str(e) or type(e).__name__, exc=e)
    _say(running=False, step="", error=error)
