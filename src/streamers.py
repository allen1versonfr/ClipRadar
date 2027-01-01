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
  merge(names, keep)           several streamers (a VOD or clips channel, a YouTube handle) counted as one
  split(name)                  a merged streamer back on its own
  creator(handle, uploader, title)  whose YouTube video it is: the streamer Clip Radar already knows by that name (6.13.0)
  link_channels()              YouTube channels of streamers it knows, merged into them on their own (6.13.0)
  not_same(names)              "Possibly the same streamer" suggestions you turned down, remembered

Merges are kept as names pointing at the streamer you kept (ledger.merged), never by rewriting rows: every count
here, in History and in the matcher reads through them, so posts and moments from a merged channel land on the kept
streamer, and Split puts both back as they were.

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
    return ledger.streamer_key(name)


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


# ------------------------------------------------------------------------------------------------- merged streamers

def _members(mg: dict, name: str) -> list:
    """The names counted as this streamer: its own, then every one merged into it."""
    return [name] + sorted(a for a, b in mg.items() if b == name)


def _spellings(names: list) -> list:
    """Each name as moments and streams may have it written: as is, and as a YouTube handle (@name)."""
    return sorted({n for n in names} | {"@" + n for n in names})


def _in(xs: list) -> str:
    return ",".join("?" * len(xs))


def _kept_name(c, name: str) -> str:
    """The streamer a name counts as: the one it was merged into, else itself."""
    return ledger.merged(c).get(name, name)


# A name's stem, for "Possibly the same streamer": no @, dots or underscores, and none of the words clip, VOD and
# news channels add (jasontheweenvod, yugi2xlive, ttvnova)
_AFFIXES = ("clips", "clip", "vods", "vod", "live", "irl", "news", "tv", "ttv", "archive", "archives", "highlights",
            "yt", "official")
TIE_POSTS = 2       # posts tying two names together (a post of one that's of the other's moment) to suggest them


def stem(name) -> str:
    s = re.sub(r"[^a-z0-9]", "", norm(name))
    while True:
        for a in _AFFIXES:
            if s.endswith(a) and len(s) - len(a) >= 3:
                s = s[:-len(a)]
                break
            if a in ("ttv", "tv") and s.startswith(a) and len(s) - len(a) >= 3:
                s = s[len(a):]
                break
        else:
            return s


def _ties(c, mg: dict) -> dict:
    """{(a, b): how many things tie them}: posts named for one streamer that are of the other's moment, and moments
    the matcher linked (the live moment and its VOD's), between streamers counted apart."""
    out: dict = {}

    def add(a, b, n):
        a, b = norm(a), norm(b)
        a, b = mg.get(a, a), mg.get(b, b)
        if a and b and a != b:
            k = (min(a, b), max(a, b))
            out[k] = out.get(k, 0) + n
    for a, b, n in c.execute(f"""SELECT p.streamer, {_MOMENT_WHO}, count(*) FROM posts p JOIN moments m ON
            m.moment_id = p.moment_id LEFT JOIN streams s ON s.stream_id = m.stream_id WHERE p.streamer <> ''
            GROUP BY 1, 2"""):
        add(a, b, n)
    for a, b in c.execute(f"""SELECT {_MOMENT_WHO.replace('m.', 'm1.').replace('s.', 's1.')},
            {_MOMENT_WHO.replace('m.', 'm2.').replace('s.', 's2.')} FROM moment_links l
            JOIN moments m1 ON m1.moment_id = l.a LEFT JOIN streams s1 ON s1.stream_id = m1.stream_id
            JOIN moments m2 ON m2.moment_id = l.b LEFT JOIN streams s2 ON s2.stream_id = m2.stream_id"""):
        add(a, b, TIE_POSTS)        # a linked pair of moments is the same stream: that alone is enough
    return out


