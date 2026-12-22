"""
6.15.0 (F4 of docs/plans/clip-intelligence-future.md): callbacks and running jokes (src/callbacks.py).

  - a phrase a streamer comes back to on different streams is found, with its moments oldest first
  - not found: said on one stream only, on the same stream uploaded twice or linked (live and VOD), on nearly every
    stream (how they talk), by another streamer too, or made of everyday words
  - a History row links to other streams' moments only, Review's to earlier streams' only
  - "words in quotes" searches them in a row
  - a streamer with 5,000 moments among 50,000 is answered in a couple of seconds, and from memory after that

  python tests/test_callbacks.py
"""

from __future__ import annotations

import os
import random
import sqlite3
import sys
import tempfile
import time
from ci_slack import limit  # noqa: E402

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

import callbacks  # noqa: E402
import history  # noqa: E402
import ledger  # noqa: E402

failures = []
DAY = 86400
T0 = time.mktime((2026, 11, 1, 20, 0, 0, 0, 0, -1))
SRC = "https://www.twitch.tv/videos/29000000%02d"


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def open_ledger(data):
    ledger.start(data_dir=data, roots=[], first_import=True, wait=20, network=False)
    end = time.time() + 20
    while time.time() < end and ledger.status()["import"]["state"] not in ("done", "failed"):
        time.sleep(0.05)
    ledger.flush(30)


def write(data, streams, moments, links=()):
    """streams: (id, streamer, day, source); moments: (id, stream, second, words)"""
    open_ledger(data)
    ledger.stop(10)
    c = sqlite3.connect(os.path.join(data, "ledger.db"))
    who = {s[0]: s[1] for s in streams}
    with c:
        c.executemany("INSERT INTO streams(stream_id, platform, streamer, source, started_at, duration, first_seen, last_seen) "
                      "VALUES (?, 'twitch', ?, ?, ?, 9000, 1, 1)", [(s, w, src, T0 + d * DAY) for s, w, d, src in streams])
        c.executemany('INSERT INTO moments(moment_id, stream_id, start, "end", peak, streamer, title, words, first_seen) '
                      "VALUES (?,?,?,?,?,?,?,?,1)",
                      [(m, s, t, t + 20, t + 10, who[s], f"moment {m}", w) for m, s, t, w in moments])
        c.executemany("INSERT INTO moment_aliases(alias, moment_id, at) VALUES (?,?,1)",
                      [(f"k:{next(x[3] for x in streams if x[0] == s)}|{t + 10}", m) for m, s, t, _w in moments[:40]])
        c.executemany("INSERT INTO moment_links(a, b, how, origin, at) VALUES (?,?,'test','test',1)", links)
    c.close()
    open_ledger(data)


