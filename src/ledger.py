"""
The lasting record of moments, versions and posts (Clip Intelligence, docs/plans/clip-intelligence-primary.md §3, §4).

`DATA_DIR/ledger.db`, SQLite in WAL mode, standard library only. The JSON files (project.json, meta.json, moments.json,
queue.json, performance.json) are written first and stay the source of truth; the ledger is derived from them, and keeps
what they lose: a VOD's review once Delete VODs removes its folder, a render once it leaves Exports.

  moment_key(pr, d)      "<live session or source>|<second>" for clip d of project pr (6.0.0)
  fts5_check()           (ok, detail): one full-text query in an in-memory database (6.0.0)

  start(), stop()        open the ledger (health check, backups) and start / stop its one writer thread
  flush(timeout)         wait until everything handed to the writer is written
  catch_up(pdir, wait)   read the files again (one project folder, or everything) and add what's missing
  status()               mode, the first import's progress, failures, counts: for History (Phase 4) to show

  Hooks: each puts one job on the writer's queue and returns at once. They never raise.
    decision(pr, d, action)   keep / skip / post / undo (server.record_feedback)
    folder_saved(workdir)     a project.json, meta.json or moments.json was saved: read that folder again
    version_done(it)          a render finished (render_queue), or a finished clip leaves Exports (versions_seen)
    post_changed(key, post)   a post was added, read, or marked taken down (performance)

Ground rule: if the ledger is missing, broken or off (CLIPRADAR_LEDGER=0), finding, reviewing, rendering and posting
work exactly as before. A failure is logged (`Outcome ledger result=failed step=…`), never raised into the caller.

Identity (§3): a stream is `twitch:<id>`, `youtube:<id>`, `x:<id>`, `live:<platform>:<channel>:<started_at>` or, for a
file on this PC, `file:<size>:<duration ms>`, so a moved or renamed file keeps its moments (audit item 3). A moment is
the ledger's own integer; every learn_key ever seen for it, and its clip number in each project folder, are aliases.
A new key on a known stream is checked with persist.same_moment before a new moment is made.

Append-only events: each has a natural key (subject, kind, source, at) and is inserted with ON CONFLICT DO NOTHING, so
a hook and a catch-up that see the same thing give one row. A decision is added only when it changes the moment's
current decision. Moments, versions and posts are entities: their descriptive fields fill blanks or follow the files.
"""

from __future__ import annotations

import json
import os
import queue as _queue
import re
import shutil
import sqlite3
import threading
import time
from typing import Callable, Optional

SCHEMA = 1
MAX_QUEUE = 10_000          # §10: beyond this, hook jobs are dropped (logged) and catch_up recovers them from the files
BATCH = 500                 # jobs written in one transaction
CATCH_UP_EVERY = 10 * 60    # seconds
BACKUPS = 3
ASK_EVERY = 2.0             # §5: at most one createdAt request to Twitch every this many seconds
LINK_S = 4.0                # a live moment and a VOD moment this close in wall-clock time are the same (same_moment)
BUSY_MS = 5000

_q: "_queue.Queue" = _queue.Queue(maxsize=MAX_QUEUE)
_lock = threading.RLock()
_state: dict = {}
ON_STEP: Optional[Callable[[str], None]] = None     # tests: called with the step name before each folder is imported


def _reset_state():
    _state.clear()
    _state.update(mode="off", path="", thread=None, stop=None, recovered="", failures=0, dropped=0, readonly_why="",
                  imp={"state": "idle", "done": 0, "total": 0, "started": 0.0, "finished": 0.0, "first": False},
                  counts={}, last_catch_up=0.0, roots=None, data=None, writer_ident=None, network=False)


_reset_state()


# ------------------------------------------------------------------------------------------------- 6.0.0 helpers

def moment_key(pr: dict, d: dict) -> str:
    """The key a moment is known by in learning.json, titlelearn.json and a post's clip_info: the live session id (or
    the VOD's source: a link, or a local file's path) and the moment's second (`at`, else its peak). Trimming the clip
    doesn't change it. Built in one place since 6.0.0 (audit item 2): server.record_feedback and render_queue.queue_add
    each had their own copy."""
    return f"{pr.get('live') or pr.get('source', '')}|{int(d.get('at', d.get('peak', 0)))}"


def fts5_check() -> tuple:
    """(ok, detail). Run inside the packaged app by the build (app.py --fts5-check, and the self-test): the Python the
    exe is built with could ship an SQLite without FTS5 (audit item 9)."""
    try:
        db = sqlite3.connect(":memory:")
        try:
            db.execute("CREATE VIRTUAL TABLE t USING fts5(words)")
            db.executemany("INSERT INTO t(words) VALUES (?)", [("chat clip it right now",), ("nothing happened here",)])
            hits = db.execute("SELECT words FROM t WHERE t MATCH ?", ("clip",)).fetchall()
        finally:
            db.close()
        ok = hits == [("chat clip it right now",)]
        return ok, f"SQLite {sqlite3.sqlite_version}: " + ("FTS5 works" if ok else f"unexpected result {hits!r}")
    except Exception as e:       # noqa: BLE001  the build reports it
        return False, f"{type(e).__name__}: {e}"


# ------------------------------------------------------------------------------------------------- failures

def _failed(step: str, e: BaseException = None):
    _state["failures"] = int(_state.get("failures") or 0) + 1
    try:
        import outcome
        outcome.log("ledger", "failed", step=step, kind=type(e).__name__ if e else "")
    except Exception:       # noqa: BLE001
        pass
    try:
        import errorlog
        errorlog.record("ledger", f"The ledger failed at {step}", detail=f"{type(e).__name__}: {e}" if e else "")
    except Exception:       # noqa: BLE001
        pass


def enabled() -> bool:
    return os.environ.get("CLIPRADAR_LEDGER", "1").strip().lower() not in ("0", "off", "no", "false")


def _writable() -> bool:
    t = _state["thread"]
    return _state["mode"] in ("ok", "starting") and t is not None and t.is_alive()


# ------------------------------------------------------------------------------------------------- schema

def _script(c: sqlite3.Connection, sql: str, to: int):
    """One migration, all or nothing: its tables and the new user_version in one transaction."""
    c.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {to};\nCOMMIT;")


