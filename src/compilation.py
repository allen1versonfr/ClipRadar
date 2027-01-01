"""
Compilations (6.15.0, F10 of docs/plans/clip-intelligence-future.md): the clips you picked, one after another
in one video. "Best of December", every time he rages, a running joke from its first stream to its last.

A horizontal one is made of the clips' horizontal backups, as they were streamed (6.38.0); a vertical one of finished renders,
with the captions, layout and title they already have. Each clip is then listened to and checked afresh for words to mute or
bleep (_bad_words). Each is brought to
the same size, frame rate and sound first (a clip of another shape is fitted inside, with bars), then they're joined
without encoding a second time. The result goes in VODs > Compilations and is its own file: the clips aren't touched.

6.24.0: they have their own screen. clips() is what can go in one, made() what's been made. What went into each is kept in
compilations.json in the data folder; one made before that is listed too, with its length read from the file.

6.61.0: YouTube chapters in its description (chapters(), from where each clip really starts), a warning for a clip that's in
twice or was in an earlier one (_used, plan's "twice"), and Best of last month (last_month()).
"""

from __future__ import annotations

import calendar
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time

import analysis
import engine
import exports
import gamehold
import hashtags
import history
import locations
import paths
import performance
import persist
import widebackup
import thumbnail
import ytclips

MIN_CLIPS = 2                               # and no most: 60 until 6.34.0
SHAPES = {"vertical": (1080, 1920), "horizontal": (1920, 1080)}
ORDERS = ("oldest", "newest", "best", "picked")          # picked: the order they're given in
FPS = 60
PAGE = 60
_IDS = "(SELECT value FROM json_each(?))"      # any number of ids as one value: SQLite takes 32,766 at most one by one
_making = threading.Lock()
_job = [""]                                 # the one being made: the screen finds it again when you come back to it
_notes_lock = threading.Lock()
LET_GO = 5.0                                # seconds Delete waits for whatever has the file open
_pics = threading.BoundedSemaphore(2)       # a wall of clips asks for all its pictures at once; FFmpeg makes two at a time


def _links(c, ids) -> dict:
    """{moment id: the ids of the same moment found another way (live and in the VOD)}, both ways round."""
    links: dict = {}
    some = json.dumps(list(ids))
    for a, b in c.execute(f"SELECT a, b FROM moment_links WHERE a IN {_IDS} OR b IN {_IDS}", (some, some)):
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)
    return links


def _used(c) -> dict:
    """{moment id: the compilations it's in already, newest first}, by what's noted of each. One with no note can't say."""
    of: dict = {}
    for name, n in reversed(_notes().items()):
        for m in n.get("moments") or []:
            of.setdefault(m, []).append(os.path.splitext(name.split("|")[0])[0])
    out = {m: list(x) for m, x in of.items()}
    for m, same in _links(c, of).items():
        for x in same:
            out.setdefault(m, []).extend(n for n in of.get(x, []) if n not in out.get(m, []))
    return out


def _files(c, ids: list, shape: str = "") -> dict:
    """{moment id: (path, length, how, render id)}: its newest render still on the disk, on its own or a linked moment (live
    and VOD), or its horizontal backup when no render is. For a horizontal video how is "wide" (its backup: the clip as it was
    streamed), "remake" (one can be made from the stream, still on this PC), "edited" (a wide render, with the clip's edits in
    it) or "blur" (the clip goes in as it is, on a blurred background), the first there is (6.38.0: backups before renders);
    path is what there is now. For a vertical one a vertical render goes before a wide one."""
    links = _links(c, ids)
    want = sorted(set(ids) | {x for m in ids for x in links.get(m, ())})
    by: dict = {}
    for r in c.execute(f"""SELECT v.moment_id, v.path, v.start, v."end", v.version_id, v.platform, v.opts, v.learn_key, v.title,
                           s.workdir, s.source FROM versions v JOIN moments m ON m.moment_id = v.moment_id LEFT JOIN streams s ON
                           s.stream_id = m.stream_id WHERE v.moment_id IN {_IDS} AND v.path <> '' ORDER BY v.rendered_at DESC""",
                       (json.dumps(want),)):
        by.setdefault(r[0], []).append(r)
    backups, clean, seen, out = widebackup.files(), widebackup.files(clean=True), {}, {}
    for m in ids:
        rows = [r for x in [m, *sorted(links.get(m, ()))] for r in by.get(x, [])]
        there = [r for r in rows if os.path.isfile(r[1])]
        kept = [r for r in rows if r[4] in backups]
        if not there and not kept:
            continue
        got = lambda r, how, path="": (path or r[1], _length(r[2], r[3]), how, r[4])        # noqa: E731
        flat = next((r for r in there if not _wide(r)), None)
        if shape == "horizontal":
            r = next((r for r in rows if r[4] in clean), None)
            if r:
                out[m] = got(r, "wide", clean[r[4]])
                continue
            r = next((r for r in rows if r in kept or (r in there and _wide(r))), None)
            old = got(r, "edited", "" if r in there and _wide(r) else backups[r[4]]) if r else got(there[0], "blur")
            r = next((r for r in rows if widebackup.source(r[4], r[2], r[3], r[6], r[7], r[9] or "", r[10] or "", r[8], seen)), None)
            out[m] = (old[0], _length(r[2], r[3]), "remake", r[4]) if r else old
        elif shape == "vertical" and flat:
            out[m] = got(flat, "")
        else:
            out[m] = got(there[0], "") if there else got(kept[0], "", backups[kept[0][4]])
    return out


