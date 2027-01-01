"""
Related video (6.69.0): the long video of yours a Short links to in YouTube, set while it's uploaded (youtube_auto).

  options()      your uploaded long videos, newest first: [{"id", "title", "kind"}]
  match(it)      the one a clip is from: the segment with its moment in it, else a compilation it's in, else the full VOD
  chosen(it)     what the clip goes up with: what you picked in Exports, else the match; None for no link
  view(it)       GET /api/related, for Exports

A clip keeps your pick as it["related"]: a video's id, "" for None, and nothing at all while it's the match.

Only videos known to be on your own channel are ever offered: uploads of Segments, Compilations and Export VOD whose link was
read in YouTube Studio, or whose page said it's the channel such an upload is on. A pasted link alone proves nothing.
"""

from __future__ import annotations

import os
import sqlite3

import performance
import samestream

STUDIO = ("youtube_dialog", "studio", "studio_list")      # links read in your own YouTube Studio
NOT_OUT = ("working", "failed", "ready", "scheduled")     # an upload nobody can watch yet, unless its views were read
SHORT_MOST = 180                                          # seconds: longer than this YouTube doesn't make it a Short


def is_short(it: dict) -> bool:
    return (not it.get("result_kind") and it.get("platform", "tiktok") != "youtube" and (it.get("opts") or {}).get("aspect") != "16:9"
            and float(it.get("end") or 0) - float(it.get("start") or 0) <= SHORT_MOST)


def _uploaded() -> list:
    """[(video id, item)] of your long videos on your own channel that can be watched, newest first."""
    with performance._lock:
        posts = {k: dict(p) for k, p in performance._load()["posts"].items() if p.get("platform") == "youtube"}
    mine = {p["account"] for p in posts.values() if p.get("how") in STUDIO and p.get("account")}
    out = []
    for item in performance.external_items():
        ln = (item.get("posts") or {}).get("youtube") or {}
        post = posts.get(ln.get("key") or "")
        if ln.get("state") != "found" or not post or not post.get("video_id") or post.get("state") == "gone":
            continue
        # its page's channel decides once it was read; until then, where the link came from
        if not (post["account"] in mine if post.get("account") else ln.get("how") in STUDIO):
            continue
        if (item.get("yt") or {}).get("auto") in NOT_OUT and not post.get("snaps"):
            continue
        out.append((float(post.get("posted_at") or 0), post["video_id"], item))
    return [(vid, item) for _at, vid, item in sorted(out, key=lambda x: -x[0])]


def _title(item: dict) -> str:
    return str((item.get("yt_text") or {}).get("title") or item.get("title") or "")


def options() -> list:
    return [{"id": vid, "title": _title(item), "kind": item.get("result_kind") or ""} for vid, item in _uploaded()]


def _spots(it: dict) -> tuple:
    """(the clip's moment ids, [(project folder, start, end)]): where it is in its own video, and in the others of the same
    stream the ledger linked its moment to (clipped live, then found in the VOD, at another time)."""
    import ledger
    mids, spots = [], [(it.get("workdir") or "", float(it.get("start") or 0), float(it.get("end") or 0))]
    c = ledger._read_conn()
    if c is not None:
        try:
            mids = ledger._moments_of(c, str(it.get("learn_key") or ""), str(it.get("id") or ""))
            for m in mids[1:]:
                r = c.execute('SELECT s.workdir, m.start, m."end" FROM moments m JOIN streams s ON s.stream_id = m.stream_id '
                              "WHERE m.moment_id=?", (m,)).fetchone()
                if r and r[0] and r[1] is not None and r[2] is not None:
                    spots.append((r[0], float(r[1]), float(r[2])))
        except sqlite3.Error:
            pass                    # the clip's own video still says where it is
        finally:
            c.close()
    return mids, [s for s in spots if s[0]]


def _parts(item: dict) -> list:
    """The stretches of the stream an uploaded segment is. One uploaded before 6.69.0 has them with its edit's last export."""
    if item.get("parts"):
        return item["parts"]
    import segments
    key = samestream.norm(item.get("path") or "")
    return next((f.get("parts") or [] for e in segments._load() for f in (e.get("last_export") or {}).get("files") or []
                 if isinstance(f, dict) and samestream.norm(str(f.get("path") or "")) == key), [])


