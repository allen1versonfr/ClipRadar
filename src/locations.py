"""
Where Clip Radar keeps things (3.11), each changeable in Settings › Storage:

  projects    a folder per video: your review, analysis, transcripts, thumbnails
  downloads   downloaded videos and chat (empty: inside each project folder, as before)
  clips       rendered clips (empty: a "tiktok" folder inside each project folder, as before)
  vods        whole streams (empty: "VODs" in the projects folder) (5.0), in two folders of their own (5.33.0):
              "Recorded streams" (a live stream saved whole) and "Exported VODs" (what Export VOD made)
  segments    edits saved by Segments (empty: "Segments" in the projects folder) (5.0)
  temp        previews, framing data and the live recording buffer (safe to clear)
  logs        clipradar.log

Defaults are where things always went, so upgrading changes nothing. A folder on a drive that isn't
plugged in falls back to the default until it's back, and says so.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

import paths

KEYS = ("projects", "downloads", "clips", "vods", "segments", "temp", "logs")
LABELS = {"projects": "Projects", "downloads": "Downloaded videos", "clips": "Rendered clips",
          "vods": "VODs (recorded and exported)", "segments": "Segment exports",
          "temp": "Temporary files and cache", "logs": "Logs"}
# Exported VODs and segment exports have their own folders, apart from the clips (5.0). Before, they were saved
# with a video's clips, so Settings › Storage › Delete clips deleted them too. The folders sit next to the project
# folders (no meta.json in them, so they're never taken for a project) unless chosen in Settings › Storage.
# 5.33.0: the whole streams' folder is "VODs" (it was "Exported VODs", where the streams saved live went too, mixed in with
# the exports). Inside it, one folder for each kind (SUBFOLDERS). What's in the old folder stays where it is: a recorded
# stream's project, its music scan and its segments are found by the file's path, so moving it would lose them.
OWN_FOLDER = {"vods": "VODs", "segments": "Segments"}
SUBFOLDERS = {"recorded": "Recorded streams", "exported": "Exported VODs", "compilations": "Compilations", "backups": "Horizontal backups"}
LOW_SPACE = 5 * 1024 ** 3          # warn under 5 GB free
_lock = threading.Lock()
_FILE = lambda: os.path.join(str(paths.DATA_DIR), "locations.json")  # noqa: E731


def defaults() -> dict:
    return {"projects": str(paths.WORKROOT), "downloads": "", "clips": "", "vods": "", "segments": "",
            "temp": str(Path(paths.DATA_DIR) / "temp"), "logs": str(paths.DATA_DIR)}


def _read() -> Optional[dict]:
    """locations.json, or None. Windows refuses a read for a moment while a save replaces the file, so a refused
    read is tried again rather than taken for "nothing chosen" (5.0, as studio.json in 4.53)."""
    for i in range(5):
        try:
            with open(_FILE(), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except PermissionError:
            if i == 4:
                return None
            time.sleep(0.05 * (i + 1))
        except (OSError, ValueError):
            return None
    return None


def load_raw() -> dict:
    d = _read()
    return {k: str(d.get(k) or "") for k in KEYS} if d else {}


def _drive_present(p: str) -> bool:
    """False when the folder is on a drive (or network share) that isn't there right now."""
    anchor = Path(p).anchor
    return not anchor or os.path.exists(anchor)


def resolve(key: str) -> dict:
    """{"path", "set" (chosen by you), "ok", "problem"}. path is "" for downloads/clips when they live
    inside each project folder."""
    dflt = defaults()[key]
    chosen = load_raw().get(key, "")
    if not chosen:
        return {"path": dflt, "set": False, "ok": True, "problem": ""}
    if not _drive_present(chosen):
        return {"path": dflt, "set": True, "ok": False, "chosen": chosen,
                "problem": f"{chosen} isn't available (is the drive plugged in?). Using the default until it's back."}
    try:
        os.makedirs(chosen, exist_ok=True)
    except OSError as e:
        return {"path": dflt, "set": True, "ok": False, "chosen": chosen, "problem": f"Can't use {chosen}: {e.strerror or e}."}
    return {"path": chosen, "set": True, "ok": True, "problem": ""}


def path(key: str) -> str:
    return resolve(key)["path"]


