"""
Titles and post captions that learn from how you change them (5.23.0).

Each clip you keep (Moments) or caption (Exports) is compared with what Clip Radar wrote for it:

  - which title you go with: a line said on stream, what viewers called their clip, chat's phrase, title B (with the
    streamer's name), another of Clip Radar's, or one you wrote yourself;
  - titles you always replace: a ready-made one ("Chat lost it at this") you changed every time it was given, and
    never kept, isn't given again;
  - how you write them: ALL CAPS or all lower case, no full stop or ! at the end, an emoji you always add;
  - what you take out of captions: the question for comments, "(streamer on Twitch)", the quote marks; or a caption
    that's just the title.

Once there are MIN_EDITS of your clips (that streamer's, or all of them together until that streamer has enough), new
titles and captions are written that way (apply()). Settings › Titles and captions says what it has learned, and
Forget clears it. Kept in titlelearn.json in the data folder; nothing leaves the PC.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import Counter
from typing import Optional

import paths
import persist

MAX_RECORDS = 400
MIN_EDITS = 5              # your clips needed before anything you do is copied
RECENT = 30                # how you write titles: from your last this many
SHARE = 0.6                # a habit: at least this share of them
DISLIKE = 2                # a ready-made title replaced this many times, never kept, isn't given again
ALL = "_all"

_lock = threading.RLock()
_cache: dict = {}
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F000-\U0001F2FF]️?")
_CREDIT = re.compile(r"\s*\([^()]{1,60} on (?:Twitch|YouTube|X)\)")
_TAGS = re.compile(r"(?:\s*#[\wÀ-￿]+)+\s*$")


def _file() -> str:
    return os.path.join(str(paths.DATA_DIR), "titlelearn.json")


def _load() -> dict:
    if "d" not in _cache:
        d = persist.read_json(_file(), {}) or {}
        _cache["d"] = {"enabled": d.get("enabled", True) is not False,
                       "records": [r for r in d.get("records") or [] if isinstance(r, dict)][-MAX_RECORDS:]}
    return _cache["d"]


def _save(d: dict) -> None:
    os.makedirs(str(paths.DATA_DIR), exist_ok=True)
    try:
        persist.write_json(_file(), d)
    except OSError:
        pass


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9_]", "", (name or "").lower())


def body_of(post: str) -> str:
    """A post caption without the hashtags at its end."""
    return _TAGS.sub("", (post or "").strip()).strip()


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip().strip('"“”').lower())


def casing(t: str) -> str:
    """upper, lower, or "" (as written: sentence or title case)."""
    letters = [c for c in t if c.isalpha()]
    if len(letters) < 4:
        return ""
    if all(c.isupper() for c in letters):
        return "upper"
    if all(c.islower() for c in letters):
        return "lower"
    return ""


def _end_emoji(t: str) -> str:
    m = _EMOJI.findall((t or "").strip()[-4:])
    return m[-1] if m else ""


def _kind(final: str, gen: dict) -> str:
    """Where the title you went with came from: said, viewer, chat, b, mood, yours."""
    t = _norm(final)
    src = gen.get("title_src") or {}
    for k in ("said", "viewer", "chat"):
        if src.get(k) and _norm(src[k]) == t:
            return k
    if gen.get("title_b_named") and _norm(gen.get("title_b", "")) == t:
        return "b"
    return "mood" if t in {_norm(x) for x in gen.get("titles") or []} else "yours"


def record(streamer: str, key: str, gen: dict, title: Optional[str] = None, post: Optional[str] = None) -> None:
    """A clip as you kept it (title and post caption) next to what was written for it. Called again for the same
    clip (key) when you change its caption later; only what's given is changed."""
    with _lock:
        d = _load()
        if not d["enabled"]:
            return
        recs = d["records"]
        r = next((x for x in recs if key and x.get("key") == key), None)
        if r is None:
            if not gen or not (gen.get("title_a") or gen.get("titles")):
                return                  # nothing was written for it: nothing to compare with
            shown = gen.get("shown_title") or gen.get("title") or gen.get("title_a") or ""
            r = {"key": key or f"t{time.time()}", "streamer": _key(streamer), "at": time.time(),
                 "gen": {"title": shown, "title_a": gen.get("title_a", ""), "title_b": gen.get("title_b", ""),
                         "title_b_named": bool(gen.get("title_b_named")), "titles": list(gen.get("titles") or [])[:10],
                         "title_src": {k: v for k, v in (gen.get("title_src") or {}).items() if k in ("said", "viewer", "chat")},
                         "description": gen.get("description", "")}}
            recs.append(r)
        if title is not None and title.strip():
            r["title"] = title.strip()[:200]
        if post is not None and post.strip():
            r["caption"] = body_of(post)[:2200]
        r["at"] = time.time()
        del recs[:-MAX_RECORDS]
        _cache.pop("style", None)
        _save(d)


