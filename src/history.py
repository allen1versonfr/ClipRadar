"""
History (Clip Intelligence, Phase 5: docs/plans/clip-intelligence-primary.md §8 Phase 5, §6, §7).

Every moment Clip Radar has found, from the ledger: searched by what was said, its title, reason, streamer and game;
filtered by stage, streamer, game, account, date and label; each with its family (the versions rendered from it and
the posts made of them), its best views and "better than N%", and a link to the source at that second.

  facets()                     what the filters can be set to, the ledger's state, coverage, saved questions
  query(filters, offset, n)    one page of moments, the total, and how many are at each stage
  analytics(filters)           median "better than N%" per label, streamer, game and edit setting (§7 rules)
  to_confirm()                 match suggestions to confirm or reject, and posts with no streamer ("Which streamer?")
  confirm(...), assign(...)    your answer to those (ledger.set_match: never changed by a later run)
  add_label / remove_label     your labels; one you remove stays removed
  questions(), save_question(), remove_question()   saved questions (history.json in the data folder)
  posted_in(pr)                Review's "Posted before": which of a project's moments were posted already

Ground rule (§ intro): History reads the ledger and never sits in front of finding, reviewing, rendering or posting.
A query that can't be read says so; nothing here raises into a keep or a render.

Speed (§4.3): every query under 100 ms at 50,000 moments (tests/test_history.py). The posts' views and "better than
N%" come from performance.json, worked out once each time that file changes (_numbers).
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import statistics
import threading
import time
from datetime import date
from typing import Optional

import ledger

STAGES = ("found", "kept", "rendered", "posted", "tracked", "skipped")
STAGE_WORDS = {"found": "Found", "kept": "Kept", "rendered": "Rendered", "posted": "Posted", "tracked": "Tracked",
               "skipped": "Skipped"}
SORTS = ("new", "best")
SPECIAL = ("", "did_well")
PAGE = 100
MAX_PAGE = 500
ABOVE_USUAL = 75            # Results' "Above usual": better than 75% of your earlier posts (results.ts bandWord)
MIN_PICKS = 20              # keeps and skips a version needs before the share you kept is shown
MIN_SPLIT = 8               # §7: a group needs at least this many posts to be shown
MIN_GAP = 10                # §7: ... and a median this many points from an ordinary post (50) to be said to differ
ALPHA = 0.05                # §7: Holm-corrected across the groups shown
MAX_LABEL = 40
MAX_QUESTIONS = 30
SITES = ("tiktok", "youtube")
SITE_WORD = {"tiktok": "TikTok", "youtube": "YouTube"}

# built-in saved questions (Discovery): always there, can't be removed
BUILT_IN = (
    {"id": "kept_unposted", "name": "Kept, never posted", "built_in": True, "pinned": True,
     "filters": {"stages": ["kept", "rendered"]},
     "tip": "Moments you kept (rendered or not) that were never posted anywhere."},
    {"id": "did_well", "name": "Did well, never posted elsewhere", "built_in": True, "pinned": True,
     "filters": {"special": "did_well", "sort": "best"},
     "tip": "Posts above your usual (better than 75% of your earlier posts) whose moment isn't on the other platform yet."},
)

# edit settings compared in the analytics panel (a version's opts), in the words Review uses for them
EDIT_SETTINGS = {
    "layout": ("Layout", {"split": "Cam + game", "full": "Whole frame", "cam": "Cam only", "blur": "Blur fit",
                          "square_cam": "Square blur cam only", "square": "Square blur"}),
    "aspect": ("Shape", {"9:16": "Vertical", "16:9": "Horizontal", "1:1": "Square"}),
    "captions": ("Captions", {"True": "On", "False": "Off"}),
    "caption_style": ("Caption style", {}),
    "caption_font": ("Caption font", {}),
    "title_style": ("Title style", {}),
    "track": ("Follow the face", {"auto": "On", "off": "Off"}),
    "punch": ("Punch-in", {"off": "Off"}),
    "look": ("Look", {"none": "Off", "bright": "Brighter", "bw": "No colour"}),
}
LENGTHS = ((20, "Under 20 s"), (40, "20 to 40 s"), (60, "40 to 60 s"), (1e9, "Over a minute"))

_num_lock = threading.Lock()
_num_cache: dict = {"sig": None, "data": {}}
_q_lock = threading.Lock()


# ------------------------------------------------------------------------------------------------- reading

def _conn():
    try:
        return ledger._read_conn()
    except Exception:       # noqa: BLE001  a ledger that can't be opened: History says so
        return None


def _mode() -> str:
    try:
        return ledger.status().get("mode", "off")
    except Exception:       # noqa: BLE001
        return "off"


def _numbers() -> dict:
    """{post key: {"views", "pct"}}: what Results shows for each post (its latest views, its "better than N%" against
    the same account's earlier posts). Worked out again only when performance.json changes."""
    try:
        import performance
        path = performance._path()
    except Exception:       # noqa: BLE001
        return {}
    try:
        st = os.stat(path)
        sig = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        sig = (path, 0, 0)
    with _num_lock:
        if _num_cache["sig"] == sig:
            return _num_cache["data"]
        try:
            with performance._lock:
                d = performance._load()
                pct = performance.scored(d, performance.USUAL_SPAN)[0]
                out = {}
                for k, p in (d.get("posts") or {}).items():
                    if not isinstance(p, dict):
                        continue
                    last = p.get("last") or (p.get("snaps") or [None])[-1] or {}
                    out[k] = {"views": last.get("views"), "pct": pct.get(k)}
        except Exception:       # noqa: BLE001  views can't be read: rows show without them
            return {}
        _num_cache.update(sig=sig, data=out)
        return out


def _day_start(s: str) -> Optional[float]:
    try:
        return time.mktime(date.fromisoformat(str(s)[:10]).timetuple())
    except (ValueError, OverflowError):
        return None


def norm_filters(raw: Optional[dict]) -> dict:
    """The filters from the screen (or a saved question), cleaned: anything unknown is dropped."""
    raw = raw if isinstance(raw, dict) else {}
    st = raw.get("stages") or []
    if isinstance(st, str):
        st = [x for x in st.split(",") if x]
    out = {"q": str(raw.get("q") or "").strip()[:200],
           "stages": [s for s in STAGES if s in set(st)],
           "streamer": str(raw.get("streamer") or "").strip().lstrip("@").lower()[:60],
           "game": str(raw.get("game") or "").strip()[:120],
           "account": str(raw.get("account") or "").strip()[:200],
           "label": str(raw.get("label") or "").strip()[:MAX_LABEL],
           "since": str(raw.get("since") or "")[:10] if _day_start(raw.get("since") or "") else "",
           "until": str(raw.get("until") or "")[:10] if _day_start(raw.get("until") or "") else "",
           "sort": raw.get("sort") if raw.get("sort") in SORTS else "new",
           "special": raw.get("special") if raw.get("special") in SPECIAL else ""}
    return out


_WHO = "lower(coalesce(nullif(m.streamer, ''), s.streamer, ''))"


def _group(name: str, mg: dict) -> list:
    """Every spelling of a streamer and of the names merged into them (as is and as a YouTube @handle): the
    streamer filter matches any of them."""
    k = ledger.streamer_key(name)
    k = mg.get(k, k)
    names = [k] + [a for a, b in mg.items() if b == k]
    return sorted(set(names) | {"@" + n for n in names})


def _shown(who: str, mg: dict) -> str:
    """A moment's streamer as History shows it: the streamer it was merged into, else as written."""
    k = ledger.streamer_key(who)
    return mg[k] if k in mg else who


def _fts(text: str) -> str:
    """Words for FTS5, each quoted, the last one a prefix ("clu" finds "clutch" as you type)."""
    words = re.findall(r"\w+", text)
    if not words:
        return ""
    if len(text) > 2 and text[0] == text[-1] == '"':        # 6.15.0: "in quotes", the words in a row (a running joke's search)
        return '"' + " ".join(words) + '"'
    return " ".join('"' + w.replace('"', '""') + '"' for w in words[:-1]) + ' "' + words[-1].replace('"', '""') + '"*'


# a post whose first week is measured: its 7-day reading, or a total read once it was older than that
_WEEK_READ = "(r.milestone = '7d' OR r.kind IN ('old_total', 'late_total', 'report_total'))"


def _families(c, nums: dict) -> dict:
    """The sets a moment's stage comes from: posted (a Short of it, or of a moment linked to it: live and VOD),
    tracked (one of those has its week of views measured, so it counts against your usual), rendered; and "best":
    {moment: (pct, views, post key)}, its best Short against your usual (its own posts only). Each moment's post
    accounts and sites are worked out when a filter first needs them (_per_moment), not here: this runs on the first
    read after every write."""
    rows = c.execute("SELECT p.post_id, p.moment_id, p.platform, p.account, EXISTS(SELECT 1 FROM readings r WHERE "
                     f"r.post_id=p.post_id AND r.views IS NOT NULL AND {_WEEK_READ}) FROM posts p WHERE "
                     "p.kind='short' AND p.moment_id IS NOT NULL").fetchall()
    links: dict = {}
    for a, b in c.execute("SELECT a, b FROM moment_links"):
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)
    posted = {r[1] for r in rows}
    tracked = {r[1] for r in rows if r[4]}
    if links:       # a post of a moment counts for the moments linked to it
        for st in (posted, tracked):
            st.update(x for m in list(st) if m in links for x in links[m])
    best: dict = {}
    for pid, mid, _plat, _acct, _read in rows:
        n = nums.get(pid)
        pct, views = (n.get("pct"), n.get("views")) if n else (None, None)
        cur = best.get(mid)
        if cur is None or (-1 if pct is None else pct, views or 0) > (-1 if cur[0] is None else cur[0], cur[1] or 0):
            best[mid] = (pct, views, pid)
    rendered = {m for (m,) in c.execute("SELECT DISTINCT moment_id FROM versions WHERE moment_id IS NOT NULL")}
    return {"posted": posted, "tracked": tracked, "rendered": rendered, "links": links, "best": best, "rows": rows}


