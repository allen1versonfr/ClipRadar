"""
6.0.0, Phase 0 of docs/plans/clip-intelligence-primary.md: what keeps the history safe before the ledger is built.

  - performance.json and learning.json keep a backup (<file>.bak) and load from it when the file can't be read; the
    unreadable file is set aside, never saved over (audit item 1); learning.json is written atomically and flushed
    (audit item 7)
  - one moment key (ledger.moment_key) for VOD, live and local sources (audit item 2)
  - what Delete VODs and Delete all clips remove, and what Find links in Studio adds (audit item 6, pinned as they are)
  - a reading keeps the video's length (performance.keep_length)
  - YouTube's "this content isn't available" is a limit, not a deletion; what the site said is kept with a failure
  - FTS5 works in this Python's SQLite (the build runs the same check inside the packaged app)

  python tests/test_history_safety.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
DATA = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import io  # noqa: E402
import contextlib  # noqa: E402

import learning  # noqa: E402
import ledger  # noqa: E402
import performance as P  # noqa: E402
import storage  # noqa: E402
import studio_links  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def said(fn) -> tuple:
    """(result, what was printed)"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = fn()
    return r, buf.getvalue()


PERF = os.path.join(DATA, "performance.json")
LEARN = os.path.join(DATA, "learning.json")


def aside(path: str) -> list:
    return [f for f in os.listdir(os.path.dirname(path)) if f.startswith(os.path.basename(path) + ".unreadable-")]


def clear(path: str):
    for f in [path, path + ".bak"] + [os.path.join(DATA, a) for a in aside(path)]:
        if os.path.exists(f):
            os.remove(f)


# ---------------------------------------------------------------- 1. performance.json: backup and fallback

P.reset_cache()
d = P._load()
d["posts"]["tiktok:1"] = {"platform": "tiktok", "video_id": "1", "snaps": [{"views": 100}]}
P._save()
check("performance: a save writes the file and its backup", os.path.isfile(PERF) and os.path.isfile(PERF + ".bak"))
check("performance: the backup holds the same", json.load(open(PERF + ".bak", encoding="utf-8")) == json.load(open(PERF, encoding="utf-8")))

with open(PERF, "w", encoding="utf-8") as f:
    f.write('{"posts": {"tiktok:1": ')            # cut off half way
P.reset_cache()
d, out = said(P._load)
check("performance: a corrupt file loads from its backup", "tiktok:1" in d["posts"], list(d["posts"]))
check("performance: and the log says so", "couldn't be read; using its backup copy" in out, out)
check("performance: the unreadable file is kept aside", len(aside(PERF)) == 1, os.listdir(DATA))
P._save()
check("performance: the next save writes the backup's data, not an empty file",
      "tiktok:1" in json.load(open(PERF, encoding="utf-8"))["posts"])

clear(PERF)
P.reset_cache()
d, out = said(P._load)
check("performance: no file and no backup (a new install): empty, nothing said", d["posts"] == {} and out == "" and not aside(PERF), out)

P.reset_cache()
d = P._load()
d["posts"]["tiktok:2"] = {"platform": "tiktok", "video_id": "2"}
P._save()
os.remove(PERF)
P.reset_cache()
d, out = said(P._load)
check("performance: the file missing, its backup there: the backup is used", "tiktok:2" in d["posts"], list(d["posts"]))

for p in (PERF, PERF + ".bak"):
    with open(p, "w", encoding="utf-8") as f:
        f.write("not json")
P.reset_cache()
d, out = said(P._load)
check("performance: both unreadable: empty, and the log says so", d["posts"] == {} and "its backup couldn't either" in out, out)
kept = aside(PERF)
check("performance: the unreadable file is set aside before anything is saved",
      len(kept) == 1 and open(os.path.join(DATA, kept[0]), encoding="utf-8").read() == "not json", kept)
clear(PERF)
P.reset_cache()

# ---------------------------------------------------------------- 1, 7. learning.json: backup, fallback, atomic save

learning._cache.clear()
learning.record("kai", "src|10", {"chat": 1.0, "audio": 0.5}, "keep")
check("learning: a save writes the file and its backup", os.path.isfile(LEARN) and os.path.isfile(LEARN + ".bak"))
saved = json.load(open(LEARN, encoding="utf-8"))
check("learning: what's saved (characterisation): enabled, a profile per streamer and one for all",
      saved.get("enabled") is True and "kai" in saved.get("profiles", {}), list(saved.get("profiles", {})))
check("learning: no .tmp file left behind", not [f for f in os.listdir(DATA) if f.startswith("learning.json") and f.endswith(".tmp")],
      os.listdir(DATA))

with open(LEARN, "w", encoding="utf-8") as f:
    f.write("{\"profiles\": ")
learning._cache.clear()
d, out = said(learning._load)
check("learning: a corrupt file loads from its backup", "kai" in d.get("profiles", {}), list(d.get("profiles", {})))
check("learning: and the log says so", "couldn't be read; using its backup copy" in out, out)
learning.record("kai", "src|20", {"chat": 0.2}, "skip")
check("learning: the next save keeps what was learned", "kai" in json.load(open(LEARN, encoding="utf-8"))["profiles"])