def _not_same(c) -> set:
    try:
        return {(a, b) for a, b in c.execute("SELECT a, b FROM streamer_not_same")}
    except Exception:       # noqa: BLE001  a ledger made before merging
        return set()


def suggestions(c, names: list, mg: dict) -> list:
    """"Possibly the same streamer": groups of streamers (each already merged-resolved) with the same stem, or tied
    by TIE_POSTS posts (one when a name starts with the other's: cinna, cinnaliive), minus pairs you said aren't the
    same. Nothing is merged. [{"names": [...], "keep": the suggested name to keep, "why": "name" | "posts"}]."""
    no = _not_same(c)
    edges: dict = {}

    def edge(a, b, why):
        k = (min(a, b), max(a, b))
        if a != b and k not in no:
            edges.setdefault(k, why)
    by_stem: dict = {}
    for n in names:
        st = stem(n)
        if len(st) >= 3:
            by_stem.setdefault(st, []).append(n)
    for group in by_stem.values():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                edge(a, b, "name")
    known = set(names)
    for (a, b), n in _ties(c, mg).items():
        if a in known and b in known and (n >= TIE_POSTS or a.startswith(b) or b.startswith(a)):
            edge(a, b, "posts")
    # connected groups
    parent = {n: n for k in edges for n in k}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in edges:
        parent[find(a)] = find(b)
    groups: dict = {}
    for n in parent:
        groups.setdefault(find(n), []).append(n)
    out = []
    for g in groups.values():
        # the plain name first (the one that is its own stem, else the shortest): the one to keep; then A to Z
        g.sort(key=lambda n: (len(stem(n)) != len(n.replace("_", "").replace(".", "")), len(n), n))
        g[1:] = sorted(g[1:])
        whys = {w for k, w in edges.items() if k[0] in g}
        out.append({"names": g, "keep": g[0], "why": "name" if whys == {"name"} else "posts"})
    out.sort(key=lambda x: x["names"][0])
    return out


# ------------------------------------------------------------------------------------------------- the list and a page

# ------------------------------------------------------------------------------------------------- YouTube channels
#
# 6.13.0: a streamer's YouTube channel (@JasonTheWeenVODs) is the streamer (jasontheween), not somebody else. A channel
# is matched by its name only: the same stem as exactly one streamer known from Twitch or your targets, or one you
# merged it into. Not the same and Split are your word: neither is ever undone here.

VERSION = [0]           # goes up when merges change, so names worked out before are worked out again


def _twitch_people(c, mg: dict) -> dict:
    """{stem: {streamer it counts as: True when it's a target}} for everyone known from Twitch or a Twitch target."""
    out: dict = {}

    def add(name, who, target=False):
        st, who = stem(name), norm(who)
        if len(st) >= 3 and who:
            people = out.setdefault(st, {})
            people[who] = people.get(who, False) or target
    for (who,) in c.execute("SELECT DISTINCT streamer FROM streams WHERE platform='twitch' AND streamer<>''"):
        add(who, who)
    for t in _targets():
        if t.get("platform") == "twitch":
            add(t.get("channel"), t.get("channel"), True)
    return out


def _kept_apart(c, name: str) -> set:
    """The streamers you said this name isn't: Not the same, or Split from them."""
    out = {b if a == name else a for a, b in _not_same(c) if name in (a, b)}
    for (detail,) in c.execute("SELECT detail FROM events WHERE subject=? AND kind='split'", (f"s:{name}",)):
        try:
            out.add(norm(json.loads(detail or "{}").get("from")))
        except (ValueError, AttributeError):
            pass
    return out


