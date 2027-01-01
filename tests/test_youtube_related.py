"""
A Short's Related video in YouTube Studio (6.69.0, youtube_auto), against the stand-in in fake_youtube_page.py: set in the
upload dialog or on the Short's own page, only ever the very video asked for, and never in the way of the upload.

  python tests/test_youtube_related.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_STUDIO_HEADLESS"] = "1"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import cdp  # noqa: E402
import fake_youtube_page  # noqa: E402
import studio_auto  # noqa: E402
import studio_check  # noqa: E402
import youtube_auto  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)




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

choices = {"kids": False, "visibility": "public", "publish": True}
tmp = tempfile.mkdtemp(prefix="vc_yt_")
video = os.path.join(tmp, "Clip.mp4")
with open(video, "wb") as f:
    f.write(b"\0" * 2048)
srv = fake_youtube_page.start()

try:
    # ---- 6.69.0: a Short's Related video, only ever the very video asked for
    youtube_auto.RELATED_WAIT, youtube_auto.RELATED_SAVE = 3, 3
    want = {"id": "longBBBBBBB", "title": "Friday stream"}
    library = [("otherAAAAAA", "Something else"), ("otherCCCCCC", "Friday stream"), ("otherDDDDDD", "Friday stream"), ("longBBBBBBB", "Friday stream, renamed")]
    first = library[-1:] + library[:-1]
    for mode, lib, got_, set_, edits in (("dialog", first, "set", want["id"], 0), ("edit", first, "set", want["id"], 1),
                                         ("words", first, "set", want["id"], 1), ("", first, "missing", "", 1),
                                         ("edit", library[:-1], "not listed", "", 1), ("dialog", library[:-1], "not listed", "", 0),
                                         ("deaf", first, "failed", "", 1), ("nosave", first, "failed", "", 1)):
        srv.shutdown()
        srv = fake_youtube_page.start(send=0.3, related=mode, library=lib)
        youtube_auto.EDIT_URL = srv.edit_url
        youtube_auto._sending.clear()
        r = youtube_auto.upload_youtube(video, "T", "", srv.url, lambda s: None, opts=dict(choices, related=want))
        v = srv.videos_[0]
        check(f"6.69.0: Related video, {mode or 'no such field'}{'' if lib is first else ', not in the list'}: {got_}, and the Short is out, once",
              r.get("published") is True and r.get("related") == got_ and (v.get("related") or "") == set_ and srv.edits == edits
              and v.get("times") == 1, (r, v, srv.edits))
    # searched for: the list shows only two at first, and another video has the same title
    srv.shutdown()
    srv = fake_youtube_page.start(send=0.3, related="edit", library=[("otherAAAAAA", "Something else"), ("otherCCCCCC", "Something more"), ("otherDDDDDD", "Friday stream"), ("longBBBBBBB", "Friday stream")])
    youtube_auto.EDIT_URL = srv.edit_url
    youtube_auto._sending.clear()
    r = youtube_auto.upload_youtube(video, "T", "", srv.url, lambda s: None, opts=dict(choices, related=want))
    check("6.69.0: ... searched for by title, and told from another of the same title by its id", r.get("related") == "set" and srv.videos_[0].get("related") == want["id"], (r, srv.videos_))
    r = youtube_auto.upload_youtube(video, "T2", "", srv.url, lambda s: None, opts=choices)
    check("6.69.0: the next upload goes on in the same Studio tab; a Short without one is left alone",
          r.get("published") is True and "related" not in r and srv.loads == 1 and srv.edits == 1, (r, srv.loads, srv.edits))
    # left for you to publish: nothing is opened behind it
    r = youtube_auto.upload_youtube(video, "T3", "", srv.url, lambda s: None, opts=dict(choices, publish=False, related=want))
    check("6.69.0: one left for you to publish: Related video is left too, and said so", not r.get("published") and r.get("related") == "failed" and srv.edits == 1, r)

    # 6.71.0: a Short that's up already: what's set there stays
    for had, got_ in (("otherAAAAAA", "had"), (want["id"], "had"), ("?", "failed"), ("", "set")):
        srv.shutdown()
        srv = fake_youtube_page.start(related="edit", library=first, had=had)
        srv.videos_.append({"related": had})
        youtube_auto.EDIT_URL = srv.edit_url
        got = youtube_auto._related_after(studio_auto.open_browser(srv.url), "https://youtube.com/shorts/video000001", want, lambda s: None, lambda: None, keep=True)
        check(f"6.71.0: an old Short with {had or 'no video'} set: {got_}", got == got_ and srv.videos_[0]["related"] == (had or want["id"]), (got, srv.videos_))
    srv.videos_[0]["related"] = want["id"]

    # the check on the owner's PC: looks, and changes nothing
    code = studio_check.main(["--site", "youtube", "--url", srv.url, "--related", "https://youtube.com/shorts/video000001", "--save-dir", tmp, "--wait", "20"])
    saved = next((json.load(open(os.path.join(tmp, n), encoding="utf-8")) for n in os.listdir(tmp) if n.endswith("-youtube.json")), {})
    check("6.69.0: studio_check --related passes, changes nothing and keeps no titles", code == 0 and srv.videos_[0]["related"] == want["id"]
          and "ytcp-video-pick-dialog" in saved.get("related_elements", []) and "Something" not in json.dumps(saved)
          and "video000001" not in json.dumps(saved), (code, saved.get("related_elements")))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = studio_check.main(["--site", "youtube", "--url", srv.url, "--related", "video000001", "--no-save", "--wait", "20"])
    left = [t_ for t_ in cdp.targets(studio_auto._state["port"]) if "/edit" in t_.get("url", "")]
    check("studio_check --related: another video is picked, Save lights up, and the page is left without saving", code == 0
          and "Save lit up" in buf.getvalue() and srv.videos_[0]["related"] == want["id"] and not left, (buf.getvalue(), srv.videos_, left))
    srv.shutdown()
    srv = fake_youtube_page.start(related="nolight", library=first)
    srv.videos_.append({"related": ""})
    youtube_auto.EDIT_URL = srv.edit_url
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = studio_check.main(["--site", "youtube", "--url", srv.url, "--related", "video000001", "--no-save", "--wait", "20"])
    check("... and fails when Save stays dark", code == 1 and "Save didn't light up" in buf.getvalue(), buf.getvalue())
    srv.shutdown()
    srv = fake_youtube_page.start(related="")
    youtube_auto.EDIT_URL = srv.edit_url
    code = studio_check.main(["--site", "youtube", "--url", srv.url, "--related", "video000001", "--no-save", "--wait", "20"])
    check("6.69.0: ... and fails without the field", code == 1, code)
finally:
    studio_auto._close_profile_browser()

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
