"""
Scheduled posting's worker (5.11.0): posts each scheduled clip at its time, while Clip Radar is open.

A post lives on its queue item, it["sched"][platform] (platform "tiktok" or "shorts"), so queue.json keeps it across
restarts and the upload has everything it needs (the file, the caption, the YouTube texts). The result of the upload
stays where Exports already reads it: it["handoff"] (TikTok) and it["yt"] (Shorts).

  schedule(S, it, platform, at=None, by="you")   add a post: at the next free time, or at `at`
  move(S, post_id, at) / remove(S, post_id) / post_now(S, post_id)
  tick(S, now)                                   one pass of the worker (the loop calls it every 20 s, tests call it)
  start(S)                                       restore after a restart (missed posts) and start the loop
  view(S, now)                                   everything the Schedule screen shows

How a post goes (docs/plans/scheduled-posting.md, section 2):
  10 min before its time      a sign-in check (studio_auto.check_page: nothing typed, nothing pressed)
  5 min after a failed check  one more check; failing again puts it under Needs you, with nothing uploaded
  at its time                 the same upload as Upload to TikTok / Upload to YouTube, with Post (Publish) pressed for
                              this post only; one upload at a time (studio_auto._one_at_a_time), so a post due while
                              another upload runs waits for it
  a failure before Post       tried once more 15 min later, then Needs you
  a failure after Post        Needs you at once, never tried again: it may have gone out (the 4.45 rule)

6.7.2: before a post's sign-in check, its hand-off and its upload, its moment is looked up in the ledger
(ledger.posted_before). A post of that moment on the same account that you weren't shown when you scheduled it (posted
since, or found since) holds it under Needs you, as the gate holds a risky clip; Post now posts it anyway.

6.9.0 (Phase 4): the same for the streamer's permission (streamers.permission): a warning (declined, or no agreement
in force covering the platform and account) that wasn't there when you scheduled the post holds it under Needs you.

Each post goes out at its time plus or minus up to 4 minutes (JITTER), so posts don't go out at the same minute every
day; the Schedule screen shows the posting time itself. A post under Needs you never goes out on its own afterwards.
Nothing here posts unless you scheduled it: tests drive tick() with a fake clock and fake_studio.py.
"""

from __future__ import annotations

import os
import random
import threading
import time
import uuid
from typing import Optional

import schedule

PENDING = ("scheduled", "checking", "posting", "retry", "verifying", "handing")
# 5.13.0: handed to TikTok's or YouTube's own schedule. Not pending: the platform posts it, Clip Radar never does, and
# the PC can be off. Followed until it shows on your profile (its link, for Results), then posted
HANDED = "handed"
LOOK_AFTER = 20 * 60              # a handed post is first looked for on your profile this long after its time
LOOK_EVERY = 30 * 60              # then this often
LOOK_FOR = 48 * 3600              # and for this long, then Needs you (never posted by Clip Radar)
CHECK_BEFORE = 10 * 60            # the sign-in check, this long before a post
RECHECK_AFTER = 5 * 60            # a failed check is tried again this much later
RETRY_AFTER = 15 * 60             # a failed upload (before Post) is tried again this much later
RENDER_WAIT = 30 * 60             # a clip still rendering at its time is waited for this long
MISSED_LIMIT = 24 * 3600          # missed by more than this: Needs you, never moved
AWAKE_BEFORE = 15 * 60            # the PC is kept awake from this long before a post
LATE = 120.0                      # a post this late at a restart (or after sleep) counts as missed
JITTER = 240                      # seconds either way a post goes out from its posting time
TICK = 20.0
SITE = {"tiktok": "tiktok", "shorts": "youtube"}
NAMES = schedule.NAMES

INLINE = [False]                  # tests: checks run in tick(), not on a thread of their own
NOW: list = [None]                # tests: a fake clock (epoch), POST /api/test/clock
events: list = []                 # [{t, kind, text, post}]: the UI turns new ones into toasts
missed_note: dict = {}            # the last batch moved after a restart, for the Schedule screen's notice
AWAKE: list = []                  # every keep-awake change (True/False), for the tests
_lock = threading.RLock()
_wake = threading.Event()
_state = {"started": False, "offset": None, "awake": False, "last_wall": 0.0, "last_mono": 0.0}


def _persist(S):
    """Every change to a post is on disk at once (atomically: persist.write_json), so Clip Radar closing, crashing or
    losing power at any moment loses nothing: queue.json holds the posts, schedule.json the rules."""
    import posting
    posting.save_now(S)


HISTORY = 500                     # posted posts kept in schedule_history.json, newest last


def _history_file() -> str:
    import paths
    return os.path.join(str(paths.DATA_DIR), "schedule_history.json")


def history() -> list:
    import persist
    d = persist.read_json(_history_file())
    return [x for x in (d.get("posted") if isinstance(d, dict) else []) or [] if isinstance(x, dict)]


def _remember(it: dict, plat: str, p: dict, url: str = ""):
    """What was posted, kept apart from Exports' list (removing a clip there doesn't forget that it went out)."""
    import persist
    h = [x for x in history() if x.get("id") != p["id"]]
    h.append({"id": p["id"], "item": it.get("id", ""), "platform": plat, "local": p.get("local", ""), "slot": p.get("slot", 0),
              "posted_at": p.get("posted_at") or now(), "title": it.get("title", ""), "thumb": it.get("thumb", ""),
              "source_title": it.get("source_title", ""), "url": url})
    try:
        persist.write_json(_history_file(), {"v": 1, "posted": h[-HISTORY:]})
    except OSError as e:
        print(f"  Couldn't save what was posted: {e}", flush=True)


def now() -> float:
    return float(NOW[0]) if NOW[0] is not None else time.time()


def wake():
    _wake.set()


# ---------------------------------------------------------------- reading posts