def check(folder: str) -> dict:
    """Can Clip Radar use this folder? {"ok", "error", "free"}: it must exist (or be creatable) and be writable."""
    folder = (folder or "").strip().strip('"')
    if not folder:
        return {"ok": True, "error": "", "free": None}
    if not os.path.isabs(folder):
        return {"ok": False, "error": "Choose a full folder path (like D:\\Clips).", "free": None}
    if not _drive_present(folder):
        return {"ok": False, "error": "That drive isn't available.", "free": None}
    try:
        os.makedirs(folder, exist_ok=True)
        probe = os.path.join(folder, f".vc_write_test_{uuid.uuid4().hex[:6]}")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        return {"ok": False, "error": f"Clip Radar can't write there ({e.strerror or e}).", "free": None}
    return {"ok": True, "error": "", "free": free_space(folder)}


def free_space(folder: str) -> Optional[int]:
    p = folder
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def save(patch: dict) -> dict:
    """Change locations. Returns {"ok", "errors": {key: message}}. Nothing is moved: new work goes to the
    new place, and existing projects stay where they are (Clip Radar still finds them)."""
    cur = load_raw()
    errors = {}
    for k in KEYS:
        if k not in (patch or {}):
            continue
        v = str(patch[k] or "").strip().strip('"')
        if v and os.path.normcase(os.path.abspath(v)) == os.path.normcase(os.path.abspath(defaults()[k] or "")):
            v = ""                               # the default: store nothing, so it follows the app
        if v:
            c = check(v)
            if not c["ok"]:
                errors[k] = c["error"]
                continue
        if k == "projects" and cur.get("projects") != v:
            old = path("projects")
            hist = [h for h in _history() if h != old] + [old]
            cur["_history"] = hist[-8:]
        cur[k] = v
    with _lock:
        try:
            os.makedirs(str(paths.DATA_DIR), exist_ok=True)
            import persist        # atomic, a temporary file of its own, and retried while Windows has it open
            persist.write_json(_FILE(), dict(cur, _history=cur.get("_history", _history())), indent=1)
        except OSError as e:
            return {"ok": False, "errors": dict(errors, _file=str(e))}
    return {"ok": not errors, "errors": errors}


def _history() -> list:
    return [h for h in ((_read() or {}).get("_history") or []) if isinstance(h, str)]


def project_roots() -> list:
    """Where projects are now, and where they were before you moved the Projects folder."""
    out = []
    for p in [path("projects")] + _history()[::-1]:
        if p and p not in out and os.path.isdir(p):
            out.append(p)
    return out


def download_dir(workdir: str) -> str:
    """Where a project's downloaded video goes."""
    root = path("downloads")
    return os.path.join(root, os.path.basename(workdir)) if root else workdir


_SEEK: dict = {}


def seek_penalty(folder: str) -> Optional[bool]:
    """Whether the drive a folder is on is a spinning hard drive (True), an SSD (False), or can't be told (None).
    Asked of Windows once per drive; needs no administrator rights."""
    drive = os.path.splitdrive(os.path.abspath(folder))[0].upper()
    if os.name != "nt" or len(drive) != 2 or not drive.endswith(":"):
        return None
    if drive in _SEEK:
        return _SEEK[drive]
    got = None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]

        class Query(ctypes.Structure):
            _fields_ = [("PropertyId", wintypes.DWORD), ("QueryType", wintypes.DWORD), ("Extra", ctypes.c_ubyte * 4)]

        class Seek(ctypes.Structure):
            _fields_ = [("Version", wintypes.DWORD), ("Size", wintypes.DWORD), ("IncursSeekPenalty", ctypes.c_ubyte)]

        h = k32.CreateFileW(f"\\\\.\\{drive}", 0, 3, None, 3, 0, None)     # no access asked: no admin needed
        if h and h != wintypes.HANDLE(-1).value:
            q, d, n = Query(7, 0), Seek(), wintypes.DWORD()               # StorageDeviceSeekPenaltyProperty
            if k32.DeviceIoControl(h, 0x2D1400, ctypes.byref(q), ctypes.sizeof(q), ctypes.byref(d),
                                   ctypes.sizeof(d), ctypes.byref(n), None):
                got = bool(d.IncursSeekPenalty)
            k32.CloseHandle(h)
    except Exception:      # noqa: BLE001  unknown: downloads go where they always went
        got = None
    _SEEK[drive] = got
    return got


