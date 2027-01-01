"""
Storage: what Clip Radar has on disk, and cleaning it up (moved from engine.py, hardening phase 4a; no changes).

Only folders Clip Radar made (they contain meta.json) are ever touched, and a local video you pointed Clip Radar
at is never deleted; it lives outside these folders.

  storage_summary(workroot)            how many VODs and clips, and how much room they take
  delete_vods(workroot), delete_clips(workroot)
  recent_projects(workroot, limit)     for Home's recent list

engine.py re-exports these names, so engine.storage_summary and the rest still work. A test that replaces one
replaces it here (storage._remove = fake), where the code that calls it looks it up.
"""

from __future__ import annotations

import os
import shutil
import time


def _project_dirs(workroot: str) -> list:
    if not os.path.isdir(workroot):
        return []
    out = []
    for d in os.listdir(workroot):
        p = os.path.join(workroot, d)
        if os.path.isdir(p) and not os.path.islink(p) and os.path.isfile(os.path.join(p, "meta.json")):
            out.append(p)
    return out


def _vod_files(pdir: str) -> list:
    """Downloaded video in a project folder (or the Downloads location): the VOD (incl. half-finished
    downloads), or for a live session its recording buffer and the cut-out moments."""
    import locations
    out = []
    dl = locations.download_dir(pdir)
    for d in dict.fromkeys([pdir, dl]):
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            p = os.path.join(d, f)
            if os.path.isfile(p) and (f.startswith("vod.") or f.startswith("chat_raw")):
                out.append(p)
    for sub in ("segments", "moments"):
        d = os.path.join(pdir, sub)
        if os.path.isdir(d):
            out += [os.path.join(d, f) for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))]
    return out


def _has_vod(pdir: str) -> bool:
    from engine import VIDEO_EXTS
    return any(os.path.splitext(f)[1].lower() in VIDEO_EXTS | {".ts"} for f in _vod_files(pdir))


def _clip_files(pdir: str) -> list:
    """Rendered clips for a project: its "tiktok" folder and, when set, the Clips location."""
    import locations
    out = []
    for tdir in dict.fromkeys([os.path.join(pdir, "tiktok"), locations.clips_dir(pdir)]):
        if os.path.isdir(tdir):
            out += [os.path.join(tdir, f) for f in os.listdir(tdir)
                    if os.path.isfile(os.path.join(tdir, f)) and f.lower().endswith((".mp4", ".mov", ".webm", ".srt", ".ass", ".wav", ".txt"))]
    return out


def _size(files: list) -> int:
    total = 0
    for f in files:
        try:
            total += os.path.getsize(f)
        except OSError:
            pass
    return total


def _dir_size(d: str) -> int:
    total = 0
    for root, _, files in os.walk(d):
        total += _size([os.path.join(root, f) for f in files])
    return total


def storage_summary(workroot: str) -> dict:
    vods, clips = [], []
    other, vod_count = 0, 0
    for pdir in _project_dirs(workroot):
        v = [f for f in _vod_files(pdir) if not f.endswith(".json")]
        vods += v
        vod_count += 1 if _has_vod(pdir) else 0
        clips += [f for f in _clip_files(pdir) if f.lower().endswith(".mp4")]
        other += _dir_size(os.path.join(pdir, "thumbs"))
    return {
        "vods": {"count": vod_count, "bytes": _size(vods)},
        "clips": {"count": len(clips), "bytes": _size(clips)},
        "other_bytes": other,
        "workroot": workroot,
    }


def _remove(paths_: list) -> tuple:
    freed, failed = 0, []
    for p in paths_:
        try:
            size = os.path.getsize(p)
        except OSError:
            continue
        for attempt in range(3):  # Windows can briefly lock a file that was just being read
            try:
                os.remove(p)
                freed += size
                break
            except FileNotFoundError:
                break
            except OSError as e:
                if attempt == 2:
                    failed.append(os.path.basename(p))
                    # name who has it open (Windows), so a file that stays busy can be traced
                    import filelocks
                    who = filelocks.who_has(p)
                    print(f"  Couldn't delete {os.path.basename(p)}: {e.strerror or e}"
                          + (f"; open in {', '.join(who)}" if who else ""), flush=True)
                else:
                    time.sleep(0.4)
    return freed, failed


def _local_video(pdir: str) -> bool:
    """Whether the folder is the review of a video kept somewhere else that's still there (a recorded stream, a video
    opened from the PC), or on a drive that isn't plugged in."""
    import persist
    m = persist.read_json(os.path.join(pdir, "meta.json"))
    return isinstance(m, dict) and bool(m.get("local")) and not persist.file_gone(str(m.get("source") or ""))


