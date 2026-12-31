"""
6.15.0: moments it missed (src/missed.py). A real project folder is read into a real ledger.

  python tests/test_missed.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
DATA = tempfile.mkdtemp(prefix="vc_test_")
WORK = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = WORK
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import numpy as np  # noqa: E402

import analysis  # noqa: E402
import ledger  # noqa: E402
import missed  # noqa: E402
import streamers  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def v(a, b, views=0, title=""):
    return {"start": a, "end": b, "views": views, "title": title}


def clip(i, a, b, **kw):
    return dict({"id": i, "start": a, "end": b, "peak": (a + b) / 2, "title": f"clip {i}", "reason": "", "score": 3.0, "state": "todo"}, **kw)


VIEWERS = {"format": 2, "vod": "2900000001", "clips": [
    v(100, 130, 40, "found one"), v(105, 132, 10),             # two clips: suggested
    v(500, 530, 900, "big miss"),                              # one clip, 500+ views: missed
    v(800, 830, 3, "nobody watched"),                          # one clip, few views: doesn't count
    v(1200, 1230, 50, "you had it"), v(1202, 1231, 5),         # missed, but you added it
    v(1500, 1530, 60, "only its start"), v(1500, 1531, 1),     # a suggestion that stops before the payoff: missed
    v(9500, 9530, 9000, "after the end")]}                     # past what was downloaded
PROJ = {"source": "https://www.twitch.tv/videos/2900000001", "streamer": "jason", "settings": {"count": 0},
        "clips": [clip(1, 110, 140), clip(2, 1205, 1235, manual=True), clip(3, 3000, 3030, manual=True, title="mine alone"),
                  clip(4, 1490, 1515), clip(5, 112, 128, manual=True)], "gems": [], "removed": []}

ms = missed.group(VIEWERS["clips"], 9000)
check("clips are grouped into moments that count", [m["title"] for m in ms] == ["found one", "big miss", "you had it", "only its start"], ms)
rows = missed.of_project(PROJ, VIEWERS, 9000)
check("found, missed and added", [(r[2], r[5], r[6]) for r in rows] == [
    ("found one", 1, 1), ("big miss", 0, 0), ("you had it", 0, 1), ("only its start", 0, 0), ("mine alone", 0, 1)], rows)
gem = dict(PROJ, gems=[clip(9, 505, 535, kind="gem")])
check("a quiet gem or a suggestion you removed counts as suggested", missed.of_project(gem, VIEWERS, 9000)[1][5] == 1
      and missed.of_project(dict(PROJ, removed=[clip(9, 505, 535)]), VIEWERS, 9000)[1][5] == 1)
check("a set number of clips says nothing about misses", missed.of_project(dict(PROJ, settings={"count": 5}), VIEWERS) is None)
check("nor a video that was already a clip", missed.of_project({"clips": [clip(1, 0, 30, manual=True, whole=True)]}, {}) is None)
check("damaged lists don't break it", missed.group([None, {}, {"start": "x", "end": 3}, v(5, 5)]) == []
      and missed.of_project({"clips": [None, {"manual": True}]}, {}) == [])

# 6.53.0: why each one was missed
curve = np.full(9000, 0.1, dtype=np.float32)
for at, h in ((120, 9.0), (520, 2.0), (1220, 0.3), (2010, 8.0), (3000, 8.5), (3037, 8.0), (4000, 7.0), (5000, 7.0), (8980, 9.0)):
    curve[at - 3:at + 4] = h
AN = analysis.Analysis(9000.0, curve.copy(), curve.copy(), True, True)
AN.score, AN.parts = curve, {"chat": curve * 0.6, "audio": curve * 0.4}
REASONS = {"format": 2, "clips": [v(505, 530, 900, "weak"), v(1205, 1230, 900, "nothing"), v(2000, 2040, 900, "payoff left out"),
                                  v(3034, 3040, 900, "right beside one"), v(3985, 4015, 900, "no place left"), v(8960, 8990, 900, "at the end"), v(105, 130, 900, "found")]}
RPROJ = {"streamer": "jason", "settings": {"count": 0}, "clips": [clip(1, 100, 135), clip(2, 1990, 2020), clip(3, 2985, 3030)],
         "gems": [], "removed": []}
ex = missed.explain(AN, RPROJ, REASONS)
check("why each was missed", [d["why"] for d in ex] == ["below", "no_peak", "cut", "merged", "full", "edge"], ex)
check("every reason is one it lists", {d["why"] for d in ex} == set(missed.WHY))
check("its score and what each signal gave", ex[0]["score"] == 2.0 and ex[0]["signals"].get("chat", 0) > ex[0]["signals"].get("audio", 0) > 0, ex[0])
check("nothing to explain without an answer key, a set number of clips, or a curve", missed.explain(AN, RPROJ, {}) == []
      and missed.explain(AN, dict(RPROJ, settings={"count": 5}), REASONS) == []
      and missed.explain(analysis.Analysis(9000.0, curve, curve, True, True), RPROJ, REASONS) == [])

wd = os.path.join(WORK, "twitch_2900000001")
os.makedirs(wd)


def save(name, d):
    with open(os.path.join(wd, name), "w", encoding="utf-8") as f:
        json.dump(d, f)


def one(viewers, proj):
    save("meta.json", {"source": PROJ["source"], "streamer": "jason", "title": "a stream", "duration": 9000})
    save("project.json", proj)
    save("twitch_clips.json", viewers)
    ledger.folder_saved(wd)
    ledger.flush(30)


ledger.start(data_dir=DATA, roots=[], first_import=True, wait=20, network=False)
end = time.time() + 20
while time.time() < end and ledger.status()["import"]["state"] not in ("done", "failed"):
    time.sleep(0.05)
one(VIEWERS, PROJ)
s = missed.summary()
check("summary: how many it suggested", (s["streams"], s["clipped"], s["found"], s["added"]) == (1, 4, 1, 1), s)
check("summary: most viewed first, only yours last", [m["title"] for m in s["missed"]] == ["big miss", "only its start", "you had it", "mine alone"]
      or [m["title"] for m in s["missed"]] == ["big miss", "you had it", "only its start", "mine alone"], s["missed"])
big = s["missed"][0]
check("each has its streamer, stream and a link to its second", big["streamer"] == "jason" and big["stream"] == "a stream"
      and "2900000001" in big["link"] and "8m20s" in big["link"], big)
check("the streamer filter", missed.summary("jason")["clipped"] == 4 and missed.summary("someone")["clipped"] == 0)
check("one saved before 6.53.0 has no reason", {m["why"] for m in s["missed"]} == {""})
one(REASONS, dict(RPROJ, missed=json.loads(json.dumps(ex))))
s = missed.summary()
check("the reason reaches History", {m["title"]: m["why"] for m in s["missed"]} == {
    "weak": "below", "nothing": "no_peak", "payoff left out": "cut", "right beside one": "merged", "no place left": "full",
    "at the end": "edge"}, s["missed"])
one(dict(VIEWERS, clips=VIEWERS["clips"] + [v(2000, 2030, 700, "new since")]), PROJ)
s = missed.summary()
check("a newer list of viewers' clips replaces the old one", s["clipped"] == 5 and len(s["missed"]) == 5, s)
for f in os.listdir(wd):
    os.remove(os.path.join(wd, f))
os.rmdir(wd)
ledger.catch_up(wait=True)
check("still there once the VOD is deleted", missed.summary()["clipped"] == 5)
os.makedirs(wd)
one(REASONS, dict(RPROJ, missed=ex))
for f in os.listdir(wd):
    os.remove(os.path.join(wd, f))
os.rmdir(wd)
ledger.catch_up(wait=True)
s = missed.summary()
check("so is every reason", len(s["missed"]) == 6 and all(m["why"] for m in s["missed"]), s)
streamers.forget("jason", history=True)
check("forgetting a streamer's history forgets these too", missed.summary()["clipped"] == 0, missed.summary())

# 6.54.0: a live recording. It joined 40 s into the broadcast, and lost 1,000 s after its second 700
T0 = float(int(time.time()) - 3 * 86400)


def lm(i, at, lost, **kw):
    return dict({"moment": i, "id": i, "kind": "hype", "at": at, "peak": 30, "start": 10, "end": 40, "abs_start": at - 20, "abs_end": at + 10,
                 "orig": [10, 40], "title": f"live {i}", "state": "todo", "live": "abc", "foundBy": "6.53.0", "manual": False,
                 "created": T0 + at + lost + 60, "lat": {"ingest": 10, "detect": 45, "context": 5, "cut": 1}}, **kw)


LIVE = [lm(1, 300, 0), lm(2, 700, 0), lm(3, 900, 1000), lm(4, 1500, 1000), lm(5, 3000, 1000), lm(6, 2500, 1000, manual=True, foundBy="")]
VOD = {"vod": "2900000002", "created": T0 - 40, "format": 2, "clips": [
    v(320, 345, 900, "before the loss"), v(1930, 1945, 900, "after the loss"), v(2240, 2270, 900, "missed live"),
    v(1300, 1330, 900, "in the hole"), v(3520, 3545, 900, "you added it"), v(9000, 9030, 900, "after it ended")]}
got = missed.of_live(LIVE, T0, VOD)
check("viewers' clips are placed in the recording, also after a lost stretch", [(r[2], r[0], r[5], r[6]) for r in got] == [
    ("before the loss", 280, 1, 0), ("after the loss", 890, 1, 0), ("missed live", 1200, 0, 0), ("you added it", 2480, 0, 1)], got)
check("without airing times nothing is placed", missed.of_live([dict(d, lat={}) for d in LIVE], T0, VOD) == [])
check("a moment you deleted was still suggested", missed.of_live(LIVE, T0, VOD, [{"start": 1190, "end": 1235}])[2][5] == 1)

# 6.55.0: why a live recording missed them, from what it noted as it passed on moments
import types  # noqa: E402
import detect  # noqa: E402
nd = os.path.join(WORK, "noted")
os.makedirs(nd)
nf = os.path.join(nd, missed.PASSED_FILE)
real_breakdown, detect.breakdown = detect.breakdown, lambda an, p: {"chat": 1.0}
an_ = types.SimpleNamespace(score=np.linspace(0, 5, 3000))
rows_ = [(100, 130, "a", 900, 1, 0, 0), (200, 230, "b", 900, 1, 0, 0), (300, 330, "c", 900, 1, 0, 0), (400, 430, "d", 900, 1, 0, 0),
         (500, 530, "e", 900, 1, 1, 0), (10, 40, "f", 900, 1, 0, 0), (600, 630, "g", 900, 1, 0, 0)]
missed.note_passed(nf, an_, 128, "crowd")
check("a recording from before 6.55.0 gets no reasons, and no file", missed.live_reasons(nd, rows_, []) == [] and not os.path.exists(nf))
open(nf, "w").close()
for p, w in ((104, "learned"), (128, "crowd"), (128, "confidence"), (234, "repeat"), (420, "crowd"), (625, "learned"), (515, "crowd")):
    missed.note_passed(nf, an_, p, w)
with open(nf, "a", encoding="utf-8") as f:
    f.write('{"at": 12')
got = missed.live_reasons(nd, rows_, [{"start": 395, "end": 410}])
check("each missed live moment has its reason", [d["why"] for d in got] == ["below", "merged", "no_peak", "cut", "edge", "learned"], got)
check("with its score and signals", got[0]["score"] == round(float(an_.score[128]), 2) and got[0]["signals"] == {"chat": 1.0}, got[0])
detect.breakdown = real_breakdown

import twitchclips  # noqa: E402
asked: list = []
ANSWER: dict = {"vods": OSError("offline")}


def vods_of(login, timeout=8.0):
    asked.append(login)
    if isinstance(ANSWER["vods"], Exception):
        raise ANSWER["vods"]
    return ANSWER["vods"]


twitchclips.vods_of = vods_of
twitchclips.fetch = lambda vod, *a, **k: asked.append(vod) or VOD
ledger.ASK_EVERY = 0.01
lwd = os.path.join(WORK, "live_jason_x")
os.makedirs(lwd)
for name, d in (("meta.json", {"live": True, "live_id": "abc", "source": "https://www.twitch.tv/jason", "streamer": "jason", "title": "a live stream",
                               "started_at": T0}), ("moments.json", {"v": 1, "moments": LIVE})):
    with open(os.path.join(lwd, name), "w", encoding="utf-8") as f:
        json.dump(d, f)
ledger._state["roots"] = [WORK]


def look():         # what the ten-minute pass does (a pass someone waits for asks Twitch nothing)
    ledger.catch_up(wait=True)
    c = sqlite3.connect(os.path.join(DATA, "ledger.db"))
    ledger._fill_live_clips(c, None)
    c.close()


look()
check("Twitch can't be asked: nothing yet", asked == ["jason"] and missed.summary()["clipped"] == 0, asked)
ANSWER["vods"] = [("2900000002", T0 - 40, 12000.0)]
look()
s = missed.summary()
check("a live recording shows up in What it missed", (s["streams"], s["clipped"], s["found"]) == (1, 4, 2)
      and {m["title"] for m in s["missed"]} == {"missed live", "you added it"}, s)
check("a missed live moment has no reason without the notes", {m["why"] for m in s["missed"]} == {""}, s)
check("nothing was written in the recording's folder", sorted(os.listdir(lwd)) == ["meta.json", "moments.json"])
n = len(asked)
look()
check("each recording is asked about once", len(asked) == n, asked)
wd = os.path.join(WORK, "twitch_2900000002")
os.makedirs(wd)
save("meta.json", {"source": "https://www.twitch.tv/videos/2900000002", "streamer": "jason", "title": "its VOD", "duration": 12000})
save("project.json", dict(PROJ, source="https://www.twitch.tv/videos/2900000002", clips=[]))
save("twitch_clips.json", VOD)
ledger.folder_saved(wd)
ledger.flush(30)
s = missed.summary()
check("its VOD, opened too, isn't counted twice", (s["streams"], s["clipped"]) == (1, 6), s)
ledger.stop(10)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