def _wide(r) -> bool:
    return r[5] == "youtube" or '"aspect": "16:9"' in (r[6] or "")


def _source(vid: str) -> dict | None:
    """What a wide copy of a render is made from (widebackup.source)."""
    c = history._conn()
    if c is None:
        return None
    try:
        r = c.execute("""SELECT v.start, v."end", v.opts, v.learn_key, s.workdir, s.source, v.title FROM versions v JOIN moments m ON
                         m.moment_id = v.moment_id LEFT JOIN streams s ON s.stream_id = m.stream_id WHERE v.version_id = ?""", (vid,)).fetchone()
    finally:
        c.close()
    return widebackup.source(vid, r[0], r[1], r[2], r[3], r[4] or "", r[5] or "", r[6]) if r else None


def _length(a, b) -> float:
    return round(b - a, 1) if a is not None and b is not None and b > a else 0.0


def plan(ids, order: str = "oldest", shape: str = "") -> dict:
    """What a compilation of these moments would hold: {"clips": [{"moment_id", "title", "path", "length", "how", "render"}] in order
    (how: see _files), "missing": [titles with no render on this PC], "missing_ids", "twice": [{"moment_id", "title", "with": the
    title of the earlier one}] for a clip that's in more than once: asked for twice (it goes in once), or the same moment
    found live and in the VOD (both go in)}. Each clip has "used", the compilations it's in already."""
    try:
        asked = [int(x) for x in ids or []]
        ids = list(dict.fromkeys(asked))
    except (TypeError, ValueError):
        raise ValueError("That request isn't complete.")
    if order not in ORDERS:
        raise ValueError("Pick an order: yours, oldest first, newest first or best first.")
    c = history._conn()
    if c is None:
        raise ValueError("Clip Radar's history is off, so it can't tell which clips these are.")
    try:
        rows = {r[0]: r for r in c.execute(
            f"""SELECT m.moment_id, m.title, coalesce(s.started_at, m.first_seen), m.start, m.quality FROM moments m LEFT JOIN
                streams s ON s.stream_id = m.stream_id WHERE m.moment_id IN {_IDS}""", (json.dumps(ids),))} if ids else {}
        files = _files(c, ids, shape) if ids else {}
        links, used = (_links(c, ids), _used(c)) if ids else ({}, {})
    finally:
        c.close()
    got = [rows[i] for i in ids if i in rows]
    if order == "picked":
        pass
    elif order == "best":
        got.sort(key=lambda r: -(r[4] or 0))
    else:
        got.sort(key=lambda r: (r[2] or 0, r[3] or 0), reverse=order == "newest")
    called = lambda i: rows[i][1] or "Untitled moment"       # noqa: E731
    twice = [{"moment_id": i, "title": called(i), "with": called(i)} for i in ids if i in files and asked.count(i) > 1] if len(asked) > len(ids) else []
    seen: set = set()
    for r in got:
        if r[0] in files:
            first = next((x for x in links.get(r[0], ()) if x in seen), None)
            if first is not None:
                twice.append({"moment_id": r[0], "title": called(r[0]), "with": called(first)})
            seen.add(r[0])
    return {"clips": [{"moment_id": r[0], "title": r[1] or "Untitled moment", "path": files[r[0]][0], "length": files[r[0]][1],
                       "how": files[r[0]][2], "render": files[r[0]][3], "used": used.get(r[0], [])}
                      for r in got if r[0] in files],
            "twice": twice,
            "missing": [r[1] or "Untitled moment" for r in got if r[0] not in files],
            "missing_ids": [r[0] for r in got if r[0] not in files]}


def rendering(ids: list, queue: list) -> list:
    """6.76.0: which of these moments have no render yet because theirs is waiting or being made."""
    keys = {it.get("learn_key") for it in list(queue) if it["status"] in ("queued", "rendering")} - {None}
    c = history._conn() if ids and keys else None
    if c is None:
        return []
    try:
        got = c.execute(f"SELECT moment_id, alias FROM moment_aliases WHERE moment_id IN ({','.join('?' * len(ids))})", ids).fetchall()
    finally:
        c.close()
    return sorted({m for m, a in got if a[2:] in keys and a.startswith("k:")})


def pick_shape(ids, order: str = "oldest") -> str:
    """Auto (6.38.0): horizontal when most of the clips can be shown as they were streamed, "" (the shape most have) if not."""
    hows = [x["how"] for x in plan(ids, order, "horizontal")["clips"]]
    return "horizontal" if hows and 2 * sum(h in ("wide", "remake") for h in hows) >= len(hows) else ""


