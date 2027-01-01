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
  match_posts(wait)      link posts made before the ledger to a streamer, moment and version (§6, Phase 2, 6.7.0)
  set_match(...)         you confirmed or rejected one of those links or suggestions (for History, Phase 4)
  coverage(kind)         posts linked to a moment, to a streamer only, and not yet
  posted_before(...)     a clip's moment already posted: on the account it would go to (warn), or elsewhere (a note);
                         Exports, Schedule and the poster ask before a post (6.7.2), Review's "Posted before" (Phase 5)

  Hooks: each puts one job on the writer's queue and returns at once. They never raise.
    decision(pr, d, action)   keep / skip / post / undo (server.record_feedback)
    folder_saved(workdir)     a project.json, meta.json or moments.json was saved: read that folder again
    version_done(it)          a render finished (render_queue), or a finished clip leaves Exports (versions_seen)
    post_changed(key, post)   a post was added, read, or marked taken down (performance)
    post_moved(old, new)      Results › Change link moved a post to another video (performance.relink)
    posts_forgotten(keys)     Forget an account removed these posts (performance.forget)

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
import pathlib
import queue as _queue
import re
import shutil
import sqlite3
import threading
import time
from typing import Callable, Optional

import titleemotes

SCHEMA = 6
MAX_QUEUE = 10_000          # §10: beyond this, hook jobs are dropped (logged) and catch_up recovers them from the files
BATCH = 500                 # jobs written in one transaction
CATCH_UP_EVERY = 10 * 60    # seconds
BACKUPS = 3
LIVE_CLIPS_AFTER = 24 * 3600
LIVE_CLIPS_UNTIL = 60 * 86400      # Twitch keeps no broadcast longer than this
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


def _m2(c: sqlite3.Connection):
    """Version 2 (Phase 2): what a post is (posts.kind: short, or a long-form upload from Export VOD or Segments, which
    is never a moment), the stream a long-form upload is of, the cover a post was read with, what each reading is
    (readings.kind: a milestone, or a total read once past the first week, which never counts as one), a kept clip's
    post text, and the matcher's links and suggestions (§6). Every file is read again once, to fill the new columns."""
    _script(c, """
    ALTER TABLE posts ADD COLUMN kind TEXT NOT NULL DEFAULT 'short';
    ALTER TABLE posts ADD COLUMN stream_id TEXT;
    ALTER TABLE posts ADD COLUMN cover TEXT NOT NULL DEFAULT '';
    ALTER TABLE readings ADD COLUMN kind TEXT NOT NULL DEFAULT 'milestone';
    UPDATE readings SET kind = 'late_total' WHERE milestone NOT IN ('1h', '1d', '3d', '7d');
    ALTER TABLE moments ADD COLUMN post TEXT NOT NULL DEFAULT '';
    CREATE TABLE matches (
        post_id TEXT NOT NULL, level TEXT NOT NULL, target TEXT NOT NULL, confidence TEXT NOT NULL,
        evidence TEXT NOT NULL DEFAULT '', state TEXT NOT NULL, by TEXT NOT NULL DEFAULT 'auto', at REAL NOT NULL,
        PRIMARY KEY (post_id, level, target));
    CREATE INDEX matches_state ON matches(state, level);
    UPDATE imports SET sig = '';
    """, 2)


def _m3(c: sqlite3.Connection):
    """Version 3 (Phase 4, streamer pages): what you fill in about a streamer (status, notes, collaborators, who else
    clips them), the last average of their Twitch VODs' views with when it was asked for (§5: once a day), and the
    things Forget a streamer removed with "also their history" (`forgotten`: s:<stream>, a:<stream alias>, v:<version>,
    p:<post>), so reading the files again never brings them back."""
    _script(c, """
    ALTER TABLE streamers ADD COLUMN status TEXT NOT NULL DEFAULT '';
    ALTER TABLE streamers ADD COLUMN notes TEXT NOT NULL DEFAULT '';
    ALTER TABLE streamers ADD COLUMN collaborators TEXT NOT NULL DEFAULT '';
    ALTER TABLE streamers ADD COLUMN others TEXT NOT NULL DEFAULT '';
    ALTER TABLE streamers ADD COLUMN vod_views TEXT NOT NULL DEFAULT '';
    ALTER TABLE streamers ADD COLUMN changed REAL;
    CREATE INDEX streamer_log_streamer ON streamer_log(streamer, at);
    CREATE TABLE forgotten (what TEXT PRIMARY KEY, at REAL NOT NULL);
    """, 3)


def _m4(c: sqlite3.Connection):
    """Version 4 (Phase 5, History): a moment's score out of 100 as Review shows it (`quality`: graded against the
    stream's other moments; `score` is the detector's raw number), which History sorts by when a moment wasn't posted,
    and indexes for its list (a moment's row holds its words, so a list read from the table itself reads them all,
    too slow at 50,000 moments), its label filter, and a moment's decision by its id alone (History's counts look up
    a few thousand moments, and the analytics panel their streamer and game; their full rows took 20 to 50 ms), and by score (History's "Best" reads a page in that order
    instead of sorting every moment). Every folder is read again once, to fill the score; moments are labelled once
    (_label_all). Streamers you merged (`streamer_merges`: a name and the streamer it was merged into; nothing else is
    rewritten, so Split puts it back as it was) and pairs you said aren't the same streamer (`streamer_not_same`)."""
    _script(c, """
    ALTER TABLE moments ADD COLUMN quality REAL;
    CREATE INDEX moments_list ON moments(stream_id, decision, quality, first_seen, peak, game, streamer);
    CREATE INDEX labels_label ON labels(label, removed);
    CREATE INDEX moments_decision ON moments(moment_id, decision, stream_id, game, streamer);
    CREATE INDEX moments_quality ON moments(quality);
    CREATE TABLE streamer_merges (name TEXT PRIMARY KEY, kept TEXT NOT NULL, at REAL NOT NULL);
    CREATE TABLE streamer_not_same (a TEXT NOT NULL, b TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (a, b));
    UPDATE imports SET sig = '' WHERE kind <> 'labels';
    """, 4)


def _m5(c: sqlite3.Connection):
    """Version 5 (6.14.0): why you skipped a moment (`skip_why`, a key of learning.REASONS; '' when you didn't say, or
    when it isn't skipped any more) and the Clip Radar version that found it (`found_by`; '' for one found before
    6.14.0, or that you added yourself). The index holds what History's "Your picks" counts, so it reads no moment's
    full row. `viewer_moments` (6.15.0, missed.py): what viewers clipped and you added by hand, and whether Clip Radar
    had suggested it."""
    _script(c, """
    ALTER TABLE moments ADD COLUMN skip_why TEXT NOT NULL DEFAULT '';
    ALTER TABLE moments ADD COLUMN found_by TEXT NOT NULL DEFAULT '';
    CREATE INDEX moments_picks ON moments(decision, found_by, skip_why);
    CREATE TABLE viewer_moments(
        stream_id TEXT NOT NULL, start REAL NOT NULL, "end" REAL NOT NULL, title TEXT NOT NULL DEFAULT '',
        views INTEGER NOT NULL DEFAULT 0, clips INTEGER NOT NULL DEFAULT 0, found INTEGER NOT NULL DEFAULT 0,
        added INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX viewer_moments_stream ON viewer_moments(stream_id);
    """, 5)


def _m6(c: sqlite3.Connection):
    """Version 6 (6.53.0): why Clip Radar missed a viewers' moment (`why`, a key of missed.WHY; '' when it suggested it, or
    for one read before 6.53.0), its score there and what each signal gave it (JSON), kept once the video is deleted."""
    _script(c, """
    ALTER TABLE viewer_moments ADD COLUMN why TEXT NOT NULL DEFAULT '';
    ALTER TABLE viewer_moments ADD COLUMN score REAL;
    ALTER TABLE viewer_moments ADD COLUMN signals TEXT NOT NULL DEFAULT '{}';
    """, 6)


# MIGRATIONS[i] takes a ledger at version i to version i + 1. Forward only; one function each, each tested from every
# earlier version (tests/test_ledger.py).
MIGRATIONS = [_m1, _m2, _m3, _m4, _m5, _m6]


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


