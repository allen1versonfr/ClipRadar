"""
Live mode's glue to the rest of the app (moved from server.py, hardening phase 5b–c; no changes): starting a live
session with the settings it was asked for, what happens to each moment it finds (a project per moment, titled in
order of strength), Home › Sources, and the Ctrl+Alt+C hotkey. The recording and moment
detection themselves are in live.py.

  start_live_session(src, body)   a LiveSession, started (body keeps every setting, so Keep watching can start the next)
  live_on_moment(sess, m)         a moment found: its project, titled and waiting in Review
  live_active(), live_view(sess)  the session running now; what the UI shows of one
  PriorityGate, live_gate         moments listened to strongest first, one at a time

The sessions (server.live_sessions) and everything else shared stay in server.py and are read here as S.<name> at
call time (server.py's docstring says why). A test that swaps a name defined here swaps live_glue.<name>.
"""

from __future__ import annotations

import sys
if "server" not in sys.modules:
    # imported before server: server imports this module itself (at its end), so server is imported first
    # and this copy steps aside (the import then gives back the copy server loaded in full)
    del sys.modules[__name__]
    import server  # noqa: E402,F401
import functools
import os
import threading
import time
import uuid
import autoexport
import engine
import live
import samestream
import hotkey
import detect
import emotes
import exports
import gamehold
import outcome
import sources
import learning
import locations
import recwatch
import render_queue

import autopilot  # noqa: E402
import server as S  # noqa: E402  shared state and helpers, read as S.<name> at call time


LIVE_ON = ("starting", "waiting", "recording", "reconnecting")


def live_active():
    return next((s for s in list(S.live_sessions.values()) if s.status in LIVE_ON), None)


def live_list() -> list:
    return [s for s in list(S.live_sessions.values()) if s.status in LIVE_ON]


def buffers() -> list:
    """The folders of recorded pieces in use: streams going on, and ended ones still being cut or saved (6.63.0)."""
    return [os.path.dirname(s.seg_dir) for s in list(S.live_sessions.values()) if s.status in LIVE_ON or not s._finished]


def _same_source(a: str, b: str) -> bool:
    ca, cb = sources.classify(a), sources.classify(b)
    return (ca["platform"], ca["id"] or ca["url"].lower()) == (cb["platform"], cb["id"] or cb["url"].lower())


_titles: dict = {"at": 0.0, "by": {}}


def _known_title(source: str) -> str:
    """The title a VOD had when it was opened before (Home › Recent), for Running now while it's opened again: the
    link said nothing about which stream it was (5.38.0). The Recent list is read at most every 30 s."""
    if not source:
        return ""
    if time.time() - _titles["at"] > 30:
        by = {}
        try:
            import locations
            import storage
            for root in (locations.project_roots() or [S.WORKROOT]):
                for r in storage.recent_projects(root, limit=50):
                    if r.get("source") and r.get("title"):
                        by.setdefault(r["source"], r["title"])
        except Exception:       # noqa: BLE001  a title is a nicety: the link is shown instead
            pass
        _titles.update(at=time.time(), by=by)
    return _titles["by"].get(source, "")


HOME_KEEPS = 1800            # seconds a finished video stays on Home › Running now
KEEP_ENDED = 3 * 86400       # seconds a stream that ended stays in Moments, also after a restart