def _per_moment(fam: dict, what: str) -> dict:
    """fam["sites"] or fam["accounts"]: {moment: {platform or account}} of its posts (and of the moments linked to
    it), worked out once per family the first time a filter asks."""
    got = fam.get(what)
    if got is None:
        col = 2 if what == "sites" else 3
        got = {}
        links = fam["links"]
        for row in fam["rows"]:
            mid = row[1]
            for m in (mid, *links[mid]) if mid in links else (mid,):
                got.setdefault(m, set()).add(row[col])
        fam[what] = got
    return got


_watch_lock = threading.Lock()
_watch: dict = {"path": None, "conn": None}
_cache_lock = threading.Lock()
_cache: dict = {}


def _ledger_version() -> Optional[tuple]:
    """Changes whenever the ledger is written: a long-lived read-only connection's `PRAGMA data_version` moves when
    any other connection commits (a new connection each time would always read the same number). None when it can't
    be read: then nothing is kept."""
    path = ledger._state.get("path") or ledger.db_path()
    with _watch_lock:
        try:
            if _watch["path"] != path:
                if _watch["conn"] is not None:
                    _watch["conn"].close()
                _watch.update(path=None, conn=None)
                _watch.update(path=path, conn=sqlite3.connect(f"file:{path}?mode=ro", uri=True,
                                                              check_same_thread=False))
            return path, _watch["conn"].execute("PRAGMA data_version").fetchone()[0]
        except sqlite3.Error:
            _watch.update(path=None, conn=None)
            return None


def _kept(name: str, version: Optional[tuple], extra, make):
    """make(), kept until the ledger is written (or `extra`, compared by identity, changes). History asks for the
    same things on every keystroke; at 50,000 moments they cost a good part of the 100 ms budget. Callers must not
    change what comes back."""
    with _cache_lock:
        hit = _cache.get(name)
        if version is not None and hit and hit[0] == version and hit[1] is extra:
            return hit[2]
    data = make()
    if version is not None:
        with _cache_lock:
            _cache[name] = (version, extra, data)
    return data


def _family_sets(c, nums: dict) -> tuple:
    """(_families, its "best") of the whole ledger, plus "stage": {moment: tracked|posted|rendered} for the moments
    those come from (every other moment's stage is its decision) and "fam_json", those moments as JSON for SQLite."""
    def make():
        fam = _families(c, nums)
        stage = {m: "rendered" for m in fam["rendered"]}
        stage.update((m, "posted") for m in fam["posted"])
        stage.update((m, "tracked") for m in fam["tracked"])
        fam["stage"] = stage
        fam["fam_json"] = json.dumps(sorted(stage))
        fam["merged"] = ledger.merged(c)        # streamers you merged (Streamers): counted as the one you kept
        return fam, fam["best"]
    # the version is read before the sets: a write in between only means they're worked out again next time
    return _kept("families", _ledger_version(), nums, make)


_FROM = " FROM moments m LEFT JOIN streams s ON s.stream_id = m.stream_id"


def _where(f: dict, fam: dict, best: dict) -> Optional[tuple]:
    """(" WHERE ...", named parameters) for the filters on a moment, all but its stage (see _stage_sql); None when
    nothing can match (a search with no words in it)."""
    where = []
    args: dict = {}
    if f["q"]:
        terms = _fts(f["q"])
        if not terms:
            return None
        fts = "m.moment_id IN (SELECT rowid FROM moments_fts WHERE moments_fts MATCH :q)"
        mg = fam.get("merged") or {}
        k = ledger.streamer_key(f["q"])
        if mg and re.fullmatch(r"[\w.]+", k) and (k in mg or k in mg.values()):
            # a merged streamer's name finds the moments of every name merged with it
            fts = f"({fts} OR {_WHO} IN (SELECT value FROM json_each(:qwho)))"
            args["qwho"] = json.dumps(_group(k, mg))
        where.append(fts)
        args["q"] = terms
    if f["streamer"]:
        where.append(f"{_WHO} IN (SELECT value FROM json_each(:streamer))")
        args["streamer"] = json.dumps(_group(f["streamer"], fam.get("merged") or {}))
    if f["game"]:
        where.append("m.game = :game")
        args["game"] = f["game"]
    if f["label"]:
        where.append("m.moment_id IN (SELECT moment_id FROM labels WHERE label = :label AND removed = 0)")
        args["label"] = f["label"]
    when = "coalesce(s.started_at, m.first_seen)"
    if f["since"]:
        where.append(f"{when} >= :since")
        args["since"] = _day_start(f["since"])
    if f["until"]:
        where.append(f"{when} < :until")
        args["until"] = _day_start(f["until"]) + 86400
    if f["account"]:
        where.append("m.moment_id IN (SELECT value FROM json_each(:acct))")
        args["acct"] = json.dumps(sorted(m for m, accts in _per_moment(fam, "accounts").items() if f["account"] in accts))
    if f["special"] == "did_well":
        # above your usual (Results' "Above usual"), and on one of TikTok and YouTube only
        well = [m for m, b in best.items() if b[0] is not None and b[0] > ABOVE_USUAL
                and len(_per_moment(fam, "sites").get(m, set()) & set(SITES)) == 1]
        where.append("m.moment_id IN (SELECT value FROM json_each(:well))")
        args["well"] = json.dumps(sorted(well))
    return (" WHERE " + " AND ".join(where) if where else ""), args


