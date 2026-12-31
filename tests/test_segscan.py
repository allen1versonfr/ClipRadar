"""
Suggest segments on real video (5.22.0), with FFmpeg: a made-up stream (tests/fake_stream.py: chatting, two reacts with the
browser's home page between them, TikTok swiped every 16 s, a game with its lobby between two matches) opened in
Export VOD and split into its activities, each as long as it goes on; then the segments you name sent to Segments, and
the next day's stream (other videos, other TikToks, another match, in another order) given your names.

  python tests/test_segscan.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import engine  # noqa: E402
import fake_stream  # noqa: E402
import segments  # noqa: E402
import seglearn  # noqa: E402
import segfind
import segscan  # noqa: E402
import vodexport  # noqa: E402
import whisper  # noqa: E402
import numpy as np  # noqa: E402
vodexport._can_recognise = lambda: False
import server  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


if not shutil.which(engine.ffmpeg()) and not os.path.isfile(engine.ffmpeg()):
    print("FFmpeg isn't installed: skipped")
    sys.exit(0)

whisper.whisper_available = lambda: False          # the picture alone (the talk is tests/test_segfind.py's)
work = tempfile.mkdtemp(prefix="vc_segscan_")
DAY1 = [("chatting", 200), ("react", 420, "a"), ("browse", 30), ("react", 360, "b"), ("tiktok", 360),
        ("game", 300), ("lobby", 90), ("game", 300)]
DAY2 = [("tiktok", 300, "b"), ("game", 360, "b"), ("chatting", 240, "b"), ("react", 360, "b")]
t0 = time.time()
v1 = fake_stream.make(os.path.join(work, "stream day 1.mp4"), DAY1)
v2 = fake_stream.make(os.path.join(work, "stream day 2.mp4"), DAY2)
print(f"  made the two streams in {time.time() - t0:.0f} s")

# 5.35.0: the made-up stream is the same every run (TikTok's colours were random, and day 2 now and then lost its name)
SHORT = [("tiktok", 12, "b"), ("game", 8, "b"), ("chatting", 8), ("react", 8, "b")]
same = [segscan.read(fake_stream.make(os.path.join(work, f"same {i}.mp4"), SHORT), 28.0) for i in (1, 2)]
check("the made-up stream comes out the same every time", same[0].shape == same[1].shape
      and bool((same[0] == same[1]).all()), [a.shape for a in same])


def find(path):
    pid = vodexport.open_video(server, path=path)
    pr = server.projects[pid]
    t = time.time()
    job = vodexport.start_segfind(server, pid, {})
    while job["status"] == "running" and time.time() - t < 300:
        time.sleep(0.1)
    return pid, pr, job, time.time() - t


# ---- day 1: the activities, found from the picture
pid1, pr1, job, took = find(v1)
parts = (vodexport.load_found(pr1) or {}).get("parts") or []
print("  day 1:", [(p["start"], p["end"], p["edge"]) for p in parts], f"in {took:.1f} s")
truth = fake_stream.edges(DAY1)             # 0, 200, 620, 650, 1010, 1370, 1670, 1760


def at(t, within=12):
    return any(abs(p["start"] - t) <= within for p in parts)


check("Suggest segments runs on the picture alone (no speech model)", job["status"] == "done", job.get("error"))
check("a part starts where the react starts, the next video, TikTok and the game", at(200) and (at(620) or at(650))
      and at(1010) and at(1370), [p["start"] for p in parts])
check("the game is one part to the end: its lobby doesn't split it", any(p["start"] >= 1360 and p["end"] >= 2059 for p in parts)
      and not at(1670, 30) and not at(1760, 30))
check("TikTok swiped every 16 s is one part", not any(1030 < p["start"] < 1360 for p in parts))
check("5 parts: chat, react, react, TikTok, game", len(parts) == 5, len(parts))
check("the picture was read once and kept with the video", os.path.isfile(os.path.join(pr1["workdir"], "segscan.npz"))
      and segscan.load(pr1["workdir"], vodexport._sig(pr1)) is not None)
check("found from the picture, which the screen says", vodexport.load_found(pr1)["picture"] is True
      and vodexport.load_found(pr1)["heard"] == "none")

# ---- you name them and send them to Segments: that's learned
NAMES = ["Just chatting", "Reacts to a mystery video", "Reacts to a mystery video",
         "Scrolls TikTok", "Plays Valorant"]
e = segments.add_many(server, pid1, [{"start": p["start"], "end": p["end"], "name": n} for p, n in zip(parts, NAMES)],
                      name="Day 1")
t = time.time()
while seglearn.summary()["segments"] < 5 and time.time() - t < 30:
    time.sleep(0.1)
s = seglearn.summary()
check("the segments you sent are learned from, with the names you typed", s["segments"] == 5
      and s["names"] == sorted(set(NAMES)), s)

# ---- day 2: another stream, in another order: your names
pid2, pr2, job2, _ = find(v2)
parts2 = (vodexport.load_found(pr2) or {}).get("parts") or []
print("  day 2:", [(p["start"], p["end"], p["name"]) for p in parts2])
want = {0: "Scrolls TikTok", 300: "Plays Valorant", 660: "Just chatting", 900: "Reacts to a mystery video"}
got = {w: next((p["name"] for p in parts2 if abs(p["start"] - w) <= 12), None) for w in want}
check("the next stream's parts are found and take the names you gave that kind of part", got == want, got)

# ---- your own segments on the video stay as you made them
segments.add(server, pid2, 320.0, 600.0, "My second match")
time.sleep(0.5)
pid2, pr2, job2, _ = find(v2)
parts3 = (vodexport.load_found(pr2) or {}).get("parts") or []
mine = [p for p in parts3 if p["start"] == 320.0 and p["end"] == 600.0]
check("a segment you made by hand is kept exactly, with its name", mine and mine[0]["name"] == "My second match",
      [(p["start"], p["end"], p["name"]) for p in parts3])

# ---- 5.23.1: with the speech model, the bar moves through every step, and says which
seen: list = []
old_avail, old_tx, old_extract = whisper.whisper_available, whisper.transcribe, whisper.extract_audio
whisper.whisper_available = lambda: True
whisper.extract_audio = lambda video, start, length: __import__("numpy").zeros(16000, "float32")


def fake_tx(audio, model, lang, log, prompt="", **kw):
    seen.append((kw.get("pick") or {}).get("task"))
    for f in (0.3, 0.6, 0.9):
        kw.get("progress", lambda f: None)(f)
        time.sleep(0.01)
    return []


whisper.transcribe = fake_tx
# on its own copy of the day 1 stream, so it doesn't change what the learning above and below was given
v1b = os.path.join(work, "copy", "stream day 1 heard.mp4")
os.makedirs(os.path.dirname(v1b), exist_ok=True)
shutil.copyfile(v1, v1b)
pid1b = vodexport.open_video(server, path=v1b)
samples: list = []
job = vodexport.start_segfind(server, pid1b, {})
t = time.time()
while job["status"] == "running" and time.time() - t < 300:
    samples.append((job["progress"], job["step"]))
    time.sleep(0.002)
whisper.whisper_available, whisper.transcribe, whisper.extract_audio = old_avail, old_tx, old_extract
listened = [p for p, st in samples if st.startswith("Listening for the topics")]
check("Suggest segments listened the quick way (Deep scan's setting)", job["status"] == "done" and seen and set(seen) == {"scan"},
      (job.get("error"), set(seen)))
# 5.33.0: the picture is read while it listens, so the listening has the bar from the start (0% to 93%)
check("... and its bar moved within the listening (0% to 93%), not stuck",
      len(set(listened)) >= 6 and min(listened) >= 0.0 and max(listened) <= 0.93 and listened == sorted(listened),
      sorted(set(listened))[:12])
check("5.33.0: the picture was read alongside the listening, not before it (it was 'Looking at the picture' first)",
      not any(st == "Looking at the picture" for _, st in samples[:5])
      and os.path.isfile(os.path.join(server.projects[pid1b]["workdir"], "segscan.npz")),
      [st for _, st in samples[:5]])
check("... then through finding the parts, to the end", job["progress"] == 1.0
      and any(st == "Finding where each part starts and ends" for _, st in samples), sorted({st for _, st in samples})[:8])

# 6.33.0: a stream's stretches are looked for only when its Twitch categories are known: a game nobody said was one was
# cut at every match
looked = []
real_stretches = segscan.stretches
segscan.stretches = lambda look, *a, **k: (looked.append(len(look)), real_stretches(look, *a, **k))[1]


def suggest():
    job = vodexport.start_segfind(server, pid1b, {})
    t = time.time()
    while job["status"] == "running" and time.time() - t < 300:
        time.sleep(0.02)
    return job


try:
    j1 = suggest()
    without = len(looked)
    engine._save_meta(server.projects[pid1b]["workdir"], games=[{"start": 0, "game": "Just Chatting"}])
    j2 = suggest()
finally:
    segscan.stretches = real_stretches
check("6.33.0: no category known, no stretches; Just Chatting, they're looked for",
      j1["status"] == j2["status"] == "done" and without == 0 and len(looked) >= 1, (j1.get("error"), j2.get("error"), looked))

# 6.56.1 (issue 212): a VOD in one category all through has no list of changes, only the category
wd1b = server.projects[pid1b]["workdir"]
looked.clear()
segscan.stretches = lambda *a, **k: looked.append(1) or real_stretches(*a, **k)
try:
    engine._save_meta(wd1b, games=[], game="Just Chatting")
    j3 = suggest()
    chatting = len(looked)
    engine._save_meta(wd1b, games=[], game="Fortnite")
    j4 = suggest()
    one_game = [p["start"] for p in vodexport.load_found(server.projects[pid1b])["parts"]]
    engine._save_meta(wd1b, games=[], game="")
    j5 = suggest()
    unknown = [p["start"] for p in vodexport.load_found(server.projects[pid1b])["parts"]]
finally:
    segscan.stretches = real_stretches
check("6.56.1: one category all through is known too", j3["status"] == "done" and chatting >= 1, (j3.get("error"), looked))
check("... and one game all through isn't cut more for it", j4["status"] == j5["status"] == "done" and set(one_game) <= set(unknown),
      (one_game, unknown))

# 6.41.0: a long giveaway going between the same three screens came out as 33 parts: a cut has to be worth it for the whole
# stream. Chat 20 min, a game 60, the giveaway 180 (a wheel, a list and a chat window in turn, 6 minutes each), a goodbye 6
rng = np.random.default_rng(6)
screen = {k: rng.normal(0, 4, 24) for k in ("chat", "game", "wheel", "bye")}
screen.update({k: screen["wheel"] + rng.normal(0, 1.5, 24) for k in ("list", "window")})     # the same scene, another window in it
plan = [("chat", 20), ("game", 60)] + [(("wheel", "list", "window")[i % 3], 6) for i in range(30)] + [("bye", 6)]
look = np.concatenate([np.tile(screen[k], (int(m * 60 / segscan.STEP), 1)) for k, m in plan])
look = (look + rng.normal(0, 0.4, look.shape)).astype(np.float32)
changes = np.cumsum([m * 60.0 for _, m in plan])[:-1].tolist()
kept = segscan.worth(look, changes)
check("6.41.0: a 3-hour giveaway between three windows isn't cut at each (33 parts), with the parts before and after it still found",
      not [t for t in kept if 80 * 60 < t < 245 * 60] and {20 * 60.0, 80 * 60.0, 260 * 60.0} <= set(kept), [round(t / 60) for t in kept])
mine_ = 80 * 60.0 + 5 * 360.0
check("... and a cut that has to stay does", mine_ in segscan.worth(look, changes, {mine_}))
silent = 50 * 60.0
half_ = segscan.worth(look, changes + [silent], half={silent})
check("6.56.1: a silence in the middle of one activity doesn't cut it, even at half the price", half_ == kept, [round(t / 60) for t in half_])
check("... and one with the picture changing a little does", mine_ in segscan.worth(look, changes, half={mine_}))
check("two long activities, told apart once each, are never joined", segscan.worth(look[:int(80 * 60 / segscan.STEP)], [1200.0]) == [1200.0])
check("nothing to weigh: nothing cut", segscan.worth(look, []) == [] and segscan.worth(look[:3], [2.0]) == [2.0])

# 6.57.0 (issue 348): a match, 5 minutes of chat, the next match: the way back isn't a new part, the way out can be
def scenes(*plan):
    x = np.concatenate([np.tile(screen[k], (int(m * 60 / segscan.STEP), 1)) for k, m in plan])
    return (x + rng.normal(0, 0.4, x.shape)).astype(np.float32), (np.cumsum([m * 60.0 for _, m in plan])[:-1]).tolist()


look, at_ = scenes(("game", 40), ("chat", 5), ("game", 40), ("bye", 6))
got = segscan.returns(look, at_)
check("6.57.0: going back to what was on 5 minutes ago isn't a new part", got == [45 * 60.0], got)
look, at_ = scenes(("game", 40), ("chat", 30), ("game", 40))
check("... half an hour later it is", segscan.returns(look, at_) == [], segscan.returns(look, at_))
look, at_ = scenes(("game", 40), ("chat", 5), ("bye", 40), ("wheel", 30))
check("... and so is something else after the chat", segscan.returns(look, at_) == [] and segscan.returns(look, []) == [], segscan.returns(look, at_))

# 6.58.0 (issue 348): the same room either side; and a second look inside a part over an hour, unless a game's played in it
look, at_ = scenes(("game", 40), ("game", 40), ("bye", 30))
check("6.58.0: a cut with the same room either side goes, a real one stays",
      segscan.returns(look, at_, segscan.SAME_ROOM) == [40 * 60.0] and segscan.returns(look, at_) == [], segscan.returns(look, at_, segscan.SAME_ROOM))


def second(cuts, said="so anyway"):
    t = np.arange(0, 7200, 5.0)
    heard = [{"start": float(x), "end": float(x) + 1, "word": w} for x, w in zip(t, (said.split() * len(t))[:len(t)])]
    ev = segfind.Evidence(7200, [], [], [], True, look=None, whole=np.zeros((3600, 24), np.float32))
    segscan.stretches = lambda *a, **k: [int(s / segscan.STEP) for s in (120, 2400, 5000)]
    try:
        return segfind._second_look(ev, cuts, heard, [w["start"] for w in heard], 7200.0)
    finally:
        segscan.stretches = real_stretches


got = second({})
check("6.58.0: a 2-hour part is cut where the place changes, not in its first 5 minutes",
      len(got) == 2 and abs(got[0] - 2400) <= 10 and abs(got[1] - 5000) <= 10, got)
check("... parts under an hour are left alone", second({3000.0: (1, "screen"), 5000.0: (1, "screen")}) == [])
check("... and so is one with a game played in it", second({}, "league of legends jungler baron gank mid lane ranked") == [])

shutil.rmtree(work, ignore_errors=True)
print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
