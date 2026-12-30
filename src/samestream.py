"""
One stream, several videos: the VOD or recording, and its Export VOD ("<title> (full VOD).mp4", the songs taken out).
Every export is a project folder of its own, so it used to be a stream of its own too: listed twice, its moments found
again, nothing you'd kept, skipped or flagged there (6.52.0). Exports run start to end, so a time in one is the same
time in the other.

  origins(metas)               which project folder each one is an export of
  twins(roots, workdir, ...)   the other project folders of the same stream
  take_review(...)             the newest review among them, brought into the one being opened

An export says what it was made from (cleaned_from in its meta.json, vodexport.carry); one made before 6.52.0 is
recognised by its name and length.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import persist

FULL_VOD = re.compile(r"(.+) \(full VOD\)(?: \(\d+\))?")      # vodexport.output_name
SAME_LENGTH = 2.0        # seconds two videos of one stream may differ by


def alnum(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


def _length(meta: dict) -> float:
    try:
        return float(meta.get("duration") or 0)
    except (TypeError, ValueError):
        return 0.0


def folders(roots) -> dict:
    """{project folder: its meta.json} in these places, live sessions left out."""
    out = {}
    for root in roots:
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for d in names:
            m = persist.read_json(os.path.join(root, d, "meta.json"))
            if isinstance(m, dict) and not m.get("live"):
                out[os.path.join(root, d)] = m
    return out


def origins(metas: dict) -> dict:
    """{project folder: the folder of the video it was made from, or itself}."""
    by_path = {norm(wd): wd for wd in metas}
    by_name = {os.path.basename(wd).lower(): wd for wd in metas}
    by_title: dict = {}
    for wd, m in metas.items():
        stem = Path(str(m.get("source") or "")).stem if m.get("local") else ""
        if not m.get("cleaned_from") and not FULL_VOD.fullmatch(stem):
            for key in {alnum(str(m.get("title") or "")), alnum(stem)} - {""}:
                by_title.setdefault(key, []).append(wd)

    def made_from(wd: str) -> str:
        m = metas.get(wd) or {}
        was = str(m.get("cleaned_from") or "")
        if was:         # by its name too: the Projects folder may have moved since
            return by_path.get(norm(was)) or by_name.get(re.split(r"[\\/]", was.rstrip("\\/"))[-1].lower()) or was
        full = FULL_VOD.fullmatch(Path(str(m.get("source") or "")).stem) if m.get("local") else None
        near = [(abs(_length(metas[c]) - _length(m)), c) for c in by_title.get(alnum(full.group(1)), []) if _length(metas[c])] \
            if full and _length(m) else []
        best = min(near, default=(SAME_LENGTH + 1, ""))
        return best[1] if best[0] <= SAME_LENGTH else ""

    out = {}
    for wd in metas:
        at = wd
        for _ in range(4):          # an export of an export
            up = made_from(at)
            if not up or norm(up) == norm(at):
                break
            at = up
        out[wd] = at
    return out


def twins(roots, workdir: str, video: str, duration: float) -> tuple:
    """(the folder this stream's own video has, [the stream's other project folders])."""
    metas = folders(roots)
    me = next((wd for wd in metas if norm(wd) == norm(workdir)), workdir)
    metas[me] = dict(metas.get(me) or {}, duration=duration or _length(metas.get(me) or {}))
    from_ = origins(metas)
    root = from_[me]
    return root, [wd for wd, o in from_.items() if wd != me and norm(o) == norm(root)]


def _reviewed(workdir: str) -> tuple:
    """(whether you did anything in this folder's review, when it was last saved), to compare: a video that was only opened
    never takes the place of one you worked on, however new it is. (False, 0) without a review."""
    path = os.path.join(workdir, "project.json")
    try:
        at = os.path.getmtime(path)
    except OSError:
        return False, 0.0
    data = persist.read_json(path)
    clips = data.get("clips") if isinstance(data, dict) else None
    return any(isinstance(c, dict) and (c.get("state") not in (None, "", "todo") or c.get("userTitle") or c.get("wordsEdited"))
               for c in clips or []), at


def take_review(workdir: str, others: list, video_sig: str) -> str:
    """Bring the stream's newest review (project.json and its thumbnails) into workdir. Returns the folder it came from,
    or '' when this one's is the newest. The one it replaces is kept as project.old.json."""
    for wd in sorted(others, key=_reviewed, reverse=True):
        if _reviewed(wd) <= _reviewed(workdir):
            return ""
        data = persist.read_json(os.path.join(wd, "project.json"))
        if not isinstance(data, dict) or data.get("v") != persist.PROJECT_V or not isinstance(data.get("clips"), list):
            continue
        os.makedirs(os.path.join(workdir, "thumbs"), exist_ok=True)
        mine = os.path.join(workdir, "project.json")
        if os.path.exists(mine):
            os.replace(mine, os.path.join(workdir, "project.old.json"))
        persist.write_json(mine, dict(data, video=video_sig))
        try:
            for f in os.scandir(os.path.join(wd, "thumbs")):
                to = os.path.join(workdir, "thumbs", f.name)
                if f.is_file() and not os.path.exists(to):
                    shutil.copy2(f.path, to)
        except OSError:
            pass                    # made again when the clip is shown
        return wd
    return ""


def newest_reviewed(rows: list) -> dict:
    """Of one stream's rows on Home (storage.recent_projects), the one to show: the video whose review is the newest."""
    if len(rows) == 1:
        return rows[0]
    best = max(rows, key=lambda r: (_reviewed(r["workdir"]), r["updated"]))
    return dict(best, updated=max(r["updated"] for r in rows))
