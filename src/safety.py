"""
Content check for clips (the "TOS scanner").

Reads what a clip says (Whisper words), its title and its post caption, and
flags things that get TikTok videos removed, age-restricted or held back:
hate slurs, telling someone to hurt themselves, threats, sexual terms, drugs,
gambling, personal info (phone numbers, email and street addresses) and any
words you add yourself. 5.28.0: also what TikTok's Community Guidelines (Aug
2026) name that words can show: dangerous challenges, disordered eating, spam
and fake engagement, scams, hate groups' slogans; and what it learned from your
own posts that were taken down (takedowns.py).

It can also censor: flagged words are masked in captions and titles ("f***")
and muted or bleeped in the audio. A clip with serious flags is held back from
anything Clip Radar would do with it on its own (autopilot.gate).

5.28.0: it also reads the text on screen (screen.py: Windows' own text reader,
a frame every 2 seconds), and words written to get past a filter: fancy
fonts, letters from other alphabets that look the same, accents, hidden
characters and spaced-out letters ("k y s").

6.32.0: switched on, it looks at the picture too (visual.py: a real gun, smoking
or vaping, nudity).

It misses things, and can't recognise music, so treat it as a safety net, not a
guarantee.
"""

from __future__ import annotations

import codecs
import functools
import json
import re
import threading
import unicodedata
from typing import Optional

import paths
from safety_words import NOT_FLAGGED, PLATFORM, PLATFORM_TERMS, SAFE_PHRASES, STRONG, TERMS

CATEGORIES = {
    "slurs": {"label": "Hate slur", "severity": 3},
    "harassment": {"label": "Self-harm or harassment", "severity": 3},
    "personal": {"label": "Personal info", "severity": 3},
    "custom": {"label": "Your blocked word", "severity": 3},
    "violence": {"label": "Violence or threat", "severity": 2},
    "sexual": {"label": "Sexual", "severity": 2},
    "drugs": {"label": "Drugs", "severity": 2},
    "profanity": {"label": "Swearing", "severity": 1},
    "gambling": {"label": "Gambling", "severity": 1},
    # 5.28.0: from TikTok's Community Guidelines (Aug 2026)
    "extremism": {"label": "Hate group or extremism", "severity": 3},
    "dangerous": {"label": "Dangerous challenge or stunt", "severity": 2},
    "eating": {"label": "Disordered eating", "severity": 2},
    "scams": {"label": "Scam or money off TikTok", "severity": 2},
    "spam": {"label": "Spam or fake engagement", "severity": 1},
    # 5.28.0: words learned from your posts that were taken down (takedowns.py)
    "learned": {"label": "Like a post that was taken down", "severity": 2},
}
# what each one looks for, shown when you hover it in Settings › Content check
HINTS = {
    "slurs": "Slurs against a race, religion, sexuality or other group. TikTok takes these down, and repeats can ban the account.",
    "harassment": "Telling someone to hurt or kill themselves, talk of suicide or self-harm (\"unalive\" too), doxxing and swatting.",
    "personal": "Phone numbers, email and street addresses, card numbers: said out loud or written.",
    "custom": "The words you add below.",
    "violence": "Real threats, school shootings, terrorism, selling or making real guns. A game's guns and kills aren't flagged.",
    "sexual": "Sexual words, asking for pictures, OnlyFans. TikTok takes some down and keeps the rest off For You.",
    "drugs": "Drugs and pills by name and slang. TikTok removes promoting or selling them.",
    "profanity": "Swearing. TikTok rarely takes it down, but a lot of it can keep a clip off For You. YouTube is fine "
                 "with it said in the clip, but in a title it means limited or no ads, and so does swearing all through.",
    "gambling": "Casinos, betting sites, slots streams, skin gambling. TikTok treats these as regulated: removed or held back. "
                "YouTube age-restricts online and social casinos and gambling with game skins.",
    "extremism": "Hate groups' slogans and numbers (\"1488\", \"sieg heil\"). Talking about history isn't flagged.",
    "dangerous": "Challenges and stunts people copy and get hurt doing (blackout challenge, subway surfing). TikTok removes them.",
    "eating": "Promoting starving, purging or risky weight loss (pro-ana, thinspo, laxatives). TikTok removes it.",
    "scams": "Asking for money off TikTok (\"cashapp me\"), fake giveaways, free Robux or V-Bucks, get-rich-quick.",
    "spam": "Follow for follow, like for like, begging for gifts. TikTok keeps these off For You.",
    "learned": "Words that came up in your posts that were taken down and not in the ones that stayed up. "
               "See What it learned below.",
}
LEVELS = ["clean", "low", "medium", "high"]
CENSOR_MODES = ("off", "mask", "mute", "bleep")
# seconds muted on each side of a flagged word. Measured on 31 swears in real clips (6.59.0): with exact word times 0.08 let
# out as little as 0.12 and took less of the words beside it, and moving the edges to the quietest moment near did no better
PAD = 0.08

