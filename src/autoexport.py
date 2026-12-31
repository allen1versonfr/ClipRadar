"""
Export when saved (5.18.0): a live stream saved whole is exported on its own as soon as it's saved, with its songs dealt
with, the way Export VOD would with the choices made beforehand.

  - Chosen on Home › Live stream and on each target (Home › Targets): what to do with the music (erase the songs, mute
    every music stretch, or leave it), whether to look for songs everywhere, check YouTube won't still hear them,
    mute or bleep flagged words, the size and quality, whether to put the export in YouTube Studio after, and (5.33.0)
    whether to suggest segments once it's exported.
  - When the session ends and its stream is saved (live.LiveSession._save_vod), the saved stream waits for the songs
    still being recognised from the recording (livesongs.merge_later, up to half an hour), is opened in Export VOD,
    and goes through the same jobs the screen starts: the copyright scan or what's missing of it, the flagged words,
    then the export. Each shows on Export VOD as it runs, like one you started, and can be cancelled there.
  - Then suggest segments (5.33.0): once the export is made, the saved stream is split into its parts the way Export
    VOD's Suggest segments does, so they're waiting there. It runs in the background: before each stretch it listens
    to, it waits while a clip is rendering or waiting to, so clips are never slower for it.
  - One at a time, in the order the streams ended. Kept in autoexport.json, so one waiting when Clip Radar closes
    is done when it opens again.

The music is dealt with as Export VOD starts it (vodexport.suggested): each stretch as you left it there, or as the scan
suggests (Erase song where the song eraser is installed or the song was recognised, muted otherwise).
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from typing import Callable, Optional

import paths
import persist

MUSIC = ("erase", "mute", "off")      # erase the songs (as Export VOD suggests) | mute every music stretch | leave it
WORDS = ("off", "mute", "bleep")      # flagged words: not checked | muted | bleeped
SIZES = ("source", "1080", "720", "480")
QUALITY = ("fast", "balanced", "high")
DEFAULTS = {"on": False, "music": "erase", "everywhere": True, "claim_check": True, "words": "off",
            "size": "source", "quality": "balanced", "youtube": False, "segments": False}
KEEP_DONE = 20           # finished ones kept for the screen
POLL = 2.0               # seconds between looks at a running job
WAIT_SONGS = 31 * 60.0   # the longest the songs still being recognised are waited for (livesongs.DRAIN_WAIT, and some)


class Gone(Exception):
    """Taken off the list while it was being done."""

_lock = threading.RLock()
_wake = threading.Event()
_thread: list = [None]
_waits: dict = {}        # entry id -> wait(seconds) -> True once the songs still being recognised are in (this run only)


def _file() -> str:
    return os.path.join(str(paths.DATA_DIR), "autoexport.json")


def clean(s: Optional[dict]) -> dict:
    """The choices as the screens send them, checked: anything unknown is the default."""
    s = s if isinstance(s, dict) else {}
    out = dict(DEFAULTS)
    out["on"] = s.get("on") is True
    for k, ok in (("music", MUSIC), ("words", WORDS), ("size", SIZES), ("quality", QUALITY)):
        if str(s.get(k)) in ok:
            out[k] = str(s.get(k))
    for k in ("everywhere", "claim_check"):
        out[k] = s.get(k, DEFAULTS[k]) is not False
    out["youtube"] = s.get("youtube") is True
    out["segments"] = s.get("segments") is True          # 5.33.0: then suggest segments
    return out


# ---------------------------------------------------------------- the list

def load() -> list:
    d = persist.read_json(_file(), {}) or {}
    return [e for e in d.get("items") or [] if isinstance(e, dict) and e.get("id") and e.get("video")]


def _save(items: list) -> None:
    os.makedirs(str(paths.DATA_DIR), exist_ok=True)
    done = [e for e in items if e.get("state") in ("done", "failed", "cancelled")]
    keep = [e for e in items if e not in done] + done[-KEEP_DONE:]
    persist.write_json(_file(), {"items": sorted(keep, key=lambda e: e.get("at", 0))})


def _set(eid: str, **kv) -> Optional[dict]:
    with _lock:
        items = load()
        e = next((x for x in items if x["id"] == eid), None)
        if e is None:
            return None
        e.update(kv)
        _save(items)
        return e


def add(video: str, workdir: str, title: str, choices: dict, model: str = "small", language: str = "",
        hw_encode: bool = True, session: str = "", wait: Optional[Callable] = None) -> dict:
    """Export this saved stream on its own once it's ready. wait(seconds): waits that long at most for the songs still
    being recognised from the recording to be in its scan, and says whether they are."""
    e = {"id": uuid.uuid4().hex[:8], "video": video, "workdir": workdir, "title": title, "choices": clean(dict(choices, on=True)),
         "model": str(model or "small")[:40], "language": str(language or "")[:10], "hw_encode": bool(hw_encode),
         "session": session, "at": time.time(), "state": "waiting" if wait else "queued", "step": "", "note": "",
         "pid": "", "out": ""}
    with _lock:
        items = load()
        items.append(e)
        _save(items)
        if wait:
            _waits[e["id"]] = wait
    _wake.set()
    return e


def for_video(workdir: str) -> Optional[dict]:
    """The newest one for this video's project folder, for Export VOD."""
    wd = norm(workdir)
    found = [e for e in load() if wd in (norm(e.get("workdir") or ""), norm(e.get("clean_workdir") or ""))]
    return found[-1] if found else None


def norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


def finished() -> set:
    """The project folders of recordings whose export was made on its own and is still there (6.13.0)."""
    return {norm(e.get("workdir") or "") for e in load() if e.get("state") == "done" and os.path.isfile(e.get("out") or "")}


def replaced(workdir: str) -> bool:
    """Whether this recording's export took its place on Export VOD's list."""
    wd = norm(workdir)
    return any(e.get("clean_workdir") and norm(e.get("workdir") or "") == wd and os.path.isfile(e.get("out") or "") for e in load())


def swap(S, eid: str, pid: str, spans: Optional[list] = None) -> Optional[dict]:
    """6.13.0: done with it, the untouched recording leaves Export VOD's list and the finished video takes its place.
    It stays only when its export was made smaller than it and segments were suggested, so those are still cut from
    the full-size picture; the list says it's the original then. Never fails the export."""
    import vodexport
    e = next((x for x in load() if x["id"] == eid), None)
    if not e or e.get("state") != "done" or e.get("clean_workdir") or not e.get("out"):
        return e
    if (e.get("choices") or {}).get("size", "source") != "source" and e.get("parts"):
        return e
    try:
        if spans is None:
            spans = e["muted"] if "muted" in e else [] if (e.get("choices") or {}).get("words", "off") == "off" else None
        new = vodexport.put_in_place(S, pid, e["out"], spans)
    except Exception:       # noqa: BLE001  the list keeps the recording, as before
        import errorlog
        errorlog.exc("autoexport:swap")
        return e
    return _set(eid, clean_workdir=S.projects[new]["workdir"], pid=new) if new else e


def tidy(S) -> int:
    """At start, once the videos are open again: recordings exported before 6.13.0, or that were busy when theirs
    finished, give their place up too. Returns how many did."""
    n = 0
    for e in load():
        if e.get("state") == "done" and e.get("out") and not e.get("clean_workdir"):
            pid = S._pid_for(e.get("workdir") or "")
            if vodexport_listed(S, pid) and (swap(S, e["id"], pid) or {}).get("clean_workdir"):
                n += 1
    return n


def vodexport_listed(S, pid: str) -> bool:
    import vodexport
    return vodexport.listed(S.projects.get(pid))