def posts(S) -> list:
    """[(item, platform, post)] for every post on every queue item."""
    with S.queue_lock:
        items = list(S.queue)
    out = []
    for it in items:
        for plat, p in (it.get("sched") or {}).items():
            if plat in schedule.PLATFORMS and isinstance(p, dict) and p.get("id"):
                out.append((it, plat, p))
    return out


def find(S, post_id: str):
    for it, plat, p in posts(S):
        if p["id"] == post_id:
            return it, plat, p
    return None, None, None


def taken(S, platform: str, but: str = "") -> list:
    """The posting times already used on a platform: posts pending, posted or under Needs you."""
    return [p["slot"] for _, plat, p in posts(S) if plat == platform and p["id"] != but and p.get("state") != "removed"]


def pending(S) -> list:
    return [(it, plat, p) for it, plat, p in posts(S) if p.get("state") in PENDING]


def needs_count(S) -> int:
    return sum(1 for _, _, p in posts(S) if p.get("state") == "needs")


def next_post(S) -> Optional[float]:
    ats = [p["slot"] for _, _, p in pending(S)]
    return min(ats) if ats else None


def due_within(S, seconds: float) -> bool:
    """A post is running, or one is due within this many seconds (the idle quit in browser mode waits for it)."""
    t = now()
    return any(p.get("state") in ("checking", "posting") or p["go"] - seconds <= t for _, _, p in pending(S))


def has_pending(S) -> bool:
    return bool(pending(S))


# ---------------------------------------------------------------- adding, moving, removing

def _done(it: dict) -> bool:
    return it.get("status") == "done"


def can_schedule(it: dict, platform: str) -> str:
    """'' when the clip can be scheduled on the platform, else why not."""
    if it.get("platform") != "tiktok":
        return "Only the vertical (TikTok) version of a clip can be scheduled: it's the one that goes up as a Short."
    if it.get("status") in ("error", "cancelled"):
        return "That clip didn't render. Retry it first."
    cur = (it.get("sched") or {}).get(platform)
    if cur and cur.get("state") in PENDING:
        return f"It's already scheduled for {NAMES[platform]}."
    if platform == "tiktok" and (it.get("handoff") or {}).get("auto") == "posted":
        return "It's already posted on TikTok."
    if platform == "shorts" and (it.get("yt") or {}).get("auto") == "published":
        return "It's already on YouTube."
    return ""


def schedule_post(S, it: dict, platform: str, at: Optional[float] = None, by: str = "you", force: bool = False) -> dict:
    """Schedule the item on a platform: at the next free time, or at `at` (an epoch; a time that breaks the cap or
    the gap raises ValueError with why, unless force). Returns the post. Raises ValueError when it can't."""
    if platform not in schedule.PLATFORMS:
        raise ValueError("Pick TikTok or Shorts.")
    why = can_schedule(it, platform)
    if why:
        raise ValueError(why)
    rules = schedule.load()
    t = now()
    with _lock:
        used = taken(S, platform)
        if at is None:
            if not rules["platforms"][platform]["on"]:
                raise ValueError(f"Scheduling is off for {NAMES[platform]}. Turn on Post on a schedule in Settings › Posting schedule.")
            free = schedule.free_times(rules, platform, used, t, 1)
            if not free:
                raise ValueError(f"There's no free {NAMES[platform]} posting time in the next {schedule.AHEAD_DAYS} days. "
                                 "Add posting times in Settings › Posting schedule.")
            at = free[0]
        else:
            at = float(at)
            if at < t + schedule.EARLIEST:
                raise ValueError("Pick a time at least a minute from now.")
            if not force:
                bad = schedule.fits(rules, platform, at, used)
                if bad:
                    raise ValueError(bad)
        p = _new_post(at, by, t)
        if by == "you":
            p["seen"] = _posted_ids(it, platform)    # shown when you scheduled it (Exports, Schedule): yours to decide
            p["perm_seen"] = _perm_keys(it, platform)
        it.setdefault("sched", {})[platform] = p
    _persist(S)
    wake()
    return p


def _new_post(slot: float, by: str, t: float) -> dict:
    jitter = random.randint(-JITTER, JITTER)
    return {"id": "p_" + uuid.uuid4().hex[:6], "local": schedule.epoch_to_local(slot), "slot": slot, "jitter": jitter,
            "go": max(slot + jitter, t + schedule.EARLIEST), "state": "scheduled", "by": by, "why": "", "step": "",
            "tries": [], "created": t}


def _place(p: dict, slot: float, t: float):
    """Give a post a new posting time (Move, a missed post moved): a fresh check, a fresh offset."""
    p.update(local=schedule.epoch_to_local(slot), slot=slot, go=max(slot + p.get("jitter", 0), t + schedule.EARLIEST),
             state="scheduled", why="", step="", checked=0, check_fail=0, recheck=0, job="", started=0)


def move(S, post_id: str, at: float, force: bool = False) -> dict:
    it, plat, p = find(S, post_id)
    if not p:
        raise KeyError("That post isn't scheduled any more.")
    if p.get("state") in ("checking", "posting", "verifying", "handing"):
        raise ValueError("It's posting now.")
    if p.get("state") == "posted":
        raise ValueError("It's already posted.")
    if p.get("state") == HANDED:
        site = "TikTok" if plat == "tiktok" else "YouTube"
        raise ValueError(f"It's scheduled in {site} Studio: change its time there. Clip Radar can't move it.")
    t = now()
    at = float(at)
    if at < t + schedule.EARLIEST:
        raise ValueError("Pick a time at least a minute from now.")
    if not force:
        bad = schedule.fits(schedule.load(), plat, at, taken(S, plat, but=post_id))
        if bad:
            raise ValueError(bad)
    with _lock:
        _place(p, at, t)
        p.pop("moved_from", None)
    _persist(S)
    wake()
    return p


