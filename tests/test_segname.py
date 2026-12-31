"""
What Suggest segments calls each part (5.25.0): what the streamer is doing in it ("Pokimane plays League of Legends",
"Pokimane talks about ordering lunch", "Pokimane reacts to a video about aliens"), and no two parts the same.

  python tests/test_segname.py
"""

from __future__ import annotations

import os
import random
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import segfind  # noqa: E402
import segname  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


rng = random.Random(7)
FILL = "so like it was really just you know i mean that this and the okay".split()


def said(a, b, sentences, words):
    """words from a to b, a word every 0.4 s: one of the sentences now and then, filler between"""
    t = a
    while t < b - 0.4:
        if rng.random() < 0.25:
            for w in rng.choice(sentences).split():
                words.append({"start": round(t, 2), "end": round(t + 0.3, 2), "word": w})
                t += 0.4
        else:
            words.append({"start": round(t, 2), "end": round(t + 0.3, 2), "word": rng.choice(FILL)})
            t += 0.4


LUNCH = ["should we be ordering lunch", "ordering lunch from the thai place", "I'm hungry, ordering lunch now",
         "what are you guys ordering lunch wise", "the delivery guy is late"]
LEAGUE = ["go gank top lane", "the jungler took baron", "my adc is feeding", "league is so tilting",
          "back to league", "we lost mid lane again", "league ranked is rough"]
REACT = ["let's watch this video", "pause it, pause it", "this video is insane", "the aliens in this video",
         "aliens landed in nevada", "wait rewind that", "the aliens again"]
TIKTOK = ["next tiktok", "this tiktok is so funny", "my fyp is cursed", "next one", "scroll down", "tiktok brain"]

# ---- one part each
check("a Twitch category that's a game: plays it",
      segname.describe([], 1800, "League of Legends", False, Counter(), 4, segfind._STOP, "Pokimane")[0]
      == "Pokimane plays League of Legends")
check("Just Chatting, talking about lunch: talks about ordering lunch",
      segname.describe(" ".join(LUNCH * 4).split(), 900, "Just Chatting", False, Counter(), 4, segfind._STOP, "Pokimane")[0]
      == "Pokimane talks about ordering lunch")
check("a game said by name with its own words (no chapter): plays it",
      segname.describe(" ".join(LEAGUE * 3).split(), 1200, "", False, Counter(), 4, segfind._STOP, "Pokimane")[0]
      == "Pokimane plays League of Legends")
check("'league' alone, with nothing of the game around it, isn't League of Legends",
      segname.spoken_game(segname._norm("the league is great league games are on tonight league"), 10) == "")
n, kind, about = segname.describe(" ".join(REACT * 4).split(), 900, "Just Chatting", False, Counter(), 4, segfind._STOP, "Pokimane")
check("react talk in Just Chatting: reacts to a video, about what it's about", kind == "react"
      and n.startswith("Pokimane reacts to a video about") and "aliens" in n, n)
check("TikTok talk: scrolls TikTok",
      segname.describe(" ".join(TIKTOK * 4).split(), 600, "", False, Counter(), 4, segfind._STOP, "Pokimane")[0]
      == "Pokimane scrolls TikTok")
check("a quiet part: takes a break",
      segname.describe([], 300, "Just Chatting", True, Counter(), 4, segfind._STOP, "Pokimane")[0] == "Pokimane takes a break")
check("6.32.0: nobody talks but the picture keeps moving: something's played or watched, not a break",
      segname.describe([], 300, "", True, Counter(), 4, segfind._STOP, "Pokimane", True)[0] == "Pokimane watches or plays something")
check("with no streamer known, the name starts with what's done",
      segname.describe([], 1800, "Minecraft", False, Counter(), 4, segfind._STOP, "")[0] == "Plays Minecraft")
check("a Twitch login starts a sentence", segname.who_from("pokimane") == "Pokimane" and segname.who_from("") == "")
check("the category over most of a part is the one it's in",
      segname.chapter_at([{"start": 0, "game": "Just Chatting"}, {"start": 1000, "game": "Valorant"}], 900, 3000) == "Valorant"
      and segname.chapter_at([{"start": 0, "game": "Just Chatting"}], 0, 100) == "Just Chatting"
      and segname.chapter_at([], 0, 100) == "")
check("no two names alike: told apart by what each is about, then a number",
      segname.distinct(["A plays X", "A plays X", "A chats", "A chats"], ["boss", "farm", "", ""])
      == ["A plays X: boss", "A plays X: farm", "A chats (1)", "A chats (2)"])

# ---- a whole stream: chatting about lunch, League, a react, TikTok
words: list = []
said(0, 900, LUNCH, words)
said(905, 2700, LEAGUE, words)
said(2705, 3600, REACT, words)
said(3605, 4200, TIKTOK, words)
parts = segfind.find(words, 4200.0, who="Pokimane", chapters=[{"start": 0, "game": "Just Chatting"}])
names = [p["name"] for p in parts]
print("  parts:", [(p["start"], p["end"], p["name"]) for p in parts])
check("each part is named after what the streamer does in it",
      any(n == "Pokimane talks about ordering lunch" for n in names) and "Pokimane plays League of Legends" in names
      and any(n.startswith("Pokimane reacts to a video") for n in names) and "Pokimane scrolls TikTok" in names, names)
