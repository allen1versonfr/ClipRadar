"""
Posting with nobody touching it (6.31.0): Upload all to YouTube, Shorts, Export VOD, Post selected and TikTok, in a real
browser against stand-ins that act like the real pages (fake_youtube_page.py, fake_studio.py).

Reported: Upload all with 9 segments opened 9 tabs and left all 9 on the Details step, to fill in and publish by hand.
The cause: YouTube's language list wasn't found, and the upload stopped there.

  python tests/test_post_all.py              # everything; or one part of it: batch, trouble, clips
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
DATA = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_STUDIO_HEADLESS"] = "1"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import cdp  # noqa: E402
import engine  # noqa: E402
import fake_studio  # noqa: E402
import fake_youtube_page as yt  # noqa: E402
import locations  # noqa: E402
import persist  # noqa: E402
import posting  # noqa: E402
import segments  # noqa: E402
import studio  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402
import ytclips  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---- the choices: nothing left to press, unless you turn it off
check("Press Post for me is on: YouTube", ytclips.load()["publish"] is True)
check("Press Post for me is on: TikTok", studio_auto.load_settings() == {"press_post": True})
persist.write_json(ytclips._file(), {"visibility": "unlisted", "kids": True, "publish": False, "tags": "a"})
got = ytclips.load()
check("settings from before 6.31.0: turned on once, who can see it kept", got["publish"] and got["visibility"] == "unlisted", got)
persist.write_json(ytclips._file(), {"visibility": "unlisted", "publish": True})
check("... it was on: public, as it published until now", ytclips.load()["visibility"] == "public")
ytclips.save({"publish": False})
check("... turned off by you: stays off", ytclips.load()["publish"] is False)
persist.write_json(studio_auto.settings_path(), {"press_post": False})
check("TikTok's from before 6.31.0: turned on once", studio_auto.load_settings()["press_post"] is True)
studio_auto.save_settings(False)
check("... turned off by you: stays off", studio_auto.load_settings()["press_post"] is False)
check("with Press Post for me on, private stays private",
      ytclips.upload_opts(ytclips.clean({"visibility": "private", "publish": True}))["visibility"] == "private")
ytclips.save(dict(ytclips.DEFAULTS))
studio_auto.save_settings(True)

if not studio_auto.find_browser():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        if os.path.isfile(exe):
            os.environ["CLIPRADAR_STUDIO_BROWSER"] = exe
    except Exception:
        pass
if not studio_auto.find_browser():
    print("SKIPPED: no Edge, Chrome or Playwright Chromium here")
    sys.exit(1 if failures else 0)


class Server:
    """What the uploads need of server.py's state."""
    def __init__(self):
        self.jobs, self.projects, self.queue, self.queue_lock = {}, {}, [], threading.RLock()

    def new_job(self, kind):
        j = {"id": f"j{len(self.jobs)}", "kind": kind, "status": "running", "step": "", "cancel": False, "result": None, "error": None}
        self.jobs[j["id"]] = j
        return j

    def run_job(self, job, fn):
        try:
            job.update(result=fn(), status="done")
        except engine.Cancelled:
            job["status"] = "cancelled"
        except Exception as e:      # noqa: BLE001
            job.update(status="error", error=str(e))

    @staticmethod
    def job_check(job):
        def c():
            if job["cancel"]:
                raise engine.Cancelled()
        return c

    @staticmethod
    def job_step(job):
        return lambda t: job.update(step=t)

    @staticmethod
    def save_queue_soon(_=0):
        pass


PARTS = sys.argv[1:] or ["batch", "trouble", "clips"]
S = Server()
root = locations.segments_dir()
os.makedirs(root, exist_ok=True)
TIMES = []


def batch(n, names="Part", titles=False, **page):
    """Upload all for an edit of n exported segments: (the page's server, its rows, the job)."""
    srv = yt.start(**page)
    ytclips.UPLOAD_URL = srv.url
    eid = f"e{len(S.jobs)}"
    files = []
    for i in range(n):
        p = os.path.join(root, f"{eid} {names} {i + 1}.mp4")
        with open(p, "wb") as f:
            f.write(b"\0" * 4096)
        files.append({"path": p, "name": os.path.basename(p), "length": 60.0})
    segments._edits = [{"id": eid, "pid": "p1", "name": "E", "video": "", "segments": [],
                        "last_export": {"files": files, "mode": "each", "at": time.time()}}]
    job = S.jobs[segments.upload_all(S, eid, {"items": [
        {"file": f["path"], "title": f"Story {i + 1}"} for i, f in enumerate(files)] if titles else []})["job"]]
    return srv, segments._upload_all[eid]["files"], job