def remove(S, post_id: str, forget: bool = False) -> dict:
    it, plat, p = find(S, post_id)
    if not p:
        raise KeyError("That post isn't scheduled any more.")
    if p.get("state") == "handing":
        raise ValueError(f"It's being handed to {'TikTok' if plat == 'tiktok' else 'YouTube'} now. Let it finish.")
    if p.get("state") == HANDED and not forget:
        site = "TikTok" if plat == "tiktok" else "YouTube"
        raise ValueError(f"It's scheduled in {site} Studio, so {site} will post it whatever Clip Radar does. Delete or change it "
                         f"there; then Forget it here.")
    if p.get("state") in ("checking", "posting", "verifying"):
        raise ValueError("It's posting now. Let it finish, or cancel the upload in Exports.")
    with _lock:
        it["sched"].pop(plat, None)
        if not it["sched"]:
            it.pop("sched", None)
    _persist(S)
    wake()
    return {"ok": True, "item": it["id"], "platform": plat, "local": p.get("local")}


def post_now(S, post_id: str) -> dict:
    """Post it now (Post now): no sign-in check first (the upload waits for you to sign in), no gap rule."""
    it, plat, p = find(S, post_id)
    if not p:
        raise KeyError("That post isn't scheduled any more.")
    if p.get("state") in ("checking", "posting", "verifying"):
        raise ValueError("It's posting now.")
    if p.get("state") == "posted":
        raise ValueError("It's already posted.")
    if p.get("state") in (HANDED, "handing"):
        raise ValueError(f"It's scheduled in {'TikTok' if plat == 'tiktok' else 'YouTube'} Studio: post it from there if you want it now.")
    if not _done(it):
        raise ValueError("The clip isn't rendered yet.")
    with _lock:
        p.update(state="scheduled", why="", go=now(), checked=now(), now=True)
        p["seen"] = sorted(set(p.get("seen") or []) | set(_posted_ids(it, plat)))
        p["perm_seen"] = sorted(set(p.get("perm_seen") or []) | set(_perm_keys(it, plat)))
        _start_post(S, it, plat, p)
    return p


def pending_count(it: dict) -> int:
    """How many of an item's posts are still to go out (or need you)."""
    return len([p for p in (it.get("sched") or {}).values() if isinstance(p, dict) and p.get("state") in PENDING + ("needs",)])


# ---------------------------------------------------------------- the worker

def _log(p: dict, what: str, ok: bool, why: str = ""):
    p.setdefault("tries", []).append({"t": round(now(), 1), "what": what, "ok": bool(ok), "why": str(why)[:300]})
    del p["tries"][:-12]


def _needs(S, it: dict, plat: str, p: dict, why: str):
    p.update(state="needs", why=why, step="", job="")
    title = it.get("title") or "A clip"
    text = f"A {NAMES[plat]} post needs you: {why}"
    events.append({"t": round(now(), 1), "kind": "needs", "text": text, "post": p["id"]})
    del events[:-50]
    try:
        import autopilot
        autopilot.record(it, "post_due", "scheduled_post", "needs", why)
    except Exception:
        pass
    hook = schedule.load()["discord"]
    if hook:
        msg = f"Clip Radar: a {NAMES[plat]} post needs you. **{title}** (due {schedule.label(p['slot'], now())}): {why}"

        def send():
            try:
                import discordhook
                discordhook.send(hook, msg[:1900])
            except Exception as e:
                print(f"  Couldn't tell Discord a post needs you: {e}", flush=True)
        if INLINE[0]:
            send()
        else:
            threading.Thread(target=send, daemon=True).start()
    _persist(S)


def _check(S, it: dict, plat: str, p: dict):
    """The sign-in check before a post: the file there, the window opens, signed in, the page has what an upload needs."""
    import studio_auto
    import studio
    import ytclips
    why = ""
    if not os.path.isfile(it.get("path") or ""):
        why = "the clip's file isn't there any more. Render it again."
    elif not studio_auto.available():
        why = "Clip Radar needs Microsoft Edge or Google Chrome to post for you."
    else:
        site = SITE[plat]
        try:
            r = studio_auto.check_page(site, studio.STUDIO_URL if site == "tiktok" else ytclips.UPLOAD_URL, wait=30)
            if not r.get("signed_in"):
                why = f"you're signed out of {'TikTok' if site == 'tiktok' else 'YouTube'}."
            elif not r.get("ok"):
                why = (f"{'TikTok' if site == 'tiktok' else 'YouTube'} Studio's page has changed, so Clip Radar can't post "
                       "on it. Post it yourself, or wait for an update.")
        except Exception as e:
            why = f"Clip Radar's browser window didn't open ({str(e)[:160]})."
    with _lock:
        if p.get("state") != "checking":
            return                      # moved or removed meanwhile
        _log(p, "check", not why, why)
        if not why:
            p.update(state="scheduled", checked=now(), step="")
        elif not p.get("check_fail"):
            p.update(state="scheduled", check_fail=1, recheck=now() + RECHECK_AFTER, step="", last_why=why)
        else:
            _needs(S, it, plat, p, why[0].upper() + why[1:])
    _persist(S)
    wake()


def native(rules: dict, plat: str, p: dict) -> bool:
    """Whether this post is to go to the platform's own schedule (Settings › Who posts it), unless it fell back."""
    return rules["platforms"][plat].get("who") == "native" and not p.get("fallback")