def sources_view() -> dict:
    """Everything going on, per source (Home › Sources): VODs being opened and streams being clipped. "hidden" ones are
    only for Review's list of open videos."""
    out = []
    now = time.time()
    # the newest job of each stream open in Moments (a VOD and its export are one stream)
    newest = {}
    for j in sorted(S.jobs.values(), key=lambda j: j["started"]):
        pid = (j.get("result") or {}).get("pid", "") if j["kind"] == "analyze" and j["status"] == "done" else ""
        if pid:
            newest[(S.projects.get(pid) or {}).get("stream") or pid] = j["id"]
    for j in sorted(S.jobs.values(), key=lambda j: j["started"]):
        # 5.29.1: half an hour after it ended (it was after it started, so a long download that had just finished
        # dropped out at once, and one cancelled after a minute stayed)
        if j["kind"] != "analyze":
            continue
        # 6.52.0: a video that's still open stays in Review for as long as it is. It dropped out there too, so
        # everything opened in the evening was gone from Moments by the morning
        old = j["status"] in ("done", "cancelled") and now - float(j.get("ended") or j["started"]) > HOME_KEEPS
        if old and (j["status"] == "cancelled" or (j.get("result") or {}).get("pid", "") not in S.projects):
            continue
        if j["status"] == "done" and j["id"] not in newest.values():
            continue
        body = j.get("body") or {}
        c = sources.classify(body.get("source", ""))
        res = j.get("result") or {}
        pr = S.projects.get(res.get("pid", "")) or {}
        an = pr.get("analysis")
        out.append({"type": "vod", "id": j["id"], "status": j["status"], "step": j["step"], "progress": round(j["progress"], 3),
                    "cancelling": bool(j.get("cancelling")),
                    "eta": j.get("eta"), "source": body.get("source", ""), "label": c["label"],
                    "title": res.get("title") or (os.path.basename(body.get("source", "")) if c["platform"] == "local"
                                                    else _known_title(body.get("source", "")) or c["url"]),
                    "pid": res.get("pid", ""), "error": (j.get("error") or "").splitlines()[0] if j.get("error") else "",
                    "started": j["started"], "ended": j.get("ended"),
                    # 5.29.1: Hide on a finished one takes it off Home › Running now only; Review still lists it
                    "hidden": bool(j.get("hidden")) or old,
                    # for Review's list of open videos: what's left to review in each, and how long it is
                    "todo": sum(1 for d in pr.get("clips", []) if d.get("state", "todo") == "todo"),
                    "duration": round(float(getattr(an, "duration", 0) or 0), 1)})
    # opened from its recording, a stream's live moments are in there, with what you did to them
    opened = {pr.get("live_dir") for pr in list(S.projects.values()) if pr.get("live_dir")}
    for sess in list(S.live_sessions.values()):
        # 6.52.0: counted from when it ended. It was from when it started, so a stream of six hours or more took its
        # moments with it out of Review the moment it was over
        over = now - (getattr(sess, "ended_at", 0) or now) if sess.status not in LIVE_ON else 0
        if over > KEEP_ENDED or (sess.status not in LIVE_ON and samestream.norm(sess.dir) in opened):
            continue
        out.append({"type": "live", "id": sess.id, "status": sess.status, "title": sess.title, "source": sess.source,
                    "label": sources.classify(sess.source)["label"] if not sess.channel else "Twitch livestream",
                    "recorded": sess.recorded, "moments": len(sess.moments), "chat_state": sess.chat_state(),
                    "error": sess.error, "started": sess.started, "trouble": dict(sess.trouble),
                    "hidden": over > 6 * 3600 or bool(getattr(sess, "hidden", False)),
                    # the full stream being saved (keeping), joined into one video (saving), saved, or not (5.5)
                    "vod": (getattr(sess, "vod", None) or {}).get("state", "off")})
    p = exports.load()
    return {"items": out, "limits": {"downloads": p["downloads"], "lives": p["lives"]}}


def on_hotkey():
    """Ctrl+Alt+C anywhere in Windows: clip the last 30 seconds of the live stream."""
    sess = live_active()
    if sess and sess.status in ("recording", "reconnecting"):
        sess.clip_now(30)
        sess.hotkey_clips = getattr(sess, "hotkey_clips", 0) + 1
        hotkey.beep(True)
    else:
        hotkey.beep(False)


class PriorityGate:
    """Lets one job at a time through, the highest priority first (live moments waiting for Whisper:
    the moment you clipped yourself, then the strongest)."""

    def __init__(self, slots: int = 1, hold=lambda: False):
        """hold(): nobody passes while it's true. They still queue in order, so the strongest is first afterwards."""
        self.cv, self.hold = threading.Condition(), hold
        self.slots, self.busy, self.waiting, self.n = slots, 0, [], 0

    def acquire(self, prio: float, check=None):
        with self.cv:
            self.n += 1
            key = (-float(prio), self.n)
            self.waiting.append(key)
            try:
                while self.busy >= self.slots or min(self.waiting) != key or self.hold():
                    self.cv.wait(0.5)
                    if check:
                        check()
            except BaseException:
                self.waiting.remove(key)
                self.cv.notify_all()
                raise
            self.waiting.remove(key)
            self.busy += 1

    def release(self):
        with self.cv:
            self.busy -= 1
            self.cv.notify_all()

    def queued(self) -> int:
        with self.cv:
            return len(self.waiting)


