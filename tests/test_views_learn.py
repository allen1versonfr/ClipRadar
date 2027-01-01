"""
Phase 6 of docs/plans/clip-intelligence-primary.md: learning from views (docs/plans/learning-from-views.md §7, §8, §10).

  - which readings are samples: a Short's 7-day milestone only; late totals, older posts' one total, TikTok Content
    report totals, VOD and Segments uploads, gone / stopped / forgotten posts never; pct against earlier samples only
  - samples come from the ledger: a post linked in Phase 2 carries its moment's signals, labels and game; a version's
    edit settings and length come along; merged streamers count as one
  - the views model: fitted on samples, the self-check gate (noise stays off, a planted signal turns on), trust at 19,
    20, 60 and 100, the cap of 2.5 together with keeps and skips, Off giving today's shifts exactly, Forget refitting,
    explain()'s texts for each status
  - insights: the §7.3 bars (8 posts a side, 10 points, Holm), splits under the bars hidden, the wording rules, the
    "mostly" note, a platform note, edit settings only within one streamer and account, the false-alarm rate on 500
    accounts with nothing to find
  - best_times: windows wrapping midnight, not_enough, and scheduled posting reading it; the Schedule screen's
    read (6.12.1) never works anything out while a clip downloads or renders
  - learning never slows keeping or rendering a clip

  python tests/test_views_learn.py
"""

from __future__ import annotations