def clips(q: str = "", streamer: str = "", days: int = 0, sort: str = "newest", offset: int = 0, limit: int = PAGE,
          least: int = 0, month: str = "") -> dict:
    """The clips that can go in a compilation, those whose rendered file is on this PC: {"clips": [{"moment_id", "title",
    "streamer", "score", "when", "length", "used"}], "total", "streamers": [{"name", "clips"}], "any": whether there are any without
    the filters, "ledger"}. q is History's search; days: rendered in the last so many days, 0 for any time.
    least: only those scored at least this, 0 for any, with no score too (6.34.0). limit: 0 for all of them.
    month: "2026-12" for clips of streams that month, by this PC's clock (when the clip was rendered, where the stream's date
    isn't known); "months" is the ones there are for the other filters, newest first: [{"month", "clips"}]."""
    if month and not re.fullmatch(r"\d{4}-\d\d", month):
        raise ValueError("That month isn't one.")
    out = {"clips": [], "total": 0, "streamers": [], "months": [], "any": False, "ledger": history._mode()}
    c = history._conn()
    if c is None:
        return out
    found = None
    try:
        if q.strip():
            terms = history._fts(q.strip())
            found = {r[0] for r in c.execute("SELECT rowid FROM moments_fts WHERE moments_fts MATCH ?", (terms,))} if terms else set()
        rows = c.execute(f"""SELECT v.moment_id, v.path, v.start, v."end", v.rendered_at, m.title, {history._WHO}, m.quality,
                             s.started_at, v.version_id
                             FROM versions v JOIN moments m ON m.moment_id = v.moment_id LEFT JOIN streams s ON
                             s.stream_id = m.stream_id WHERE v.path <> '' ORDER BY v.rendered_at DESC""").fetchall()
        used = _used(c)
    except sqlite3.OperationalError:            # a ledger from before moments had a score
        return out
    finally:
        c.close()
    got: dict = {}
    backups = widebackup.files()                # 6.35.0: a clip deleted since can go in from its backup
    of: dict = {}                               # {moment: the month of its stream}
    for mid, path, a, b, at, title, who, score, began, vid in rows:
        if mid not in got and (vid in backups or os.path.isfile(path)):
            got[mid] = {"moment_id": mid, "title": title or "Untitled moment", "streamer": who or "", "when": at,
                        "score": round(score) if score is not None else None, "length": _length(a, b), "used": used.get(mid, [])}
            of[mid] = time.strftime("%Y-%m", time.localtime(began or at))
    since = time.time() - days * 86400 if days > 0 else 0
    fit = [x for x in got.values() if x["when"] >= since and (found is None or x["moment_id"] in found)
           and (least <= 0 or (x["score"] or 0) >= least)]
    months: dict = {}
    for x in fit:
        if not streamer or x["streamer"] == streamer:
            months[of[x["moment_id"]]] = months.get(of[x["moment_id"]], 0) + 1
    if month:
        fit = [x for x in fit if of[x["moment_id"]] == month]
    names: dict = {}
    for x in fit:
        if x["streamer"]:
            names[x["streamer"]] = names.get(x["streamer"], 0) + 1
    if streamer:
        fit = [x for x in fit if x["streamer"] == streamer]
    if sort == "best":
        fit.sort(key=lambda x: (-(x["score"] or 0), -x["when"]))
    offset = max(0, offset)
    out.update(clips=fit[offset:offset + limit] if limit > 0 else fit[offset:], total=len(fit), any=bool(got),
               months=[{"month": m, "clips": k} for m, k in sorted(months.items(), reverse=True)],
               streamers=[{"name": n, "clips": k} for n, k in sorted(names.items(), key=lambda x: (-x[1], x[0]))])
    return out


BEST = 10                                   # as Add the best 10


def last_month(streamer: str, now: float | None = None) -> dict:
    """Best of last month: {"month", "name", "moments"}, the best 10 of that streamer's clips from last month's streams, best
    first. The same clips you'd get by picking the streamer and the month and pressing Add the best 10."""
    if not streamer:
        raise ValueError("Pick a streamer first.")
    t = time.localtime(now)
    y, m = (t.tm_year, t.tm_mon - 1) if t.tm_mon > 1 else (t.tm_year - 1, 12)
    when = f"{calendar.month_name[m]} {y}"
    got = clips(streamer=streamer, month=f"{y}-{m:02d}", sort="best", limit=BEST)["clips"]
    if not got:
        raise ValueError(f"No clips of {streamer} from {when} are on this PC.")
    return {"month": f"{y}-{m:02d}", "name": f"Best of {streamer}, {when}"[:80], "moments": [x["moment_id"] for x in got]}