def _moments(item: dict) -> list:
    """The moments in an uploaded compilation. One uploaded before 6.69.0 has them in its note, while its file is there."""
    if item.get("moments"):
        return item["moments"]
    import compilation
    name = os.path.basename(item.get("path") or "")
    path = compilation.made_path(name)
    return (compilation._notes().get(name, {}).get("moments") or []) if path and compilation._post_id(path) == item.get("id") else []


def match(it: dict) -> str:
    """The id of the video this clip is from, "" when none is up."""
    import locations
    up = _uploaded()
    if not up or not is_short(it):
        return ""
    mids, spots = _spots(it)
    metas = samestream.folders(locations.project_roots())
    root = {samestream.norm(wd): samestream.norm(o) for wd, o in samestream.origins(metas).items()}
    stream = lambda wd: root.get(samestream.norm(wd), samestream.norm(wd))          # noqa: E731
    spots = [(stream(wd), a, b) for wd, a, b in spots]
    best, found = 0.0, ""
    for vid, item in up:
        if item.get("result_kind") == "segment" and item.get("workdir"):
            here = stream(item["workdir"])
            for wd, a, b in spots:
                # most of the clip, so one that only touches the end of a segment isn't said to be in it
                part = sum(max(0.0, min(b, y) - max(a, x)) for x, y in _parts(item)) / max(0.1, b - a) if wd == here else 0.0
                if part > 0.5 and part > best + 0.01:
                    best, found = part, vid
    if found:
        return found
    for vid, item in up:
        if item.get("result_kind") == "compilation" and set(mids) & set(_moments(item)):
            return vid
    streams = {s[0] for s in spots}
    return next((vid for vid, item in up if item.get("result_kind") == "vod" and item.get("workdir")
                 and stream(item["workdir"]) in streams), "")


def chosen(it: dict) -> dict | None:
    """{"id", "title", "kind"} to link this clip to, or None. A pick that isn't one of your videos any more is no link."""
    if not is_short(it):
        return None
    want = it["related"] if isinstance(it.get("related"), str) else match(it)
    return next((o for o in options() if o["id"] == want), None) if want else None


def pick(it: dict, video_id: str) -> None:
    """Your pick in Exports: a video's id, or "" for None. Raises ValueError for anything but one of your own videos."""
    if video_id and video_id not in {o["id"] for o in options()}:
        raise ValueError("Pick one of your own uploaded videos for Related video.")
    it["related"] = video_id


def keep(it: dict) -> None:
    """A clip being scheduled keeps the match it has now, as shown. Without one it's looked for again when it's posted."""
    if not isinstance(it.get("related"), str):
        found = match(it)
        if found:
            it["related"] = found


def view(it: dict) -> dict:
    now = chosen(it)
    return {"short": is_short(it), "match": match(it), "related": now["id"] if now else "", "options": options()}


# ---------------------------------------------------------------- a channel without the field is said once

def _file() -> str:
    import paths
    return os.path.join(str(paths.DATA_DIR), "youtube_related.json")


def note(state: str, title: str) -> str:
    """What Exports says after an upload ("" for nothing). state: "set", "missing" (YouTube Studio has no such field), "not
    listed" (it didn't offer that video) or "failed"."""
    import persist
    if state == "set":
        persist.write_json(_file(), {"missing": False})
        return ""
    if state == "missing":
        if (persist.read_json(_file(), {}) or {}).get("missing"):
            return ""
        persist.write_json(_file(), {"missing": True})
        return ("YouTube Studio didn't show Related video, so your Shorts go up without it. It needs advanced features: in YouTube "
                "Studio, open Settings › Channel › Feature eligibility. Clip Radar only says this once.")
    if state == "not listed":
        return (f"YouTube Studio didn't offer “{title}” as a Related video, so this Short has none. It has to be public or unlisted, "
                "on the channel this Short went to.")
    return f"Related video isn't set. To link “{title}”, open this Short in YouTube Studio › Content and pick it under Related video."