def _records(streamer: str) -> list:
    recs = [r for r in _load()["records"] if r.get("title") or r.get("caption")]
    mine = [r for r in recs if r.get("streamer") == _key(streamer)] if streamer else []
    return mine if len(mine) >= MIN_EDITS else recs


def style(streamer: str = "") -> Optional[dict]:
    """What's been learned (None until there are MIN_EDITS of your clips):
    {"pick_b", "prefer", "dislike", "case", "strip_end", "emoji", "drop_question", "drop_credit", "drop_quotes",
     "caption_title", "caption_case", "edits"}."""
    with _lock:
        d = _load()
        if not d["enabled"]:
            return None
        ck = ("style", _key(streamer), len(d["records"]), d["records"][-1]["at"] if d["records"] else 0)
        if _cache.get("style", {}).get("k") == ck:
            return _cache["style"]["v"]
        recs = _records(streamer)
        out = _style(recs) if len(recs) >= MIN_EDITS else None
        _cache["style"] = {"k": ck, "v": out}
        return out


def _share(n: int, of: int, least: int = 3) -> bool:
    return of >= least and n >= SHARE * of


def _style(recs: list) -> dict:
    s: dict = {"edits": len(recs)}
    titled = [r for r in recs if r.get("title")]
    # which title you go with
    kinds = Counter(_kind(r["title"], r["gen"]) for r in titled)
    both = [r for r in titled if r["gen"].get("title_b_named") and _norm(r["gen"]["title_a"]) != _norm(r["gen"]["title_b"])]
    s["pick_b"] = _share(sum(1 for r in both if _kind(r["title"], r["gen"]) == "b"), len(both))
    offered = {k: sum(1 for r in titled if r["gen"]["title_src"].get(k)) for k in ("said", "viewer", "chat")}
    s["prefer"] = [k for k in ("viewer", "chat", "said") if _share(kinds[k], offered[k])]
    # ready-made titles you replace every time
    shown = Counter(_norm(r["gen"]["title"]) for r in titled)
    kept = Counter(_norm(r["gen"]["title"]) for r in titled if _norm(r["title"]) == _norm(r["gen"]["title"]))
    said = {_norm(v) for r in titled for v in r["gen"]["title_src"].values() if v}
    s["dislike"] = sorted(t for t, n in shown.items() if n >= DISLIKE and not kept[t] and t not in said)
    # how you write them (the last ones count: a habit can change)
    last = titled[-RECENT:]
    cases = Counter(casing(r["title"]) for r in last)
    s["case"] = next((c for c in ("upper", "lower") if _share(cases[c], len(last))), "")
    ended = [r for r in last if r["gen"]["title"].rstrip()[-1:] in ".!?"]
    s["strip_end"] = _share(sum(1 for r in ended if r["title"].rstrip()[-1:].isalnum()), len(ended))
    added = Counter(_end_emoji(r["title"]) for r in last if not _end_emoji(r["gen"]["title"]))
    added.pop("", None)
    top = added.most_common(1)
    s["emoji"] = top[0][0] if top and _share(top[0][1], len(last)) else ""
    # captions
    caps = [r for r in recs if r.get("caption")][-RECENT:]
    import titles as _t
    asks = {q.lower() for qs in _t.QUESTIONS.values() for q in qs}
    with_q = [r for r in caps if any(q in r["gen"]["description"].lower() for q in asks)]
    s["drop_question"] = _share(sum(1 for r in with_q if not any(q in r["caption"].lower() for q in asks)), len(with_q))
    with_c = [r for r in caps if _CREDIT.search(r["gen"]["description"])]
    s["drop_credit"] = _share(sum(1 for r in with_c if not _CREDIT.search(r["caption"])), len(with_c))
    with_qm = [r for r in caps if r["gen"]["description"].lstrip()[:1] in '"“']
    s["drop_quotes"] = _share(sum(1 for r in with_qm if r["caption"].lstrip()[:1] not in '"“'), len(with_qm))
    s["caption_title"] = _share(sum(1 for r in caps if r.get("title") and _norm(_EMOJI.sub("", r["caption"])) == _norm(_EMOJI.sub("", r["title"]))), len(caps))
    ccases = Counter(casing(r["caption"]) for r in caps)
    s["caption_case"] = next((c for c in ("upper", "lower") if _share(ccases[c], len(caps))), "")
    return s


