"""
6.11.0, Phase 5 of docs/plans/clip-intelligence-primary.md: History (src/history.py, ledger labels, schema 4).

  - search finds what was said, not only titles; each filter (stage, streamer, game, account, date, label)
  - labels: found ones from detection; yours added; one you take off stays off when the labels are worked out again
  - each row's family (versions, posts), best number (better than N%, else the score), and the source link at its second
  - Kept, never posted; Did well, never posted elsewhere; the stage counts
  - Posted before (Review) fires on the same moment and on a re-upload of the stream, and not on a different moment of
    the same stream
  - the analytics panel hides groups under 8 posts and says a group differs only past §7's rules
  - match suggestions confirmed or rejected, and Which streamer?, stay as answered when the matcher runs again
  - saved questions; a moment's score out of 100 is kept (schema 4)
  - the 100 ms budget at 50,000 moments for every History query

  python tests/test_history.py
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
import tempfile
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
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import history  # noqa: E402
import ledger  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False


def wait_for(fn, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


def start(data, roots=()):
    ledger.start(data_dir=data, roots=list(roots), first_import=True, wait=20, network=False)
    wait_for(lambda: ledger.status()["import"]["state"] in ("done", "failed"))
    ledger.flush(30)


NUMS: dict = {}
history._numbers = lambda: NUMS            # the posts' views and "better than N%" (performance.json), set by each test

DAY = 86400
DEC1 = time.mktime((2026, 12, 1, 20, 0, 0, 0, 0, -1))
TT, YT = "tiktok:A", "youtube:Y"
WORDS_1 = "no way he actually jumped off the roof into the pool chat did you see that"
SRC = "https://www.twitch.tv/videos/2900000100"
RE_SRC = "https://www.youtube.com/watch?v=reupload001"


# ------------------------------------------------------------------------------------------------- data

def build(data):
    """Three streams (jason's VOD, the same stream uploaded again to YouTube, meily's VALORANT stream), seven moments,
    their versions and posts."""
    start(data)
    ledger.stop(10)
    c = sqlite3.connect(os.path.join(data, "ledger.db"))
    now = time.time()
    with c:
        for sid, who, src, at, dur, plat in (("twitch:2900000100", "jason", SRC, DEC1, 7200, "twitch"),
                                              ("youtube:reupload001", "jason", RE_SRC, DEC1 + DAY, 7200, "youtube"),
                                              ("twitch:2900000300", "meily", "https://www.twitch.tv/videos/2900000300",
                                               DEC1 + 10 * DAY, 3600, "twitch")):
            c.execute("INSERT INTO streams(stream_id, platform, streamer, source, started_at, duration, first_seen, "
                      "last_seen) VALUES (?,?,?,?,?,?,?,?)", (sid, plat, who, src, at, dur, now, now))
        c.execute("INSERT INTO stream_aliases(alias, stream_id, at) VALUES (?,?,?)",
                  ("dir:" + ledger._norm_path(os.path.join(data, "re")), "youtube:reupload001", now))
        rows = [
            # id, stream, peak, title, reason, words, game, decision, quality, feat
            (1, "twitch:2900000100", 100, "He jumped", "Laughter; chat explodes; LUL ×20", WORDS_1, "Just Chatting", "kept", 81,
             {"laugh": 0.9}),
            (2, "twitch:2900000100", 500, "Quiet bit", "Chat confused; chat spike; ??? ×9", "what is this even about", "",
             "skipped", 40, {}),
            (3, "twitch:2900000100", 900, "Shouting match", "Screaming; volume jump", "stop it stop it right now", "",
             "kept", 72, {"scream": 0.8}),
            (4, "twitch:2900000100", 1300, "Never posted", "Chat spike; WTF ×7", "the dragon took the whole base", "", "kept",
             90, {}),
            (5, "twitch:2900000300", 200, "Clutch ace", "Chat explodes; clutch ×12", "one versus four and he wins it",
             "VALORANT", "kept", 88, {}),
            (6, "twitch:2900000300", 800, "Talking to chat", "Chat spike; volume jump", "chat what do you think should i do",
             "VALORANT", "", 55, {}),
            (7, "twitch:2900000300", 1500, "Rendered only", "Loud moment", "okay okay okay", "VALORANT", "kept", 60, {}),
        ]
        for mid, sid, peak, title, reason, words, game, dec, q, feat in rows:
            who = "meily" if sid == "twitch:2900000300" else "jason"
            c.execute("""INSERT INTO moments(moment_id, stream_id, start, "end", peak, streamer, game, title, reason, words,
                         score, feat, decision, first_seen, quality) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (mid, sid, peak - 10, peak + 15, peak, who, game, title, reason, words, 4.0,
                       json.dumps(feat), dec, now, q))
            src = SRC if sid == "twitch:2900000100" else "https://www.twitch.tv/videos/2900000300"
            c.execute("INSERT INTO moment_aliases(alias, moment_id, at) VALUES (?,?,?)", (f"k:{src}|{peak}", mid, now))
        for vid, mid, plat, opts in (("v1", 1, "tiktok", {"layout": "split"}), ("v1y", 1, "youtube", {"layout": "full"}),
                                     ("v3", 3, "tiktok", {"layout": "split"}), ("v5", 5, "tiktok", {"layout": "square"}),
                                     ("v7", 7, "tiktok", {"layout": "split"})):
            c.execute('INSERT INTO versions(version_id, moment_id, platform, opts, start, "end", rendered_at, title) '
                      'VALUES (?,?,?,?,?,?,?,?)', (vid, mid, plat, json.dumps(opts), 0, 25, DEC1 + 2 * DAY, f"render {vid}"))

        def post(pid, plat, acct, mid, vid, at, ms=("7d",)):
            c.execute("INSERT INTO posts(post_id, platform, video_id, account, posted_at, moment_id, version_id, "
                      "first_seen, kind) VALUES (?,?,?,?,?,?,?,?, 'short')", (pid, plat, pid, acct, at, mid, vid, at))
            for m in ms:
                c.execute("INSERT INTO readings(post_id, milestone, t, views, kind) VALUES (?,?,?,?, 'milestone')",
                          (pid, m, at + 7 * DAY, 1000))
        post("tiktok:P1", "tiktok", TT, 1, "v1", DEC1 + 3 * DAY)
        post("youtube:P1y", "youtube", YT, 1, "v1y", DEC1 + 3 * DAY)
        post("tiktok:P3", "tiktok", TT, 3, "v3", DEC1 + 4 * DAY, ms=("1d",))       # a week not measured yet: Posted
        post("tiktok:P5", "tiktok", TT, 5, "v5", DEC1 + 12 * DAY)
        # an old post with no streamer (Which streamer?) and one with a suggestion
        c.execute("INSERT INTO posts(post_id, platform, video_id, posted_at, caption, first_seen, kind) VALUES "
                  "('tiktok:OLD1', 'tiktok', 'OLD1', ?, 'insane clip #silkyclips', ?, 'short')", (DEC1, DEC1))
        c.execute("INSERT INTO posts(post_id, platform, video_id, posted_at, caption, first_seen, kind) VALUES "
                  "('tiktok:OLD2', 'tiktok', 'OLD2', ?, 'he jumped off the roof lol', ?, 'short')", (DEC1, DEC1))
        c.execute("DELETE FROM imports WHERE what='labels'")
    c.close()
    NUMS.clear()
    NUMS.update({"tiktok:P1": {"views": 41200, "pct": 91}, "youtube:P1y": {"views": 900, "pct": 40},
                 "tiktok:P3": {"views": 300, "pct": 20}, "tiktok:P5": {"views": 18000, "pct": 88}})
    start(data)

    def suggest(c):     # after the matcher's own first run, which clears the suggestions it didn't make
        for t in ("1", "4"):
            c.execute("INSERT INTO matches(post_id, level, target, confidence, evidence, state, by, at) VALUES "
                      "('tiktok:OLD2', 'moment', ?, 'low', '{\"rule\": \"caption_only\"}', 'suggested', 'auto', ?)",
                      (t, time.time()))
    ledger.write(suggest)


