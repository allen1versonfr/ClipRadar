"""
Settings backup (5.46.0): every setting in one file, to keep or to move to another PC, and back again.

  make(prefs, learned) -> path      writes "Clip Radar settings <date>.json" to your Downloads folder
  restore(path) -> dict             puts them back; what was there first is kept in the backups folder

What goes in: the settings files in the data folder, and the screens' own choices (prefs, kept by the window). With
learned, what Clip Radar learned from you too (which clips you keep, your segments, your titles). Never in it: sign-ins
and keys (Twitch, the phone link), this PC's own things (its folders, how fast it renders), and your clips, queue and
posts, which are data, not settings.
"""

from __future__ import annotations

import json
import os
import time

import paths
import persist

KIND = "clipradar-settings"
SETTINGS = ("export.json", "cleanup.json", "hashtags.json", "hotkey.json", "safety.json",
            "titles.json", "youtube.json", "studio.json", "update.json", "gpu.json", "targets.json")
# 6.64.0: not autoexport.json, the list of streams waiting to be exported: restoring settings put an old list over tonight's
LEARNED = ("learning.json", "seglearn.json", "titlelearn.json", "camlearn.json")
DROP = {"targets.json": ("alerted",)}          # which streams you were already told about: not a setting


def _data(name: str) -> str:
    return os.path.join(str(paths.DATA_DIR), name)


def _read(name: str):
    try:
        with open(_data(name), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(d, dict):
        for k in DROP.get(name, ()):
            d.pop(k, None)
    return d


def bundle(prefs: dict = None, learned: bool = False) -> dict:
    from version import VERSION
    files = {n: d for n in SETTINGS + (LEARNED if learned else ()) if (d := _read(n)) is not None}
    return {"kind": KIND, "version": VERSION, "made": time.time(), "learned": bool(learned), "files": files,
            "prefs": {str(k): v for k, v in (prefs or {}).items() if str(k).startswith("vc_")}}


def _downloads() -> str:
    d = os.path.join(os.path.expanduser("~"), "Downloads")
    return d if os.path.isdir(d) else str(paths.DATA_DIR)


def make(prefs: dict = None, learned: bool = False, folder: str = "") -> str:
    import engine
    folder = folder or _downloads()
    base = os.path.join(folder, f"Clip Radar settings {engine.date_text()}")
    path, n = base + ".json", 2
    while os.path.exists(path):
        path, n = f"{base} ({n}).json", n + 1
    persist.write_json(path, bundle(prefs, learned), indent=1)
    return path


def read(path: str) -> dict:
    """The backup in a file, checked. ValueError, in words, when it isn't one."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except OSError:
        raise ValueError("That file couldn't be opened.")
    except ValueError:
        raise ValueError("That isn't a Clip Radar settings file.")
    if not isinstance(d, dict) or d.get("kind") != KIND or not isinstance(d.get("files"), dict):
        raise ValueError("That isn't a Clip Radar settings file.")
    return d


def restore(path: str) -> dict:
    """Put a backup's settings back. The settings there now are saved first, next to the data folder's backups, so
    a wrong file can be undone by restoring that one. Returns {"files", "prefs", "undo", "from"}."""
    d = read(path)
    undo_dir = _data("backups")
    os.makedirs(undo_dir, exist_ok=True)
    undo = make(learned=bool(d.get("learned")), folder=undo_dir)
    done = []
    for name, content in d["files"].items():
        if name not in SETTINGS + LEARNED or content is None:
            continue                               # only what a backup holds; never a path of the file's choosing
        if name in DROP and isinstance(content, dict):
            cur = _read_raw(name)
            for k in DROP[name]:
                if k in cur:
                    content[k] = cur[k]
        persist.write_json(_data(name), content, indent=1)
        done.append(name)
    prefs = {k: v for k, v in (d.get("prefs") or {}).items() if str(k).startswith("vc_")}
    return {"files": done, "prefs": prefs, "undo": undo, "from": d.get("version", "")}


def _read_raw(name: str) -> dict:
    try:
        with open(_data(name), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}
