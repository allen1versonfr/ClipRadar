"""
Streamer pages (Clip Intelligence, Phase 4: docs/plans/clip-intelligence-primary.md §8, §5, §9).

One page per streamer, opened from Streamers, Targets and Results. What Clip Radar knows comes from the ledger (moments,
posts and the matcher's links) and performance.json (each post's views and its "better than N%"); what you fill in
(status, notes, a dated log, collaborators, who else clips them) is kept in the ledger only. The status is a label for
you: it changes nothing about posting.

  streamer_list()              every streamer: status, moments, posts, median pct and views
  page(name)                   everything a streamer's page shows
  update(name, patch)          status, notes, collaborators, who else clips them
  add_log / remove_log         the dated log
  vod_views(name)              the average views of their recent Twitch broadcasts, asked for at most once a day (§5)
  forget(name, history)        Forget a streamer (§9)

Ground rule: a page that can't be read says so.

(Agreements, the permission check and credit text were dropped from Phase 4 by the owner on 17 Dec 2026.)
"""

from __future__ import annotations

import json
import re
import statistics
import threading
import time
from datetime import date
from typing import Callable, Optional

import ledger

STATUSES = ("", "contacted", "replied", "approved", "declined")
STATUS_WORDS = {"": "Not contacted", "contacted": "Contacted", "replied": "Replied", "approved": "Approved",
                "declined": "Declined"}
VOD_VIEWS_EVERY = 86400         # §5: one request per streamer per day
VOD_VIEWS_LAST = 20             # the most recent past broadcasts averaged
MAX_TEXT = 4000
GAMES = 8
NAME = re.compile(r"^[\w.-]{1,60}$")

_asking: set = set()
_ask_lock = threading.Lock()
VOD_ASK: Optional[Callable[[str], tuple]] = None        # tests: login -> (average views or None, broadcasts)


def norm(name) -> str:
    return str(name or "").strip().lstrip("@").lower()


def _check_name(name) -> str:
    n = norm(name)
    if not NAME.match(n):
        raise ValueError("That isn't a streamer's name.")
    return n


def _today() -> date:
    return date.today()


def _day(v) -> Optional[date]:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _median(vals: list):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    m = statistics.median(vals)
    return int(round(m))


# ------------------------------------------------------------------------------------------------- reading

# A post's streamer: its own (clip info or the matcher's link), else its moment's, else its stream's (a long upload)
_POSTS = """SELECT p.post_id, p.kind, p.platform, p.account, p.moment_id, p.posted_at, p.state,
    (p.learn_key <> '' OR p.version_id IS NOT NULL) AS made_here,
    lower(coalesce(nullif(p.streamer, ''), nullif(m.streamer, ''), nullif(s.streamer, ''), '')) AS who
    FROM posts p LEFT JOIN moments m ON m.moment_id = p.moment_id
    LEFT JOIN streams s ON s.stream_id = coalesce(p.stream_id, m.stream_id)"""
_MOMENT_WHO = "lower(coalesce(nullif(m.streamer, ''), s.streamer, ''))"


def _conn():
    try:
        return ledger._read_conn()
    except Exception:       # noqa: BLE001
        return None


def _numbers(keys: list) -> dict:
    """{post key: {"views", "pct", "takedown"}} from performance.json: the numbers Results shows for each post."""
    if not keys:
        return {}
    try:
        import performance
        with performance._lock:
            d = performance._load()
            pct = performance.scored(d, performance.USUAL_SPAN)[0]
            out = {}
            for k in keys:
                p = d["posts"].get(k)
                if not isinstance(p, dict):
                    continue
                last = p.get("last") or (p.get("snaps") or [None])[-1] or {}
                td = p.get("takedown") if isinstance(p.get("takedown"), dict) else {}
                out[k] = {"views": last.get("views"), "pct": pct.get(k), "takedown": td.get("verdict", ""),
                          "state": p.get("state", "")}
            return out
    except Exception:       # noqa: BLE001  views can't be read: the page shows counts without them
        return {}


