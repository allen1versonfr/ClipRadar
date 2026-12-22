"""
5.16.0: Results gets the links it needs and says something before a full week.

- a TikTok post's link read after an upload is never an older post with a similar caption (TikTok's ids carry their
  time), and links read that way before are put right once;
- the look on your profile isn't starved by readings, and finds posts whose listing has no time;
- Find links in TikTok Studio / YouTube Studio: what the list says is matched to clips waiting for a link, clips sent
  before Clip Radar kept links, and your older posts are added (read once, for their views by then);
- early comparisons, at 1 or 3 days, before a post's week is done;
- the spelling suggestion asks Windows' own spell checker too.

  python tests/test_results_links.py
"""

from __future__ import annotations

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
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import performance as P  # noqa: E402
import spelling  # noqa: E402
import studio_auto  # noqa: E402
import studio_links  # noqa: E402
import winspell  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


D = 86400.0
NOW = float(int(time.time()))


def tid(t: float, n: int = 1) -> str:
    """A TikTok post id made at t (its top 32 bits are the time)."""
    return str((int(t) << 32) + n)


class FakeReader:
    def __init__(self):
        self.asked, self.answers = [], []

    def __call__(self, kind, url):
        self.asked.append((kind, url))
        return self.answers.pop(0) if self.answers else (None, "no answer queued")


fake = FakeReader()
P.READER = fake


def fresh():
    P.reset_cache()
    for f in (P._path(), P._path() + ".bak"):      # 6.0.0: the backup too, or it's loaded in the file's place
        try:
            os.remove(f)
        except OSError:
            pass
    P._cache.clear()
    fake.asked.clear()
    fake.answers.clear()


def item(**kw):
    it = {"id": "c1", "pid": "p1", "clip_id": 1, "title": "He really thought that would work", "post": "#fortnite #clips",
          "start": 10.0, "end": 37.0, "streamer": "nova_plays", "feat": {}, "score": 80, "thumb": ""}
    it.update(kw)
    return it


# ---------------------------------------------------------------- TikTok ids carry their time
t = NOW - 3 * D
check("a TikTok id's time is its top 32 bits", P.id_time(tid(t)) == int(t) and studio_auto.tiktok_time(tid(t)) == int(t))
check("... the real one from the owner's PC: 2 Dec 2026", P.id_time("7714741545034861855") == 1796210239
      or abs(P.id_time("7714741545034861855") - 1796210239) < 86400)
check("a YouTube id or nonsense has no time", P.id_time("BGQWPY4IigY") is None and P.id_time("12") is None)


# ---------------------------------------------------------------- post_link never takes an older post
class Page:
    def __init__(self, rows):
        self.rows = rows

    def eval(self, js, timeout=0):
        return self.rows


cap = "W LEAK #fortnite #clips #fyp"
started = NOW - 600
rows = [{"href": f"https://www.tiktok.com/@me/video/{tid(NOW - 22 * D)}", "text": "w leak again #fortnite #clips #fyp"},   # pinned
        {"href": f"https://www.tiktok.com/@me/video/{tid(NOW - 120)}", "text": "W LEAK #fortnite #clips #fyp"}]
got = studio_auto.post_link(Page(rows), cap, lambda: None, seconds=2, after=started)
check("post_link: a pinned older post with the same words is passed over for the new one", got.endswith(tid(NOW - 120)), got)
got = studio_auto.post_link(Page(rows[:1]), cap, lambda: None, seconds=1.5, after=started)
check("... and with only the older one on the list, no link (it's found later) rather than the wrong one", got == "", got)
got = studio_auto.post_link(Page(rows), cap, lambda: None, seconds=1.5)
check("... without a start time: the newest that matches", got.endswith(tid(NOW - 120)), got)


# ---------------------------------------------------------------- the one-time repair
fresh()
handed = NOW - 2 * D
wrong = item(id="w1", posts={})
right = item(id="r1", posts={})
P._set_link(wrong, "tiktok", state="needed", why="by_hand", at=handed)
P._set_link(right, "tiktok", state="needed", why="by_hand", at=handed)
P._add(wrong, P.parse_url(f"https://www.tiktok.com/@me/video/{tid(NOW - 22 * D)}"), "studio", handed)
P._add(right, P.parse_url(f"https://www.tiktok.com/@me/video/{tid(handed + 60)}"), "studio", handed)
n = P.repair_links([wrong, right])
check("repair: a link read for a post 3 weeks older than the upload is dropped", n == 1 and wrong["posts"]["tiktok"]["state"] == "needed"
      and wrong["posts"]["tiktok"]["why"] == "wrong_post" and P.key_of("tiktok", tid(NOW - 22 * D)) not in P._load()["posts"],
      (n, wrong["posts"]))
