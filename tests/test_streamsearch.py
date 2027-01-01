"""
6.76.0: the search of whole streams (src/streamsearch.py), on made-up project folders.

  - filled from transcripts, YouTube's captions, chat.json and chat.session.json; who wrote a message is never kept, nor
    who they wrote to, nor a sub notice's text
  - filling again reads only what changed; a longer transcript replaces the old one; chat stays when its file goes
  - a VOD and its Export VOD are one stream; a project that's removed, or a streamer forgotten, leaves the results at once,
    and its lines after; an unplugged drive removes nothing
  - stopped part way, the next fill finishes; a damaged file is made again
  - phrases, said or chat, streamer (merged names too), dates, going on from where it stopped, odd text
  - a search answers within 200 ms on a year of streams, and stops looking in time when there's more
  - filling in its own process doesn't hold up a thread like the recorder's

  python tests/test_streamsearch.py
"""

from __future__ import annotations

import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from ci_slack import limit  # noqa: E402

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
import streamers  # noqa: E402
import streamsearch as ss  # noqa: E402

failures = []
DAY = 86400
DEC1 = time.mktime((2026, 12, 1, 20, 0, 0, 0, 0, -1))
ROOT = os.path.join(WORK, "projects")


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def words(text, start=0.0):
    return [{"start": start + i * 0.4, "end": start + i * 0.4 + 0.3, "word": w} for i, w in enumerate(text.split())]


def write(wd, name, data):
    os.makedirs(wd, exist_ok=True)
    with open(os.path.join(wd, name), "w", encoding="utf-8") as f:
        json.dump(data, f)


def project(name, streamer, day, said=None, covered=None, chat=None, session=None, captions=None, **meta):
    wd = os.path.join(ROOT, name)
    write(wd, "meta.json", dict({"source": f"https://www.twitch.tv/videos/{abs(hash(name)) % 10**9 + 10**9}", "streamer": streamer,
                                 "title": f"Stream {name}", "duration": 3600, "started_at": DEC1 + day * DAY}, **meta))
    if said is not None:
        write(wd, "transcripts.json", {"video": "x", "tx": {"small|en": {"words": said, "covered": covered or [[0, 3600]]}}})
    if captions is not None:
        write(wd, "youtube.json", {"words": captions})
    if chat is not None:
        write(wd, "chat.json", {"comments": chat})
    if session is not None:
        write(wd, "chat.session.json", session)
    return wd


def msg(t, text, who="SecretName", **notice):
    return {"content_offset_seconds": t, "commenter": {"display_name": who}, "message": dict({"body": text}, **notice)}


def titles(r):
    return [s["title"].removeprefix("Stream ") for s in r["streams"]]


def texts(r):
    return ["".join(x["text"]) for s in r["streams"] for x in s["lines"]]


def raw():
    c = sqlite3.connect(ss.db_path())
    try:
        return [x[0] for x in c.execute("SELECT text FROM lines")]
    finally:
        c.close()


# ------------------------------------------------------------------------------------------------- filling
A = project("a", "jason", 1, said=words("no way he jumped off the roof. chat did you see that?", 100), covered=[[0, 900]],
            chat=[msg(104, "HE JUMPED off @SecretFriend lol"), msg(105, "SecretSub subscribed", user_notice_params={"msg-id": "sub"}),
                  msg(106, "cheer100 nice roof", bits_spent=100)])
B = project("b", "meily", 2, captions=words("the roof is on fire", 50), session=[[61, "fire fire", "SecretOther", ""], [60, "roof", "x", ""]])
C = project("c", "jasontv", 3, said=words("nothing about a jump here", 10))
E = project("a_export", "jason", 1, said=words("no way he jumped off the roof.", 100), covered=[[0, 90]], cleaned_from=A)
LIVE = project("live", "jason", 4, said=words("roof of a live session"), live=True)
ledger.start(data_dir=DATA, roots=[ROOT], first_import=True, wait=20, network=False)
ledger.flush(30)