def clip_path(moment_id, shape: str = "") -> str:
    """The rendered file of one clip, "" when it isn't on this PC. shape: the one a video of that shape would use."""
    try:
        got = plan([moment_id], shape=shape)["clips"]
    except ValueError:
        return ""
    return got[0]["path"] if got else ""


# ---------------------------------------------------------------- the ones made

def _notes_file() -> str:
    return os.path.join(str(paths.DATA_DIR), "compilations.json")


def _notes() -> dict:
    d = persist.read_json(_notes_file())
    return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}


def _note(name: str, what: dict | None):
    with _notes_lock:
        d = _notes()
        if what is None:
            d.pop(name, None)
        else:
            d[name] = what
        persist.write_json(_notes_file(), d)


# ---------------------------------------------------------------- the reminder (6.77.0)

EVERY = ("week", "month")


def _reminder_file() -> str:
    return os.path.join(str(paths.DATA_DIR), "compilation_reminder.json")


def _kept_reminder(**change) -> dict:
    """{"every": "week", "month" or "" for never, "day": 0 (Monday) to 6, or 1 to 28 with 0 for the month's last day, "set": when it was
    picked, "last": when the newest compilation was started, "skipped": Not this time}, with change saved in it."""
    with _notes_lock:
        d = persist.read_json(_reminder_file())
        d = {"every": "", "day": 0, "set": 0, "last": 0, "skipped": 0, **(d if isinstance(d, dict) else {})}
        if change:
            d.update(change)
            persist.write_json(_reminder_file(), d)
    return d


def _dates(every: str, day: int, now: float) -> tuple:
    """The newest of the reminder's days that has begun, and the one after it: midnights by this PC's clock."""
    t = time.localtime(now)
    at = lambda y, m, d: time.mktime((y, m, d, 0, 0, 0, 0, 0, -1))      # noqa: E731  a day or month past the end rolls over
    if every == "week":
        d = t.tm_mday - (t.tm_wday - day) % 7
        return at(t.tm_year, t.tm_mon, d), at(t.tm_year, t.tm_mon, d + 7)
    of = lambda m: at(t.tm_year, m, day) if day else at(t.tm_year, m + 1, 0)      # noqa: E731
    return (of(t.tm_mon), of(t.tm_mon + 1)) if of(t.tm_mon) <= now else (of(t.tm_mon - 1), of(t.tm_mon))


def due(now: float | None = None) -> str:
    """"week" or "month" while that compilation is due, for the bar at the bottom: from its day until one is made or it's skipped."""
    d = _kept_reminder()
    if d["every"] not in EVERY:
        return ""
    return d["every"] if _dates(d["every"], d["day"], now or time.time())[0] > max(d["set"], d["last"], d["skipped"]) else ""


def reminder(now: float | None = None) -> dict:
    """{"every", "day", "next": its next day, "due": the day it became due or 0, "last", "moments": while it's due, the clips
    rendered since the last compilation (or in the last week or month, before there is one) that aren't in one yet}."""
    now = now or time.time()
    d = _kept_reminder()
    out = {"every": d["every"], "day": d["day"], "last": d["last"], "next": 0, "due": 0, "moments": []}
    if d["every"] not in EVERY:
        return out
    began, out["next"] = _dates(d["every"], d["day"], now)
    if due(now):
        since = d["last"] or began - (7 if d["every"] == "week" else 31) * 86400
        out.update(due=began, moments=[x["moment_id"] for x in clips(limit=0)["clips"] if x["when"] > since and not x["used"]])
    return out


def set_reminder(body: dict, now: float | None = None) -> dict:
    """POST /api/compilation/reminder: {"every", "day"}, or {"skip": true} for Not this time."""
    now = now or time.time()
    if body.get("skip") is True:
        _kept_reminder(skipped=now)
        return reminder(now)
    every, day = body.get("every"), body.get("day")
    if every not in ("", *EVERY) or type(day) is not int or not 0 <= day <= (6 if every == "week" else 28):
        raise ValueError("Pick every week or every month, and a day.")
    last = _kept_reminder()["last"] or max((x["at"] for x in made()), default=0)
    _kept_reminder(every=every, day=day, set=now, last=last)
    return reminder(now)


def made_path(name: str) -> str:
    """The file of a compilation by its name, "" when there's none: only what's in the folder itself."""
    if not name or name != os.path.basename(name) or "\\" in name or not name.lower().endswith(".mp4"):
        return ""
    p = os.path.join(locations.folder("compilations"), name)
    return p if os.path.isfile(p) else ""


def chapters(n: dict) -> dict:
    """6.61.0: YouTube chapters for a compilation, from its note: {"text", "why"}, one a clip. No text when they'd break one of
    YouTube's rules, and why says which."""
    parts = n.get("parts") or []
    if not parts:
        return {"text": "", "why": "Clip Radar didn't keep where each clip starts in this one."}
    rows = [(a, ytclips.chapter_name(t) or f"Clip {i}") for i, (a, _len, t) in enumerate(parts, 1)]
    why = ytclips.chapter_fault(rows, n.get("duration") or 0)
    return {"text": "" if why else ytclips.chapter_text(rows), "why": why}


