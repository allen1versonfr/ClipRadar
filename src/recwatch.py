"""
A warning when a live recording goes wrong (6.28.0; issues 215 and 216). A stream runs for hours with nobody watching
the screen, so what goes wrong is said the way a target going live is: a Windows notification, a message in Clip
Radar and Discord (Home › Targets › Alerts), and on the recording itself for as long as it's true.

  stalled   no new video for STALL_AFTER seconds while it should be recording. Clip Radar keeps reconnecting by itself;
            when the video is back that's said too, with how much is missing
  stopped   the recording ended because of an error, not because the stream did
  disk      the full stream stopped saving (the disk is nearly full), or couldn't be saved
  room      it's being saved whole, and the disk has room for only a few more hours of it

One thread looks at every session (LOOK_EVERY), apart from the threads that record: one of those being stuck is what
this is for. Each problem is told once; never a repeat every few seconds.
"""

from __future__ import annotations

import os
import shutil
import threading
import time

LOOK_EVERY = 10.0
STALL_AFTER = 180.0         # seconds: longer than a reconnect takes, or a short drop on the streamer's side
ROOM_EVERY = 600.0          # seconds between looks at the free space
ROOM_HOURS = 4.0            # room for less than this is said when it starts
ROOM_LAST = 0.75            # and again with less than this left (hours)
GUESS_RATE = 0.8e6          # bytes a second (about 6 Mbps, a 1080p60 stream) until this one has been measured

_thread: list = [None]
_wake = threading.Event()
_now = time.time


def ensure(S) -> None:
    """Start the watcher (once), when a session starts."""
    if _thread[0] is None or not _thread[0].is_alive():
        _thread[0] = threading.Thread(target=_loop, args=(S,), daemon=True, name="recwatch")
        _thread[0].start()


def _loop(S) -> None:
    while True:
        for sess in list(S.live_sessions.values()):
            try:
                look(sess)
            except Exception:       # noqa: BLE001  one session's trouble never stops the watching of the others
                import errorlog
                errorlog.exc("recwatch")
        _wake.wait(LOOK_EVERY)
        _wake.clear()


def span(seconds: float) -> str:
    """"40 seconds", "5 minutes", "2 h 10 min"."""
    s = max(0, int(seconds))
    if s < 90:
        return f"{s} seconds"
    m = round(s / 60)
    return f"{m} minutes" if m < 60 else f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


def look(sess) -> None:
    """One look at a session: what's wrong now goes on sess.trouble ({} when all is well) and is told once."""
    if sess.replay:
        return                      # a video on this PC: nothing to lose
    w = sess.__dict__.setdefault("_recwatch", {"told": set(), "got": None, "at": _now(), "room_at": 0.0, "stalled": False})
    now, name = _now(), sess.channel or sess.title or "Your"
    whose = f"{name}'s" if name != "Your" else "Your"
    if sess.status in sess.ENDED:
        if w.get("over"):
            if sess.save_vod and sess.status != "error":        # the full stream is still being joined: it can fail yet
                _disk(sess, w, whose)
                sess.trouble = {}
            return
        w["over"] = True
        if sess.status == "error" and sess.recorded > 0:
            sess.trouble = {"kind": "stopped", "text": f"The recording stopped after {span(sess.recorded)}: {sess.error or 'something went wrong'}"}
            _tell(sess, w, "stopped", f"{whose} recording stopped",
                  f"{sess.error or 'Something went wrong.'} What was recorded until then is kept.")
        else:
            _disk(sess, w, whose)
            sess.trouble = {}
            if sess.status == "error" and str(sess.error).startswith("Couldn't start"):
                _tell(sess, w, "stopped", f"{whose} recording didn't start", sess.error)
        return
    w["over"] = False
    # what's come in: recorded sound, or an ad break being left out. The pieces' own count, as loudness is worked out after
    got = (len(sess.segments), round(sess._media, 1), round(sess.ads_skipped, 1))
    if got != w["got"] or sess.status == "waiting" or not sess.segments:
        gap = now - w["at"]
        w["got"], w["at"] = got, now
        if w["stalled"]:
            w["stalled"] = False
            w["told"].discard("stalled")            # it can happen again, and is told again
            sess.trouble = {}
            sess.log(f"New video again: {span(gap)} of the stream are missing.")
            _tell(sess, w, "", f"{whose} recording is back", f"It's recording again. About {span(gap)} of the stream are missing.", bad=False)
    elif now - w["at"] >= STALL_AFTER:
        lost = span(now - w["at"])
        sess.trouble = {"kind": "stalled", "text": f"No new video for {lost}. Clip Radar keeps trying to reconnect."}
        if not w["stalled"]:
            w["stalled"] = True
            sess.log(f"No new video for {lost}; still trying to reconnect.")
            _tell(sess, w, "stalled", f"{whose} recording has stalled",
                  f"No new video for {lost}. Clip Radar keeps trying to reconnect. Check your internet, and that the stream is still up.")
        return
    if sess.save_vod:
        if not _disk(sess, w, whose) and now - w["room_at"] >= ROOM_EVERY:
            w["room_at"] = now
            _room(sess, w, whose)


def _disk(sess, w: dict, whose: str) -> bool:
    """The full stream isn't being saved any more, or couldn't be."""
    st = (sess.vod or {}).get("state")
    if st == "stopped":
        at = span(sess.vod.get("upto") or 0)
        sess.trouble = {"kind": "disk", "text": f"The disk is nearly full: the full stream is saved up to {at}, and no further. Moments are still clipped."}
        _tell(sess, w, "disk", f"{whose} full stream stopped saving",
              f"The disk is nearly full. The first {at} are kept, and moments are still clipped. Make room in Settings › Storage.")
        return True
    if st == "failed":
        _tell(sess, w, "failed", f"{whose} full stream couldn't be saved", sess.vod.get("note") or "Open it in Clip Radar to see why.")
        return True
    return False


def hours_left(sess):
    """How many more hours of the stream fit on the disk, saved whole: it's kept in pieces, then written once more as one
    file, so on one disk each second needs its size twice. None when it can't be told."""
    try:
        root = sess._vod_root()
        out, seg = shutil.disk_usage(root).free, shutil.disk_usage(sess.seg_dir).free
        same = os.stat(root).st_dev == os.stat(sess.seg_dir).st_dev
    except OSError:
        return None
    have, secs = float(sess._vod_bytes), sess.recorded
    rate = have / secs if secs >= 120 and have else GUESS_RATE
    room = out - have - sess.VOD_RESERVE
    left = room / (2 * rate) if same else min(room / rate, (seg - sess.VOD_RESERVE) / rate)
    return max(0.0, left / 3600)


def _room(sess, w: dict, whose: str) -> None:
    left = hours_left(sess)
    if left is None:
        return
    if left >= ROOM_HOURS:
        if sess.trouble.get("kind") == "room":
            sess.trouble = {}
            w["told"] -= {"room", "room-last"}
        return
    fits = f"about {span(left * 3600)}"
    sess.trouble = {"kind": "room", "text": f"The disk has room for {fits} more of the full stream. Make room in Settings › Storage."}
    _tell(sess, w, "room-last" if left < ROOM_LAST else "room", f"{whose} recording is running out of space",
          f"The disk has room for {fits} more of the full stream. After that only the moments are kept. Make room in Settings › Storage.")


def _tell(sess, w: dict, kind: str, title: str, body: str, bad: bool = True) -> None:
    if kind:
        if kind in w["told"]:
            return
        w["told"].add(kind)
    import targets
    targets.tell_trouble(sess, title, body, bad)