clear(LEARN)
learning._cache.clear()
d, out = said(learning._load)
check("learning: no file and no backup: empty, nothing said", d.get("profiles") == {} and out == "", out)
for p in (LEARN, LEARN + ".bak"):
    with open(p, "w", encoding="utf-8") as f:
        f.write("[]")                              # JSON, but not what it should be
learning._cache.clear()
d, out = said(learning._load)
check("learning: both unusable: empty, logged, the file set aside", d.get("profiles") == {} and "its backup couldn't either" in out
      and len(aside(LEARN)) == 1, out)
clear(LEARN)
learning._cache.clear()

# ---------------------------------------------------------------- 2. the moment key

pr_vod = {"source": "https://www.twitch.tv/videos/123", "live": ""}
pr_live = {"source": "https://www.twitch.tv/kai", "live": "ab12cd"}
pr_local = {"source": r"D:\streams\kai 2026-12-01.mp4"}
check("moment key: a VOD", ledger.moment_key(pr_vod, {"at": 125.7, "peak": 130}) == "https://www.twitch.tv/videos/123|125")
check("moment key: live uses the session", ledger.moment_key(pr_live, {"at": 42.2}) == "ab12cd|42")
check("moment key: a local file uses its path", ledger.moment_key(pr_local, {"at": 9}) == r"D:\streams\kai 2026-12-01.mp4|9")
check("moment key: no `at`: the peak", ledger.moment_key(pr_vod, {"peak": 61.9}) == "https://www.twitch.tv/videos/123|61")
check("moment key: neither: 0", ledger.moment_key({}, {}) == "|0")
check("moment key: a trim doesn't change it", ledger.moment_key(pr_vod, {"at": 125.7, "start": 100, "end": 140})
      == ledger.moment_key(pr_vod, {"at": 125.7, "start": 110, "end": 135}))

# ---------------------------------------------------------------- 6. Delete VODs and Delete all clips (as they are)

root = tempfile.mkdtemp(prefix="vc_store_")


def project(name: str) -> str:
    p = os.path.join(root, name)
    os.makedirs(os.path.join(p, "tiktok"))
    os.makedirs(os.path.join(p, "thumbs"))
    for f, body in (("meta.json", "{}"), ("project.json", "{}"), ("chat.json", "[]"), ("analysis.npz", "x"), ("vod.mp4", "v" * 50),
                    ("tiktok/clip_1.mp4", "c" * 20), ("tiktok/clip_1.srt", "s"), ("thumbs/1.jpg", "j")):
        with open(os.path.join(p, f), "w", encoding="utf-8") as fh:
            fh.write(body)
    return p


a = project("a")
res = storage.delete_vods(root)
left = sorted(os.path.relpath(os.path.join(r, f), a).replace("\\", "/") for r, _d, fs in os.walk(a) for f in fs)
check("Delete VODs: removes the video, analysis.npz and thumbnails, and keeps the chat log", res["deleted"] == 1
      and left == ["chat.json", "meta.json", "project.json", "tiktok/clip_1.mp4", "tiktok/clip_1.srt"], (res, left))
res = storage.delete_clips(root)
check("Delete all clips with no VOD left: the clips go, the folder stays for its chat log",
      res["deleted"] == 1 and sorted(os.listdir(a)) == ["chat.json", "meta.json", "project.json"], (res, os.listdir(a)))
for name, chat in (("no-clips", "chat.json"), ("screen-chat", "screenchat.json"), ("no-chat", "")):
    p = project(name)
    for f in ("tiktok/clip_1.mp4", "tiktok/clip_1.srt"):
        os.remove(os.path.join(p, f))
    os.rename(os.path.join(p, "chat.json"), os.path.join(p, chat)) if chat else os.remove(os.path.join(p, "chat.json"))
    storage.delete_vods(root)
    check(f"Delete VODs on a VOD without clips ({name}): its folder goes only when it has no chat log",
          os.path.isfile(os.path.join(p, chat)) if chat else not os.path.exists(p), name)
b = project("b")
res = storage.delete_clips(root)
left = sorted(os.listdir(b))
check("Delete all clips with the VOD there: only the clips go; the review stays", "project.json" in left and "vod.mp4" in left
      and not os.listdir(os.path.join(b, "tiktok")) if os.path.isdir(os.path.join(b, "tiktok")) else "project.json" in left, left)
other = os.path.join(root, "not-ours")
os.makedirs(other)
open(os.path.join(other, "vod.mp4"), "w").close()
storage.delete_vods(root)
check("a folder Clip Radar didn't make (no meta.json) is never touched", os.path.isfile(os.path.join(other, "vod.mp4")))
# 6.63.0: the review of a recorded stream, or of a video opened from the PC, stays while the video does
mine = project("mine")
os.remove(os.path.join(mine, "vod.mp4"))
video = os.path.join(root, "stream.mp4")
open(video, "w").close()
with open(os.path.join(mine, "meta.json"), "w", encoding="utf-8") as fh:
    json.dump({"local": True, "source": video}, fh)