def _match(c, mg: dict, people: dict, handle: str, uploader: str = "") -> str:
    """The Twitch streamer a YouTube channel belongs to, '' when none or more than one fits."""
    name = norm(handle)
    apart = _kept_apart(c, name) if name else set()
    if name in mg:                                  # you (or Clip Radar) merged it already
        return _login(mg, people, mg[name])
    if name and name in mg.values() and _login(mg, people, name) != name:     # you kept the YouTube name
        return _login(mg, people, name)
    for text in (name, uploader):
        st = stem(text)
        # a short name ("kai") is only trusted for a streamer you target
        fits = {w for w, target in people.get(st, {}).items() if len(st) >= 4 or target}
        fits = {w for w in fits if w not in apart and mg.get(w, w) not in apart}
        whos = {mg.get(w, w) for w in fits}
        if len(whos) > 1 and st in fits:             # jason and jasontv both stream: "Jason VODs" is jason's
            fits, whos = {st}, {mg.get(st, st)}
        if len(whos) == 1:
            return st if st in fits else sorted(fits, key=lambda w: (len(w), w))[0]
    return ""


def _login(mg: dict, people: dict, kept: str) -> str:
    """A merged streamer's Twitch name, which is what they're known by; the name you kept when there's none."""
    twitch = {w for group in people.values() for w in group}
    if kept in twitch:
        return kept
    return next((w for w in sorted(twitch, key=lambda w: (len(w), w)) if mg.get(w, w) == kept), kept)


_ARCHIVE = re.compile(r"(clips?|vods?|archives?|highlights|news)\b", re.I)


def _titled(people: dict, title: str) -> str:
    """The one streamer a video's title names ("Yugi2x reacts to..."), '' when it names none or several."""
    words = re.findall(r"[a-z0-9_]+", str(title or "").lower())
    said = {"".join(words[i:i + n]) for n in (1, 2, 3) for i in range(len(words) - n + 1)}
    hits = {w for group in people.values() for w in group if len(w) >= 4 and w in said}
    return hits.pop() if len(hits) == 1 else ""


def creator(handle: str, uploader: str = "", title: str = "") -> str:
    """Whose YouTube video this is, by its channel's @handle and name: the streamer Clip Radar knows ("jasontheween"
    for @JasonTheWeenVODs), or '' when it isn't one it knows. A clips or VODs channel named after nobody it knows
    goes by the one streamer the video's title names. Never raises."""
    c = _conn()
    if c is None:
        return ""
    try:
        mg = ledger.merged(c)
        people = _twitch_people(c, mg)
        who = _match(c, mg, people, handle, uploader)
        if not who and (_ARCHIVE.search(norm(handle)) or _ARCHIVE.search(uploader or "")):
            who = _titled(people, title)
            who = "" if who in _kept_apart(c, norm(handle)) else who
        return who
    except Exception:       # noqa: BLE001  not knowing whose it is never stops a video
        return ""
    finally:
        c.close()


def link_channels(handle: str = "", uploader: str = "") -> int:
    """Merge YouTube channels into the streamer they belong to, so Streamers, History and Results count them as one:
    the one given, or every one in the history. Split takes one back out, for good. Returns how many were merged."""
    c = _conn()
    if c is None:
        return 0
    try:
        mg = ledger.merged(c)
        people = _twitch_people(c, mg)
        twitch = {w for group in people.values() for w in group}
        if handle:
            names = {norm(handle)}
        else:
            names = {norm(w) for (w,) in c.execute("SELECT DISTINCT streamer FROM streams WHERE platform='youtube'")}
            names |= {norm(t.get("channel")) for t in _targets() if t.get("platform") == "youtube"}
        found = []
        for n in sorted(names):
            if not NAME.match(n) or n in twitch or n in mg or n in mg.values():
                continue
            who = _match(c, mg, people, n, uploader)
            if who and mg.get(who, who) != n:
                found.append((n, who))
    finally:
        c.close()
    if not found:
        return 0
    now = time.time()

    def go(c):
        done = 0
        for n, who in found:
            now_mg = ledger.merged(c)
            k = now_mg.get(who, who)
            if n in now_mg or n == k:
                continue
            c.execute("INSERT INTO streamer_merges(name, kept, at) VALUES (?,?,?) ON CONFLICT(name) DO NOTHING", (n, k, now))
            ledger._event(c, f"s:{n}", "merged", "auto", now, "auto", {"into": k})
            done += 1
        return done
    n = ledger.write(go)
    if n:
        VERSION[0] += 1
        _log("linked", n=n)
        ledger.match_posts()
    return n


