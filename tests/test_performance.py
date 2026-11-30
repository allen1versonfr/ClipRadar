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
    try:
        os.remove(P._path())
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
check("not read again before 1 day", P.tick(T0 + 5 * H) == [] and len(fake.asked) == 1)

# Clip Radar closed for 2 days: the 1-day window passed, the 3-day reading is taken when it's due, not faked
check("closed past the 1-day window: nothing due yet", P.tick(T0 + 50 * H) == [])
post = P._load()["posts"][k]
check("the 1-day reading is missed, never faked", post["missed"] == ["1d"], post["missed"])
fake.answers = [(tt_info(72000), "")]
P.tick(T0 + 80 * H)
fake.answers = [(tt_info(84200), "")]
P.tick(T0 + 200 * H)
post = P._load()["posts"][k]
check("3-day and 7-day readings, then done", [s["m"] for s in post["snaps"]] == ["1h", "3d", "7d"]
      and post["state"] == "done" and post["snaps"][-1]["views"] == 84200, (post["snaps"], post["state"]))
check("a done post isn't read again", P.tick(T0 + 230 * H) == [] and len(fake.asked) == 3)
check("the age of each reading is kept", abs(post["snaps"][-1]["age_h"] - (200 * H - 120) / H) < 0.01, post["snaps"][-1])

# a post whose 7-day window passed while closed: kept, not read
fresh()
P._add(item(), P.parse_url(TT), "pasted", T0)
check("posted 11 days ago, never read: nothing to read, done", P.tick(T0 + 11 * 24 * H) == []
      and P._load()["posts"][k]["state"] == "done" and P._load()["posts"][k]["missed"] == ["1h", "1d", "3d", "7d"])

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
fake.asked.clear()
fake.answers = [(tt_info(9, vid="7714000000000000000"), "")]
P._state["last"].clear()
P.tick(T0 + 1.05 * H)                                    # the first of the three: its account isn't known to the post yet
entries = [dict(tt_info(100 + i, vid=f"77140000000000000{i:02d}")) for i in range(3)]
for i in (1, 2):
    P._load()["posts"][f"tiktok:77140000000000000{i:02d}"]["account"] = f"tiktok:{SECUID}"
P._load()["posts"]["tiktok:7714000000000000000"]["snaps"] = []
P._load()["posts"]["tiktok:7714000000000000000"]["state"] = "waiting"
fake.asked.clear()
fake.answers = [({"entries": entries}, "")]
P._state["last"].clear()
got = P.tick(T0 + 1.2 * H)
posts = P._load()["posts"]
check("3 due posts of one account: one profile request", fake.asked == [("profile", "https://www.tiktok.com/@novaclips.daily")]
      and got == [("tiktok", "ok")], (fake.asked, got))
check("each of them got its reading from the profile", all(posts[f"tiktok:77140000000000000{i:02d}"]["snaps"][-1]["via"] == "profile"
                                                           for i in range(3)), [posts[f"tiktok:77140000000000000{i:02d}"]["snaps"] for i in range(3)])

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
check("refused 3x in a row: TikTok is left alone for a day", site.get("paused_until") and site["paused_until"] - t == P.PAUSE, site)
check("... and Settings › Views says so", "tiktok" in P.view(t + 60)["paused"])
P._state["last"].clear()
P._load()["posts"][k]["next"] = 0
check("paused: nothing is sent to TikTok", P.tick(t + 3600) == [])
fake.answers = [(tt_info(77), "")]
P._state["last"].clear()
P.tick(t + P.PAUSE + 1)
check("after the pause a good reading clears it", "paused_until" not in P._load()["sites"]["tiktok"])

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

# campaign links already in Exports are imported once
fresh()
P._cache["data"] = None
d = P._load()
d["imported"] = False
items = [item(id="c1", post_url=TT), item(id="c2", post_url="https://discord.com/x"), item(id="c3", post_url="")]
P.import_campaign_links(items)
check("a campaign's TikTok link becomes a tracked post", items[0]["posts"]["tiktok"]["how"] == "campaign"
      and "tiktok:7714000000000000001" in P._load()["posts"] and "posts" not in items[1] and "posts" not in items[2])
P.import_campaign_links([item(id="c4", post_url=YT)])
check("... only once", "youtube:BGQWPY4IigY" not in P._load()["posts"])

# ---------------------------------------------------------------- the routes
import server  # noqa: E402
import render_queue  # noqa: E402

fresh()
PORT = 7993
srv, _ = server.start(PORT)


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
    check("a campaign's post link that's a Short is also where the clip went",
          code == 200 and qi["posts"]["youtube"]["how"] == "campaign", qi.get("posts"))
    code, out = post_api("/api/performance/forget", {"account": ""})
    check("POST /api/performance/forget", code == 200 and out["posts"] == 0, out)
    check("queue items keep their posts through a save", "posts" in render_queue.queue_public(qi))
finally:
    srv.shutdown()

P.STOPPED.set()
print("PASSED" if not failures else f"FAILED: {len(failures)}: " + "; ".join(failures))
sys.exit(1 if failures else 0)