def view_of(e: Optional[dict]) -> Optional[dict]:
    if not e:
        return None
    return {k: e.get(k) for k in ("id", "state", "step", "note", "out", "at", "choices", "parts")} | {"exported": bool(e.get("exported"))}


# ---------------------------------------------------------------- doing it

def _wait_job(job: Optional[dict], stop: threading.Event) -> str:
    """Wait for a job to finish: its status."""
    while job and job.get("status") == "running" and not stop.is_set():
        stop.wait(POLL)
    return (job or {}).get("status") or "error"


def music_rows(pr: dict, how: str) -> list:
    """The music stretches to send to the export, as the Export VOD screen sends them."""
    import vodexport
    if how == "off":
        return []
    if how == "mute":
        scan = vodexport.load_scan(pr) or {}
        return [[s["start"], s["end"], "mute"] for s in scan.get("spans", [])]
    music, _ = vodexport.suggested(pr)
    songs = {(a, b): src for a, b, src in vodexport.suggested_songs(pr)}
    return [[a, b, m] + ([songs[(a, b)]] if m == "voice" and songs.get((a, b)) else []) for a, b, m in music]


def export_body(pr: dict, e: dict) -> dict:
    import vodexport
    c = e["choices"]
    words = []
    if c["words"] != "off":
        words = vodexport.suggested(pr)[1]
    return {"captions": "off", "words": c["words"] if c["words"] != "off" else "mute", "word_spans": [list(w) for w in words],
            "music": music_rows(pr, c["music"]), "size": c["size"], "quality": c["quality"],
            "whisper_model": e.get("model") or "small", "language": e.get("language") or "",
            "hw_encode": e.get("hw_encode", True), "claim_check": c["claim_check"]}


def _you_cancelled(S, status: str, stop: threading.Event) -> bool:
    """A step's job was cancelled by you, not by Clip Radar closing (then it's picked up again next time)."""
    return status == "cancelled" and not stop.is_set() and not S.SHUTTING_DOWN[0]