_DECISION_STAGE = {"kept": "{d} = 'kept'", "skipped": "{d} = 'skipped'",
                   "found": "coalesce({d}, '') NOT IN ('kept', 'skipped')"}


def _stage_sql(f: dict, fam: dict, mid: str, dec: str) -> tuple:
    """(condition, parameters) for the stage filter on the columns `mid` and `dec`; ("", {}) with none. A moment's
    stage comes from its posts and renders (fam["stage"], a few thousand moments) or else its decision, so this is
    "one of these ids, or none of the family and this decision": working out a stage for each of 50,000 moments in
    SQLite cost more than the 100 ms budget allows."""
    if not f["stages"] or set(f["stages"]) == set(STAGES):
        return "", {}
    either, args = [], {}
    allow = sorted(m for m, st in fam["stage"].items() if st in f["stages"])
    if allow:
        either.append(f"{mid} IN (SELECT value FROM json_each(:allow))")
        args["allow"] = json.dumps(allow)
    decs = [_DECISION_STAGE[st].format(d=dec) for st in f["stages"] if st in _DECISION_STAGE]
    if decs:
        either.append(f"({mid} NOT IN (SELECT value FROM json_each(:fam)) AND ({' OR '.join(decs)}))")
        args["fam"] = fam["fam_json"]
    return ("(" + " OR ".join(either) + ")" if either else "0"), args


def _tally(counts: dict, decisions, fam_rows, fam: dict) -> dict:
    """Stage counts from counts by decision, with the family's moments ([(moment, decision)]) moved to their own
    stage."""
    for dec, n in decisions:
        counts[dec if dec in ("kept", "skipped") else "found"] += n
    for mid, dec in fam_rows:
        counts[dec if dec in ("kept", "skipped") else "found"] -= 1
        counts[fam["stage"][mid]] += 1
    return counts


def _rank_best(top: list, best: dict) -> list:
    """The compared moments (a few thousand at most), best first: better than N%, then views."""
    return sorted(top, key=lambda m: (-best[m][0], -(best[m][1] or 0), -m))


_FAM_DECISIONS = ("SELECT decision, count(*) FROM moments INDEXED BY moments_decision WHERE moment_id IN (SELECT value "
                  "FROM json_each(?)) GROUP BY decision")


def _list_all(c, f: dict, fam: dict, best: dict, offset: int, limit: int) -> tuple:
    """(counts, page ids) with no filter but the stage: counts from an index alone, and the page sorted on ids only
    (carrying another column through the sort made SQLite read every moment's row for it)."""
    # every moment by its decision, then the family moved to its own stage: their decisions come from a narrow index
    # (moments_decision), each looked up by id (leaving them out of a count checked all 50,000 against the list)
    counts = _tally({s: 0 for s in STAGES}, c.execute("SELECT decision, count(*) FROM moments GROUP BY decision"), [],
                    fam)
    try:
        fam_dec = c.execute(_FAM_DECISIONS, (fam["fam_json"],)).fetchall()
    except sqlite3.OperationalError:        # a ledger without the index (one that couldn't be brought up to date)
        fam_dec = c.execute(_FAM_DECISIONS.replace(" INDEXED BY moments_decision", ""), (fam["fam_json"],)).fetchall()
    for dec, n in fam_dec:
        counts[dec if dec in ("kept", "skipped") else "found"] -= n
    for st in fam["stage"].values():
        counts[st] += 1
    cond, args = _stage_sql(f, fam, "m.moment_id", "m.decision")
    where = " WHERE " + cond if cond else ""
    args.update(lim=limit, off=offset)
    if f["sort"] != "best":
        # newest stream first, and in a stream, in the order things happened
        return counts, [m for (m,) in c.execute(
            f"SELECT m.moment_id{_FROM}{where} ORDER BY coalesce(s.started_at, m.first_seen) DESC, m.peak, "
            "m.moment_id LIMIT :lim OFFSET :off", args)]
    ranked = [m for m, b in best.items() if b[0] is not None]
    if cond:
        args["ranked"] = json.dumps(ranked)
        top = _rank_best([m for (m,) in c.execute(
            "SELECT m.moment_id FROM moments m WHERE m.moment_id IN (SELECT value FROM json_each(:ranked)) AND "
            + cond, args)], best)
    else:
        top = _rank_best(ranked, best)      # every compared moment is in the ledger (a forgotten one loses its posts)
    rest_off = max(0, offset - len(top))
    # the rest by score, read in that order from moments_quality (a moment with no score sorts last: in SQLite a
    # NULL is the smallest value), skipping the compared ones here; asking SQLite to leave them out checked all
    # 50,000 moments against the list, and sorting on "quality IS NULL" sorted every moment on each read
    skip = set(ranked)
    rest = []
    seen = 0
    for (m,) in c.execute("SELECT m.moment_id FROM moments m" + where + " ORDER BY m.quality DESC, m.moment_id DESC "
                          "LIMIT :n", dict(args, n=rest_off + limit + len(skip))):
        if m in skip:
            continue
        if seen >= rest_off:
            rest.append(m)
            if len(rest) >= limit:
                break
        seen += 1
    return counts, (top[offset:] + rest)[:limit]


def _list_filtered(c, f: dict, w: tuple, fam: dict, best: dict, offset: int, limit: int) -> tuple:
    """(counts, page ids) with filters: the moments that pass them are worked out once (a MATERIALIZED CTE), and the
    counts by decision, which of them are in the family, and the page come back from one statement. Run as three,
    a search's full-text match ran three times."""
    cond, sargs = _stage_sql(f, fam, "id", "dec")
    keep = " WHERE " + cond if cond else ""
    args = {**w[1], **sargs, "fam": fam["fam_json"], "lim": limit, "off": offset}
    hit = (f"WITH hit AS MATERIALIZED (SELECT m.moment_id AS id, m.decision AS dec, coalesce(s.started_at, "
           f"m.first_seen) AS t, m.peak AS pk, m.quality AS ql{_FROM}{w[0]}) ")
    parts = ["SELECT 'c', dec, count(*) FROM hit GROUP BY dec",
             "SELECT 'f', id, dec FROM hit WHERE id IN (SELECT value FROM json_each(:fam))"]
    if f["sort"] != "best":
        parts.append(f"SELECT * FROM (SELECT 'p', id, NULL FROM hit{keep} ORDER BY t DESC, pk, id "
                     "LIMIT :lim OFFSET :off)")
    else:
        args["ranked"] = json.dumps([m for m, b in best.items() if b[0] is not None])
        rk = "id IN (SELECT value FROM json_each(:ranked))"
        both = (cond + " AND ") if cond else ""
        parts.append(f"SELECT 'r', id, NULL FROM hit WHERE {both}{rk}")
        # the rest by score; how many of them to skip depends on how many compared ones there are
        parts.append(f"SELECT * FROM (SELECT 'p', id, NULL FROM hit WHERE {both}NOT {rk} ORDER BY ql IS NULL, "
                     f"ql DESC, id DESC LIMIT :lim OFFSET max(0, :off - (SELECT count(*) FROM hit WHERE {both}{rk})))")
    decisions, fam_ids, top, page = [], [], [], []
    for kind, a1, n in c.execute(hit + " UNION ALL ".join(parts), args):
        if kind == "c":
            decisions.append((a1, n))
        elif kind == "f":
            fam_ids.append((a1, n))     # (moment, its decision)
        elif kind == "r":
            top.append(a1)
        else:
            page.append(a1)
    counts = _tally({s: 0 for s in STAGES}, decisions, fam_ids, fam)
    if f["sort"] == "best":
        page = (_rank_best(top, best)[offset:] + page)[:limit]
    return counts, page