def ids(r):
    return [x["moment_id"] for x in r["rows"]]


# ------------------------------------------------------------------------------------------------- tests

def t_search_and_filters():
    q = history.query
    check("search finds words that were said, not only titles", ids(q({"q": "roof pool"})) == [1], ids(q({"q": "roof pool"})))
    check("search finds a title", ids(q({"q": "clutch ace"})) == [5])
    check("the last word is a prefix (typing)", 4 in ids(q({"q": "drag"})))
    check("search finds a streamer and a game", set(ids(q({"q": "meily"}))) == {5, 6, 7} and set(ids(q({"q": "valorant"}))) == {5, 6, 7})
    check("search with nothing to search for finds nothing, without an error", q({"q": "!!!"})["total"] == 0)
    check("streamer filter", set(ids(q({"streamer": "Jason"}))) == {1, 2, 3, 4})
    check("game filter", set(ids(q({"game": "VALORANT"}))) == {5, 6, 7})
    check("account filter", set(ids(q({"account": YT}))) == {1} and set(ids(q({"account": TT}))) == {1, 3, 5})
    check("date filter (the stream's day)", set(ids(q({"since": "2026-12-05"}))) == {5, 6, 7}
          and set(ids(q({"until": "2026-12-02"}))) == {1, 2, 3, 4})
    r = q({})
    check("stages: tracked, posted (week not measured), rendered, kept, skipped, found",
          r["stages"] == {"found": 1, "kept": 1, "rendered": 1, "posted": 1, "tracked": 2, "skipped": 1}, r["stages"])
    check("stage filter", ids(q({"stages": ["skipped"]})) == [2] and set(ids(q({"stages": "posted,tracked"}))) == {1, 3, 5})
    kept = q(history.BUILT_IN[0]["filters"])
    check("Kept, never posted: kept or rendered, never posted", set(ids(kept)) == {4, 7}, ids(kept))
    dw = q(history.BUILT_IN[1]["filters"])
    check("Did well, never posted elsewhere: above usual and on one platform only", ids(dw) == [5], ids(dw))
    check("newest stream first, in the order things happened", ids(q({})) == [5, 6, 7, 1, 2, 3, 4], ids(q({})))
    check("best: posted by better than N%, then the rest by score", ids(q({"sort": "best"})) == [1, 5, 3, 4, 7, 6, 2],
          ids(q({"sort": "best"})))
    row = next(x for x in q({})["rows"] if x["moment_id"] == 1)
    check("a row's family: its versions and posts", [v["version_id"] for v in row["versions"]] == ["v1", "v1y"]
          and {p["post_id"] for p in row["posts"]} == {"tiktok:P1", "youtube:P1y"}, row)
    check("a posted row's best is its best post against your usual", row["best"] == {"by": "pct", "pct": 91, "views": 41200,
                                                                                      "post_id": "tiktok:P1"}, row["best"])
    r4 = next(x for x in q({})["rows"] if x["moment_id"] == 4)
    check("an unposted row's best is its score, and says so", r4["best"] == {"by": "score", "score": 90}, r4["best"])
    check("the link to the source is at that second", row["link"] == "https://www.twitch.tv/videos/2900000100?t=0h1m30s",
          row["link"])
    check("where it sits in the stream", row["start"] == 90 and row["stream"]["duration"] == 7200)
    p = q({}, offset=2, limit=2)
    check("pages: offset and limit, with the total", ids(p) == [7, 1] and p["total"] == 7, ids(p))
    full = q({})["stages"]
    check("each stage chip keeps its count while a stage is picked", q({"stages": ["skipped"]})["stages"] == full
          and q({"stages": ["skipped"], "streamer": "jason"})["stages"] == q({"streamer": "jason"})["stages"],
          q({"stages": ["skipped"]})["stages"])
    check("best, a page across where the compared ones end", ids(q({"sort": "best"}, offset=2, limit=2)) == [3, 4],
          ids(q({"sort": "best"}, offset=2, limit=2)))
    jb = {"sort": "best", "streamer": "jason"}
    check("best with a filter, page by page", ids(q(jb)) == [1, 3, 4, 2] and ids(q(jb, offset=1, limit=2)) == [3, 4]
          and ids(q(jb, offset=3, limit=2)) == [2], [ids(q(jb)), ids(q(jb, offset=1, limit=2))])
    check("newest with a filter, page by page", ids(q({"streamer": "jason"}, offset=1, limit=2)) == [2, 3])
    check("a stage with a filter", ids(q({"stages": ["kept"], "streamer": "jason"})) == [4]
          and ids(q({"stages": ["found"]})) == [6], ids(q({"stages": ["kept"], "streamer": "jason"})))
    # what a moment's stage comes from is kept between queries; a write to the ledger must be seen at once
    q({})
    ledger.write(lambda c: c.execute(
        "INSERT INTO posts(post_id, platform, video_id, account, posted_at, moment_id, first_seen, kind) VALUES "
        "('tiktok:P4', 'tiktok', 'P4', ?, ?, 4, ?, 'short')", (TT, DEC1 + 5 * DAY, DEC1 + 5 * DAY)))
    st = next(x["stage"] for x in q({})["rows"] if x["moment_id"] == 4)
    ledger.write(lambda c: c.execute("DELETE FROM posts WHERE post_id='tiktok:P4'"))
    st2 = next(x["stage"] for x in q({})["rows"] if x["moment_id"] == 4)
    check("a new post shows on the next query (nothing stale kept)", (st, st2) == ("posted", "kept"), (st, st2))
    check("unknown filters are dropped", history.norm_filters({"stages": ["nope"], "sort": "x", "since": "soon"})["stages"] == []
          and history.norm_filters({"sort": "x"})["sort"] == "new")


