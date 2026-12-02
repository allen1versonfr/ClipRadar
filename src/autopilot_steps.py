"""
The steps Clip Radar runs on its own, each a small function calling the code that does the work.

Each imports server inside the function (as engine is imported across the codebase), so autopilot.py
never imports server and there's no import cycle. register() runs when server is imported, and in tests.

    docs/plans/issue-50-automation-core.md, section 4.2
"""

from __future__ import annotations

import time

import autopilot
from autopilot import APP_STARTED, CLIP_SKIPPED, CLIP_TITLED, MOMENT_FOUND, RENDER_DONE, SESSION_ENDED, Ctx, Step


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
    """How long the moment took to title; with hands-free off, it's ready to look at, so the whole way too."""
    d, sess = ctx.d, ctx.sess
    now = time.time()
    d["lat"]["title"] = round(now - d["created"], 2)
    sess.note_latency("title", d["lat"]["title"])
    if ctx.aired and not sess.extra.get("auto_render"):
        d["lat"]["total"] = round(now - ctx.aired, 2)       # ready to look at: cut, captioned and titled
        sess.note_latency("total", d["lat"]["total"])
        sess.last_lat = dict(d["lat"])


def hands_free_render(ctx: Ctx):
    """Hands-free: queue the moment for rendering, unless the content check holds it back for you."""
    import live_glue
    import render_queue
    d, sess, mid = ctx.d, ctx.sess, ctx.pid
    extra = sess.extra
    number = d.get("moment")
    hold = autopilot.gate(d)
    if hold and hold.rule == "content_check":
        d["held"] = hold.why
        sess.log(f"Moment {number} held back by the content check")
        return "held", d["held"]
    if hold:
        d["held"] = "Held for review: flags not reviewed yet"
        sess.log(f"Moment {number} held back: {hold.why}")
        return "held", hold.why
    c = dict(d, rank=number)
    c["post"] = d.get("post", "")
    it = render_queue.queue_add(mid, c, extra.get("opts") or {})
    it["prio"] = live_glue._live_prio(d)
    it["auto"] = True                      # rendered on its own (hands-free), not by you
    it["lat"], it["aired"] = dict(d["lat"]), ctx.aired
    d["auto_queued"] = True
    return "ran"


# ---------------------------------------------------------------- render_done

def ready_sound(ctx: Ctx):
    """The 'ready' sound (play_sound checks Settings › Exports › sounds itself)."""
    import render_queue
    render_queue.play_sound("ready", ctx.it)


def discord_on(ctx: Ctx) -> bool:
    """The clip's campaign is set to send each clip as it renders, and has a webhook."""
    import campaigns
    camp = campaigns.get((ctx.it.get("campaign") or {}).get("id", ""))
    return bool(camp and camp["discord"]["auto"] and camp["discord"]["webhook"])


def discord(ctx: Ctx):
    """Send the clip to its campaign's Discord. Outward: it has passed the gate (a clip the content check holds,
    or outside the campaign's length, waits for you to send it from Exports). auto_discord sends on its own
    thread, so a slow upload never holds up the next render. Sending by hand (/api/discord/send) isn't gated."""
    import server
    server.auto_discord(ctx.it)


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


def latency_render(ctx: Ctx):
    """Hands-free: how long rendering took, and the whole way from the moment on stream to the file."""
    import live_glue
    live_glue._live_rendered(ctx.it)


# ---------------------------------------------------------------- clip_skipped

def _hands_free_item(ctx: Ctx) -> bool:
    """Only a clip that rendered on its own (hands-free); one you rendered yourself is never touched."""
    return ctx.it is not None and bool(ctx.it.get("auto"))


def skipped_on(ctx: Ctx) -> bool:
    """Settings › Storage: delete a hands-free render you then skipped."""
    import cleanup
    return bool(cleanup.load()["skipped"])


