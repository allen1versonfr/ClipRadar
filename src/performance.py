"""
How posted clips do (docs/plans/learning-from-views.md, phase 1): where each clip went on TikTok and YouTube Shorts,
and its public view, like and comment counts a few times in its first week.

  track(it, platform, url, how)   a posted clip: its post's link (or that the link is needed)
  link(it, platform, url)         a link you pasted (Exports › Links to the posts, or a campaign's field)
  dismiss(it, platform)           "I didn't post it": stop looking for that post
  tick(now)                       one round of the collector: at most one request per site (start() runs it every minute)
  views_for(it)                   what Exports shows for a queue item, per platform
  view()                          Settings › Views: on/off, the accounts, how many posts each
  forget(account) / stop(key)     forget an account (or everything), stop checking one post

Readings come from yt-dlp (the standalone yt-dlp.exe first: it has what TikTok's pages need), reading public pages
only: never signed in, no cookies. Each post is read after about 1 hour, 1 day, 3 days and 7 days, only while Clip
Radar runs; missed readings are caught up at start, within each one's window (MILESTONES). At most one request at a
time per site, at least GAP seconds apart and PER_HOUR an hour; a site that keeps refusing is left alone for a day.

Stored in performance.json in Clip Radar's data folder. Nothing leaves the PC except the requests that read those
public pages.
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
from typing import Callable, Optional

import outcome
import paths
import persist

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
PLATFORMS = ("tiktok", "youtube")
SITE_NAME = {"tiktok": "TikTok", "youtube": "YouTube"}
# (name, hours after posting it's taken, hours after posting it still counts): a reading outside every window is
# not taken, and a milestone whose window passed while Clip Radar was closed is "missed", never faked
MILESTONES = (("1h", 1, 6), ("1d", 24, 36), ("3d", 72, 108), ("7d", 168, 240))
GAP = 20.0                    # seconds between two requests to one site, at least
JITTER = 10.0                 # plus up to this much, so the requests don't tick like a clock
PER_HOUR = 60                 # requests an hour to one site, at most
BACKOFF = (15 * 60, 3600, 4 * 3600)     # after a refusal: try that post again in 15 min, then 1 h, then 4 h
PAUSE_AFTER = 3               # refusals in a row before a site is left alone ...
PAUSE = 24 * 3600             # ... for this long
CONFIRM_GAP = 6 * 3600        # a post that reads as gone or private is read again this much later before believing it
CONFIRM = {"gone": 3, "private": 2}     # readings that say so before it's believed (TikTok says "not available" on a bad day)
PUBLIC_WAIT = 7 * 86400       # a YouTube upload left private or unlisted: looked at daily for this long
BATCH = 3                     # TikTok: this many of one account's posts due at once are read from its profile in one go
TIMEOUT = 60
MAX_SNAPS = 8

_lock = threading.RLock()
_cache: dict = {}
_wake = threading.Event()
_state: dict = {"thread": None, "last": {}, "hour": {}, "gap": {}, "checked": 0.0}

# the request itself, swappable for tests: reader(kind, url) -> (info dict or None, error text). kind: post | profile
READER: Optional[Callable[[str, str], tuple]] = None
STOPPED = threading.Event()


def _path() -> str:
    return os.path.join(str(paths.DATA_DIR), "performance.json")


def _load() -> dict:
    if _cache.get("data") is not None:
        return _cache["data"]
    data = {"version": 1, "enabled": True, "accounts": {}, "posts": {}, "sites": {}, "imported": False}
    got = persist.read_json(_path(), None)
    if isinstance(got, dict):
        data.update({k: v for k, v in got.items() if k in data})
    for k in ("accounts", "posts", "sites"):
        if not isinstance(data.get(k), dict):
            data[k] = {}
    _cache["data"] = data
    return data


def _save():
    try:
        os.makedirs(os.path.dirname(_path()), exist_ok=True)
        persist.write_json(_path(), _load())
    except OSError:
        pass


def reset_cache():
    """Read performance.json again next time (tests that swap the data folder)."""
    with _lock:
        _cache.clear()
        _state.update(last={}, hour={}, gap={}, checked=0.0)


# ---------------------------------------------------------------- links

_TT = re.compile(r"^https?://(?:www\.|m\.)?tiktokv?\.com/(?:@([\w.-]*)/video|embed(?:/v2)?|share/video)/(\d{8,25})(?:[/?#]|$)", re.I)
_TT_SHORT = re.compile(r"^https?://(?:vm|vt)\.tiktok\.com/\w+/?(?:[?#].*)?$|^https?://(?:www\.)?tiktok\.com/t/\w+/?(?:[?#].*)?$", re.I)
_YT_ID = r"([\w-]{11})"
_YT = (re.compile(r"^https?://(?:www\.|m\.)?youtube\.com/shorts/" + _YT_ID + r"(?:[/?#]|$)", re.I),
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
    return {"streamer": str(it.get("streamer") or ""), "source": str(it.get("source_title") or ""),
            "key": str(it.get("learn_key") or ""), "title": str(it.get("title") or ""),
            "title_from": str(it.get("title_from") or ""),
            "length": round(float(it.get("end", 0)) - float(it.get("start", 0)), 2),
            "score": it.get("score"), "feat": dict(it.get("feat") or {}), "thumb": str(it.get("thumb") or "")}


def _set_link(it: dict, platform: str, **kw):
    posts = it.setdefault("posts", {})
    cur = dict(posts.get(platform) or {})
    cur.update({k: v for k, v in kw.items() if v is not None})
    cur.setdefault("at", time.time())
    posts[platform] = cur


def track(it: dict, platform: str, url: str = "", how: str = "", posted_at: Optional[float] = None) -> str:
    """A clip went (or may have gone) to platform. With its post's link: tracked from now on; without: the item says
    the link is needed, for you to paste. Returns the post's key, or ''. Never raises."""
    if platform not in PLATFORMS:
        return ""
    try:
        p = parse_url(url) if url else None
        if not p or p["platform"] != platform or not p.get("id"):
            with _lock:
                cur = (it.get("posts") or {}).get(platform) or {}
                if not cur.get("key") and cur.get("state") != "dismissed":
                    _set_link(it, platform, state="needed", how=how or "", why=how or "by_hand")
            return ""
        return _add(it, p, how or "pasted", posted_at)
    except Exception:
        return ""