check("no two parts have the same name", len(set(names)) == len(names), names)
check("each part says what kind of part it is", {p["kind"] for p in parts} >= {"talk", "game", "react", "tiktok"},
      [p["kind"] for p in parts])

# ---- Merge with next in Suggest segments' list (vodexport.merge_found): kept with the video, named like the first
import json  # noqa: E402
import tempfile  # noqa: E402

os.environ.setdefault("CLIPRADAR_DATA", tempfile.mkdtemp(prefix="vc_segname_"))
import vodexport  # noqa: E402

wd = tempfile.mkdtemp(prefix="vc_segname_w_")
vid = os.path.join(wd, "stream.mp4")
with open(vid, "wb") as f:
    f.write(b"x" * 100)
pr = {"workdir": wd, "video": vid}
pr["vod_found"] = {"parts": [dict(p, on=True) for p in parts], "at": 1.0, "heard": "all", "picture": False}
n = len(parts)
got = vodexport.merge_found(pr, {"index": 1})
m = pr["vod_found"]["parts"][1]
check("Merge with next: the two parts are one, from the first's start to the second's end, named like the first",
      got["parts"] == n - 1 and m["start"] == parts[1]["start"] and m["end"] == parts[2]["end"]
      and m["name"] == parts[1]["name"], (got, m))
with open(os.path.join(wd, "segfind.json"), encoding="utf-8") as f:
    check("and it's kept with the video", len(json.load(f)["parts"]) == n - 1)
pr.pop("vod_found")
check("and comes back when the video's opened again", len(vodexport.load_found(pr)["parts"]) == n - 1)
vodexport.merge_found(pr, {"index": 0, "name": "Lunch then League"})
first = pr["vod_found"]["parts"][0]
check("a name typed on the screen is the merged part's, and counts as yours (learned from)",
      first["name"] == "Lunch then League" and first["named"] == "mine")
try:
    vodexport.merge_found(pr, {"index": len(pr["vod_found"]["parts"]) - 1})
    check("the last part has nothing after it to merge with", False)
except ValueError as e:
    check("the last part has nothing after it to merge with", "no part after it" in str(e), str(e))

# ---- 5.42.0: what the audit's real streams were called
check("a game said by name with none of its words isn't played (\"GTA\" 3 times in an hour of cooking)",
      segname.spoken_game(segname._norm("gta is wild " * 3 + "the turkey is cooking " * 20), 78) == "")
check("its words around its name still say it is", segname.spoken_game(
      segname._norm("fortnite storm zone build victory royale storm zone"), 20) == "Fortnite")
check("6.33.0: nor numbers and doing words (\"talks about wear and picture\", \"five and jarvis\")", segname.topic(
    ["wear picture five saying"] * 6 + ["jarvis"] * 3, segname.Counter(), 5, set()) == "jarvis")
# 6.56.1 (issue 212): what comes back over the part, not what's said a lot in one breath
burst, when = ["rama"] * 84 + ["steak"] * 5, [3] * 84 + [5, 9, 17, 25, 33]
got = segname.topic(burst, Counter(), 8, segfind._STOP, minutes=when)
check("6.56.1: a word repeated 84 times in a minute isn't the topic, one that comes back is", got == "steak", got)
got = segname.topic(["hooded", "eyes"] * 5 + ["so"], Counter(), 8, segfind._STOP, minutes=[4] * 10 + [30])
check("... nor two words side by side in one minute", got == "", got)
got = segname.topic(["place"] * 6, Counter(place=7), 8, segfind._STOP, minutes=[0, 5, 10, 15, 20, 25])
check("... nor one word said in most parts", got == "", got)
every5 = [i * 5 for i in range(8)]
got = segname.topic(["win"] * 8, Counter(), 8, segfind._STOP, minutes=every5, total=Counter(win=26))
check("6.57.0: a word said mostly in other parts isn't this one's topic", got == "", got)
got = segname.topic(["hair"] * 8, Counter(), 8, segfind._STOP, minutes=every5, total=Counter(hair=10))
check("... one said mostly here is", got == "hair", got)
check("contractions and filler are never a topic (\"talks about they're\", \"i'll never\")", segname.topic(
      ["they're gonna cook the turkey they're", "i'll never do it you're and he's turkey cook"] * 3, Counter(), 5, set())
      == "turkey cook")
check("a slur or swearing is never a topic: a part's name becomes a video's title",
      segname.flagged("fuck") and not segname.flagged("turkey"))
check("a learned \"plays GTA\" only goes on a part that is GTA", not segname.learned_fits("Pokimane plays GTA", "talk", "")
      and segname.learned_fits("Pokimane plays GTA", "game", "GTA") and segname.learned_fits("Just chatting", "talk", ""))

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
