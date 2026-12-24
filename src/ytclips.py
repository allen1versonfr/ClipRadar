"""
YouTube for clips (5.1): the YouTube version of a moment (16:9, made when Moments' "YouTube too" is on), sent to
YouTube the way TikTok clips go to TikTok.

  - Open YouTube Studio (the pass-through, like Open TikTok Studio): the title and description copied, the video
    selected in File Explorer and YouTube's upload page opened in your browser.
  - Upload to YouTube (like Upload to TikTok): Clip Radar's own browser window puts the video in, types the title and
    description, sets who it's for, the tags and the visibility, and presses Publish only when "Publish for me" is on.
  - Settings › YouTube: those choices, ready-made and changeable, kept in youtube.json in the data folder. The title and
    description are templates filled in for each clip ({title}, {caption}, {streamer}, {source}, {hashtags}), and can be
    changed for one clip in Exports before it goes.
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Optional

import paths
import persist

UPLOAD_URL = os.environ.get("CLIPRADAR_YT_CLIP_URL", "https://www.youtube.com/upload")
VISIBILITY = ("public", "unlisted", "private")
DEFAULTS = {
    "visibility": "public",          # who can see it
    "kids": False,                   # made for kids? (YouTube asks every time; almost never yes for stream clips)
    "title": "{title}",
    "description": "{caption}\n\nFrom {streamer}'s stream: {source}",
    "tags": "",                      # comma-separated
    "publish": True,                 # press Publish for me (off: you check it in YouTube Studio and press it)
}
# 6.31.0: uploads go all the way by themselves, so Publish is pressed unless you turn that off. Settings saved before
# (no "v") had it off without anyone choosing so: it's turned on in them once.
VERSION = 2
TOKENS = ("title", "caption", "streamer", "source", "hashtags")
_lock = threading.Lock()


def _file() -> str:
    return os.path.join(str(paths.DATA_DIR), "youtube.json")


def load() -> dict:
    d = persist.read_json(_file(), {}) or {}
    if d and not d.get("v"):
        if d.get("publish") is True:            # it published as public, not made for kids, whatever was set: still so
            d.update(visibility="public", kids=False)
        d["publish"] = True
    return clean(dict(DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS}))


def clean(d: dict) -> dict:
    return {
        "visibility": d.get("visibility") if d.get("visibility") in VISIBILITY else DEFAULTS["visibility"],
        "kids": d.get("kids") is True,
        "title": str(d.get("title") if d.get("title") is not None else DEFAULTS["title"])[:200],
        "description": str(d.get("description") if d.get("description") is not None else DEFAULTS["description"])[:5000],
        "tags": ", ".join(x.strip() for x in str(d.get("tags") or "").split(",") if x.strip())[:500],
        "publish": d.get("publish") is True,
    }


def save(patch: dict) -> dict:
    with _lock:
        cur = load()
        cur.update({k: v for k, v in (patch or {}).items() if k in DEFAULTS})
        cur = clean(cur)
        os.makedirs(str(paths.DATA_DIR), exist_ok=True)
        persist.write_json(_file(), dict(cur, v=VERSION))
        return cur


def _caption_words(post: str) -> str:
    """The post caption without its hashtags: "Jason blitz the lobby\\n\\n#twitch #clips" -> "Jason blitz the lobby"."""
    return " ".join(w for w in post.split() if not re.fullmatch(r"#\w*[^\W\d]\w*", w))     # "#1" isn't a tag


def _yt_title(it: dict) -> str:
    """{title}: what the clip is called on YouTube. A TikTok clip goes up as a Short, and its title on the video is
    the short hook burned onto the picture (the cover's yellow "LOL"), so the Short is called by the caption you
    wrote for it, and by the title on the video only when the caption is just hashtags. The YouTube edit (16:9)
    has no title card: its title is the one you gave it."""
    title = (it.get("title") or "").strip()
    if it.get("platform") == "youtube":
        return title
    caption = _caption_words(it.get("post") or "")
    if re.fullmatch(r"From (?:the|.+['’]s) (?:stream|video)", caption, re.I):
        # A short source credit is a good description, but the actual moment belongs in the video title.
        return title or caption
    return caption or title


def _fill(template: str, it: dict) -> str:
    nf = it.get("name_fields") or {}
    post = (it.get("post") or "").strip()
    tags = " ".join(w for w in post.split() if w.startswith("#"))
    if template == DEFAULTS["description"] and re.fullmatch(r"From (?:the|.+['’]s) (?:stream|video)", _caption_words(post), re.I):
        source = it.get("link") or ""
        if source:
            streamer = str(nf.get("streamer") or "").strip()
            credit = f"From {streamer}'s stream: {source}" if streamer else source
            return "\n\n".join(x for x in (credit, tags) if x)
        return post
    values = {"title": _yt_title(it), "caption": post or (it.get("title") or "").strip(),
              "streamer": str(nf.get("streamer") or ""), "source": it.get("link") or "", "hashtags": tags}
    out = re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), template)
    # a token with nothing in it leaves no "From 's stream: " behind
    out = re.sub(r"From 's stream: ?\n?", "", out)
    out = re.sub(r"[ \t]+\n", "\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def texts(it: dict, cfg: Optional[dict] = None) -> dict:
    """The title and description a clip goes to YouTube with: what you typed for it in Exports, else Settings ›
    YouTube's templates filled in."""
    cfg = cfg or load()
    import youtube_auto
    yt = it.get("yt_text") or {}
    title = yt.get("title") if yt.get("title") else _fill(cfg["title"], it)
    desc = yt.get("description") if yt.get("description") is not None else _fill(cfg["description"], it)
    return {"title": youtube_auto.youtube_title(title or it.get("title") or "Clip"), "description": desc[:5000]}


def may_be_out(rec: dict) -> bool:
    """6.31.0: an upload that stopped once Post or Publish was pressed: it may have gone out, so nothing that uploads
    several clips by itself uploads that one again."""
    return (rec or {}).get("auto") in ("failed", "working") and (rec or {}).get("step") in ("post", "publish")


def pass_through(it: dict) -> dict:
    """Open YouTube Studio: the video shown in File Explorer and YouTube's upload page opened in your browser.
    The page copies the title and description to the clipboard. 'Posted' is never claimed."""
    import studio
    path = it.get("path", "")
    if not path or not os.path.isfile(path):
        raise RuntimeError("That clip's file isn't there any more. Render it again first.")
    shown = studio.reveal(path)
    studio.open_url(UPLOAD_URL)
    it["yt"] = {"at": time.time(), "url": UPLOAD_URL}
    import performance
    performance.track(it, "youtube", how="by_hand")         # 5.9.0: you post it there; paste its link for its views
    import thumbnail
    mine = thumbnail.for_upload(path) if it.get("result_kind") else ""
    return dict(texts(it), url=UPLOAD_URL, file=path, revealed=shown, thumbnail=os.path.basename(mine))


def upload_opts(cfg: dict) -> dict:
    """5.8.2: what Upload to YouTube chooses in YouTube Studio's dialog, from Settings › YouTube (cfg, as load() gives
    it): {"kids": bool, "tags": str, "visibility": "public" | "unlisted" | "private", "publish": bool}. 6.31.0: who can
    see it is what you chose with Press Post for me on too (it was always public then)."""
    return {k: cfg[k] for k in ("kids", "tags", "visibility", "publish")}


def start_upload(S, it: dict, publish: Optional[bool] = None, quiet: bool = False, how: str = "by_hand",
                 schedule_at: str = "") -> dict:
    """Upload to YouTube: Clip Radar's own browser window does it, as Settings › YouTube says. A step that fails leaves
    the rest to you, with the file shown in File Explorer. publish (5.11.0, a scheduled post): Publish pressed (True)
    for this upload only, whatever Settings › YouTube says (None: as it says). quiet: a failure opens nothing."""
    import studio_auto
    if not studio_auto.available():
        raise RuntimeError("Clip Radar needs Microsoft Edge or Google Chrome to upload for you.")
    job = S.new_job("youtube")
    cfg = prepare_upload(S, it, job, publish, how)

    def go():
        r = upload_now(S, job, it, cfg, quiet, schedule_at)
        if it.get("result_kind") and r.get("published"):
            # 6.37.0: a compilation takes a while to be sent after Publish: the job says so until YouTube has it
            import engine
            import youtube_auto
            try:
                r["sent"] = youtube_auto.wait_sent(UPLOAD_URL, S.job_step(job), S.job_check(job))
            except engine.Cancelled:
                r["sent"] = False               # it's published: Studio goes on sending it in its window
        return r
    S.run_job(job, go)
    return {"job": job["id"], "publish": cfg["publish"]}


def _save_item(S, it: dict):
    import performance
    if it.get("result_kind"):
        performance._save()
    else:
        S.save_queue_soon()


def prepare_upload(S, it: dict, job: dict, publish: Optional[bool] = None, how: str = "by_hand") -> dict:
    """Before an upload starts: the clip says it's uploading, and Results waits for its link. Returns the choices
    from Settings › YouTube it goes with."""
    cfg = load()
    if publish is not None:
        cfg = dict(cfg, publish=bool(publish))
    if how == "scheduled":
        cfg.update(visibility="public", kids=False, background=True)     # what you agreed to for scheduled posts, whatever is set here
    it["yt"] = {"at": time.time(), "url": UPLOAD_URL, "auto": "working", "job": job["id"]}
    import performance
    performance.track(it, "youtube", how=how)
    _save_item(S, it)
    return cfg


def upload_now(S, job: dict, it: dict, cfg: dict, quiet: bool = False, schedule_at: str = "") -> dict:
    """One upload in YouTube Studio, run in job (6.8.0: Segments' Upload all runs several in one job, one after
    another; 6.31.0: on one Studio page). quiet: a failure opens nothing and raises RuntimeError with why."""
    import engine
    import outcome
    import studio
    import studio_auto
    import youtube_auto
    import performance
    t = texts(it, cfg)
    opts = upload_opts(cfg)
    if schedule_at:
        opts["schedule_at"] = schedule_at
    if it.get("result_kind"):
        import thumbnail
        opts["thumbnail"] = thumbnail.for_upload(it.get("path", ""))    # 6.40.0: a segment's or a compilation's own
    try:
        import posting
        with studio_auto.in_background(bool(cfg.get("background"))):
            r = youtube_auto.upload_youtube(it.get("path", ""), t["title"], t["description"], UPLOAD_URL,
                                            posting.kept_step(S, job, it, "yt", {"Setting YouTube's schedule": "schedule box",
                                                                                 "Publishing": "publish", "Pressing Schedule": "publish"}),
                                            S.job_check(job), opts=opts)
    except studio_auto.ScheduleRefused as e:
        # 5.13.0: YouTube's own schedule wasn't set (nothing final pressed): the caller falls back to publishing it itself
        outcome.log("upload", "failed", site="youtube", step="schedule box", scheduled="native")
        it["yt"].update(auto="failed", step="schedule box", error=e.why)
        _save_item(S, it)
        raise
    except studio_auto.StudioError as e:
        outcome.log("upload", "failed", site="youtube", step=e.step, **({"scheduled": "yes"} if quiet else {}))
        if quiet:
            it["yt"].update(auto="failed", step=e.step, error=str(e))
            _save_item(S, it)
            raise RuntimeError(str(e)) from None
        studio.reveal(it.get("path", ""))
        where = "the YouTube window"
        if e.step == "browser":
            studio.open_url(UPLOAD_URL)
            where = "YouTube Studio, opening in your browser now"
        it["yt"].update(auto="failed", step=e.step, error=str(e))
        _save_item(S, it)
        raise RuntimeError(f"{e} The video is selected in File Explorer, so you can finish in {where}.") from None
    except engine.Cancelled:
        outcome.log("upload", "cancelled", site="youtube")
        it["yt"].update(auto="failed", step="stopped", error="The upload was stopped before it finished.")
        _save_item(S, it)
        raise
    except Exception as e:
        outcome.log("upload", "failed", site="youtube", step="error")
        it["yt"].update(auto="failed", step="browser", error=str(e)[:300] or type(e).__name__)
        _save_item(S, it)
        raise
    outcome.log("upload", "ok", site="youtube", posted=bool(r.get("published")), **({"scheduled": "yes"} if quiet else {}))
    it["yt"].update(auto="scheduled" if r.get("scheduled") else "published" if r.get("published") else "ready", left=r.get("left", ""), took=r.get("took", 0), thumbnail=r.get("thumbnail") or "",
                    **({"for": r.get("at", "")} if r.get("scheduled") else {}))
    if r.get("url"):
        performance.track(it, "youtube", r["url"], "youtube_dialog")    # 5.9.0: read from YouTube's dialog
    _save_item(S, it)
    return r