DEFAULTS = {
    "enabled": True,                                   # scan clips at all
    "categories": {k: True for k in CATEGORIES},       # what to look for
    "censor": "off",                                   # off | mask (captions only) | mute | bleep
    "mute_voice": True,                                # 6.59.0: Mute takes out only the voice (voicekeep), where it's installed
    "censor_categories": ["slurs", "harassment", "personal", "custom", "sexual", "profanity"],
    "hold": True,                                      # hold back clips with high-risk flags from going out on their own
    "custom": [],                                      # extra words or phrases
    # review workflow (3.3)
    "auto": True,                                      # check clips by themselves (else: Check now on each clip)
    "notify": "now",                                   # now: flags show in the list | later: collected in Flagged
    "sensitivity": "all",                              # all | skip_mild (no swearing/gambling) | serious
    "export_flagged": "ask",                           # rendering a clip with unreviewed flags: ask | block | allow
    "remember_dismissed": True,                        # a dismissed flag stays dismissed next time
    "auto_recheck": True,                              # re-check a clip after you edit or fix it
    "learn_takedowns": True,                           # 5.28.0: learn from posts that were taken down (takedowns.py)
    "unlearn": [],                                     # 5.28.0: learned words you said to forget
    "screen": True,                                    # 5.28.0: read the text on screen too (screen.py)
    "picture": False,                                  # 6.32.0: look at the picture too (visual.py; downloads its models)
}
SENSITIVITY = {"all": 1, "skip_mild": 2, "serious": 3}    # lowest severity that gets flagged
NOTIFY = ("now", "later")
EXPORT_FLAGGED = ("ask", "block", "allow")
CONFIG_FILE = paths.DATA_DIR / "safety.json"
_lock = threading.Lock()
_cfg_cache: list = [None]

LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
SUFFIX = r"(?:s|es|ed|er|ers|ing|in|y|z|ez)?"


# 5.37.0: a term as a flag carries it ("cunt~", without its ":2")
def _bare(term: str) -> str:
    return re.sub(r":[123]$", "", term)


_PLATFORM_TERMS = {_bare(k): v for k, v in PLATFORM_TERMS.items()}
_STRONG = {_bare(t) for t in STRONG}
# swearing "throughout" a clip (YouTube: limited ads): this many swear words, at least one every SWEAR_EVERY seconds
SWEAR_MANY = 5
SWEAR_EVERY = 10.0


def platform_effects(f: dict, swearing_throughout: bool = False) -> dict:
    """5.37.0: what TikTok's and YouTube's rules say happens to a post with this flag: {"tiktok": "removed" | "age" |
    "fyf", "youtube": "removed" | "age" | "no_ads" | "limited_ads", "note": why, when it's where the flag is}. A platform
    is left out when its rules don't name it. Clip Radar's reading of their rules, not their decision."""
    cat, term, source = f.get("cat"), f.get("term", ""), f.get("source")
    tiktok, youtube = _PLATFORM_TERMS.get(term, PLATFORM.get(cat, (None, None)))
    note = ""
    if cat == "profanity":
        # YouTube: swearing said in the video is fine; in a title (or caption) it costs ads, and so does swearing
        # all the way through
        if source in ("title", "post"):
            youtube = "no_ads" if term in _STRONG else "limited_ads"
            note = "stronger swearing in the title" if term in _STRONG else "swearing in the title"
            if source == "post":
                note = note.replace("title", "post caption")
        elif source == "speech" and swearing_throughout:
            youtube, note = "limited_ads", "swearing all through the clip"
    elif cat == "sexual" and source in ("title", "post") and youtube == "limited_ads":
        note = "sexual words in the title" if source == "title" else "sexual words in the post caption"
    out = {k: v for k, v in (("tiktok", tiktok), ("youtube", youtube)) if v}
    if note and youtube:
        out["note"] = note
    return out