def delete_skipped_render(ctx: Ctx):
    """Delete the file of a hands-free render you skipped, and take it out of Exports."""
    import cleanup
    import server
    it = ctx.it
    if not cleanup.skipped_render(it):
        return "skipped", "nothing to delete"
    with server.queue_lock:
        if it in server.queue:
            server.queue.remove(it)
    server.save_queue_soon(0)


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
    params.update(wait_for_live=True, opts=sess.extra.get("opts"),
                  hands_free=sess.extra.get("auto_render"), frequency=sess.frequency, min_quality=sess.min_quality,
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
    """5.9.0: the view collector (performance.py), and once, the post links Exports already had from campaigns."""
    import performance
    import server
    with server.queue_lock:
        items = list(server.queue)
    performance.import_campaign_links(items)
    try:
        performance.repair_links(items)          # 5.16.0: links read for the wrong (older) TikTok post
    except Exception:
        pass
    server.save_queue_soon()
    # 5.10.0: the clips whose post's link is needed, to look for on the account's profile (performance.find_links)
    performance.ITEMS = lambda: list(server.queue)
    performance.ON_CHANGE = server.save_queue_soon
    performance.start()


# ---------------------------------------------------------------- render_done: scheduled posting (5.12.0)

def hands_free_schedule_on(ctx: Ctx) -> bool:
    """Settings › Posting schedule › Schedule hands-free clips as they render is on (TikTok, Shorts or both). Off, the
    step isn't this render's business at all: nothing is recorded."""
    import schedule
    return bool(schedule.hands_free_platforms(schedule.load()))


def schedule_post(ctx: Ctx):
    """Schedule a hands-free clip as it renders, at the next free posting times (docs/plans/scheduled-posting.md, A2).
    Outward: it has passed the gate already (a clip the content check holds, with flags nobody has decided on, or outside
    its campaign's length is recorded as held, and waits for you). A clip you rendered yourself is never scheduled on its
    own. The post then goes like any other: its sign-in check, the cap per day and the gap, its offset, Pause posting,
    surviving a restart; and it's checked against the gate again before it posts (poster.regate)."""
    import poster
    import schedule
    import server
    it = ctx.it
    if not it.get("auto"):
        return "held", "You rendered it yourself: hands-free scheduling only takes clips rendered on their own. Schedule it in Exports."
    if it.get("platform") != "tiktok":
        return "skipped", "the 16:9 YouTube edit isn't a Short"
    rules = schedule.load()
    if not rules["agreed"]:
        return "skipped", "Clip Radar hasn't been allowed to post for you yet"
    done, why = [], []
    for plat in schedule.hands_free_platforms(rules):
        try:
            p = poster.schedule_post(server, it, plat, by="hands_free")
            done.append(f"{schedule.NAMES[plat]} {schedule.label(p['slot'], poster.now())}")
        except ValueError as e:
            why.append(f"{schedule.NAMES[plat]}: {e}")
    if done:
        return "ran", "; ".join(done + why)
    return "skipped", "; ".join(why) or "nothing to schedule"


STEPS = (
    Step("title_moment", MOMENT_FOUND, enabled=lambda ctx: True, run=title_moment, concerns=_live),
    # the title's latency first: a hands-free item carries it (it["lat"]), and a held clip still has it
    Step("latency_title", CLIP_TITLED, enabled=lambda ctx: True, run=latency_title, concerns=_live),
    Step("hands_free_render", CLIP_TITLED, enabled=lambda ctx: bool(ctx.sess.extra.get("auto_render")),
         run=hands_free_render, concerns=_live),
    # after a render, in the order queue_worker ran them; each checks its own switch, as before
    Step("ready_sound", RENDER_DONE, enabled=lambda ctx: True, run=ready_sound),
    Step("discord", RENDER_DONE, enabled=discord_on, run=discord, outward=True),
    Step("cleanup_vods", RENDER_DONE, enabled=lambda ctx: True, run=cleanup_vods),
    Step("latency_render", RENDER_DONE, enabled=lambda ctx: True, run=latency_render),
    # 5.12.0: last, once the render's own steps are done; outward: it passes the gate first
    Step("schedule_post", RENDER_DONE, enabled=lambda ctx: True, run=schedule_post, outward=True, concerns=hands_free_schedule_on),
    Step("delete_skipped_render", CLIP_SKIPPED, enabled=skipped_on, run=delete_skipped_render, concerns=_hands_free_item),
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
