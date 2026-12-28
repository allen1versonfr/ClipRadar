"""
YouTube thumbnails for an exported VOD (6.39.0, Export VOD › Make a thumbnail), an exported segment and a compilation
(6.40.0). This finds the frames; the thumbnail itself is drawn in the window (web/src/features/thumbnail/draw.ts), so what
you see is what's saved.

  start(S, tid)            the job that finds PICKS frames: around the video's best clips when it has any, and spread over
                           it; other moments than the ones it's shown already
  add_frame(pr, t)         the frame at t, for "Use the moment on screen"
  save(pr, image, design)  the finished picture (a JPG as base64), in Pictures; used by Upload to YouTube Studio (path_of)
  forget(pr)               no thumbnail on the upload any more (the picture stays)
  view(pr)                 what the screen shows
  of_file(path, ...)       a segment's or a compilation's file, as the pr of the others; project(S, tid) finds either again
  for_upload(path)         the thumbnail made for such a file, for its upload

A frame is better the bigger, sharper and better lit the face in it is. With a facecam, only the face in it counts, not one
in the game or in a video being watched. Only when you ask: nothing here runs while clips are found or rendered, and it waits
for a game. The frames are in the project's folder (thumbnail_frames), and go with it. Once you've cut parts out of the export, frames come from the
cut video, so nothing you took out ends up on its thumbnail. A file's are in the data folder (thumbnails), until it's gone.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import cutout
import engine
import errorlog
import exports
import framing
import gamehold
import locations
import paths
import persist
import safety
import stills

PICKS = 6               # frames found each time
CLIPS = 10              # the best clips looked at
SPREAD = 24             # and this many moments spread over the video
AROUND = (-0.6, 0.3, 1.2)       # seconds from a clip's peak: a face changes a lot in a second
APART = 20.0            # seconds between two picks, at least (a short video: less)
MOST = 60               # frames kept in all
BIGGEST = 2_000_000     # bytes: YouTube's limit for a thumbnail
SHORT = 180             # seconds: a tall or square video up to this long is a Short, and YouTube takes no thumbnail for one
SURE = 0.48             # a face is one when a second look agrees this much (framing.second_look): parcels, sleeves and bottles got
                        # 0.45 at most, bar a helmet and one parcel (0.75); a head turned well away 0.5, most faces 0.9 and up
TWO_UP = 0.2             # of the picture's height: two people are only told apart from pictures of people when both are this big
                        # (on a real stream, faces in web pages and adverts on the screen were 0.09 to 0.18; a call's, 0.28 and up)
_lock = threading.RLock()
_files: dict = {}       # {tid: pr} of the segments and compilations asked about since Clip Radar opened
_SMALL = {"a", "an", "and", "are", "as", "at", "be", "but", "for", "from", "his", "her", "in", "is", "it", "its", "of", "on",
          "or", "so", "that", "the", "their", "to", "was", "while", "with", "he", "she", "they", "i", "you", "we", "this"}


def _file(pr: dict) -> str:
    return os.path.join(pr["workdir"], "thumbnail.json")


def _folder(pr: dict) -> str:
    return os.path.join(pr["workdir"], "thumbnail_frames")


def _load(pr: dict) -> dict:
    with _lock:
        if "yt_thumb" not in pr:
            d = persist.read_json(_file(pr))
            d = d if isinstance(d, dict) else {}
            pr["yt_thumb"] = {"round": int(d.get("round") or 0), "path": str(d.get("path") or ""), "at": float(d.get("at") or 0),
                              "design": d.get("design") if isinstance(d.get("design"), dict) else None,
                              "frames": [f for f in d.get("frames") or [] if isinstance(f, dict) and f.get("id")]}
        return pr["yt_thumb"]


def _keep(pr: dict, d: dict):
    os.makedirs(pr["workdir"], exist_ok=True)
    with _lock:
        pr["yt_thumb"] = d
        persist.write_json(_file(pr), dict(d, video=pr["video"], tid=pr["tid"]) if pr.get("tid") else d)


# ---------------------------------------------------------------- a segment's or a compilation's file (6.40.0)

def _all_files() -> str:
    return os.path.join(str(paths.DATA_DIR), "thumbnails")


def _tid(path: str) -> str:
    """The same for one file for good; one made later under its name is another video."""
    path = os.path.normcase(os.path.abspath(path))
    return "f" + hashlib.sha256(f"{path}|{int(os.path.getmtime(path))}".encode()).hexdigest()[:20]


def of_file(path: str, title: str, clips_of=None, mixed: bool = False) -> dict:
    """clips_of(): the clips in it, looked up when frames are. mixed: of several streams, so a facecam's place in one says
    nothing about another."""
    tid = _tid(path)
    with _lock:
        pr = _files.get(tid)
    if pr is None:
        wd = os.path.join(_all_files(), tid)
        pr = {"tid": tid, "video": path, "workdir": wd, "info": engine.probe(path), "clips": []}
        with _lock:
            pr = _files.setdefault(tid, pr)
    pr.update(title=title, clips_of=clips_of, mixed=mixed)
    return pr


def project(S, tid: str):
    return S.projects.get(tid) or _files.get(tid)


def is_short(pr: dict) -> bool:
    i = pr.get("info") or {}
    return int(i.get("width") or 0) <= int(i.get("height") or 0) and _duration(pr) <= SHORT


def for_upload(path: str) -> str:
    """The thumbnail made for a segment or a compilation, "" for none."""
    try:
        d = persist.read_json(os.path.join(_all_files(), _tid(path), "thumbnail.json"))
    except OSError:
        return ""
    p = str(d.get("path") or "") if isinstance(d, dict) else ""
    return p if p and os.path.isfile(p) else ""


def drop(tid: str):
    """Its frames go with the video. The finished picture stays in Pictures."""
    with _lock:
        _files.pop(tid, None)
    if re.fullmatch(r"f[0-9a-f]{20}", tid or ""):
        shutil.rmtree(os.path.join(_all_files(), tid), ignore_errors=True)


def _sweep():
    """The frames of videos deleted or made again since. One on a drive that isn't plugged in now is left alone."""
    try:
        names = os.listdir(_all_files())
    except OSError:
        return
    for tid in names:
        d = persist.read_json(os.path.join(_all_files(), tid, "thumbnail.json"))
        video = str(d.get("video") or "") if isinstance(d, dict) else ""
        try:
            if video and os.path.isdir(os.path.dirname(video)) and not (os.path.isfile(video) and _tid(video) == tid):
                drop(tid)
        except OSError:
            pass


