"""
5.24.0: posts made outside Clip Radar get a real cover in Results (the image fetch faked; no network).

- Find links in Studio keeps the cover each row showed, and the post's cover is saved in Clip Radar's own folder
  (performance.thumb_dir(), served at /files/_views/…), since TikTok's addresses stop working after a few hours;
- without one from Studio: YouTube's own image of the video, TikTok's oEmbed answer, or what yt-dlp said;
- posts added before this version, with none, are filled in by a background pass, newest first, a gap between fetches;
  a failed fetch doesn't stop the rest and is tried again later, then given up (Results shows a placeholder);
- a forgotten post's cover file goes with it; Find links in Studio reads hundreds of posts and adds every one.

  python tests/test_post_covers.py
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
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import fake_studio  # noqa: E402
import performance as P  # noqa: E402
import studio_links  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


JPG = fake_studio.COVER
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
D = 86400.0
NOW = float(int(time.time()))


class Web:
    """The internet, faked: url -> bytes, or an exception to raise. Records what was asked for."""

    def __init__(self):
        self.pages, self.asked = {}, []

    def __call__(self, url):
        self.asked.append(url)
        got = self.pages.get(url)
        if got is None:
            raise OSError(f"404 {url}")
        if isinstance(got, Exception):
            raise got
        return got, "image/jpeg"


web = Web()
P.FETCH = web
P.ITEMS = lambda: []


def fresh():
    P.reset_cache()
    try:
        os.remove(P._path())
    except OSError:
        pass
    web.pages.clear()
    web.asked.clear()


def tid(t: float, n: int = 1) -> str:
    return str((int(t) << 32) + n)


def thumb_file(addr: str) -> str:
    return os.path.join(P.thumb_dir(), addr.rsplit("/", 1)[-1])


# ---------------------------------------------------------------- what an image is
check("an image is told by its bytes; an error page isn't one", P._image_ext(JPG) == ".jpg" and P._image_ext(PNG) == ".png"
      and P._image_ext(b"RIFF\0\0\0\0WEBPVP8 ") == ".webp" and P._image_ext(b"<!doctype html>") == "")

# ---------------------------------------------------------------- Studio's cover first, saved locally
fresh()
old, new = tid(NOW - 200 * D, 1), tid(NOW - 2 * D, 2)
rows = studio_links.rows_of("tiktok", [
    {"id": new, "href": f"https://www.tiktok.com/@me/video/{new}", "text": "newer one", "thumb": f"https://p16.tiktokcdn.com/{new}.jpeg?x-expires=1"},
    {"id": old, "href": f"https://www.tiktok.com/@me/video/{old}", "text": "an old one", "thumb": ""}])
res = P.from_studio("tiktok", rows, items=[], now=NOW)
d = P._load()["posts"]
check("Find links in Studio adds the posts, keeping the cover a row showed", res["added"] == 2
      and d[P.key_of("tiktok", new)]["clip"]["thumb_src"] == f"https://p16.tiktokcdn.com/{new}.jpeg?x-expires=1"
      and d[P.key_of("tiktok", old)]["clip"]["thumb"] == "", d[P.key_of("tiktok", new)]["clip"])
check("... and wakes the covers' background pass", P._thumb_wake.is_set())
web.pages[f"https://p16.tiktokcdn.com/{new}.jpeg?x-expires=1"] = JPG
oembed = "https://www.tiktok.com/oembed?url=" + __import__("urllib.parse").parse.quote(f"https://www.tiktok.com/@me/video/{old}", safe="")
web.pages[oembed] = json.dumps({"thumbnail_url": f"https://p16.tiktokcdn.com/oe-{old}.jpeg"}).encode()
web.pages[f"https://p16.tiktokcdn.com/oe-{old}.jpeg"] = PNG
waits = []
n = P.fill_thumbs(now=NOW, sleep=waits.append)
d = P._load()["posts"]
a_new, a_old = d[P.key_of("tiktok", new)]["clip"]["thumb"], d[P.key_of("tiktok", old)]["clip"]["thumb"]
check("the covers are fetched, newest post first, a gap between two", n == 2 and web.asked[0].startswith("https://p16.tiktokcdn.com/" + new)
      and waits == [P.THUMB_GAP], (n, web.asked, waits))
check("... saved in Clip Radar's own folder, the post pointing at the copy", a_new == f"/files/_views/{new}.jpg"
      and open(thumb_file(a_new), "rb").read() == JPG and "thumb_src" not in d[P.key_of("tiktok", new)]["clip"], a_new)
check("... a post with none from Studio gets TikTok's oEmbed cover", a_old == f"/files/_views/{old}.png" and os.path.isfile(thumb_file(a_old)), a_old)
check("Results shows it", any(p["thumb"] == a_new for p in P.results([], days=0, now=NOW)["items"]))
check("... and nothing is fetched again", P.fill_thumbs(now=NOW, sleep=waits.append) == 0 and len(web.asked) == 3, web.asked)

# ---------------------------------------------------------------- YouTube: its own image, when Studio gave none
fresh()
P.from_studio("youtube", [{"id": "BGQWPY4IigY", "url": "https://www.youtube.com/shorts/BGQWPY4IigY", "caption": "x", "at": NOW - 9 * D, "thumb": ""}],
              items=[], now=NOW)
web.pages["https://i.ytimg.com/vi/BGQWPY4IigY/hqdefault.jpg"] = JPG
P.fill_thumbs(now=NOW, sleep=lambda s: None)
check("YouTube: the video's own image from i.ytimg.com, no sign-in", P._load()["posts"]["youtube:BGQWPY4IigY"]["clip"]["thumb"]
      == "/files/_views/BGQWPY4IigY.jpg" and web.asked == ["https://i.ytimg.com/vi/BGQWPY4IigY/hqdefault.jpg"], web.asked)

# ---------------------------------------------------------------- posts from before, failures, giving up
fresh()
d = P._load()
for i in range(6):                         # added by 5.22.0, with no cover
    vid = f"old{i}xxxxxxx"[:11]
    d["posts"][f"youtube:{vid}"] = {"platform": "youtube", "video_id": vid, "url": f"https://www.youtube.com/shorts/{vid}",
                                    "posted_at": NOW - (i + 1) * D, "state": "done", "snaps": [], "clip": {"title": "t", "thumb": ""}}
    if i != 2:
        web.pages[f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"] = JPG
web.pages["https://i.ytimg.com/vi/old1xxxxxxx/hqdefault.jpg"] = b"<html>not an image</html>"
n = P.fill_thumbs(now=NOW, sleep=lambda s: None)
d = P._load()["posts"]
check("posts added before this version get theirs; a failed one doesn't stop the rest", n == 4
      and [bool(d[f"youtube:old{i}xxxxxxx"]["clip"]["thumb"]) for i in range(6)] == [True, False, False, True, True, True],
      [d[f"youtube:old{i}xxxxxxx"]["clip"] for i in range(3)])
c = d["youtube:old2xxxxxxx"]["clip"]
check("... a failed one is tried again later", c["thumb_fails"] == 1 and c["thumb_next"] == NOW + P.THUMB_AGAIN[0], c)
web.asked.clear()
check("... not before then", P.fill_thumbs(now=NOW + 60, sleep=lambda s: None) == 0 and web.asked == [], web.asked)
t = NOW
for _ in P.THUMB_AGAIN:
    t += 25 * 3600
    P.fill_thumbs(now=t, sleep=lambda s: None)
c = P._load()["posts"]["youtube:old2xxxxxxx"]["clip"]
check("... and given up after a few tries: none (Results shows a placeholder)", c.get("thumb_none") is True and c["thumb"] == "", c)
web.asked.clear()
P.fill_thumbs(now=t + 9 * D, sleep=lambda s: None)
check("... never asked for again", "https://i.ytimg.com/vi/old2xxxxxxx/hqdefault.jpg" not in web.asked, web.asked)
P.from_studio("youtube", [{"id": "old2xxxxxxx", "url": "https://www.youtube.com/shorts/old2xxxxxxx", "caption": "t", "at": NOW - 3 * D,
                           "thumb": "https://i9.ytimg.com/vi/old2xxxxxxx/mqdefault.jpg?sqp=1"}], items=[], now=NOW)
web.pages["https://i9.ytimg.com/vi/old2xxxxxxx/mqdefault.jpg?sqp=1"] = JPG
P.fill_thumbs(now=t + 9 * D, sleep=lambda s: None)
check("... until Studio shows a cover for it again", P._load()["posts"]["youtube:old2xxxxxxx"]["clip"]["thumb"] == "/files/_views/old2xxxxxxx.jpg")

# yt-dlp's cover, from a reading
post = P._load()["posts"]["youtube:old1xxxxxxx"]
P._record(post, {"view_count": 5, "thumbnail": "https://i.ytimg.com/vi/old1xxxxxxx/oar2.jpg"}, (P.LIFE, 0, 0), NOW, "page")
check("a reading's cover (yt-dlp's thumbnail) is tried for a post with none", post["clip"].get("thumb_src") == "https://i.ytimg.com/vi/old1xxxxxxx/oar2.jpg"
      and "thumb_fails" not in post["clip"], post["clip"])

# forgotten: its cover goes
addr = P._load()["posts"]["youtube:old0xxxxxxx"]["clip"]["thumb"]
check("a forgotten post's cover file goes with it", os.path.isfile(thumb_file(addr)) and (P.forget(), not os.path.isfile(thumb_file(addr)))[1])

# a cover fetched for a post forgotten meanwhile isn't left behind
fresh()
P._load()["posts"]["youtube:zzzzzzzzzzz"] = {"platform": "youtube", "video_id": "zzzzzzzzzzz", "posted_at": NOW, "snaps": [], "clip": {"thumb": ""}}


def gone_meanwhile(url):
    P._load()["posts"].clear()
    return JPG, "image/jpeg"


P.FETCH = gone_meanwhile
P.fill_thumbs(now=NOW, sleep=lambda s: None)
check("... nor one fetched for a post forgotten while it came", not os.path.exists(os.path.join(P.thumb_dir(), "zzzzzzzzzzz.jpg")))
P.FETCH = web

# ---------------------------------------------------------------- a big account: every post read is added
fresh()
many = fake_studio.many(900, now=NOW)
rows = studio_links.rows_of("tiktok", [{"id": p["vid"], "href": f"https://www.tiktok.com/@fake.account/video/{p['vid']}",
                                        "text": p["caption"], "thumb": f"http://x/cover/{p['vid']}.jpg"} for p in many])
res = P.from_studio("tiktok", rows, items=[], now=NOW)
check("Find links in Studio: all 900 posts read are added, none skipped", res["added"] == 900 and len(P._load()["posts"]) == 900, res)

P.STOPPED.set()
print("PASSED" if not failures else f"FAILED: {len(failures)}: " + "; ".join(failures))
sys.exit(1 if failures else 0)
