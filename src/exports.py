"""
Export settings (3.7): platform presets, file names, caption and performance preferences, and
how fast this PC renders (for honest time estimates).

Presets follow each platform's published upload guidance; the platforms change these, so
they're starting points you can adjust under Advanced, not guarantees.
"""

from __future__ import annotations

import os
import re
import threading
from datetime import datetime
from typing import Optional

import paths
import persist
import watermarks

PRESETS = {
    "tiktok": {"label": "TikTok", "aspect": "9:16", "scale": 1.0, "fps": 0, "vcodec": "h264", "crf": 20, "vbitrate": 0,
               "acodec": "aac", "abitrate": 192, "container": "mp4", "loudness": -14.0, "max_len": 600,
               "note": "1080 × 1920, up to 10 minutes."},
    "shorts": {"label": "YouTube Shorts", "aspect": "9:16", "scale": 1.0, "fps": 0, "vcodec": "h264", "crf": 18, "vbitrate": 12000,
               "acodec": "aac", "abitrate": 192, "container": "mp4", "loudness": -14.0, "max_len": 180,
               "note": "1080 × 1920 at about 12 Mbps, up to 3 minutes."},
    "reels": {"label": "Instagram Reels", "aspect": "9:16", "scale": 1.0, "fps": 0, "vcodec": "h264", "crf": 20, "vbitrate": 0,
              "acodec": "aac", "abitrate": 128, "container": "mp4", "loudness": -14.0, "max_len": 180,
              "note": "1080 × 1920, up to 3 minutes."},
    # 5.1: the YouTube edit of a moment (Moments › YouTube too), in standard YouTube shape
    "youtube": {"label": "YouTube", "aspect": "16:9", "scale": 1.0, "fps": 0, "vcodec": "h264", "crf": 18, "vbitrate": 12000,
                "acodec": "aac", "abitrate": 192, "container": "mp4", "loudness": -14.0,
                "note": "1920 × 1080, a standard YouTube video."},
    "x": {"label": "X", "aspect": "9:16", "scale": 0.6667, "fps": 0, "vcodec": "h264", "crf": 21, "vbitrate": 0,
          "acodec": "aac", "abitrate": 128, "container": "mp4", "loudness": -14.0, "max_len": 140,
          "note": "720 × 1280 (X's portrait size), up to 2:20 for most accounts."},
}
ADVANCED = {   # what Advanced can change, and the values allowed
    "scale": (1.0, 0.6667, 0.5), "fps": (0, 24, 25, 30, 50, 60), "vcodec": ("h264", "hevc", "vp9"),
    "acodec": ("aac", "opus"), "abitrate": (96, 128, 160, 192, 256, 320), "container": ("mp4", "mov", "webm"),
    "loudness": (0.0, -14.0, -16.0, -18.0, -23.0),
}
SUBTITLES = ("burn", "burn_srt", "srt")
# Export quality (Settings › Export format): how hard the encoder works, and the frame rate.
# Balanced and High keep the stream's own rate (up to 60) and never invent frames. Measured on a
# 4-core CPU, 30 s at 1080x1920 (scripts/bench_pipeline.py --presets): Fast 10.9 s / 8.7 MB,
# Balanced 15.6 s / 12.3 MB, High 24.2 s / 15.2 MB; SSIM against High 0.9965 (Fast), 0.9978 (Balanced).
# A separate "High frame rate" choice (4.5) made the same file as Balanced, so it was folded into it.
QUALITY = {
    "fast": {"label": "Fast export", "speed": "fast", "fps": 30,
             "note": "About a third quicker than Balanced and smaller files, at up to 30 FPS (a 60 FPS stream is "
                     "halved). Fine for previews and drafts."},
    "balanced": {"label": "Balanced", "speed": "balanced", "fps": 0,
                 "note": "Recommended. Keeps the stream's own frame rate, so 50 or 60 FPS streams stay smooth. "
                         "A 30 FPS stream stays 30: doubling frames would only repeat them, not add motion."},
    "high": {"label": "High quality", "speed": "high", "fps": 0,
             "note": "Sharper detail in fast motion and dark scenes, at the stream's own frame rate; renders take "
                     "about 1.5 times as long as Balanced and files are about 25% bigger."},
}
OLD_QUALITY = {"smooth": "balanced"}       # "High frame rate" (4.5-4.7) made the same file as Balanced
TOKENS = ("title", "streamer", "platform", "source", "number", "date", "hashtags", "project", "preset")
DEFAULT_TEMPLATE = "{title}"
MAX_NAME = 120

