"""
Suggest segments (5.22.0): a stream split into its activities, each part as long as the activity goes on, with no length
limits; from the picture (a game, TikTok, a react, a chat), what's said, pauses and the game changing; learning where
you cut and what you call the parts from your own segments.

  python tests/test_segfind.py
"""

from __future__ import annotations

import os
import random
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import numpy as np  # noqa: E402

import paths  # noqa: E402

DATA = tempfile.mkdtemp(prefix="vc_segfind_")
paths.DATA_DIR = paths.Path(DATA)
import segfind  # noqa: E402
import seglearn  # noqa: E402
import segscan  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


rng = random.Random(4)
TOPICS = {
    "trip": "nyc trip flight hotel subway pizza brooklyn airport taxi times square broadway manhattan".split(),
    "life": "mom family school college friends job apartment rent sister brother birthday advice".split(),
    "game": "boss level sword armor quest dungeon dragon potion inventory spawn health damage".split(),
    "cook": "pasta sauce garlic chef kitchen oven recipe tomato butter onion salt pan".split(),
    "alien": "alien ufo space planet ship signal government area secret nasa probe galaxy".split(),
    "mix": "dance cat prank trend sound filter dog makeup outfit funny duet".split(),
}
FILL = "the and so like it was really just you know i mean that this".split()


def talk(a, b, topic, words):
    """someone talking from a to b about topic: a word every 0.4 s, a short breath every 8 s"""
    t = a
    while t < b - 0.4:
        if int(t) % 8 == 0 and t - int(t) < 0.4:
            t += 0.9
            continue
        w = rng.choice(TOPICS[topic]) if rng.random() < 0.35 else rng.choice(FILL)
        words.append({"start": round(t, 2), "end": round(t + 0.3, 2), "word": w})
        t += 0.4


# ---- the picture: frames drawn the way each activity looks, with what changes inside it
nr = np.random.default_rng(3)