# ---------------------------------------------------------------- config

def load_config() -> dict:
    with _lock:
        if _cfg_cache[0] is not None:
            return json.loads(json.dumps(_cfg_cache[0]))
        cfg = json.loads(json.dumps(DEFAULTS))
        try:
            saved = json.loads(CONFIG_FILE.read_text("utf-8"))
            cfg.update(_clean(saved))
        except Exception:
            pass
        _cfg_cache[0] = cfg
        return json.loads(json.dumps(cfg))


def save_config(new: dict) -> dict:
    cfg = load_config()
    cfg.update(_clean(new))
    with _lock:
        _cfg_cache[0] = cfg
        try:
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            import persist
            persist.write_json(str(CONFIG_FILE), cfg, indent=1)
        except OSError:
            pass
    _compiled.clear()
    return json.loads(json.dumps(cfg))


def _clean(d: dict) -> dict:
    out = {}
    if not isinstance(d, dict):
        return out
    if "enabled" in d:
        out["enabled"] = bool(d["enabled"])
    for k in ("hold", "auto", "remember_dismissed", "auto_recheck", "learn_takedowns", "screen", "picture", "mute_voice"):
        if k in d:
            out[k] = bool(d[k])
    if d.get("sensitivity") in SENSITIVITY:
        out["sensitivity"] = d["sensitivity"]
    if d.get("notify") in NOTIFY:
        out["notify"] = d["notify"]
    if d.get("export_flagged") in EXPORT_FLAGGED:
        out["export_flagged"] = d["export_flagged"]
    if d.get("censor") in CENSOR_MODES:
        out["censor"] = d["censor"]
    if isinstance(d.get("categories"), dict):
        out["categories"] = {k: bool(d["categories"].get(k, True)) for k in CATEGORIES}
    if isinstance(d.get("censor_categories"), list):
        out["censor_categories"] = [k for k in d["censor_categories"] if k in CATEGORIES]
    if "custom" in d:
        raw = d["custom"]
        items = raw if isinstance(raw, list) else re.split(r"[,\n]", str(raw))
        seen, words = set(), []
        for w in items:
            w = re.sub(r"\s+", " ", str(w)).strip()[:60]
            if w and w.lower() not in seen:
                seen.add(w.lower())
                words.append(w)
        out["custom"] = words[:300]
    if isinstance(d.get("unlearn"), list):
        out["unlearn"] = sorted({re.sub(r"\s+", " ", str(w)).strip().lower()[:60] for w in d["unlearn"] if str(w).strip()})[:500]
    return out


def taught(cfg: Optional[dict] = None) -> dict:
    """What your taken-down posts taught (takedowns.learned), or nothing when that's switched off."""
    cfg = cfg or load_config()
    if not cfg.get("learn_takedowns", True):
        return {"removed": 0, "kept": 0, "bumps": {}, "words": [], "ready_words": False}
    try:
        import takedowns
        return takedowns.learned(cfg.get("unlearn") or [])
    except Exception:
        return {"removed": 0, "kept": 0, "bumps": {}, "words": [], "ready_words": False}


# ---------------------------------------------------------------- matching

# 5.28.0: letters from other alphabets that look like Latin ones ("fuсk" with a Cyrillic с), read as those
LOOKALIKE = str.maketrans({
    "а": "a", "в": "b", "е": "e", "ё": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t",
    "у": "y", "х": "x", "і": "i", "ї": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ɡ": "g", "ո": "n", "ս": "u",
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u",
    "χ": "x", "ω": "w", "ł": "l", "ø": "o", "đ": "d", "ß": "ss", "æ": "ae", "œ": "oe", "ı": "i",
})