def run(S, e: dict, stop: threading.Event) -> dict:
    """One saved stream, from opening it to the exported file (and YouTube Studio when asked). Returns the entry."""
    import vodexport
    eid, c = e["id"], e["choices"]
    notes: list = []

    def step(s: str):
        if _set(eid, state="working", step=s) is None:
            raise Gone()          # Don't export it, on Export VOD

    if e.get("exported"):
        # 5.33.0: exported already, and Clip Radar closed while the segments were being suggested: only that is left
        if not os.path.isfile(e["video"]):
            return _set(eid, state="done", step="", note=e.get("note") or "")
        step("Opening the saved stream")
        pid = vodexport.open_known(S, e["workdir"], e["video"], e.get("title") or os.path.splitext(os.path.basename(e["video"]))[0])
        return _suggest(S, e, pid, stop, [e.get("note") or ""] if e.get("note") else [])
    wait = _waits.pop(eid, None)
    if wait is not None:
        step("Waiting for the last songs to be recognised")
        until = time.time() + WAIT_SONGS
        while not stop.is_set() and time.time() < until:
            try:
                if wait(5.0):
                    break
            except Exception:  # noqa: BLE001  the songs found so far are used
                break
            step("Waiting for the last songs to be recognised")
    if not os.path.isfile(e["video"]):
        return _set(eid, state="failed", step="", note="The saved stream isn't there any more.")
    step("Opening the saved stream")
    pid = vodexport.open_known(S, e["workdir"], e["video"], e.get("title") or os.path.splitext(os.path.basename(e["video"]))[0])
    _set(eid, pid=pid)
    pr = S.projects[pid]
    if c["music"] != "off":
        scan = vodexport.load_scan(pr)
        can_name = vodexport._can_recognise()
        if not scan:
            step("Looking for music")
            st = _wait_job(vodexport.start_scan(S, pid), stop)
            if st != "done":
                return _end(S, eid, pr, "copyright_job", st, "The music scan")
        else:
            # 5.24.0: a step you cancel on Export VOD ends the export when saved there (it went on to export anyway)
            if can_name and not scan.get("named"):
                step("Recognising the songs")
                if _you_cancelled(S, _wait_job(vodexport.start_scan(S, pid, recognise_only=True), stop), stop):
                    return _end(S, eid, pr, "copyright_job", "cancelled", "Recognising the songs")
            if can_name and c["everywhere"] and not (vodexport.load_scan(pr) or {}).get("everywhere"):
                step("Looking for songs everywhere")
                st = _wait_job(vodexport.start_scan(S, pid, everywhere=True), stop)
                if _you_cancelled(S, st, stop):
                    return _end(S, eid, pr, "copyright_job", st, "Looking for songs everywhere")
                if st == "error":
                    notes.append("Couldn't look for songs everywhere: only the music the scan heard is dealt with.")
    if stop.is_set() or S.SHUTTING_DOWN[0]:
        return _set(eid, state="queued", step="")
    if c["words"] != "off":
        fl = vodexport.load_flags(pr)
        if not fl or fl.get("stale"):
            step("Listening for flagged words")
            job = vodexport.start_words(S, pid, {"whisper_model": e.get("model"), "language": e.get("language")})
            st = _wait_job(job, stop)
            if _you_cancelled(S, st, stop):
                return _end(S, eid, pr, "vod_words_job", st, "Listening for flagged words")
            if st != "done":
                notes.append(f"Flagged words weren't checked: {(job or {}).get('error') or 'cancelled'}")
    if stop.is_set() or S.SHUTTING_DOWN[0]:
        return _set(eid, state="queued", step="")
    step("Exporting")
    body = export_body(pr, e)
    _set(eid, muted=body["word_spans"])             # for what was heard, when the export takes the recording's place
    job = vodexport.start_export(S, pid, body)
    st = _wait_job(job, stop)
    if st != "done":
        return _end(S, eid, pr, "vodexport_job", st, "The export", notes)
    out = (job.get("result") or {}).get("path") or pr.get("vod_out") or ""
    if job.get("warning"):
        notes.append(job["warning"])
    if c["youtube"]:
        step("Putting it in YouTube Studio")
        try:
            r = vodexport.to_youtube(S, pid, {"auto": True, "publish": False})
            yj = S.jobs.get(r.get("job") or "")
            if yj is not None and _wait_job(yj, stop) != "done":
                notes.append(f"YouTube Studio: {yj.get('error') or 'cancelled'}")
            elif yj is not None:
                notes.append("It's in YouTube Studio: finish the details and publish it there.")
        except Exception as x:      # noqa: BLE001
            notes.append(f"YouTube Studio: {x}")
    if c.get("segments"):
        # kept now: closed while the segments are suggested, it isn't exported a second time (only they are left)
        _set(eid, out=out, exported=True, note=" ".join(notes))
        return _suggest(S, e, pid, stop, notes)
    return _set(eid, state="done", step="", out=out, note=" ".join(notes))


def _suggest(S, e: dict, pid: str, stop: threading.Event, notes: list) -> Optional[dict]:
    """5.33.0: Suggest segments on the saved stream, once it's exported: in the background, clips first. The parts are
    waiting on Export VOD (the recording, which Segments exports from with its music dealt with)."""
    import vodexport
    eid = e["id"]
    if _set(eid, state="working", step="Suggesting segments") is None:
        raise Gone()
    job = vodexport.start_segfind(S, pid, {"language": e.get("language") or "", "background": True})
    st = _wait_job(job, stop)
    if stop.is_set() and st != "done":
        return _set(eid, state="queued", step="")             # Clip Radar is closing: suggested next time it opens
    if st == "done":
        n = int((job.get("result") or {}).get("parts") or 0)
        notes.append(f"{n} segment{'s' if n != 1 else ''} suggested: tick the ones you want on Export VOD and send them to "
                     "Segments.")
        return _set(eid, state="done", step="", parts=n, note=" ".join(x for x in notes if x))
    why = "cancelled" if st == "cancelled" else ((job or {}).get("error") or "it stopped")
    notes.append(f"Segments weren't suggested ({why}): press Suggest segments on Export VOD.")
    return _set(eid, state="done", step="", note=" ".join(x for x in notes if x))


