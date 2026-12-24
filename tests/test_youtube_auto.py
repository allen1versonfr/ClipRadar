"""
Uploading an exported VOD to YouTube Studio for you (youtube_auto.upload_youtube), against a stand-in for YouTube
Studio's upload dialog in a real browser: Edge or Chrome when installed, else Playwright's Chromium.

The video that goes in is the exported file; the title replaces the one YouTube starts with (the file's name) and
the description is typed. It stops there: audience, visibility and Publish are never pressed. The first time, it
waits for you to sign in. A page without the upload box (YouTube asking something first) is a named step, recorded in
the error log with a fingerprint of the page that has none of the title, description, file name or account.

  python tests/test_youtube_auto.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_STUDIO_HEADLESS"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import cdp  # noqa: E402
import studio_auto  # noqa: E402
import youtube_auto  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


from fake_youtube import UPLOAD, start  # noqa: E402,F401  the stand-in for YouTube Studio's dialog


if not studio_auto.find_browser():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        if os.path.isfile(exe):
            os.environ["CLIPRADAR_STUDIO_BROWSER"] = exe
    except Exception:
        pass
if not studio_auto.find_browser():
    print("SKIPPED: no Edge, Chrome or Playwright Chromium here")
    sys.exit(0)
print("browser:", studio_auto.find_browser())

# the sign-in check looks for Google's sign-in page; the stand-in signs in on its own address
youtube_auto.YT["login"] = "location.pathname === '/signin-page'"
# 6.6.5: an upload's tab is kept for the video it's sending. These checks read what the upload did from that same tab, so
# it isn't kept aside here; the 6.6.5 checks below use the real one.
mark_sending = youtube_auto._mark_sending
youtube_auto._mark_sending = lambda page, path: None
tmp = tempfile.mkdtemp(prefix="vc_yt_")
video = os.path.join(tmp, "Friday stream (full VOD).mp4")
with open(video, "wb") as f:
    f.write(b"\0" * 2048)
steps: list = []

try:
    srv = start()
    from unittest.mock import patch
    real_new_tab = cdp.new_tab
    opened = []

    def remember_tab(port, url):
        tab = real_new_tab(port, url)
        opened.append(tab)
        return tab

    with patch.object(youtube_auto, "_yt_tab", side_effect=ConnectionAbortedError("stale Studio socket")), \
            patch.object(cdp, "new_tab", side_effect=remember_tab):
        r = youtube_auto.upload_youtube(video, "Friday <stream> highlights", "Full stream from Friday.\nTimestamps below.",
                                       srv.url, steps.append)
    check("a lost Studio connection before attachment opens one replacement tab", len(opened) == 1, len(opened))
    page = cdp.Page(opened[0]["webSocketDebuggerUrl"], opened[0]["id"])
    try:
        title = page.eval("document.querySelector('#title-textarea #textbox').innerText")
        desc = page.eval("document.querySelector('#description-textarea #textbox').innerText")
        got_file = page.eval("document.getElementById('f').files[0]?.name || ''")
        language = page.eval("window.__language")
        published = page.eval("window.__published")
        kids = page.eval("document.getElementById('kids-yes').checked || document.getElementById('kids-no').checked")
    finally:
        page.close()
    check("the exported file goes in", got_file == os.path.basename(video), got_file)
    check("the title replaces the file's name, without angle brackets", title == "Friday stream highlights" and r["title"], title)
    check("the description is typed", "Full stream from Friday." in desc and r["description"], desc)
    check("Export VOD selects English", language == "en" and r["language"] == "en", r)
    check("Publish is never pressed", published is False)
    check("the audience question is left for you", kids is False)
    check("each step is said", steps[:4] == ["Opening YouTube Studio", "Reopening YouTube Studio", "Putting the video in", "Typing the title"], steps)
    srv.shutdown()

    srv = start("login")
    del steps[:]
    done: dict = {}

    def run():
        try:
            done["r"] = youtube_auto.upload_youtube(video, "T", "", srv.url, steps.append)
        except Exception as e:      # noqa: BLE001  said in the check below
            done["error"] = repr(e)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    import time
    end = time.time() + 30
    while time.time() < end and not any("Sign in" in s for s in steps):
        time.sleep(0.2)
    check("asks you to sign in when YouTube does", any("Sign in to YouTube" in s for s in steps), steps)
    # sign in on the tab that's waiting (it's on the sign-in page now, not the upload page)
    tab = next(x for x in cdp.targets(studio_auto._state["port"]) if "/signin-page" in x.get("url", ""))
    page = cdp.Page(tab["webSocketDebuggerUrl"])
    page.eval("setTimeout(() => location.href = '/signin', 0), true")
    page.close()
    t.join(60)
    check("and carries on once you're in", (done.get("r") or {}).get("ready") is True, (done, steps))
    srv.shutdown()

    srv = start("dashboard")
    r = youtube_auto.upload_youtube(video, "Clip 😭", "", srv.url, steps.append,
                                    opts={"kids": False, "visibility": "public", "publish": True})
    check("Studio dashboard opens Create and Upload videos without intervention", r.get("published") and r.get("url"), r)
    srv.shutdown()

    # ---- 5.1, a clip: Settings › YouTube's choices made in the dialog, and Publish pressed only when asked
    srv = start()
    del steps[:]
    t0 = time.time()
    r = youtube_auto.upload_youtube(video, "Clip", "Desc", srv.url, steps.append,
                                    opts={"kids": False, "tags": "stream, funny", "visibility": "unlisted", "publish": False})
    took = time.time() - t0
    # 5.14.0: Next is pressed again as soon as a step has gone by. It used to wait 6 s after each, the full 6 s on the
    # two steps before visibility: 12 s on this page, where every step goes by at once
    check("5.14.0: the dialog is gone through without waiting out each step", took < 8, round(took, 1))
    page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
    try:
        got = page.eval("JSON.stringify({language: window.__language, steps: window.__step, kids: window.__kids, vis: window.__vis, pub: window.__published, "
                        "tags: document.getElementById('text-input').value})")
    finally:
        page.close()
    got = __import__("json").loads(got)
    check("video language is English", got["language"] == "en" and r["language"] == "en", got)
    check("hidden visibility controls are ignored until three Next steps", got["steps"] == 3, got)
    check("a clip: not made for kids, as set", got["kids"] == "no" and r["audience"], (got, r))
    check("5.9.0: a clip's video link is read from the dialog, before Publish",
          r.get("url") == "https://youtube.com/shorts/BGQWPY4IigY", r)
    check("its tags typed", got["tags"].startswith("stream, funny") and r["tags"], got)
    check("Next to the visibility step, and the visibility set", got["vis"] == "UNLISTED" and r["visibility"], (got, r))
    check("Publish left to you when Publish for me is off", got["pub"] is False and r["published"] is False and "Publish" in r["left"], r)
    srv.shutdown()

    srv = start("slowcontrols")
    t0 = time.monotonic()
    r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                    opts={"kids": False, "tags": "", "visibility": "public", "publish": True})
    check("delayed Next and Publish work without waiting for a missing optional link",
          r["published"] and not r["url"] and time.monotonic() - t0 < 10, r)
    srv.shutdown()

    srv = start("moderncontrols")
    r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                    opts={"kids": False, "visibility": "public", "publish": True})
    check("modern Studio radios, hidden step controls and explicit published toast are recognized", r.get("published"), r)
    srv.shutdown()

    srv = start("renamedlink")
    r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                    opts={"kids": False, "tags": "", "visibility": "unlisted", "publish": False})
    check("5.9.0: the video link is read from YouTube's current markup too (no ytcp-video-info)",
          r.get("url") == "https://youtu.be/BGQWPY4IigY", r)
    srv.shutdown()

    srv = start()
    r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                    opts={"kids": True, "tags": "", "visibility": "public", "publish": True})
    page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
    try:
        got = __import__("json").loads(page.eval("JSON.stringify({kids: window.__kids, vis: window.__vis, pub: window.__published})"))
    finally:
        page.close()
    check("with Publish for me on: made for kids when set, public, and published", got == {"kids": "yes", "vis": "PUBLIC", "pub": True}
          and r["published"] is True and not r["left"], (got, r))
    srv.shutdown()

    # 5.33.0: YouTube still checking the video when Publish is pressed: Publish anyway is pressed, and it's published
    for vis in ("public", "unlisted"):
        srv = start("checking")
        r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                        opts={"kids": False, "tags": "", "visibility": vis, "publish": True})
        page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
        try:
            got = __import__("json").loads(page.eval("JSON.stringify({pub: window.__published, asked: window.__asked, "
                                                     "anyway: !!window.__anyway})"))
        finally:
            page.close()
        check(f"5.33.0 ({vis}): still checking: Publish anyway pressed once, and published",
              got == {"pub": True, "asked": 1, "anyway": True} and r["published"] is True and r.get("anyway") is True
              and not r["left"], (got, r))
        srv.shutdown()
    # Publish for me off: Publish is never pressed, so the question never comes
    srv = start("checking")
    r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                    opts={"kids": False, "tags": "", "visibility": "public", "publish": False})
    page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
    try:
        asked = page.eval("window.__asked")
    finally:
        page.close()
    check("5.33.0: with Publish for me off, nothing is pressed (no still-checking question)", asked == 0 and not r.get("anyway")
          and r["published"] is False, (asked, r))
    srv.shutdown()
    # a Publish anyway that does nothing: it isn't said to be out
    youtube_auto.CHECKS_WAIT, wait0 = 4, youtube_auto.CHECKS_WAIT
    srv = start("checking-back")
    r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                    opts={"kids": False, "tags": "", "visibility": "public", "publish": True})
    youtube_auto.CHECKS_WAIT = wait0
    check("5.33.0: the still-checking question that won't go: not said to be published, and what's left said",
          r["published"] is False and "Check the YouTube window" in r["left"], r)
    srv.shutdown()

    # The wizard disappearing alone isn't proof of publication.
    wait0 = youtube_auto.CHECKS_WAIT
    youtube_auto.CHECKS_WAIT = 2
    srv = start("lost-wizard")
    try:
        r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                        opts={"kids": False, "tags": "", "visibility": "public", "publish": True})
        check("vanished wizard without confirmation isn't published", not r["published"] and r["pressed"]
              and "Check the YouTube window" in r["left"], r)
    finally:
        youtube_auto.CHECKS_WAIT = wait0
        srv.shutdown()

    # 5.8.2: Press Post for me, and YouTube didn't take who it's for: Publish isn't pressed (it would leave a draft)
    srv = start("deafkids")
    r = youtube_auto.upload_youtube(video, "Clip", "", srv.url, lambda s: None,
                                    opts={"kids": False, "tags": "", "visibility": "public", "publish": True})
    page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
    try:
        pub = page.eval("window.__published")
    finally:
        page.close()
    check("who it's for not taken: Publish not pressed, and what's left said", pub is False and r["audience"] is False
          and r["published"] is False and "not made for kids" in r["left"], (pub, r))
    srv.shutdown()

    # 5.19.0: the title went into the description box and the video kept its file's name as its title
    for mode, what in (("latename", "YouTube puts the file's name back after the title is typed"),
                       ("renamedboxes", "the title box without the id and label looked for first")):
        srv = start(mode)
        r = youtube_auto.upload_youtube(video, "Big clutch at the end", "From the stream #clips", srv.url, lambda s: None)
        page = youtube_auto._yt_tab(studio_auto._state["port"], srv.url)[0]
        try:
            import time as _t
            _t.sleep(1.5)                       # past when the stand-in puts the file's name back
            boxes = page.eval("[...document.querySelectorAll('#textbox')].map(e => e.innerText)")
        finally:
            page.close()
        srv.shutdown()
        check(f"{what}: the title is the title", boxes and boxes[0] == "Big clutch at the end" and r["title"] is True, (boxes, r))
        check(f"{what}: the description is only the description", boxes and boxes[-1] == "From the stream #clips", boxes)

    srv = start("channel")
    try:
        youtube_auto.upload_youtube(video, "Zanzibar marathon recap", "Quokka giveaway tonight", srv.url, lambda s: None)
        check("a page without the upload box is a named step", False)
    except studio_auto.StudioError as e:
        check("a page without the upload box is a named step", e.step == "file box" and "answer it" in str(e), (e.step, str(e)))
    srv.shutdown()
    # recorded in errors.jsonl with the page's fingerprint, and nothing of the title, description, file or account
    import json
    import errorlog
    rec = next((x for x in errorlog.recent(20) if x.get("where") == "upload"), {})
    fp = rec.get("fingerprint") or {}
    check("the failure is recorded with YouTube's fingerprint", rec.get("context", {}).get("site") == "youtube"
          and rec.get("context", {}).get("step") == "file box" and fp.get("site") == "youtube", rec)
    check("which shows no upload box", fp.get("selectors", {}).get("file") == {"match": False}
          and set(youtube_auto.YT) <= set(fp.get("selectors", {})), fp.get("selectors"))
    check("and the page's buttons", "Create channel" in fp.get("buttons", []), fp.get("buttons"))
    text = json.dumps(rec, ensure_ascii=False).lower()
    check("no title, description, file name or account in it",
          not [w for w in ("zanzibar", "quokka", "friday", "okonkwo", "mira") if w in text], text[:500])

    # ---- 6.6.5: a Studio tab still sending an earlier video is never opened on the upload page again
    srv.shutdown()
    srv = start()
    port = studio_auto.open_browser(srv.url)
    first, _ = youtube_auto._yt_tab(port, srv.url)
    try:
        first.eval("window.__sending = 'earlier video', true")
        mark_sending(first, video)
        busy_id = first.id
    finally:
        first.close()
    check("6.6.5: a tab given a video is kept for it", youtube_auto._still_sending(busy_id), youtube_auto._sending)
    del steps[:]
    youtube_auto._mark_sending = mark_sending
    r = youtube_auto.upload_youtube(video, "Second", "", srv.url, steps.append)
    tab = next(x for x in cdp.targets(port) if x.get("id") == busy_id)
    page = cdp.Page(tab["webSocketDebuggerUrl"], busy_id)
    try:
        kept = page.eval("window.__sending || ''")
    finally:
        page.close()
    check("6.6.5: the next upload uses another tab, so the earlier one isn't reloaded",
          kept == "earlier video" and r.get("ready") is True, (kept, steps))
    youtube_auto._sending[busy_id] = 0
    check("6.6.5: once its time is up the tab can be used again", not youtube_auto._still_sending(busy_id))

    # ---- 6.6.5: Show more already open (tags typed) and the language picker drawn a moment later: English still set
    srv.shutdown()
    srv = start("lazylanguage")
    youtube_auto._sending.clear()
    r = youtube_auto.upload_youtube(video, "Segment", "", srv.url, lambda s: None,
                                    opts={"kids": False, "tags": "stream", "visibility": "unlisted", "publish": False,
                                          "require_english": True})
    check("6.6.5: English is set when the picker shows up late", r.get("language") == "en" and "English" not in r.get("left", ""), r)

    # ---- 6.39.0: the thumbnail made in Export VOD goes in its own box, and never stops the upload
    import fake_youtube_page
    thumb = os.path.join(tmp, "Friday thumbnail.jpg")
    shutil.copy(os.path.join(HERE, "assets", "face.jpg"), thumb)
    choices = {"kids": False, "visibility": "public", "publish": True}
    youtube_auto.THUMB_WAIT = 2
    for name, has, given, want in (("goes in with the video", True, thumb, thumb), ("without its box the video still goes out", False, thumb, ""),
                                   ("deleted, the video still goes out", True, thumb + ".gone", ""), ("none chosen, none added", True, "", None)):
        srv.shutdown()
        srv = fake_youtube_page.start(send=0.3, thumb=has)
        youtube_auto._sending.clear()
        r = youtube_auto.upload_youtube(video, "T", "", srv.url, lambda s: None, opts=dict(choices, thumbnail=given))
        got = srv.videos_[0]
        check(f"6.39.0: thumbnail: {name}", r.get("published") is True and got["title"] == "T" and got["thumb"] == os.path.basename(want or "")
              and r.get("thumbnail", None) == (None if want is None else "" if want else youtube_auto.THUMB_LEFT), (r, got))

    try:
        youtube_auto.upload_youtube(os.path.join(tmp, "gone.mp4"), "T", "", srv.url, lambda s: None)
        check("a file that isn't there is refused", False)
    except studio_auto.StudioError as e:
        check("a file that isn't there is refused", e.step == "file", e.step)
finally:
    studio_auto._close_profile_browser()

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