def t_labels():
    def labels(mid):
        return [lb["label"] for r in history.query({})["rows"] if r["moment_id"] == mid for lb in r["labels"]]
    check("found labels: laughter is Funny", "Funny" in labels(1), labels(1))
    check("chat confused is Awkward", "Awkward" in labels(2), labels(2))
    check("screaming is Rage", "Rage" in labels(3), labels(3))
    check("chat shocked is Unexpected", "Unexpected" in labels(4), labels(4))
    check("a game, and chat reacting to a play, is Gameplay", "Gameplay" in labels(5), labels(5))
    check("the streamer talking to chat while chat spikes is Chat interaction", "Chat interaction" in labels(6), labels(6))
    check("Just Chatting isn't Gameplay", "Gameplay" not in labels(1), labels(1))
    check("label filter", set(ids(history.query({"label": "Funny"}))) == {1})
    out = history.remove_label(1, "Funny")
    check("taking a label off", "Funny" not in [x["label"] for x in out["labels"]], out)

    def again(c):
        c.execute("DELETE FROM imports WHERE what='labels'")
        ledger._label_all(c)
        ledger._label(c, 1)
    ledger.write(again)
    check("a label you took off stays off when labels are worked out again", "Funny" not in labels(1), labels(1))
    out = history.add_label(1, "  drama ")
    check("your own label", "drama" in [x["label"] for x in out["labels"]]
          and next(x for x in out["labels"] if x["label"] == "drama")["by"] == "you", out)
    out = history.add_label(3, "DRAMA")
    check("a label is spelled the way it already is", "drama" in [x["label"] for x in out["labels"]], out)
    out = history.add_label(1, "funny")
    check("putting a found label back makes it yours", {"label": "Funny", "by": "you"} in out["labels"], out)
    check("an empty label is refused", raises(lambda: history.add_label(1, "   ")))
    check("a moment that isn't there", raises(lambda: history.add_label(999, "x"), KeyError))
    f = history.facets()
    check("facets list labels with counts", any(x["label"] == "drama" and x["moments"] == 2 for x in f["labels"]), f["labels"])
    check("facets: streamers, games, accounts", [s["name"] for s in f["streamers"]] == ["jason", "meily"]
          and f["games"][0]["game"] == "VALORANT" and {a["key"] for a in f["accounts"]} == {TT, YT},
          f)
    check("the label rules", ledger.auto_labels("Chat spike; LOL ×2", {}, "") == []
          and ledger.auto_labels("Chat spike; LOL ×9", {}, "") == ["Funny"]
          and ledger.auto_labels("", '{"laugh": 0.7}', "Fortnite") == ["Funny", "Gameplay"]
          and ledger.auto_labels("Awkward moment", "not json", "IRL") == ["Awkward"])