def made() -> list:
    """The compilations on this PC, newest first: [{"name", "bytes", "at", "duration", "shape", "clips", "moments", "chapters", "best"}]. clips is 0
    and moments empty for one Clip Radar has no note of (made before 6.24.0, or put there by you)."""
    folder = locations.folder("compilations")
    notes, out = _notes(), []
    try:
        names = [e for e in os.scandir(folder) if e.name.lower().endswith(".mp4") and e.is_file()]
    except OSError:
        return []
    for e in names:
        try:
            st = e.stat()
        except OSError:
            continue
        n = notes.get(e.name)
        if not n or n.get("bytes") != st.st_size:
            try:
                i = engine.probe(e.path)
                n = {"bytes": st.st_size, "duration": round(float(i["duration"]), 1), "shape": _shape([i])}
                _note(e.name, n)
            except Exception:       # noqa: BLE001  not a video, or still being copied there: listed, and asked again next time
                n = {}
        out.append({"name": e.name, "bytes": st.st_size, "at": st.st_mtime, "duration": n.get("duration") or 0,
                    "shape": n.get("shape") or "", "clips": n.get("clips") or 0, "moments": n.get("moments") or [], "chapters": chapters(n),
                    "best": bool(n.get("best"))})
    return sorted(out, key=lambda x: -x["at"])


# ---------------------------------------------------------------- uploading one (6.37.0)

def clips_in(name: str) -> list:
    """The clips in a compilation, at the middle of each, for its thumbnail (6.40.0). [] for one made before that."""
    return [{"peak": a + n / 2, "score": 0, "title": t} for a, n, t in _notes().get(name, {}).get("parts") or []]


def _post_id(p: str) -> str:
    """The same for one file for good; another made later under a deleted one's name isn't taken for it."""
    return performance.external_id(p, "compilation", f"|{int(os.path.getmtime(p))}")


def _going(S, it: dict, key: str) -> bool:
    j = S.jobs.get((it.get(key) or {}).get("job"))
    return bool(j and j["status"] == "running")


def _streamers(lists: list) -> list:
    """For each list of moments, the streamer they're all of, or ""."""
    c = history._conn()
    if c is None:
        return ["" for _ in lists]
    try:
        who = dict(c.execute(f"SELECT moment_id, streamer FROM moments WHERE moment_id IN {_IDS}", (json.dumps([m for x in lists for m in x]),)))
    finally:
        c.close()
    out = []
    for x in lists:
        names = {who.get(m) or "" for m in x}
        out.append(names.pop() if len(names) == 1 else "")
    return out


def _texts(name: str, shape: str, streamer: str, chapters: str = "") -> dict:
    """What it's posted with until you change it: its name, your hashtags, and Settings › YouTube's templates, with its
    chapters under them (all of them or none: too many for YouTube's description would be cut off)."""
    title = os.path.splitext(name)[0]
    tags = " ".join(hashtags.post_tags([], streamer, "tiktok"))
    it = {"title": title, "post": f"{title}\n\n{tags}".strip(), "platform": "youtube" if shape == "horizontal" else "tiktok",
          "name_fields": {"streamer": streamer}}
    yt = ytclips.texts(it)
    # it's of many streams, so there's no one link to put after this
    yt["description"] = re.sub(r"^(From .+'s) stream:[ \t]*$", r"\1 streams", yt["description"], flags=re.M)
    whole = f"{yt['description']}\n\n{chapters}".strip()
    if chapters and len(whole) <= ytclips.DESC_MAX:
        yt["description"] = whole
    return dict(it, yt_texts=yt)


def _upload(S, m: dict, streamer: str, kept: dict) -> dict:
    """What the upload buttons need, as Exports gives them for a clip: its texts, and what was done with it."""
    iid = _post_id(made_path(m["name"]))
    it, new = kept.get(iid) or {}, _texts(m["name"], m["shape"], streamer, m["chapters"]["text"])
    ch = m["chapters"]
    if ch["text"] and ch["text"] not in new["yt_texts"]["description"]:
        ch.update(text="", why=f"There are too many to fit in the {ytclips.DESC_MAX:,} characters YouTube takes.")
    yt = it.get("yt")
    if yt and yt.get("auto") == "working" and not _going(S, it, "yt"):
        yt = dict(yt, auto="failed", error="Clip Radar was closed before the upload finished. Upload it again, or finish it in YouTube Studio.")
    return {"id": iid, "status": "done", "title": new["title"], "platform": new["platform"], "post": it.get("post") or new["post"],
            "yt_texts": it.get("yt_text") or new["yt_texts"], "yt": yt, "handoff": it.get("handoff")}