check("everything new is read in: a VOD and its Export VOD are one stream, a live session's folder is left out", ss.fill(pace=0) == 3)
everything = " ".join(raw())
check("no one's name is in the index", "Secret" not in everything and "jumped off @…" in everything.lower().replace("JUMPED", "jumped"), everything)
check("a sub notice isn't a message; cheering is", "subscribed" not in everything and "nice roof" in everything)
check("nothing changed: nothing is read again", ss.fill(pace=0) == 0)
r = ss.search("roof")
check("newest stream first, said and chat together, in time order", titles(r) == ["b", "a"]
      and [x["where"] for x in r["streams"][0]["lines"]] == ["said", "chat"], r)
a = ss.search("roof", streamer="jason")["streams"][0]
check("a stream's facts, and how much was heard", a["streamer"] == "jason" and a["heard"] == 900 and a["length"] == 3600 and a["video"] is False, a)
check("the words found are marked, and the link goes to that second", a["lines"][0]["text"] == ["no way he jumped off the ", "roof", "."]
      and a["lines"][0]["link"].endswith("t=0h1m40s"), a["lines"][0])
check("captions count as all of it heard", ss.search("fire")["streams"][0]["heard"] == 3600)

# ------------------------------------------------------------------------------------------------- what's searched
check("separate words are found anywhere in the line", titles(ss.search("roof jumped")) == ["a"])
check("a phrase only in that order", titles(ss.search('"off the roof"')) == ["a"] and titles(ss.search('"roof the off"')) == [])
check("curly quotes are quotes; a phrase and a word go together", titles(ss.search("“he jumped” way")) == ["a"])
check("whole words", titles(ss.search("jump")) == ["c"])
check("said only, chat only", texts(ss.search("fire", where="said")) == ["the roof is on fire"] and texts(ss.search("fire", where="chat")) == ["fire fire"])
check("one streamer", titles(ss.search("roof", streamer="meily")) == ["b"])
streamers.merge(["jasontv"], "jason")
check("a merged name counts as its streamer", titles(ss.search("jump", streamer="jason")) == ["c"])
check("dates, both ends included", titles(ss.search("roof", since="2026-12-03")) == ["b"] and titles(ss.search("roof", until="2026-12-02")) == ["a"]
      and titles(ss.search("roof", since="2026-12-02", until="2026-12-03")) == ["b", "a"])
odd = ['"', '""', "*", "AND", "roof AND", "roof*", 'roof"', "text:roof", "(", "^roof", "-", "_", "NEAR(a b)", "'; DROP TABLE lines;", "", "\x00"]
try:
    got = {q: titles(ss.search(q)) for q in odd}
    check("odd text is only text", got['"'] == got["*"] == got[""] == got["_"] == [] and got["roof*"] == got['roof"'] == ["b", "a"], got)
except Exception as e:      # noqa: BLE001
    check("odd text is only text", False, repr(e))

# ------------------------------------------------------------------------------------------------- kept current
write(A, "transcripts.json", {"video": "x", "tx": {"small|en": {"words": words("no way he jumped off the roof. and then the zebra came in", 100), "covered": [[0, 1800]]},
                                                   "base|en": {"words": words("wrong words"), "covered": [[0, 30]]}}})
check("a longer transcript takes the old one's place", ss.fill(pace=0) == 1 and titles(ss.search("zebra")) == ["a"]
      and ss.search("zebra")["streams"][0]["heard"] == 1800 and sum("jumped off the roof" in x for x in raw()) == 1)
check("its chat wasn't read again or lost", texts(ss.search("nice", where="chat")) == ["cheer100 nice roof"])
os.remove(os.path.join(B, "chat.session.json"))
ss.fill(pace=0)
check("chat stays when its file goes (opening a video again deletes it)", texts(ss.search("fire", where="chat")) == ["fire fire"])
with open(os.path.join(B, "youtube.json"), "w") as f:
    f.write("{broken")
