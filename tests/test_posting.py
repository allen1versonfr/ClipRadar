"""
The upload jobs shared by Exports' buttons and scheduled posts (5.11.0, posting.py; scheduled posting phase A0).

  - press_post / publish passed in is what's used, for that upload only: Settings › TikTok's and Settings › YouTube's
    Press Post for me are never changed by it.
  - quiet (a scheduled post, maybe while you're away): a failure opens neither File Explorer nor your browser, and
    the item still says the upload stopped and why.
  - not quiet (the buttons): as before, the file is shown and the window named.

  python tests/test_posting.py
"""

from __future__ import annotations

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
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import posting  # noqa: E402
import studio  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402
import ytclips  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


class FakeS:
    """The bits of server posting.py uses; jobs run straight away, in this thread."""

    def __init__(self):
        self.jobs = {}

    def new_job(self, kind):
        j = {"id": f"j{len(self.jobs)}", "kind": kind, "status": "running", "step": "", "result": None, "error": None, "cancel": False}
        self.jobs[j["id"]] = j
        return j

    def run_job(self, job, fn):
        try:
            job["result"] = fn()
            job["status"] = "done"
        except Exception as e:
            job["status"], job["error"] = "error", str(e)

    def save_queue_soon(self, delay=0.3):
        pass

    def job_step(self, job):
        return lambda s: job.__setitem__("step", s)

    def job_check(self, job):
        return lambda: None


clip = os.path.join(tempfile.mkdtemp(prefix="vc_clip_"), "clip.mp4")
open(clip, "wb").write(b"x" * 1000)
studio_auto.available = lambda: True
studio_auto.save_settings(press_post=False)
ytclips.save({"publish": False})


def item():
    return {"id": "it1", "pid": "p", "clip_id": 1, "title": "Big play", "post": "Big play #fyp", "path": clip,
            "status": "done", "start": 0.0, "end": 20.0, "platform": "tiktok"}


# ---- TikTok: Post pressed for this upload only
seen = {}


def up_ok(path, caption, press_post, url, step, check=lambda: None):
    seen["press"] = press_post
    return {"posted": True, "pressed": True}


studio_auto.upload = up_ok
S = FakeS()
it = item()
r = posting.tiktok_job(S, it, True, quiet=True)
check("tiktok: Post is pressed when asked, with Press Post for me off", seen.get("press") is True, seen)
check("tiktok: Settings › TikTok is unchanged", studio_auto.load_settings()["press_post"] is False)
check("tiktok: the item says Posted", it["handoff"]["auto"] == "posted", it.get("handoff"))
check("tiktok: it returns the job", r["job"] in S.jobs and r["press_post"] is True, r)


# ---- the step that presses Post is on disk before the click (5.11.0): after a crash, Clip Radar knows it may have posted
saved = []


def up_steps(path, caption, press_post, url, step, check=lambda: None):
    for s_ in ("Opening TikTok Studio", "Putting the video in", "Typing the caption", "Uploading the video to TikTok"):
        step(s_)
    seen["before_post"] = list(saved)
    step("Pressing Post")
    seen["at_post"] = list(saved)
    return {"posted": True, "pressed": True}


studio_auto.upload = up_steps
S = FakeS()
S.save_queue = lambda: saved.append(dict(it["handoff"]))
it = item()
posting.tiktok_job(S, it, True, quiet=True)
check("tiktok: each step is kept on the clip", seen["before_post"] == [], seen)
check("tiktok: Pressing Post is saved before the click", seen["at_post"] and seen["at_post"][-1].get("step") == "post", seen)

# ---- TikTok: a failure, quiet and not
def up_fail(path, caption, press_post, url, step, check=lambda: None):
    raise studio_auto.StudioError("sign-in", "TikTok Studio didn't open after signing in.")


studio_auto.upload = up_fail
studio.opened.clear()
it = item()
S = FakeS()
r = posting.tiktok_job(S, it, True, quiet=True)
j = S.jobs[r["job"]]
check("tiktok quiet: the job fails with the reason", j["status"] == "error" and "signing in" in (j["error"] or ""), j)
check("tiktok quiet: nothing is opened on the PC", studio.opened == [], studio.opened)
check("tiktok quiet: the item says the upload stopped, and where",
      it["handoff"]["auto"] == "failed" and it["handoff"]["step"] == "sign-in", it["handoff"])
studio.opened.clear()
it = item()
S = FakeS()
r = posting.tiktok_job(S, it, False)
check("tiktok by hand: the video is shown in File Explorer, as before", ("reveal", clip) in studio.opened, studio.opened)
check("tiktok by hand: the message says where to finish", "File Explorer" in (S.jobs[r["job"]]["error"] or ""))

# ---- YouTube: Publish for this upload only
seen.clear()


def yt_ok(path, title, description, url, step, check=lambda: None, opts=None):
    seen["opts"] = opts
    return {"ready": True, "published": bool(opts and opts.get("publish"))}


youtube_auto.upload_youtube = yt_ok
it = item()
S = FakeS()
posting.youtube_job(S, it, publish=True, quiet=True)
check("youtube: Publish is pressed when asked, with Press Post for me off", (seen.get("opts") or {}).get("publish") is True, seen)
check("youtube: and it goes out Public, not made for kids", seen["opts"]["visibility"] == "public" and seen["opts"]["kids"] is False, seen)
check("youtube: Settings › YouTube is unchanged", ytclips.load()["publish"] is False)
check("youtube: the item says Published", it["yt"]["auto"] == "published", it.get("yt"))
posting.youtube_job(S, item(), quiet=False)
check("youtube without publish: Settings › YouTube decides (off)", seen["opts"]["publish"] is False, seen)


def yt_fail(path, title, description, url, step, check=lambda: None, opts=None):
    raise studio_auto.StudioError("details", "YouTube Studio's page didn't respond as expected.")


youtube_auto.upload_youtube = yt_fail
studio.opened.clear()
it = item()
S = FakeS()
r = posting.youtube_job(S, it, publish=True, quiet=True)
check("youtube quiet: nothing is opened on the PC", studio.opened == [], studio.opened)
check("youtube quiet: the item says it failed", it["yt"]["auto"] == "failed" and it["yt"]["step"] == "details", it["yt"])

# ---- 6.63.0: stopped once Post or Publish was pressed, it may be out: the item keeps that step, so nothing sends it again
import engine  # noqa: E402


def ends(words, error):
    def up(*a, **k):
        step = next(x for x in a[3:] if callable(x))
        for w in words:
            step(w)
        raise error
    return up


for kind, key, press, job in (("tiktok", "handoff", "Pressing Post", posting.tiktok_job), ("youtube", "yt", "Publishing", posting.youtube_job)):
    for what, error in (("cancelled", engine.Cancelled()), ("an unexpected error", ValueError("odd")),
                        *([("the window lost", studio_auto.StudioError("details", "Lost contact"))] if kind == "youtube" else [])):
        for words in ((), (press,)):
            studio_auto.upload = youtube_auto.upload_youtube = ends(words, error)
            it = item()
            job(FakeS(), it, True, quiet=True)
            check(f"{kind}: {what} {'after' if words else 'before'} {press}: {'it may be out' if words else 'it can go again'}",
                  it[key]["auto"] == "failed" and ytclips.may_be_out(it[key]) is bool(words), it[key])
check("and it says so", "may be out already" in it["yt"]["error"], it["yt"])

print("PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