def t_posted_in():
    pr = {"source": SRC, "streamer": "jason", "workdir": os.path.join(DATA, "orig"),
          "clips": [{"id": 1, "peak": 100, "words": WORDS_1}, {"id": 2, "peak": 500, "words": WORDS_1},
                    {"id": 4, "peak": 1300}], "gems": []}
    out = history.posted_in(pr, now=DEC1 + 30 * DAY)
    check("Posted before: the same moment", out.get("hype:1", {}).get("how") == "same"
          and out["hype:1"]["text"].startswith("Posted on 4 Dec, 41k views (TikTok)"), out)
    check("not on a different moment of the same stream, even with the same words", "hype:2" not in out, out)
    check("not on a moment never posted", "hype:4" not in out, out)
    re_pr = {"source": RE_SRC, "streamer": "jason", "workdir": os.path.join(DATA, "elsewhere"),
             "clips": [{"id": 1, "peak": 4000, "words": [{"word": w} for w in WORDS_1.split()]},
                       {"id": 2, "peak": 4100, "words": "something else entirely was said here by someone"}], "gems": []}
    out = history.posted_in(re_pr, now=DEC1 + 30 * DAY)
    check("Posted before: a re-upload of the stream, by its words", out.get("hype:1", {}).get("how") == "reupload"
          and "another upload of this stream" in out["hype:1"]["text"], out)
    check("other words on the re-upload say nothing", "hype:2" not in out, out)
    same_dir = dict(re_pr, workdir=os.path.join(DATA, "re"))
    re_moment = dict(pr, clips=[{"id": 9, "peak": 4200, "words": WORDS_1}])
    check("a clip whose stream is the posted one's says nothing by words", "hype:9" not in history.posted_in(re_moment), "")
    check("the re-upload's own folder is still another stream", "hype:1" in history.posted_in(same_dir))
    check("no clips, nothing", history.posted_in({"clips": []}) == {})