storage.delete_vods(root)
check("Delete VODs: a video kept elsewhere keeps its review, chat and pictures",
      all(os.path.isfile(os.path.join(mine, f)) for f in ("project.json", "chat.json", "analysis.npz", "thumbs/1.jpg")), os.listdir(mine))
storage.delete_clips(root)
check("Delete all clips: its clips go, its review stays", os.path.isfile(os.path.join(mine, "project.json"))
      and not os.path.exists(os.path.join(mine, "tiktok", "clip_1.mp4")), os.listdir(mine))
os.remove(video)
storage.delete_clips(root)
check("once the video is deleted, the folder stays only for its chat log", os.path.isfile(os.path.join(mine, "chat.json")))
os.remove(os.path.join(mine, "chat.json"))
storage.delete_clips(root)
check("... and goes without one", not os.path.exists(mine))
shutil.rmtree(root, ignore_errors=True)

# ---------------------------------------------------------------- 6. what Find links in Studio adds (as it is)

P.reset_cache()
NOW = time.time()
vid = str((int(NOW - 3600) << 32) | 5)
rows = studio_links.rows_of("tiktok", [{"id": vid, "href": f"https://www.tiktok.com/@me/video/{vid}", "text": "a caption"}])
r = P.from_studio("tiktok", rows, items=[], now=NOW)
post = P._load()["posts"].get(P.key_of("tiktok", vid)) or {}
check("Find links: a post no clip claims is added", r["added"] == 1 and post.get("how") == "studio_list", r)
check("Find links: with the caption as its title and nothing else about the clip (no streamer, source, key or length)",
      post.get("clip", {}).get("title") == "a caption" and post["clip"]["streamer"] == "" and post["clip"]["key"] == ""
      and post["clip"]["length"] is None, post.get("clip"))

# ---------------------------------------------------------------- the video's length, from a reading

post = {"platform": "tiktok", "clip": {"length": None}}
P.keep_length(post, {"duration": 31.4})
check("a reading keeps the video's length on the post, and as the clip's when it had none",
      post.get("duration") == 31.4 and post["clip"]["length"] == 31.4, post)
post = {"platform": "tiktok", "clip": {"length": 30.0}}
P.keep_length(post, {"duration": 31.4})
check("... a clip's own length (what was rendered) isn't replaced", post["clip"]["length"] == 30.0 and post["duration"] == 31.4, post)
post = {"platform": "tiktok", "clip": {"length": None}}
P.keep_length(post, {})
check("... no length in the reading: nothing changes", "duration" not in post and post["clip"]["length"] is None, post)

# ---------------------------------------------------------------- YouTube's failures

check("YouTube's 'This content isn't available' is a limit, not a deletion",
      P.classify("ERROR: [youtube] abcdefghijk: Video unavailable. This content isn't available.") == "limited")
check("... a video removed by the uploader is still gone",
      P.classify("ERROR: [youtube] abcdefghijk: Video unavailable. This video has been removed by the uploader") == "gone")
post = {"platform": "youtube", "state": "collecting", "snaps": [{"views": 1}]}
P._failed(post, "unknown", "WARNING: something\nERROR: [youtube] x: oauth_token=SECRET123 failed", NOW)
check("a failure keeps what the site said, secrets blanked", "said" in post["fails"][-1] and "SECRET123" not in post["fails"][-1]["said"]
      and post["fails"][-1]["said"].startswith("ERROR"), post["fails"])

# ---------------------------------------------------------------- FTS5

ok, detail = ledger.fts5_check()
check("FTS5 works in this Python's SQLite", ok, detail)

# ---------------------------------------------------------------- an old campaign file (6.0.0)

import watermarks  # noqa: E402
try:
    watermarks.read_pack(watermarks.parse(json.dumps({"clipradar": "campaign", "version": 1, "campaign": {"name": "Clip Co"}}).encode()))
    said = ""
except ValueError as e:
    said = str(e)
check("importing an old campaign file says it isn't a watermark file", said == "That file isn't a Clip Radar watermark.", said)

# ---------------------------------------------------------------- uninstall keeps history (6.0.0)
# The real uninstall runs in CI (build.yml, "Test install and uninstall"); this reads the script's rules.

iss = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "installer", "clipradar.iss"), encoding="utf-8").read()
keep = iss[iss.index("function KeepHistory"):iss.index("procedure CurUninstallStepChanged")]
check("uninstall: the history question defaults to keep", "MB_DEFBUTTON1, IDYES) = IDYES" in keep and "Keep your history?" in keep)
check("uninstall: a silent uninstall keeps history, /DELETEHISTORY=1 deletes it",
      keep.index("DELETEHISTORY") < keep.index("UninstallSilent()") and "Result := True" in keep.split("UninstallSilent()")[1][:40])
step = iss[iss.index("procedure CurUninstallStepChanged"):]
check("uninstall: the data folder is only deleted when history isn't kept",
      step.index("if not KeepHistory(Local) then") < step.index("DelTree(Local"))

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