def link_soon(handle: str = "", uploader: str = "", delay: float = 0.0) -> None:
    """link_channels in the background: nothing waits for it, and a history that can't be written is left for next time."""
    def go():
        try:
            link_channels(handle, uploader)
        except Exception:       # noqa: BLE001
            pass
    t = threading.Timer(delay, go)
    t.daemon, t.name = True, "streamer-link"
    t.start()


def known_names() -> list:
    """Every streamer's name Clip Radar has seen, for the spell check: targets, streams, and names you merged."""
    out = [str(t.get(k) or "") for t in _targets() for k in ("name", "channel")]
    c = _conn()
    if c is not None:
        try:
            out += [str(x or "") for r in c.execute("SELECT name, display FROM streamers") for x in r]
            out += [str(w or "") for (w,) in c.execute("SELECT DISTINCT streamer FROM streams")]
        except Exception:       # noqa: BLE001
            pass
        finally:
            c.close()
    return sorted({n.strip().lstrip("@") for n in out if n.strip().lstrip("@")})


def streamer_list(now: Optional[float] = None) -> dict:
    """Every streamer Clip Radar knows of: anyone with moments, posts, a target, or something you filled in; names you
    merged counted as the streamer you kept. {"rows": [...], "same": suggestions, "ledger": mode}. Each row: name,
    display, status, status_word, moments, kept, streams, posts, median_pct, pct_n, median_views, target, merged."""
    c = _conn()
    if c is None:
        return {"rows": [], "same": [], "ledger": ledger.status().get("mode", "off")}
    try:
        mg = ledger.merged(c)
        rows: dict = {}
        spelt: dict = {}        # {name: "@name"} for a name only seen as a YouTube handle

        def row(who):
            n = norm(who)
            if not n:
                return None
            if str(who).strip().startswith("@"):
                spelt.setdefault(n, "@" + n)
            else:
                spelt[n] = n
            k = mg.get(n, n)
            return rows.setdefault(k, {"name": k, "display": "", "status": "", "moments": 0, "kept": 0, "streams": 0,
                                       "posts": [], "merged": set()})
        for n, disp, st in c.execute("SELECT name, display, status FROM streamers"):
            r = row(n)
            if r is not None and norm(n) == r["name"]:      # a merged name's status and display aren't shown
                r["display"], r["status"] = disp or "", st or ""
        for who, n, kept, streams in c.execute(
                f"SELECT {_MOMENT_WHO} AS who, count(*), sum(m.decision='kept'), count(DISTINCT m.stream_id) FROM "
                "moments m LEFT JOIN streams s ON s.stream_id = m.stream_id GROUP BY who"):
            r = row(who)
            if r is not None:
                r["moments"] += n
                r["kept"] += kept or 0
                r["streams"] += streams
        cols = ("post_id", "kind", "platform", "account", "moment_id", "posted_at", "state", "made_here", "who")
        for rec in c.execute(_POSTS):
            p = dict(zip(cols, rec))
            r = row(p["who"])
            if r is not None:
                r["posts"].append(p)
        tnames = _target_names()
        for n in tnames:
            row(n)
        for a, b in mg.items():
            if b in rows:
                rows[b]["merged"].add(a)
        same = suggestions(c, sorted(rows), mg)
    finally:
        c.close()
    nums = _numbers([p["post_id"] for r in rows.values() for p in r["posts"]])
    out = []
    for n, r in rows.items():
        st = _stats(r["posts"], nums)
        disp = r["display"] or (tnames.get(n) or [{}])[0].get("name") or spelt.get(n) or n
        out.append({"name": n, "display": disp, "status": r["status"], "status_word": STATUS_WORDS.get(r["status"], ""),
                    "moments": r["moments"], "kept": r["kept"], "streams": r["streams"], "posts": st["posts"],
                    "long_posts": st["long"]["posts"], "median_pct": st["median_pct"], "pct_n": st["pct_n"],
                    "median_views": st["median_views"], "target": any(m in tnames for m in [n, *r["merged"]]),
                    "merged": [spelt.get(m, m) for m in sorted(r["merged"])]})
    out.sort(key=lambda x: (-x["posts"], -x["moments"], x["name"]))
    shown = {x["name"]: x["display"] for x in out}
    for g in same:
        g["display"] = [shown.get(n, spelt.get(n, n)) for n in g["names"]]
    return {"rows": out, "same": same, "ledger": ledger.status().get("mode", "off")}