check("... a right one stays", right["posts"]["tiktok"]["state"] == "found")
check("... and it's done once: a second start changes nothing", P.repair_links([wrong, right]) == 0)
nd = P.needed([wrong])
check("Results says why the link is needed again", nd and nd[0]["why"] == "wrong_post", nd)


# ---------------------------------------------------------------- the profile: entries without a time
fresh()
it = item(id="f1", posts={})
P._set_link(it, "tiktok", state="needed", why="by_hand", at=NOW - 2 * 3600)
P._load()["accounts"]["tiktok:S"] = {"platform": "tiktok", "ids": ["S"], "handles": ["me"], "name": "@me"}
P._load()["posts"]["tiktok:x"] = {"platform": "tiktok", "video_id": "x", "url": "", "account": "tiktok:S", "snaps": [], "state": "done"}
P.ITEMS = lambda: [it]
vid = tid(NOW - 2 * 3600 + 300)
fake.answers.append(({"entries": [{"id": vid, "description": "He really thought that would work #fortnite #clips", "duration": 27}]}, ""))
P.find_links("tiktok", now=NOW)
check("find_links: a profile listing with no time still matches, by the id's time", it["posts"]["tiktok"].get("state") == "found"
      and it["posts"]["tiktok"]["key"] == P.key_of("tiktok", vid), it["posts"])


# ---------------------------------------------------------------- a look for links gets a turn even with readings due
fresh()
P._state["last"].clear()
P._state["found"].clear()
it = item(id="g1", posts={})
P._set_link(it, "tiktok", state="needed", why="by_hand", at=NOW - 2 * 3600)
P.ITEMS = lambda: [it]
P._load()["accounts"]["tiktok:S"] = {"platform": "tiktok", "ids": ["S"], "handles": ["me"], "name": "@me"}
P._load()["posts"]["tiktok:due"] = {"platform": "tiktok", "video_id": tid(NOW - 2 * 3600), "url": "https://www.tiktok.com/@me/video/1",
                                     "account": "tiktok:S", "posted_at": NOW - 2 * 3600, "snaps": [], "state": "waiting",
                                     "next": 0.0, "tries": 0, "missed": [], "fails": []}
fake.answers.append(({"entries": []}, ""))
done = P.tick(now=NOW)
check("tick: with a post due, the look for a missing link still goes first when it hasn't for a while",
      fake.asked and fake.asked[0][0] == "profile" and ("tiktok", "ok") in done, (fake.asked, done))


# ---------------------------------------------------------------- Find links in Studio
fresh()
raw = [{"id": tid(NOW - 3600), "href": f"https://www.tiktok.com/@me/video/{tid(NOW - 3600)}", "text": "He really thought that would work #fortnite #clips"},
       {"id": tid(NOW - 40 * D, 2), "href": f"https://www.tiktok.com/@me/video/{tid(NOW - 40 * D, 2)}", "text": "an old one"},
       {"id": tid(NOW - 5 * D, 3), "href": f"https://www.tiktok.com/@me/video/{tid(NOW - 5 * D, 3)}", "text": "a newer one"},
       {"id": tid(NOW - 60 * D, 4), "href": f"https://www.tiktok.com/@me/video/{tid(NOW - 60 * D, 4)}", "text": "Old clip from 4.x days"}]
rows = studio_links.rows_of("tiktok", raw)
check("studio rows: newest first, each with its time from the id and a clean link",
      [r["id"] for r in rows][0] == tid(NOW - 3600) and rows[0]["at"] == int(NOW - 3600)
      and rows[0]["url"] == f"https://www.tiktok.com/@me/video/{tid(NOW - 3600)}", rows[:1])
waiting = item(id="s1", posts={})
P._set_link(waiting, "tiktok", state="needed", why="studio", at=NOW - 2 * 3600)
older = item(id="s2", title="Old clip from 4.x days", post="", handoff={"at": NOW - 60 * D - 600, "auto": "posted"})
failed = item(id="s3", title="never went", handoff={"at": NOW - 9 * D, "auto": "failed"})
res = P.from_studio("tiktok", rows, items=[waiting, older, failed], now=NOW)
d = P._load()
check("from_studio: a clip waiting for its link gets it from Studio's list (no length needed there)",
      waiting["posts"]["tiktok"]["state"] == "found" and waiting["posts"]["tiktok"]["how"] == "studio_list", waiting["posts"])