def _layout(path: str) -> int:
    """The ledger's PRAGMA user_version, read without changing anything; 0 when it can't be read."""
    try:
        c = sqlite3.connect(f"file:{pathlib.Path(path).as_posix()}?mode=ro", uri=True, timeout=BUSY_MS / 1000)
        try:
            return int(c.execute("PRAGMA user_version").fetchone()[0])
        finally:
            c.close()
    except (sqlite3.Error, ValueError, TypeError):
        return 0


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
    if existed and _layout(path) > SCHEMA:
        # 6.10.0: a newer Clip Radar's ledger (after going back to an older version) is looked at before anything is
        # set on it: no journal mode, no repair, no backup. It's only read.
        _state["mode"] = "readonly"
        _state["readonly_why"] = (f"This history was made by a newer Clip Radar (version {_layout(path)} of its layout). "
                                  "It's shown, not changed. Update Clip Radar to keep adding to it.")
        return None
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
        if job[0] in ("_flush", "dir_wait", "all_wait", "match_wait", "call"):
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
            if job[0] == "call":
                job[2]["error"] = e     # handed back to the caller of write(), which raises it
            else:
                _failed(f"hook {job[0]}", e)
        finally:
            if job[0] in ("dir_wait", "all_wait", "match_wait", "call"):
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
    elif kind in ("match", "match_wait"):
        _match(c, force=kind == "match_wait")
    elif kind == "set_match":
        _set_match(c, *job[1:])
    elif kind == "moved":
        _move_post(c, *job[1:])
    elif kind == "forget":
        _forget_posts(c, job[1])
    elif kind == "call":
        job[2]["out"] = job[1](c)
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
                "score", "state", "created", "post", "quality", "skipWhy", "foundBy", "manual")


def _copy(d: dict, fields) -> dict:
    for _ in range(3):
        try:
            return {k: d[k] for k in fields if k in d}
        except RuntimeError:        # changed by another thread while it was read
            continue
    return {}


def decision(pr: dict, d: dict, action: str):
    """Keep, skip, post or undo on clip d of project pr (server.record_feedback), or why it was skipped ("why",
    server.record_skip_reason). Returns at once."""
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
                "takedown", "handle", "duration", "old", "reports")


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


class Unavailable(RuntimeError):
    """The ledger can't be written: switched off, made by a newer Clip Radar, or broken."""


def write(fn: Callable[[sqlite3.Connection], object], timeout: float = 15.0):
    """Phase 4: run fn(connection) on the writer thread, in one transaction, and return what it returns (a streamer
    page's edits: you're waiting for the answer). Raises Unavailable when the ledger can't be written or didn't answer
    in time, and whatever fn raised."""
    if not _writable():
        raise Unavailable(_state.get("readonly_why") or "Clip Radar's history isn't available right now.")
    box: dict = {}
    ev = threading.Event()
    if threading.get_ident() == _state.get("writer_ident"):
        raise Unavailable("write() was called from the writer itself")
    try:
        _q.put(("call", fn, box, ev), timeout=timeout)
    except _queue.Full:
        raise Unavailable("Clip Radar's history is busy. Try again in a moment.") from None
    if not ev.wait(timeout):
        raise Unavailable("Clip Radar's history is busy. Try again in a moment.")
    if "error" in box:
        raise box["error"]
    return box.get("out")


def gone(c: sqlite3.Connection, what: str) -> bool:
    """Forgotten with a streamer's history (Phase 4): s:<stream id>, a:<stream alias>, v:<version id>, p:<post id>."""
    return c.execute("SELECT 1 FROM forgotten WHERE what=?", (what,)).fetchone() is not None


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
        # cleaned_from: an Export VOD belongs to the stream it was made from (samestream.py)
        for alias in (["live:" + live_id] if live_id else []) + (
                ["dir:" + _norm_path(str(meta["cleaned_from"]))] if meta.get("cleaned_from") else []) + (
                ["src:" + _norm_path(facts["source"])] if facts.get("kind") == "file" and facts["source"]
                and not os.path.exists(facts["source"]) else []):
            r = c.execute("SELECT stream_id FROM stream_aliases WHERE alias=?", (alias,)).fetchone()
            if r:
                sid = r[0]
                break
    if gone(c, "s:" + sid):
        return None         # Forget a streamer, with their history: never read in again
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


def _key_prefix_gone(c: sqlite3.Connection, prefix: str) -> bool:
    """A clip key's stream (its live session or source) was forgotten with its streamer's history."""
    return any(gone(c, "a:" + a) for a in ("live:" + prefix, "src:" + prefix,
                                             "src:" + _norm_path(prefix) if _is_path(prefix) else "") if a != "a:")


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
    title = titleemotes.plain(str(d.get("title") or ""))
    reason = str(d.get("reason") or "")
    post = str(d.get("post") or "")[:600]
    game = _game_at(meta or {}, peak)
    feat = json.dumps(d.get("feat"), sort_keys=True) if d.get("feat") else ""
    score = d.get("score") if isinstance(d.get("score"), (int, float)) else None
    quality = d.get("quality") if isinstance(d.get("quality"), (int, float)) and d.get("quality") > 0 else None
    first = float(d.get("created") or now) if live else now
    found_by = "" if d.get("manual") else str(d.get("foundBy") or "")[:20]
    skip_why = str(d.get("skipWhy") or "")[:20] if d.get("state") == "skipped" else ""
    if mid is None:
        cur = c.execute("""INSERT INTO moments(stream_id, kind, start, "end", peak, streamer, game, title, reason, words,
                           score, feat, first_seen, origin, post, quality, found_by, skip_why)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (sid, kind, start, end, peak, streamer, game, title, reason, words or "", score, feat, first,
                         origin, post, quality, found_by, skip_why))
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
                       score = COALESCE(?6, score), feat = CASE WHEN ?7 <> '' THEN ?7 ELSE feat END,
                       post = CASE WHEN ?9 <> '' AND post <> ?9 THEN ?9 ELSE post END,
                       quality = COALESCE(?10, quality),
                       found_by = CASE WHEN found_by = '' THEN ?11 ELSE found_by END,
                       skip_why = CASE WHEN ?12 <> '' THEN ?12 ELSE skip_why END
                     WHERE moment_id = ?8""",
                  (title, reason, words, streamer, game, score, feat, mid, post, quality,
                   found_by, skip_why))
    for alias in (("k:" + key) if key else "", num_alias):
        if alias:
            c.execute("INSERT INTO moment_aliases(alias, moment_id, origin, at) VALUES (?,?,?,?) "
                      "ON CONFLICT(alias) DO NOTHING", (alias, mid, origin, now))
    _label(c, mid)
    return mid


# ------------------------------------------------------------------------------------------------- labels (Phase 5)
#
# History's labels, more than one per moment. Automatic ones come from what detection left on the moment: the reason
# line (analysis._reason: "Laughter; chat explodes; LMFAO ×11"), the sound detector's levels in `feat` (laugh, scream,
# cheer: audio_events) and the game being played. Each label row records by='auto' or 'you'; one you remove is kept
# with removed=1, so a later pass never adds it back.

AUTO_LABELS = ("Funny", "Rage", "Unexpected", "Awkward", "Chat interaction", "Gameplay")
LABEL_RULES = 1             # bump when the rules below change: every moment is labelled again once
_CHAT_TOKENS = re.compile(r"([^\s,;]+) ×(\d+)")
LAUGH_CHATTERS = 5          # chat laughing counts as Funny when laughing is what most of chat did, by this many people
# analysis.KINDS for the emotes and words chat reacted with, as analysis._KIND_OF and emotes.POPULAR list them
_LAUGH_TOK = {"kekw", "lul", "lulw", "lol", "lmao", "lmfao", "omegalul", "icant", "kek", "kekl", "pepelaugh", "rofl",
              "xd", "dead", "😂", "🤣", "💀", "😭", "😹", "omfg", "lolw", "kekwait"}
_SHOCK_TOK = {"monkas", "wtf", "omg", "😱", "noway", "wideeyes", "holy", "🤯", "😳", "wow", "nooo", "d:", "caught",
              "jumpscare", "pausechamp", "wutface"}
_FAIL_TOK = {"threw", "throwing", "thrower", "choked", "griefed", "unlucky", "rip", "sold", "washed", "nt", "l", "ll",
             "omegaroll"}
_AWKWARD_TOK = {"???", "huh", "wdym", "confused", "🤔", "❓", "monkahmm", "hmm", "yikes", "cringe", "awkward", "erm",
                "uhh", "umm", "ick", "oof", "ayo", "weirdchamp", "😬", "😐", "😑", "🫠", "🦗", "diesofcringe", "weirdge"}
_GAME_TOK = {"clutch", "clutched", "ace", "headshot", "one tap", "1 tap", "no scope", "gg", "diff", "skill issue"}
NOT_GAMES = {"just chatting", "irl", "music", "talk shows & podcasts", "asmr", "art", "special events", "travel & outdoors",
             "food & drink", "pools, hot tubs, and beaches", "science & technology", "makers & crafting",
             "sports", "fitness & health", "beauty & body art", "politics", "animals, aquariums, and zoos", ""}
_TO_CHAT = re.compile(r"\b(?:chat|you guys|y'all|yall)\b", re.I)


