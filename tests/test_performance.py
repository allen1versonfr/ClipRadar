"""
How posted clips do (src/performance.py, docs/plans/learning-from-views.md phase 1): links, the store, the collector's
schedule and rate limits, what a failure means, accounts and renames, and the routes Exports and Settings › Views use.
No network: yt-dlp's answers are canned (from real ones, taken on 30 Nov 2026) and the clock is passed in.

  python tests/test_performance.py
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile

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

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


H = 3600.0
T0 = 1_790_000_000.0
TT = "https://www.tiktok.com/@novaclips.daily/video/7714000000000000001"
YT = "https://www.youtube.com/shorts/BGQWPY4IigY"
SECUID = "MS4wLjABAAAAPZWNdkF_cmVSPCvV0Y6MCsH29mlAOlMOX3ikzGvlfMm3K6OMZv"


def tt_info(views, vid="7714000000000000001", handle="novaclips.daily", ts=None):
    # the shape yt-dlp gave for a public TikTok post (rounded counts, the account's secUid as channel_id)
    return {"id": vid, "view_count": views, "like_count": views // 12, "comment_count": 22, "repost_count": 40,
            "save_count": 12, "timestamp": int(ts or T0 + 120), "uploader": handle, "channel_id": SECUID,
            "channel": "Nova Clips"}


YT_BOTCHECK = {"id": "BGQWPY4IigY", "view_count": 6567424, "like_count": 90994, "comment_count": 2300,
               "timestamp": None, "channel_id": None, "uploader": "Allie Schnacky", "uploader_id": "@AllieSchnacky"}


class Fake:
    """yt-dlp stand-in: answers in order, and remembers what was asked."""
    def __init__(self):
        self.asked, self.answers = [], []

    def __call__(self, kind, url):
        self.asked.append((kind, url))
        return self.answers.pop(0) if self.answers else (None, "no answer queued")


fake = Fake()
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
    it = {"id": "a1b2c3d4", "pid": "p1", "clip_id": 1, "title": "He really thought that would work", "start": 10.0,
          "end": 37.0, "streamer": "nova_plays", "feat": {"chat": 2.1, "laugh": 0.7}, "score": 84, "title_from": "said",
          "learn_key": "https://twitch.tv/videos/1|123", "source_title": "Late night ranked grind", "thumb": "/files/p1/t.jpg"}
    it.update(kw)
    return it


# ---------------------------------------------------------------- links
p = P.parse_url(TT + "?is_from_webapp=1")
check("a TikTok post link: platform, id and handle", p and (p["platform"], p["id"], p["handle"]) ==
      ("tiktok", "7714000000000000001", "novaclips.daily"), p)
check("a TikTok link with no handle (as yt-dlp's own tests have) still has the id",
      (P.parse_url("https://www.tiktok.com/@/video/7668090902816017671/") or {}).get("id") == "7668090902816017671")
for u in ("https://www.youtube.com/shorts/BGQWPY4IigY", "https://youtu.be/BGQWPY4IigY?si=x",
          "https://m.youtube.com/watch?feature=share&v=BGQWPY4IigY"):
    q = P.parse_url(u)
    check(f"a YouTube link: {u}", q and q["platform"] == "youtube" and q["id"] == "BGQWPY4IigY"
          and q["url"] == "https://www.youtube.com/shorts/BGQWPY4IigY", q)
for u in ("https://www.tiktok.com/@nova", "https://www.youtube.com/@nova/shorts", "https://example.com/video/12345678901",
          "https://www.instagram.com/reel/abc/", "not a link"):
    check(f"not a post: {u}", P.parse_url(u) is None, P.parse_url(u))
short = P.parse_url("https://vm.tiktok.com/ZMabcdef/")
check("a TikTok short link is recognised, to be followed", short and short.get("short") and not short["id"], short)
r = P.resolve("https://vm.tiktok.com/ZMabcdef/", opener=lambda u: TT + "?_r=1")
check("a short link is followed to the post", r and r["id"] == "7714000000000000001", r)
check("a short link that leads nowhere useful is refused",
      P.resolve("https://vm.tiktok.com/ZMabcdef/", opener=lambda u: "https://www.tiktok.com/") is None)

# ---------------------------------------------------------------- where a title came from
src = {"said": "No way he just did that", "viewer": "KAI GOT SMACKED", "chat": "the bucket", "titles": ["You have to see this"]}
check("title from a line said on stream", P.title_from("No way he just did that", src) == "said")
check("title from viewers' clips", P.title_from("KAI GOT SMACKED", src) == "viewer")
check("title from chat's phrase", P.title_from("the bucket", src) == "chat")
check("another title Clip Radar wrote", P.title_from("You have to see this", src) == "mood")
check("a title you wrote", P.title_from("my own words", src) == "yours")
check("never titled: unknown", P.title_from("Clip 3", None) == "")

# ---------------------------------------------------------------- track and link
fresh()
it = item()
check("no link yet: the item says the link is needed", P.track(it, "tiktok", how="by_hand") == ""
      and it["posts"]["tiktok"]["state"] == "needed", it.get("posts"))
k = P.link(it, "tiktok", TT)
d = P._load()
post = d["posts"].get(k, {})
check("a pasted link makes a tracked post", k == "tiktok:7714000000000000001" and post.get("state") == "waiting"
      and it["posts"]["tiktok"]["state"] == "found" and it["posts"]["tiktok"]["how"] == "pasted", (k, it["posts"]))
check("the post keeps a copy of the clip (it outlives Exports)", post["clip"]["streamer"] == "nova_plays"
      and post["clip"]["feat"] == {"chat": 2.1, "laugh": 0.7} and post["clip"]["length"] == 27.0
      and post["clip"]["title_from"] == "said" and post["clip"]["key"] == "https://twitch.tv/videos/1|123", post.get("clip"))
saved = json.load(open(P._path(), encoding="utf-8"))
check("performance.json is written", k in saved["posts"], list(saved))
for bad, why in (("https://www.youtube.com/shorts/BGQWPY4IigY", "YouTube link"), ("https://example.com/x", "isn't a link"),
                 ("tiktok.com/@x/video/1", "starts with https")):
    try:
        P.link(item(id="zz"), "tiktok", bad)
        check(f"refused: {bad}", False)
    except ValueError as e:
        check(f"refused with a sentence: {bad}", why in str(e), str(e))
P.link(it, "tiktok", "")
check("clearing the link: needed again, the post's numbers kept",
      it["posts"]["tiktok"]["state"] == "needed" and k in P._load()["posts"], it["posts"])
it2 = item(id="b2")
P.track(it2, "youtube", how="by_hand")
P.dismiss(it2, "youtube")
P.track(it2, "youtube", how="by_hand")
check("'I didn't post it' sticks (a later upload attempt doesn't ask again)", it2["posts"]["youtube"]["state"] == "dismissed")
check("an unknown platform is ignored", P.track(item(), "instagram", "https://instagram.com/reel/x") == "")

# ---------------------------------------------------------------- the schedule
fresh()
it = item()
P._add(it, P.parse_url(TT), "studio", T0)
k = "tiktok:7714000000000000001"
post = P._load()["posts"][k]
check("nothing is read before the first hour", P.tick(T0 + 0.5 * H) == [] and not fake.asked)
check("first check at 1 hour", P.next_check(post, T0 + 0.5 * H) == T0 + H, P.next_check(post, T0 + 0.5 * H))
fake.answers = [(tt_info(9100), "")]
got = P.tick(T0 + 1.02 * H)
post = P._load()["posts"][k]
check("at 1 hour: one request, one reading", got == [("tiktok", "ok")] and len(post["snaps"]) == 1
      and post["snaps"][0]["m"] == "1h" and post["snaps"][0]["views"] == 9100, (got, post["snaps"]))
check("the reading has likes and comments too", post["snaps"][0]["likes"] == 9100 // 12 and post["snaps"][0]["comments"] == 22)
check("the site's own post time is used", post["posted_at"] == T0 + 120 and post["posted_at_from"] == "site")
acct = P._load()["accounts"].get(post["account"], {})
check("the account is known by its secUid, named by its handle", post["account"] == f"tiktok:{SECUID}"
      and acct.get("name") == "@novaclips.daily", (post["account"], acct))
check("not read again before 3 hours", P.tick(T0 + 2.5 * H) == [] and len(fake.asked) == 1)
# 6.73.0: 3, 6 and 12 hours, for the views estimate
fake.answers = [(tt_info(15000), "")]
P.tick(T0 + 3.1 * H)
fake.answers = [(tt_info(22000), "")]
P.tick(T0 + 6.2 * H)
post = P._load()["posts"][k]
check("read at 3 and 6 hours too", [s["m"] for s in post["snaps"]] == ["1h", "3h", "6h"], post["snaps"])
check("first check after 6 hours is at 12 hours", P.next_check(post, T0 + 7 * H) == T0 + 120 + 12 * H,
      P.next_check(post, T0 + 7 * H))

# Clip Radar closed for 2 days: the 12-hour and 1-day windows passed, the 3-day reading is taken when it's due, not faked
check("closed past the 1-day window: nothing due yet", P.tick(T0 + 50 * H) == [])
post = P._load()["posts"][k]
check("the 12-hour and 1-day readings are missed, never faked", post["missed"] == ["12h", "1d"], post["missed"])
fake.answers = [(tt_info(72000), "")]
P.tick(T0 + 80 * H)
fake.answers = [(tt_info(84200), "")]
P.tick(T0 + 200 * H)
post = P._load()["posts"][k]
check("3-day and 7-day readings, then done", [s["m"] for s in post["snaps"]] == ["1h", "3h", "6h", "3d", "7d"]
      and post["state"] == "done" and post["snaps"][-1]["views"] == 84200, (post["snaps"], post["state"]))
check("a done post isn't read again", P.tick(T0 + 230 * H) == [] and len(fake.asked) == 5)
check("the age of each reading is kept", abs(post["snaps"][-1]["age_h"] - (200 * H - 120) / H) < 0.01, post["snaps"][-1])

# Catch up a missed week while keeping its current total out of seven-day comparisons.
fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
fake.answers.append(({"view_count": 1200}, ""))
P.tick(T0 + 11 * 24 * H)
caught = P._load()["posts"][k]
check("a missed week gets a current total without a seven-day score",
      caught["state"] == "done" and caught["missed"] == ["1h", "3h", "6h", "12h", "1d", "3d", "7d"]
      and caught["snaps"][-1]["m"] == "life" and P.v7(caught) is None, caught)

fresh()
with_bulk = P._load()
for i in range(140):
    with_bulk["posts"][f"tiktok:{i}"] = {"platform": "tiktok", "account": "tiktok:one", "state": "collecting",
                                        "posted_at": T0 + i * 1200, "snaps": [{"m": "1h", "views": i}]}
pct, usual, early, few = P.scored(with_bulk, now=T0 + 48 * H)
check("140 uploads can compare at one hour", len(pct) == 137 and set(early.values()) == {"1h"})
with_bulk["posts"]["old-stuck"] = {"platform": "tiktok", "old": True, "state": "unreadable", "snaps": []}
check("an unreadable older post isn't counted as waiting", P.waiting_old(with_bulk) == {})

fresh()
upload = P.external_item("/tmp/a-vod.mp4", "vod", "Saved broadcast", 600)
P.track(upload, "youtube", how="by_hand")
P.reset_cache()
restored = P.external_items()[0]
check("a VOD needing its link is restored outside Exports", restored["id"] == upload["id"]
      and P.results([])["needed"][0]["title"] == "Saved broadcast")
P.track(restored, "youtube", "https://www.youtube.com/watch?v=AbcDef12345", "youtube_dialog")
vod = P.results([])["items"][0]
check("an uploaded VOD is labeled in Results and uses its watch page",
      vod["kind"] == "vod" and "/watch?v=" in vod["url"])
# 6.71.0: YouTube's window still showed the video before, and its link was taken for the next one's too
after = P.external_item("/tmp/the-next.mp4", "segment", "The next one", 10846)
P.track(after, "youtube", how="by_hand")
P.track(after, "youtube", "https://www.youtube.com/watch?v=AbcDef12345", "youtube_dialog")
check("a link another upload has isn't taken: its own is asked for", after["posts"]["youtube"]["state"] == "needed"
      and not after["posts"]["youtube"].get("key") and upload["id"] == P._load()["posts"]["youtube:AbcDef12345"]["item"], after["posts"])
P.track(restored, "youtube", "https://youtu.be/AbcDef12345", "youtube_dialog")
check("the upload it belongs to keeps it", restored["posts"]["youtube"]["key"] == "youtube:AbcDef12345", restored["posts"])

# ---------------------------------------------------------------- rate limits
fresh()
for i in range(3):
    vid = f"77140000000000000{i:02d}"
    P._add(item(id=f"i{i}"), P.parse_url(f"https://www.tiktok.com/@x/video/{vid}"), "pasted", T0)
P._add(item(id="y1"), P.parse_url(YT), "pasted", T0)
fake.answers = [(tt_info(1, vid="7714000000000000000"), ""), (YT_BOTCHECK, "WARNING: Sign in to confirm you're not a bot")]
got = P.tick(T0 + 1.1 * H)
check("one request per site per round", sorted(s for s, _ in got) == ["tiktok", "youtube"] and len(fake.asked) == 2, got)
check("YouTube's bot check with the counts still there: the reading counts",
      P._load()["posts"]["youtube:BGQWPY4IigY"]["snaps"][0]["views"] == 6567424, P._load()["posts"]["youtube:BGQWPY4IigY"])
check("a second round straight after: the site's gap holds", P.tick(T0 + 1.1 * H + 5) == [])
fake.answers = [(tt_info(2, vid="7714000000000000001"), "")]
check(f"after {P.GAP + P.JITTER:.0f} s the next post is read", P.tick(T0 + 1.1 * H + P.GAP + P.JITTER + 1) == [("tiktok", "ok")])
P._state["hour"]["tiktok"] = [T0 + 1.2 * H] * P.PER_HOUR
check("at most PER_HOUR requests an hour", P.tick(T0 + 1.21 * H) == [])
P._state["hour"]["tiktok"] = []

# TikTok: several posts of one account due at once are read from its profile, in one request
fresh()
P._add(item(id="first"), P.parse_url("https://www.tiktok.com/@novaclips.daily/video/7714000000000000009"), "pasted", T0 - 30 * H)
fake.answers = [(tt_info(5, vid="7714000000000000009"), "")]
P.tick(T0 - 29 * H)                                      # an earlier post teaches the account and its handle
for i in range(3):
    P._add(item(id=f"b{i}"), P.parse_url(f"https://www.tiktok.com/@novaclips.daily/video/77140000000000000{i:02d}"), "pasted", T0)
# 5.39.0: none of the three has been read yet, so their account isn't known: they go together by their link's handle
entries = [dict(tt_info(100 + i, vid=f"77140000000000000{i:02d}")) for i in range(3)]
fake.asked.clear()
fake.answers = [({"entries": entries}, "")]
P._state["last"].clear()
got = P.tick(T0 + 1.05 * H)
posts = P._load()["posts"]
check("3 due posts of one account, none read before: one profile request, by the link's handle", fake.asked == [("profile", "https://www.tiktok.com/@novaclips.daily")]
      and got == [("tiktok", "ok")], (fake.asked, got))
check("each of them got its reading from the profile", all(posts[f"tiktok:77140000000000000{i:02d}"]["snaps"][-1]["via"] == "profile"
                                                           for i in range(3)), [posts[f"tiktok:77140000000000000{i:02d}"]["snaps"] for i in range(3)])
check("... and they learn their account from it", all(posts[f"tiktok:77140000000000000{i:02d}"]["account"] == f"tiktok:{SECUID}"
                                                     for i in range(3)), [posts[f"tiktok:77140000000000000{i:02d}"].get("account") for i in range(3)])

# 5.39.0: the most overdue post goes alone, but a profile's worth is due too: the profile is read first, in one request
fresh()
P._add(item(id="old"), P.parse_url("https://www.tiktok.com/@other.acct/video/7713000000000000001"), "pasted", T0 - 2 * H)
P._load()["posts"]["tiktok:7713000000000000001"]["solo"] = True
for i in range(4):
    P._add(item(id=f"s{i}"), P.parse_url(f"https://www.tiktok.com/@speedy/video/77150000000000000{i:02d}"), "pasted", T0)
fake.asked.clear()
fake.answers = [({"entries": [dict(tt_info(50 + i, vid=f"77150000000000000{i:02d}")) for i in range(4)]}, ""),
                (tt_info(7, vid="7713000000000000001"), "")]
P._state["last"].clear()
P.tick(T0 + 1.1 * H)
P._state["last"].clear()
P.tick(T0 + 1.1 * H + 120)
check("a backlog of one profile is read in one go before the single post, which comes next",
      [a[0] for a in fake.asked] == ["profile", "post"], fake.asked)

# ---------------------------------------------------------------- what a failure means
for err, kind in (("ERROR: [TikTok] 7714: Video not available, status code 10204", "gone"),
                  ("ERROR: [TikTok] 7714: You do not have permission to view this post. Log into an account that has access", "private"),
                  ("ERROR: [youtube] x: Private video. Sign in if you've been granted access to this video", "private"),
                  ("ERROR: [youtube] x: Video unavailable. This video has been removed by the uploader", "gone"),
                  ("ERROR: [youtube] x: Sign in to confirm you're not a bot", "limited"),
                  ("ERROR: Unable to download webpage: HTTP Error 429: Too Many Requests", "limited"),
                  ("ERROR: [TikTok] x: Your IP address is blocked from accessing this post", "limited"),
                  ("ERROR: [TikTok] x: Unable to extract universal data for rehydration", "limited"),
                  ("ERROR: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>", "network"),
                  ("ERROR: something new", "unknown")):
    check(f"{kind}: {err[:60]}", P.classify(err) == kind, P.classify(err))
check("TikTok's 'status code 10204' is a block, not a deletion",
      P.classify("ERROR: [TikTok] 1: Your IP address is blocked from accessing this post") == "limited")

fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
fake.answers = [(None, "ERROR: [TikTok] 7714: Video not available, status code 0")]
P.tick(T0 + 1.1 * H)
post = P._load()["posts"][k]
check("'not available' once: not believed yet, read again 6 h later", post["state"] == "confirming"
      and post["next"] == T0 + 1.1 * H + P.CONFIRM_GAP, (post["state"], post["next"]))
fake.answers = [(None, "ERROR: [TikTok] 7714: Video not available, status code 0")]
P._state["last"].clear()
P.tick(post["next"] + 1)
check("twice: still confirming", P._load()["posts"][k]["state"] == "confirming")
fake.answers = [(None, "ERROR: [TikTok] 7714: Video not available, status code 0")]
P._state["last"].clear()
P.tick(P._load()["posts"][k]["next"] + 1)
check("three times: gone", P._load()["posts"][k]["state"] == "gone")
P._state["last"].clear()
check("a gone post isn't read again", P.tick(T0 + 30 * H) == [])
P._load()["posts"][k]["snaps"] = []
P.check_now(k)
check("Check now gives a gone post another look", P._load()["posts"][k]["state"] == "confirming")

# 5.39.0: yt-dlp answers a deleted video with an empty page (no numbers) and says why only in a warning
fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
fake.answers = [({"id": "7714", "title": "youtube video #7714"},
                 "WARNING: [youtube] Video unavailable. This video has been removed by the uploader\nWARNING: No video formats found!")]
got = P.tick(T0 + 1.1 * H)
check("an empty page whose warning says it was removed: being confirmed gone, not an unknown failure",
      got == [("tiktok", "gone")] and P._load()["posts"][k]["state"] == "confirming", (got, P._load()["posts"][k]["state"]))

fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
t = T0 + 1.1 * H
for n in range(1, 4):
    fake.answers = [(None, "HTTP Error 429: Too Many Requests")]
    P._state["last"].clear()
    P.tick(t)
    post = P._load()["posts"][k]
    if n < 3:
        check(f"refused {n}x: tried again in {P.BACKOFF[n - 1] // 60} min", post["next"] == t + P.BACKOFF[n - 1], post["next"] - t)
        t = post["next"] + 1
site = P._load()["sites"]["tiktok"]
check("refused 3x in a row: TikTok is left alone, 2 h the first time", site.get("paused_until") and site["paused_until"] - t == P.PAUSES[0], site)
check("... and Settings › Views says so", "tiktok" in P.view(t + 60)["paused"])
P._state["last"].clear()
P._load()["posts"][k]["next"] = 0
check("paused: nothing is sent to TikTok", P.tick(t + 3600) == [])
fake.answers = [(tt_info(77), "")]
P._state["last"].clear()
P.tick(t + P.PAUSE + 1)
check("after the pause a good reading clears it", "paused_until" not in P._load()["sites"]["tiktok"])

# 5.40.0: one refusal slows the whole site down, not just that post; pauses step up; a day-long pause from before is cut
fresh()
P._site_result("tiktok", "limited", T0)
check("one refusal: the site waits COOL before its next request", P._state["gap"]["tiktok"] == P.COOL[0], P._state["gap"].get("tiktok"))
P._state["last"]["tiktok"] = T0
check("... so no other post is asked about a minute later", not P._site_ok("tiktok", T0 + 60) and P._site_ok("tiktok", T0 + P.COOL[0] + 1))
P._site_result("tiktok", "limited", T0 + 700)
check("a second: longer still", P._state["gap"]["tiktok"] == P.COOL[1])
P._site_result("tiktok", "limited", T0 + 2500)
st = P._load()["sites"]["tiktok"]
check("a third: paused 2 h", st["paused_until"] == T0 + 2500 + P.PAUSES[0], st)
for i in range(3):
    P._site_result("tiktok", "limited", T0 + 3 * H + i)
check("paused again before a good reading: 6 h", P._load()["sites"]["tiktok"]["paused_until"] == T0 + 3 * H + 2 + P.PAUSES[1])
P._site_result("tiktok", "ok", T0 + 10 * H)
check("a good reading clears the steps", "strikes" not in P._load()["sites"]["tiktok"])
P._load()["sites"]["tiktok"] = {"limited_row": 0, "paused_until": T0 + 20 * H}       # as 5.39.0 left it
P._site_ok("tiktok", T0)
check("a day-long pause from before 5.40.0 is held to 2 h", P._load()["sites"]["tiktok"]["paused_until"] == T0 + P.PAUSES[0])
P._load()["sites"]["tiktok"] = {}
P._state["last"].clear()
P._state["hour"]["tiktok"] = [T0] * P.SITE_PER_HOUR["tiktok"]
check("TikTok: at most 30 requests an hour", not P._site_ok("tiktok", T0 + 60) and P._site_ok("youtube", T0 + 60))
P._state["hour"]["tiktok"] = []

fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
fake.answers = [(None, "<urlopen error timed out>")]
P.tick(T0 + 1.1 * H)
check("no network: tried again in a few minutes, doesn't count as a try",
      P._load()["posts"][k]["tries"] == 0 and P._load()["posts"][k]["next"] == T0 + 1.1 * H + 300)
fake.answers = [({"id": "x"}, "")]
P._state["last"].clear()
P.tick(T0 + 1.2 * H)
check("an answer with no view count isn't a reading", not P._load()["posts"][k]["snaps"]
      and P._load()["posts"][k]["fail"] == "unknown")

# YouTube, uploaded but not public yet
fresh()
P._add(item(), P.parse_url(YT), "youtube_dialog", T0)
ky = "youtube:BGQWPY4IigY"
fake.answers = [(None, "ERROR: [youtube] BGQWPY4IigY: Private video. Sign in if you've been granted access")]
P.tick(T0 + 1.1 * H)
check("a YouTube upload that isn't public yet: waits, checking daily", P._load()["posts"][ky]["state"] == "public_wait"
      and P._load()["posts"][ky]["next"] == T0 + 1.1 * H + 86400)
fake.answers = [(dict(YT_BOTCHECK, view_count=50), "")]
P._state["last"].clear()
P.tick(T0 + 26 * H)
post = P._load()["posts"][ky]
check("public the next day: read, as that day's reading", post["state"] == "collecting" and post["snaps"][-1]["m"] == "1d",
      (post["state"], post["snaps"]))

# ---------------------------------------------------------------- accounts
fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
fake.answers = [(tt_info(5, handle="novaclips.daily"), "")]
P.tick(T0 + 1.1 * H)
fake.answers = [(tt_info(9, handle="nova.clips"), "")]
P._state["last"].clear()
P.tick(T0 + 25 * H)
accts = P._load()["accounts"]
check("a renamed account stays one account, with its new name", len(accts) == 1
      and list(accts.values())[0]["name"] == "@nova.clips" and list(accts.values())[0]["handles"] == ["novaclips.daily", "nova.clips"], accts)
P._add(item(id="y"), P.parse_url(YT), "pasted", T0)
fake.answers = [(YT_BOTCHECK, "")]
P._state["last"].clear()
P.tick(T0 + 26 * H)
fake.answers = [(tt_info(11, handle="nova.clips"), ""), (dict(YT_BOTCHECK, channel_id="UCabc"), "")]   # both due
P._state["last"].clear()
P.tick(T0 + 73 * H)
yt_accts = [a for a in P._load()["accounts"].values() if a["platform"] == "youtube"]
check("YouTube without its channel id (bot check), then with it: still one account", len(yt_accts) == 1
      and "UCabc" in yt_accts[0]["ids"], yt_accts)
v = P.view()
check("Settings › Views lists both accounts with their posts", sorted((a["platform"], a["posts"]) for a in v["accounts"])
      == [("tiktok", 1), ("youtube", 1)], v["accounts"])
P.forget(f"tiktok:{SECUID}")
check("forget one account: its posts go, the other's stay", list(P._load()["posts"]) == [ky]
      and [a["platform"] for a in P.view()["accounts"]] == ["youtube"])
P.forget("")
check("forget everything", not P._load()["posts"] and not P._load()["accounts"])

# off: no requests
fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
P.set_enabled(False)
check("switched off: nothing is read", P.tick(T0 + 2 * H) == [] and not fake.asked)
P.set_enabled(True)

# what Exports shows
fresh()
it = item()
P.track(it, "youtube", how="by_hand")
P._add(it, P.parse_url(TT), "studio", T0)
fake.answers = [(tt_info(9100), "")]
P.tick(T0 + 1.1 * H)
rows = {r["platform"]: r for r in P.views_for(it, T0 + 1.2 * H)}
check("Exports: the TikTok post's numbers, and where its link came from", rows["tiktok"]["views"] == 9100
      and rows["tiktok"]["how"] == "studio" and rows["tiktok"]["milestone"] == "1h" and rows["tiktok"]["next"], rows.get("tiktok"))
check("Exports: the Short's link is needed", rows["youtube"]["link"] == "needed" and rows["youtube"].get("views") is None,
      rows.get("youtube"))

# 6.0.0: campaigns were removed, with importing their post links
check("campaign links aren't imported any more", not hasattr(P, "import_campaign_links"))

# ---------------------------------------------------------------- 5.10.0: scoring (plan §7.1)
D = 86400.0


def seeded(n, acct="tiktok:A", platform="tiktok", views=None, start=T0, gap=D, state="done"):
    """n posts of one account, one a day, each with a 7-day reading (views[i])."""
    d = P._load()
    keys = []
    for i in range(n):
        k = f"{platform}:{acct}-{start}-{i}"
        d["posts"][k] = {"platform": platform, "video_id": str(i), "url": "", "account": acct, "posted_at": start + i * gap,
                         "snaps": [{"m": "7d", "views": (views[i] if views else 100 * (i + 1)), "age_h": 168, "t": 0}],
                         "state": state, "missed": [], "clip": {"title": f"clip {i}", "feat": {"chat": 2.0, "laugh": 0.9}}}
        keys.append(k)
    return keys


fresh()
ks = seeded(8, views=[10, 20, 30, 40, 50, 30, 999, 5])
pct, usual = P.scores()
check("an account's first 5 posts set its usual and aren't scored", all(k not in pct for k in ks[:5]), pct)
check("the 6th: ranked against the 5 before it, a tie counting half", pct.get(ks[5]) == 50, pct.get(ks[5]))     # 10,20 < 30 = 30
check("a viral post is 'better than 100%', not 30 times the rest", pct.get(ks[6]) == 100, pct.get(ks[6]))
check("a post below all earlier ones: 0%", pct.get(ks[7]) == 0, pct.get(ks[7]))
check("your usual: the middle of the newest posts' 7-day views", usual["tiktok:A"]["views"] == 30 and usual["tiktok:A"]["n"] == 8, usual)
check("a post's number only depends on posts before it", P.scores()[0][ks[5]] == pct[ks[5]])
fresh()
ks = seeded(6, views=[10, 20, 30, 40, 50, 60])
P._load()["posts"][ks[2]]["state"] = "gone"
P._load()["posts"][ks[3]]["state"] = "stopped"
pct, usual = P.scores()
check("gone and stopped posts count for nothing: too few left to score", not pct and usual["tiktok:A"]["views"] is None, (pct, usual))
fresh()
ks = seeded(70, views=list(range(1, 71)))
pct, usual = P.scores()
check("all time: every earlier post counts (no cap at 60)", pct[ks[69]] == 100 and usual["tiktok:A"]["n"] == 70, (pct[ks[69]], usual))
check("your usual is a range: the middle half of the posts, and the middle one",
      (usual["tiktok:A"]["low"], usual["tiktok:A"]["views"], usual["tiktok:A"]["high"]) == (18, 35, 53), usual)
# 5.26.0: which posts count is picked by time
fresh()
ks = seeded(40, views=[1000] * 30 + list(range(1, 11)))           # one a day; the last 10 days far lower
NOW = T0 + 39 * D + 7 * D                                         # the newest post has just reached 7 days
pct, usual = P.scores(span=0, now=NOW)
check("all time: the newest post is near the bottom", pct[ks[39]] < 30, pct[ks[39]])
pct, usual = P.scores(span=7, now=NOW)
check("1 week: compared with the posts that went up in the week before it", pct[ks[39]] == 100, pct[ks[39]])
check("1 week: your usual is the posts that reached 7 days old in the last week",
      usual["tiktok:A"]["n"] == 8 and usual["tiktok:A"]["views"] in (6, 7), usual)
pct, usual = P.scores(span=30, now=NOW)
check("1 month: the older posts count again", usual["tiktok:A"]["n"] == 31 and usual["tiktok:A"]["views"] == 1000, usual)
fresh()
ks = seeded(10, views=list(range(1, 11)), gap=3 * D)               # one every 3 days
pct, usual = P.scores(span=7, now=T0 + 9 * 3 * D + 7 * D)
check("too few posts in the span: no usual, and how many there were", usual["tiktok:A"]["views"] is None
      and usual["tiktok:A"]["n"] == 3 and usual["tiktok:A"]["need"] == P.WARMUP and usual["tiktok:A"]["total"] == 10, usual)
_, _, _, few = P.scored(span=7, now=T0 + 9 * 3 * D + 7 * D)
check("... and posts with too few before them in the span say so instead of a number",
      ks[9] not in pct and ks[9] in few and ks[2] not in few, few)
check("a post's number doesn't change with time passing", P.scores(span=7, now=T0 + 400 * D)[0] == pct)
fresh()
a = seeded(6, views=[1, 1, 1, 1, 1, 1000])
b = seeded(6, acct="youtube:B", platform="youtube", views=[5000] * 5 + [10])
pct, usual = P.scores()
check("each account and platform has its own usual", pct[a[5]] == 100 and pct[b[5]] == 0
      and usual["tiktok:A"]["views"] == 1 and usual["youtube:B"]["views"] == 5000, (pct, usual))

# progress toward 20 posts with a week of views, and when
fresh()
seeded(9, start=T0 - 40 * D)
P._add(item(id="c1"), P.parse_url("https://www.tiktok.com/@x/video/7714000000000000101"), "pasted", T0 - 2 * D)
P._add(item(id="c2"), P.parse_url("https://www.tiktok.com/@x/video/7714000000000000102"), "pasted", T0 - 1 * D)
pr = P.progress(now=T0)
check("progress: 9 with a week, 2 still in their first week", pr["week"] == 9 and pr["collecting"] == 2 and pr["min"] == 20, pr)
check("too few recent posts to know the pace: no date", pr["eta"] is None, pr)
for i in range(4):
    P._add(item(id=f"r{i}"), P.parse_url(f"https://www.tiktok.com/@x/video/77140000000000002{i:02d}"), "pasted", T0 - (3 + i) * D)
pr = P.progress(now=T0)
want = T0 + (20 - 9 - 6) / (6 / 30.0) * D + 7 * D
check("with a pace: the date the 20th post reaches a week", pr["eta"] and abs(pr["eta"] - want) < 1, (pr, want))

# ---------------------------------------------------------------- 5.10.0: the Results payload
fresh()
ks = seeded(6, views=[10, 20, 30, 40, 50, 60])
seeded(1, acct="youtube:B", platform="youtube", start=T0 + 9 * D)
it_need = item(id="n1", posts={"tiktok": {"state": "needed", "at": T0, "why": "by_hand"}})
it_found = item(id="n2", posts={"tiktok": {"state": "found", "key": ks[0]}})
r = P.results([it_need, it_found], now=T0 + 10 * D, days=0)
row = next(x for x in r["items"] if x["key"] == ks[5])
check("Results: each post with its title, streamer, 7-day views and 'better than'", row["pct"] == 100 and row["v7"] == 60
      and row["title"] == "clip 5" and row["snaps"][0]["m"] == "7d", row)
check("Results: what the moment had, in Clip ranking's words", row["signals"] == ["Chat reaction", "Laughter"], row["signals"])
check("Results: newest first", r["items"][0]["platform"] == "youtube", [x["key"] for x in r["items"]])
check("Results: the links needed, from Exports", [n["item"] for n in r["needed"]] == ["n1"] and r["needed"][0]["why"] == "by_hand", r["needed"])
check("Results: your usual per account", any(u["key"] == "tiktok:A" and u["views"] == 35 for u in r["usual"]), r["usual"])
check("Results: progress and the settings come along", r["progress"]["week"] == 7 and r["enabled"] is True, r["progress"])
check("Results: one platform", {x["platform"] for x in P.results([], platform="youtube", now=T0 + 10 * D, days=0)["items"]} == {"youtube"})
_all = P.results([], platform="tiktok", now=T0 + 5.5 * D, days=0)
_seen = []
_real_ins, P.insights = P.insights, lambda a, p, d: _seen.append(d)
try:
    _pat = P.results([], platform="tiktok", now=T0 + 5.5 * D, days=0, patterns=30)
    P.results([], platform="tiktok", now=T0 + 5.5 * D, days=90)
finally:
    P.insights = _real_ins
check("Results: patterns changes what What's working looks at, not the posts listed (6.25.0)",
      len(_pat["items"]) == len(_all["items"]) and _seen == [30, 90], _seen)
check("Results: last 2 days only", len(P.results([], platform="tiktok", now=T0 + 5.5 * D, days=2)["items"]) == 2,
      len(P.results([], platform="tiktok", now=T0 + 5.5 * D, days=2)["items"]))
check("a TikTok clip posted but its link not read there: 'couldn't read the link'",
      P.needed([item(posts={"tiktok": {"state": "needed", "why": "studio", "at": T0}})])[0]["why"] == "no_link_read")

# ---------------------------------------------------------------- 5.10.0: finding a post by caption and time (§5.3)
fresh()
# an earlier post teaches the account's handle
P._add(item(id="old"), P.parse_url("https://www.tiktok.com/@novaclips.daily/video/7714000000000000009"), "pasted", T0 - 30 * H)
fake.answers = [(tt_info(5, vid="7714000000000000009"), "")]
P.tick(T0 - 29 * H)
check("the account's handle is known from its posts", P.handle_for("tiktok") == "novaclips.daily")
queue_items = []
P.ITEMS = lambda: queue_items
saves = []
P.ON_CHANGE = lambda: saves.append(1)
cap = "He really thought that would work #nova_plays #fyp"
mine = item(id="m1", title="He really thought that would work", post="#nova_plays #fyp",
            posts={"tiktok": {"state": "needed", "at": T0, "why": "by_hand"}})
queue_items.append(mine)


def entry(vid, desc, ts, dur):
    return {"id": vid, "description": desc, "title": desc[:72], "timestamp": ts, "duration": dur}


pinned = entry("7700000000000000001", "my pinned intro video", T0 - 300 * D, 15)
listing = {"entries": [pinned, entry("7714000000000000200", cap, T0 + 900, 27),
                       entry("7714000000000000201", "bro forgot the plan entirely #nova_plays", T0 + 4000, 21),
                       entry("7714000000000000009", "an old one", T0 - 30 * H, 27)]}
fake.asked.clear()
P._state["last"].clear()
check("not looked for in the first 30 minutes", P.tick(T0 + 600) == [] and not fake.asked)
fake.answers = [(listing, "")]
got = P.tick(T0 + 1900)
check("after 30 min: one look at the profile", fake.asked == [("profile", "https://www.tiktok.com/@novaclips.daily")]
      and got == [("tiktok", "ok")], (fake.asked, got))
ln = mine["posts"]["tiktok"]
check("one strong match (caption, length, time; pinned posts ignored): linked", ln["state"] == "found" and ln["how"] == "matched"
      and ln["key"] == "tiktok:7714000000000000200" and "candidates" not in ln, ln)
check("its post time is the post's own", P._load()["posts"]["tiktok:7714000000000000200"]["posted_at"] == T0 + 900)
check("the Exports list is saved after", saves)

two = item(id="m2", title="He really thought that would work", post="#nova_plays #fyp",
           posts={"tiktok": {"state": "needed", "at": T0 + 5000, "why": "by_hand"}})
queue_items[:] = [two]
again = {"entries": [entry("7714000000000000300", cap, T0 + 6000, 27), entry("7714000000000000301", cap + " part 2", T0 + 7000, 27),
                     entry("7714000000000000200", cap, T0 + 900, 27)]}
fake.answers = [(again, "")]
P._state["last"].clear()
P._load()["posts"]["tiktok:7714000000000000200"]["missed"] = ["1h"]     # a reading due would go first
P.tick(T0 + 5000 + 1900)
ln = two["posts"]["tiktok"]
check("two strong matches: nothing linked, both offered", ln["state"] == "needed"
      and [c["video_id"] for c in ln["candidates"]] == ["7714000000000000300", "7714000000000000301"], ln)
check("a post already linked to another clip isn't offered", all(c["video_id"] != "7714000000000000200" for c in ln["candidates"]))
check("the next look is scheduled later (3 h)", P._waiting("tiktok", T0 + 5000 + 3 * H - 10) == []
      and P._waiting("tiktok", T0 + 5000 + 3 * H + 10) == [two])
try:
    P.pick(two, "tiktok", "999")
    check("picking a post that wasn't found is refused", False)
except ValueError:
    check("picking a post that wasn't found is refused", True)
k = P.pick(two, "tiktok", "7714000000000000301")
check("'This one' links the post you picked", k == "tiktok:7714000000000000301" and two["posts"]["tiktok"]["state"] == "found"
      and "candidates" not in two["posts"]["tiktok"], two["posts"])

late = item(id="m3", title="He really thought that would work", post="#nova_plays #fyp",
            posts={"tiktok": {"state": "needed", "at": T0 - 5 * D, "why": "by_hand"}})
c = P.candidates(late, "tiktok", again["entries"], set())
check("posts from more than 48 h after the handoff aren't this clip", c == [], c)
short = item(id="m4", title="He really thought that would work", post="#nova_plays #fyp", start=0.0, end=12.0,
             posts={"tiktok": {"state": "needed", "at": T0 + 5000}})
c = P.candidates(short, "tiktok", again["entries"], set())
check("the right caption but another length: offered, not sure", c and not any(x["sure"] for x in c), c)

# YouTube: the Shorts tab, by title
fresh()
P.ITEMS = lambda: queue_items
P._add(item(id="yo"), P.parse_url(YT), "pasted", T0 - 30 * H)
fake.answers = [(YT_BOTCHECK, "")]
P.tick(T0 - 29 * H)
yt = item(id="y2", title="Chat called it", yt_text={"title": "CHAT CALLED IT 😭"}, platform="youtube",
          posts={"youtube": {"state": "needed", "at": T0, "why": "by_hand"}})
queue_items[:] = [yt]
fake.asked.clear()
P._load()["posts"]["youtube:BGQWPY4IigY"]["missed"] = ["1d"]             # a reading due would go first
fake.answers = [({"entries": [{"id": "Qx81abcdefg", "title": "CHAT CALLED IT 😭"}, {"id": "Zz00abcdefg", "title": "another short"}]}, "")]
P._state["last"].clear()
P.tick(T0 + 1900)
check("YouTube: the channel's Shorts tab, matched by title", fake.asked == [("profile", "https://www.youtube.com/@AllieSchnacky/shorts")]
      and yt["posts"]["youtube"].get("key") == "youtube:Qx81abcdefg", (fake.asked, yt["posts"]))

# no account known yet: no request, the clip waits for a pasted link
fresh()
nobody = item(id="z", posts={"tiktok": {"state": "needed", "at": T0}})
queue_items[:] = [nobody]
fake.asked.clear()
P._state["last"].clear()
check("no account known yet: nothing is sent", P.tick(T0 + 1900) == [("tiktok", "no_account")] and not fake.asked
      and nobody["posts"]["tiktok"]["why_find"] == "no_account")
queue_items[:] = []

# ---------------------------------------------------------------- 5.10.0: change link, stop, thumbnails
fresh()
P.ITEMS = lambda: queue_items
it = item(id="cl")
queue_items[:] = [it]
k = P.link(it, "tiktok", TT)
nk = P.relink(k, "https://www.tiktok.com/@nova/video/7714000000000000777")
check("Change link: the post moves, its readings start over", nk == "tiktok:7714000000000000777" and k not in P._load()["posts"]
      and P._load()["posts"][nk]["state"] == "waiting" and it["posts"]["tiktok"]["key"] == nk, (nk, it["posts"]))
for bad in ("https://youtu.be/BGQWPY4IigY", "nope"):
    try:
        P.relink(nk, bad)
        check(f"Change link refuses {bad}", False)
    except ValueError:
        check(f"Change link refuses {bad}", True)
check("Stop tracking", P.stop(nk) and P._load()["posts"][nk]["state"] == "stopped")
queue_items[:] = []

wd = tempfile.mkdtemp(prefix="vc_test_")
os.makedirs(os.path.join(wd, "thumbs"))
with open(os.path.join(wd, "thumbs", "t_12.jpg"), "wb") as f:
    f.write(b"\xff\xd8jpeg")
it = item(id="th", thumb="/files/p1/thumbs/t_12.jpg", workdir=wd)
k = P.link(it, "tiktok", TT)
thumb = P._load()["posts"][k]["clip"]["thumb"]
check("a post keeps its own copy of the clip's thumbnail", thumb == "/files/_views/7714000000000000001.jpg"
      and os.path.isfile(os.path.join(P.thumb_dir(), "7714000000000000001.jpg")), thumb)
P.forget("")
check("forgetting deletes the copy", not os.path.exists(os.path.join(P.thumb_dir(), "7714000000000000001.jpg")))
P.ITEMS = lambda: []
P.ON_CHANGE = lambda: None

# ---------------------------------------------------------------- the routes
import server  # noqa: E402
import render_queue  # noqa: E402

fresh()
srv, _ = server.start(7993)
PORT = srv.server_address[1]      # the one it got: another run may have 7993


def post_api(path, obj):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request("POST", path, body=json.dumps(obj).encode(), headers={"Content-Type": "application/json",
                                                                       "Host": f"127.0.0.1:{PORT}"})
    r = c.getresponse()
    data = json.loads(r.read() or b"{}")
    c.close()
    return r.status, data


def get_api(path):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request("GET", path, headers={"Host": f"127.0.0.1:{PORT}"})
    r = c.getresponse()
    data = json.loads(r.read() or b"{}")
    c.close()
    return r.status, data


try:
    qi = item(id="q1", status="done", platform="tiktok", rank=1, history=[])
    with server.queue_lock:
        server.queue.append(qi)
    code, out = post_api("/api/performance/link", {"item": "q1", "platform": "tiktok", "url": TT})
    check("POST /api/performance/link: saved, with the item's views back", code == 200 and out["item"]["views"][0]["link"] == "found",
          (code, out))
    check("... the queue's public item doesn't show the clip's signals", "feat" not in out["item"] and "learn_key" not in out["item"])
    code, out = post_api("/api/performance/link", {"item": "q1", "platform": "youtube", "url": TT})
    check("a TikTok link in the YouTube box is refused with a sentence", code == 400 and "TikTok link" in out.get("error", ""), out)
    code, out = post_api("/api/performance/link", {"item": "nope", "platform": "tiktok", "url": TT})
    check("an item that's gone: a sentence", code == 400 and "Exports" in out.get("error", ""), out)
    code, out = post_api("/api/performance/dismiss", {"item": "q1", "platform": "youtube"})
    check("POST /api/performance/dismiss", code == 200 and any(r["platform"] == "youtube" and r["link"] == "dismissed"
                                                               for r in out["item"]["views"]), out)
    code, out = get_api("/api/performance")
    check("GET /api/performance: Settings › Views", code == 200 and out["enabled"] is True and out["posts"] == 1, out)
    code, out = post_api("/api/performance/settings", {"enabled": False})
    check("POST /api/performance/settings switches it off", code == 200 and out["enabled"] is False, out)
    post_api("/api/performance/settings", {"enabled": True})
    code, out = post_api("/api/performance/check", {})
    check("POST /api/performance/check", code == 200 and "queued" in out, out)
    code, out = post_api("/api/queue/post_url", {"item": "q1", "url": YT})
    check("6.0.0: Exports › Submit (a campaign's post link) is gone", code == 404, (code, out))
    code, out = post_api("/api/performance/forget", {"account": ""})
    check("POST /api/performance/forget", code == 200 and out["posts"] == 0, out)
    check("queue items keep their posts through a save", "posts" in render_queue.queue_public(qi))
finally:
    srv.shutdown()

P.STOPPED.set()
print("PASSED" if not failures else f"FAILED: {len(failures)}: " + "; ".join(failures))
sys.exit(1 if failures else 0)