check("... a clip posted before Clip Radar kept links is linked too", older.get("posts", {}).get("tiktok", {}).get("state") == "found",
      older.get("posts"))
check("... an upload that failed isn't counted as posted", "posts" not in failed or "tiktok" not in failed["posts"], failed.get("posts"))
old_k, new_k = P.key_of("tiktok", tid(NOW - 40 * D, 2)), P.key_of("tiktok", tid(NOW - 5 * D, 3))
check("... the rest of your posts are added", old_k in d["posts"] and new_k in d["posts"] and res == {"linked": 2, "offered": 0, "added": 2, "flagged": 0, "retired": 0}, res)
check("... one past its first week is read once, for its views now", d["posts"][old_k].get("old") is True
      and P._milestone(d["posts"][old_k], NOW)[0] == P.LIFE, d["posts"][old_k])
check("... a newer one is read at its next check like any post", not d["posts"][new_k].get("old")
      and P._milestone(d["posts"][new_k], NOW)[0] == "7d", P._milestone(d["posts"][new_k], NOW))
check("... and nothing is added twice", P.from_studio("tiktok", rows, items=[waiting, older, failed], now=NOW)["added"] == 0)

# 5.29.1: a post Find links read on its own earlier (the clip's caption edited a little then) is still free: the clip
# waiting for it gets it later, with the clip's details, instead of being asked about for good
fresh()
pid_ = tid(NOW - 3 * 3600, 7)
row7 = studio_links.rows_of("tiktok", [{"id": pid_, "href": f"https://www.tiktok.com/@me/video/{pid_}",
                                        "text": "omg he really thought that would work lmao"}])
first = P.from_studio("tiktok", row7, items=[], now=NOW)
k7 = P.key_of("tiktok", pid_)
check("a post nobody claims is added on its own", first["added"] == 1 and P._orphan(P._load()["posts"][k7]))
late = item(id="s7", posts={})
P._set_link(late, "tiktok", state="needed", why="studio", at=NOW - 4 * 3600)
res7 = P.from_studio("tiktok", row7, items=[late], now=NOW)
post7 = P._load()["posts"][k7]
check("... a clip waiting for its link gets that post later", late["posts"]["tiktok"].get("key") == k7 and res7["linked"] == 1,
      (late["posts"], res7))
check("... and the post takes the clip's details", post7["item"] == "s7" and post7["clip"]["title"] == late["title"]
      and not P._orphan(post7), post7)

# a good match well ahead of the rest is taken without asking; two clips after the same post are asked about
c_ok = {"video_id": "a", "sim": 0.6, "sure": False}
c_far = {"video_id": "b", "sim": 0.3, "sure": False}
check("a clear best match is taken", P.choose({1: [c_ok, c_far]}) == {1: c_ok})
check("one only just ahead isn't", P.choose({1: [c_ok, dict(c_far, sim=0.45)]}) == {})
check("one that's another clip's best too isn't", P.choose({1: [c_ok], 2: [dict(c_ok)]}) == {})
check("a strong match is taken as before", P.choose({1: [dict(c_ok, sure=True), c_far]})[1]["video_id"] == "a")

# opened in Studio by hand days ago, nothing like it on the whole account: not posted, so no longer asked about
fresh()
never = item(id="s8", title="Totally different words here", post="", posts={})
P._set_link(never, "tiktok", state="needed", how="", why="by_hand", at=NOW - 5 * D)
recent = item(id="s9", title="Totally different words here", post="", posts={})
P._set_link(recent, "tiktok", state="needed", how="", why="by_hand", at=NOW - 3600)
uploaded = item(id="s10", title="Totally different words here", post="", posts={})
P._set_link(uploaded, "tiktok", state="needed", how="", why="studio", at=NOW - 5 * D)
res8 = P.from_studio("tiktok", rows, items=[never, recent, uploaded], now=NOW)
check("only opened in Studio, days ago, nothing like it on the account: Results stops asking",
      never["posts"]["tiktok"]["state"] == "dismissed" and res8["retired"] == 1, never["posts"])
check("... not one opened an hour ago", recent["posts"]["tiktok"]["state"] == "needed")
check("... nor one Clip Radar uploaded itself", uploaded["posts"]["tiktok"]["state"] == "needed")
check("... and none of them are on Results' list", [n["item"] for n in P.needed([never, recent, uploaded])] == ["s9", "s10"],
      P.needed([never, recent, uploaded]))
P.track(never, "tiktok", how="by_hand")
check("sent to Studio again: asked about again", never["posts"]["tiktok"]["state"] == "needed" and "auto" not in never["posts"]["tiktok"],
      never["posts"])