def auto_labels(reason: str, feat, game: str, words: str = "") -> list:
    """The automatic labels for a moment (AUTO_LABELS, in that order). feat: the moment's detection features, a dict or
    the JSON the ledger keeps. Laughter (heard, or laughing as chat's top reaction, by LAUGH_CHATTERS people or more)
    is Funny; screaming is Rage; chat shocked, or a fail,
    is Unexpected; chat confused or an awkward moment is Awkward; the streamer talking to chat while chat spikes is Chat
    interaction; a game other than Just Chatting and the like, or chat reacting to a play, is Gameplay."""
    if isinstance(feat, str):
        try:
            feat = json.loads(feat) if feat else {}
        except ValueError:
            feat = {}
    feat = feat if isinstance(feat, dict) else {}
    r = (reason or "").lower()
    said = [(t.lower(), int(n)) for t, n in _CHAT_TOKENS.findall(reason or "")]
    toks = {t for t, _n in said}
    lvl = lambda k: float(feat.get(k) or 0) if isinstance(feat.get(k), (int, float)) else 0.0      # noqa: E731
    out = []
    if "laughter" in r or lvl("laugh") >= 0.5 or (said and said[0][0] in _LAUGH_TOK and said[0][1] >= LAUGH_CHATTERS):
        out.append("Funny")
    if "screaming" in r or lvl("scream") >= 0.5:
        out.append("Rage")
    if toks & _SHOCK_TOK or toks & _FAIL_TOK:
        out.append("Unexpected")
    if "chat confused" in r or "awkward" in r or toks & _AWKWARD_TOK:
        out.append("Awkward")
    if ("chat spike" in r or "chat explodes" in r) and _TO_CHAT.search(words or ""):
        out.append("Chat interaction")
    if (game or "").strip().lower() not in NOT_GAMES or toks & _GAME_TOK:
        out.append("Gameplay")
    return out


def _label(c: sqlite3.Connection, mid: int):
    """Bring a moment's automatic labels up to date: new ones added, ones that no longer apply taken off. A label you
    added or removed is yours and isn't touched."""
    row = c.execute("SELECT reason, feat, game, words FROM moments WHERE moment_id=?", (mid,)).fetchone()
    if not row:
        return
    want = auto_labels(*row)
    now = time.time()
    c.executemany("INSERT INTO labels(moment_id, label, by, removed, at) VALUES (?,?,'auto',0,?) "
                  "ON CONFLICT(moment_id, label) DO NOTHING", [(mid, lb, now) for lb in want])
    keep = ",".join("?" * len(want)) or "''"
    c.execute(f"DELETE FROM labels WHERE moment_id=? AND by='auto' AND removed=0 AND label NOT IN ({keep})",
              (mid, *want))


def _label_all(c: sqlite3.Connection):
    """Every moment labelled once per version of the rules (LABEL_RULES): moments from before labels existed, and
    again when the rules change. New and changed moments are labelled as they're written (_moment)."""
    what = "labels"
    r = c.execute("SELECT sig FROM imports WHERE what=?", (what,)).fetchone()
    if r and r[0] == str(LABEL_RULES):
        return
    for (mid,) in c.execute("SELECT moment_id FROM moments").fetchall():
        _label(c, mid)
    c.execute("INSERT INTO imports(what, sig, at, kind) VALUES (?,?,?,?) ON CONFLICT(what) DO UPDATE SET "
              "sig=excluded.sig, at=excluded.at", (what, str(LABEL_RULES), time.time(), "labels"))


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
    made in that same folder (a moved file opened in a new folder is a new review, not an undo). A file (by "") saved
    before the current decision says nothing about it: read late, it took back keeps and skips (issue 325)."""
    detail = {"dir": _norm_path(folder)} if folder else None
    if kind == "post_chosen":
        return _event(c, f"m:{mid}", kind, origin, at, by, detail)
    cur = c.execute("SELECT kind, detail, at FROM events WHERE subject=? AND kind IN ('kept','skipped','undone') "
                    "ORDER BY at DESC, id DESC LIMIT 1", (f"m:{mid}",)).fetchone()
    if cur and not by and at < cur[2]:
        return False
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
        # why it was skipped goes with the skip: kept after all, or back to review, it no longer applies
        c.execute("UPDATE moments SET decision=?1, skip_why=CASE WHEN ?1='skipped' THEN skip_why ELSE '' END "
                  "WHERE moment_id=?2", ("" if kind == "undone" else kind, mid))
    return added


def _do_decision(c: sqlite3.Connection, snap: dict, action: str, at: float):
    kind = _DECIDE.get(action)
    if not kind and action != "why":
        return
    wd = snap.get("workdir") or ""
    live = bool(snap.get("live"))
    meta = _read(os.path.join(wd, "meta.json")) if wd else None
    sid = _stream(c, wd, meta, snap.get("live") or "", "project") if wd else None
    if sid is None and not _key_prefix_gone(c, snap["key"].rsplit("|", 1)[0]):
        sid = _stream_by_key_prefix(c, snap["key"].rsplit("|", 1)[0])
    if sid is None:
        return              # nothing to hang it on; catch_up reads the folder once it's saved
    d = dict(snap.get("clip") or {}, feat=snap.get("feat"))
    mid = _moment(c, sid, wd, d, snap["key"], live, (snap.get("streamer") or "").lower(), meta or {}, "project")
    if action == "why":         # 6.14.0: the reason, given after the skip
        c.execute("UPDATE moments SET skip_why=? WHERE moment_id=? AND decision='skipped'",
                  (str(d.get("skipWhy") or "")[:20], mid))
        return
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


_FOLDER_FILES = ("meta.json", "project.json", "moments.json", "twitch_clips.json")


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
        for d in ds if sid else ():
            key = moment_key({"live": d.get("live") or live_id}, d)
            mid = _moment(c, sid, workdir, d, key, True, str(meta.get("streamer") or "").lower(), meta, origin,
                          _words_text(d.get("words")))
            _state_from_file(c, mid, d, mtime, workdir)
    else:
        sid = _stream(c, workdir, meta, "", origin)
        proj = _read(os.path.join(workdir, "project.json"))
        if sid and isinstance(proj, dict) and isinstance(proj.get("clips"), list):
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
            import missed
            import twitchclips
            dur = meta.get("duration")
            missed.store(c, sid, missed.of_project(proj, twitchclips.load(workdir),
                                                   float(dur) if isinstance(dur, (int, float)) else None), proj.get("missed"))
            if sid.startswith("twitch:"):       # its live recording's list is of the same clips: this one says more
                c.execute("DELETE FROM viewer_moments WHERE stream_id IN (SELECT substr(what, 7) FROM imports WHERE kind='clips' "
                          "AND sig=?)", (sid[7:],))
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
    if not vid or it.get("status") != "done" or gone(c, "v:" + vid):
        return
    key = str(it.get("learn_key") or "")
    wd = str(it.get("workdir") or "")
    mid = _moment_for_key(c, key, wd)
    if mid is None and key:
        # the folder and its review are gone: the moment is made from what the render kept
        prefix, _, sec = key.rpartition("|")
        if _key_prefix_gone(c, prefix):
            return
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


LONG_FORM = ("vod", "segment", "compilation")       # Export VOD, Segments (6.4.0) and Compilations (6.37.0) uploads: posts, never moments
MILESTONES = ("1h", "3h", "6h", "12h", "1d", "3d", "7d")     # 6.73.0: 3, 6 and 12 hours
REPORT = "report:"                   # 6.8.0: a Content report's total, "report:<export day>" (reading kind report_total)


def post_kind(post: dict) -> str:
    """short, or vod / segment / compilation: an upload from Export VOD, Segments or Compilations (performance.external_items)."""
    k = str((post.get("clip") or {}).get("kind") or "") if isinstance(post.get("clip"), dict) else ""
    return k if k in LONG_FORM else "short"


def reading_kind(post: dict, milestone: str) -> str:
    """milestone: read inside its 1 h / 1 d / 3 d / 7 d window. old_total: the one reading of a post found past its
    first week. late_total: a current total read after the 7-day window was missed (6.4.0). Only milestones are
    learned from (learning-from-views.md §7); the two totals never count as one. report_total (6.8.0): a post's total
    from a TikTok Studio Content report, kept as milestone "report:<export day>", never a milestone either."""
    if milestone in MILESTONES:
        return "milestone"
    if milestone.startswith(REPORT):
        return "report_total"
    return "old_total" if post.get("old") else "late_total"


def _cover_of(clip: dict) -> str:
    """The cover the site showed for the post (performance keeps it under /files/_views/), not a clip's own thumbnail."""
    t = str(clip.get("thumb") or "")
    return t if t.startswith("/files/_views/") else ""