def _fall_back(S, it: dict, plat: str, p: dict, why: str):
    """The platform's own schedule didn't take it, and nothing final was pressed: Clip Radar posts it itself at its
    time instead (phase A), and says why. The item's upload record goes back to what it was before."""
    p.update(state="scheduled", fallback=True, native_why=str(why)[:300], step="", job="", checked=0, check_fail=0)
    key = "handoff" if plat == "tiktok" else "yt"
    if "prev_rec" in p:
        if p["prev_rec"] is None:
            it.pop(key, None)
        else:
            it[key] = p["prev_rec"]
        p.pop("prev_rec", None)
    _log(p, "handoff", False, why)
    events.append({"t": round(now(), 1), "kind": "fallback", "post": p["id"],
                   "text": f"{NAMES[plat]} didn't take the schedule for {it.get('title') or 'a clip'}: Clip Radar will post it itself at the time."})
    del events[:-50]


def _start_handoff(S, it, plat, p):
    """Upload it now and set the platform's own schedule for its time (5.13.0). On disk before anything is uploaded."""
    import copy
    import posting
    key = "handoff" if plat == "tiktok" else "yt"
    p.update(state="handing", step="Handing it to " + ("TikTok" if plat == "tiktok" else "YouTube"), started=now(),
             prev_rec=copy.deepcopy(it.get(key)))
    _persist(S)
    try:
        if plat == "tiktok":
            r = posting.tiktok_job(S, it, False, quiet=True, how="scheduled", schedule_at=p["local"])
        else:
            r = posting.youtube_job(S, it, publish=True, quiet=True, how="scheduled", schedule_at=p["local"])
        p["job"] = r["job"]
    except Exception as e:
        _fall_back(S, it, plat, p, str(e))
    _persist(S)


def _finish_handoff(S, it, plat, p, job: dict):
    rec = (it.get("handoff") if plat == "tiktok" else it.get("yt")) or {}
    site = "TikTok" if plat == "tiktok" else "YouTube"
    if job["status"] == "done" and (job.get("result") or {}).get("scheduled"):
        p.update(state=HANDED, handed_at=now(), step="", job="", look=p["slot"] + LOOK_AFTER)
        p.pop("prev_rec", None)
        _log(p, "handoff", True)
        # the post goes up at its time, not now: what Results (performance) and went_up look for on your profile
        ln = (it.get("posts") or {}).get(SITE[plat])
        if isinstance(ln, dict):
            ln["at"] = p["slot"]
        events.append({"t": round(now(), 1), "kind": "handed", "post": p["id"],
                       "text": f"Scheduled in {site} Studio: {it.get('title') or 'a clip'}. {site} posts it at {schedule.label(p['slot'], now())}."})
        del events[:-50]
        try:
            import autopilot
            autopilot.record(it, "post_due", "scheduled_post", "ran", f"scheduled in {site} Studio")
        except Exception:
            pass
    elif rec.get("step") == "post" or rec.get("step") == "publish" or (job.get("result") or {}).get("pressed"):
        # Schedule was pressed (or may have been): the platform may have it. Never posted by Clip Radar as well
        p.update(state=HANDED, handed_at=now(), step="", job="", look=p["slot"] + LOOK_AFTER, unsure=True)
        _log(p, "handoff", False, "pressed, not confirmed")
    else:
        _fall_back(S, it, plat, p, job.get("error") or rec.get("error") or f"{site} didn't take the schedule")
    _persist(S)


def _follow_handed(S, it, plat, p, t: float):
    """A post the platform has: looked for on your profile after its time, for its link (Results reads its views).
    Not found within two days: Needs you. Clip Radar never posts it."""
    if t < p.get("look", p["slot"] + LOOK_AFTER) or p.get("looking"):
        return
    p["look"] = t + LOOK_EVERY                  # the next look, whatever this one finds
    if INLINE[0]:
        _look(S, it, plat, p, t)
    else:
        p["looking"] = True                     # reading a profile can take a minute: not on the worker's own thread
        threading.Thread(target=_look, args=(S, it, plat, p, t), daemon=True, name="schedule-look").start()


def _look(S, it, plat, p, t: float):
    try:
        result, info = WENT_UP[0](it, plat)            # the network: outside the lock
    except Exception as e:
        result, info = "unknown", str(e)[:160]
    with _lock:
        p.pop("looking", None)
        if p.get("state") != HANDED:
            return                                     # forgotten meanwhile
        if result == "found":
            import performance
            p.update(state="posted", posted_at=p["slot"], step="")
            _log(p, "post", True, "posted by " + ("TikTok" if plat == "tiktok" else "YouTube") + "'s own schedule")
            performance.track(it, SITE[plat], info, "scheduled", posted_at=p["slot"])
            _remember(it, plat, p, info)
        elif t - p["slot"] > LOOK_FOR:
            site = "TikTok" if plat == "tiktok" else "YouTube"
            _needs(S, it, plat, p, f"It was handed to {site}'s own schedule{' (not confirmed)' if p.get('unsure') else ''}, but it isn't on "
                                   f"your profile two days after its time. Check {site} Studio: Clip Radar won't post it itself.")
    _persist(S)


def _on_its_own(p: dict) -> bool:
    """Scheduled by Clip Radar itself, not by you (before 6.0.0)."""
    return p.get("by", "you") != "you"


def regate(S, it: dict, plat: str, p: dict) -> bool:
    """A post Clip Radar scheduled on its own is checked against the gate again before its sign-in check and before it
    posts: a flag reopened in Moments, anything that would now hold the clip sends it to Needs you instead of out
    (5.12.0). True when it was held. 6.0.0: nothing schedules a post on its own any more; posts scheduled that way
    before the update are still checked."""
    try:
        import autopilot
        hold = autopilot.gate_item(it)
    except Exception as e:
        hold = f"Clip Radar couldn't check it again before posting ({type(e).__name__})"
    if not hold:
        return False
    _needs(S, it, plat, p, f"{hold}. It was scheduled on its own, so Clip Radar didn't post it: review it, then press Post now.")
    try:
        import autopilot
        autopilot.record(it, "post_due", "scheduled_post", "held", str(hold))
    except Exception:
        pass
    return True


