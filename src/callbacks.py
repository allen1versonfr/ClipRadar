"""
Callbacks and running jokes (6.15.0, F4 of docs/plans/clip-intelligence-future.md): the phrases one streamer comes back
to on different streams that other streamers don't say, found in the words of the ledger's moments. No AI: counting.

A phrase is two or three words said in a row. It counts as a running joke when
  - it was said in moments of at least MIN_STREAMS of the streamer's streams (a re-upload doesn't add one),
  - it isn't something they say all the time (more than MAX_SHARE of their streams, once there are enough to tell):
    a greeting or a verbal habit links everything to everything,
  - it has two words that mean something (not "you know what"), and no other streamer in the ledger says it.

Only what was transcribed can be found: a moment with no captions has no words. Reads the ledger, never writes it.
"""

from __future__ import annotations

import math
import re
from typing import Optional

import chattitles
import history
import ledger
import titles

MIN_STREAMS = 2
MAX_SHARE = 0.34            # said on more than this share of the streams with words: how they talk, not a bit
SHARE_FROM = 9              # ... judged from this many streams; under it a phrase may be on 3 at most
MAX_PHRASES = 60            # a streamer's strongest
MAX_CHECKED = 400           # phrases looked up among the other streamers' moments
MAX_LINKED = 5              # earlier moments shown for one phrase
SAME_WORDS = 0.6            # two moments sharing this much of their words are the same thing said again, or uploaded twice

_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)?")
# talk that fills a sentence: never what makes a phrase someone's own
FILLER = {"yall", "y'all", "ain't", "it'll", "i'll", "i've", "i'd", "we're", "we'll", "we've", "you're", "you'll", "you've",
          "he's", "she's", "they're", "that's", "there's", "what's", "who's", "where's", "isn't", "wasn't", "didn't",
          "doesn't", "couldn't", "wouldn't", "shouldn't", "won't", "haven't", "hasn't", "aren't", "weren't", "hold", "guess",
          "mean", "literally", "actually", "basically", "honestly", "gotta", "kinda", "sorta", "shit", "fuck", "fucking",
          "damn", "hell", "ass", "bitch", "god", "holy", "man", "boy", "girl", "guys", "one", "two", "three", "four",
          "five", "ten", "hundred", "thousand", "million", "minutes", "seconds", "hours", "hour", "minute", "second", "times", "day",
          "days", "month", "months", "wait", "stop", "yep", "nah", "nope", "hey", "bye", "sir", "bit", "lot", "way", "who",
          "or", "any", "than", "been", "into", "off", "down", "because", "could", "should", "subscribe", "subs", "sub",
          "follow", "gifted", "prime", "appreciate", "welcome", "send", "put", "leave", "start", "turn", "call", "called"}
COMMON = frozenset(chattitles.STOP) | frozenset(titles.TOPIC_STOP) | frozenset(FILLER)


def tokens(text: str) -> list:
    return [w.replace("’", "'") for w in _WORD.findall((text or "").lower())]


def _telling(w: str) -> bool:
    return len(w) > 2 and not w.isdigit() and w not in COMMON


def phrases(text: str) -> set:
    """The two- and three-word phrases of a moment's words that could be someone's own: they start and end on a word
    that means something, and the two aren't the same ("no no no", "run run")."""
    ws = tokens(text)
    out = set()
    for n in (2, 3):
        for i in range(len(ws) - n + 1):
            g = ws[i:i + n]
            if g[0] != g[-1] and _telling(g[0]) and _telling(g[-1]):
                out.add(" ".join(g))
    return out