def post_item(S, iid: str) -> dict | None:
    """The item an upload button's id stands for, kept with Results' other uploads that aren't in Exports."""
    for m in made():
        p = made_path(m["name"])
        if p and _post_id(p) == iid:
            who = _streamers([m["moments"]])[0]
            new = _texts(m["name"], m["shape"], who, m["chapters"]["text"])
            old = next((x for x in performance.external_items() if x["id"] == iid), {})
            it = performance.external_item(p, "compilation", (old.get("yt_text") or {}).get("title") or new["title"], m["duration"], streamer=who,
                                           sig=f"|{int(os.path.getmtime(p))}")
            it.setdefault("post", new["post"])
            it["platform"] = new["platform"]
            it["moments"] = m["moments"]        # 6.69.0: which clips are in it (related.py), also once it's deleted
            return it
    return None


def check_description(name: str, text: str) -> dict:
    """What you wrote for YouTube, with its chapters checked against the video as it is (ytclips.check_chapters). As it is when
    the compilation was deleted meanwhile."""
    p = made_path(name)
    if not p:
        return {"description": text, "count": 0, "why": ""}
    return ytclips.check_chapters(text, _notes().get(name, {}).get("duration") or float(engine.probe(p)["duration"]))


def delete(name: str, S=None):
    """Deletes one compilation. The clips it was made from are kept."""
    p = made_path(name)
    if not p:
        raise ValueError("That compilation isn't there any more.")
    it: dict = {}
    if S:
        it = next((x for x in performance.external_items() if x["id"] == _post_id(p)), {})
        if _going(S, it, "yt") or _going(S, it, "handoff"):
            raise ValueError("It's being uploaded. Wait for that to finish, or cancel it first.")
    tid = thumbnail._tid(p)
    # 6.44.2: Clip Radar's own FFmpeg may be reading it (its cover is made when Made first shows it), for a second or so
    end = time.monotonic() + LET_GO
    while True:
        try:
            os.remove(p)
            break
        except FileNotFoundError:           # gone meanwhile: what was asked for
            break
        except OSError:
            if time.monotonic() < end:
                time.sleep(0.1)
                continue
            raise ValueError("Windows wouldn't delete it: another program has it open. Close it there and try again.")
    thumbnail.drop(tid)
    had = _notes().get(name, {}).get("moments")
    _note(name, None)
    # one that went up is remembered: its clips were in it all the same. "|" can't be in a file's name
    if had and any(it.get(k) and it[k].get("auto") != "failed" for k in ("yt", "handoff")):
        _note(f"{name}|{time.time():.0f}", {"moments": had})


def pic(src: str) -> str:
    """A small picture of a video, made once and again when the file changes."""
    key = hashlib.sha1(os.path.normcase(os.path.abspath(src)).encode()).hexdigest()[:20]
    out = os.path.join(str(paths.DATA_DIR), "compilation_thumbs", f"{key}.jpg")
    fresh = lambda: os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src)      # noqa: E731
    if not fresh():
        with _pics:
            if not fresh():
                os.makedirs(os.path.dirname(out), exist_ok=True)
                try:
                    analysis.make_thumb(src, 1.0, out, width=320)
                except Exception:       # noqa: BLE001  shorter than that: its first frame
                    analysis.make_thumb(src, 0, out, width=320)
    return out


def state(S) -> dict:
    """GET /api/compilation: the ones made, and the job making one now."""
    j = S.jobs.get(_job[0]) if _job[0] else None
    all_ = made()
    kept = {x["id"]: x for x in performance.external_items()}
    for m, who in zip(all_, _streamers([m["moments"] for m in all_])):
        try:
            m["upload"] = _upload(S, m, who, kept)
        except OSError:                 # deleted just now
            pass
    return {"made": all_, "job": _job[0] if j and j["status"] == "running" else "", "reminder": reminder()}


def _shape(infos: list) -> str:
    """The shape most of the clips have."""
    tall = sum(1 for i in infos if i["height"] >= i["width"])
    return "vertical" if tall * 2 >= len(infos) else "horizontal"


CENSOR = ("mute", "bleep", "off")


def censor_default() -> str:
    """What's picked for a new compilation: Settings › Content check's way of censoring, or muting when it's off there."""
    import safety
    mode = safety.load_config().get("censor")
    return mode if mode in ("mute", "bleep") else "mute"


def _bad_words(path: str, title: str, length: float, mode: str, model: str, lang: str, check, waiting) -> list:
    """6.38.0: [(start, end, mode)] to censor in one clip of the compilation. Listened to and checked afresh, by Settings ›
    Content check's words and categories: what was muted or let through in the clip itself doesn't count. Raises when it can't be
    listened to: the compilation isn't made rather than made uncensored."""
    import safety
    import whisper
    if mode == "off":
        return []
    cfg = dict(safety.load_config(), enabled=True, censor=mode, sensitivity="all")
    try:
        if not whisper.whisper_available():
            raise RuntimeError("the speech model is unavailable")
        audio = whisper.extract_audio(path, 0.0, length)
        if audio is None:
            raise RuntimeError("its sound couldn't be read")
        words = [] if audio.size < 1600 else whisper.transcribe(audio, model, lang, lambda m: None, check=check,
                                                                who="a compilation", waiting=waiting)
    except engine.Cancelled:
        raise
    except Exception as e:
        raise RuntimeError(f"Couldn't listen for words to censor in \"{title}\" ({str(e)[:160]}), so the "
                           "compilation wasn't made. Try again, or set Censoring to Leave in.") from e
    _words, spans, _mode = safety.censored(words, safety.scan(words, "", "", cfg), cfg)
    return safety.voiced([(a, min(b, length), mode) for a, b in spans], cfg)