def already_posted(it: dict, plat: str) -> dict:
    """The clip's moment already posted (ledger.posted_before): {} when the ledger can't say."""
    try:
        import ledger
        return ledger.posted_before(plat, learn_key=str(it.get("learn_key") or ""), version_id=str(it.get("id") or ""))
    except Exception:       # noqa: BLE001  a check that can't run never stops a post
        return {}


_said_cache: dict = {}            # (item, platform) -> (when, what already_posted said), for the Schedule screen's polls
SAID_FOR = 30.0


def _said(it: dict, plat: str) -> dict:
    """What the Schedule screen shows of already_posted: the warning and the note, asked at most every SAID_FOR s."""
    k, t = (it.get("id"), plat), time.time()
    hit = _said_cache.get(k)
    if hit is None or t - hit[0] > SAID_FOR:
        ap = already_posted(it, plat)
        pm = permission(it, plat)
        hit = _said_cache[k] = (t, {"warn": ap.get("text", ""), "note": ap.get("note_text", ""),
                                    "perm_warn": pm.get("text", "") if pm.get("level") == "warn" else "",
                                    "perm_note": pm.get("text", "") if pm.get("level") == "note" else ""})
        if len(_said_cache) > 500:
            _said_cache.clear()
    return hit[1]


def posted_view(S, item_id: str) -> dict:
    """GET /api/posted-before (6.7.2): for an Exports item, what already_posted says on each platform it can go to:
    {platform: {"text", "note_text", "warn": n, "note": n}}. Raises KeyError for an item that isn't in Exports."""
    with S.queue_lock:
        it = next((x for x in S.queue if str(x.get("id")) == str(item_id)), None)
    if it is None:
        raise KeyError("That clip isn't in Exports any more.")
    out = {}
    for plat in schedule.PLATFORMS:
        ap = already_posted(it, plat)
        pm = permission(it, plat)
        out[plat] = {"text": ap.get("text", ""), "note_text": ap.get("note_text", ""), "warn": len(ap.get("warn") or []),
                     "note": len(ap.get("note") or []), "known": bool(ap), "this_clip": bool(ap.get("this_clip")),
                     # 6.9.0: the streamer's permission (warn, note or ok) and the credit text the caption gets
                     "permission": {k: pm.get(k, "") for k in ("level", "text", "credit", "streamer")} if pm else None}
    return out


def permission(it: dict, plat: str) -> dict:
    """6.9.0: streamers.permission for a queue item's streamer: {} when the ledger can't say."""
    try:
        import streamers
        return streamers.permission(str(it.get("streamer") or ""), plat)
    except Exception:       # noqa: BLE001  a check that can't run never stops a post
        return {}


def _perm_keys(it: dict, plat: str) -> list:
    pm = permission(it, plat)
    return [pm["key"]] if pm.get("level") == "warn" and pm.get("key") else []


def permission_hold(S, it: dict, plat: str, p: dict) -> bool:
    """6.9.0: the streamer's permission warns (declined, or no agreement in force covers this platform and account)
    for a reason you weren't shown when you scheduled the post: held under Needs you, never posted unseen."""
    pm = permission(it, plat)
    if pm.get("level") != "warn" or pm.get("key") in set(p.get("perm_seen") or []):
        return False
    _needs(S, it, plat, p, f"{pm['text']} Clip Radar didn't post this one: look, then press Post now or unschedule it.")
    try:
        import autopilot
        autopilot.record(it, "post_due", "scheduled_post", "held", pm["text"])
    except Exception:
        pass
    return True


def _posted_ids(it: dict, plat: str) -> list:
    return [x["post_id"] for x in already_posted(it, plat).get("warn") or []]


def posted_hold(S, it: dict, plat: str, p: dict) -> bool:
    """6.7.2: the moment is on this account already, in a post you weren't shown when you scheduled this one (posted
    or found since, or scheduled by Clip Radar on its own): held under Needs you, never posted unseen. True when held."""
    ap = already_posted(it, plat)
    new = [x for x in ap.get("warn") or [] if x["post_id"] not in set(p.get("seen") or [])]
    if not new:
        return False
    _needs(S, it, plat, p, f"{ap['text']}. Clip Radar didn't post this one: look, then press Post now or unschedule it.")
    try:
        import autopilot
        autopilot.record(it, "post_due", "scheduled_post", "held", ap["text"])
    except Exception:
        pass
    return True


def _start_check(S, it, plat, p):
    p.update(state="checking", step="Checking you're signed in")
    if INLINE[0]:
        _check(S, it, plat, p)
    else:
        threading.Thread(target=_check, args=(S, it, plat, p), daemon=True, name="schedule-check").start()


def _start_post(S, it, plat, p):
    import posting
    p.update(state="posting", step="Starting", started=now())
    _persist(S)                               # on disk before anything is uploaded
    try:
        if plat == "tiktok":
            r = posting.tiktok_job(S, it, True, quiet=True, how="scheduled")
        else:
            r = posting.youtube_job(S, it, publish=True, quiet=True, how="scheduled")
        p["job"] = r["job"]
    except Exception as e:
        _log(p, "post", False, str(e))
        _needs(S, it, plat, p, str(e))
    _persist(S)


