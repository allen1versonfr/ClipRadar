"""
7TV emotes in a clip's title (6.26.0): written :KEKW:, drawn as a picture among the words, like an emoji.

  names(title), plain(title)      the emotes a title has, and the title for places a picture can't go (posts, file names)
  search(q, ...)                  what Moments › 7TV shows: the channel's own emotes first, then 7TV's most used
  pictures(title, ...)            {name: (PNG on this PC, width, height)} for the preview and the render

Which :KEKW: (thousands share the name): the one you picked, else the channel's own, else 7TV's most used of exactly that name.
That choice is kept, so a clip renders with the picture its preview had. An animated emote shows as a still picture.
Pictures are downloaded once and kept. Without a connection, or for a name 7TV doesn't have, the title says the name.
A title without :colons: does nothing here.
"""

from __future__ import annotations

import json
import os
import re
import struct
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import emotes
import persist

CDN = (emotes._BASE + "/7tvcdn") if emotes._BASE else "https://cdn.7tv.app"
MARK = re.compile(r"(?<![A-Za-z0-9]):(?=[^:\s]*[A-Za-z])([A-Za-z0-9_\-()&'!.]{2,40}):(?![A-Za-z0-9])")   # draw.ts keeps the same
MOST = 6                    # pictures in one title; any more are written as their names
SHOWN = 60                  # found emotes shown at once
BIGGEST = 3_000_000         # bytes: no emote is anywhere near this
AGAIN = 60.0                # seconds before something that couldn't be reached is asked for again
_ID = re.compile(r"[0-9A-Za-z]{20,30}")
NOT_FOR_POSTS = (1 << 16) | (1 << 24)      # 7TV's own marks: sexual content, not allowed on Twitch
_GQL = ("query($q:String!,$n:Int){emotes(query:$q,page:1,limit:$n,filter:{exact_match:%s,case_sensitive:%s},"
        "sort:{value:\"popularity\",order:DESCENDING}){items{id name flags animated listed}}}")
_lock = threading.RLock()
_missed: dict = {}          # what couldn't be found or reached -> when
_getting: dict = {}


def names(title: str) -> list:
    """The emotes written in a title, in order, each once."""
    return list(dict.fromkeys(MARK.findall(title or "")))


def plain(title: str) -> str:
    """The title in words only: an emote as its name, without the colons."""
    return MARK.sub(lambda m: m.group(1), title or "") if ":" in (title or "") else (title or "")


def _file() -> str:
    return os.path.join(emotes._dir(), "titles.json")


def _picks() -> dict:
    d = persist.read_json(_file(), {})
    return {k: v for k, v in d.items() if isinstance(v, str) and _ID.fullmatch(v)} if isinstance(d, dict) else {}


def _keep(key: str, eid: str) -> None:
    with _lock:
        d = _picks()
        if d.get(key) != eid:
            d[key] = eid
            try:
                persist.write_json(_file(), d)
            except OSError:
                pass


def pick(name: str, eid: str) -> None:
    """You chose this one for that name: every :name: not rendered yet is it from now on."""
    if not MARK.fullmatch(f":{name}:") or not _ID.fullmatch(eid or ""):
        raise ValueError("That emote can't be used in a title.")
    _keep(f"*|{name}", eid)


def _late(key: str) -> bool:
    return time.time() - _missed.get(key, 0) < AGAIN


def _post(q: str, n: int, exact: bool) -> list:
    b = "true" if exact else "false"
    body = json.dumps({"query": _GQL % (b, b), "variables": {"q": q, "n": n}}).encode()
    d = emotes._get(emotes.API["7tv"] + "/v3/gql", 8.0, body, {"Content-Type": "application/json"})
    rows = ((d.get("data") or {}).get("emotes") or {}).get("items") or []
    return [_row(e, "7tv") for e in rows if isinstance(e, dict) and e.get("listed", True) and _ok(e)]


def _ok(e: dict) -> bool:
    return bool(MARK.fullmatch(f":{e.get('name')}:") and _ID.fullmatch(str(e.get("id") or "")) and not int(e.get("flags") or 0) & NOT_FOR_POSTS)


def _row(e: dict, where: str) -> dict:
    return {"name": e["name"], "id": e["id"], "from": where, "animated": bool(e.get("animated"))}


# One cold channel fetch per streamer, even when several previews and the picker open together.
_channel_locks = [threading.Lock() for _ in range(32)]
_searches: OrderedDict = OrderedDict()
_search_locks = [threading.Lock() for _ in range(32)]


def channel_rows(d: dict) -> list:
    """Shared with chat loading so opening the title picker doesn't fetch the same set again."""
    rows = []
    for e in (d.get("emote_set") or {}).get("emotes") or []:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not isinstance(e.get("data") or {}, dict):
            continue
        entry = dict(e.get("data") or {}, id=e.get("id"), name=e.get("name"))
        if _ok(entry):
            rows.append(_row(entry, "channel"))
    return rows


def channel(twitch_id: str = "", login: str = "") -> list:
    with _channel_locks[hash(login.lower() or twitch_id) % len(_channel_locks)]:
        return _channel(twitch_id, login)