def _m1(c: sqlite3.Connection):
    """Version 1 (6.1.0): every table of §4.1. streamers, agreements, streamer_log and labels stay empty until the
    phases that fill them (3 and 4)."""
    _script(c, """
    CREATE TABLE streams (
        stream_id TEXT PRIMARY KEY, platform TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT '',
        streamer TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
        started_at REAL, started_from TEXT NOT NULL DEFAULT '', duration REAL, workdir TEXT NOT NULL DEFAULT '',
        live_id TEXT NOT NULL DEFAULT '', file_state TEXT NOT NULL DEFAULT 'present',
        first_seen REAL NOT NULL, last_seen REAL NOT NULL, origin TEXT NOT NULL DEFAULT '');
    CREATE TABLE stream_aliases (alias TEXT PRIMARY KEY, stream_id TEXT NOT NULL, origin TEXT NOT NULL DEFAULT '',
        at REAL NOT NULL);
    CREATE INDEX stream_aliases_stream ON stream_aliases(stream_id);
    CREATE TABLE moments (
        moment_id INTEGER PRIMARY KEY, stream_id TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'hype',
        start REAL, "end" REAL, peak REAL, streamer TEXT NOT NULL DEFAULT '', game TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', words TEXT NOT NULL DEFAULT '',
        score REAL, feat TEXT NOT NULL DEFAULT '', decision TEXT NOT NULL DEFAULT '',
        first_seen REAL NOT NULL, origin TEXT NOT NULL DEFAULT '');
    CREATE INDEX moments_stream ON moments(stream_id, peak);
    CREATE INDEX moments_streamer ON moments(streamer, moment_id);
    CREATE TABLE moment_aliases (alias TEXT PRIMARY KEY, moment_id INTEGER NOT NULL, origin TEXT NOT NULL DEFAULT '',
        at REAL NOT NULL);
    CREATE INDEX moment_aliases_moment ON moment_aliases(moment_id);
    CREATE TABLE moment_links (a INTEGER NOT NULL, b INTEGER NOT NULL, how TEXT NOT NULL, origin TEXT NOT NULL,
        at REAL NOT NULL, PRIMARY KEY (a, b));
    CREATE TABLE versions (
        version_id TEXT PRIMARY KEY, moment_id INTEGER, learn_key TEXT NOT NULL DEFAULT '', start REAL, "end" REAL,
        platform TEXT NOT NULL DEFAULT '', opts TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '',
        path TEXT NOT NULL DEFAULT '', file_state TEXT NOT NULL DEFAULT 'present', rendered_at REAL NOT NULL,
        origin TEXT NOT NULL DEFAULT '');
    CREATE INDEX versions_moment ON versions(moment_id);
    CREATE TABLE posts (
        post_id TEXT PRIMARY KEY, platform TEXT NOT NULL, video_id TEXT NOT NULL, url TEXT NOT NULL DEFAULT '',
        account TEXT NOT NULL DEFAULT '', how TEXT NOT NULL DEFAULT '', posted_at REAL, version_id TEXT,
        moment_id INTEGER, learn_key TEXT NOT NULL DEFAULT '', streamer TEXT NOT NULL DEFAULT '',
        caption TEXT NOT NULL DEFAULT '', length REAL, state TEXT NOT NULL DEFAULT '',
        first_seen REAL NOT NULL, origin TEXT NOT NULL DEFAULT '');
    CREATE INDEX posts_moment ON posts(moment_id);
    CREATE INDEX posts_account ON posts(account);
    CREATE TABLE readings (
        post_id TEXT NOT NULL, milestone TEXT NOT NULL, t REAL NOT NULL, age_h REAL, views REAL, likes REAL,
        comments REAL, shares REAL, saves REAL, via TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (post_id, milestone));
    CREATE TABLE events (
        id INTEGER PRIMARY KEY, subject TEXT NOT NULL, kind TEXT NOT NULL, origin TEXT NOT NULL, at REAL NOT NULL,
        by TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '', recorded REAL NOT NULL,
        UNIQUE (subject, kind, origin, at));
    CREATE INDEX events_subject ON events(subject, id);
    CREATE TABLE streamers (name TEXT PRIMARY KEY, display TEXT NOT NULL DEFAULT '', first_seen REAL NOT NULL,
        origin TEXT NOT NULL DEFAULT '');
    CREATE TABLE agreements (id INTEGER PRIMARY KEY, streamer TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
        at REAL NOT NULL, origin TEXT NOT NULL DEFAULT 'you');
    CREATE TABLE streamer_log (id INTEGER PRIMARY KEY, streamer TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
        at REAL NOT NULL, origin TEXT NOT NULL DEFAULT 'you');
    CREATE TABLE labels (moment_id INTEGER NOT NULL, label TEXT NOT NULL, by TEXT NOT NULL, removed INTEGER NOT NULL
        DEFAULT 0, at REAL NOT NULL, PRIMARY KEY (moment_id, label));
    CREATE TABLE imports (what TEXT PRIMARY KEY, sig TEXT NOT NULL, at REAL NOT NULL, kind TEXT NOT NULL DEFAULT '');
    CREATE VIRTUAL TABLE moments_fts USING fts5(title, words, reason, streamer, game, content='moments',
        content_rowid='moment_id');
    CREATE TRIGGER moments_ai AFTER INSERT ON moments BEGIN
        INSERT INTO moments_fts(rowid, title, words, reason, streamer, game)
        VALUES (new.moment_id, new.title, new.words, new.reason, new.streamer, new.game); END;
    CREATE TRIGGER moments_ad AFTER DELETE ON moments BEGIN
        INSERT INTO moments_fts(moments_fts, rowid, title, words, reason, streamer, game)
        VALUES ('delete', old.moment_id, old.title, old.words, old.reason, old.streamer, old.game); END;
    CREATE TRIGGER moments_au AFTER UPDATE OF title, words, reason, streamer, game ON moments BEGIN
        INSERT INTO moments_fts(moments_fts, rowid, title, words, reason, streamer, game)
        VALUES ('delete', old.moment_id, old.title, old.words, old.reason, old.streamer, old.game);
        INSERT INTO moments_fts(rowid, title, words, reason, streamer, game)
        VALUES (new.moment_id, new.title, new.words, new.reason, new.streamer, new.game); END;
    """, 1)


# MIGRATIONS[i] takes a ledger at version i to version i + 1. Forward only; one function each, each tested from every
# earlier version (tests/test_ledger.py).
MIGRATIONS = [_m1]


def migrate(c: sqlite3.Connection) -> int:
    """Bring the schema up to SCHEMA. Returns the version it was at. Raises _Newer for a ledger a newer Clip Radar made."""
    v = c.execute("PRAGMA user_version").fetchone()[0]
    if v > SCHEMA:
        raise _Newer(v)
    for i in range(v, SCHEMA):
        MIGRATIONS[i](c)
    return v


class _Newer(Exception):
    def __init__(self, v):
        super().__init__(f"schema {v}")
        self.v = v


# ------------------------------------------------------------------------------------------------- opening, health

def db_path(data_dir: Optional[str] = None) -> str:
    if data_dir is None:
        data_dir = _state.get("data")
    if data_dir is None:
        import paths
        data_dir = str(paths.DATA_DIR)
    return os.path.join(str(data_dir), "ledger.db")


def _connect(path: str, readonly: bool = False) -> sqlite3.Connection:
    c = sqlite3.connect(path, timeout=BUSY_MS / 1000, check_same_thread=False)
    c.execute(f"PRAGMA busy_timeout={BUSY_MS}")
    if readonly:
        # not mode=ro: a WAL file whose -shm is gone can't be opened that way
        c.execute("PRAGMA query_only=1")
    else:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
    return c


def _healthy(path: str) -> bool:
    try:
        c = sqlite3.connect(path, timeout=BUSY_MS / 1000)
        try:
            return c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            c.close()
    except sqlite3.Error:
        return False


def _baks(path: str) -> list:
    return [f"{path}.bak{i}" for i in range(1, BACKUPS + 1)]


def _backup(c: sqlite3.Connection, path: str):
    """Through SQLite's backup API, to ledger.db.bak1, rotating 3 (§4.3)."""
    baks = _baks(path)
    for i in range(len(baks) - 1, 0, -1):
        if os.path.exists(baks[i - 1]):
            os.replace(baks[i - 1], baks[i])
    tmp = baks[0] + ".tmp"
    dst = sqlite3.connect(tmp)
    try:
        c.backup(dst)
    finally:
        dst.close()
    os.replace(tmp, baks[0])


def _set_aside(path: str) -> str:
    stamp = time.strftime("%Y-%m-%d-%H%M%S")
    aside = f"{path}.broken-{stamp}"
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(path + suffix):
            try:
                os.replace(path + suffix, aside + suffix)
            except OSError:
                pass
    return aside


def _restore(path: str) -> str:
    """The damaged ledger is set aside and the newest good backup put in its place. Returns the line History shows."""
    _set_aside(path)
    for b in _baks(path):
        if os.path.exists(b) and _healthy(b):
            shutil.copy2(b, path)
            when = time.strftime("%d %b %Y %H:%M", time.localtime(os.path.getmtime(b)))
            return (f"The history file was damaged. Restored its backup from {when}, then added what's still on disk "
                    "since.")
    return "The history file was damaged and no backup could be read. Rebuilt it from what's still on disk."