def _finish_post(S, it, plat, p, job: dict):
    """A post's upload ended: posted, or what to do next."""
    t = now()
    if job["status"] == "done":
        r = job.get("result") or {}
        if plat == "tiktok":
            if r.get("posted"):
                p.update(state="posted", posted_at=t, step="", job="")
                _log(p, "post", True)
                _remember(it, plat, p, r.get("url", ""))
            elif r.get("pressed"):
                _log(p, "post", False, "pressed, not confirmed")
                _needs(S, it, plat, p, f"Clip Radar pressed Post at {schedule.label(t, t)}, but TikTok hadn't confirmed it. "
                                       "Check your profile before posting it again.")
                return
            else:
                _needs(S, it, plat, p, "The video is in TikTok Studio but Post wasn't pressed. Finish it in the TikTok window.")
                return
        else:
            if r.get("published"):
                p.update(state="posted", posted_at=t, step="", job="")
                _log(p, "post", True)
                _remember(it, plat, p, r.get("url", ""))
            else:
                _log(p, "post", False, r.get("left") or "not published")
                _needs(S, it, plat, p, r.get("left") or "YouTube didn't say it's out. Check the YouTube window.")
                return
        events.append({"t": round(t, 1), "kind": "posted", "text": f"Posted on {NAMES[plat]}: {it.get('title') or 'a clip'}",
                       "post": p["id"]})
        del events[:-50]
        try:
            import autopilot
            autopilot.record(it, "post_due", "scheduled_post", "ran", f"posted on {NAMES[plat]}")
        except Exception:
            pass
        _persist(S)
        return
    # failed or cancelled
    state = (it.get("handoff") if plat == "tiktok" else it.get("yt")) or {}
    err = job.get("error") or state.get("error") or "The upload stopped."
    _log(p, "post", False, err)
    if state.get("step") == "post":
        _needs(S, it, plat, p, f"{err} It may have posted: check your profile before posting it again.")
    elif state.get("step") == "stopped":
        _needs(S, it, plat, p, "The upload was stopped before it finished.")
    elif sum(1 for x in p.get("tries", []) if x["what"] == "post" and not x["ok"]) < 2 and not p.get("now"):
        p.update(state="retry", go=t + RETRY_AFTER, step="", job="", last_why=err)
        _persist(S)
    else:
        _needs(S, it, plat, p, err)


def tick(S, t: Optional[float] = None):
    """One pass: start what's due, follow what's running."""
    t = now() if t is None else t
    rules = schedule.load()
    _clock_changes(S, t)
    running = None
    with _lock:
        for it, plat, p in posts(S):
            if p.get("state") == "posting":
                job = S.jobs.get(p.get("job") or "")
                if job is None or job["status"] != "running":
                    if job is None:
                        _needs(S, it, plat, p, "Clip Radar lost track of the upload. Check your profile before posting it again.")
                    else:
                        _finish_post(S, it, plat, p, job)
                else:
                    p["step"] = job.get("step") or p.get("step")
                    running = p
            elif p.get("state") == "handing":
                job = S.jobs.get(p.get("job") or "")
                if job is not None and job["status"] != "running":
                    _finish_handoff(S, it, plat, p, job)
                elif job is not None:
                    p["step"] = job.get("step") or p.get("step")
                    running = p
            elif p.get("state") == HANDED:
                _follow_handed(S, it, plat, p, t)
        busy = running is not None or any(p.get("state") in ("checking", "verifying") for _, _, p in posts(S))
        for it, plat, p in sorted(pending(S), key=lambda x: (x[2]["go"], x[1] != "tiktok")):
            st = p["state"]
            if st in ("checking", "posting", "verifying", "handing"):
                continue
            if rules["paused"]:
                if p["go"] <= t:
                    _needs(S, it, plat, p, "Posting was paused when it was due.")
                continue
            if not _done(it):
                if p["go"] <= t:
                    if it.get("status") in ("queued", "rendering") and t - p["go"] < RENDER_WAIT:
                        p["step"] = "Waiting for the clip to finish rendering"
                    else:
                        _needs(S, it, plat, p, "The clip wasn't rendered in time." if it.get("status") != "error"
                               else "The clip didn't render. Retry it in Exports.")
                continue
            if st == "scheduled" and native(rules, plat, p):
                # 5.13.0: to the platform's own schedule, once it's in the window the platform allows
                import native_schedule
                why = native_schedule.in_window(plat, p["slot"], t)
                if why == "too_far":
                    p["step"] = f"Goes to {'TikTok' if plat == 'tiktok' else 'YouTube'}'s schedule when it's within range"
                    continue
                if why == "too_soon":
                    p.update(fallback=True, native_why="too close to its time to hand it over: Clip Radar posts it itself")
                elif _on_its_own(p) and regate(S, it, plat, p):
                    continue
                elif posted_hold(S, it, plat, p) or permission_hold(S, it, plat, p):
                    continue
                elif busy:
                    p["step"] = "Waiting for the upload before it"
                    continue
                else:
                    _start_handoff(S, it, plat, p)
                    busy = True
                    continue
            if _on_its_own(p) and (st == "retry" or t >= p["go"] - CHECK_BEFORE) and regate(S, it, plat, p):
                continue
            if (st == "retry" or t >= p["go"] - CHECK_BEFORE) and (posted_hold(S, it, plat, p)
                                                                   or permission_hold(S, it, plat, p)):
                continue
            if st == "scheduled" and not p.get("checked") and t >= p["go"] - CHECK_BEFORE:
                if busy:
                    p["step"] = "Waiting for the upload before it"
                    continue
                if p.get("check_fail") and t < p.get("recheck", 0) and t < p["go"]:
                    continue
                _start_check(S, it, plat, p)
                busy = True
                continue
            if p["go"] <= t and (p.get("checked") or st == "retry"):
                if busy:
                    p["step"] = "Waiting for the upload before it"
                    continue
                _start_post(S, it, plat, p)
                busy = True
        _keep_awake(S, rules, t)


# ---------------------------------------------------------------- restarts, sleep and clock changes

