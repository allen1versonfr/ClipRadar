"""
Spelling fixes for titles and post captions (src/spelling.py): the common mistakes and chat-style
contractions are fixed in the word's own case, nothing else changes (slang, names, emotes, hashtags,
@names, links), and titles from chat come out fixed. web/src/features/spelling/spelling.test.ts checks
the same cases against the UI's copy of the rules.

  python tests/test_spelling.py
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
if not os.environ.get("CLIPRADAR_DATA"):
    import tempfile as _tmp
    os.environ["CLIPRADAR_DATA"], os.environ["CLIPRADAR_WORK"] = _tmp.mkdtemp(prefix="vc_sp_"), _tmp.mkdtemp(prefix="vc_sp_")

import spelling  # noqa: E402
import titles  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


check("fixed in order, with what changed", spelling.fix("dont do that i think its teh best") ==
      ("don't do that I think its the best", [("dont", "don't"), ("i", "I"), ("teh", "the")]))
check("in the word's own case", spelling.fix("DONT STOP")[0] == "DON'T STOP" and spelling.fix("Dont")[0] == "Don't")
check("several on one line", spelling.fix("Im definately not wierd")[0] == "I'm definitely not weird")
check("i'm gets its capital", spelling.fix("i'm so done")[0] == "I'm so done")
check("one word can become two", spelling.fix("alot of fun")[0] == "a lot of fun")
same = "check #dont @im https://x.com/dont KEKW pog its ill well"
check("hashtags, @names, links, emotes and real words stay", spelling.fix(same) == (same, []), spelling.fix(same))
check("no word on the list fixes to itself", all(k != v.lower() for k, v in spelling.FIXES.items()))
check("every key is one plain lowercase word", all(k.isalpha() and k.islower() for k in spelling.FIXES))
check("titles from chat come out fixed", titles.polish("i cant believe he did that") == "I can't believe he did that",
      titles.polish("i cant believe he did that"))
check("the UI gets the same list", spelling.view() == {"fixes": spelling.FIXES})

# ---- 6.13.0: names
import winspell  # noqa: E402
import exports  # noqa: E402
import streamers  # noqa: E402

got = spelling.check("yugi and marlon with jdab, then cinna's turn")
check("names typed in lower case get their capital, never another word", got == {"yugi": "Yugi", "marlon": "Marlon", "jdab": "Jdab",
                                                                                "cinna": "Cinna"}, got)
got = spelling.check("Yugi KAI @marlon #cinna https://x.com/yugi max speed")
check("names already right, @names, #tags, links and ordinary words are left alone", got == {}, got)
real_fixes, real_known, real_load = winspell.fixes, streamers.known_names, exports.load
streamers.known_names = lambda: ["zubatron2x", "summit", "Blorpo"]
exports.load = lambda: {"vocab": ["McFly", "cinna", "glorp"]}
spelling._names_at[1] = {}
# what Windows marks and would offer, with the names it's given
winspell.fixes = lambda text, names=None: {w: (names or {}).get(w, o) for w, o in
                                           {"zubatron": "Zoetrope", "yugi": "yogi", "glorp": "glop", "yesteday": "yesterday"}.items() if w in text}
got = spelling.check("zubatron and yugi beat mcfly at summit yesteday glorp cinna")
check("streamers you follow by what people call them, and your own words, in your capitals", got.get("zubatron") == "Zubatron"
      and got.get("mcfly") == "McFly" and got.get("yugi") == "Yugi", got)
check("an ordinary word that's also a streamer stays as typed", "summit" not in got, got)
check("a word you listed without capitals is only left alone; a name listed that way still gets its capital",
      "glorp" not in got and got.get("cinna") == "Cinna", got)
check("real typos are still found", got.get("yesteday") == "yesterday", got)
winspell.fixes, streamers.known_names, exports.load = real_fixes, real_known, real_load
spelling._names_at[1] = {}
check("Windows' own names: its capital, not another word", winspell.pick("marlon", ["Marlon", "merlin"]) == "Marlon"
      and winspell.pick("asap", ["ASAP", "asp"]) == "" and winspell.pick("yesteday", ["yesterday"]) == "yesterday")

import hashlib  # noqa: E402
import tempfile  # noqa: E402
prof = tempfile.mkdtemp()
check("no window profile yet: nothing written", spelling.window_dictionary(prof) == 0 and os.listdir(prof) == [])
os.makedirs(os.path.join(prof, "EBWebView", "Default"))
f = os.path.join(prof, "EBWebView", "Default", "Custom Dictionary.txt")
open(f, "wb").write(b"mine\nchecksum_v1 = x")
n = spelling.window_dictionary(prof)
body, _, sums = open(f, "rb").read().partition(b"checksum_v1 = ")
words = body.decode().split("\n")
check("the window's dictionary gets the names, keeps yours, and its checksum is right", n > 50 and {"mine", "yugi", "Yugi", "Yugi's"} <= set(words)
      and hashlib.md5(body).hexdigest() == sums.decode(), words[:5])
check("written once", spelling.window_dictionary(prof) == 0)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
