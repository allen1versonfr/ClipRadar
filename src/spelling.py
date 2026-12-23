"""
Spelling fixes for titles and post captions (4.30).

Titles from chat and from what was said come out of typing in a hurry and speech-to-text: "dont",
"im", a lone "i", "definately". fix() corrects the common ones and says what it changed. It only touches
words on its list, so slang, names, emotes and game words stay as they are; hashtags, @names and links
are never changed. The UI fetches the list (GET /api/spelling) and suggests the same fixes as you type,
and the app window's own spellcheck underlines anything else.

  fix("dont do that i think its teh best")  ->  ("don't do that I think its the best", [("dont", "don't"), ...])
"""

from __future__ import annotations

import hashlib
import os
import re
import time

# chat-style contractions without the apostrophe. Not "its", "ill", "id", "lets", "were", "well", "hell",
# "shell", "wed": those are words too, and guessing wrong is worse than leaving them
CONTRACTIONS = {
    "dont": "don't", "cant": "can't", "wont": "won't", "didnt": "didn't", "doesnt": "doesn't", "isnt": "isn't",
    "wasnt": "wasn't", "werent": "weren't", "arent": "aren't", "couldnt": "couldn't", "shouldnt": "shouldn't",
    "wouldnt": "wouldn't", "havent": "haven't", "hasnt": "hasn't", "hadnt": "hadn't", "mustnt": "mustn't",
    "im": "I'm", "ive": "I've", "youre": "you're", "youve": "you've", "youll": "you'll", "theyre": "they're",
    "theyve": "they've", "theyll": "they'll", "thats": "that's", "whats": "what's", "wheres": "where's",
    "theres": "there's", "heres": "here's", "hes": "he's", "shes": "she's", "whos": "who's", "yall": "y'all",
    "aint": "ain't", "weve": "we've", "wouldve": "would've", "couldve": "could've", "shouldve": "should've",
    "mightve": "might've", "howd": "how'd", "whyd": "why'd",
}

# common misspellings (one right spelling each)
MISSPELLINGS = {
    "teh": "the", "adn": "and", "taht": "that", "waht": "what", "becuase": "because", "beacuse": "because",
    "becasue": "because", "alot": "a lot", "recieve": "receive", "recieved": "received", "beleive": "believe",
    "belive": "believe", "definately": "definitely", "definatly": "definitely", "definetly": "definitely",
    "defintely": "definitely", "seperate": "separate", "occured": "occurred", "untill": "until", "wierd": "weird",
    "thier": "their", "freind": "friend", "freinds": "friends", "goverment": "government", "tommorow": "tomorrow",
    "tomorow": "tomorrow", "tommorrow": "tomorrow", "embarass": "embarrass", "embarassing": "embarrassing",
    "embarrasing": "embarrassing", "accomodate": "accommodate", "acheive": "achieve", "adress": "address",
    "agressive": "aggressive", "apparantly": "apparently", "arguement": "argument", "basicly": "basically",
    "begining": "beginning", "buisness": "business", "calender": "calendar", "cemetary": "cemetery",
    "collegue": "colleague", "comming": "coming", "commited": "committed", "completly": "completely",
    "concious": "conscious", "curiousity": "curiosity", "decieve": "deceive", "dissapear": "disappear",
    "dissapeared": "disappeared", "dissapoint": "disappoint", "dissapointed": "disappointed",
    "dissapointing": "disappointing", "enviroment": "environment", "existance": "existence",
    "familar": "familiar", "finaly": "finally", "foriegn": "foreign", "fourty": "forty", "futher": "further",
    "gaurd": "guard", "happend": "happened", "harrass": "harass", "hieght": "height", "immediatly": "immediately",
    "independant": "independent", "interupt": "interrupt", "knowlege": "knowledge", "libary": "library",
    "liscense": "license", "lisence": "license", "millenium": "millennium", "mischevious": "mischievous",
    "mispell": "misspell", "neccessary": "necessary", "necesary": "necessary", "noticable": "noticeable",
    "occassion": "occasion", "occurence": "occurrence", "ocurred": "occurred", "oppurtunity": "opportunity",
    "paralell": "parallel", "persistant": "persistent", "posession": "possession", "potatos": "potatoes",
    "prefered": "preferred", "presense": "presence", "probaly": "probably", "probly": "probably",
    "proffesional": "professional", "publically": "publicly", "realy": "really", "reccomend": "recommend",
    "recomend": "recommend", "refered": "referred", "relevent": "relevant", "religous": "religious",
    "remeber": "remember", "rember": "remember", "resistence": "resistance", "rythm": "rhythm", "sence": "sense",
    "sieze": "seize", "similiar": "similar", "sincerly": "sincerely", "speach": "speech", "stoped": "stopped",
    "succesful": "successful", "successfull": "successful", "suprise": "surprise", "suprised": "surprised",
    "surprize": "surprise", "tatoo": "tattoo", "tendancy": "tendency", "threshhold": "threshold",
    "tounge": "tongue", "truely": "truly", "unforseen": "unforeseen", "unfortunatly": "unfortunately",
    "usualy": "usually", "vaccum": "vacuum", "vehical": "vehicle", "wich": "which", "withold": "withhold",
    "writting": "writing", "acutally": "actually", "actualy": "actually", "absolutly": "absolutely",
    "aparently": "apparently", "beautifull": "beautiful", "beatiful": "beautiful", "befor": "before",
    "competion": "competition", "confortable": "comfortable", "dosent": "doesn't",
     "excercise": "exercise", "experiance": "experience", "explaination": "explanation",
    "favourit": "favourite", "favorit": "favorite", "gratefull": "grateful", "greatful": "grateful",
    "guarentee": "guarantee", "hopefuly": "hopefully", "imediately": "immediately", "incase": "in case",
    "infront": "in front", "insted": "instead", "intresting": "interesting", "interessting": "interesting",
    "jsut": "just", "knwo": "know", "lightening": "lightning", "loosing": "losing", "mabye": "maybe",
    "maybee": "maybe", "minuite": "minute", "nieghbor": "neighbor", "ofcourse": "of course", "oppinion": "opinion",
    "peice": "piece", "perfomance": "performance", "persue": "pursue", "posible": "possible", 
    "rediculous": "ridiculous", "ridicilous": "ridiculous", "rythym": "rhythm", "saftey": "safety",
    "shoudl": "should", "somthing": "something", "sombody": "somebody", "strenght": "strength",
    "thnaks": "thanks", "togehter": "together", "tought": "thought", "tripple": "triple",
    "unbeleivable": "unbelievable", "unbelivable": "unbelievable", "whereever": "wherever",
    "wiht": "with", "woudl": "would", "yeild": "yield", "youself": "yourself",
}