def _clock_changes(S, t: float):
    """The time zone or DST changed: pending posts keep their wall-clock time. The wall clock jumped ahead (sleep,
    a clock fixed by time sync): posts whose time passed meanwhile are missed, not posted all at once."""
    off = schedule.offset(t)
    if _state["offset"] is not None and off != _state["offset"]:
        with _lock:
            for _, _, p in pending(S):
                if p["state"] in ("scheduled", "retry"):
                    slot = schedule.local_to_epoch(p["local"])
                    p.update(slot=slot, go=max(slot + p.get("jitter", 0), t + schedule.EARLIEST) if p["state"] == "scheduled" else p["go"])
        _persist(S)
    _state["offset"] = off
    mono = time.monotonic()
    if NOW[0] is None and _state["last_wall"] and (t - _state["last_wall"]) - (mono - _state["last_mono"]) > LATE:
        handle_missed(S, t)
    _state["last_wall"], _state["last_mono"] = t, mono


def handle_missed(S, t: Optional[float] = None) -> dict:
    """Posts whose time passed while Clip Radar was closed or the PC slept. Missed by more than a day, or with
    Settings › Missed posts on "Leave them for me": Needs you. Otherwise, in their order, each to the next free time
    on its platform (never all at once). Returns {"count", "from", "to"} for the notice."""
    t = now() if t is None else t
    rules = schedule.load()
    moved_from, moved_to, ids = [], [], []
    with _lock:
        late = sorted([(it, plat, p) for it, plat, p in pending(S) if p["state"] in ("scheduled", "retry")
                       and p["go"] < t - LATE], key=lambda x: x[2]["slot"])
        for it, plat, p in late:
            if t - p["slot"] > MISSED_LIMIT:
                _needs(S, it, plat, p, "Missed while Clip Radar was closed. Post it now, move it, or unschedule it.")
                continue
            if rules["missed"] == "ask" or rules["paused"]:
                _needs(S, it, plat, p, "Missed while Clip Radar was closed.")
                continue
            free = schedule.free_times(rules, plat, taken(S, plat, but=p["id"]), t + CHECK_BEFORE - schedule.EARLIEST, 1)
            if not free:
                _needs(S, it, plat, p, "Missed while Clip Radar was closed, and there's no free time to move it to.")
                continue
            was = p["local"]
            _place(p, free[0], t)
            p["moved_from"] = was
            moved_from.append(was)
            moved_to.append(p["local"])
            ids.append(p["id"])
    if ids:
        missed_note.clear()
        missed_note.update(count=len(ids), **{"from": moved_from, "to": moved_to, "ids": ids, "at": round(t, 1)})
        _persist(S)
    return dict(missed_note)


def restore(S, t: Optional[float] = None):
    """After Clip Radar closed (quit, crash, killed, power cut): carry on where it left off. A post that was checking
    starts over. One that was uploading is never simply started again: if its upload had saved that Post (Publish)
    was being pressed, or can't be shown not to have, Clip Radar first looks for it on your profile (verify()); then
    the missed ones."""
    t = now() if t is None else t
    with _lock:
        for it, plat, p in posts(S):
            if p.get("state") == "checking":
                p.update(state="scheduled", step="")
            elif p.get("state") == "handing":
                # 5.13.0: cut off while handing it to the platform. Schedule pressed (saved before the click) or the
                # record says so: the platform may have it, so it's followed as handed, never posted by Clip Radar.
                # Not pressed: nothing final happened, so Clip Radar posts it itself (or hands it over again)
                rec = (it.get("handoff") if plat == "tiktok" else it.get("yt")) or {}
                if rec.get("auto") == "scheduled" or rec.get("step") in ("post", "publish"):
                    p.update(state=HANDED, handed_at=t, step="", job="", look=p["slot"] + LOOK_AFTER,
                             unsure=rec.get("auto") != "scheduled")
                else:
                    _fall_back(S, it, plat, p, "Clip Radar closed while handing it over, before Schedule was pressed")
            elif p.get("state") in ("posting", "verifying"):
                rec = (it.get("handoff") if plat == "tiktok" else it.get("yt")) or {}
                if rec.get("auto") in ("posted", "published"):
                    p.update(state="posted", posted_at=rec.get("at") or t, step="", job="")
                    _remember(it, plat, p)
                    continue
                pressed = p.get("pressed") or rec.get("auto") == "pressed" or rec.get("step") in ("post", "publish")
                p.update(state="verifying", pressed=bool(pressed), job="",
                         step="Checking whether it went up before Clip Radar closed")
                _start_verify(S, it, plat, p)
    _persist(S)
    handle_missed(S, t)


def went_up(it: dict, plat: str) -> tuple:
    """Whether a clip is on your profile now: ("found", link), ("absent", "") when the profile was read and it isn't
    there, ("unknown", why) when it couldn't be read. The public profile, as Results finds a post you finished by hand
    (performance.find_links): the caption (or title), the length and the time it went up must match, clearly."""
    import performance
    site = SITE[plat]
    handle = performance.handle_for(site)
    if not handle:
        return "unknown", "Clip Radar doesn't know your account yet"
    info, err = performance.read("profile", performance.profile_url(site, handle))
    if info is None:
        return "unknown", str(err or "the profile couldn't be read")[:160]
    cands = performance.candidates(it, site, list(info.get("entries") or []), set())
    sure = [c for c in cands if c["sure"]]
    if len(sure) == 1:
        return "found", performance.post_url(site, handle, sure[0]["video_id"])
    return ("unknown", "more than one post matches") if sure else ("absent", "")


WENT_UP = [went_up]               # tests swap it