def _write(t: str, case: str, strip_end: bool = False, emoji: str = "") -> str:
    t = (t or "").strip()
    if not t:
        return t
    if case == "upper":
        t = t.upper()
    elif case == "lower":
        t = t.lower()
    if strip_end:
        t = re.sub(r"[.!?]+$", "", t).rstrip()
    if emoji and not _end_emoji(t):
        t = f"{t} {emoji}"
    return t


def apply(info: dict, streamer: str = "", used: Optional[set] = None, st: Optional[dict] = None) -> dict:
    """titles.generate's answer, written the way you write yours. Unchanged until there's enough to go on."""
    st = st if st is not None else style(streamer)
    if not st or not info:
        return info
    used = used or set()
    out = dict(info)
    order = list(info.get("titles") or [])
    src = {"said": info.get("quote", ""), "viewer": info.get("viewer_title", ""), "chat": info.get("chat_title", "")}
    first = info.get("title", "")
    for k in st.get("prefer") or []:                       # the kind of title you go with, when there is one
        v = src.get(k)
        if v and any(_norm(v) == _norm(x) for x in order):
            first = next(x for x in order if _norm(x) == _norm(v))
            break
    else:
        if st.get("pick_b") and info.get("title_b_named"):
            first = info.get("title_b", first)
    bad = set(st.get("dislike") or [])
    if _norm(first) in bad:
        first = next((x for x in order if _norm(x) not in bad and x.lower() not in used), first)
    w = lambda t: _write(t, st.get("case", ""), st.get("strip_end", False), st.get("emoji", ""))   # noqa: E731
    out["title"] = w(first)
    out["title_a"], out["title_b"] = w(info.get("title_a", "")), w(info.get("title_b", ""))
    out["titles"] = [w(x) for x in [first] + [x for x in order if _norm(x) not in bad and x != first]][:8]
    d = info.get("description", "")
    if st.get("caption_title"):
        d = out["title"]
    else:
        import titles as _t
        if st.get("drop_question"):
            for q in sorted({q for qs in _t.QUESTIONS.values() for q in qs}, key=len, reverse=True):
                d = re.sub(r"\s*" + re.escape(q), "", d, flags=re.I)
        if st.get("drop_credit"):
            d = _CREDIT.sub("", d)
        if st.get("drop_quotes"):
            d = re.sub(r'^\s*["“](.+?)["”]', r"\1", d)
        d = _write(re.sub(r"\s{2,}", " ", d), st.get("caption_case", ""))
    out["description"] = d.strip()
    import titles as _t
    out["post"] = _t.compose(out["description"], info.get("hashtags") or [], "\n\n#" in (info.get("post") or ""))
    out["learned"] = True
    return out


def summary(streamer: str = "") -> dict:
    """What Settings › Titles and captions says it learned: {"enabled", "edits", "need", "learned": [sentences]}."""
    d = _load()
    n = sum(1 for r in d["records"] if r.get("title") or r.get("caption"))
    st = style(streamer) if d["enabled"] else None
    said = []
    if st:
        names = {"viewer": "what viewers called their clips", "chat": "chat's phrase", "said": "a line said on stream"}
        if st["prefer"]:
            said.append("You go with " + " or ".join(names[k] for k in st["prefer"]) + " when there is one: it's the title now.")
        elif st["pick_b"]:
            said.append("You pick title B (with the streamer's name): new clips start with it.")
        if st["dislike"]:
            said.append(f"{len(st['dislike'])} ready-made title{'s' if len(st['dislike']) != 1 else ''} you always replace "
                        f"{'aren' if len(st['dislike']) != 1 else 'isn'}'t given any more.")
        how = [x for x in ("in capitals" if st["case"] == "upper" else "in lower case" if st["case"] == "lower" else "",
                           "with no full stop or ! at the end" if st["strip_end"] else "",
                           f"ending in {st['emoji']}" if st["emoji"] else "") if x]
        if how:
            said.append("Titles are written " + ", ".join(how) + ", as you write them.")
        cap = [x for x in ("the question" if st["drop_question"] else "", "whose stream it is" if st["drop_credit"] else "",
                           "the quote marks" if st["drop_quotes"] else "") if x]
        if st["caption_title"]:
            said.append("Captions are the title, as you make them.")
        elif cap:
            said.append("Captions leave out " + ", ".join(cap) + ", as you do.")
    return {"enabled": d["enabled"], "edits": n, "need": max(0, MIN_EDITS - n), "learned": said}


def set_enabled(on: bool) -> dict:
    with _lock:
        d = _load()
        d["enabled"] = bool(on)
        _cache.pop("style", None)
        _save(d)
    return summary()


def forget() -> dict:
    with _lock:
        d = _load()
        d["records"] = []
        _cache.pop("style", None)
        _save(d)
    return summary()