ss.fill(pace=0)
check("an unreadable file keeps the old lines or none, and isn't tried over and over", ss.fill(pace=0) == 0)


class Stop(Exception):
    pass


many = project("many", "jason", 5, chat=[msg(i, f"pog number{i}") for i in range(1800)])
steps = [0]


def stop():
    steps[0] += 1
    if steps[0] > 2:
        raise Stop


try:
    ss.fill(pace=0, between=stop)
except Stop:
    pass
check("stopped part way: none of it shows", titles(ss.search("number5")) == [] and any("number5" == x[4:] for x in raw()))
ss.fill(pace=0)
check("the next fill finishes it, with nothing left over", titles(ss.search("number1799")) == ["many"] and sum("pog" in x for x in raw()) == 1800)
pog = ss.search("pog")["streams"][0]
check("one busy chat shows a few lines and where to go on", len(pog["lines"]) == ss.PER_STREAM and pog["more"]["chat"])
m = ss.more_lines("pog", pog["id"], "chat", pog["more"]["chat"])
check("the next lines follow on", m["lines"][0]["t"] == ss.PER_STREAM and len(m["lines"]) == ss.PAGE and m["more"])

# ------------------------------------------------------------------------------------------------- removal
shutil.rmtree(C)
ss.sweep()
check("a removed project leaves the results at once", titles(ss.search("jump")) == [])
ss.fill(pace=0)
check("and its lines after", not any("nothing about" in x for x in raw()))
away = ROOT + "_unplugged"
os.rename(ROOT, away)
ss.fill(pace=0)
check("a drive that isn't plugged in removes nothing", titles(ss.search("zebra")) == ["a"])
os.rename(away, ROOT)
shutil.rmtree(A)
ss.sweep()
check("the VOD removed, its Export VOD still there: still found", titles(ss.search("zebra")) == ["a"])
streamers.forget("meily", history=True)
check("a forgotten streamer's streams are gone", titles(ss.search("roof", where="said")) == ["a"])
ss.fill(pace=0)
check("and stay gone, though the folder is there", os.path.isdir(B) and titles(ss.search("roof", streamer="meily")) == [])

with open(ss.db_path(), "r+b") as f:
    f.write(b"not a database" * 400)
for suffix in ("-wal", "-shm"):
    if os.path.exists(ss.db_path() + suffix):
        os.remove(ss.db_path() + suffix)
try:
    ss.safe(ss.search, "pog")
    check("a damaged index says so", False)
except RuntimeError as e:
    check("a damaged index says so", "again" in str(e), e)
ss.fill(pace=0)
check("and is made again", titles(ss.search("pog")) == ["many"])

# ------------------------------------------------------------------------------------------------- its own process
project("byprocess", "jason", 6, said=words("a narwhal appears"), chat=[msg(i, f"message {i} " + "word " * 12) for i in range(60_000)])


def late(seconds):
    """How late a thread that wants to run every 20 ms gets to, at worst but for one in a hundred."""
    out, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        t = time.monotonic()
        time.sleep(0.02)
        out.append(time.monotonic() - t - 0.02)
    return sorted(out)[int(len(out) * 0.99)] * 1000


alone = late(3)
with open(os.path.join(DATA, "locations.json"), "w") as f:
    json.dump({"projects": ROOT}, f)
ss._run["looked"] = False
th = threading.Thread(target=ss.look)
th.start()
beside = late(3)
running = th.is_alive()
th.join(120)
print(f"    20 ms ticks, late at worst: {alone:.1f} ms alone, {beside:.1f} ms beside a fill")
check("the app's own process fills it", titles(ss.search("narwhal")) == ["byprocess"], ss.status())
check("a thread like the recorder's isn't held up", running and beside < limit(alone + 30), (alone, beside, running))
check("then it's ready", ss.status()["state"] == "ready" and ss.status()["streams"] == 3, ss.status())