def _groups(rows: list, links: dict) -> tuple:
    """({moment: the stream it counts for}, {moment: the first moment it's a copy of}). Streams that hold a moment linked by
    the ledger (live and VOD) count as one. A copy is a moment with nearly the same words as an earlier one: a re-upload,
    or a greeting or an ad read said the same way every time. It never counts as coming back."""
    def finder(root):
        def find(x):
            while root.get(x, x) != x:
                x = root[x]
            return x
        return find
    sroot: dict = {}
    find = finder(sroot)
    stream = {r[0]: r[1] for r in rows}
    for a, bs in links.items():
        for b in bs:
            if a in stream and b in stream and find(stream[a]) != find(stream[b]):
                x, y = sorted((find(stream[a]), find(stream[b])))
                sroot[y] = x
    # compared only where they share a run of five words
    croot: dict = {}
    copy = finder(croot)
    seen: dict = {}
    words: dict = {}
    for r in rows:          # oldest first
        mid, ws = r[0], tokens(r[5])
        words[mid] = set(ws)
        for i in range(len(ws) - 4):
            o = seen.setdefault(tuple(ws[i:i + 5]), mid)
            if o != mid and copy(o) != copy(mid) and \
                    len(words[o] & words[mid]) >= SAME_WORDS * min(len(words[o]), len(words[mid])):
                croot[copy(mid)] = copy(o)
    return {m: find(s) for m, s in stream.items()}, {m: copy(m) for m in stream}


def _find(c, names: list) -> dict:
    """{"phrases": [{"phrase", "streams", "moments": [ids, oldest first]}], "streams": n, "moments": {id: row}} for one
    streamer (every spelling of them in names)."""
    marks = ",".join("?" * len(names))
    rows = c.execute(f"""SELECT m.moment_id, m.stream_id, m.title, coalesce(s.started_at, m.first_seen), m.start, m.words,
                         s.source FROM moments m LEFT JOIN streams s ON s.stream_id = m.stream_id
                         WHERE {history._WHO} IN ({marks}) AND m.words <> ''""", names).fetchall()
    rows.sort(key=lambda r: (r[3] or 0, r[4] or 0, r[0]))
    links: dict = {}
    for a, b in c.execute("SELECT a, b FROM moment_links"):
        links.setdefault(a, set()).add(b)
    of, copy = _groups(rows, links)
    total = len(set(of.values()))
    most = max(3, int(MAX_SHARE * total)) if total >= SHARE_FROM else 3
    at: dict = {}
    for r in rows:
        for p in phrases(r[5]):
            at.setdefault(p, []).append(r[0])
    found = []
    for p, mids in at.items():
        firsts: dict = {}
        for m in mids:
            firsts.setdefault(copy[m], m)
        mids = list(firsts.values())            # one of each set of copies, the oldest
        n = len({of[m] for m in mids})
        if MIN_STREAMS <= n <= most:
            # rarer is more telling, coming back more often is too, and a longer phrase is less of an accident
            found.append((n * math.log(1 + total / n) * (1.25 if p.count(" ") == 2 else 1.0), p, n, mids))
    found.sort(key=lambda x: (-x[0], x[1]))
    # "the barrel monster ate" finds "barrel monster" and "barrel monster ate": one bit, not two
    kept: list = []
    others = f"SELECT 1 FROM moments_fts f JOIN moments m ON m.moment_id = f.rowid LEFT JOIN streams s ON " \
             f"s.stream_id = m.stream_id WHERE moments_fts MATCH ? AND {history._WHO} NOT IN ({marks}, '') LIMIT 1"
    for _sc, p, n, mids in found[:MAX_CHECKED]:
        ids = set(mids)
        if any(ids <= set(k["moments"]) and (p in k["phrase"] or k["phrase"] in p or len(set(p.split()) & set(k["phrase"].split())) > 1)
               for k in kept):
            continue
        if c.execute(others, ('words : "' + p.replace('"', '""') + '"', *names)).fetchone():
            continue
        kept.append({"phrase": p, "streams": n, "moments": mids})
        if len(kept) >= MAX_PHRASES:
            break
    return {"phrases": kept, "streams": total, "of": of, "copy": copy,
            "moments": {r[0]: {"moment_id": r[0], "title": r[2], "when": r[3], "start": r[4], "source": r[6] or ""} for r in rows}}