def _has_chat(pdir: str) -> bool:
    """Whether the folder has the stream's chat: its replay, or what was read off the picture. Twitch deletes a VOD's chat
    with the VOD, so it can't always be downloaded again."""
    return any(os.path.isfile(os.path.join(pdir, n)) for n in ("chat.json", "screenchat.json"))


def _prune(pdir: str):
    """Remove a project folder once it holds neither a VOD nor any clips nor a chat log. 6.63.0: never the review of a
    video that's still on the PC: Delete clips and Delete VODs took it with them."""
    if not _has_vod(pdir) and not _clip_files(pdir) and not _has_chat(pdir) and not _local_video(pdir):
        shutil.rmtree(pdir, ignore_errors=True)
    else:
        import locations
        for tdir in dict.fromkeys([os.path.join(pdir, "tiktok"), locations.clips_dir(pdir), locations.download_dir(pdir)]):
            if tdir != pdir and os.path.isdir(tdir) and not os.listdir(tdir):
                try:
                    os.rmdir(tdir)
                except OSError:
                    pass


def _unsearch():
    """6.76.0: a project that was removed leaves the stream search."""
    import streamsearch
    streamsearch.sweep()


def _keep_history(pdir: str):
    """6.1.0 (audit item 5): the ledger reads a folder before anything in it is deleted, so its review outlives it. It
    waits for the ledger at most a little while; a ledger that's off or broken doesn't stop the delete."""
    import ledger
    ledger.catch_up(pdir, wait=True, timeout=30)


def delete_vods(workroot: str) -> dict:
    """Delete downloaded VODs (+ their analysis and thumbnails). Rendered clips and chat logs are kept."""
    files, count = [], 0
    for pdir in _project_dirs(workroot):
        _keep_history(pdir)
        v = _vod_files(pdir)
        count += 1 if _has_vod(pdir) else 0
        files += v
        if _local_video(pdir):
            continue
        if os.path.isfile(os.path.join(pdir, "analysis.npz")):
            files.append(os.path.join(pdir, "analysis.npz"))
        tdir = os.path.join(pdir, "thumbs")
        if os.path.isdir(tdir):
            files += [os.path.join(tdir, f) for f in os.listdir(tdir)]
    freed, failed = _remove(files)
    for pdir in _project_dirs(workroot):
        for sub in ("thumbs", "segments", "moments"):
            d = os.path.join(pdir, sub)
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
        _prune(pdir)
    _unsearch()
    return {"deleted": count, "freed": freed, "failed": failed}


VIDEO_EXT = (".mp4", ".mkv", ".ts", ".flv", ".webm", ".mov")


def _folder_files(folder: str) -> list:
    """Every file under a folder of Clip Radar's own (VODs › Recorded streams, VODs › Exported VODs)."""
    out = []
    if folder and os.path.isdir(folder):
        for root, _dirs, names in os.walk(folder):
            out += [os.path.join(root, n) for n in names]
    return out


def folder_use(folder: str) -> dict:
    """5.45.0: {"count": videos, "bytes": every file, "path"} for one of those folders."""
    files = _folder_files(folder)
    return {"count": sum(1 for f in files if f.lower().endswith(VIDEO_EXT)), "bytes": _size(files), "path": folder}


def delete_folder(folder: str, keep=()) -> dict:
    """5.45.0: delete what's in one of those folders (the videos and what goes with them: subtitles, notes), all but
    `keep` (files something is using), then the empty folders inside it. The folder itself stays."""
    keep = {os.path.normcase(os.path.realpath(k)) for k in keep if k}
    files = [f for f in _folder_files(folder) if os.path.normcase(os.path.realpath(f)) not in keep]
    count = sum(1 for f in files if f.lower().endswith(VIDEO_EXT))
    freed, failed = _remove(files)
    for root, _dirs, _names in sorted(os.walk(folder), key=lambda w: -len(w[0])) if os.path.isdir(folder) else []:
        if os.path.normcase(root) != os.path.normcase(folder) and not os.listdir(root):
            try:
                os.rmdir(root)
            except OSError:
                pass
    return {"deleted": count - sum(1 for f in failed if str(f).lower().endswith(VIDEO_EXT)), "freed": freed, "failed": failed}


def _with_video(path: str) -> list:
    """A video and what goes with it: the files beside it with its name (subtitles, notes), never another video."""
    stem = os.path.splitext(os.path.basename(path))[0]
    folder = os.path.dirname(path)
    return [path] + [os.path.join(folder, n) for n in os.listdir(folder)
                     if os.path.splitext(n)[0] == stem and not n.lower().endswith(VIDEO_EXT)]