# opened once, posted days later: the post's time is measured from the last time it was sent
fresh()
twice = item(id="s11", posts={}, handoff={"at": NOW - 2 * 3600})
P._set_link(twice, "tiktok", state="needed", why="by_hand", at=NOW - 6 * D)
row11 = studio_links.rows_of("tiktok", [{"id": tid(NOW - 3600, 11), "href": f"https://www.tiktok.com/@me/video/{tid(NOW - 3600, 11)}",
                                         "text": "He really thought that would work #fortnite #clips"}])
P.from_studio("tiktok", row11, items=[twice], now=NOW)
check("sent once, sent again days later and posted: found", twice["posts"]["tiktok"].get("state") == "found", twice["posts"])

# an old post's one reading counts toward your usual
info = {"view_count": 4200, "like_count": 1, "comment_count": 1, "uploader": "me", "channel_id": "S"}
check("an older post's reading is taken once, then it's done",
      P._record(d["posts"][old_k], info, (P.LIFE, 0, 0), NOW, "page") and d["posts"][old_k]["state"] == "done"
      and P.v7(d["posts"][old_k]) == 4200, d["posts"][old_k])

# YouTube rows
yrows = studio_links.rows_of("youtube", [{"id": "BGQWPY4IigY", "href": "https://studio.youtube.com/video/BGQWPY4IigY/edit",
                                           "text": "Clip  title\n", "at": NOW - 20 * D}])
check("youtube studio rows: a Shorts link and the row's date", yrows[0]["url"] == "https://www.youtube.com/shorts/BGQWPY4IigY"
      and yrows[0]["at"] == NOW - 20 * D and yrows[0]["caption"] == "Clip title", yrows)

# the TikTok profile batch leaves older posts to their own page
fresh()
P._state["last"].clear()
P._state["found"].clear()
P.ITEMS = lambda: []
P._load()["accounts"]["tiktok:S"] = {"platform": "tiktok", "ids": ["S"], "handles": ["me"], "name": "@me"}
for i in range(4):
    P._load()["posts"][f"tiktok:o{i}"] = {"platform": "tiktok", "video_id": tid(NOW - 50 * D, i), "url": f"https://www.tiktok.com/@me/video/{i}",
                                          "account": "tiktok:S", "posted_at": NOW - 50 * D + i, "snaps": [], "state": "waiting",
                                          "next": 0.0, "tries": 0, "missed": [], "fails": [], "old": True}
# 5.20.0: older posts are read together from the whole profile (they were read one at a time: days for a big account)
entry = lambda i, v: {"id": tid(NOW - 50 * D, i), "view_count": v, "uploader": "me", "channel_id": "S"}  # noqa: E731
fake.answers.append(({"entries": [entry(0, 100), entry(1, 200), entry(2, 300)]}, ""))
check("older posts waiting are counted for Results", P.waiting_old() == {"tiktok": 4}, P.waiting_old())
P.tick(now=NOW)
dd = P._load()["posts"]
check("older posts are read together, from the whole profile", fake.asked == [("all", "https://www.tiktok.com/@me")], fake.asked)
check("... each one found there gets its one reading", [P.v7(dd[f"tiktok:o{i}"]) for i in range(3)] == [100, 200, 300]
      and all(dd[f"tiktok:o{i}"]["state"] == "done" for i in range(3)), [dd[f"tiktok:o{i}"] for i in range(3)])
check("... one the list left out is read from its own page later", dd["tiktok:o3"].get("solo") is True and P.v7(dd["tiktok:o3"]) is None)
check("... and Results says how many are left", P.waiting_old() == {"tiktok": 1}, P.waiting_old())
fake.asked.clear()
P._state["last"].clear()
P._state["hour"].clear()
fake.answers.append(({"view_count": 7, "uploader": "me", "channel_id": "S"}, ""))
P.tick(now=NOW + 60)
check("... which it is, on its own", fake.asked == [("post", "https://www.tiktok.com/@me/video/3")] and P.v7(P._load()["posts"]["tiktok:o3"]) == 7,
      fake.asked)

# a new post's first-week reading comes before older posts' one reading
fresh()
P._state["last"].clear()
P._state["hour"].clear()
P._state["found"].clear()
d = P._load()
d["accounts"]["youtube:C"] = {"platform": "youtube", "ids": ["UCabcdefghijklmnopqrstuv"], "handles": [], "name": "Me"}
for i in range(5):
    d["posts"][f"youtube:old{i}xxxxxx"] = {"platform": "youtube", "video_id": f"old{i}xxxxxx", "url": f"https://www.youtube.com/shorts/old{i}xxxxxx",
                                           "account": "youtube:C", "posted_at": NOW - 300 * D, "snaps": [], "state": "waiting",
                                           "next": 0.0, "tries": 0, "missed": [], "fails": [], "old": True}