def t_analytics():
    a = history.analytics({})
    check("the panel counts the posts of the filtered moments that have a number", a["posts"] == 4 and a["median"] == 64, a)
    check("every group is under 8 posts: none is shown, each is listed as not enough yet",
          all(not s["groups"] for s in a["splits"]) and any(s["few"] for s in a["splits"]), a["splits"])
    check("edit settings wait for one streamer", a["settings_need_streamer"] is True)
    a = history.analytics({"streamer": "jason"})
    check("with one streamer, edit settings are split", not a["settings_need_streamer"]
          and any(s["kind"] == "setting:layout" for s in a["splits"]), a["splits"])
    # §7 rules, on their own
    s = history._split({"Funny": [90] * 12, "Rage": [55, 45] * 6, "Awkward": [80] * 7}, "label", "Label")
    g = {x["name"]: x for x in s["groups"]}
    check("8 posts or more are shown; fewer are listed as not enough yet", set(g) == {"Funny", "Rage"}
          and s["few"] == [{"name": "Awkward", "posts": 7}], s)
    check("a group far from 50 and past chance (Holm) is said to differ", g["Funny"]["differs"] == "above"
          and g["Funny"]["median"] == 90, g)
    check("a group near 50 doesn't differ", g["Rage"]["differs"] == "", g)
    s = history._split({"A": [62, 62, 62, 62, 62, 40, 40, 40]}, "label", "Label")
    check("12 points from 50 on 8 posts, 5 of them above: chance, not said to differ", s["groups"][0]["differs"] == "", s)
    s = history._split({"A": [58] * 30}, "label", "Label")
    check("past chance but under 10 points from 50: not said to differ", s["groups"][0]["differs"] == "", s)
    s = history._split({"A": [10] * 9, "B": [90] * 9, "C": [52, 48] * 5}, "label", "Label")
    check("below your usual, too", {x["name"]: x["differs"] for x in s["groups"]} == {"A": "below", "B": "above", "C": ""}, s)


def t_confirm():
    tc = history.to_confirm()
    sug = {s["post_id"]: s for s in tc["suggestions"]}
    check("match suggestions to confirm, with the moment they'd be", set(sug) == {"tiktok:OLD2"}
          and {o["target"] for o in sug["tiktok:OLD2"]["options"]} == {"1", "4"}
          and sug["tiktok:OLD2"]["options"][0]["evidence"] == "Only the caption matches", tc["suggestions"])
    check("Which streamer?: posts with nothing to go on, by hashtag", tc["which"]["posts"] == 1
          and tc["which"]["groups"][0]["tag"] == "silkyclips", tc["which"])
    check("facets count what's to confirm", history.facets()["to_confirm"] == 2)
    history.confirm("tiktok:OLD2", "moment", "4", "rejected")
    history.confirm("tiktok:OLD2", "moment", "1", "confirmed")
    ledger.match_posts(wait=True)
    c = sqlite3.connect(ledger.db_path())
    states = dict(c.execute("SELECT target, state FROM matches WHERE post_id='tiktok:OLD2'").fetchall())
    mid = c.execute("SELECT moment_id FROM posts WHERE post_id='tiktok:OLD2'").fetchone()[0]
    c.close()
    check("a confirmed match links the post; a rejected one stays rejected after the matcher runs again",
          states == {"1": "confirmed", "4": "rejected"} and mid == 1, (states, mid))
    check("answered suggestions leave the list", not history.to_confirm()["suggestions"])
    check("the moment's family now has the post", "tiktok:OLD2" in {p["post_id"] for r in history.query({})["rows"]
                                                                    if r["moment_id"] == 1 for p in r["posts"]})
    out = history.assign(["tiktok:OLD1"], "@Silky")
    ledger.match_posts(wait=True)
    c = sqlite3.connect(ledger.db_path())
    who = c.execute("SELECT streamer FROM posts WHERE post_id='tiktok:OLD1'").fetchone()[0]
    c.close()
    check("Which streamer?: given in bulk, kept after the matcher runs", out["assigned"] == 1 and who == "silky", who)
    check("a name that isn't a streamer's is refused", raises(lambda: history.assign(["tiktok:OLD1"], "a b")))
    check("a bad level or state is refused", raises(lambda: history.confirm("x", "post", "1", "confirmed"))
          and raises(lambda: history.confirm("x", "moment", "abc", "confirmed")))


def t_questions():
    qs = history.questions()
    check("two built-in questions", [q["id"] for q in qs] == ["kept_unposted", "did_well"])
    qs = history.save_question("Jason's funny ones", {"streamer": "jason", "label": "Funny", "junk": 1})
    mine = [q for q in qs if not q["built_in"]]
    check("a question saved and pinned, its filters cleaned", len(mine) == 1 and mine[0]["pinned"]
          and mine[0]["filters"]["streamer"] == "jason" and "junk" not in mine[0]["filters"], mine)
    check("kept in the data folder", os.path.exists(os.path.join(DATA, "history.json")))
    check("the same name twice is refused", raises(lambda: history.save_question("jason's FUNNY ones", {})))
    check("a built-in name is refused", raises(lambda: history.save_question("Kept, never posted", {})))
    check("no name is refused", raises(lambda: history.save_question("  ", {})))
    qs = history.save_question("Renamed", {"streamer": "meily"}, qid=mine[0]["id"])
    check("a question changed", [q["name"] for q in qs if not q["built_in"]] == ["Renamed"])
    qs = history.remove_question(mine[0]["id"])
    check("a question removed", all(q["built_in"] for q in qs))
    check("removing one that isn't there", raises(lambda: history.remove_question("nope"), KeyError))