def _do_post(c: sqlite3.Connection, key: str, post: dict, origin: Optional[str] = None):
    if not isinstance(post, dict) or not post.get("platform") or gone(c, "p:" + key):
        return
    clip = post.get("clip") if isinstance(post.get("clip"), dict) else {}
    kind = post_kind(post)
    lkey = str(clip.get("key") or "") if kind == "short" else ""
    mid = _moment_for_key(c, lkey)
    item = str(post.get("item") or "")
    vid = (item if kind == "short" and item and c.execute("SELECT 1 FROM versions WHERE version_id=?",
                                                         (item,)).fetchone() else None)
    if mid is None and vid:
        r = c.execute("SELECT moment_id FROM versions WHERE version_id=?", (vid,)).fetchone()
        mid = r[0] if r else None
    sid = None
    if kind != "short" and clip.get("workdir"):
        r = c.execute("SELECT stream_id FROM stream_aliases WHERE alias=?",
                      ("dir:" + _norm_path(str(clip["workdir"])),)).fetchone()
        sid = r[0] if r else None
    origin = origin or _post_origin(str(post.get("how") or ""))
    new = c.execute("SELECT 1 FROM posts WHERE post_id=?", (key,)).fetchone() is None
    length = clip.get("length") if isinstance(clip.get("length"), (int, float)) else post.get("duration")
    c.execute("""INSERT INTO posts(post_id, platform, video_id, url, account, how, posted_at, version_id, moment_id,
                 learn_key, streamer, caption, length, state, first_seen, origin, kind, stream_id, cover)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(post_id) DO UPDATE SET
                   account = CASE WHEN excluded.account <> '' THEN excluded.account ELSE posts.account END,
                   url = CASE WHEN excluded.url <> '' THEN excluded.url ELSE posts.url END,
                   posted_at = COALESCE(excluded.posted_at, posts.posted_at),
                   version_id = COALESCE(posts.version_id, excluded.version_id),
                   moment_id = CASE WHEN excluded.learn_key <> '' AND excluded.moment_id IS NOT NULL
                                    THEN excluded.moment_id ELSE COALESCE(posts.moment_id, excluded.moment_id) END,
                   learn_key = CASE WHEN posts.learn_key = '' THEN excluded.learn_key ELSE posts.learn_key END,
                   streamer = CASE WHEN posts.streamer = '' THEN excluded.streamer ELSE posts.streamer END,
                   caption = CASE WHEN posts.caption = '' THEN excluded.caption ELSE posts.caption END,
                   length = COALESCE(posts.length, excluded.length), state = excluded.state,
                   kind = excluded.kind, stream_id = COALESCE(posts.stream_id, excluded.stream_id),
                   cover = CASE WHEN excluded.cover <> '' THEN excluded.cover ELSE posts.cover END""",
              (key, post["platform"], str(post.get("video_id") or ""), str(post.get("url") or ""),
               str(post.get("account") or ""), str(post.get("how") or ""),
               float(post["posted_at"]) if isinstance(post.get("posted_at"), (int, float)) else None, vid, mid, lkey,
               str(clip.get("streamer") or "").lower(), str(clip.get("title") or ""),
               float(length) if isinstance(length, (int, float)) else None, str(post.get("state") or ""),
               time.time(), origin, kind, sid, _cover_of(clip)))
    if new:
        pa = post.get("posted_at")
        _event(c, f"p:{key}", "posted", origin, float(pa) if isinstance(pa, (int, float)) else time.time())
    for s in post.get("snaps") or []:
        if not isinstance(s, dict) or not s.get("m"):
            continue
        # a reading's numbers never change once kept; what kind of reading it is follows the files (schema 2)
        c.execute("""INSERT INTO readings(post_id, milestone, t, age_h, views, likes, comments, shares, saves, via, origin,
                     kind) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(post_id, milestone) DO UPDATE SET
                     kind = excluded.kind""",
                  (key, str(s["m"]), float(s.get("t") or 0), s.get("age_h"), s.get("views"), s.get("likes"),
                   s.get("comments"), s.get("shares"), s.get("saves"), str(s.get("via") or ""),
                   "profile" if s.get("via") in ("profile", "all") else "performance",
                   reading_kind(post, str(s["m"]))))
    for day, r in (post.get("reports") or {}).items() if isinstance(post.get("reports"), dict) else ():
        if not isinstance(r, dict):
            continue
        c.execute("""INSERT INTO readings(post_id, milestone, t, age_h, views, likes, comments, shares, saves, via, origin,
                     kind) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(post_id, milestone) DO NOTHING""",
                  (key, REPORT + str(day), float(r.get("t") or 0), None, r.get("views"), r.get("likes"),
                   r.get("comments"), r.get("shares"), None, "report", "studio", "report_total"))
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
            _match(c)
        else:
            with c:
                _after_pass(c)
            try:
                with c:
                    _match(c, between=True)     # Phase 2: posts made before the ledger, after every import
            except Exception as e:      # noqa: BLE001  a matcher failure never stops the catch-up
                _failed("match", e)
            if _state.get("network"):
                _fill_started_at(c, stop_ev)
        imp.update(state="done", finished=time.time())
        _state["last_catch_up"] = time.time()
        _state["counts"] = _counts_quick(c)
        if not inside and _state.get("network"):
            _fill_live_clips(c, stop_ev)        # after "done": the first time takes minutes, and History is ready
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


def _fill_live_clips(c: sqlite3.Connection, stop_ev: Optional[threading.Event]):
    """6.54.0: what viewers clipped of a stream recorded live, for "What it missed" (missed.of_live): once per recording,
    LIVE_CLIPS_AFTER after its last moment, when most clips have been made. imports remembers it as clips:<stream>, with
    the VOD's id ('' when Twitch no longer has one). When Twitch can't be asked, the next catch-up tries again."""
    import missed
    import twitchclips
    rows = c.execute("SELECT stream_id, streamer, started_at, (SELECT max(first_seen) FROM moments m WHERE m.stream_id = "
                     "s.stream_id) last FROM streams s WHERE kind='live' AND platform='twitch' AND started_at IS NOT NULL AND "
                     "streamer<>'' AND last BETWEEN ? AND ? AND NOT EXISTS (SELECT 1 FROM imports WHERE what = 'clips:' || s.stream_id)",
                     (time.time() - LIVE_CLIPS_UNTIL, time.time() - LIVE_CLIPS_AFTER)).fetchall()
    if not rows:
        return
    folders = {}
    for p in _folders():
        m = _read(os.path.join(p, "meta.json"))
        if isinstance(m, dict) and m.get("live") and m.get("started_at"):
            folders[(str(m.get("streamer") or "").lower(), m["started_at"])] = p
    vods: dict = {}
    for sid, who, t0, _last in rows:
        folder = folders.get((who, t0))
        if not folder:
            continue
        try:
            if who not in vods:
                if not _wait(stop_ev):
                    return
                vods[who] = twitchclips.vods_of(who)
            vod = next((v for v, a, n in vods[who] if a - 120 <= t0 < a + n), "")
            got: Optional[dict] = {}
            if vod and not c.execute("SELECT 1 FROM viewer_moments WHERE stream_id=?", (f"twitch:{vod}",)).fetchone():
                if not _wait(stop_ev):
                    return
                got = twitchclips.fetch(vod)
        except Exception as e:      # noqa: BLE001
            return _failed("twitch live clips", e)
        if got is None:
            return
        ds = [d for d in (_read(os.path.join(folder, "moments.json")) or {}).get("moments") or [] if isinstance(d, dict)]
        more = [{"start": a, "end": b} for a, b in c.execute(
            """SELECT start, "end" FROM moments WHERE stream_id=? AND found_by<>'' """, (sid,))]    # also ones you deleted
        with c:
            if got:
                rows = missed.of_live(ds, t0, got, more)
                auto = [{"start": d.get("abs_start"), "end": d.get("abs_end")} for d in ds if not d.get("manual")]
                missed.store(c, sid, rows, missed.live_reasons(folder, rows, auto + more))
            c.execute("INSERT OR REPLACE INTO imports(what, sig, at, kind) VALUES (?,?,?,'clips')", ("clips:" + sid, vod, time.time()))
        _hooks_between(c)


def _wait(stop_ev: Optional[threading.Event]) -> bool:
    """ASK_EVERY between two questions to Twitch; False when the ledger is stopping."""
    return not (stop_ev or threading.Event()).wait(ASK_EVERY)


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
    """Posts whose moment wasn't known when they were added get it; files that are gone are marked so (§9). Keeps and
    skips of yours that an older file took back before 6.52.2 (_decide) are the moment's decision again."""
    c.execute("""UPDATE moments SET decision=e.kind FROM (
                   SELECT subject, kind, by, row_number() OVER (PARTITION BY subject ORDER BY at DESC, id DESC) AS n
                   FROM events WHERE kind IN ('kept','skipped','undone')) AS e
                 WHERE e.n=1 AND e.by='you' AND e.kind<>'undone' AND e.subject='m:' || moments.moment_id
                   AND moments.decision<>e.kind""")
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
    _label_all(c)


# ------------------------------------------------------------------------------------------------- matching (§6, Phase 2)
#
# Posts made before the ledger (Studio's list, profile reads, pasted links) get a streamer, a moment and a version where
# the evidence allows. Every link is a row in `matches` with its confidence and the evidence that made it, so a rule
# that turns out wrong is undone in one query on its evidence. State: linked (by the matcher), suggested (for History to
# offer), confirmed or rejected (by you: never changed by a later run), replaced (a surer link took its place).
#
#   evidence                                                   confidence  linked?
#   the post's clip key (posts since 5.9.0)                    certain     yes
#   same length within 0.3 s and the cover is a frame of a     very_high   yes, when one rendered file fits
#     rendered file on disk
#   caption matches a kept clip's title or post text, same     high        the single best by a clear margin; else
#     streamer, posted within 14 days of the clip being kept               a suggestion
#   caption alone                                              low         never: a suggestion
#   the streamer's hashtag, @mention or channel name           high        the streamer only
#
# Two posts are never linked to each other because they share a caption: a post only ever links to a moment, a version
# or a streamer. VOD and Segments uploads (posts.kind vod / segment) are never matched.