def _channel(twitch_id: str = "", login: str = "") -> list:
    """The channel's own 7TV emotes, looked up at most once a day. [] without any, or when they can't be reached."""
    twitch_id = re.sub(r"\D", "", str(twitch_id or "")) or (emotes.user_id(login) if login and not _late("id " + login) else "")
    if not twitch_id:
        if login:
            _missed.setdefault("id " + login, time.time())
        return []
    key = f"7tv_{twitch_id}"
    with emotes._lock:
        had = emotes._cached(key) or {}
    if had and time.time() - had.get("t", 0) < emotes.MAX_AGE or _late(key):
        return had.get("rows", [])
    try:
        d = emotes._get(f"{emotes.API['7tv']}/v3/users/twitch/{twitch_id}")
        rows = channel_rows(d)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            _missed[key] = time.time()
            return had.get("rows", [])
        rows = []                                  # the channel doesn't use 7TV
    except Exception:       # noqa: BLE001  offline, or 7TV is down
        _missed[key] = time.time()
        return had.get("rows", [])
    with emotes._lock:
        emotes._store(key, {"t": time.time(), "rows": rows})
    return rows


def _popular(q: str) -> list:
    # Only successful public searches are reusable. Channel aliases stay local to the project.
    with _search_locks[hash(q) % len(_search_locks)]:
        with _lock:
            hit = _searches.get(q)
            if hit and time.monotonic() - hit[0] < 300:
                return hit[1]
        rows = _post(q, SHOWN, False)
        with _lock:
            _searches[q] = (time.monotonic(), rows)
            _searches.move_to_end(q)
            if len(_searches) > 96:
                _searches.popitem(last=False)
        return rows


def search(q: str, twitch_id: str = "", login: str = "") -> dict:
    """{"items": [{"name", "id", "from": "channel" or "7tv", "animated"}], "error"}."""
    q = (q or "").strip().strip(":")[:40]
    with ThreadPoolExecutor(max_workers=1) as pool:
        public = pool.submit(_popular, q)
        own = [r for r in channel(twitch_id, login) if q.lower() in r["name"].lower()]
    own.sort(key=lambda r: (not r["name"].lower().startswith(q.lower()), len(r["name"]) if q else 0))
    error, more = "", []
    try:
        more = public.result()
    except Exception:       # noqa: BLE001
        error = "Couldn't reach 7TV. Check your internet connection, then try again."
    have = {r["id"] for r in own[:SHOWN]}
    return {"items": own[:SHOWN] + [r for r in more if r["id"] not in have][:SHOWN], "error": error}


def find(name: str, twitch_id: str = "", login: str = "") -> str:
    """The id of the emote a title means by :name:, '' when there's none (or no way to ask)."""
    who = (login or str(twitch_id or "")).lower()
    d = _picks()
    got = d.get(f"*|{name}") or d.get(f"{who}|{name}")
    if got:
        return got
    key = f"find {who}|{name}"
    if _late(key):
        return ""
    got = next((r["id"] for r in channel(twitch_id, login) if r["name"] == name), "")
    if not got:
        try:
            got = next((r["id"] for r in _post(name, 10, True) if r["name"] == name), "")
        except Exception:       # noqa: BLE001
            got = ""
    if got:
        _keep(f"{who}|{name}", got)
    else:
        _missed[key] = time.time()
    return got


def _size(path: str) -> Optional[tuple]:
    """A PNG's width and height, None when it isn't one."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return (w, h) if 0 < w <= 2048 and 0 < h <= 2048 else None


def picture(eid: str) -> str:
    """This emote's picture as a PNG on this PC (downloaded the first time), '' when it can't be had."""
    if not _ID.fullmatch(eid or ""):
        return ""
    folder = os.path.join(emotes._dir(), "pictures")
    path = os.path.join(folder, eid + ".png")
    if _size(path):
        return path
    with _lock:
        lk = _getting.setdefault(eid, threading.Lock())
    with lk:
        if _size(path):
            return path
        if _late("pic " + eid):
            return ""
        # an animated emote's still picture has a name of its own
        for f in ("4x.png", "4x_static.png"):
            try:
                url = f"{CDN}/emote/{eid}/{f}"
                req = urllib.request.Request(url, headers=emotes.UA)
                with urllib.request.urlopen(req, timeout=8, context=emotes._ctx() if url.startswith("https") else None) as r:
                    data = r.read(BIGGEST + 1)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    continue
                break
            except Exception:       # noqa: BLE001
                break
            if len(data) > BIGGEST:
                break
            tmp = f"{path}.{os.getpid()}.part"
            try:
                os.makedirs(folder, exist_ok=True)
                with open(tmp, "wb") as out:
                    out.write(data)
                if _size(tmp):
                    os.replace(tmp, path)
                    return path
                os.remove(tmp)
            except OSError:
                pass
            break
        _missed["pic " + eid] = time.time()
        return ""


def pictures(title: str, twitch_id: str = "", login: str = "") -> dict:
    """{name: (path, width, height)} for the emotes in a title that have a picture. Never raises."""
    out: dict = {}
    wanted = names(title)[:MOST] if ":" in (title or "") else []

    def load(n: str) -> None:
        try:
            path = picture(find(n, twitch_id, login))
            size = _size(path) if path else None
            if size:
                out[n] = (path, *size)
        except Exception as e:       # noqa: BLE001  a title without its picture is still a title
            print(f"  7TV emote {n} skipped: {str(e)[:120]}", flush=True)

    if len(wanted) <= 1:
        for n in wanted:
            load(n)
        return out
    # Independent CDN requests, bounded even for a full title. Preserve insertion order.
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(load, wanted))
    return {n: out[n] for n in wanted if n in out}


def of_project(pr: dict) -> tuple:
    """(Twitch id, name) of a project's streamer, for its channel's emotes."""
    import engine
    who = re.sub(r"[^\w]", "", str(pr.get("streamer") or "").lstrip("@"))
    try:
        meta = engine._meta(pr["workdir"]) if pr.get("workdir") else {}
    except Exception:       # noqa: BLE001
        meta = {}
    return str(meta.get("streamer_id") or ""), who
