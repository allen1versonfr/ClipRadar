"""
Live mode: clip a Twitch stream while it's still going.

  recorder   yt-dlp finds the stream's HLS playlist (with your Twitch sign-in if
             you added one, so Turbo / subs get the ad-free stream). Clip Radar
             then reads the playlist itself, every couple of seconds, and saves
             the video in 10-second pieces. Ad breaks Twitch stitches into the
             stream are recognised and left out, so they never reach a clip.
             If the connection drops it reconnects; when the channel goes
             offline the session ends. (Playlists Clip Radar can't read itself,
             like encrypted ones, are recorded with ffmpeg instead.)
  chat       reads the channel's chat anonymously over Twitch IRC, with
             usernames and sub/raid notices, so bots, commands, floods and
             raids can be played down (see chatsignal.py).
  detector   after every piece it scores loudness, laughter and screams, and
             chat exactly like a VOD, and turns every strong peak into a
             moment once the reaction has died down. There is no limit.
  moments    each moment is cut from the pieces into a small MP4 that the
             rest of Clip Radar treats like a tiny VOD: preview, titles,
             captions and rendering all work on it.
  buffer     only the last few minutes of raw video are kept, so a 10-hour
             stream doesn't fill the disk. With "Save the whole stream" on, every
             piece is kept instead and joined into one video when the session
             ends, saved in VODs › Recorded streams with a project folder of its own, so
             Export VOD lists it like a downloaded VOD (_save_vod). It stops keeping pieces if the disk gets
             close to full.
"""

from __future__ import annotations

import json
import math
import os
import queue
import random
import re
import shutil
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from typing import Callable, Optional

import numpy as np

import engine

import analysis
import locations
import missed
import procjob

SEG_SECONDS = 10
# 5.29.0: while a moment is happening (forming, waiting for its reaction to end, or a "clip that"), pieces are closed
# after this many seconds instead, so moments are looked for that much more often and a moment is cut as soon as its
# reaction is over: about 3 s sooner on average, 6 s at most. A pass takes 17 ms on an hour of stream, 94 ms on six,
# so this costs next to nothing, and the rest of the time pieces stay 10 s.
FAST_SEG_SECONDS = 4
SR = 8000
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")


def _now() -> float:
    return time.time()


def parse_channel(text: str) -> Optional[str]:
    """'twitch.tv/name', 'https://www.twitch.tv/name', '@name' or 'name' -> 'name'."""
    t = text.strip().strip('"').strip()
    m = re.match(r"^(?:https?://)?(?:www\.|m\.)?twitch\.tv/([A-Za-z0-9_]{2,25})/?(?:\?.*)?$", t)
    if m and m.group(1).lower() not in ("videos", "directory", "settings", "downloads", "p", "search"):
        return m.group(1).lower()
    m = re.match(r"^@?([A-Za-z0-9_]{3,25})$", t)
    if m:
        return m.group(1).lower()
    return None


class NotLive(Exception):
    """The channel isn't streaming (kind "offline") or doesn't exist (kind "missing")."""
    def __init__(self, msg: str, kind: str = "offline"):
        super().__init__(msg)
        self.kind = kind


# ------------------------------------------------------------------ HLS playlists

def _attrs(s: str) -> dict:
    out = {}
    for m in re.finditer(r'([A-Z0-9-]+)=("([^"]*)"|[^,]*)', s):
        out[m.group(1)] = m.group(3) if m.group(3) is not None else m.group(2)
    return out


