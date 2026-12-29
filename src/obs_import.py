"""Opt-in, non-recursive OBS imports. Only metadata is polled until a recording settles."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import threading
import time
from contextlib import contextmanager

import engine
import persist

INTERVAL = 15
QUIET = 45
FORMATS = {".mkv", ".mp4", ".mov", ".flv", ".ts", ".m4v"}
REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT


def _long_name(folder):
    """The folder with any short 8.3 parts written out (C:\\Users\\RUNNER~1 to C:\\Users\\runneradmin), so the link check
    below compares like with like: resolve() always gives the long name, and a short one looked like a link (6.47.0)."""
    import ctypes
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetLongPathNameW(str(folder), buf, len(buf))
    return buf.value if 0 < n < len(buf) else str(folder)


def _folder(folder):
    import locations
    if os.name != "nt" or not os.path.isabs(folder) or folder.startswith(("\\\\", "//")):
        raise ValueError("Choose a local Windows recordings folder.")
    import ctypes
    given, path = Path(folder), Path(_long_name(folder))
    if (not path.name or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3
            or path.resolve(strict=True) != path or not path.is_dir()):
        raise ValueError("Choose a folder on a local fixed drive, outside links and network drives.")
    for key in ("projects", "downloads", "clips", "vods", "segments", "temp"):
        root = locations.folder(key)
        if root and path.is_relative_to(Path(root).resolve()):
            raise ValueError("Choose a recordings folder outside Clip Radar’s work and export folders.")
    # Checked in long form, but handed back as chosen, so recording paths match what Browse and
    # a manual open use for the same files (6.47.0).
    return given


def _check_video(path):
    # OBS can leave a plausible duration in a truncated container. Check that
    # the last seconds decode, limiting the read and CPU cost on a long stream.
    info = engine.probe(str(path))
    if not info["duration"] > 0 or not info["width"] or not info["height"]:
        raise RuntimeError("This recording has no playable video.")
    tail = engine.run([engine.ffmpeg(), "-nostdin", "-v", "error", "-xerror", "-sseof", "-2",
                       "-threads", "1", "-i", str(path), "-map", "0:v:0", "-an", "-t", "3",
                       "-progress", "pipe:1", "-f", "null", "-"], timeout=30)
    if tail.stderr.strip() or not any(line.startswith("frame=") and int(line[6:]) > 0
                                      for line in tail.stdout.splitlines()):
        raise RuntimeError("The end of this recording is incomplete or unreadable.")


def _version(st):
    return f"{st.st_dev}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}"


def _files(folder):
    files = {}
    with os.scandir(_folder(folder)) as entries:
        for entry in entries:
            path = Path(entry.path)
            if path.suffix.lower() not in FORMATS or path.name.startswith((".", "~")):
                continue
            try:
                st = path.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(st.st_mode) and not st.st_file_attributes & REPARSE and st.st_ino and st.st_nlink == 1:
                files[path] = _version(st)
    return files


@contextmanager
def _read_only(path, version):
    """OBS keeps a write handle even on pause. Deny write/delete through probe and analysis."""
    import _winapi
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT
    handle = _winapi.CreateFile(str(path), 0x80000000, 1, 0, 3, 0x00200000, 0)
    try:
        st = path.stat(follow_symlinks=False)
        if st.st_file_attributes & REPARSE or st.st_nlink != 1 or _version(st) != version:
            raise OSError("Recording changed")
        yield
    finally:
        _winapi.CloseHandle(handle)


class Watcher:
    def __init__(self, state_file):
        self.file = state_file
        self.lock = threading.Lock()
        self.waiting = {}
        self.active = None
        self.note = ""
        try:
            with open(state_file, encoding="utf-8") as f:
                state = json.load(f)
            self.folder = state["folder"]
            self.seen = state["seen"]
            if not isinstance(self.folder, str) or not isinstance(self.seen, dict) or "\x00" in self.folder:
                raise ValueError
            if self.folder and any(status in ("started", "stopped") for status in self.seen.values()):
                self.note = "An import stopped or was interrupted. Use Browse to retry."
        except FileNotFoundError:
            self.folder, self.seen = "", {}
        except (OSError, ValueError, KeyError, TypeError):
            self.folder, self.seen = "", {}
            self.note = "Can’t read OBS settings. Choose a folder to start again."

    def _save(self, folder, seen):
        # The app already holds the data directory's single-instance lock.
        persist.write_json(self.file, {"folder": folder, "seen": seen})
        self.folder, self.seen = folder, seen

    def configure(self, folder):
        # Existing recordings are opt-in through Browse. Never sweep a user's archive.
        files = _files(folder) if folder else {}
        with self.lock:
            if folder == self.folder:
                return
            seen = dict(self.seen)
            for version in files.values():
                seen.setdefault(version, "existing")
            self._save(folder, seen)
            self.waiting.clear()
            self.note = ""

    def view(self):
        with self.lock:
            return {"folder": self.folder, "note": self.note, "waiting": len(self.waiting),
                    "running": bool(self.active and self.active["status"] == "running")}

    def scan(self, server):
        with self.lock:
            folder = self.folder
            if not folder or server.SHUTTING_DOWN[0] or server.busy() or self.active:
                return
        files = _files(folder)
        now = time.monotonic()
        with self.lock:
            if folder != self.folder or self.active or server.busy() or server.SHUTTING_DOWN[0]:
                return
            if self.note.startswith("Folder unavailable"):
                self.note = ""
            # OBS can remux MKV to MP4 beside the original. Prefer the recording.
            self.waiting = {key: self.waiting.get(key, now) for path, key in files.items()
                            if key not in self.seen and not (path.suffix.lower() == ".mp4"
                                                            and path.with_suffix(".mkv") in files)}
            if not self.waiting or now - max(self.waiting.values()) < QUIET:
                return
            candidates = [(path, version) for path, version in files.items() if version in self.waiting]
            # Even a paused writer should keep the analyzer off the recording drive.
            for path, version in candidates:
                try:
                    with _read_only(path, version):
                        pass
                except OSError:
                    return
            path, version = candidates[0]
            # A manual open during the quiet period already submitted this recording.
            opened = any(pr.get("video") and Path(pr["video"]) == path and "analysis" in pr
                         for pr in list(server.projects.values()))
            seen = {**self.seen, version: "done" if opened else "started"}
            if path.suffix.lower() == ".mkv" and path.with_suffix(".mp4") in files:
                seen[files[path.with_suffix(".mp4")]] = "remux"
            self._save(folder, seen)
            self.waiting.pop(version)
            if opened:
                return
            job = server.new_job("analyze")
            job["body"] = {"source": str(path), "screen_chat": False, "emotes": False}
            job["obs_version"] = version
            self.active = job
            server.run_job(job, lambda: self.analyze(server, job))

    def analyze(self, server, job):
        body = job["body"]
        path = Path(body["source"])
        version = job["obs_version"]
        try:
            with _read_only(path, version):
                _check_video(path)
                result = server.do_analyze(job, body)
                server.save_project(result["pid"])
        except Exception:
            with self.lock:
                if self.folder == str(path.parent):
                    self.note = "Import stopped. Check Running now or use Browse to retry."
                self._save(self.folder, {**self.seen, version: "stopped"})
            raise
        else:
            with self.lock:
                self._save(self.folder, {**self.seen, version: "done"})
                if self.folder == str(path.parent):
                    self.note = "Recording ready in Your streams."
            return result
        finally:
            with self.lock:
                if self.active is job:
                    self.active = None

    def run(self, server):
        while not server.SHUTTING_DOWN[0]:
            try:
                self.scan(server)
            except (OSError, ValueError):
                with self.lock:
                    self.note = "Folder unavailable or settings couldn’t be saved. Retrying automatically."
            time.sleep(INTERVAL)


def start(server):
    threading.Thread(target=server.obs.run, args=(server,), daemon=True, name="obs-import").start()