def _open(path: str) -> Optional[sqlite3.Connection]:
    """The writer's connection, after the health check (§4.3). None when the ledger can only be read."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    existed = os.path.exists(path) and os.path.getsize(path) > 0
    if existed and not _healthy(path):
        _state["recovered"] = _restore(path)
        _failed("integrity")
    try:
        c = _connect(path)
        migrate(c)
    except _Newer as e:
        try:
            c.close()
        except Exception:       # noqa: BLE001
            pass
        _state["mode"] = "readonly"
        _state["readonly_why"] = (f"This history was made by a newer Clip Radar (version {e.v} of its layout). "
                                  "It's shown, not changed. Update Clip Radar to keep adding to it.")
        return None
    except sqlite3.DatabaseError:
        try:
            c.close()
        except Exception:       # noqa: BLE001
            pass
        _state["recovered"] = _restore(path)
        c = _connect(path)
        migrate(c)
    if existed:
        try:
            _backup(c, path)
        except (OSError, sqlite3.Error) as e:
            _failed("backup", e)
    return c


# ------------------------------------------------------------------------------------------------- start / stop

def start(data_dir: Optional[str] = None, roots: Optional[list] = None, first_import: bool = True,
          wait: float = 0.0, network: bool = True) -> bool:
    """Open the ledger and start its writer. Returns at once: the health check, backups and the first import run on
    the writer thread. roots: project folders to read (default: locations.project_roots()). network: an older Twitch
    VOD without started_at may be asked about (§5). wait: seconds to wait for the health check. Never raises."""
    try:
        with _lock:
            if (_state["thread"] is not None and _state["thread"].is_alive()) or not enabled():
                return _state["thread"] is not None
            _reset_state()
            _state.update(mode="starting", data=data_dir, roots=roots, recovered="", readonly_why="", network=network)
            _state["path"] = db_path(data_dir)
            stop_ev = threading.Event()
            ready = threading.Event()
            t = threading.Thread(target=_writer, args=(stop_ev, ready, first_import), name="ledger", daemon=True)
            _state.update(thread=t, stop=stop_ev)
            t.start()
        if wait:
            ready.wait(wait)
        return True
    except Exception as e:      # noqa: BLE001
        _failed("start", e)
        _state["mode"] = "broken"
        return False


def stop(timeout: float = 10.0):
    """Write what's waiting, then stop the writer (Clip Radar closing; tests)."""
    t = _state.get("thread")
    if t is None:
        _reset_state()
        return
    flush(timeout)
    _state["stop"].set()
    try:
        _q.put_nowait(("_wake",))
    except _queue.Full:
        pass
    t.join(timeout)
    with _lock:
        _reset_state()
    while True:
        try:
            _q.get_nowait()
        except _queue.Empty:
            break


def flush(timeout: float = 10.0) -> bool:
    """Wait until every job handed to the writer so far is written. False if it took longer than timeout."""
    if not _writable() or threading.get_ident() == _state.get("writer_ident"):
        return True
    ev = threading.Event()
    try:
        _q.put(("_flush", ev), timeout=timeout)
    except _queue.Full:
        return False
    return ev.wait(timeout)


def _put(job: tuple) -> bool:
    if not _writable():
        return False
    try:
        _q.put_nowait(job)
        return True
    except _queue.Full:
        _state["dropped"] = int(_state.get("dropped") or 0) + 1
        if _state["dropped"] in (1, 100) or _state["dropped"] % 1000 == 0:
            _failed("queue full")
        return False


def _below_normal():
    """The writer runs below normal priority: the first import must not slow finding or rendering."""
    try:
        import sys
        if sys.platform == "win32":
            import ctypes
            k = ctypes.windll.kernel32
            k.SetThreadPriority(k.GetCurrentThread(), -1)        # THREAD_PRIORITY_BELOW_NORMAL
    except Exception:       # noqa: BLE001
        pass


def _writer(stop_ev: threading.Event, ready: threading.Event, first_import: bool):
    _state["writer_ident"] = threading.get_ident()
    _below_normal()
    c = None
    try:
        c = _open(_state["path"])
    except Exception as e:      # noqa: BLE001
        _failed("open", e)
        _state["mode"] = "broken"
    if c is None:
        # nothing can be written: the thread ends, and hooks, flush and catch_up return at once (_writable)
        if _state["mode"] != "readonly":
            _state["mode"] = "broken"
        ready.set()
        return
    _state["mode"] = "ok"
    first = c.execute("SELECT count(*) FROM imports").fetchone()[0] == 0
    _state["imp"]["first"] = first
    ready.set()
    due = time.time() if (first_import or _state["recovered"]) else time.time() + CATCH_UP_EVERY
    try:
        while not stop_ev.is_set():
            timeout = max(0.05, min(1.0, due - time.time()))
            try:
                job = _q.get(timeout=timeout)
            except _queue.Empty:
                job = None
            jobs = [job] if job is not None else []
            while job is not None and len(jobs) < BATCH:
                try:
                    jobs.append(_q.get_nowait())
                except _queue.Empty:
                    break
            if jobs:
                _run_batch(c, jobs)
            if time.time() >= due and _q.empty() and not stop_ev.is_set():
                try:
                    _catch_up_all(c, stop_ev)
                except sqlite3.DatabaseError as e:
                    _failed("catch up", e)
                except Exception as e:      # noqa: BLE001
                    _failed("catch up", e)
                due = time.time() + CATCH_UP_EVERY
    except Exception as e:      # noqa: BLE001  the database went bad while running: stop writing, keep the app going
        _failed("writer", e)
        _state["mode"] = "broken"
    finally:
        try:
            c.close()
        except Exception:       # noqa: BLE001
            pass
        _answer_waiting()


def _answer_waiting():
    """The writer is ending: flushes and catch-ups still queued are answered, so nothing waits on them."""
    while True:
        try:
            job = _q.get_nowait()
        except _queue.Empty:
            return
        if job[0] in ("_flush", "dir_wait", "all_wait"):
            job[-1].set()


def _run_batch(c: sqlite3.Connection, jobs: list):
    waits = []
    with_tx = []
    for job in jobs:
        if job[0] == "_flush":
            waits.append(job[1])
        elif job[0] == "_wake":
            continue
        else:
            with_tx.append(job)
    # catch-ups for one folder (a delete is waiting on it) and the rest, one transaction each kind of job
    for job in with_tx:
        try:
            with c:
                _apply(c, job)
        except Exception as e:      # noqa: BLE001
            _failed(f"hook {job[0]}", e)
        finally:
            if job[0] in ("dir_wait", "all_wait"):
                job[-1].set()
    try:
        _state["counts"] = _counts_quick(c)
    except sqlite3.Error:
        pass
    for ev in waits:
        ev.set()


def _apply(c: sqlite3.Connection, job: tuple):
    kind = job[0]
    if kind == "decision":
        _do_decision(c, *job[1:])
    elif kind in ("dir", "dir_wait"):
        _import_dir(c, job[1], force=True)
        _link_live(c)
    elif kind == "all_wait":
        _catch_up_all(c, None, inside=True)
    elif kind == "version":
        _do_version(c, job[1], "queue")
    elif kind == "post":
        _do_post(c, job[1], job[2])
    elif kind == "_raise":          # tests: a job that fails in the writer
        raise RuntimeError("test")


# ------------------------------------------------------------------------------------------------- hooks (fast path)

def _guard(step: str, fn: Callable, default=None):
    try:
        return fn()
    except Exception as e:      # noqa: BLE001  a ledger error never fails the user's action
        _failed(step, e)
        return default


_CLIP_FIELDS = ("id", "kind", "start", "end", "peak", "at", "abs_start", "abs_end", "moment", "title", "reason",
                "score", "state", "created")


def _copy(d: dict, fields) -> dict:
    for _ in range(3):
        try:
            return {k: d[k] for k in fields if k in d}
        except RuntimeError:        # changed by another thread while it was read
            continue
    return {}