_lock = threading.Lock()
_save_lock = threading.Lock()          # one save at a time, from reading to writing (4.39.1)
_FILE = lambda: os.path.join(str(paths.DATA_DIR), "export.json")  # noqa: E731
_PERF = lambda: os.path.join(str(paths.DATA_DIR), "perf.json")  # noqa: E731

DEFAULTS = {
    "preset": "tiktok", "custom": {}, "template": DEFAULT_TEMPLATE, "subtitles": "burn", "quality": "balanced",
    "denoise": False, "voice": False,
    # captions: words to swap in captions, and words Whisper should expect
    "replace": [], "vocab": [],
    # performance
    # downloads at once: 0 = no limit. downloads_v 2: saved since that became the default (before, every
    # copy saved 1 whether you chose it or not, so a saved 1 without it is the old default)
    "renders": 1, "downloads": 0, "downloads_v": 2, "priority": "responsive", "lives": 2,
    "game_titles": False,          # 6.20.0: titles made while a game is in front, not after it
    # saved caption styles (Text tab) and framings (Layout tab)
    "cap_presets": [], "frame_presets": [],
    # a short sound when you queue a clip and when a render is ready
    "sounds": True,
    # 5.46.0: a desktop notification when an export ends: off | failed | long (Export VOD and Segments, and any failure)
    # | all (every clip too)
    "export_alerts": "long",
    # watermark on exports (the source is never changed): layers, and saved sets of layers (watermarks.py)
    "watermark": {"on": False, "marks": []}, "wm_presets": [],
    # 5.19.0: the watermark on YouTube videos (YouTube edits, Export VOD, Segments): the clips' one, its own, or none;
    # long: on Export VOD and Segments too (their picture is then made again instead of copied)
    "yt_watermark": {"mode": "same", "marks": [], "long": False},
    # 6.35.0: a wide copy of every clip that renders, for horizontal compilations (widebackup.py)
    "wide_backup": {"on": True, "size": 1080, "quality": "balanced"},
}
WIDE_SIZES, WIDE_QUALITY = (720, 1080), ("small", "balanced", "high")

YT_WM_MODES = ("same", "own", "none")
EXPORT_ALERTS = ("off", "failed", "long", "all")


def _yt_wm(d) -> dict:
    d = d if isinstance(d, dict) else {}
    return {"mode": d.get("mode") if d.get("mode") in YT_WM_MODES else "same",
            "marks": watermarks.clean_marks(d.get("marks")) if isinstance(d.get("marks"), list) else [],
            "long": d.get("long") is True}


def youtube_watermark(clip_wm: dict, prefs: Optional[dict] = None) -> dict:
    """The watermark a YouTube video gets (5.19.0, Settings › Watermark › On YouTube videos): clip_wm (the one a clip
    gets) with "same", the YouTube layers with "own", nothing with "none"."""
    y = (prefs or load())["yt_watermark"]
    if y["mode"] == "none":
        return {"on": False, "marks": []}
    if y["mode"] == "own":
        return {"on": bool(y["marks"]), "marks": y["marks"]}
    return clip_wm or {"on": False, "marks": []}


def long_watermark(prefs: Optional[dict] = None) -> list:
    """The watermark layers on Export VOD and Segments exports: none unless On Export VOD and Segments is on."""
    p = prefs or load()
    if not p["yt_watermark"]["long"]:
        return []
    w = youtube_watermark(p["watermark"], p)
    return list(w["marks"]) if w["on"] else []


def _wide(d) -> dict:
    d = d if isinstance(d, dict) else {}
    return {"on": d.get("on") is not False, "size": d.get("size") if d.get("size") in WIDE_SIZES else 1080,
            "quality": d.get("quality") if d.get("quality") in WIDE_QUALITY else "balanced"}


def _wm(d) -> dict:
    return watermarks.clean(d)


CAP_KEYS = ("captions", "caption_pos", "caption_color", "caption_size", "words_per_line", "uppercase", "caption_style",
            "caption_font", "caption_anim", "caption_motion", "caption_speed", "caption_emph", "caption_filler",
            "caption_punct", "caption_spacing", "caption_offset", "cap_x", "cap_y", "cap_outline", "cap_shadow", "title_style", "title_font",
            "title_size", "title_x", "title_y", "title_fit", "caption_fit")