def _one(src: str, info: dict, out: str, size: tuple, check, spans: list | None = None, level: bool = False):
    """One clip at the compilation's size, frame rate and sound (silence where it has none), the same length for both. In a
    horizontal video, a clip that's taller goes on a blurred copy of itself (6.35.0; bars before), as Layout › Blur-fit does.
    spans: [(start, end, mode)] to mute, bleep or take only the voice out of. level: its sound at the usual volume (a backup has its stream's own, and a
    quiet stream's would be lost next to the others)."""
    w, h = size
    fit = f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=bicubic"
    if w > h and info["width"] * h < info["height"] * w * 0.98:
        bw, bh = w // 4, h // 4
        vf = (f"[0:v:0]split[a][b];[a]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur=12:2,eq=brightness=-0.12,"
              f"scale={w}:{h},setsar=1[bg];[b]{fit},setsar=1[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={FPS},format=yuv420p[v]")
    else:
        vf = f"[0:v:0]{fit},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS},format=yuv420p[v]"
    dur = max(0.1, float(info["duration"]))
    af = ("loudnorm=I=-14:TP=-1.5:LRA=11," if level else "") + "aresample=48000:async=1:first_pts=0,apad"
    cmds, voiced, extra, ain = f"{out}.cmd", f"{out}.voice.flac", [], "0:a:0"
    if spans and info["has_audio"]:
        import render
        made, spans = render.without_voice(src, 0.0, dur, spans, voiced, check)
        if made:
            extra, ain = ["-i", made], "1:a:0"
    if spans and info["has_audio"]:
        graph, timed = render.mute_graph(spans, dur, af, ain, cmd_name=os.path.basename(cmds))
        if timed:
            with open(cmds, "w", encoding="utf-8") as f:
                f.write(timed)
        vf, snd = f"{vf};{graph}", ["-map", "[a]"]
    else:
        snd = ["-map", ain, "-af", af] if info["has_audio"] else ["-map", "1:a:0"]
    quiet = [] if info["has_audio"] else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    name, args = engine.video_encoder(engine.RenderOpts())
    engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-i", src, *extra, *quiet, "-filter_complex", vf, "-map", "[v]", *snd,
                "-t", f"{dur:.3f}", *args, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-video_track_timescale", "90000", out], check=check, cwd=os.path.dirname(out))


def _free_name(folder: str, name: str) -> str:
    base = exports.safe(name) or "Compilation"
    n, k = base + ".mp4", 2
    while os.path.exists(os.path.join(folder, n)):
        n, k = f"{base} ({k}).mp4", k + 1
    return os.path.join(folder, n)


