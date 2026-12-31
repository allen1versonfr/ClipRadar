"""
What Clip Radar remembers between runs:

  workdir/project.json   your review of one VOD: clip numbers, kept/skipped, trims, titles, captions
  DATA_DIR/queue.json    the render queue and Exports list

Pure helpers (no server state), so they can be unit tested on their own.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from typing import Optional

PROJECT_V = 1
_write_lock = threading.Lock()

# kept out of project.json: rebuilt when the project opens
_VOLATILE = ("vod", "pid", "isNew")


def _plain(x):
    """What json can't write as it is: a NumPy number or array as the number or list, a set as a list, else its text."""
    for attr in ("item", "tolist"):
        f = getattr(x, attr, None)
        if callable(f):
            try:
                return f()
            except Exception:       # noqa: BLE001
                pass
    if isinstance(x, (set, frozenset, tuple)):
        return list(x)
    return str(x)


def _dumps(data, indent: Optional[int] = None) -> str:
    for i in range(3):
        try:
            return json.dumps(data, ensure_ascii=False, indent=indent, default=_plain)
        except RuntimeError:            # changed by another thread while it was read: read it again
            if i == 2:
                raise
            threading.Event().wait(0.05)
    raise AssertionError("unreachable")


def write_json(path: str, data, indent: Optional[int] = None):
    """Write atomically: a crash or power cut leaves the old file or the new one, never half of one."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    # 5.29.1: made in full before anything is written. Writing as it went, a value JSON can't hold (a NumPy number) or
    # a list changed by another thread meanwhile failed half way: a .tmp file left behind each time, and the error
    # (not an OSError) went up into whatever was saving, a Studio read or a render
    text = _dumps(data, indent)
    with _write_lock:
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        for i in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:        # Windows: a virus scanner or indexer has the file open for a moment
                if i == 4:
                    raise
                threading.Event().wait(0.1 * (i + 1))


def write_text(path: str, text: str):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def read_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def file_gone(path: str) -> bool:
    """Whether a file was deleted: it isn't there, and its drive is. On a drive that isn't plugged in it's only away."""
    if not path:
        return True
    drive = os.path.splitdrive(os.path.abspath(path))[0]
    return not os.path.isfile(path) and (not drive or os.path.exists(drive + os.sep))


def read_kept(path: str, what: str) -> Optional[dict]:
    """A file saved with write_kept: the file, else its backup (<path>.bak), else None.

    6.0.0: performance.json and learning.json used to read an unreadable file as empty, and the next save wrote the
    empty data over it: one bad read lost every view reading. Now a file that exists but can't be read is copied
    aside first (<path>.unreadable-<time>), so whatever is saved next can't erase it, and the backup is used."""
    for wait in (0.05, 0.15, 0):         # 6.63.0: a virus scanner can hold a file for a moment
        d = read_json(path)
        if isinstance(d, dict):
            return d
        if not os.path.exists(path):
            break
        time.sleep(wait)
    bak = read_json(path + ".bak")
    if os.path.exists(path):
        aside = f"{path}.unreadable-{int(time.time())}"
        try:
            shutil.copy2(path, aside)
        except OSError:
            aside = ""
        if isinstance(bak, dict):
            msg = f"{what} couldn't be read; using its backup copy."
        else:
            msg = f"{what} couldn't be read and its backup couldn't either; starting empty."
        if aside:
            msg += f" The unreadable file was kept as {os.path.basename(aside)}."
        print("  " + msg, flush=True)
        try:
            import errorlog
            errorlog.record("data", msg, detail=path)
        except Exception:       # noqa: BLE001  never let logging stop the app from starting
            pass
        if aside:               # 6.64.0: set aside once, not at every look
            try:
                if isinstance(bak, dict):
                    write_json(path, bak)
                else:
                    os.remove(path)
            except OSError:
                pass
    return bak if isinstance(bak, dict) else None


def write_kept(path: str, data, indent: Optional[int] = None):
    """Write atomically (write_json), then the same data to <path>.bak, the copy read_kept falls back to."""
    write_json(path, data, indent)
    write_json(path + ".bak", data, indent)


# ---------------------------------------------------------------- clip numbers

MATCH_PEAK_S = 4.0       # peaks this close are the same moment
MATCH_OVERLAP = 0.5      # ... or clips overlapping by half of the shorter one


def same_moment(a: dict, start: float, end: float, peak: float) -> Optional[float]:
    """How close a known moment is to this clip (lower is closer), or None if it's a different moment."""
    dp = abs(float(a["peak"]) - peak)
    ov = min(end, a["end"]) - max(start, a["start"])
    short = min(end - start, a["end"] - a["start"])
    if dp <= MATCH_PEAK_S or (short > 0 and ov >= MATCH_OVERLAP * short):
        return dp
    return None


def number_for(book: dict, start: float, end: float, peak: float, kind: str = "hype",
               taken: Optional[set] = None) -> int:
    """The clip's number: the same moment always gets the same number, and numbers are never reused.
    book = {"next": int, "moments": [{num, start, end, peak, kind}]}, updated in place."""
    taken = taken if taken is not None else set()
    best = None
    for m in book.setdefault("moments", []):
        if m.get("kind", "hype") != kind or m["num"] in taken:
            continue
        d = same_moment(m, start, end, peak)
        if d is not None and (best is None or d < best[0]):
            best = (d, m)
    if best:
        return best[1]["num"]
    num = max(int(book.get("next", 1)), 1)
    book["next"] = num + 1
    book["moments"].append({"num": num, "start": round(start, 2), "end": round(end, 2),
                            "peak": round(peak, 2), "kind": kind})
    return num