live_gate = PriorityGate(1, hold=lambda: bool(gamehold.why("titles")))


def _live_prio(d: dict) -> float:
    return 1000.0 if d.get("manual") else float(d.get("quality") or 0)


def live_on_moment(sess, m: dict):
    """A live session found a moment: register it as a small project and title it."""
    mid = uuid.uuid4().hex[:8]
    pr = {"video": m["video"], "chat": m["chat"], "title": f"{sess.title}, moment {m['number']}",
          "workdir": sess.dir, "analysis": m["analysis"], "info": engine.probe(m["video"]), "clips": [],
          "chat_delay": sess.chat_delay, "source": sess.source, "clips_ver": 0, "live": sess.id,
          "thumb_prefix": f"m{m['number']}_", "streamer": sess.channel or "", "length": sess.length,
          "tx_lock": threading.Lock()}
    if "length_range" in m:
        low, high = m["length_range"]
        pr["detect"] = detect.settings({"min_len": low, "max_len": high})
    S.projects[mid] = pr
    clip = m["clip"]
    clip.id = m["number"]
    pr["clips"] = S.clip_dicts(mid, [clip])
    d = pr["clips"][0]
    d.update(moment=m["number"], manual=m["manual"], live=sess.id, created=time.time(),
             at=round(m["offset"] + clip.peak, 1), abs_start=round(m["offset"] + clip.start, 1),
             abs_end=round(m["offset"] + clip.end, 1), len_mode=sess.length, lat=dict(m.get("lat") or {}),
             floor=0 if m["manual"] else int(sess.min_quality))
    sess.moments.append(mid)
    # more of the stream is known now: every moment's score again, so 90+ stays the session's best few
    ds = [S.projects[x]["clips"][0] for x in sess.moments if x in S.projects and S.projects[x].get("clips")]
    # 5.41.0: but a moment kept for passing your lowest score doesn't sink under it afterwards ("44" listed on a
    # "Score 50+" session); one you clipped yourself has no floor
    for c, q in zip(ds, sess.grades([float(c.get("score") or 0) for c in ds])):
        c["quality"] = max(q, int(c.get("floor") or 0))
    autopilot.moment_found(sess, mid, d, m.get("aired"))     # titled, then maybe rendered: autopilot_steps
    S.save_project_soon(mid, 0.5)           # kept in the session's folder, for the saved stream (livemoments.py)


RESUME, ENDED = "resume-live.json", "ended-live.json"


def keep_place(sess, over: str = "", ended: float = 0):
    """Where a session is, for restore_recordings: kept while it records (live.LiveSession._keep_place) and when it closes.
    6.23.1: it was only written on a clean close, so after a crash the stream's clips were forgotten, or it went back to
    the last clean close, hours earlier. ended: it's over and saved; kept so its moments are in Review after a restart (6.52.0)."""
    import persist
    moments = {}
    keys = ("video", "chat", "title", "workdir", "info", "clips", "chat_delay", "source",
            "clips_ver", "live", "thumb_prefix", "streamer", "length", "detect")
    for pid in list(sess.moments):
        pr = S.projects.get(pid)
        if pr:
            moments[pid] = {key: pr[key] for key in keys if key in pr}
    if ended and not moments:
        return
    extra = dict(ended=ended, status=sess.status, title=sess.title, channel=sess.channel, vod=dict(sess.vod),
                 final=getattr(sess, "_final", None), segments=[], loud=[], fine=[]) if ended else {}
    persist.write_json(os.path.join(sess.dir, ENDED if ended else RESUME),
                       dict(dict(id=sess.id, dir=sess.dir, seg_dir=sess.seg_dir, broadcast_id=sess.recording_of,
                            started=sess.started, segments=sess.segments, loud=sess.loud, fine=sess.fine,
                            run=sess._run, moment_n=sess._moment_n, moments=moments,
                            vod_upto=sess._vod_upto, vod_bytes=sess._vod_bytes,
                            seg_number=sess._seg_number, seq=sess._last_recorded_seq,
                            over=over, user_stopped=bool(sess.extra.get("user_stopped")),
                            params=dict(sess.extra["params"], save_vod=sess.save_vod)), **extra))