def _matching_ids(c, f: dict, fam: dict, best: dict, among: set) -> set:
    """The moments of `among` that pass the filters, stage included (the analytics panel's set)."""
    w = _where(f, fam, best)
    if w is None or not among:
        return set()
    cond, sargs = _stage_sql(f, fam, "m.moment_id", "m.decision")
    if not w[0] and not cond:
        return set(among)       # nothing filtered: each of them passes
    conds = [x for x in (w[0][len(" WHERE "):], cond) if x]
    q = (f"SELECT m.moment_id{_FROM} WHERE {' AND '.join(conds)} AND m.moment_id IN (SELECT value FROM "
         "json_each(:among))")
    return {m for (m,) in c.execute(q, {**w[1], **sargs, "among": json.dumps(sorted(among))})}


def query(raw: Optional[dict] = None, offset: int = 0, limit: int = PAGE) -> dict:
    """One page of moments for History. {"ledger": mode, "total", "stages": {stage: n}, "rows": [...], "ms",
    "offset"}. Each row: moment, title, streamer, game, stage, labels, best ({"by": "pct"|"score", ...}), versions,
    posts, source link at that second, where it sits in the stream. stages: how many moments are at each stage with
    the other filters as they are."""
    t0 = time.perf_counter()
    f = norm_filters(raw)
    offset = max(0, int(offset or 0))
    limit = max(1, min(MAX_PAGE, int(limit or PAGE)))
    out = {"ledger": _mode(), "total": 0, "stages": {s: 0 for s in STAGES}, "rows": [], "offset": offset,
           "filters": f}
    c = _conn()
    if c is None:
        return out
    nums = _numbers()
    try:
        fam, best = _family_sets(c, nums)
        w = _where(f, fam, best)
        if w is not None:
            counts, ids = (_list_filtered(c, f, w, fam, best, offset, limit) if w[0]
                           else _list_all(c, f, fam, best, offset, limit))
            dec = dict(c.execute(f"SELECT moment_id, decision FROM moments WHERE moment_id IN ({_in(ids)})",
                                 ids)) if ids else {}
            page = [(m, fam["stage"].get(m) or (dec.get(m) if dec.get(m) in ("kept", "skipped") else "found"))
                    for m in ids]
            out.update(stages=counts, total=sum(n for st, n in counts.items() if not f["stages"] or st in f["stages"]),
                       rows=_rows(c, page, best, fam, nums))
    finally:
        c.close()
    out["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


def source_link(source: str, t) -> str:
    if not source or t is None:
        return ""
    try:
        import sources
        return sources.link_at({"source": source}, float(t))
    except Exception:       # noqa: BLE001
        return ""


def _in(ids: list) -> str:
    return ",".join("?" * len(ids)) or "NULL"


def _rows(c, page: list, best: dict, fam: dict, nums: dict) -> list:
    if not page:
        return []
    ids = [m for m, _ in page]
    stage = dict(page)
    det = {}
    for rec in c.execute(
            f"""SELECT m.moment_id, m.stream_id, m.title, m.reason, m.start, m."end", m.peak, m.quality, m.decision,
                m.game, {_WHO}, s.source, s.duration, s.platform, s.title, s.started_at, s.file_state, s.kind,
                m.first_seen FROM moments m LEFT JOIN streams s ON s.stream_id = m.stream_id
                WHERE m.moment_id IN ({_in(ids)})""", ids):
        det[rec[0]] = rec
    labels: dict = {}
    for mid, lb, by in c.execute(f"SELECT moment_id, label, by FROM labels WHERE removed=0 AND moment_id IN ({_in(ids)}) "
                                 "ORDER BY by='you', label", ids):
        labels.setdefault(mid, []).append({"label": lb, "by": by})
    versions: dict = {}
    for vid, mid, plat, at, st, title, s0, e0 in c.execute(
            f"""SELECT version_id, moment_id, platform, rendered_at, file_state, title, start, "end" FROM versions
                WHERE moment_id IN ({_in(ids)}) ORDER BY rendered_at""", ids):
        versions.setdefault(mid, []).append({"version_id": vid, "platform": plat, "rendered_at": at,
                                              "file": st, "title": title,
                                              "length": round(e0 - s0, 1) if s0 is not None and e0 is not None else None})
    posts: dict = {}
    want = set(ids)
    for m in ids:
        want |= fam["links"].get(m, set())
    wl = list(want)
    for pid, mid, plat, acct, at, url, state, vid in c.execute(
            f"""SELECT post_id, moment_id, platform, account, posted_at, url, state, version_id FROM posts
                WHERE kind='short' AND moment_id IN ({_in(wl)}) ORDER BY coalesce(posted_at, first_seen)""", wl):
        n = nums.get(pid) or {}
        p = {"post_id": pid, "platform": plat, "account": acct, "posted_at": at, "url": url, "gone": state == "gone",
             "views": n.get("views"), "pct": n.get("pct"), "version_id": vid}
        for m in {mid} | fam["links"].get(mid, set()):
            if m in det:
                posts.setdefault(m, []).append(p)
    picked = {}
    try:
        picked = {m: (w, v) for m, w, v in c.execute(
            f"SELECT moment_id, skip_why, found_by FROM moments WHERE moment_id IN ({_in(ids)})", ids)}
    except sqlite3.OperationalError:        # a ledger from before 6.14.0 (opened read-only)
        pass
    out = []
    for mid0, _st in page:
        d = det.get(mid0)
        if not d:
            continue
        (mid, sid, title, reason, s0, e0, peak, quality, decision, game, who, src, dur, plat, stitle, started,
         sfile, skind, first) = d
        b = best.get(mid)
        if b and b[0] is not None:
            bst = {"by": "pct", "pct": b[0], "views": b[1], "post_id": b[2]}
        elif b:
            bst = {"by": "views", "views": b[1], "post_id": b[2]}
        else:
            bst = {"by": "score", "score": round(quality) if quality is not None else None}
        at = s0 if s0 is not None else peak
        out.append({"moment_id": mid, "stream_id": sid, "title": title, "reason": reason, "start": s0, "end": e0,
                    "peak": peak, "stage": stage[mid], "decision": decision, "game": game,
                    "streamer": _shown(who or "", fam.get("merged") or {}),
                    "skip_why": _why_word(picked.get(mid, ("", ""))[0]), "found_by": picked.get(mid, ("", ""))[1],
                    "labels": labels.get(mid, []), "best": bst, "versions": versions.get(mid, []),
                    "posts": posts.get(mid, []),
                    "stream": {"title": stitle or "", "platform": plat or "", "source": src or "", "duration": dur,
                               "started_at": started, "file": sfile or "", "kind": skind or ""},
                    "when": started or first,
                    "link": source_link(src or "", at)})
    return out


def _why_word(key: str) -> str:
    import learning
    return learning.REASONS.get(key, "") if key else ""


# ------------------------------------------------------------------------------------------------- facets

def facets() -> dict:
    """What the filters offer, with counts, plus the ledger's state, the coverage line (§6) and saved questions."""
    out = {"ledger": _mode(), "streamers": [], "games": [], "accounts": [], "labels": [], "moments": 0, "to_confirm": 0,
           "coverage": {}, "questions": questions(), "auto_labels": list(ledger.AUTO_LABELS),
           "status": _status_line()}
    version = _ledger_version()
    c = _conn()
    if c is None:
        return out
    try:
        out.update(_kept("facets", version, None, lambda: _facet_counts(c)))
        names = _account_names()        # performance.json's, so not kept with the ledger's counts
        out["accounts"] = [dict(a, name=names.get(a["account"]) or a["account"]) for a in out.get("accounts", [])]
    except Exception as e:      # noqa: BLE001  an older ledger (read-only, made before labels) still lists moments
        ledger._failed("history facets", e)
    finally:
        c.close()
    try:
        out["coverage"] = ledger.coverage("short")
    except Exception:       # noqa: BLE001
        out["coverage"] = {}
    return out


def _facet_counts(c) -> dict:
    out: dict = {}
    try:
        out["moments"] = c.execute("SELECT count(*) FROM moments").fetchone()[0]
        mg = ledger.merged(c)
        by: dict = {}
        for n, k in c.execute(f"SELECT {_WHO} AS who, count(*) FROM moments m LEFT JOIN streams s ON "
                              "s.stream_id=m.stream_id GROUP BY who HAVING who<>''"):
            shown = _shown(n, mg)       # names you merged are one streamer
            by[shown] = by.get(shown, 0) + k
        out["streamers"] = [{"name": n, "moments": k} for n, k in sorted(by.items(), key=lambda x: (-x[1], x[0]))]
        out["games"] = [{"game": g, "moments": k} for g, k in c.execute(
            "SELECT game, count(*) FROM moments WHERE game<>'' GROUP BY game ORDER BY count(*) DESC, game")]
        out["accounts"] = [{"key": a, "platform": p, "account": a, "posts": k} for p, a, k in c.execute(
            "SELECT platform, account, count(*) FROM posts WHERE kind='short' AND moment_id IS NOT NULL AND "
            "account<>'' GROUP BY platform, account ORDER BY count(*) DESC")]
        out["to_confirm"] = c.execute(
            "SELECT count(*) FROM posts p WHERE p.kind='short' AND (EXISTS(SELECT 1 FROM matches m WHERE "
            "m.post_id=p.post_id AND m.state='suggested') OR (p.moment_id IS NULL AND p.streamer=''))").fetchone()[0]
        out["labels"] = [{"label": lb, "moments": k, "auto": lb in ledger.AUTO_LABELS} for lb, k in c.execute(
            "SELECT label, count(*) FROM labels WHERE removed=0 GROUP BY label ORDER BY count(*) DESC, label")]
    except sqlite3.OperationalError as e:       # an older ledger (read-only, made before labels) still lists moments
        ledger._failed("history facets", e)
    return out


def _account_names() -> dict:
    try:
        import performance
        with performance._lock:
            d = performance._load()
        return {k: (v or {}).get("name") or "" for k, v in (d.get("accounts") or {}).items()}
    except Exception:       # noqa: BLE001
        return {}


def _status_line() -> str:
    """One line when History isn't complete: still importing, read-only (a newer version made it), recovered."""
    try:
        st = ledger.status()
    except Exception:       # noqa: BLE001
        return ""
    if st.get("readonly"):
        return st["readonly"]
    if st.get("recovered"):
        return st["recovered"]
    imp = st.get("import") or {}
    if imp.get("state") == "running" and imp.get("total"):
        if imp.get("done", 0) >= imp["total"]:
            # every folder is read; linking old posts and asking Twitch for stream dates can take a while yet
            return "Finishing reading your project folders: linking older posts. More may show up."
        return f"Reading your project folders: {imp.get('done', 0)} of {imp['total']}. More moments will show up."
    return ""


# ------------------------------------------------------------------------------------------------- analytics (§7)

def _binom_tail(k: int, n: int) -> float:
    """Two-sided sign test p for k of n posts above an ordinary post (50%), with p = 0.5."""
    if n == 0:
        return 1.0
    lo = min(k, n - k)
    # in logs: C(n, i) / 2^n overflows a float past n = 1,000 or so, and math.comb on big n is slow
    base = math.lgamma(n + 1) - n * math.log(2)
    tail = sum(math.exp(base - math.lgamma(i + 1) - math.lgamma(n - i + 1)) for i in range(lo + 1))
    return min(1.0, 2 * tail)


def _split(groups: dict, kind: str, title: str) -> dict:
    """One split: each group with at least MIN_SPLIT posts gets its median pct and count; the rest are listed by name
    under "not enough posts yet". A group differs from your usual only when its median is MIN_GAP points or more from
    50 and a sign test, Holm-corrected over the groups shown, says so."""
    shown, few = [], []
    for name, vals in groups.items():
        vals = [v for v in vals if v is not None]
        if len(vals) >= MIN_SPLIT:
            above = sum(1 for v in vals if v > 50)
            below = sum(1 for v in vals if v < 50)
            shown.append({"name": name, "posts": len(vals), "median": int(round(statistics.median(vals))),
                          "p": _binom_tail(above, above + below)})
        elif vals:
            few.append({"name": name, "posts": len(vals)})
    # Holm: the smallest p against ALPHA / m, the next against ALPHA / (m - 1), ... stopping at the first that fails
    m = len(shown)
    order = sorted(range(m), key=lambda i: shown[i]["p"])
    passed = set()
    for rank, i in enumerate(order):
        if shown[i]["p"] <= ALPHA / (m - rank):
            passed.add(i)
        else:
            break
    for i, g in enumerate(shown):
        gap = g["median"] - 50
        g["differs"] = ("above" if gap > 0 else "below") if i in passed and abs(gap) >= MIN_GAP else ""
        del g["p"]
    shown.sort(key=lambda g: (-g["posts"], g["name"]))
    few.sort(key=lambda g: (-g["posts"], g["name"]))
    return {"kind": kind, "title": title, "groups": shown, "few": few}


def _version_key(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _picks(c, f: dict, fam: dict, best: dict) -> dict:
    """What you did with the filtered moments (6.14.0): why you skipped, and the share you kept of what each Clip Radar
    version found. The stage filter is left out: with only Skipped ticked, every version would say 0% kept. A version
    needs MIN_PICKS decisions to get a share. {"reasons": [{label, n}], "unsaid": n, "versions": [{name, decided,
    kept}], "few": [{name, decided}]}."""
    out: dict = {"reasons": [], "unsaid": 0, "versions": [], "few": [], "min": MIN_PICKS}
    w = _where(dict(f, stages=[]), fam, best)
    if w is None:
        return out
    cond = (w[0] + " AND " if w[0] else " WHERE ") + "m.decision IN ('kept', 'skipped')"
    frm = _FROM if w[0] else " FROM moments m INDEXED BY moments_picks"
    try:
        rows = c.execute(f"SELECT m.decision, m.found_by, m.skip_why, count(*){frm}{cond} GROUP BY 1, 2, 3", w[1]).fetchall()
    except sqlite3.OperationalError:        # a ledger from before 6.14.0 (opened read-only)
        return out
    why: dict = {}
    by: dict = {}
    for dec, ver, reason, n in rows:
        if dec == "skipped":
            if _why_word(reason):
                why[_why_word(reason)] = why.get(_why_word(reason), 0) + n
            else:
                out["unsaid"] += n
        if ver:
            t = by.setdefault(ver, [0, 0])
            t[0] += n
            t[1] += n if dec == "kept" else 0
    out["reasons"] = [{"label": k, "n": n} for k, n in sorted(why.items(), key=lambda x: (-x[1], x[0]))]
    for ver in sorted(by, key=_version_key, reverse=True):
        n, kept = by[ver]
        if n >= MIN_PICKS:
            out["versions"].append({"name": ver, "decided": n, "kept": round(100 * kept / n)})
        else:
            out["few"].append({"name": ver, "decided": n})
    return out


def analytics(raw: Optional[dict] = None) -> dict:
    """The analytics panel on History's filtered set: the median "better than N%" of the posts of those moments, per
    label, streamer, game and edit setting, each with its post count (§7). Only Shorts with a number count; VOD and
    Segments uploads never do. Edit settings are compared only within one streamer (a setting used mostly for one
    streamer looks good because of them), so with several streamers they say to pick one."""
    t0 = time.perf_counter()
    f = norm_filters(raw)
    out = {"ledger": _mode(), "posts": 0, "median": None, "splits": [], "settings_need_streamer": False,
           "min": MIN_SPLIT, "gap": MIN_GAP,
           "picks": {"reasons": [], "unsaid": 0, "versions": [], "few": [], "min": MIN_PICKS}}
    c = _conn()
    if c is None:
        return out
    nums = _numbers()
    try:
        fam, best = _family_sets(c, nums)
        out["picks"] = _picks(c, f, fam, best)
        posts = [(pid, mid, vid) for pid, mid, vid in c.execute(
            "SELECT post_id, moment_id, version_id FROM posts WHERE kind='short' AND moment_id IS NOT NULL")
                 if (nums.get(pid) or {}).get("pct") is not None]
        # only those posts' moments can count, so the filters run on a few thousand moments, not all of them
        mids = _matching_ids(c, f, fam, best, {x[1] for x in posts})
        posts = [x for x in posts if x[1] in mids]
        if f["account"]:
            on = {p for (p,) in c.execute("SELECT post_id FROM posts WHERE account=?", (f["account"],))}
            posts = [x for x in posts if x[0] in on]
        pm = {x[1] for x in posts}
        info = {}
        if pm:
            pl = list(pm)
            q = (f"SELECT m.moment_id, {_WHO}, m.game FROM moments m INDEXED BY moments_decision LEFT JOIN streams s "
                 f"ON s.stream_id=m.stream_id WHERE m.moment_id IN ({_in(pl)})")
            try:        # moments_decision holds the streamer and game: reading the moments' full rows took 50 ms
                found = c.execute(q, pl).fetchall()
            except sqlite3.OperationalError:        # a ledger without the index
                found = c.execute(q.replace(" INDEXED BY moments_decision", ""), pl).fetchall()
            for mid, who, game in found:
                info[mid] = (_shown(who or "", fam.get("merged") or {}), game)
            labels: dict = {}
            for mid, lb in c.execute(f"SELECT moment_id, label FROM labels WHERE removed=0 AND moment_id IN ({_in(pl)})",
                                     pl):
                labels.setdefault(mid, []).append(lb)
        else:
            labels = {}
        # edit settings are only compared within one streamer, so with several their options aren't read at all
        several = len({info.get(mid, ("", ""))[0] for _p, mid, _v in posts} - {""}) > 1
        vids = [] if several else [x[2] for x in posts if x[2]]
        opts = {}
        if vids:
            for vid, o, s0, e0 in c.execute(f'SELECT version_id, opts, start, "end" FROM versions WHERE version_id IN '
                                            f'({_in(vids)})', vids):
                try:
                    od = json.loads(o) if o else {}
                except ValueError:
                    od = {}
                od = od if isinstance(od, dict) else {}
                if s0 is not None and e0 is not None:
                    od["_length"] = e0 - s0
                opts[vid] = od
    finally:
        c.close()
    pct = {x[0]: nums[x[0]]["pct"] for x in posts}
    out["posts"] = len(posts)
    out["median"] = int(round(statistics.median(pct.values()))) if pct else None
    by_label, by_who, by_game = {}, {}, {}
    for pid, mid, _vid in posts:
        for lb in labels.get(mid, []):
            by_label.setdefault(lb, []).append(pct[pid])
        who, game = info.get(mid, ("", ""))
        if who:
            by_who.setdefault(who, []).append(pct[pid])
        if game:
            by_game.setdefault(game, []).append(pct[pid])
    out["splits"] = [_split(by_label, "label", "Label"), _split(by_who, "streamer", "Streamer"),
                     _split(by_game, "game", "Game")]
    if several:
        out["settings_need_streamer"] = True
    else:
        for key, (title, words) in EDIT_SETTINGS.items():
            groups: dict = {}
            for pid, _mid, vid in posts:
                od = opts.get(vid)
                if not od or key not in od or isinstance(od[key], (list, dict)):
                    continue
                v = str(od[key])
                groups.setdefault(words.get(v) or v.replace("_", " ").capitalize(), []).append(pct[pid])
            if len(groups) > 1:
                out["splits"].append(_split(groups, f"setting:{key}", title))
        groups = {}
        for pid, _mid, vid in posts:
            ln = (opts.get(vid) or {}).get("_length")
            if ln is not None:
                groups.setdefault(next(w for top, w in LENGTHS if ln < top), []).append(pct[pid])
        if len(groups) > 1:
            out["splits"].append(_split(groups, "setting:length", "Clip length"))
    out["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


# ------------------------------------------------------------------------------------------------- to confirm (§6)

_HASHTAG = re.compile(r"#([^\W_]+)", re.UNICODE)
MAX_WHICH = 400


def to_confirm() -> dict:
    """Match suggestions waiting for you, and posts with no streamer ("Which streamer?"), grouped by hashtag so a
    group can be given a streamer at once. {"suggestions": [...], "which": {"posts": n, "groups": [...],
    "untagged": [...]}, "streamers": [names]}."""
    out = {"ledger": _mode(), "suggestions": [], "which": {"posts": 0, "groups": [], "untagged": []}, "streamers": []}
    c = _conn()
    if c is None:
        return out
    nums = _numbers()
    try:
        names = ledger._streamer_names(c)
        mg = ledger.merged(c)       # a merged name is offered as the streamer you kept
        out["streamers"] = sorted({mg.get(v, v) for v in names.values() if v})
        sugg: dict = {}
        for pid, level, target, conf, ev, plat, acct, at, cap, url in c.execute(
                """SELECT m.post_id, m.level, m.target, m.confidence, m.evidence, p.platform, p.account, p.posted_at,
                   p.caption, p.url FROM matches m JOIN posts p ON p.post_id = m.post_id
                   WHERE m.state='suggested' AND p.kind='short' ORDER BY p.posted_at DESC"""):
            s = sugg.setdefault(pid, {"post_id": pid, "platform": plat, "account": acct, "posted_at": at,
                                      "caption": cap, "url": url, "views": (nums.get(pid) or {}).get("views"),
                                      "options": []})
            try:
                evd = json.loads(ev) if ev else {}
            except ValueError:
                evd = {}
            opt = {"level": level, "target": target, "confidence": conf, "evidence": _evidence_words(level, conf, evd)}
            if level == "moment":
                r = c.execute(f"SELECT m.title, {_WHO}, m.peak, s.title, coalesce(s.started_at, m.first_seen) FROM "
                              "moments m LEFT JOIN streams s ON s.stream_id=m.stream_id WHERE m.moment_id=?",
                              (int(target),)).fetchone()
                if not r:
                    continue
                opt.update(title=r[0], streamer=r[1], at=r[2], stream=r[3], when=r[4])
            else:
                opt.update(title=target, streamer=target)
            s["options"].append(opt)
        out["suggestions"] = [s for s in sugg.values() if s["options"]]
        rows = c.execute("""SELECT post_id, platform, account, posted_at, caption, url FROM posts
                            WHERE kind='short' AND moment_id IS NULL AND streamer='' ORDER BY posted_at DESC""").fetchall()
        rows = [r for r in rows if r[0] not in sugg]
        out["which"]["posts"] = len(rows)
        groups: dict = {}
        untagged = []
        for pid, plat, acct, at, cap, url in rows:
            p = {"post_id": pid, "platform": plat, "account": acct, "posted_at": at, "caption": cap, "url": url,
                 "views": (nums.get(pid) or {}).get("views")}
            tags = [t.lower() for t in _HASHTAG.findall(cap or "")]
            tags = [t for t in tags if t not in _COMMON_TAGS]
            if tags:
                groups.setdefault(tags[0], []).append(p)
            else:
                untagged.append(p)
        out["which"]["groups"] = sorted(({"tag": t, "posts": ps[:MAX_WHICH], "n": len(ps)} for t, ps in groups.items()),
                                        key=lambda g: (-g["n"], g["tag"]))
        out["which"]["untagged"] = untagged[:MAX_WHICH]
    finally:
        c.close()
    return out


# hashtags every clipper uses: they say nothing about the streamer
_COMMON_TAGS = {"fyp", "foryou", "foryoupage", "viral", "trending", "funny", "clips", "clip", "twitch", "kick",
                "youtube", "shorts", "streamer", "stream", "streamers", "gaming", "fy", "xyzbca", "comedy", "lol",
                "memes", "meme", "funnymoments", "twitchclips", "livestream", "reaction", "fypシ", "explore", "tiktok",
                "viralclips", "viralvideo", "unexpected", "fail", "fails", "irl", "justchatting", "core"}


def _evidence_words(level: str, conf: str, ev: dict) -> str:
    if level == "streamer":
        return "The caption names them"
    rule = ev.get("rule", "")
    if rule == "caption":
        bits = ["The caption matches the clip's title"]
        if ev.get("same_streamer"):
            bits.append("same streamer")
        if ev.get("in_window"):
            bits.append("posted within 14 days of keeping it")
        return ", ".join(bits)
    if rule == "caption_only":
        return "Only the caption matches"
    return {"certain": "Made from this clip", "very_high": "Same length and cover as a rendered clip"}.get(conf, "")


def confirm(post_id: str, level: str, target: str, state: str) -> dict:
    """You confirmed or rejected a suggestion (§6): written now, never changed by a later run."""
    if level not in ("streamer", "moment", "version") or state not in ("confirmed", "rejected"):
        raise ValueError("Confirm or reject a streamer or a moment.")
    if level == "streamer":
        target = str(target or "").strip().lstrip("@").lower()
        if not re.fullmatch(r"[\w.-]{1,60}", target):
            raise ValueError("That isn't a streamer's name.")
    elif level == "moment" and not str(target).isdigit():
        raise ValueError("That isn't a moment.")
    ledger.write(lambda c: ledger._set_match(c, str(post_id), level, str(target), state, time.time()))
    return {"ok": True}


def assign(post_ids: list, streamer: str) -> dict:
    """Which streamer? A streamer you give to these posts (one hashtag's group, or one post): confirmed links."""
    name = str(streamer or "").strip().lstrip("@").lower()
    if not re.fullmatch(r"[\w.-]{1,60}", name):
        raise ValueError("Type the streamer's channel name.")
    ids = [str(p) for p in post_ids or [] if p][:2000]
    if not ids:
        raise ValueError("Pick the posts first.")
    now = time.time()

    def go(c):
        n = 0
        for pid in ids:
            if c.execute("SELECT 1 FROM posts WHERE post_id=? AND moment_id IS NULL", (pid,)).fetchone():
                ledger._set_match(c, pid, "streamer", name, "confirmed", now)
                n += 1
        return n
    return {"ok": True, "assigned": ledger.write(go)}


# ------------------------------------------------------------------------------------------------- labels

def _clean_label(label) -> str:
    lb = re.sub(r"\s+", " ", str(label or "")).strip()[:MAX_LABEL]
    if not lb:
        raise ValueError("Type a label.")
    return lb


def _labels_of(c, mid: int) -> list:
    return [{"label": lb, "by": by} for lb, by in c.execute(
        "SELECT label, by FROM labels WHERE moment_id=? AND removed=0 ORDER BY by='you', label", (mid,))]


def add_label(moment_id: int, label: str) -> dict:
    """A label of yours on a moment (a removed one comes back as yours). Spelled as the label already is elsewhere
    ("drama" becomes "Drama" when that's in use). Returns the moment's labels."""
    lb = _clean_label(label)
    mid = int(moment_id)

    def go(c):
        if c.execute("SELECT 1 FROM moments WHERE moment_id=?", (mid,)).fetchone() is None:
            raise KeyError("moment")
        same = c.execute("SELECT label FROM labels WHERE lower(label)=lower(?) ORDER BY removed, by='auto' DESC LIMIT 1",
                         (lb,)).fetchone()
        spelled = same[0] if same else next((a for a in ledger.AUTO_LABELS if a.lower() == lb.lower()), lb)
        now = time.time()
        c.execute("INSERT INTO labels(moment_id, label, by, removed, at) VALUES (?,?,'you',0,?) ON CONFLICT(moment_id, "
                  "label) DO UPDATE SET removed=0, by='you', at=excluded.at", (mid, spelled, now))
        ledger._event(c, f"m:{mid}", "label_added", "you", now, "you", {"label": spelled})
        return _labels_of(c, mid)
    return {"labels": ledger.write(go)}


def remove_label(moment_id: int, label: str) -> dict:
    """Take a label off a moment. It stays off: the automatic labelling never adds it back."""
    lb = _clean_label(label)
    mid = int(moment_id)

    def go(c):
        now = time.time()
        c.execute("INSERT INTO labels(moment_id, label, by, removed, at) VALUES (?,?,'you',1,?) ON CONFLICT(moment_id, "
                  "label) DO UPDATE SET removed=1, by='you', at=excluded.at", (mid, lb, now))
        ledger._event(c, f"m:{mid}", "label_removed", "you", now, "you", {"label": lb})
        return _labels_of(c, mid)
    return {"labels": ledger.write(go)}


# ------------------------------------------------------------------------------------------------- saved questions

def _questions_path() -> str:
    import paths
    return os.path.join(str(paths.DATA_DIR), "history.json")


def _load_questions() -> list:
    try:
        with open(_questions_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        qs = d.get("questions") if isinstance(d, dict) else None
        return [q for q in qs or [] if isinstance(q, dict) and q.get("id") and q.get("name")]
    except (OSError, ValueError):
        return []


def _save_questions(qs: list):
    import persist
    persist.write_json(_questions_path(), {"v": 1, "questions": qs})


def questions() -> list:
    """The built-in questions, then yours, each {id, name, filters, pinned, built_in}."""
    return [dict(q, filters=norm_filters(q["filters"])) for q in BUILT_IN] + [
        dict(q, filters=norm_filters(q.get("filters")), built_in=False) for q in _load_questions()]


def save_question(name: str, filters: dict, pinned: bool = True, qid: str = "") -> list:
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
    if not name:
        raise ValueError("Give the question a name.")
    with _q_lock:
        qs = _load_questions()
        f = norm_filters(filters)
        if qid:
            q = next((x for x in qs if x["id"] == qid), None)
            if q is None:
                raise KeyError(qid)
            q.update(name=name, filters=f, pinned=bool(pinned))
        else:
            if any(x["name"].lower() == name.lower() for x in qs + list(BUILT_IN)):
                raise ValueError("You have a question with that name already.")
            if len(qs) >= MAX_QUESTIONS:
                raise ValueError(f"You can keep {MAX_QUESTIONS} questions. Remove one first.")
            qs.append({"id": f"q{int(time.time() * 1000):x}", "name": name, "filters": f, "pinned": bool(pinned),
                       "at": time.time()})
        _save_questions(qs)
    return questions()


def remove_question(qid: str) -> list:
    with _q_lock:
        qs = _load_questions()
        if not any(x["id"] == qid for x in qs):
            raise KeyError(qid)
        _save_questions([x for x in qs if x["id"] != qid])
    return questions()


# ------------------------------------------------------------------------------------------------- posted before (Review)

REUPLOAD_SIM = 0.6          # share of a clip's words also in a posted moment of another stream: a re-upload of it
REUPLOAD_WORDS = 8          # ... with at least this many distinct words to go on


def _wordset(text: str) -> set:
    return {w for w in re.findall(r"\w+", (text or "").lower()) if len(w) > 1}


def posted_in(pr: dict, now: Optional[float] = None) -> dict:
    """Review's "Posted before" (Phase 5): {clip key ("hype:3", "gem:1"): {"text", "how", "posted_at", "views",
    "post_id"}} for each moment of this project that's been posted already: the same moment (its key, or a moment
    linked to it, as Exports checks: ledger.posted_before), or a re-upload of the same stream (another stream of the
    same streamer whose posted moment has the same words). A different moment of the same stream says nothing.
    {} when the ledger isn't there; never raises."""
    try:
        return _posted_in(pr, now)
    except Exception as e:      # noqa: BLE001  Review works without it
        ledger._failed("posted_in", e)
        return {}


def _posted_in(pr: dict, now: Optional[float]) -> dict:
    clips = [("hype", d) for d in pr.get("clips") or [] if isinstance(d, dict)] + \
            [("gem", d) for d in pr.get("gems") or [] if isinstance(d, dict)]
    if not clips:
        return {}
    c = _conn()
    if c is None:
        return {}
    nums = _numbers()
    out: dict = {}
    try:
        posted_rows = c.execute(
            f"""SELECT p.post_id, p.moment_id, p.platform, p.account, p.posted_at, p.state, m.stream_id, {_WHO},
                m.words FROM posts p JOIN moments m ON m.moment_id = p.moment_id LEFT JOIN streams s ON
                s.stream_id = m.stream_id WHERE p.kind='short' ORDER BY coalesce(p.posted_at, p.first_seen) DESC"""
        ).fetchall()
        by_moment: dict = {}
        for row in posted_rows:
            by_moment.setdefault(row[1], []).append(row)
        links: dict = {}
        for a, b in c.execute("SELECT a, b FROM moment_links"):
            links.setdefault(a, set()).add(b)
            links.setdefault(b, set()).add(a)
        streamer = str(pr.get("streamer") or "").lower()
        theirs = [r for r in posted_rows if not streamer or r[7] == streamer]
        # this video's own stream(s): another moment of the same stream is never a re-upload of it
        mine_streams = set()
        if pr.get("workdir"):
            r = c.execute("SELECT stream_id FROM stream_aliases WHERE alias=?",
                          ("dir:" + ledger._norm_path(str(pr["workdir"])),)).fetchone()
            if r:
                mine_streams.add(r[0])
        try:        # the stream the video is, from its source (a clip found but not in the ledger yet has no alias)
            sid = ledger.stream_identity(pr, str(pr.get("workdir") or ""), str(pr.get("live") or ""))[0]
            if c.execute("SELECT 1 FROM streams WHERE stream_id=?", (sid,)).fetchone():
                mine_streams.add(sid)
        except Exception:       # noqa: BLE001
            pass
        mids = {}
        for kind, d in clips:
            r = c.execute("SELECT m.moment_id, m.stream_id FROM moment_aliases a JOIN moments m ON m.moment_id = "
                          "a.moment_id WHERE a.alias=?", ("k:" + ledger.moment_key(pr, d),)).fetchone()
            if r:
                mids[id(d)] = r[0]
                mine_streams.add(r[1])
        for kind, d in clips:
            mid = mids.get(id(d))
            ck = f"{kind}:{d.get('id')}"
            hit = None
            if mid is not None:
                for m in [mid, *sorted(links.get(mid, ()))]:
                    if by_moment.get(m):
                        hit = (by_moment[m][0], "same")
                        break
            if hit is None:
                words = d.get("words")
                text = ledger._words_text(words) if isinstance(words, list) else str(words or "")
                ws = _wordset(text)
                if len(ws) >= REUPLOAD_WORDS:
                    best = None
                    for row in theirs:
                        if row[1] == mid or row[6] in mine_streams:
                            continue
                        their = _wordset(row[8])
                        if not their:
                            continue
                        sim = len(ws & their) / len(ws)
                        if sim >= REUPLOAD_SIM and (best is None or sim > best[0]):
                            best = (sim, row)
                    if best:
                        hit = (best[1], "reupload")
            if hit is None:
                continue
            row, how = hit
            pid, _m, plat, acct, at, state = row[:6]
            n = nums.get(pid) or {}
            bits = ["Posted" + (f" on {ledger.day_text(at, now)}" if at else "")]
            if state == "gone":
                bits.append("since deleted")
            elif n.get("views") is not None:
                bits.append(f"{ledger.short_views(n['views'])} views")
            text = ", ".join(bits) + f" ({SITE_WORD.get(plat, plat)})"
            if how == "reupload":
                text += ", from another upload of this stream"
            out[ck] = {"text": text, "how": how, "posted_at": at, "views": n.get("views"), "post_id": pid,
                       "platform": plat}
    finally:
        c.close()
    return out