import json
import math
import os
import random
import sqlite3
import sys
import tempfile
import threading
import time
from ci_slack import limit  # noqa: E402  (6.12.2: room for a slow CI machine)

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
DATA = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402
import learning  # noqa: E402
import performance as P  # noqa: E402
import persist  # noqa: E402
import schedule  # noqa: E402
import viewslearn as V  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def wait_for(fn, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


DAY = 86400
T0 = time.mktime((2026, 11, 1, 12, 0, 0, 0, 0, -1))
TT, YT = "tiktok:ACCT", "youtube:CHAN"
FEAT = {k: 0.0 for k in learning.FEATURES}


def snap(m, views, t):
    return {"m": m, "views": views, "t": t, "age_h": 168 if m == "7d" else 1}


def perf_post(vid, at, views, platform="tiktok", account=TT, m="7d", **kw):
    clip = kw.pop("clip", {"streamer": "jason", "key": f"https://www.twitch.tv/videos/1|{vid}", "title_from": "said",
                           "score": 80, "feat": dict(FEAT, chat=1.0)})
    p = {"platform": platform, "video_id": vid, "account": account, "posted_at": at, "state": kw.pop("state", "done"),
         "snaps": [snap(m, views, at + 7 * DAY)] if m else [], "clip": clip}
    p.update(kw)
    return f"{platform}:{vid}", p


def write_perf(posts: dict, use: str = "off"):
    P.reset_cache()
    data = {"version": 1, "enabled": False, "use": use, "posts": posts,
            "accounts": {TT: {"platform": "tiktok", "name": "@clips"}, YT: {"platform": "youtube", "name": "Clips"}}}
    with open(os.path.join(DATA, "performance.json"), "w", encoding="utf-8") as f:
        json.dump(data, f)
    P.reset_cache()
    V.reset_cache()


def restart():
    ledger.stop(10)
    ledger.start(data_dir=DATA, roots=[], first_import=True, wait=20, network=False)
    wait_for(lambda: ledger.status()["import"]["state"] in ("done", "failed"))
    ledger.flush(30)
    V.reset_cache()


def sql(fn):
    ledger.write(fn)
    ledger.flush(10)
    V.reset_cache()


# ------------------------------------------------------------------------------------------------- 1. which readings

def t_which_readings():
    posts = {}
    # ten TikTok posts with a 7-day milestone, views rising: from the 6th on each beats all earlier ones
    for i in range(10):
        k, p = perf_post(f"m{i}", T0 + i * DAY, 100 * (i + 1))
        posts[k] = p
    # an older post found in Studio past its first week, with a huge total, earlier than all of them: never a sample,
    # and not in the others' baseline either
    k, p = perf_post("old", T0 - 30 * DAY, 10_000_000, m="life", old=True)
    posts[k] = p
    # a total read late (the 7-day window was missed)
    k, p = perf_post("late", T0 + 3.5 * DAY, 5, m="life")
    posts[k] = p
    # a post with only TikTok's Content report total
    k, p = perf_post("rep", T0 + 4.5 * DAY, None, m="", reports={"2026-12-16": {"views": 9, "t": T0 + 40 * DAY}})
    posts[k] = p
    # early milestones only
    k, p = perf_post("early", T0 + 5.5 * DAY, 3, m="3d")
    posts[k] = p
    # a VOD and a Segments upload with 7-day readings
    k, p = perf_post("vod1", T0 + 6.5 * DAY, 4, platform="youtube", account=YT, clip={"kind": "vod", "streamer": "jason"})
    posts[k] = p
    k, p = perf_post("seg1", T0 + 6.6 * DAY, 4, platform="youtube", account=YT, clip={"kind": "segment"})
    posts[k] = p
    # gone and stopped posts with a 7-day reading
    k, p = perf_post("gone", T0 + 7.5 * DAY, 1, state="gone")
    posts[k] = p
    k, p = perf_post("stop", T0 + 8.5 * DAY, 1, state="stopped")
    posts[k] = p
    write_perf(posts)
    restart()
    ss = V.samples()
    got = {s["k"] for s in ss}
    check("only Shorts' 7-day milestone readings are samples (5 of the 10, after the first 5 set the usual)",
          got == {f"tiktok:m{i}" for i in range(5, 10)}, sorted(got))
    c = sqlite3.connect(ledger.db_path())
    kinds = dict(c.execute("SELECT post_id, kind FROM readings WHERE post_id IN ('tiktok:old', 'tiktok:late', "
                           "'tiktok:rep')").fetchall())
    c.close()
    check("... the left-out readings are in the ledger as totals, not milestones",
          kinds == {"tiktok:old": "old_total", "tiktok:late": "late_total", "tiktok:rep": "report_total"}, kinds)
    by = {s["k"]: s for s in ss}
    check("an older post's late total isn't in the others' usual either (each beat all its earlier posts: 100%)",
          all(s["pct"] == 100 for s in ss), [s["pct"] for s in ss])
    s5 = by["tiktok:m5"]
    check("a sample carries its label: y 1 above the usual, w from 0.5 to 1", s5["y"] == 1.0 and s5["w"] == 1.0, s5)
    # ties count half; an ordinary post weighs 0.5
    pct = V.score_group([(i, f"k{i}", 100.0) for i in range(7)])
    check("ties count half: equal views is better than 50%", pct.get("k5") == 50.0 and pct.get("k6") == 50.0, pct)
    check("... and weighs 0.5 with y 0", V.label(50.0) == (0.0, 0.5))
    pct = V.score_group([(i, f"k{i}", float(i)) for i in range(70)])
    check("each post is against the newest 60 earlier ones", pct["k69"] == 100.0 and len(pct) == 65, len(pct))
    # forgetting the account takes its samples out
    P.forget(TT)
    ledger.flush(10)
    V.reset_cache()
    check("posts of a forgotten account are no longer samples", V.samples() == [], len(V.samples()))


# ------------------------------------------------------------------------------------------------- 2. from the ledger

def t_from_ledger():
    posts = {}
    for i in range(12):
        who = "jason" if i % 2 else "@jasonvod"
        k, p = perf_post(f"L{i}", T0 + i * DAY, 50 * (i + 3), clip={"streamer": who, "key": "", "title_from": "mood"})
        posts[k] = p
    # an old post with no clip key: linked to its moment by Phase 2's matcher
    k, p = perf_post("OLDLINK", T0 + 20 * DAY, 9999, clip={})
    posts[k] = p
    write_perf(posts)
    restart()

    def add(c):
        now = time.time()
        c.execute("INSERT INTO streams(stream_id, streamer, first_seen, last_seen) VALUES ('twitch:9', 'jason', ?, ?)",
                  (now, now))
        c.execute("""INSERT INTO moments(moment_id, stream_id, peak, streamer, game, title, reason, feat, decision,
                     first_seen) VALUES (900, 'twitch:9', 50, 'jason', 'VALORANT', 'Ace', 'Laughter; chat explodes',
                     ?, 'kept', ?)""", (json.dumps(dict(FEAT, laugh=0.9, chat=3.0)), now))
        c.execute("INSERT INTO labels(moment_id, label, by, at) VALUES (900, 'Funny', 'auto', ?)", (now,))
        c.execute('INSERT INTO versions(version_id, moment_id, platform, opts, start, "end", rendered_at) VALUES '
                  "('ver900', 900, 'tiktok', ?, 10, 37.5, ?)", (json.dumps({"layout": "split", "captions": True}), now))
        c.execute("UPDATE posts SET moment_id=900, version_id='ver900' WHERE post_id='tiktok:OLDLINK'")
        c.execute("INSERT INTO streamer_merges(name, kept, at) VALUES ('jasonvod', 'jason', ?)", (now,))
    sql(add)
    ss = V.samples()
    by = {s["k"]: s for s in ss}
    old = by.get("tiktok:OLDLINK")
    check("an old post linked to a moment in Phase 2 is a sample", old is not None, sorted(by))
    if old:
        check("... with its moment's signals, labels and game", old["f"] and old["f"]["laugh"] == 0.9
              and old["labels"] == ["Funny"] and old["game"] == "VALORANT", old)
        check("... and its version's edit settings and length", old["opts"].get("layout") == "split"
              and old["length"] == 27.5, (old["opts"], old["length"]))
    check("merged streamers count as one (jason and @jasonvod are both jason)",
          {s["streamer"] for s in ss} == {"jason"}, {s["streamer"] for s in ss})
    sp = [x for x in V._splits(ss) if x["kind"] == "streamer"]
    check("... so there's no jason-against-jasonvod split", sp == [], [x["name"] for x in sp])
    # a post without a moment still carries the signals performance.json kept with it
    k, p = perf_post("FEATONLY", T0 + 21 * DAY, 3)
    posts[k] = p
    write_perf(posts)
    restart()
    s = {x["k"]: x for x in V.samples()}.get("tiktok:FEATONLY")
    check("a post with no moment in the ledger keeps the signals performance.json has", s and s["f"]["chat"] == 1.0, s)
    # a ledger that can't be read gives no samples, not an error
    real = ledger._read_conn
    ledger._read_conn = lambda: (_ for _ in ()).throw(sqlite3.OperationalError("disk I/O error"))
    V.reset_cache()
    try:
        check("a ledger that can't be read: no samples, no error", V.samples() == [])
    finally:
        ledger._read_conn = real
        V.reset_cache()


# ------------------------------------------------------------------------------------------------- synthetic samples

def make(n, seed=0, signal=None, platform="tiktok", start=T0, hours=None, streamers=("jason", "meily", "sunny")):
    """n samples with random signals and a pct that's noise, or signal(sample, rng) -> pct."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        f = {k: rng.random() * 3 for k in learning.FEATURES}
        t = start + i * 3600 * (rng.choice(hours) if hours else 7)
        if hours:
            t = time.mktime(time.localtime(start + i * DAY)[:3] + (rng.choice(hours), 30, 0, 0, 0, -1))
        s = {"k": f"{platform}:{seed}:{i}", "key": "", "moment": i, "platform": platform,
             "account": TT if platform == "tiktok" else YT,
             "t": t, "views": 0, "f": f, "streamer": streamers[i % len(streamers)], "labels": [], "game": "",
             "opts": {}, "length": 15 + rng.random() * 40, "title_from": rng.choice(["said", "mood", "yours"]),
             "score": rng.randint(40, 99)}
        s["pct"] = float(signal(s, rng)) if signal else rng.random() * 100
        s["y"], s["w"] = V.label(s["pct"])
        out.append(s)
    return out


def relabel(ss, signal, setup, seed=0):
    """setup(i, sample) each sample, then give it a pct from signal(sample, rng)."""
    rng = random.Random(seed)
    for i, s in enumerate(ss):
        setup(i, s)
        s["pct"] = float(signal(s, rng))
        s["y"], s["w"] = V.label(s["pct"])
    return ss


def with_samples(ss):
    """Point viewslearn at these samples (and learning's views model at them too)."""
    V.samples = lambda: ss
    with learning._vlock:
        learning._vcache.update(samples=None, state=None, use=None)


REAL_SAMPLES = V.samples


def planted(s, rng):
    """Clips where chat reacted hard did better."""
    return (60 + rng.random() * 40) if s["f"]["chat"] > 2.0 else rng.random() * 60


# ------------------------------------------------------------------------------------------------- 3. the views model

def t_views_model():
    write_perf({}, use="little")
    # _fit on views samples, with the stronger smoothing
    ss = make(120, 1, planted)
    m = learning._fit(ss, learning.VIEWS_LAM)
    check("_fit learns from views samples (chat moves clips up)", m and m["w"][learning.FEATURES.index("chat")] > 0, m)
    weak = learning._fit(ss, 30.0)
    check("... and more smoothing shrinks the weights", abs(weak["w"][0]) <= abs(m["w"][0]) + 1e-9)
    # the gate: noise stays off, a planted signal turns on
    with_samples(make(120, 2))
    st = learning.views_state()
    check("the self-check keeps a model fitted on noise off", st["check"] and not st["passed"], st["check"])
    with_samples(make(120, 3, planted))
    st = learning.views_state()
    check("... and lets a planted signal on", st["passed"] and st["check"]["concordance"] >= learning.VIEWS_GATE,
          st["check"])
    check("... checked on the newest quarter (at least 8)", st["check"]["newest"] == 30, st["check"])
    # trust
    for n, want in ((19, 0.0), (20, 0.2), (60, 0.6), (100, 1.0), (150, 1.0)):
        with_samples(make(n, 4, lambda s, r: s["f"]["chat"] * 33))
        v = learning.views_summary()
        check(f"trust at {n} posts is {want}", math.isclose(v["trust"], want), v)
    # the shift: blended with keeps and skips, never past 2.5 together
    with_samples(make(100, 5, lambda s, r: 99.0 if s["f"]["chat"] > 1.5 else 1.0))
    P.set_use("more")
    learning.views_state()
    for i in range(40):     # a strong keep/skip model for "jason" that also loves chat
        f = dict(FEAT, chat=3.0 if i % 2 else 0.0)
        learning.record("jason", f"k{i}", f, "keep" if i % 2 else "skip")
    adj = learning.adjuster("jason")
    hot = [dict(FEAT, chat=x) for x in (0.0, 0.5, 3.0, 9.0, 30.0)]
    got = adj(hot)
    check("together the shifts never pass 2.5", all(abs(x) <= learning.MAX_SHIFT for x in got) and max(got) == 2.5, got)
    P.set_use("off")
    off = adj_off = learning.adjuster("jason")(hot)
    # today's formula, by hand
    m, prof = learning._model("jason")
    trust = min(1.0, m["n"] / learning.FULL_TRUST)
    base = min(0.9, max(0.1, m["keep_rate"]))
    import numpy as np
    X = np.array([[f.get(k, 0.0) for k in learning.FEATURES] for f in hot])
    today = [round(float(trust * learning.MAX_SHIFT * math.tanh(2.2 * (p - base))), 3) for p in learning._prob(m, X)]
    check("Off gives exactly the keep/skip shifts of before", off == today, (off, today))
    del adj_off
    # views alone, with no keep/skip model
    learning.forget("")
    check("nothing learned and views off: no adjuster", learning.adjuster("jason") is None)
    P.set_use("little")
    adj = learning.adjuster("jason")
    check("views alone move clips once on (A little: at most 1.5)", adj is not None
          and max(abs(x) for x in adj(hot)) <= 1.5 and max(adj(hot)) > 0.5, adj and adj(hot))
    # Forget refits: the samples go, so does the model
    with_samples([])
    learning.views_state()
    check("Forget refits: with no samples left, views move nothing", learning.adjuster("jason") is None)
    # explain() per status
    texts = {}
    for name, ss, use in (("off", make(60, 6, planted), "off"), ("not_enough", make(10, 7), "little"),
                          ("failed_check", make(120, 2), "little"), ("on", make(120, 3, planted), "little")):
        with_samples(ss)
        P.set_use(use)
        x = learning.explain("jason")["views"]
        texts[name] = x
        check(f"explain() says {name}", x["status"] == name, x)
    check("... 'on' names what it learned and the check", texts["on"]["learned"]
          and "coin toss is 50%" in texts["on"]["text"] and "% of its full effect" in texts["on"]["text"], texts["on"])
    check("... 'failed_check' says ranking doesn't use them, and learns nothing aloud",
          "doesn't use them" in texts["failed_check"]["text"] and not texts["failed_check"]["learned"])
    check("... 'not_enough' says how many so far", "(10 so far)" in texts["not_enough"]["text"], texts["not_enough"])
    check("... 'off' points at Settings › Views", "Settings › Views" in texts["off"]["text"])
    check("the method says views can't move a clip more than 2.5 points with keeps and skips",
          "can't move a clip more than 2.5 points" in learning.explain("")["method"])
    # describe() never works views out (the review screen mustn't wait)
    with learning._vlock:
        learning._vcache.update(samples=None, state=None, use=None)
    calls = []
    V.samples = lambda: calls.append(1) or []
    learning.describe("jason")
    check("describe() reads only what's known about views", calls == [], calls)
    V.samples = REAL_SAMPLES
    P.set_use("off")


# ------------------------------------------------------------------------------------------------- 4. insights

def t_insights():
    write_perf({})
    with_samples(make(19, 8, planted))
    x = V.insights(days=0)
    check("under 20 posts: not enough, nothing said", x["status"] == "not_enough" and x["items"] == [] and x["posts"] == 19)
    with_samples(make(150, 9, planted))
    x = V.insights(days=0)
    top = x["items"][0] if x["items"] else {}
    check("a planted pattern is a clear one, said first", top.get("kind") == "signal" and top.get("sure") == "clear"
          and top.get("text") == "Clips where chat reacted hard did better than the rest.", x["items"])
    check("... with both sides' numbers and counts", top.get("detail", "").startswith("Usually better than ")
          and f"{top['a']['n']} and {top['b']['n']} posts" in top["detail"], top)
    check("at most 3, and the fixed footer", len(x["items"]) <= 3 and x["footer"].startswith("These are patterns"))
    # the §7.3 bars on their own
    a, b = [90.0] * 7, [10.0] * 40
    t = V.test_splits([{"name": "x", "a": a, "b": b}])
    check("a side under 8 posts isn't tried, however big the difference", t == [], t)
    rng = random.Random(1)
    a = [55 + rng.random() * 2 for _ in range(400)]
    b = [47 + rng.random() * 2 for _ in range(400)]
    t = V.test_splits([{"name": "y", "a": a, "b": b}])
    check("8 points apart, however sure: not shown", t and t[0]["sure"] == "", t and (t[0]["ma"], t[0]["mb"]))
    check("Holm: adjusted p values keep their order and never go down",
          V.holm([0.01, 0.04, 0.03]) == [0.03, 0.06, 0.06], V.holm([0.01, 0.04, 0.03]))
    t = V.test_splits([{"name": "z", "a": [70.0 + 2 * i for i in range(10)], "b": [10.0 + 2 * i for i in range(10)]}])
    check("10 posts a side: at most an early sign, never clear", t and t[0]["sure"] == "early", t)
    # Open with the payoff: counted from what each post says of itself, under the same bars
    def opened(s, rng):
        return (70 if s["payoff"] else 25) + rng.random() * 30
    with_samples(relabel(make(60, 21), opened, lambda i, s: s.update(payoff=i % 3 == 0, streamer="")))
    got = [i for i in V.insights(days=0)["items"] if i["kind"] == "payoff"]
    check("opened with the payoff: said once there are enough each way", len(got) == 1 and got[0]["sure"] == "clear"
          and got[0]["text"] == "Clips that opened with the payoff did better than clips that played from their start.", got)
    with_samples(relabel(make(60, 21), opened, lambda i, s: s.update(payoff=i < 7, streamer="")))
    check("... and nothing with 7 of them", not [i for i in V.insights(days=0)["items"] if i["kind"] == "payoff"])
    with_samples(relabel(make(60, 21), lambda s, r: 90 if s["payoff"] else 10,
                         lambda i, s: s.update(payoff=True if i % 2 else None, streamer="")))
    check("... posts that don't say aren't counted as either", not [i for i in V.insights(days=0)["items"] if i["kind"] == "payoff"])
    # mostly: 70% of the better group one streamer's
    def mostly(s, rng):
        return 80 + rng.random() * 20 if s["streamer"] == "jason" and s["f"]["laugh"] > 2.0 else rng.random() * 60
    ss = make(150, 10, mostly, streamers=("jason", "jason", "jason", "meily"))
    with_samples(ss)
    x = V.insights(days=0)
    lines = [i["text"] for i in x["items"]]
    check("the obvious confounder is named: (mostly jason's clips)",
          any(t.endswith("(mostly jason's clips).") for t in lines if t.startswith("Clips where the streamer laughed")),
          lines)
    # a platform note: the pattern holds on TikTok, not on YouTube
    tt = make(150, 11, planted)
    yt = make(150, 12, platform="youtube")
    with_samples(tt + yt)
    x = V.insights(days=0)
    chat = [i for i in x["items"] if i["key"] == "signal:chat"]
    check("a pattern on one platform only says so: on TikTok", chat and chat[0]["text"].endswith(" on TikTok.")
          and chat[0]["platform"] == "tiktok", [i["text"] for i in x["items"]])
    x = V.insights(platform="tiktok", days=0)
    chat = [i for i in x["items"] if i["key"] == "signal:chat"]
    check("... and with TikTok picked, it goes without saying", chat and not chat[0]["text"].endswith("on TikTok."))
    # edit settings only within one streamer and one account
    def layout(s, rng):
        return 75 + rng.random() * 25 if s["opts"]["layout"] == "split" else rng.random() * 50
    ss = relabel(make(80, 13, streamers=("jason",)), layout,
                 lambda i, s: s.update(opts={"layout": "split" if i % 2 else "full"}))
    with_samples(ss)
    x = V.insights(days=0)
    lay = [i for i in x["items"] if i["kind"] == "setting"]
    check("an edit setting is compared within one streamer and account, and says whose clips",
          lay and lay[0]["text"].startswith("For jason's clips on @clips, layout ") and "did better" in lay[0]["text"],
          [i["text"] for i in x["items"]])
    spread = relabel(make(80, 14, streamers=tuple(f"s{i}" for i in range(8))), layout,
                     lambda i, s: s.update(opts={"layout": "split" if i % 2 else "full"}))
    check("... and a setting spread over streamers with few posts each isn't compared at all",
          not [x for x in V._splits(spread) if x["kind"] == "setting"])
    # History's splits: labels and games
    def funny(s, rng):
        return 75 + rng.random() * 25 if "Funny" in s["labels"] else rng.random() * 50
    ss = relabel(make(120, 15), funny, lambda i, s: s.update(labels=["Funny"] if i % 2 == 0 else ["Rage"],
                                                              game="VALORANT" if i % 5 else "Just Chatting"))
    with_samples(ss)
    x = V.insights(days=0)
    check("labels are a split (History's analytics panel)", any(i["text"] == "Funny moments did better than the rest."
                                                                 for i in x["items"]), [i["text"] for i in x["items"]])
    check("games are too", any(s["kind"] == "game" for s in V._splits(ss)))


def t_wording():
    names = {"tt:A": "@clips"}
    kinds = [{"kind": "signal", "words": w} for _k, w in V.SIGNALS]
    kinds += [{"kind": "length", "words": "under 30 s", "other": "longer ones"},
              {"kind": "length", "words": "under 20 s", "other": "20 to 30 s ones"}]
    kinds += [{"kind": "title", "words": w} for w in V.TITLE_WORDS.values()]
    kinds += [{"kind": "grade"}, {"kind": "streamer", "who": "nova"}, {"kind": "label", "words": "Funny"},
              {"kind": "game", "words": "VALORANT"},
              {"kind": "setting", "who": "nova", "account": "tt:A", "title": "Layout", "words": "Cam + game"}]
    bad = []
    for sp in kinds:
        for better in (True, False):
            t = V._sentence(sp, better, names)
            low = t.lower()
            if any(b in low for b in V.BANNED) or ("did better" not in t and "did worse" not in t) or "—" in t:
                bad.append(t)
    check("every sentence a template makes: past tense, never about cause, no banned words", not bad, bad)
    check("the footer has no banned words either", not any(b in V.FOOTER.lower() for b in V.BANNED if b != "make "))
    check("the detail always has both sides' numbers and counts",
          V._detail(64.2, 41, 38, 33) == "Usually better than 64% of your posts, against 41% for the rest · 38 and 33 posts")
    g = [{"streamer": "a"}] * 7 + [{"streamer": "b"}] * 3
    check("mostly at 70%", V._mostly(g) == "a" and V._mostly(g[1:]) == "", (V._mostly(g), V._mostly(g[1:])))


def t_false_alarms():
    """§10.4: 500 accounts whose views have nothing to do with their clips: a clear pattern on under 5% of them, an
    early sign on under 25%."""
    clear = early = 0
    t0 = time.time()
    for acc in range(500):
        ss = make(60, 1000 + acc)
        with_samples(ss)
        x = V.insights(days=0)
        sures = {i["sure"] for i in x["items"]}
        clear += "clear" in sures
        early += bool(sures)
    check(f"no cry wolf: clear on {clear / 5:.1f}% of 500 accounts with nothing to find (under 5%)", clear < 25, clear)
    check(f"... any sign on {early / 5:.1f}% (under 25%)", early < 125, early)
    print(f"  (500 accounts in {time.time() - t0:.1f} s)")


# ------------------------------------------------------------------------------------------------- 5. best times

def t_best_times():
    write_perf({})
    late = lambda s, rng: (70 + rng.random() * 30) if time.localtime(s["t"]).tm_hour in (22, 23, 0) else rng.random() * 50  # noqa: E731
    with_samples(make(200, 20, late, hours=list(range(24))))
    b = V.best_times("tiktok")
    w = b["windows"][0] if b["windows"] else {}
    check("the best window can wrap midnight (22:00 to 01:00)", b["basis"] == "yours" and w.get("start") == 22
          and w.get("end") == 1, b["windows"])
    check("24 hours for the chart, an hour with no posts is None", len(b["hours"]) == 24
          and all(h["pct"] is None for h in b["hours"] if h["n"] == 0))
    with_samples(make(19, 21, late, hours=list(range(24))))
    b = V.best_times("tiktok")
    check("under 20 posts: not enough, no windows", b["basis"] == "not_enough" and b["windows"] == [] and b["n"] == 19)
    with_samples(make(200, 22, hours=list(range(24))))
    b = V.best_times("tiktok")
    check("no window past the early-sign bar: not enough, no windows", b["basis"] == "not_enough" and not b["windows"], b)
    check("another platform's posts don't count", V.best_times("youtube")["n"] == 0)
    # scheduled posting reads it
    with_samples(make(200, 20, late, hours=list(range(24)), platform="youtube"))
    P.hand_to_schedule()
    s = schedule.suggested_times("shorts")
    check("scheduled posting's suggested times are best_times (Shorts asks for YouTube's)",
          s["basis"] == "yours" and s["windows"] == V.best_times("youtube")["windows"], s)
    schedule.set_suggester(None)


def t_schedule_best_times():
    """6.12.1: the Schedule screen's best times: both platforms worked out when idle; while busy only what's kept."""
    write_perf({})
    late = lambda s, rng: (70 + rng.random() * 30) if time.localtime(s["t"]).tm_hour in (22, 23, 0) else rng.random() * 50  # noqa: E731
    ss = make(200, 20, late, hours=list(range(24))) + make(30, 23, late, hours=list(range(24)), platform="youtube")
    with_samples(ss)
    V._cache.update(samples=ss, memo={})          # as samples() leaves it, so answers are kept
    tests_run = [0]
    real = V.test_splits
    V.test_splits = lambda splits: (tests_run.__setitem__(0, tests_run[0] + 1), real(splits))[1]
    try:
        busy = P.schedule_best_times(True)
        check("busy with nothing kept: no tests run, both None, later", tests_run[0] == 0 and busy["later"]
              and busy["tiktok"] is None and busy["shorts"] is None, busy)
        idle = P.schedule_best_times(False)
        check("idle: TikTok and Shorts (YouTube's) worked out", not idle["later"] and idle["tiktok"]["basis"] == "yours"
              and idle["tiktok"]["windows"] == V.best_times("tiktok")["windows"]
              and idle["shorts"]["n"] == 30, idle)
        tests_run[0] = 0
        busy = P.schedule_best_times(True)
        check("busy once they're kept: the same answers, no tests run", tests_run[0] == 0 and not busy["later"]
              and busy["tiktok"] == idle["tiktok"] and busy["shorts"] == idle["shorts"], busy)
        V._cache.update(memo={})                   # the samples changed: what was kept is gone
        check("busy after the samples changed: later again", P.schedule_best_times(True)["later"])
    finally:
        V.test_splits = real
        V.reset_cache()


# ------------------------------------------------------------------------------------------------- 6. never in the way

def t_never_slows_keep_or_render():
    """Keeping a clip (learning.record, the ledger hook, the live sessions' adjusters) and a render finishing (the
    ledger hook) never read or fit anything of views, and a keep costs the same with views on as off."""
    write_perf({}, use="more")
    with_samples(make(120, 3, planted))
    learning.views_state()
    calls, running, most = [], [0], [0]
    guard = threading.Lock()

    def slow():
        # counts reads running at once: one after another is fine (a keep may start the next once the last ended),
        # two at once would mean the guard in learning._refresh_views doesn't hold
        with guard:
            running[0] += 1
            most[0] = max(most[0], running[0])
            calls.append(threading.current_thread().name)
        time.sleep(0.5)
        with guard:
            running[0] -= 1
        return make(120, 3, planted)
    V.samples = slow
    pr = {"workdir": DATA, "source": "https://www.twitch.tv/videos/1", "streamer": "jason"}
    d = {"id": 1, "start": 10.0, "end": 30.0, "peak": 20.0, "feat": dict(FEAT, chat=1.0), "title": "x"}

    def keep_path():
        ledger.decision(pr, d, "keep")
        learning.record("jason", ledger.moment_key(pr, d), d["feat"], "keep")
        learning.adjuster("jason")              # what _refresh_live_learning does for each live session
    keep_path()
    time.sleep(0.05)
    t0 = time.perf_counter()
    for _ in range(50):
        keep_path()
    on = (time.perf_counter() - t0) / 50 * 1000
    ledger.version_done({"id": "r1", "status": "done", "learn_key": "x|1", "opts": {}})
    check("keeping and a render finishing never wait on views (no read or fit on their thread)",
          on < limit(100), f"{on:.1f} ms a keep")
    wait_for(lambda: not learning._vcache["busy"], 10)
    during = list(calls)        # the reads the keeps started (Settings › Views reads on its own request, below)
    # the same keep with views off. 6.24.0: a keep flushes its file to the disk twice, and that was most of what was timed:
    # with the disk busy for one half of the test it failed (112 ms against 31). Now the flush is left out, on and off take
    # turns, each is its middle keep, and what a keep writes is counted, which no slow disk can change
    took, wrote = {"more": [], "off": []}, {"more": 0, "off": 0}
    real_sync, real_write = os.fsync, persist.write_json
    use_now = [""]

    def write(*a, **k):
        if threading.current_thread() is threading.main_thread():
            wrote[use_now[0]] += 1
        return real_write(*a, **k)
    os.fsync = lambda fd: None
    try:
        for _ in range(5):
            for use in ("more", "off"):
                persist.write_json = real_write
                P.set_use(use)
                V.samples = slow if use == "more" else (lambda: [])
                use_now[0], persist.write_json = use, write
                for _ in range(10):
                    t0 = time.perf_counter()
                    keep_path()
                    took[use].append((time.perf_counter() - t0) * 1000)
                wait_for(lambda: not learning._vcache["busy"], 10)
    finally:
        os.fsync, persist.write_json = real_sync, real_write
    on, off = (sorted(took[u])[len(took[u]) // 2] for u in ("more", "off"))
    check(f"a keep costs the same with views on ({on:.2f} ms) as off ({off:.2f} ms), within {limit(5):.0f} ms", on - off < limit(5),
          (on, off))
    check("and writes the same files", wrote["more"] == wrote["off"] > 0, wrote)
    # the adjuster with views in it costs well under a millisecond a clip
    P.set_use("more")
    with_samples(make(120, 3, planted))
    learning.views_state()
    adj = learning.adjuster("jason")
    feats = [dict(FEAT, chat=random.random() * 3) for _ in range(200)]
    t0 = time.perf_counter()
    adj(feats)
    ms = (time.perf_counter() - t0) * 1000
    check(f"ranking 200 moments with views costs {ms:.1f} ms (under {limit(20):.0f})", ms < limit(20), ms)
    V.samples = REAL_SAMPLES
    P.set_use("off")
    check("the reads the keeps started ran off the keep's thread", during and threading.main_thread().name not in during, during)
    check("and never two at once", most[0] == 1, (most[0], len(calls)))


def main():
    ledger.start(data_dir=DATA, roots=[], first_import=True, wait=20, network=False)
    try:
        for t in (t_which_readings, t_from_ledger, t_views_model, t_insights, t_wording, t_false_alarms, t_best_times, t_schedule_best_times,
                  t_never_slows_keep_or_render):
            print(f"--- {t.__name__}", flush=True)
            V.samples = REAL_SAMPLES
            try:
                t()
            except Exception as e:      # noqa: BLE001
                import traceback
                traceback.print_exc()
                check(f"{t.__name__} ran", False, repr(e))
    finally:
        ledger.stop(10)
    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