def _twitch_login(c, names: list, tnames: dict) -> str:
    for name in names:
        for t in tnames.get(name) or []:
            if t.get("platform") == "twitch":
                return norm(t.get("channel"))
    for name in names:
        r = c.execute("SELECT 1 FROM streams WHERE lower(streamer)=? AND platform='twitch' LIMIT 1", (name,)).fetchone()
        if r:
            return name
    return ""


def page(name: str) -> dict:
    """Everything a streamer's page shows, counted over the streamer and every name merged into it. A merged name
    gives the page of the streamer it was merged into ("name" says which). Raises KeyError for a name Clip Radar has
    never seen."""
    name = _check_name(name)
    c = _conn()
    if c is None:
        raise ledger.Unavailable("Clip Radar's history isn't there yet, so there's nothing to show.")
    tnames = _target_names()
    try:
        mg = ledger.merged(c)
        name = mg.get(name, name)
        names = _members(mg, name)
        sp = _spellings(names)
        r = _row(c, name)
        who = c.execute(f"SELECT count(*), sum(m.decision='kept'), count(DISTINCT m.stream_id) FROM moments m LEFT JOIN "
                        f"streams s ON s.stream_id = m.stream_id WHERE {_MOMENT_WHO} IN ({_in(sp)})", sp).fetchone()
        cols = ("post_id", "kind", "platform", "account", "moment_id", "posted_at", "state", "made_here", "who")
        posts = [dict(zip(cols, x)) for x in c.execute(f"SELECT * FROM ({_POSTS}) WHERE who IN ({_in(sp)})", sp)]
        if (not r and not (who and who[0]) and not posts and not any(n in tnames for n in names)
                and len(names) == 1):
            raise KeyError(name)
        games = [{"game": g, "moments": n, "streams": s} for g, n, s in c.execute(
            f"SELECT m.game, count(*), count(DISTINCT m.stream_id) FROM moments m LEFT JOIN streams s ON "
            f"s.stream_id = m.stream_id WHERE {_MOMENT_WHO} IN ({_in(sp)}) AND m.game <> '' GROUP BY m.game "
            f"ORDER BY count(DISTINCT m.stream_id) DESC, count(*) DESC LIMIT ?", (*sp, GAMES))]
        platforms = [(norm(w), w, p) for w, p in c.execute(
            f"SELECT DISTINCT lower(streamer), platform FROM streams WHERE lower(streamer) IN ({_in(sp)}) AND "
            "platform<>''", sp)]
        span = c.execute("SELECT min(coalesce(started_at, first_seen)), max(coalesce(started_at, first_seen)) FROM "
                         f"streams WHERE lower(streamer) IN ({_in(sp)})", sp).fetchone()
        log = [{"id": i, "note": n, "at": a, "from": "" if norm(w) == name else w} for i, n, a, w in c.execute(
            f"SELECT id, note, at, streamer FROM streamer_log WHERE streamer IN ({_in(names)}) ORDER BY at DESC, id DESC",
            names)]
        login = _twitch_login(c, names, tnames)
        merged_rows = []
        try:
            direct = dict(c.execute(f"SELECT name, kept FROM streamer_merges WHERE name IN ({_in(names)})", names))
            at = dict(c.execute(f"SELECT name, at FROM streamer_merges WHERE name IN ({_in(names)})", names))
        except Exception:       # noqa: BLE001  a ledger made before merging
            direct, at = {}, {}
        handle = {n for n, w, _p in platforms if w.startswith("@")} | {
            norm(w) for (w,) in c.execute(f"SELECT DISTINCT lower(streamer) FROM moments WHERE lower(streamer) IN "
                                          f"({_in(sp)}) AND streamer LIKE '@%'", sp)}
        for n in names[1:]:
            mr = _row(c, n)
            merged_rows.append({"name": n, "display": (mr.get("display") if mr else "") or ("@" + n if n in handle else n),
                                "at": at.get(n),
                                "into": norm(direct.get(n, name)), "status": (mr or {}).get("status", ""),
                                "status_word": STATUS_WORDS.get((mr or {}).get("status", ""), "") if mr and mr.get(
                                    "status") else "",
                                "notes": (mr or {}).get("notes", ""), "collaborators": (mr or {}).get("collaborators", ""),
                                "others": (mr or {}).get("others", "")})
    finally:
        c.close()
    nums = _numbers([p["post_id"] for p in posts])
    channels = [{"platform": t.get("platform", ""), "channel": t.get("channel", ""), "source": t.get("source", ""),
                 "target": True, "on": bool(t.get("on", True))} for n in names for t in tnames.get(n) or []]
    for n, spelt, p in platforms:
        if p == "twitch" and not any(ch["platform"] == p and norm(ch["channel"]).split("/")[-1] == n for ch in channels):
            channels.append({"platform": p, "channel": n, "source": f"https://www.twitch.tv/{n}", "target": False,
                             "on": False})
        elif p == "youtube" and spelt.startswith("@") and not any(
                ch["platform"] == p and norm(ch["channel"]).split("/")[-1] == n for ch in channels):
            channels.append({"platform": p, "channel": spelt, "source": f"https://www.youtube.com/{spelt}",
                             "target": False, "on": False})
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
            "stats": st, "learned": learned, "log": log, "twitch": login, "merged": merged_rows,
            "vod_views": vv if vv else None, "statuses": [
                {"value": s, "label": STATUS_WORDS[s]} for s in STATUSES]}


