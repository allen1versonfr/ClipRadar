"""
Export VOD: a whole video saved as one file, with the muting system and captions (the Export VOD screen).

  - Videos: the ones open now, the VODs Clip Radar downloaded before (still on disk), and any video file
    on this PC. A video that's only being exported isn't scored for clips: it's probed and that's all.
  - Captions: the whole video heard by Whisper in 10-minute stretches (each stretch once: the same
    transcript cache as clips), burned in with the caption style chosen on the screen, saved as a
    subtitle file next to the video, or both. With captions off, nothing is listened to.
  - Flagged words: "Check for flagged words" hears the video and lists what the content check flags.
    Each one is ticked or left, and the ticked ones are muted or bleeped (and masked in the captions).
  - Copyright scan: finds the stretches where music plays with the sound model Clip Radar already uses
    for laughter. Each stretch can have its song erased (songerase.py, 5.0: the song goes, singing and all, and
    talking and game sound stay; voicekeep.py's older "keep the voices" when only that model is installed), be
    muted whole, or be left alone. Stretches can be moved and added by hand on the screen. It hears *music*,
    not which song: a safety net, not a guarantee.
  - Speed: when the picture isn't changed (no burned-in captions, the video's own size) it's copied as
    it is and only the sound is made again. Otherwise it's render.render_clip in a wide frame (16:9).
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import replace
from typing import Optional

import numpy as np

import audio_events
import autoexport
import engine
import gamehold
import render
import whisper
import exports
import exporteta
import locations
import outcome
import procjob
import safety
import studio
import studio_auto
import youtube_auto
import ytextra
import samestream
import thumbnail
import voicekeep
import seglearn
import session
import songerase
import listening
import render_queue

CHUNK = 600.0            # seconds of sound heard at a time
MUSIC_ON = 0.45          # music probability (smoothed) from which a second counts as music
MUSIC_MIN = 6.0          # shorter music than this isn't listed (a jingle, a sound alert)
MUSIC_GAP = 6.0          # music stretches this close are one stretch
MUSIC_PAD = 1.0          # treated this much before and after, so a song's edges aren't heard
SPEECH_ON = 0.5          # speech probability from which a second counts as someone talking
WORD_MODES = ("mute", "bleep")
MUSIC_ACTIONS = ("voice", "mute", "keep")     # remove the music and keep voices | silence the stretch | leave it
QUALITY = ("fast", "balanced", "high")
SIZES = {"1080": 1.0, "720": 0.6667, "480": 0.4445}       # "source" is the video's own size
COPY_CODECS = ("h264", "hevc")                # pictures an .mp4 can take as they are
PREVIEW_LEN = 10.0       # seconds the exact preview renders
LIBRARY_MAX = 40
YT_UPLOAD_URL = os.environ.get("CLIPRADAR_YT_URL", "https://www.youtube.com/upload")

# How captions look on a wide video until you change them (the screen keeps its own copy: vodx_style).
VOD_STYLE = {"caption_style": "clean", "caption_font": "classic", "caption_color": "#FFFFFF", "caption_size": 60,
             "words_per_line": 7, "uppercase": False, "caption_pos": "bottom", "caption_anim": False,
             "caption_motion": "none", "caption_emph": False, "caption_fit": False}
STYLE_KEYS = ("caption_style", "caption_font", "caption_color", "caption_size", "words_per_line", "uppercase",
              "caption_pos", "cap_x", "cap_y", "caption_anim", "caption_motion", "caption_speed", "caption_emph",
              "caption_filler", "caption_punct", "caption_spacing", "caption_offset", "caption_fit", "cap_outline",
              "cap_shadow")


# ---------------------------------------------------------------- copyright scan

def _share(x, a: float, b: float, threshold: float) -> float:
    """The part of seconds [a, b) where per-second values x are at or over threshold (0..1)."""
    if x is None or not len(x):
        return 0.0
    part = np.nan_to_num(np.asarray(x, dtype=np.float32)[max(0, int(a)):max(0, int(math.ceil(b)))], nan=0.0)
    return round(float((part >= threshold).mean()), 2) if part.size else 0.0


def music_spans(music, duration: float, threshold: float = MUSIC_ON, min_len: float = MUSIC_MIN,
                gap: float = MUSIC_GAP, pad: float = MUSIC_PAD, speech=None) -> list:
    """Stretches where music plays, from per-second music probabilities:
    [{"start", "end", "confidence", "speech"}] (seconds; confidence 0..1, the stretch's average; speech 0..1,
    the part of it where someone is talking, from per-second speech probabilities when given)."""
    x = np.nan_to_num(np.asarray(music if music is not None else [], dtype=np.float32), nan=0.0)
    if not x.size:
        return []
    k = 3
    sm = np.convolve(np.pad(x, (k // 2, k // 2), mode="edge"), np.ones(k) / k, mode="valid")[:x.size]
    on = sm >= threshold
    runs: list = []
    i, n = 0, len(on)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            if runs and i - runs[-1][1] <= gap:
                runs[-1][1] = j
            else:
                runs.append([i, j])
            i = j
        else:
            i += 1
    out = []
    end = float(duration) if duration else float(n)
    for a, b in runs:
        if b - a < min_len:
            continue
        out.append({"start": round(max(0.0, a - pad), 2), "end": round(min(end, b + pad), 2),
                    "confidence": round(float(x[a:b].mean()), 2), "speech": _share(speech, a, b, SPEECH_ON)})
    return out


def can_erase() -> bool:
    """Whether "Erase song" can run: the song eraser, or the older music remover that keeps only voices."""
    return songerase.available() or voicekeep.available()


def suggest_action(confidence: float, speech: float, can_remove: bool, keeps_rest: bool = False) -> str:
    """What a music stretch starts as on the screen, before you change it: "voice" (take the music out,
    keep the voices), "mute" (silence the whole stretch) or "keep" (leave it alone).

    confidence: how sure the scan is that it's music (0..1). speech: the part of the stretch where someone
    is talking (0..1). can_remove: whether a remover is installed ("voice" needs it). keeps_rest: it's the song
    eraser, which keeps the game's sound too, so it's better than muting even where nobody talks (5.0).
    """
    talking = speech >= 0.2           # someone talks over at least a fifth of it
    if talking:
        if can_remove:
            return "voice"            # the music goes, the talking stays: what the stretch is for
        # without the remover, muting would silence the talking too: only when there's little of it
        return "keep" if speech >= SPEECH_ON else "mute"
    # nobody talking: muting does what the voice-only remover would, in no time; the song eraser keeps the game's
    # sound, which muting would lose. A weak detection is left alone, so game sound half-taken for music is kept
    if can_remove and keeps_rest:
        # 5.7.3: erased even when the scan is unsure. The song eraser keeps the talking and the game's sound, so a
        # stretch that wasn't music loses nothing; a song left as "keep" because the scan was unsure is what YouTube
        # caught. (Without it, a weak detection is still left alone: muting would lose the game's sound.)
        return "voice"
    if confidence < 0.5:
        return "keep"
    return "mute"


def _scan_file(pr: dict) -> str:
    return os.path.join(pr["workdir"], "copyright.json")


def load_scan(pr: dict) -> Optional[dict]:
    """The last copyright scan of this video, if the video hasn't changed since."""
    if "copyright" in pr:
        return pr["copyright"]
    try:
        with open(_scan_file(pr), encoding="utf-8") as f:
            data = json.load(f)
        if data.get("video") == _sig(pr):
            pr["copyright"] = {"spans": data["spans"], "at": data.get("at", 0), "how": data.get("how", ""),
                               "curve": data.get("curve") or [], "named": data.get("named", 0), "everywhere": data.get("everywhere", 0)}
            return pr["copyright"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _write_json(path: str, data: dict):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


def _sig(pr: dict) -> str:
    try:
        st = os.stat(pr["video"])
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return ""


def _duration(pr: dict) -> float:
    an = pr.get("analysis")
    return float(getattr(an, "duration", 0) or (pr.get("info") or {}).get("duration") or pr.get("duration") or 0)


def scan_copyright(pr: dict, progress=lambda x: None, check=lambda: None, log=lambda m: None) -> dict:
    """Finds the music in a video. Uses what opening the video already heard when it can (the sound
    model ran then), otherwise listens to the whole video now."""
    if not (pr.get("info") or {}).get("has_audio", True):
        pr["copyright"] = {"spans": [], "at": time.time(), "how": "no sound"}
        return pr["copyright"]
    dur = _duration(pr)
    an = pr.get("analysis")
    ev = getattr(an, "events", None) or {}
    if "music" in ev and len(ev["music"]):
        how = "heard when the video was opened"
        progress(1.0)
    else:
        if not audio_events.available():
            raise RuntimeError("The copyright scan needs the laughter detector (the sound model that also hears "
                               "music). Get it in Settings › Downloads and tools, then scan again.")
        log("Listening to the whole video for music...")
        ev, how = audio_events.scan_file(pr["video"], dur, progress=progress, check=check), "heard now"
    spans = music_spans(ev.get("music"), dur, speech=ev.get("speech"))
    # how much it sounded like music, second by second: the timeline draws it, so music the scan didn't list
    # (too short, too quiet under talking) can be found and marked by hand (5.0)
    curve = [round(float(x), 2) for x in np.nan_to_num(np.asarray(ev.get("music") if ev.get("music") is not None else [], dtype=np.float32))]
    pr["copyright"] = {"spans": spans, "at": time.time(), "how": how, "curve": curve}
    _write_json(_scan_file(pr), dict(pr["copyright"], video=_sig(pr)))
    total = sum(s["end"] - s["start"] for s in spans)
    log(f"Found {len(spans)} stretch{'es' if len(spans) != 1 else ''} with music ({engine.fmt_ts(total)} in all).")
    return pr["copyright"]


def music_curve(pr: dict, a: float, b: float) -> list:
    """How much each second from a to b sounded like music in the last copyright scan (0..1), for the timeline."""
    curve = (load_scan(pr) or {}).get("curve") or []
    return curve[max(0, int(a)):max(0, int(math.ceil(b)))]


def _music_file(pr: dict) -> str:
    return os.path.join(pr["workdir"], "music.json")


def save_music(pr: dict, body: dict) -> dict:
    """The music as you left it on Export VOD (5.0): each stretch's edges and what to do with it, and the ones
    you marked yourself (mine), made on the scan of `at`. Kept with the video, so Segments' "Deal with music"
    and the screen next time (in any browser) use it."""
    dur = _duration(pr) or math.inf
    songs = []
    for s in (body.get("songs") or [])[:500]:
        if not isinstance(s, dict):
            continue
        try:
            a, b = max(0.0, float(s.get("start"))), min(dur, float(s.get("end")))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(a) and math.isfinite(b)) or b - a < 0.5:
            continue
        songs.append({"start": round(a, 2), "end": round(b, 2),
                      "act": s.get("act") if s.get("act") in MUSIC_ACTIONS else "mute", "mine": bool(s.get("mine")),
                      "song": song_source(s.get("song")), "found": _found(s.get("found"))})
    try:
        at = float(body.get("at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    pr["music_mine"] = {"at": at, "songs": sorted(songs, key=lambda s: s["start"])}
    _write_json(_music_file(pr), dict(pr["music_mine"], video=_sig(pr)))
    return {"ok": True, "songs": len(songs)}


def load_music(pr: dict) -> Optional[dict]:
    """The music as you last left it on Export VOD ({"at", "songs"}), if the video hasn't changed since."""
    if "music_mine" not in pr:
        pr["music_mine"] = None
        try:
            with open(_music_file(pr), encoding="utf-8") as f:
                data = json.load(f)
            if data.get("video") == _sig(pr) and isinstance(data.get("songs"), list):
                pr["music_mine"] = {"at": float(data.get("at") or 0), "songs": data["songs"]}
        except (OSError, ValueError, TypeError):
            pass
    return pr["music_mine"]


def _scan_view(scan: Optional[dict]) -> Optional[dict]:
    """The scan for the screen: each stretch with what Clip Radar would do with it to start with."""
    if not scan:
        return None
    scan = {k: v for k, v in scan.items() if k != "curve"}      # the timeline asks for it a stretch at a time
    can, rest = can_erase(), songerase.available()
    spans = []
    for s in scan["spans"]:
        known = bool((s.get("song") or {}).get("url"))
        act = "voice" if known else suggest_action(float(s.get("confidence", 0)), float(s.get("speech", 0)), can, rest)
        spans.append(dict(s, speech=s.get("speech", 0), suggest=act if act in MUSIC_ACTIONS and (can or known or act != "voice") else "mute"))
    return dict(scan, spans=spans, recognise=_can_recognise())


def _can_recognise() -> bool:
    import songid
    return songid.available()


# ---------------------------------------------------------------- which videos

def usable(pr: Optional[dict]) -> bool:
    """A project Export VOD can work on: an opened video, or one opened here only to export."""
    return bool(pr and not pr.get("live") and pr.get("video") and ("analysis" in pr or pr.get("light")))


def listed(pr: Optional[dict]) -> bool:
    """On Export VOD's list: usable, and not taken off it with Clear list (opening it again puts it back)."""
    return usable(pr) and not pr.get("vodx_hidden")


JOB_KEYS = ("copyright_job", "vod_found_job", "vod_words_job", "vod_hear_job", "vod_preview_job", "vodexport_job", "vod_trim_job", "vod_yt_job")


def busy(S, pid: str, pr: dict) -> bool:
    """Something is running on this video: one of Export VOD's jobs, or a Segments edit of it exporting or listening."""
    if any((S.jobs.get(pr.get(k) or "") or {}).get("status") == "running" for k in JOB_KEYS):
        return True
    import segments
    return segments.busy_video(S, pid)


def clear(S) -> dict:
    """Export VOD › Clear list (5.8.7): every video off the list. Nothing is deleted: the files stay on this PC
    (they're back under On this PC), their scans and flagged words stay with them, and Segments edits keep
    working. A video opened only here is closed and not opened again next time; one open in Moments stays
    open there, and stays off this list after a restart until it's opened again. A video with something running on it stays."""
    closed, kept, forget, hide = 0, 0, [], []
    for pid, pr in list(S.projects.items()):
        if not listed(pr):
            continue
        if busy(S, pid, pr):
            kept += 1
            continue
        if pr.get("light"):
            S.projects.pop(pid, None)
            forget.append(pr.get("workdir") or "")
        else:
            pr["vodx_hidden"] = True
            hide.append(pr.get("workdir") or "")
        closed += 1
    if forget:
        session.forget_light(forget)
    if hide:
        session.hide_vodx(hide)            # still off the list when Clip Radar opens it again in Moments next time
    return {"ok": True, "closed": closed, "busy": kept}


_library: dict = {}       # pid -> (workdir, video, title): what library() last listed, so a video is opened by its id


def library(S) -> list:
    """VODs Clip Radar downloaded before, and files opened before, that aren't open now and are still on disk."""
    out = []
    metas = samestream.folders(locations.project_roots() or [S.WORKROOT])
    # the untouched originals of a stream that was exported too (6.52.0: also one you exported yourself)
    done = autoexport.finished() | {samestream.norm(o) for wd, o in samestream.origins(metas).items()
                                    if o != wd and os.path.isfile(str(metas[wd].get("source") or ""))}
    for wd, meta in metas.items():
        if not meta.get("source"):
            continue
        video = str(meta["source"]) if meta.get("local") else engine.project_video(wd)
        if not video or not os.path.isfile(video):
            continue
        pid = S._pid_for(wd)
        if listed(S.projects.get(pid)):
            continue
        title = str(meta.get("title") or os.path.basename(wd))
        _library[pid] = (wd, video, title)
        out.append({"pid": pid, "title": title, "duration": round(float(meta.get("duration") or 0), 1),
                    "updated": float(meta.get("updated") or 0), "where": "file" if meta.get("local") else "downloaded",
                    "original": autoexport.norm(wd) in done})
    out.sort(key=lambda x: -x["updated"])
    return out[:LIBRARY_MAX]


def combine_recordings(S, paths: list) -> dict:
    """Combine recording parts in the order selected, with FFmpeg stream copy."""
    if not isinstance(paths, list) or len(paths) < 2 or not all(isinstance(path, str) for path in paths):
        raise ValueError("Choose at least two recording files in playback order.")
    parts = [os.path.abspath(path) for path in paths]
    if len(set(map(os.path.normcase, parts))) != len(parts):
        raise ValueError("Each recording part can only be included once.")
    if any(not os.path.isfile(p) or os.path.splitext(p)[1].lower() not in engine.VIDEO_EXTS for p in parts):
        raise ValueError("One of the recording files is missing or is not a supported video.")
    job = S.new_job("vod-combine")

    def run():
        check = S.job_check(job)
        directory = locations.recorded_dir()
        os.makedirs(directory, exist_ok=True)
        name = f"Combined recording {job['id']}"
        out = os.path.join(directory, f"{name}.mp4")
        tmp, listing = out + ".part", out + ".txt"
        try:
            S.job_step(job)("Checking recording parts")
            signature, duration, audio = None, 0.0, False
            for part in parts:
                check()
                probe = engine.run([engine.ffprobe(), "-v", "error", "-show_streams", "-show_format",
                                    "-of", "json", part], timeout=120)
                info = json.loads(probe.stdout)
                streams = [s for s in info["streams"] if s["codec_type"] in ("video", "audio")]
                keys = ("codec_type", "codec_name", "width", "height", "pix_fmt", "sample_rate", "channels", "time_base")
                current = [tuple(s.get(k) for k in keys) for s in streams]
                if not any(s["codec_type"] == "video" for s in streams) or (signature is not None and current != signature):
                    raise RuntimeError("These parts have different video or audio formats and cannot be joined by stream copy.")
                signature = current
                audio = any(s["codec_type"] == "audio" for s in streams)
                duration += float(info["format"].get("duration") or 0)
            with open(listing, "w", encoding="utf-8") as file:
                for part in parts:
                    escaped = part.replace(chr(92), "/").replace("'", "'\\''")
                    file.write(f"file '{escaped}'\n")
            S.job_step(job)("Combining recordings")
            _run_ffmpeg([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-progress", "pipe:1", "-nostats",
                         "-f", "concat", "-safe", "0", "-i", listing, "-map", "0:v:0", "-map", "0:a:0?",
                         "-c", "copy", "-f", "mp4", tmp], directory, duration or 1, S.job_progress(job, 0, 0.95), check)
            bad = check_made(tmp, duration, audio)
            if bad:
                raise RuntimeError(f"The combined recording could not be verified: {bad}")
            check()
            os.replace(tmp, out)
            return {"pid": open_video(S, path=out)}
        finally:
            for path in (tmp, listing):
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass

    S.run_job(job, run)
    return {"job": job["id"]}


def open_video(S, pid: str = "", path: str = "") -> str:
    """Make a video ready to export without scoring it for clips: one from library() by its id, or a video file
    anywhere on this PC by its path. Returns its project id."""
    if path:
        video = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
        if not os.path.isfile(video):
            raise RuntimeError("That file isn't there. Check the path, or pick it again.")
        if os.path.splitext(video)[1].lower() not in engine.VIDEO_EXTS:
            raise RuntimeError("That isn't a video file Clip Radar can read (.mp4, .mkv, .mov, .webm, .flv, .ts, .m4v, .avi).")
        wd = engine.local_workdir(S.WORKROOT, video)
        title = os.path.splitext(os.path.basename(video))[0]
    else:
        if pid not in _library:
            library(S)
        if pid not in _library:
            raise RuntimeError("That video isn't on this PC any more.")
        wd, video, title = _library[pid]
        if not os.path.isfile(video):
            raise RuntimeError("That video's file was deleted.")
    return open_known(S, wd, video, title)


def open_known(S, wd: str, video: str, title: str, remember: bool = True) -> str:
    """Open a video for export in its own project folder (its scan, flagged words and music are kept there).
    Used by open_video, and when Clip Radar opens again where it left off (session.py)."""
    pid = S._pid_for(wd)
    if usable(S.projects.get(pid)):
        if S.projects[pid].pop("vodx_hidden", None):  # taken off the list with Clear list: back on it
            session.unhide_vodx(wd)
        if remember:
            session.remember_light(wd, video, title)
        return pid
    try:
        info = engine.probe(video)
    except Exception as e:
        raise RuntimeError("That video couldn't be read: " + (str(e).strip().splitlines() or ["unknown error"])[-1][:200]) from None
    os.makedirs(wd, exist_ok=True)
    pr = {"video": video, "workdir": wd, "title": title, "info": info, "duration": info["duration"],
          "tx_lock": threading.Lock(), "live": "", "light": True, "clips": [], "gems": []}
    had = engine._meta(wd)
    if had.get("cleaned_from"):         # an export that took its recording's place on the list (put_in_place)
        pr["cleaned"], pr["marked"] = S._pid_for(str(had["cleaned_from"])), bool(had.get("marked"))
        pr["streamer"], pr["streamer_display"] = str(had.get("streamer") or ""), str(had.get("streamer_display") or "")
    listening._load_transcripts(pr)
    S.projects[pid] = pr
    if not engine._meta(wd) and os.path.normcase(os.path.abspath(wd)) == os.path.normcase(os.path.abspath(
            engine.local_workdir(S.WORKROOT, video))):
        try:          # remembered like any opened file, so it's listed here (and on Home) next time
            engine._save_meta(wd, source=video, local=True, title=title, duration=info["duration"])
        except OSError:
            pass
    if remember:
        session.remember_light(wd, video, title)      # open again next time Clip Radar starts (5.0.2)
    return pid


def put_in_place(S, pid: str, out: str, spans: Optional[list] = None) -> str:
    """6.13.0: a recording exported on its own (autoexport.py) leaves the list, and its export takes its place: the
    finished video, with the segments suggested on the recording (the export is the same length, start to end), what
    was heard, its streamer, games and date. Nothing is deleted: the recording is under On this PC. spans: the flagged
    words muted in the export, masked in what was heard too (None: not known, so what was heard isn't carried over).
    Returns the export's project id, or '' when the recording has to stay: something is running on it, it was taken
    off the list, or the export is another length."""
    pr = S.projects.get(pid)
    if not listed(pr) or busy(S, pid, pr) or not os.path.isfile(out or ""):
        return ""
    video, wd = pr["video"], engine.local_workdir(S.WORKROOT, out)
    if os.path.normcase(os.path.abspath(video)) == os.path.normcase(os.path.abspath(out)):
        return ""
    if S._pid_for(wd) == pid:
        return ""
    dur = float(engine.probe(out).get("duration") or 0)
    if abs(dur - _duration(pr)) > max(3.0, dur * 0.01):
        return ""
    marked = bool(exports.long_watermark())
    carry(pr, wd, out, dur, spans, marked)
    npid = open_known(S, wd, out, pr.get("title") or "")
    np_ = S.projects[npid]
    np_["cleaned"], np_["marked"] = S._pid_for(pr["workdir"]), marked
    np_["vod_out"], np_["vod_out_duration"] = out, dur
    for k in ("vod_yt", "vod_yt_job", "vodexport_job"):
        if pr.get(k):
            np_[k] = pr[k]
    take_off(S, pid)
    return npid


def carry(pr: dict, wd: str, out: str, dur: float, spans: Optional[list], marked: bool) -> None:
    """What's known of a video, for its whole export (out, project folder wd; the same length, start to end): that it's
    the same stream, its streamer, games and date, the suggested segments, what was heard and its flagged words. spans:
    the words muted in it (None: not known, so nothing heard is carried). 6.52.0: for every export, not only the ones made
    when a stream was saved."""
    import segments
    import seglearn
    import segscan
    meta = engine._meta(pr["workdir"])
    keep = {k: meta[k] for k in ("streamer", "streamer_id", "streamer_display", "game", "games", "category", "started_at",
                                 "uploaded") if meta.get(k)}
    if not keep.get("started_at") and not keep.get("uploaded"):
        # the stream's date came from when the recording was written; the export's file is newer
        m = re.fullmatch(r"(\d+)\D(\d+)\D(\d{4})", segments.stream_date(pr))
        if m:
            keep["uploaded"] = f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
    os.makedirs(wd, exist_ok=True)
    engine._save_meta(wd, source=out, local=True, title=pr.get("title") or "", duration=round(dur, 1),
                      cleaned_from=pr["workdir"], marked=marked, **keep)
    new = {"video": out, "workdir": wd}
    sig = _sig(new)
    found = load_found(pr)
    if found:
        _write_json(_segfind_file(new), dict(found, video=sig))
    ev = seglearn.load_evidence(pr["workdir"], _sig(pr))
    if ev is not None:                      # so the segments made on it are learned from, without reading it again
        seglearn.save_evidence(wd, sig, ev)
    frames = segscan.load(pr["workdir"], _sig(pr))
    if frames is not None:
        segscan.save(wd, sig, frames)
    if spans is not None and pr.get("tx"):
        with pr["tx_lock"]:
            tx = {k: dict(v, words=mask_spoken(list(v["words"]), spans)) for k, v in pr["tx"].items()}
        listening._save_transcripts(dict(new, tx=tx, tx_lock=threading.Lock()))
    load_flags(pr)
    fl = pr["vod_flags"]
    if spans is not None and fl:            # the words still said in it
        left = [f for f in fl["flags"] if not any(a <= (f["start"] + f["end"]) / 2 <= b for a, b in spans)]
        _write_json(_flags_file(new), dict(fl, flags=left, video=sig))


def take_off(S, pid: str) -> None:
    """One video off the list, as Clear list does it: closed when it was only open here, else left open in Moments."""
    pr = S.projects.get(pid)
    if not pr:
        return
    if pr.get("light"):
        S.projects.pop(pid, None)
        session.forget_light([pr.get("workdir") or ""])
    else:
        pr["vodx_hidden"] = True
        session.hide_vodx([pr.get("workdir") or ""])


# ---------------------------------------------------------------- export settings

def _pairs(rows, duration: float, extra=None) -> list:
    """[(start, end)] or [(start, end, extra(row))] from what the screen sent: numbers, inside the video, in order."""
    out = []
    for sp in rows or []:
        try:
            a, b = float(sp[0]), float(sp[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if not (math.isfinite(a) and math.isfinite(b)):
            continue
        a, b = max(0.0, a), min(duration or b, b)
        if b - a >= 0.1:
            out.append((round(a, 3), round(b, 3)) + ((extra(sp),) if extra else ()))
    return sorted(out)


def song_source(v) -> str:
    """Which song a stretch is (5.3): a YouTube (or other web) link, or a sound or video file on this PC. "" if neither."""
    v = str(v or "").strip()[:2000]
    if not v:
        return ""
    if re.match(r"^https?://", v, re.I):
        return v
    return v if os.path.isabs(v) else ""


def _found(f) -> Optional[dict]:
    """A recognised song as the screen sends it back: {"title", "artist", "url"}, checked."""
    if not isinstance(f, dict) or not f.get("title"):
        return None
    return {"title": str(f["title"])[:200], "artist": str(f.get("artist") or "")[:200], "url": song_source(f.get("url"))}


def _songs(rows, duration: float) -> list:
    """[(start, end, source)] for the "Erase song" stretches you said the song of."""
    out = []
    for a, b, (m, src) in _pairs(rows, duration, lambda sp: (sp[2] if len(sp) > 2 else "", song_source(sp[3] if len(sp) > 3 else ""))):
        if m == "voice" and src:
            out.append((a, b, src))
    return out


def options_for(pr: dict, body: dict) -> dict:
    """clean_options for this video. An export that has the YouTube watermark on it already doesn't get it twice."""
    o = clean_options(body, _duration(pr))
    if o["marks"] and (pr.get("marked") or engine._meta(pr.get("workdir") or "").get("marked")):
        o["marks"] = []
    return o


def clean_options(body: dict, duration: float) -> dict:
    """What the Export VOD screen asked for, checked: unknown values fall back to the defaults, and
    spans are numbers inside the video, in order."""
    style = {k: v for k, v in (body.get("style") or {}).items() if k in STYLE_KEYS} if isinstance(body.get("style"), dict) else {}
    return {
        # 5.1.2: no captions by default on Export VOD and Segments: YouTube makes its own, and nothing is listened to for
        # them. 5.45.0: Segments can ask for a subtitle file ("srt") or captions drawn on the picture ("burn")
        "captions": body.get("captions") if body.get("captions") in ("srt", "burn") else "off",
        "words": body.get("words") if body.get("words") in WORD_MODES else "mute",
        # the flagged words ticked in the queue: [(start, end)]
        "word_spans": _pairs(body.get("word_spans"), duration),
        # music stretches: [(start, end, "voice" | "mute")]
        "music": _pairs(body.get("music"), duration,
                        lambda sp: sp[2] if len(sp) > 2 and sp[2] in ("voice", "mute") else "mute"),
        # 5.3: the song in an "Erase song" stretch, when you said which (a YouTube link or a file): [(start, end, source)]
        "songs": _songs(body.get("music"), duration),
        "quality": body.get("quality") if body.get("quality") in QUALITY else "balanced",
        "size": str(body.get("size")) if str(body.get("size")) in SIZES else "source",
        "whisper_model": str(body.get("whisper_model") or "small")[:40],
        "language": str(body.get("language") or "")[:10],
        "style": dict(VOD_STYLE, **style),
        "hw_encode": body.get("hw_encode", True) is not False,
        # 5.7: after erasing, what Shazam still recognises is muted, so YouTube doesn't catch it either
        "claim_check": body.get("claim_check", True) is not False,
        # 5.19.0: Settings › Watermark › On YouTube videos, with On Export VOD and Segments on: its layers
        "marks": exports.long_watermark(),
    }


def render_opts(S, o: dict, info: dict) -> render.RenderOpts:
    """A wide frame showing the whole picture: as it is for a 16:9 video, on a blurred background otherwise,
    with the captions styled as chosen on the screen."""
    sw, sh = info.get("width") or 1920, info.get("height") or 1080
    wide = abs(sw / max(1, sh) - 16 / 9) < 0.03
    scale = SIZES.get(o["size"]) or min(1.0, max(0.25, sh / 1080))
    ro = S._ropts(dict(o["style"], whisper_model=o["whisper_model"], language=o["language"]))
    return replace(ro, layout="full" if wide else "blur", aspect="16:9", track="off", punch="off",
                   captions=o["captions"] in ("burn", "both"), hw_encode=o["hw_encode"], speed="wide_" + o["quality"], scale=scale,
                   wm_marks=list(o.get("marks") or []),     # 5.19.0: the YouTube watermark, when it goes on these
                   loudness=0.0,           # a whole stream keeps its own volume; only peaks are limited
                   gain_db=float(o.get("gain_db") or 0))   # a segment made louder or quieter (Segments)


def can_copy(o: dict, info: dict) -> bool:
    """Whether the picture can go into the export untouched: nothing drawn on it, its own size, and a kind
    of video an .mp4 holds."""
    return (o["size"] == "source" and o["captions"] not in ("burn", "both") and not o.get("marks")
            and info.get("vcodec") in COPY_CODECS)


_naming: dict = {}              # file -> the job exporting to it
_naming_lock = threading.Lock()


def output_name(pr: dict, outdir: str, job: Optional[dict] = None) -> str:
    """A name no file has, nor another export going on now (6.64.0: two streams with one title both took it)."""
    # 6.56.0: "10:12 PM" as a recorded stream's name has it (10-12 PM); a ":" can't be in a file's name
    base = exports.safe(re.sub(r"(?<=\d):(?=\d)", "-", pr.get("title") or "") or os.path.splitext(os.path.basename(pr["video"]))[0] or "VOD")
    name, n = f"{base} (full VOD).mp4", 2
    with _naming_lock:
        while os.path.exists(os.path.join(outdir, name)) or \
                _naming.get(samestream.norm(os.path.join(outdir, name)), {}).get("status") == "running":
            name = f"{base} (full VOD) ({n}).mp4"
            n += 1
        if job is not None:
            _naming[samestream.norm(os.path.join(outdir, name))] = job
    return name


def replace_earlier(S, pr: dict, path: str, srt: str, log) -> tuple:
    """6.56.0: a finished export (and its subtitles) takes the place of the last one made of the same video, under that one's
    name, so its uploads and edits stay with it. Known by the project it was made from, never by its name alone: two streams
    can have one title. One that's in use stays, and the new export keeps a name of its own. Returns (path, srt)."""
    norm, outdir = samestream.norm, os.path.dirname(path)
    old = [p for p in (os.path.join(outdir, n) for n in os.listdir(outdir) if n.lower().endswith(".mp4"))
           if samestream.FULL_VOD.fullmatch(os.path.splitext(os.path.basename(p))[0]) and norm(p) not in (norm(path), norm(pr["video"]))
           and norm(str(engine._meta(engine.local_workdir(S.WORKROOT, p)).get("cleaned_from") or "")) == norm(pr["workdir"])]
    if not old:
        return path, srt
    last = max(old, key=os.path.getmtime)
    if any(norm(x.get("video") or "") == norm(last) and busy(S, pid, x) for pid, x in list(S.projects.items())):
        log(f"{os.path.basename(last)} is in use, so this export is kept beside it.")
        return path, srt
    try:
        os.replace(path, last)
    except OSError:
        log(f"{os.path.basename(last)} is open in another program, so this export is kept beside it.")
        return path, srt
    log(f"It replaced the earlier export, {os.path.basename(last)}.")
    if srt:
        try:
            os.replace(srt, os.path.splitext(last)[0] + ".srt")
            srt = os.path.splitext(last)[0] + ".srt"
        except OSError:
            log(f"The earlier subtitles are open in another program: the new ones are in {os.path.basename(srt)}.")
    return last, srt


def _heard_again(S, path: str) -> None:
    """The replaced export, when it's open here: its flagged words and what was heard are the new file's (carry wrote them)."""
    for x in list(S.projects.values()):
        if samestream.norm(x.get("video") or "") == samestream.norm(path):
            x.pop("vod_flags", None)
            if x.get("tx_lock"):
                with x["tx_lock"]:
                    x["tx"] = {}
                    listening._load_transcripts(x)


# ---------------------------------------------------------------- hearing, and the flagged words queue

def hear_all(S, pr: dict, model: str, lang: str, a: float, b: float, progress, check, step, what: str = "captions") -> list:
    """The words said from a to b (absolute times), heard a stretch at a time. YouTube's own captions
    when the video has them."""
    yt = pr.get("yt") or {}
    if yt.get("words"):
        progress(1.0)
        return ytextra.words_in(yt, a, b)
    words: list = []
    total = _duration(pr) or b
    n = max(1, int(math.ceil((b - a) / CHUNK)))
    for k in range(n):
        check()
        x, y = a + k * CHUNK, min(b, a + (k + 1) * CHUNK)
        say = f"Listening for {what} ({engine.fmt_ts(x)} to {engine.fmt_ts(y)} of {engine.fmt_ts(total)})"
        step(say)
        # 5.23.1: the bar moves while a stretch is heard (it moved once every 10 minutes of stream), and a wait for
        # another job's Whisper says so
        words += listening.ensure_words(pr, x, y, model, lang, check, progress=lambda f, k=k: (progress((k + f) / n), step(say)),
                                        waiting=lambda holder: step(listening.waiting_text(holder)))
        progress((k + 1) / n)
    listening._save_transcripts(pr)
    return words


def heard(pr: dict, model: str, lang: str, a: float, b: float) -> dict:
    """The words already heard between a and b, without listening to anything: {"words", "covered"}."""
    yt = pr.get("yt") or {}
    if yt.get("words"):
        return {"words": ytextra.words_in(yt, a, b), "covered": [[a, b]]}
    lock = pr.get("tx_lock")
    if lock is None:
        return {"words": [], "covered": []}
    with lock:
        tx = (pr.get("tx") or {}).get(f"{model}|{lang}") or {}
        words = [w for w in tx.get("words", []) if a <= w["start"] < b]
        covered = [[max(a, ca), min(b, cb)] for ca, cb in tx.get("covered", []) if cb > a and ca < b]
    return {"words": words, "covered": covered}


def find_flags(words: list, cfg: Optional[dict] = None) -> list:
    """Everything the content check flags in what's said, for the queue: [{"id", "start", "end", "text", "label",
    "cat", "severity", "context", "on"}]. on: ticked to start with (its category is one Settings › Content check
    mutes). context: the words around it, the flagged ones masked."""
    cfg = dict(cfg or safety.load_config(), enabled=True)
    muted = set(cfg.get("censor_categories") or [])
    out = []
    found = [f for f in safety.scan(words, "", "", cfg)["flags"] if f["source"] == "speech"]
    # every flagged word is masked in every context line, not only the one the line is about
    hide = {i for f in found if f["cat"] not in ("personal", "custom") for i in range(f["first"], f["last"] + 1)}
    for f in found:
        a, b = f["first"], f["last"]
        around = [safety.mask(w["word"]) if i in hide else w["word"]
                  for i, w in enumerate(words[max(0, a - 5):b + 6], max(0, a - 5))]
        out.append({"id": f"{f['start']:.2f}-{f['end']:.2f}", "start": round(float(f["start"]), 3), "end": round(float(f["end"]), 3),
                    "text": f["text"], "label": f["label"], "cat": f["cat"], "severity": f["severity"],
                    "context": " ".join(around), "on": f["cat"] in muted})
    return out


def _flags_file(pr: dict) -> str:
    return os.path.join(pr["workdir"], "vod_flags.json")


def load_flags(pr: dict) -> Optional[dict]:
    """The last flagged-words check of this video ({"flags", "at", "rules", "model", "language"}), if the video
    hasn't changed since. stale: what counts as a flag has changed in Settings since it was made."""
    if "vod_flags" not in pr:
        pr["vod_flags"] = None
        try:
            with open(_flags_file(pr), encoding="utf-8") as f:
                data = json.load(f)
            if data.get("video") == _sig(pr) and isinstance(data.get("flags"), list):
                pr["vod_flags"] = {k: data.get(k) for k in ("flags", "at", "rules", "model", "language")}
        except (OSError, ValueError, TypeError):
            pass
    fl = pr["vod_flags"]
    return dict(fl, stale=fl.get("rules") != safety.rules_sig()) if fl else None


def check_words(S, job: dict, pr: dict, model: str, lang: str) -> dict:
    """Hear the whole video and list what the content check flags in it."""
    if not (pr.get("info") or {}).get("has_audio", True):
        raise RuntimeError("This video has no sound.")
    if not whisper.whisper_available() and not (pr.get("yt") or {}).get("words"):
        raise RuntimeError("Finding flagged words needs the speech model (Whisper). Get it in Settings › Downloads and tools.")
    dur = _duration(pr)
    words = hear_all(S, pr, model, lang, 0.0, dur, S.job_progress(job, 0, 0.98), S.job_check(job), S.job_step(job), "flagged words")
    flags = find_flags(words)
    pr["vod_flags"] = {"flags": flags, "at": time.time(), "rules": safety.rules_sig(), "model": model, "language": lang}
    _write_json(_flags_file(pr), dict(pr["vod_flags"], video=_sig(pr)))
    S.job_logger(job)(f"Heard {len(words):,} words, {len(flags)} flagged.")
    return {"flags": len(flags)}


def mask_spoken(words: list, spans: list) -> list:
    """words with the ones said inside a muted span masked, so the captions don't spell out what was silenced."""
    if not spans:
        return words
    out = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        out.append(dict(w, word=safety.mask(w["word"])) if any(a <= mid <= b for a, b in spans) else w)
    return out


# ---------------------------------------------------------------- the export

FASTSTART_MAX = 600.0     # seconds: a longer export isn't written a second time to put its index at the front


def movflags(length: float) -> list:
    """+faststart (the file's index at the front) costs FFmpeg a second pass over the whole file once it's made. For a
    clip that's a moment; for a VOD it was minutes of the disk flat out, with the bar at 100% and the PC crawling
    (5.4). YouTube and players take the file either way, so a long export goes without."""
    return ["-movflags", "+faststart"] if length <= FASTSTART_MAX else []


SILENT_MAX = 90.0         # seconds FFmpeg may say nothing at all before it counts as hung (5.7.1)
FROZEN_MAX = 120.0        # seconds its position may stand still while it keeps reporting (5.7.1)
ENDING_MAX = 600.0        # seconds it may take to finish the file once it has written all of it (the faststart pass)


def _run_ffmpeg(cmd: list, cwd: str, length: float, progress, check) -> None:
    """Run FFmpeg (asked for -progress pipe:1), moving the bar and stopping when the job is cancelled. At the render
    priority (Settings › Performance: below normal, so the PC stays usable).

    5.7.1: watched from the side, the way a clip's render is (render.py, 5.4.3). Before, Stop and the stall check only
    ran when FFmpeg printed a line: an FFmpeg that hung (a wedged disk, a network drive gone, a source it choked on)
    kept an Export VOD or a Segments join at the same percent for good, and Stop did nothing. Now Stop kills it at
    once, and one that says nothing for SILENT_MAX seconds, or whose position doesn't move for FROZEN_MAX, is stopped
    and fails with that said (the caller then makes it another way where it can)."""
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace",
                         creationflags=engine.CREATE_NO_WINDOW | render.RENDER_PRIORITY[0])
    procjob.adopt(p)
    err: list = []

    def drain():
        for ln in p.stderr:
            err.append(ln)
            del err[:-80]
    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    now = time.monotonic
    seen = {"line": now(), "moved": now(), "pos": -1.0, "ended": 0.0}
    why = {"stuck": "", "cancelled": False}

    def watch():
        while p.poll() is None:
            try:
                check()
            except engine.Cancelled:
                why["cancelled"] = True
            except Exception:       # noqa: BLE001  a check that fails isn't a reason to stop the export
                pass
            t = now()
            if not why["cancelled"]:
                if seen["ended"] and t - seen["ended"] > ENDING_MAX:
                    why["stuck"] = f"FFmpeg wrote the whole file but didn't finish it within {int(ENDING_MAX)} seconds"
                elif not seen["ended"] and t - seen["line"] > SILENT_MAX:
                    why["stuck"] = f"FFmpeg said nothing for {int(SILENT_MAX)} seconds"
                elif not seen["ended"] and t - seen["moved"] > FROZEN_MAX:
                    why["stuck"] = (f"FFmpeg made no progress for {int(FROZEN_MAX)} seconds (stuck at "
                                    f"{engine.fmt_ts(max(0.0, seen['pos']))} of {engine.fmt_ts(length)})")
            if why["cancelled"] or why["stuck"]:
                try:
                    p.kill()
                except OSError:
                    pass
                return
            time.sleep(1.0)
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        for line in p.stdout:
            seen["line"] = now()
            if line.startswith("out_time_us="):
                try:
                    pos = max(0.0, int(line.split("=")[1]) / 1e6)
                except ValueError:
                    continue
                if pos > seen["pos"] + 1e-3:
                    seen["pos"], seen["moved"] = pos, now()
                if pos >= length - 0.5 and not seen["ended"]:
                    seen["ended"] = now()
                progress(min(0.999, pos / max(1.0, length)))
            elif line.startswith("progress=end"):
                seen["ended"] = seen["ended"] or now()
            try:
                check()
            except engine.Cancelled:
                why["cancelled"] = True
                p.kill()
                raise
    finally:
        p.wait()
        reader.join(timeout=5)
        watcher.join(timeout=3)
    if p.returncode != 0:
        check()             # 5.24.0: ended by Cancel (procjob.kill): cancelled, not an FFmpeg to make another way
    if why["cancelled"]:
        raise engine.Cancelled()
    if why["stuck"]:
        raise RuntimeError("ffmpeg failed:\n" + render._ffmpeg_reason("".join(err[-60:])) + "\n" + why["stuck"] + ", and was stopped.")
    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + render._ffmpeg_reason("".join(err[-60:])))


def keyframes(video: str, around: list, reach: float = 12.0) -> list:
    """The times of the picture's keyframes near each time in `around` (within `reach` seconds), sorted.
    Only those stretches of the file are read, so a six-hour VOD takes a moment, not a full pass.
    Times are the video's own (0 = where it starts), as FFmpeg's -ss takes them.

    5.7.1: ffprobe reads and prints the file's timestamps as they are, and a recording's often don't start at 0 (an
    OBS .ts or .flv, a stream recorded from the middle: 1.4 s, 10 s, hours). Those were taken as the video's own
    times, so a copied segment started on a frame that wasn't a keyframe, a second or more from where its sound did.
    Each time is also rounded up to the millisecond, never down: -ss a hair before a keyframe copies from the one
    before it, two seconds early, with the sound starting where it should (out of step by that much). Asked in
    batches, so hundreds of segments don't make a command line Windows refuses, and a probe that fails or takes too
    long is no keyframes (the segments are made the slow way), never a failed export."""
    if not around:
        return []
    zero = _start_time(video)
    times = sorted(around)
    out = set()
    for k in range(0, len(times), 150):
        iv = ",".join(f"{max(0.0, zero + t - reach):.3f}%{zero + t + reach:.3f}" for t in times[k:k + 150])
        try:
            r = procjob.run([engine.ffprobe(), "-v", "error", "-select_streams", "v:0", "-read_intervals", iv,
                                "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", video],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                               creationflags=engine.CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            continue
        for line in r.stdout.splitlines():
            bits = line.strip().split(",")
            if len(bits) >= 2 and "K" in bits[1]:
                try:
                    t = float(bits[0]) - zero
                except ValueError:
                    continue
                if math.isfinite(t) and t >= -0.0005:
                    out.add(max(0.0, math.ceil(round(t * 1000, 6)) / 1000))
    return sorted(out)


def _start_time(video: str) -> float:
    """Where the file's timestamps start (seconds; 0 when they start at 0 or it can't be read)."""
    try:
        r = procjob.run([engine.ffprobe(), "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0", video],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                           creationflags=engine.CREATE_NO_WINDOW)
        t = float((r.stdout or "0").strip().split(",")[0] or 0)
        return t if math.isfinite(t) and t > 0 else 0.0
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0.0


CUT_SLACK = 0.25          # 5.45.0: seconds more than you cut that a copied stretch after a cut may lose
SNAP_MAX = 2.5            # seconds a copied segment's edge may move to a keyframe (Twitch and YouTube: one every 2 s)


def snap_to_keyframes(stretches: list, kf: list, first_back: bool = True, most: float = SNAP_MAX) -> list:
    """Stretches [(a, b)] moved so each starts on a keyframe, for a copied picture (which can only start on one):
    the first one back to the keyframe before it (a few seconds more at the start, nothing lost), the ones after a
    cut forward to a keyframe at most CUT_SLACK after (nothing that was cut shown, next to nothing more cut). An edge that would move more
    than `most` seconds is None (the caller makes that segment the slow way instead, exactly where you set it)."""
    out = []
    for i, (a, b) in enumerate(stretches):
        before = [k for k in kf if a - most - 0.001 <= k <= a + 0.001]
        # 5.45.0: after a cut, at most CUT_SLACK more is cut. Moving to the keyframe after cut up to 2.5 s more than you
        # chose (about 1 s on Twitch): further than that, the segment is made the slow way, exactly where you cut.
        after = [k for k in kf if a - 0.001 <= k <= min(b - 0.5, a + (most if i == 0 and not first_back else CUT_SLACK))]
        k = (before[-1] if before else None) if (i == 0 and first_back) else (after[0] if after else None)
        if k is not None and b - k >= 0.5:
            out.append((k, b))
        else:
            out.append(None)
    return out


def copy_video(video: str, out_path: str, info: dict, ro: render.RenderOpts, spans: list, audio_src: str,
               progress, check, start: float = 0.0, length: float = 0.0, audio_start: float = 0.0,
               pieces: Optional[list] = None) -> None:
    """The export with the picture copied as it is and only the sound made again (muted spans, the sound with
    its music removed). Many times faster than encoding the picture: nothing is decoded but the sound.
    start, length: only that stretch (a segment, 5.1.1; start must be a keyframe). spans are times in the stretch,
    and audio_src (when there is one) starts where the stretch does.
    5.7.3: audio_start: where in audio_src the sound starts (the video's own sound under a picture made apart).
    pieces: the picture is these files one after another (made side by side), joined as they are; `video` is then
    only where the sound comes from when there's no audio_src."""
    work = os.path.dirname(os.path.abspath(out_path))
    tag = uuid.uuid4().hex[:8]
    tmp, cmd_name = f"vc_{tag}.part.mp4", f"vc_{tag}.cmd"
    length = float(length or (float(info["duration"]) - start))
    cmd = [engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-progress", "pipe:1", "-nostats"]
    lst = ""
    if pieces:
        lst = os.path.join(work, f"vc_{tag}.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for p_ in pieces:
                f.write("file '" + os.path.abspath(p_).replace("\\", "/").replace("'", r"'\''") + "'\n")
        cmd += ["-f", "concat", "-safe", "0", "-t", f"{length:.3f}", "-i", lst]
        if not audio_src and info.get("has_audio"):
            audio_src = video             # the sound from the video itself, from audio_start
    else:
        if start > 0:
            cmd += ["-ss", f"{start:.3f}"]
        cmd += ["-t", f"{length:.3f}", "-i", video]
    if audio_src:
        cmd += [*(["-ss", f"{audio_start:.3f}"] if audio_start > 0 else []), "-t", f"{length:.3f}", "-i", audio_src]
    ain = "1:a:0" if audio_src else "0:a:0"
    cmd += ["-map", "0:v:0", "-c:v", "copy"]
    if info.get("vcodec") == "hevc":
        cmd += ["-tag:v", "hvc1"]
    try:
        if info.get("has_audio"):
            tail = render.audio_filter(ro)
            if spans:
                graph, commands = render.mute_graph(spans, length, tail, ain, cmd_name)
                if commands:
                    with open(os.path.join(work, cmd_name), "w", encoding="utf-8") as f:
                        f.write(commands)
                cmd += ["-filter_complex", graph, "-map", "[a]"]
            else:
                cmd += ["-map", ain, "-af", tail]
            cmd += ["-c:a", "aac", "-b:a", f"{int(ro.abitrate)}k", "-ar", "48000"]
        cmd += [*movflags(length), "-avoid_negative_ts", "make_zero", tmp]
        _run_ffmpeg(cmd, work, length, progress, check)
        os.replace(os.path.join(work, tmp), out_path)
    finally:
        for name in (tmp, cmd_name, lst):
            if name:
                try:
                    os.remove(os.path.join(work, name))
                except OSError:
                    pass
    progress(1.0)


# ---------------------------------------------------------------- the picture, made apart (5.7.3)

PIECE_MIN = 90.0          # seconds: a picture shorter than twice this is made in one piece


def picture_pieces(length: float, ro=None) -> int:
    """How many pieces a picture of `length` seconds is made in, side by side. One FFmpeg can't keep every core busy
    (its decoding and filters run on few of them): measured on 4 cores, two halves side by side took 12.5 s where one
    FFmpeg took 15.0 s. More pieces on a PC with more cores; each at least PIECE_MIN seconds.
    6.45.0: no more than the GPU encodes at once (render.HW_SLOTS) when ro encodes on the GPU. A 16-thread PC made 4
    pieces and the 4th, finding the GPU full, was made on the CPU at a third of the speed or less, with a different
    encoder's quality: the whole picture waited for it."""
    cores = os.cpu_count() or 2
    most = 1 if cores < 4 else 2 if cores < 8 else 3 if cores < 16 else 4
    if ro is not None and _on_gpu(ro):
        most = min(most, render.HW_SLOTS)
    return max(1, min(most, int(length // PIECE_MIN)))


def _on_gpu(ro) -> bool:
    try:
        return render.video_encoder(ro)[0] not in render.CPU_ENCODERS
    except Exception:       # noqa: BLE001  no FFmpeg to ask: as before
        return False


class _Picture:
    """The picture from a for length seconds (no sound), made in n pieces side by side, each an exact number of frames,
    so they add up to the whole to the frame and the sound put on after stays in step. Started at once and left to run
    while the sound is worked on; wait() returns the pieces in order, or raises what went wrong."""

    def __init__(self, video: str, a: float, length: float, ro, info: dict, folder: str, n: int, check, log, warn):
        self.fps = render.output_fps(info, ro)
        total = max(1, int(round(length * self.fps)))
        n = max(1, min(n, total))
        self.cuts = [int(round(k * total / n)) for k in range(n + 1)]
        tag = uuid.uuid4().hex[:8]
        self.paths = [os.path.join(folder, f"pic_{tag}_{k}.mp4") for k in range(n)]
        self.done = [0.0] * n
        self.errors: list = []
        self.stopped = False
        self.on_progress = lambda: None
        self._threads = []

        def stop_check():
            if self.stopped:
                raise engine.Cancelled()
            check()

        def one(k):
            f0, f1 = self.cuts[k], self.cuts[k + 1]
            t0 = a + f0 / self.fps
            t1 = t0 + (f1 - f0) / self.fps + 2.0 / self.fps        # a frame or two over: -frames:v cuts it exact
            try:
                render.render_clip(video, t0, t1, self.paths[k], ro, title="", log=log, check=stop_check,
                                   progress=lambda f, k=k: self._moved(k, f), words=[], censor=[], audio_src="",
                                   warn=warn, faststart=False, picture_only=True, frames=f1 - f0, threads=[], wait_gpu=True)
            except BaseException as e:      # noqa: BLE001  said by wait()
                self.errors.append(e)
                self.stopped = True         # the others stop too: the picture is made the usual way instead
        for k in range(n):
            th = threading.Thread(target=procjob.bind(one), args=(k,), daemon=True)     # 5.24.0: its FFmpeg is the job's
            self._threads.append(th)
            th.start()

    def _moved(self, k: int, f: float):
        self.done[k] = max(self.done[k], min(1.0, f))
        self.on_progress()

    def fraction(self) -> float:
        return sum(self.done) / len(self.done)

    def wait(self, check) -> list:
        for th in self._threads:
            while th.is_alive():
                check()
                th.join(0.5)
        if self.errors:
            raise self.errors[0]
        return self.paths

    def stop(self):
        self.stopped = True
        for th in self._threads:
            th.join(30)
        for p_ in self.paths:
            _remove(p_)


def check_made(path: str, expect: float, want_audio: bool) -> str:
    """What's wrong with a video just made, or "" if nothing: it must be there, readable, about as long as asked
    (1% or 3 s either way), and have sound when the source does (5.7.1). Read from the file's header, so it takes a
    moment even for a six-hour export: a copy cut short (a source whose timestamps jump) or written without its
    sound is caught here, not on YouTube."""
    try:
        if os.path.getsize(path) < 1000:
            return "the file came out empty"
        info = engine.probe(path)
    except Exception as e:      # noqa: BLE001
        return "the file it made can't be read (" + ((str(e).strip().splitlines() or [type(e).__name__])[-1][:160]) + ")"
    got = float(info.get("duration") or 0)
    if expect > 0 and abs(got - expect) > max(3.0, expect * 0.01):
        return f"it came out {engine.fmt_ts(got)} long instead of {engine.fmt_ts(expect)}"
    if want_audio and not info.get("has_audio"):
        return "it came out without sound"
    return ""


def _temp_room(folder: str, seconds: float, files: int) -> None:
    """Room in the temp folder for the sound made again (FLAC, about 0.12 MB a second each), checked before an hour of
    erasing rather than failing at the end of it (5.7.1)."""
    if seconds <= 0 or files <= 0:
        return
    need = seconds * 0.13e6 * files + 300e6
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        return
    if free < need:
        raise OSError(28, f"No space left on device for the sound being made again in {folder} "
                          f"({free // 1_000_000} MB free, about {int(need // 1_000_000)} MB needed). "
                          "Free some space, or move the temp folder in Settings › Storage")


def plan_range(info: dict, o: dict, ro, length: float, voice: list, known: list, claim: bool, copying: bool,
               n_pieces: int, apart: bool) -> dict:
    """How long making `length` seconds with these choices should take on this PC, step by step (exporteta.plan),
    with "key": the render speed it was looked up by."""
    enc = render.video_encoder(ro)[0] if not copying else ""
    fps = render.output_fps(info, ro)
    out_h = int(round((info.get("height") or 1080) * (ro.scale or 1.0)))
    erase_s = sum(y - x for x, y in voice)
    known_s = sum(y - x for x, y, *_ in known)
    p = exporteta.plan(length=length, info=info, copying=copying, size=o.get("size", "source"), quality=o.get("quality", "balanced"),
                       encoder=enc, out_h=out_h, fps=fps, erase_s=erase_s, known_s=known_s,
                       claim_s=(erase_s + known_s) if claim else 0.0, separate=claim and can_erase() and songerase.available(),
                       pieces=max(1, n_pieces), together=apart and bool(voice or known or claim),
                       copyable=info.get("vcodec") in COPY_CODECS, bps=info.get("bps") or 0.0)
    p["key"] = exporteta.render_key(enc or "cpu", out_h, fps, o.get("quality", "balanced"))
    return p


def _bytes_per_second(video: str) -> float:
    """The file's size over its length: how much a copied picture has to read for each second (5.45.0)."""
    try:
        d = float(engine.probe(video).get("duration") or 0)
        return os.path.getsize(video) / d if d > 0 else 0.0
    except (OSError, RuntimeError):
        return 0.0


def _basis(plan: dict) -> str:
    return "Time left from " + plan["basis"][0] + ", then from how fast each step is going."


def _sound_parts(o: dict, a: float, b: float, has_audio: bool) -> tuple:
    """(voice, known) from a to b: the Erase song stretches the eraser model does, and those whose song is known."""
    voice = [(x, y) for x, y, m in o["music"] if m == "voice" and y > a and x < b] if has_audio else []
    known = [(x, y, src) for x, y, src in o.get("songs") or [] if y > a and x < b] if has_audio else []
    voice = [(x, y) for x, y in voice if not any(p <= x + 0.01 and y - 0.01 <= q for p, q, _ in known)]
    clip = lambda x, y: (max(x, a), min(y, b))          # noqa: E731
    return [clip(x, y) for x, y in voice], [(*clip(x, y), s) for x, y, s in known]


def estimate(S, pr: dict, o: dict, a: float, b: float, whole: bool = True, part: bool = False, copy: bool = False) -> dict:
    """The plan for one export (or one Segments stretch) before it starts, made the way render_range will make it."""
    info = dict(engine.probe(pr["video"]), bps=_bytes_per_second(pr["video"]))
    ro = render_opts(S, o, info)
    voice, known = _sound_parts(o, a, b, bool(info.get("has_audio")))
    claim = bool((voice or known) and o.get("claim_check", True) and _can_recognise())
    copying = whole and can_copy(o, info) and (not part or copy)
    n = picture_pieces(b - a, ro) if not copying else 0
    return plan_range(info, o, ro, b - a, voice, known, claim, copying, n, bool(n and (n > 1 or voice or known or claim)))


def render_range(S, job: dict, pr: dict, o: dict, a: float, b: float, path: str, whole: bool,
                 part: bool = False, band: tuple = (0.0, 1.0), label: str = "", words: Optional[list] = None,
                 copy: bool = False, keep_models: bool = False) -> dict:
    """Make the video from a to b with everything the screen chose. whole: the real export (the picture is
    copied when it can be, a subtitle file is written); otherwise the exact preview of a few seconds.
    part: one stretch of a Segments export, at full quality but never copied (a copied picture can only
    start on a keyframe, so the stretches wouldn't meet where they should). band: the share of the job's bar
    this takes, label: put before each step ("Part 2 of 5: "). words: the captions to use (absolute times)
    instead of hearing them, for captions edited by hand."""
    log, check = S.job_logger(job), S.job_check(job)
    step = (lambda m: S.job_step(job)(label + m)) if label else S.job_step(job)
    lo, hi = band
    bar = lambda x, y: S.job_progress(job, lo + x * (hi - lo), lo + y * (hi - lo))      # noqa: E731
    video = pr["video"]
    info = engine.probe(video)
    length = b - a
    ro = render_opts(S, o, info)
    if not whole and not part:
        ro = replace(ro, speed="fast", crf=28, scale=min(ro.scale, SIZES["720"]))
    has_audio = bool(info.get("has_audio"))
    voice = [(x, y) for x, y, m in o["music"] if m == "voice" and y > a and x < b] if has_audio else []
    # 5.3: the stretches whose song is known (recognised, or named by you): that recording is taken out exactly, the way
    # YouTube Studio's Erase song does it; the eraser model does the rest, and any part where the recording wasn't heard
    known = [(x, y, src) for x, y, src in o.get("songs") or [] if y > a and x < b] if has_audio else []
    voice = [(x, y) for x, y in voice if not any(p <= x + 0.01 and y - 0.01 <= q for p, q, _ in known)]
    hush = [(x, y) for x, y, m in o["music"] if m == "mute" and y > a and x < b] if has_audio else []
    told = [(x, y) for x, y in o["word_spans"] if y > a and x < b] if has_audio else []
    if voice and not can_erase():
        raise RuntimeError("Erase song needs the song eraser. Get it in Settings › Downloads and tools, "
                           "or set those stretches to Mute all sound.")
    # the bar: listening (only when captions are on), taking the music out, then the picture
    given = words is not None
    need_words = o["captions"] != "off" and has_audio and not given
    # a Segments part is copied too when its start was moved onto a keyframe for it (copy=True, 5.1.1)
    copying = whole and can_copy(o, info) and (not part or copy)
    w_hear = 0.45 if need_words else 0.0
    claim = bool((voice or known) and (whole or part) and o.get("claim_check", True) and _can_recognise())
    words = [w for w in (words or []) if a <= w["start"] < b] if given and o["captions"] != "off" else []
    if (whole or part) and (need_words or not copying):
        # 6.20.0: like a queued clip, before it starts (each stretch of a Segments export). Copying a picture isn't heavy work.
        gamehold.wait(check, lambda what: step(f"Waiting for {what}"))
    if need_words:
        if not whisper.whisper_available() and not (pr.get("yt") or {}).get("words"):
            log("Captions skipped: the speech model (Whisper) isn't installed.")
            _warn(job, "Exported without captions: the speech model (Whisper) isn't installed.")
        else:
            words = hear_all(S, pr, o["whisper_model"], o["language"], a, b, bar(0, w_hear), check, step)
            log(f"Heard {len(words):,} words.")
    words = exports.replace_words(words, exports.load().get("replace")) if words else words
    words = mask_spoken(words, told)
    if told:
        log(f"{'Bleeping' if o['words'] == 'bleep' else 'Muting'} {len(told)} flagged word{'s' if len(told) != 1 else ''}.")
    rel = lambda x, y: (max(0.0, x - a), min(length, y - a))          # noqa: E731  the video's time -> this file's
    spans = [(*rel(x, y), o["words"]) for x, y in told] + [(*rel(x, y), "mute") for x, y in hush]
    if hush:
        log(f"Muting {len(hush)} stretch{'es' if len(hush) != 1 else ''} of music ({engine.fmt_ts(sum(y - x for x, y in hush))}).")
    tmpdir = locations.temp_dir(os.path.basename(pr["workdir"]), "vodexport")
    os.makedirs(tmpdir, exist_ok=True)
    if voice or known:
        _temp_room(tmpdir, length, (1 if known else 0) + (1 if voice or can_erase() else 0))
    audio_src = ""
    known_src = ""
    voice_src = ""
    erased_voice = False
    # 5.7.3: a picture that's made again is made apart from the sound, in pieces side by side, starting now: while the
    # songs are erased, not after (the two took one after the other, the CPU half idle through each), and with every
    # core busy. The sound is put on it at the end, without making the picture again.
    sound_work = bool(voice or known or claim)
    n_pieces = picture_pieces(length, ro) if (whole or part) and not copying else 0
    apart = bool(n_pieces and (n_pieces > 1 or sound_work))
    # 5.7.4: how long each step should take here, followed as it runs: the time left, and what's holding it back
    plan = plan_range(info, o, ro, length, voice, known, claim, copying, n_pieces, apart)
    tr = exporteta.Tracker(job, plan["steps"], plan["together"], S.job_progress(job, lo, hi), basis=_basis(plan),
                           held=plan["held"], set_eta=not part)
    if not part and plan["held"]:
        log("This export: about " + exporteta._fmt(plan["seconds"]) + ". " + " ".join(plan["held"]))
    pic = None
    if apart:
        pic = _Picture(video, a, length, ro, info, tmpdir, n_pieces, check, log, lambda m: _warn(job, m))
        to_pic = tr.step("picture")
        made = pic
        pic.on_progress = lambda: to_pic(made.fraction())
        log(f"The picture is made at the same time as the sound, in {n_pieces} piece{'s' if n_pieces != 1 else ''} side by side.")
    try:
        if known:
            import songref
            total = sum(min(y, b) - max(x, a) for x, y, _ in known)
            step(f"Taking the recognised songs out of {engine.fmt_ts(total)}")
            known_src = os.path.join(tmpdir, f"known_{uuid.uuid4().hex[:8]}.flac")
            t0 = time.time()
            try:
                got = songref.erase_known(video, known, known_src, a, length, locations.temp_dir("songs"),
                                          progress=tr.step("known"), check=check, log=log)
            except engine.Cancelled:
                raise
            except Exception as e:       # noqa: BLE001  5.7.1: the eraser model or muting does it instead, not a failed export
                if _disk_full(e):
                    raise
                log(f"Couldn't take the recognised songs out ({_reason(e)}).")
                _remove(known_src)
                known_src = ""
                got = {"missed": [(x, y) for x, y, _ in known]}
                known = []
            else:
                log(f"Known songs taken out in {engine.fmt_ts(time.time() - t0)}.")
                audio_src = known_src
                exporteta.learn("vodknown", "", total, time.time() - t0)
            tr.done("known")
            left = [(max(p, a), min(q, b)) for p, q in got["missed"] if min(q, b) - max(p, a) >= 0.5]
            if left and can_erase():        # where the recording wasn't heard, the eraser model does it
                voice = sorted(voice + left)
                log(f"The recording wasn't heard in {len(left)} part{'s' if len(left) != 1 else ''}: the eraser model does "
                    + ", ".join(f"{engine.fmt_ts(p)}-{engine.fmt_ts(q)}" for p, q in left[:6]) + ".")
            elif left:
                # 5.7.1: muted rather than left as they were: you asked for the song to go, and without the eraser model
                # muting is the only way it does (as Segments already did for Erase song without the model)
                spans += [(*rel(p, q), "mute") for p, q in left]
                _warn(job, "The song couldn't be taken out of " + ", ".join(f"{engine.fmt_ts(p)}-{engine.fmt_ts(q)}" for p, q in left[:4])
                      + (f" and {len(left) - 4} more" if len(left) > 4 else "")
                      + ", so those parts are muted. Get the song eraser in Settings › Downloads and tools to keep the talking there.")
        if voice:
            total = sum(y - x for x, y in voice)
            eraser = songerase.available()
            step(f"Erasing songs from {engine.fmt_ts(total)}" if eraser else f"Taking the music out of {engine.fmt_ts(total)} (voices stay)")
            voice_src = os.path.join(tmpdir, f"voice_{uuid.uuid4().hex[:8]}.flac")
            t0, held = time.time(), gamehold.held[0]
            fn = songerase.erase if eraser else voicekeep.keep_voice
            # it may have grown: parts the recording wasn't heard in (5.7.8: grow, not set on the plan alone, which failed
            # the eraser's first move; and at the card's speed when it runs there)
            if eraser and songerase.needs_trial():
                # 5.7.6: said, since the bar stands still while it happens (it looked stuck)
                step("Trying the song eraser on the graphics card (once, up to a minute or two)")
                log("Trying the song eraser on the graphics card: it's used if it works and is quicker than the processor.")
            if eraser:
                # 5.23.1: placed before the estimate, so the estimate is for where it runs; and a run on the processor on
                # a PC whose card has done it says why, and how much longer (69 min against 5 went unexplained)
                try:
                    songerase.prepare()
                except engine.Cancelled:
                    raise
                except Exception:       # noqa: BLE001  the erase below fails the same way, and that's handled there
                    pass
                slow = songerase.slow_note(total)
                if slow:
                    log(slow)
                    _warn(job, slow)
                elif songerase.status().get("shared"):
                    log(f"The song eraser shares the graphics card with {songerase.status()['shared']}: a little slower than "
                        "with the card to itself, far quicker than the processor.")
                step(f"Erasing songs from {engine.fmt_ts(total)}" + (" on the processor (slower: see the note)" if slow else ""))
            blk = exporteta._eraser_block() if eraser else None
            tr.grow("erase", total / (10.0 / blk if blk else exporteta.rate("voderase")[0]))
            to_erase = tr.step("erase")
            # 5.23.0: the model takes one stretch at a time: the other one waiting says so
            doing = f"Erasing songs from {engine.fmt_ts(total)}" if eraser else f"Taking the music out of {engine.fmt_ts(total)} (voices stay)"
            wait_model = lambda on: step((("Waiting for the song eraser" if eraser else "Waiting for the music remover")   # noqa: E731
                                          + ": another segment is using it, one at a time") if on is True
                                         else f"Waiting for {on}" if on else doing)
            try:
                if known_src:       # on top of the sound the named songs were already taken out of
                    got = fn(known_src, [rel(x, y) for x, y in voice], voice_src, start=0.0, length=0.0,
                             progress=to_erase, check=check, waiting=wait_model)
                else:
                    got = fn(video, [rel(x, y) for x, y in voice], voice_src, start=a, length=0.0 if whole and not part else length,
                             progress=to_erase, check=check, waiting=wait_model)
                if not os.path.isfile(voice_src) or os.path.getsize(voice_src) < 100:
                    raise RuntimeError("it made no sound")
            except engine.Cancelled:
                raise
            except Exception as e:       # noqa: BLE001  5.7.1: muted instead, so the export still can't be claimed there
                if _disk_full(e):
                    raise
                _remove(voice_src)
                voice_src = ""
                spans += [(*rel(x, y), "mute") for x, y in voice]
                log(f"The song eraser failed ({_reason(e)}): {len(voice)} stretch{'es' if len(voice) != 1 else ''} muted instead.")
                _warn(job, f"The song eraser failed ({_reason(e)}), so the {len(voice)} Erase song stretch{'es' if len(voice) != 1 else ''} "
                           f"({engine.fmt_ts(total)}) {'are' if len(voice) != 1 else 'is'} muted instead: YouTube won't catch them, "
                           "but the talking there is muted too.")
            else:
                audio_src = voice_src
                erased_voice = True
                if eraser:
                    where = songerase.status()
                    if gamehold.held[0] != held:            # 6.18.2: it waited for a game, so this isn't its speed
                        pass
                    elif where.get("where") == "cpu":       # the graphics card's speed is kept by songerase itself
                        exporteta.learn("voderase", "", total, time.time() - t0)
                    elif where.get("where") == "gpu":       # and on real exports (5.45.0)
                        exporteta.learn("voderase", "gpu", total, time.time() - t0)
                    log(f"The song eraser ran on the {'graphics card' if where.get('where') == 'gpu' else 'processor'}"
                        + (f" ({where['why']})" if where.get("why") else "") + ".")
                    if where.get("note"):
                        _warn(job, where["note"])
                log(f"{'Songs erased' if eraser else 'Music removed, voices kept,'} in {len(voice)} stretch{'es' if len(voice) != 1 else ''} "
                    f"({engine.fmt_ts(total)}) in {engine.fmt_ts(time.time() - t0)}, {got['blocks']} blocks through the model.")
            tr.done("erase")
        if claim and audio_src:
            # 5.7: would YouTube still catch it? The erased sound heard again, as Content ID would hear it; what's still
            # recognised is muted in those seconds, and the export says where
            import songid
            import songref as _sr
            step("Checking YouTube won't still hear the songs")
            erased = sorted(([rel(x, y) for x, y in voice] if erased_voice else []) + [rel(x, y) for x, y, _ in known])
            src_ = audio_src
            t_claim, held = time.time(), gamehold.held[0]
            checking = "Checking YouTube won't still hear the songs"
            # 5.8.4: said when it starts (issue 139: an export on 11/23 logged nothing for its check at all, so whether it
            # ran couldn't be told afterwards)
            log(f"Checking YouTube won't still hear the songs in {engine.fmt_ts(sum(q - p for p, q in erased))} of erased sound...")
            unsure: list = []
            try:
                sep = can_erase() and songerase.available()
                was = songerase.status().get("where")
                left = songid.still_heard(lambda t, n: _sr.read(src_, t, n), erased, check, tr.step("claim"), separate=sep,
                                          waiting=lambda what: step(f"Waiting for {what}" if what else checking), missed=unsure)
                ran = songerase.status().get("where")
                # not when it waited for a game or for Shazam, or the model moved partway: that isn't its speed
                if gamehold.held[0] == held and not unsure and (not sep or (ran and was in ("", ran))):
                    exporteta.learn(exporteta.CLAIM_KEY, exporteta.claim_key(sep, ran == "gpu"), sum(q - p for p, q in erased),
                                    time.time() - t_claim)
            except engine.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001  5.7.1: the check is a safety net; it failing isn't a failed export
                left = []
                log(f"Couldn't check whether the songs are still recognisable ({_reason(e)}).")
                _warn(job, "The check that YouTube won't still hear the songs couldn't run this time "
                           f"({_reason(e)}); the songs were erased as usual.")
            else:
                if unsure:
                    parts = ", ".join(f"{engine.fmt_ts(a + p)}-{engine.fmt_ts(a + q)}" for p, q in unsure)
                    log(f"Couldn't be checked, no answer after a second try: {parts}.")
                    _warn(job, f"{len(unsure)} part{'s' if len(unsure) != 1 else ''} of the erased songs couldn't be checked: "
                               + ", ".join(parts.split(", ")[:5]) + (f" and {len(unsure) - 5} more (all in the log)" if len(unsure) > 5 else "")
                               + ". The songs were erased there as usual, but may still be recognisable.")
                if not left and not unsure:
                    log(f"Checked in {engine.fmt_ts(time.time() - t_claim)}: none of the erased songs is recognisable any more.")
            if left:
                spans += [(p, q, "mute") for p, q, _ in left]
                where = ", ".join(f"{engine.fmt_ts(a + p)}" for p, q, _ in left[:5]) + (f" and {len(left) - 5} more" if len(left) > 5 else "")
                log(f"Still recognisable after erasing ({left[0][2]}) at {where}: muted there, {engine.fmt_ts(sum(q - p for p, q, _ in left))} in all.")
                _warn(job, f"A song was still recognisable after erasing in {len(left)} place{'s' if len(left) != 1 else ''} "
                           f"({where}): those seconds are muted, so YouTube won't catch them.")
        tr.done("claim")
        prog = tr.step("picture")
        t_pic = time.time()
        if pic:
            step(("Rendering" if part else "Rendering the whole video") + " (the picture)")
            try:
                pieces = pic.wait(check)
                step("Putting the picture and the sound together")
                pinfo = dict(info, vcodec=engine.probe(pieces[0]).get("vcodec", "h264"))
                tr.done("picture")
                if not sound_work and not part:      # 5.23.0: a Segments stretch shares the PC with another: not this PC's speed
                    exporteta.learn("vodrender", plan["key"], length, time.time() - t_pic)
                copy_video(video, path, pinfo, ro, spans, audio_src, tr.step("join"), check,
                           length=length, audio_start=0.0 if audio_src else a, pieces=pieces)
                bad = check_made(path, length, has_audio)
                if bad:
                    _remove(path)
                    raise RuntimeError(bad)
                copying = False
            except engine.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001  made the usual way instead
                if _disk_full(e):
                    raise
                _remove(path)
                log(f"Making the picture apart didn't work ({_reason(e)}): making the video the usual way.")
                pic.stop()
                pic = None
                tr.restart("picture", plan_range(info, o, ro, length, [], [], False, False, 1, False)["steps"]["picture"])
                prog = tr.step("picture")
            else:
                pic.stop()          # the pieces aren't needed any more
                pic = "made"
        if copying:
            step("Copying the picture, making the sound")
            log("The picture is copied as it is (no burned-in captions, the video's own size).")
            try:
                copy_video(video, path, info, ro, spans, audio_src, prog, check,
                           start=a if part else 0.0, length=length if part else 0.0)
                bad = check_made(path, length, has_audio)
                if bad:
                    _remove(path)
                    raise RuntimeError(bad)
                if not part:
                    exporteta.learn("vodcopy", "", length, time.time() - t_pic)
                    exporteta.learn_copy(length * _bytes_per_second(video), time.time() - t_pic)
                tr.done("picture")
            except engine.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001  5.7.1: made the slow way instead of failing the export
                if _disk_full(e):
                    raise
                _remove(path)
                copying = False
                log(f"Copying the picture didn't work ({_reason(e)}): making the video again instead.")
                tr.restart("picture", plan_range(info, o, ro, length, [], [], False, False, 1, False)["steps"]["picture"])
                prog = tr.step("picture")
                step(("Rendering" if part else "Rendering the whole video") + " (the picture couldn't be copied)")
        if not copying and pic != "made":
            if not (whole and can_copy(o, info) and (not part or copy)):
                step("Rendering" if part else "Rendering the whole video" if whole else "Rendering the preview")
            burn = [dict(w, start=w["start"] - a, end=w["end"] - a) for w in words] if ro.captions else []
            render.render_clip(video, a, b, path, ro, title="", log=log, progress=prog, check=check,
                               words=burn, censor=spans, censor_mode="mute", audio_src=audio_src,
                               warn=lambda m: _warn(job, m), faststart=length <= FASTSTART_MAX,
                               threads=[] if whole or part else None)       # 5.7.3: an export uses every core
            if whole or part:
                bad = check_made(path, length, has_audio)
                if bad:
                    log(f"Made, but {bad}.")
                    _warn(job, f"The video was made, but {bad}. Watch it through before you upload it.")
                if not sound_work and not part:      # timed alone (alongside the songs being erased, or another Segments
                    exporteta.learn("vodrender", plan["key"], length, time.time() - t_pic)     # stretch, it shares the PC)
            tr.done("picture")
        tr.done("join")
    finally:
        if isinstance(pic, _Picture):
            pic.stop()
        for f in {audio_src, known_src, voice_src} - {""}:
            _remove(f)
        if voice and not keep_models:      # Segments lets go of them once, when every stretch is made
            voicekeep.release()
            songerase.release()
    return {"words": words, "ro": ro, "copied": copying, "muted_words": len(told), "muted_music": len(hush),
            "voice_music": len(voice), "known_songs": len(known)}


def _remove(f: str) -> None:
    try:
        os.remove(f)
    except OSError:
        pass


def _disk_full(e: BaseException) -> bool:
    """A full disk: making it another way would fail the same, so the export fails and says so."""
    return getattr(e, "errno", None) in (28, 112) or "No space left" in str(e) or "There is not enough space" in str(e)


def _reason(e: BaseException) -> str:
    """An error's last line, short, for the log and the export's warning."""
    lines = [ln.strip() for ln in str(e).strip().splitlines() if ln.strip() and ln.strip() != "ffmpeg failed:"]
    return (lines[-1] if lines else type(e).__name__)[:200]


def _warn(job: dict, m: str) -> None:
    """Add to the export's warning (5.7.1: each warning used to replace the one before, so only the last was shown)."""
    m = (m or "").strip()
    if not m:
        return
    have = job.get("warning") or ""
    if m not in have:
        job["warning"] = (have + " " + m).strip() if have else m


def run_export(S, job: dict, pid: str, o: dict) -> dict:
    pr = S.projects[pid]
    video = pr["video"]
    if not os.path.exists(video):
        raise RuntimeError("This video's file was deleted, so it can't be exported.")
    info = engine.probe(video)
    dur = float(info.get("duration") or _duration(pr))
    if dur <= 0:
        raise RuntimeError("Couldn't read the video's length.")
    outdir = locations.exported_dir()      # Settings › Storage › VODs › Exported VODs: apart from the clips (5.0), and
    os.makedirs(outdir, exist_ok=True)     # from the streams recorded live (5.33.0)
    render_queue._validate_render({"id": job["id"], "start": 0.0, "end": dur}, pr, outdir)
    if can_copy(o, info):
        try:
            need = os.path.getsize(video) + 200e6
            if shutil.disk_usage(outdir).free < need:
                raise OSError(28, f"No space left on device (about {int(need // 1_000_000)} MB needed)")
        except FileNotFoundError:
            pass
    else:
        render_queue._check_space(outdir, dur * render_opts(S, o, info).scale * 0.5)   # a wide frame at stream bitrates
    name = output_name(pr, outdir, job)
    path = os.path.join(outdir, name)
    t0 = time.time()
    r = render_range(S, job, pr, o, 0.0, dur, path, whole=True)
    srt = ""
    if o["captions"] in ("srt", "both") and r["words"]:
        srt = os.path.splitext(path)[0] + ".srt"
        render.write_srt(r["words"], r["ro"], srt, dur)
    took = time.time() - t0
    path, srt = replace_earlier(S, pr, path, srt, S.job_logger(job))
    name = os.path.basename(path)
    S.job_logger(job)(f"Saved {name} in {engine.fmt_ts(took)}.")
    pr["vod_out"] = path
    pr["vod_out_duration"] = dur
    pr.pop("vod_trimmed", None)
    pr.pop("vod_trim_job", None)
    pr.pop("vod_yt", None)
    try:
        carry(pr, engine.local_workdir(S.WORKROOT, path), path, dur, o["word_spans"], bool(o["marks"]))
    except Exception:       # noqa: BLE001  the export is made all the same
        import errorlog
        errorlog.exc("vodexport:carry")
    _heard_again(S, path)
    _link_live(S, pr, video, path, dur)
    return {"path": path, "name": name, "folder": outdir, "srt": os.path.basename(srt) if srt else "",
            "muted_words": r["muted_words"], "muted_music": r["muted_music"], "voice_music": r["voice_music"],
            "copied": r["copied"], "took": round(took, 1), "captions": bool(r["words"]) and o["captions"] != "off",
            "warning": job.get("warning", "")}


def trim_source(pr: dict) -> str:
    """The current cleaned export, or an already exported file reopened from the Exported VODs folder."""
    made = pr.get("vod_out") or ""
    if made and os.path.isfile(made):
        return made
    video = pr.get("video") or ""
    if not video:
        return ""
    root = os.path.normcase(os.path.abspath(locations.exported_dir()))
    candidate = os.path.normcase(os.path.abspath(video))
    return video if candidate.startswith(root + os.sep) and os.path.isfile(video) else ""


def trim_plan(cuts, duration: float) -> list:
    """Complement of valid, merged cut ranges, in the source export's actual time base."""
    if not isinstance(cuts, list) or not cuts or len(cuts) > 100:
        raise ValueError("Mark between 1 and 100 stretches to cut out.")
    valid = []
    for row in cuts:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ValueError("Each cut needs a start and end time.")
        try:
            a, b = (float(t) for t in row)
        except (TypeError, ValueError):
            raise ValueError("Cut times must be numbers.") from None
        if not (math.isfinite(a) and math.isfinite(b) and 0 <= a < b <= duration + 0.001 and b - a >= 0.0995):
            raise ValueError("Every cut must be at least 0.1 seconds and inside the video.")
        valid.append((round(a, 3), min(duration, round(b, 3))))
    valid.sort()
    kept, at = [], 0.0
    for a, b in valid:
        if a > at:
            kept.append((at, a))
        at = max(at, b)
    if at < duration:
        kept.append((at, duration))
    if sum(b - a for a, b in kept) < 1 or any(b - a < 0.1 for a, b in kept):
        raise ValueError("Leave at least a second of video, with at least 0.1 seconds between cuts.")
    return kept


def run_trim(S, job: dict, pid: str, source: str, cuts: list) -> dict:
    """Cut the already cleaned file. No music scan, speech model or repeated watermark pass."""
    import segments
    import smarttrim
    pr = S.projects[pid]
    info = engine.probe(source)
    duration = float(info.get("duration") or 0)
    kept = trim_plan(cuts, duration)
    length = sum(b - a for a, b in kept)
    outdir = locations.exported_dir()
    os.makedirs(outdir, exist_ok=True)
    name = segments._out_name(os.path.splitext(os.path.basename(source))[0] + " (trimmed)", outdir)
    out = os.path.join(outdir, name)
    check, step = S.job_check(job), S.job_step(job)
    progress = S.job_progress(job, 0.0, 0.85)
    step("Checking cut points")
    edges = sorted({t for a, b in kept for t in (a, b) if 0.001 < t < duration - 0.001})
    keys = keyframes(source, edges) if info.get("vcodec") in COPY_CODECS else []
    copying = info.get("vcodec") in COPY_CODECS and all(any(abs(t - k) <= 0.001 for k in keys) for t in edges)
    started = time.monotonic()
    if shutil.disk_usage(outdir).free < os.path.getsize(source) * (length / duration) * 2 + 100_000_000 and info.get("vcodec") in COPY_CODECS:
        raise RuntimeError("Free up space for the trimmed copy in Settings › Storage, then retry.")
    made = None
    with tempfile.TemporaryDirectory(prefix="vc_trim_", dir=outdir) as tmp:
        modes = (["smart"] if info.get("vcodec") in COPY_CODECS else []) + (["copy"] if copying else []) + ["encode"]
        for mode in modes:
            copy = mode == "copy"
            parts = []
            final = os.path.join(tmp, "trimmed.mp4")
            elapsed = 0.0
            encoded_seconds, copied_seconds = None, None
            try:
                if mode == "smart":
                    with tempfile.TemporaryDirectory(prefix="edges_", dir=tmp) as work:
                        encoded_seconds, copied_seconds = smarttrim.make(source, kept, keys, _start_time(source), info, work, final,
                                                                          _run_ffmpeg, movflags, S.job_progress(job, 0.0, 0.98), check, step)
                    copy = encoded_seconds == 0
                else:
                    for i, (a, b) in enumerate(kept):
                        check()
                        step(f"{'Copying cleaned video' if copy else 'Encoding kept video'} · part {i + 1} of {len(kept)}")
                        part = os.path.join(tmp, f"part_{i:03d}.mp4")
                        encoder = ["-c:v", "copy"] if copy else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-threads", str(min(4, os.cpu_count() or 2)), "-pix_fmt", "yuv420p"]
                        if copy and info.get("vcodec") == "hevc":
                            encoder += ["-tag:v", "hvc1"]
                        cmd = [engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-progress", "pipe:1", "-nostats",
                               "-ss", f"{a:.3f}", "-i", source, "-t", f"{b-a:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
                               *encoder, "-c:a", "aac", "-b:a", "256k", "-avoid_negative_ts", "make_zero", *movflags(b-a), part]
                        _run_ffmpeg(cmd, tmp, b-a, lambda f, at=elapsed, d=b-a: progress((at+f*d)/length), check)
                        elapsed += b - a
                        parts.append(part)
                    step("Joining the kept parts")
                    if len(parts) == 1:
                        os.replace(parts[0], final)
                    else:
                        segments.join(parts, final, check, length, S.job_progress(job, 0.85, 0.98), step,
                                      warn=lambda m: S.job_logger(job)(m))
                    if not copy:
                        encoded_seconds, copied_seconds = length, 0.0
                bad = check_made(final, length, bool(info.get("has_audio")))
                result_info = engine.probe(final) if not bad else {}
                actual = float(result_info.get("duration") or 0)
                if bad or abs(actual - length) > max(0.35, len(kept) * 0.12):
                    raise RuntimeError(bad or "The cut video came out with the wrong duration.")
                if (result_info.get("width"), result_info.get("height")) != (info.get("width"), info.get("height")):
                    raise RuntimeError("The cut video came out at a different size.")
                check()
                if trim_source(pr) != source:
                    raise RuntimeError("The exported video changed while cutting. Open the latest export and retry.")
                # Reserve the name without overwriting another export, even if a second trim finished first.
                while True:
                    try:
                        with open(out, "xb"):
                            pass
                        break
                    except FileExistsError:
                        name = segments._out_name(os.path.splitext(os.path.basename(source))[0] + " (trimmed)", outdir)
                        out = os.path.join(outdir, name)
                try:
                    os.replace(final, out)
                except OSError:
                    _remove(out)
                    raise
                made = (actual, copy, encoded_seconds, copied_seconds)
                break
            except engine.Cancelled:
                raise
            except (OSError, RuntimeError, ValueError, KeyError, StopIteration, ZeroDivisionError) as e:
                if mode == "encode" or _disk_full(e):
                    raise
                S.job_logger(job)(f"Fast picture copying could not be used ({str(e)[:200]}). Trying the regular exact-cut path.")
            finally:
                for part in parts:
                    _remove(part)
                _remove(final)
    actual, copied, encoded_seconds, copied_seconds = made
    pr["vod_out"], pr["vod_out_duration"] = out, actual
    pr["vod_trimmed"] = True
    pr.pop("vod_yt", None)
    S.job_progress(job, 0.98, 1.0)(1.0)
    result = {"path": out, "name": name, "folder": outdir, "length": round(actual, 1),
              "cut_seconds": round(duration - length, 1), "copied": copied, "took": round(time.monotonic() - started, 1)}
    if encoded_seconds is not None:
        result.update(encoded_seconds=round(encoded_seconds, 3), copied_seconds=round(copied_seconds, 3))
    return result


def start_trim(S, pid: str, body: dict) -> dict:
    pr = S.projects[pid]
    old = _busy(S, pr, "vod_trim_job")
    if old:
        return old
    if _busy(S, pr, "vodexport_job") or _busy(S, pr, "vod_yt_job"):
        raise RuntimeError("Wait for the current export or upload to finish first.")
    source = trim_source(pr)
    if not source or os.path.basename(source) != body.get("source_name"):
        raise RuntimeError("The exported video changed or is missing. Open it again before cutting.")
    cuts = body.get("cuts")
    trim_plan(cuts, float(engine.probe(source).get("duration") or 0))
    return _start(S, pid, "vod_trim_job", "vodtrim", lambda job: run_trim(S, job, pid, source, cuts))


def _link_live(S, pr: dict, video: str, path: str, dur: float) -> None:
    """5.17.0: an export of a stream saved while it was live keeps its link to the live session, so opening the export
    brings back the moments found live, as opening the recording does (the whole stream, start to end: same times)."""
    try:
        live_dir = S._live_dir_for(pr["workdir"], video, dur)
        if live_dir:
            wd = engine.local_workdir(S.WORKROOT, path)
            os.makedirs(wd, exist_ok=True)
            engine._save_meta(wd, source=path, local=True, title=pr.get("title", ""),
                              duration=round(dur, 1), recorded_live=True, live_dir=live_dir,
                              vod_gaps=engine._meta(pr["workdir"]).get("vod_gaps") or [])
    except Exception:
        import errorlog
        errorlog.exc("vodexport:live-link")


def run_preview(S, job: dict, pid: str, o: dict, at: float) -> dict:
    """A few seconds from `at`, made exactly like the export (music removed, words muted, captions burned in)."""
    pr = S.projects[pid]
    dur = _duration(pr)
    a = max(0.0, min(at, max(0.0, dur - PREVIEW_LEN)))
    b = min(dur, a + PREVIEW_LEN)
    if b - a < 1:
        raise RuntimeError("This video is too short to preview.")
    outdir = locations.temp_dir(os.path.basename(pr["workdir"]), "preview")
    os.makedirs(outdir, exist_ok=True)
    old = sorted(f for f in os.listdir(outdir) if f.startswith("vod_") and f.endswith(".mp4"))
    for f in old[:-2]:
        try:
            os.remove(os.path.join(outdir, f))
        except OSError:
            pass
    name = f"vod_{int(time.time() * 1000)}.mp4"
    render_range(S, job, pr, o, a, b, os.path.join(outdir, name), whole=False)
    return {"url": f"/files/{pid}/preview/{name}", "start": round(a, 2), "end": round(b, 2)}


# ---------------------------------------------------------------- YouTube Studio

def to_youtube(S, pid: str, body: dict) -> dict:
    """Upload an exported VOD using Settings › YouTube, or show the file and open Studio for a manual upload."""
    pr = S.projects[pid]
    if _busy(S, pr, "vod_trim_job"):
        raise RuntimeError("Wait for the video cuts to finish before uploading.")
    path = trim_source(pr)
    if not path or not os.path.isfile(path):
        raise RuntimeError("Export the video first: there's no exported file to upload yet.")
    title = youtube_auto.youtube_title(str(body.get("title") or yt_text(pr)["title"]))
    desc = str(body.get("description") or "")[:5000]
    import performance
    import posting
    import ytclips
    item = performance.external_item(path, "vod", title, float((pr.get("vod_out_duration") if path == pr.get("vod_out") else None) or (pr.get("info") or {}).get("duration") or 0),
                                     str(pr.get("workdir") or ""), str(pr.get("streamer") or ""))
    item["yt_text"] = {"title": title, "description": desc}
    if not body.get("auto"):
        item["yt"] = {"at": time.time()}
        performance.track(item, "youtube", how="by_hand")
        shown = studio.reveal(path)
        studio.open_url(YT_UPLOAD_URL)
        pr["vod_yt"] = {"at": time.time(), "state": "opened"}
        return {"opened": True, "revealed": shown, "thumbnail": os.path.basename(thumbnail.path_of(pr))}
    if not studio_auto.available():
        raise RuntimeError("Clip Radar needs Microsoft Edge or Google Chrome to upload for you.")
    old = _busy(S, pr, "vod_yt_job")
    if old:
        return {"job": old["id"]}
    opts = dict(ytclips.upload_opts(ytclips.load()), thumbnail=thumbnail.path_of(pr))
    if body.get("publish") is False:
        opts["publish"] = False             # a stream exported on its own: Publish is left to you, as its choice says
    if opts.get("publish") and not body.get("again") and ytclips.may_be_out(item.get("yt") or {}):
        # 6.63.0: the last upload stopped once Publish was pressed: asked before it goes up a second time
        return {"maybe_out": True}
    job = S.new_job("youtube")
    job["pid"] = pid
    pr["vod_yt_job"] = job["id"]
    pr["vod_yt"] = {"at": time.time(), "state": "working"}
    item["yt"] = {"at": time.time(), "auto": "working"}
    performance.track(item, "youtube", how="youtube_dialog")

    def failed(step: str, error: str) -> str:
        posting.stop(item["yt"], step, error, "YouTube")
        performance._save()
        pr["vod_yt"] = {"at": time.time(), "state": "failed", "error": item["yt"]["error"]}
        return item["yt"]["error"]

    def go():
        try:
            r = youtube_auto.upload_youtube(path, title, desc, YT_UPLOAD_URL, posting.kept_step(S, job, item, "yt", {"Publishing": "publish"}),
                                            S.job_check(job), opts=opts)
        except studio_auto.StudioError as e:
            outcome.log("upload", "failed", site="youtube", step=e.step)
            if e.step in ("browser", "details") and item["yt"].get("step") == "publish":
                raise RuntimeError(failed(e.step, str(e))) from None
            studio.reveal(path)                 # finish it by hand: the file, shown
            where = "the YouTube window"
            if e.step == "browser":
                studio.open_url(YT_UPLOAD_URL)
                where = "YouTube Studio, opening in your browser now"
            item["yt"].update(auto="failed", step=e.step, error=str(e))     # step: may_be_out, so it isn't sent twice
            performance._save()
            pr["vod_yt"] = {"at": time.time(), "state": "failed", "error": str(e)}
            raise RuntimeError(f"{e} The video is selected in File Explorer, so you can finish in {where}.") from None
        except Exception as e:
            if isinstance(e, engine.Cancelled):
                outcome.log("upload", "cancelled", site="youtube")
            else:
                outcome.log("upload", "failed", site="youtube", step="error")
            why = failed("stopped" if isinstance(e, engine.Cancelled) else "error", str(e)[:300] or type(e).__name__)
            if item["yt"]["step"] == "publish" and not isinstance(e, engine.Cancelled):
                raise RuntimeError(why) from e
            raise
        outcome.log("upload", "ok", site="youtube", title=r.get("title"), description=r.get("description"))
        state = "published" if r.get("published") else "ready"
        pr["vod_yt"] = {"at": time.time(), "state": state, "language": r.get("language", ""), "left": r.get("left", ""), "url": r.get("url", ""),
                        "thumbnail": r.get("thumbnail", "")}
        item["yt"] = {"at": time.time(), "auto": state, "left": r.get("left", ""), "thumbnail": r.get("thumbnail") or ""}
        performance.track(item, "youtube", r.get("url", ""), "youtube_dialog")
        if state == "published":
            # 6.31.0: a VOD takes a while to be sent after Publish: the job says so until YouTube has it
            try:
                r["sent"] = youtube_auto.wait_sent(YT_UPLOAD_URL, S.job_step(job), S.job_check(job))
            except engine.Cancelled:
                r["sent"] = False               # it's published: Studio goes on sending it in its window
        return r
    S.run_job(job, go)
    return {"job": job["id"]}


# ---------------------------------------------------------------- jobs and the screen

def _busy(S, pr: dict, key: str) -> Optional[dict]:
    j = S.jobs.get(pr.get(key, ""))
    return j if j and j["status"] == "running" else None


def _start(S, pid: str, key: str, kind: str, fn, pr: Optional[dict] = None) -> dict:
    """One job of a kind per video: the one running, or a new one. pr: a video that isn't open (thumbnail.of_file)."""
    pid, pr = ("", pr) if pr and pr.get("tid") else (pid, S.projects[pid])
    old = _busy(S, pr, key)
    if old:
        return old
    job = S.new_job(kind)
    if pid:
        job["pid"] = pid
    job["name"] = pr.get("title") or ""          # 5.46.0: for the notification when it ends
    pr[key] = job["id"]
    S.run_job(job, lambda: fn(job))
    return job


def name_songs(pr: dict, progress=lambda x: None, check=lambda: None, log=lambda m: None, waiting=lambda what: None) -> dict:
    """Which song each music stretch is (5.3, songid.py): recognised with Shazam, its recording found on YouTube, so
    Erase song takes that exact recording out, the way YouTube Studio's does. Kept with the scan."""
    import songid
    scan = load_scan(pr)
    if not scan or not scan.get("spans"):
        return scan or {}
    if not songid.available():
        log("Song recognition isn't installed (shazamio): Erase song uses the eraser model.")
        return scan
    n = songid.name_spans(pr["video"], scan["spans"], locations.temp_dir("songs"), lambda f: progress(f * 0.6), check, log, waiting)
    spread_songs(pr, scan, lambda f: progress(0.6 + f * 0.4), check, log)
    scan["named"] = time.time()
    _write_json(_scan_file(pr), dict(scan, video=_sig(pr)))
    found = sum(1 for x in scan["spans"] if (x.get("song") or {}).get("url"))
    log(f"Recognised {n} of {len(scan['spans'])} music stretch{'es' if len(scan['spans']) != 1 else ''}"
        f"{f', {found} with the recording found' if n else ''}.")
    return scan


def spread_songs(pr: dict, scan: dict, progress=lambda x: None, check=lambda: None, log=lambda m: None,
                 extra: Optional[dict] = None) -> int:
    """Everywhere each recognised song plays (5.7, songref.sweep): the whole video searched for its recording, so the
    same song under talking, past a stretch's edges or played again later is erased too, not only where the music scan
    heard music (what YouTube still caught). A stretch it plays in is given the song, and new ones are added. Returns
    how many seconds were added."""
    import songref
    dur = _duration(pr)
    songs = {}
    for x in scan.get("spans", []):
        so = x.get("song") or {}
        if so.get("url"):
            songs.setdefault(so["url"], so)
    for url, so in (extra or {}).items():              # songs heard where the scan heard no music (find_everywhere)
        songs.setdefault(url, {k: so[k] for k in ("title", "artist", "url") if k in so})
    if not songs or dur <= 0:
        return 0
    refs = {}
    for url in songs:
        try:
            refs[url] = songref.read(songref.fetch(url, locations.temp_dir("songs"), log))
        except RuntimeError as e:
            log(f"  Couldn't get {songs[url].get('title', 'a song')} to look for it everywhere: {e}")
    if not refs:
        return 0
    log(f"Looking for {len(refs)} recognised song{'s' if len(refs) != 1 else ''} everywhere in the video...")
    hits = songref.sweep(pr["video"], dur, refs, progress, check)
    added = 0.0
    spans = scan["spans"]
    for url, ranges in hits.items():
        so = songs[url]
        for a, b in ranges:
            over = [x for x in spans if x["end"] > a and x["start"] < b]
            for x in over:
                if not (x.get("song") or {}).get("url"):
                    x["song"] = dict(so)          # an unrecognised stretch the song plays in is that song
            # only the parts no stretch covers yet become new stretches
            free, at = [], a
            for x in sorted(over, key=lambda x: x["start"]):
                if x["start"] > at:
                    free.append((at, min(b, x["start"])))
                at = max(at, x["end"])
            if at < b:
                free.append((at, b))
            for p, q in free:
                if q - p >= 2:
                    spans.append({"start": round(p, 2), "end": round(q, 2), "confidence": 1.0, "speech": 0.0,
                                  "song": dict(so), "found": "everywhere"})
                    added += q - p
    spans.sort(key=lambda x: x["start"])
    if added:
        log(f"Found the recognised songs in {engine.fmt_ts(added)} more of the video than the music scan heard.")
    return int(added)


def find_everywhere(pr: dict, progress=lambda x: None, check=lambda: None, log=lambda m: None) -> dict:
    """Look for songs everywhere (5.7): the whole video, not only where the music scan heard music, a sample every
    30 s sent to Shazam; every song heard is then found everywhere it plays and added as an Erase song stretch.
    Songs quiet under talking are what YouTube still caught after an export."""
    import songid
    scan = load_scan(pr)
    if not scan:
        raise RuntimeError("Scan for music first.")
    if not songid.available():
        raise RuntimeError("Song recognition isn't installed (shazamio).")
    dur = _duration(pr)
    skip = [(float(x["start"]), float(x["end"])) for x in scan.get("spans", [])]
    log(f"Listening for songs everywhere in the video: a sample every {int(songid.EVERY)} s...")
    new = songid.scan_everywhere(pr["video"], dur, skip, locations.temp_dir("songs"), lambda f: progress(f * 0.7), check, log)
    added = spread_songs(pr, scan, lambda f: progress(0.7 + f * 0.3), check, log, extra=new)
    scan["everywhere"] = time.time()
    _write_json(_scan_file(pr), dict(scan, video=_sig(pr)))
    log(f"Heard {len(new)} song{'s' if len(new) != 1 else ''} the music scan missed"
        + (f"; {engine.fmt_ts(added)} more to erase." if added else "."))
    return scan


def start_scan(S, pid: str, recognise_only: bool = False, everywhere: bool = False) -> dict:
    """The copyright scan, then each stretch's song recognised. recognise_only: just the songs, on the last scan.
    everywhere: Look for songs everywhere (find_everywhere), on the last scan."""
    pr = S.projects[pid]

    def go(job):
        if everywhere:
            S.job_step(job)("Looking for songs everywhere")
            return find_everywhere(pr, S.job_progress(job, 0, 1), S.job_check(job), S.job_logger(job))
        step, check, log = S.job_step(job), S.job_check(job), S.job_logger(job)
        if not recognise_only:
            step("Looking for music")
            scan_copyright(pr, S.job_progress(job, 0, 0.3), check, log)
        step("Recognising the songs")
        whole_too = not recognise_only and _can_recognise()
        try:
            name_songs(pr, S.job_progress(job, 0 if recognise_only else 0.3, 0.6 if whole_too else 1), check, log,
                       lambda what: step(f"Waiting for {what}" if what else "Recognising the songs"))
        except engine.Cancelled:
            raise
        except Exception as e:          # noqa: BLE001  the scan itself is done: recognising is a bonus
            log(f"Couldn't recognise the songs: {e}")
        if whole_too:
            # 5.7.3: Look for songs everywhere with every scan, not only when its button is pressed: the songs the music
            # scan can't hear (quiet under talking) are most of what YouTube still caught
            step("Looking for songs everywhere")
            try:
                find_everywhere(pr, S.job_progress(job, 0.6, 1), check, log)
            except engine.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001
                log(f"Couldn't look for songs everywhere: {e}")
        return pr["copyright"]
    return _start(S, pid, "copyright_job", "copyright", go)


def _segfind_file(pr: dict) -> str:
    return os.path.join(pr["workdir"], "segfind.json")


def load_found(pr: dict) -> Optional[dict]:
    """The last Suggest segments of this video ({"parts", "at", "heard", "picture"}), if the video hasn't changed since."""
    if "vod_found" not in pr:
        pr["vod_found"] = None
        try:
            with open(_segfind_file(pr), encoding="utf-8") as f:
                data = json.load(f)
            if data.get("video") == _sig(pr) and isinstance(data.get("parts"), list):
                pr["vod_found"] = {k: data.get(k) for k in ("parts", "at", "heard", "picture")}
        except (OSError, ValueError, TypeError):
            pass
    return pr["vod_found"]


def streamer_of(pr: dict) -> str:
    """Whose stream this is (Twitch login), '' when not known: what's learned from your segments is per streamer."""
    try:
        return str(engine._meta(pr["workdir"]).get("streamer") or "").lower()
    except Exception:       # noqa: BLE001
        return ""


def your_segments(pr: dict) -> list:
    """The segments you've made of this video in Segments: [{"start", "end", "name"}]."""
    import segments
    out = []
    for e in segments._load():
        if (os.path.normcase(os.path.abspath(e.get("video") or "")) == os.path.normcase(os.path.abspath(pr["video"]))
                or (pr.get("cleaned") and e.get("pid") == pr["cleaned"])):
            out += [{"start": s["start"], "end": s["end"], "name": s.get("name") or ""} for s in e.get("segments") or []]
    return out


# ---- 5.23.1: Suggest segments' listening. On 5.22.0 it heard the whole stream the careful way (beam 5, the captions'
#      model, and a quiet stretch heard a second time on the graphics card), 10 minutes at a time with the bar moving only
#      when each was done: measured on 4 processor cores, 141 s per 10 minutes of stream with "small", 85 minutes for a
#      6-hour VOD, and a Deep scan's words heard again. It only needs the topics: now it hears the way Deep scan does.

TOPIC_STEP = 300.0       # seconds of the stream heard in one go (as Deep scan: listening.SCAN_STEP)
SAVE_EVERY = 120.0       # what's been heard is saved at least this often, so Stop keeps it


def _covered(pr: dict, key: str, a: float, b: float) -> float:
    """Seconds of a..b heard already under key ("small|en")."""
    lock = pr.get("tx_lock")
    if lock is None:
        return 0.0
    with lock:
        cov = list(((pr.get("tx") or {}).get(key) or {}).get("covered", []))
    return sum(max(0.0, min(b, cb) - max(a, ca)) for ca, cb in cov)


def topic_model(pr: dict, lang: str) -> str:
    """The Whisper size Suggest segments hears with: whichever gets the whole video heard soonest on this PC, counting what
    each size has heard of it already (a Deep scan, captions, the flagged words check), so nothing is heard twice.
    With nothing heard that's Deep scan's choice for this PC ("small" where Whisper runs on the graphics card, "base" on
    the processor: 32x as fast as the stream there, measured, against 4x for "small" the careful way).
    5.32.0: it took any size that had heard half the video. Captions heard in "large-v3" over half of it then had Find
    segments hear the other half in "large-v3" too: on the processor about as long as the stream itself (hours, the bar
    barely moving), where "base" hears all of it in minutes."""
    dur = _duration(pr)
    where = listening._where()
    best = listening._deep_model("auto")
    best_cost = dur / max(listening.speed(best, where), 0.01)
    if dur > 0:
        best_cost = (dur - _covered(pr, f"{best}|{lang}", 0.0, dur)) / max(listening.speed(best, where), 0.01)
        for key in list((pr.get("tx") or {}).keys()):
            size, _, k_lang = key.partition("|")
            if k_lang != lang or not size or size == best:
                continue
            cost = (dur - _covered(pr, key, 0.0, dur)) / max(listening.speed(size, where), 0.01)
            if cost <= best_cost:           # as quick: what's been heard already is used
                best, best_cost = size, cost
    return best


def _where_text(where: str) -> str:
    return "the graphics card" if where in ("cuda", "vulkan") else "the processor"


TOPIC_STEP_BG = 120.0    # 5.33.0: in the background (after a target's export), shorter stretches: a clip's title waits less
BG_WAIT = 2.0            # seconds between looks while clips go first


def clips_busy(S) -> bool:
    """5.33.0: a clip rendering or waiting to render (a target's live session, Moments, Autopilot): an automatic Suggest
    segments steps aside until it's done, so clips are never slower for it."""
    try:
        import render_queue
        return render_queue.queue_busy()
    except Exception:       # noqa: BLE001  can't tell: don't hold it up
        return False


def wait_for_clips(S, job: dict) -> bool:
    """5.33.0: in the background, wait while clips render (saying so; Cancel works). True if it waited."""
    check, step = S.job_check(job), S.job_step(job)
    waited = False
    while clips_busy(S):
        check()
        if not waited:
            step("Waiting: clips go first (rendering now)")
            waited = True
        job["moved"] = time.time()          # waiting, and saying so: not a stall
        time.sleep(BG_WAIT)
    return waited


def hear_topics(S, job: dict, pr: dict, lang: str, lo: float, hi: float, background: bool = False) -> tuple:
    """The words of the whole video for Suggest segments, heard TOPIC_STEP at a time the quick way (beam 1, as Deep scan:
    words for topics, not captions), reusing whatever's been heard. The bar and the time left move while each stretch
    is heard, and a wait for another job's Whisper says what it's waiting for. Returns (words, size, seconds
    unreadable). background (5.33.0, the automatic one after a target's export): before each stretch it waits while
    clips are rendering or waiting to (clips_busy), and hears TOPIC_STEP_BG at a time."""
    check, step, log = S.job_check(job), S.job_step(job), S.job_logger(job)
    dur = _duration(pr)
    yt = pr.get("yt") or {}
    if yt.get("words"):
        return ytextra.words_in(yt, 0.0, dur), "youtube", 0.0
    model = topic_model(pr, lang)
    key, where = f"{model}|{lang}", listening._where()
    unheard = dur - _covered(pr, key, 0.0, dur)
    rate0 = listening.speed(model, where)
    # 5.45.0: loading Whisper and reading the sound out come first, on any length: "under a minute" was said for 2:43
    start = listening.start_seconds(model) if unheard >= 1 else 0.0
    if unheard >= 1:
        log(f"Listening for the topics with Whisper '{model}' on {_where_text(where)}: {engine.fmt_ts(unheard)} of the "
            f"stream to hear, {listening.fmt_left(start + unheard / max(rate0, 0.01))} on this PC.")
    else:
        log(f"The whole stream has been heard already (Whisper '{model}'): nothing to listen to.")
    t_start = time.time()
    heard_s, spent, first = 0.0, 0.0, True       # stream seconds heard this run, and the seconds it took
    held = [0.0]                                 # seconds the stretch being heard waited for another job's Whisper
    lost, last_save = 0.0, time.time()

    def show(at: float):
        at = min(dur, max(0.0, at))
        job["progress"] = round(lo + (hi - lo) * (at / dur if dur else 1.0), 4)
        job["moved"] = time.time()
        going = heard_s >= 60 and spent > 0
        rate = heard_s / spent if going else rate0
        still = 0.0 if not first else max(0.0, start - (time.time() - t_start))
        job["eta"] = round(still + (dur - at - _covered(pr, key, at, dur)) / max(rate, 0.01))
        job["eta_note"] = (f"Whisper '{model}' on {_where_text(where)}, hearing quickly: Suggest segments only needs the topics. "
                           + ("Time left from how fast it's going." if going
                              else "Time left from this PC's earlier Deep scans (a guess until it has heard a few minutes)."))
        step(f"Listening for the topics ({engine.fmt_ts(at)} of {engine.fmt_ts(dur)})")

    def wait(holder: str):
        step(listening.waiting_text(holder))
        job["moved"] = time.time()                # waiting, and saying so: not a stall
        held[0] += whisper.WAIT_POLL

    show(0.0)
    a = 0.0
    every = TOPIC_STEP_BG if background else TOPIC_STEP
    while a < dur:
        check()
        if background and _covered(pr, key, a, min(dur, a + every)) < min(dur, a + every) - a - 1:
            if wait_for_clips(S, job):
                show(a)
        b = min(dur, a + every)
        todo = (b - a) - _covered(pr, key, a, b)
        stats: dict = {}
        t0, held[0] = time.time(), 0.0
        listening.ensure_words(pr, a, b, model, lang, check, stats, task="scan", who="Suggest segments", waiting=wait,
                               progress=lambda f, a=a, b=b: show(a + f * (b - a)))
        took = max(0.0, time.time() - t0 - held[0])
        # 5.32.0: a stretch another job heard while this one waited wasn't heard here: it isn't this PC's speed
        todo = max(0.0, todo - float(stats.get("shared") or 0.0))
        if stats.get("unreadable"):
            lost += todo
        elif todo >= 30 and not first:
            heard_s += todo
            spent += took
        # the first stretch also loads Whisper (and may download it): it doesn't count toward this PC's speed
        if first and todo >= 30:
            listening.note_start(model, took - todo / max(rate0, 0.01))     # what starting took, over hearing (5.45.0)
        first = first and todo < 30
        show(b)
        if time.time() - last_save >= SAVE_EVERY:
            listening._save_transcripts(pr)       # stopped part way, the next Suggest segments carries on from here
            last_save = time.time()
        a = b
    if heard_s >= 120 and spent > 0:          # 5.45.0: from 2 minutes heard, so a short stream teaches it too
        listening._remember(model, heard_s / spent, where)    # the same speed Deep scan's time left uses
    listening._save_transcripts(pr)
    job["eta"] = None
    if heard_s and spent >= 1:
        log(f"Heard {engine.fmt_ts(heard_s)} of the stream in {engine.fmt_ts(spent)} ({heard_s / spent:.0f}x as fast as it plays).")
    if lost:
        log(f"Couldn't read the sound in {engine.fmt_ts(lost)} of it: those parts are split by the picture.")
    return heard(pr, model, lang, 0.0, dur)["words"], model, lost


CUT_OFF_SLACK = 30.0     # 5.45.0: seconds a video's picture may end before its length before it's said to be cut off


def find_segments(S, job: dict, pr: dict, body: dict) -> dict:
    """Suggest segments (segfind.py): split the video into its activities, as long as each one goes on (5.22.0).
    The picture is read (segscan.py: keyframes, quick) while the whole video is listened to when it can be (the same
    transcript captions and flagged words use); without the speech model, what's been heard already is used.
    body["background"] (5.33.0, after a target's export): clips first, so nothing runs alongside: it listens, waiting
    while clips render (hear_topics), then waits for them again and reads the picture.
    What's been learned from your segments (seglearn.py) decides where to cut and what the parts are called."""
    import segfind
    import seglearn
    import segname
    import segscan
    dur = _duration(pr)
    if dur <= 0:
        raise RuntimeError("Couldn't read the video's length.")
    lang = str(body.get("language") or "")[:10]
    sig = _sig(pr)
    step = S.job_step(job)
    job["moved"] = time.time()

    def at(x: float):
        job["progress"] = round(x, 4)
        job["moved"] = time.time()
    log = S.job_logger(job)
    background = bool(body.get("background"))
    has_audio = (pr.get("info") or {}).get("has_audio", True)
    listen = has_audio and (whisper.whisper_available() or (pr.get("yt") or {}).get("words"))
    # 5.33.0: the picture is read while the stream is listened to, not before: FFmpeg reading keyframes and Whisper
    # hearing are each held up by something else (the disk, the processor or card), and the 1 to 2 minutes the picture
    # took on a 6-hour VOD, with nothing else going on, are gone. Without listening it's read here, as before.
    pic: dict = {"frames": None, "error": None, "f": 0.0}
    reader = None
    if listen and not background:
        def read_picture():
            try:
                pic["frames"] = segscan.frames_for(pr, sig, lambda f: pic.__setitem__("f", f), S.job_check(job), log=log)
            except BaseException as e:      # noqa: BLE001  said where it's waited for
                pic["error"] = e
        reader = threading.Thread(target=procjob.bind(read_picture), daemon=True, name="segfind-picture")
        reader.start()
        lo = 0.0
    elif not background:
        step("Looking at the picture")
        pic["frames"] = segscan.frames_for(pr, sig, lambda f: at(0.15 * max(0.0, min(1.0, f))), S.job_check(job), log=log)
        lo = 0.15
    else:
        lo = 0.0

    def picture() -> np.ndarray:
        """The frames, once the read alongside the listening is done (the bar shows what's left of it). In the
        background: read now, once no clip is rendering."""
        if background and pic["frames"] is None:
            wait_for_clips(S, job)
            step("Looking at the picture")
            pic["frames"] = segscan.frames_for(pr, sig, lambda f: at(0.93 + 0.02 * max(0.0, min(1.0, f))), S.job_check(job), log=log)
        if reader is not None:
            if reader.is_alive():
                step("Looking at the picture")
            while reader.is_alive():
                S.job_check(job)()
                at(0.93 + 0.02 * max(0.0, min(1.0, pic["f"])))
                reader.join(0.5)
            if pic["error"] is not None:
                raise pic["error"]
        return pic["frames"] if pic["frames"] is not None else np.zeros((0, segscan.H, segscan.W, 3), np.uint8)

    if listen:
        try:
            words, _model, lost = hear_topics(S, job, pr, lang, lo, 0.93, **({"background": True} if background else {}))
            got = "all" if not lost or lost < 0.5 * dur else "some"
        except engine.Cancelled:
            if reader is not None:
                reader.join(10)         # its FFmpeg ends on the same Cancel
            raise
        except Exception as e:          # noqa: BLE001
            # 5.32.0: Whisper failing part way (out of memory, a model that won't load) ended Suggest segments with an
            # error and nothing found, the picture read for nothing. What's been heard is kept: it splits with that.
            S.job_check(job)()
            job["eta"] = None
            log(f"Couldn't listen to all of it ({str(e).splitlines()[0][:160] if str(e) else type(e).__name__}): "
                "splitting with what's been heard, the picture, pauses and game changes.")
            words = heard(pr, topic_model(pr, lang), lang, 0.0, dur)["words"]
            got = "some" if words else "none"
    else:
        # 5.23.1: what's been heard, in whichever Whisper size heard most of it (the captions' size only, before)
        words = heard(pr, topic_model(pr, lang), lang, 0.0, dur)["words"] if has_audio else []
        got = "some" if words else "none"
    frames = picture()
    check = S.job_check(job)
    # 5.45.0: a file that stops sooner than the length it says (a download or recording that didn't finish): said, and
    # the parts end where it stops. A file saying 30:00 that stopped at 25:42 had its last part run to 30:00, unsaid.
    data_end = len(frames) * segscan.STEP if len(frames) else 0.0
    cut_off = data_end if data_end and data_end < dur - CUT_OFF_SLACK and not pr.pop("_pic_stalled", False) else 0.0
    if cut_off:
        msg = (f"This video stops at {engine.fmt_ts(cut_off)}, though it says it's {engine.fmt_ts(dur)} long: the file may be "
               "cut off (a download or recording that didn't finish). The parts end where it stops.")
        log(msg)
        _warn(job, msg)
    at(0.95)
    step("Finding where each part starts and ends")
    check()
    meta = engine._meta(pr["workdir"])
    games = [{"start": float(g.get("start", 0)), "game": str(g.get("game") or "")} for g in meta.get("games") or []
             if float(g.get("start", 0)) > 0]
    games += [{"start": float(a), "game": str(title)} for a, b, title in ((pr.get("yt") or {}).get("chapters") or []) if float(a) > 0]
    # 5.25.0: what each part is called comes from the category it's in, the stream's first one included
    chapters = [{"start": float(g.get("start", 0)), "game": str(g.get("game") or "")} for g in meta.get("games") or []]
    if not chapters and meta.get("game"):       # 6.56.1: "games" is only there when it changed: one category all through
        chapters = [{"start": 0.0, "game": str(meta["game"])}]
    desc = segscan.describe(frames) if len(frames) else None
    check()
    # 5.24.0: these look at Cancel as they go (segscan, segfind, seglearn: the running job's check), a 6-hour VOD's
    # picture and words take a while to go through
    # 6.33.0: a stream's stretches are only looked for when its Twitch categories are known. Without them a game can't be
    # told from being out and about, and one game was cut at every match (14 parts of a 6-hour game, 4 before)
    look = segscan.looks(frames) if len(frames) else None
    ev = segfind.Evidence.build(words, dur, desc, games, heard=got == "all" or bool(words), look=look if chapters else None, whole=look)
    check()
    at(0.96)
    seglearn.save_evidence(pr["workdir"], sig, ev)
    step("Learning from your segments on this video")
    seglearn.resolve(only=pr["workdir"], check=check)          # the segments you made on this video before: learned from first
    at(0.97)
    step("Finding where each part starts and ends")
    an = pr.get("analysis")
    parts = segfind.find(words, dur, desc, score=getattr(an, "score", None), games=games, model=seglearn.model(),
                         bank=seglearn.bank(streamer_of(pr)), mine=your_segments(pr), ev=ev,
                         progress=lambda f: at(0.97 + 0.03 * f), who=segname.who_from(streamer_of(pr)),
                         chapters=chapters)
    check()
    if cut_off:
        parts = [dict(p, end=min(float(p["end"]), cut_off)) for p in parts if float(p["start"]) < cut_off - 1]
    for i, p in enumerate(parts):
        p["name"] = p["name"] or f"Part {i + 1}"
        p["on"] = not p["quiet"]
    pr["vod_found"] = {"parts": parts, "at": time.time(), "heard": got, "picture": bool(len(frames)), "cut_off": cut_off}
    _write_json(_segfind_file(pr), dict(pr["vod_found"], video=sig))
    log(f"Found {len(parts)} part{'s' if len(parts) != 1 else ''}"
                      + ("" if got == "all" else " (without the whole video heard: from the picture, pauses and games)") + ".")
    return {"parts": len(parts)}


def merge_found(pr: dict, body: dict) -> dict:
    """Merge with next (5.25.0): part i of the last Suggest segments and the one after it as one part, named like part i
    (or the name given, the one typed on the screen), kept with the video. Returns {"parts": how many now}."""
    found = load_found(pr)
    parts = list((found or {}).get("parts") or [])
    try:
        i = int(body.get("index"))
    except (TypeError, ValueError):
        raise ValueError("Which part to merge?")
    if not 0 <= i < len(parts) - 1:
        raise ValueError("That part has no part after it to merge with. Press Suggest segments again if the list changed.")
    a, b = parts[i], parts[i + 1]
    name = str(body.get("name") or "").strip()[:80] or a.get("name") or b.get("name") or ""
    both = dict(a, start=min(a["start"], b["start"]), end=max(a["end"], b["end"]), name=name,
                on=bool(a.get("on", True) or b.get("on", True)), quiet=bool(a.get("quiet") and b.get("quiet")),
                words=int(a.get("words") or 0) + int(b.get("words") or 0), merged=True)
    if name != a.get("name"):
        both["named"] = "mine" if name else ""
    parts[i:i + 2] = [both]
    pr["vod_found"] = dict(found or {}, parts=parts)
    _write_json(_segfind_file(pr), dict(pr["vod_found"], video=_sig(pr)))
    return {"parts": len(parts)}


def split_found(pr: dict, body: dict) -> dict:
    """Split (6.29.0): part i of the last Suggest segments as two, at second `at`, kept with the video. The first is named
    `name` (or as it was), the new one `name2`. Returns {"parts": how many now}."""
    found = load_found(pr)
    parts = list((found or {}).get("parts") or [])
    try:
        i, at = int(body.get("index")), round(float(body.get("at")), 2)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Which part to split, and where?")
    if not 0 <= i < len(parts):
        raise ValueError("That part isn't there any more. Press Suggest segments again if the list changed.")
    p = parts[i]
    a, b = float(p["start"]), float(p["end"])
    if not (at - a >= 1 and b - at >= 1):
        raise ValueError("Each side of a split needs at least a second.")
    name = str(body.get("name") or "").strip()[:80] or p.get("name") or ""
    words = int(p.get("words") or 0)
    one = round(words * (at - a) / (b - a))
    first = dict(p, end=at, name=name, words=one)
    if name != p.get("name"):
        first["named"] = "mine" if name else ""
    second = dict(p, start=at, name=str(body.get("name2") or "").strip()[:80] or f"{name} part 2".strip()[:80], words=words - one,
                  named="", edge="", why="")
    parts[i:i + 1] = [first, second]
    pr["vod_found"] = dict(found or {}, parts=parts)
    _write_json(_segfind_file(pr), dict(pr["vod_found"], video=_sig(pr)))
    return {"parts": len(parts)}


def start_segfind(S, pid: str, body: dict) -> dict:
    pr = S.projects[pid]
    return _start(S, pid, "vod_found_job", "segfind", lambda job: find_segments(S, job, pr, body))


def start_words(S, pid: str, body: dict) -> dict:
    pr = S.projects[pid]
    model, lang = str(body.get("whisper_model") or "small")[:40], str(body.get("language") or "")[:10]
    return _start(S, pid, "vod_words_job", "vodwords", lambda job: check_words(S, job, pr, model, lang))


def start_hear(S, pid: str, body: dict) -> dict:
    """Hear half a minute around `at`, so the preview has captions there."""
    pr = S.projects[pid]
    model, lang = str(body.get("whisper_model") or "small")[:40], str(body.get("language") or "")[:10]
    try:
        at = float(body.get("at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    a = max(0.0, at - 2.0)
    b = min(_duration(pr) or a + 30.0, a + 30.0)

    def go(job):
        if not whisper.whisper_available():
            raise RuntimeError("Captions need the speech model (Whisper). Get it in Settings › Downloads and tools.")
        words = hear_all(S, pr, model, lang, a, b, S.job_progress(job, 0, 1), S.job_check(job), S.job_step(job))
        return {"start": a, "end": b, "words": len(words)}
    return _start(S, pid, "vod_hear_job", "vodhear", go)


def estimate_export(S, pid: str, body: dict) -> dict:
    """How long the export would take with these choices, before it starts (5.7.4): {"seconds", "note", "held"}."""
    pr = S.projects[pid]
    dur = _duration(pr)
    if dur <= 0 or not os.path.isfile(pr["video"]):
        return {"seconds": None, "note": "", "held": []}
    return exporteta.summary(estimate(S, pr, options_for(pr, body), 0.0, dur))


def start_export(S, pid: str, body: dict) -> dict:
    if _busy(S, S.projects[pid], "vod_trim_job"):
        raise RuntimeError("Wait for the video cuts to finish before exporting again.")
    o = options_for(S.projects[pid], body)
    return _start(S, pid, "vodexport_job", "vodexport", lambda job: run_export(S, job, pid, o))


def start_preview(S, pid: str, body: dict) -> dict:
    pr = S.projects[pid]
    o = options_for(pr, body)
    try:
        at = float(body.get("at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    old = _busy(S, pr, "vod_preview_job")
    if old:
        S.cancel_job(old)             # a newer preview replaces the one being made
        pr.pop("vod_preview_job", None)
    return _start(S, pid, "vod_preview_job", "vodpreview", lambda job: run_preview(S, job, pid, o, at))


STALL_AFTER = listening.STALL_AFTER      # 5.23.1: a job that says how far it's got and hasn't moved for this long


def _job_view(S, job: Optional[dict]) -> Optional[dict]:
    """stalled (5.23.1, as Deep scan's in 5.21.0): a running job that reports how far it's got hasn't for STALL_AFTER."""
    if not job:
        return None
    stalled = job.get("status") == "running" and "moved" in job and time.time() - float(job["moved"]) > STALL_AFTER
    return dict(S.job_public(job), warning=job.get("warning", ""), stalled=stalled)


def view(S) -> dict:
    """The Export VOD screen: each video that can be exported (not live sessions or their moments), its
    copyright scan and flagged words, the jobs running or last run on it, and the videos on disk that could
    be opened."""
    vids = []
    done = autoexport.finished()
    for pid, pr in list(S.projects.items()):
        if not listed(pr):
            continue
        info = pr.get("info") or {}
        job = lambda key: _job_view(S, S.jobs.get(pr.get(key, "")))      # noqa: E731
        out = trim_source(pr)
        vids.append({
            "pid": pid, "title": pr.get("title") or os.path.basename(pr["video"]),
            "duration": round(_duration(pr), 1), "exists": os.path.exists(pr["video"]),
            "has_audio": bool(info.get("has_audio", True)),
            "has_yt_words": bool((pr.get("yt") or {}).get("words")),
            "width": int(info.get("width") or 0), "height": int(info.get("height") or 0),
            # 6.13.0: an export made on its own, in its recording's place (that recording's pid); the YouTube watermark
            # is on it already; or the recording itself, still here after its export was made
            "cleaned": pr.get("cleaned") or "", "marked": bool(pr.get("marked")),
            "original": autoexport.norm(pr.get("workdir") or "") in done,
            "copyable": info.get("vcodec") in COPY_CODECS, "light": bool(pr.get("light")),
            "scan": _scan_view(load_scan(pr)), "scan_job": job("copyright_job"), "music": load_music(pr),
            "found": load_found(pr), "found_job": job("vod_found_job"),
            "flags": load_flags(pr), "words_job": job("vod_words_job"), "hear_job": job("vod_hear_job"),
            "preview_job": job("vod_preview_job"), "export_job": job("vodexport_job"),
            "exported": bool(out), "export_name": os.path.basename(out),
            "export_duration": (pr.get("vod_out_duration") if out and out == pr.get("vod_out") else None) or _duration(pr), "trim_job": job("vod_trim_job"), "youtube": pr.get("vod_yt"), "youtube_job": job("vod_yt_job"),
            "yt_text": yt_text(pr), "thumb": thumbnail.view(pr), "thumb_job": job("vod_thumb_job"),      # 6.39.0
            # 6.8.0: chapters for the YouTube description, from this video's Segments edit
            "chapters": None if pr.get("vod_trimmed") else _guard_chapters(pr, pid),
            # 5.18.0: a saved live stream exported on its own (Export when saved)
            "auto": autoexport.view_of(autoexport.for_video(pr.get("workdir") or "")),
        })
    cfg = safety.load_config()
    return {"videos": vids, "library": library(S), "music_model": audio_events.available(),
            "voice_model": can_erase(), "voice_model_mb": songerase.MODEL_MB, "song_eraser": songerase.available(),
            "whisper": whisper.whisper_available(), "browser": studio_auto.available(),
            "watermark": bool(exports.long_watermark()),      # 5.19.0: the YouTube watermark goes on these exports
            "seglearn": seglearn.summary(),                   # 5.22.0: what Suggest segments learned from your segments
            "censor": cfg.get("censor", "off"), "censor_categories": [safety.CATEGORIES[c]["label"] for c in
                                                                      cfg.get("censor_categories", []) if c in safety.CATEGORIES]}


def _guard_chapters(pr: dict, pid: str) -> Optional[dict]:
    try:
        return chapters(pr, pid)
    except Exception:       # noqa: BLE001  the screen opens without chapters rather than not at all
        return None


def chapters(pr: dict, pid: str = "") -> Optional[dict]:
    """6.8.0 (Phase 3): chapters for the full VOD's YouTube description, from the newest Segments edit of this video:
    each segment's start in the VOD and its name ("0:00 Stream starts", "42:10 Plays League"). The export is the whole
    video, so a segment's start in the video is its time in the export. YouTube's rules: the first chapter at 0:00
    (a segment starting in the first 10 seconds moves there, otherwise "Stream starts" opens the list), at least three,
    each at least 10 seconds long. When the segments don't meet them, there's no text and why says which rule.
    {"edit", "text", "why"}, or None when no edit of this video has segments."""
    import segments
    import ytclips
    video = os.path.normcase(os.path.abspath(str(pr.get("video") or "")))
    edits = [e for e in segments._load() if any(s.get("on", True) for s in e.get("segments") or [])
             and ((pid and e.get("pid") in (pid, pr.get("cleaned") or pid))      # made on the recording: the same times
                  or (e.get("video") and os.path.normcase(os.path.abspath(str(e["video"]))) == video))]
    if not edits:
        return None
    e = max(edits, key=lambda x: float(x.get("updated") or x.get("created") or 0))
    dur = _duration(pr)
    rows = []
    for k, sg in enumerate(e["segments"]):
        if not sg.get("on", True):
            continue
        name = " ".join(segments.dated(str(sg.get("name") or ""), "").split()) or f"Segment {k + 1}"
        start = float(sg.get("start") or 0)
        if not dur or start < dur:
            rows.append([start, name[:100]])
    rows.sort(key=lambda r: r[0])
    out = {"edit": str(e.get("name") or "Segments"), "text": "", "why": ""}
    if rows and rows[0][0] < ytclips.CHAPTER_MIN:
        rows[0][0] = 0.0
    elif rows:
        rows.insert(0, [0.0, "Stream starts"])
    out["why"] = ytclips.chapter_fault(rows, dur, "this edit")
    if not out["why"]:
        out["text"] = ytclips.chapter_text(rows)
    return out


def yt_text(pr: dict) -> dict:
    """5.41.0: the title and description Export VOD's YouTube Studio box starts with: Settings › YouTube's templates
    filled in for the whole video, as Segments and Exports do for theirs."""
    import server
    import ytclips
    import segments
    # 6.52.0: the stream's own title and its day. An export opened by itself is named after its file ("… (full VOD)")
    root = str((engine._meta(pr["workdir"]) if pr.get("workdir") else {}).get("cleaned_from") or "")
    title = (str(engine._meta(root).get("title") or "") if root else "") or pr.get("title") \
        or os.path.splitext(os.path.basename(pr.get("video") or ""))[0]
    title = segments.dated(re.sub(r" \(full VOD\)( \(\d+\))?$", "", title), segments.stream_date(pr), True).replace(engine.NAME_SLASH, "/")
    link = str(pr.get("source") or "")              # for a file on this PC it's its path: never in a description
    try:
        return ytclips.texts({"title": title, "platform": "youtube", "link": link if link.startswith("http") else "",
                              "name_fields": {"streamer": server._streamer_name(pr)}})
    except Exception:       # noqa: BLE001  the box still opens, with the video's name
        return {"title": title, "description": ""}


def suggested_songs(pr: dict) -> list:
    """The songs you named on Export VOD's Erase song stretches (5.3), for Segments: [(start, end, source)]."""
    scan = load_scan(pr) or {}
    found = {(s["start"], s["end"]): (s.get("song") or {}).get("url", "") for s in scan.get("spans", [])}
    mine = load_music(pr)
    if not mine:                # the scan's stretches as they are: each recognised one with its recording
        return [(a, b, u) for (a, b), u in found.items() if song_source(u)]
    same = abs(float(mine["at"]) - float(scan.get("at") or 0)) < 1e-6
    out = []
    for s in mine["songs"]:
        if s.get("act") != "voice" or not (same or s.get("mine")):
            continue
        # the song you named, else the one recognised for the same stretch (edges you moved keep it)
        src = (song_source(s.get("song")) or song_source((s.get("found") or {}).get("url"))
               or (song_source(found.get((s["start"], s["end"]))) if same else ""))
        if src:
            out.append((s["start"], s["end"], src))
    return out


def covered(a: float, b: float, spans: list) -> bool:
    """Whether at least half of a to b is inside spans [(start, end)] (a stretch you moved the edges of still covers
    the one the scan found)."""
    if b <= a:
        return True
    inside = sum(max(0.0, min(b, y) - max(a, x)) for x, y in spans)
    return inside >= 0.5 * (b - a)


def suggested(pr: dict) -> tuple:
    """What Export VOD starts with for a video, for an export that has no screen of its own (Segments): each
    music stretch as you left it on Export VOD (5.0), or as the copyright scan suggests, and the flagged words in the categories Settings › Content
    check mutes. ([(start, end, "voice" | "mute")], [(start, end)])"""
    scan = _scan_view(load_scan(pr))
    music = [(s["start"], s["end"], s["suggest"]) for s in (scan or {}).get("spans", []) if s["suggest"] != "keep"]
    named = {(a, b) for a, b, _ in suggested_songs(pr)}
    mine = load_music(pr)
    if mine:          # what you set on Export VOD: all of it for this scan, only what you marked yourself for a newer one
        same = abs(float(mine["at"]) - float((scan or {}).get("at") or 0)) < 1e-6
        rows = [s for s in mine["songs"] if same or s.get("mine")]
        yours = [(s["start"], s["end"], s["act"]) for s in rows]
        # 5.7.3: with your list for this scan, the stretches the scan gained after it was made (Recognise the songs and
        # Look for songs everywhere add them to the same scan) are added too: they were left out, songs and all
        extra = [m for m in music if same and not covered(m[0], m[1], [(x, y) for x, y, _ in yours])]
        music = ([] if same else music) + extra + [(a, b, m) for a, b, m in yours if m != "keep"]
        # without the song eraser, an Erase song stretch is muted, unless you said which song it is (that needs no model)
        music = [(a, b, "mute" if m == "voice" and not can_erase() and (a, b) not in named else m) for a, b, m in sorted(music)]
    flags = (load_flags(pr) or {}).get("flags") or []
    return music, [(max(0.0, f["start"] - safety.PAD), f["end"] + safety.PAD) for f in flags if f.get("on")]
