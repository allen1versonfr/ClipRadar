"""
The lasting record of moments, versions and posts (Clip Intelligence, docs/plans/clip-intelligence-primary.md).

6.0.0 holds only the moment key, so everything that names a moment builds it the same way, and the check that the
SQLite the app is packaged with can search text (FTS5), which the ledger's search needs.

  moment_key(pr, d)    "<live session or source>|<second>" for clip d of project pr
  fts5_check()         (ok, detail): one full-text query in an in-memory database
"""

from __future__ import annotations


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
        import sqlite3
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