def _newer_edits(folder: str, than: str = RESUME) -> dict:
    """{moment number: its clip} from moments.json when it's newer than the session's place: a keep, a skip or a title from
    the last minute before a crash."""
    import livemoments
    try:
        if os.path.getmtime(os.path.join(folder, livemoments.FILE)) < os.path.getmtime(os.path.join(folder, than)):
            return {}
    except OSError:
        return {}
    return {d["moment"]: d for d in livemoments.load(folder) if d.get("moment")}


def _session_ended(sess):
    """Over: its moments as they are now, kept for the saved stream, then automation hears of it."""
    S.save_live_moments(sess.id, sess.dir)
    if sess.pause_for_restart and sess.recording_of:
        keep_place(sess)
        sess.restart_saved = True
    else:
        sess.ended_at = time.time()
        try:
            keep_place(sess, ended=sess.ended_at)
        except Exception:       # noqa: BLE001  a full disk: what comes after the stream still runs
            import errorlog
            errorlog.exc("live:keep-ended")
        autopilot.session_ended(sess)


def _live_delay(v):
    """Chat delay for live: a number of seconds, or "auto" (empty) to work it out from the stream."""
    if v in (None, "", "auto"):
        return "auto"
    try:
        return min(max(float(v), 0.0), 30.0)
    except (TypeError, ValueError):
        return "auto"


LIVE_VOD_CHECK = 3600       # Save the whole stream: room for at least this many seconds before it starts


def live_vod_setting(body: dict) -> tuple:
    """(save the whole stream?, why not): on unless turned off, and only with room for an hour of it on the disk
    it's saved to. The session keeps checking as it records (live.LiveSession._check_vod_room)."""
    if not body.get("save_vod", True):
        return False, ""
    try:
        # the disk VODs › Recorded streams is on, where the saved stream goes (5.7.1, 5.33.0)
        where = locations.recorded_dir()
        os.makedirs(where, exist_ok=True)
        render_queue._check_space(where, LIVE_VOD_CHECK)
    except OSError as e:
        return False, f"Not saving the full stream: {e.strerror or e}. Moments are still clipped."
    return True, ""


def _live_outcome(start):
    """An Outcome line for each live session start (outcome.py)."""
    @functools.wraps(start)
    def wrapped(src: str, body: dict, **kwargs):
        try:
            sess = start(src, body, **kwargs)
        except Exception:
            outcome.log("live", "failed", platform=S._platform(src), step="start")
            raise
        outcome.log("live", "ok", platform=S._platform(src), keep_watching=bool(body.get("keep_watching")))
        return sess
    return wrapped


REPLAY_SPEEDS = (1.0, 2.0, 4.0, 8.0)


def replay_source(src: str) -> tuple:
    """5.46.0: Replay: (the video file, its saved chat [(sec, text, user, kind)], a name) for a video file, or for a
    past broadcast or video opened before (its project's downloaded copy). ValueError when it isn't on this PC."""
    import acquire
    src = (src or "").strip().strip('"')
    video, chat_p, name = "", "", ""
    if os.path.isfile(src):
        video, name = src, os.path.splitext(os.path.basename(src))[0]
        base = os.path.splitext(src)[0]
        chat_p = next((c for c in (base + ".chat.json", base + "_chat.json", os.path.join(os.path.dirname(src), "chat.json"))
                       if os.path.isfile(c)), "")
    else:
        import json
        for root in (locations.project_roots() or [S.WORKROOT]):
            for d in (os.listdir(root) if os.path.isdir(root) else []):
                d = os.path.join(root, d)
                try:
                    m = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
                except Exception:
                    continue
                v = engine.project_video(d) if m.get("source") == src and not m.get("live") else None
                if v:
                    video, name = v, m.get("title") or "video"
                    chat_p = os.path.join(d, "chat.json") if os.path.isfile(os.path.join(d, "chat.json")) else ""
                    break
            if video:
                break
    if not video:
        raise ValueError("That video isn't on this PC. Pick a video file, or a past broadcast you've opened before.")
    chat = []
    if chat_p:
        try:
            chat = acquire.load_chat(chat_p)
        except Exception:
            chat = []
    return video, chat, name