def decision(pr: dict, d: dict, action: str):
    """Keep, skip, post or undo on clip d of project pr (server.record_feedback). Returns at once."""
    if not _writable():
        return

    def go():
        snap = {"workdir": str(pr.get("workdir") or ""), "live": str(pr.get("live") or ""),
                "source": str(pr.get("source") or ""), "streamer": str(pr.get("streamer") or ""),
                "key": moment_key(pr, d), "clip": _copy(d, _CLIP_FIELDS), "feat": dict(d.get("feat") or {})}
        _put(("decision", snap, action, time.time()))
    _guard("hook decision", go)


def folder_saved(workdir: str):
    """A project folder's files were saved (project.json and meta.json, or a live session's moments.json)."""
    if workdir and _writable():
        _guard("hook folder", lambda: _put(("dir", str(workdir))))


_ITEM_FIELDS = ("id", "learn_key", "workdir", "start", "end", "opts", "path", "platform", "title", "streamer",
                "source_title", "live", "created", "status", "history", "clip_id", "score", "feat")


def version_done(it: dict):
    """A render reached done (render_queue), or a finished clip is leaving Exports."""
    if not _writable() or it.get("status") != "done":
        return
    _guard("hook version", lambda: _put(("version", json.loads(json.dumps(_copy(it, _ITEM_FIELDS), default=str)))))


def versions_seen(items: list):
    for it in list(items or []):
        version_done(it)


_POST_FIELDS = ("platform", "video_id", "url", "account", "how", "posted_at", "item", "clip", "snaps", "state",
                "takedown", "handle", "duration")


def post_changed(key: str, post: dict):
    """A post was added, read, or marked taken down (performance._add, _record, set_takedown, from_studio)."""
    if not key or not _writable():
        return
    _guard("hook post", lambda: _put(("post", key, json.loads(json.dumps(_copy(post, _POST_FIELDS), default=str)))))


def catch_up(pdir: Optional[str] = None, wait: bool = False, timeout: float = 60.0) -> bool:
    """Read the files again and add what's missing: one project folder (pdir), or everything. wait: return only once
    it's done (Delete VODs and Delete all clips do this before removing anything, audit item 5). Never raises."""
    if not _writable():
        return False
    ev = threading.Event()
    job = ("dir_wait", str(pdir), ev) if pdir else ("all_wait", ev)
    if not wait:
        return _put(("dir", str(pdir))) if pdir else _put(job)
    if threading.get_ident() == _state.get("writer_ident"):
        return False
    try:
        _q.put(job, timeout=timeout)
    except _queue.Full:
        _failed("catch up wait")
        return False
    return ev.wait(timeout)


# ------------------------------------------------------------------------------------------------- identity

def _norm_path(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)) if p else ""


