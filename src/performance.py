"""
How posted clips do (docs/plans/learning-from-views.md, phase 1): where each clip went on TikTok and YouTube Shorts,
and its public view, like and comment counts a few times in its first week.

  track(it, platform, url, how)   a posted clip: its post's link (or that the link is needed)
  link(it, platform, url)         a link you pasted (Exports › Links to the posts)
  dismiss(it, platform)           "I didn't post it": stop looking for that post
  tick(now)                       one round of the collector: at most one request per site (start() runs it every minute)
  views_for(it)                   what Exports shows for a queue item, per platform
  view()                          Settings › Views: on/off, the accounts, how many posts each
  forget(account) / stop(key)     forget an account (or everything), stop checking one post

Readings come from yt-dlp (the standalone yt-dlp.exe first: it has what TikTok's pages need), reading public pages
only: never signed in, no cookies. Each post is read after about 1, 3, 6 and 12 hours (3, 6 and 12 since 6.73.0),
1 day, 3 days and 7 days, only while Clip Radar runs; missed readings are caught up at start, within each one's window (MILESTONES). At most one request at a
time per site, at least GAP seconds apart and PER_HOUR an hour (TikTok half that); a site that refuses waits a while,
and one that keeps refusing is left alone for 2 h, then 6 h, then a day.

Stored in performance.json in Clip Radar's data folder. Nothing leaves the PC except the requests that read those
public pages.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right, insort
from datetime import date, timedelta
import hashlib
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import procjob  # noqa: E402
import sys
import threading
import time
import urllib.parse
import urllib.request
from typing import Callable, Optional

import ledger
import outcome
import paths
import payoff
import performance_days
import persist
import takedowns
import viewsestimate

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
PLATFORMS = ("tiktok", "youtube")
SITE_NAME = {"tiktok": "TikTok", "youtube": "YouTube"}
# (name, hours after posting it's taken, hours after posting it still counts): a reading outside every window is
# not taken, and a milestone whose window passed while Clip Radar was closed is "missed", never faked
# 6.73.0: 3, 6 and 12 hours added for the views estimate (viewsestimate.py), so the 1-hour window ends at 3 h
MILESTONES = (("1h", 1, 3), ("3h", 3, 6), ("6h", 6, 12), ("12h", 12, 24), ("1d", 24, 36), ("3d", 72, 108),
              ("7d", 168, 240))
LIFE = "life"                 # 5.16.0: the one reading of an older post found in Studio (its views by then)
OLD_AFTER = 240 * 3600        # a post found in Studio this long after it went up is past every window: read once
GAP = 20.0                    # seconds between two requests to one site, at least
JITTER = 10.0                 # plus up to this much, so the requests don't tick like a clock
PER_HOUR = 60                 # requests an hour to one site, at most
# 5.40.0: TikTok refused a page about once an hour at 60 an hour, and with its posts read 3 to 60 at a time from the
# profile (5.39.0) far fewer requests are needed: half as many, so it stops pushing back
SITE_PER_HOUR = {"tiktok": 30}
BACKOFF = (15 * 60, 3600, 4 * 3600)     # after a refusal: try that post again in 15 min, then 1 h, then 4 h
PAUSE_AFTER = 3               # refusals in a row before a site is left alone ...
PAUSE = 24 * 3600             # ... for this long, at most
# 5.40.0: one refusal used to slow down only that post: the next post went a minute later, was refused too, and three
# minutes after the first refusal every reading on the site stopped for a day. Now the whole site waits COOL after a
# refusal (then the second entry), and a pause is 2 h the first time, 6 h the next, a day only after that
COOL = (10 * 60, 30 * 60)
PAUSES = (2 * 3600, 6 * 3600, PAUSE)
CONFIRM_GAP = 6 * 3600        # a post that reads as gone or private is read again this much later before believing it
CONFIRM = {"gone": 3, "private": 2}     # readings that say so before it's believed (TikTok says "not available" on a bad day)
PUBLIC_WAIT = 7 * 86400       # a YouTube upload left private or unlisted: looked at daily for this long
BATCH = 3                     # TikTok: this many of one account's posts due at once are read from its profile in one go
PROFILE_MOST = 60             # ... from its newest this many (5.39.0: 15 left out a day's posts when you post a lot)
TIMEOUT = 60
MAX_SNAPS = 11               # 6.73.0: seven milestones, a current total and report totals
FIND_EVERY = 10 * 60          # a look for missing links gets a turn at least this often, even with readings due
ALL_MOST = 3000               # 5.20.0: older posts are read from the whole profile / channel list, this many at most
ALL_TIMEOUT = 300             # ... which takes longer than one post

_lock = threading.RLock()
_cache: dict = {}
_wake = threading.Event()
_state: dict = {"thread": None, "last": {}, "hour": {}, "gap": {}, "checked": 0.0, "found": {}}

# the request itself, swappable for tests: reader(kind, url) -> (info dict or None, error text). kind: post | profile
READER: Optional[Callable[[str, str], tuple]] = None
STOPPED = threading.Event()


USES = ("off", "little", "more")    # Settings › Views › Use views when ranking clips (learning.VMAX)
USE_DEFAULT = "off"                 # docs/audits/views-baseline-2026-12-17.md: the views model missed §10.2's bar


def _path() -> str:
    return os.path.join(str(paths.DATA_DIR), "performance.json")


def _load() -> dict:
    if _cache.get("data") is not None:
        return _cache["data"]
    data = {"version": 1, "enabled": True, "use": USE_DEFAULT, "accounts": {}, "posts": {}, "sites": {}, "external": {},
            "studio_reports": {}, "studio_days": {}, "studio_audience": {}, "imported": False}
    got = persist.read_kept(_path(), "Views (performance.json)")
    if isinstance(got, dict):
        data.update({k: v for k, v in got.items() if k in data})
    for k in ("accounts", "posts", "sites", "external", "studio_reports", "studio_days", "studio_audience"):
        if not isinstance(data.get(k), dict):
            data[k] = {}
    _cache["data"] = data
    return data


def _save():
    try:
        os.makedirs(os.path.dirname(_path()), exist_ok=True)
        with _lock:                         # 5.29.1: never written while another thread changes it
            persist.write_kept(_path(), _load())
    except (OSError, RuntimeError):
        pass


def reset_cache():
    """Read performance.json again next time (tests that swap the data folder)."""
    with _lock:
        _cache.clear()
        _state.update(last={}, hour={}, gap={}, checked=0.0, found={}, old_turn={})


# ---------------------------------------------------------------- links

_TT = re.compile(r"^https?://(?:www\.|m\.)?tiktokv?\.com/(?:@([\w.-]*)/video|embed(?:/v2)?|share/video)/(\d{8,25})(?:[/?#]|$)", re.I)
_TT_SHORT = re.compile(r"^https?://(?:vm|vt)\.tiktok\.com/\w+/?(?:[?#].*)?$|^https?://(?:www\.)?tiktok\.com/t/\w+/?(?:[?#].*)?$", re.I)
_YT_ID = r"([\w-]{11})"
_YT = (re.compile(r"^https?://studio\.youtube\.com/video/" + _YT_ID + r"/edit(?:[/?#]|$)", re.I),
       re.compile(r"^https?://(?:www\.|m\.)?youtube\.com/shorts/" + _YT_ID + r"(?:[/?#]|$)", re.I),
       re.compile(r"^https?://youtu\.be/" + _YT_ID + r"(?:[/?#]|$)", re.I),
       re.compile(r"^https?://(?:www\.|m\.)?youtube\.com/watch\?(?:.*&)?v=" + _YT_ID + r"(?:[&#]|$)", re.I))


def parse_url(url: str) -> Optional[dict]:
    """{"platform", "id", "handle", "url"} for a TikTok or YouTube post's link, or None. TikTok's short links
    (vm.tiktok.com/…) come back with id "" and short=True: resolve() follows them."""
    u = (url or "").strip()
    m = _TT.match(u)
    if m:
        handle = m.group(1) or ""
        return {"platform": "tiktok", "id": m.group(2), "handle": handle,
                "url": f"https://www.tiktok.com/@{handle}/video/{m.group(2)}"}
    if _TT_SHORT.match(u):
        return {"platform": "tiktok", "id": "", "handle": "", "url": u, "short": True}
    for rx in _YT:
        m = rx.match(u)
        if m:
            return {"platform": "youtube", "id": m.group(1), "handle": "", "url": f"https://www.youtube.com/shorts/{m.group(1)}"}
    return None


def resolve(url: str, opener: Optional[Callable[[str], str]] = None) -> Optional[dict]:
    """parse_url, following a TikTok short link to the post it points at (one request)."""
    p = parse_url(url)
    if not p or not p.get("short"):
        return p
    try:
        final = (opener or _follow)(p["url"])
    except Exception:
        return None
    q = parse_url(final)
    return q if q and not q.get("short") else None


def _follow(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}, method="GET")
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.geturl()


def id_time(vid) -> Optional[int]:
    """When a TikTok post was made, from its id (the Unix time is its top 32 bits); None if it isn't a TikTok id."""
    try:
        t = int(str(vid)) >> 32
    except (TypeError, ValueError):
        return None
    return t if 1_450_000_000 < t < time.time() + 2 * 86400 else None


def key_of(platform: str, vid: str) -> str:
    return f"{platform}:{vid}"


# ---------------------------------------------------------------- what a queue item carries

def title_from(title: str, src: Optional[dict]) -> str:
    """Where a clip's title came from: said (a line said on stream), viewer (what viewers called their clip), chat
    (chat's phrase), mood (another title Clip Radar wrote), yours (you wrote or changed it). src: the clip's title_src
    (server._title_clip). '' when the clip was never titled."""
    t = (title or "").strip().lower().strip('"“”')
    if not src or not t:
        return ""
    for kind in ("said", "viewer", "chat"):
        s = str(src.get(kind) or "").strip().lower().strip('"“”')
        if s and s == t:
            return kind
    made = {str(x).strip().lower().strip('"“”') for x in src.get("titles") or []}
    return "mood" if t in made else "yours"


def clip_info(it: dict) -> dict:
    """The copy of a clip a post keeps, so its numbers stay useful after the clip leaves Exports."""
    return {"kind": str(it.get("result_kind") or ""), "streamer": str(it.get("streamer") or ""), "source": str(it.get("source_title") or ""),
            "key": str(it.get("learn_key") or ""), "title": str(it.get("title") or ""),
            "title_from": str(it.get("title_from") or ""),
            "length": round(payoff.length(it), 2),
            # Moments › Open with the payoff: whether it did (viewslearn compares the two); not said for other videos
            **({"payoff": bool(it.get("teaser"))} if "payoff" in it else {}),
            "score": it.get("score"), "feat": dict(it.get("feat") or {}), "thumb": str(it.get("thumb") or ""),
            # 5.28.0: what it said, its caption and the content check's flags, so a post that's taken down can be
            # learned from (takedowns.py) after the clip leaves Exports
            "said": str(it.get("said") or "")[:SAID_MOST], "post": str(it.get("post") or "")[:600],
            "screen": _screen_text(it),
            "flags": sorted({(str(f.get("cat") or ""), str(f.get("term") or ""))
                             for f in ((it.get("safety") or {}).get("flags") or []) if isinstance(f, dict) and f.get("cat")}),
            # 6.7.0: a VOD or Segments upload's project folder, so the ledger records the stream it is of
            **({"workdir": str(it["workdir"])} if it.get("result_kind") and it.get("workdir") else {})}


SAID_MOST = 1500          # a minute of talk; performance.json is written often, so not more


def _screen_text(it: dict) -> str:
    """5.28.0: what the clip showed written on screen, once each line (screen.py)."""
    try:
        import screen
        return screen.text(it) if it.get("screen") and "start" in it and "end" in it else ""
    except Exception:
        return ""


def set_takedown(key: str, verdict: str, why: str = "", how: str = "you") -> dict:
    """5.28.0: Results › "Was it taken down?": removed (the site took it down), restricted (held back: not on For You,
    18+ only), mine (you deleted it yourself) or "" (none of those: forget it). why: the content check category the
    site gave as the reason, or "". Returns the post's view; raises ValueError."""
    import safety
    if verdict not in takedowns.VERDICTS + ("",):
        raise ValueError("Pick taken down, held back or deleted it myself.")
    why = why if why in safety.CATEGORIES and why not in ("custom", "learned") else ""
    with _lock:
        d = _load()
        post = d["posts"].get(key)
        if post is None:
            raise ValueError("That post isn't tracked any more.")
        if verdict:
            post["takedown"] = {"verdict": verdict, "why": why if verdict != "mine" else "", "how": how,
                                "at": round(time.time())}
        else:
            post.pop("takedown", None)
        _save()
        ledger.post_changed(key, post)      # 6.1.0
        out = _post_view(key, post, time.time())
    takedowns.reset()
    outcome.log("views", "takedown", site=post["platform"], verdict=verdict or "none", how=how)
    return out


def posted_since(t: float) -> int:
    """How many posts went up since t (Home's count, 6.21.0)."""
    with _lock:
        return sum(float(p.get("posted_at") or 0) >= t for p in _load()["posts"].values())


def external_items() -> list:
    with _lock:
        return list(_load()["external"].values())