def _add(it: dict, p: dict, how: str, posted_at: Optional[float]) -> str:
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
        else:
            post["url"] = p["url"] if p.get("handle") or not post.get("url") else post["url"]
            if post.get("state") == "stopped":
                post["state"] = "collecting" if post["snaps"] else "waiting"
        _set_link(it, p["platform"], key=k, url=p["url"], how=how, state="found")
        _save()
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
    """(info, error) for a post (kind "post") or a TikTok profile's newest 15 posts ("profile"). Public pages only:
    never cookies, never a sign-in."""
    if READER is not None:
        return READER(kind, url)
    exe = _ytdlp()
    if exe:
        cmd = [exe, "-J", "--skip-download", "--ignore-no-formats-error", "--no-warnings", "--ignore-config"]
        cmd += ["--flat-playlist", "--playlist-end", "15"] if kind == "profile" else ["--no-playlist"]
        try:
            pr = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL,
                                encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            return None, "timed out"
        except Exception as e:
            return None, str(e)
        if pr.stdout.strip().startswith("{"):
            try:
                return json.loads(pr.stdout), (pr.stderr or "").strip()
            except ValueError:
                pass
        return None, (pr.stderr or pr.stdout or "").strip() or f"yt-dlp exited with code {pr.returncode}"
    try:
        import yt_dlp
    except ImportError:
        return None, "yt-dlp isn't installed"
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "ignore_no_formats_error": True,
            "socket_timeout": 30}
    opts.update({"extract_flat": True, "playlistend": 15} if kind == "profile" else {"noplaylist": True})
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            return y.extract_info(url, download=False) or {}, ""
    except Exception as e:
        return None, str(e)


_KINDS = (
    ("private", re.compile(r"status code 1021[6]|status code 10222|private video|this video is private|permission to view "
                           r"this post|account is (?:likely )?(?:either )?private", re.I)),
    ("gone", re.compile(r"video not available|video unavailable|has been removed|no longer available|"
                        r"account (?:has been )?terminated|this video isn't available|does not exist", re.I)),
    ("limited", re.compile(r"\b429\b|too many requests|not a bot|ip address is blocked|requiring login|log ?in|sign in|"
                           r"universal data|challenge|\b403\b|forbidden|rate.?limit", re.I)),
    ("network", re.compile(r"timed out|timeout|name resolution|getaddrinfo|connection (?:refused|reset|aborted)|"
                           r"network is unreachable|no route to host|urlopen error|remote end closed", re.I)),
)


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
    for name, at, until in MILESTONES:
        if name in taken or name in post.get("missed", []):
            continue
        if now > t0 + until * 3600:
            post.setdefault("missed", []).append(name)
            continue
        return name, t0 + at * 3600, t0 + until * 3600
    return None