def _end(S, eid: str, pr: dict, key: str, status: str, what: str, notes: Optional[list] = None) -> Optional[dict]:
    job = S.jobs.get(pr.get(key) or "") or {}
    if S.SHUTTING_DOWN[0] or status == "running":
        # 6.64.0: Clip Radar closing ended it, not you: it's made the next time (it was cancelled for good)
        return _set(eid, state="queued", step="")
    if status == "cancelled":
        return _set(eid, state="cancelled", step="", note=f"{what} was cancelled, so it wasn't exported. Export it from Export VOD.")
    why = job.get("error") or "it stopped"
    return _set(eid, state="failed", step="", note=" ".join((notes or []) + [f"{what} failed: {why}"]))


def _next() -> Optional[dict]:
    with _lock:
        for e in load():
            if e.get("state") in ("waiting", "queued", "working"):
                return e
    return None


def _loop(S, stop: threading.Event) -> None:
    while not stop.is_set() and not S.SHUTTING_DOWN[0]:
        e = _next()
        if e is None:
            _wake.wait(30)
            _wake.clear()
            continue
        try:
            r = run(S, e, stop)
            if r and r.get("state") == "done" and r.get("pid"):
                swap(S, r["id"], r["pid"])
        except Gone:
            pass
        except Exception as x:      # noqa: BLE001  said on the entry; the next one goes on
            if S.SHUTTING_DOWN[0]:
                _set(e["id"], state="queued", step="")
                return
            import errorlog
            errorlog.exc("autoexport")
            _set(e["id"], state="failed", step="", note=f"Couldn't export it: {str(x)[:200]}")


_stop = threading.Event()


def start(S) -> None:
    """The worker, once Clip Radar has started (one waiting when it closed goes on)."""
    if _thread[0] is None or not _thread[0].is_alive():
        _stop.clear()
        _thread[0] = threading.Thread(target=_loop, args=(S, _stop), daemon=True, name="autoexport")
        _thread[0].start()


def remove(eid: str) -> None:
    """Take one off the list (a waiting one isn't exported)."""
    with _lock:
        _save([e for e in load() if e["id"] != eid])
        _waits.pop(eid, None)


# ---------------------------------------------------------------- from a live session

def from_session(S, sess) -> tuple:
    """A live session that ended: its saved stream is exported if Export when saved is on. ("ran" | "skipped", why)."""
    extra = getattr(sess, "extra", None) or {}
    c = clean(extra.get("auto_export"))
    if not c["on"]:
        return "skipped", "off"
    vod = getattr(sess, "vod", None) or {}
    if vod.get("state") != "saved" or not vod.get("path"):
        msg = "The whole stream wasn't saved, so there's nothing to export."
        sess.log(msg)
        return "skipped", msg
    import engine
    path = vod["path"]
    merge = getattr(sess, "songs_merge", None)
    wait = None
    if merge is not None and merge.is_alive():
        def wait(secs: float, t=merge) -> bool:
            t.join(secs)
            return not t.is_alive()
    opts = extra.get("opts") or {}
    add(path, engine.local_workdir(S.WORKROOT, path), vod.get("title") or "", c, model=extra.get("model") or "small",
        language=extra.get("language") or "", hw_encode=opts.get("hw_encode", True) is not False, session=sess.id, wait=wait)
    sess.log("The saved stream will be exported on its own (Export VOD shows it as it goes).")
    start(S)
    return "ran", path