def t_found():
    streams = [(f"s{i}", "jason", i, SRC % i) for i in range(12)] + [("o1", "meily", 3, SRC % 90)]
    # every stream has its own ordinary talk and the same greeting
    own = ["zebra lantern", "copper violin", "maple ladder", "frozen anchor", "velvet hammer", "silent orchard", "paper dragon",
           "yellow harbor", "broken compass", "marble engine", "crimson basket", "hollow trumpet"]
    moments = [(i + 1, f"s{i}", 100, f"purple gang assemble right now and look at the {own[i]} over there") for i in range(12)]
    moments += [
        (20, "s1", 500, "dude the Barrel Monster is back in the kitchen"),
        (21, "s4", 600, "I swear to you the barrel monster ate my sandwich"),
        (22, "s9", 700, "not the barrel monster again bro please"),
        # one stream only
        (23, "s2", 900, "my cousin tractor is outside"), (24, "s2", 2000, "cousin tractor came back"),
        # another streamer says it too
        (25, "s3", 900, "that was a triple kill"), (26, "s5", 900, "another triple kill"), (27, "o1", 900, "triple kill baby"),
        # everyday words
        (28, "s3", 1500, "you know what I mean right"), (29, "s6", 1500, "you know what I mean though"),
        # one moment, live and as the VOD, linked by the ledger
        (30, "s7", 900, "rubber ducky championship tonight"), (31, "s8", 900, "rubber ducky championship tonight"),
    ]
    write(DATA, streams, moments, [(30, 31)])
    r = callbacks.running("jason")
    by = {p["phrase"]: p for p in r["phrases"]}
    check("a phrase said on three streams is a running joke", by.get("barrel monster", {}).get("streams") == 3, list(by))
    check("its first and last time are those streams'", by["barrel monster"]["first"] == T0 + DAY and by["barrel monster"]["last"] == T0 + 9 * DAY,
          by["barrel monster"])
    check("the greeting said on every stream isn't one", not any("purple" in p or "gang" in p for p in by), list(by))
    check("said on one stream only: not one", not any("tractor" in p for p in by), list(by))
    check("said by another streamer too: not theirs", "triple kill" not in by, list(by))
    check("everyday words aren't one", not any("mean" in p.split() or "know" in p.split() for p in by), list(by))
    check("one stream seen twice isn't coming back", not any("ducky" in p for p in by), list(by))
    ln = callbacks.of_moment(21)["links"]
    check("a row links to the other streams' moments, newest first",
          [x["phrase"] for x in ln] == ["barrel monster"] and [m["moment_id"] for m in ln[0]["moments"]] == [22, 20], ln)
    check("... at their second", ln[0]["moments"][0]["link"] == SRC % 9 + "?t=0h11m40s", ln[0]["moments"][0])
    check("a moment with no running joke has none", callbacks.of_moment(23) == {"links": []} and callbacks.of_moment(999) == {"links": []})
    pr = {"streamer": "Jason", "source": SRC % 4, "clips": [{"id": 1, "peak": 610, "start": 600, "end": 620,
                                                            "words": "I swear to you the barrel monster ate my sandwich"},
                                                           {"id": 2, "peak": 110, "start": 100, "end": 120, "words": "nothing here"}]}
    got = callbacks.in_project(pr)
    check("Review's callback names earlier streams only", list(got) == ["hype:1"] and [m["moment_id"] for m in got["hype:1"][0]["moments"]] == [20], got)
    check("Review without a streamer: nothing, no error", callbacks.in_project({"clips": [{"id": 1}]}) == {})
    q = lambda s: [x["moment_id"] for x in history.query({"q": s, "streamer": "jason"})["rows"]]      # noqa: E731
    check("words in quotes are searched in a row", sorted(q('"monster ate"')) == [21] and q('"monster barrel"') == [], q('"monster ate"'))
    try:
        callbacks.running("")
        check("no streamer: said so", False)
    except ValueError:
        check("no streamer: said so", True)
    ledger.stop(10)


def t_speed():
    rnd = random.Random(4)
    words = [f"w{i}x" for i in range(3000)]
    data = tempfile.mkdtemp(prefix="vc_test_")
    streams = [(f"s{i}", f"streamer{i % 10}", i, f"https://www.twitch.tv/videos/{2900001000 + i}") for i in range(500)]
    write(data, streams, [(i + 1, f"s{i % 500}", i, " ".join(rnd.choices(words, k=30))) for i in range(50_000)])
    t = time.perf_counter()
    r = callbacks.running("streamer3")
    first = time.perf_counter() - t
    t = time.perf_counter()
    callbacks.running("streamer3")
    again = time.perf_counter() - t
    check(f"5,000 moments of 50,000 in under {limit(3):.0f} s ({first:.2f} s)", first < limit(3) and r["streams"] == 50, first)
    check(f"... and from memory after that ({again * 1000:.0f} ms)", again < limit(0.1), again)
    ledger.stop(10)


t_found()
t_speed()
print("PASSED" if not failures else f"FAILED ({len(failures)}): {failures}")
sys.exit(1 if failures else 0)
