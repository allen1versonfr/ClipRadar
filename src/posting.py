"""
The uploads a clip makes to TikTok and YouTube, as jobs (5.11.0, scheduled posting phase A0): the same code runs when
you press Upload to TikTok / Upload to YouTube in Exports and when a scheduled post's time comes (poster.py).

  tiktok_job(S, it, press_post, quiet=False)     Upload to TikTok in Clip Radar's own window   {"job", "press_post"}
  youtube_job(S, it, publish=None, quiet=False)  the clip to YouTube as a Short (ytclips.start_upload)

press_post / publish: whether Post (Publish) is pressed. A scheduled post passes True for that post only: Settings ›
TikTok and Settings › YouTube are never changed by it. quiet: a failure doesn't open File Explorer or your browser
(a scheduled post runs while you may be away; the clip's panel still offers Show in folder).

Moved out of routes.py (/api/handoff's job), no change for the buttons. docs/plans/scheduled-posting.md, phase A0.
"""

from __future__ import annotations

import time


def save(S, it: dict):
    """What the item says about its posts, kept: with the queue, or with Results for one that isn't in Exports (a
    compilation, 6.37.0)."""
    if it.get("result_kind"):
        import performance
        performance._save()
    else:
        S.save_queue_soon()


def save_now(S, it: dict | None = None):
    """The queue (and every post's state on it) to disk now: atomically, not after the usual short delay."""
    if it and it.get("result_kind"):
        return save(S, it)
    fn = getattr(S, "save_queue", None)
    try:
        fn() if fn else S.save_queue_soon(0)
    except Exception:
        S.save_queue_soon(0)


def kept_step(S, job: dict, it: dict, key: str, names: dict):
    """The job's step, also kept on the item (it[key]["step"]) as the upload goes. The step that presses Post (or
    Publish) is saved to disk before the click (5.11.0): after a crash or a power cut, Clip Radar then knows whether
    Post may have been pressed, so it never posts a clip twice."""
    show = S.job_step(job)

    def step(text: str):
        show(text)
        name = names.get(text)
        rec = it.get(key)
        if name and isinstance(rec, dict) and rec.get("step") != name:
            rec["step"] = name
            if name in ("post", "publish"):
                save_now(S, it)
    return step


PRESSED = ("post", "publish")


def stop(rec: dict, step: str, error: str, site: str):
    """An upload that ended without its answer (cancelled, Clip Radar closing, an unexpected error). Once Post or Publish
    was pressed the item keeps that step (6.63.0): it was overwritten, so a clip that had gone out was posted again."""
    if rec.get("step") in PRESSED:
        step = rec["step"]
        error = (f"It stopped after Clip Radar pressed {'Post' if step == 'post' else 'Publish'}, so it may be out already. "
                 f"Look on {site} before you upload it again.")
    rec.update(auto="failed", step=step, error=error)


def tiktok_job(S, it: dict, press_post: bool, quiet: bool = False, how: str = "by_hand", schedule_at: str = "") -> dict:
    """Start uploading the clip to TikTok Studio in Clip Radar's own window. Returns {"job": id, "press_post": bool};
    the job's result is studio_auto.upload's ({"posted", "pressed", "url"?}). Raises RuntimeError when it can't start."""
    import engine
    import outcome
    import performance
    import studio
    import studio_auto
    if not studio_auto.available():
        raise RuntimeError("Clip Radar needs Microsoft Edge or Google Chrome to upload for you.")
    job = S.new_job("studio")
    it["handoff"] = {"at": time.time(), "url": studio.STUDIO_URL, "auto": "working", "job": job["id"]}
    performance.track(it, "tiktok", how=how)       # 5.9.0: its link, once known (below), or pasted
    save(S, it)

    def go():
        try:
            with studio_auto.in_background(how == "scheduled"):
                r = studio_auto.upload(it.get("path", ""), studio.caption(it.get("title", ""), it.get("post", "")),
                                       press_post, studio.STUDIO_URL, kept_step(S, job, it, "handoff", studio_auto.STEP_OF), S.job_check(job),
                                       **({"schedule_at": schedule_at} if schedule_at else {}))
        except studio_auto.ScheduleRefused as e:
            # 5.13.0: TikTok's own schedule wasn't set (nothing final pressed): the caller falls back to posting it itself
            outcome.log("upload", "failed", site="tiktok", step="schedule box", scheduled="native")
            it["handoff"].update(auto="failed", step="schedule box", error=e.why)
            save(S, it)
            raise
        except studio_auto.StudioError as e:
            outcome.log("upload", "failed", site="tiktok", step=e.step, **({"scheduled": "yes"} if how == "scheduled" else {}))
            it["handoff"].update(auto="failed", step=e.step, error=str(e))
            save(S, it)
            if quiet:
                raise RuntimeError(str(e)) from None
            studio.reveal(it.get("path", ""))           # finish it by hand: the file, shown
            where = "the TikTok window"
            if e.step == "browser":                     # no such window: TikTok Studio in your own Edge
                studio.open_studio(studio_auto.find_browser())
                where = "TikTok Studio, opening in your browser now"
            raise RuntimeError(f"{e} The video is selected in File Explorer and the caption is copied, "
                               f"so you can finish in {where}.") from None
        except engine.Cancelled:
            outcome.log("upload", "cancelled", site="tiktok")
            # 4.45: stopped (Clip Radar closing): it stayed "Uploading…" for good
            stop(it["handoff"], "stopped", "The upload was stopped before it finished.", "TikTok")
            save(S, it)
            raise
        except Exception as e:
            outcome.log("upload", "failed", site="tiktok", step="error")
            # 4.45: anything else also left it "Uploading…" for good, and blocked the button's status
            stop(it["handoff"], "browser", str(e)[:300] or type(e).__name__, "TikTok")
            save(S, it)
            raise
        outcome.log("upload", "ok", site="tiktok", posted=r["posted"], pressed=r["pressed"],
                    **({"scheduled": "yes"} if how == "scheduled" else {}))
        it["handoff"].update(took=r.get("took", 0), auto="scheduled" if r.get("scheduled") else "posted" if r["posted"] else "pressed" if r["pressed"] else "ready",
                             **({"for": r.get("at", "")} if r.get("scheduled") else {}))
        if r.get("url") or r.get("posted"):
            # read from TikTok's list of posts; posted but not read there: looked for on your profile
            performance.track(it, "tiktok", r.get("url", ""), "studio")
        save(S, it)
        return r
    S.run_job(job, go)
    return {"job": job["id"], "press_post": bool(press_post)}


def youtube_job(S, it: dict, publish=None, quiet: bool = False, how: str = "by_hand", schedule_at: str = "") -> dict:
    """The clip to YouTube (a vertical clip goes up as a Short): ytclips.start_upload, with Publish pressed when publish
    is True (None: Settings › YouTube's Press Post for me)."""
    import ytclips
    return ytclips.start_upload(S, it, publish=publish, quiet=quiet, how=how, schedule_at=schedule_at)