# ------------------------------------------------------------------------------------------------- a year of streams
c = ss._connect(write=True)
rng = random.Random(1)
vocab = [f"w{i}" for i in range(4000)]
weights = [1 / (i + 1) for i in range(4000)]
bag = rng.choices(vocab, weights, k=400_000)
YEAR, LINES = 1500, 200
t0 = time.time()
with ss._tx(c):
    for n in range(YEAR):
        parts = []
        for k in (0, 1):
            part = c.execute("INSERT INTO parts(n) VALUES (?)", (LINES,)).lastrowid
            parts.append(part)
            at = rng.randrange(len(bag) - LINES * 8)
            c.executemany("INSERT INTO lines(rowid, text, t, part) VALUES (?,?,?,?)",
                          [((part << 24) + i, " ".join(bag[at + i * 8:at + i * 8 + 8]), i * 10.0, f"p{part}") for i in range(1, LINES + 1)])
        c.execute("INSERT INTO streams(stream_id, folders, streamer, title, source, started, length, said, chat) VALUES (?,?,?,?,?,?,?,?,?)",
                  (f"y{n}", json.dumps([os.path.join(ROOT, "gone")]), f"s{n % 20}", f"Year {n}", "", DEC1 - n * DAY / 4, 7200, *parts))
    rare = c.execute("SELECT said FROM streams WHERE stream_id=?", (f"y{YEAR - 1}",)).fetchone()[0]
    c.execute("INSERT INTO lines(rowid, text, t, part) VALUES (?,?,?,?)", ((rare << 24) + LINES + 1, "the oldest quokka", 5.0, f"p{rare}"))
c.close()
print(f"    made {YEAR * LINES * 2:,} lines in {time.time() - t0:.1f} s")
worst = {}
NEVER = '"' + " ".join(["w0"] * 6) + '"'          # the commonest word, never that often in a row
for q in ("w0", "w1 w2", '"w0 w1"', '"w3 w1 w0"', "w3999", "quokka", "neverthere", NEVER):
    took, cursor, rounds, found = 0.0, "", 0, 0
    while True:
        t = time.perf_counter()
        r = ss.search(q, cursor=cursor)
        one = time.perf_counter() - t
        if one * 1000 >= limit(200):        # a busy PC can stall any answer: one that's slow is slow twice
            t = time.perf_counter()
            ss.search(q, cursor=cursor)
            one = min(one, time.perf_counter() - t)
        took = max(took, one)
        rounds, found, cursor = rounds + 1, found + len(r["streams"]), r["cursor"]
        if not cursor or rounds >= 40:
            break
    worst[q] = (round(took * 1000), rounds, found)
print("    worst ms, answers, streams found:", worst)
check("each answer within 200 ms on a year of streams", max(x[0] for x in worst.values()) < limit(200), worst)
check("a phrase nobody said doesn't read the whole index again for each stream", worst[NEVER][1] < 40 and worst[NEVER][2] == 0, worst)
check("the mark of a stream isn't a word to find", not ss.search(f"p{rare}")["streams"])
check("something said once, long ago, is found", worst["quokka"][2] == 1 and worst["neverthere"][2] == 0, worst)
seen, cursor = [], ""
for _ in range(3):
    r = ss.search("w0", cursor=cursor)
    seen += [s["id"] for s in r["streams"]]
    cursor = r["cursor"]
check("going on from where it stopped repeats nothing", len(seen) == len(set(seen)) > 10)
was, ss.BUDGET = ss.BUDGET, 0.0
r = ss.search("quokka")
ss.BUDGET = was
check("out of time: it says how far back it got, and how to go on", not r["streams"] and r["cursor"] and r["back_to"], r)

ledger.stop(10)
if failures:
    print("FAILED: " + ", ".join(failures))
sys.stdout.flush()
os._exit(1 if failures else 0)