def _read(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _is_path(source: str) -> bool:
    return bool(re.match(r"^[a-zA-Z]:[\\/]|^[\\/]", source or ""))


def _dur_ms(dur) -> Optional[int]:
    try:
        d = float(dur)
    except (TypeError, ValueError):
        return None
    return int(round(d * 10)) * 100 if d > 0 else None


def stream_identity(meta: dict, workdir: str = "", live_id: str = "") -> tuple:
    """(stream_id, facts) for a project folder's meta.json (§3)."""
    import sources
    source = str(meta.get("source") or "")
    streamer = str(meta.get("streamer") or "").lower()
    started = meta.get("started_at")
    facts = {"streamer": streamer, "title": str(meta.get("title") or ""), "source": source, "workdir": workdir,
             "duration": meta.get("duration"), "started_at": started if isinstance(started, (int, float)) else None,
             "started_from": "meta" if isinstance(started, (int, float)) else "", "live_id": live_id}
    if not facts["started_at"] and workdir:
        tc = _read(os.path.join(workdir, "twitch_clips.json"))         # twitchclips.fetch keeps createdAt since 6.1.0
        if isinstance(tc, dict) and isinstance(tc.get("created"), (int, float)):
            facts.update(started_at=float(tc["created"]), started_from="twitch")
    if meta.get("live"):
        c = sources.classify(source) if source else {"platform": "other"}
        channel = streamer or str(c.get("id") or "") or "stream"
        facts.update(platform=c.get("platform", "other"), kind="live")
        if facts["started_at"]:
            return f"live:{facts['platform']}:{channel}:{int(facts['started_at'])}", facts
        return f"live:{facts['platform']}:{channel}:s{live_id or os.path.basename(workdir)}", facts
    if meta.get("local") or _is_path(source):
        facts.update(platform="local", kind="file")
        try:
            size = os.path.getsize(source)
        except OSError:
            size = None
        ms = _dur_ms(meta.get("duration"))
        if size:
            return f"file:{size}:{ms or 0}", facts
        return f"path:{_norm_path(source)}", facts
    c = sources.classify(source)
    facts.update(platform=c.get("platform", "other"), kind=c.get("kind", ""))
    if c.get("id") and c.get("platform") in ("twitch", "youtube", "x"):
        return f"{c['platform']}:{c['id']}", facts
    return f"url:{c.get('url') or source}", facts


def _stream(c: sqlite3.Connection, workdir: str, meta: Optional[dict] = None, live_id: str = "",
            origin: str = "import") -> Optional[str]:
    """The stream a project folder belongs to: the one it was first seen as, else from its meta.json."""
    wd = _norm_path(workdir)
    row = c.execute("SELECT stream_id FROM stream_aliases WHERE alias=?", ("dir:" + wd,)).fetchone()
    if meta is None:
        meta = _read(os.path.join(workdir, "meta.json"))
    if not isinstance(meta, dict):
        return row[0] if row else None
    sid, facts = stream_identity(meta, workdir, live_id)
    if row:
        sid = row[0]
    else:
        for alias in (["live:" + live_id] if live_id else []) + (
                ["src:" + _norm_path(facts["source"])] if facts.get("kind") == "file" and facts["source"]
                and not os.path.exists(facts["source"]) else []):
            r = c.execute("SELECT stream_id FROM stream_aliases WHERE alias=?", (alias,)).fetchone()
            if r:
                sid = r[0]
                break
    now = time.time()
    c.execute("""INSERT INTO streams(stream_id, platform, kind, streamer, title, source, started_at, started_from,
                 duration, workdir, live_id, first_seen, last_seen, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(stream_id) DO UPDATE SET
                   streamer = CASE WHEN streams.streamer = '' THEN excluded.streamer ELSE streams.streamer END,
                   title = CASE WHEN streams.title = '' THEN excluded.title ELSE streams.title END,
                   started_at = COALESCE(streams.started_at, excluded.started_at),
                   started_from = CASE WHEN streams.started_at IS NULL THEN excluded.started_from
                                       ELSE streams.started_from END,
                   duration = COALESCE(streams.duration, excluded.duration),
                   live_id = CASE WHEN streams.live_id = '' THEN excluded.live_id ELSE streams.live_id END,
                   workdir = excluded.workdir, source = excluded.source, last_seen = excluded.last_seen""",
              (sid, facts.get("platform", ""), facts.get("kind", ""), facts["streamer"], facts["title"],
               facts["source"], facts["started_at"], facts["started_from"],
               float(facts["duration"]) if isinstance(facts["duration"], (int, float)) else None, workdir,
               live_id, now, now, origin))
    aliases = ["dir:" + wd]
    if facts["source"]:
        aliases.append("src:" + (_norm_path(facts["source"]) if facts.get("kind") == "file" else facts["source"]))
    if live_id:
        aliases.append("live:" + live_id)
    for a in aliases:
        c.execute("INSERT INTO stream_aliases(alias, stream_id, origin, at) VALUES (?,?,?,?) "
                  "ON CONFLICT(alias) DO NOTHING", (a, sid, origin, now))
    if facts["streamer"]:
        c.execute("INSERT INTO streamers(name, first_seen, origin) VALUES (?,?,?) ON CONFLICT(name) DO NOTHING",
                  (facts["streamer"], now, origin))
    return sid


def _stream_by_key_prefix(c: sqlite3.Connection, prefix: str) -> Optional[str]:
    for alias in ("live:" + prefix, "src:" + prefix, "src:" + _norm_path(prefix) if _is_path(prefix) else ""):
        if alias:
            r = c.execute("SELECT stream_id FROM stream_aliases WHERE alias=?", (alias,)).fetchone()
            if r:
                return r[0]
    return None


# ------------------------------------------------------------------------------------------------- moments

def _words_text(words) -> str:
    if isinstance(words, str):
        return words
    if isinstance(words, list):
        return " ".join(str(w.get("word") or "").strip() for w in words if isinstance(w, dict)).strip()
    return ""


def _game_at(meta: dict, t) -> str:
    try:
        t = float(t)
    except (TypeError, ValueError):
        return str(meta.get("game") or "")
    for ch in meta.get("games") or []:
        if isinstance(ch, dict) and ch.get("start", 0) <= t < ch.get("end", 0):
            return str(ch.get("game") or "")
    return str(meta.get("game") or "")


def _span(d: dict, live: bool) -> tuple:
    """(start, end, peak) of a clip in its stream. A live moment's own start/end are in its short video; abs_start,
    abs_end and at are in the recording."""
    try:
        if live and d.get("abs_start") is not None:
            return float(d["abs_start"]), float(d["abs_end"]), float(d.get("at", d["abs_start"]))
        return float(d.get("start") or 0), float(d.get("end") or 0), float(d.get("peak", d.get("at", 0)) or 0)
    except (TypeError, ValueError):
        return 0.0, 0.0, 0.0


def _moment(c: sqlite3.Connection, sid: str, workdir: str, d: dict, key: str, live: bool, streamer: str,
            meta: dict, origin: str, words: Optional[str] = None) -> int:
    """The moment for clip d (§3): by its learn_key, else its number in this folder, else persist.same_moment among
    the stream's moments, else a new one. Its aliases and descriptive fields are brought up to date."""
    import persist
    kind = "gem" if d.get("kind") == "gem" else "hype"
    num = d.get("moment") if live else d.get("id")
    num_alias = f"n:{_norm_path(workdir)}|{kind}|{num}" if num is not None and workdir else ""
    start, end, peak = _span(d, live)
    mid = None
    if key:
        r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", ("k:" + key,)).fetchone()
        mid = r[0] if r else None
    if mid is None and num_alias:
        r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", (num_alias,)).fetchone()
        mid = r[0] if r else None
    if mid is None:
        best = None
        rows = c.execute("""SELECT moment_id, start, "end", peak FROM moments WHERE stream_id=? AND kind=? AND
                            ((peak BETWEEN ? AND ?) OR (start < ? AND "end" > ?))""",
                         (sid, kind, peak - persist.MATCH_PEAK_S, peak + persist.MATCH_PEAK_S, end, start)).fetchall()
        prefix = f"n:{_norm_path(workdir)}|{kind}|"
        for m_id, s0, e0, p0 in rows:
            if s0 is None or e0 is None or p0 is None:
                continue
            dist = persist.same_moment({"start": s0, "end": e0, "peak": p0}, start, end, peak)
            if dist is None:
                continue
            if workdir and num is not None:
                # this folder already numbered it as another clip: the project's own book says they're two moments
                other = c.execute("SELECT 1 FROM moment_aliases WHERE moment_id=? AND alias LIKE ? AND alias<>?",
                                  (m_id, prefix.replace("%", "\\%") + "%", num_alias)).fetchone()
                if other:
                    continue
            if best is None or dist < best[0]:
                best = (dist, m_id)
        mid = best[1] if best else None
    now = time.time()
    title = str(d.get("title") or "")
    reason = str(d.get("reason") or "")
    game = _game_at(meta or {}, peak)
    feat = json.dumps(d.get("feat"), sort_keys=True) if d.get("feat") else ""
    score = d.get("score") if isinstance(d.get("score"), (int, float)) else None
    first = float(d.get("created") or now) if live else now
    if mid is None:
        cur = c.execute("""INSERT INTO moments(stream_id, kind, start, "end", peak, streamer, game, title, reason, words,
                           score, feat, first_seen, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (sid, kind, start, end, peak, streamer, game, title, reason, words or "", score, feat, first,
                         origin))
        mid = cur.lastrowid
        _event(c, f"m:{mid}", "found", origin, first)
    else:
        # the files are first: the moment shows what they say now (a new title, words heard again); blanks never
        # replace what's known
        c.execute("""UPDATE moments SET
                       title = CASE WHEN ?1 <> '' AND title <> ?1 THEN ?1 ELSE title END,
                       reason = CASE WHEN ?2 <> '' AND reason <> ?2 THEN ?2 ELSE reason END,
                       words = CASE WHEN ?3 IS NOT NULL AND ?3 <> '' AND words <> ?3 THEN ?3 ELSE words END,
                       streamer = CASE WHEN streamer = '' AND ?4 <> '' THEN ?4 ELSE streamer END,
                       game = CASE WHEN game = '' AND ?5 <> '' THEN ?5 ELSE game END,
                       score = COALESCE(?6, score), feat = CASE WHEN ?7 <> '' THEN ?7 ELSE feat END
                     WHERE moment_id = ?8""",
                  (title, reason, words, streamer, game, score, feat, mid))
    for alias in (("k:" + key) if key else "", num_alias):
        if alias:
            c.execute("INSERT INTO moment_aliases(alias, moment_id, origin, at) VALUES (?,?,?,?) "
                      "ON CONFLICT(alias) DO NOTHING", (alias, mid, origin, now))
    return mid


def _event(c: sqlite3.Connection, subject: str, kind: str, origin: str, at: float, by: str = "", detail=None) -> bool:
    cur = c.execute("INSERT INTO events(subject, kind, origin, at, by, detail, recorded) VALUES (?,?,?,?,?,?,?) "
                    "ON CONFLICT(subject, kind, origin, at) DO NOTHING",
                    (subject, kind, origin, round(float(at), 3), by,
                     json.dumps(detail, sort_keys=True) if detail is not None else "", time.time()))
    return cur.rowcount > 0


_DECIDE = {"keep": "kept", "skip": "skipped", "undo": "undone", "post": "post_chosen"}


def _decide(c: sqlite3.Connection, mid: int, kind: str, origin: str, at: float, by: str = "", folder: str = "",
            file_todo: bool = False) -> bool:
    """A decision, added only when it changes the moment's current one (kept, skipped, undone). folder: the project
    folder it was made in. file_todo: a project file says the clip is still to review, which undoes only a decision
    made in that same folder (a moved file opened in a new folder is a new review, not an undo)."""
    detail = {"dir": _norm_path(folder)} if folder else None
    if kind == "post_chosen":
        return _event(c, f"m:{mid}", kind, origin, at, by, detail)
    cur = c.execute("SELECT kind, detail FROM events WHERE subject=? AND kind IN ('kept','skipped','undone') "
                    "ORDER BY at DESC, id DESC LIMIT 1", (f"m:{mid}",)).fetchone()
    now_kind = cur[0] if cur else ""
    if kind == now_kind or (kind == "undone" and now_kind in ("", "undone")):
        return False
    if file_todo:
        try:
            made_in = json.loads(cur[1]).get("dir", "") if cur and cur[1] else ""
        except ValueError:
            made_in = ""
        if made_in != _norm_path(folder):
            return False
    added = _event(c, f"m:{mid}", kind, origin, at, by, detail)
    if added:
        c.execute("UPDATE moments SET decision=? WHERE moment_id=?", ("" if kind == "undone" else kind, mid))
    return added


def _do_decision(c: sqlite3.Connection, snap: dict, action: str, at: float):
    kind = _DECIDE.get(action)
    if not kind:
        return
    wd = snap.get("workdir") or ""
    live = bool(snap.get("live"))
    meta = _read(os.path.join(wd, "meta.json")) if wd else None
    sid = _stream(c, wd, meta, snap.get("live") or "", "project") if wd else None
    if sid is None:
        sid = _stream_by_key_prefix(c, snap["key"].rsplit("|", 1)[0])
    if sid is None:
        return              # nothing to hang it on; catch_up reads the folder once it's saved
    d = dict(snap.get("clip") or {}, feat=snap.get("feat"))
    mid = _moment(c, sid, wd, d, snap["key"], live, (snap.get("streamer") or "").lower(), meta or {}, "project")
    _decide(c, mid, kind, "you", at, "you", wd)


# ------------------------------------------------------------------------------------------------- folders

def _sig(paths_: list) -> str:
    out = []
    for p in paths_:
        try:
            st = os.stat(p)
            out.append(f"{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            out.append("-")
    return "|".join(out)


_FOLDER_FILES = ("meta.json", "project.json", "moments.json")


def _import_dir(c: sqlite3.Connection, workdir: str, force: bool = False) -> bool:
    """Read one project folder: its stream, its moments and what you decided about them. Returns whether it was read."""
    what = "dir:" + _norm_path(workdir)
    sig = _sig([os.path.join(workdir, f) for f in _FOLDER_FILES])
    if not force:
        r = c.execute("SELECT sig FROM imports WHERE what=?", (what,)).fetchone()
        if r and r[0] == sig:
            return False
    if ON_STEP:
        ON_STEP(workdir)
    meta = _read(os.path.join(workdir, "meta.json"))
    if not isinstance(meta, dict):
        return False
    origin = "import" if _state["imp"].get("state") == "running" else "project"
    if meta.get("live"):
        moments = _read(os.path.join(workdir, "moments.json"))
        ds = [d for d in (moments or {}).get("moments") or [] if isinstance(d, dict)]
        live_id = str(meta.get("live_id") or next((d.get("live") for d in ds if d.get("live")), "") or "")
        sid = _stream(c, workdir, meta, live_id, origin)
        mtime = _mtime(os.path.join(workdir, "moments.json"))
        for d in ds:
            key = moment_key({"live": d.get("live") or live_id}, d)
            mid = _moment(c, sid, workdir, d, key, True, str(meta.get("streamer") or "").lower(), meta, origin,
                          _words_text(d.get("words")))
            _state_from_file(c, mid, d, mtime, workdir)
    else:
        sid = _stream(c, workdir, meta, "", origin)
        proj = _read(os.path.join(workdir, "project.json"))
        if isinstance(proj, dict) and isinstance(proj.get("clips"), list):
            mtime = _mtime(os.path.join(workdir, "project.json"))
            pr = {"source": proj.get("source") or meta.get("source") or ""}
            streamer = str(proj.get("streamer") or meta.get("streamer") or "").lower()
            for d in (proj.get("clips") or []) + (proj.get("gems") or []):
                if not isinstance(d, dict):
                    continue
                mid = _moment(c, sid, workdir, d, moment_key(pr, d), False, streamer, meta, origin,
                              _words_text(d.get("words")))
                _state_from_file(c, mid, d, mtime, workdir)
                if d.get("live_moment") is not None and meta.get("live_dir"):
                    # 5.8.1's link from a saved stream's clip to its live moment, resolved once both are read
                    c.execute("INSERT INTO moment_aliases(alias, moment_id, origin, at) VALUES (?,?,?,?) ON CONFLICT"
                              "(alias) DO NOTHING", (f"lm:{_norm_path(str(meta['live_dir']))}|{d['live_moment']}",
                                                     mid, origin, time.time()))
    c.execute("INSERT INTO imports(what, sig, at, kind) VALUES (?,?,?,?) ON CONFLICT(what) DO UPDATE SET "
              "sig=excluded.sig, at=excluded.at", (what, sig, time.time(), "dir"))
    return True


def _mtime(p: str) -> float:
    try:
        return round(os.path.getmtime(p), 3)
    except OSError:
        return round(time.time(), 3)


def _state_from_file(c: sqlite3.Connection, mid: int, d: dict, mtime: float, folder: str):
    kind = {"kept": "kept", "skipped": "skipped"}.get(d.get("state") or "", "undone")
    _decide(c, mid, kind, "project", mtime, "", folder, file_todo=kind == "undone")


# ------------------------------------------------------------------------------------------------- live to VOD (audit 8)

def _link(c: sqlite3.Connection, a: int, b: int, how: str, origin: str):
    if a == b:
        return
    c.execute("INSERT INTO moment_links(a, b, how, origin, at) VALUES (?,?,?,?,?) ON CONFLICT(a, b) DO NOTHING",
              (a, b, how, origin, time.time()))


def _link_saved_streams(c: sqlite3.Connection):
    """A saved stream's clip that came from a live moment (livemoments.to_vod sets live_moment, and the saved stream's
    meta.json names the live session's folder): the exact link, reusing what 5.8.1 already does. The clip carries an
    lm:<live folder>|<moment> alias; the live moment, n:<live folder>|<kind>|<moment>."""
    for alias, vod_mid in c.execute("SELECT alias, moment_id FROM moment_aliases WHERE alias LIKE 'lm:%' AND moment_id "
                                    "NOT IN (SELECT b FROM moment_links WHERE how='saved_stream')").fetchall():
        rest = alias[3:]
        folder, _, num = rest.rpartition("|")
        r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias IN (?, ?)",
                      (f"n:{folder}|hype|{num}", f"n:{folder}|gem|{num}")).fetchone()
        if r:
            _link(c, r[0], vod_mid, "saved_stream", "import")


def _link_live(c: sqlite3.Connection):
    """A live session's moments and the same moments in that broadcast's VOD (§3): both streams carry started_at, the
    same streamer, and started_at + offset within LINK_S seconds. Only fills blanks."""
    _link_saved_streams(c)
    lives = c.execute("SELECT stream_id, streamer, started_at FROM streams WHERE kind='live' AND started_at IS NOT NULL "
                      "AND streamer<>''").fetchall()
    for lsid, streamer, l0 in lives:
        vods = c.execute("""SELECT stream_id, started_at, duration FROM streams WHERE kind<>'live' AND platform<>'local'
                            AND streamer=? AND started_at IS NOT NULL AND started_at <= ?""",
                         (streamer, l0 + 86400)).fetchall()
        if not vods:
            continue
        for lmid, lpeak in c.execute("SELECT moment_id, peak FROM moments WHERE stream_id=?", (lsid,)).fetchall():
            wall = l0 + float(lpeak or 0)
            for vsid, v0, vdur in vods:
                t = wall - v0
                if t < 0 or (vdur and t > float(vdur) + LINK_S):
                    continue
                r = c.execute("SELECT moment_id, abs(peak - ?) AS dp FROM moments WHERE stream_id=? AND peak "
                              "BETWEEN ? AND ? ORDER BY dp LIMIT 1", (t, vsid, t - LINK_S, t + LINK_S)).fetchone()
                if r:
                    _link(c, lmid, r[0], "started_at", "import")


# ------------------------------------------------------------------------------------------------- versions

def _rendered_at(it: dict) -> float:
    for h in reversed(it.get("history") or []):
        if isinstance(h, dict) and h.get("outcome") == "done" and h.get("ended"):
            try:
                return float(h["ended"])
            except (TypeError, ValueError):
                pass
    try:
        return float(os.path.getmtime(it["path"]))
    except (KeyError, OSError, TypeError):
        pass
    return float(it.get("created") or time.time())


def _moment_for_key(c: sqlite3.Connection, key: str, workdir: str = "") -> Optional[int]:
    if not key:
        return None
    r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", ("k:" + key,)).fetchone()
    if r:
        return r[0]
    if workdir and os.path.isdir(workdir):
        _import_dir(c, workdir)
        r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", ("k:" + key,)).fetchone()
        if r:
            return r[0]
    return None


def _do_version(c: sqlite3.Connection, it: dict, origin: str):
    vid = str(it.get("id") or "")
    if not vid or it.get("status") != "done":
        return
    key = str(it.get("learn_key") or "")
    wd = str(it.get("workdir") or "")
    mid = _moment_for_key(c, key, wd)
    if mid is None and key:
        # the folder and its review are gone: the moment is made from what the render kept
        prefix, _, sec = key.rpartition("|")
        sid = _stream(c, wd, None) if wd else None
        sid = sid or _stream_by_key_prefix(c, prefix)
        if sid is None:
            sid = f"{'live:s' if it.get('live') else 'src:'}{prefix}"
            now = time.time()
            c.execute("INSERT INTO streams(stream_id, streamer, title, source, first_seen, last_seen, origin, "
                      "file_state) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                      (sid, str(it.get("streamer") or "").lower(), str(it.get("source_title") or ""), prefix, now,
                       now, origin, "deleted"))
        try:
            p = float(sec)
        except ValueError:
            p = 0.0
        live = bool(it.get("live"))
        d = {"start": p if live else it.get("start"), "end": p if live else it.get("end"), "peak": p,
             "title": it.get("title"), "score": it.get("score"), "feat": it.get("feat")}
        mid = _moment(c, sid, "", d, key, False, str(it.get("streamer") or "").lower(), {}, origin)
    at = _rendered_at(it)
    new = c.execute("SELECT 1 FROM versions WHERE version_id=?", (vid,)).fetchone() is None
    opts = json.dumps(it.get("opts") or {}, sort_keys=True, default=str)
    c.execute("""INSERT INTO versions(version_id, moment_id, learn_key, start, "end", platform, opts, title, path,
                 rendered_at, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(version_id) DO UPDATE SET moment_id = COALESCE(versions.moment_id, excluded.moment_id),
                   path = CASE WHEN excluded.path <> '' THEN excluded.path ELSE versions.path END""",
              (vid, mid, key, it.get("start"), it.get("end"), str(it.get("platform") or ""), opts,
               str(it.get("title") or ""), str(it.get("path") or ""), at, origin))
    if new:
        _event(c, f"v:{vid}", "rendered", origin, at)


# ------------------------------------------------------------------------------------------------- posts

def _post_origin(how: str) -> str:
    return {"studio_list": "studio", "profile": "profile", "all": "profile"}.get(how or "", "performance")


def _do_post(c: sqlite3.Connection, key: str, post: dict, origin: Optional[str] = None):
    if not isinstance(post, dict) or not post.get("platform"):
        return
    clip = post.get("clip") if isinstance(post.get("clip"), dict) else {}
    lkey = str(clip.get("key") or "")
    mid = _moment_for_key(c, lkey)
    item = str(post.get("item") or "")
    vid = item if item and c.execute("SELECT 1 FROM versions WHERE version_id=?", (item,)).fetchone() else None
    if mid is None and vid:
        r = c.execute("SELECT moment_id FROM versions WHERE version_id=?", (vid,)).fetchone()
        mid = r[0] if r else None
    origin = origin or _post_origin(str(post.get("how") or ""))
    new = c.execute("SELECT 1 FROM posts WHERE post_id=?", (key,)).fetchone() is None
    length = clip.get("length") if isinstance(clip.get("length"), (int, float)) else post.get("duration")
    c.execute("""INSERT INTO posts(post_id, platform, video_id, url, account, how, posted_at, version_id, moment_id,
                 learn_key, streamer, caption, length, state, first_seen, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(post_id) DO UPDATE SET
                   account = CASE WHEN excluded.account <> '' THEN excluded.account ELSE posts.account END,
                   url = CASE WHEN excluded.url <> '' THEN excluded.url ELSE posts.url END,
                   posted_at = COALESCE(excluded.posted_at, posts.posted_at),
                   version_id = COALESCE(posts.version_id, excluded.version_id),
                   moment_id = COALESCE(posts.moment_id, excluded.moment_id),
                   learn_key = CASE WHEN posts.learn_key = '' THEN excluded.learn_key ELSE posts.learn_key END,
                   streamer = CASE WHEN posts.streamer = '' THEN excluded.streamer ELSE posts.streamer END,
                   caption = CASE WHEN posts.caption = '' THEN excluded.caption ELSE posts.caption END,
                   length = COALESCE(posts.length, excluded.length), state = excluded.state""",
              (key, post["platform"], str(post.get("video_id") or ""), str(post.get("url") or ""),
               str(post.get("account") or ""), str(post.get("how") or ""),
               float(post["posted_at"]) if isinstance(post.get("posted_at"), (int, float)) else None, vid, mid, lkey,
               str(clip.get("streamer") or "").lower(), str(clip.get("title") or ""),
               float(length) if isinstance(length, (int, float)) else None, str(post.get("state") or ""),
               time.time(), origin))
    if new:
        pa = post.get("posted_at")
        _event(c, f"p:{key}", "posted", origin, float(pa) if isinstance(pa, (int, float)) else time.time())
    for s in post.get("snaps") or []:
        if not isinstance(s, dict) or not s.get("m"):
            continue
        c.execute("""INSERT INTO readings(post_id, milestone, t, age_h, views, likes, comments, shares, saves, via, origin)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(post_id, milestone) DO NOTHING""",
                  (key, str(s["m"]), float(s.get("t") or 0), s.get("age_h"), s.get("views"), s.get("likes"),
                   s.get("comments"), s.get("shares"), s.get("saves"), str(s.get("via") or ""),
                   "profile" if s.get("via") in ("profile", "all") else "performance"))
    td = post.get("takedown") if isinstance(post.get("takedown"), dict) else None
    last = c.execute("SELECT detail FROM events WHERE subject=? AND kind='takedown' ORDER BY at DESC, id DESC LIMIT 1",
                     (f"p:{key}",)).fetchone()
    now_v = json.loads(last[0]).get("verdict", "") if last and last[0] else ""
    if td and td.get("verdict") and td["verdict"] != now_v:
        how = str(td.get("how") or "")
        _event(c, f"p:{key}", "takedown", how if how in ("you", "studio") else "performance",
               float(td.get("at") or time.time()), "you" if how == "you" else "",
               {"verdict": td["verdict"], "why": td.get("why", "")})
    elif not td and now_v:
        _event(c, f"p:{key}", "takedown", "performance", round(time.time(), 3), "", {"verdict": ""})


# ------------------------------------------------------------------------------------------------- catch-up

def _roots() -> list:
    if _state.get("roots") is not None:
        return list(_state["roots"])
    try:
        import locations
        import paths
        return list(locations.project_roots() or [str(paths.WORKROOT)])
    except Exception:       # noqa: BLE001
        return []


def _data_file(name: str) -> str:
    return os.path.join(os.path.dirname(_state["path"]), name)


def _folders() -> list:
    out, seen = [], set()
    for root in _roots():
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for n in names:
            p = os.path.join(root, n)
            k = _norm_path(p)
            if k in seen or not os.path.isfile(os.path.join(p, "meta.json")):
                continue
            seen.add(k)
            out.append(p)
    return out


def _catch_up_all(c: sqlite3.Connection, stop_ev: Optional[threading.Event], inside: bool = False):
    """Every project folder, queue.json and performance.json whose size or time changed since the last pass, one
    transaction each: a crash part way through starts again where it stopped. Hook jobs that arrive meanwhile are
    written between folders (the first import runs below normal priority and never holds them up)."""
    imp = _state["imp"]
    folders = _folders()
    imp.update(state="running", done=0, total=len(folders) + 2, started=time.time())
    try:
        for p in folders:
            if stop_ev is not None and stop_ev.is_set():
                return
            if inside:
                _import_dir(c, p)
            else:
                with c:
                    _import_dir(c, p)
                _hooks_between(c)
            imp["done"] += 1
        for name, fn in (("queue.json", _import_queue), ("performance.json", _import_performance)):
            path = _data_file(name)
            sig = _sig([path])
            r = c.execute("SELECT sig FROM imports WHERE what=?", (name,)).fetchone()
            if not r or r[0] != sig:
                data = _read(path)
                if inside:
                    fn(c, data)
                    c.execute("INSERT INTO imports(what, sig, at, kind) VALUES (?,?,?,?) ON CONFLICT(what) DO UPDATE "
                              "SET sig=excluded.sig, at=excluded.at", (name, sig, time.time(), "file"))
                else:
                    with c:
                        fn(c, data)
                        c.execute("INSERT INTO imports(what, sig, at, kind) VALUES (?,?,?,?) ON CONFLICT(what) DO "
                                  "UPDATE SET sig=excluded.sig, at=excluded.at", (name, sig, time.time(), "file"))
            imp["done"] += 1
        if inside:
            _after_pass(c)
        else:
            with c:
                _after_pass(c)
            if _state.get("network"):
                _fill_started_at(c, stop_ev)
        imp.update(state="done", finished=time.time())
        _state["last_catch_up"] = time.time()
        _state["counts"] = _counts_quick(c)
    except Exception:
        imp.update(state="failed")
        raise


def _fill_started_at(c: sqlite3.Connection, stop_ev: Optional[threading.Event], ask: Optional[Callable] = None):
    """§5: a Twitch VOD imported without started_at gets it from Twitch's createdAt: one request per VOD, at most one
    every ASK_EVERY seconds, never repeated (a VOD Twitch didn't answer for is marked asked). A refusal is logged."""
    if ask is None:
        import twitchclips
        ask = twitchclips.created_at
    rows = c.execute("SELECT stream_id FROM streams WHERE platform='twitch' AND stream_id LIKE 'twitch:%' "
                     "AND started_at IS NULL AND started_from=''").fetchall()
    last = 0.0
    for (sid,) in rows:
        if stop_ev is not None and stop_ev.is_set():
            return
        wait = ASK_EVERY - (time.time() - last)
        if wait > 0:
            (stop_ev or threading.Event()).wait(wait)
        last = time.time()
        try:
            t = ask(sid.split(":", 1)[1])
            how = "twitch" if t else "asked"
        except Exception as e:      # noqa: BLE001
            t, how = None, "asked"
            _failed("twitch createdAt", e)
        with c:
            c.execute("UPDATE streams SET started_at=COALESCE(started_at, ?), started_from=? WHERE stream_id=?",
                      (t, how, sid))
            if t:
                _link_live(c)
        _hooks_between(c)


def _hooks_between(c: sqlite3.Connection):
    """Hook jobs waiting while a long catch-up runs are written now, so a keep or a delete isn't held up by it."""
    jobs = []
    while len(jobs) < BATCH:
        try:
            jobs.append(_q.get_nowait())
        except _queue.Empty:
            break
    if jobs:
        _run_batch(c, jobs)


def _import_queue(c: sqlite3.Connection, data):
    for it in (data or {}).get("items") or [] if isinstance(data, dict) else []:
        if isinstance(it, dict) and it.get("status") == "done":
            _do_version(c, it, "queue")


def _import_performance(c: sqlite3.Connection, data):
    posts = (data or {}).get("posts") if isinstance(data, dict) else None
    for key, post in (posts or {}).items():
        _do_post(c, key, post)


def _after_pass(c: sqlite3.Connection):
    """Posts whose moment wasn't known when they were added get it; files that are gone are marked so (§9)."""
    for pid, lkey in c.execute("SELECT post_id, learn_key FROM posts WHERE moment_id IS NULL AND learn_key<>''").fetchall():
        r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", ("k:" + lkey,)).fetchone()
        if r:
            c.execute("UPDATE posts SET moment_id=? WHERE post_id=?", (r[0], pid))
    for vid, path in c.execute("SELECT version_id, path FROM versions WHERE file_state='present'").fetchall():
        if not path or not os.path.exists(path):
            c.execute("UPDATE versions SET file_state='deleted' WHERE version_id=?", (vid,))
    for sid, wd in c.execute("SELECT stream_id, workdir FROM streams WHERE file_state='present'").fetchall():
        if not wd or not os.path.isdir(wd):
            c.execute("UPDATE streams SET file_state='deleted' WHERE stream_id=?", (sid,))
    _link_live(c)


# ------------------------------------------------------------------------------------------------- reading it back

def _read_conn() -> Optional[sqlite3.Connection]:
    path = _state.get("path") or db_path()
    if not os.path.exists(path):
        return None
    return _connect(path, readonly=True)


def _counts_quick(c: sqlite3.Connection) -> dict:
    one = lambda q: c.execute(q).fetchone()[0]       # noqa: E731
    return {"streams": one("SELECT count(*) FROM streams"), "moments": one("SELECT count(*) FROM moments"),
            "versions": one("SELECT count(*) FROM versions"), "posts": one("SELECT count(*) FROM posts"),
            "readings": one("SELECT count(*) FROM readings"), "events": one("SELECT count(*) FROM events")}


def status() -> dict:
    """What History (Phase 4) shows about the ledger. mode: off (switched off or not started), starting, ok, readonly
    (made by a newer Clip Radar), broken. import: the first import's progress (done of total)."""
    imp = dict(_state["imp"])
    return {"mode": _state["mode"] if enabled() else "off", "schema": SCHEMA, "path": _state.get("path") or "",
            "import": imp, "queued": _q.qsize(), "dropped": int(_state.get("dropped") or 0),
            "failures": int(_state.get("failures") or 0), "recovered": _state.get("recovered") or "",
            "readonly": _state.get("readonly_why") or "", "last_catch_up": _state.get("last_catch_up") or 0.0,
            "counts": dict(_state.get("counts") or {})}


def query_moments(text: str = "", streamer: str = "", stream_id: str = "", limit: int = 50) -> list:
    """Moments, newest first: words or a title (FTS5), one streamer, one stream. What History's queries are built on
    (Phase 4); the 100 ms budget at 50,000 moments is tested on it."""
    c = _read_conn()
    if c is None:
        return []
    try:
        where, args = [], []
        if text:
            terms = " ".join('"' + w.replace('"', '""') + '"' for w in re.findall(r"\w+", text))
            if not terms:
                return []
            where.append("m.moment_id IN (SELECT rowid FROM moments_fts WHERE moments_fts MATCH ?)")
            args.append(terms)
        if streamer:
            where.append("m.streamer = ?")
            args.append(streamer.lower())
        if stream_id:
            where.append("m.stream_id = ?")
            args.append(stream_id)
        q = ("SELECT m.moment_id, m.stream_id, m.streamer, m.title, m.peak, m.decision, m.game FROM moments m"
             + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY m.moment_id DESC LIMIT ?")
        rows = c.execute(q, args + [int(limit)]).fetchall()
        return [dict(zip(("moment_id", "stream_id", "streamer", "title", "peak", "decision", "game"), r)) for r in rows]
    finally:
        c.close()


def report() -> dict:
    """Counts to check the ledger against the files (the real-data check): moments per stream with kept and skipped,
    versions, posts per account, readings per post."""
    c = _read_conn()
    if c is None:
        return {}
    try:
        streams = {sid: {"moments": n, "kept": k or 0, "skipped": s or 0} for sid, n, k, s in c.execute(
            "SELECT stream_id, count(*), sum(decision='kept'), sum(decision='skipped') FROM moments GROUP BY stream_id")}
        return {"streams": streams,
                "versions": c.execute("SELECT count(*) FROM versions").fetchone()[0],
                "posts_per_account": dict(c.execute("SELECT platform || ':' || account, count(*) FROM posts "
                                                    "GROUP BY 1").fetchall()),
                "readings_per_post": dict(c.execute("SELECT post_id, count(*) FROM readings GROUP BY 1").fetchall()),
                "links": dict(c.execute("SELECT how, count(*) FROM moment_links GROUP BY 1").fetchall()),
                "dir_aliases": dict(c.execute("SELECT alias, stream_id FROM stream_aliases WHERE alias LIKE 'dir:%'"))}
    finally:
        c.close()
