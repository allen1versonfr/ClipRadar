"""
The steps Clip Radar runs on its own, each a small function calling the code that does the work.

Each imports server inside the function (as engine is imported across the codebase), so autopilot.py
never imports server and there's no import cycle. register() runs when server is imported, and in tests.

    docs/plans/issue-50-automation-core.md, section 4.2

6.0.0: hands-free clipping (rendering, scheduling and deleting a live moment on its own) and campaigns (sending a clip
to a campaign's Discord) were removed, with their steps.
"""

from __future__ import annotations

import time

import autopilot
from autopilot import APP_STARTED, CLIP_TITLED, MOMENT_FOUND, RENDER_DONE, SESSION_ENDED, Ctx, Step


def _live(ctx: Ctx) -> bool:
    return ctx.sess is not None and ctx.d is not None


# ---------------------------------------------------------------- moment_found

def title_moment(ctx: Ctx):
    """Title the moment: Whisper, the cut refined to what was said, a title, the content check."""
    import listening
    extra = ctx.sess.extra
    listening.start_listening(ctx.pid, [ctx.d["id"]], extra.get("model") or "small", extra.get("language") or "")


# ---------------------------------------------------------------- clip_titled

def latency_title(ctx: Ctx):
    """How long the moment took to title. Titled, it's ready to look at, so the whole way from the stream too."""
    d, sess = ctx.d, ctx.sess
    now = time.time()
    d["lat"]["title"] = round(now - d["created"], 2)
    sess.note_latency("title", d["lat"]["title"])
    if ctx.aired:
        d["lat"]["total"] = round(now - ctx.aired, 2)       # ready to look at: cut, captioned and titled
        sess.note_latency("total", d["lat"]["total"])
        sess.last_lat = dict(d["lat"])


# ---------------------------------------------------------------- render_done

def ready_sound(ctx: Ctx):
    """The 'ready' sound (play_sound checks Settings › Exports › sounds itself)."""
    import render_queue
    render_queue.play_sound("ready", ctx.it)


def find_clip(it: dict):
    """A queue item's clip in Review, when its project is loaded (not after a restart)."""
    import server
    pr = server.projects.get(it.get("pid") or "")
    return server._find_clip(pr, it.get("clip_id")) if pr else None


def cleanup_vods(ctx: Ctx):
    """A finished VOD may now be cleaned up (Settings › Storage, off by default)."""
    import errorlog
    import render_queue
    try:
        render_queue._after_render(ctx.it)
    except Exception as e:
        errorlog.exc("after-render", clip=ctx.it.get("title", ""))      # as queue_worker logged it
        return "failed", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- session_ended

def keep_watching_on(ctx: Ctx) -> bool:
    """Keep watching: the stream ended on its own (not stopped by you, not failed) and Keep watching is on."""
    extra = ctx.sess.extra
    return ctx.sess.status == "ended" and not extra.get("user_stopped") and bool(extra.get("keep_watching"))


def keep_watching(ctx: Ctx):
    """Start the next session on the same channel, with the same settings, waiting for it to go live."""
    import live_glue
    sess = ctx.sess
    params = dict(sess.extra["params"])
    params.update(wait_for_live=True, opts=sess.extra.get("opts"), frequency=sess.frequency, min_quality=sess.min_quality,
                  model=sess.extra.get("model"), language=sess.extra.get("language"))
    try:
        nxt = live_glue.start_live_session(params["source"], params)
        sess.extra["next"] = nxt.id
        sess.log("Waiting for the next stream.")
    except Exception as e:
        sess.log(f"Couldn't keep watching: {e}")
        return "failed", f"{type(e).__name__}: {e}"


def auto_export_on(ctx: Ctx) -> bool:
    """Export when saved (5.18.0) is on for this session."""
    return ctx.sess is not None and bool(((getattr(ctx.sess, "extra", None) or {}).get("auto_export") or {}).get("on"))


def auto_export(ctx: Ctx):
    """The saved stream goes to Export VOD and is exported with the choices made before (autoexport.py). Not outward:
    the file is made on this PC; putting it in YouTube Studio, when asked, leaves Publish to you."""
    import autoexport
    import server
    return autoexport.from_session(server, ctx.sess)


def auto_export_start(ctx: Ctx):
    """The exports still waiting when Clip Radar closed go on."""
    import autoexport
    import server
    autoexport.start(server)


# ---------------------------------------------------------------- app_started

def cleanup_start(ctx: Ctx):
    """Settings › Storage › Clean up automatically, once at start (run_cleanup checks which rules are on)."""
    import server
    server.run_cleanup()


def views_start(ctx: Ctx):
    """5.9.0: the view collector (performance.py)."""
    import live_glue
    import performance
    import related_old
    import server
    with server.queue_lock:
        items = list(server.queue)
    try:
        performance.repair_links(items)          # 5.16.0: links read for the wrong (older) TikTok post
    except Exception:
        pass
    server.save_queue_soon()
    # 5.10.0: the clips whose post's link is needed, to look for on the account's profile (performance.find_links)
    performance.ITEMS = lambda: list(server.queue) + performance.external_items()
    performance.ON_CHANGE = server.save_queue_soon
    related_old.BUSY = lambda: bool(live_glue.live_list())
    performance.start()


STEPS = (
    Step("title_moment", MOMENT_FOUND, enabled=lambda ctx: True, run=title_moment, concerns=_live),
    Step("latency_title", CLIP_TITLED, enabled=lambda ctx: True, run=latency_title, concerns=_live),
    # after a render, in the order queue_worker ran them; each checks its own switch, as before
    Step("ready_sound", RENDER_DONE, enabled=lambda ctx: True, run=ready_sound),
    Step("cleanup_vods", RENDER_DONE, enabled=lambda ctx: True, run=cleanup_vods),
    Step("keep_watching", SESSION_ENDED, enabled=keep_watching_on, run=keep_watching,
         concerns=lambda ctx: ctx.sess is not None),
    # 5.18.0: off, the session's end isn't its business at all: nothing is recorded
    Step("auto_export", SESSION_ENDED, enabled=lambda ctx: True, run=auto_export, concerns=auto_export_on),
    Step("auto_export_start", APP_STARTED, enabled=lambda ctx: True, run=auto_export_start),
    Step("cleanup_start", APP_STARTED, enabled=lambda ctx: True, run=cleanup_start),
    Step("views_start", APP_STARTED, enabled=lambda ctx: True, run=views_start),
)


def register():
    """Register every step, in order. Safe to call more than once."""
    autopilot.find_clip = find_clip
    for s in STEPS:
        autopilot.register(s)