def _for(c, streamer: str) -> dict:
    mg = ledger.merged(c)
    names = history._group(streamer, mg)
    return history._kept("callbacks:" + names[0], history._ledger_version(), None, lambda: _find(c, names))


def _said(m: dict) -> dict:
    return {"moment_id": m["moment_id"], "title": m["title"], "when": m["when"], "start": m["start"],
            "link": history.source_link(m["source"], m["start"])}


def running(streamer: str) -> dict:
    """GET /api/history/running?streamer=: a streamer's running jokes, the strongest first."""
    if not str(streamer or "").strip():
        raise ValueError("Pick a streamer first.")
    c = history._conn()
    if c is None:
        return {"phrases": [], "streams": 0}
    try:
        d = _for(c, str(streamer))
    finally:
        c.close()
    return {"streams": d["streams"], "phrases": [
        {"phrase": p["phrase"], "streams": p["streams"], "moments": len(p["moments"]),
         "first": d["moments"][p["moments"][0]]["when"], "last": d["moments"][p["moments"][-1]]["when"]} for p in d["phrases"]]}


def _linked(d: dict, said: set, mid: int, before: Optional[float] = None) -> list:
    """The running jokes in moment mid's phrases, with where else they were said: other streams only, newest first."""
    stream, same = d["of"].get(mid), d["copy"].get(mid)
    out = []
    for p in d["phrases"]:
        if p["phrase"] not in said:
            continue
        ms = [d["moments"][m] for m in p["moments"] if d["of"].get(m) != stream and d["copy"].get(m) != same]
        ms = [m for m in ms if before is None or (m["when"] or 0) < before]
        if ms:
            out.append({"phrase": p["phrase"], "count": len(ms), "moments": [_said(m) for m in reversed(ms[-MAX_LINKED:])]})
    return out[:3]


def of_moment(moment_id: int) -> dict:
    """GET /api/history/callbacks?moment=: what a History row connects to."""
    c = history._conn()
    if c is None:
        return {"links": []}
    try:
        r = c.execute(f"SELECT {history._WHO}, m.words FROM moments m LEFT JOIN streams s ON s.stream_id = m.stream_id "
                      "WHERE m.moment_id=?", (int(moment_id),)).fetchone()
        if not r or not r[0] or not r[1]:
            return {"links": []}
        d = _for(c, r[0])
        return {"links": _linked(d, phrases(r[1]), int(moment_id))}
    finally:
        c.close()


def in_project(pr: dict) -> dict:
    """GET /api/history/callbacks?pid=: Review's "Callback", {"<kind>:<clip id>": [links]}. Only earlier streams count.
    Never raises: Review works without it."""
    try:
        c = history._conn()
        if c is None or not pr.get("streamer"):
            if c is not None:
                c.close()
            return {}
        try:
            d = _for(c, str(pr["streamer"]))
            out = {}
            for kind, clips in (("hype", pr.get("clips") or []), ("gem", pr.get("gems") or [])):
                for x in clips:
                    if not isinstance(x, dict):
                        continue
                    r = c.execute("SELECT m.moment_id, coalesce(s.started_at, m.first_seen) FROM moment_aliases a JOIN "
                                  "moments m ON m.moment_id = a.moment_id LEFT JOIN streams s ON s.stream_id = m.stream_id "
                                  "WHERE a.alias=?", ("k:" + ledger.moment_key(pr, x),)).fetchone()
                    if not r or r[0] not in d["of"]:
                        continue        # not in the ledger with its words yet
                    hit = _linked(d, phrases(ledger._words_text(x.get("words"))), r[0], r[1])
                    if hit:
                        out[f"{kind}:{x.get('id')}"] = hit
            return out
        finally:
            c.close()
    except Exception as e:      # noqa: BLE001
        ledger._failed("callbacks", e)
        return {}