def external_id(path: str, kind: str, sig: str = "") -> str:
    """sig: what tells a file from an older one that had its name (a compilation's: 6.37.0)."""
    return f"{kind}-{hashlib.sha256((os.path.normcase(os.path.abspath(path)) + sig).encode()).hexdigest()[:24]}"


EXTERNAL = {"vod": "Export VOD", "segment": "Segments", "compilation": "Compilations"}


def external_item(path: str, kind: str, title: str, duration: float = 0, workdir: str = "", streamer: str = "", sig: str = "") -> dict:
    """Keep the upload and its pending link independently of the export screen and queue. workdir and streamer: the
    project it was exported from (6.7.0), so the ledger records the upload on that stream's row, never as a moment."""
    item_id = external_id(path, kind, sig)
    with _lock:
        item = _load()["external"].setdefault(item_id, {"id": item_id, "posts": {}})
        item.update(path=path, title=title, source_title=EXTERNAL.get(kind, "Segments"),
                    result_kind=kind, end=duration)
        if workdir:
            item["workdir"] = workdir
        if streamer:
            item["streamer"] = streamer
        return item


def _set_link(it: dict, platform: str, **kw):
    posts = it.setdefault("posts", {})
    cur = dict(posts.get(platform) or {})
    cur.update({k: v for k, v in kw.items() if v is not None})
    cur.setdefault("at", time.time())
    posts[platform] = cur
    if it.get("result_kind"):
        _save()


def track(it: dict, platform: str, url: str = "", how: str = "", posted_at: Optional[float] = None) -> str:
    """A clip went (or may have gone) to platform. With its post's link: tracked from now on; without: the item says
    the link is needed, for you to paste. Returns the post's key, or ''. Never raises."""
    if platform not in PLATFORMS:
        return ""
    try:
        p = parse_url(url) if url else None
        if p and how == "youtube_dialog":
            # 6.71.0: every upload is a new video, so a link another upload has was read from that one's window
            with _lock:
                other = (_load()["posts"].get(key_of(p["platform"], p.get("id") or "")) or {}).get("item")
            if other and other != it.get("id"):
                p = None
        if not p or p["platform"] != platform or not p.get("id"):
            with _lock:
                cur = (it.get("posts") or {}).get(platform) or {}
                # one Results stopped asking about on its own (5.29.1) is asked about again when it's sent again
                if not cur.get("key") and (cur.get("state") != "dismissed" or cur.get("auto")):
                    if cur.get("auto"):
                        posts = it["posts"]
                        posts[platform] = {k: v for k, v in cur.items() if k not in ("auto", "at_dismissed", "at")}
                    _set_link(it, platform, state="needed", how=how or "", why=how or "by_hand")
            return ""
        return _add(it, p, how or "pasted", posted_at)
    except Exception:
        return ""


def _add(it: dict, p: dict, how: str, posted_at: Optional[float]) -> str:
    if p["platform"] == "youtube" and it.get("result_kind"):
        p = dict(p, url=f"https://www.youtube.com/watch?v={p['id']}")
    k = key_of(p["platform"], p["id"])
    now = time.time()
    with _lock:
        d = _load()
        post = d["posts"].get(k)
        if post is None:
            post = d["posts"][k] = {
                "platform": p["platform"], "video_id": p["id"], "url": p["url"], "account": "",
                "how": how, "posted_at": float(posted_at or it.get("posts", {}).get(p["platform"], {}).get("at") or now),
                "posted_at_from": "clipradar", "item": it.get("id", ""), "clip": clip_info(it), "snaps": [],
                "state": "waiting", "next": 0.0, "tries": 0, "confirm": 0, "fails": [], "missed": [],
            }
            if p.get("handle"):
                post["handle"] = p["handle"]
            post["clip"]["thumb"] = _copy_thumb(it, p["id"]) or post["clip"]["thumb"]
        else:
            post["url"] = p["url"] if p.get("handle") or it.get("result_kind") or not post.get("url") else post["url"]
            if post.get("state") == "stopped":
                post["state"] = "collecting" if post["snaps"] else "waiting"
            if _orphan(post) and it.get("id"):
                # 5.29.1: read from your account's list before, and now known to be this clip's: it gets the clip's
                # details (what Results compares and learns from), and keeps the time Studio gave it
                cover = str((post.get("clip") or {}).get("thumb") or "")
                post["item"], post["how"] = it.get("id", ""), how
                post["clip"] = clip_info(it)
                post["clip"]["thumb"] = _copy_thumb(it, p["id"]) or cover or post["clip"]["thumb"]
        _set_link(it, p["platform"], key=k, url=p["url"], how=how, state="found")
        _save()
        ledger.post_changed(k, post)        # 6.1.0: the ledger keeps it (never raises)
    _wake.set()
    return k


def link(it: dict, platform: str, url: str, opener: Optional[Callable[[str], str]] = None) -> str:
    """A link you pasted for the clip's post on platform. Returns the key; raises ValueError with a sentence."""
    url = (url or "").strip()
    if not url:
        with _lock:
            cur = (it.get("posts") or {}).get(platform) or {}
            if cur.get("key"):
                _set_link(it, platform, key="", url="", state="needed", how="")
        return ""
    if not re.match(r"https?://\S+$", url):
        raise ValueError("Paste the link to your post (it starts with https://).")
    p = resolve(url, opener)
    if not p:
        raise ValueError("That isn't a link to a TikTok post or a YouTube video. Open the post, press Share › Copy link, "
                         "and paste that.")
    if p["platform"] != platform:
        raise ValueError(f"That's a {SITE_NAME[p['platform']]} link; this box is for {SITE_NAME[platform]}.")
    return _add(it, p, "pasted", None)


def dismiss(it: dict, platform: str):
    """You didn't post it there after all: stop asking for the link."""
    with _lock:
        _set_link(it, platform, state="dismissed")


# ---------------------------------------------------------------- reading a post

def _ytdlp() -> str:
    try:
        import engine
        return engine.which("yt-dlp") or ""
    except Exception:
        return ""