def screens(kind, seconds, seed=0):
    """(n, 18, 32, 3) frames of an activity, one every segscan.STEP seconds."""
    r = np.random.default_rng(seed)
    n = int(seconds / segscan.STEP)
    out = np.zeros((n, 18, 32, 3), np.float32)
    for i in range(n):
        f = out[i]
        if kind == "chat":                      # the room, the streamer moving a little
            f[:] = (107, 79, 58)
            f[12:] = (59, 95, 138)
            x = 12 + int(2 * np.sin(i / 3))
            f[3:17, x:x + 8] = (224, 172, 144)
        elif kind == "react":                   # a browser with a video in it: a new shot every 20 s
            f[:] = (241, 241, 241)
            f[:2] = (48, 48, 48)
            shot = np.random.default_rng(seed * 100 + i // 10).uniform(0, 255, (1, 1, 3))
            f[3:14, 2:21] = shot + r.uniform(-40, 40, (11, 19, 3))
            f[13:17, 25:31] = (224, 172, 144)
        elif kind == "tiktok":                  # a tall video between black bars, swiped every 16 s
            clip = np.random.default_rng(seed * 100 + i // 8).uniform(0, 255, (1, 1, 3))
            f[:, 11:21] = clip + r.uniform(-50, 50, (18, 10, 3))
            f[13:17, 25:31] = (224, 172, 144)
        elif kind == "game":                    # moving everywhere, a minimap and a bar that stay
            f[:] = r.uniform(30, 160, (18, 32, 3)) * (0.6, 0.55, 0.35)
            f[1:5, 1:6] = (32, 32, 32)
            f[16:17, 10:22] = (64, 224, 96)
            f[13:17, 25:31] = (224, 172, 144)
        elif kind == "lobby":                   # the game's menus: dark, cards
            f[:] = (15, 25, 35)
            for c in range(5):
                f[5:13, 3 + c * 6:7 + c * 6] = (138 + c * 16, 48 + c * 24, 64 + c * 32)
        f += r.normal(0, 4, f.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def stream(plan, seed=0):
    return np.concatenate([screens(k, s, seed + i) for i, (k, s) in enumerate(plan)])


def edges_of(plan):
    t, out = 0.0, []
    for _, s in plan:
        out.append(t)
        t += s
    return out


def near(found, want, within=20):
    return all(any(abs(f - w) <= within for f in found) for w in want)


# ---- 1. the activities are the parts, however long each is (5.22.0: no length limits)
PLAN = [("chat", 240), ("react", 900), ("tiktok", 480), ("game", 2400), ("lobby", 120), ("game", 3000)]
DUR = sum(s for _, s in PLAN)
desc = segscan.describe(stream(PLAN))
parts = segfind.find([], DUR, desc)
starts = [p["start"] for p in parts]
print("  parts:", [(p["start"], p["end"], p["edge"]) for p in parts])
check("the stream is split into parts covering all of it", parts[0]["start"] == 0 and parts[-1]["end"] == DUR
      and all(abs(a["end"] - b["start"]) < 1e-6 for a, b in zip(parts, parts[1:])))
check("a part starts where each activity starts (react, TikTok, the game)", near(starts, [240, 1140, 1620]), starts)
check("a 1h30 game is one part: the lobby between two matches doesn't split it, nor does any length limit",
      any(p["start"] <= 1640 and p["end"] == DUR for p in parts), [(p["start"], p["end"]) for p in parts])
check("a TikTok swiped every 16 s and a video with a new shot every 20 s aren't split",
      len(parts) == 4, [(p["start"], p["end"]) for p in parts])
check("each cut there says the screen changed", all(p["edge"] == "screen" for p in parts[1:]), [p["edge"] for p in parts])
check("with nothing heard, no part is called quiet (the picture says there's something on)", not any(p["quiet"] for p in parts))

# ---- 2. what's said: two reacts that look alike are told apart by their topics
words: list = []
talk(0, 238, "life", words)
talk(244, 1135, "cook", words)       # react to one video
talk(1145, 2000, "alien", words)     # react to another: the same browser, the same kind of video
talk(2004, 2500, "mix", words)
PLAN2 = [("chat", 240), ("react", 900), ("react", 860), ("tiktok", 500)]
desc2 = segscan.describe(stream(PLAN2, seed=10))
parts2 = segfind.find(words, 2500.0, desc2)
s2 = [p["start"] for p in parts2]
print("  parts:", [(p["start"], p["end"], p["edge"], p["name"]) for p in parts2])
check("two videos reacted to one after the other are two parts (the topic changes)", near(s2, [240, 1140, 2000], 35)
      and len(parts2) == 4, s2)
check("that cut says the topic changed", any(p["edge"] == "topic" and abs(p["start"] - 1140) <= 35 for p in parts2),
      [(p["start"], p["edge"]) for p in parts2])
check("each part named from its own words", any(w in parts2[1]["name"] for w in TOPICS["cook"])
      and any(w in parts2[2]["name"] for w in TOPICS["alien"]), [p["name"] for p in parts2])
check("no part's name is filler", all(not any(f == w for f in FILL for w in p["about"].replace(" and ", " ").split()) for p in parts2))
check("5.25.0: each says what's done in it, and no two are alike", all(p["name"].startswith("Talks about ") for p in parts2)
      and len({p["name"] for p in parts2}) == len(parts2), [p["name"] for p in parts2])
check("a part starts in a pause, not mid-word", all(not any(w["start"] < p["start"] < w["end"] for w in words) for p in parts2))

# ---- 3. without the picture (sound only): the talk and pauses split it, still with no length limits
words3: list = []
talk(0, 900, "life", words3)              # 0-15 min: life
talk(900, 1500, "trip", words3)           # 15-25 min: the trip
# 25-27 min: a break, nothing said
talk(1620, 6000, "game", words3)          # 27-100 min: a long game
parts3 = segfind.find(words3, 6000.0)
s3 = [p["start"] for p in parts3]
print("  parts:", [(p["start"], p["end"], p["name"], p["quiet"]) for p in parts3])
check("without the picture: a part where the trip story starts (15:00) and around the break (25:00 to 27:00)",
      any(abs(e - 900) <= 45 for e in s3) and any(1490 <= e <= 1640 for e in s3), s3)
check("and the 73-minute game after it is one part", any(p["start"] >= 1490 and p["end"] == 6000 for p in parts3), s3)
words4: list = []
talk(0, 600, "life", words4)
talk(1200, 1800, "game", words4)
parts4 = segfind.find(words4, 1800.0)
quiet = [p for p in parts4 if p["quiet"]]
check("a stretch where nothing is said is its own part, marked quiet", quiet and all(p["start"] >= 540 and p["end"] <= 1260 for p in quiet),
      [(p["start"], p["end"], p["quiet"]) for p in parts4])
check("a new game is always a place to cut", any(abs(p["start"] - 3300) <= 45 for p in segfind.find(words3, 6000.0, games=[{"start": 3300, "game": "Elden Ring"}])))
named = segfind.find(words3, 6000.0, games=[{"start": 3300, "game": "Elden Ring"}])
check("and that part is named after it (5.25.0: what's done in it)", any(p["name"] == "Plays Elden Ring" for p in named),
      [p["name"] for p in named])
check("a short video is one part", len(segfind.find(words[:100], 400.0)) == 1)
check("filler and short words are never topic words", segfind.tokens("So yeah I mean the NYC trip was like LOL") == ["nyc", "trip"])

# ---- 4. your segments on the video stay as you made them
mine = [{"start": 300.0, "end": 1500.0, "name": "Cooking along"}]
parts5 = segfind.find(words, 2500.0, desc2, mine=mine)
yours = [p for p in parts5 if p["start"] == 300.0 and p["end"] == 1500.0]
check("a segment you made on this video is a part, exactly, with your name", yours and yours[0]["name"] == "Cooking along"
      and yours[0]["named"] == "mine" and yours[0]["edge"] == "mine", [(p["start"], p["end"], p["name"]) for p in parts5])
check("nothing is cut inside it", not any(300 < p["start"] < 1500 for p in parts5))
# 5.23.0: a smaller part marked inside it (Export VOD's third row) doesn't split it
parts5b = segfind.find(words, 2500.0, desc2, mine=mine + [{"start": 600.0, "end": 900.0, "name": "The best bit"}])
check("a smaller part inside your segment doesn't split it: the segment is still one part",
      any(p["start"] == 300.0 and p["end"] == 1500.0 for p in parts5b) and not any(300 < p["start"] < 1500 for p in parts5b),
      [(p["start"], p["end"], p["name"]) for p in parts5b])
check("inside(): shorter and held by a longer one, with a second's slack; not an overlap or itself",
      segfind.inside({"start": 600, "end": 900}, mine) and segfind.inside({"start": 299.5, "end": 900}, mine)
      and not segfind.inside({"start": 200, "end": 900}, mine) and not segfind.inside(mine[0], mine)
      and segfind.outer_only(mine + [{"start": 600, "end": 900}]) == mine)

# ---- 5. learning where you cut
x = np.array([[0.0, 0.2, 0.6, 0.5, 0, 1]] * 6 + [[0.0, 0.1, 0.1, 0.0, 0, 1]] * 30, np.float32)   # a weak topic + a pause
y = np.array([1.0] * 6 + [0.0] * 30)
before = float(segfind.chance(x[:1])[0])
m = seglearn.fit(x, y, np.ones(len(y)))
after = float(segfind.chance(x[:1], m)[0])
check("you cut at a weak topic change with a pause: learned, it's now a cut (it wasn't)", before < 0.5 < after, (before, after, m))
check("and the moments inside your segments still aren't", float(segfind.chance(x[-1:], m)[0]) < 0.5)
few = seglearn.fit(x[:1], y[:1], np.ones(1))
check("one segment only nudges it", abs(few["topic"] - segfind.PRIOR["topic"]) < 1.5, few)

# ---- 5b. Split (6.29.0): a found part as two, kept on disk, and Merge puts it back
import vodexport  # noqa: E402
wds = tempfile.mkdtemp(prefix="vc_segfind_split_")
prs = {"workdir": wds, "video": os.path.join(wds, "none.mp4"), "duration": 2500.0, "vod_found": {"at": 5.0, "heard": "all", "parts": [
    {"start": 0.0, "end": 600.0, "name": "Lunch", "on": True, "quiet": False, "words": 300, "named": "", "edge": "", "why": ""},
    {"start": 600.0, "end": 1000.0, "name": "League", "on": True, "quiet": False, "words": 100, "named": "League", "edge": "game", "why": "x"}]}}
n = vodexport.split_found(prs, {"index": 0, "at": 200.004, "name": "Lunch", "name2": "Lunch part 2"})
ps = prs["vod_found"]["parts"]
check("Split: two parts, the times meeting, the words shared out, the part after it untouched", n == {"parts": 3}
      and [(p["start"], p["end"], p["name"], p["words"]) for p in ps] == [(0.0, 200.0, "Lunch", 100), (200.0, 600.0, "Lunch part 2", 200), (600.0, 1000.0, "League", 100)], ps)
del prs["vod_found"]
check("... kept for the next start", [p["name"] for p in (vodexport.load_found(prs) or {}).get("parts", [])] == ["Lunch", "Lunch part 2", "League"])
vodexport.merge_found(prs, {"index": 0})
check("... and Merge puts them back together", [(p["start"], p["end"], p["name"], p["words"]) for p in prs["vod_found"]["parts"]][0] == (0.0, 600.0, "Lunch", 300))
for bad in ({"index": 0, "at": 0.5}, {"index": 0, "at": 700}, {"index": 9, "at": 700}, {"index": 0}, {"index": 0, "at": "nan"}):
    try:
        vodexport.split_found(prs, bad)
        check(f"a split that can't be is refused: {bad}", False)
    except ValueError:
        pass
check("nothing changed by the refused ones", len(prs["vod_found"]["parts"]) == 2)
check("the name Split gives isn't learned as one you typed", not seglearn.typed("Boss fight part 2", set()) and seglearn.typed("Boss fight", set()))

# ---- 6. learning from an edit: where you cut and what you call the parts, on the next stream
wd = tempfile.mkdtemp(prefix="vc_segfind_v1_")
frames1 = stream(PLAN2, seed=10)
segscan.save(wd, "v1", frames1)
ev1 = segfind.Evidence.build(words, 2500.0, segscan.describe(frames1))
seglearn.save_evidence(wd, "v1", ev1)
pr1 = {"workdir": wd, "duration": 2500.0, "vod_found": {"parts": [dict(p, named="") for p in parts2]}}
edit = {"id": "e1", "duration": 2500.0, "segments": [
    {"start": 0.0, "end": 240.0, "name": "Just chatting"},
    {"start": 240.0, "end": 1140.0, "name": "Reacts to a mystery video"},
    {"start": 1140.0, "end": 2000.0, "name": parts2[2]["name"]},          # kept the name it was given: not learned
    {"start": 2000.0, "end": 2500.0, "name": "Scrolls TikTok"},
    {"start": 2010.0, "end": 2030.0, "name": "A funny bit"},                # a 20 s highlight: not a part of the stream
    {"start": 500.0, "end": 800.0, "name": "The craziest video"}]}          # 5.23.0: 5 min inside the react: not an activity
seglearn.remember(edit, pr1, "v1", "streamer_a")
s = seglearn.summary()
check("an edit is learned from: its segments a minute or longer, not those inside another, the names you typed", s["segments"] == 4 and s["waiting"] == 0
      and s["names"] == ["Just chatting", "Reacts to a mystery video", "Scrolls TikTok"], s)
check("what it learned is kept on disk", os.path.isfile(os.path.join(DATA, "seglearn.json")))
seglearn._cache.clear()
check("and comes back after a restart", seglearn.summary()["segments"] == 4)
mod = seglearn.model()
check("a model is fitted to it, close to where it started from one edit", mod and all(abs(mod[k] - segfind.PRIOR[k]) < 3 for k in mod), mod)

PLAN_B = [("tiktok", 600), ("chat", 400), ("react", 800), ("game", 900)]     # the next day: another order, other content
frames2 = stream(PLAN_B, seed=40)
partsB = segfind.find([], 2700.0, segscan.describe(frames2), model=mod, bank=seglearn.bank("streamer_a"))
print("  next stream:", [(p["start"], p["end"], p["name"], p["named"]) for p in partsB])
byname = {p["start"]: p["name"] for p in partsB}
check("the next stream's TikTok, chat and react take the names you gave them",
      byname.get(0.0) == "Scrolls TikTok" and any(abs(t - 600) <= 20 and n == "Just chatting" for t, n in byname.items())
      and any(abs(t - 1000) <= 20 and n == "Reacts to a mystery video" for t, n in byname.items()), byname)
game = [p for p in partsB if p["start"] >= 1780]
check("a game you never named isn't given one of your names", game and not game[0]["named"], [(p["start"], p["name"]) for p in game])
check("names are per streamer: someone else's stream doesn't get these", seglearn.bank("someone_else") == [])

# 5.25.0: with one name learned, it isn't given to every part (a facecam made a whole stream look alike)
one = [x for x in seglearn.bank("streamer_a") if x["name"] == "Just chatting"][:1]
partsC = segfind.find([], 2700.0, segscan.describe(frames2), model=mod, bank=one)
check("with only one name learned, only the part that looks like it gets it",
      [p["name"] for p in partsC].count("Just chatting") == 1, [(p["start"], p["name"]) for p in partsC])
# a learned name with what it's about added was made up, not typed: it isn't learned as a name of its own
pr3 = {"workdir": wd, "duration": 2500.0, "vod_found": {"parts": [
    {"start": 0.0, "end": 900.0, "name": "Just chatting: lunch", "named": "Just chatting"},
    {"start": 900.0, "end": 2500.0, "name": "Just chatting", "named": "Just chatting"}]}}
seglearn.remember({"id": "e3", "duration": 2500.0, "segments": [{"start": 0.0, "end": 900.0, "name": "Just chatting: lunch"},
                                                                {"start": 900.0, "end": 2500.0, "name": "Just chatting"}]},
                  pr3, "v1", "streamer_a")
check("a learned name with the topic added isn't learned as a new name",
      "Just chatting: lunch" not in seglearn.summary()["names"], seglearn.summary()["names"])

# an edit on a video Suggest segments hasn't looked at waits, then is learned from once it has
wd2 = tempfile.mkdtemp(prefix="vc_segfind_v2_")
seglearn.remember({"id": "e2", "duration": 2700.0, "segments": [{"start": 0.0, "end": 600.0, "name": "Scrolls TikTok"}]},
                  {"workdir": wd2, "duration": 2700.0}, "v2", "streamer_a")
check("an edit of a video Suggest segments hasn't looked at waits", seglearn.summary()["waiting"] == 1)
segscan.save(wd2, "v2", frames2)
seglearn.save_evidence(wd2, "v2", segfind.Evidence.build([], 2700.0, segscan.describe(frames2)))
check("and is learned from once it has", seglearn.resolve(only=wd2) == 1 and seglearn.summary()["waiting"] == 0)
check("Forget clears it all", seglearn.forget()["segments"] == 0 and seglearn.model() is None and seglearn.bank("streamer_a") == [])

# ---- 6.32.0: a stream nobody talks on: what it plays and watches isn't a break, and a waiting screen still is
rng = np.random.default_rng(3)
brb = np.repeat(rng.integers(0, 255, (1, *stream([("game", 60)]).shape[1:]), dtype=np.uint8), 150, 0)
silent = np.concatenate([stream([("react", 900)]), brb])
dsil = segscan.describe(silent)
pq = segfind.find([], 1200.0, dsil, ev=segfind.Evidence.build([], 1200.0, dsil, heard=True))
check("a silent video: watches or plays something; a waiting screen: takes a break",
      pq[0]["name"].startswith("Watches or plays something") and pq[-1]["name"].startswith("Takes a break"), [p["name"] for p in pq])
check("both still start unticked", all(p["quiet"] for p in pq))

# ---- 5.23.1: the steps after listening, on a 6-hour VOD (10,800 frames at 2 s): fast, and saying how far they've got
import time  # noqa: E402
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)
PLAN6 = [("chat", 1200), ("react", 3000), ("tiktok", 1800), ("game", 7200), ("lobby", 300), ("game", 6000), ("chat", 2100)]
DUR6 = sum(s for _, s in PLAN6)
words6: list = []
t = 0
for (kind_, secs), topic in zip(PLAN6, ["life", "trip", "mix", "game", "cook", "alien", "life"]):
    talk(t, t + secs, topic, words6)
    t += secs
frames6 = stream(PLAN6)
t0 = time.time()
desc6 = segscan.describe(frames6)
ev6 = segfind.Evidence.build(words6, DUR6, desc6)
ticks: list = []
parts6 = segfind.find(words6, DUR6, desc6, ev=ev6, progress=ticks.append)
took = time.time() - t0
print(f"  6-hour VOD, {len(frames6)} frames, {len(words6)} words: {took:.1f} s; parts", [(p["start"], p["end"]) for p in parts6])
check("a 6-hour VOD's parts are found in well under a minute (measured about 5 s)", len(frames6) == 10_800 and took < limit(60), took)
check("... and its activities are the parts", near([p["start"] for p in parts6], edges_of(PLAN6)[1:], 30)
      and len(parts6) == len(PLAN6), [p["start"] for p in parts6])
check("finding the parts says how far it's got, to the end", ticks == sorted(ticks) and ticks[-1] == 1.0 and len(ticks) >= 3, ticks)

# 6.33.0: one camera carried about (a room, a court, a car, a shop): always moving, each place with its own light and colours
def carried(places, seed=3):
    r = np.random.default_rng(seed)
    out = []
    for (red, green, blue), minutes in places:
        for _ in range(int(minutes * 60 / segscan.STEP)):
            f = np.empty((18, 32, 3), np.float32)
            f[:] = (red, green, blue)
            x, y = r.integers(0, 24), r.integers(0, 12)
            f[y:y + 6, x:x + 8] = r.uniform(20, 235, 3)                 # someone walking through
            f *= r.uniform(0.75, 1.25)                                  # the light changing as it moves
            out.append(np.clip(f + r.normal(0, 14, f.shape), 0, 255))
    return np.array(out).astype(np.uint8)


WALK = [((120, 95, 70), 25), ((60, 110, 190), 40), ((40, 35, 35), 25), ((190, 180, 170), 60)]
fw = carried(WALK)
lw = segscan.looks(fw)
got = [k * segscan.STEP for k in segscan.stretches(lw)]
check("6.33.0: a camera carried from place to place is cut where the place changes, and nowhere else",
      len(got) == 3 and all(abs(g - w) <= 10 for g, w in zip(got, (1500, 3900, 5400))), got)
back = carried([WALK[0][0:1] + (1,), WALK[1][0:1] + (1,)] * 30)
check("... a picture that goes back and forth every minute (a face, a video) is one stretch",
      segscan.stretches(segscan.looks(back)) == [], segscan.stretches(segscan.looks(back)))
check("... one place for two hours isn't cut", segscan.stretches(segscan.looks(carried([(WALK[0][0], 120)]))) == [])
check("... a video of a few minutes, or none, is no trouble", segscan.stretches(lw[:50]) == [] and segscan.stretches(lw[:0]) == [])
long_ = carried([(c, m * 5) for c, m in WALK])                          # 12.5 hours
got = [k * segscan.STEP for k in segscan.stretches(segscan.looks(long_))]
check("... a 12-hour stream is cut in the same places", len(got) == 3 and all(abs(g - w) <= 20 for g, w in zip(got, (7500, 19500, 27000))),
      got)
dw = segscan.describe(fw)
at = lambda chapter, look=lw: [p["start"] for p in segfind.find([], 9000.0, dw, who="X", chapters=[{"start": 0.0, "game": chapter}],  # noqa: E731
                                                       ev=segfind.Evidence.build([], 9000.0, dw, look=look))]
check("... Suggest segments starts a part at each in Just Chatting", len(at("Just Chatting")) == 4, at("Just Chatting"))
check("... and inside a game, where a new map isn't a new part, none that weren't there before",
      at("VALORANT") == at("VALORANT", None) and len(at("VALORANT")) < 4, (at("VALORANT"), at("VALORANT", None)))
stops = []


def stop():
    stops.append(1)
    raise RuntimeError("cancelled")


try:
    segscan.stretches(lw, stop)
except RuntimeError:
    pass
check("... and Cancel is looked at on the way", len(stops) == 1)


for d in (DATA, wd, wd2, wds):
    shutil.rmtree(d, ignore_errors=True)
print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