def _stats(posts: list, nums: dict) -> dict:
    """posts: rows of _POSTS for one streamer."""
    short = [p for p in posts if p["kind"] == "short"]
    long_ = [p for p in posts if p["kind"] != "short"]
    pcts = [nums[p["post_id"]]["pct"] for p in short if p["post_id"] in nums]
    views = [nums[p["post_id"]]["views"] for p in short if p["post_id"] in nums]
    tds = [nums[p["post_id"]]["takedown"] for p in posts if p["post_id"] in nums]
    return {"posts": len(short), "made_here": sum(1 for p in short if p["made_here"]),
            "matched": sum(1 for p in short if not p["made_here"]),
            "posted_moments": len({p["moment_id"] for p in short if p["moment_id"] is not None}),
            "median_pct": _median(pcts), "pct_n": sum(1 for v in pcts if v is not None),
            "median_views": _median(views), "views_n": sum(1 for v in views if v is not None),
            "long": {"posts": len(long_), "median_views": _median([nums[p["post_id"]]["views"] for p in long_
                                                                   if p["post_id"] in nums])},
            "takedowns": {"removed": tds.count("removed"), "restricted": tds.count("restricted")}}


def _row(c, name: str) -> dict:
    r = c.execute("SELECT name, display, status, notes, collaborators, others, vod_views, changed, first_seen FROM "
                  "streamers WHERE name=?", (name,)).fetchone()
    if not r:
        return {}
    return dict(zip(("name", "display", "status", "notes", "collaborators", "others", "vod_views", "changed",
                     "first_seen"), r))


def _targets() -> list:
    try:
        import targets
        return targets.load()
    except Exception:       # noqa: BLE001
        return []


def _target_names() -> dict:
    """{streamer name: [targets]}: a target is a streamer by its name and its channel."""
    out: dict = {}
    for t in _targets():
        for n in {norm(t.get("name")), norm(t.get("channel")).split("/")[-1]}:
            if n:
                out.setdefault(n, []).append(t)
    return out


def streamer_list(now: Optional[float] = None) -> dict:
    """Every streamer Clip Radar knows of: anyone with moments, posts, a target, or something you filled in.
    {"rows": [...], "ledger": mode}. Each row: name, display, status, status_word, moments, kept, streams, posts,
    median_pct, pct_n, median_views, target."""
    c = _conn()
    if c is None:
        return {"rows": [], "ledger": ledger.status().get("mode", "off")}
    try:
        rows: dict = {}

        def row(n):
            return rows.setdefault(n, {"name": n, "display": "", "status": "", "moments": 0, "kept": 0, "streams": 0,
                                       "posts": []})
        for n, disp, st in c.execute("SELECT name, display, status FROM streamers"):
            n = norm(n)
            if n:
                r = row(n)
                r["display"], r["status"] = disp or "", st or ""
        for who, n, kept, streams in c.execute(
                f"SELECT {_MOMENT_WHO} AS who, count(*), sum(m.decision='kept'), count(DISTINCT m.stream_id) FROM "
                "moments m LEFT JOIN streams s ON s.stream_id = m.stream_id GROUP BY who"):
            if who:
                r = row(who)
                r.update(moments=n, kept=kept or 0, streams=streams)
        cols = ("post_id", "kind", "platform", "account", "moment_id", "posted_at", "state", "made_here", "who")
        for rec in c.execute(_POSTS):
            p = dict(zip(cols, rec))
            if p["who"]:
                row(p["who"])["posts"].append(p)
        tnames = _target_names()
        for n in tnames:
            row(n)
    finally:
        c.close()
    nums = _numbers([p["post_id"] for r in rows.values() for p in r["posts"]])
    out = []
    for n, r in rows.items():
        st = _stats(r["posts"], nums)
        disp = r["display"] or (tnames.get(n) or [{}])[0].get("name") or n
        out.append({"name": n, "display": disp, "status": r["status"], "status_word": STATUS_WORDS.get(r["status"], ""),
                    "moments": r["moments"], "kept": r["kept"], "streams": r["streams"], "posts": st["posts"],
                    "long_posts": st["long"]["posts"], "median_pct": st["median_pct"], "pct_n": st["pct_n"],
                    "median_views": st["median_views"], "target": n in tnames})
    out.sort(key=lambda x: (-x["posts"], -x["moments"], x["name"]))
    return {"rows": out, "ledger": ledger.status().get("mode", "off")}


def _twitch_login(c, name: str, tnames: dict) -> str:
    for t in tnames.get(name) or []:
        if t.get("platform") == "twitch":
            return norm(t.get("channel"))
    r = c.execute("SELECT 1 FROM streams WHERE streamer=? AND platform='twitch' LIMIT 1", (name,)).fetchone()
    return name if r else ""