LENGTH_S = 0.3              # a post's length and a rendered file's, at most this far apart
COVER_BITS = 10             # a cover and a frame whose 64-bit difference hashes differ in at most this many bits
KEPT_DAYS = 14              # a caption match counts only for a post made within this many days of the keep
MIN_WORDS = 3               # a title or post text shorter than this matches too many captions to go on
SUGGEST_MOST = 3
_NAME_SUFFIXES = ("clips", "clip", "vods", "vod", "live", "irl", "news", "tv")
_ON_SITE = re.compile(r"\b([\w.]+)\s+on\s+(?:twitch|youtube|kick)\b", re.I)
_TAG = re.compile(r"#([^\W_]+)", re.UNICODE)          # "#name_#other" (TikTok joins tags so) is two tags
_MENTION = re.compile(r"@([\w.]+)", re.UNICODE)
FRAME_HASHES: Optional[Callable[[str, bool], list]] = None      # tests: (path, is_image) -> [64-bit hashes]


def _thresholds() -> tuple:
    """(SURE, MAYBE, CLEAR_LEAD) from performance.py: the thresholds Find links in Studio uses."""
    try:
        import performance
        return performance.SURE, performance.MAYBE, performance.CLEAR_LEAD
    except Exception:       # noqa: BLE001
        return 0.8, 0.3, 0.25


def _words(text: str) -> list:
    """performance.words: lower-case words, hashtags included without the #."""
    return [w.lower() for w in re.findall(r"[^\W_]+(?:'[^\W_]+)?", text or "", re.UNICODE)]


def _similarity(ours: list, have: set) -> float:
    """performance.similarity on words already split: the share of our first 12 words found in theirs."""
    want = ours[:12]
    return sum(1 for w in want if w in have) / len(want) if want else 0.0


def _plain(text: str) -> str:
    """A text without its hashtags, @mentions and "(x on Twitch)": the sentence a caption would repeat."""
    text = _ON_SITE.sub(" ", text or "")
    return _MENTION.sub(" ", _TAG.sub(" ", text))


def streamer_key(name) -> str:
    """A streamer's name as the ledger compares it: no @ (a YouTube handle), lower case."""
    return str(name or "").strip().lstrip("@\uff20").lower()


def merged(c: sqlite3.Connection) -> dict:
    """{a streamer you merged: the streamer it now counts as}, followed to the end (a streamer merged into one that
    was itself merged later counts as the last). Keys and values are streamer_key()s. {} on a ledger made before
    merging (6.10.0 and older, opened read-only)."""
    try:
        direct = {streamer_key(a): streamer_key(b) for a, b in c.execute("SELECT name, kept FROM streamer_merges")}
    except sqlite3.OperationalError:
        return {}
    out = {}
    for a, b in direct.items():
        seen = {a}
        while b in direct and b not in seen:
            seen.add(b)
            b = direct[b]
        out[a] = b
    return out


def _streamer_names(c: sqlite3.Connection) -> dict:
    """{name as written in captions: the streamer it belongs to}. Every streamer on disk, without @. A channel named
    after a streamer plus clips, vod, live, irl and so on (@jasontheweenclips) belongs to that streamer."""
    raw = set()
    for q in ("SELECT name FROM streamers", "SELECT DISTINCT streamer FROM streams",
              "SELECT DISTINCT streamer FROM moments"):
        raw.update(str(r[0] or "").lstrip("@").lower() for r in c.execute(q))
    names = {n for n in raw if len(n) >= 3 and re.fullmatch(r"[\w.]+", n)}
    out = {}
    for n in sorted(names, key=len):
        base = n
        for suf in _NAME_SUFFIXES:
            if n.endswith(suf) and n[:-len(suf)] in names:
                base = out.get(n[:-len(suf)], n[:-len(suf)])
                break
        out[n] = base
    return out


def _one_streamer(a: str, b: str, mg: dict) -> bool:
    a, b = streamer_key(a), streamer_key(b)
    return a == b or mg.get(a, a) == mg.get(b, b)


def canon_streamer(name: str, names: dict) -> str:
    n = str(name or "").lstrip("@").lower()
    return names.get(n, n)


def streamers_in(caption: str, names: dict) -> dict:
    """{streamer: (strength, how)} for the streamers a caption names. 3: an @mention, a "#<name>clips"-style hashtag
    or "<name> on Twitch"; 2: the streamer's own hashtag; 1: the caption starts with the channel name."""
    found: dict = {}

    def hit(who: str, strength: int, how: str):
        if who and strength > found.get(who, (0, ""))[0]:
            found[who] = (strength, how)

    text = caption or ""
    for m in _MENTION.finditer(text):
        n = m.group(1).lower().rstrip(".")
        if n in names:
            hit(names[n], 3, "mention")
    for m in _ON_SITE.finditer(text):
        n = m.group(1).lower()
        if n in names:
            hit(names[n], 3, "on_site")
    for m in _TAG.finditer(text):
        n = m.group(1).lower()
        if n in names:
            hit(names[n], 3 if names[n] != n else 2, "own_tag" if names[n] != n else "hashtag")
            continue
        for suf in _NAME_SUFFIXES:
            if n.endswith(suf) and n[:-len(suf)] in names:
                hit(names[n[:-len(suf)]], 3, "own_tag")
                break
    first = _words(_plain(text))[:1]
    if first and first[0] in names:
        hit(names[first[0]], 1, "first_word")
    return found


def frame_hashes(path: str, image: bool) -> list:
    """64-bit difference hashes of a centred square of an image, or of a video's frames twice a second, from FFmpeg's
    9x8 grey pixels (no imaging library needed). [] when FFmpeg can't read it."""
    if FRAME_HASHES is not None:
        return FRAME_HASHES(path, image)
    import subprocess
    try:
        import engine
        exe = engine.which("ffmpeg")
    except Exception:       # noqa: BLE001
        exe = shutil.which("ffmpeg")
    if not exe or not os.path.isfile(path):
        return []
    vf = ("" if image else "fps=2,") + "crop='min(iw,ih)':'min(iw,ih)',scale=9:8:flags=area,format=gray"
    try:
        out = subprocess.run([exe, "-v", "error", "-nostdin", "-i", path, "-vf", vf, "-f", "rawvideo", "-"],
                             capture_output=True, timeout=180,
                             creationflags=0x08000000 if os.name == "nt" else 0).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    hashes = []
    for i in range(0, len(out) - 71, 72):
        px = out[i:i + 72]
        h = 0
        for row in range(8):
            for x in range(8):
                h = (h << 1) | (px[row * 9 + x] > px[row * 9 + x + 1])
        hashes.append(h)
    return hashes


def _cover_path(cover: str) -> str:
    m = re.match(r"^/files/_views/([\w.-]+)$", cover or "")
    return os.path.join(os.path.dirname(_state["path"]), "performance", "thumbs", m.group(1)) if m else ""


def _decided(c: sqlite3.Connection, pid: str, level: str) -> tuple:
    """(confirmed target or None, rejected targets) for one post and level."""
    conf, rej = None, set()
    for target, state in c.execute("SELECT target, state FROM matches WHERE post_id=? AND level=? AND state IN "
                                   "('confirmed','rejected')", (pid, level)):
        if state == "confirmed":
            conf = target
        else:
            rej.add(target)
    return conf, rej


def _put_match(c: sqlite3.Connection, pid: str, level: str, target, confidence: str, evidence: dict,
               state: str) -> bool:
    """A link or a suggestion, unless you already decided about that target (never changed by a later run)."""
    target = str(target)
    row = c.execute("SELECT state FROM matches WHERE post_id=? AND level=? AND target=?", (pid, level, target)).fetchone()
    if row and (row[0] in ("confirmed", "rejected") or (row[0] == "linked" and state == "suggested")):
        return False
    c.execute("""INSERT INTO matches(post_id, level, target, confidence, evidence, state, by, at) VALUES (?,?,?,?,?,?,?,?)
                 ON CONFLICT(post_id, level, target) DO UPDATE SET confidence=excluded.confidence,
                   evidence=excluded.evidence, state=excluded.state, at=excluded.at""",
              (pid, level, target, confidence, json.dumps(evidence, sort_keys=True), state, "auto", time.time()))
    if state == "linked" and confidence != "certain":       # a certain link is the post's own key: no news
        _event(c, f"p:{pid}", f"matched_{level}", "match", time.time(), "",
               dict(evidence, target=target, confidence=confidence))
    return True


def _clear_suggestions(c: sqlite3.Connection, pid: str, level: str):
    c.execute("DELETE FROM matches WHERE post_id=? AND level=? AND state='suggested'", (pid, level))