def make(ids, name: str, order: str, shape: str = "", progress=lambda x: None, check=lambda: None, step=lambda s: None,
         log=lambda s: None, censor: str = "off", model: str = "small", lang: str = "", best: bool = False) -> dict:
    """censor: mute, bleep or off (_bad_words), on every clip in it, whatever was done in the clip itself. best: it's Best of last
    month's, so Made makes its thumbnail by itself."""
    if shape not in SHAPES:
        shape = pick_shape(ids, order)
    p = plan(ids, order, shape)
    clips = p["clips"]
    if len(clips) < MIN_CLIPS:
        raise ValueError("A compilation needs at least 2 clips whose rendered files are still on this PC.")
    step("Reading the clips")
    infos = []
    for x in clips:
        check()
        infos.append(engine.probe(x["path"]))
    if shape not in SHAPES:
        shape = _shape(infos)
        if shape == "horizontal":               # Auto, and most are wide: the others are found wide too
            return make(ids, name, order, shape, progress, check, step, log, censor, model, lang, best)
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
        # 6.35.0: clips made wide from their streams first, as horizontal backups when those are on, so it's only done once
        todo = [i for i, x in enumerate(clips) if x["how"] == "remake"]
        first = 0.6 * len(todo) / len(clips)    # making one wide takes longer than joining it
        for n, i in enumerate(todo):
            check()
            gamehold.wait(check, lambda what: step(f"Waiting for {what}"))
            step(f"Making a clip wide from its stream ({n + 1} of {len(todo)})")
            x = clips[i]
            try:
                item = _source(x["render"])
                if item is None:
                    raise RuntimeError("its stream is gone")
                if widebackup.on():
                    got = widebackup.save(item, check)
                else:
                    got = os.path.join(tmp, f"wide_{i:03d}.mp4")
                    widebackup.make(item, got, check)
                infos[i] = engine.probe(got)
                x["path"], x["how"] = got, "wide"
            except engine.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001  it still goes in, on a blurred background
                check()
                log(f"Couldn't make \"{x['title']}\" wide from its stream: {str(e)[:200]}")
            progress(0.95 * first * (n + 1) / len(todo))
        total = sum(float(i["duration"]) for i in infos)
        done, bad = 0.0, 0
        parts = []
        for i, (x, info) in enumerate(zip(clips, infos)):
            check()
            gamehold.wait(check, lambda what: step(f"Waiting for {what}"))
            step(f"Getting clip {i + 1} of {len(clips)} ready")
            part = os.path.join(tmp, f"{i:03d}.mp4")
            spans = []
            if censor != "off" and info["has_audio"]:
                step(f"Listening for words to censor ({i + 1} of {len(clips)})")
                spans = _bad_words(x["path"], x["title"], float(info["duration"]), censor, model, lang, check,
                                   lambda who, i=i: step(f"Waiting for {who}" if who else f"Listening for words to censor ({i + 1} of {len(clips)})"))
                bad += len(spans)
                step(f"Getting clip {i + 1} of {len(clips)} ready")
            _one(x["path"], info, part, SHAPES[shape], check, spans, level=x["how"] == "wide")
            parts.append(part)
            done += float(info["duration"])
            progress(0.95 * (first + (1 - first) * done / max(total, 0.1)))
        check()
        step("Joining the clips")
        # as long as each part came out, which is where the next one starts: a clip's own length isn't in whole frames
        lengths = [float(engine.probe(x)["duration"]) for x in parts]
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.writelines(f"file '{os.path.basename(x)}'\n" for x in parts)
        whole = os.path.join(tmp, "whole.mp4")
        engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", lst, "-map", "0:v:0",
                    "-map", "0:a:0", "-c", "copy", "-movflags", "+faststart", whole], check=check)
        import render
        got = engine.probe(whole)
        plays, _peak = render.read_through(whole, audio=True, check=check,
                                           timeout=120 + total / 10 + os.path.getsize(whole) / 20e6)     # hours long, on a slow drive
        if not plays or not got["has_audio"] or abs(got["duration"] - total) > max(1.0, 0.03 * total):
            raise RuntimeError(f"The compilation came out broken ({got['duration']:.1f} s instead of {total:.1f} s), so it wasn't "
                               "saved. Try again.")
        check()
        out = _free_name(folder, name)
        os.replace(whole, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _note(os.path.basename(out), {"parts": [[round(sum(lengths[:n]), 2), round(lengths[n], 2), x["title"]] for n, x in enumerate(clips)],
                                  **({"best": True} if best else {}),
                                  "bytes": os.path.getsize(out), "duration": round(got["duration"], 1), "shape": shape,
                                  "clips": len(clips), "moments": [x["moment_id"] for x in clips]})
    log(f"Saved {os.path.basename(out)}: {len(clips)} clips, {total:.0f} s.")
    return {"name": os.path.basename(out), "folder": folder, "clips": len(clips), "duration": round(total, 1), "shape": shape,
            "censored": bad, "missing": p["missing"]}


def _sweep():
    """Half-made parts left by a Clip Radar that was closed or crashed while making one. Only while none is being made."""
    folder = locations.folder("compilations")
    if os.path.isdir(folder):
        for e in os.scandir(folder):
            if e.is_dir() and e.name.startswith(".making_"):
                shutil.rmtree(e.path, ignore_errors=True)


def start(S, body: dict) -> dict:
    """POST /api/compilation: the job that makes one. One at a time."""
    ids, order = body.get("moments"), str(body.get("order") or "oldest")
    name, shape = str(body.get("name") or "").strip()[:80], str(body.get("shape") or "")
    censor = str(body.get("censor") or "")
    if censor not in CENSOR:
        censor = censor_default()
    model, lang = str(body.get("whisper_model") or "small")[:40], str(body.get("language") or "")[:10]
    if len(plan(ids if isinstance(ids, list) else [], order)["clips"]) < MIN_CLIPS:      # said now, not by a job that fails
        raise ValueError("A compilation needs at least 2 clips whose rendered files are still on this PC.")
    if not _making.acquire(blocking=False):
        raise ValueError("A compilation is being made already. Wait for it to finish.")

    def go():
        began = time.time()                 # a clip rendered while this one is made is new for the next
        try:
            _sweep()
            r = make(ids, name, order, shape, S.job_progress(job, 0, 1), S.job_check(job), S.job_step(job), S.job_logger(job),
                     censor, model, lang, body.get("best") is True)
            try:
                _kept_reminder(last=began)
            except OSError:
                pass                        # the video is made: at worst the reminder stays up
            return r
        finally:
            _making.release()
    try:
        job = S.new_job("compilation")
        _job[0] = job["id"]
        S.run_job(job, go)
    except BaseException:
        _making.release()
        raise
    return job