def page(name: str) -> dict:
    """Everything a streamer's page shows. Raises KeyError for a name Clip Radar has never seen."""
    name = _check_name(name)
    c = _conn()
    if c is None:
        raise ledger.Unavailable("Clip Radar's history isn't there yet, so there's nothing to show.")
    tnames = _target_names()
    try:
        r = _row(c, name)
        who = c.execute(f"SELECT count(*), sum(m.decision='kept'), count(DISTINCT m.stream_id) FROM moments m LEFT JOIN "
                        f"streams s ON s.stream_id = m.stream_id WHERE {_MOMENT_WHO} = ?", (name,)).fetchone()
        cols = ("post_id", "kind", "platform", "account", "moment_id", "posted_at", "state", "made_here", "who")
        posts = [dict(zip(cols, x)) for x in c.execute(f"SELECT * FROM ({_POSTS}) WHERE who = ?", (name,))]
        if not r and not (who and who[0]) and not posts and name not in tnames:
            raise KeyError(name)
        games = [{"game": g, "moments": n, "streams": s} for g, n, s in c.execute(
            f"SELECT m.game, count(*), count(DISTINCT m.stream_id) FROM moments m LEFT JOIN streams s ON "
            f"s.stream_id = m.stream_id WHERE {_MOMENT_WHO} = ? AND m.game <> '' GROUP BY m.game "
            f"ORDER BY count(DISTINCT m.stream_id) DESC, count(*) DESC LIMIT ?", (name, GAMES))]
        platforms = [p for (p,) in c.execute("SELECT DISTINCT platform FROM streams WHERE streamer=? AND platform<>''",
                                            (name,))]
        span = c.execute("SELECT min(coalesce(started_at, first_seen)), max(coalesce(started_at, first_seen)) FROM "
                         "streams WHERE streamer=?", (name,)).fetchone()
        log = [{"id": i, "note": n, "at": a} for i, n, a in c.execute(
            "SELECT id, note, at FROM streamer_log WHERE streamer=? ORDER BY at DESC, id DESC", (name,))]
        login = _twitch_login(c, name, tnames)
    finally:
        c.close()
    nums = _numbers([p["post_id"] for p in posts])
    channels = [{"platform": t.get("platform", ""), "channel": t.get("channel", ""), "source": t.get("source", ""),
                 "target": True, "on": bool(t.get("on", True))} for t in tnames.get(name) or []]
    for p in platforms:
        if p in ("twitch",) and not any(ch["platform"] == p for ch in channels):
            channels.append({"platform": p, "channel": name, "source": f"https://www.twitch.tv/{name}", "target": False,
                             "on": False})
    try:
        import learning
        learned = learning.explain(name)
    except Exception:       # noqa: BLE001
        learned = None
    try:
        vv = json.loads(r.get("vod_views") or "{}") if r else {}
    except ValueError:
        vv = {}
    st = _stats(posts, nums)
    return {"name": name, "display": (r.get("display") if r else "") or (tnames.get(name) or [{}])[0].get("name") or name,
            "status": (r or {}).get("status", ""), "status_word": STATUS_WORDS.get((r or {}).get("status", ""), ""),
            "notes": (r or {}).get("notes", ""), "collaborators": (r or {}).get("collaborators", ""),
            "others": (r or {}).get("others", ""), "channels": channels, "games": games,
            "moments": {"found": (who[0] or 0) if who else 0, "kept": (who[1] or 0) if who else 0,
                        "streams": (who[2] or 0) if who else 0, "posted": st["posted_moments"]},
            "first": span[0] if span else None, "last": span[1] if span else None,
            "stats": st, "learned": learned, "log": log, "twitch": login,
            "vod_views": vv if vv else None, "statuses": [
                {"value": s, "label": STATUS_WORDS[s]} for s in STATUSES]}


# ------------------------------------------------------------------------------------------------- what you fill in

def _ensure(c, name: str):
    c.execute("INSERT INTO streamers(name, first_seen, origin) VALUES (?,?,?) ON CONFLICT(name) DO NOTHING",
              (name, time.time(), "you"))


