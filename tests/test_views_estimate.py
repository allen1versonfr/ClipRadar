"""
The views estimate (src/viewsestimate.py, 6.73.0): what a posted Short is heading for at 7 days, from its first day.
Made-up posts with a known growth curve: the guess and its range, the range narrowing from 1 hour to 1 day, the rolling
check never using a post's own week or any week not done yet, what's left out, how long it takes, and the Results
route carrying it. No network.

  python tests/test_views_estimate.py
"""

from __future__ import annotations

import math
import os
import random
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
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import performance as P  # noqa: E402
import viewsestimate as E  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


H = 3600.0
T0 = 1_780_000_000.0
OLD = (("1h", 1.2), ("1d", 25.0), ("3d", 73.0))                 # what posts before 6.73.0 were read at
NEW = (("1h", 1.2), ("3h", 3.3), ("6h", 6.4), ("12h", 12.5), ("1d", 25.0), ("3d", 73.0))


def make(n, reads=OLD, start=T0, account="tiktok:me", platform="tiktok", seed=1, prefix="p"):
    """n posts 4 hours apart. Each grows along views = v7 * (hours / 168) ** k, where how many times it grows after the
    first hour depends on how much it's shared (and on luck)."""
    rnd = random.Random(seed)
    posts = {}
    for i in range(n):
        t = start + i * 4 * H
        share = rnd.random() * 0.02
        v1 = math.exp(rnd.gauss(6, 1))
        growth = math.exp(rnd.gauss(1.8 + 60 * share, 0.5))
        v7 = v1 * growth
        k = math.log(growth) / math.log(168 / 1.2)
        snaps = []
        for m, h in reads + (("7d", 169.0),):
            v = v7 * (h / 168) ** k if m != "7d" else v7
            snaps.append({"m": m, "t": t + h * H, "age_h": h, "views": int(v), "likes": int(v * 0.05),
                          "comments": int(v * 0.002), "shares": int(v * share)})
        posts[f"{platform}:{prefix}{i}"] = {"platform": platform, "account": account, "posted_at": t, "snaps": snaps,
                                            "state": "done", "clip": {"title": f"clip {i}"}}
    return posts


def upto(post, hours):
    """The post as it was this many hours after it went up."""
    return dict(post, snaps=[s for s in post["snaps"] if s["age_h"] <= hours], state="collecting")


# ---------------------------------------------------------------- too few posts
few = make(10)
check("too few posts: no fit, no estimate", E._work(few) == {} and E.estimate(upto(few["tiktok:p3"], 2), "", {}) is None)

# ---------------------------------------------------------------- the guess
posts = make(400)
posts.update(make(60, NEW, start=T0 + 400 * 4 * H, seed=2, prefix="n"))
t = time.perf_counter()
fits = E._work(posts)
ms = (time.perf_counter() - t) * 1000
print(f"  460 posts worked out in {ms:.0f} ms")
check("one fit per check, the account's being the platform's (its only account)",
      sorted(fits) == sorted((g, m) for _c, m, _w in E.CHECKS for g in ("tiktok", "tiktok:me"))
      and all(fits[("tiktok", m)] is fits[("tiktok:me", m)] for _c, m, _w in E.CHECKS), list(fits))
check("460 posts are worked out in under 5 s", ms < 5000, ms)

p = posts["tiktok:n30"]
real = E.final(p)
widths = []
for c, m, _w in E.CHECKS:
    e = E.estimate(upto(p, c * 1.2), "", fits)
    check(f"at {m}: estimated at that check", e is not None and e["at"] == m, e)
    if e:
        now_views = [s["views"] for s in upto(p, c * 1.2)["snaps"]][-1]
        check(f"at {m}: low <= middle <= high, never under its views so far",
              now_views <= e["low"] <= e["mid"] <= e["high"], (now_views, e))
        widths.append(math.log(e["high"] / max(e["low"], 1)))
check("the range narrows from 1 hour to 1 day", widths == sorted(widths, reverse=True) and widths[-1] < widths[0] * 0.6,
      widths)
e = E.estimate(upto(p, 30), "", fits)
check("past 1 day it stays locked at the 1-day guess", e["at"] == "1d" and e["final"] is None, e)
e = E.estimate(p, "tiktok:n30", fits)
check("once the week's done: the real total and whether it landed", e["final"] == int(real) and e["landed"] in (True, False), e)
check("a guess at each check it had, to see it narrow", [s["at"] for s in e["steps"]] == ["1h", "3h", "6h", "12h", "1d"],
      e["steps"])

# ---------------------------------------------------------------- how good it is, and how it says so
acc = E.accuracy(groups=fits)
check("accuracy at every check", [a["at"] for a in acc] == ["1h", "3h", "6h", "12h", "1d"], acc)
for a in acc:
    check(f"at {a['at']}: about 80% of its last 30 guesses landed (made-up posts)", 18 <= a["landed"] <= 29 and a["guesses"] == 30, a)