ACTIVE = ("waiting", "collecting", "unreadable", "public_wait", "confirming")


def _due(post: dict, now: float) -> Optional[tuple]:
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
    if now < float(st.get("paused_until") or 0):
        return False
    last = _state["last"].get(site, 0.0)
    gap = _state["gap"].get(site, GAP)
    hour = [t for t in _state["hour"].get(site, []) if now - t < 3600]
    _state["hour"][site] = hour
    return now - last >= gap and len(hour) < PER_HOUR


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
            st["paused_until"] = now + PAUSE
            st["limited_row"] = 0
    elif kind in ("ok", "private", "gone"):
        st["limited_row"] = 0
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
    post["last"] = dict(nums, t=round(now))
    post.update(state="collecting", tries=0, confirm=0, next=0.0, fail="")
    if _milestone(post, now) is None:
        post["state"] = "done"
    return True


def _failed(post: dict, kind: str, err: str, now: float):
    post.setdefault("fails", []).append({"t": round(now), "kind": kind})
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
                due[post["platform"]].append((m[1] if m[0] != "again" else float(post.get("next") or 0), k, m))
    for site in PLATFORMS:
        if not due[site]:
            continue
        with _lock:
            if not _site_ok(site, now):
                continue
            _spent(site, now)
            due[site].sort()
            k, m = due[site][0][1], due[site][0][2]
            post = d["posts"][k]
            batch = []
            if site == "tiktok":
                acct = post.get("account")
                handles = (d["accounts"].get(acct) or {}).get("handles") or []
                same = [x for x in due[site] if acct and d["posts"][x[1]].get("account") == acct and x[2][0] != "again"]
                if handles and len(same) >= BATCH:
                    batch = same
            url = f"https://www.tiktok.com/@{handles[-1]}" if batch else post["url"]
        info, err = read("profile" if batch else "post", url)
        with _lock:
            d = _load()
            if batch:
                got = {str(e.get("id")): e for e in (info or {}).get("entries") or [] if isinstance(e, dict)}
                n = 0
                for _, kk, mm in batch:
                    pp = d["posts"].get(kk)
                    if pp and pp["video_id"] in got and _record(pp, got[pp["video_id"]], mm, now, "profile"):
                        n += 1
                kind = "ok" if n else classify(err) if info is None else "unknown"
                if not n and kind in ("private", "gone"):
                    kind = "unknown"          # a profile that didn't list them says nothing about one post
                done.append((site, kind))
                outcome.log("views", "ok" if n else "failed", site=site, via="profile", posts=n, kind="" if n else kind)
            else:
                ok = info is not None and _record(post, info, m, now, "page")
                kind = "ok" if ok else (classify(err) if info is None else "unknown")
                if not ok:
                    _failed(post, kind, err, now)
                done.append((site, kind))
                outcome.log("views", "ok" if ok else "failed", site=site, kind="" if ok else kind)
            _site_result(site, kind, now)
            _state["checked"] = now
            _save()
    return done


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


def import_campaign_links(items: list):
    """Once (phase 1's first start): every Exports clip with a campaign's post link becomes a tracked post."""
    with _lock:
        d = _load()
        if d.get("imported"):
            return
        d["imported"] = True
        _save()
    for it in items:
        u = str(it.get("post_url") or "")
        p = parse_url(u) if u else None
        if p and p.get("id"):
            track(it, p["platform"], u, "campaign")


# ---------------------------------------------------------------- what the UI shows

def _post_view(k: str, post: dict, now: float) -> dict:
    last = post.get("snaps", [])[-1] if post.get("snaps") else None
    lastany = post.get("last") or last
    return {"key": k, "state": post.get("state", ""), "url": post.get("url", ""), "how": post.get("how", ""),
            "views": (lastany or {}).get("views"), "likes": (lastany or {}).get("likes"),
            "comments": (lastany or {}).get("comments"),
            "milestone": (last or {}).get("m", ""), "age_h": (last or {}).get("age_h"),
            "checked": (lastany or {}).get("t"), "next": next_check(post, now), "fail": post.get("fail", ""),
            "posted_at": post.get("posted_at")}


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
        return {"enabled": bool(d.get("enabled", True)), "accounts": accounts, "posts": len(d["posts"]),
                "unassigned": waiting, "checked": _state["checked"] or None, "paused": paused}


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
        if not account:
            d["accounts"], d["posts"] = {}, {}
        else:
            d["accounts"].pop(account, None)
            d["posts"] = {k: p for k, p in d["posts"].items() if p.get("account") != account}
        _save()
    return view()