def update(name: str, patch: dict) -> dict:
    """status, notes, collaborators, others (who else clips them). Returns the page."""
    name = _check_name(name)
    sets = {}
    if "status" in patch:
        if patch["status"] not in STATUSES:
            raise ValueError("Pick a status from the list.")
        sets["status"] = patch["status"]
    for k in ("notes", "collaborators", "others"):
        if k in patch:
            sets[k] = str(patch[k] or "")[:MAX_TEXT]
    if not sets:
        raise ValueError("Nothing to change.")

    def go(c):
        _ensure(c, name)
        c.execute(f"UPDATE streamers SET {', '.join(f'{k}=?' for k in sets)}, changed=? WHERE name=?",
                  (*sets.values(), time.time(), name))
        if "status" in sets:
            ledger._event(c, f"s:{name}", "status", "you", time.time(), "you", {"status": sets["status"]})
    ledger.write(go)
    return page(name)


def add_log(name: str, note: str, day: str = "") -> dict:
    name = _check_name(name)
    note = str(note or "").strip()[:MAX_TEXT]
    if not note:
        raise ValueError("Write what happened.")
    d = _day(day) if day else _today()
    if not d:
        raise ValueError("Enter the date as a day, month and year.")
    at = time.mktime(d.timetuple()) + 12 * 3600

    def go(c):
        _ensure(c, name)
        c.execute("INSERT INTO streamer_log(streamer, note, at, origin) VALUES (?,?,?,?)", (name, note, at, "you"))
    ledger.write(go)
    return page(name)


def remove_log(name: str, entry: int) -> dict:
    name = _check_name(name)
    ledger.write(lambda c: c.execute("DELETE FROM streamer_log WHERE id=? AND streamer=?", (int(entry), name)))
    return page(name)


# ------------------------------------------------------------------------------------------------- VOD views (§5)

def twitch_vod_views(login: str, gql: Optional[Callable] = None) -> tuple:
    """(average views of the channel's last VOD_VIEWS_LAST past broadcasts, how many). One request to Twitch's public
    GQL, with its timeout. (None, 0) when the channel has none; raises when Twitch can't be asked."""
    if VOD_ASK is not None:
        return VOD_ASK(login)
    import twitchclips
    if not re.fullmatch(r"\w{1,40}", login or ""):
        return None, 0
    q = ('query{user(login:%s){videos(first:%d,type:ARCHIVE,sort:TIME){edges{node{viewCount}}}}}'
         % (json.dumps(login.lower()), VOD_VIEWS_LAST))
    d = (gql or twitchclips._gql)(q)
    user = ((d or {}).get("data") or {}).get("user")
    if not user:
        return None, 0
    counts = [int((e.get("node") or {}).get("viewCount") or 0) for e in ((user.get("videos") or {}).get("edges") or [])
              if isinstance(e, dict)]
    return (int(round(sum(counts) / len(counts))) if counts else None), len(counts)


def vod_views(name: str, now: Optional[float] = None) -> dict:
    """The average views of the streamer's recent Twitch broadcasts: the saved value while it's under a day old,
    else asked for once (§5: one request per streamer per day, whatever the answer). A refusal is logged; the page
    shows the last value with its date. {"avg", "n", "at", "asked", "error", "twitch"}."""
    name = _check_name(name)
    now = now if now is not None else time.time()
    c = _conn()
    if c is None:
        return {"twitch": "", "error": "Clip Radar's history isn't available, so Twitch wasn't asked."}
    try:
        login = _twitch_login(c, name, _target_names())
        r = _row(c, name)
    finally:
        c.close()
    try:
        saved = json.loads(r.get("vod_views") or "{}") if r else {}
    except ValueError:
        saved = {}
    if not login:
        return {"twitch": "", "error": ""}
    if now - float(saved.get("asked") or 0) < VOD_VIEWS_EVERY:
        return dict(saved, twitch=login)
    with _ask_lock:
        if name in _asking:
            return dict(saved, twitch=login, asking=True)
        _asking.add(name)
    try:
        try:
            avg, n = twitch_vod_views(login)
            rec = {"avg": avg, "n": n, "at": now, "asked": now,
                   "error": "" if n else "Twitch lists no past broadcasts for this channel."}
        except Exception as e:      # noqa: BLE001  a refusal: logged, the last value kept, not asked again today
            rec = dict(saved, asked=now, error="Twitch didn't answer. The last value is shown.")
            try:
                import outcome
                outcome.log("streamers", "failed", step="vod views", kind=type(e).__name__)
            except Exception:       # noqa: BLE001
                pass

        def go(c):
            _ensure(c, name)
            c.execute("UPDATE streamers SET vod_views=? WHERE name=?", (json.dumps(rec, sort_keys=True), name))
        try:
            ledger.write(go)
        except ledger.Unavailable:
            pass
        return dict(rec, twitch=login)
    finally:
        with _ask_lock:
            _asking.discard(name)