@functools.lru_cache(maxsize=65536)
def norm(token: str) -> str:
    """Lowercase, undo leetspeak, drop everything but letters and digits. 5.28.0: fancy fonts (𝐟𝐮𝐜𝐤, Ⓕ, full-width)
    are plain letters, accents are dropped (fûck), lookalike letters from other alphabets are Latin ones, and hidden
    characters (zero-width spaces) are gone."""
    t = unicodedata.normalize("NFKD", token)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = re.sub(r"!+(?=\W*$)", "", t)            # 6.59.0: "shit!" is shouted, not "shiti"; "sh!t" still reads as an i
    t = t.lower().translate(LOOKALIKE).translate(LEET)
    return re.sub(r"[^0-9a-zÀ-ɏ]", "", t)


def _token_regex(spec: str) -> str:
    stem, mode = spec, ""
    if spec.endswith("~") or spec.endswith("*"):
        stem, mode = spec[:-1], spec[-1]
    body = "".join(re.escape(ch) + "+" for ch in norm(stem))
    if mode == "~":
        body += SUFFIX
    elif mode == "*":
        body += "[0-9a-zÀ-ɏ]*"
    if spec.startswith("*"):
        body = "[0-9a-zÀ-ɏ]*" + body
    return "^" + body + "$"


_compiled: dict = {}


def _terms(cfg: dict) -> list:
    """[(category, severity, [token regexes], term)] for the enabled categories."""
    lw = [w["term"] for w in taught(cfg)["words"]] if (cfg.get("categories") or {}).get("learned", True) else []
    key = json.dumps([cfg.get("categories"), cfg.get("custom"), lw], sort_keys=True)
    got = _compiled.get(key)            # one read: another thread may clear it between a check and a read
    if got is not None:
        return got
    out = []
    lists = dict(TERMS)
    lists["slurs"] = [codecs.decode(t, "rot13") for t in lists.pop("slurs_rot13")]
    lists["custom"] = [w for w in cfg.get("custom", []) if norm(w.split()[0] if w.split() else "")]
    lists["learned"] = lw
    cats = cfg.get("categories") or {}
    for cat, terms in lists.items():
        if cat not in CATEGORIES or not cats.get(cat, True):
            continue
        for term in terms:
            sev = CATEGORIES[cat]["severity"]
            m = re.match(r"^(.*):([123])$", term)
            if m and cat not in ("custom", "learned"):
                term, sev = m.group(1), int(m.group(2))
            toks = [t for t in term.split() if norm(t.rstrip("~*"))]
            if not toks:
                continue
            out.append((cat, sev, [re.compile(_token_regex(t)) for t in toks], term))
    _compiled.clear()
    _compiled[key] = out
    return out


_by_first: dict = {}


def _first_index(terms: list) -> dict:
    """5.28.0: {first letter: [(order, category, severity, regexes, term)]}: a term can only match where a word starts
    with its first letter, so each word is tried against those terms only (it was every term, at every word)."""
    got = _by_first.get(id(terms))
    if got is not None and got[0] is terms:
        return got[1]
    idx: dict = {}
    for n, (cat, sev, regs, term) in enumerate(terms):
        first = "" if term.startswith("*") else norm(term.split()[0].rstrip("~*"))[:1]      # "": tried at every word
        idx.setdefault(first, []).append((n, cat, sev, regs, term))
    _by_first.clear()
    _by_first[id(terms)] = (terms, idx)
    return idx


def mask(word: str) -> str:
    """'fucking!' -> 'f******!'. 5.45.0: by what each character reads as (norm), so a word spelled in circled or other
    fancy letters (ⓕⓤⓒⓚ, which aren't word characters) is masked too: it came back as it was."""
    letters = [i for i, ch in enumerate(word) if ch.isalnum() or (not ch.isascii() and norm(ch))]
    if not letters:
        return word
    keep = letters[0]
    return "".join(ch if i <= keep or i not in letters else "*" for i, ch in enumerate(word))


