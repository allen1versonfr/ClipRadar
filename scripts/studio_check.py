"""
Check TikTok Studio's (or YouTube Studio's) upload page without uploading anything (docs/plans/hardening.md, phase 2).
A developer tool, not part of the app.

It opens the upload page in Clip Radar's own browser window (the one uploads use, signed in to your account), waits
for it, takes the same fingerprint a failed upload records (studio_auto.fingerprint) and says, for each part an upload
looks for, PASS or FAIL. Nothing is typed and nothing is pressed.

Run it on the PC where Clip Radar uploads, before each release that touches uploads and whenever TikTok seems to have
changed its page:

  python scripts/studio_check.py                     TikTok, saved to tests/assets/studio_fingerprints/<date>.json
  python scripts/studio_check.py --site youtube      YouTube Studio's upload page
  python scripts/studio_check.py --file test.mp4     TikTok only: also put a short video in to see the caption box and
                                                     Post show up, then open the upload page again (the video is left
                                                     behind, never posted or saved as a draft)
  python scripts/studio_check.py --file test.mp4 --schedule
                                                     5.13.0: also choose Schedule under When to post and check its date
                                                     and time boxes and its button (nothing typed, nothing scheduled)
  python scripts/studio_check.py --site youtube --related https://youtube.com/shorts/ID
                                                     6.69.0: also open that Short's page in Studio (one of your own) and
                                                     Related video's list on it, pick another video there, see that
                                                     Save lights up, and leave without saving
  python scripts/studio_check.py --no-save           just print
  python scripts/studio_check.py --list              5.24.0: instead, read your list of posts as Results' Find links in
                                                     Studio does (nothing is added or changed) and say how many posts it
                                                     read, how far back, the most the page held at once (TikTok's list
                                                     only keeps about 30 in the page) and how many had a cover. Not saved

Commit the saved file: tests/test_studio_fingerprints.py checks the newest one has every part an upload relies on, and
the difference between two of them shows what TikTok changed. Nothing personal is in it (see studio_auto.fingerprint).
Exit code 0 when everything passed, 1 when something didn't, 2 when the page couldn't be checked.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
SAVE_DIR = os.path.join(ROOT, "tests", "assets", "studio_fingerprints")

URLS = {"tiktok": os.environ.get("CLIPRADAR_STUDIO_URL", "https://www.tiktok.com/tiktokstudio/upload"),
        "youtube": os.environ.get("CLIPRADAR_YT_URL", "https://www.youtube.com/upload")}


def saved_name(site: str, day: str, folder: str) -> str:
    """<date>.json for TikTok, <date>-youtube.json for YouTube; -2, -3 … when one is already there that day."""
    base = day + ("" if site == "tiktok" else f"-{site}")
    name, n = base + ".json", 2
    while os.path.exists(os.path.join(folder, name)):
        name, n = f"{base}-{n}.json", n + 1
    return name


def report(r: dict) -> str:
    lines = [f"{r['site']}: {r['url']}", "signed in" if r["signed_in"] else "NOT signed in: sign in in the window, then run it again"]
    for title, rows in (("upload page", r["results"]), ("with a video in", r["file_results"]),
                        ("with Schedule chosen", r.get("schedule_results") or []), ("a Short's Related video", r.get("related_results") or [])):
        if rows:
            lines.append(f"  {title}:")
            lines += [f"    {'PASS' if ok else 'FAIL'}  {name:<14} {said}" for name, ok, said in rows]
    if "related_now" in r:
        lines.append(f"  Related video set now: {r['related_now'] or 'none'} (not saved in the file)")
    lines.append("PASS" if r["ok"] else "FAIL")
    return "\n".join(lines)


def list_report(site: str, rows: list, rep: dict) -> str:
    """What --list says: how many, how far back, whether that was all, how the page behaved."""
    import studio_links
    lines = [f"{site}: read {len(rows)} posts" + (f", back to {studio_links.month(rep.get('oldest'))}" if rep.get("oldest") else "")]
    lines.append("  the whole list" if rep.get("complete") else f"  STOPPED EARLY ({rep.get('stopped') or '?'}): older posts weren't read")
    w = int(rep.get("widest") or 0)
    lines.append(f"  the page held at most {w} posts at once" + (" (a virtualised list: added up as it scrolled)" if 0 < w < len(rows) else ""))
    lines.append(f"  {rep.get('covers', 0)} of {len(rows)} came with their cover image")
    lines.append("PASS" if rows and rep.get("complete") else "FAIL")
    return "\n".join(lines)


def check_list(site: str, url: str = "") -> int:
    """--list: read the list of posts as Find links in Studio does, adding and changing nothing."""
    import studio_auto
    import studio_links
    if url:
        if site == "tiktok":
            studio_links.TT_LIST = url
        else:
            studio_links.YT_HOME = url
    rep: dict = {}
    try:
        rows = studio_links.read_list(site, step=lambda s: print(f"  {s}", flush=True), report=rep)
    except studio_auto.StudioError as e:
        print(f"Couldn't read the list ({e.step}): {e}")
        return 2
    print(list_report(site, rows, rep))
    return 0 if rows and rep.get("complete") else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", choices=("tiktok", "youtube"), default="tiktok")
    ap.add_argument("--url", help="the upload page (default: the one the app uses)")
    ap.add_argument("--file", default="", help="TikTok only: a short test video to put in (off by default)")
    ap.add_argument("--wait", type=float, default=60, help="seconds to wait for the page (default 60)")
    ap.add_argument("--schedule", action="store_true", help="TikTok, with --file: also check its own schedule boxes")
    ap.add_argument("--related", default="", metavar="LINK", help="YouTube: also check Related video on this Short of yours")
    ap.add_argument("--save-dir", default=SAVE_DIR)
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--list", action="store_true", help="read the list of your posts (Find links in Studio) instead")
    ap.add_argument("--source", default="", help=argparse.SUPPRESS)      # tests: where the fingerprint came from
    a = ap.parse_args(argv)
    if a.schedule and not a.file:
        ap.error("--schedule needs --file: TikTok shows its schedule boxes once a video is in")
    if a.file and a.site != "tiktok":
        ap.error("--file is for TikTok only: YouTube makes a draft video as soon as a file goes in")
    short = re.search(r"(?:^|shorts/|v=|youtu\.be/|/video/)([\w-]{11})(?![\w-])", a.related)
    if a.related and (a.site != "youtube" or not short):
        ap.error("--related needs --site youtube and a link to one of your Shorts")

    # the installed app's folder, with the browser window that's signed in: a checkout's own has a new, signed-out one
    app = os.path.join(os.environ.get("LOCALAPPDATA") or "", "ClipRadar")
    if "CLIPRADAR_DATA" not in os.environ and os.path.isdir(os.path.join(app, "studio-browser")):
        os.environ["CLIPRADAR_DATA"] = app
    import studio_auto
    if not studio_auto.available():
        print("Clip Radar's browser window needs Microsoft Edge or Google Chrome.")
        return 2
    if a.list:
        return check_list(a.site, a.url)
    url = a.url or URLS[a.site]
    try:
        r = studio_auto.check_page(a.site, url, file=a.file, wait=a.wait, step=lambda s: print(f"  {s}", flush=True),
                                   schedule=a.schedule, related=short[1] if short else "")
    except studio_auto.StudioError as e:
        print(f"Couldn't check the page ({e.step}): {e}")
        return 2
    print(report(r))
    if not a.no_save:
        os.makedirs(a.save_dir, exist_ok=True)
        day = time.strftime("%Y-%m-%d")
        out = {"taken": time.strftime("%Y-%m-%d %H:%M"), "site": a.site, "url": r["url"], "source": a.source or "studio_check",
               "signed_in": r["signed_in"], "ok": r["ok"], "page": r["page"], "file": r["file"],
               **{k: r[k] for k in ("related", "related_list", "related_elements") if k in r}}
        p = os.path.join(a.save_dir, saved_name(a.site, day, a.save_dir))
        with open(p, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(f"saved {p}")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