FIXES = {**MISSPELLINGS, **CONTRACTIONS}

_WORD = re.compile(r"(?<![\w#@/.'’:])([A-Za-z]+)(?![\w'’]|\.\w)")


def _cased(src: str, fix: str) -> str:
    """The fix in the word's own case: "Dont" -> "Don't", "DONT" -> "DON'T"; "I'm" keeps its capital."""
    if src.isupper() and len(src) > 1:
        return fix.upper()
    if src[0].isupper():
        return fix[0].upper() + fix[1:]
    return fix


def fix(text: str) -> tuple:
    """(text with the common spelling mistakes fixed, [(was, now)] in the order they appear)."""
    changes: list = []
    if not text:
        return text, changes

    def one(m):
        w = m.group(1)
        k = w.lower()
        if k == "i":
            if w == "i":
                changes.append((w, "I"))
                return "I"
            return w
        rep = FIXES.get(k)
        if not rep:
            return w
        new = _cased(w, rep)
        if new != w:
            changes.append((w, new))
        return new
    # links are left whole
    parts = re.split(r"(https?://\S+|www\.\S+)", text)
    out = "".join(p if i % 2 else _WORD.sub(one, p) for i, p in enumerate(parts))
    # "i'm", "i'll", "i've": the I (the rest of the word is fine)
    def cap_i(m):
        changes.append((m.group(0), "I" + m.group(0)[1:]))
        return "I" + m.group(0)[1:]
    out = re.sub(r"(?<![\w#@])i(?=['’][a-z])['’][a-z]+", cap_i, out)
    return out, changes


# ---- names (6.13.0)
#
# People you type about all the time aren't spelling mistakes: "yugi" isn't "yogi". Known here: the streamers below, your
# targets and every streamer in your history, and the names in Settings > Caption words > Words to recognise. None is
# ever offered as a different word; typed in lower case, one gets its capital. A streamer whose name is an ordinary
# word (summit, ninja) only counts when Windows doesn't know the word, so ordinary words are left as they are.

# streamers' names that aren't ordinary words
NAMES = ("Yugi", "Marlon", "Jdab", "Cinna", "Jason", "JasonTheWeen", "Kai", "KaiCenat", "Lacy", "StableRonaldo", "Fanum",
         "Agent00", "PlaqueBoyMax", "Jynxzi", "Caseoh", "Adin", "Duke", "Dennis", "Valkyrae", "Pokimane", "Emiru",
         "Extraemily", "Sodapoppin", "Hasanabi", "Asmongold", "Tarik", "Tfue", "Clix", "Kaysan", "Rakai", "Tylil",
         "Reggie", "Shroud", "Amouranth", "Maya", "Nmplol", "Fousey", "Arky", "Zoie", "Max", "Ludwig", "Mizkif",
         "Yourrage", "Bruce", "Myth", "Sketch", "Speed", "IShowSpeed")
