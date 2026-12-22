"""
Windows' own spell checker (5.16.0), for the Fix spelling suggestion under titles and captions.

spelling.py only knows a list of about 200 common mistakes, so its Fix spelling button rarely showed: a typo that
isn't on the list ("absolutley", "tommorrow's", "yesteday") was only underlined by the window. This asks the same
checker that draws those underlines (Windows 8 and later, ISpellChecker), through ctypes, so nothing new is bundled.

Only plain lower-case words of 4 letters or more are judged, and only a fix Windows is confident about is offered:
names (capitalised), emotes and shouting (all caps), slang Windows doesn't know and has nothing close for are left
alone, as are the words in KEEP. Never raises: anywhere it isn't available it finds nothing.
"""

from __future__ import annotations

import ctypes
import re
import sys
import queue
import threading
from ctypes import POINTER, byref, c_int, c_ulong, c_void_p, c_wchar_p
from typing import Optional

# chat and stream words Windows' dictionary doesn't have but that aren't mistakes
KEEP = {
    "lmao", "lmfao", "bruh", "pog", "poggers", "kekw", "omegalul", "copium", "hopium", "sadge", "pepega", "monka",
    "ratio", "rizz", "gyatt", "sus", "lowkey", "highkey", "finna", "tryna", "gonna", "wanna", "gotta", "kinda",
    "sorta", "yall", "dawg", "bussin", "deadass", "fr", "ong", "istg", "ngl", "tbh", "imo", "irl", "afk", "glhf",
    "clutch", "cracked", "goated", "nerf", "nerfed", "buff", "buffed", "noob", "noobs", "griefing", "speedrun",
    "streamer", "streamers", "twitch", "tiktok", "youtube", "shorts", "vod", "vods", "emote", "emotes", "clip",
    "clipped", "mukbang", "vlog", "vlogs", "oop", "oops", "yikes", "welp", "yeet", "yeah", "nah", "yup",
    "nope", "ayo", "ayy", "bro", "bruv", "sis", "fam", "lol", "lmaooo", "omg", "wtf", "smh", "idk", "ikr",
}
_WORD = re.compile(r"(?<![\w#@/.'’])([a-z]{4,})(?![\w'’]|\.\w)")
MAX_EDITS = 2                 # a suggestion further than this from the word isn't offered (a guess, not a fix)

_CLSID = "{7AB36653-1796-484B-BDFA-E74F1DB7C1DC}"     # SpellCheckerFactory
_IID_FACTORY = "{8E018A9D-2415-4677-BF08-794EA61F94BB}"  # ISpellCheckerFactory
_state: dict = {"checker": None, "tried": False, "thread": None}
_lock = threading.Lock()
_jobs: "queue.Queue" = queue.Queue()