def _epoch(iso: str) -> Optional[float]:
    try:
        return datetime.fromisoformat(iso.strip().replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def parse_playlist(text: str, base: str) -> dict:
    """An HLS playlist: variants (master) or segments (media), with Twitch's ad markers."""
    pl = {"variants": [], "segments": [], "seq": 0, "target": 2.0, "end": False, "unsupported": "", "ads": []}
    pend: dict = {}
    var = None
    idx = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-STREAM-INF:"):
            var = _attrs(line[18:])
        elif var is not None and not line.startswith("#"):
            res = re.match(r"(\d+)x(\d+)", var.get("RESOLUTION", ""))
            pl["variants"].append({"uri": urllib.parse.urljoin(base, line), "height": int(res.group(2)) if res else 0,
                                   "width": int(res.group(1)) if res else 0,
                                   "bw": int(var.get("BANDWIDTH", "0") or 0), "name": var.get("VIDEO", "")})
            var = None
        elif line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            pl["seq"] = int(float(line.split(":", 1)[1] or 0))
        elif line.startswith("#EXT-X-TARGETDURATION:"):
            pl["target"] = float(line.split(":", 1)[1] or 2)
        elif line.startswith("#EXT-X-ENDLIST"):
            pl["end"] = True
        elif line.startswith("#EXT-X-KEY:"):
            if _attrs(line[11:]).get("METHOD", "NONE").upper() != "NONE":
                pl["unsupported"] = "encrypted"
        elif line.startswith("#EXT-X-MAP:"):
            pl["unsupported"] = "fragmented MP4"
        elif line == "#EXT-X-DISCONTINUITY":
            pend["disc"] = True
        elif line.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
            pend["pdt"] = _epoch(line.split(":", 1)[1])
        elif line.startswith("#EXT-X-DATERANGE:"):
            a = _attrs(line[17:])
            if a.get("CLASS", "") == "twitch-stitched-ad" or a.get("ID", "").startswith("stitched-ad"):
                dur = 0.0
                for k in ("DURATION", "PLANNED-DURATION", "X-TV-TWITCH-AD-POD-LENGTH"):
                    try:
                        dur = float(a.get(k) or 0)
                    except ValueError:
                        dur = 0.0
                    if dur:
                        break
                start = _epoch(a.get("START-DATE", "")) if a.get("START-DATE") else None
                pl["ads"].append((start, dur or 30.0))
                pend["ad_tag"] = dur or 30.0
        elif line.startswith("#EXTINF:"):
            d, _, title = line[8:].partition(",")
            try:
                pend["dur"] = float(d)
            except ValueError:
                pend["dur"] = pl["target"]
            pend["title"] = title.strip()
        elif line.startswith("#"):
            continue                       # #EXT-X-TWITCH-PREFETCH and friends: not real segments yet
        else:
            pl["segments"].append({"seq": pl["seq"] + idx, "uri": urllib.parse.urljoin(base, line),
                                   "dur": pend.get("dur", pl["target"]), "title": pend.get("title", ""),
                                   "disc": pend.get("disc", False), "pdt": pend.get("pdt"),
                                   "ad_tag": pend.get("ad_tag")})
            idx += 1
            pend = {}
    # which segments are ads: Twitch titles them "Amazon|..." (live ones say "live"), and they fall
    # inside a twitch-stitched-ad date range
    clock, prev, left = None, 0.0, 0.0
    for s in pl["segments"]:
        clock = s["pdt"] if s["pdt"] is not None else (clock + prev if clock is not None else None)
        s["clock"] = clock                     # 5.39.0: when it went out on the stream (wall clock), None if unknown
        prev = s["dur"]
        t = s["title"].lower()
        ad = "amazon" in t or t.startswith("ad|") or t in ("ad", "advertisement", "commercial")
        if clock is not None and any(a0 is not None and a0 - 0.25 <= clock < a0 + d for a0, d in pl["ads"]):
            ad = True
        if s["ad_tag"]:
            left = s["ad_tag"]
        if clock is None and left > 0.05:
            ad = True                          # no clock in this playlist: trust the ad tag's length
            left -= s["dur"]
        s["ad"] = ad
    return pl


def pick_variant(variants: list, max_height: int) -> str:
    video = [v for v in variants if v["height"] > 0 and "audio" not in v["name"].lower()] or variants
    video = [v for v in video if v["width"] >= v["height"]] or video       # not a Dual Format stream's vertical version
    fit = [v for v in video if not v["height"] or v["height"] <= max_height] or video
    best = max(fit, key=lambda v: (v["height"], v["bw"]))
    return best["uri"]


def _hd_first(h: int, only: str = "") -> str:
    """The start of a live format choice up to h: 1080p or more in H.264, else in HEVC, before a smaller H.264 version.
    Not AV1, which the recording's MPEG-TS pieces can't hold."""
    hd = f"best{{w}}[height>=1080][height<={h}]{only}"
    return f"{hd}[vcodec^=avc1]/{hd}[vcodec!^=av01]/" if h >= 1080 else ""


class LiveSession:
    # how many clips: (score a moment needs, seconds between automatic moments)
    FREQUENCY = {"fewer": (4.0, 120.0), "normal": (3.0, 45.0), "more": (2.4, 20.0), "lots": (1.9, 0.0)}
    ALIASES = {"low": "fewer", "high": "more"}          # names used before 3.0
    SENSITIVITY = {"low": 4.0, "normal": 3.0, "high": 2.4, "fewer": 4.0, "more": 2.4, "lots": 1.9}
    WAIT_POLL = float(os.environ.get("CLIPRADAR_WAIT_POLL", "30"))
    STALL = 45.0
    DUP_GAP = 20.0          # two automatic moments with peaks this close are the same moment
    FORMING_STALE = 120.0   # a moment spotted early this far behind what's read isn't forming any more (5.45.0)
    TAIL_S = 10.0           # an automatic moment runs this much past its reaction: what people clipped came later than that
    CHAT_QUIET = 120.0      # chat that went silent this long (after being busy) is treated as gone
    DELAY_EVERY = 120       # re-work-out the chat delay every this many recorded seconds
    LAT_STAGES = ("ingest", "detect", "context", "cut", "title", "render", "total")

    def __init__(self, sid: str, source: str, workroot: str, *, temp_root: str = "", length: float = 0, sensitivity: str = "normal",
                 chat_delay="auto", chat_weight: float = 60, max_height: int = 1080, cookies: str = "",
                 warmup: float = 90, buffer_minutes: float = 15, wait_for_live: bool = False,
                 events: bool = True, on_moment: Callable = None, log: Callable = None, min_quality: int = 0,
                 on_end: Callable = None, save_vod: bool = False, save_vod_note: str = "", prep_songs: bool = False,
                 replay: float = 0, replay_chat: Optional[list] = None, resume: Optional[dict] = None,
                 on_keep: Optional[Callable] = None):
        self.id = sid
        self.broadcast_id = ""
        self.resume_id = (resume or {}).get("broadcast_id", "")
        self.pause_for_restart = False
        self.restart_saved = False
        # 6.23.1: on_keep(self, over) writes down where the session is (live_glue.keep_place), every KEEP_EVERY seconds and
        # after each moment, so a crash or a forced close picks up from there. over: it ended, but its saved stream isn't
        # made yet; resumed, it only makes that
        self.on_keep = on_keep or (lambda *a, **k: None)
        self._kept_at, self._kept_n = 0.0, -1
        self.resume_over = str((resume or {}).get("over") or "")
        self._resume_seq = (resume or {}).get("seq")
        self._last_recorded_seq = self._resume_seq
        self.restart_ready = threading.Event()
        self.source = source.strip()
        import sources
        self.origin = sources.classify(self.source)
        self.channel = parse_channel(self.source)
        self.direct = bool(re.search(r"\.m3u8(\?|$)", self.source)) or os.path.isfile(self.source)
        # YouTube livestreams (a video link, youtube.com/live/…, or a channel's /live page) go through yt-dlp
        self.via_ytdlp = not self.channel and not self.direct and self.origin["platform"] == "youtube" \
            and self.origin["kind"] in ("video", "live", "vod")
        # 5.46.0: Replay: a video already on this PC, read as if it were live, this many times faster than real time
        self.replay = float(replay or 0) if os.path.isfile(self.source) else 0.0
        self._replay_chat = sorted(replay_chat or []) if self.replay else []
        if replay and not self.replay:
            raise ValueError("That video isn't on this PC. Pick a video file, or a past broadcast you've opened before.")
        if not self.channel and not self.direct and not self.via_ytdlp:
            raise ValueError("Enter a Twitch channel (twitch.tv/name) or a YouTube livestream link.")
        label = self.channel or (re.sub(r"[^\w-]", "", self.origin.get("id") or "")[:24] if self.via_ytdlp else "") or "stream"
        self.title = f"{label} (live)"
        stamp = engine.date_text() + time.strftime(" %H-%M")
        self.workroot = workroot
        self.dir = os.path.join(workroot, f"live_{label}_{stamp}")
        n = 2
        while not resume and os.path.exists(self.dir):           # two sessions in the same minute get their own folders
            self.dir = os.path.join(workroot, f"live_{label}_{stamp} ({n})")
            n += 1
        if resume:
            self.dir = resume["dir"]
        # the rolling recording buffer is temporary (Settings › Storage › Temporary files); moments stay in the project
        self.seg_dir = os.path.join(temp_root, os.path.basename(self.dir), "segments") if temp_root else os.path.join(self.dir, "segments")
        if resume:
            self.seg_dir = resume["seg_dir"]
        self.temp_buffer = bool(temp_root)
        self.moment_dir = os.path.join(self.dir, "moments")
        os.makedirs(self.seg_dir, exist_ok=True)
        # 6.55.0: what it passes on, for missed.live_reasons. Only made here: a recording that began without it has no reasons
        self.passed_file = os.path.join(self.dir, missed.PASSED_FILE)
        if not resume:
            os.makedirs(self.dir, exist_ok=True)        # with the buffer in Temporary files, nothing has made it yet
            open(self.passed_file, "w", encoding="utf-8").close()
        os.makedirs(self.moment_dir, exist_ok=True)
        # 6.1.0: the session's id, so the ledger knows its moments' keys (live_id|second) after a restart
        engine._save_meta(self.dir, title=self.title, source=self.source, live=True, streamer=self.channel or "",
                          live_id=sid)

        self.length = float(length or 0)          # 0 = choose each moment's length from the range
        self.length_range = (analysis.MIN_LEN, analysis.MAX_LEN)
        self.set_frequency(sensitivity)
        self.wait_for_live = bool(wait_for_live)
        self.waited = 0.0
        # chat reacts a few seconds after the picture; "auto" works it out from the stream as it goes
        self.delay_auto = chat_delay in (None, "", "auto")
        self.chat_delay = 6.0 if self.delay_auto else float(chat_delay)
        self.delay_sure = not self.delay_auto
        self._delay_at = 0
        self.min_quality = engine.score_floor(min_quality)
        self.chat_weight = float(chat_weight)
        self.max_height = int(max_height) or 100_000          # 0: Download quality › Best available
        self.cookies = cookies
        self.warmup = float(warmup)
        self.buffer_s = max(1.0, float(buffer_minutes)) * 60
        # the whole stream as one video when it's over: every piece kept, not just the buffer (_save_vod).
        # state: off | keeping | stopped (disk nearly full: kept up to "upto" seconds) | saving | saved | failed
        self.save_vod = bool(save_vod)
        # 6.63.0: until it's saved, the pieces are the only copy of the stream: a mark keeps Clear temporary files and the
        # automatic cleanup off them, after a failed save and a restart too
        if self.save_vod and self.temp_buffer and ((resume or {}).get("vod") or {}).get("state") != "saved" \
                and (not resume or os.listdir(self.seg_dir)):
            open(os.path.join(os.path.dirname(self.seg_dir), locations.UNSAVED), "w").close()
        self.vod = {"state": "keeping" if self.save_vod else "off", "upto": None, "path": "", "title": "",
                    "duration": 0.0, "note": "" if self.save_vod else save_vod_note}
        self._vod_upto: Optional[int] = None   # pieces kept for it once the disk got full (None: all of them)
        self._vod_bytes = 0
        self.on_moment = on_moment or (lambda *a, **k: None)
        self.on_end = on_end or (lambda *a, **k: None)     # once, when it's over (server: live_glue._session_ended)
        self._log = log or (lambda m: None)

        self._status_lock = threading.Lock()
        self._finished = False            # the recording thread is done (moments cut, buffer let go)
        self._end_told = False            # on_end has been called
        self.status = "starting"          # starting | waiting | recording | reconnecting | ended | stopped | error
                                          # (only _set_status changes it after this)
        self.error = ""
        self.trouble: dict = {}           # 6.28.0: what's wrong with the recording right now (recwatch.py): {"kind", "text"}
        self.started = _now()
        self.segments: list = []               # {path, start, dur, name}
        self.loud: list = []                   # dB per second
        self.fine: list = []                   # dB per 0.1 s
        self._pending_audio = np.zeros(0, dtype=np.float32)
        self.chat: list = []                   # (media seconds, text, user, kind), recent part
        self.chat_lock = threading.Lock()
        import chatsignal
        self.scorer = chatsignal.ChatScorer(analysis.chat_weight)
        self._raw: list = []                   # chat reaction per media second it arrived (weighed, not shifted)
        self._said_raw: list = []              # messages per media second (counted, not weighed), and those
        self._talk_raw: list = []              # that were plain talk, not reactions (detect.talk_mult)
        self.emote_set = None                  # the channel's 7TV/BTTV/FFZ emotes, once loaded (server.load_emotes)
        self._emote_raw: list = []             # chatters reacting with an emote, per media second (like VODs)
        self._emote_last: dict = {}            # user -> media time their emote last counted (once per 8 s)
        self._last_chat: Optional[float] = None   # wall clock of the last chat message
        self._busy_chat = False                # chat has been active this session
        self._chat_first: Optional[float] = None   # wall clock of the first chat message, and how many came (quiet_after)
        self._chat_count = 0
        self._arrive: list = []                # (media end, wall clock, seconds spent measuring) per piece
        self._air: list = []                   # 5.39.0: (media end, wall clock it went out on Twitch) per segment
        self._cand: dict = {}                  # peak -> timings while a moment forms
        self.forming: dict = {}                # peak -> what the UI shows while a moment forms
        self.lat: dict = {k: [] for k in self.LAT_STAGES}   # recent latencies per stage (seconds)
        self.last_lat: dict = {}
        self.skipped = {"repeat": 0, "confidence": 0, "learned": 0, "crowd": 0}
        self.taken: list = []                  # (start, end) already clipped
        self.auto_peaks: list = []             # peaks of automatic moments (for spacing)
        self.clip_scores: list = []            # each moment's score so far, to grade new ones against (grade)
        self._graded_an = None                 # the stream so far, as last scored
        self.pending: list = []                # peaks waiting for their reaction to finish
        self.passed: list = []                 # (peak, reason) already reported as passed on (see _pass)
        self.low: dict = {}                    # 5.45.0: peak -> score, for moments passed on for a score under the lowest
        self._back: list = []                  # 5.45.0: those to look at again, now the lowest score is lower
        self.manual: list = []                 # requested "clip that" ranges
        self.moments: list = []                # project ids, filled in by the server
        self.score = np.zeros(0, dtype=np.float32)
        self.stop_flag = threading.Event()
        self._proc: Optional[subprocess.Popen] = None
        self._run = 0
        self._seg_number = (resume or {}).get("seg_number", 0)
        self._moment_n = 0
        if resume:
            self.started = resume["started"]
            self.segments = resume["segments"]
            self.fine = resume["fine"]
            self.loud = resume["loud"]
            self._run = resume["run"]
            self._moment_n = resume["moment_n"]
        self.log_lines: list = []
        self.irc_ok = False
        self.mode = ""                         # "hls" (Clip Radar reads the playlist) or "ffmpeg"
        self.in_ad = False
        self.ads_skipped = 0.0                 # seconds of ads left out of the recording
        self.ad_breaks = 0
        self.signed_in = False
        self._media = sum(g["dur"] for g in self.segments)                      # media seconds written (including the piece being written)
        self._anchor: Optional[tuple] = None   # (wall clock, media seconds) when media last arrived
        self._slack = 3.0
        self._scan_from = 0
        self.adjust = None                     # learned from your keeps and skips (set by the server)
        self.events = None
        if events:
            try:
                import audio_events
                if audio_events.available():
                    # 6.64.0: from where the recording got to: after a restart its laughter was put at the start of the stream
                    self.events = audio_events.Scanner(len(self.fine) / analysis.FINE_HZ)
            except Exception:
                self.events = None
        # Recognise songs while recording (5.8, livesongs.py): only for a stream that's saved whole, and with the
        # sound model, which is what hears the music
        self.prep_songs = bool(prep_songs)
        self.songs_merge = None           # the songs still being recognised once the stream is saved (Export when saved)
        self.songs = None
        if self.prep_songs and self.save_vod and self.events is not None:
            try:
                import livesongs
                if livesongs.available():
                    self.songs = livesongs.LiveSongs(lambda: self.segments, locations.temp_dir("songs"), log=self.log)
            except Exception:
                self.songs = None

    # ------------------------------------------------------------------ utils
    def set_frequency(self, level: str):
        level = self.ALIASES.get(level, level)
        if level not in self.FREQUENCY:
            level = "normal"
        self.frequency = level
        self.sensitivity = level
        self.threshold, self.min_gap = self.FREQUENCY[level]

    def log(self, msg: str):
        line = f"{time.strftime('%H:%M:%S')}  {msg}"
        self.log_lines = (self.log_lines + [line])[-200:]
        import diagnostics
        diagnostics.event("live_log", live_id=self.id, message=str(msg)[:3000])
        self._log(msg)

    @property
    def recorded(self) -> float:
        fin = getattr(self, "_final", None)
        return fin["recorded"] if fin else float(len(self.loud))

    def live_edge(self) -> float:
        """Media time of 'now' (what viewers are seeing right now). Ads are left out of the media
        timeline, so this pauses during an ad break."""
        if self._anchor is None:
            return 0.0
        wall, media = self._anchor
        if self.in_ad:
            return media
        return media + min(max(0.0, _now() - wall) * (self.replay or 1.0), self._slack)    # Replay: read faster

    def _note_media(self, seconds: float):
        self._media += seconds
        self._anchor = (_now(), self._media)

    def public(self) -> dict:
        fin = getattr(self, "_final", None)
        n = len(self.score)
        pts = 900
        if fin is not None:
            curve = fin["curve"]
        elif n > pts:
            edges = np.linspace(0, n, pts + 1).astype(int)
            curve = [round(float(self.score[a:b].max()), 2) for a, b in zip(edges[:-1], edges[1:])]
        else:
            curve = [round(float(x), 2) for x in self.score]
        edge = self.live_edge()
        with self.chat_lock:
            recent = sum(1 for m in self.chat[-3000:] if m[0] >= edge - 60 and not m[3])
            total_chat = self.scorer.stats["messages"]
        return {
            "id": self.id, "channel": self.channel, "title": self.title, "source": self.source,
            "status": self.status, "error": self.error, "trouble": dict(self.trouble), "recorded": self.recorded,
            "edge": edge, "started": self.started, "curve": curve,
            "chat_per_min": recent, "chat_total": fin["chat_total"] if fin else total_chat, "chat_connected": self.irc_ok,
            "chatters": fin["chatters"] if fin else self.scorer.chatters,
            "chat_ignored": fin["ignored"] if fin else self.scorer.summary()["ignored"],
            "moments": list(self.moments), "length": self.length, "sensitivity": self.sensitivity,
            "frequency": self.frequency, "wait_for_live": self.wait_for_live,
            "pending_manual": len(self.manual), "log": self.log_lines[-12:], "dir": self.dir, "seg_dir": self.seg_dir,
            "warming_up": self.recorded < self.warmup, "in_ad": self.in_ad,
            "ads_skipped": round(self.ads_skipped, 1), "ad_breaks": self.ad_breaks, "mode": self.mode,
            "signed_in": self.signed_in, "laughter": fin["laughter"] if fin else self.events is not None,
            "chat_state": self.chat_state(), "chat_delay": self.chat_delay, "delay_sure": self.delay_sure,
            "delay_auto": self.delay_auto, "min_quality": self.min_quality,
            "forming": [dict(f, ready_at=self.ready_at(f["at"])) for f in sorted(self.forming.values(), key=lambda f: f["at"])],
            "behind": self.behind_live(), "now": round(_now(), 2),
            "latency": self.latency_summary(), "latency_last": dict(self.last_lat), "skipped": dict(self.skipped),
            "save_vod": self.save_vod, "vod": dict(self.vod),
            "songs": self._songs_state(),
        }

    def _songs_state(self) -> dict:
        """Recognise songs while recording, for the session page: on, and how many songs are known so far."""
        if self.songs is None:
            return {"on": False, "named": 0, "pending": 0}
        res = self.songs.results()
        return {"on": True, "named": sum(1 for r in res if r.get("song")), "pending": self.songs.pending()}

    # ------------------------------------------------------------------ 5.39.0: Moments' delay counters
    READY_STAGES = ("ingest", "detect", "context", "cut", "title")

    def ready_at(self, at: float) -> Optional[float]:
        """Wall clock a forming moment's clip should show in Moments: when it happened on stream plus how long the
        last moments took to get from there to the list. None until a moment has been made, so there's something
        to go by."""
        lat = self.latency_summary()
        if lat.get("context") is None:
            return None
        took = sum(lat[k] for k in self.READY_STAGES if lat.get(k) is not None)
        cand = self._cand.get(int(at)) or self._cand.get(at) or {}
        aired = cand.get("aired")
        if aired is None:
            arr = self._arrival(at + 1)
            aired = arr[0] - (arr[1] - at) - arr[2] if arr else _now()
        return round(aired + took, 2)

    def behind_live(self) -> Optional[float]:
        """Seconds between something happening on the stream and Clip Radar looking at it: from Twitch's own clock on
        each segment when it has one (that includes Twitch's delay), else how much recorded stream isn't read yet.
        None before anything is read, and during an ad break (the stream is paused for us)."""
        if not self._arrive or self.in_ad or self.status != "recording":
            return None
        end = self._arrive[-1][0]
        if self._air:
            import bisect
            i = bisect.bisect_left([a[0] for a in self._air], end - 0.05)
            if i < len(self._air):
                m, clock = self._air[i]
                return round(max(0.0, _now() - (clock - (m - end))), 1)
        return round(max(0.0, self.live_edge() - end), 1)

    # ------------------------------------------------------------------ latency and chat health
    def note_latency(self, stage: str, seconds: Optional[float]):
        if seconds is None or stage not in self.lat or not (0 <= seconds < 36000):
            return
        self.lat[stage] = (self.lat[stage] + [round(float(seconds), 2)])[-30:]

    def latency_summary(self) -> dict:
        """Typical (median) seconds each stage takes, over the last moments."""
        return {k: round(float(np.median(v)), 1) for k, v in self.lat.items() if v}

    def _arrival(self, t: float) -> Optional[tuple]:
        """(wall clock it was recorded, media end of its piece, seconds measuring) for media time t."""
        import bisect
        arr = self._arrive
        i = bisect.bisect_left([a[0] for a in arr], t)
        return (arr[i][1], arr[i][0], arr[i][2]) if i < len(arr) else None

    def chat_state(self) -> str:
        """none (no chat for this stream), offline (can't connect), quiet (went silent after being
        busy: probably delayed or dropped) or ok."""
        if self.replay:
            return "ok" if self._replay_chat else "none"      # its saved chat, read along with the video
        if not self.channel and not self.via_ytdlp:
            return "none"
        if not self.irc_ok:
            return "offline"
        if self._busy_chat and self._last_chat is not None and _now() - self._last_chat > self.quiet_after():
            return "quiet"
        return "ok"

    QUIET_GAPS = 6          # silent for this many of chat's usual gaps between messages: it went quiet

    def quiet_after(self) -> float:
        """Seconds of silence after which chat counts as gone (dropped or far behind). 5.29: a small stream's chat
        is a message every minute or so, and two quiet minutes is just chat being chat: its usual gap times
        QUIET_GAPS, never under CHAT_QUIET. Before, a small chat kept being dropped and coming back, and every
        moment's score changed with it."""
        first, count = self._chat_first, self._chat_count
        if first is None or count < 2 or self._last_chat is None:
            return self.CHAT_QUIET
        gap = (self._last_chat - first) / (count - 1)
        return max(self.CHAT_QUIET, self.QUIET_GAPS * gap)

    def chat_usable(self) -> bool:
        return self.chat_state() == "ok"

    # ------------------------------------------------------------------ control
    ENDED = ("ended", "stopped", "error")

    def _set_status(self, s: str):
        """Every change of status goes through here, so the end is told once (_tell_end)."""
        if self.status != s:
            import diagnostics
            diagnostics.event("live_status", live_id=self.id, previous=self.status, status=s,
                              media_seconds=round(self.recorded, 2))
        self.status = s
        self._tell_end()

    def _tell_end(self):
        """Call on_end once: the status is ended, stopped or error and the recording thread has finished, so the
        last moments are cut and nothing records any more (Keep watching starts the next session from it)."""
        with self._status_lock:
            if self._end_told or not self._finished or self.status not in self.ENDED:
                return
            self._end_told = True
        try:
            self.on_end(self)
        except Exception:
            import errorlog
            errorlog.exc("live:end", channel=self.channel or self.source)

    def start(self):
        threading.Thread(target=self._record_loop, daemon=True, name=f"live-rec-{self.id}").start()
        if self.replay:
            if self._replay_chat:
                threading.Thread(target=self._replay_chat_loop, daemon=True, name=f"live-rechat-{self.id}").start()
        elif self.channel:
            threading.Thread(target=self._chat_loop, daemon=True, name=f"live-chat-{self.id}").start()
        elif self.via_ytdlp:
            threading.Thread(target=self._yt_chat_loop, daemon=True, name=f"live-ytchat-{self.id}").start()

    def stop(self):
        self.stop_flag.set()
        yp = getattr(self, "_yt_proc", None)
        if yp and yp.poll() is None:
            try:
                yp.kill()
            except Exception:
                pass
        p = self._proc
        if p and p.poll() is None:
            try:
                # ask ffmpeg to finish the current segment cleanly
                p.stdin.write(b"q")
                p.stdin.flush()
            except Exception:
                pass
            try:
                p.wait(timeout=8)
            except Exception:
                p.kill()

    def clip_now(self, seconds: float = 30.0) -> float:
        end = self.live_edge() if self._anchor else self.recorded
        self.manual.append((max(0.0, end - seconds), end))
        self.log(f"Clip requested: last {int(seconds)}s")
        return end

    # ------------------------------------------------------------------ recording
    def _resolve_ytdlp(self) -> str:
        """A YouTube livestream's playlist address (it expires after some hours; reconnecting asks again)."""
        import sources
        test = os.environ.get("CLIPRADAR_TEST_YT_HLS") if os.environ.get("CLIPRADAR_TEST") else ""
        if test:
            info = {"live_status": "is_live", "url": test, "title": "Test livestream", "uploader": "testchannel"}
        else:
            h = self.max_height                     # H.264 first: the preview plays it everywhere (4.18.1)
            fmt = engine.wide_first(f"{_hd_first(h, '[protocol^=m3u8]')}"
                                    f"best{{w}}[height<={h}][vcodec^=avc1][protocol^=m3u8]/best{{w}}[height<={h}][protocol^=m3u8]/"
                                    f"best{{w}}[height<={h}][vcodec^=avc1]/best{{w}}[height<={h}]/best{{w}}")
            exe = engine.which("yt-dlp")
            info, err = None, ""
            if exe:
                cmd = [exe, "-J", "-f", fmt, "--no-warnings", "--ignore-config", "--no-playlist"]
                if self.cookies:
                    cmd += ["--cookies-from-browser", self.cookies]
                p = subprocess.run(cmd + [self.source], capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL,
                                   encoding="utf-8", errors="replace", creationflags=engine.CREATE_NO_WINDOW)
                if p.returncode == 0 and p.stdout.strip().startswith("{"):
                    try:
                        info = json.loads(p.stdout)
                    except ValueError:
                        info = None
                err = (p.stderr or p.stdout or "").strip()
            else:
                try:
                    import yt_dlp
                    with yt_dlp.YoutubeDL({"format": fmt, "quiet": True, "no_warnings": True, "noplaylist": True}) as y:
                        info = y.extract_info(self.source, download=False)
                except Exception as e:
                    err = str(e)
            if info is None:
                msg = sources.explain(err, "youtube")
                if re.search(r"hasn't started|not live|offline|premieres", msg + err, re.I):
                    raise NotLive("That livestream hasn't started yet.")
                if re.search(r"isn't available|private|removed", msg, re.I):
                    raise NotLive(msg, kind="missing")
                raise RuntimeError(msg)
        ls = info.get("live_status") or ("is_live" if info.get("is_live") else "")
        if ls == "is_upcoming":
            raise NotLive("That livestream hasn't started yet.")
        if ls != "is_live":
            raise NotLive("That video isn't live (it's an ordinary video or the stream has ended). Open it from Past broadcast instead.",
                          kind="ended" if ls in ("was_live", "post_live") else "missing")
        if info.get("uploader") and self.title.endswith("(live)") and not self.segments:
            self.title = f"{info['uploader']} (live)"
            engine._save_meta(self.dir, title=self.title, source=self.source, live=True, streamer=str(info.get("uploader_id") or "").lower(),
                              platform="youtube", kind="live", label="YouTube livestream", uploader=info.get("uploader", ""))
        self.broadcast_id = str(info.get("id") or "")
        url = info.get("url") or next((f.get("url") for f in reversed(info.get("requested_formats") or info.get("formats") or [])
                                       if f.get("url") and "m3u8" in str(f.get("protocol", ""))), "")
        if not url:
            raise RuntimeError("couldn't get the livestream's address")
        return url

    def _resolve(self) -> str:
        if self.via_ytdlp:
            return self._resolve_ytdlp()
        if self.direct:
            if self.source.startswith("http"):
                try:
                    with urllib.request.urlopen(urllib.request.Request(self.source, headers={"User-Agent": UA}),
                                                timeout=15) as r:
                        if b"#EXT-X-ENDLIST" in r.read():
                            raise NotLive("The stream has ended.")
                except NotLive:
                    raise
                except urllib.error.HTTPError as e:
                    if e.code == 404:
                        raise NotLive("The stream isn't live yet.")
                    raise RuntimeError(f"couldn't load the playlist ({e})")
                except Exception as e:
                    raise RuntimeError(f"couldn't load the playlist ({e})")
            if os.path.isfile(self.source) and self.source.lower().endswith(".m3u8"):     # not a whole video file
                with open(self.source, encoding="utf-8", errors="replace") as f:
                    if "#EXT-X-ENDLIST" in f.read():
                        raise NotLive("The stream has ended.")
            return self.source
        import twitchauth
        url = f"https://www.twitch.tv/{self.channel}"
        # H.264 first: Twitch's enhanced broadcasts also offer HEVC and AV1, which the app window can't
        # always play in the preview (renders are fine either way)
        h = self.max_height
        fmt = engine.wide_first(f"{_hd_first(h)}best{{w}}[height<={h}][vcodec^=avc1]/best{{w}}[height<={h}]/best{{w}}")
        exe = engine.which("yt-dlp")
        err = ""
        with twitchauth.cookie_file() as cookie:
            self.signed_in = bool(cookie)
            if exe:
                cmd = [exe, "-J", "-f", fmt, "--no-warnings", "--ignore-config", url]
                if cookie:
                    cmd[1:1] = ["--cookies", cookie]
                elif self.cookies:
                    cmd[1:1] = ["--cookies-from-browser", self.cookies]
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                                   encoding="utf-8", errors="replace", creationflags=engine.CREATE_NO_WINDOW)
                if p.returncode == 0:
                    info = json.loads(p.stdout)
                    if info.get("url"):
                        stream_id = str(info.get("id") or "")
                        self.broadcast_id = stream_id if stream_id.isdecimal() else ""
                        return info["url"]
                err = (p.stderr or p.stdout).strip()
            else:
                try:
                    import yt_dlp
                    opts = {"format": fmt, "quiet": True, "no_warnings": True}
                    if cookie:
                        opts["cookiefile"] = cookie
                    elif self.cookies:
                        opts["cookiesfrombrowser"] = (self.cookies,)
                    with yt_dlp.YoutubeDL(opts) as y:
                        info = y.extract_info(url, download=False)
                    if info.get("url"):
                        stream_id = str(info.get("id") or "")
                        self.broadcast_id = stream_id if stream_id.isdecimal() else ""
                        return info["url"]
                except Exception as e:
                    err = str(e)
        if re.search(r"not currently live|is offline|offline", err, re.I):
            raise NotLive(f"{self.channel} isn't live right now.")
        if re.search(r"does not exist|404", err, re.I):
            raise NotLive(f"Couldn't find a Twitch channel called {self.channel}.", kind="missing")
        raise RuntimeError(engine._clean_ytdlp_error(err) if err else "couldn't get the stream address")

    KEEP_EVERY = 60.0

    @property
    def recording_of(self) -> str:
        """The broadcast its recorded pieces are from: until a resumed one has reached the stream again, the one before."""
        return self.resume_id or self.broadcast_id

    def _keep_place(self, over: str = ""):
        if self.replay or not self.segments or not self.recording_of:
            return
        if not over and self._kept_n == self._moment_n and time.monotonic() - self._kept_at < self.KEEP_EVERY:
            return
        self._kept_at, self._kept_n = time.monotonic(), self._moment_n
        try:
            self.on_keep(self, over)
        except Exception:       # noqa: BLE001  a full disk: never stops the recording
            import errorlog
            errorlog.exc("live:keep", channel=self.channel or self.source)

    def _safe_detect(self, final: bool = False):
        """Finding moments must never stop the recording: log what went wrong and carry on."""
        try:
            self._detect(final)
            self._songs_tick(final)
            if not final:
                self._cleanup()
        except Exception as e:
            import errorlog
            errorlog.exc("live:detect", channel=self.channel or self.source)
            self.log(f"Moment detection hit a problem ({str(e)[:120]}); still recording")
        if not final:
            self._keep_place()

    @staticmethod
    def _keep_pc_awake(on: bool):
        """Keep Windows from idling to sleep on the recorder's thread."""
        if os.name != "nt":
            return
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (1 if on else 0))
        except (AttributeError, OSError):
            pass

    def _record_loop(self):
        try:
            self._record_loop_inner()
        except Exception as e:
            import errorlog
            errorlog.exc("live:record", channel=self.channel or self.source)
            self.error = f"Recording stopped unexpectedly: {str(e)[:200]}"
            self._set_status("error")
            self.log(self.error)
            if not self.pause_for_restart and self.vod["state"] in ("keeping", "stopped"):
                self._finish_recording()          # what was recorded is still saved as a video
        finally:
            self._finished = True
            self._tell_end()
            self._keep_pc_awake(False)
            self.restart_ready.set()

    def _record_loop_inner(self):
        backoff = 3
        use_ffmpeg = False
        awake = False
        if self.resume_over:
            self.log("This stream was over when Clip Radar closed. Saving what was recorded.")
            self._set_status(self.resume_over)
        while not self.stop_flag.is_set() and not self.resume_over:
            try:
                hls = self._resolve()
            except NotLive as e:
                if self.segments:
                    self._set_status("ended")
                    self.log(f"Stream ended. {e}")
                elif self.wait_for_live and e.kind == "offline":
                    # a target or Keep watching: sit and wait for the stream to start
                    if self.status != "waiting":
                        self.log(f"{self.channel or 'The stream'} isn't live yet. Checking every {int(self.WAIT_POLL)}s.")
                    self._set_status("waiting")
                    t = _now()
                    if self.stop_flag.wait(self.WAIT_POLL):
                        break
                    self.waited += _now() - t
                    continue
                else:
                    self._set_status("error")
                    self.error = str(e)
                    if e.kind == "offline":
                        # 5.18.0: Live stream no longer waits for a channel to go live; that's what Targets is for
                        self.error += " To clip them as soon as they go live, add them under Home › Targets."
                    self.log(self.error)
                    import errorlog
                    errorlog.record("live:not-live", str(e), channel=self.channel or self.source)
                break
            except Exception as e:
                self._set_status("reconnecting" if self.segments else "starting")
                self.log(f"Couldn't reach the stream ({str(e)[:120]}), retrying in {backoff}s")
                import errorlog
                errorlog.record("live:reconnect", f"Couldn't reach the stream, retrying in {backoff}s: {e}",
                                channel=self.channel or self.source)
                if self.stop_flag.wait(backoff):
                    break
                backoff = min(60, backoff * 2)
                if not self.segments and _now() - self.started - self.waited > 180:
                    self._set_status("error")
                    self.error = f"Couldn't start recording: {str(e)[:200]}"
                    import errorlog
                    errorlog.record("live:start", self.error, exc=e, channel=self.channel or self.source)
                    break
                continue
            if self.resume_id and self.broadcast_id != self.resume_id:
                self.log("The broadcast changed while Clip Radar was closed. Saving the previous recording.")
                self._set_status("ended")
                break
            if self.stop_flag.is_set():
                break
            self.resume_id = ""
            if not awake and not self.replay:
                self._keep_pc_awake(True)
                awake = True
            backoff = 3
            self._run += 1
            how = "fallback" if use_ffmpeg or not hls.startswith("http") else self._run_hls(hls)
            if how == "fallback":
                use_ffmpeg = True
                self._run_ffmpeg(hls)
            if self.stop_flag.is_set():
                break
            if self.replay:                       # read to its end: nothing to reconnect to
                self._set_status("ended")
                self.log("Replay finished: the whole video was read.")
                break
            if how == "ended":
                self._set_status("ended")
                self.log("Stream ended.")
                break
            self._set_status("reconnecting")
            self.log("Lost the stream, reconnecting...")
            self.stop_flag.wait(2)
        if self.status not in ("ended", "error"):
            self._set_status("stopped")
        if self.save_vod and not self.pause_for_restart and not self.resume_over:
            self._keep_place(over="stopped" if self.status == "stopped" else "ended")
        self.in_ad = False
        self._ingest_new(final=True)  # pick up the final segment (ffmpeg mode)
        self._safe_detect(final=True)
        if not (self.pause_for_restart and self.recording_of):
            self._finish_recording()
        if not self.pause_for_restart:
            self.release_memory()
        self.log("Recording stopped.")

    def release_memory(self):
        """The stream is over and every moment is cut: let go of what was only needed to find more (4.36). An
        ended session stays listed (and 'keep watching' starts a new one for each stream), and each kept its whole
        chat, its loudness ten times a second and every chatter it had seen, for as long as Clip Radar ran.
        What the session page shows is kept: the curve, the chat totals. The analysis stays for grading."""
        self._final = {"curve": self.public()["curve"], "recorded": float(len(self.loud)),
                       "chat_total": self.scorer.stats["messages"],
                       "chatters": self.scorer.chatters, "ignored": self.scorer.summary()["ignored"],
                       "laughter": self.events is not None}
        with self.chat_lock:
            self.chat = []
            self._raw, self._said_raw, self._talk_raw, self._emote_raw = [], [], [], []
            self._emote_last = {}
        self.fine = []
        self.loud = []
        self._pending_audio = np.zeros(0, dtype=np.float32)
        self.events = None
        import chatsignal
        self.scorer = chatsignal.ChatScorer(self.scorer.hype)
        self._cand.clear()

    # ---- Clip Radar's own HLS reader (skips ads)
    def _get(self, url: str, timeout: float = 15) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    HLS_AHEAD = 60                # segments (about 2 minutes) downloaded and not yet written, at most

    def _fetch_hls(self, url: str, last_seq: Optional[int], put: Callable, over: Callable):
        """Reads the playlist and downloads its segments, in order, for _run_hls. On a thread of its own (6.40.1): a
        playlist lists only about the last 30 s, and while moments were cut on the same thread, a slow PC could miss some.
        put(item) hands one over and is False once nobody wants more; over() says the same between reads."""
        import diagnostics
        resumed = last_seq is not None
        last_new = _now()
        errors = 0
        while not over():
            try:
                text = self._get(url).decode("utf-8", "replace")
                errors = 0
            except Exception as e:      # noqa: BLE001
                errors += 1
                if errors > 6 or (isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410)):
                    return put(("over", "lost", ""))
                self.stop_flag.wait(1.5)
                continue
            if "#EXTM3U" not in text[:200]:
                return put(("over", "fallback", ""))
            pl = parse_playlist(text, url)
            if pl["variants"] and not pl["segments"]:
                url = pick_variant(pl["variants"], self.max_height)
                continue
            if pl["unsupported"]:
                return put(("over", "fallback", f"This stream is {pl['unsupported']}; recording it with ffmpeg instead."))
            new = [s for s in pl["segments"] if last_seq is None or s["seq"] > last_seq]
            if last_seq is None and len(new) > 3:
                new = new[-3:]                       # start close to live, like a player does
            if new and last_seq is not None and new[0]["seq"] > last_seq + 1:
                missing = new[0]["seq"] - last_seq - 1
                diagnostics.event("live_sequence_gap", level="warning", live_id=self.id, previous_sequence=last_seq,
                                  next_sequence=new[0]["seq"], missing_segments=missing, resumed=resumed)
                if not put(("gap", missing * new[0]["dur"], resumed)):
                    return None
            if new:
                resumed = False
            for s in new:
                last_seq = s["seq"]
                data = None
                if not s["ad"]:
                    try:
                        data = self._get(s["uri"], timeout=20)
                    except Exception:       # noqa: BLE001
                        try:
                            data = self._get(s["uri"], timeout=20)
                        except Exception as e:      # noqa: BLE001
                            diagnostics.event("live_segment_failed", level="warning", live_id=self.id, sequence=s["seq"],
                                              seconds=s["dur"], error=str(e)[:1000])
                if not put(("segment", s, data)):
                    return None
                last_new = _now()
            if pl["end"]:
                return put(("over", "ended", ""))
            if _now() - last_new > self.STALL:
                return put(("over", "lost", f"No new video for {int(self.STALL)}s, reconnecting"))
            self.stop_flag.wait(max(0.5, min(2.0, pl["target"] / 2)))
        return None

    def _run_hls(self, url: str) -> str:
        """Record until the stream is lost ("lost"), ends ("ended") or can't be read ("fallback")."""
        self.mode = "hls"
        self._slack = 3.0
        piece = None                  # {"f", "path", "dur"}
        last_seq, self._resume_seq = self._resume_seq, None
        ad_run = 0.0
        self.log("Recording" if self._run == 1 else "Reconnected")
        ready: queue.Queue = queue.Queue(maxsize=self.HLS_AHEAD)
        left = threading.Event()              # this has returned: the download thread stops too

        def over() -> bool:
            return left.is_set() or self.stop_flag.is_set()

        def put(item) -> bool:
            while not over():
                try:
                    ready.put(item, timeout=0.5)
                    return True
                except queue.Full:
                    continue
            return False

        def fetch():
            try:
                self._fetch_hls(url, last_seq, put, over)
            except Exception as e:      # noqa: BLE001  told on the recorder's thread, like any other problem there
                put(("failed", e))

        def close_piece():
            nonlocal piece
            if piece is None:
                return
            piece["f"].close()
            if piece["dur"] > 0.05:
                self._add_segment(piece["path"], piece["dur"])
                self._set_status("recording")
                self._safe_detect()
            else:
                try:
                    os.remove(piece["path"])
                except OSError:
                    pass
            piece = None

        threading.Thread(target=fetch, daemon=True, name=f"live-get-{self.id}").start()
        try:
            while True:
                stopping = self.stop_flag.is_set()
                if stopping and self.pause_for_restart:
                    return "stopped"                 # what's not written yet is downloaded again after the restart
                try:
                    # stopped by you: what's already downloaded is still written
                    item = ready.get_nowait() if stopping else ready.get(timeout=0.5)
                except queue.Empty:
                    if stopping:
                        return "stopped"
                    continue
                if item[0] == "failed":
                    raise item[1]
                if item[0] == "over":
                    if item[2]:
                        self.log(item[2])
                    return item[1]
                if item[0] == "gap":
                    close_piece()                    # we missed some: don't glue across the gap
                    self.log(f"Missed about {engine.fmt_ts(item[1])} of the stream "
                             + ("while Clip Radar was closed" if item[2] else "(the PC or the connection was too slow)"))
                    continue
                _, s, data = item
                if s["ad"]:
                    if not self.in_ad:
                        self.in_ad = True
                        self.ad_breaks += 1
                        close_piece()
                        ad_run = 0.0
                        self.log("Ad break in the stream: leaving it out of the recording")
                    ad_run += s["dur"]
                    self.ads_skipped += s["dur"]
                    continue
                if self.in_ad:
                    self.in_ad = False
                    self.log(f"Ad break over ({ad_run:.0f}s left out)")
                    self._anchor = (_now(), self._media)
                if s["disc"]:
                    close_piece()
                if data is None:
                    close_piece()                    # a hole: start a fresh piece after it
                    continue
                if piece is None:
                    name = f"seg_{self._seg_number:06d}.ts"
                    self._seg_number += 1
                    path = os.path.join(self.seg_dir, name)
                    piece = {"f": open(path, "wb"), "path": path, "dur": 0.0}
                piece["f"].write(data)
                self._last_recorded_seq = s["seq"]
                piece["dur"] += s["dur"]
                self._note_media(s["dur"])
                if s.get("clock") is not None:
                    self._air = (self._air + [(self._media, s["clock"] + s["dur"])])[-4000:]
                if self.status != "recording":
                    self._set_status("recording")
                if piece["dur"] >= self.piece_seconds() - 0.05:
                    close_piece()
        finally:
            left.set()
            close_piece()

    def piece_seconds(self) -> float:
        """How long a recorded piece gets before it's closed and looked at: shorter while a moment is happening, so it
        is cut sooner (FAST_SEG_SECONDS), SEG_SECONDS the rest of the time."""
        return float(FAST_SEG_SECONDS) if (self.pending or self.forming or self.manual) else float(SEG_SECONDS)

    def _add_segment(self, path: str, dur: float):
        start = self.segments[-1]["start"] + self.segments[-1]["dur"] if self.segments else 0.0
        if not self.segments and not self.replay:
            # 6.1.0 (audit item 8): when recording time 0 was, as a Unix time: the piece just arrived whole, so it began
            # dur seconds ago. A live moment at recording second t happened at started_at + t, which lines it up with
            # the same moment in the broadcast's VOD (ledger._link_live)
            try:
                engine._save_meta(self.dir, started_at=round(time.time() - dur, 1))
            except Exception:       # noqa: BLE001  never stops the recording
                pass
        self.segments.append({"path": path, "start": start, "dur": dur, "name": os.path.basename(path)})
        if self._kept(len(self.segments) - 1):
            try:
                self._vod_bytes += os.path.getsize(path)
            except OSError:
                pass
        t0 = _now()
        self._measure(path, dur)
        self._arrive = (self._arrive + [(start + dur, _now(), _now() - t0)])[-4000:]

    # ---- ffmpeg recorder (for playlists Clip Radar doesn't read itself)
    def _run_ffmpeg(self, hls: str) -> bool:
        self.mode = "ffmpeg"
        self._slack = SEG_SECONDS + 5.0
        cmd = [engine.ffmpeg(), "-hide_banner", "-loglevel", "error"]
        if hls.startswith("http"):
            cmd += ["-rw_timeout", "20000000", "-reconnect", "1", "-reconnect_streamed", "1",
                    "-reconnect_delay_max", "5"]
        if self.replay:
            cmd += ["-readrate", f"{self.replay:g}"]      # as fast as a live stream would arrive, times the speed
        cmd += ["-i", hls, "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
                "-f", "segment", "-segment_time", str(SEG_SECONDS), "-reset_timestamps", "1",
                "-segment_start_number", str(self._seg_number),
                os.path.join(self.seg_dir, "seg_%06d.ts")]
        self.log("Recording" if self._run == 1 else "Reconnected")
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             creationflags=engine.CREATE_NO_WINDOW)
        procjob.adopt(p)      # ends with Clip Radar, even if it crashes (Windows)
        self._proc = p
        if self._anchor is None:
            self._anchor = (_now(), self._media)
        err_tail: list = []

        def read_err():
            for line in iter(p.stderr.readline, b""):
                err_tail.append(line.decode("utf-8", "replace").strip())
                del err_tail[:-6]
        threading.Thread(target=read_err, daemon=True).start()

        last_growth, last_size = time.time(), -1
        while p.poll() is None and not self.stop_flag.is_set():
            got = self._ingest_new()
            if got:
                self._set_status("recording")
                self._safe_detect()
            # watchdog: if no new video arrives for a while, the connection is stuck; reconnect
            size = self._newest_size()
            if size != last_size:
                last_size, last_growth = size, time.time()
            elif time.time() - last_growth > self.STALL:
                self.log(f"No new video for {int(self.STALL)}s, reconnecting")
                p.kill()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
                break
            time.sleep(0.5)
        if p.poll() is None and self.stop_flag.is_set():     # 6.64.0: a killed one that hadn't gone yet stopped the recording for good
            self.stop()
        self._ingest_new(final=True)
        if err_tail and not self.stop_flag.is_set():
            self.log("ffmpeg: " + " / ".join(err_tail[-2:])[:200])
        return False

    def _ingest_new(self, final: bool = False) -> int:
        """ffmpeg mode: pick up segments ffmpeg has finished. A segment is finished once the next one
        exists (or ffmpeg has exited). This doesn't depend on ffmpeg's list file, whose flushing differs
        between ffmpeg builds and platforms."""
        if self.mode != "ffmpeg":
            return 0
        try:
            names = [f for f in os.listdir(self.seg_dir) if re.fullmatch(r"seg_\d{6}\.ts", f)]
        except OSError:
            return 0
        nums = sorted(int(f[4:10]) for f in names if int(f[4:10]) >= self._seg_number)
        proc_done = self._proc is None or self._proc.poll() is not None
        if not (final or proc_done) and nums:
            nums = nums[:-1]                  # the newest one is still being written
        added = 0
        for num in nums:
            name = f"seg_{num:06d}.ts"
            seg_path = os.path.join(self.seg_dir, name)
            dur = self._duration(seg_path)
            if dur <= 0.05:
                self._seg_number = num + 1   # empty/broken segment: skip it
                continue
            self._seg_number = num + 1
            self._add_segment(seg_path, dur)
            self._media = self.segments[-1]["start"] + dur
            self._anchor = (_now(), self._media)
            added += 1
        return added

    def _newest_size(self) -> int:
        try:
            files = [f for f in os.listdir(self.seg_dir) if f.endswith(".ts")]
            if not files:
                return 0
            newest = max(files)
            return len(files) * 10**12 + os.path.getsize(os.path.join(self.seg_dir, newest))
        except OSError:
            return 0

    def _duration(self, path: str) -> float:
        try:
            p = subprocess.run([engine.ffprobe(), "-v", "error", "-show_entries", "format=duration",
                                "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, timeout=30,
                               encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                               creationflags=engine.CREATE_NO_WINDOW)
            return float(p.stdout.strip() or 0)
        except Exception:
            return 0.0

    def _measure(self, seg_path: str, dur: float):
        """Loudness (per second and per 0.1 s) and, when available, laughter / screams for a piece."""
        sr = 32000 if self.events is not None else SR
        cmd = [engine.ffmpeg(), "-v", "error", "-nostdin", "-i", seg_path, "-map", "0:a:0?", "-vn",
               "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                               creationflags=engine.CREATE_NO_WINDOW)
            pcm = np.frombuffer(p.stdout[: len(p.stdout) // 4 * 4], dtype=np.float32) if p.returncode == 0 \
                else np.zeros(0, dtype=np.float32)
        except Exception:
            pcm = np.zeros(0, dtype=np.float32)
        want = int(round(dur * sr))
        if pcm.size < want * 0.5:              # no audio in this piece (or unreadable)
            pcm = np.zeros(want, dtype=np.float32)
        pcm = np.pad(pcm[:want], (0, max(0, want - pcm.size)))
        if self.events is not None:
            try:
                self.events.feed(pcm)
            except Exception as e:
                self.log(f"Laughter detection stopped: {str(e)[:100]}")
                self.events = None
        buf = np.concatenate([self._pending_audio, pcm])
        blk = sr // analysis.FINE_HZ
        whole = buf.size // blk
        if whole:
            pw = np.mean(buf[: whole * blk].reshape(whole, blk) ** 2, axis=1)
            self.fine.extend((10 * np.log10(np.maximum(pw, 1e-10))).tolist())
            secs = len(self.fine) // analysis.FINE_HZ
            while len(self.loud) < secs:
                i = len(self.loud)
                p10 = 10 ** (np.asarray(self.fine[i * analysis.FINE_HZ:(i + 1) * analysis.FINE_HZ]) / 10)
                self.loud.append(float(10 * np.log10(max(float(p10.mean()), 1e-10))))
        self._pending_audio = buf[whole * blk:]

    # ------------------------------------------------------------------ detection
    def _analysis(self, n: int):
        import detect
        loud = np.asarray(self.loud[:n], dtype=np.float32)
        ev = self.events.result(n) if self.events is not None else None
        with self.chat_lock:
            raw = np.asarray(self._raw[: n + 20], dtype=np.float32)
            said_raw = np.asarray(self._said_raw[: n + 20], dtype=np.float32)
            talk_raw = np.asarray(self._talk_raw[: n + 20], dtype=np.float32)
            emo = np.asarray(self._emote_raw[: n + 20], dtype=np.float32) if self.emote_set is not None else None
        if self.delay_auto and n >= 300 and n - self._delay_at >= self.DELAY_EVERY:
            # how late chat reacts, worked out again as the stream goes on
            self._delay_at = n
            lag, sure = detect.estimate_delay(analysis._fit(raw[:n], n), analysis._audio_z(loud, n), ev, self.chat_delay)
            if sure and (not self.delay_sure or abs(lag - self.chat_delay) >= 1):
                self.log(f"Chat reacts about {lag:.0f} s after the stream")
            if sure:
                self.chat_delay, self.delay_sure = lag, True
        rate = analysis._fit(detect.shift(analysis._fit(raw, n + 20), self.chat_delay)[:n], n)
        # chat that dropped or went quiet: rank by what's on stream instead of waiting for chat
        use_chat = self.chat_usable()
        cw = self.chat_weight if use_chat else 0.0
        said, talk = (analysis._fit(detect.shift(analysis._fit(x, n + 20), self.chat_delay)[:n], n) for x in (said_raw, talk_raw))
        if not use_chat:
            rate = np.zeros(n, dtype=np.float32)
        an = analysis.score_signals(loud, [], n, float(n), self.chat_delay,
                                  cw, rate=rate, stats=self.scorer.summary(), events=ev,
                                  fine=np.asarray(self.fine[: n * analysis.FINE_HZ], dtype=np.float32), said=said, talk=talk)
        an.surge = detect.surge_signal(rate) if an.has_chat else None
        if emo is not None and use_chat:
            # emote waves count for live the same way they do for VODs
            an.emote_rate = analysis._fit(detect.shift(analysis._fit(emo, n + 20), self.chat_delay)[:n], n)
            an.emote_z = detect.emote_signal(an.emote_rate)
        an.react = detect.react_signal(an)
        an.noise = detect.noise_mult(an)
        an.talk = detect.talk_mult(an.said_rate, an.talk_rate, an.emote_rate if emo is not None and use_chat else None) \
            if an.has_chat else None
        an.sustain = False          # the seconds after a moment aren't there yet: its score would change as they come in
        an.combine(cw, getattr(self, "weights", None) or detect.preset("any"))
        return an

    def grade(self, rank: float, an=None) -> int:
        """A moment's 0-100 score, graded like a VOD's clips (analysis.grades): its strength, capped by where
        it stands among the stream's moments so far and the moments already clipped, so a long session
        can't fill up with 90+ clips. Your lowest score is checked against this."""
        an = an if an is not None else self._graded_an
        if an is None:
            import detect
            return detect.quality(rank)
        return analysis.grades(an, self.clip_scores + [float(rank)])[-1]

    def grades(self, ranks: list) -> list:
        """Every moment's score again, now that more of the stream is known (live_on_moment)."""
        if self._graded_an is None:
            import detect
            return [detect.quality(r) for r in ranks]
        return analysis.grades(self._graded_an, [float(r) for r in ranks])

    def _songs_tick(self, final: bool = False):
        """Recognise songs while recording: the music stretches that are over go to livesongs' worker."""
        if self.songs is None or self.events is None or (self._vod_upto is not None and not final):
            return
        n = len(self.loud)
        ev = self.events.result(n)
        self.songs.update(ev.get("music"), ev.get("speech"), n, final=final)

    def _hand_over_music(self, wd: str, out: str, dur: float):
        """The saved stream's copyright scan from the music heard while recording (5.8, livesongs.py), so Export VOD
        doesn't listen to the whole stream again; with the songs recognised so far, and the rest added once they are."""
        if self.events is None:
            return
        import livesongs
        n = len(self.loud)
        ev = self.events.result(n)
        music, speech = ev.get("music"), ev.get("speech")
        if music is None or not len(music):
            return
        if self.songs is None:
            livesongs.write(wd, out, livesongs.scan_for(music, speech, dur))
            return
        self.songs.video = out                 # the pieces are let go next: the rest is read from the saved stream
        livesongs.write(wd, out, livesongs.scan_for(music, speech, dur, self.songs.results(), complete=False))
        self.songs_merge = livesongs.merge_later(wd, out, self.songs, music, speech, dur, log=self.log)

    def set_min_quality(self, value) -> None:
        """5.45.0: a new lowest score while it runs. Lowered, the moments passed on for a score under the old one that
        clear the new one are clipped now, and the log says how many; it used to leave them passed on, saying nothing."""
        new = engine.score_floor(value)
        old, self.min_quality = self.min_quality, new
        if new >= old or not self.low:
            return
        cleared = sorted(p for p, q in self.low.items() if q >= new and not self._can_cut(p))
        back = sorted(p for p, q in self.low.items() if q >= new and p not in cleared)
        for p in back:
            self.low.pop(p, None)
            self.passed = [(x, w) for x, w in self.passed if not (w == "confidence" and abs(x - p) <= 12)]
            self.skipped["confidence"] = max(0, self.skipped.get("confidence", 0) - 1)
        self._back += back
        stay = len(self.low) - len(cleared)
        self.log(f"Lowest score now {new}: " + (f"{len(back)} moment{'s' if len(back) != 1 else ''} passed on for "
                 f"{'their' if len(back) != 1 else 'its'} score {'are' if len(back) != 1 else 'is'} clipped now"
                 if back else "no moment passed on for its score " + ("can be clipped now" if cleared else "clears it"))
                 + (f"; {len(cleared)} {'are' if len(cleared) != 1 else 'is'} from too long ago: "
                    f"{'their' if len(cleared) != 1 else 'its'} video was already cleared from the buffer"
                    if cleared else "")
                 + (f"; {stay} still under it stay passed on." if stay else "."))

    def _history(self) -> float:
        """Seconds of stream kept before a moment's peak for it to be cut, as _cleanup keeps them for a waiting one."""
        upper = self.length or self.length_range[1]
        return max(75.0, upper + 30 if upper > analysis.MAX_LEN else 0.0)

    def _can_cut(self, p: float) -> bool:
        """6.66.0: the recorded pieces a moment at p would be cut from are still on disk. Lowering the lowest score
        brought back moments from hours before, long gone from the rolling buffer, and each one ended "Couldn't cut a
        moment" (24 of them on two nights). Every piece is kept while the whole stream is being saved."""
        lo = max(0.0, float(p) - self._history())

        def kept(t: float) -> bool:
            return any(g["start"] <= t < g["start"] + g["dur"] + 0.5 and os.path.exists(g["path"]) for g in self.segments)
        return kept(float(p)) and kept(lo)

    def _detect(self, final: bool = False):
        n = len(self.loud)
        if n < 5:
            return
        if self._back:                          # passed on for a score that now clears the lowest (set_min_quality)
            back, self._back = self._back, []
            self.pending += [int(p) for p in back if int(p) not in self.pending]
        an = self._analysis(n)
        self.score = an.score
        self._graded_an = an
        with self.chat_lock:
            chat = list(self.chat)
        # manual "clip that" requests whose end has been recorded
        for req in list(self.manual):
            a, b = req
            if b <= n or final:
                self.manual.remove(req)
                b = min(b, n)
                a = max(0.0, min(a, b - 3))
                peak = (a + b) / 2
                self._make_moment(a, b, peak, "Clipped by you", an, chat, manual=True)
        if n < self.warmup and not final:
            return
        s = an.score
        win = 12
        limit = n if final else n - 2
        lo = max(0, int(self._scan_from))
        gap = max(self.min_gap, 15.0)
        scanned = lo
        edge = min(60.0, self.warmup)          # the first minute: "starting soon", chat saying hi
        for i in range(lo, max(lo, limit)):
            if s[i] < self.threshold or i < edge:
                scanned = i + 1
                continue
            a, b = max(0, i - win), min(n, i + win + 1)
            if b < i + win + 1 and not final:
                # can't tell yet whether this is the top of the peak; show it as forming meanwhile
                j = a + int(np.argmax(s[a:n]))
                if not any(abs(j - p) < max(self.min_gap, self.DUP_GAP) for p in self.auto_peaks + self.pending) \
                        and not any(ts <= j <= te for ts, te in self.taken):
                    prev = next((k for k, f in self.forming.items() if f.get("early") and abs(k - j) <= win), None)
                    since = self.forming.pop(prev)["since"] if prev is not None else _now()
                    self.forming[j] = {"at": float(j), "quality": self.grade(float(s[j]), an), "since": since, "early": True}
                break
            scanned = i + 1
            if s[i] < s[a:b].max():
                continue
            if any(abs(i - p) < max(self.min_gap, self.DUP_GAP) for p in self.auto_peaks) or \
                    any(abs(i - p) < gap for p in self.pending) or any(ts <= i <= te for ts, te in self.taken):
                continue
            self.pending.append(i)
            # a candidate: shown right away, cut once the reaction has played out
            early = next((k for k, f in self.forming.items() if f.get("early") and abs(k - i) <= win), None)
            now = self.forming.pop(early)["since"] if early is not None else _now()
            arr = self._arrival(i + 1)
            aired = arr[0] - (arr[1] - i) - arr[2] if arr else None
            self._cand[i] = {"aired": aired, "arrived": arr[0] if arr else None, "found": now}
            self.forming[i] = {"at": float(i), "quality": self.grade(float(s[i]), an), "since": now, "early": False}
        # scores near the live edge still change as more arrives, so look at the last minute again next time
        self._scan_from = max(0, scanned - 60)
        chat_t = engine.chat_times(chat)
        # strongest first: when moments compete for the same stretch (or the PC is busy), the best one wins
        for p in sorted(self.pending, key=lambda q: -float(s[min(q, len(s) - 1)])):
            if self.length > 0:
                st, en = analysis.fixed_bounds(an, p, self.length, 0.6)
                done = final or en <= n - 1
            else:
                low, high = self.length_range
                st, en, done = analysis.smart_bounds(an, p, avail=n, min_len=low, max_len=high, final=final)
                en = max(en, min(en + self.TAIL_S, st + high))      # never past the longest you asked for
                done = done and (final or en <= n)
                en = min(en, float(n))
            if not done:
                continue
            self.pending.remove(p)
            self.forming.pop(p, None)
            cand = self._cand.pop(p, {})
            if any(st < te - 2 and en > ts + 2 for ts, te in self.taken) or \
                    any(abs(p - q) < max(self.min_gap, self.DUP_GAP) for q in self.auto_peaks):
                self._pass(p, "repeat", f"Skipped {engine.fmt_ts(p)}: same moment as one already clipped", an)
                continue
            adj = 0.0
            if self.adjust is not None:
                try:
                    adj = float(self.adjust([analysis.clip_features(an, st, en, p, chat, chat_t, self.chat_delay)])[0])
                except Exception:
                    adj = 0.0
                if s[p] + adj < self.threshold:
                    self._pass(p, "learned", f"Passed on a moment at {engine.fmt_ts(p)}: not like the clips you usually keep", an)
                    continue
            if self.chat_usable() and not self._crowd_ok(an, p, chat):
                self._pass(p, "crowd", f"Passed on {engine.fmt_ts(p)}: only chat, and only one or two people", an)
                continue
            q = self.grade(float(s[p]) + adj, an)
            if q < self.min_quality:
                self._pass(p, "confidence", f"Passed on a moment at {engine.fmt_ts(p)}: score {q}, under your minimum of {self.min_quality}", an)
                self.low[int(p)] = q
                del_old = [k for k in self.low if k < p - 4 * 3600]        # only the last hours are kept
                for k in del_old:
                    self.low.pop(k, None)
                continue
            now = _now()
            lat = {}
            if cand.get("aired") is not None:
                lat["ingest"] = cand["arrived"] - cand["aired"]
                # spotted as forming before its peak had even arrived: no time lost spotting it
                lat["detect"] = max(0.0, cand["found"] - cand["arrived"])
                lat["context"] = now - max(cand["found"], cand["arrived"])
            for k, v in lat.items():
                self.note_latency(k, v)
            self.auto_peaks.append(p)
            self._make_moment(st, en, float(p), analysis._reason(an, p, chat, chat_t, self.chat_delay), an, chat,
                              lat=lat, aired=cand.get("aired"), quality=q)
        # candidates that were dropped before they became moments
        for p in list(self.forming):
            # 5.45.0: one spotted early stays while its peak may still come, but not once a moment in the list covers
            # it, or it's 2 minutes behind what's read: "Moment forming at ..." stayed up for minutes after that
            # moment was in the list
            gone = (any(ts - 2 <= p <= te + 2 for ts, te in self.taken)
                    or any(abs(p - q) < self.DUP_GAP for q in self.auto_peaks) or p < n - self.FORMING_STALE)
            if p not in self.pending and (gone or not (self.forming[p].get("early") and not final)):
                self.forming.pop(p, None)
                self._cand.pop(p, None)

    def _pass(self, p: float, why: str, msg: str, an):
        """A moment not clipped, for this reason. The last minute is looked at again on every pass (scores
        near the live edge still change, and a moment can still be clipped later), so the same moment comes
        back here again and again: say so and count it once per reason, not on every pass."""
        if any(abs(p - q) <= 12 and w == why for q, w in self.passed):
            return
        self.passed.append((p, why))
        del self.passed[:-200]
        self.skipped[why] = self.skipped.get(why, 0) + 1
        self.log(msg)
        missed.note_passed(self.passed_file, an, p, why)

    def _crowd_ok(self, an, p: float, chat: list) -> bool:
        """A moment carried by chat alone needs a crowd: more people than usual reacting, not one
        or two spamming."""
        import detect
        bd = detect.breakdown(an, p)
        total = sum(v for k, v in bd.items() if k not in ("noise", "tuned") and v > 0)
        chatty = sum(bd.get(k, 0) for k in ("chat", "emotes", "surge") if bd.get(k, 0) > 0)
        if total <= 0 or chatty < 0.75 * total:
            return True                                  # the stream itself backs it up
        d = self.chat_delay

        def people(a, b):
            return len({m[2] for m in chat if a <= m[0] < b and not m[3]})
        now = people(p + d - 2, p + d + 12)
        base = [people(t, t + 14) for t in np.arange(max(0.0, p - 300), max(0.0, p - 30), 14.0)]
        usual = float(np.median(base)) if base else 0.0
        return now >= usual + 3

    def _make_moment(self, start: float, end: float, peak: float, reason: str, an, chat: list,
                     manual: bool = False, lat: Optional[dict] = None, aired: Optional[float] = None,
                     quality: Optional[int] = None):
        self.taken.append((start, end))
        margin = 12.0                 # room to move the start or end to a sentence boundary later
        segs = [g for g in self.segments if g["start"] + g["dur"] > start - margin and g["start"] < end + margin
                and os.path.exists(g["path"])]
        if not segs:
            self.log("Couldn't cut a moment: its video was already cleared from the buffer.")
            return
        self._moment_n += 1
        name = f"moment_{self._moment_n:04d}.mp4"
        out = os.path.join(self.moment_dir, name)
        lst = os.path.join(self.moment_dir, f".concat_{self._moment_n}.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for g in segs:
                f.write("file '" + g["path"].replace("\\", "/").replace("'", "'\\''") + "'\n")
        lat = dict(lat or {})
        t_cut = _now()
        try:
            engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", lst,
                        "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-movflags", "+faststart", out], timeout=120)
        except Exception as e:
            self.log(f"Couldn't cut a moment: {str(e)[:150]}")
            return
        finally:
            try:
                os.remove(lst)
            except OSError:
                pass
        lat["cut"] = _now() - t_cut
        self.note_latency("cut", lat["cut"])
        offset = segs[0]["start"]
        last = segs[-1]["start"] + segs[-1]["dur"]
        mchat = [(m[0] - offset,) + tuple(m[1:]) for m in chat if offset - 30 <= m[0] <= last + 30]
        a, b = int(offset), int(math.ceil(last))
        sub = an.part(a, min(b, len(an.score)))
        feat = analysis.clip_features(an, start, end, peak, chat, engine.chat_times(chat), self.chat_delay)
        import detect
        sc = round(float(an.score[min(int(peak), len(an.score) - 1)]), 2)
        clip = analysis.Clip(1, round(start - offset, 2), round(end - offset, 2), round(peak - offset, 2),
                           sc, reason, feat, parts=detect.breakdown(an, peak),
                           # 5.41.0: the score your lowest score was checked against (it counts what it learned
                           # from your clips), not the raw one graded again without it
                           quality=quality if quality is not None else self.grade(sc, an))
        self.clip_scores.append(sc)
        self.log(f"Moment {self._moment_n} at {engine.fmt_ts(peak)}" + (" (yours)" if manual else ""))
        try:
            self.on_moment(self, {"video": out, "chat": mchat, "analysis": sub, "clip": clip, "offset": offset,
                                  "manual": manual, "number": self._moment_n, "length_range": self.length_range,
                                  "lat": {k: round(v, 2) for k, v in lat.items()}, "aired": aired})
        except Exception as e:
            import errorlog
            errorlog.exc("live:moment", channel=self.channel or self.source)
            self.log(f"Couldn't add moment {self._moment_n}: {str(e)[:150]}")

    # ------------------------------------------------------------------ disk
    def _cleanup(self):
        """Keep only the last few minutes of raw segments (moments are already cut out), and every piece
        while the whole stream is being saved."""
        self._check_vod_room()
        n = self.recorded
        upper = self.length or self.length_range[1]
        extra_history = upper + 30 if upper > analysis.MAX_LEN else 0
        keep_from = n - max(self.buffer_s, extra_history)
        for a, b in self.manual:
            keep_from = min(keep_from, a - 15)
        for p in self.pending:
            keep_from = min(keep_from, p - max(75, extra_history))
        for i, g in enumerate(self.segments):
            if self._kept(i):
                continue
            if g["start"] + g["dur"] < keep_from and os.path.exists(g["path"]):
                try:
                    os.remove(g["path"])
                except OSError:
                    pass

    BUFFER_RETRY = (2.0, 60.0)    # seconds between tries, and for how long, when a piece is still open

    def delete_buffer(self):
        """Let the recorded pieces go. On Windows a piece that's still open (the song recogniser reading it as the
        stream ends, a preview) can't be deleted, and one try left the folder behind for good (5.9.2): what's
        left is tried again in the background until it goes."""
        if not self._remove_buffer():
            threading.Thread(target=self._remove_buffer_later, daemon=True, name="buffer-cleanup").start()

    def _remove_buffer(self) -> bool:
        shutil.rmtree(self.seg_dir, ignore_errors=True)
        if self.temp_buffer:
            try:
                mark = os.path.join(os.path.dirname(self.seg_dir), locations.UNSAVED)
                if os.path.exists(mark):
                    os.remove(mark)
                os.rmdir(os.path.dirname(self.seg_dir))
            except OSError:
                pass
        return not os.path.exists(self.seg_dir)

    def _remove_buffer_later(self):
        every, limit = self.BUFFER_RETRY
        end = time.time() + limit
        while time.time() < end:
            time.sleep(every)
            if self._remove_buffer():
                return
        self.log(f"Some recorded pieces couldn't be deleted (still in use): {self.seg_dir}")

    # ------------------------------------------------------------------ the whole stream as a video
    VOD_RESERVE = 2e9        # stop keeping pieces when the disk would get this close to full

    def _kept(self, i: int) -> bool:
        """Piece i is kept for the saved stream (never trimmed from the buffer)."""
        return self.save_vod and (self._vod_upto is None or i < self._vod_upto)

    def _vod_root(self) -> str:
        """Where the saved stream goes: Settings › Storage › VODs › Recorded streams (5.33.0: apart from the exports; 5.7.1:
        it was hidden in the Downloads location as a vod.mp4 in a folder of its own)."""
        root = locations.recorded_dir()
        try:
            os.makedirs(root, exist_ok=True)
        except OSError:
            pass
        return root if os.path.isdir(root) else self.workroot

    def _check_vod_room(self):
        """Joining writes a second copy of everything kept, so the disk it lands on needs room for that and a
        reserve; the pieces' disk needs the reserve. Short of either: stop keeping pieces (the ones kept so far
        are still saved when the session ends) and go back to the rolling buffer."""
        if not self.save_vod or self._vod_upto is not None:
            return
        try:
            free_out = shutil.disk_usage(self._vod_root()).free
            free_seg = shutil.disk_usage(self.seg_dir).free
        except OSError:
            return
        if free_out >= self._vod_bytes + self.VOD_RESERVE and free_seg >= self.VOD_RESERVE:
            return
        self._vod_upto = len(self.segments)
        at = sum(g["dur"] for g in self.segments)
        self.vod.update(state="stopped", upto=round(at, 1))
        self.log(f"The disk is nearly full, so the full stream stopped saving at {engine.fmt_ts(at)}. "
                 "Moments are still clipped.")

    def _vod_title(self) -> str:
        name = re.sub(r"\s*\(live\)$", "", self.title) or "stream"
        return f"{name} stream {engine.us_datetime(self.started)}"

    def _vod_target(self) -> tuple:
        """(project folder, video path) for the saved stream: the video in VODs › Recorded streams, named after the stream and
        when it started ("name stream 11∕21∕2026 8-15 PM.mp4"), and its project folder the one opening that file finds
        again (engine.local_workdir), so its scan and music are kept with it. 5.30.0: the date keeps its slashes, as
        the look-alike engine.NAME_SLASH (a real "/" can't go in a file name); the time's ":" is still a "-"."""
        import exports
        root = self._vod_root()
        base = exports.safe(self._vod_title().replace(":", "-").replace("/", engine.NAME_SLASH), 120) or "stream"
        out, n = os.path.join(root, f"{base}.mp4"), 2
        while os.path.exists(out):
            out = os.path.join(root, f"{base} ({n}).mp4")
            n += 1
        return engine.local_workdir(self.workroot, out), out

    def _save_vod(self) -> bool:
        """Join the kept pieces into one MP4 (stream copy, no re-encode; ad breaks were never recorded) and
        register it as a project, so Export VOD lists it. True when it's saved and the pieces can go."""
        segs = [g for i, g in enumerate(self.segments) if self._kept(i) and os.path.exists(g["path"])]
        if not segs:
            self.vod.update(state="off")
            return False
        # a kept piece that's gone isn't in the saved stream: the moments after it are that much earlier there
        gaps = [[round(g["start"], 2), round(g["dur"], 2)] for i, g in enumerate(self.segments)
                if self._kept(i) and not os.path.exists(g["path"])]
        self.vod["state"] = "saving"
        self.log("Saving the full stream as one video")
        lst = os.path.join(self.seg_dir, ".concat_vod.txt")
        dur = sum(g["dur"] for g in segs)
        tmp = ""
        try:
            wd, out = self._vod_target()
            # hidden and not .mp4 until it's whole: never taken for a finished video
            tmp = os.path.join(os.path.dirname(out), f".{uuid.uuid4().hex[:8]}.saving.part")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(lst, "w", encoding="utf-8") as f:
                for g in segs:
                    f.write("file '" + g["path"].replace("\\", "/").replace("'", "'\\''") + "'\n")
            # no +faststart: it would write the whole file a second time, and local playback doesn't need it
            cmd = [engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", lst,
                   "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-f", "mp4", tmp]
            try:
                engine.run(cmd, timeout=600 + dur / 4)
            except RuntimeError as e:
                if not (isinstance(e, engine.ToolFailed) and not e.output) and not str(e).strip().endswith("failed:"):
                    raise
                self.log("FFmpeg stopped without an error message. Retrying the save once.")
                cmd[2] = "warning"
                engine.run(cmd, timeout=600 + dur / 4)
            measured = float(engine.probe(tmp).get("duration") or 0)
            if measured <= 0 or abs(measured - dur) > max(3.0, dur * 0.01):
                raise RuntimeError(f"The saved video is {engine.fmt_ts(measured)} instead of about {engine.fmt_ts(dur)}.")
            os.replace(tmp, out)
            dur = measured
            title = self._vod_title()
            os.makedirs(wd, exist_ok=True)
            engine._save_meta(wd, source=out, local=True, title=title, duration=round(dur, 1),
                              streamer=self.channel or "", recorded_live=True, live_dir=self.dir, vod_gaps=gaps)
        except Exception as e:
            import errorlog
            errorlog.exc("live:save-vod", channel=self.channel or self.source)
            try:
                if tmp:
                    os.remove(tmp)
            except OSError:
                pass
            self.vod.update(state="failed", note=f"Couldn't save the full stream: {str(e)[:160]}. "
                                                  f"The recorded pieces are still in {self.seg_dir}")
            self.log(self.vod["note"])
            return False
        finally:
            try:
                os.remove(lst)
            except OSError:
                pass
        self.vod.update(state="saved", path=out, title=title, duration=round(dur, 1))
        self.log(f"Full stream saved: {out}")
        try:
            self._hand_over_music(wd, out, dur)
        except Exception:
            import errorlog
            errorlog.exc("live:songs", channel=self.channel or self.source)
        return True

    def _finish_recording(self):
        """The session is over and every moment is cut: save the whole stream if it was kept, then let the raw
        pieces go (when they were temporary, or once they're saved). If saving failed they stay, so the
        stream isn't lost."""
        saved = False
        if self.save_vod:
            try:
                saved = self._save_vod()
            except Exception:
                saved = False
        if saved or not self.save_vod or self.resume_over:       # over and failed twice: not tried at every start
            try:
                os.remove(os.path.join(self.dir, "resume-live.json"))
            except FileNotFoundError:
                pass
        if saved or (self.temp_buffer and self.vod["state"] != "failed"):
            self.delete_buffer()

    # ------------------------------------------------------------------ chat
    def _irc_target(self):
        env = os.environ.get("CLIPRADAR_IRC")          # "host:port[:plain]" for tests
        if env:
            parts = env.split(":")
            return parts[0], int(parts[1]), not (len(parts) > 2 and parts[2] == "plain")
        return "irc.chat.twitch.tv", 6697, True

    _LINE = re.compile(r"^:([^ !]+)(?:!\S+)? (PRIVMSG|USERNOTICE) #\S+(?: :(.*))?$")

    def _replay_chat_loop(self):
        """5.46.0: Replay: the video's saved chat, each message added once the reading gets to it, as live chat
        arrives while the stream goes on."""
        msgs = self._replay_chat
        i = 0
        while i < len(msgs) and not self.stop_flag.is_set():
            if self._anchor is not None:
                upto = self.live_edge()
                while i < len(msgs) and msgs[i][0] <= upto:
                    m = msgs[i]
                    if m[0] >= 0:
                        self.add_chat(float(m[0]), str(m[1]), str(m[2]).lower(), str(m[3]) if len(m) > 3 else "")
                    i += 1
            if self.status in self.ENDED:
                break
            self.stop_flag.wait(0.25)

    def _on_chat(self, raw_line: str):
        tags = {}
        line = raw_line
        if line.startswith("@"):
            tagstr, _, line = line[1:].partition(" ")
            for kv in tagstr.split(";"):
                k, _, v = kv.partition("=")
                tags[k] = v
        m = self._LINE.match(line)
        if not m or self._anchor is None:
            return
        prefix, cmd, text = m.groups()
        text = text or ""
        if cmd == "USERNOTICE":
            kind = tags.get("msg-id") or "notice"
            user = tags.get("login", "")
        else:
            kind = "bits" if tags.get("bits") else ""
            user = prefix
        if self.in_ad:
            return            # chat during an ad break is about something not in the recording
        self.add_chat(self.live_edge(), text, user.lower(), kind)

    def add_chat(self, t: float, text: str, user: str, kind: str = ""):
        """A chat message seen at media time t (when it arrived; the delay is applied when scoring)."""
        w = self.scorer.weight(t, text, user, kind)
        now = _now()
        with self.chat_lock:
            self.chat.append((t, text, user, kind))
            if len(self.chat) > 300000:
                del self.chat[:100000]
            self._last_chat = now
            if self._chat_first is None:
                self._chat_first = now
            self._chat_count += 1
            if len(self.chat) >= 30:
                self._busy_chat = True
            if w > 0:
                s = int(t)
                if s >= 0:
                    if s >= len(self._raw):
                        self._raw.extend([0.0] * (s + 1 - len(self._raw)))
                    self._raw[s] += w
                    c = self.scorer.count(w)
                    for arr, v in ((self._said_raw, c), (self._talk_raw, c if self.scorer.plain() else 0.0)):
                        if s >= len(arr):
                            arr.extend([0.0] * (s + 1 - len(arr)))
                        arr[s] += v
            if self.emote_set is not None and t >= 0:
                import detect
                if detect.emote_in(text, user, kind, self.emote_set):
                    lt = self._emote_last.get(user) if user else None
                    if lt is None or t - lt >= 8:
                        if user:
                            self._emote_last[user] = t
                        s = int(t)
                        if s >= len(self._emote_raw):
                            self._emote_raw.extend([0.0] * (s + 1 - len(self._emote_raw)))
                        self._emote_raw[s] += 1.0

    # ------------------------------------------------------------------ YouTube live chat (4.9)
    YT_STALE = 30.0      # older than this when it arrives: the backlog YouTube shows on joining, not a reaction

    def _yt_line(self, raw: str):
        """One line of yt-dlp's live-chat recording: its messages, timed at the live edge like Twitch chat."""
        try:
            obj = json.loads(raw)
        except ValueError:
            return
        if not isinstance(obj, dict) or self._anchor is None or self.in_ad:
            return
        sent = None
        for a in (obj.get("replayChatItemAction") or {}).get("actions") or []:
            item = ((a or {}).get("addChatItemAction") or {}).get("item") or {}
            for r in item.values():
                if isinstance(r, dict) and r.get("timestampUsec"):
                    try:
                        sent = int(r["timestampUsec"]) / 1e6
                    except (TypeError, ValueError):
                        pass
        if sent is not None and time.time() - sent > self.YT_STALE:
            return
        for _t, text, user, kind in engine._yt_chat(obj):
            self.add_chat(self.live_edge(), text, user, kind)

    def _yt_chat_loop(self):
        """A YouTube livestream's chat: yt-dlp records it to a file as it happens, read as it grows."""
        test = os.environ.get("CLIPRADAR_TEST_YT_CHAT") if os.environ.get("CLIPRADAR_TEST") else ""
        if test:
            return self._yt_chat_replay(test)
        exe = engine.which("yt-dlp")
        if not exe:
            self.log("YouTube chat needs yt-dlp; ranking this stream by its sound.")
            return
        out = os.path.join(self.dir, "ytchat")
        while not self.stop_flag.is_set():
            for ext in (".live_chat.json", ".live_chat.json.part"):
                try:
                    os.remove(out + ext)
                except OSError:
                    pass
            cmd = [exe, "--skip-download", "--write-subs", "--sub-langs", "live_chat", "--no-warnings", "--ignore-config",
                   "--no-playlist", "-o", out + ".%(ext)s"]
            if self.cookies:
                cmd += ["--cookies-from-browser", self.cookies]
            try:
                self._yt_proc = p = subprocess.Popen(cmd + [self.source], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                     stderr=subprocess.DEVNULL, creationflags=engine.CREATE_NO_WINDOW)
                procjob.adopt(self._yt_proc)      # ends with Clip Radar, even if it crashes (Windows)
            except OSError as e:
                self.log(f"Couldn't start YouTube chat ({str(e)[:60]}).")
                return
            pos, buf = 0, b""
            while True:
                done = p.poll() is not None or self.stop_flag.is_set()
                path = next((out + e for e in (".live_chat.json.part", ".live_chat.json") if os.path.exists(out + e)), "")
                if path:
                    try:
                        with open(path, "rb") as f:
                            f.seek(pos)
                            data = f.read()
                        pos += len(data)
                        *lines, buf = (buf + data).split(b"\n")
                        self.irc_ok = True
                        for ln in lines:
                            if ln.strip():
                                self._yt_line(ln.decode("utf-8", "replace"))
                    except OSError:
                        pass
                if done:
                    break
                self.stop_flag.wait(1.0)
            self.irc_ok = False
            if not self.stop_flag.is_set():
                self.log("YouTube chat stopped; reconnecting")
                self.stop_flag.wait(10)

    def _yt_chat_replay(self, path: str):
        """Tests: a recorded live-chat file played back at its own pace."""
        try:
            lines = open(path, encoding="utf-8").read().splitlines()
        except OSError:
            return
        while self._anchor is None and not self.stop_flag.is_set():
            self.stop_flag.wait(0.5)
        self.irc_ok = True
        t0 = time.monotonic()
        for ln in lines:
            if self.stop_flag.is_set():
                break
            try:
                at = float(json.loads(ln).get("videoOffsetTimeMsec") or 0) / 1000
            except (ValueError, AttributeError):
                continue
            self.stop_flag.wait(max(0.0, at - (time.monotonic() - t0)))
            self._yt_line(ln)

    def _chat_loop(self):
        host, port, use_tls = self._irc_target()
        while not self.stop_flag.is_set():
            sock = None
            try:
                raw = socket.create_connection((host, port), timeout=20)
                if use_tls:
                    ctx = ssl.create_default_context()
                    try:
                        import certifi
                        ctx.load_verify_locations(certifi.where())
                    except Exception:
                        pass
                    sock = ctx.wrap_socket(raw, server_hostname=host)
                else:
                    sock = raw
                sock.settimeout(60)
                nick = f"justinfan{random.randint(10000, 99999)}"
                sock.sendall(f"CAP REQ :twitch.tv/tags twitch.tv/commands\r\nPASS SCHMOOPIIE\r\nNICK {nick}\r\n"
                             f"JOIN #{self.channel}\r\n".encode())
                buf = b""
                self.irc_ok = True
                while not self.stop_flag.is_set():
                    try:
                        data = sock.recv(16384)
                    except socket.timeout:
                        sock.sendall(b"PING :tmi.twitch.tv\r\n")
                        continue
                    if not data:
                        break
                    buf += data
                    *lines, buf = buf.split(b"\r\n")
                    for raw_line in lines:
                        line = raw_line.decode("utf-8", "replace")
                        if line.startswith("PING"):
                            sock.sendall(("PONG" + line[4:] + "\r\n").encode())
                            continue
                        try:
                            self._on_chat(line)
                        except Exception:
                            pass
            except Exception as e:
                self.irc_ok = False
                if not self.stop_flag.is_set():
                    self.log(f"Chat disconnected ({str(e)[:60]}), reconnecting")
            finally:
                self.irc_ok = False
                try:
                    if sock:
                        sock.close()
                except Exception:
                    pass
            self.stop_flag.wait(5)