def frame_path(pr: dict, fid: str, person: bool = False) -> str:
    """A frame, or (person) the streamer cut out of it."""
    return os.path.join(_folder(pr), f"{fid}.{'png' if person else 'jpg'}") if re.fullmatch(r"x?\d{1,9}", fid or "") else ""


def path_of(pr: dict) -> str:
    """The thumbnail an upload takes with it, "" for none."""
    p = _load(pr)["path"]
    return p if p and os.path.isfile(p) else ""


def view(pr: dict) -> dict:
    d, p = _load(pr), path_of(pr)
    return {"round": d["round"], "frames": _shown(pr), "design": d["design"] if p else None, "file": os.path.basename(p), "folder": os.path.dirname(p), "at": d["at"], "note": pr.get("yt_thumb_note") or "", "mixed": bool(pr.get("mixed"))}


def _shown(pr: dict) -> list:
    """The frames of the video as it is now: once parts are cut out of the export, only the cut video's (and any you took
    from the player yourself)."""
    cut = _source(pr)[2]
    return [f for f in _load(pr)["frames"] if f.get("cut", "") == cut or not f.get("round")]


def short_words(title: str) -> str:
    """Up to three words of a title (more reads worse small), the last one starred (it gets the colour): "He finally beats the boss 😭" gives
    "finally beats *boss*". "" when there's nothing to say."""
    words = re.findall(r"\$?[^\W_](?:[\w'’$%*-]|[.,](?=\d))*", re.sub(r"[#@]\S+", " ", title or ""))
    if len(words) > 3:
        words = [w for w in words if w.lower() not in _SMALL] or words
        words = words[-3:]             # a title's point is at its end
    if not words:
        return ""
    text = safety.mask_text(" ".join(words)).split()
    text[-1] = f"*{text[-1].rstrip('.')}*"
    return " ".join(text)


def _source(pr: dict) -> tuple:
    """(the file frames come from, its length, "" or the cut video's name)."""
    if pr.get("vod_trimmed"):
        import vodexport
        path = vodexport.trim_source(pr)
        if path:
            return path, float(pr.get("vod_out_duration") or 0) or _duration(pr), os.path.basename(path)
    return pr["video"], _duration(pr), ""