def t_quality_kept():
    """Schema 4: a moment's score out of 100 (Review's) comes from project.json."""
    data = tempfile.mkdtemp(prefix="vc_hist_")
    root = os.path.join(data, "projects")
    wd = os.path.join(root, "v1")
    os.makedirs(wd)
    json.dump({"source": SRC, "title": "t", "streamer": "jason", "local": False, "platform": "twitch", "kind": "vod"},
              open(os.path.join(wd, "meta.json"), "w", encoding="utf-8"))
    json.dump({"v": 1, "video": "sig", "source": SRC, "title": "t", "streamer": "jason",
               "clips": [{"id": 1, "start": 90, "end": 110, "peak": 100, "kind": "hype", "title": "a", "reason": "Laughter",
                          "score": 4.2, "quality": 73, "feat": {"laugh": 0.9}, "words": []}],
               "gems": [], "removed": [], "book": {}}, open(os.path.join(wd, "project.json"), "w", encoding="utf-8"))
    start(data, [root])
    c = sqlite3.connect(os.path.join(data, "ledger.db"))
    q = c.execute("SELECT quality FROM moments").fetchall()
    lb = c.execute("SELECT label, by FROM labels").fetchall()
    v = c.execute("PRAGMA user_version").fetchone()[0]
    c.close()
    ledger.stop(10)
    check("the current schema", v == ledger.SCHEMA, v)
    check("a moment's score out of 100 is kept", q == [(73.0,)], q)
    check("a moment is labelled as it's written", lb == [("Funny", "auto")], lb)


def t_picks():
    """6.14.0: why a clip was skipped and the version that found it, from the clip's own file and from the hook."""
    import learning
    data = tempfile.mkdtemp(prefix="vc_hist_")
    root = os.path.join(data, "projects")
    wd = os.path.join(root, "v1")
    os.makedirs(wd)
    json.dump({"source": SRC, "title": "t", "streamer": "jason", "local": False, "platform": "twitch", "kind": "vod"},
              open(os.path.join(wd, "meta.json"), "w", encoding="utf-8"))
    clips = [{"id": i, "start": i * 100 - 10, "end": i * 100 + 10, "peak": i * 100, "kind": "hype", "title": f"c{i}",
              "score": 4, "quality": 60, "feat": {"laugh": 0.9}, "words": [], "foundBy": "6.14.0",
              "state": "kept" if i <= 15 else "skipped"} for i in range(1, 21)]
    clips[19]["skipWhy"] = "context"
    clips.append(dict(clips[0], id=30, peak=9000, start=8990, end=9010, manual=True, state="kept"))
    clips.append(dict(clips[0], id=31, peak=9500, start=9490, end=9510, foundBy="6.15.0"))

    def save():
        json.dump({"v": 1, "video": "sig", "source": SRC, "title": "t", "streamer": "jason", "clips": clips, "gems": [],
                   "removed": [], "book": {}}, open(os.path.join(wd, "project.json"), "w", encoding="utf-8"))
    save()
    start(data, [root])
    p = history.analytics({})["picks"]
    check("picks: a reason is counted, and skips without one", p["reasons"] == [{"label": "Needs context", "n": 1}]
          and p["unsaid"] == 4, p)
    check("picks: a version with 20 decisions gets a share; one with fewer, and clips you added, don't",
          p["versions"] == [{"name": "6.14.0", "decided": 20, "kept": 75}] and p["few"] == [{"name": "6.15.0", "decided": 1}], p)
    check("picks: follow the filters, but not the stage", history.analytics({"streamer": "nobody"})["picks"]["versions"] == []
          and history.analytics({"stages": "skipped"})["picks"]["versions"] == p["versions"])
    row = next(r for r in history.query({"stages": "skipped"})["rows"] if r["title"] == "c20")
    check("a row says why it was skipped and what found it", row["skip_why"] == "Needs context" and row["found_by"] == "6.14.0", row)
    pr = {"workdir": wd, "source": SRC, "streamer": "jason"}
    ledger.decision(pr, dict(clips[16], skipWhy="cut"), "why")
    ledger.flush(10)
    rows = lambda: {r["title"]: r["skip_why"] for r in history.query({})["rows"]}        # noqa: E731
    check("a reason given after the skip is added to it", rows()["c17"] == learning.REASONS["cut"], rows()["c17"])
    ledger.decision(pr, dict(clips[16]), "undo")
    ledger.flush(10)
    check("... and goes when the clip is back to review", rows()["c17"] == "")
    ledger.decision(pr, dict(clips[16], skipWhy="cut", state="todo"), "why")
    ledger.flush(10)
    r17 = next(r for r in history.query({})["rows"] if r["title"] == "c17")
    check("a reason tapped after undoing the skip changes nothing", r17["skip_why"] == "" and r17["stage"] == "found", r17)
    ledger.stop(10)


