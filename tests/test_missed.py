"""
6.15.0: moments it missed (src/missed.py). A real project folder is read into a real ledger.

  python tests/test_missed.py
"""

from __future__ import annotations

import json
import os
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
one(dict(VIEWERS, clips=VIEWERS["clips"] + [v(2000, 2030, 700, "new since")]), PROJ)
s = missed.summary()
check("a newer list of viewers' clips replaces the old one", s["clipped"] == 5 and len(s["missed"]) == 5, s)
for f in os.listdir(wd):
    os.remove(os.path.join(wd, f))
os.rmdir(wd)
ledger.catch_up(wait=True)
check("still there once the VOD is deleted", missed.summary()["clipped"] == 5)
streamers.forget("jason", history=True)
check("forgetting a streamer's history forgets these too", missed.summary()["clipped"] == 0, missed.summary())
ledger.stop(10)

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
