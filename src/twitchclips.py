"""
Clips viewers made from a Twitch VOD (4.45), as a signal for ranking its moments.

When people watch a stream or its VOD, some of them clip what they liked. Twitch records each clip's VOD,
where in it the clip starts, how long it is and how many views it has had. That's a different kind of
evidence from chat and sound: not how loud the reaction was, but that someone thought the moment was worth
keeping, and that others watched it. It finds what chat and audio miss: a quiet clutch play, a moment chat
was too busy to react to, a long setup whose payoff is what got clipped.

Where they come from: Twitch's public GQL (the same endpoint and web client id emotes.py uses for a
channel's id), with no sign-in. Twitch doesn't let anonymous clients page past the first page of a list
(the second page fails its integrity check, measured 5 Nov 2026). So it asks for the channel's 100 most
viewed clips of the last day, then the last week and so on up to the period that covers the VOD's age,
and keeps the ones from this VOD. Shorter periods find more of a recent VOD's clips: on an 11-hour xQc
VOD a day old, the last day's list had 85 of its clips and the last week's only 12. On an older VOD
it's the clips that stood out that month, which is still what counts. It also asks for the VOD's own list,
from its start and from its end (vod_edges), which on most VODs holds far more of its clips.

Where a clip is: Twitch's videoOffsetSeconds is where the clip ends, not where it starts (see parse).

Everything here is optional: no clips, an old VOD, a network error or a format change gives nothing, and
ranking is as before. Saved as twitch_clips.json in the project and fetched again after REFRESH_S,
since clips keep being made from a VOD for days.
"""

from __future__ import annotations

import json
import math
import os
import time
from datetime import datetime
from typing import Optional

import numpy as np

FILE = "twitch_clips.json"
GAIN = 3.0               # how much a moment many viewers clipped can add (audio z-scores are 0-8), as Most replayed
REFRESH_S = 6 * 3600     # fetched again when the saved list is older than this
PER_PAGE = 100           # Twitch's page size; anonymous clients get the first page only
VIEWS_HALF = 200         # views at which a clip counts for half again as much as an unwatched one
PERIODS = ("LAST_DAY", "LAST_WEEK", "LAST_MONTH", "ALL_TIME")
FORMAT = 2               # 2: a clip's start and end where it really is (offset = its end). 1 (no mark): start = offset
MAX_CLIP_S = 90          # a clip over twice this long says little about where the moment is: left out


def created_epoch(created_iso) -> Optional[float]:
    """6.1.0: Twitch's createdAt (an ISO time) as a Unix time, or None."""
    try:
        return datetime.fromisoformat(str(created_iso).replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError, TypeError):
        return None


def created_at(vod_id: str, timeout: float = 8.0) -> Optional[float]:
    """6.1.0 (audit item 4): when a Twitch VOD's broadcast started, from its createdAt; None when Twitch didn't say.
    One request, with _gql's timeout; raises when Twitch can't be asked (the caller logs it and doesn't retry)."""
    if not str(vod_id).isdigit():
        return None
    v = (_gql('query{video(id:"%s"){createdAt}}' % vod_id, timeout).get("data") or {}).get("video") or {}
    return created_epoch(v.get("createdAt"))


def vods_of(login: str, timeout: float = 8.0) -> list:
    """6.54.0: a channel's saved broadcasts, newest first: [(vod id, started, seconds)]. Raises when Twitch can't be asked."""
    d = _gql('query{user(login:%s){videos(first:%d,type:ARCHIVE,sort:TIME){edges{node{id createdAt lengthSeconds}}}}}'
             % (json.dumps(login), PER_PAGE), timeout)
    if not isinstance(d.get("data"), dict):
        raise OSError("Twitch gave no answer")
    out = []
    for e in ((d["data"].get("user") or {}).get("videos") or {}).get("edges") or []:
        n = e.get("node") or {}
        t = created_epoch(n.get("createdAt"))
        if t and n.get("id"):
            out.append((str(n["id"]), t, float(n.get("lengthSeconds") or 0)))
    return out