_ORDINARY = {"lacy", "agent", "duke", "myth", "sketch", "speed", "max", "shroud", "clix"}       # words too: Windows decides
_NAME_WORD = re.compile(r"(?<![\w#@/.'’:])([A-Za-z]+)(?=['’]s\b|(?![\w'’]|\.\w))")
_names_at: list = [0.0, {}, ""]
NAMES_EVERY = 30.0       # seconds the list of names is kept before it's read again


def _short(name: str) -> str:
    """What people call them: yugi2x -> yugi, cinnalive -> cinna. '' when that's nothing new."""
    from streamers import stem
    s = re.match(r"[a-z]*", stem(name)).group(0)
    return s if len(s) >= 4 and s != name.lower() else ""


def names() -> dict:
    """{name in lower case: (as it's written, sure)}. sure: never an ordinary word, or you typed it with capitals."""
    import exports
    vocab = [w for v in exports.load().get("vocab") or [] for w in str(v).split() if w.isalpha() and len(w) >= 3]
    key = "|".join(vocab)
    if _names_at[1] and time.time() - _names_at[0] < NAMES_EVERY and _names_at[2] == key:
        return _names_at[1]
    out = {n.lower(): (n, n.lower() not in _ORDINARY) for n in NAMES if n.isalpha()}
    try:
        import streamers
        for n in streamers.known_names():
            for w in (n, _short(n)):
                if w.isascii() and w.isalpha() and len(w) >= 3:
                    out.setdefault(w.lower(), (w if w != w.lower() else w.capitalize(), False))
    except Exception:       # noqa: BLE001  the built-in names are enough to go on
        pass
    for w in vocab:
        if w != w.lower():
            out[w.lower()] = (w, True)
        else:
            out.setdefault(w, (w, False))           # typed without capitals: a word to leave alone
    _names_at[:] = [time.time(), out, key]
    return out


def check(text: str) -> dict:
    """POST /api/spelling/check (5.16.0): {word: fix} for text, from the list above and from Windows' own spell
    checker (winspell.py), which catches the typos the list doesn't have. The list wins where both have a word."""
    try:
        known = names()
    except Exception:       # noqa: BLE001
        known = {}
    try:
        import winspell
        found = winspell.fixes(text, {k: v[0] for k, v in known.items()}) if known else winspell.fixes(text)
    except Exception:
        found = {}
    out = {w.lower(): f for w, f in found.items() if w.lower() not in FIXES and w.lower() not in known}
    for m in _NAME_WORD.finditer(re.sub(r"https?://\S+|www\.\S+", " ", text or "")):
        w = m.group(1)
        name, sure = known.get(w.lower(), ("", False))
        if w.islower() and name[:1].isupper() and w not in FIXES and (sure or w in found):
            out[w] = name
    return out


def window_dictionary(storage: str) -> int:
    """The app window's own underlines: the names above, added to the custom dictionary the window (WebView2, which is
    Chromium) keeps in its profile, the one its "Add to dictionary" writes. Only Clip Radar's window reads it: Windows'
    dictionary isn't touched. Words already there stay. Called before the window opens, since it's read once, then.
    Returns how many words it added; a first start, with no profile yet, adds none until the next one."""
    folder = os.path.join(storage, "EBWebView", "Default")
    if not os.path.isdir(folder):
        return 0
    path = os.path.join(folder, "Custom Dictionary.txt")
    have: list = []
    try:
        with open(path, encoding="utf-8") as f:
            have = [ln for ln in f.read().split("\n") if ln and not ln.startswith("checksum_v1 = ")]
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return 0                    # unreadable: yours to keep, not ours to replace
    want = set()
    for low, (name, _sure) in names().items():
        if low not in _ORDINARY:
            for w in (low, low.capitalize(), name):
                want |= {w, w + "'s"}
    new = sorted(want - set(have))
    if not new:
        return 0
    body = "".join(w + "\n" for w in sorted(set(have) | want)).encode("utf-8")
    tmp = path + ".clipradar"
    with open(tmp, "wb") as f:
        f.write(body + b"checksum_v1 = " + hashlib.md5(body).hexdigest().encode("ascii"))
    os.replace(tmp, path)
    return len(new)


def view() -> dict:
    """GET /api/spelling: the fixes, for the UI's suggestions as you type."""
    return {"fixes": FIXES}
