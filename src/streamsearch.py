"""
Search what was said, and the chat, of every saved stream (6.76.0), not only the moments that were found.

  search.db, beside ledger.db: one row per line said and per chat message, in SQLite's FTS5. It only holds what the
  project folders already have (transcripts.json, youtube.json, chat.json, chat.session.json), so it has no backups: a
  broken one is deleted and filled again. Who wrote a chat message is never kept.

  start() / wake()     look for folders whose files changed, every LOOK seconds or now, and fill in a process of its own
  fill()               what that process does (app.py --index-streams): idle priority, small writes with pauses
  sweep()              streams whose project is gone, or whose streamer was forgotten, leave the results at once
  search()             newest streams first, stopping after BUDGET seconds with a cursor to go on from
  make_clips(), hear_rest()   the jobs behind "Make a clip here", "Make a compilation" and "Hear the rest"

A stream's lines are a part: rows part << 24 and up, in time order. A changed stream gets a new part, and its row in
streams is pointed at it once it's complete, so a search never sees half of one; parts nothing points at are cleaned up.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time

import ledger
import samestream

LOOK = 600.0            # seconds between looks for changed files
BATCH = 500             # lines written in one go
BUDGET = 0.1            # seconds a search looks before it answers with what it has
PAGE = 40               # lines in an answer, about
PER_STREAM = 5          # lines of one stream shown at first, said and chat each: one busy chat would fill the page
MAX_MAKE = 50           # clips made in one go
LINE_SECONDS = 8.0      # speech with no sentence marks is cut into lines this long
ON, OFF = "\x02", "\x03"
CHAT_KINDS = {"", "bits", "superchat"}      # a sub, gift or raid notice has names in its text

SCHEMA = """
CREATE TABLE IF NOT EXISTS streams(id INTEGER PRIMARY KEY AUTOINCREMENT, stream_id TEXT UNIQUE NOT NULL, folders TEXT NOT NULL,
  streamer TEXT NOT NULL, title TEXT NOT NULL, source TEXT NOT NULL, started REAL NOT NULL, length REAL NOT NULL,
  heard REAL NOT NULL DEFAULT 0, said INTEGER, chat INTEGER, said_sig TEXT NOT NULL DEFAULT '', chat_sig TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS parts(part INTEGER PRIMARY KEY AUTOINCREMENT, n INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS info(k TEXT PRIMARY KEY, v INTEGER NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS lines USING fts5(text, t UNINDEXED, part, tokenize="unicode61 remove_diacritics 2");
"""
FACTS = ("folders", "streamer", "title", "source", "started", "length")

_wake = threading.Event()
_run: dict = {"thread": None, "filling": False, "looked": False}


# ------------------------------------------------------------------------------------------------- the file

def db_path() -> str:
    return os.path.join(os.path.dirname(ledger.db_path()), "search.db")


def _connect(write: bool = False) -> sqlite3.Connection:
    c = sqlite3.connect(db_path(), timeout=5, isolation_level=None)
    try:
        if write:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.executescript(SCHEMA)
        else:
            c.execute("PRAGMA query_only=1")
    except BaseException:
        c.close()
        raise
    return c


def _broken(e: Exception) -> bool:
    """The file itself is damaged, not only busy (OperationalError) or used wrongly."""
    return type(e) is sqlite3.DatabaseError


def _reset():
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(db_path() + suffix)
        except OSError:
            pass            # open in the other process: it's tried again at the next look


def _failed(step: str):
    try:
        import errorlog
        errorlog.exc("stream search", step=step)
    except Exception:       # noqa: BLE001
        pass


class _tx:
    """with _tx(c): one write transaction."""

    def __init__(self, c):
        self.c = c

    def __enter__(self):
        self.c.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind, *exc):
        self.c.execute("ROLLBACK" if kind else "COMMIT")
        return False


# ------------------------------------------------------------------------------------------------- what's on disk

def _sig(folders: list, names: tuple) -> str:
    out = []
    for wd in folders:
        for n in names:
            try:
                st = os.stat(os.path.join(wd, n))
                out.append(f"{os.path.basename(wd)}/{n}:{st.st_size}:{st.st_mtime_ns}")
            except OSError:
                pass
    return "|".join(out)


SAID_FILES = ("transcripts.json", "youtube.json")
CHAT_FILES = ("chat.json", "chat.session.json")


def _on_disk() -> dict:
    """{stream id: its folders, facts and file signatures}. A VOD and its Export VOD are one stream."""
    metas = samestream.folders(ledger._roots())
    groups: dict = {}
    for wd, origin in samestream.origins(metas).items():
        groups.setdefault(samestream.norm(origin), []).append(wd)
    lc = ledger._read_conn()
    out: dict = {}
    try:
        for root, folders in groups.items():
            folders.sort(key=lambda wd: samestream.norm(wd) != root)        # the stream's own video first
            wd, meta = folders[0], metas[folders[0]]
            sid, facts = ledger.stream_identity(meta, wd)
            row = None
            if lc is not None:
                known = lc.execute("SELECT stream_id FROM stream_aliases WHERE alias=?", ("dir:" + ledger._norm_path(wd),)).fetchone()
                sid = known[0] if known else sid
                src = facts["source"]
                src = ledger._norm_path(src) if facts.get("kind") == "file" else src
                if ledger.gone(lc, "s:" + sid) or (src and ledger.gone(lc, "a:src:" + src)):
                    continue
                row = lc.execute("SELECT streamer, title, source, COALESCE(started_at, first_seen), duration FROM streams "
                                 "WHERE stream_id=?", (sid,)).fetchone()
            row = row or ("", "", "", None, None)
            if sid in out:
                folders = out[sid]["folders"] + folders
            out[sid] = {"folders": folders, "streamer": str(row[0] or facts["streamer"]).lower(), "title": row[1] or facts["title"],
                        "source": row[2] or facts["source"],
                        "started": float(row[3] or facts["started_at"] or ledger._mtime(os.path.join(wd, "meta.json"))),
                        "length": float(row[4] or samestream._length(meta)),
                        "said_sig": _sig(folders, SAID_FILES), "chat_sig": _sig(folders, CHAT_FILES)}
    finally:
        if lc is not None:
            lc.close()
    return out


def _todo(c: sqlite3.Connection) -> list:
    """What changed since it was last read, newest first. A transcript or chat that's gone from a project that's still
    there isn't a change: opening a video again deletes chat.session.json, and its lines are still right."""
    have = {r[0]: r for r in c.execute("SELECT stream_id, said_sig, chat_sig, folders, streamer, title, source, started, length FROM streams")}
    out = []
    for sid, s in _on_disk().items():
        was = have.get(sid)
        said, chat = (bool(s[k]) and (was is None or s[k] != was[i]) for i, k in ((1, "said_sig"), (2, "chat_sig")))
        facts = tuple(json.dumps(s[k]) if k == "folders" else s[k] for k in FACTS)
        if said or chat or (was is not None and facts != tuple(was[3:])):
            out.append(dict(s, sid=sid, facts=facts, read_said=said, read_chat=chat))
    return sorted(out, key=lambda s: -s["started"])


def _said(folders: list, length: float) -> tuple:
    """(lines, seconds heard): the transcript that heard the most, or YouTube's captions when they cover more."""
    import gems
    best: tuple = ([], 0.0)
    for wd in folders:
        tx = ledger._read(os.path.join(wd, "transcripts.json"))
        for v in ((tx or {}).get("tx") or {}).values() if isinstance(tx, dict) else []:
            heard = sum(b - a for a, b in v.get("covered") or [])
            if v.get("words") and heard > best[1]:
                best = (v["words"], heard)
    for wd in folders:
        yt = ledger._read(os.path.join(wd, "youtube.json"))
        words = yt.get("words") if isinstance(yt, dict) else None
        if words and best[1] < 0.9 * (length or words[-1]["end"]):
            best = (words, length or words[-1]["end"])
    lines = [(s["text"], round(float(s["start"]), 1)) for s in gems.sentences(best[0], LINE_SECONDS)]
    return lines, min(best[1], length) if length else best[1]


def _chat(folders: list) -> list:
    """The longest chat of these folders, without who wrote it or who they wrote to."""
    import acquire
    best: list = []
    for wd in folders:
        path = os.path.join(wd, "chat.json")
        msgs = acquire.load_chat(path) if os.path.isfile(path) else ledger._read(os.path.join(wd, "chat.session.json")) or []
        best = max(best, msgs, key=len)
    return sorted(((re.sub(r"@\w+", "@…", m[1])[:500], round(float(m[0]), 1)) for m in best
                   if len(m) > 3 and m[3] in CHAT_KINDS and str(m[1]).strip()), key=lambda x: x[1])


# ------------------------------------------------------------------------------------------------- filling

def _rest(took: float, pace: float):
    if pace:
        time.sleep(min(0.5, max(0.02, took * pace)))


def _put_part(c: sqlite3.Connection, lines: list, pace: float, between) -> int:
    with _tx(c):
        part = int(c.execute("INSERT INTO parts(n) VALUES (0)").lastrowid or 0)
    for i in range(0, len(lines), BATCH):
        between()
        t = time.monotonic()
        some = lines[i:i + BATCH]
        with _tx(c):
            c.executemany("INSERT INTO lines(rowid, text, t, part) VALUES (?,?,?,?)",
                          [((part << 24) + i + k, x.replace(ON, "").replace(OFF, ""), at, f"p{part}") for k, (x, at) in enumerate(some, 1)])
            c.execute("UPDATE parts SET n=? WHERE part=?", (i + len(some), part))
        _rest(time.monotonic() - t, pace)
    return part


_LOOSE = "SELECT part, n FROM parts WHERE part NOT IN (SELECT said FROM streams WHERE said IS NOT NULL UNION SELECT chat FROM streams WHERE chat IS NOT NULL)"


def _clean(c: sqlite3.Connection, pace: float, between):
    """Delete the lines no stream points at: replaced, removed, or left by a fill that was stopped part way."""
    for part, n in c.execute(_LOOSE).fetchall():
        while n > 0:
            between()
            t = time.monotonic()
            with _tx(c):
                c.execute("DELETE FROM lines WHERE rowid > ? AND rowid <= ?", ((part << 24) + max(0, n - BATCH), (part << 24) + n))
                n = max(0, n - BATCH)
                c.execute("UPDATE parts SET n=? WHERE part=?", (n, part))
            _rest(time.monotonic() - t, pace)
        with _tx(c):
            c.execute("DELETE FROM parts WHERE part=?", (part,))


def fill(pace: float = 2.0, between=lambda: None) -> int:
    """Read every stream whose files changed into the index; how many. pace: seconds of rest for each second of writing.
    between() is called before each write, and may wait or stop it."""
    c = _connect(write=True)
    try:
        sweep(c)
        _clean(c, pace, between)
        todo = _todo(c)
        for i, s in enumerate(todo):
            with _tx(c):
                c.executemany("INSERT OR REPLACE INTO info(k, v) VALUES (?,?)", [("done", i), ("total", len(todo))])
            new: dict = dict(zip(FACTS, s["facts"]))
            for kind, files in (("said", s["read_said"]), ("chat", s["read_chat"])):
                if not files:
                    continue
                new[f"{kind}_sig"] = s[f"{kind}_sig"]
                try:
                    if kind == "said":
                        lines, new["heard"] = _said(s["folders"], s["length"])
                    else:
                        lines = _chat(s["folders"])
                except sqlite3.Error:
                    raise
                except Exception:       # noqa: BLE001  one unreadable file: its old lines stay, and it isn't read again until it changes
                    _failed("read")
                    continue
                new[kind] = _put_part(c, lines, pace, between)
            with _tx(c):
                c.execute(f"INSERT INTO streams(stream_id, {', '.join(new)}) VALUES (?{', ?' * len(new)}) ON CONFLICT(stream_id) "
                          f"DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in new)}", (s["sid"], *new.values()))
        with _tx(c):
            c.execute("DELETE FROM info")
        sweep(c)                # a project deleted while it was being read
        _clean(c, pace, between)
        return len(todo)
    finally:
        c.close()


def fill_process(mode: str) -> int:
    """app.py --index-streams MODE: one fill, waiting while a game is in front. It doesn't wait for recordings: something
    is always recording, and at idle priority it only gets the processor when nothing else wants it."""
    import gamehold
    gamehold.mode[0] = mode or "responsive"
    if os.name != "nt":
        os.nice(19)
    try:
        fill(between=gamehold.wait)
        return 0
    except Exception as e:      # noqa: BLE001
        _failed("fill")
        if _broken(e):
            _reset()
        return 1


def sweep(c: sqlite3.Connection | None = None):
    """Streams whose project folders are all gone, or that were forgotten with their streamer, leave the results now;
    their lines are deleted at the next fill. A drive that isn't plugged in removes nothing. Never raises without c."""
    if c is None:
        if not os.path.exists(db_path()):
            return
        try:
            c = _connect(write=True)
            try:
                sweep(c)
            finally:
                c.close()
        except Exception:       # noqa: BLE001  a delete is never stopped by this; the next look does it
            _failed("sweep")
        wake()
        return
    gone = []
    lc = ledger._read_conn()
    try:
        for n, sid, folders in c.execute("SELECT id, stream_id, folders FROM streams").fetchall():
            if (lc is not None and ledger.gone(lc, "s:" + sid)) or not any(
                    os.path.isdir(wd) or not os.path.isdir(os.path.dirname(wd)) for wd in json.loads(folders)):
                gone.append((n,))
    finally:
        if lc is not None:
            lc.close()
    if gone:
        with _tx(c):
            c.executemany("DELETE FROM streams WHERE id=?", gone)


# ------------------------------------------------------------------------------------------------- in the app

def wake():
    _wake.set()


def _needed() -> bool:
    c = _connect(write=True)
    try:
        sweep(c)
        return bool(c.execute(_LOOSE).fetchone() or _todo(c))
    finally:
        c.close()


def _spawn():
    import gamehold
    import procjob
    from engine import CREATE_NO_WINDOW
    import paths
    me = [sys.executable] if paths.FROZEN else [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")]
    idle = getattr(subprocess, "IDLE_PRIORITY_CLASS", 0)
    p = subprocess.Popen(me + ["--index-streams", gamehold.mode[0]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW | idle)
    procjob.adopt(p)            # ends with the app
    return p


def look():
    """Fill if something changed. In another process: reading a long chat would hold up the recorder's own threads."""
    try:
        if _needed():
            _run["filling"] = True
            _spawn().wait()
    except Exception as e:      # noqa: BLE001
        _failed("look")
        if _broken(e):
            _reset()
    finally:
        _run.update(filling=False, looked=True)


def start(delay: float = 45.0):
    def loop():
        ledger._below_normal()
        time.sleep(delay)           # once start-up has settled
        while True:
            _wake.clear()
            look()
            _wake.wait(LOOK)
    if _run["thread"] is None:
        _run["thread"] = threading.Thread(target=loop, daemon=True, name="stream search")
        _run["thread"].start()


def status() -> dict:
    """{"state": "filling" or "ready", "done", "total", "streams", "partly", "rate": seconds of stream heard per second here}"""
    out = {"state": "filling" if _run["filling"] else "ready", "done": 0, "total": 0, "streams": 0, "partly": 0, "rate": 0.0}
    if os.path.exists(db_path()):
        try:
            c = _connect()
            try:
                out["streams"], out["partly"] = c.execute("SELECT count(*), COALESCE(sum(heard < 0.98 * length), 0) FROM streams").fetchone()
                out.update(c.execute("SELECT k, v FROM info").fetchall() if _run["filling"] else [])
            finally:
                c.close()
        except sqlite3.Error:
            pass                # being made, or broken: the next look sees to it
    elif not _run["looked"] and _run["thread"] is not None:
        out["state"] = "filling"
    try:
        import listening
        out["rate"] = round(listening.speed(listening._deep_model("auto")), 2)
    except Exception:       # noqa: BLE001  the estimate is left out
        pass
    return out


# ------------------------------------------------------------------------------------------------- searching

def match(q: str) -> str:
    """What's typed, for FTS5: "in quotes" in a row, other words anywhere in the line. Whole words: matching their first
    letters took over 100 ms a stream. Every word is quoted, so nothing typed is read as FTS5's own syntax."""
    out = []
    for phrase, word in re.findall(r'"([^"]*)"|([^\s"]+)', re.sub("[“”„]", '"', str(q or "")[:200])):
        words = re.findall(r"[^\W_]+", phrase or word)
        if words:
            out.append('"' + " ".join(words) + '"')
    return " ".join(out)


_HITS = (f"SELECT rowid, t, highlight(lines, 0, '{ON}', '{OFF}') FROM lines WHERE lines MATCH ? AND rowid > ? AND rowid <= ? "
         "ORDER BY rowid LIMIT ?")


def _hits(c, m: str, part, where: str, source: str, limit: int, after: int = 0) -> tuple:
    """([lines], the row to go on after or None)."""
    import history
    if part is None:
        return [], None
    # the part is a word too: by rowid alone, FTS5 looks for a phrase past the part's end, through every line after it
    rows = c.execute(_HITS, (f"text : ({m}) AND part : p{part}", max(part << 24, after), (part + 1) << 24, limit + 1)).fetchall()
    # the words found are every second piece of text
    return ([{"id": r, "t": t, "where": where, "text": re.split(f"[{ON}{OFF}]", text), "link": history.source_link(source, t)}
             for r, t, text in rows[:limit]], rows[limit - 1][0] if len(rows) > limit else None)


def search(q: str, streamer: str = "", since: str = "", until: str = "", where: str = "both", cursor: str = "") -> dict:
    """{"streams": [{"id", "streamer", "title", "started", "length", "heard", "video", "lines", "more": {"said", "chat"}}],
    "cursor": where to go on ("" at the end), "back_to": the day it got back to}."""
    import history
    m = match(q)
    out: dict = {"streams": [], "cursor": "", "back_to": None}
    if not m or not os.path.exists(db_path()):
        return out
    began = time.monotonic()
    sql, args = ["1"], []
    if streamer:
        lc = ledger._read_conn()
        try:
            names = history._group(streamer, ledger.merged(lc) if lc is not None else {})
        finally:
            if lc is not None:
                lc.close()
        sql.append(f"streamer IN ({history._in(names)})")
        args += names
    a, b = history._day_start(since), history._day_start(until)
    if a:
        sql.append("started >= ?")
        args.append(a)
    if b:
        sql.append("started < ?")
        args.append(b + 86400)
    if cursor:
        at, n = cursor.split(":")
        sql.append("(started, id) < (?, ?)")
        args += [float(at), int(n)]
    c = _connect()
    try:
        rows = c.execute(f"SELECT id, streamer, title, source, started, length, heard, folders, said, chat FROM streams WHERE {' AND '.join(sql)} "
                         "ORDER BY started DESC, id DESC", args).fetchall()
        shown = 0
        for i, (n, who, title, source, started, length, heard, folders, said, chat) in enumerate(rows):
            lines, more = [], {}
            for kind, part in (("said", said), ("chat", chat)):
                if where in (kind, "both"):
                    got, more[kind] = _hits(c, m, part, kind, source, PER_STREAM)
                    lines += got
            if lines:
                out["streams"].append({"id": n, "streamer": who, "title": title, "started": started, "length": length, "heard": heard,
                                       "video": bool(_video(json.loads(folders))), "lines": sorted(lines, key=lambda x: x["t"]), "more": more})
                shown += len(lines)
            if i + 1 < len(rows) and (shown >= PAGE or time.monotonic() - began > BUDGET):
                out.update(cursor=f"{started!r}:{n}", back_to=started)
                break
    finally:
        c.close()
    return out


def more_lines(q: str, stream: int, where: str, after: int) -> dict:
    """{"lines", "more"}: the next lines of one stream, said or chat."""
    c = _connect()
    try:
        r = c.execute("SELECT source, said, chat FROM streams WHERE id=?", (stream,)).fetchone()
        lines, more = _hits(c, match(q), r[2] if where == "chat" else r[1], where, r[0], PAGE, after) if r and match(q) else ([], None)
    finally:
        c.close()
    return {"lines": lines, "more": more}


def safe(fn, *args, **kw):
    """fn, with a damaged index said and filled again."""
    try:
        return fn(*args, **kw)
    except sqlite3.DatabaseError as e:
        _failed("search")
        if not _broken(e):
            raise RuntimeError("The search is busy. Try again in a moment.") from e
        _reset()
        wake()
        raise RuntimeError("The search index was damaged. Clip Radar is making it again from your saved streams: try again in a few minutes.") from e


# ------------------------------------------------------------------------------------------------- a result's video

def _video(folders: list) -> tuple:
    """(project folder, its video) of a stream that's still on this PC, or ()."""
    import engine
    for wd in folders:
        video = engine.project_video(wd)
        if not video:
            meta = ledger._read(os.path.join(wd, "meta.json")) or {}
            src = str(meta.get("source") or "")
            video = src if ledger._is_path(src) and os.path.isfile(src) else ""
        if video:
            return wd, video
    return ()


def _stream(n: int) -> tuple:
    """(title, folders) of a stream by its number, or ("", [])."""
    if not os.path.exists(db_path()):
        return "", []
    c = _connect()
    try:
        r = c.execute("SELECT title, folders FROM streams WHERE id=?", (n,)).fetchone()
    finally:
        c.close()
    return (r[0], json.loads(r[1])) if r else ("", [])


def video_path(n: int) -> str:
    got = _video(_stream(n)[1])
    return got[1] if got else ""


# ------------------------------------------------------------------------------------------------- jobs

def _wait(S, job: dict, other: dict, done=lambda: False):
    """Wait for another job, or done(), showing its step; Cancel on this one is seen at once."""
    while other["status"] == "running" and not done():
        S.job_check(job)()
        job["step"] = other["step"]
        time.sleep(0.2)


def _open(S, job: dict, n: int) -> str:
    """The stream's project, opened like Home does if it isn't open. Only when its video is here, so nothing is downloaded."""
    import live_glue
    title, folders = _stream(n)
    got = _video(folders)
    if not got:
        raise RuntimeError(f"{title or 'That stream'}: its video isn’t on this PC any more.")
    pid = S._pid_for(got[0])
    if (S.projects.get(pid) or {}).get("analysis") is not None:
        return pid
    src = str((ledger._read(os.path.join(got[0], "meta.json")) or {}).get("source") or got[1])
    j = next((j for j in list(S.jobs.values()) if j["kind"] == "analyze" and j["status"] == "running" and not j.get("cancel")
              and live_glue._same_source((j.get("body") or {}).get("source", ""), src)), None)
    mine = j is None
    if mine:
        j = S.new_job("analyze")
        j["body"] = {"source": src}
        S.run_job(j, lambda: S.do_analyze(j, j["body"]))
    try:
        _wait(S, job, j)
    except BaseException:
        if mine:
            S.cancel_job(j)
        raise
    if j["status"] != "done":
        raise RuntimeError(f"{title}: {j.get('error') or 'it couldn’t be opened.'}")
    return j["result"]["pid"]


def _moment_id(pr: dict, d: dict):
    c = ledger._read_conn()
    if c is None:
        return None
    try:
        r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", ("k:" + ledger.moment_key(pr, d),)).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def clean_items(raw) -> list:
    """[(stream, seconds, where)] from a request; ValueError when it isn't that."""
    try:
        out = [(int(x["stream"]), float(x["t"]), "chat" if x.get("where") == "chat" else "said") for x in raw or []]
    except (TypeError, KeyError, AttributeError, ValueError, OverflowError):
        raise ValueError("Pick the lines again.") from None
    if not out or not all(0 <= t < 1e7 for _, t, _ in out):
        raise ValueError("Pick at least one line.")
    if len(out) > MAX_MAKE:
        raise ValueError(f"That’s more than {MAX_MAKE} lines. Pick fewer.")
    return out


def make_clips(S, job: dict, items: list, hear: bool, model: str, lang: str) -> dict:
    """A clip at each line: {"clips": [{"pid", "moment_id", "clip"}], "failed": [why]}. One that's there already is used.
    hear: listen to them too, for their titles and the content check, as Moments does before you keep one."""
    import listening
    out: dict = {"clips": [], "failed": []}
    streams = list(dict.fromkeys(n for n, _, _ in items))
    for i, n in enumerate(streams):
        job["progress"] = i / len(streams)
        try:
            pid = _open(S, job, n)
            pr = S.projects[pid]
            mine: list = []
            for _, t, where in (x for x in items if x[0] == n):
                if where == "chat":
                    t = max(0.0, t - float(pr.get("chat_delay") or 0))      # chat writes about it after it happened
                d = next((d for d in pr["clips"] + pr.get("gems", []) if d["start"] <= t <= d["end"] and d.get("state") != "skipped"), None)
                d = d or S.add_clip(pid, t)
                if d not in mine:
                    mine.append(d)
            unheard = [d for d in mine if not d.get("listened") and d in pr["clips"]]
            if hear and unheard:
                was = (S.jobs.get(pr.get("listen_job", "")) or {}).get("status") == "running"
                lj = listening.start_listening(pid, [d["id"] for d in unheard], model, lang)
                try:
                    _wait(S, job, lj, lambda: all(d.get("listened") for d in unheard))
                finally:
                    if not was:             # only these clips, not every clip of the stream
                        S.cancel_job(lj)
            S.save_project(pid)
            ledger.catch_up(pr["workdir"], wait=True, timeout=30)
            out["clips"] += [{"pid": pid, "moment_id": _moment_id(pr, d), "clip": dict(d)} for d in mine]
        except RuntimeError as e:
            S.job_check(job)()          # cancelled: that, not one stream that failed
            out["failed"].append(str(e))
    if not out["clips"]:
        raise RuntimeError(" ".join(out["failed"]))
    return out


def hear_rest(S, job: dict, n: int, lang: str) -> dict:
    """Open the stream and start its Deep scan, which hears what hasn't been heard and wakes the index when it's done."""
    import listening
    pid = _open(S, job, n)
    return {"pid": pid, "job": listening.start_deep_scan(pid, "auto", lang)["id"]}