def finish(srv):
    srv.shutdown()
    youtube_auto._sending.clear()
    for t in cdp.targets(studio_auto._state["port"]):       # the next page starts with no tab of this one's
        if t.get("url", "").startswith(srv.url):
            page = cdp.Page(t["webSocketDebuggerUrl"])
            page.eval("setTimeout(() => location.href = 'about:blank', 0), true")
            page.close()
    time.sleep(0.5)


try:
    if "batch" in PARTS:
        # ---- as reported: 9 segments, and YouTube's language list isn't where Clip Radar looks
        srv, rows, job = batch(9, language="missing", send=4.0)
        v = srv.videos_
        check("9 segments: all 9 published, nobody touching it", [x["state"] for x in v] == ["published"] * 9, (v, rows))
        check("... each once, in order, with its own title, public and not made for kids",
              [x["title"] for x in v] == [os.path.splitext(r["name"])[0] for r in rows]
              and all(x["times"] == 1 and x["vis"] == "PUBLIC" and x["kids"] == "no" for x in v), v)
        check("... in one tab, the page loaded once", (srv.tabs, srv.loads) == (1, 1), (srv.tabs, srv.loads))
        check("... and it's finished only once YouTube has every video", all(x["sent"] for x in v) and job["result"]["sent"] is True, job)
        check("... the screen says so for each", all(r["state"] == "published" for r in rows) and job["result"]["published"] == 9, rows)
        check("... with how long it took, without the sending", all(0 < r["took"] < 30 for r in rows), rows)
        TIMES.append(("Upload all, 9 segments (each)", sum(r["took"] for r in rows) / 9))
        links = [segments.youtube_states()[os.path.abspath(r["path"])] for r in rows]
        check("... kept as published", all(x["auto"] == "published" for x in links), links)
        finish(srv)

        # 6.40.0: each segment's own thumbnail goes with it, and none is no trouble
        import shutil

        import thumbnail
        jpg = os.path.join(HERE, "assets", "face.jpg")
        real_for = thumbnail.for_upload
        for has in (True, False):
            mine = {}

            def own(path, mine=mine):
                n = path[-5]
                if n not in "13":
                    return ""
                mine[n] = os.path.join(root, f"thumb {n}.jpg")
                shutil.copy(jpg, mine[n])
                return mine[n]
            thumbnail.for_upload = own
            youtube_auto.THUMB_WAIT = 2
            srv, rows, job = batch(3, thumb=has)
            thumbnail.for_upload = real_for
            check("thumbnails: " + ("each on its own video" if has else "YouTube has no box for one: all published, and it says so"),
                  [(x["state"], x["thumb"]) for x in srv.videos_] == [("published", f"thumb {i}.jpg" if has and i != 2 else "") for i in (1, 2, 3)]
                  and [bool(r["thumbnail"]) for r in rows if r["state"] == "published"] == [not has, False, not has], (srv.videos_, rows))
            finish(srv)

        for lang, want in (("ok", "English"), ("named", "English"), ("deaf", "")):
            srv, rows, job = batch(2, language=lang)
            check(f"language list '{lang}': published{', in English' if want else ' all the same'}",
                  [(x["state"], x.get("language")) for x in srv.videos_] == [("published", want)] * 2, srv.videos_)
            finish(srv)

    if "trouble" in PARTS:
        srv, rows, job = batch(3, titles=True, late=True)
        check("YouTube puts the file's name back: each still published with the title you gave it", [(x["state"], x["title"]) for x in srv.videos_]
              == [("published", f"Story {i}") for i in (1, 2, 3)], srv.videos_)
        finish(srv)

        srv, rows, job = batch(5, limit=3)
        check("the day's upload limit: 3 published, the other 2 say why and nothing else is tried",
              [r["state"] for r in rows] == ["published"] * 3 + ["failed"] * 2 and all("upload limit" in r["error"] for r in rows[3:])
              and len(srv.videos_) == 3, rows)
        finish(srv)
        # 6.66.0: and the next batch doesn't put more in: they'd be left as drafts
        check("... the limit is remembered for the next uploads, for 24 hours", youtube_auto.limit_until() > time.time() + 23 * 3600,
              youtube_auto.limit_until())
        srv, rows, job = batch(2)
        check("... a batch started after it puts nothing in, and says why", not srv.videos_ and all(r["state"] == "failed" and
              "upload limit" in r["error"] for r in rows), (srv.videos_, rows))
        finish(srv)
        youtube_auto.clear_limit()

        # 6.31.1, reported: it stopped on the last step with Public picked and "Checking 4%" at the bottom. YouTube asks
        # about its checks there, and Go back was pressed instead of Publish anyway
        for name, page in (("YouTube still checking: Publish anyway, not Go back", {"checks": True}),
                           ("... in a language Clip Radar doesn't know", {"checks": "words"}),
                           ("a press of Publish the page didn't take is made again", {"deaf_publish": 1})):
            srv, rows, job = batch(2, **page)
            check(f"{name}: published, once each", [(x["state"], x.get("times"), x.get("vis")) for x in srv.videos_]
                  == [("published", 1, "PUBLIC")] * 2 and all(r["state"] == "published" for r in rows), (srv.videos_, rows))
            finish(srv)

        # 6.41.0, reported: Upload all breaks after one or two. YouTube's "Video published" also says it's still checking, which
        # was taken for its question: each video was waited on for a minute, then counted as not out
        srv, rows, job = batch(6, checks="published", send=1.0)
        check("6 videos, each published while YouTube is still checking it: all said to be out, once each, on one page",
              [(x["state"], x.get("times")) for x in srv.videos_] == [("published", 1)] * 6 and all(r["state"] == "published" for r in rows)
              and (srv.tabs, srv.loads) == (1, 1), (srv.videos_, rows, srv.tabs, srv.loads))
        check("... without waiting for the checks", all(r["took"] < 30 for r in rows), [r["took"] for r in rows])
        finish(srv)

        # no way to a second upload on the page: a video still being sent isn't cancelled by loading it again
        srv, rows, job = batch(2, create=False, send=6.0)
        check("no Create button: another tab, and nothing being sent is cancelled",
              [x["state"] for x in srv.videos_] == ["published"] * 2 and srv.tabs == 2, (srv.videos_, srv.tabs))
        finish(srv)

        # the connection to the window drops with the video in: it goes on in the same dialog
        real, dropped = youtube_auto._set_english, []

        def drop(page, step, check_):
            if not dropped:
                dropped.append(1)
                raise cdp.CDPError("The browser window was closed.")
            return real(page, step, check_)
        youtube_auto._set_english = drop
        srv, rows, job = batch(1)
        youtube_auto._set_english = real
        check("the connection drops half-way: published, once", [(x["state"], x["times"]) for x in srv.videos_] == [("published", 1)], (srv.videos_, rows))
        finish(srv)

        # the window doesn't open for one of them at first: tried again after the others
        real_up, tries = youtube_auto.upload_youtube, []

        def flaky(path, *a, **k):
            tries.append(os.path.basename(path)[-5])
            if tries == ["1"]:
                raise studio_auto.StudioError("browser", "The browser wouldn't open.")
            return real_up(path, *a, **k)
        youtube_auto.upload_youtube = flaky
        srv, rows, job = batch(2)
        youtube_auto.upload_youtube = real_up
        check("one that couldn't start goes up after the others", tries == ["1", "2", "1"]
              and [r["state"] for r in rows] == ["published"] * 2, (tries, rows))
        finish(srv)
        check("an upload that stopped once Publish was pressed isn't uploaded again by a batch",
              ytclips.may_be_out({"auto": "failed", "step": "publish"}) and ytclips.may_be_out({"auto": "failed", "step": "post"})
              and not ytclips.may_be_out({"auto": "failed", "step": "details"}))

        # 6.41.0: a tab is left alone until it can have sent everything it was given, and one left for hours is opened again
        class _Tab:
            id = "tab-1"

            def eval(self, js, timeout=0):
                return []
        big, small = os.path.join(root, "big.mp4"), os.path.join(root, "small.mp4")
        with open(big, "wb") as f:
            f.truncate(900_000_000)
        with open(small, "wb") as f:
            f.truncate(1_000_000)
        youtube_auto._mark_sending(_Tab, big)
        after_big = youtube_auto._sending["tab-1"]
        youtube_auto._mark_sending(_Tab, small)
        check("6.41.0: a short video after a long one doesn't end the long one's time", youtube_auto._sending["tab-1"] >= after_big,
              (after_big, youtube_auto._sending))
        youtube_auto._sending.clear()
        check("... and a page that says it's sending is busy past its time", not youtube_auto._busy(_Tab())
              and youtube_auto._busy(type("T", (), {"id": "tab-2", "eval": lambda self, js, timeout=0: [40]})()))
        real_targets, real_page, real_same = cdp.targets, cdp.Page, youtube_auto._same_page
        try:
            cdp.targets = lambda port: [{"type": "page", "webSocketDebuggerUrl": "ws", "id": "tab-1", "url": "https://studio.youtube.com/"}]
            cdp.Page, youtube_auto._same_page = (lambda ws, i="": _Tab()), lambda page, check_: True
            fresh = youtube_auto._yt_tab(1, "https://studio.youtube.com/")[1]
            youtube_auto._used["tab-1"] = time.time() - youtube_auto.STALE - 1
            old = youtube_auto._yt_tab(1, "https://studio.youtube.com/")[1]
        finally:
            cdp.targets, cdp.Page, youtube_auto._same_page = real_targets, real_page, real_same
        check("6.41.0: a page left overnight is opened again, one just used isn't", fresh is True and old is False, (fresh, old))

        # ---- Press Post for me off: a draft each, on one page
        ytclips.save({"publish": False})
        srv, rows, job = batch(2, send=3.0)
        check("6.41.0: drafts are sent in full too before it says it's done", all(x["sent"] for x in srv.videos_), srv.videos_)
        check("Press Post for me off: nothing published, one tab", not [x for x in srv.videos_ if x["state"] == "published"]
              and srv.tabs == 1 and all(r["state"] == "ready" for r in rows), (srv.videos_, srv.tabs))
        finish(srv)
        ytclips.save({"publish": True})

    if "clips" in PARTS:
        # ---- Shorts: clips from Exports, one after another
        clips = []
        for i in range(3):
            p = os.path.join(DATA, f"clip{i}.mp4")
            with open(p, "wb") as f:
                f.write(b"\0" * 4096)
            clips.append({"id": f"c{i}", "status": "done", "platform": "tiktok", "path": p, "title": f"Clip {i}",
                          "post": f"Wild moment {i} #clips", "link": "https://twitch.tv/videos/1?t=1m", "name_fields": {"streamer": "<Miraclips>"}})
        srv = yt.start(language="missing", send=3.0)
        ytclips.UPLOAD_URL = srv.url
        for it in clips:
            posting.youtube_job(S, it, quiet=True)
        check("Shorts: 3 clips published with their captions as titles, in one tab",
              [(x["state"], x["title"]) for x in srv.videos_] == [("published", f"Wild moment {i}") for i in range(3)] and srv.tabs == 1,
              (srv.videos_, srv.tabs, [it["yt"] for it in clips]))
        check("... angle brackets YouTube refuses are left out of the description",
              all("Miraclips" in x["description"] and "<" not in x["description"] for x in srv.videos_), srv.videos_)
        TIMES.append(("Shorts (each)", sum(it["yt"]["took"] for it in clips) / 3))
        finish(srv)

        # ---- TikTok: posted with nothing pressed by you, and a clip left for you isn't thrown away
        tt = fake_studio.start("popups")
        studio.STUDIO_URL = tt.url
        for it in clips[:2]:
            posting.tiktok_job(S, it, studio_auto.load_settings()["press_post"], quiet=True)
        check("TikTok: both clips posted, pop-ups closed", [x["caption"].strip() for x in tt.posted] ==
              ["Wild moment 0 #clips", "Wild moment 1 #clips"] and all(it["handoff"]["auto"] == "posted" for it in clips[:2]),
              (tt.posted, [it["handoff"] for it in clips[:2]]))
        TIMES.append(("TikTok (each)", sum(it["handoff"]["took"] for it in clips[:2]) / 2))
        for it in clips[1:]:
            posting.tiktok_job(S, it, False, quiet=True)
        port = studio_auto._state["port"]
        waiting = [t for t in cdp.targets(port) if t.get("url", "").startswith(tt.url)]
        check("TikTok with Press Post for me off: the first clip still waits for you in its tab", len(waiting) == 2, len(waiting))
        tt.shutdown()
finally:
    studio_auto._close_profile_browser()

print("\nClip Radar's own time, without the video being sent:")
for name, secs in TIMES:
    print(f"  {name}: {secs:.1f} s")
print(f"\n{len(failures)} failed: {failures}" if failures else "\nall passed")
sys.exit(1 if failures else 0)