def read(kind: str, url: str) -> tuple:
    """(info, error) for a post (kind "post"), a TikTok profile's newest PROFILE_MOST posts ("profile"), or every post on a TikTok
    profile or a YouTube channel's Shorts ("all", 5.20.0: older posts found in Studio, read together). Public pages
    only: never cookies, never a sign-in."""
    if READER is not None:
        return READER(kind, url)
    exe = _ytdlp()
    if exe:
        # 5.39.0: warnings kept. With --ignore-no-formats-error a deleted video still "succeeds", as an empty page whose
        # only word on why is a warning ("Video unavailable. This video has been removed by the uploader"). Hidden, every
        # deleted YouTube Short was read again and again as a failure nobody could explain (kind "unknown")
        cmd = [exe, "-J", "--skip-download", "--ignore-no-formats-error", "--ignore-config"]
        cmd += (["--flat-playlist", "--playlist-end", str(PROFILE_MOST)] if kind == "profile"
                else ["--flat-playlist", "--playlist-end", str(ALL_MOST)] if kind == "all" else ["--no-playlist"])
        try:
            pr = procjob.run(cmd + [url], capture_output=True, text=True, timeout=ALL_TIMEOUT if kind == "all" else TIMEOUT, stdin=subprocess.DEVNULL,
                                encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            return None, "timed out"
        except Exception as e:
            return None, str(e)
        if (pr.stdout or "").strip().startswith("{"):    # 6.0.0: None when the tool had no output at all
            try:
                return json.loads(pr.stdout), (pr.stderr or "").strip()
            except ValueError:
                pass
        return None, (pr.stderr or pr.stdout or "").strip() or f"yt-dlp exited with code {pr.returncode}"
    try:
        import yt_dlp
    except ImportError:
        return None, "yt-dlp isn't installed"
    said: list = []

    class _Heard:
        def debug(self, msg):
            pass

        def warning(self, msg):
            said.append(str(msg))

        def error(self, msg):
            said.append(str(msg))

    opts = {"quiet": True, "skip_download": True, "ignore_no_formats_error": True, "socket_timeout": 30,
            "logger": _Heard()}
    opts.update({"extract_flat": True, "playlistend": PROFILE_MOST} if kind == "profile"
                else {"extract_flat": True, "playlistend": ALL_MOST} if kind == "all" else {"noplaylist": True})
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            return y.extract_info(url, download=False) or {}, "\n".join(said)
    except Exception as e:
        return None, str(e)


_KINDS = (
    # 6.0.0: YouTube's answer when it's had too many requests from this PC for a while, "Video unavailable. This content
    # isn't available.", read as "gone" before: every Short read in such a spell was counted as deleted, three in a row
    # and it stopped being read (docs/audits/post-coverage-2026-12-10.md). A deleted video says "This video ..."
    ("limited", re.compile(r"this content isn.?t available|content isn.?t available, try again later", re.I)),
    ("private", re.compile(r"status code 1021[6]|status code 10222|private video|this video is private|permission to view "
                           r"this post|account is (?:likely )?(?:either )?private", re.I)),
    ("gone", re.compile(r"video not available|video unavailable|has been removed|no longer available|"
                        r"account (?:has been )?terminated|this video isn't available|does not exist", re.I)),
    ("limited", re.compile(r"\b429\b|too many requests|not a bot|ip address is blocked|requiring login|log ?in|sign in|"
                           r"universal data|challenge|\b403\b|forbidden|rate.?limit", re.I)),
    ("network", re.compile(r"timed out|timeout|name resolution|getaddrinfo|connection (?:refused|reset|aborted)|"
                           r"network is unreachable|no route to host|urlopen error|remote end closed", re.I)),
)


def _said(err: str) -> str:
    """The last line of a failed reading's message (yt-dlp's ERROR line), at most 160 characters, secrets blanked."""
    lines = [ln.strip() for ln in str(err or "").splitlines() if ln.strip()]
    text = next((ln for ln in reversed(lines) if ln.startswith("ERROR")), lines[-1] if lines else "")
    try:
        import errorlog
        text = errorlog.redact(text)
    except Exception:       # noqa: BLE001
        pass
    return text[:160]


def classify(err: str) -> str:
    """What a failed reading means: private | gone | limited | network | unknown (see the plan, §6.4)."""
    for kind, rx in _KINDS:
        if rx.search(err or ""):
            return kind
    return "unknown"


def _num(v) -> Optional[int]:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def numbers(info: dict) -> Optional[dict]:
    """The counts in a reading, or None if it has no view count (then it isn't a reading)."""
    views = _num(info.get("view_count"))
    if views is None:
        return None
    return {"views": views, "likes": _num(info.get("like_count")), "comments": _num(info.get("comment_count")),
            "shares": _num(info.get("repost_count")), "saves": _num(info.get("save_count"))}


def keep_length(post: dict, info: dict):
    """6.0.0: the video's length as the site gives it (yt-dlp's `duration`), kept on the post as `duration`, and as the
    clip's `length` when the post has none (a post found on Studio's list or your profile). Readings used to drop it,
    so 81% of TikTok posts had no length to match a rendered file by (docs/audits/post-coverage-2026-12-10.md)."""
    try:
        dur = round(float(info.get("duration")), 2)
    except (TypeError, ValueError):
        return
    if not 0 < dur < 86400:
        return
    post["duration"] = dur
    clip = post.setdefault("clip", {})
    if clip.get("length") is None:
        clip["length"] = dur


# ---------------------------------------------------------------- accounts

def _account(d: dict, platform: str, info: dict) -> str:
    """The account a reading belongs to, by the site's ids that don't change (TikTok's secUid, YouTube's channel id),
    created or brought up to date (a new handle is added; links with the old one keep working)."""
    ids = [str(x) for x in (info.get("channel_id"), info.get("uploader_id"), info.get("uploader")) if x]
    if not ids:
        return ""
    key = next((k for k, a in d["accounts"].items() if a.get("platform") == platform and set(a.get("ids", [])) & set(ids)), "")
    now = time.time()
    if not key:
        key = f"{platform}:{ids[0]}"
        d["accounts"][key] = {"platform": platform, "ids": [], "handles": [], "name": "", "first": now}
    a = d["accounts"][key]
    a["ids"] = list(dict.fromkeys(a.get("ids", []) + ids))
    handle = str(info.get("uploader") or "") if platform == "tiktok" else str(info.get("uploader_id") or "")
    if handle:
        handle = handle.lstrip("@")
        a["handles"] = [h for h in a.get("handles", []) if h != handle] + [handle]
    name = ("@" + handle if platform == "tiktok" and handle else
            str(info.get("channel") or info.get("uploader") or a.get("name") or ids[0]))
    a["name"] = name
    a["updated"] = now
    return key


# ---------------------------------------------------------------- the schedule

def _milestone(post: dict, now: float) -> Optional[tuple]:
    """(name, from, until) of the reading this post needs next, marking any whose window passed as missed; None when
    there's nothing left to read."""
    t0 = float(post.get("posted_at") or now)
    taken = {s.get("m") for s in post.get("snaps", [])}
    if post.get("old"):
        # 5.16.0: a post from before Clip Radar knew it (Find links in Studio) is past its first week: it's read
        # once, for the views it has now
        return None if LIFE in taken else (LIFE, t0, float("inf"))
    for name, at, until in MILESTONES:
        if name in taken or name in post.get("missed", []):
            continue
        if now > t0 + until * 3600:
            post.setdefault("missed", []).append(name)
            continue
        return name, t0 + at * 3600, t0 + until * 3600
    # If the app was closed or the collector fell behind, still fetch a current total.
    if "7d" in post.get("missed", []) and LIFE not in taken and "7d" not in taken:
        return LIFE, t0 + OLD_AFTER, float("inf")
    return None


ACTIVE = ("waiting", "collecting", "unreadable", "public_wait", "confirming")


def _due(post: dict, now: float) -> Optional[tuple]:
    if (post.get("state") == "done" and not post.get("old") and "7d" in post.get("missed", [])
            and not any(s.get("m") in ("7d", LIFE) for s in post.get("snaps", []))):
        post["state"] = "collecting" if post.get("snaps") else "waiting"
    if post.get("state") not in ACTIVE:
        return None
    if post.get("state") in ("public_wait", "confirming"):
        return ("again", 0, 0) if now >= float(post.get("next") or 0) else None
    m = _milestone(post, now)
    if m is None:
        post["state"] = "done"
        return None
    return m if now >= max(m[1], float(post.get("next") or 0)) else None


def next_check(post: dict, now: Optional[float] = None) -> Optional[float]:
    """When this post will be read next (for "first check at 13:02"), or None."""
    now = now or time.time()
    if post.get("state") not in ACTIVE:
        return None
    if post.get("state") in ("public_wait", "confirming"):
        return float(post.get("next") or now)
    m = _milestone(dict(post, missed=list(post.get("missed", []))), now)
    return max(m[1], float(post.get("next") or 0)) if m else None


def _site_ok(site: str, now: float) -> bool:
    d = _load()
    st = d["sites"].get(site) or {}
    until = float(st.get("paused_until") or 0)
    if until:
        # a pause set before 5.40.0 (a whole day, every time) is held to how long this one would be now
        longest = PAUSES[min(max(int(st.get("strikes") or 1), 1), len(PAUSES)) - 1]
        if until - now > longest:
            st["paused_until"] = until = now + longest
    if now < until:
        return False
    last = _state["last"].get(site, 0.0)
    gap = _state["gap"].get(site, GAP)
    hour = [t for t in _state["hour"].get(site, []) if now - t < 3600]
    _state["hour"][site] = hour
    return now - last >= gap and len(hour) < SITE_PER_HOUR.get(site, PER_HOUR)


def _spent(site: str, now: float):
    _state["last"][site] = now
    _state["gap"][site] = GAP + random.random() * JITTER
    _state["hour"].setdefault(site, []).append(now)


def _site_result(site: str, kind: str, now: float):
    d = _load()
    st = d["sites"].setdefault(site, {})
    if kind == "limited":
        st["limited_row"] = int(st.get("limited_row") or 0) + 1
        if st["limited_row"] >= PAUSE_AFTER:
            st["strikes"] = min(int(st.get("strikes") or 0) + 1, len(PAUSES))
            st["paused_until"] = now + PAUSES[st["strikes"] - 1]
            st["limited_row"] = 0
        else:
            _state["gap"][site] = COOL[min(st["limited_row"], len(COOL)) - 1]
    elif kind in ("ok", "private", "gone"):
        st["limited_row"] = 0
        st.pop("strikes", None)
        st.pop("paused_until", None)


# ---------------------------------------------------------------- one round

def _record(post: dict, info: dict, m: tuple, now: float, via: str) -> bool:
    nums = numbers(info)
    if nums is None:
        return False
    d = _load()
    acct = _account(d, post["platform"], info)
    if acct:
        post["account"] = acct
    ts = _num(info.get("timestamp"))
    if ts and post.get("posted_at_from") != "site" and abs(ts - float(post.get("posted_at") or ts)) < 3 * 86400:
        post["posted_at"], post["posted_at_from"] = float(ts), "site"
    name = m[0] if m and m[0] != "again" else None
    if name is None:          # back from "not public yet" or a confirmation: whichever window it's in now, if any
        mm = _milestone(post, now)
        name = mm[0] if mm and now >= mm[1] else None
    t0 = float(post.get("posted_at") or now)
    if name:
        post["snaps"] = [s for s in post.get("snaps", []) if s.get("m") != name]
        post["snaps"].append(dict(nums, t=round(now), age_h=round((now - t0) / 3600, 2), m=name, via=via))
        post["snaps"] = sorted(post["snaps"], key=lambda s: s["t"])[-MAX_SNAPS:]
    keep_length(post, info)
    if not (post.get("clip") or {}).get("thumb") and not (post.get("clip") or {}).get("thumb_src"):
        _cover_from(post, str(info.get("thumbnail") or ""))      # 5.24.0: what yt-dlp says the cover is
    post["last"] = dict(nums, t=round(now))
    # 5.28.0: back up after all (an appeal won, or it was only hidden for a while): it wasn't taken down
    if (post.get("takedown") or {}).get("verdict") in ("removed", "mine") and post.get("state") in ("gone", "private", "confirming"):
        post.pop("takedown", None)
        _takedowns_changed()
    post.update(state="collecting", tries=0, confirm=0, next=0.0, fail="")
    if _milestone(post, now) is None:
        post["state"] = "done"
    ledger.post_changed(key_of(post["platform"], post.get("video_id", "")), post)       # 6.1.0: the reading
    return True


def _takedowns_changed():
    try:
        import takedowns
        takedowns.reset()
    except Exception:
        pass


def _failed(post: dict, kind: str, err: str, now: float):
    # 6.0.0: what the site said, kept short, so a failure nobody can explain can be looked at later
    said = _said(err)
    post.setdefault("fails", []).append(dict({"t": round(now), "kind": kind}, **({"said": said} if said else {})))
    post["fails"] = post["fails"][-10:]
    post["fail"] = kind
    if kind in ("private", "gone"):
        if (post["platform"] == "youtube" and kind == "private" and not post.get("snaps")
                and now - float(post.get("posted_at") or now) < PUBLIC_WAIT):
            post.update(state="public_wait", next=now + 86400)        # uploaded, but you haven't made it public (yet)
            return
        post["confirm"] = int(post.get("confirm") or 0) + 1
        if post["confirm"] >= CONFIRM[kind]:
            post.update(state=kind, next=0.0)
        else:
            post.update(state="confirming", next=now + CONFIRM_GAP)
        return
    if kind == "network":
        post["next"] = now + 300
        return
    post["tries"] = int(post.get("tries") or 0) + 1
    post["next"] = now + BACKOFF[min(post["tries"], len(BACKOFF)) - 1]
    post["state"] = "unreadable" if post["tries"] >= len(BACKOFF) else post.get("state", "waiting")
    if post["state"] == "confirming":
        post["state"] = "collecting" if post.get("snaps") else "waiting"


def tick(now: Optional[float] = None) -> list:
    """One round: for each site, the post most overdue is read (TikTok: from its account's profile when BATCH or more of
    that account's posts are due), within the rate limits. Returns [(site, kind)] of what it did."""
    now = now if now is not None else time.time()
    done = []
    with _lock:
        d = _load()
        if not d.get("enabled", True):
            return done
        due = {s: [] for s in PLATFORMS}
        for k, post in d["posts"].items():
            m = _due(post, now)
            if m:
                # 5.20.0: an older post's one reading (LIFE) comes after every first-week reading that's due: with a
                # whole account found in Studio, hundreds of them were "due" since they went up, ahead of everything
                at = m[1] if m[0] != "again" else float(post.get("next") or 0)
                due[post["platform"]].append(((1 if m[0] == LIFE else 0, at), k, m))
    for site in PLATFORMS:
        # 5.16.0: looking for a missing link takes a turn every FIND_EVERY even while readings are due. Before, with a
        # post due on that site every round (a busy day), the look on your profile never came round
        if due[site] and now - _state["found"].get(site, 0.0) >= FIND_EVERY:
            with _lock:
                go = _find_due(site, now) and _site_ok(site, now)
                if go:
                    _spent(site, now)
            if go:
                _state["found"][site] = now
                done.append((site, find_links(site, now)))
                continue
        if not due[site]:
            with _lock:
                if _find_due(site, now) and _site_ok(site, now):
                    _spent(site, now)
                    go = True
                else:
                    go = False
            if go:
                _state["found"][site] = now
                done.append((site, find_links(site, now)))
            continue
        with _lock:
            if not _site_ok(site, now):
                continue
            _spent(site, now)
            old_turn = _state.setdefault("old_turn", {})
            older = [x for x in due[site] if x[2][0] == LIFE]
            if older and now - old_turn.setdefault(site, now) >= 30 * 60:
                due[site].sort(key=lambda x: (x[2][0] != LIFE, x[0]))
            else:
                due[site].sort()
            k, m = due[site][0][1], due[site][0][2]
            post = d["posts"][k]
            batch = []
            if site == "tiktok" and m[0] != LIFE:
                acct = _owner(post)
                handles = [acct[1:]] if acct.startswith("@") else (d["accounts"].get(acct) or {}).get("handles") or []
                # 5.16.0: an older post found in Studio isn't among the profile's newest, and nor is one the profile
                # already left out (solo): each is read from its own page. The most overdue post must be in the batch,
                # or it would wait behind it for ever
                same = [x for x in due[site] if acct and _owner(d["posts"][x[1]]) == acct
                        and x[2][0] not in ("again", LIFE) and not d["posts"][x[1]].get("solo")]
                if handles and len(same) >= BATCH and any(x[1] == k for x in same):
                    batch = same
                elif not batch:
                    # 5.39.0: the most overdue post can't go with others, but a whole profile's worth is due: one request
                    # reads them all now and clears them, so the post read by itself comes next round (it isn't starved)
                    groups: dict = {}
                    for x in due[site]:
                        px = d["posts"][x[1]]
                        if x[2][0] not in ("again", LIFE) and not px.get("solo") and _owner(px):
                            groups.setdefault(_owner(px), []).append(x)
                    best = max(groups.values(), key=len, default=[])
                    if len(best) >= BATCH:
                        o = _owner(d["posts"][best[0][1]])
                        hs = [o[1:]] if o.startswith("@") else (d["accounts"].get(o) or {}).get("handles") or []
                        if hs:
                            batch, handles, k, m = best, hs, best[0][1], best[0][2]
                            post = d["posts"][k]
            url = f"https://www.tiktok.com/@{handles[-1]}" if batch else post["url"]
            kind_of = "profile" if batch else "post"
            if not batch and m[0] == LIFE:
                old_turn[site] = now
                bulk_url, group = _bulk(d, site, due[site])
                if bulk_url:
                    batch, url, kind_of = group, bulk_url, "all"
        info, err = read(kind_of, url)
        with _lock:
            d = _load()
            if batch:
                got = {str(e.get("id")): e for e in (info or {}).get("entries") or [] if isinstance(e, dict)}
                if kind_of == "profile":
                    owner = _owner(post)
                    for video_id, entry in got.items():
                        known = d["posts"].get(key_of(site, video_id))
                        if known and known.get("state") != "stopped" and _owner(known) == owner:
                            nums = numbers(entry)
                            if nums is not None:
                                performance_days.keep_profile_reading(known, now, nums["views"])
                n = 0
                for _, kk, mm in batch:
                    pp = d["posts"].get(kk)
                    if pp and pp["video_id"] in got and _record(pp, got[pp["video_id"]], mm, now, kind_of):
                        n += 1
                    elif pp and (info is not None or kk == k):
                        # Missing from a list, or the lead post of a failed list request.
                        # A site failure should not force every post onto individual reads.
                        pp["solo"] = True
                kind = "ok" if n else classify(err) if info is None else "unknown"
                if not n and kind in ("private", "gone"):
                    kind = "unknown"          # a profile that didn't list them says nothing about one post
                done.append((site, kind))
                outcome.log("views", "ok" if n else "failed", site=site, via=kind_of, posts=n, kind="" if n else kind)
            else:
                ok = info is not None and _record(post, info, m, now, "page")
                # 5.39.0: a page with no numbers says why in its warnings (a deleted video), so they're read too
                kind = "ok" if ok else classify(err)
                if not ok:
                    _failed(post, kind, err, now)
                done.append((site, kind))
                outcome.log("views", "ok" if ok else "failed", site=site, kind="" if ok else kind)
            _site_result(site, kind, now)
            _state["checked"] = now
            _save()
    return done


def _owner(post: dict) -> str:
    """Whose TikTok posts read together from one profile: the account once a reading has said it, else "@handle" from
    the link. 5.39.0: posts linked from TikTok Studio have a handle but no account until their first reading, so they
    were never read with the others: one page at a time, about five an hour, they missed their 1-hour and 1-day
    readings and sat at "waiting" for days."""
    return str(post.get("account") or (f"@{post['handle']}" if post.get("handle") else ""))


def _bulk(d: dict, site: str, due: list) -> tuple:
    """(url, [(order, key, milestone)]) when BATCH or more older posts from one account are due their one reading: the
    whole TikTok profile or YouTube channel's Shorts, read in one go (5.20.0; one at a time, a whole account found in
    Studio took days). ("", []) otherwise. A post the list left out (solo) is read from its own page."""
    groups: dict = {}
    for x in due:
        p = d["posts"][x[1]]
        if x[2][0] != LIFE or p.get("solo") or _long_video(p):
            continue
        acct = d["accounts"].get(p.get("account") or "") or {}
        if site == "tiktok":
            h = p.get("handle") or ((acct.get("handles") or [""])[-1])
            url = f"https://www.tiktok.com/@{h}" if h else ""
        else:
            ch = next((i for i in acct.get("ids", []) if str(i).startswith("UC")), "")
            url = f"https://www.youtube.com/channel/{ch}/shorts" if ch else ""
        if url:
            groups.setdefault(url, []).append(x)
    if not groups:
        return "", []
    url, group = max(groups.items(), key=lambda g: len(g[1]))
    return (url, group) if len(group) >= BATCH else ("", [])


def waiting_old(d: Optional[dict] = None) -> dict:
    """{platform: older posts found in Studio still waiting for their one reading} for Results."""
    d = d or _load()
    out: dict = {}
    for p in d["posts"].values():
        if p.get("old") and p.get("state") in ("waiting", "collecting", "confirming") and not any(s.get("m") == LIFE for s in p.get("snaps", [])):
            out[p["platform"]] = out.get(p["platform"], 0) + 1
    return out


def check_now(key: str = "") -> int:
    """Check now: posts due a reading are read without waiting for their time, except those read in the last 15
    minutes. Returns how many were moved up."""
    now = time.time()
    n = 0
    with _lock:
        d = _load()
        for k, post in d["posts"].items():
            if key and k != key:
                continue
            last = max([s.get("t", 0) for s in post.get("snaps", [])] + [float((post.get("last") or {}).get("t", 0))])
            if now - last < 900:
                continue
            if post.get("state") in ("gone", "private"):
                post.update(state="confirming", confirm=0, next=0.0)
                n += 1
            elif post.get("state") in ACTIVE:
                post["next"] = 0.0
                if post.get("old") and post.get("state") == "unreadable":
                    post.update(state="waiting", tries=0)
                n += 1
        _save()
    _wake.set()
    return n


# ---------------------------------------------------------------- the collector thread

def start():
    """Start the collector (once): every minute, or right away after a new link or Check now."""
    with _lock:
        if _state["thread"] and _state["thread"].is_alive():
            return
        STOPPED.clear()
        t = threading.Thread(target=_loop, name="views", daemon=True)
        _state["thread"] = t
        t.start()
        threading.Thread(target=_thumbs_loop, name="views-covers", daemon=True).start()
        threading.Thread(target=_warm, name="views-learn", daemon=True).start()
    hand_to_schedule()


def hand_to_schedule():
    """Phase 6 (§8.4): scheduled posting's suggested times are when your posts did best."""
    try:
        import schedule
        schedule.set_suggester(best_times)
    except Exception:       # noqa: BLE001
        pass


def _loop():
    while not STOPPED.is_set():
        try:
            tick()
        except Exception as e:
            try:
                import errorlog
                errorlog.record("views", str(e) or type(e).__name__, exc=e)
            except Exception:
                pass
        _wake.wait(60)
        _wake.clear()


WRONG_BY = 86400          # a TikTok post this much older than the upload that read its link can't be that upload's


def repair_links(items: list) -> int:
    """5.16.0, once at start: links TikTok Studio's list gave for the wrong post. Before 5.16.0 the new post was told
    apart only by its caption, so an older or pinned post with the same hashtags could be taken for it (seen on the
    owner's PC: a clip posted on 2 Dec linked to a post from 10 Nov). Such a clip's link is asked for again (Results
    finds it like any other) and the wrong post's readings are dropped, unless another clip really is that post.
    Returns how many were put right."""
    n = 0
    with _lock:
        d = _load()
        owners: dict = {}
        for it in items:
            ln = (it.get("posts") or {}).get("tiktok") or {}
            if ln.get("key"):
                owners.setdefault(ln["key"], []).append(it)
        for it in items:
            ln = (it.get("posts") or {}).get("tiktok") or {}
            post = d["posts"].get(ln.get("key") or "")
            if not post or ln.get("how") not in ("studio", "") or post.get("how") != "studio":
                continue
            made = id_time(post.get("video_id"))
            handed = float(ln.get("at") or 0)
            if made is None or not handed or made >= handed - WRONG_BY:
                continue
            k = ln["key"]
            if len(owners.get(k, [])) <= 1 and post.get("item") == it.get("id"):
                d["posts"].pop(k, None)
                _drop_thumb(str((post.get("clip") or {}).get("thumb") or ""))
            ln.update(key="", url="", state="needed", why="wrong_post", finds=0)
            ln.pop("candidates", None)
            n += 1
        if n:
            _save()
    if n:
        ON_CHANGE()
        _wake.set()
    return n


# ---------------------------------------------------------------- what the UI shows

def _post_view(k: str, post: dict, now: float) -> dict:
    last = post.get("snaps", [])[-1] if post.get("snaps") else None
    lastany = post.get("last") or last
    return {"key": k, "state": post.get("state", ""), "url": post.get("url", ""), "how": post.get("how", ""),
            "views": (lastany or {}).get("views"), "likes": (lastany or {}).get("likes"),
            "comments": (lastany or {}).get("comments"),
            "milestone": (last or {}).get("m", ""), "age_h": (last or {}).get("age_h"),
            "checked": (lastany or {}).get("t"), "next": next_check(post, now), "fail": post.get("fail", ""),
            "posted_at": post.get("posted_at"),
            # 5.28.0: taken down, held back or deleted by you (set_takedown, or what Studio's list said)
            "takedown": dict(post["takedown"]) if isinstance(post.get("takedown"), dict) else None}


def count_links_needed(keys: list) -> int:
    """Count missing links without building the post and analytics rows."""
    if not keys:
        return 0
    with _lock:
        posts = _load()["posts"]
        return sum(key not in posts for key in keys)


def views_for(it: dict, now: Optional[float] = None) -> list:
    """Per platform the clip went to: {platform, link: found|needed|dismissed, how, url, …the post's numbers}."""
    out = []
    now = now or time.time()
    with _lock:
        d = _load()
        for platform in PLATFORMS:
            ln = (it.get("posts") or {}).get(platform)
            if not ln:
                continue
            row = {"platform": platform, "link": ln.get("state", "needed"), "how": ln.get("how", ""),
                   "url": ln.get("url", ""), "why": ln.get("why", "")}
            post = d["posts"].get(ln.get("key") or "")
            if post:
                row.update(_post_view(ln["key"], post, now), link="found", how=ln.get("how") or post.get("how", ""))
            out.append(row)
    return out


def view(now: Optional[float] = None) -> dict:
    """Settings › Views."""
    now = now or time.time()
    with _lock:
        d = _load()
        counts: dict = {}
        firsts: dict = {}
        for post in d["posts"].values():
            a = post.get("account") or ""
            counts[a] = counts.get(a, 0) + 1
            firsts[a] = min(firsts.get(a, 9e18), float(post.get("posted_at") or 9e18))
        accounts = [{"key": k, "platform": a.get("platform", ""), "name": a.get("name") or k, "posts": counts.get(k, 0),
                     "first": firsts.get(k) if firsts.get(k, 9e18) < 9e18 else a.get("first")}
                    for k, a in d["accounts"].items()]
        accounts.sort(key=lambda a: (a["platform"], -a["posts"]))
        waiting = counts.get("", 0)
        paused = {s: st["paused_until"] for s, st in d["sites"].items() if float(st.get("paused_until") or 0) > now}
        out = {"enabled": bool(d.get("enabled", True)), "use": use_setting(), "accounts": accounts,
               "posts": len(d["posts"]), "unassigned": waiting, "checked": _state["checked"] or None, "paused": paused}
    out["ranking"] = _ranking()
    return out


def use_setting() -> str:
    """off | little | more: how much what did well moves similar moments up the list (learning.adjuster)."""
    with _lock:
        u = _load().get("use")
    return u if u in USES else USE_DEFAULT


def set_use(use: str) -> dict:
    if use not in USES:
        raise ValueError("That isn't one of Off, A little or More.")
    with _lock:
        _load()["use"] = use
        _save()
    try:
        import learning
        learning.note_use(use)
    except Exception:       # noqa: BLE001
        pass
    return view()


def _ranking() -> dict:
    """The Ranking uses views tile (learning.views_summary), or "not_enough" when it can't be worked out."""
    try:
        import learning
        return learning.views_summary() or {}
    except Exception as e:      # noqa: BLE001  never in the way of Settings or Results
        ledger._failed("views ranking", e)
        return {"status": "not_enough", "use": use_setting(), "posts": 0, "needed": MIN_WEEK, "trust": 0.0,
                "check": None, "min": MIN_WEEK, "full": FULL_WEEK}


# ---------------------------------------------------------------- phase 6: learning from views (viewslearn.py)

def samples() -> list:
    """learning-from-views.md §8.1: one sample per Short with a true 7-day reading, from the ledger."""
    import viewslearn
    return viewslearn.samples()


def insights(account: str = "", platform: str = "", days: int = 90) -> dict:
    """§8.3: What's working, at most 3."""
    import viewslearn
    return viewslearn.insights(account, platform, days)


def best_times(platform: str, account: Optional[str] = None) -> dict:
    """§8.4: when this account's posts did best, for Results and scheduled posting (schedule.suggested_times)."""
    import viewslearn
    return viewslearn.best_times(platform, account)


def schedule_best_times(busy: bool) -> dict:
    """6.12.1: the Schedule screen's best posting times, {"tiktok": best_times | None, "shorts": … | None, "later"}.
    While a clip downloads or renders (busy) nothing is worked out: a platform's last answer is used if it's kept,
    else it's None and "later" says so, and the screen asks again in a minute."""
    import viewslearn
    out: dict = {"later": False}
    for key, site in (("tiktok", "tiktok"), ("shorts", "youtube")):
        got = viewslearn.best_times_kept(site) if busy else best_times(site)
        if got is None:
            out["later"] = True
        out[key] = got
    return out


def _warm():
    """Work the views model out once, in the background, a little after start: the first list of moments found
    afterwards doesn't wait for it."""
    ledger._below_normal()
    if STOPPED.wait(45):
        return
    try:
        import learning
        learning.views_state()
    except Exception as e:      # noqa: BLE001
        ledger._failed("views warm", e)


def set_enabled(on: bool) -> dict:
    with _lock:
        _load()["enabled"] = bool(on)
        _save()
    if on:
        _wake.set()
    return view()


def stop(key: str) -> bool:
    with _lock:
        post = _load()["posts"].get(key)
        if not post:
            return False
        post["state"] = "stopped"
        _save()
        return True


def forget(account: str = "") -> dict:
    """Forget one account's posts (or everything, with no account). Their links stay on the clips in Exports."""
    with _lock:
        d = _load()
        gone = [p for p in d["posts"].values() if not account or p.get("account") == account]
        gone_keys = [k for k, p in d["posts"].items() if not account or p.get("account") == account]
        if not account:
            d["accounts"], d["posts"] = {}, {}
            d["studio_reports"], d["studio_days"], d["studio_audience"] = {}, {}, {}
        else:
            d["accounts"].pop(account, None)
            for k in ("studio_reports", "studio_days", "studio_audience"):
                d[k].pop(account, None)
            d["posts"] = {k: p for k, p in d["posts"].items() if p.get("account") != account}
        _save()
    ledger.posts_forgotten(gone_keys)       # 6.7.0: their posts and readings leave the ledger; moments stay
    for p in gone:
        _drop_thumb(str((p.get("clip") or {}).get("thumb") or ""))
    return view()


# ---------------------------------------------------------------- phase 2: thumbnails a post keeps

def thumb_dir() -> str:
    return os.path.join(str(paths.DATA_DIR), "performance", "thumbs")


def _copy_thumb(it: dict, vid: str) -> str:
    """A copy of the clip's thumbnail for its post (the project's own can be cleaned up): its address, or ''."""
    m = re.match(r"^/files/\w+/thumbs/([\w.-]+)$", str(it.get("thumb") or ""))
    wd = str(it.get("workdir") or "")
    if not m or not wd:
        return ""
    src = os.path.join(wd, "thumbs", m.group(1))
    if not os.path.isfile(src):
        return ""
    name = re.sub(r"\W", "", vid) + (os.path.splitext(src)[1] or ".jpg")
    try:
        os.makedirs(thumb_dir(), exist_ok=True)
        shutil.copyfile(src, os.path.join(thumb_dir(), name))
    except OSError:
        return ""
    return f"/files/_views/{name}"


def _drop_thumb(addr: str):
    m = re.match(r"^/files/_views/([\w.-]+)$", addr)
    if m:
        try:
            os.remove(os.path.join(thumb_dir(), m.group(1)))
        except OSError:
            pass


# ---------------------------------------------------------------- 5.24.0: covers for posts made outside Clip Radar
# A post found in Studio (or on your profile) has no clip of Clip Radar's to take a thumbnail from. Its cover is fetched
# in the background and kept in thumb_dir(), like a clip's (a TikTok cover's web address only works for a few hours):
# first the one Studio's list showed (clip.thumb_src, read while the row was on screen), else YouTube's own
# (i.ytimg.com, no sign-in) or TikTok's oEmbed answer. One at a time, THUMB_GAP apart; a post whose cover can't be had is
# tried again later (THUMB_AGAIN), then left with none, and Results shows a placeholder.

THUMB_GAP = 1.5                         # seconds between two covers fetched
THUMB_AGAIN = (3600, 6 * 3600, 24 * 3600)   # after a failed fetch: tried again this much later; then given up
THUMB_MAX = 4 * 1024 * 1024             # bytes a cover may have
_thumb_wake = threading.Event()
# the download itself, swappable for tests: fetch(url) -> (bytes, content type); raises on failure
FETCH: Optional[Callable[[str], tuple]] = None


def _fetch(url: str) -> tuple:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(THUMB_MAX + 1)
        return data, r.headers.get("Content-Type", "")


def _image_ext(data: bytes) -> str:
    """'.jpg', '.png', '.webp' or '.gif' for an image's bytes, '' for anything else (an error page, nothing)."""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return ""


def cover_sources(post: dict, handle: str = "") -> list:
    """Where a post's cover can be had, best first: [(kind, url)], kind 'image' or 'oembed'."""
    out = []
    src = str((post.get("clip") or {}).get("thumb_src") or "")
    if re.match(r"^https?://", src):
        out.append(("image", src))
    vid = str(post.get("video_id") or "")
    if post.get("platform") == "youtube" and vid:
        out.append(("image", f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"))
    elif post.get("platform") == "tiktok" and vid:
        h = post.get("handle") or handle
        page = f"https://www.tiktok.com/@{h}/video/{vid}" if h else str(post.get("url") or "")
        out.append(("oembed", "https://www.tiktok.com/oembed?url=" + urllib.parse.quote(page, safe="")))
    return out


def _get_cover(sources: list) -> tuple:
    """(bytes, ext) of the first source that gives an image, or (b'', '')."""
    fetch = FETCH or _fetch
    for kind, url in sources:
        try:
            if kind == "oembed":
                data, _ = fetch(url)
                url = str((json.loads(data.decode("utf-8", "replace")) or {}).get("thumbnail_url") or "")
                if not re.match(r"^https?://", url):
                    continue
            data, _ = fetch(url)
        except Exception:
            continue                         # the next source, or another time
        ext = _image_ext(data or b"")
        if ext and len(data) <= THUMB_MAX:
            return data, ext
    return b"", ""


def _needs_cover(post: dict, now: float) -> bool:
    clip = post.get("clip") or {}
    return (not clip.get("thumb") and not clip.get("thumb_none") and float(clip.get("thumb_next") or 0) <= now
            and bool(post.get("video_id")))


def fill_thumbs(most: int = 0, now: Optional[float] = None, sleep: Callable[[float], None] = time.sleep) -> int:
    """Fetch covers for the posts that have none (newest first), one at a time, THUMB_GAP apart, at most `most` (0: all
    due). A failed one is tried again later and doesn't stop the rest. Returns how many were fetched."""
    now = now if now is not None else time.time()
    with _lock:
        d = _load()
        todo = sorted((k for k, p in d["posts"].items() if _needs_cover(p, now)),
                      key=lambda k: -float(d["posts"][k].get("posted_at") or 0))
    got = tried = 0
    for k in todo[:most] if most else todo:
        if STOPPED.is_set():
            break
        with _lock:
            post = _load()["posts"].get(k)
            if not post or not _needs_cover(post, now):
                continue
            acct = _load()["accounts"].get(post.get("account") or "") or {}
            sources = cover_sources(post, (acct.get("handles") or [""])[-1])
            vid = str(post["video_id"])
        if tried:
            sleep(THUMB_GAP)
        tried += 1
        data, ext = _get_cover(sources)
        addr = ""
        if data:
            name = re.sub(r"\W", "", vid) + ext
            try:
                os.makedirs(thumb_dir(), exist_ok=True)
                tmp = os.path.join(thumb_dir(), name + ".part")
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, os.path.join(thumb_dir(), name))
                addr = f"/files/_views/{name}"
            except OSError:
                addr = ""
        with _lock:
            post = _load()["posts"].get(k)
            if post is None:                  # forgotten meanwhile
                _drop_thumb(addr)
                continue
            clip = post.setdefault("clip", {})
            if addr:
                clip["thumb"] = addr
                for x in ("thumb_src", "thumb_fails", "thumb_next", "thumb_none"):
                    clip.pop(x, None)
                got += 1
            else:
                n = int(clip.get("thumb_fails") or 0) + 1
                clip["thumb_fails"] = n
                clip.pop("thumb_src", None)   # a Studio address that failed has expired: the others from now on
                if n > len(THUMB_AGAIN):
                    clip["thumb_none"] = True
                else:
                    clip["thumb_next"] = now + THUMB_AGAIN[n - 1]
            if tried % 20 == 0:
                _save()
    if tried:
        with _lock:
            _save()
        ON_CHANGE()
    return got


def _thumbs_loop():
    """5.24.0: the covers missing, fetched in the background: right away at start (every post found before this
    version, once), after Find links in Studio adds posts, and every 10 minutes for the ones to try again."""
    while not STOPPED.is_set():
        try:
            fill_thumbs()
        except Exception as e:
            try:
                import errorlog
                errorlog.record("views", f"covers: {e or type(e).__name__}", exc=e)
            except Exception:
                pass
        _thumb_wake.wait(600)
        _thumb_wake.clear()


def _cover_from(post: dict, url: str):
    """Remember where a post's cover can be had (Studio's list, yt-dlp), when it has none yet: tried again from scratch."""
    clip = post.setdefault("clip", {})
    if url and re.match(r"^https?://", url) and not clip.get("thumb"):
        clip["thumb_src"] = url
        for x in ("thumb_fails", "thumb_next", "thumb_none"):
            clip.pop(x, None)


# ---------------------------------------------------------------- phase 2: scoring (plan §7.1)

USUAL_SPANS = (7, 14, 21, 30, 0)   # 5.26.0: days of posts "your usual" is taken from, the buttons on Results (0: all)
USUAL_SPAN = 30        # ... a month unless you pick another
WARMUP = 5             # a usual (and a post's "better than N%") needs at least this many posts to go on
MIN_WEEK = 20          # posts with a week of views before Clip Radar says what's working (viewslearn.MIN_POSTS)
FULL_WEEK = 100        # ... and before ranking uses views fully (learning.VIEWS_FULL)
SCORED_OUT = ("gone", "private", "stopped")


def v7(post: dict) -> Optional[int]:
    """The post's views at its 7-day reading, or None. 5.16.0: for an older post found in Studio, the views it had
    when it was read (past its first week, most of a short's views are in)."""
    for s in post.get("snaps", []):
        if (s.get("m") == "7d" or (post.get("old") and s.get("m") == LIFE)) and s.get("views") is not None:
            return int(s["views"])
    return None


def at_milestone(post: dict, m: str) -> Optional[int]:
    if m == "7d":
        return v7(post)
    for s in post.get("snaps", []):
        if s.get("m") == m and s.get("views") is not None:
            return int(s["views"])
    return None


def _group(post: dict) -> str:
    account = post.get("account") or f"?:{post.get('platform', '')}"
    return account + "/vod" if _long_video(post) else account


def _long_video(post: dict) -> bool:
    """A YouTube video rather than a clip: compared with the others like it. A compilation on TikTok is one of its posts."""
    kind = (post.get("clip") or {}).get("kind")
    return kind == "vod" or (kind == "compilation" and post.get("platform") == "youtube")


EARLY = ("3d", "1d", "1h")  # compare against earlier posts measured at the same milestone
EARLY_WARMUP = 3          # ... with at least this many earlier posts read at the same point (a rough read)


AT_H = {"7d": 168, "3d": 72, "1d": 24, "1h": 1}     # hours old a post is at each point it's compared at


def _band(vals: list) -> dict:
    """Where the middle half of these views lands (low, high) and the middle one (views)."""
    lo, mid, hi = statistics.quantiles(sorted(vals), n=4, method="inclusive")
    return {"low": int(round(lo)), "views": int(statistics.median(vals)), "high": int(round(hi))}


def scores(d: Optional[dict] = None, span: int = 0, now: Optional[float] = None) -> tuple:
    """(pct, usual) of scored(): what each post is compared with."""
    return scored(d, span, now)[:2]


def scored(d: Optional[dict] = None, span: int = 0, now: Optional[float] = None) -> tuple:
    """({post key: "better than N%"}, {account key: {"views": its usual at 7 days, "low", "high", "n", "at", "need"}},
    {post key: the milestone its N% is at, for the ones compared early}, {post keys with too few posts to compare}).
    Each post is ranked against the same account's posts on the same platform that went up before it, so a post's
    number never changes later and a growing account is judged against what was usual then. Gone, private and stopped
    posts count for neither.
    5.26.0: span (days, 0 for all) is which of those posts count, picked on Results: the posts that went up in the span
    before it (it was the newest 60, whatever their dates). Your usual now is the posts that reached 7 days old in
    the last span days, as a range (the middle half of them: low to high) and the middle one. Too few in the span
    and there's no usual: Results says so instead of reaching further back.
    5.16.0: a post still in its first week is compared too, at 3 days or 1 day (the latest it has), with the earlier
    posts' views at that same point, once EARLY_WARMUP of them have one. Its number then moves once its week is done.
    An account with fewer than WARMUP posts with a week of views gets a usual at 3 days or 1 day ("at"), said to be
    early."""
    d = d or _load()
    now = now or time.time()
    sp = float(span or 0) * 86400
    groups: dict = {}
    for k, p in d["posts"].items():
        if p.get("state") in SCORED_OUT:
            continue
        groups.setdefault(_group(p), []).append((float(p.get("posted_at") or 0), k, p))
    pct: dict = {}
    usual: dict = {}
    early: dict = {}
    few: set = set()
    for g, rows in groups.items():
        rows.sort(key=lambda r: (r[0], r[1]))
        by_m = {m: [(t, k, v) for t, k, p in rows if (v := at_milestone(p, m)) is not None]
                for m in ("7d",) + EARLY}
        for m, need in (("7d", WARMUP),) + tuple((e, EARLY_WARMUP) for e in EARLY):
            line = by_m[m]
            base = []
            first = 0
            for i, (t, k, v) in enumerate(line):
                while sp and first < i and line[first][0] < t - sp:
                    base.pop(bisect_left(base, line[first][2]))
                    first += 1
                if k not in pct:
                    if len(base) >= need:
                        below, at_most = bisect_left(base, v), bisect_right(base, v)
                        few.discard(k)
                        pct[k] = int(round(50 * (below + at_most) / len(base)))
                        if m != "7d":
                            early[k] = m
                    elif m == "7d" and sp and i >= need:
                        few.add(k)      # enough posts before it, just not in the span
                insort(base, v)

        def recent(m: str) -> list:
            # the posts that reached this point (7 days old, or 3 or 1) in the last span days
            return [v for t, _, v in by_m[m] if not sp or t + AT_H[m] * 3600 >= now - sp]
        last = recent("7d")
        u = {"views": None, "low": None, "high": None, "n": len(last), "at": "7d", "need": WARMUP, "total": len(by_m["7d"])}
        if len(last) >= WARMUP:
            u.update(_band(last))
        elif len(by_m["7d"]) < WARMUP:          # a new account: an early usual, until 5 posts have a week
            for m in EARLY:
                vals = recent(m)
                if len(vals) >= EARLY_WARMUP:
                    u.update(_band(vals), n=len(vals), at=m, need=EARLY_WARMUP)
                    break
        usual[g] = u
    return pct, usual, early, few


def progress(d: Optional[dict] = None, now: Optional[float] = None) -> dict:
    """How far toward MIN_WEEK posts with a week of views, and roughly when it'll get there at the pace you post."""
    d = d or _load()
    now = now or time.time()
    live = [p for p in d["posts"].values() if p.get("state") not in SCORED_OUT]
    week = sum(1 for p in live if v7(p) is not None)
    coming = sorted(float(p.get("posted_at") or now) for p in live
                    if v7(p) is None and p.get("state") in ACTIVE and "7d" not in p.get("missed", []))
    recent = [p for p in live if now - float(p.get("posted_at") or 0) <= 30 * 86400]
    eta = None
    need = MIN_WEEK - week
    if need > 0 and len(recent) >= 4:
        if need <= len(coming):
            eta = coming[need - 1] + 7 * 86400
        else:
            pace = len(recent) / 30.0                       # posts a day
            eta = now + (need - len(coming)) / pace * 86400 + 7 * 86400
    return {"week": week, "collecting": len(coming), "min": MIN_WEEK, "full": FULL_WEEK, "eta": eta,
            "per_week": round(len(recent) / 30.0 * 7, 1)}


# ---------------------------------------------------------------- phase 2: the Results screen

SIGNALS = (("chat", 1.5, "Chat reaction"), ("laugh", 0.5, "Laughter"), ("scream", 0.5, "Screaming"),
           ("cheer", 0.5, "Cheering"), ("clipreq", 0.4, '"Clip it" in chat'), ("emotes", 1.5, "Emote reactions"),
           ("audio", 1.5, "Loudness"))
TITLE_FROM = {"said": "A line said on stream", "viewer": "Viewers' clip title", "chat": "Chat's phrase",
              "mood": "A mood line", "yours": "Your own"}


def signals(feat: dict) -> list:
    """What stood out in the moment, in the words Settings › Clip ranking uses."""
    return [label for k, at_least, label in SIGNALS if float((feat or {}).get(k) or 0) >= at_least]


def _results_post(k: str, p: dict, pct: dict, d: dict, now: float, early: Optional[dict] = None,
                  fits: Optional[dict] = None) -> dict:
    clip = p.get("clip") or {}
    acct = d["accounts"].get(p.get("account") or "") or {}
    return dict(_post_view(k, p, now), platform=p["platform"], account=p.get("account", ""),
                account_name=acct.get("name", ""), title=clip.get("title", ""), streamer=clip.get("streamer", ""),
                source=clip.get("source", ""), length=clip.get("length"), title_from=clip.get("title_from", ""),
                title_kind=TITLE_FROM.get(clip.get("title_from", ""), ""), score=clip.get("score"),
                thumb=clip.get("thumb", ""), pct=pct.get(k), v7=v7(p), signals=signals(clip.get("feat") or {}),
                snaps=[{x: s.get(x) for x in ("m", "age_h", "views", "likes", "comments", "t")} for s in p.get("snaps", [])],
                kind=clip.get("kind", ""), item=p.get("item", ""), early=(early or {}).get(k, ""), old=bool(p.get("old")),
                report=_latest_report(p),
                # 6.73.0: what it's heading for at 7 days, narrowing from 1 hour to 1 day (viewsestimate.py)
                estimate=viewsestimate.estimate(p, k, fits) if fits else None)


def _latest_report(p: dict) -> Optional[dict]:
    """The newest Content report total of a post (6.8.0): {day, views, likes, comments, shares}, or None."""
    reports = p.get("reports") if isinstance(p.get("reports"), dict) else {}
    if not reports:
        return None
    day = max(reports)
    return dict({k: v for k, v in reports[day].items() if k != "t"}, day=day)


FIGURE_DAYS = 30           # Results shows the last this many days of an account's report figures


def studio_figures(d: dict, account: str = "", platform: str = "") -> list:
    """6.8.0: what the imported TikTok Studio reports say about each account, for Results: the last 30 days of the
    reports' account figures, followers, the audience, and how many posts the newest Content report covered."""
    out = []
    keys = set(d["studio_days"]) | set(d["studio_audience"]) | {
        p.get("account") for p in d["posts"].values() if p.get("reports") and p.get("account")}
    for k in sorted(x for x in keys if x):
        acct = d["accounts"].get(k) or {}
        site = acct.get("platform") or k.split(":", 1)[0]
        if (account and k != account) or (platform and site != platform):
            continue
        days = d["studio_days"].get(k) or {}
        row: dict = {"account": k, "name": acct.get("name", k), "platform": site}
        if days:
            through = max(days)
            since = (date.fromisoformat(through) - timedelta(days=FIGURE_DAYS - 1)).isoformat()
            recent = [days[x] for x in sorted(days) if x >= since]
            totals = {f: sum(r[f] for r in recent if r.get(f) is not None)
                      for f in ("profile_views", "likes", "comments", "shares")
                      if any(r.get(f) is not None for r in recent)}
            seen = [r for r in recent if r.get("viewers") is not None]
            if seen:
                totals["viewers_a_day"] = round(sum(r["viewers"] for r in seen) / len(seen))
                new = sum(r.get("new_viewers") or 0 for r in seen)
                back = sum(r.get("returning_viewers") or 0 for r in seen)
                if new + back:
                    totals["new_share"] = round(new / (new + back), 3)
            counted = [x for x in sorted(days) if days[x].get("followers") is not None]
            if counted:
                totals["followers"] = days[counted[-1]]["followers"]
                totals["followers_on"] = counted[-1]
                changes = [r["follower_change"] for r in recent if r.get("follower_change") is not None]
                if changes:
                    totals["followers_gained"] = sum(changes)
            row.update(through=through, since=max(since, min(days)), figures=totals)
        aud = d["studio_audience"].get(k) or {}
        if aud:
            a: dict = {}
            if aud.get("gender"):
                a["gender"] = aud["gender"]
            if aud.get("territories"):
                a["territories"] = aud["territories"]
            act = aud.get("activity") or {}
            if act:
                by_hour = [[v[h] for v in act.values() if isinstance(v, list) and len(v) == 24 and v[h] is not None]
                           for h in range(24)]
                means = [sum(x) / len(x) if x else -1 for x in by_hour]
                a["busiest_hour"] = max(range(24), key=lambda h: means[h]) if max(means) > 0 else None
                a["activity_from"], a["activity_to"] = min(act), max(act)
            row["audience"] = a
        reported = [p for p in d["posts"].values() if p.get("account") in (k, "") and p.get("reports")
                    and p.get("platform") == site]
        if reported:
            newest = max(max(p["reports"]) for p in reported)
            row["content"] = {"exported": newest, "posts": sum(1 for p in reported if newest in p["reports"])}
        if len(row) > 3:
            out.append(row)
    return out


def needed(items: list) -> list:
    """Posted clips whose post's link isn't known: what Results asks you to pick or paste."""
    out = []
    for it in items:
        for platform, ln in (it.get("posts") or {}).items():
            if platform in PLATFORMS and ln.get("state") == "needed":
                out.append({"item": it.get("id", ""), "platform": platform, "title": str(it.get("title") or ""),
                            "streamer": str(it.get("streamer") or ""), "thumb": str(it.get("thumb") or ""),
                            "length": round(payoff.length(it), 2),
                            "at": ln.get("at"), "why": _why(ln), "tries": int(ln.get("finds") or 0),
                            "searched": ln.get("searched"), "candidates": list(ln.get("candidates") or [])})
    out.sort(key=lambda x: -(x["at"] or 0))
    return out


def _why(ln: dict) -> str:
    w = ln.get("why") or "by_hand"
    return "no_link_read" if w in ("studio", "youtube_dialog") else w


REPORTS_KEPT = 12          # a post's Content report totals kept, newest first (one per export day)
ACTIVITY_DAYS = 28         # days of TikTok's Follower activity kept per account


def _report_post(d: dict, account: str, row: dict, now: float) -> tuple:
    """A Content report row's post (6.8.0): (key, the post with this report's totals added, "matched" | "added" |
    "other"). A post the report names that Results doesn't have yet is added the way Find links in Studio adds one."""
    k = key_of("tiktok", row["video_id"])
    old = d["posts"].get(k)
    if old is not None and old.get("account") and old["account"] != account:
        return k, None, "other"
    t = time.mktime(date.fromisoformat(row["exported"]).timetuple()) + 12 * 3600
    figures = {f: row[f] for f in ("views", "likes", "comments", "shares") if row.get(f) is not None}
    if old is None:
        posted = (time.mktime(date.fromisoformat(row["posted"]).timetuple()) + 12 * 3600 if row.get("posted")
                  else float(id_time(row["video_id"]) or t))
        post = {"platform": "tiktok", "video_id": row["video_id"], "url": row["url"], "account": "",
                "how": "studio_report", "posted_at": float(id_time(row["video_id"]) or posted),
                "posted_at_from": "studio", "item": "", "snaps": [], "state": "waiting", "next": 0.0, "tries": 0,
                "confirm": 0, "fails": [], "missed": [],
                "clip": {"streamer": "", "source": "", "key": "", "title": row.get("caption", "")[:120], "title_from": "",
                         "length": None, "score": None, "feat": {}, "thumb": ""}}
        if row.get("handle"):
            post["handle"] = row["handle"]
        if now - post["posted_at"] > OLD_AFTER:
            post["old"] = True
        how = "added"
    else:
        post = dict(old, clip=dict(old.get("clip") or {}))
        if not post["clip"].get("title") and row.get("caption"):
            post["clip"]["title"] = row["caption"][:120]
        how = "matched"
    reports = dict(post.get("reports") or {})
    reports[row["exported"]] = dict(figures, t=round(t))
    post["reports"] = {day: reports[day] for day in sorted(reports, reverse=True)[:REPORTS_KEPT]}
    return k, post, how


def import_studio_report(account: str, name: str, encoded: str, end_date: str = "") -> dict:
    """Results › Import a Studio report. 6.6.4: daily account views. 6.8.0 (Phase 3): every TikTok Studio report.
    Account figures per day (profile views, likes, comments, shares, viewers, followers) and the audience (gender,
    where your followers are, when they're online) are kept per account and never enter a post's readings. A
    Content report's totals are kept on each post as report totals, never as a milestone reading; it re-runs the
    ledger's matcher, as a Studio read does."""
    import studio_reports

    platform = _report_platform(account)
    got = studio_reports.read_reports(name, encoded, platform, end_date)
    return _save_reports(account, platform, got)


def import_studio_reports(account: str, files: list, end_date: str = "") -> dict:
    """6.9.0 (Phase 4): several Studio downloads in one import (TikTok's Overview, Content, Viewers and Followers zips
    together). Each file is read and recognised as one at a time would be; a file that can't be read is listed with
    why and doesn't stop the others; the same file given twice is read once. What was read is saved together and the
    ledger's matcher runs once. Returns {"files": [{name, found, days, account_days, posts, audience, skipped, error,
    same_as}], **what was saved (as import_studio_report)}. Raises ValueError when no file could be read."""
    import hashlib
    import studio_reports

    platform = _report_platform(account)
    if not files:
        raise ValueError("Choose one or more Studio reports.")
    merged: dict = {"daily": {}, "days": {}, "posts": [], "audience": {}, "found": [], "skipped": []}
    rows, seen = [], {}
    for f in files[:MAX_REPORT_FILES]:
        name = str((f or {}).get("name") or "report")[:200]
        encoded = (f or {}).get("content")
        row = {"name": name, "found": [], "days": 0, "account_days": 0, "posts": 0, "audience": [], "skipped": [],
               "error": "", "same_as": ""}
        rows.append(row)
        if not isinstance(encoded, str) or not encoded:
            row["error"] = "Clip Radar couldn't read this file."
            continue
        digest = hashlib.sha256(encoded.encode("ascii", "replace")).hexdigest()
        if digest in seen:
            row["same_as"] = seen[digest]
            continue
        seen[digest] = name
        try:
            got = studio_reports.read_reports(name, encoded, platform, end_date)
        except ValueError as e:
            row["error"] = str(e)
            continue
        row.update(found=got["found"], days=len(got["daily"]), account_days=len(got["days"]), posts=len(got["posts"]),
                   audience=sorted(got["audience"]), skipped=got["skipped"])
        merged["daily"].update(got["daily"])
        for day, figures in got["days"].items():
            merged["days"].setdefault(day, {}).update(figures)
        for kind, value in got["audience"].items():
            if kind == "activity":
                value = {**(merged["audience"].get("activity") or {}), **value}
            merged["audience"][kind] = value
        merged["posts"] += got["posts"]
        merged["found"] += [k for k in got["found"] if k not in merged["found"]]
        merged["skipped"] += got["skipped"]
    if len(files) > MAX_REPORT_FILES:
        rows += [{"name": str((f or {}).get("name") or "report")[:200], "found": [], "days": 0, "account_days": 0,
                  "posts": 0, "audience": [], "skipped": [], "same_as": "",
                  "error": f"Clip Radar reads up to {MAX_REPORT_FILES} files at once."} for f in files[MAX_REPORT_FILES:]]
    if not merged["found"]:
        errors = [f"{r['name']}: {r['error']}" for r in rows if r["error"]]
        raise ValueError(" ".join(errors) if errors else "Clip Radar couldn't read these files.")
    return dict(_save_reports(account, platform, merged), files=rows)


MAX_REPORT_FILES = 10


def _report_platform(account: str) -> str:
    with _lock:
        platform = (_load()["accounts"].get(account) or {}).get("platform")
    if platform not in PLATFORMS:
        raise ValueError("Choose the Results account that exported the report.")
    return platform


def _save_reports(account: str, platform: str, got: dict) -> dict:
    """What one or more Studio downloads held (studio_reports.read_reports' shape), saved in one write."""
    now = time.time()
    counts = {"matched": 0, "added": 0, "other": 0}
    changed: dict = {}
    with _lock:
        d = _load()
        if (d["accounts"].get(account) or {}).get("platform") != platform:
            raise ValueError("That account is no longer in Results.")
        reports = dict(d["studio_reports"])
        if got["daily"]:
            reports[account] = {**reports.get(account, {}), **got["daily"]}
        days = dict(d["studio_days"])
        if got["days"]:
            mine = {day: dict(v) for day, v in (days.get(account) or {}).items()}
            for day, figures in got["days"].items():
                mine.setdefault(day, {}).update(figures)
            days[account] = mine
        audience = dict(d["studio_audience"])
        if got["audience"]:
            mine = dict(audience.get(account) or {})
            for kind, value in got["audience"].items():
                if kind == "activity":
                    value = {**(mine.get("activity") or {}), **value}
                    value = {day: value[day] for day in sorted(value)[-ACTIVITY_DAYS:]}
                mine[kind] = value
            mine["at"] = round(now)
            audience[account] = mine
        posts = dict(d["posts"])
        hows: dict = {}
        for row in got["posts"]:
            # posts as saved so far: a second Content report listing a post the first one added finds it
            k, post, how = _report_post(dict(d, posts=posts), account, row, now)
            hows[k] = "added" if hows.get(k) == "added" else how        # each post counted once
            if post is not None:
                posts[k] = changed[k] = post
        for how in hows.values():
            counts[how] += 1
        updated = dict(d, studio_reports=reports, studio_days=days, studio_audience=audience, posts=posts)
        try:
            persist.write_json(_path(), updated)
        except (OSError, RuntimeError) as e:
            raise ValueError("Clip Radar couldn't save the report.") from e
        d.update(studio_reports=reports, studio_days=days, studio_audience=audience, posts=posts)
        try:
            persist.write_json(_path() + ".bak", updated)
        except (OSError, RuntimeError):
            pass
    for k, post in changed.items():
        ledger.post_changed(k, post)
    if changed:
        ON_CHANGE()
        if counts["added"]:
            _wake.set()
        ledger.match_posts()        # Phase 3: a Content report re-runs the matcher (once per import); your links stay
    exported = sorted({r["exported"] for r in got["posts"]})
    outcome.log("views", "ok", site=platform, via="report", found=",".join(got["found"]), days=len(got["daily"]),
                posts=len(got["posts"]), **counts)
    every = sorted(set(got["daily"]) | set(got["days"]))
    return {"days": len(got["daily"]), "last": max(got["daily"]) if got["daily"] else "",
            "account_days": len(got["days"]), "first": every[0] if every else "", "through": every[-1] if every else "",
            "found": got["found"], "skipped": got["skipped"], "audience": sorted(got["audience"]),
            "posts": len(hows), "exported": exported[-1] if exported else "", **counts}


def results(items: list, account: str = "", platform: str = "", days: int = 90, now: Optional[float] = None,
            span: int = USUAL_SPAN, through: Optional[date] = None, patterns: Optional[int] = None) -> dict:
    """Everything the Results screen shows (GET /api/performance/results). span: days of posts your usual is from.
    patterns: days of posts What's working looks at (6.25.0; the same as days when not given)."""
    now = now or time.time()
    if span not in USUAL_SPANS:
        span = USUAL_SPAN
    with _lock:
        d = _load()
        pct, usual, early, few = scored(d, span, now)
        fits = viewsestimate.groups()
        reports = {k: (site, totals) for k, totals in d["studio_reports"].items()
                   if (not account or account == k)
                   and (site := (d["accounts"].get(k) or {}).get("platform")) in PLATFORMS
                   and (not platform or platform == site)}
        posts = []
        daily_posts = []
        for k, p in d["posts"].items():
            if platform and p.get("platform") != platform:
                continue
            if account and p.get("account") != account:
                continue
            if p.get("state") != "stopped":
                daily_posts.append(p)
            if days and now - float(p.get("posted_at") or now) > days * 86400:
                continue
            posts.append(dict(_results_post(k, p, pct, d, now, early, fits), few=k in few))
        posts.sort(key=lambda x: -(x.get("posted_at") or 0))
        prog = dict(progress(d, now), old_waiting=waiting_old(d))
        names = {k: a.get("name", k) for k, a in d["accounts"].items()}
        need = [n for n in needed(items + external_items()) if not platform or n["platform"] == platform]
        daily = performance_days.daily_results(daily_posts, [] if account else need, now, reports)
        current_days = daily[-2:]
        if through and through < date.fromtimestamp(now):
            daily = performance_days.daily_results(daily_posts, [] if account else need, now, reports, through)
    usual_rows = [dict(u, key=g, name=names.get(g.removesuffix("/vod"), ""),
                       kind="vod" if g.endswith("/vod") else "", platform=g.removeprefix("?:").removesuffix("/vod").split(":", 1)[0])
                  for g, u in usual.items()]
    try:
        import studio_links
        studio = studio_links.status()
    except Exception:
        studio = {}
    with _lock:
        figures = studio_figures(_load(), account, platform)
    # Phase 6: What's working, when your posts did best, and how much ranking uses views (§4.1)
    best = {site: best_times(site, account or None) for site in PLATFORMS if not platform or site == platform
            if not account or (account.split(":", 1)[0] == site)}
    return dict(view(now), items=posts, needed=need, usual=usual_rows, span=span, progress=prog, studio=studio,
                daily=daily, current_days=current_days, studio_figures=figures,
                insights=insights(account, platform, days if patterns is None else patterns), best_times=best,
                estimates=viewsestimate.accuracy(platform, account, fits))


# ---------------------------------------------------------------- 5.16.0: links read from Studio's own list

def _handed(it: dict, platform: str) -> float:
    """When the clip was handed to platform's Studio (an upload, or Open TikTok Studio / Open YouTube Studio), or 0.
    An upload that failed or is still going doesn't count."""
    rec = (it.get("handoff") if platform == "tiktok" else it.get("yt")) or {}
    if not isinstance(rec, dict) or rec.get("auto") in ("failed", "working"):
        return 0.0
    try:
        return float(rec.get("at") or 0)
    except (TypeError, ValueError):
        return 0.0


def from_studio(platform: str, rows: list, items: Optional[list] = None, now: Optional[float] = None) -> dict:
    """What Find links in Studio read (studio_links.rows_of: [{id, url, caption, at}], newest first), put to use:
    - a clip in Exports waiting for its post's link gets it when one post matches its caption well (and on TikTok went
      up after it was handed over); otherwise the closest are offered under "Which post is it?";
    - a clip handed to Studio before Clip Radar kept links (before 5.9.0), with no link, is matched the same way;
    - the rest of your posts on the list that aren't tracked are added, so Results has your usual to compare with
      sooner. A post past its first week is read once, for the views it has now; a newer one from its next reading on.
    Returns {"linked", "offered", "added"}."""
    if platform not in PLATFORMS:
        raise ValueError("Pick TikTok or YouTube.")
    now = now or time.time()
    items = ITEMS() if items is None else items
    # 6.8.0: Export VOD and Segments uploads are long-form videos, never on the Shorts list: Find YT video links
    # (from_studio_videos) looks for them. Before, a VOD uploaded by hand was retired here as "not posted" after 3 days
    items = [it for it in items if not it.get("result_kind")]
    entries = [{"id": r["id"], "description": r.get("caption") or "", "timestamp": r.get("at"), "studio": True}
               for r in rows if isinstance(r, dict) and r.get("id")]
    by_id = {r["id"]: r for r in rows if isinstance(r, dict) and r.get("id")}
    linked_n = offered = added = 0
    with _lock:
        for it in items:
            ln = (it.get("posts") or {}).get(platform)
            if ln is None and _handed(it, platform):
                _set_link(it, platform, state="needed", how="", why="before_links", at=_handed(it, platform))
        d = _load()
        taken = _claimed(d)
        waiting = [it for it in items if ((it.get("posts") or {}).get(platform) or {}).get("state") == "needed"]
    found = {id(it): candidates(it, platform, entries, taken) for it in waiting}
    picked = choose(found)
    retired = 0
    for it in waiting:
        cands = found[id(it)]
        ln = it["posts"][platform]
        c = picked.get(id(it))
        if c is not None and key_of(platform, c["video_id"]) not in taken:
            _add(it, parse_url(by_id[c["video_id"]]["url"]), "studio_list", c["at"])
            taken.add(key_of(platform, c["video_id"]))
            with _lock:
                it["posts"][platform].pop("candidates", None)
            linked_n += 1
        elif cands:
            with _lock:
                ln["candidates"] = cands
            offered += 1
        else:
            with _lock:
                ln.pop("candidates", None)               # what was offered before has gone (or is another clip's)
                # 5.29.1: only opened in Studio (never uploaded by Clip Radar), days ago, and nothing like it on the
                # whole account: it wasn't posted. Results stops asking (it was asked about for good)
                since = max(float(ln.get("at") or now), _handed(it, platform))
                if ln.get("why") in ("by_hand", "before_links") and now - since > RETIRE_AFTER:
                    ln.update(state="dismissed", auto="not_found", at_dismissed=round(now))
                    retired += 1
    with _lock:
        d = _load()
        for r in rows:
            if not isinstance(r, dict) or not r.get("id") or not r.get("at"):
                continue
            k = key_of(platform, r["id"])
            if k in d["posts"] or k in taken:
                continue
            p = parse_url(r["url"])
            if not p:
                continue
            old = now - float(r["at"]) > OLD_AFTER
            post = d["posts"][k] = {
                "platform": platform, "video_id": p["id"], "url": p["url"], "account": "", "how": "studio_list",
                "posted_at": float(r["at"]), "posted_at_from": "studio", "item": "", "snaps": [], "state": "waiting",
                "next": 0.0, "tries": 0, "confirm": 0, "fails": [], "missed": [],
                "clip": {"streamer": "", "source": "", "key": "", "title": str(r.get("caption") or "")[:120],
                         "title_from": "", "length": None, "score": None, "feat": {}, "thumb": ""},
            }
            if old:
                post["old"] = True
            if p.get("handle"):
                post["handle"] = p["handle"]
            added += 1
            ledger.post_changed(k, post)            # 6.1.0
        # 5.28.0: what Studio's list says about a post (a violation, not eligible for For You): taken down or held back,
        # unless you've said otherwise. Its own caption is taken out of the row first
        flagged = 0
        for r in rows:
            if not isinstance(r, dict) or not r.get("id"):
                continue
            post = d["posts"].get(key_of(platform, r["id"]))
            if post is None or (post.get("takedown") or {}).get("how") == "you":
                continue
            text = str(r.get("status_text") or r.get("caption") or "")
            title = str((post.get("clip") or {}).get("title") or "")
            if title:
                text = text.replace(title, " ")
            st = takedowns.status_of(text)
            if st and (post.get("takedown") or {}).get("verdict") != st:
                post["takedown"] = {"verdict": st, "why": "", "how": "studio", "at": round(now)}
                flagged += 1
                ledger.post_changed(key_of(platform, r["id"]), post)       # 6.1.0
            elif not st and (post.get("takedown") or {}).get("how") == "studio" and post["takedown"].get("verdict") == "restricted":
                post.pop("takedown", None)            # held back no more
                flagged += 1
                ledger.post_changed(key_of(platform, r["id"]), post)
        if flagged:
            _takedowns_changed()
        # 5.24.0: the cover Studio's list showed, for every post on it that has none yet (fetched in the background)
        for r in rows:
            if isinstance(r, dict) and r.get("id") and r.get("thumb"):
                post = d["posts"].get(key_of(platform, r["id"]))
                if post is not None:
                    _cover_from(post, str(r["thumb"]))
        _save()
    ON_CHANGE()
    _wake.set()
    _thumb_wake.set()
    ledger.match_posts()        # 6.7.0: posts made before the ledger get their streamer and moment (Phase 2)
    outcome.log("views", "ok", site=platform, via="studio", linked=linked_n, offered=offered, added=added, flagged=flagged,
                retired=retired)
    return {"linked": linked_n, "offered": offered, "added": added, "flagged": flagged, "retired": retired}


LONG_SLACK = 2.0           # seconds a long-form video's length on YouTube may differ from the uploaded file's ...
LONG_SLACK_SHARE = 0.005   # ... or this share of it, whichever is more (YouTube rounds to the second)
LENGTH_OF: Optional[Callable[[str], Optional[float]]] = None     # tests: a file's length without FFmpeg


def _file_length(path: str) -> Optional[float]:
    if LENGTH_OF is not None:
        return LENGTH_OF(path)
    try:
        import engine
        n = float(engine.probe(path).get("duration") or 0)
    except Exception:       # noqa: BLE001  no FFmpeg, or the file can't be read: matched by title alone
        return None
    return n if n > 0 else None


def long_length(it: dict) -> Optional[float]:
    """The length of a long-form upload's file: as kept with it, else read from the file once and kept."""
    n = float(it.get("end") or 0) - float(it.get("start") or 0)
    if n > 0:
        return n
    path = str(it.get("path") or "")
    n = _file_length(path) if path and os.path.isfile(path) else None
    if n:
        it["end"] = round(n, 2)
    return n


def long_candidates(it: dict, entries: list, taken: set) -> list:
    """The videos on YouTube Studio's Videos list that could be this Export VOD or Segments upload, best first (at
    most 3): its title, and its length when both are known (a different length is a different video). sure: most of
    the title's words, and the same length or none to compare."""
    length = long_length(it)
    handed = _handed(it, "youtube") or float(((it.get("posts") or {}).get("youtube") or {}).get("at") or 0)
    ours, title = _our_text(it, "youtube"), str(it.get("title") or "")
    out = []
    for e in entries:
        vid = str(e.get("id") or "")
        if not vid or key_of("youtube", vid) in taken:
            continue
        at = _num(e.get("at"))
        if at is not None and handed and at < handed - 86400:      # up before Clip Radar made it: not this one
            continue
        text = str(e.get("caption") or "")
        sim = max(similarity(ours, text), similarity(title, text) if title and title != ours else 0.0)
        if sim < MAYBE:
            continue
        dur = e.get("length") if isinstance(e.get("length"), (int, float)) else None
        if dur is not None and length and abs(dur - length) > max(LONG_SLACK, length * LONG_SLACK_SHARE):
            continue
        out.append({"video_id": vid, "caption": text[:200], "at": at, "length": dur, "sim": round(sim, 2),
                    "sure": sim >= SURE})
    out.sort(key=lambda c: (-c["sure"], -c["sim"], c["length"] is None))
    return out[:3]


def from_studio_videos(rows: list, items: Optional[list] = None, now: Optional[float] = None) -> dict:
    """What Find YT video links in YouTube Studio read (studio_links.read_list videos=True: the long-form Videos list,
    [{id, url, caption, at, length}]), put to use (6.8.0, Phase 3): each Export VOD and Segments upload waiting for
    its YouTube link gets it when one video matches its title and length; otherwise the closest are offered under
    "Which post is it?". Nothing else on the list is added: only the long-form videos Clip Radar made are tracked,
    as posts of kind vod or segment, never linked to a moment. Returns {"linked", "offered", "waiting"}."""
    now = now or time.time()
    items = ITEMS() if items is None else items
    entries = [r for r in rows if isinstance(r, dict) and r.get("id")]
    by_id = {r["id"]: r for r in entries}
    with _lock:
        for it in items:
            if it.get("result_kind") and (it.get("posts") or {}).get("youtube") is None and _handed(it, "youtube"):
                _set_link(it, "youtube", state="needed", how="", why="before_links", at=_handed(it, "youtube"))
        taken = _claimed(_load())
        waiting = [it for it in items if it.get("result_kind") in EXTERNAL
                   and ((it.get("posts") or {}).get("youtube") or {}).get("state") == "needed"]
    found = {id(it): long_candidates(it, entries, taken) for it in waiting}
    picked = choose(found)
    linked_n = offered = 0
    for it in waiting:
        c = picked.get(id(it))
        if c is not None and key_of("youtube", c["video_id"]) not in taken:
            row = by_id[c["video_id"]]
            _add(it, parse_url(f"https://www.youtube.com/watch?v={c['video_id']}"), "studio_list", c["at"])
            taken.add(key_of("youtube", c["video_id"]))
            with _lock:
                it["posts"]["youtube"].pop("candidates", None)
                if row.get("thumb"):
                    post = _load()["posts"].get(key_of("youtube", c["video_id"]))
                    if post is not None:
                        _cover_from(post, str(row["thumb"]))
            linked_n += 1
        else:
            with _lock:
                ln = it["posts"]["youtube"]
                if found[id(it)]:
                    ln["candidates"] = found[id(it)]
                    offered += 1
                else:
                    ln.pop("candidates", None)
    with _lock:
        _save()
    ON_CHANGE()
    _wake.set()
    _thumb_wake.set()
    outcome.log("views", "ok", site="youtube", via="studio_videos", linked=linked_n, offered=offered,
                waiting=len(waiting), read=len(entries))
    return {"linked": linked_n, "offered": offered, "waiting": len(waiting), "added": 0, "flagged": 0, "retired": 0}


def relink(key: str, url: str) -> str:
    """Results › Change link: the post is somewhere else (a link pasted wrong, or the clip posted again). Its readings
    start over under the new post; the clip it was made from stays. Returns the new key; raises ValueError."""
    p = resolve(url)
    with _lock:
        d = _load()
        old = d["posts"].get(key)
        if not old:
            raise ValueError("That post isn't tracked any more.")
        if not p:
            raise ValueError("That isn't a link to a TikTok post or a YouTube video.")
        if p["platform"] != old["platform"]:
            raise ValueError(f"That's a {SITE_NAME[p['platform']]} link; this post is on {SITE_NAME[old['platform']]}.")
        nk = key_of(p["platform"], p["id"])
        if nk == key:
            return key
        if p["platform"] == "youtube" and (old.get("clip") or {}).get("kind"):
            p["url"] = f"https://www.youtube.com/watch?v={p['id']}"
        d["posts"].pop(key)
        d["posts"][nk] = dict(old, video_id=p["id"], url=p["url"], how="pasted", snaps=[], missed=[], state="waiting",
                              next=0.0, tries=0, confirm=0, fail="", last=None, account="")
        for it in ITEMS():
            ln = (it.get("posts") or {}).get(p["platform"]) or {}
            if ln.get("key") == key:
                _set_link(it, p["platform"], key=nk, url=p["url"], how="pasted", state="found")
        _save()
        ledger.post_moved(key, nk)          # 6.7.0: the ledger follows (audit item 10)
        ledger.post_changed(nk, d["posts"][nk])
    ON_CHANGE()
    _wake.set()
    return nk


# ---------------------------------------------------------------- phase 2: finding a post by caption and time (§5.3)

# a clip finished by hand is looked for on its account's public profile this long after it was handed over
FIND_AFTER = (30 * 60, 3 * 3600, 12 * 3600, 24 * 3600, 48 * 3600)
FIND_WINDOW = (-10 * 60, 48 * 3600)     # TikTok: posts that went up from 10 min before the handoff to 48 h after
SURE = 0.8                              # this share of the caption's words found: a strong match
MAYBE = 0.3                             # below this, not offered at all
LENGTH_SLACK = 1.5                      # seconds a TikTok post's length may differ from the clip's
CLEAR = 0.5                             # 5.29.1: a best match this good, well ahead of the rest, is taken too
CLEAR_LEAD = 0.25                       # ... "well ahead": by this much
RETIRE_AFTER = 3 * 86400                # 5.29.1: opened in Studio this long ago, and nothing like it on the account
ITEMS: Callable[[], list] = lambda: []          # the Exports list (server.queue), set at start
ON_CHANGE: Callable[[], None] = lambda: None    # saves it (server.save_queue_soon)
_WORDS = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.UNICODE)


def words(text: str) -> list:
    return [w.lower() for w in _WORDS.findall(text or "")]


def similarity(ours: str, theirs: str) -> float:
    """The share of our caption's first 12 words (hashtags included, without the #) found in theirs."""
    want = words(ours)[:12]
    if not want:
        return 0.0
    have = set(words(theirs))
    return sum(1 for w in want if w in have) / len(want)


def _our_text(it: dict, platform: str) -> str:
    if platform == "youtube":
        t = (it.get("yt_text") or {}).get("title")
        if not t:
            try:
                import ytclips
                t = ytclips.texts(it)["title"]
            except Exception:
                t = ""
        return str(t or it.get("title") or "")
    try:
        import studio
        return studio.caption(it.get("title", ""), it.get("post", ""))
    except Exception:
        return f"{it.get('title', '')} {it.get('post', '')}"


def handle_for(platform: str) -> str:
    """The newest handle of the account with the most posts on platform ('' before any post's account is known)."""
    with _lock:
        d = _load()
        counts: dict = {}
        for p in d["posts"].values():
            if p.get("platform") == platform and p.get("account"):
                counts[p["account"]] = counts.get(p["account"], 0) + 1
        best = sorted(counts, key=lambda a: -counts[a])
        for a in best + [k for k, a in d["accounts"].items() if a.get("platform") == platform]:
            hs = (d["accounts"].get(a) or {}).get("handles") or []
            if hs:
                return hs[-1]
    return ""


def profile_url(platform: str, handle: str) -> str:
    return f"https://www.tiktok.com/@{handle}" if platform == "tiktok" else f"https://www.youtube.com/@{handle}/shorts"


def post_url(platform: str, handle: str, vid: str) -> str:
    return f"https://www.tiktok.com/@{handle}/video/{vid}" if platform == "tiktok" else f"https://www.youtube.com/shorts/{vid}"


def _waiting(platform: str, now: float) -> list:
    out = []
    for it in ITEMS():
        ln = (it.get("posts") or {}).get(platform) or {}
        n = int(ln.get("finds") or 0)
        if ln.get("state") == "needed" and n < len(FIND_AFTER) and now >= float(ln.get("at") or now) + FIND_AFTER[n]:
            out.append(it)
    return out


def _find_due(platform: str, now: float) -> bool:
    d = _load()
    return d.get("enabled", True) and bool(_waiting(platform, now))


def _orphan(post: dict) -> bool:
    """A post read from your account's list (Find links in Studio) that no clip has claimed yet (5.29.1)."""
    return post.get("how") == "studio_list" and not post.get("item")


def _claimed(d: dict) -> set:
    """Keys of the posts a clip already has: the ones a waiting clip can't be matched to. A post Find links in Studio
    added on its own is still free (5.29.1): it used to count as taken, so a clip whose post had been read that way
    before (an earlier Find links, its caption edited a little) was asked for its link for good."""
    return {k for k, p in d["posts"].items() if not _orphan(p)}


def choose(cands_by_item: dict) -> dict:
    """{item id: candidate} for the clips that can be linked without asking (5.29.1): one strong match, or a good
    one well ahead of the rest that no other clip waiting has as its own best."""
    best = {}
    for iid, cands in cands_by_item.items():
        if not cands:
            continue
        sure = [c for c in cands if c["sure"]]
        if len(sure) == 1:
            best[iid] = (sure[0], True)
        elif not sure:
            top = cands[0]
            lead = top["sim"] - (cands[1]["sim"] if len(cands) > 1 else 0.0)
            if top["sim"] >= CLEAR and lead >= CLEAR_LEAD:
                best[iid] = (top, False)
    taken: dict = {}
    for iid, cands in cands_by_item.items():          # every clip's own best, picked or not
        if cands:
            taken.setdefault(cands[0]["video_id"], []).append(iid)
    out = {}
    for iid, (c, sure) in best.items():
        if sure or len(taken.get(c["video_id"], [])) <= 1:
            out[iid] = c
    seen: dict = {}
    for iid, c in out.items():                       # never one post for two clips
        seen.setdefault(c["video_id"], []).append(iid)
    return {iid: c for iid, c in out.items() if len(seen[c["video_id"]]) == 1}


def candidates(it: dict, platform: str, entries: list, linked: set) -> list:
    """The posts on a profile listing that could be this clip's, best first (at most 3). sure: a strong match (most
    of the caption's words; on TikTok also its length and a time after the handoff). Pinned posts come first on
    TikTok, so posts are judged by their own time, never by their place in the list."""
    ln = (it.get("posts") or {}).get(platform) or {}
    at = float(ln.get("at") or 0)
    # 5.29.1: handed to Studio again later (opened once, posted days after): from the first time to the last
    last = max(at, _handed(it, platform))
    length = payoff.length(it)
    ours = _our_text(it, platform)
    title = str(it.get("title") or "")
    out = []
    for e in entries:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        vid = str(e["id"])
        if key_of(platform, vid) in linked:
            continue
        ts = _num(e.get("timestamp"))
        if ts is None and platform == "tiktok":
            ts = id_time(vid)          # 5.16.0: a flat profile listing often has no time; the id carries it
        if platform == "tiktok" and (ts is None or not at + FIND_WINDOW[0] <= ts <= last + FIND_WINDOW[1]):
            continue
        text = str(e.get("description") or e.get("title") or "")
        # 5.29.1: the caption sent, or the clip's own title (a caption rewritten in Studio often keeps the title)
        sim = max(similarity(ours, text), similarity(title, text) if title and title != ours else 0.0)
        if sim < MAYBE:
            continue
        dur = _num(e.get("duration"))
        # Studio's list (5.16.0) has no length: its caption and time are enough there, as it's your own posts
        fits = abs(dur - length) <= LENGTH_SLACK if dur is not None else bool(e.get("studio"))
        sure = sim >= SURE and (fits if platform == "tiktok" else True)
        out.append({"video_id": vid, "caption": text[:200], "at": ts, "length": dur, "sim": round(sim, 2), "sure": sure})
    out.sort(key=lambda c: (-c["sure"], -c["sim"]))
    return out[:3]


def find_links(platform: str, now: Optional[float] = None) -> str:
    """One look at the account's profile for the clips waiting for their post's link on platform: a single strong
    match is linked; otherwise up to three candidates are kept for you to pick ("Which post is it?"). Returns what
    happened, as tick() reports it: ok | no_account | a failure's kind."""
    now = now or time.time()
    waiting = _waiting(platform, now)
    if not waiting:
        return "ok"
    handle = handle_for(platform)
    if not handle:
        with _lock:
            for it in waiting:
                ln = it["posts"][platform]
                ln.update(finds=int(ln.get("finds") or 0) + 1, searched=round(now), why_find="no_account")
        ON_CHANGE()
        return "no_account"
    info, err = read("profile", profile_url(platform, handle))
    kind = "ok" if info is not None else classify(err)
    entries = list((info or {}).get("entries") or [])
    linked_n = 0
    with _lock:
        d = _load()
        linked = _claimed(d)
        found = {id(it): candidates(it, platform, entries, linked) for it in waiting} if kind == "ok" else {}
        picked = choose(found)
        for it in waiting:
            ln = it["posts"][platform]
            ln.update(finds=int(ln.get("finds") or 0) + (1 if kind == "ok" else 0), searched=round(now))
            if kind != "ok":
                continue
            cands = found[id(it)]
            c = picked.get(id(it))
            if c is not None and key_of(platform, c["video_id"]) not in linked:
                _add(it, parse_url(post_url(platform, handle, c["video_id"])), "matched", c["at"])
                linked.add(key_of(platform, c["video_id"]))
                ln = it["posts"][platform]
                ln.pop("candidates", None)
                linked_n += 1
            else:
                ln["candidates"] = cands
        _site_result(platform, kind, now)
        _save()
    ON_CHANGE()
    outcome.log("views", "ok" if kind == "ok" else "failed", site=platform, via="find", linked=linked_n,
                kind="" if kind == "ok" else kind)
    return kind


def pick(it: dict, platform: str, video_id: str) -> str:
    """"This one": a candidate you picked for the clip's post. Returns the key; raises ValueError."""
    ln = (it.get("posts") or {}).get(platform) or {}
    c = next((c for c in ln.get("candidates") or [] if c.get("video_id") == str(video_id)), None)
    if not c:
        raise ValueError("That post isn't one of the ones found. Paste its link instead.")
    handle = handle_for(platform)
    k = _add(it, parse_url(post_url(platform, handle or "_", c["video_id"])), "matched", c.get("at"))
    with _lock:
        it["posts"][platform].pop("candidates", None)
    return k