@_live_outcome
def start_live_session(src: str, body: dict, resume=None):
    """Create and start a live session. body holds every setting so 'keep watching' can start the next one."""
    sid = resume["id"] if resume else uuid.uuid4().hex[:8]
    replay = 0.0
    replay_chat: list = []
    replay_name = ""
    if body.get("replay"):
        try:
            replay = float(body.get("replay"))
        except (TypeError, ValueError):
            replay = 4.0
        replay = min(REPLAY_SPEEDS, key=lambda s: abs(s - replay))
        src, replay_chat, replay_name = replay_source(src)
        # the video is already saved, and nothing comes after it: none of these apply
        body = dict(body, save_vod=False, prep_songs=False, keep_watching=False, wait_for_live=False,
                    auto_export={"on": False})
    save_vod, vod_note = (bool(body.get("save_vod")), "") if resume else live_vod_setting(body)
    sess = live.LiveSession(
        sid, src, S.WORKROOT, temp_root=locations.path("temp"), length=float(body.get("length", 0) or 0), events=bool(body.get("events", True)),
        sensitivity=body.get("frequency") or body.get("sensitivity", "normal"),
        chat_delay=_live_delay(body.get("chat_delay", "auto")), min_quality=engine.score_floor(body.get("min_quality")),
        chat_weight=float(body.get("chat_weight", 60)), max_height=int(body.get("max_height", 1080)),
        cookies=body.get("cookies") or "", warmup=float(body.get("warmup", 90)),
        buffer_minutes=float(body.get("buffer_minutes", 15)),
        wait_for_live=bool(body.get("wait_for_live", False)), save_vod=save_vod, save_vod_note=vod_note,
        prep_songs=bool(body.get("prep_songs", True)),
        on_moment=live_on_moment, on_end=_session_ended,      # Keep watching: autopilot_steps.keep_watching
        log=lambda m: print("  [live] " + m, flush=True), replay=replay, replay_chat=replay_chat, resume=resume,
        on_keep=keep_place)
    if replay:
        sess.title = f"{replay_name} (replay {replay:g}×)"
        engine._save_meta(sess.dir, title=sess.title, source=sess.source, live=True, replay=replay)
        sess.log(f"Replaying {replay_name} at {replay:g}× with your live settings"
                 + (f", with its {len(replay_chat):,} chat messages." if replay_chat else ", without chat (none was saved with it)."))
    if body.get("chat_channel"):
        sess.channel = live.parse_channel(body["chat_channel"]) or sess.channel
        if sess.channel and sess.title == "stream (live)":
            sess.title = f"{sess.channel} (live)"
            engine._save_meta(sess.dir, title=sess.title, source=sess.source, live=True)
    sess.adjust = learning.adjuster(sess.channel or "")
    sess.weights = detect.preset(body.get("preset"))
    bounds = detect.settings({"min_len": body.get("min_len"), "max_len": body.get("max_len")})
    sess.length_range = (bounds["min_len"], bounds["max_len"])
    if sess.channel and body.get("emotes", True):
        def load_emotes(se=sess):
            # 7TV/BTTV/FFZ emotes make chat reactions count the same way they do for VODs
            es = emotes.for_channel(login=se.channel, log=se.log)
            if es:
                se.scorer.hype = detect.weigher(es)
                se.emote_set = es
        threading.Thread(target=load_emotes, daemon=True).start()
    sess.extra = {"opts": dict(body.get("opts") or {}),
                  "model": body.get("model") or "small", "language": body.get("language") or "",
                  "keep_watching": bool(body.get("keep_watching")),
                  # 5.18.0: Export when saved (autoexport.py), only with the whole stream saved
                  "auto_export": autoexport.clean(body.get("auto_export")) if save_vod else autoexport.clean(None),
                  "params": dict(body, source=src), "user_stopped": bool((resume or {}).get("user_stopped"))}
    if resume:
        sess._vod_upto = resume.get("vod_upto")
        sess._vod_bytes = resume.get("vod_bytes", 0)
        sess._scan_from = int(sess.recorded)
        edits = _newer_edits(sess.dir, ENDED if resume.get("ended") else RESUME)
        for pid, pr in resume.get("moments", {}).items():
            if os.path.isfile(pr.get("video", "")):
                for d in pr.get("clips", []):
                    d.update(edits.get(d.get("moment"), {}))
                S.projects[pid] = dict(pr, tx_lock=threading.Lock(), analysis=None)
                sess.moments.append(pid)
                for d in pr.get("clips", []):          # 6.64.0: clipped already: one just before the restart was made twice
                    if d.get("abs_end"):
                        sess.taken.append((d["abs_start"], d["abs_end"]))
                        if not d.get("manual"):
                            sess.auto_peaks.append(d["at"])
    S.live_sessions[sid] = sess
    if resume and resume.get("ended"):        # only to be reviewed: nothing records
        sess.title, sess.channel, sess.ended_at = resume["title"], resume["channel"], resume["ended"]
        engine._save_meta(sess.dir, title=sess.title, streamer=sess.channel or "")
        sess.vod.update(resume.get("vod") or {})
        if resume.get("final"):
            sess._final = resume["final"]
        sess._finished = sess._end_told = True
        sess._set_status(resume["status"])
        try:
            os.rmdir(sess.seg_dir)             # made by the session; pieces a failed save left stay
        except OSError:
            pass
        return sess
    sess.start()
    recwatch.ensure(S)
    return sess


