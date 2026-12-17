"""
Streamer pages (Clip Intelligence, Phase 4: docs/plans/clip-intelligence-primary.md §8, §5, §9).

One page per streamer, opened from Streamers, Targets and Results. What Clip Radar knows comes from the ledger (moments,
posts and the matcher's links) and performance.json (each post's views and its "better than N%"); what you fill in
(status, notes, a dated log, collaborators, who else clips them, agreements) is kept in the ledger only.

  streamer_list()              every streamer: status, moments, posts, median pct and views, agreement state
  page(name)                   everything a streamer's page shows
  update(name, patch)          status, notes, collaborators, who else clips them
  add_log / remove_log         the dated log
  save_agreement / remove_agreement
  permission(streamer, platform, account)
                               the check Exports and Schedule make before a post (warn, never block)
  credit_for / add_credit      a current agreement's credit text, added to a caption once
  vod_views(name)              the average views of their recent Twitch broadcasts, asked for at most once a day (§5)
  forget(name, history)        Forget a streamer (§9)

Ground rule: a page that can't be read says so; the permission check and the credit text say nothing when the
ledger can't be read, and never stop a post.

Agreements: one or more per streamer. Platforms allowed, the accounts it covers (none ticked: all of yours),
monetisation and compilations allowed, credit text, a start date, an optional end date and a revoked date. An
agreement past its end date, revoked, or not started yet counts as none.

The permission check (permission()):
  declined (the status you set)                                   warn: "You marked Jason as declined."
  a current agreement covers the platform and account             fine; its credit text is added to the caption
  agreements on file, none covering (ended, revoked, other        warn, naming why
    platform or account)
  no agreement on file at all                                     a quiet note
A warning has a key; a scheduled post remembers the keys it was scheduled with (poster.py), and a new warning it
wasn't scheduled with holds it under Needs you.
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
SITES = ("tiktok", "youtube")
SITE_NAME = {"tiktok": "TikTok", "youtube": "YouTube"}
VOD_VIEWS_EVERY = 86400         # §5: one request per streamer per day
VOD_VIEWS_LAST = 20             # the most recent past broadcasts averaged
MAX_TEXT = 4000
MAX_LINE = 300
MAX_LIST = 20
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


def _day_text(d: Optional[date], today: Optional[date] = None) -> str:
    if not d:
        return ""
    today = today or _today()
    return f"{d.day} {d.strftime('%b')}" + (f" {d.year}" if d.year != today.year else "")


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


def _agreements(c, name: str) -> list:
    out = []
    for aid, detail, at in c.execute("SELECT id, detail, at FROM agreements WHERE streamer=? ORDER BY id", (name,)):
        try:
            a = json.loads(detail) if detail else {}
        except ValueError:
            a = {}
        if isinstance(a, dict):
            out.append(dict(clean_agreement(a, strict=False), id=aid, saved=at))
    return out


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


def agreement_state(ags: list, today: Optional[date] = None) -> str:
    """current: one is in force today (for some platform); ended: there are agreements, none in force; none."""
    today = today or _today()
    if not ags:
        return "none"
    return "current" if any(in_force(a, today) for a in ags) else "ended"


def streamer_list(now: Optional[float] = None) -> dict:
    """Every streamer Clip Radar knows of: anyone with moments, posts, a target, or something you filled in.
    {"rows": [...], "ledger": mode}. Each row: name, display, status, status_word, moments, kept, streams, posts,
    median_pct, pct_n, median_views, agreement (current / ended / none), target."""
    c = _conn()
    if c is None:
        return {"rows": [], "ledger": ledger.status().get("mode", "off")}
    try:
        rows: dict = {}

        def row(n):
            return rows.setdefault(n, {"name": n, "display": "", "status": "", "moments": 0, "kept": 0, "streams": 0,
                                       "posts": [], "ags": []})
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
        for n, detail in c.execute("SELECT streamer, detail FROM agreements"):
            try:
                a = json.loads(detail)
            except ValueError:
                continue
            if isinstance(a, dict) and norm(n) in rows:
                rows[norm(n)]["ags"].append(clean_agreement(a, strict=False))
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
                    "median_views": st["median_views"], "agreement": agreement_state(r["ags"]),
                    "target": n in tnames})
    out.sort(key=lambda x: (-x["posts"], -x["moments"], x["name"]))
    return {"rows": out, "ledger": ledger.status().get("mode", "off")}


def _twitch_login(c, name: str, tnames: dict) -> str:
    for t in tnames.get(name) or []:
        if t.get("platform") == "twitch":
            return norm(t.get("channel"))
    r = c.execute("SELECT 1 FROM streams WHERE streamer=? AND platform='twitch' LIMIT 1", (name,)).fetchone()
    return name if r else ""


def _accounts() -> list:
    try:
        import performance
        with performance._lock:
            acc = performance._load()["accounts"]
        return [{"key": k, "name": a.get("name") or k, "platform": a.get("platform", "")} for k, a in acc.items()
                if a.get("platform") in SITES]
    except Exception:       # noqa: BLE001
        return []


def page(name: str, today: Optional[date] = None) -> dict:
    """Everything a streamer's page shows. Raises KeyError for a name Clip Radar has never seen."""
    name = _check_name(name)
    today = today or _today()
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
        ags = _agreements(c, name)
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
    for a in ags:
        a["in_force"] = in_force(a, today)
        a["state"] = _agreement_word(a, today)
    st = _stats(posts, nums)
    return {"name": name, "display": (r.get("display") if r else "") or (tnames.get(name) or [{}])[0].get("name") or name,
            "status": (r or {}).get("status", ""), "status_word": STATUS_WORDS.get((r or {}).get("status", ""), ""),
            "notes": (r or {}).get("notes", ""), "collaborators": (r or {}).get("collaborators", ""),
            "others": (r or {}).get("others", ""), "channels": channels, "games": games,
            "moments": {"found": (who[0] or 0) if who else 0, "kept": (who[1] or 0) if who else 0,
                        "streams": (who[2] or 0) if who else 0, "posted": st["posted_moments"]},
            "first": span[0] if span else None, "last": span[1] if span else None,
            "stats": st, "learned": learned, "log": log, "agreements": ags,
            "agreement": agreement_state(ags, today), "twitch": login,
            "vod_views": vv if vv else None, "accounts": _accounts(), "statuses": [
                {"value": s, "label": STATUS_WORDS[s]} for s in STATUSES]}