# ------------------------------------------------------------------------------------------------- what you fill in

def _resolve(name) -> str:
    """A name as you typed it, as the streamer it counts as (the one it was merged into)."""
    name = _check_name(name)
    c = _conn()
    if c is None:
        return name
    try:
        return _kept_name(c, name)
    finally:
        c.close()


def _ensure(c, name: str):
    c.execute("INSERT INTO streamers(name, first_seen, origin) VALUES (?,?,?) ON CONFLICT(name) DO NOTHING",
              (name, time.time(), "you"))


def update(name: str, patch: dict) -> dict:
    """status, notes, collaborators, others (who else clips them). Returns the page."""
    name = _resolve(name)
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
    name = _resolve(name)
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
    """An entry of the streamer's log, or of a name merged into them (the page shows them together)."""
    name = _resolve(name)

    def go(c):
        names = _members(ledger.merged(c), name)
        c.execute(f"DELETE FROM streamer_log WHERE id=? AND streamer IN ({_in(names)})", (int(entry), *names))
    ledger.write(go)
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
        mg = ledger.merged(c)
        name = mg.get(name, name)
        login = _twitch_login(c, _members(mg, name), _target_names())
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
        c.execute("DELETE FROM viewer_moments WHERE stream_id=?", (s,))
        c.execute("UPDATE posts SET stream_id=NULL WHERE stream_id=?", (s,))
        out["streams"] += c.execute("DELETE FROM streams WHERE stream_id=?", (s,)).rowcount
    c.execute("DELETE FROM streamers WHERE name=?", (name,))
    return out