def folder_videos(folder: str) -> list:
    """6.56.0: each video in one of those folders, the newest first: {"file": its path inside the folder, "bytes": with its
    subtitles, "open": the programs that have it open}."""
    import filelocks
    rows = []
    for path in _folder_files(folder):
        if path.lower().endswith(VIDEO_EXT):
            try:
                at = os.path.getmtime(path)
            except OSError:
                continue
            who = [w.rsplit(" (pid ", 1)[0] for w in filelocks.who_has(path) if not w.endswith(f"(pid {os.getpid()})")]
            rows.append((at, {"file": os.path.relpath(path, folder), "bytes": _size(_with_video(path)), "open": list(dict.fromkeys(who))}))
    return [r for _at, r in sorted(rows, key=lambda x: x[0], reverse=True)]


def video_in(folder: str, file: str) -> str:
    """The full path of one video folder_videos lists, or '': nothing outside the folder can be named."""
    return next((p for p in _folder_files(folder) if p.lower().endswith(VIDEO_EXT) and os.path.relpath(p, folder) == file), "")


def delete_video(path: str) -> dict:
    """6.56.0: delete one video and its subtitles. The video goes first: one that can't be deleted keeps them."""
    freed, failed = _remove([path])
    if not failed:
        more, failed = _remove(_with_video(path)[1:])
        freed += more
    return {"deleted": 0 if os.path.exists(path) else 1, "freed": freed, "failed": failed}


def delete_clips(workroot: str) -> dict:
    """Delete every rendered TikTok clip. Downloaded VODs are kept."""
    files = []
    for pdir in _project_dirs(workroot):
        _keep_history(pdir)
        files += _clip_files(pdir)
    count = len([f for f in files if f.lower().endswith(".mp4")])
    freed, failed = _remove(files)
    for pdir in _project_dirs(workroot):
        _prune(pdir)
    _unsearch()
    return {"deleted": count, "freed": freed, "failed": failed}


def hide_recent(workroot: str, source: str) -> int:
    """5.45.0: take a video off Home's Recent list (Remove on its row). Nothing is deleted: the project's notes say when
    it was taken off, and opening it again (which saves them, later) puts it back. Returns how many were taken off."""
    import persist
    n = 0
    if not source or not os.path.isdir(workroot):
        return 0
    import samestream
    metas = samestream.folders([workroot])
    of = samestream.origins(metas)
    # 6.52.0: the whole stream's, or its export would take the row's place
    gone = {samestream.norm(of[wd]) for wd, m in metas.items() if m.get("source") == source}
    for wd, m in metas.items():
        meta_p = os.path.join(wd, "meta.json")
        if samestream.norm(of[wd]) in gone:
            m["recent_hidden"] = time.time() + 1
            persist.write_json(meta_p, m, indent=1)
            n += 1
    return n


def recent_projects(workroot: str, limit: int = 8) -> list:
    from engine import project_video
    import samestream
    streams: dict = {}               # 6.52.0: one row for a stream, not another for its exported VOD
    metas = samestream.folders([workroot])
    of = samestream.origins(metas)
    for wd, m in metas.items():
        d = os.path.basename(wd)
        src = m.get("source", "")
        if float(m.get("recent_hidden") or 0) > float(m.get("updated") or 0):
            continue                    # 5.45.0: taken off Recent, until it's opened again (that saves it, newer)
        if not src or (m.get("local") and not os.path.exists(src)):
            continue
        if not m.get("local") and not project_video(os.path.join(workroot, d)):
            continue
        streams.setdefault(samestream.norm(of[wd]), []).append(
                   {"title": m.get("title", d), "source": src, "updated": m.get("updated", 0),
                    "duration": m.get("duration", 0), "review": m.get("review"),
                    # 6.21.0: Home › Your streams: how loud it was, and its picture (a video saved before has no signal)
                    "signal": m.get("signal") or None, "cover": m.get("cover") or "", "workdir": os.path.join(workroot, d)})
    out = [samestream.newest_reviewed(rows) for rows in streams.values()]
    out.sort(key=lambda x: -x["updated"])
    return out[:limit]


def cover_file(workdir: str, cover: str = "") -> str:
    """A video's picture for Home: the thumbnail its notes name, else any clip's thumbnail (videos from before 6.21.0,
    or whose named one was cleared). "" when it has none."""
    folder = os.path.join(workdir, "thumbs")
    if cover and cover == os.path.basename(cover) and os.path.isfile(os.path.join(folder, cover)):
        return os.path.join(folder, cover)
    try:
        return next((os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.startswith("t_") and n.endswith(".jpg")), "")
    except OSError:
        return ""