# ------------------------------------------------------------------------------------------------- agreements

def clean_agreement(a: dict, strict: bool = True) -> dict:
    """An agreement as stored. strict: raises ValueError with a sentence for what's wrong (saving one)."""
    platforms = [p for p in SITES if p in (a.get("platforms") or [])]
    accounts = [str(x)[:120] for x in (a.get("accounts") or []) if str(x).strip()][:MAX_LIST]
    start, end, revoked = _day(a.get("start")), _day(a.get("end")), _day(a.get("revoked"))
    if strict:
        if not platforms:
            raise ValueError("Tick at least one platform the agreement allows.")
        if not start:
            raise ValueError("Enter the day the agreement starts.")
        if a.get("end") and not end or a.get("revoked") and not revoked:
            raise ValueError("Enter dates as a day, month and year.")
        if end and end < start:
            raise ValueError("The end date is before the start date.")
    return {"platforms": platforms, "accounts": accounts, "monetisation": bool(a.get("monetisation")),
            "compilations": bool(a.get("compilations")), "credit": str(a.get("credit") or "").strip()[:MAX_LINE],
            "start": start.isoformat() if start else "", "end": end.isoformat() if end else "",
            "revoked": revoked.isoformat() if revoked else "", "note": str(a.get("note") or "").strip()[:MAX_LINE]}


def in_force(a: dict, today: Optional[date] = None) -> bool:
    """Started, not past its end date, not revoked (a revoked date counts from that day)."""
    today = today or _today()
    start, end, revoked = _day(a.get("start")), _day(a.get("end")), _day(a.get("revoked"))
    return bool(start and start <= today and (not end or today <= end) and (not revoked or today < revoked))


def covers(a: dict, site: str, account: str = "", today: Optional[date] = None) -> bool:
    """In force today, for that platform, and for that account (an agreement naming no account covers all of yours;
    an account Clip Radar doesn't know yet is covered by any agreement for the platform)."""
    accts = a.get("accounts") or []
    return in_force(a, today) and site in (a.get("platforms") or []) and (not accts or not account or account in accts)


def _agreement_word(a: dict, today: date) -> str:
    start, end, revoked = _day(a.get("start")), _day(a.get("end")), _day(a.get("revoked"))
    if revoked and revoked <= today:
        return f"Revoked on {_day_text(revoked, today)}"
    if end and end < today:
        return f"Ended on {_day_text(end, today)}"
    if start and start > today:
        return f"Starts on {_day_text(start, today)}"
    return f"In force until {_day_text(end, today)}" if end else "In force"