def _match_sig(c: sqlite3.Connection) -> str:
    return ":".join(str(c.execute(q).fetchone()[0]) for q in (
        "SELECT count(*) FROM posts", "SELECT coalesce(max(first_seen), 0) FROM posts",
        "SELECT count(*) FROM posts WHERE cover<>''", "SELECT count(*) FROM posts WHERE streamer<>''",
        "SELECT count(*) FROM posts WHERE moment_id IS NOT NULL", "SELECT count(*) FROM moments",
        "SELECT count(*) FROM moments WHERE decision='kept'", "SELECT count(*) FROM versions",
        "SELECT count(*) FROM versions WHERE file_state='present'", "SELECT count(*) FROM streamers",
        "SELECT count(*) FROM matches WHERE by='you'",
        "SELECT count(*) || '/' || coalesce(max(at), 0) FROM streamer_merges"))     # merging or splitting runs it again


_POST_COLS = ("SELECT post_id, platform, account, posted_at, version_id, moment_id, learn_key, streamer, caption, "
              "length, cover FROM posts WHERE kind='short'")


def _match(c: sqlite3.Connection, force: bool = False, between: bool = False) -> dict:
    """match_posts' work, on the writer's connection. Only fills blanks. Returns what it did. between: a long pass (the
    first, reading every rendered file once) commits as it goes and writes the hook jobs waiting meanwhile."""
    sig = _match_sig(c)
    if not force:
        r = c.execute("SELECT sig FROM imports WHERE what='match'").fetchone()
        if r and r[0] == sig:
            return {"skipped": True}
    done = {"certain": 0, "streamer": 0, "version": 0, "moment": 0, "suggested": 0}
    names = _streamer_names(c)
    # streamers you merged: compared as one, but each post keeps its own name, so Split hands it back
    mg = merged(c)
    # long-form uploads are posts, never moments: anything the matcher made for one is taken back
    c.execute("DELETE FROM matches WHERE by='auto' AND post_id IN (SELECT post_id FROM posts WHERE kind<>'short')")
    # a surer link took a matcher link's place (a post later claimed by its own clip): the old one says so
    c.execute("""UPDATE matches SET state='replaced' WHERE state='linked' AND level='moment' AND by='auto' AND EXISTS
                 (SELECT 1 FROM posts p WHERE p.post_id=matches.post_id AND p.moment_id IS NOT NULL
                  AND CAST(p.moment_id AS TEXT)<>matches.target)""")
    posts = c.execute(_POST_COLS).fetchall()

    # 1. certain: the clip key the post was made with
    for pid, _pl, _ac, _at, _vid, mid, lkey, *_ in posts:
        if mid is not None and lkey and c.execute("SELECT 1 FROM matches WHERE post_id=? AND level='moment' AND "
                                                  "target=?", (pid, str(mid))).fetchone() is None:
            _put_match(c, pid, "moment", mid, "certain", {"rule": "key"}, "linked")
            done["certain"] += 1

    # 2. streamers first (check A: most of what old posts can get)
    for pid, _pl, _ac, _at, _vid, _mid, _lk, streamer, caption, *_ in posts:
        conf, rej = _decided(c, pid, "streamer")
        if conf is not None or streamer:
            continue
        _clear_suggestions(c, pid, "streamer")
        hits = {k: v for k, v in streamers_in(caption, names).items() if k not in rej}
        if not hits:
            continue
        top = max(v[0] for v in hits.values())
        best = sorted(k for k, v in hits.items() if v[0] == top)
        if len({mg.get(k, k) for k in best}) == 1:     # one streamer, or names you merged into one
            best = best[:1]
        if len(best) == 1:
            ev = {"rule": "caption_names", "how": hits[best[0]][1], "strength": top}
            if _put_match(c, pid, "streamer", best[0], "high", ev, "linked"):
                c.execute("UPDATE posts SET streamer=? WHERE post_id=? AND streamer=''", (best[0], pid))
                done["streamer"] += 1
        else:
            for k in best:
                if _put_match(c, pid, "streamer", k, "low", {"rule": "caption_names", "how": hits[k][1],
                                                              "strength": top, "tied": len(best)}, "suggested"):
                    done["suggested"] += 1

    # 3. moments: a rendered file's length and cover, then captions
    _match_covers(c, c.execute(_POST_COLS + " AND moment_id IS NULL").fetchall(), names, done, between)
    _match_captions(c, c.execute(_POST_COLS + " AND moment_id IS NULL").fetchall(), names, done)
    c.execute("INSERT INTO imports(what, sig, at, kind) VALUES ('match', ?, ?, 'match') ON CONFLICT(what) DO UPDATE "
              "SET sig=excluded.sig, at=excluded.at", (_match_sig(c), time.time()))
    return done


def _file_frames(c: sqlite3.Connection, path: str) -> list:
    """A rendered file's frame hashes, kept in `imports` so each file is decoded once (until it changes)."""
    what = "frames:" + _norm_path(path)
    sig = _sig([path])
    r = c.execute("SELECT sig FROM imports WHERE what=?", (what,)).fetchone()
    if r and r[0].startswith(sig + "|"):
        return [int(h, 16) for h in r[0].split("|", 1)[1].split(",") if h]
    hashes = frame_hashes(path, False) if os.path.isfile(path) else []
    c.execute("INSERT INTO imports(what, sig, at, kind) VALUES (?,?,?,'frames') ON CONFLICT(what) DO UPDATE SET "
              "sig=excluded.sig, at=excluded.at", (what, sig + "|" + ",".join(f"{h:x}" for h in hashes), time.time()))
    return hashes


def _match_covers(c: sqlite3.Connection, posts: list, names: dict, done: dict, between: bool = False):
    """Very high: the post's length within LENGTH_S of a rendered file still on disk, and its cover one of that file's
    frames. Linked when exactly one file fits; several give suggestions. A cover is compared with the same files
    once, and a file is decoded once (_file_frames)."""
    for pid, _pl, _ac, posted, _vid, _mid, _lk, _st, _cap, length, cover in posts:
        if length is None or not cover:
            continue
        conf, rej = _decided(c, pid, "version")
        if conf is not None:
            continue
        rows = [r for r in c.execute("""SELECT version_id, moment_id, path, rendered_at FROM versions
                                         WHERE file_state='present' AND path<>'' AND moment_id IS NOT NULL
                                         AND abs(("end" - start) - ?) <= ?""", (float(length), LENGTH_S)).fetchall()
                if r[0] not in rej and (posted is None or r[3] is None or float(posted) >= float(r[3]) - 600)]
        if not rows:
            continue
        what = "cover:" + pid
        sig = ",".join(sorted(r[0] for r in rows))
        r = c.execute("SELECT sig FROM imports WHERE what=?", (what,)).fetchone()
        if r and r[0] == sig:
            continue
        cpath = _cover_path(cover)
        want = frame_hashes(cpath, True) if cpath else []
        hits = []
        if want:
            for version_id, mid, path, _ in rows:
                frames = _file_frames(c, path)
                bits = min((bin(want[0] ^ h).count("1") for h in frames), default=64)
                if bits <= COVER_BITS:
                    hits.append((bits, version_id, mid))
        c.execute("INSERT INTO imports(what, sig, at, kind) VALUES (?,?,?,'cover') ON CONFLICT(what) DO UPDATE SET "
                  "sig=excluded.sig, at=excluded.at", (what, sig, time.time()))
        if between:
            c.commit()              # decoding files is slow: keep what's done, and let waiting hooks through
            _hooks_between(c)
        hits.sort()
        if len(hits) == 1:
            bits, version_id, mid = hits[0]
            ev = {"rule": "length_cover", "bits": bits, "length": length}
            _put_match(c, pid, "version", version_id, "very_high", ev, "linked")
            _put_match(c, pid, "moment", mid, "very_high", dict(ev, version=version_id), "linked")
            c.execute("UPDATE posts SET version_id=COALESCE(version_id, ?), moment_id=COALESCE(moment_id, ?) "
                      "WHERE post_id=?", (version_id, mid, pid))
            _streamer_from_moment(c, pid, mid, names)
            done["version"] += 1
        else:
            for bits, version_id, _mid in hits[:SUGGEST_MOST]:
                if _put_match(c, pid, "version", version_id, "very_high",
                              {"rule": "length_cover", "bits": bits, "tied": len(hits)}, "suggested"):
                    done["suggested"] += 1


def _streamer_from_moment(c: sqlite3.Connection, pid: str, mid, names: dict):
    r = c.execute("SELECT streamer FROM moments WHERE moment_id=?", (mid,)).fetchone()
    if r and r[0]:
        c.execute("UPDATE posts SET streamer=? WHERE post_id=? AND streamer=''", (canon_streamer(r[0], names), pid))


