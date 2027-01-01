"""
Segments: parts of a video picked on the Export VOD screen, edited together and exported as one video.

  - An edit belongs to one video and holds its segments in the order they'll play. Each segment has a name,
    a start and an end, the stretches cut out of it, a volume, whether it's in the export (ticked), and,
    once you've changed them, its own caption lines.
  - Edits are kept in segments.json in Clip Radar's data folder, so an unfinished one is there next time.
    Every save carries the version it was made from: an edit changed somewhere else since (a segment sent
    from Export VOD while the Segments screen had it open) isn't overwritten, the screen loads it again.
  - The export: each segment is a video of its own (5.0.1), or the ticked ones can be joined into one. Each
    stretch that's kept is made the way Export VOD makes a video (music erased or muted as set there, flagged
    words muted, captions burned in), then a segment's stretches are joined without being made again. No
    length limit (5.0: it was capped at 30 minutes).
  - Saved in Settings › Storage › Segment exports, a folder of its own, not with the clips (5.0), in a folder for
    each stream or VOD (5.31.0), so one stream's segments are together.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import threading
import time
import uuid
from typing import Optional

import engine
import gamehold
import procjob

import render
import whisper
import exports
import locations
import paths
import persist
import vodexport
import render_queue

MIN_LEN = 0.5            # a segment (or what's left of it) shorter than this is nothing
NAME_MAX = 80
MAX_SEGMENTS = 200
GAIN = (-12.0, 12.0)     # dB, as render.audio_filter allows

_lock = threading.Lock()
_edits: Optional[list] = None
_jobs: dict = {}          # edit id -> {"export": job id, "hear": job id}


DATE_FIELD = re.compile(r"\{date\}", re.I)
# a date typed into a name (12/14/25, 12-16-24, 12∕14∕2026, 2026-12-14): left as it is, the switch adds no second one
TYPED_DATE = re.compile(r"(?<![0-9])(?:[0-9]{1,2}[/\u2215.\-][0-9]{1,2}[/\u2215.\-](?:[0-9]{4}|[0-9]{2})|"
                        r"[0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9])")


def stream_date(pr: Optional[dict], video: str = "") -> str:
    """6.7.2: the day the stream started, written as export file names write dates (12∕14∕2026), or "" when it isn't
    known. When the stream started (meta.json's started_at), else the VOD's own date (its upload date, a date in a
    recording's file name, or, for a file on this PC, when the file was written). Never today's date for a download."""
    pr = pr or {}
    meta = engine._meta(pr["workdir"]) if pr.get("workdir") else {}
    t = meta.get("started_at")
    if isinstance(t, (int, float)) and t > 0:
        return engine.date_text(float(t))
    up = str(meta.get("uploaded") or "")
    if not up and meta.get("cleaned_from"):        # an export: the day of the stream it's of, not the day it was made
        was = engine._meta(str(meta["cleaned_from"]))
        d = stream_date({"workdir": meta["cleaned_from"], "video": was.get("source")}) if was else ""
        if d:
            return d
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", up)
    if m:
        return f"{m[2]}{engine.NAME_SLASH}{m[3]}{engine.NAME_SLASH}{m[1]}"
    video = str(pr.get("video") or video or "")
    m = re.search(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)", os.path.basename(video))   # OBS: 2026-12-14 20-03-11.mkv
    if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= 31:
        return f"{m[2]}{engine.NAME_SLASH}{m[3]}{engine.NAME_SLASH}{m[1]}"
    if meta.get("local") and not meta.get("live"):
        try:
            return engine.date_text(os.path.getmtime(video))
        except OSError:
            pass
    return ""


def dated(name: str, date: str, add: bool = False) -> str:
    """A name with the stream's date (6.7.2): {date} filled in wherever it's written (dropped when the date isn't
    known), else, with the edit's "Add the stream's date" on, the date added at the end. A name with a date typed in
    keeps it as typed."""
    name = str(name or "")
    if DATE_FIELD.search(name):
        return " ".join(DATE_FIELD.sub(lambda _m: date, name).split())
    if add and date and not TYPED_DATE.search(name):
        return f"{name} {date}".strip()
    return name


def undated(name: str) -> str:
    """A name without the date typed in it."""
    return " ".join(DATE_FIELD.sub(" ", TYPED_DATE.sub(" ", str(name or ""))).split())


def _date_of(e: dict, pr: Optional[dict] = None) -> str:
    """The edit's stream date: worked out from its video when that's open (and kept with the edit), else as kept."""
    if pr:
        d = stream_date(pr, e.get("video") or "")
        if d:
            e["date"] = d
        return d
    return str(e.get("date") or "")


def _file() -> str:
    return str(paths.DATA_DIR / "segments.json")


def _load() -> list:
    global _edits
    if _edits is None:
        # 6.52.0: with a backup. A file that couldn't be read once was taken as no edits, and the next save made it so
        data = persist.read_kept(_file(), "Your segments") or {}
        _edits = [e for e in data.get("edits") or [] if isinstance(e, dict) and e.get("id")]
    return _edits


def _save() -> None:
    persist.write_kept(_file(), {"edits": _load()})


def _find(eid: str) -> dict:
    e = next((e for e in _load() if e["id"] == eid), None)
    if not e:
        raise LookupError("That edit isn't there any more.")
    return e


def _num(v, default: float = 0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if math.isfinite(x) else default


# ---------------------------------------------------------------- what a segment keeps

def kept(seg: dict) -> list:
    """The stretches of a segment that play, in order: start to end with the cut stretches taken out."""
    out, at = [], seg["start"]
    for a, b in sorted(seg.get("cuts") or []):
        if b <= at:
            continue
        if a > at:
            out.append((at, min(a, seg["end"])))
        at = max(at, b)
        if at >= seg["end"]:
            break
    if at < seg["end"]:
        out.append((at, seg["end"]))
    return [(round(a, 3), round(b, 3)) for a, b in out if b - a >= MIN_LEN]


def seg_len(seg: dict) -> float:
    return sum(b - a for a, b in kept(seg))


def edit_len(edit: dict) -> float:
    """How long the export would be: the ticked segments, cuts left out."""
    return sum(seg_len(s) for s in edit["segments"] if s.get("on", True))


def line_words(line: dict) -> list:
    """A caption line typed by hand ({"start", "end", "text"}) as timed words, the shape the renderer burns in:
    [{"start", "end", "word"}]. The line keeps its own start and end; the words share that time out."""
    words = line["text"].split()
    if not words:
        return []
    # time shared out by length, so a long word stays up longer than "a"; the +1 gives short words a fair beat
    a, b = float(line["start"]), float(line["end"])
    weights = [len(w) + 1 for w in words]
    total, at, out = sum(weights), a, []
    for w, k in zip(words, weights):
        end = at + (b - a) * k / total
        out.append({"start": round(at, 3), "end": round(end, 3), "word": w})
        at = end
    out[-1]["end"] = round(b, 3)        # rounding never leaves the last word short of the line's end
    return out


def caption_words(seg: dict) -> Optional[list]:
    """The words for a segment's captions when its lines were edited by hand (absolute times), or None to
    use what was heard."""
    lines = seg.get("lines")
    if lines is None:
        return None
    return [w for ln in lines for w in line_words(ln)]


# ---------------------------------------------------------------- checking what the screen sent

def _clean_lines(rows, a: float, b: float) -> Optional[list]:
    if rows is None:
        return None
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        x, y = max(a, _num(r.get("start"))), min(b, _num(r.get("end")))
        text = " ".join(str(r.get("text") or "").split())[:300]
        if y - x >= 0.1:
            out.append({"start": round(x, 3), "end": round(y, 3), "text": text})
    return sorted(out, key=lambda r: r["start"])


def clean_segment(s: dict, duration: float) -> Optional[dict]:
    """A segment as the screen sent it, checked: times inside the video and in order, cuts inside the segment."""
    if not isinstance(s, dict):
        return None
    dur = duration or math.inf
    a = max(0.0, min(_num(s.get("start")), dur))
    b = max(0.0, min(_num(s.get("end")), dur))
    if b - a < MIN_LEN:
        return None
    cuts = []
    for c in s.get("cuts") or []:
        try:
            x, y = max(a, _num(c[0])), min(b, _num(c[1]))
        except (TypeError, IndexError, KeyError):
            continue
        if y - x >= 0.1:
            cuts.append([round(x, 3), round(y, 3)])
    return {
        "id": str(s.get("id") or uuid.uuid4().hex[:8])[:16],
        "name": " ".join(str(s.get("name") or "").split())[:NAME_MAX],
        "start": round(a, 3), "end": round(b, 3), "cuts": sorted(cuts),
        "gain_db": max(GAIN[0], min(GAIN[1], round(_num(s.get("gain_db")), 1))),
        "on": s.get("on", True) is not False,
        "lines": _clean_lines(s.get("lines"), a, b),
    }


# ---------------------------------------------------------------- edits

def learn(S, e: dict) -> None:
    """Suggest segments learns from the edit as it is now (seglearn.py), in the background: saving stays instant."""
    pr = S.projects.get(e.get("pid")) if S is not None else None
    if not vodexport.usable(pr):
        return
    import seglearn
    snap = json.loads(json.dumps(e))

    def go():
        try:
            seglearn.remember(snap, pr, vodexport._sig(pr), vodexport.streamer_of(pr))
        except Exception:       # noqa: BLE001  learning is a bonus: an edit is saved all the same
            pass
    threading.Thread(target=go, name="seglearn", daemon=True).start()


def add(S, pid: str, start: float, end: float, name: str = "", edit_id: str = "", _learn: bool = True, receipt=None) -> dict:
    """A part of a video sent from Export VOD: added to the end of an edit of that video (edit_id, or a new
    edit when it's empty). Returns the edit."""
    pr = S.projects.get(pid)
    if not vodexport.usable(pr):
        raise LookupError("That video isn't open any more. Pick it again in Export VOD.")
    dur = vodexport._duration(pr)
    seg = clean_segment({"start": start, "end": end, "name": name}, dur)
    if not seg:
        raise ValueError("Pick a part at least a second long: set where it starts and where it ends.")
    with _lock:
        if edit_id:
            e = _find(edit_id)
            if e["pid"] not in (pid, pr.get("cleaned")):         # made on the video this is the export of: the same times
                raise ValueError("That edit is of another video. An edit holds parts of one video.")
        else:
            n = sum(1 for x in _load() if x["pid"] == pid) + 1
            title = pr.get("title") or os.path.basename(pr["video"])
            e = {"id": uuid.uuid4().hex[:8], "name": f"{title} edit" + (f" {n}" if n > 1 else ""), "pid": pid,
                 "video": pr["video"], "title": title, "duration": round(dur, 1), "segments": [], "ver": 0,
                 # 6.52.0: on from the start, as it was forgotten for each new edit; untick it for no date
                 "add_date": True, "created": time.time()}
            _date_of(e, pr)
            _load().insert(0, e)
        if len(e["segments"]) >= MAX_SEGMENTS:
            raise ValueError(f"An edit holds at most {MAX_SEGMENTS} segments.")
        if not seg["name"]:
            seg["name"] = f"Segment {len(e['segments']) + 1}"
        e["segments"].append(seg)
        e["ver"] += 1
        e["updated"] = time.time()
        _save()
        if receipt is not None:
            receipt.update(id=e["id"], name=e["name"], segment=seg["id"], ver=e["ver"], created=not edit_id)
    if _learn:
        learn(S, e)
    return e


def add_many(S, pid: str, parts: list, edit_id: str = "", name: str = "") -> dict:
    """Parts found by Export VOD's Suggest segments (5.0.3), each a segment, added in order to a new edit named `name`
    (or to edit_id). Returns the edit."""
    rows = [p for p in parts if isinstance(p, dict)][:MAX_SEGMENTS]
    if not rows:
        raise ValueError("Tick at least one part to send.")
    e = None
    for p in rows:
        e = add(S, pid, p.get("start"), p.get("end"), str(p.get("name") or ""), edit_id or (e["id"] if e else ""), _learn=False)
    if name and not edit_id:
        with _lock:
            e["name"] = " ".join(str(name).split())[:NAME_MAX] or e["name"]
            e["ver"] += 1
            _save()
    learn(S, e)
    return e


def save(body: dict, S=None) -> dict:
    """The edit as the Segments screen has it now: its name and segments (order, trims, cuts, volume,
    captions). ver: the version it was loaded at; if the edit has moved on since, nothing is saved (Conflict).
    Suggest segments learns from it (5.22.0)."""
    with _lock:
        e = _find(str(body.get("id") or ""))
        if int(_num(body.get("ver"), -1)) != e["ver"]:
            raise Conflict("This edit changed in another place. It has been loaded again.")
        segs = [clean_segment(s, e.get("duration") or 0) for s in (body.get("segments") or [])[:MAX_SEGMENTS]]
        name = " ".join(str(body.get("name") or "").split())[:NAME_MAX]
        e["name"] = name or e["name"]
        if "add_date" in body:
            e["add_date"] = bool(body.get("add_date"))
        e["segments"] = [s for s in segs if s]
        e["ver"] += 1
        e["updated"] = time.time()
        _save()
    learn(S, e)
    return e


class Conflict(Exception):
    pass


def undo_add(S, body: dict) -> dict:
    """Undo the addition of an exact segment while its edit is still at the version that was saved."""
    with _lock:
        e = _find(str(body.get("id") or ""))
        if _running(S, e["id"]):
            raise Conflict("Wait for the current segment job to finish before undoing the addition.")
        if int(_num(body.get("ver"), -1)) != e["ver"]:
            raise Conflict("This edit changed after the segment was added. Open Segments to edit it.")
        segs = e["segments"]
        if not segs or segs[-1]["id"] != body.get("segment"):
            raise Conflict("That segment is no longer the last one added.")
        segs.pop()
        e["ver"] += 1
        e["updated"] = time.time()
        if not segs and body.get("created"):
            _load().remove(e)
            _jobs.pop(e["id"], None)
        _save()
    learn(S, e)
    return {"ok": True, "ver": e["ver"]}


def delete(eid: str) -> None:
    with _lock:
        e = _find(eid)
        _load().remove(e)
        _jobs.pop(eid, None)
        _save()


def _running(S, eid: str) -> bool:
    return any((S.jobs.get(j) or {}).get("status") == "running" for j in (_jobs.get(eid) or {}).values())


def busy_video(S, pid: str) -> bool:
    """An edit of this video is exporting or being listened to (Export VOD's Clear list leaves the video open)."""
    return any(e.get("pid") == pid and _running(S, e["id"]) for e in _load())


def clear(S) -> dict:
    """Segments › Clear list (5.8.7): every edit deleted. The videos and anything already exported stay on this PC.
    An edit exporting or being listened to right now stays."""
    with _lock:
        edits = _load()
        keep = [e for e in edits if _running(S, e["id"])]
        gone = [e for e in edits if e not in keep]
        edits[:] = keep
        for e in gone:
            _jobs.pop(e["id"], None)
        _save()
    return {"ok": True, "removed": len(gone), "busy": len(keep)}


def ensure_open(S, e: dict) -> dict:
    """The edit's video, opened (an edit made last time points at a video that isn't open after a restart)."""
    pr = S.projects.get(e["pid"])
    if vodexport.usable(pr):
        return pr
    try:
        pid = vodexport.open_video(S, pid=e["pid"])
    except RuntimeError:
        if not os.path.isfile(e.get("video") or ""):
            raise RuntimeError("This edit's video was deleted, so it can't be played or exported.") from None
        pid = vodexport.open_video(S, path=e["video"])
    if pid != e["pid"]:
        with _lock:
            e["pid"] = pid
            _save()
    pr = S.projects[pid]
    import autoexport
    if autoexport.replaced(pr.get("workdir") or ""):       # opened for this edit only: its export has its place on the list
        pr["vodx_hidden"] = True
        import session
        session.forget_light([pr["workdir"]])
    return pr


# ---------------------------------------------------------------- jobs

def _job(S, eid: str, key: str) -> Optional[dict]:
    return S.jobs.get((_jobs.get(eid) or {}).get(key, ""))


def _start(S, eid: str, key: str, kind: str, fn) -> dict:
    old = _job(S, eid, key)
    if old and old["status"] == "running":
        return old
    job = S.new_job(kind)
    try:
        job["name"] = _find(eid).get("name") or ""            # 5.46.0: for the notification when it ends
    except LookupError:
        job["name"] = ""
    _jobs.setdefault(eid, {})[key] = job["id"]
    S.run_job(job, lambda: fn(job))
    return job


def start_hear(S, eid: str, seg_id: str, body: dict) -> dict:
    """Listen to one segment, so its captions can be read and changed."""
    e = _find(eid)
    seg = next((s for s in e["segments"] if s["id"] == seg_id), None)
    if not seg:
        raise LookupError("That segment isn't in this edit any more.")
    pr = ensure_open(S, e)
    model, lang = str(body.get("whisper_model") or "small")[:40], str(body.get("language") or "")[:10]
    a, b = seg["start"], seg["end"]

    def go(job):
        if not whisper.whisper_available() and not (pr.get("yt") or {}).get("words"):
            raise RuntimeError("Captions need the speech model (Whisper). Get it in Settings › Downloads and tools.")
        words = vodexport.hear_all(S, pr, model, lang, a, b, S.job_progress(job, 0, 1), S.job_check(job), S.job_step(job))
        return {"start": a, "end": b, "words": len(words), "segment": seg_id}
    return _start(S, eid, "hear", "seghear", go)


def join(parts: list, out_path: str, check=lambda: None, length: float = 0.0, progress=lambda f: None,
         step=lambda m: None, warn=lambda m: None) -> None:
    """The parts, one after another, in one file. They were all made with the same settings, so they're joined
    as they are; if FFmpeg won't (an encoder fell back partway), they're made again into one. With the bar moving
    and Stop working throughout (5.4: before, both ran blind, and the re-making could sit at 100% for as long as the
    whole export took, every core busy)."""
    work = os.path.dirname(os.path.abspath(out_path))
    lst = os.path.join(work, f"seg_{uuid.uuid4().hex[:8]}.txt")
    # 6.45.0: written under a temporary name and only named as the export once it's checked. Stop, a full drive or
    # a join that failed twice left a half-written "<segment>.mp4" that looked finished (and the next export
    # saved as "(2)" beside it); every other export already worked this way
    final, out_path = out_path, os.path.join(work, f".joining-{uuid.uuid4().hex[:8]}{os.path.splitext(out_path)[1] or '.mp4'}")
    done = False
    want_audio = _has_audio(parts[0]) if parts else False
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write("file '" + os.path.abspath(p).replace("\\", "/").replace("'", r"'\''") + "'\n")
    base = [engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-progress", "pipe:1", "-nostats", "-f", "concat", "-safe", "0", "-i", lst]
    err = ""
    try:
        for i, codec in enumerate((["-c", "copy"], ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "192k",
                                                    *render.RENDER_THREADS])):
            check()
            if i:
                step("The parts wouldn't join as they are: making them into one video again")
            try:
                vodexport._run_ffmpeg(base + codec + [*vodexport.movflags(length or 1e9), out_path], work, length or 1.0, progress, check)
            except RuntimeError as e:
                err = str(e)
                if vodexport._disk_full(e):
                    break
                continue
            # 5.7.1: joined as they are, it must also come out as long as the parts, with sound when they have it (a
            # join of parts whose timestamps don't line up can come out short, or with the sound dropped): if not, they're
            # made into one again; what that makes is kept either way, and the export says if it's still off
            bad = vodexport.check_made(out_path, length, want_audio) if length else ("" if os.path.isfile(out_path) else "nothing")
            if not bad or (i and os.path.isfile(out_path) and os.path.getsize(out_path) > 1000):
                if bad:
                    warn(f"The joined video was made, but {bad}. Watch it through before you upload it.")
                os.replace(out_path, final)
                done = True
                return
            err = f"Joined as they are, {bad}."
            step("The joined video came out wrong: making the parts into one video again")
        raise RuntimeError("Couldn't join the segments:\n" + err.replace("ffmpeg failed:\n", ""))
    finally:
        for f in (lst, *(() if done else (out_path,))):
            try:
                os.remove(f)
            except OSError:
                pass


def _has_audio(path: str) -> bool:
    try:
        return bool(engine.probe(path).get("has_audio"))
    except Exception:       # noqa: BLE001
        return False


def _out_name(name: str, outdir: str, taken: Optional[set] = None) -> str:
    """A file name in outdir not used yet, nor in taken (paths picked already for this export, before they're made)."""
    base = exports.safe(name or "Segments")
    out, n = f"{base}.mp4", 2
    taken = taken or set()
    while os.path.exists(os.path.join(outdir, out)) or os.path.normcase(os.path.join(outdir, out)) in taken:
        out = f"{base} ({n}).mp4"
        n += 1
    return out


AT_ONCE_PARTS = 2       # stretches made at the same time (5.7.3): one FFmpeg can't keep every core busy


class _Share:
    """The server, as seen by one stretch made alongside others (5.7.3): its bar goes into its own share of the job's,
    and Stop (or another stretch failing) stops it. Everything else is the server's own."""

    def __init__(self, S, setter, stopped):
        self._S, self._set, self._stopped = S, setter, stopped

    def __getattr__(self, k):
        return getattr(self._S, k)

    def job_progress(self, job, lo, hi):
        return lambda x: self._set(lo + (hi - lo) * max(0.0, min(1.0, x)))

    def job_check(self, job):
        real = self._S.job_check(job)

        def c():
            if self._stopped():
                raise engine.Cancelled()
            real()
        return c


def _make_all(S, job: dict, pr: dict, o: dict, files: list, tmp: str) -> list:
    """Every file of an export: files [{"path", "plan": [(segment, start, end)], "copy", "label": fn(i), "band"}].
    Each stretch is made the way Export VOD makes a video, AT_ONCE_PARTS at a time across all the files (5.7.3: one
    after the other before, the CPU half idle), and each file is joined as soon as its stretches are made, without
    making them again. A subtitle file goes next to one when asked for."""
    from concurrent.futures import ThreadPoolExecutor
    workers = AT_ONCE_PARTS if (os.cpu_count() or 1) >= 4 else 1
    parts = [(k, i) for k, f in enumerate(files) for i in range(len(f["plan"]))]
    import exporteta
    plans = _plans(S, pr, o, files)
    flat = [p for row in plans for p in row]
    whole = exporteta.combine(flat, workers)
    steps = {f"p:{k}:{i}": p["seconds"] * whole["factor"] for k, row in enumerate(plans) for i, p in enumerate(row)}
    steps.update({f"j:{k}": 2.0 + sum(b - a for _, a, b in f["plan"]) / 3000.0 for k, f in enumerate(files) if len(f["plan"]) > 1})
    tr = exporteta.Tracker(job, steps, False, S.job_progress(job, 0.0, 1.0), basis=vodexport._basis(whole), held=whole["held"],
                           workers=workers)
    if whole["held"]:
        S.job_logger(job)("This export: about " + exporteta._fmt(whole["seconds"]) + ". " + " ".join(whole["held"]))
    stop = {"v": False}

    def moved(key, v):
        k, i = key
        tr.step(f"j:{k}" if i == "join" else f"p:{k}:{i}")(v)

    def one(k, i):
        f = files[k]
        s, a, b = f["plan"][i]
        path = os.path.join(tmp, f"part_{job['id']}_{uuid.uuid4().hex[:6]}_{k:03d}_{i:03d}.mp4")
        sh = _Share(S, lambda v, key=(k, i): moved(key, v), lambda: stop["v"])
        try:
            r = vodexport.render_range(sh, job, pr, dict(o, gain_db=s["gain_db"]), a, b, path, whole=True, part=True,
                                       label=f["label"](i), words=caption_words(s), copy=f["copy"], keep_models=True)
        except BaseException:
            _rm(path)
            raise
        return path, r

    out, futs, made = [], {}, []
    t_start, held = time.time(), gamehold.held[0]
    pool = ThreadPoolExecutor(workers)
    nxt = 0

    def ahead(upto: int):
        nonlocal nxt
        while nxt < len(parts) and nxt <= upto:
            futs[parts[nxt]] = pool.submit(procjob.bind(one), *parts[nxt])      # 5.24.0: its tools are the job's
            nxt += 1
    try:
        at = 0
        for k, f in enumerate(files):
            got, words, ro, t = [], [], None, 0.0
            for i, (_, a, b) in enumerate(f["plan"]):
                ahead(at + workers)              # a few stretches ahead, never the whole export at once (the disk)
                fut = futs.pop((k, i))
                while True:
                    S.job_check(job)()
                    try:
                        path, r = fut.result(timeout=0.5)
                        break
                    except TimeoutError:
                        tr.tick()               # the time left keeps counting while nothing reports (5.23.0)
                        continue
                got.append(path)
                made.append(path)
                ro = r["ro"]
                words += [dict(w, start=w["start"] - a + t, end=w["end"] - a + t) for w in r["words"]]
                t += b - a
                at += 1
            if len(got) == 1:
                # the parts are made in the Segments folder itself (5.4), so this is a rename; shutil.move still copies
                # if it ever has to cross drives (5.0.2: "The system cannot move the file to a different disk drive")
                shutil.move(got[0], f["path"])
            else:
                S.job_step(job)("Joining " + os.path.basename(f["path"]))
                join(got, f["path"], S.job_check(job), t, lambda v, k=k: moved((k, "join"), v), S.job_step(job),
                     warn=lambda m: vodexport._warn(job, m))
            moved((k, "join"), 1.0)
            for p_ in got:
                _rm(p_)
            srt = ""
            if o["captions"] in ("srt", "both") and words and ro is not None:
                srt = os.path.splitext(f["path"])[0] + ".srt"
                render.write_srt(words, ro, srt, t)
            out.append({"path": f["path"], "name": os.path.basename(f["path"]), "srt": os.path.basename(srt) if srt else "",
                        "length": round(t, 1)})
        if gamehold.held[0] == held:        # 6.18.2: not one that waited for a game
            exporteta.learn_seg(whole["seconds"] / whole["factor"], time.time() - t_start)    # 5.23.0: for the next estimate
    finally:
        stop["v"] = True
        pool.shutdown(wait=True, cancel_futures=True)
        for p_ in made:
            _rm(p_)
        import songerase
        import voicekeep
        songerase.release()
        voicekeep.release()
    return out


def _rm(p: str) -> None:
    try:
        os.remove(p)
    except OSError:
        pass


def _prepare(S, e: dict, pr: dict, body: dict, snap: bool = True) -> tuple:
    """What an export of the edit makes: (mode, [(segment, [(segment, start, end)])], ids of the segments whose picture
    is copied, the export's options). snap: move copied stretches onto keyframes (the export; an estimate skips it)."""
    one = str(body.get("segment") or "")
    mode = "join" if body.get("mode") == "join" and not one else "each"
    segs = [s for s in e["segments"] if (s["id"] == one if one else s.get("on", True))]
    if one and not segs:
        raise RuntimeError("That segment isn't in this edit any more.")
    groups = [(s, [(s, a, b) for a, b in kept(s)]) for s in segs]
    groups = [(s, g) for s, g in groups if g]
    if not groups:
        raise RuntimeError("Nothing to export: tick at least one segment." if not one else "This segment is all cut out.")
    o = vodexport.options_for(pr, body)
    # 5.1.1: with nothing drawn on the picture (no burned-in captions, the video's own size) each stretch's picture is
    # copied as it is and only the sound is made again: many times faster. A copied picture starts on a keyframe, so
    # a segment starts on the keyframe just before where you set it (a second or two more, nothing lost), and after a
    # cut on a keyframe at most a quarter second after; when there's none that close, that segment is made the slow way,
    # exactly where you cut (5.45.0). Burned-in captions mean every frame is made again.
    copied = set()
    if vodexport.can_copy(o, engine.probe(pr["video"])):
        if not snap:
            copied = {s["id"] for s, _ in groups}
        else:
            kf = vodexport.keyframes(pr["video"], [a for _, g in groups for _, a, _ in g])
            snapped = []
            for s, g in groups:
                new = vodexport.snap_to_keyframes([(a, b) for _, a, b in g], kf)
                if all(new):
                    snapped.append((s, [(s, a, b) for a, b in new]))
                    copied.add(s["id"])
                else:
                    snapped.append((s, g))          # a stretch with no keyframe near: this segment is made the slow way
            groups = snapped
            if mode == "join" and len(copied) != len(groups):     # one file: all copied, or all made again
                groups, copied = [(s, [(s, a, b) for a, b in kept(s)]) for s, _ in groups], set()
    # 5.14.0: music and flagged words each on their own ("clean_music", "clean_words"); "cleanup" (both at once,
    # before 5.14.0) still sets both, for a request from an older page
    both = body.get("cleanup", True) is not False
    music_on = body.get("clean_music", both) is not False
    words_on = body.get("clean_words", both) is not False
    if music_on or words_on:
        music, words = vodexport.suggested(pr)
        if music_on:
            o["music"], o["songs"] = music, vodexport.suggested_songs(pr)
        if words_on:
            o["word_spans"] = words
    return mode, groups, copied, o


def _plans(S, pr: dict, o: dict, files: list) -> list:
    """Each stretch's plan, in the order _make_all makes them: [[plan of each stretch] for each file]."""
    return [[vodexport.estimate(S, pr, dict(o, gain_db=s["gain_db"]), a, b, whole=True, part=True, copy=f["copy"])
             for s, a, b in f["plan"]] for f in files]


def estimate_export(S, eid: str, body: dict) -> dict:
    """How long exporting the edit would take with these choices, before it starts (5.7.4): {"seconds", "note", "held"}."""
    import exporteta
    e = _find(eid)
    pr = ensure_open(S, e)
    _, groups, copied, o = _prepare(S, e, pr, body, snap=False)
    files = [{"plan": g, "copy": s["id"] in copied} for s, g in groups]
    plans = [p for row in _plans(S, pr, o, files) for p in row]
    workers = AT_ONCE_PARTS if (os.cpu_count() or 1) >= 4 else 1
    c = exporteta.combine(plans, workers)
    return {"seconds": c["seconds"], "note": f"About {exporteta._fmt(c['seconds'])}, from {c['basis'][0]}.", "held": c["held"]}


def stream_folder(e: dict) -> str:
    """The folder an edit's videos go in, inside Segment exports (5.31.0): named after the stream or VOD it's from,
    so every edit of one stream ends up together."""
    title = str(e.get("title") or "").strip()
    if not title or title == os.path.basename(str(e.get("video") or "")):
        title = os.path.splitext(os.path.basename(str(e.get("video") or "")))[0]   # a file's name, without .mp4
    return exports.safe(title) or "Stream"


def edit_folder(e: dict, date: str) -> str:
    """The folder Export each puts an edit's segments in: named after the edit, {date} filled in (6.7.2)."""
    return exports.safe(dated(e.get("name") or "", date) or "Segments") or "Segments"


def run_export(S, job: dict, eid: str, body: dict) -> dict:
    """Export an edit (5.0.1): each segment as a video of its own (mode "each", the default), or only the one
    named in body["segment"], or the ticked segments joined into one video (mode "join", as before).
    Segments are saved in Settings › Storage › Segment exports, in a folder named after the stream or VOD (5.31.0):
    one segment's video, or the joined one, straight in it, an edit's segments in a folder named after the edit
    inside it."""
    e = _find(eid)
    pr = ensure_open(S, e)
    one = str(body.get("segment") or "")
    mode, groups, copied, o = _prepare(S, e, pr, body, snap=True)
    total = sum(b - a for _, g in groups for _, a, b in g)
    # Settings › Storage › Segment exports, apart from the clips (5.0); 5.31.0: a folder for each stream or VOD
    outdir = os.path.join(locations.segments_dir(), stream_folder(e))
    date, add = _date_of(e, pr), bool(e.get("add_date"))
    if mode == "each" and not one:
        outdir = os.path.join(outdir, edit_folder(e, date))   # an edit's segments kept together
    os.makedirs(outdir, exist_ok=True)
    render_queue._check_space(outdir, total * 0.6)
    # the parts are made next to where they end up (a hidden folder in it), not in the temp folder: putting the finished
    # video in place is then a rename, never a copy of gigabytes across drives with the bar at 100% (5.4)
    tmp = os.path.join(outdir, f".parts-{job['id']}")
    for old in os.listdir(outdir):          # parts left by an export Clip Radar was closed in the middle of
        d = os.path.join(outdir, old)
        try:
            if old.startswith(".parts-") and d != tmp and time.time() - os.path.getmtime(d) > 6 * 3600:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:                     # gone already, or another export's (5.7.1: that failed the export)
            pass
    os.makedirs(tmp, exist_ok=True)
    log = S.job_logger(job)
    try:
        t0, todo = time.time(), []
        if mode == "join":
            plan = [row for _, g in groups for row in g]
            todo.append({"path": os.path.join(outdir, _out_name(dated(e["name"], date, add), outdir)), "plan": plan, "copy": bool(copied),
                         "band": (0.0, 1.0), "label": lambda i, plan=plan: f"{plan[i][0]['name'] or 'Segment'} ({i + 1} of {len(plan)}): "})
        else:
            done = 0.0
            taken: set = set()
            for k, (s, g) in enumerate(groups):
                length = sum(b - a for _, a, b in g)
                name = s["name"] or f"Segment {e['segments'].index(s) + 1}"
                path = os.path.join(outdir, _out_name(dated(name, date, add), outdir, taken))
                taken.add(os.path.normcase(path))
                todo.append({"path": path, "plan": g, "copy": s["id"] in copied, "band": (done / total, (done + length) / total),
                             "label": lambda i, n=name, k=k: f"{n} ({k + 1} of {len(groups)}): "})
                done += length
        files = _make_all(S, job, pr, o, todo, tmp)
        for f, t in zip(files, todo):       # 6.40.0: which stretches of the stream it is, for its thumbnail (clips_in)
            f["parts"] = [[round(a, 2), round(b, 2)] for _, a, b in t["plan"]]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    took = time.time() - t0
    log(f"Saved {len(files)} video{'s' if len(files) != 1 else ''} ({engine.fmt_ts(total)} in all) in {engine.fmt_ts(took)}"
        + (", the picture copied as it is" if copied else "") + ".")
    first = files[0]
    return {"path": first["path"], "name": first["name"], "srt": first["srt"], "folder": outdir, "files": files,
            "mode": mode, "copied": len(copied), "length": round(total, 1), "parts": sum(len(g) for _, g in groups), "took": round(took, 1),
            "warning": job.get("warning", "")}


_yt: dict = {}            # an exported segment's file -> what was done with it on YouTube (5.1.3)


def to_youtube(S, eid: str, body: dict) -> dict:
    """An exported segment to YouTube (5.1.3), as Exports sends clips: Upload to YouTube (Clip Radar's own browser
    window, with Settings › YouTube's choices) or Open YouTube Studio (the pass-through). body: {file: the exported
    file's path, title, description, auto}. Only a file Segments saved is sent."""
    import ytclips
    _find(eid)
    path = exported(body.get("file"))
    if not path:
        raise RuntimeError("That segment's file isn't there any more. Export it again first.")
    title = str(body.get("title") or os.path.splitext(os.path.basename(path))[0])
    it = _segment_item(S, _find(eid), path, title, str(body.get("description") or ""))
    return ytclips.start_upload(S, it) if body.get("auto") else ytclips.pass_through(it)


def _segment_item(S, e: dict, path: str, title: str, description: str) -> dict:
    """The Results item an exported segment's YouTube upload is tracked by, with the file's length (6.8.0: Find YT
    video links matches the upload by its title and length)."""
    import performance
    import ytclips
    pr = (getattr(S, "projects", None) or {}).get(e.get("pid")) or {}
    file = _exported_file(e, path)
    length = float(file.get("length") or 0)
    it = _yt[path] = performance.external_item(path, "segment", title, length, workdir=str(pr.get("workdir") or ""),
                                               streamer=str(pr.get("streamer") or ""))
    it["yt_text"] = {"title": title[:200], "description": ytclips.check_chapters(description[:5000], length)["description"]}
    if file.get("parts"):
        it["parts"] = file["parts"]         # 6.69.0: which clips are in it (related.py), also once the edit is exported again
    return it


def exported(path) -> str:
    """The path of a file Segments saved, "" for any other (what the window sends is never trusted)."""
    path, root = os.path.abspath(str(path or "")), os.path.abspath(locations.segments_dir())
    return path if os.path.normcase(path).startswith(os.path.normcase(root) + os.sep) and os.path.isfile(path) else ""


def clips_in(S, path: str) -> list:
    """The stream's clips that are in an exported segment, at their times in it. [] while its stream isn't open."""
    key = os.path.normcase(path)
    for e in _load():
        for f in (e.get("last_export") or {}).get("files") or []:
            if not isinstance(f, dict) or os.path.normcase(os.path.abspath(str(f.get("path") or "."))) != key:
                continue
            pr, out, at = S.projects.get(e.get("pid")) or {}, [], 0.0
            for a, b in f.get("parts") or []:
                for c in [*(pr.get("clips") or []), *(pr.get("gems") or [])]:
                    peak = float(c.get("peak", c.get("start", 0)))
                    if a <= peak <= b:
                        out.append({"peak": at + peak - a, "score": c.get("score"), "title": c.get("title"), "state": c.get("state")})
                at += b - a
            return out
    return []


# ---------------------------------------------------------------- chapters for an exported segment (6.75.0)

CHAPTER_GAP = 60.0        # seconds between two chapters, and the shortest stretch of an activity that gets one
CHAPTERS_MOST = 12


def _stream_clips(pr: dict) -> list:
    """The clips found in a video: those open in Moments, else the ones saved with it or with the recording it's the export
    of (the same times). A video opened only for its edit has none loaded."""
    clips = [*(pr.get("clips") or []), *(pr.get("gems") or [])]
    wd = str(pr.get("workdir") or "")
    for d in (wd, str(engine._meta(wd).get("cleaned_from") or "") if wd else ""):
        if clips or not d:
            break
        saved = persist.read_json(os.path.join(d, "project.json"), {})
        if isinstance(saved, dict):
            clips = [c for c in [*(saved.get("clips") or []), *(saved.get("gems") or [])] if isinstance(c, dict)]
    return clips


def _activities(pr: dict) -> list:
    """What the streamer does through the video: [(start, end, "Plays League of Legends")], over the parts Suggest segments
    found, else over Twitch's categories."""
    import segname
    meta = engine._meta(pr["workdir"]) if pr.get("workdir") else {}
    dur = vodexport._duration(pr) or math.inf
    games = sorted(({"start": _num(g.get("start")), "game": str(g.get("game") or "")} for g in meta.get("games") or []),
                   key=lambda g: g["start"])
    parts = (vodexport.load_found(pr) or {}).get("parts") or []
    if not parts:
        parts = [{"start": g["start"], "end": n["start"] if n else dur} for g, n in zip(games, [*games[1:], None])]
    games = games or ([{"start": 0.0, "game": str(meta["game"])}] if meta.get("game") else [])
    out = []
    for p in parts:
        a, b, was = _num(p.get("start")), _num(p.get("end")), str(p.get("kind") or "")
        kind, what = segname.activity("", (b - a) / 60.0, segname.chapter_at(games, a, b), bool(p.get("quiet")), was == "silent")
        if kind != "game" and was:          # what was said in it told Suggest segments more than the category does
            kind, what = was, segname.game_in(str(p.get("name") or "")) if was == "game" else ""
        if what or kind != "game":
            out.append((a, b, segname.title("", kind, what)))
    return out


def _activity_changes(spans: list, parts: list) -> list:
    """Where the activity changes in the exported video: [(time in it, name)]. A stretch under CHAPTER_GAP is passed over."""
    runs, at = [], 0.0

    def add_run(t, name, n):
        if runs and runs[-1][1] == name:
            runs[-1][2] += n
        else:
            runs.append([t, name, n])
    for a, b in parts:
        for x, y, name in spans:
            lo, hi = max(a, x), min(b, y)
            if hi > lo:
                add_run(at + lo - a, name, hi - lo)
        at += b - a
    long, runs = [r for r in runs if r[2] >= CHAPTER_GAP], []
    for r in long:
        add_run(*r)
    return [(t, name) for t, name, _ in runs[1:]]


def chapters(pr: dict, seg: dict, parts: Optional[list] = None) -> dict:
    """6.75.0: YouTube chapters for a segment as a video of its own: {"text", "why"}. Kept moments first, then where the
    activity changes, then the best moments found, CHAPTER_GAP apart and CHAPTERS_MOST at most. parts: the stretches of the
    stream its file was made from (the segment's own without them), so a cut never moves a chapter. No text when YouTube
    wouldn't take them, and why says which rule."""
    import titleemotes
    import ytclips
    parts = [(float(a), float(b)) for a, b in parts or kept(seg)]
    dur = sum(b - a for a, b in parts)
    found, at, clips = [], 0.0, _stream_clips(pr)
    for a, b in parts:
        for c in clips:
            start = _num(c.get("start"))
            name = ytclips.chapter_name(titleemotes.MARK.sub(" ", str(c.get("title") or "")))
            if name and c.get("state") != "skipped" and a <= _num(c.get("peak"), start) < b:
                found.append((c.get("state") != "kept", -_num(c.get("score")), at + max(start, a) - a, name))
        at += b - a
    found.sort()
    todo = [(t, n) for other, _, t, n in found if not other]
    todo += [(t, ytclips.chapter_name(n)) for t, n in _activity_changes(_activities(pr), parts)]
    todo += [(t, n) for other, _, t, n in found if other]
    rows: list = []
    for t, name in todo:
        # YouTube's shortest chapter, at both ends: one that starts sooner than that is the first, at 0:00
        t = 0.0 if t < ytclips.CHAPTER_MIN else t
        if t <= dur - ytclips.CHAPTER_MIN and all(abs(t - x) >= CHAPTER_GAP for x, _ in rows):
            rows.append((t, name))
    first = [r for r in rows if r[0] == 0]
    if not first:
        opens = bool(parts) and parts[0][0] < ytclips.CHAPTER_MIN
        first = [(0.0, "Stream starts" if opens else ytclips.chapter_name(undated(seg.get("name") or "")) or "Start")]
    rows = first + sorted([r for r in rows if r[0] > 0][:CHAPTERS_MOST - 1])
    why = ytclips.chapter_fault(rows, dur, "this segment")
    return {"text": "" if why else ytclips.chapter_text(rows), "why": why}


def _exported_file(e: dict, path: str) -> dict:
    """What the edit's last export kept about one of its files, {} when it isn't one of them."""
    return next((f for f in (e.get("last_export") or {}).get("files") or []
                 if isinstance(f, dict) and f.get("path") and os.path.normcase(os.path.abspath(f["path"])) == os.path.normcase(path)), {})


def file_chapters(S, eid: str, file) -> dict:
    """Segments › a YouTube box › Add chapters: chapters() for an exported file."""
    e, path = _find(eid), exported(file)
    if not path:
        raise RuntimeError("That segment's file isn't there any more. Export it again first.")
    parts = _exported_file(e, path).get("parts")
    if not parts:
        return {"text": "", "why": "Clip Radar didn't keep which part of the stream this file is. Export it again first."}
    return chapters(ensure_open(S, e), {"name": _default_title(os.path.basename(path))}, parts)


def check_description(eid: str, file, text: str) -> dict:
    """What you wrote for an exported segment, with its chapters checked against YouTube's rules (ytclips.check_chapters)."""
    import ytclips
    path = exported(file)
    return ytclips.check_chapters(text, _num(_exported_file(_find(eid), path).get("length")) if path else 0)


UPLOADED = ("published", "ready", "scheduled")     # a segment in YouTube Studio already: Upload all leaves it
_upload_all: dict = {}    # edit id -> {"files": [{path, name, state, error}], "at"}: what Upload all is doing (6.8.0)


def _default_title(name: str) -> str:
    """What a segment's YouTube box starts with: its file's name, without .mp4 and a " (2)" Clip Radar added."""
    return re.sub(r" \(\d+\)$", "", os.path.splitext(name)[0])


def upload_all(S, eid: str, body: dict) -> dict:
    """Segments › Upload all to YouTube (6.8.0, Phase 3): every exported segment of the edit, one after another, all
    on one YouTube Studio page (6.31.0; each had a tab of its own), with Settings › YouTube's choices. A segment already in YouTube Studio is
    skipped; one that fails doesn't stop the rest. body: {"items": [{file, title, description}]}, what each
    segment's YouTube box says (else its file's name and no description)."""
    import engine
    import studio_auto
    import youtube_auto
    import ytclips
    e = _find(eid)
    old = _job(S, eid, "youtube_all")
    if old and old["status"] == "running":
        return {"job": old["id"]}
    if not studio_auto.available():
        raise RuntimeError("Clip Radar needs Microsoft Edge or Google Chrome to upload for you.")
    kept = _kept_export_job(e)
    files = ((kept or {}).get("result") or {}).get("files") or []
    if not files:
        raise RuntimeError("Export the edit first: there are no exported segments to upload.")
    asked = {os.path.normcase(os.path.abspath(str(x.get("file") or ""))): x for x in body.get("items") or []
             if isinstance(x, dict)}
    states = youtube_states()
    rows = []
    for f in files:
        path = os.path.abspath(f["path"])
        mine = asked.get(os.path.normcase(path)) or {}
        done = (states.get(path) or {}).get("auto") in UPLOADED or ytclips.may_be_out(states.get(path) or {})
        rows.append({"path": path, "name": f.get("name") or os.path.basename(path),
                     "title": str(mine.get("title") or "").strip() or _default_title(f.get("name") or os.path.basename(path)),
                     "description": str(mine.get("description") or ""),
                     "state": "skipped" if done else "waiting", "error": ""})
    if not any(r["state"] == "waiting" for r in rows):
        raise RuntimeError("Every exported segment of this edit is in YouTube Studio already.")
    state = {"files": rows, "at": time.time()}

    def go(job):
        _upload_all[eid] = state
        check = S.job_check(job)
        todo = [r for r in rows if r["state"] == "waiting"]
        first = len(todo)
        for k, row in enumerate(todo):              # grows: see "again" below
            try:
                check()
            except engine.Cancelled:
                for r in todo[k:]:
                    r.update(state="failed", error="Upload all was stopped before this one.")
                raise
            row["state"] = "uploading"
            S.job_step(job)(f"Uploading {row['name']} ({min(k + 1, first)} of {first})")
            it: dict = {}
            try:
                it = _segment_item(S, e, row["path"], row["title"], row["description"])
                r = ytclips.upload_now(S, job, it, ytclips.prepare_upload(S, it, job), quiet=True)
                row["state"] = "published" if r.get("published") else "ready"
                row.update(left=str(r.get("left") or ""), thumbnail=str(r.get("thumbnail") or ""), error="", took=r.get("took") or 0)
            except engine.Cancelled:
                row.update(state="failed", error="Stopped while uploading.")
                for r in todo[k + 1:]:
                    r.update(state="failed", error="Upload all was stopped before this one.")
                raise
            except Exception as ex:          # noqa: BLE001  one failure doesn't stop the rest
                row.update(state="failed", error=str(ex)[:300] or type(ex).__name__)
                at = (it.get("yt") or {}).get("step")
                if at == "limit":
                    for r in todo[k + 1:]:
                        r.update(state="failed", error=row["error"])
                    break
                # 6.31.0: again, once, after the others, when it stopped before YouTube was given the file
                if at in ("browser", "file box") and k < first:
                    todo.append(row)
        sent = True
        # (one left as a draft is being sent too, and is lost the same way: 6.41.0)
        if any(r["state"] in ("published", "ready") for r in todo):
            try:
                sent = youtube_auto.wait_sent(ytclips.UPLOAD_URL, S.job_step(job), check)
            except engine.Cancelled:
                sent = False                    # they're published: Studio goes on sending them in its window
        n = {s_: sum(1 for r in rows if r["state"] == s_) for s_ in ("ready", "published", "failed", "skipped")}
        return dict(n, files=len(rows), sent=sent)

    _upload_all[eid] = state
    return {"job": _start(S, eid, "youtube_all", "segupload", go)["id"]}


def youtube_states() -> dict:
    """What was done on YouTube with each exported segment file: {path: {"at", "url", "auto", "error", "left"}}.
    6.6.6: after a restart (_yt is only in memory) what Results keeps for each segment upload is shown again."""
    out = {}
    try:
        import performance
        for it in performance.external_items():
            if it.get("result_kind") == "segment" and it.get("path") and it.get("yt"):
                out[os.path.abspath(it["path"])] = it["yt"]
    except Exception:       # noqa: BLE001  Results unreadable: what this run did is still shown
        pass
    out.update({p: it["yt"] for p, it in _yt.items() if it.get("yt")})
    return out


def _keep_export(eid: str, result: dict) -> None:
    """6.6.6: an edit's last export, kept with the edit. The screen showed it from the export job alone, which is let go
    of an hour after it ends (and at a restart), so exported segments disappeared from an open Segments screen."""
    e = next((x for x in _load() if x["id"] == eid), None)
    if e is None or not isinstance(result, dict):
        return
    keep = ("path", "name", "srt", "folder", "files", "mode", "copied", "length", "parts", "took")
    e["last_export"] = dict({k: result.get(k) for k in keep if k in result}, at=time.time())
    _save()


def _found_export(e: dict) -> Optional[dict]:
    """6.6.6: an edit exported before its last export was kept. Its segments are in the folder Export each puts them
    in, named after each segment (before 6.6.6 a two-digit year's slashes were left out of the name). 6.7.2: named with
    the stream's date when the edit asks for it, or as written before ({date} not filled in yet, or the switch off)."""
    date, add = _date_of(e), bool(e.get("add_date"))
    try:
        base_dir = os.path.join(locations.segments_dir(), stream_folder(e))
        outdir = next((d for d in dict.fromkeys((os.path.join(base_dir, edit_folder(e, date)),
                                                 os.path.join(base_dir, exports.safe(e.get("name") or "Segments"))))
                       if os.path.isdir(d)), None)
        if outdir is None:
            return None
        files = []
        for k, s in enumerate(e.get("segments") or []):
            name = s.get("name") or f"Segment {k + 1}"
            names = (exports.safe(dated(name, date, add)), exports.safe(dated(name, date)), exports.safe(name),
                     exports.safe(name).replace("\u2215", ""))
            for base in dict.fromkeys(names):
                path = os.path.join(outdir, base + ".mp4")
                if os.path.isfile(path):
                    files.append({"path": path, "name": base + ".mp4", "length": round(seg_len(s), 1)})
                    break
    except (OSError, TypeError, ValueError):
        return None
    if not files:
        return None
    return {"path": files[0]["path"], "name": files[0]["name"], "folder": outdir, "files": files, "mode": "each",
            "length": round(sum(f["length"] for f in files), 1), "found": True}


def _kept_export_job(e: dict) -> Optional[dict]:
    """The kept last export (_keep_export), shaped as a finished job for the screen, with only the files still there.
    None when there's none or every file has gone."""
    r = e.get("last_export")
    if not isinstance(r, dict):
        r = _found_export(e)
    if not isinstance(r, dict):
        return None
    files = [f for f in (r.get("files") or [{"path": r.get("path"), "name": r.get("name"), "length": r.get("length")}])
             if isinstance(f, dict) and f.get("path") and os.path.isfile(f["path"])]
    if not files:
        return None
    result = dict(r, files=files, path=files[0]["path"], name=files[0].get("name", ""))
    return {"id": "", "kind": "segexport", "status": "done", "step": "", "progress": 1, "log": [], "result": result,
            "error": None, "started": r.get("at"), "warning": "", "stalled": False, "kept": True}


def start_export(S, eid: str, body: dict) -> dict:
    _find(eid)
    def go(job):
        r = run_export(S, job, eid, body)
        try:
            _keep_export(eid, r)
        except OSError:
            pass                            # kept only in the job then, as before
        return r
    return _start(S, eid, "export", "segexport", go)


def view(S) -> dict:
    """The Segments screen: every edit, newest first, with the jobs running or last run on it."""
    out = []
    for e in sorted(_load(), key=lambda x: -float(x.get("updated") or x.get("created") or 0)):
        pr = S.projects.get(e["pid"])
        job = lambda key: vodexport._job_view(S, _job(S, e["id"], key))     # noqa: E731
        date = _date_of(e, pr if vodexport.usable(pr) else None)
        export_job = job("export")
        if not export_job or export_job.get("status") == "done":
            export_job = _kept_export_job(e)
        up = _upload_all.get(e["id"])
        out.append(dict({k: v for k, v in e.items() if k != "last_export"}, length=round(edit_len(e), 1),
                        date=date, add_date=bool(e.get("add_date")),
                        open=vodexport.usable(pr), exists=os.path.isfile(e.get("video") or ""),
                        export_job=export_job, hear_job=job("hear"), upload_job=job("youtube_all"),
                        upload_all=[{**{k: r.get(k, "") for k in ("path", "name", "state", "error", "left", "thumbnail")}, "took": r.get("took") or 0}
                                    for r in up["files"]] if up else []))
    # 5.45.0: the YouTube watermark goes on these exports, so their picture is made again, even at Original
    return {"edits": out, "youtube": youtube_states(), "watermark": bool(exports.long_watermark())}