FRAME_KEYS = ("layout", "cam", "cam_height", "game_zoom", "game_x", "track", "cam_track", "track_target", "focus_y", "aspect", "punch")


def _frame_val(k, v):
    if k == "cam":
        if isinstance(v, (list, tuple)) and len(v) == 4:
            try:
                return [round(min(max(float(x), 0.0), 1.0), 4) for x in v]
            except (TypeError, ValueError):
                return None
        return None
    return v if isinstance(v, (int, float, str, bool)) else None


def load() -> dict:
    with _lock:
        d = persist.read_json(_FILE(), {}) or {}
    if d.get("downloads_v") != 2:
        d.pop("downloads", None)
    out = dict(DEFAULTS)
    out.update({k: v for k, v in d.items() if k in DEFAULTS})
    return clean(out)


def clean(d: dict) -> dict:
    out = dict(DEFAULTS)
    out["preset"] = d.get("preset") if d.get("preset") in PRESETS else "tiktok"
    cust = {}
    for k, allowed in ADVANCED.items():
        v = (d.get("custom") or {}).get(k)
        if v is None:
            continue
        try:
            v = type(allowed[0])(v)
        except (TypeError, ValueError):
            continue
        if v in allowed:
            cust[k] = v
    for k in ("crf", "vbitrate"):
        v = (d.get("custom") or {}).get(k)
        if v is not None:
            try:
                cust[k] = int(min(max(int(v), 14 if k == "crf" else 0), 34 if k == "crf" else 60000))
            except (TypeError, ValueError):
                pass
    out["custom"] = cust
    t = str(d.get("template") or DEFAULT_TEMPLATE).strip()[:200]
    out["template"] = t if "{" in t else DEFAULT_TEMPLATE
    out["subtitles"] = d.get("subtitles") if d.get("subtitles") in SUBTITLES else "burn"
    q = OLD_QUALITY.get(d.get("quality"), d.get("quality"))
    out["quality"] = q if q in QUALITY else "balanced"
    out["denoise"], out["voice"] = bool(d.get("denoise")), bool(d.get("voice"))
    out["export_alerts"] = d.get("export_alerts") if d.get("export_alerts") in EXPORT_ALERTS else "long"
    rep = []
    for pair in (d.get("replace") or [])[:200]:
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and str(pair[0]).strip():
            rep.append([str(pair[0]).strip()[:40], str(pair[1]).strip()[:40]])
    out["replace"] = rep
    out["vocab"] = [str(w).strip()[:40] for w in (d.get("vocab") or []) if str(w).strip()][:200]
    out["renders"] = int(min(max(int(d.get("renders") or 1), 1), 5))
    dl = d.get("downloads")
    out["downloads"] = int(min(max(int(dl if dl is not None else 0), 0), 5))
    out["lives"] = int(min(max(int(d.get("lives") or 2), 1), 5))
    out["priority"] = d.get("priority") if d.get("priority") in ("responsive", "fast", "gaming") else "responsive"
    out["game_titles"] = d.get("game_titles") is True
    presets = []
    for cp in (d.get("cap_presets") or [])[:30]:
        if isinstance(cp, dict) and str(cp.get("name") or "").strip() and isinstance(cp.get("opts"), dict):
            presets.append({"name": str(cp["name"]).strip()[:40],
                            "opts": {k: v for k, v in cp["opts"].items() if k in CAP_KEYS and isinstance(v, (int, float, str, bool))}})
    out["cap_presets"] = presets
    frames = []
    for fp in (d.get("frame_presets") or [])[:30]:
        if isinstance(fp, dict) and str(fp.get("name") or "").strip() and isinstance(fp.get("opts"), dict):
            o = {k: _frame_val(k, v) for k, v in fp["opts"].items() if k in FRAME_KEYS}
            frames.append({"name": str(fp["name"]).strip()[:40], "opts": {k: v for k, v in o.items() if v is not None}})
    out["frame_presets"] = frames
    out["sounds"] = bool(d.get("sounds", True))
    out["watermark"] = _wm(d.get("watermark"))
    out["yt_watermark"] = _yt_wm(d.get("yt_watermark"))
    out["wide_backup"] = _wide(d.get("wide_backup"))
    out["wm_presets"] = watermarks.clean_presets(d.get("wm_presets"))
    return out