def _kept_moments(c: sqlite3.Connection, names: dict) -> list:
    """Kept or rendered moments with enough text to match on: (moment_id, streamer, [word lists], (from, until)), the
    window a post of it can fall in. From: when the moment happened (stream start + peak), when you kept it, or its
    first render, whichever is first. Until: KEPT_DAYS after the latest of those. With only the project file's save
    time to go on, KEPT_DAYS either side of it.

    A text another moment also has is a template, not this clip's own words, and isn't matched on: Clip Radar's post
    texts are written from a few phrases ("Nobody saw this coming 😳 Did you expect that? (x on Twitch)"), so on the
    owner's data they matched dozens of clips equally (Phase 2's real-data check)."""
    seen: dict = {}
    for title, post in c.execute("SELECT title, post FROM moments"):
        for w in {tuple(_words(title)[:12]), tuple(_words(_plain(post))[:12])}:
            if w:
                seen[w] = seen.get(w, 0) + 1
    out = []
    rows = c.execute("""SELECT m.moment_id, m.streamer, m.title, m.post, m.peak, s.started_at,
                          (SELECT min(at) FROM events e WHERE e.subject='m:' || m.moment_id
                             AND e.kind IN ('kept','post_chosen') AND e.by='you'),
                          (SELECT min(at) FROM events e WHERE e.subject='m:' || m.moment_id AND e.kind='kept'),
                          (SELECT min(rendered_at) FROM versions v WHERE v.moment_id=m.moment_id),
                          (SELECT max(rendered_at) FROM versions v WHERE v.moment_id=m.moment_id)
                        FROM moments m LEFT JOIN streams s ON s.stream_id=m.stream_id
                        WHERE m.decision='kept' OR m.moment_id IN (SELECT moment_id FROM versions)""").fetchall()
    day = 86400.0
    for mid, streamer, title, post, peak, started, by_you, kept_file, r0, r1 in rows:
        texts = [w for w in (_words(title), _words(_plain(post)))
                 if len(w) >= MIN_WORDS and seen.get(tuple(w[:12]), 0) <= 1]
        if not texts:
            continue
        wall = float(started) + float(peak or 0) if started is not None else None
        precise = [t for t in (wall, by_you, r0) if t is not None]
        if precise:
            lo = min(precise) - 3600
            hi = max(t for t in (wall, by_you, r1) if t is not None) + KEPT_DAYS * day
        elif kept_file is not None:
            lo, hi = kept_file - KEPT_DAYS * day, kept_file + KEPT_DAYS * day
        else:
            lo = hi = None
        out.append((mid, canon_streamer(streamer, names), texts, (lo, hi)))
    return out


def _match_captions(c: sqlite3.Connection, posts: list, names: dict, done: dict):
    """High: the caption repeats a kept clip's title or post text, the post is of the same streamer and was made in the
    moment's window. Linked only when it's the single best by a clear margin and no other post on the same account
    has that moment as its own pick; otherwise, and for a caption match alone, suggestions. A caption matches at
    performance.SURE, the strong-match threshold Find links in Studio uses, for a suggestion as for a link: across
    every kept clip, a weaker overlap is chance (on the owner's data, MAYBE offered something for 851 of 947 posts)."""
    sure, _maybe, lead = _thresholds()
    moments = _kept_moments(c, names)
    mg = merged(c)
    picks: dict = {}
    for pid, platform, account, posted, _vid, _mid, _lk, streamer, caption, *_ in posts:
        conf, rej = _decided(c, pid, "moment")
        if conf is not None:
            continue
        _clear_suggestions(c, pid, "moment")
        have = set(_words(caption))
        if not have:
            continue
        cands = []
        for mid, mstreamer, texts, (lo, hi) in moments:
            if str(mid) in rej:
                continue
            sim = max(_similarity(t, have) for t in texts)
            if sim < sure:
                continue
            same = bool(streamer) and _one_streamer(streamer, mstreamer, mg)
            when = posted is not None and lo is not None and lo <= float(posted) <= hi
            cands.append({"mid": mid, "sim": round(sim, 2), "high": sim >= sure and same and when,
                          "same_streamer": same, "in_window": when})
        if not cands:
            continue
        cands.sort(key=lambda x: (-x["high"], -x["sim"], x["mid"]))
        highs = [x for x in cands if x["high"]]
        runner = max((x["sim"] for x in cands[1:]), default=0.0)
        if len(highs) == 1 and highs[0]["sim"] - runner >= lead:
            picks[pid] = (highs[0], (platform, account), cands)
        else:
            _suggest(c, pid, cands, done)
    owners: dict = {}
    for pid, (best, acct, _cands) in picks.items():
        owners.setdefault((best["mid"], acct), []).append(pid)
    for pid, (best, acct, cands) in picks.items():
        if len(owners[(best["mid"], acct)]) > 1:
            _suggest(c, pid, cands, done)           # one moment, two posts on one account: offered, not linked
            continue
        ev = {"rule": "caption", "sim": best["sim"], "same_streamer": True, "in_window": True}
        if _put_match(c, pid, "moment", best["mid"], "high", ev, "linked"):
            c.execute("UPDATE posts SET moment_id=COALESCE(moment_id, ?) WHERE post_id=?", (best["mid"], pid))
            _streamer_from_moment(c, pid, best["mid"], names)
            done["moment"] += 1


def _suggest(c: sqlite3.Connection, pid: str, cands: list, done: dict):
    for x in cands[:SUGGEST_MOST]:
        ev = {"rule": "caption" if x["high"] else "caption_only", "sim": x["sim"],
              "same_streamer": x["same_streamer"], "in_window": x["in_window"]}
        if _put_match(c, pid, "moment", x["mid"], "high" if x["high"] else "low", ev, "suggested"):
            done["suggested"] += 1


_LEVEL_COL = {"streamer": "streamer", "moment": "moment_id", "version": "version_id"}


def _set_match(c: sqlite3.Connection, pid: str, level: str, target: str, state: str, at: float):
    """You confirmed or rejected a link or a suggestion (History, Phase 4). A confirmed target becomes the post's, and
    the matcher's other links and suggestions at that level are replaced. A rejected one is taken off the post if it
    was its, and never offered again."""
    if c.execute("SELECT 1 FROM posts WHERE post_id=?", (pid,)).fetchone() is None:
        return
    row = c.execute("SELECT confidence, evidence FROM matches WHERE post_id=? AND level=? AND target=?",
                    (pid, level, target)).fetchone()
    c.execute("""INSERT INTO matches(post_id, level, target, confidence, evidence, state, by, at) VALUES (?,?,?,?,?,?,?,?)
                 ON CONFLICT(post_id, level, target) DO UPDATE SET state=excluded.state, by='you', at=excluded.at""",
              (pid, level, target, row[0] if row else "you", row[1] if row else "", state, "you", at))
    _event(c, f"p:{pid}", f"match_{state}", "you", at, "you", {"level": level, "target": target})
    col = _LEVEL_COL[level]
    val = int(target) if level == "moment" else target
    if state == "confirmed":
        c.execute("UPDATE matches SET state='replaced' WHERE post_id=? AND level=? AND target<>? AND by='auto'",
                  (pid, level, target))
        c.execute(f"UPDATE posts SET {col}=? WHERE post_id=?", (val, pid))
        if level == "version":
            r = c.execute("SELECT moment_id FROM versions WHERE version_id=?", (target,)).fetchone()
            if r and r[0] is not None:
                c.execute("UPDATE posts SET moment_id=? WHERE post_id=?", (r[0], pid))
    else:
        empty = "''" if level == "streamer" else "NULL"
        c.execute(f"UPDATE posts SET {col}={empty} WHERE post_id=? AND {col}=?", (pid, val))


def _move_post(c: sqlite3.Connection, old: str, new: str, at: float):
    """performance.relink: the post is another video. Its links and your decisions about them go with it; its readings
    were of the other video and start over, as in performance.json."""
    if old == new:
        return
    cur = c.execute("SELECT * FROM posts WHERE post_id=?", (old,))
    row = cur.fetchone()
    if row is None:
        return
    was = dict(zip([d[0] for d in cur.description], row))
    if c.execute("SELECT 1 FROM posts WHERE post_id=?", (new,)).fetchone() is None:
        c.execute("UPDATE posts SET post_id=?, video_id=?, url='', account='', how='pasted' WHERE post_id=?",
                  (new, new.split(":", 1)[-1], old))
    else:
        c.execute("""UPDATE posts SET version_id=COALESCE(version_id, ?), moment_id=COALESCE(moment_id, ?),
                       learn_key=CASE WHEN learn_key='' THEN ? ELSE learn_key END,
                       streamer=CASE WHEN streamer='' THEN ? ELSE streamer END WHERE post_id=?""",
                  (was["version_id"], was["moment_id"], was["learn_key"], was["streamer"], new))
        c.execute("DELETE FROM posts WHERE post_id=?", (old,))
    c.execute("DELETE FROM readings WHERE post_id=?", (old,))
    c.execute("UPDATE OR IGNORE matches SET post_id=? WHERE post_id=?", (new, old))
    c.execute("DELETE FROM matches WHERE post_id=?", (old,))
    _event(c, f"p:{new}", "relinked", "you", at, "you", {"from": old})