def _period(created_iso: str, now: Optional[float] = None) -> str:
    """The shortest of Twitch's clip periods that covers a VOD this old."""
    try:
        t = datetime.fromisoformat(created_iso.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return "ALL_TIME"
    age = (now if now is not None else time.time()) - t
    for limit, name in ((86400 * 0.9, "LAST_DAY"), (7 * 86400 * 0.95, "LAST_WEEK"), (30 * 86400 * 0.95, "LAST_MONTH")):
        if age < limit:
            return name
    return "ALL_TIME"


def _gql(query: str, timeout: float = 8.0) -> dict:
    import emotes
    body = json.dumps({"query": query}).encode()
    return emotes._get(emotes.GQL, timeout, body, {"Client-ID": emotes.WEB_CLIENT_ID, "Content-Type": "application/json"})


def fetch(vod_id: str, log=lambda m: None, timeout: float = 8.0) -> Optional[dict]:
    """{"vod", "fetched", "period", "clips": [{start, end, views, title}]}, or None when Twitch couldn't be
    asked (the caller keeps what it had)."""
    if not str(vod_id).isdigit():
        return None
    try:
        v = (_gql('query{video(id:"%s"){createdAt lengthSeconds owner{login}}}' % vod_id, timeout).get("data") or {}).get("video")
        if not v or not (v.get("owner") or {}).get("login"):
            return {"vod": vod_id, "fetched": time.time(), "period": "", "clips": []}
        period = _period(v.get("createdAt") or "")
        login = json.dumps(v["owner"]["login"])
        edges: list = []
        for p in PERIODS[:PERIODS.index(period) + 1]:
            d = _gql('query{user(login:%s){clips(first:%d,criteria:{period:%s,sort:VIEWS_DESC}){edges{node{'
                     'id title viewCount durationSeconds videoOffsetSeconds video{id}}}}}}' % (login, PER_PAGE, p), timeout)
            edges += ((((d.get("data") or {}).get("user") or {}).get("clips") or {}).get("edges")) or []
    except Exception as e:
        log(f"Couldn't read the clips viewers made ({str(e)[:80]}).")
        return None
    edges += vod_edges(vod_id, timeout)
    return {"vod": vod_id, "fetched": time.time(), "format": FORMAT, "period": period,
            "length": v.get("lengthSeconds") or 0, "created": created_epoch(v.get("createdAt")),
            "clips": parse(edges, vod_id)}


def vod_edges(vod_id: str, timeout: float = 8.0) -> list:
    """The VOD's own list of clips, from its start and from its end: Twitch gives a signed-out app the first
    100 of each and no more. The channel's lists above are its most viewed clips, shared between all its VODs, so
    on most VODs they hold a small part of the clips (on three live VODs, 43-73 of 75-200). This holds every clip
    of a VOD with up to 200, and of a busier one its start and end; the channel's lists still catch the most viewed
    in its middle. It works on a VOD that's still recording too. Nothing here when Twitch refuses it."""
    out: list = []
    for order in ("ASC", "DESC"):
        try:
            d = _gql('query{video(id:"%s"){clips(first:%d,sort:%s){edges{node{'
                     'id title viewCount durationSeconds videoOffsetSeconds video{id}}}}}}' % (vod_id, PER_PAGE, order), timeout)
            out += ((((d.get("data") or {}).get("video") or {}).get("clips") or {}).get("edges")) or []
        except Exception:
            pass
    return out


def parse(edges: list, vod_id: str) -> list:
    """The clips in a GQL answer that come from this VOD, as {start, end, views, title}.

    Twitch's videoOffsetSeconds is where a clip ENDS (where the clip button was pressed), not where it starts.
    It used to be taken as the start, which put every clip a clip-length (often 30-60 s) late. Measured
    2026-11-17 by matching the sound of 22 clips from 5 channels against their VODs: each started durationSeconds
    before videoOffsetSeconds, within 2 s (one 6 s). docs/audits/ranking-baseline-2026-11-18.md."""
    out, seen = [], set()
    for e in edges or []:
        n = (e or {}).get("node") or {}
        if str(((n.get("video") or {}).get("id")) or "") != str(vod_id):
            continue
        key = n.get("id") or (n.get("videoOffsetSeconds"), n.get("title"))
        if key in seen:                  # the same clip in the day's list and the week's
            continue
        seen.add(key)
        off, dur = n.get("videoOffsetSeconds"), n.get("durationSeconds")
        if not isinstance(off, (int, float)) or off < 0 or not isinstance(dur, (int, float)) or dur <= 0:
            continue
        out.append({"start": max(0.0, float(off) - float(dur)), "end": float(off), "views": int(n.get("viewCount") or 0),
                    "title": str(n.get("title") or "")[:140]})
    out.sort(key=lambda c: c["start"])
    return out


def load(workdir: str) -> dict:
    try:
        with open(os.path.join(workdir, FILE), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return upgrade(d) if isinstance(d, dict) else {}


def upgrade(d: dict) -> dict:
    """A list saved before format 2 has each clip a clip-length late (see parse): move it to where it is, so an open
    project is right before its list is fetched again. scripts/eval_ranking.py's lists were always right
    (offset_is "end")."""
    if int(d.get("format") or 1) >= FORMAT or d.get("offset_is") == "end":
        return d
    clips = []
    for c in d.get("clips") or []:
        try:
            a, b = float(c["start"]), float(c["end"])
        except (KeyError, TypeError, ValueError):
            continue
        clips.append(dict(c, start=max(0.0, a - (b - a)), end=a))
    clips.sort(key=lambda c: c["start"])
    return dict(d, clips=clips, format=FORMAT)


def refresh(workdir: str, vod_id: str, log=lambda m: None) -> dict:
    """The saved list, fetched again when it's missing or older than REFRESH_S."""
    have = load(workdir)
    if have.get("vod") == vod_id and time.time() - float(have.get("fetched") or 0) < REFRESH_S:
        return have
    got = fetch(vod_id, log)
    if got is None:
        return have
    import persist
    try:
        persist.write_json(os.path.join(workdir, FILE), got, indent=1)
    except Exception:
        pass
    n = len(got["clips"])
    if n:
        log(f"Viewers clipped {n} moment{'s' if n != 1 else ''} of this VOD "
            f"({sum(c['views'] for c in got['clips']):,} views between them).")
    return got


def _weight(views: int) -> float:
    """One clip counts 1, and up to 3 with views: 200 views is 1.5, 1,000 about 2.3."""
    return 1.0 + min(2.0, math.log2(1.0 + max(0, views) / VIEWS_HALF) * 0.5)


def signal(d: dict, n: int) -> tuple:
    """(0..1 per second: how much this second was clipped, clips covering each second), or (None, None).
    A clip covers its own stretch. Its last part counts most, since people clip right after the moment
    (Twitch's clip button takes the 30 s before it). 0..1 is against a few weighted clips, so one clip
    alone never makes a moment, but three or four people clipping the same thing stand out."""
    clips = (d or {}).get("clips") or []
    if not clips or n <= 0:
        return None, None
    heat = np.zeros(n, dtype=np.float32)
    people = np.zeros(n, dtype=np.int32)
    for c in clips:
        a, b = int(max(0, c["start"])), int(min(n, math.ceil(c["end"])))
        if b - a < 1 or c["end"] - c["start"] > MAX_CLIP_S * 2:
            continue
        w = _weight(c.get("views", 0))
        ramp = np.linspace(0.4, 1.0, b - a, dtype=np.float32)
        heat[a:b] += w * ramp
        people[a:b] += 1
    if not heat.any():
        return None, None
    return np.clip(heat / 4.0, 0, 1).astype(np.float32), people


def apply(an, d: dict):
    """Attach the viewers' clips to an Analysis (analysis.Analysis.combine mixes them in)."""
    an.vclips, an.vclip_people = signal(d, len(an.audio_z))
    an.vclip_views = _views_per_second(d, len(an.audio_z)) if an.vclips is not None else None
    return an


def _views_per_second(d: dict, n: int) -> np.ndarray:
    v = np.zeros(n, dtype=np.int64)
    for c in (d or {}).get("clips") or []:
        a, b = int(max(0, c["start"])), int(min(n, math.ceil(c["end"])))
        if b > a:
            v[a:b] += int(c.get("views", 0))
    return v


def reason(an, i: int) -> str:
    """"clipped by 4 viewers, 12k views" near second i, or ''."""
    p = getattr(an, "vclip_people", None)
    if p is None:
        return ""
    a, b = max(0, i - 15), min(len(p), i + 10)
    k = int(np.max(p[a:b], initial=0))
    if k < 1:
        return ""
    views = int(np.max(an.vclip_views[a:b], initial=0)) if getattr(an, "vclip_views", None) is not None else 0
    who = "a viewer" if k == 1 else f"{k} viewers"
    if views >= 1000:
        return f"clipped by {who}, {views / 1000:.0f}k views" if views >= 10000 else f"clipped by {who}, {views / 1000:.1f}k views"
    if views > 0:
        return f"clipped by {who}, {views} views"
    return f"clipped by {who}"


def _plain(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def titles_near(d: dict, start: float, end: float, streamer: str = "", stream_title: str = "") -> list:
    """The titles viewers gave their clips of this stretch (4.47), most viewed first: title ideas written by
    people who watched the moment ("TKO", "scripted??"). A viewer clip counts when at least half of it is
    inside start..end. Left out: titles under 3 characters, only the streamer's name, or the stream's own
    title (Twitch fills that in when the viewer doesn't name the clip), and the same title twice."""
    skip = {_plain(streamer), _plain(stream_title)} - {""}
    found = []
    for c in (d or {}).get("clips") or []:
        try:
            a, b = float(c["start"]), float(c["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if b <= a or min(b, end) - max(a, start) < 0.5 * (b - a):
            continue
        t = " ".join(str(c.get("title") or "").split())
        if len(t) < 3 or _plain(t) in skip or not _plain(t):
            continue
        found.append((-int(c.get("views") or 0), a, t))
    out, seen = [], set()
    for _, _, t in sorted(found):
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out