def _drive(folder: str) -> str:
    return os.path.splitdrive(os.path.abspath(folder))[0].upper()


STAGING = "downloading"     # under the app's data folder: never emptied by Clear temporary files


def staging_dir(workdir: str, need: float = 0) -> str:
    """5.39.0: where a download is fetched and joined before it goes to its real folder, or '' to download
    straight there. A download on a hard drive was written three times on it (the pieces, then yt-dlp joining
    them, then the join into one ordinary MP4) while a live recording and the early sound wrote alongside: the
    joins took 7 to 30 minutes, longer than the download. On an SSD those are quick, and the hard drive gets
    the finished video in one straight write. Only when the app's own drive
    is an SSD (and the downloads' drive isn't known to be one), and it has room for the pieces and the joined copy (need: the download's size, 0 if unknown)."""
    final = download_dir(workdir)
    root = os.path.join(str(paths.DATA_DIR), STAGING)
    if _drive(final) == _drive(root):
        return ""
    # an old hard drive may not say what it is (a 2009 WD Green answers nothing): anything but a known SSD
    if seek_penalty(root) is not False or seek_penalty(final) is False:
        return ""
    free = free_space(root)
    want = (need * 2.2 if need > 0 else 40e9) + 10e9
    if free is None or free < want:
        return ""
    return os.path.join(root, os.path.basename(os.path.normpath(workdir)))


def drop_stale_staging(keep: str = "", older_than: float = 3 * 86400):
    """Downloads stopped part way in the staging folder long ago (their project was deleted or never reopened)."""
    root = os.path.join(str(paths.DATA_DIR), STAGING)
    if not os.path.isdir(root):
        return
    now = time.time()
    for name in os.listdir(root):
        p = os.path.join(root, name)
        if keep and os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(keep)):
            continue
        try:
            if now - _newest(p) > older_than:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


def clips_dir(workdir: str) -> str:
    root = path("clips")
    return os.path.join(root, os.path.basename(workdir)) if root else os.path.join(workdir, "tiktok")


def vods_dir() -> str:
    """Where whole streams go: Settings › Storage › VODs, or "VODs" next to the project folders. Recorded and exported
    ones each in a folder of their own inside it (recorded_dir, exported_dir)."""
    return path("vods") or os.path.join(path("projects"), OWN_FOLDER["vods"])


def recorded_dir() -> str:
    """5.33.0: where a live stream saved whole goes: VODs › Recorded streams."""
    return os.path.join(vods_dir(), SUBFOLDERS["recorded"])


def exported_dir() -> str:
    """5.33.0: where Export VOD saves a video (the stream with its songs and flagged words dealt with): VODs › Exported VODs."""
    return os.path.join(vods_dir(), SUBFOLDERS["exported"])


def segments_dir() -> str:
    """Where Segments saves an edit: Settings › Storage › Segment exports, or "Segments" next to the project folders."""
    return path("segments") or os.path.join(path("projects"), OWN_FOLDER["segments"])


def folder(key: str) -> str:
    """The folder a location names, with the ones that default to a place of their own worked out."""
    if key in SUBFOLDERS:
        return os.path.join(vods_dir(), SUBFOLDERS[key])
    return vods_dir() if key == "vods" else segments_dir() if key == "segments" else path(key)


def temp_dir(*parts: str) -> str:
    d = os.path.join(path("temp"), *parts)
    os.makedirs(d, exist_ok=True)
    return d


def problems() -> list:
    return [dict(resolve(k), key=k, label=LABELS[k]) for k in KEYS if not resolve(k)["ok"]]


def _size(d: str) -> int:
    total = 0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def view(sizes: bool = True) -> dict:
    out = []
    for k in KEYS:
        r = resolve(k)
        shown = r["path"] or (folder(k) if k in OWN_FOLDER else "")
        where = shown or ("Inside each project folder" if k in ("downloads", "clips") else "")
        free = free_space(shown or path("projects"))
        out.append({"key": k, "label": LABELS[k], "path": shown, "where": where, "chosen": r.get("chosen", load_raw().get(k, "")),
                    "set": r["set"], "ok": r["ok"], "problem": r["problem"], "default": defaults()[k],
                    "free": free, "low": free is not None and free < LOW_SPACE,
                    "bytes": _size(shown) if sizes and shown and k in ("temp", "logs") else None})
    return {"locations": out}