# ------------------------------------------------------------------------------------------------- forget (§9)

def _forget(c, name: str, history: bool) -> dict:
    out = {"log": c.execute("DELETE FROM streamer_log WHERE streamer=?", (name,)).rowcount,
           "streams": 0, "moments": 0, "versions": 0, "posts": 0, "readings": 0}
    c.execute("UPDATE streamers SET status='', notes='', collaborators='', others='', vod_views='', changed=NULL "
              "WHERE name=?", (name,))
    c.execute("DELETE FROM events WHERE subject=?", (f"s:{name}",))
    if not history:
        return out
    now = time.time()
    streams = [s for (s,) in c.execute("SELECT stream_id FROM streams WHERE lower(streamer)=?", (name,))]
    sset = set(streams)
    moments = [m for m, sid, who in c.execute("SELECT moment_id, stream_id, lower(streamer) FROM moments")
               if who == name or sid in sset]
    mset = set(moments)
    versions = [v for v, m in c.execute("SELECT version_id, moment_id FROM versions") if m in mset]
    posts = [p for p, who in c.execute(f"SELECT post_id, who FROM ({_POSTS})") if who == name]
    posts += [p for p, m in c.execute("SELECT post_id, moment_id FROM posts") if m in mset and p not in posts]
    tomb = ([f"s:{s}" for s in streams] + [f"v:{v}" for v in versions] + [f"p:{p}" for p in posts]
            + [f"a:{a}" for s in streams for (a,) in c.execute("SELECT alias FROM stream_aliases WHERE stream_id=? "
                                                              "AND alias NOT LIKE 'dir:%'", (s,))])
    c.executemany("INSERT INTO forgotten(what, at) VALUES (?,?) ON CONFLICT(what) DO NOTHING", [(t, now) for t in tomb])
    for p in posts:
        out["readings"] += c.execute("DELETE FROM readings WHERE post_id=?", (p,)).rowcount
        c.execute("DELETE FROM matches WHERE post_id=?", (p,))
        c.execute("DELETE FROM events WHERE subject=?", (f"p:{p}",))
        out["posts"] += c.execute("DELETE FROM posts WHERE post_id=?", (p,)).rowcount
    for v in versions:
        c.execute("DELETE FROM matches WHERE level='version' AND target=?", (v,))
        c.execute("DELETE FROM events WHERE subject=?", (f"v:{v}",))
        out["versions"] += c.execute("DELETE FROM versions WHERE version_id=?", (v,)).rowcount
    for m in moments:
        c.execute("DELETE FROM matches WHERE level='moment' AND target=?", (str(m),))
        c.execute("UPDATE posts SET moment_id=NULL WHERE moment_id=?", (m,))
        for q in ("DELETE FROM events WHERE subject=?",):
            c.execute(q, (f"m:{m}",))
        for q in ("DELETE FROM moment_aliases WHERE moment_id=?", "DELETE FROM labels WHERE moment_id=?",
                  "DELETE FROM moment_links WHERE a=? OR b=?"):
            c.execute(q, (m,) * q.count("?"))
        out["moments"] += c.execute("DELETE FROM moments WHERE moment_id=?", (m,)).rowcount
    c.execute("DELETE FROM matches WHERE level='streamer' AND target=?", (name,))
    c.execute("UPDATE posts SET streamer='' WHERE streamer=?", (name,))
    for s in streams:
        c.execute("DELETE FROM stream_aliases WHERE stream_id=?", (s,))
        c.execute("UPDATE posts SET stream_id=NULL WHERE stream_id=?", (s,))
        out["streams"] += c.execute("DELETE FROM streams WHERE stream_id=?", (s,)).rowcount
    c.execute("DELETE FROM streamers WHERE name=?", (name,))
    return out


def forget(name: str, history: bool = False) -> dict:
    """§9: the status, notes, log and the rest you filled in deleted. history: also their streams,
    moments, versions, posts and readings, which reading the files again never brings back. Returns the counts."""
    name = _check_name(name)
    out = ledger.write(lambda c: _forget(c, name, bool(history)))
    try:
        import outcome
        outcome.log("streamers", "forgot", history=bool(history), moments=out["moments"], posts=out["posts"])
    except Exception:       # noqa: BLE001
        pass
    return out