def _forget_posts(c: sqlite3.Connection, keys: list):
    """performance.forget: these posts, their readings, links and events are deleted. Moments and versions stay."""
    for k in keys:
        for q in ("DELETE FROM readings WHERE post_id=?", "DELETE FROM matches WHERE post_id=?",
                  "DELETE FROM posts WHERE post_id=?"):
            c.execute(q, (k,))
        c.execute("DELETE FROM events WHERE subject=?", (f"p:{k}",))


def match_posts(wait: bool = False, timeout: float = 120.0) -> bool:
    """Link posts made before the ledger to their streamer, moment and version where the evidence allows (§6). Runs on
    the writer after every import and after each Studio read (performance.from_studio). Never raises."""
    if not _writable():
        return False
    if not wait or threading.get_ident() == _state.get("writer_ident"):
        return _put(("match",))
    ev = threading.Event()
    try:
        _q.put(("match_wait", ev), timeout=timeout)
    except _queue.Full:
        return False
    return ev.wait(timeout)


def set_match(post_id: str, level: str, target, state: str):
    """You confirmed (state "confirmed") or rejected ("rejected") a post's link to a streamer, moment or version."""
    if post_id and level in _LEVEL_COL and state in ("confirmed", "rejected") and _writable():
        _guard("hook match", lambda: _put(("set_match", str(post_id), level, str(target), state, time.time())))


def post_moved(old: str, new: str):
    """performance.relink moved a post to another video."""
    if old and new and old != new and _writable():
        _guard("hook relink", lambda: _put(("moved", str(old), str(new), time.time())))


def posts_forgotten(keys: list):
    """performance.forget removed these posts (an account's, or all)."""
    keys = [str(k) for k in keys or [] if k]
    if keys and _writable():
        _guard("hook forget", lambda: _put(("forget", keys)))


def coverage(kind: str = "short") -> dict:
    """The coverage line History shows (§6): posts of a kind linked to a moment, to a streamer only, and not yet, and
    how many have suggestions waiting. VOD and Segments uploads are counted apart (kind vod / segment)."""
    c = _read_conn()
    if c is None:
        return {}
    try:
        n, moment, streamer = c.execute(
            "SELECT count(*), sum(moment_id IS NOT NULL), sum(moment_id IS NULL AND streamer<>'') FROM posts "
            "WHERE kind=?", (kind,)).fetchone()
        sugg = c.execute("SELECT count(DISTINCT m.post_id) FROM matches m JOIN posts p ON p.post_id=m.post_id "
                         "WHERE m.state='suggested' AND p.kind=?", (kind,)).fetchone()[0]
        n, moment, streamer = n or 0, moment or 0, streamer or 0
        return {"posts": n, "moment": moment, "streamer_only": streamer, "none": n - moment - streamer,
                "with_suggestions": sugg or 0}
    finally:
        c.close()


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


# ------------------------------------------------------------------------------------------------- already posted (6.7.2)

SITE = {"tiktok": "tiktok", "shorts": "youtube", "youtube": "youtube"}     # poster's platform names -> the ledger's
SITE_NAME = {"tiktok": "TikTok", "youtube": "YouTube"}


def _moments_of(c: sqlite3.Connection, learn_key: str = "", version_id: str = "", moment_id=None) -> list:
    """The moment a clip is of (by its key, else by its render), and the moments linked to it (a live moment and the
    same moment in the VOD: one moment, two streams)."""
    mid = moment_id
    if mid is None and learn_key:
        r = c.execute("SELECT moment_id FROM moment_aliases WHERE alias=?", ("k:" + learn_key,)).fetchone()
        mid = r[0] if r else None
    if mid is None and version_id:
        r = c.execute("SELECT moment_id FROM versions WHERE version_id=?", (version_id,)).fetchone()
        mid = r[0] if r else None
    if mid is None:
        return []
    out = [int(mid)]
    for a, b in c.execute("SELECT a, b FROM moment_links WHERE a=? OR b=?", (mid, mid)):
        out.append(b if a == mid else a)
    return list(dict.fromkeys(out))


def account_for(c: sqlite3.Connection, site: str) -> str:
    """The account a post on this site would go to: Clip Radar uploads in your signed-in browser and only learns the
    account from the post's first reading, so it's the account your newest post there went to."""
    r = c.execute("SELECT account FROM posts WHERE platform=? AND account<>'' ORDER BY coalesce(posted_at, first_seen) "
                  "DESC LIMIT 1", (site,)).fetchone()
    return r[0] if r else ""


def short_views(n) -> str:
    """41k, 1.2M, 950: how views are said in a sentence."""
    n = float(n or 0)
    for div, unit in ((1e6, "M"), (1e3, "k")):
        if n >= div:
            v = n / div
            return (f"{v:.1f}".rstrip("0").rstrip(".") if v < 10 else f"{v:.0f}") + unit
    return f"{n:.0f}"


def day_text(t: Optional[float], now: Optional[float] = None) -> str:
    """3 Dec, or 3 Dec 2025 for another year."""
    if not t:
        return ""
    lt, ln = time.localtime(t), time.localtime(now if now is not None else time.time())
    return f"{lt.tm_mday} {time.strftime('%b', lt)}" + (f" {lt.tm_year}" if lt.tm_year != ln.tm_year else "")


def _said(p: dict, where: str, now: Optional[float]) -> str:
    bits = [f"Posted {where}" + (f" on {day_text(p['posted_at'], now)}" if p.get("posted_at") else "")]
    if p.get("gone"):
        bits.append("since deleted")
    elif p.get("views") is not None:
        bits.append(f"{short_views(p['views'])} views")
    return ", ".join(bits)


def posted_before(platform: str, learn_key: str = "", version_id: str = "", moment_id=None, account: str = "",
                  now: Optional[float] = None) -> dict:
    """6.7.2 (plan §8): has this clip's moment been posted already? platform: where it's about to go (tiktok, shorts or
    youtube). The moment comes from the clip's key, its render (version_id) or moment_id, with Phase 2's links (a post
    made before the ledger counts once the matcher linked it). account: the account it would go to, else the one the
    newest post on that site went to (account_for).

    Returns {"moment", "account", "warn": [post], "note": [post], "text", "note_text", "this_clip"}: warn, posts of the moment on that
    account (a post not read yet, with no account, counts as yours when the site has one account); note, posts of it
    anywhere else, or deleted since. text: "Posted on this account on 3 Dec, 41k views" for the newest one to warn
    about, "" when there's none. this_clip: every post warned about was made from this very render (version_id): the clip
    is posted already, not another take of its moment. Each post: {post_id, platform, account, posted_at, views, url,
    gone, this_clip}. {} when the
    ledger isn't there or can't be read: never raises, never blocks."""
    site = SITE.get(str(platform or "").lower(), str(platform or "").lower())
    try:
        c = _read_conn()
    except sqlite3.Error:
        return {}
    if c is None:
        return {}
    try:
        mids = _moments_of(c, str(learn_key or ""), str(version_id or ""), moment_id)
        acct = account or account_for(c, site)
        out = {"moment": mids[0] if mids else None, "account": acct, "warn": [], "note": [], "text": "", "note_text": ""}
        if not mids:
            return out
        accounts = {r[0] for r in c.execute("SELECT DISTINCT account FROM posts WHERE platform=? AND account<>''", (site,))}
        rows = c.execute(
            f"SELECT p.post_id, p.platform, p.account, p.posted_at, p.url, p.state, p.version_id, (SELECT max(views) FROM readings r "
            f"WHERE r.post_id=p.post_id) FROM posts p WHERE p.kind='short' AND p.moment_id IN "
            f"({','.join('?' * len(mids))}) ORDER BY coalesce(p.posted_at, p.first_seen) DESC", mids).fetchall()
        for pid, plat, ac, at, url, state, vid, views in rows:
            post = {"post_id": pid, "platform": plat, "account": ac, "posted_at": at, "url": url,
                    "views": views, "gone": state == "gone", "this_clip": bool(version_id) and vid == str(version_id)}
            mine = plat == site and (ac == acct if ac else (not acct or accounts <= {acct}))
            (out["warn"] if mine and not post["gone"] else out["note"]).append(post)
        out["this_clip"] = bool(out["warn"]) and all(p["this_clip"] for p in out["warn"])
        if out["warn"]:
            more = len(out["warn"]) - 1
            out["text"] = _said(out["warn"][0], "on this account", now) + (f" (and {more} more time{'s' if more > 1 else ''})"
                                                                          if more else "")
        if out["note"]:
            p = out["note"][0]
            where = (f"on {SITE_NAME.get(p['platform'], p['platform'])}" if p["platform"] != site else
                     "on this account" if p.get("gone") and (p["account"] == acct or not p["account"]) else
                     f"on another {SITE_NAME.get(site, site)} account")
            more = len(out["note"]) - 1
            out["note_text"] = _said(p, where, now) + (f" (and {more} more)" if more else "")
        return out
    except sqlite3.Error as e:
        _failed("posted_before", e)
        return {}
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