def save(patch: dict) -> dict:
    # two saves at once each read the settings before the other wrote, and the last one undid the first
    # (CI: leaving Replace then Words to recognise kept only the replacements)
    with _save_lock:
        cur = load()
        cur.update({k: v for k, v in (patch or {}).items() if k in DEFAULTS})
        if "preset" in (patch or {}) and "custom" not in patch:
            cur["custom"] = {}                     # a new preset starts from its own settings
        cur = clean(cur)
        with _lock:
            try:
                persist.write_json(_FILE(), cur)
            except OSError:
                pass
        return cur


def settings(prefs: Optional[dict] = None) -> dict:
    """The export settings in effect: the preset with any Advanced changes on top."""
    p = prefs or load()
    s = dict(PRESETS[p["preset"]])
    q = QUALITY[p.get("quality", "balanced")]
    s.update(fps=q["fps"], speed=q["speed"], quality=p.get("quality", "balanced"))
    s.update(p.get("custom") or {})                # a frame rate picked under Advanced wins
    if s.get("container") == "webm":
        s["vcodec"], s["acodec"] = "vp9", "opus"
    elif s.get("acodec") == "opus":
        s["acodec"] = "aac"                    # mp4/mov: AAC
    if s.get("vcodec") == "vp9" and s.get("container") != "webm":
        s["container"] = "webm"
        s["acodec"] = "opus"
    s.update(preset=p["preset"], subtitles=p["subtitles"], denoise=p["denoise"], voice=p["voice"], template=p["template"],
             watermark=p.get("watermark") or {"on": False, "marks": []})
    return s


def describe(s: dict) -> str:
    import render
    w, h = render.SHAPES.get(s.get("aspect", "9:16"), (1080, 1920))
    k = float(s.get("scale", 1.0))
    if k < 0.999:
        w, h = render._even(w * k), render._even(h * k)
    dq = render.SPEEDS.get(s.get("speed", "balanced"), render.SPEEDS["balanced"])[1]
    q = f"{s['vbitrate'] / 1000:g} Mbps" if s.get("vbitrate") else "quality " + str(s.get("crf", 20) + dq)
    loud = f"{s['loudness']:g} LUFS" if s.get("loudness") else "volume as is"
    fps = f"{s['fps']} fps max" if s.get("fps") else "the stream's frame rate"
    ql = QUALITY.get(s.get("quality", "balanced"), QUALITY["balanced"])["label"]
    return f"{PRESETS[s['preset']]['label']}{' (changed)' if s.get('custom_changed') else ''} · {w}×{h} · {fps} · {ql} · " \
           f"{s.get('vcodec', 'h264').upper()} {q} · {s.get('container', 'mp4').upper()} · {loud}"


# ---------------------------------------------------------------- file names

def safe(text: str, limit: int = MAX_NAME) -> str:
    # Recorded VOD titles contain normal slashes. Keep their date readable in exported file names.
    # 6.6.6: a two-digit year too ("12/14/25" was saved as "121425")
    text = re.sub(r"(?<![0-9])[0-9]{1,2}/[0-9]{1,2}/(?:[0-9]{4}|[0-9]{2})(?![0-9])",
                  lambda m: m[0].replace("/", "\u2215"), str(text or ""))
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(text or ""))
    text = re.sub(r"\s+", " ", text).strip().rstrip(". ")
    if text.upper() in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(?i)(com|lpt)\d", text):
        text = "_" + text                     # names Windows reserves
    return text[:limit].rstrip(". ")


def file_name(template: str, fields: dict) -> str:
    """Fill a naming template like '{streamer} - {title}'. Unknown or empty fields drop out cleanly."""
    def sub(m):
        field = m.group(1)
        v = fields.get(field, "")
        if field == "date" and v:
            # Older queued exports can carry an ISO date or the old two-digit year.
            raw = str(v).replace("\u2215", "/")
            for pattern in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y"):
                try:
                    return datetime.strptime(raw, pattern).strftime("%m\u2215%d\u2215%Y")
                except ValueError:
                    continue
        return str(v) if v not in (None, "") else ""
    name = re.sub(r"\{(\w+)\}", sub, template or DEFAULT_TEMPLATE)
    name = re.sub(r"(\s*[-_·|]\s*){2,}", " - ", name)        # separators left next to an empty field
    name = re.sub(r"^\s*[-_·|]\s*|\s*[-_·|]\s*$", "", name)
    name = safe(name)
    return name or "clip"