def touched(d: dict) -> bool:
    """You did something to this clip, so it stays put whatever the sliders say."""
    return bool(d.get("manual") or d.get("state") in ("kept", "skipped") or d.get("userTrim")
                or d.get("userTitle") or d.get("userPost") or d.get("wordsEdited") or d.get("yt") or d.get("sfx") is not None)


# ---------------------------------------------------------------- project.json

def project_payload(pr: dict, video_sig: str) -> dict:
    strip = lambda d: {k: v for k, v in d.items() if k not in _VOLATILE}  # noqa: E731
    return {
        "v": PROJECT_V, "video": video_sig, "source": pr.get("source", ""), "title": pr.get("title", ""),
        "streamer": pr.get("streamer", ""),
        "settings": {"count": pr.get("count", 0), "length": pr.get("length", 0),
                     "chat_weight": getattr(pr.get("analysis"), "chat_weight_pct", 60.0),
                     "detect": pr.get("detect")},
        "book": pr.get("book") or {"next": 1, "moments": []},
        "clips": [strip(d) for d in pr.get("clips", [])],
        "gems": [strip(d) for d in pr.get("gems", [])],
        "removed": [strip(d) for d in pr.get("removed", [])],
        "deep_done": bool(pr.get("deep_done")), "deep_model": pr.get("deep_model", ""),
        "deep_lang": pr.get("deep_lang", ""),
        "live_merged": bool(pr.get("live_merged")),
    }


def load_project(path: str, video_sig: str) -> Optional[dict]:
    """The saved review for this VOD, or None. A project saved for a different download of the
    video is set aside as project.old.json rather than applied to the wrong frames."""
    data = read_kept(path, "A video's review")
    if not isinstance(data, dict) or data.get("v") != PROJECT_V or not isinstance(data.get("clips"), list):
        return None
    if data.get("video") != video_sig:
        try:
            os.replace(path, os.path.join(os.path.dirname(path), "project.old.json"))
        except OSError:
            pass
        return None
    return data


def summary(clips: list) -> dict:
    hype = [c for c in clips if c.get("kind", "hype") != "gem"]
    return {"kept": sum(1 for c in hype if c.get("state") == "kept"),
            "skipped": sum(1 for c in hype if c.get("state") == "skipped"),
            "todo": sum(1 for c in hype if c.get("state", "todo") == "todo")}


# ---------------------------------------------------------------- queue.json

QUEUE_V = 1
_QUEUE_SKIP = ("cancel", "_diag")


def queue_payload(items: list) -> dict:
    out = []
    for it in items:
        if it.get("status") == "cancelled":
            continue
        out.append({k: v for k, v in it.items() if k not in _QUEUE_SKIP})
    return {"v": QUEUE_V, "items": out}


def restore_queue(data) -> list:
    """Items to bring back after a restart: finished clips whose file is still there, renders that
    hadn't finished (they start again) and failed ones (with Retry)."""
    if not isinstance(data, dict) or data.get("v") != QUEUE_V:
        return []
    out = []
    for it in data.get("items") or []:
        if not isinstance(it, dict) or not it.get("id") or "start" not in it or "end" not in it:
            continue
        st = it.get("status")
        if st == "done":
            if file_gone(it.get("path") or ""):          # 6.63.0: on an unplugged drive it stays, for when it's back
                # 5.11.0: a clip with a post scheduled stays, so its post says the file is gone (Needs you) instead of
                # vanishing with it
                sched = it.get("sched") if isinstance(it.get("sched"), dict) else {}
                if not any(isinstance(x, dict) and x.get("state") not in (None, "posted") for x in sched.values()):
                    continue
        elif st == "rendering":
            # Clip Radar closed (or crashed) mid-render. Twice in a row for the same clip and it may be
            # what's crashing it: stop starting it by itself, and leave it to Retry.
            n = int(it.get("interrupted") or 0) + 1
            hist = it.get("history") if isinstance(it.get("history"), list) else []
            if hist and isinstance(hist[-1], dict) and hist[-1].get("outcome") == "running":
                hist[-1].update(outcome="interrupted", ended=hist[-1].get("started"))
            it["interrupted"] = n
            if n >= 2:
                it.update(status="error", stage="error", progress=0.0, error_kind="interrupted", retryable=True,
                          error="Clip Radar closed twice while rendering this clip, so it wasn't started again "
                                "by itself. Press Retry to render it.", detail="")
            else:
                it.update(status="queued", stage="queued", progress=0.0, step="Waiting")
        elif st == "queued":
            it.update(status="queued", stage="queued", progress=0.0, step="Waiting")
        elif st != "error":
            continue
        tt = it.get("tiktok")
        if isinstance(tt, dict) and tt.get("state") == "posting":
            it["tiktok"] = {"state": "error", "mode": tt.get("mode", ""), "at": tt.get("at", 0),
                            "error": "Clip Radar closed while this was uploading. Post it again."}
        it["cancel"] = False
        out.append(it)
    return out