def permission(streamer: str, platform: str, account: Optional[str] = None, today: Optional[date] = None) -> dict:
    """Before a clip of this streamer is posted on platform (tiktok, shorts or youtube), to account (default: the one
    your newest post on that site went to). {} when there's no streamer or the ledger can't be read. Else {"level":
    "ok" | "warn" | "note", "text", "key", "credit", "streamer"}: warn and note never block anything."""
    name = norm(streamer)
    site = ledger.SITE.get(str(platform or "").lower(), str(platform or "").lower())
    if not name or site not in SITES:
        return {}
    today = today or _today()
    try:
        c = _conn()
    except Exception:       # noqa: BLE001
        return {}
    if c is None:
        return {}
    try:
        r = _row(c, name)
        ags = _agreements(c, name)
        acct = ledger.account_for(c, site) if account is None else account
    except Exception:       # noqa: BLE001  a check that can't run never stops a post
        return {}
    finally:
        c.close()
    disp = (r.get("display") if r else "") or name
    out = {"streamer": name, "level": "", "text": "", "key": "", "credit": ""}
    ok = [a for a in ags if covers(a, site, acct, today)]
    if r.get("status") == "declined":
        return dict(out, level="warn", key="declined", text=f"You marked {disp} as declined.")
    if ok:
        credit = next((a["credit"] for a in ok if a["credit"]), "")
        return dict(out, level="ok", credit=credit, text=f"Your agreement with {disp} covers {SITE_NAME[site]}.")
    if not ags:
        return dict(out, level="note", key="none", text=f"No agreement with {disp} on file.")
    a = ags[-1]
    why = _agreement_word(a, today)
    if in_force(a, today):
        why = f"doesn't cover {SITE_NAME[site]}" if site not in a["platforms"] else "doesn't cover this account"
        text = f"Your agreement with {disp} {why}."
    else:
        text = f"Your agreement with {disp}: {why[0].lower()}{why[1:]}."
    return dict(out, level="warn", key=f"agreement:{a['id']}:{why}", text=text)


def add_credit(text: str, credit: str, sep: str = " ") -> str:
    """The credit text added to a caption once: nothing when it's there already (any case)."""
    credit = (credit or "").strip()
    text = text or ""
    if not credit or credit.lower() in text.lower():
        return text
    return f"{text.rstrip()}{sep}{credit}" if text.strip() else credit


_credit_cache: dict = {}        # (streamer, site) -> (when, credit): Exports' list asks for every clip on each poll
CREDIT_FOR = 20.0


def credit_for(streamer: str, platform: str, now: Optional[float] = None) -> str:
    """The credit text of a current agreement covering this post, or "" (asked at most every CREDIT_FOR seconds)."""
    name = norm(streamer)
    if not name:
        return ""
    k, t = (name, ledger.SITE.get(platform, platform)), now if now is not None else time.time()
    hit = _credit_cache.get(k)
    if hit is None or t - hit[0] > CREDIT_FOR:
        p = permission(name, platform)
        hit = _credit_cache[k] = (t, p.get("credit", "") if p.get("level") == "ok" else "")
        if len(_credit_cache) > 500:
            _credit_cache.clear()
    return hit[1]


def _changed():
    """Something you filled in changed: the cached credit texts are asked for again."""
    _credit_cache.clear()


def with_credit(it: dict, platform: str, text: str, sep: str = " ") -> str:
    """A queue item's caption (or YouTube description) with its streamer's credit text, once. Never raises."""
    try:
        return add_credit(text, credit_for(str(it.get("streamer") or ""), platform), sep)
    except Exception:       # noqa: BLE001
        return text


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
    _changed()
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
    _changed()
    return page(name)


def remove_log(name: str, entry: int) -> dict:
    name = _check_name(name)
    ledger.write(lambda c: c.execute("DELETE FROM streamer_log WHERE id=? AND streamer=?", (int(entry), name)))
    return page(name)


def save_agreement(name: str, agreement: dict, entry: Optional[int] = None) -> dict:
    """Add an agreement, or change one (entry: its id). Returns the page."""
    name = _check_name(name)
    a = clean_agreement(agreement if isinstance(agreement, dict) else {})

    def go(c):
        _ensure(c, name)
        detail = json.dumps(a, sort_keys=True)
        if entry is None:
            c.execute("INSERT INTO agreements(streamer, detail, at, origin) VALUES (?,?,?,?)",
                      (name, detail, time.time(), "you"))
        elif c.execute("UPDATE agreements SET detail=?, at=? WHERE id=? AND streamer=?",
                       (detail, time.time(), int(entry), name)).rowcount == 0:
            raise KeyError("That agreement isn't there any more.")
        ledger._event(c, f"s:{name}", "agreement", "you", time.time(), "you", a)
    ledger.write(go)
    _changed()
    return page(name)


def remove_agreement(name: str, entry: int) -> dict:
    name = _check_name(name)
    ledger.write(lambda c: c.execute("DELETE FROM agreements WHERE id=? AND streamer=?", (int(entry), name)))
    _changed()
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
    out = {"agreements": c.execute("DELETE FROM agreements WHERE streamer=?", (name,)).rowcount,
           "log": c.execute("DELETE FROM streamer_log WHERE streamer=?", (name,)).rowcount,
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
    """§9: notes, log and agreements deleted (and the status and the rest you filled in). history: also their streams,
    moments, versions, posts and readings, which reading the files again never brings back. Returns the counts."""
    name = _check_name(name)
    out = ledger.write(lambda c: _forget(c, name, bool(history)))
    _changed()
    try:
        import outcome
        outcome.log("streamers", "forgot", history=bool(history), moments=out["moments"], posts=out["posts"])
    except Exception:       # noqa: BLE001
        pass
    return out