def restore_recordings():
    import glob
    import persist
    for path in glob.glob(os.path.join(S.WORKROOT, "live_*", "resume-live.json")):
        try:
            saved = persist.read_json(path)
            if saved and saved["broadcast_id"] and saved["id"] not in S.live_sessions:
                start_live_session(saved["params"]["source"], saved["params"], resume=saved)
        except Exception:
            import errorlog
            errorlog.exc("live:restore")


def restore_ended():
    """6.52.0: streams that ended in the last days are back in Review after a restart, their moments as you left them. Not
    one whose recording was opened in Moments since: they're in there."""
    import glob
    import persist
    for path in glob.glob(os.path.join(S.WORKROOT, "live_*", ENDED)):
        try:
            saved = persist.read_json(path)
            if not saved or saved["id"] in S.live_sessions:
                continue
            if time.time() - saved["ended"] > KEEP_ENDED:
                os.remove(path)
                continue
            rec = (saved.get("vod") or {}).get("path") or ""
            if rec and os.path.isfile(os.path.join(engine.local_workdir(S.WORKROOT, rec), "project.json")):
                continue
            if not any(os.path.isfile(pr.get("video", "")) for pr in saved["moments"].values()):
                continue
            body = dict(saved["params"], save_vod=False, prep_songs=False, events=False, emotes=False, replay=None)
            start_live_session.__wrapped__(body["source"], body, resume=saved)
        except Exception:
            import errorlog
            errorlog.exc("live:restore-ended")


def live_view(sess) -> dict:
    v = sess.public()
    v["clips"] = [S.projects[mid]["clips"][0] for mid in sess.moments if mid in S.projects and S.projects[mid]["clips"]]
    v["keep_watching"] = bool(sess.extra.get("keep_watching"))
    v["auto_export"] = bool((sess.extra.get("auto_export") or {}).get("on"))
    v["hotkey_clips"] = getattr(sess, "hotkey_clips", 0)
    v["next"] = sess.extra.get("next", "")
    v["listening"] = any(j["status"] == "running" and j["kind"] == "listen" for j in
                         (S.jobs.get(S.projects[mid].get("listen_job", "")) or {"status": "", "kind": ""}
                          for mid in sess.moments if mid in S.projects))
    return v