def fields_for(clip: dict, project: dict, preset: str, number: Optional[int] = None) -> dict:
    import engine
    tags = " ".join(t.lstrip("#") for t in (clip.get("hashtags") or [])[:3])
    src = project.get("source", "")
    platform = "Twitch" if "twitch.tv" in src else "YouTube" if "youtu" in src else "X" if re.search(r"(x|twitter)\.com", src) else "Local"
    return {
        "title": clip.get("title") or "clip",
        "streamer": project.get("streamer_display") or project.get("streamer") or "",
        "platform": platform,
        "source": project.get("title", ""),
        "number": f"{int(number):02d}" if number else "",
        "date": engine.date_text(),               # 10∕11∕2026: a slash that's allowed in a file name (engine.NAME_SLASH)
        "hashtags": tags,
        "project": project.get("title", ""),
        "preset": PRESETS.get(preset, {}).get("label", ""),
    }


# ---------------------------------------------------------------- render speed (for time estimates)

def speed_key(encoder: str, s: dict) -> str:
    return f"{encoder}|{s.get('vcodec', 'h264')}|{s.get('fps', 0)}|{float(s.get('scale', 1.0)):.2f}|{s.get('speed', 'balanced')}"


def speed(key: str) -> Optional[float]:
    """Seconds of clip rendered per second, seen on this PC before (None until there's a render)."""
    d = persist.read_json(_PERF(), {}) or {}
    v = d.get(key) or d.get(key.split("|")[0])
    return float(v) if v else None


def record_speed(key: str, factor: float):
    if not (0.01 < factor < 100):
        return
    with _lock:
        d = persist.read_json(_PERF(), {}) or {}
        for k in (key, key.split("|")[0]):
            old = d.get(k)
            d[k] = round(factor if not old else 0.6 * float(old) + 0.4 * factor, 3)
        try:
            persist.write_json(_PERF(), d)
        except OSError:
            pass


def all_speeds() -> dict:
    return persist.read_json(_PERF(), {}) or {}


# ---------------------------------------------------------------- captions

def replace_words(words: list, pairs: list) -> list:
    """Swap words in captions (Settings › Captions › Replace words), keeping their timing."""
    if not pairs or not words:
        return words
    table = {a.lower(): b for a, b in pairs if " " not in a}
    out = []
    for w in words:
        core = re.sub(r"^\W+|\W+$", "", w["word"])
        rep = table.get(core.lower())
        if rep is None:
            out.append(w)
            continue
        lead = w["word"][:len(w["word"]) - len(w["word"].lstrip("\"'([¿¡"))]
        trail = w["word"][len(w["word"].rstrip(".,!?\"')]…")):]
        if core.isupper() and len(core) > 1:
            rep = rep.upper()
        elif core[:1].isupper():
            rep = rep[:1].upper() + rep[1:]
        out.append(dict(w, word=f"{lead}{rep}{trail}" if rep else ""))
    return [w for w in out if w["word"]]


PROMPT_EMOTES = 15        # 6.45.0: emotes in Whisper's word list (it was 40, the shortest)


def prompt(streamer: str = "", emote_names=None, vocab=None, used=None) -> str:
    """Words Whisper should expect, so names and emotes are spelled right. used: how often this stream's chat used
    each emote. 6.45.0: the ones chat used most, not the 40 shortest ("W", "L", "EZ": the names that need the least
    help, and the likeliest to be heard where nobody said them, now that the list reaches every 30 s window)."""
    names = [n for n in [streamer] + list(vocab or []) if n]
    if emote_names:
        known = set(emote_names)
        top = [n for n, c in sorted((used or {}).items(), key=lambda x: (-x[1], x[0])) if n in known and c >= 2 and len(n) >= 3]
        if not used:
            top = sorted((n for n in known if len(n) >= 3), key=lambda n: (len(n), n))
        names += top[:PROMPT_EMOTES]
    seen, out = set(), []
    for n in names:
        if n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return ", ".join(out)[:400]