def t_migrate_from_3():
    """A schema 3 ledger (6.9.0, 6.10.0) opens as 4, keeps what's in it, and reads the folders again for the score."""
    data = tempfile.mkdtemp(prefix="vc_hist_")
    c = sqlite3.connect(os.path.join(data, "ledger.db"))
    for m in ledger.MIGRATIONS[:3]:
        m(c)
    now = time.time()
    c.execute("INSERT INTO streams(stream_id, first_seen, last_seen) VALUES ('twitch:1', ?, ?)", (now, now))
    c.execute("INSERT INTO moments(stream_id, peak, title, reason, first_seen) VALUES ('twitch:1', 5, 'kept me', "
              "'Screaming', ?)", (now,))
    c.execute("INSERT INTO imports(what, sig, at, kind) VALUES ('dir:x', 'abc', ?, 'dir')", (now,))
    c.commit()
    c.close()
    start(data)
    c = sqlite3.connect(os.path.join(data, "ledger.db"))
    v = c.execute("PRAGMA user_version").fetchone()[0]
    kept = c.execute("SELECT title, quality FROM moments").fetchall()
    sig = c.execute("SELECT sig FROM imports WHERE what='dir:x'").fetchone()[0]
    lb = c.execute("SELECT label FROM labels").fetchall()
    c.close()
    ledger.stop(10)
    check("3 to the current one keeps the moments", v == ledger.SCHEMA and kept == [("kept me", None)], (v, kept))
    check("... reads the folders again", sig == "", sig)
    check("... and labels what was there", lb == [("Rage",)], lb)
    import updater
    check("the rollback table knows the current schema", updater.ledger_schema(updater.VERSION) == ledger.SCHEMA)


def t_status_line():
    real = ledger.status
    try:
        for imp, want in (({"state": "running", "done": 3, "total": 9}, "Reading your project folders: 3 of 9."),
                          ({"state": "running", "done": 9, "total": 9}, "Finishing reading your project folders"),
                          ({"state": "done", "done": 9, "total": 9}, "")):
            ledger.status = lambda imp=imp: {"mode": "ok", "import": imp}
            got = history._status_line()
            check(f"status line while {imp['state']} {imp['done']}/{imp['total']}", got.startswith(want) and bool(got) == bool(want), got)
    finally:
        ledger.status = real


def t_off():
    ledger.stop(10)
    old = ledger._state.get("path")
    ledger._state["path"] = os.path.join(tempfile.mkdtemp(), "none.db")
    try:
        r = history.query({})
        check("no ledger: History is empty, not an error", r["total"] == 0 and r["rows"] == [])
        check("no ledger: facets and analytics are empty", history.facets()["moments"] == 0 and history.analytics({})["posts"] == 0)
        check("no ledger: Posted before says nothing", history.posted_in({"clips": [{"id": 1, "peak": 1}]}) == {})
        check("no ledger: labels can't be written, and it says so", raises(lambda: history.add_label(1, "x"), ledger.Unavailable))
    finally:
        ledger._state["path"] = old