def _moments(pr: dict, duration: float, seen: list) -> list:
    """[(second, title, how good its clip is 0-1)] to look at."""
    out = []
    clips = [c for c in [*(pr.get("clips") or []), *(pr.get("gems") or [])] if isinstance(c, dict) and c.get("state") != "skipped"]
    if _source(pr)[2]:
        clips = []                      # their times are the uncut video's
    clips.sort(key=lambda c: -float(c.get("score") or 0))
    fresh = [c for c in clips if all(abs(float(c.get("peak", c.get("start", 0))) - t) > 3 for t in seen)][:CLIPS]
    for n, c in enumerate(fresh):
        at = float(c.get("peak", c.get("start", 0)))
        out += [(at + d, str(c.get("title") or ""), 1 - n / (2 * CLIPS)) for d in AROUND]
    # each round looks between the moments the one before looked at
    shift = (len(seen) // PICKS % 5) / 5
    out += [((k + 0.5 + shift) / (SPREAD + 1) * duration, "", 0.0) for k in range(SPREAD)]
    return [(min(max(0.0, t), max(0.0, duration - 0.2)), w, g) for t, w, g in out]


def _in_cam(face, cam) -> bool:
    x, y, w, h = cam
    return x - .02 <= (face[0] + face[2]) / 2 <= x + w + .02 and y - .02 <= (face[1] + face[3]) / 2 <= y + h + .02


def _all_in_cam(face, cam) -> bool:
    """A face that sticks out of the facecam isn't in it: there is none, and the streamer only stood there a few times."""
    x, y, w, h = cam
    return face[0] >= x - .02 and face[1] >= y - .02 and face[2] <= x + w + .02 and face[3] <= y + h + .02


def _look(frame: np.ndarray, faces: list, cam, mixed: bool = False, shape: float = 16 / 9) -> tuple:
    """(how good, the face [x1, y1, x2, y2] or None) of one frame. mixed: a clip without a face in that facecam may have
    its own somewhere else. shape: the video's width / height."""
    if cam:
        inside = [f for f in faces if _in_cam(f, cam)]
        faces = inside if inside or not mixed else faces
    light = float(frame.mean()) / 255
    # the biggest that a second look agrees on: a parcel can score as high as a face
    for f in sorted(faces, key=lambda f: -(f[2] - f[0]) * (f[3] - f[1]) * f[4]):
        sure = framing.second_look(frame, f, shape)
        if sure >= SURE:
            break
    else:
        return 0.15 * min(1.0, light * 3), None
    H, W = frame.shape[:2]
    x1, y1, x2, y2 = int(f[0] * W), int(f[1] * H), max(int(f[2] * W), int(f[0] * W) + 4), max(int(f[3] * H), int(f[1] * H) + 4)
    grey = frame[y1:y2, x1:x2].astype(np.float32).mean(axis=2)
    if grey.shape[0] < 4 or grey.shape[1] < 4:
        return 0.1, None
    edges = np.abs(4 * grey[1:-1, 1:-1] - grey[:-2, 1:-1] - grey[2:, 1:-1] - grey[1:-1, :-2] - grey[1:-1, 2:]).mean()
    lit = 1 - min(1.0, abs(float(grey.mean()) / 255 - 0.55) / 0.55)
    size = min(1.0, (f[3] - f[1]) / 0.4)
    return 0.3 + 0.35 * size + 0.35 * min(1.0, edges / 25) + 0.25 * lit + 0.5 * sure - 0.25, [round(float(v), 4) for v in f[:4]]


def _second(frame: np.ndarray, faces: list, first, shape: float = 16 / 9):
    """Another person in the same frame (a video call, a guest), for the Call look, or None. Both faces big and about the
    same size: small ones are pictures in a list or a web page, or people in the game or a video being watched."""
    tall = first[3] - first[1]
    if tall < TWO_UP:
        return None
    for f in sorted(faces, key=lambda f: -(f[2] - f[0]) * (f[3] - f[1]) * f[4]):
        apart = not first[0] <= (f[0] + f[2]) / 2 <= first[2]
        if apart and f[3] - f[1] >= max(TWO_UP, 0.6 * tall) and framing.second_look(frame, f, shape) >= SURE:
            return [round(float(v), 4) for v in f[:4]]
    return None


def _full_frame(pr: dict, video: str, t: float) -> str:
    """The frame at t, up to 1920 wide, in the project's folder. Its id; "" when there's none."""
    fid = ("" if video == pr["video"] else "x") + str(int(round(t * 10)))
    out = frame_path(pr, fid)
    if os.path.isfile(out) and video == pr["video"]:
        return fid
    os.makedirs(_folder(pr), exist_ok=True)
    tmp = out + ".part.jpg"
    try:
        # its colours as Save picture has them (stills.py)
        engine.run([engine.ffmpeg(), "-v", "error", "-y", "-nostdin", "-ss", f"{t:.3f}", "-i", video, "-frames:v", "1", "-vf",
                    f"scale='min(1920,iw)':-2:in_color_matrix={stills._matrix(video, int((pr.get('info') or {}).get('height') or 0))}:"
                    "out_color_matrix=bt601:out_range=pc,format=yuvj420p", "-q:v", "2", tmp], timeout=90)
        if not os.path.isfile(tmp) or not os.path.getsize(tmp):
            return ""
        os.replace(tmp, out)
        return fid
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _duration(pr: dict) -> float:
    return float((pr.get("info") or {}).get("duration") or 0)


def _shape(pr: dict) -> float:
    i = pr.get("info") or {}
    return float(i.get("width") or 16) / float(i.get("height") or 9)


def _cam(pr: dict):
    try:
        return framing.suggest(pr["video"], _duration(pr) or 60.0,
                               locations.temp_dir(os.path.basename(pr["workdir"]), "framing")).get("cam") or None
    except engine.Cancelled:
        raise
    except Exception:       # noqa: BLE001  the biggest face, then
        return None


def _looked(video: str, moments: list, cam, check, progress=lambda x: None, mixed: bool = False, shape: float = 16 / 9) -> list:
    """[(how good, second, title, face, second face)] of the moments whose frame could be read."""
    out = []

    def read(m):
        check()
        # exactly the moment _full_frame saves: the keyframe before it can be seconds away, with the face somewhere else
        return m, framing._spread_frame(video, m[0], fast=False)
    with ThreadPoolExecutor(framing.SPREAD_WORKERS) as ex:
        for n, (m, frame) in enumerate(ex.map(read, moments)):
            check()
            if frame is not None:
                faces = framing.detect_fine(frame[None])[0]
                score, face = _look(frame, faces, cam, mixed, shape)
                out.append((score + 0.4 * m[2], m[0], m[1], face, _second(frame, faces, face, shape) if face else None))
            progress((n + 1) / len(moments))
    return out


def _entry(fid: str, t: float, title: str, face, cam, round_: int, words: str, cut: str = "", face2=None) -> dict:
    return {"face2": face2, "id": fid, "t": round(t, 1), "title": title, "words": words, "face": face, "cam": cam if face and cam and _all_in_cam(face, cam) else None, "round": round_, "cut": cut}


def _cut_out(pr: dict, e: dict) -> None:
    """The streamer cut out of a frame, when it has a face and the cut-out comes out well."""
    e["person"] = None
    if e["face"] and cutout.ready():
        try:
            jpg = frame_path(pr, e["id"])
            size = engine.probe(jpg)
            e["person"] = cutout.person(jpg, int(size["width"]), int(size["height"]), e["face"], e["cam"], frame_path(pr, e["id"], True))
        except engine.Cancelled:
            raise
        except Exception as x:      # noqa: BLE001  the face goes in a box, then
            errorlog.record("thumbnail", f"Couldn't cut the streamer out: {str(x)[:200]}")


def _get_model(pr: dict, check, step):
    pr["yt_thumb_note"] = ""
    if cutout.ready():
        return
    step(f"Getting the cut-out model ({cutout.MODEL_MB} MB, once)")
    try:
        cutout.download(check)
    except engine.Cancelled:
        raise
    except Exception as e:          # noqa: BLE001  no internet: thumbnails without it
        errorlog.record("thumbnail", f"Couldn't get the cut-out model: {str(e)[:200]}")
        pr["yt_thumb_note"] = (f"The part that cuts the streamer out ({cutout.MODEL_MB} MB) couldn't be downloaded, so faces are in a box. "
                               "Check the internet, then press Make 6 more.")


def _add(pr: dict, entries: list, round_: int = 0):
    d = _load(pr)
    with _lock:
        new = {e["id"] for e in entries}
        frames = [f for f in d["frames"] if f["id"] not in new] + entries
        for f in frames[:-MOST]:
            for person in (False, True):
                try:
                    os.remove(frame_path(pr, f["id"], person))
                except OSError:
                    pass
        _keep(pr, dict(d, frames=frames[-MOST:], round=round_ or d["round"]))


def find(pr: dict, check=lambda: None, progress=lambda x: None, step=lambda s: None) -> dict:
    gamehold.wait(check, lambda what: step(f"Waiting for {what}"))
    step("Looking for the best frames")
    (video, dur, cut), d = _source(pr), _load(pr)
    if not os.path.isfile(video):
        raise RuntimeError("This video's file isn't on this PC any more, so there are no frames to use.")
    seen = [f["t"] for f in _shown(pr)]
    cam = _cam(pr)
    looked = sorted(_looked(video, _moments(pr, dur, seen), cam, check, lambda x: progress(0.8 * x), bool(pr.get("mixed")), _shape(pr)), key=lambda r: -r[0])
    apart = min(APART, dur / (3 * PICKS))
    picks: list = []
    for r in looked:
        if len(picks) < PICKS and all(abs(r[1] - t) >= apart for t in [*(p[1] for p in picks), *seen]):
            picks.append(r)
    if not picks:
        raise RuntimeError("There are no other frames to show from this video." if seen else "No frame of this video could be read.")
    if any(p[3] for p in picks):
        _get_model(pr, check, step)
    step("Cutting out the streamer")
    round_, entries = d["round"] + 1, []
    spare = short_words(pr.get("title") or "") or "you have to *see* this"
    for n, (_score, t, title, face, face2) in enumerate(picks):
        check()
        fid = _full_frame(pr, video, t)
        if fid:
            entries.append(_entry(fid, t, title, face, cam, round_, short_words(title) or spare, cut, face2))
            _cut_out(pr, entries[-1])
        progress(0.8 + 0.2 * (n + 1) / len(picks))
    if not entries:
        raise RuntimeError("No frame of this video could be read.")
    cutout.release()
    _add(pr, entries, round_)
    return {"found": len(entries)}


def start(S, tid: str) -> dict:
    import vodexport
    pr = project(S, tid)

    def go(job):
        if pr.get("tid"):
            _sweep()
            _keep(pr, _load(pr))            # whose frames these are, for the next sweep
            pr["clips"] = pr["clips_of"]() if pr["clips_of"] else []
        return find(pr, S.job_check(job), S.job_progress(job, 0, 1), S.job_step(job))
    return vodexport._start(S, tid, "vod_thumb_job", "thumbnail", go, pr)


def file_view(S, pr: dict) -> dict:
    """What the thumbnail panel of a segment or a compilation shows. short: YouTube takes none for it."""
    import vodexport
    return {"id": pr["tid"], "title": pr["title"], "exists": os.path.isfile(pr["video"]), "short": is_short(pr),
            "thumb": view(pr), "job": vodexport._job_view(S, S.jobs.get(pr.get("vod_thumb_job", "")))}


def add_frame(pr: dict, t: float) -> dict:
    """The moment on screen in the preview."""
    if not os.path.isfile(pr["video"]):
        raise RuntimeError("This video's file isn't on this PC any more.")
    t = min(max(0.0, t), max(0.0, _duration(pr) - 0.2))
    cam = _cam(pr)
    got = _looked(pr["video"], [(t, "", 1.0)], cam, lambda: None, mixed=bool(pr.get("mixed")), shape=_shape(pr))
    fid = _full_frame(pr, pr["video"], t)
    if not fid:
        raise RuntimeError("There's no picture at this point of the video.")
    e = _entry(fid, t, "", got[0][3] if got else None, cam, 0, short_words(pr.get("title") or "") or "you have to *see* this", face2=got[0][4] if got else None)
    _cut_out(pr, e)
    cutout.release()
    _add(pr, [e])
    return e


def save(pr: dict, image: str, design=None) -> dict:
    try:
        data = base64.b64decode(image.partition(",")[2] if image.startswith("data:") else image, validate=True)
    except ValueError:
        data = b""
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("That isn't a picture.")
    if len(data) > BIGGEST:
        raise ValueError("The picture is over YouTube's limit of 2 MB.")
    d = _load(pr)
    with _lock:
        out = d["path"]
        if not out or not os.path.isdir(os.path.dirname(out)):
            base = os.path.join(stills.folder(), f"{exports.safe(pr.get('title') or '', 80) or 'Video'} thumbnail")
            os.makedirs(os.path.dirname(base), exist_ok=True)
            out, n = base + ".jpg", 2
            while os.path.exists(out):              # another video of the same name
                out, n = f"{base} ({n}).jpg", n + 1
        with open(out + ".part", "wb") as f:
            f.write(data)
        os.replace(out + ".part", out)
        design = design if isinstance(design, dict) and len(json.dumps(design)) < 4000 else None
        _keep(pr, dict(d, path=out, at=time.time(), design=design))
    return view(pr)


def forget(pr: dict) -> dict:
    _keep(pr, dict(_load(pr), path="", at=0.0))
    return view(pr)