def _verify(S, it: dict, plat: str, p: dict):
    try:
        result, info = WENT_UP[0](it, plat)
    except Exception as e:
        result, info = "unknown", str(e)[:160]
    t = now()
    with _lock:
        if p.get("state") != "verifying":
            return
        if result == "found":
            import performance
            p.update(state="posted", posted_at=p.get("started") or t, step="", job="")
            _log(p, "post", True, "found on your profile after Clip Radar closed")
            performance.track(it, SITE[plat], info, "scheduled")
            _remember(it, plat, p, info)
        elif not p.get("pressed"):
            # its upload had saved every step, and Post was never pressed: it can't have gone out. It goes again,
            # checked first like any post, at the next chance (counted as a failed try)
            _log(p, "post", False, "Clip Radar closed before Post was pressed")
            if sum(1 for x in p.get("tries", []) if x["what"] == "post" and not x["ok"]) >= 2:
                _needs(S, it, plat, p, "Clip Radar closed while uploading it, twice. Post it now or move it.")
            else:
                p.update(state="scheduled", step="", checked=0, check_fail=0, go=max(p["go"], t + CHECK_BEFORE))
        else:
            why = ("it isn't on your profile yet" if result == "absent" else info)
            _needs(S, it, plat, p, f"Clip Radar closed while posting it, after pressing {'Post' if plat == 'tiktok' else 'Publish'}, "
                                   f"and couldn't confirm it went up ({why}). It may have posted: check your profile before posting it again.")
    _persist(S)
    wake()


def _start_verify(S, it, plat, p):
    if INLINE[0]:
        _verify(S, it, plat, p)
    else:
        threading.Thread(target=_verify, args=(S, it, plat, p), daemon=True, name="schedule-verify").start()


def ask_missed(S) -> int:
    """'Leave them for me instead': the last batch moved after a restart goes to Needs you."""
    n = 0
    with _lock:
        for pid in missed_note.get("ids", []):
            it, plat, p = find(S, pid)
            if p and p["state"] == "scheduled":
                p["local"] = p.get("moved_from") or p["local"]
                _needs(S, it, plat, p, "Missed while Clip Radar was closed.")
                n += 1
        missed_note.clear()
    return n


# ---------------------------------------------------------------- keeping the PC awake

def _set_awake(on: bool):
    AWAKE.append(on)
    if os.name != "nt":
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
    except Exception:
        pass


def _keep_awake(S, rules: dict, t: float):
    """From 15 minutes before a post until it's done (Settings › Keep the PC awake). Called from the worker's own
    thread only: Windows keeps the setting per thread."""
    want = bool(rules["keep_awake"]) and not rules["paused"] and any(
        p["state"] in ("checking", "posting") or p["go"] - AWAKE_BEFORE <= t for _, _, p in pending(S))
    if want != _state["awake"]:
        _state["awake"] = want
        _set_awake(want)


# ---------------------------------------------------------------- the loop

def start(S):
    if _state["started"]:
        return
    _state["started"] = True
    try:
        restore(S)
    except Exception:
        import errorlog
        errorlog.exc("schedule-restore")

    def loop():
        while True:
            _wake.wait(TICK)
            _wake.clear()
            try:
                tick(S)
            except Exception:
                import errorlog
                errorlog.exc("schedule")
    threading.Thread(target=loop, daemon=True, name="schedule").start()


# ---------------------------------------------------------------- what the Schedule screen shows

def _public(it: dict, plat: str, p: dict) -> dict:
    out = {k: p.get(k) for k in ("id", "local", "slot", "go", "state", "by", "why", "step", "moved_from", "posted_at",
                                 "native_why", "unsure", "handed_at")}
    out.update(item=it["id"], platform=plat, at=p["slot"], tries=list(p.get("tries") or []),
               title=it.get("title") or f"Clip {it.get('rank') or ''}".strip(), thumb=it.get("thumb", ""),
               source_title=it.get("source_title", ""), item_status=it.get("status", ""),
               src_at=it.get("start") if it.get("src_len") else None, src_len=it.get("src_len"),
               checked=p.get("checked") or 0, recheck=p.get("recheck") or 0, retry_why=p.get("last_why", "") if p["state"] == "retry" else "")
    if p["state"] in PENDING or p["state"] == "needs":
        out["already"] = _said(it, plat)          # 6.7.2: its moment on this account already, or elsewhere
    return out


def view(S, since: float = 0.0) -> dict:
    import studio_auto
    t = now()
    rules = schedule.load()
    ps = posts(S)
    out_posts = [_public(it, plat, p) for it, plat, p in ps]
    have = {x["id"] for x in out_posts}
    for h in history():           # posted clips taken off Exports' list since: still shown as posted, for 7 days
        if h.get("id") not in have and t - float(h.get("posted_at") or 0) < 7 * 86400:
            out_posts.append({"id": h["id"], "item": h.get("item", ""), "platform": h.get("platform", "tiktok"),
                              "local": h.get("local", ""), "slot": h.get("slot", 0), "at": h.get("slot", 0), "state": "posted",
                              "by": "you", "why": "", "step": "", "moved_from": None, "posted_at": h.get("posted_at"),
                              "tries": [], "title": h.get("title", ""), "thumb": h.get("thumb", ""),
                              "source_title": h.get("source_title", ""), "item_status": "gone", "checked": 0, "recheck": 0,
                              "retry_why": ""})
    out_posts.sort(key=lambda x: (x["at"], x["platform"] != "tiktok"))
    free = {plat: schedule.free_times(rules, plat, taken(S, plat), t, 6) for plat in schedule.PLATFORMS}
    # 5.12.0: how far ahead the posts still to go reach, per platform
    reach = {}
    for x in out_posts:
        if x["state"] in PENDING and x["at"] > reach.get(x["platform"], (0, ""))[0]:
            reach[x["platform"]] = (x["at"], x["local"])
    import autostart
    return {"rules": rules, "posts": out_posts, "free": free, "now": t,
            "reach": {k: v[1] for k, v in reach.items()},
            "autostart": {"can": autostart.can(), "on": autostart.enabled()},
            "missed": {k: missed_note[k] for k in ("count", "from", "to")} if missed_note.get("count") else None,
            "needs_you": sum(1 for x in out_posts if x["state"] == "needs"), "paused": rules["paused"],
            "available": studio_auto.available(),
            "events": [e for e in events if e["t"] > since],
            "labels": {x["id"]: schedule.label(x["at"], t) for x in out_posts}}