def _newest(p: str) -> float:
    if not os.path.isdir(p):
        return os.path.getmtime(p)
    t = os.path.getmtime(p)
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                t = max(t, os.path.getmtime(os.path.join(r, f)))
            except OSError:
                pass
    return t


UNSAVED = ".unsaved-stream"        # in a folder of recorded pieces whose stream isn't saved as a video yet (live.py)


def clear_temp(keep: tuple = (), older_than: float = 0) -> dict:
    """Empty the temporary folder (previews, framing data, finished live buffers). Never touches videos
    you opened, downloads, projects or clips. keep: folders in use (running live sessions). The recorded pieces of a
    stream that isn't saved yet stay too (6.63.0); "kept" is their size, for the ones not in use.
    older_than: only what hasn't changed for this many seconds (automatic cleanup keeps recent caches)."""
    root = path("temp")
    freed, failed, kept = 0, 0, 0
    if not os.path.isdir(root):
        return {"freed": 0, "failed": 0, "kept": 0}
    keep_n = {os.path.normcase(os.path.abspath(k)) for k in keep}
    now = time.time()
    for name in os.listdir(root):
        p = os.path.join(root, name)
        if os.path.normcase(os.path.abspath(p)) in keep_n:
            continue
        if os.path.exists(os.path.join(p, UNSAVED)):
            kept += _size(p)
            continue
        try:
            if older_than and now - _newest(p) < older_than:
                continue
        except OSError:
            continue
        size = _size(p) if os.path.isdir(p) else (os.path.getsize(p) if os.path.exists(p) else 0)
        try:
            if os.path.isdir(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            freed += size
        except OSError:
            failed += 1
    return {"freed": freed, "failed": failed, "kept": kept}


def stale_partials(roots: list, older_than: float = 24 * 3600) -> list:
    """Leftovers of downloads that stopped long ago (yt-dlp .part/.ytdl files). Only Clip Radar's own:
    a projects folder can be a whole drive (D:\\), so a folder must be a project (meta.json) or sit in
    the Downloads location, and the file must be one of its downloads (vod.*). Unreadable folders
    (System Volume Information) are skipped."""
    out, now = [], time.time()
    dl = path("downloads")
    dl = os.path.normcase(os.path.abspath(dl)) if dl else ""
    for r in roots:
        if not r or not os.path.isdir(r):
            continue
        in_downloads = bool(dl) and os.path.normcase(os.path.abspath(r)) == dl
        try:
            names = os.listdir(r)
        except OSError:
            continue
        for d in names:
            pd = os.path.join(r, d)
            if not os.path.isdir(pd) or not (in_downloads or os.path.isfile(os.path.join(pd, "meta.json"))):
                continue
            try:
                files = os.listdir(pd)
            except OSError:
                continue
            for f in files:
                # also a join that was stopped (vod.temp.*) and TwitchDownloader's unfinished file (4.45)
                # 6.45.0: and TwitchDownloader's unfinished chat (chat.part.json)
                if (f.startswith("vod.") and (f.endswith((".part", ".ytdl")) or ".part-Frag" in f
                                              or f.startswith(("vod.temp.", "vod.landing.")) or f == "vod.tdl-part.mp4")
                        or f == "chat.part.json"):
                    fp = os.path.join(pd, f)
                    try:
                        if now - os.path.getmtime(fp) > older_than:
                            out.append(fp)
                    except OSError:
                        pass
    return out


def memory() -> dict:
    """{"free", "total"} in bytes, or Nones when it can't be read."""
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return {"free": int(m.ullAvailPhys), "total": int(m.ullTotalPhys)}
        else:
            info = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    k, v = line.split(":", 1)
                    info[k] = int(v.split()[0]) * 1024
            return {"free": info.get("MemAvailable"), "total": info.get("MemTotal")}
    except Exception:
        pass
    return {"free": None, "total": None}