check("the middle guess gets closer from 1 hour to 1 day", acc[-1]["off"] < acc[0]["off"], [a["off"] for a in acc])
check("the platform filter", E.accuracy("youtube", groups=fits) == [] and len(E.accuracy("tiktok", groups=fits)) == 5)

# ---------------------------------------------------------------- no peeking
rows = E._rows(posts)["1h"]
roll = E._rolling(rows)
target = roll[-1]
me = next(r for r in rows if r["k"] == target["k"])
known = [r for r in rows if r["done"] < me["seen"] and r["k"] != me["k"]]
check("the rolling check fits only on weeks done before the post reached the check",
      known and all(r["done"] < me["seen"] for r in known) and me["k"] not in {r["k"] for r in known})
# a post's own 7-day views can't change what it would have been guessed at the time
changed = dict(posts)
pk = target["k"]
changed[pk] = dict(posts[pk], snaps=[dict(s, views=s["views"] * 50) if s["m"] == "7d" else s for s in posts[pk]["snaps"]])
again = next(x for x in E._rolling(E._rows(changed)["1h"]) if x["k"] == pk)
check("a post's own week doesn't change its guess", abs(again["mid"] - target["mid"]) < 1e-6 * max(target["mid"], 1),
      (again["mid"], target["mid"]))

# ---------------------------------------------------------------- it learns
# the account's posts start growing twice as much: recent posts count more, so the guess follows
shifted = make(300, NEW, seed=3, prefix="a")
late = make(120, NEW, start=T0 + 300 * 4 * H, seed=4, prefix="b")
for q in late.values():
    for s in q["snaps"]:
        if s["m"] == "7d":
            s["views"] *= 2
shifted.update(late)
before = E._work(make(300, NEW, seed=3, prefix="a"))
after = E._work(shifted)
probe = upto(late["tiktok:b119"], 1.5)
g0, g1 = E.estimate(probe, "", before)["mid"], E.estimate(probe, "", after)["mid"]
check("when posts start doing better, its guess follows them", g1 > g0 * 1.5, (g0, g1))

# ---------------------------------------------------------------- left out
base = upto(posts["tiktok:n10"], 2)
check("an older post found in Studio: no estimate", E.estimate(dict(base, old=True), "", fits) is None)
check("a VOD upload: no estimate", E.estimate(dict(base, clip={"kind": "vod"}), "", fits) is None)
check("a post taken down: no estimate", E.estimate(dict(base, takedown={"verdict": "removed"}), "", fits) is None)
check("a post with no readings yet: no estimate", E.estimate(dict(base, snaps=[]), "", fits) is None)
check("a post on an account with too few posts uses its platform's fit",
      E.estimate(dict(base, account="tiktok:new"), "", fits) is not None)
mixed = dict(posts)
mixed.update({k: dict(v, clip={"kind": "segment"}) for k, v in make(50, seed=9, prefix="s").items()})
check("uploads that aren't Shorts aren't learned from", E._rows(mixed)["1h"].__len__() == E._rows(posts)["1h"].__len__())
broken = dict(posts, bad={"platform": "tiktok", "snaps": [{"m": "1h", "views": "lots", "age_h": "x"}]})
check("a broken post doesn't stop it", E._work(broken).keys() == fits.keys())
check("a broken post gets no estimate, not an error", E.estimate({"platform": "tiktok", "snaps": None}, "", fits) is None)

# ---------------------------------------------------------------- it never makes anyone wait, and Results carries it
P.reset_cache()
E.reset()
d = P._load()
d["posts"].update(posts)
P._save()
first = E.groups()
check("the first time, nothing waits: no fits yet, worked out in the background", first == {})
for _ in range(200):
    if E.groups():
        break
    time.sleep(0.05)
check("... and there a moment later", len(E.groups()) == 10)
live = "tiktok:live"
d["posts"][live] = dict(upto(posts["tiktok:n5"], 3.5), posted_at=time.time() - 3.5 * H)
got = P.results([], days=100000)
row = next(x for x in got["items"] if x["key"] == live)
check("Results: each post has its estimate", row["estimate"] and row["estimate"]["at"] == "3h", row.get("estimate"))
check("Results: how good the guesses have been", [a["at"] for a in got["estimates"]] == ["1h", "3h", "6h", "12h", "1d"],
      got.get("estimates"))
check("the fits are worked out again when performance.json changes", E.refresh() and E.timing()["groups"] == 10)

print()
print("FAILED: " + ", ".join(failures) if failures else "PASSED")
sys.exit(1 if failures else 0)