def forget(name: str, history: bool = False) -> dict:
    """§9: the status, notes, log and the rest you filled in deleted. history: also their streams,
    moments, versions, posts and readings, which reading the files again never brings back. Returns the counts."""
    name = _resolve(name)

    def go(c):
        # everything the page shows: the streamer and every name merged into them
        names = _members(ledger.merged(c), name)
        out: dict = {}
        for n in names:
            for k, v in _forget(c, n, bool(history)).items():
                out[k] = out.get(k, 0) + v
        c.execute(f"DELETE FROM streamer_merges WHERE name IN ({_in(names)}) OR kept IN ({_in(names)})", (*names, *names))
        return out
    out = ledger.write(go)
    if history:
        import streamsearch
        streamsearch.sweep()            # 6.76.0: what was said on their streams, and their chat
    try:
        import outcome
        outcome.log("streamers", "forgot", history=bool(history), moments=out["moments"], posts=out["posts"])
    except Exception:       # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------------------------------------- merging

def merge(names: list, keep: str) -> dict:
    """Count several streamers as one (a streamer's VOD or clips channel, their YouTube handle): every name is merged
    into keep, which keeps its status, notes and log; the others' stay with them and come back with Split. Merging
    into a name that was itself merged merges into the streamer it counts as. Returns keep's page."""
    keep = _check_name(keep)
    picked = [_check_name(n) for n in (names or [])]
    now = time.time()

    def go(c):
        mg = ledger.merged(c)
        k = mg.get(keep, keep)
        others = sorted({mg.get(n, n) for n in picked} - {k})
        if not others:
            raise ValueError("Pick at least two different streamers to merge.")
        for o in others:
            c.execute("INSERT INTO streamer_merges(name, kept, at) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET "
                      "kept=excluded.kept, at=excluded.at", (o, k, now))
            ledger._event(c, f"s:{o}", "merged", "you", now, "you", {"into": k})
        return k
    k = ledger.write(go)
    VERSION[0] += 1
    _log("merged", n=len(set(picked) | {keep}))
    ledger.match_posts()
    return page(k)


def split(name: str) -> dict:
    """A merged streamer on its own again, with everything it had (names merged into it come along). Returns the
    page of the streamer it was merged into."""
    name = _check_name(name)

    def go(c):
        r = c.execute("SELECT kept FROM streamer_merges WHERE name=?", (name,)).fetchone()
        if not r:
            raise KeyError(f"{name} isn't merged into another streamer.")
        c.execute("DELETE FROM streamer_merges WHERE name=?", (name,))
        ledger._event(c, f"s:{name}", "split", "you", time.time(), "you", {"from": r[0]})
        return ledger.merged(c).get(r[0], r[0])
    kept = ledger.write(go)
    VERSION[0] += 1
    _log("split")
    ledger.match_posts()
    return page(kept)


def not_same(names: list) -> dict:
    """"Not the same": a "Possibly the same streamer" suggestion turned down, remembered for every pair in it."""
    picked = sorted({_check_name(n) for n in (names or [])})
    if len(picked) < 2:
        raise ValueError("Pick at least two streamers.")
    now = time.time()
    pairs = [(a, b) for i, a in enumerate(picked) for b in picked[i + 1:]]
    ledger.write(lambda c: c.executemany(
        "INSERT INTO streamer_not_same(a, b, at) VALUES (?,?,?) ON CONFLICT(a, b) DO NOTHING",
        [(a, b, now) for a, b in pairs]))
    VERSION[0] += 1
    return streamer_list()


def _log(what: str, **kw):
    try:
        import outcome
        outcome.log("streamers", what, **kw)
    except Exception:       # noqa: BLE001
        pass