PERSONAL = [
    ("phone number", re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")),
    ("email address", re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", re.I)),
    ("email address", re.compile(r"\b[\w.]+ at (?:gmail|yahoo|hotmail|outlook|icloud|proton(?:mail)?) dot com\b", re.I)),
    ("street address", re.compile(r"(?<![\w$£€,.])\d{1,5} (?:[a-z]+ ){1,3}(?:street|st|avenue|ave|road|rd|drive|dr|lane|ln|"
                                  r"boulevard|blvd|court|ct|way|place|pl|terrace|circle)\b", re.I)),
    ("card number", re.compile(r"(?<!\d)(?:\d{4}[\s-]?){3}\d{4}(?!\d)")),
    # said one digit at a time: ten or eleven digits in a row
    ("phone number", re.compile(r"(?<!\d)(?<!\d )(?:\d[\s.-]?){9,10}\d(?!\d)(?! \d)")),
]


_safe_compiled: list = []


def _safe_spans(normed: list) -> set:
    """Indexes of words inside a phrase that makes them harmless (SAFE_PHRASES: "suicide squad")."""
    if not _safe_compiled:
        for ph in SAFE_PHRASES:
            _safe_compiled.append([re.compile(_token_regex(t)) for t in ph.split() if norm(t.rstrip("~*"))])
    out = set()
    for regs in _safe_compiled:
        n = len(regs)
        for i in range(len(normed) - n + 1):
            if all(regs[k].match(normed[i + k]) for k in range(n)):
                out.update(range(i, i + n))
    return out


# a swear word written with stars ("f***", "sh*t", "f**king"): Whisper writes some that way, and the
# sound still has the word in it
MASKED = re.compile(r"^\W*[a-z]{1,3}\*+[a-z]{0,6}\W*$", re.I)
# numbers said one digit at a time ("five five five, one two three...") read as digits for the phone check
DIGIT_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
               "seven": "7", "eight": "8", "nine": "9"}


def _digits(tokens: list) -> list:
    """Spoken digits as digits; "oh" too, between digits ("five oh five")."""
    out = [DIGIT_WORDS.get(norm(t), t) for t in tokens]
    for i, t in enumerate(tokens):
        if norm(t) == "oh" and 0 < i < len(out) - 1 and out[i - 1].isdigit() and out[i + 1].isdigit():
            out[i] = "0"
    return out


def _scan_tokens(tokens: list, cfg: dict, speech: bool = False) -> list:
    """tokens: [str]. Returns [(category, severity, first index, last index, term)]. speech: what was
    said (words written with stars count there; in a title they're a fix already made)."""
    normed = [norm(t) for t in tokens]
    safe = _safe_spans(normed)
    found = []
    idx = _first_index(_terms(cfg))
    for i, w in enumerate(normed):
        for order, cat, sev, regs, term in (*idx.get(w[:1], ()), *idx.get("", ())) if w else ():
            n = len(regs)
            if i + n <= len(normed) and all(regs[k].match(normed[i + k]) for k in range(n)):
                if n == 1 and normed[i] in NOT_FLAGGED:
                    continue                     # "spicy" isn't a slur
                if cat not in ("custom", "learned") and all(k in safe for k in range(i, i + n)):
                    continue                     # "suicide squad", "terrorists win"
                found.append((order, i, (cat, sev, i, i + n - 1, term)))
    hits = [h for _, _, h in sorted(found, key=lambda x: (x[0], x[1]))]      # in the order every term was tried before
    # 6.59.0: a swear joined on with a hyphen ("big-ass", "piece-of-shit")
    for i, t in enumerate(tokens):
        if "-" in t and i not in safe and not any(h[2] <= i <= h[3] for h in hits):
            parts = [p for p in (norm(x) for x in t.split("-")) if p and p not in NOT_FLAGGED]
            hit = next(((cat, sev, i, i, term) for cat, sev, regs, term in _terms(cfg)
                        if cat == "profanity" and len(regs) == 1 and any(regs[0].match(p) for p in parts)), None)
            if hit:
                hits.append(hit)
    # 5.28.0: spelled out a letter at a time ("k y s", "f u c k"): three or more one-letter words in a row, read as one
    taken_ = {k for h in hits for k in range(h[2], h[3] + 1)}
    i = 0
    while i < len(normed):
        j = i
        while j < len(normed) and len(normed[j]) == 1:
            j += 1
        if j - i >= 3 and not any(k in taken_ for k in range(i, j)):
            joined = "".join(normed[i:j])
            for cat, sev, regs, term in _terms(cfg):
                if len(regs) == 1 and regs[0].match(joined):
                    hits.append((cat, sev, i, j - 1, term))
                    break
        i = max(j, i + 1)
    if speech and (cfg.get("categories") or {}).get("profanity", True):
        for i, t in enumerate(tokens):
            if MASKED.match(t) and not any(h[2] <= i <= h[3] for h in hits):
                hits.append(("profanity", 1, i, i, "swear word"))
    # personal info: regexes over the joined text, mapped back to tokens
    if (cfg.get("categories") or {}).get("personal", True):
        text, spans = "", []
        for t in _digits(tokens):
            if text:
                text += " "
            spans.append((len(text), len(text) + len(t)))
            text += t
        for label, rx in PERSONAL:
            for m in rx.finditer(text):
                idx = [k for k, (a, b) in enumerate(spans) if a < m.end() and b > m.start()]
                if idx:
                    hits.append(("personal", 3, idx[0], idx[-1], label))
    # longest, most severe match wins when they overlap
    hits.sort(key=lambda h: (-h[1], -(h[3] - h[2]), h[2]))
    taken, out = set(), []
    for h in hits:
        rng = set(range(h[2], h[3] + 1))
        if rng & taken:
            continue
        taken |= rng
        out.append(h)
    return sorted(out, key=lambda h: h[2])


# on screen, a number is only a phone or card number written like one: a game's scoreboard has strings of digits too
WRITTEN_NUMBER = re.compile(r"\d[-.)(]\s?\d|\(\d{3}\)|\+\d")
# 5.39.0: a date or a time on screen (a screenshot's file name, a clock) is not a phone number
DATE_OR_TIME = re.compile(r"\b(?:19|20)\d\d[-./]\d{1,2}[-./]\d{1,2}\b|\b\d{1,2}[-./]\d{1,2}[-./](?:19|20)?\d\d\b|\b\d{1,2}:\d\d")

# 5.39.0: what's flagged from the screen. Swearing written on screen was flagged and couldn't be muted (only speech
# can be): it was nearly always viewers in the stream's chat overlay, or captions of what the streamer says (flagged
# already, as speech, where it can be muted). TikTok and YouTube don't act on a written swear word in a stream's
# picture, so it isn't flagged from the screen at all.
SCREEN_NOT = {"profanity"}
# a chat overlay's line ("name: message", or a name alone above its message): only the most serious kinds are flagged
# from it (hate, self-harm, personal info: TikTok removes those wherever they show)
CHAT_LINE = re.compile(r"^(?:\S{1,3}\s)?\W{0,3}[\w.\-*]{2,26}\s?:(?:\s|$)")     # badges read as a letter or two
CAPTION_NEAR = 6.0      # seconds around a line in which what's said counts as the same words (captions lag a little)


def _spoken_line(line: dict, words: list) -> bool:
    """A line on screen that is what's being said around then: captions (the streamer's, or burned into a YouTube
    video) or text read out loud. Its words are flagged as speech already, where they can be muted."""
    toks = [t for t in (norm(x) for x in re.findall(r"\S+", str(line.get("text") or ""))) if len(t) >= 2]
    if not toks or not words:
        return False
    s, e = float(line.get("start") or 0) - CAPTION_NEAR, float(line.get("end") or 0) + CAPTION_NEAR
    said = {norm(str(w.get("word") or "")) for w in words if s <= float(w.get("start") or 0) <= e}
    said.discard("")
    hits = sum(1 for t in toks if t in said)
    return hits >= max(1, round(len(toks) * 0.6))


LINK = re.compile(r"^(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.[a-z]{2,6}(?:[/?#:]\S*)?$", re.I)
LINK_SKIP = {"http", "https", "www"}


def _parts(text: str) -> list:
    """The words of written text. 5.41.0: a link is split into its words ("onlyfans.com/bob" is onlyfans, com, bob),
    so the site's name is checked like any other word; as one word it read "onlyfanscombob" and matched nothing."""
    out = []
    for t in re.findall(r"\S+", text):
        bare = t.strip("()[]<>\"'.,!?")
        if LINK.match(bare) and not re.fullmatch(r"[\d.]+", bare):
            out += [w for w in re.findall(r"[^\W_]+", bare) if w.lower() not in LINK_SKIP]
        else:
            out.append(t)
    return out


# 6.32.0: what visual.py sees -> (category, what the flag says, how serious)
PICTURE = {"gun": ("violence", "a real gun", 2), "smoke": ("drugs", "smoking or vaping", 2), "nude": ("sexual", "nudity", 3)}


def scan(words: list, title: str = "", post: str = "", cfg: Optional[dict] = None, screen: Optional[list] = None,
         visual: Optional[list] = None) -> dict:
    """words: [{start, end, word}] (any time base). screen: [{start, end, text}] the text on screen (screen.py), in the
    same time base. visual: [{start, end, kind}] what the picture shows (visual.py), too. Returns {level, flags,
    enabled}."""
    cfg = cfg or load_config()
    if not cfg.get("enabled", True):
        return {"level": "clean", "flags": [], "enabled": False}
    flags = []
    toks = [w["word"] for w in words]
    for cat, sev, a, b, term in _scan_tokens(toks, cfg, speech=True):
        said = " ".join(toks[a:b + 1])
        flags.append({"cat": cat, "label": CATEGORIES[cat]["label"], "severity": sev, "source": "speech",
                      "text": said if cat in ("personal", "custom") else " ".join(mask(t) for t in toks[a:b + 1]),
                      "start": words[a]["start"], "end": words[b]["end"], "first": a, "last": b, "term": term})
    # 5.28.0: the text on screen, each line once, with when it shows
    if cfg.get("screen", True):
        # a frame showing a chat overlay (a "name:" line first seen in it): its other new lines are chat messages
        # wrapped onto a second line
        chat_at = {round(float(x.get("start") or 0), 1) for x in screen or [] if CHAT_LINE.match(str(x.get("text") or ""))}
        for line in screen or []:
            if _spoken_line(line, words):
                continue
            chat = round(float(line.get("start") or 0), 1) in chat_at
            parts = _parts(str(line.get("text") or ""))
            for cat, sev, a, b, term in _scan_tokens(parts, cfg):
                if cat in SCREEN_NOT or (chat and CATEGORIES.get(cat, {}).get("severity", 0) < 3):
                    continue
                if cat == "personal" and term in ("phone number", "card number") and (
                        not WRITTEN_NUMBER.search(line["text"]) or DATE_OR_TIME.search(line["text"])):
                    continue
                flags.append({"cat": cat, "label": CATEGORIES[cat]["label"], "severity": sev, "source": "screen",
                              "text": " ".join(parts[a:b + 1]) if cat in ("personal", "custom")
                              else " ".join(mask(t) for t in parts[a:b + 1]),
                              "start": float(line.get("start") or 0), "end": float(line.get("end") or 0), "term": term})
    if cfg.get("picture", False):
        for x in visual or []:
            cat, says, sev = PICTURE.get(x.get("kind"), ("", "", 0))
            if cat and cfg.get("categories", {}).get(cat, True):
                flags.append({"cat": cat, "label": CATEGORIES[cat]["label"], "severity": sev, "source": "picture",
                              "text": says, "start": float(x.get("start") or 0), "end": float(x.get("end") or 0),
                              "term": f"picture {x['kind']}"})
    for source, text in (("title", title or ""), ("post", post or "")):
        parts = _parts(text)
        for cat, sev, a, b, term in _scan_tokens(parts, cfg):
            flags.append({"cat": cat, "label": CATEGORIES[cat]["label"], "severity": sev, "source": source,
                          "text": " ".join(parts[a:b + 1]) if cat in ("personal", "custom")
                          else " ".join(mask(t) for t in parts[a:b + 1]), "term": term})
    # 5.28.0: a kind of flag your taken-down posts had counts a step more serious
    bumps = taught(cfg)["bumps"]
    for f in flags:
        if f["cat"] in bumps and f["severity"] < 3:
            f["severity"] += 1
            f["learned"] = bumps[f["cat"]]
        elif f["cat"] == "learned":
            f["learned"] = next((w["posts"] for w in taught(cfg)["words"] if w["term"] == f["term"]), 0)
    # 5.37.0: what TikTok and YouTube would do with each. Stronger swearing in a title or caption costs a post its
    # YouTube ads, so it counts as medium; swearing all through a clip costs some
    swears = [f for f in flags if f["cat"] == "profanity" and f["source"] == "speech"]
    span = (words[-1]["end"] - words[0]["start"]) if words else 0.0
    throughout = len(swears) >= SWEAR_MANY and len(swears) * SWEAR_EVERY >= span
    for f in flags:
        f["platforms"] = platform_effects(f, throughout)
        if f["cat"] == "profanity" and f["source"] in ("title", "post") and f["term"] in _STRONG and f["severity"] < 2:
            f["severity"] = 2
    floor = SENSITIVITY.get(cfg.get("sensitivity", "all"), 1)
    flags = [f for f in flags if f["severity"] >= floor]
    level = LEVELS[max([f["severity"] for f in flags], default=0)]
    return {"level": level, "flags": flags, "enabled": True}


def rules_sig(cfg: Optional[dict] = None) -> str:
    """Changes whenever what counts as a flag changes (categories, your words, sensitivity, the word
    lists themselves), so earlier decisions about flags are looked at again. 5.28.0: not what was learned from posts
    that were taken down, nor reading the screen: those bring new flags of their own (open), and marking one post
    taken down mustn't bring back every flag you dismissed on every clip."""
    import hashlib
    cfg = cfg or load_config()
    key = json.dumps([cfg.get("categories"), sorted(w.lower() for w in cfg.get("custom", [])),
                      cfg.get("sensitivity", "all"), TERMS, sorted(NOT_FLAGGED), SAFE_PHRASES, MASKED.pattern,
                      sorted(STRONG)], sort_keys=True)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def censored(words: list, result: dict, cfg: Optional[dict] = None) -> tuple:
    """(words with flagged ones masked, [(start, end)] spans to mute or bleep, mode)."""
    cfg = cfg or load_config()
    mode = cfg.get("censor", "off")
    if mode == "off" or not result.get("flags"):
        return list(words), [], "off"
    cats = set(cfg.get("censor_categories") or [])
    out = [dict(w) for w in words]
    spans = []
    for f in result["flags"]:
        if f["source"] != "speech" or f["cat"] not in cats:
            continue
        for k in range(f["first"], f["last"] + 1):
            if k < len(out):
                out[k]["word"] = mask(out[k]["word"])
        spans.append((max(0.0, f["start"] - PAD), f["end"] + PAD))
    return out, (spans if mode in ("mute", "bleep") else []), mode


def voiced(spans: list, cfg: Optional[dict] = None) -> list:
    """[(start, end, mode)] with "mute" as "voice" (only the voice goes, the game and music play on) when Settings › Content
    check says so and the voice splitter is here."""
    import voicekeep
    cfg = cfg or load_config()
    if not cfg.get("mute_voice", True) or not any(m == "mute" for _, _, m in spans) or not voicekeep.available():
        return spans
    return [(a, b, "voice" if m == "mute" else m) for a, b, m in spans]


def mask_text(text: str, cfg: Optional[dict] = None) -> str:
    """Mask flagged words in a title or post caption (when censoring is on)."""
    cfg = cfg or load_config()
    if not text or cfg.get("censor", "off") == "off" or not cfg.get("enabled", True):
        return text
    cats = set(cfg.get("censor_categories") or [])
    parts = re.split(r"(\s+)", text)
    toks = [(i, p) for i, p in enumerate(parts) if p and not p.isspace()]
    for cat, sev, a, b, term in _scan_tokens([p for _, p in toks], cfg):
        if cat in cats and cat != "personal":
            for k in range(a, b + 1):
                i = toks[k][0]
                parts[i] = mask(parts[i])
    return "".join(parts)


def public_config() -> dict:
    cfg = load_config()
    t = taught(cfg)
    cfg["category_info"] = [{"key": k, **v, "hint": HINTS.get(k, ""), "learned": t["bumps"].get(k, 0)}
                            for k, v in CATEGORIES.items()]
    # 5.28.0: Settings › Content check › What it learned from taken-down posts
    cfg["taught"] = {"removed": t["removed"], "kept": t["kept"], "ready_words": t["ready_words"],
                     "words": t["words"], "bumps": [{"key": k, "label": CATEGORIES[k]["label"], "posts": n}
                                                    for k, n in t["bumps"].items() if k in CATEGORIES]}
    cfg["rules"] = rules_sig(cfg)
    import voicekeep
    cfg["voice_available"] = voicekeep.available()
    try:
        import screen
        cfg["screen_available"] = screen.available()
    except Exception:
        cfg["screen_available"] = False
    try:
        import visual
        cfg["picture_state"] = visual.state()
    except Exception:
        cfg["picture_state"] = {"ready": False, "downloading": False, "part": 0.0, "error": "", "mb": 0}
    return cfg