d["posts"]["youtube:newxxxxxxxx"] = {"platform": "youtube", "video_id": "newxxxxxxxx", "url": "https://www.youtube.com/shorts/newxxxxxxxx",
                                      "account": "youtube:C", "posted_at": NOW - 2 * 3600, "snaps": [], "state": "waiting",
                                      "next": 0.0, "tries": 0, "missed": [], "fails": []}
fake.asked.clear()
fake.answers.append(({"view_count": 50, "channel_id": "UCabcdefghijklmnopqrstuv"}, ""))
P.tick(now=NOW)
check("a new post's 1-hour reading goes before older posts' one reading", fake.asked == [("post", "https://www.youtube.com/shorts/newxxxxxxxx")],
      fake.asked)
P._state["last"].clear()
fake.asked.clear()
fake.answers.append(({"entries": [{"id": f"old{i}xxxxxx", "view_count": 1000 * (i + 1)} for i in range(5)]}, ""))
P.tick(now=NOW + 60)
check("YouTube: older posts are read together from the channel's Shorts",
      fake.asked == [("all", "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv/shorts")]
      and [P.v7(P._load()["posts"][f"youtube:old{i}xxxxxx"]) for i in range(5)] == [1000, 2000, 3000, 4000, 5000], fake.asked)


# ---------------------------------------------------------------- early comparisons
fresh()
d = P._load()
for i in range(5):
    d["posts"][f"tiktok:e{i}"] = {"platform": "tiktok", "video_id": str(i), "account": "tiktok:A", "posted_at": NOW - (10 - i) * D,
                                  "snaps": [{"m": "1d", "views": 100 * (i + 1)}], "state": "collecting", "missed": []}
pct, usual, early, _ = P.scored(d)
check("early: with 3 earlier posts read at 1 day, a newer one is compared at 1 day", pct.get("tiktok:e3") == 100
      and early.get("tiktok:e3") == "1d", (pct, early))
check("... the first 3 aren't", all(f"tiktok:e{i}" not in pct for i in range(3)), pct)
check("... and your usual is given at 1 day, said to be early", usual["tiktok:A"]["at"] == "1d" and usual["tiktok:A"]["views"] == 300, usual)
check("scores() still answers (pct, usual)", len(P.scores(d)) == 2)
d["posts"]["tiktok:e4"]["snaps"].append({"m": "3d", "views": 50})
for i in range(3):
    d["posts"][f"tiktok:e{i}"]["snaps"].append({"m": "3d", "views": 1000})
pct, _, early, _ = P.scored(d)
check("... at 3 days once it has that, the later reading", early.get("tiktok:e4") == "3d" and pct["tiktok:e4"] == 0, (pct, early))
res = P.results([], now=NOW)
check("results carry each post's early point", any(p["early"] == "3d" for p in res["items"]) and "studio" in res, res["items"][:1])
check("results say which span your usual is from: a month unless picked", res["span"] == 30
      and P.results([], now=NOW, span=7)["span"] == 7 and P.results([], now=NOW, span=5)["span"] == 30, res["span"])


# ---------------------------------------------------------------- spelling: Windows' own checker
check("edits: a swap counts as one", winspell.edits("teh", "the") == 1 and winspell.edits("absolutley", "absolutely") == 1)
check("pick: the first close suggestion", winspell.pick("yesteday", ["yesterday", "yesterdays"]) == "yesterday")
check("... never a far-off guess, or two words", winspell.pick("zxqvk", ["quick"]) == "" and winspell.pick("alot", ["a lot"]) == "")
real = winspell.fixes
winspell.fixes = lambda text, names=None: {"yesteday": "yesterday", "teh": "the"}
got = spelling.check("teh stream yesteday")
check("spelling.check: Windows' finds, without the ones the list already fixes", got == {"yesteday": "yesterday"}, got)
winspell.fixes = real
if sys.platform == "win32":
    found = winspell.fixes("i absolutley cant beleive it lmao bruh Kai pog #wierdd")
    if found:
        check("on Windows: real typos found, slang, names and hashtags left alone",
              found.get("absolutley") == "absolutely" and "lmao" not in found and "Kai" not in found and "wierdd" not in found, found)
    else:
        print("[skip] Windows' spell checker isn't available here")

P.STOPPED.set()
print("PASSED" if not failures else f"FAILED: {len(failures)}: " + "; ".join(failures))
sys.exit(1 if failures else 0)