def make_big(data):
    """A ledger of 50,000 moments over 500 streams of 40 streamers, 8,000 renders, 6,000 posts with a week of views and
    1,500 old ones with no streamer."""
    start(data)
    ledger.stop(10)
    c = sqlite3.connect(os.path.join(data, "ledger.db"))
    rnd = random.Random(7)
    now = time.time()
    words = ["clutch", "insane", "chat", "pog", "what", "no", "way", "ace", "dragon", "boss", "laugh", "scream"]
    reasons = ["Laughter; chat explodes; LUL ×12", "Screaming; volume jump", "Chat confused; ??? ×8", "Chat spike; WTF ×6",
               "Loud moment"]
    games = ["VALORANT", "Just Chatting", "Fortnite", ""]
    with c:
        c.executemany("INSERT INTO streams(stream_id, streamer, started_at, duration, source, platform, first_seen, "
                      "last_seen) VALUES (?,?,?,?,?,?,?,?)",
                      [(f"twitch:{s}", f"streamer{s % 40}", now - s * 3600, 10000,
                        f"https://www.twitch.tv/videos/{3000000000 + s}", "twitch", now, now) for s in range(500)])
        c.executemany("""INSERT INTO moments(moment_id, stream_id, kind, start, "end", peak, streamer, game, title, reason,
                         words, decision, quality, first_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      [(i + 1, f"twitch:{i % 500}", "hype", i % 9000, i % 9000 + 20, i % 9000 + 10,
                        f"streamer{(i % 500) % 40}", games[i % 4], f"moment {i} {words[i % 12]}", reasons[i % 5],
                        " ".join(words[(i * k) % 12] for k in range(1, 30)) + f" w{i}",
                        ("kept", "skipped", "")[i % 3], rnd.randint(20, 99), now) for i in range(50_000)])
        c.executemany("INSERT INTO labels(moment_id, label, by, removed, at) VALUES (?,?,'auto',0,?)",
                      [(i + 1, ("Funny", "Rage", "Awkward", "Unexpected", "Gameplay")[i % 5], now) for i in range(50_000)])
        c.executemany('INSERT INTO versions(version_id, moment_id, platform, opts, start, "end", rendered_at) '
                      'VALUES (?,?,?,?,?,?,?)', [(f"v{i}", i * 6 + 1, "tiktok", '{"layout": "split"}', 0, 25, now)
                                                 for i in range(8000)])
        posts = [(f"tiktok:{i}", "tiktok", str(i), "tiktok:A" if i % 2 else "youtube:Y", now - i * 600, i * 6 + 1,
                  f"v{i}", now) for i in range(6000)]
        c.executemany("INSERT INTO posts(post_id, platform, video_id, account, posted_at, moment_id, version_id, "
                      "first_seen, kind) VALUES (?,?,?,?,?,?,?,?, 'short')", posts)
        c.executemany("INSERT INTO readings(post_id, milestone, t, views, kind) VALUES (?, '7d', ?, ?, 'milestone')",
                      [(p[0], now, 1000) for p in posts])
        c.executemany("INSERT INTO posts(post_id, platform, video_id, posted_at, caption, first_seen, kind) VALUES "
                      "(?, 'tiktok', ?, ?, ?, ?, 'short')", [(f"tiktok:old{i}", f"old{i}", now, f"clip #tag{i % 30}", now)
                                                             for i in range(1500)])
        c.execute("INSERT INTO imports(what, sig, at, kind) VALUES ('labels', ?, ?, 'labels') ON CONFLICT(what) DO UPDATE "
                  "SET sig=excluded.sig", (str(ledger.LABEL_RULES), now))
    c.close()
    NUMS.clear()
    NUMS.update({p[0]: {"views": rnd.randint(100, 90000), "pct": rnd.randint(0, 100)} for p in posts})
    start(data)
    return now


def t_speed():
    """§4.3: any History query under 100 ms at 50,000 moments."""
    now = make_big(tempfile.mkdtemp(prefix="vc_hist_"))
    qs = {"all, newest": lambda: history.query({}),
          "all, best": lambda: history.query({"sort": "best"}),
          "search words": lambda: history.query({"q": "dragon boss"}),
          "search a rare word": lambda: history.query({"q": "w49999"}),
          "one streamer": lambda: history.query({"streamer": "streamer7"}),
          "a label": lambda: history.query({"label": "Funny"}),
          "an account": lambda: history.query({"account": TT}),
          "a date": lambda: history.query({"since": time.strftime("%Y-%m-%d", time.localtime(now - 5 * DAY))}),
          "Kept, never posted": lambda: history.query(history.BUILT_IN[0]["filters"]),
          "Did well, never posted elsewhere": lambda: history.query(history.BUILT_IN[1]["filters"]),
          "a later page": lambda: history.query({}, offset=40_000),
          "facets": history.facets,
          "analytics, everything": lambda: history.analytics({}),
          "analytics, one streamer": lambda: history.analytics({"streamer": "streamer7"}),
          "to confirm": history.to_confirm}
    for name, q in qs.items():
        q()
        # cold: the first query after the ledger was written works out what History keeps between queries
        for cold in (True, False):
            times = []
            for _ in range(3):
                if cold:
                    history._cache.clear()
                t0 = time.perf_counter()
                out = q()
                times.append((time.perf_counter() - t0) * 1000)
            ms = min(times)     # the best of three: other work on the PC (or a shared CI runner) only adds time
            how = "after a write" if cold else "again"
            check(f"{name}, {how}, under {limit(100):.0f} ms at 50,000 moments ({ms:.1f} ms)", ms < limit(100) and bool(out), ms)
    r = history.query({"q": "w49999"})
    check("search finds the rare word among 50,000", [x["moment_id"] for x in r["rows"]] == [50_000], r["rows"][:1])
    check("a page is 100 rows", len(history.query({})["rows"]) == 100)
    ledger.stop(10)


def main():
    build(DATA)
    try:
        t_search_and_filters()
        t_status_line()
        t_labels()
        t_posted_in()
        t_analytics()
        t_confirm()
        t_questions()
    finally:
        ledger.stop(10)
    t_off()
    t_quality_kept()
    t_picks()
    t_migrate_from_3()
    t_speed()
    print("PASSED" if not failures else f"FAILED ({len(failures)}): {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