class _GUID(ctypes.Structure):
    _fields_ = [("a", c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    g = _GUID()
    ctypes.oledll.ole32.CLSIDFromString(c_wchar_p(text), byref(g))
    return g


def _method(obj: c_void_p, index: int, *argtypes):
    """The index-th method of a COM object's vtable, as a function taking the object first."""
    vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(vtbl[index])


def _release(obj) -> None:
    if obj:
        try:
            vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
            ctypes.WINFUNCTYPE(c_ulong, c_void_p)(vtbl[2])(obj)
        except Exception:
            pass


def _checker(lang: str = "en-US") -> Optional[c_void_p]:
    """Windows' ISpellChecker for lang, made once; None where there's none (not Windows, or no English)."""
    if _state["tried"]:
        return _state["checker"]
    _state["tried"] = True
    if sys.platform != "win32":
        return None
    try:
        ctypes.oledll.ole32.CoInitializeEx(None, 0x2)          # this worker thread's own apartment
    except OSError:
        pass
    try:
        factory = c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(byref(_guid(_CLSID)), None, 1, byref(_guid(_IID_FACTORY)), byref(factory))
        ok = c_int(0)
        _method(factory, 4, c_wchar_p, POINTER(c_int))(factory, lang, byref(ok))          # IsSupported
        if not ok.value:
            _release(factory)
            return None
        checker = c_void_p()
        _method(factory, 5, c_wchar_p, POINTER(c_void_p))(factory, lang, byref(checker))  # CreateSpellChecker
        _release(factory)
        _state["checker"] = checker
        return checker
    except OSError:
        return None


def _co_free(p) -> None:
    ctypes.windll.ole32.CoTaskMemFree(p)


def _suggestions(checker: c_void_p, word: str, most: int = 3) -> list:
    enum = c_void_p()
    _method(checker, 5, c_wchar_p, POINTER(c_void_p))(checker, word, byref(enum))         # Suggest -> IEnumString
    out = []
    try:
        nxt = _method(enum, 3, c_ulong, POINTER(c_void_p), POINTER(c_ulong))           # IEnumString::Next
        for _ in range(most):
            s, got = c_void_p(), c_ulong(0)
            if nxt(enum, 1, byref(s), byref(got)) != 0 or not got.value:
                break
            out.append(ctypes.wstring_at(s.value))
            _co_free(s)
    except OSError:
        pass
    finally:
        _release(enum)
    return out


def _misspelled(checker: c_void_p, text: str) -> list:
    """[(start, length, replacement or '')] for each word Windows marks in text."""
    enum = c_void_p()
    _method(checker, 4, c_wchar_p, POINTER(c_void_p))(checker, text, byref(enum))         # Check -> IEnumSpellingError
    out = []
    try:
        nxt = _method(enum, 3, POINTER(c_void_p))                                     # IEnumSpellingError::Next
        for _ in range(200):
            err = c_void_p()
            if nxt(enum, byref(err)) != 0 or not err:
                break
            try:
                start, length, action = c_ulong(0), c_ulong(0), c_int(0)
                _method(err, 3, POINTER(c_ulong))(err, byref(start))                     # get_StartIndex
                _method(err, 4, POINTER(c_ulong))(err, byref(length))                    # get_Length
                _method(err, 5, POINTER(c_int))(err, byref(action))                      # get_CorrectiveAction
                rep = ""
                if action.value == 2:                                                    # CORRECTIVE_ACTION_REPLACE
                    p = c_void_p()
                    _method(err, 6, POINTER(c_void_p))(err, byref(p))                    # get_Replacement
                    if p.value:
                        rep = ctypes.wstring_at(p.value)
                        _co_free(p)
                out.append((start.value, length.value, rep if action.value == 2 else ("?" if action.value == 1 else "")))
            finally:
                _release(err)
    except OSError:
        pass
    finally:
        _release(enum)
    return out


def edits(a: str, b: str) -> int:
    """Letters added, taken out, changed or swapped to get from a to b (Damerau-Levenshtein, optimal string alignment)."""
    a, b = a.lower(), b.lower()
    d = [[i + j if not i * j else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


def pick(word: str, offered: list) -> str:
    """The fix to offer for word from Windows' suggestions: the first one close enough, '' when none is. 6.13.0: a
    name Windows knows ("marlon", offered as "Marlon") is that name without its capital, not another word; letters it
    only knows as capitals ("asap") are left as typed."""
    for s in offered:
        if s and s != word and s.lower() == word.lower():
            return "" if s.isupper() else s
    for s in offered:
        if s and s.lower() != word.lower() and " " not in s and edits(word, s) <= MAX_EDITS:
            return s
    return ""


def _work():
    while True:
        text, names, box, done = _jobs.get()
        try:
            box.append(_fixes(text, names))
        except Exception:
            box.append({})
        done.set()


def fixes(text: str, names: Optional[dict] = None, timeout: float = 5.0) -> dict:
    """{word: fix} for the misspelt words in text Windows has a close fix for (lower-case words of 4+ letters only).
    names ({"yugi": "Yugi"}): a marked word that's one of these gets the name, never a different word (6.13.0).
    Every call runs on one thread of its own: Windows' checker belongs to the thread that made it."""
    if not text or len(text) > 6000 or sys.platform != "win32":
        return {}
    with _lock:
        if not _state["thread"]:
            _state["thread"] = threading.Thread(target=_work, name="winspell", daemon=True)
            _state["thread"].start()
    box: list = []
    done = threading.Event()
    _jobs.put((text, names or {}, box, done))
    return box[0] if done.wait(timeout) and box else {}


def _fixes(text: str, names: dict) -> dict:
    checker = _checker()
    if not checker:
        return {}
    try:
        marked = _misspelled(checker, text)
    except OSError:
        return {}
    out: dict = {}
    for start, length, rep in marked:
        w = text[start:start + length]
        base = w[:-2] if w[-2:].lower() in ("'s", "’s") else w
        if base in names:
            out[base] = names[base]
            continue
        if w in out or w.lower() in KEEP or not _WORD.fullmatch(w):
            continue
        if start and text[start - 1] in "#@/":
            continue
        try:
            fix = pick(w, [rep] if rep and rep != "?" else _suggestions(checker, w))
        except OSError:
            fix = ""
        if fix:
            out[w] = fix
    return out
