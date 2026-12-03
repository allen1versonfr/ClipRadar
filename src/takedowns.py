"""
Learning from posts TikTok (or YouTube) took down or held back (5.28.0).

Results follows every post's views. When one goes ("gone": three readings in a row said it's not there) Results asks
whether the site took it down or you deleted it yourself; Find links in TikTok Studio also reads a post's status on
Studio's list ("Violation", "Not eligible for For You", …) and marks it without asking. What a post is marked as is kept
on the post itself (performance.json, post["takedown"]):

  {"verdict": "removed" | "restricted" | "mine", "why": a content check category or "", "how": "you" | "studio", "at"}

  removed      the site took it down (a violation, a strike)
  restricted   still up, but held back: not on the For You feed, or 18+ only
  mine         you deleted it yourself: it says nothing about the rules, and isn't learned from

From those posts, and the ones that stayed up, the content check (safety.py) learns two things:

  bumps   a kind of flag (Swearing, Drugs, …) found in LEARN_MIN or more of your taken-down posts, and in at least
          BUMP_SHARE of all your posts that had it, counts one step more serious from then on (Mild → Medium, …): a
          Medium flag can be what holds a clip back in hands-free mode and stops "Skip mild" from leaving it out.
          A post you said was taken down for that reason ("why") counts twice.
  words   a word or two-word phrase said, or written in the title or caption, in LEARN_MIN or more taken-down posts and
          in none (or very few) of the posts that stayed up becomes a flag of its own ("Like a post that was taken
          down", Medium). It needs KEPT_MIN posts that stayed up to compare with, so your name, your game or your
          catchphrase isn't learned as a reason. You can forget any of them (Settings › Content check).

It's words only, like the rest of the content check: what was on screen or the music can get a post taken down too,
and that can't be learned from here.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Optional

VERDICTS = ("removed", "restricted", "mine")
LEARN_MIN = 2           # taken-down posts a word or kind of flag must be in before it's learned
KEPT_MIN = 5            # posts that stayed up needed before words are learned (so your usual words aren't)
KEPT_AGE = 2 * 86400    # a post counts as having stayed up once it's been up this long without being taken down
BUMP_SHARE = 0.2        # of your posts that had a kind of flag, at least this share was taken down to bump it
WORD_SHARE = 0.75       # of your posts that said a word, at least this share was taken down to learn it
MOST_WORDS = 40
CACHE_FOR = 60.0

# ordinary words never learned, however often they come up
STOP = set("""
a about above after again against all also am an and any are aren as at be because been before being below between
both but by can cant could couldnt did didnt do does doesnt doing dont down during each few for from further get gets
got gonna gotta had hadnt has hasnt have havent having he her here hers herself him himself his how i if im in into is
isnt it its itself ive just let lets like literally me more most my myself no nor not now of off oh ok okay on once
only or other our ours ourselves out over own really right same say said see she should shouldnt so some such than
that thats the their theirs them themselves then there these they theyre thing things this those through to too
under until up us very wanna was wasnt way we well were werent what whats when where which while who whom why will
with wont would wouldnt yeah yes yo you youre your yours yourself yourselves go going know think want need make made
look come came one two three lol lmao bro dude guys chat man actually even still back time good bad
""".split())

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "data": None}


def reset():
    """Learn again next time (a verdict changed, or tests)."""
    with _lock:
        _cache.update(at=0.0, data=None)


# ---------------------------------------------------------------- Studio's status on a post

# What TikTok Studio's / YouTube Studio's list shows on a post that was taken down or held back. Read from the text of
# the post's row, so the exact words can move about; anything that says it broke the rules counts.
# The post's own caption is taken out first (performance.from_studio), so a clip called "Removed from the lobby" isn't
# read as removed.
REMOVED = re.compile(r"\bviolat(?:ion|ed|es|ing)\b|\bcommunity guidelines\b|\bremoved\b|\btaken down\b|"
                     r"\bcopyright (?:strike|claim)\b", re.I)
RESTRICTED = re.compile(r"\b(?:in|not )eligible for (?:the )?(?:for ?you|fyf|recommendation)|\bage[- ]restricted\b|"
                        r"\b18\+ only\b|\bcontent restricted\b|\blimited visibility\b|\brestricted from\b", re.I)


def status_of(text: str) -> str:
    """'removed' / 'restricted' for what a Studio row says about the post, '' when it says nothing of the kind."""
    t = text or ""
    if REMOVED.search(t):
        return "removed"
    if RESTRICTED.search(t):
        return "restricted"
    return ""


# ---------------------------------------------------------------- what a post said

def _norm_words(text: str) -> list:
    import safety
    out = []
    for t in re.findall(r"\S+", text or ""):
        n = safety.norm(t)
        out.append(n)
    return out


def phrases(text: str) -> set:
    """Its words and two-word phrases worth learning: not ordinary words, numbers or very short ones."""
    ws = _norm_words(text)
    one = {w for w in ws if len(w) >= 3 and w not in STOP and not w.isdigit()}
    two = set()
    for a, b in zip(ws, ws[1:]):
        if a and b and a not in STOP and b not in STOP and not (a.isdigit() and b.isdigit()) and len(a + b) >= 6:
            two.add(f"{a} {b}")
    return one | two


def text_of(post: dict) -> str:
    c = post.get("clip") or {}
    return " ".join(str(c.get(k) or "") for k in ("said", "title", "post", "screen"))


def _cats_of(post: dict) -> set:
    return {str(f[0]) for f in ((post.get("clip") or {}).get("flags") or []) if isinstance(f, (list, tuple)) and f}


# ---------------------------------------------------------------- learning

def _posts() -> list:
    try:
        import performance
        with performance._lock:
            return [dict(p) for p in performance._load()["posts"].values()]
    except Exception:
        return []


def learn(posts: list, now: Optional[float] = None, forget: Optional[list] = None) -> dict:
    """What the posts teach: {removed, kept, bumps: {cat: posts}, words: [{term, posts}], ready_words}."""
    import safety
    now = now or time.time()
    down = [p for p in posts if (p.get("takedown") or {}).get("verdict") in ("removed", "restricted")]
    kept = [p for p in posts if not p.get("takedown") and p.get("state") not in ("gone", "private", "stopped")
            and p.get("snaps") and now - float(p.get("posted_at") or now) >= KEPT_AGE]
    out = {"removed": len(down), "kept": len(kept), "bumps": {}, "words": [], "ready_words": len(kept) >= KEPT_MIN}
    if len(down) < LEARN_MIN:
        return out
    # kinds of flag
    for cat in safety.CATEGORIES:
        if cat in ("custom", "learned"):
            continue
        n = sum(max(1 if cat in _cats_of(p) else 0, 2 if (p.get("takedown") or {}).get("why") == cat else 0) for p in down)
        had = sum(1 for p in down if cat in _cats_of(p) or (p.get("takedown") or {}).get("why") == cat)
        k = sum(1 for p in kept if cat in _cats_of(p))
        if n >= LEARN_MIN and had and had / (had + k) >= BUMP_SHARE:
            out["bumps"][cat] = had
    # words
    if out["ready_words"]:
        gone_with: dict = {}
        for p in down:
            for ph in phrases(text_of(p)):
                gone_with[ph] = gone_with.get(ph, 0) + 1
        kept_with: dict = {}
        for p in kept:
            for ph in phrases(text_of(p)):
                if gone_with.get(ph, 0) >= LEARN_MIN:
                    kept_with[ph] = kept_with.get(ph, 0) + 1
        skip = {safety.norm(w) if " " not in w else " ".join(safety.norm(x) for x in w.split()) for w in forget or []}
        # every built-in flag, nothing learned (which would ask this again)
        cfg = dict(safety.DEFAULTS, categories={k: k != "learned" for k in safety.CATEGORIES}, sensitivity="all",
                   custom=[], learn_takedowns=False)
        found = []
        for ph, n in gone_with.items():
            if n < LEARN_MIN or ph in skip:
                continue
            k = kept_with.get(ph, 0)
            if n / (n + k) < WORD_SHARE:
                continue
            # already a flag of its own: nothing to learn
            if safety._scan_tokens(ph.split(), cfg):
                continue
            found.append({"term": ph, "posts": n, "kept": k})
        # a two-word phrase beats its words when it's as common; the words are dropped then
        pairs = {f["term"]: f for f in found if " " in f["term"]}
        drop = set()
        for f in pairs.values():
            for w in f["term"].split():
                one = next((x for x in found if x["term"] == w), None)
                if one and one["posts"] <= f["posts"]:
                    drop.add(w)
        found = [f for f in found if f["term"] not in drop]
        found.sort(key=lambda f: (-f["posts"], f["kept"], f["term"]))
        out["words"] = found[:MOST_WORDS]
    return out


def learned(forget: Optional[list] = None, now: Optional[float] = None) -> dict:
    """learn() over performance.json's posts, kept for CACHE_FOR seconds (the content check asks often)."""
    now_t = time.time()
    with _lock:
        if _cache["data"] is not None and now_t - _cache["at"] < CACHE_FOR and _cache.get("forget") == (forget or []):
            return _cache["data"]
    data = learn(_posts(), now, forget)
    with _lock:
        _cache.update(at=now_t, data=data, forget=list(forget or []))
    return data


def sig(data: dict) -> list:
    """What changes the content check's rules: the bumped kinds and the learned words."""
    return [sorted(data.get("bumps", {})), [w["term"] for w in data.get("words", [])]]
