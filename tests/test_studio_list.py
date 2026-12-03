"""
5.24.0: Results › Find links in TikTok Studio / YouTube Studio reads every post, against stand-ins for the two lists
(tests/fake_studio.py, tests/fake_youtube.py) in a real browser: Edge or Chrome when installed, else Playwright's Chromium.

- TikTok Studio's list is virtualised: only about 30 rows are in the page at once out of 900 going back months, and it
  loads the next ones as it's scrolled to its bottom. Every post is read (before 5.24.0 only the most the page held at
  once, about 30, were kept), with its cover image, newest first; it stops at the end of the list, not at a pause.
- A read that stops early (the time limit, the most it reads) says so instead of looking complete.
- YouTube Studio's Shorts list comes in pages: rows per page is set to 50 and every page is read.
- The background job's result says how many were read, how far back, and whether that was the whole list.

  python tests/test_studio_list.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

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

import fake_studio  # noqa: E402
import fake_youtube  # noqa: E402
import studio_auto  # noqa: E402
import studio_links  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- without a browser: adding up reads
g = studio_links._Gathered("tiktok")
a = [{"id": "1", "caption": "first", "at": 10.0, "thumb": ""}, {"id": "2", "caption": "two", "at": 20.0, "thumb": ""}]
b = [{"id": "2", "caption": "changed", "at": 20.0, "thumb": "https://x/2.jpg"}, {"id": "3", "caption": "three", "at": 5.0, "thumb": ""}]
check("reads are added up by id: what's new in each is counted", g.add(a) == 2 and g.add(b) == 1 and g.add(b) == 0)
check("... the first caption seen is kept, a cover found later fills in", g.by_id["2"]["caption"] == "two"
      and g.by_id["2"]["thumb"] == "https://x/2.jpg", g.by_id["2"])
check("... newest first", [r["id"] for r in g.rows()] == ["2", "1", "3"], g.rows())
check("the bottom of the list: its box scrolled to the end, or an end-of-list note",
      studio_links._at_bottom({"top": 900, "screen": 100, "height": 1000}) and not studio_links._at_bottom({"top": 0, "screen": 100, "height": 1000})
      and studio_links._at_bottom({"top": 0, "screen": 100, "height": 1000, "end": True}))
check("rows keep a cover only when it's a web address", [r["thumb"] for r in studio_links.rows_of("tiktok", {"rows": [
    {"id": "7714741545034861855", "href": "https://www.tiktok.com/@me/video/7714741545034861855", "thumb": "https://p16.tiktokcdn.com/x.jpeg"},
    {"id": "7714741545034861856", "href": "https://www.tiktok.com/@me/video/7714741545034861856", "thumb": "data:image/gif;base64,R0"}]})]
      == ["https://p16.tiktokcdn.com/x.jpeg", ""])
check("month: 'Mar 2024'", studio_links.month(time.mktime((2024, 3, 9, 12, 0, 0, 0, 0, -1))) == "Mar 2024")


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
    sys.exit(1 if failures else 0)
print("browser:", studio_auto.find_browser())


steps: list = []
try:
    # ------------------------------------------------------------ TikTok: 900 posts in a virtualised list
    posts = fake_studio.many(900)                 # one every 4 hours: back about 5 months
    srv = fake_studio.start(listed=posts)
    studio_links.TT_LIST = srv.list_url
    rep: dict = {}
    t0 = time.time()
    rows = studio_links.read_list("tiktok", steps.append, report=rep)
    took = time.time() - t0
    print(f"  900 posts read in {took:.0f} s")
    ids = [r["id"] for r in rows]
    check("TikTok: every one of 900 posts is read", len(ids) == 900 and set(ids) == {p["vid"] for p in posts},
          f"{len(ids)} read")
    check("... though the page never held more than about 30 at once (the list is virtualised)", 0 < srv.most <= 40, srv.most)
    check("... newest first, back to the first post", ids[:1] == [posts[0]["vid"]] and ids[-1:] == [posts[-1]["vid"]]
          and rows[-1]["at"] == posts[-1]["at"])
    check("... each with its caption and its cover image, read while its row was on screen",
          all(r["caption"].startswith("Clip number") for r in rows)
          and all(r["thumb"] == f"{srv.list_url.rsplit('/tiktokstudio', 1)[0]}/cover/{r['id']}.jpg" for r in rows),
          [r for r in rows if not r["thumb"]][:2])
    check("... it read to the end of the list: complete", rep.get("complete") is True and rep.get("stopped") == ""
          and rep.get("oldest") == posts[-1]["at"], rep)
    check("... and it said how far back it had got as it went",
          any(s.startswith("Reading your posts in TikTok Studio: ") and ", back to " in s for s in steps), steps[-3:])
    # the time it takes leaves room: 900 posts in under a third of the time a read gets
    check("... 900 posts fit well within the time a read gets", took * 3 < studio_links.READ_FOR, took)
    srv.shutdown()

    # an end-of-list note ends it without waiting at the bottom
    srv = fake_studio.start(listed=fake_studio.many(70), end_marker=True)
    studio_links.TT_LIST = srv.list_url
    rep = {}
    t0 = time.time()
    rows = studio_links.read_list("tiktok", report=rep)
    check("TikTok: an end-of-list note ends the read straight away", len(rows) == 70 and rep.get("complete") is True
          and time.time() - t0 < studio_links.END_QUIET + 15, (len(rows), rep, time.time() - t0))
    srv.shutdown()

    # stopped early: at the most it reads, or at the time limit, it says so
    srv = fake_studio.start(listed=fake_studio.many(300))
    studio_links.TT_LIST = srv.list_url
    rep = {}
    rows = studio_links.read_list("tiktok", report=rep, most=100)
    check("a read stopped at the most it reads says so", len(rows) == 100 and rep.get("complete") is False and rep.get("stopped") == "cap", rep)
    keep = studio_links.READ_FOR
    studio_links.READ_FOR = 3
    rep = {}
    rows = studio_links.read_list("tiktok", report=rep)
    studio_links.READ_FOR = keep
    check("... and one stopped by the time limit too, with what it had read by then",
          0 < len(rows) < 300 and rep.get("complete") is False and rep.get("stopped") == "time", (len(rows), rep))

    # the background job Results starts: how many, how far back, and whether it was everything
    got_rows: list = []
    studio_links.start("tiktok", lambda pl, rows: (got_rows.extend(rows), {"linked": 0, "offered": 0, "added": len(rows)})[1])
    end = time.time() + 120
    while time.time() < end and studio_links.status()["tiktok"].get("running"):
        time.sleep(0.5)
    res = studio_links.status()["tiktok"].get("result") or {}
    check("Results is told how many were read, how far back, and that it was the whole list",
          res.get("read") == 300 and res.get("added") == 300 and res.get("complete") is True and res.get("stopped") == ""
          and res.get("oldest") == min(r["at"] for r in got_rows) and res.get("most") == studio_links.MOST, res)
    srv.shutdown()

    # ------------------------------------------------------------ YouTube: Shorts in pages
    shorts = fake_youtube.many(95)                # more than one page of 30, and of 50
    ysrv = fake_youtube.start(shorts=shorts)
    studio_links.YT_HOME = ysrv.home_url
    rep = {}
    steps.clear()
    rows = studio_links.read_list("youtube", steps.append, report=rep)
    ids = [r["id"] for r in rows]
    check("YouTube: every page of Shorts is read", sorted(ids) == sorted(s["id"] for s in shorts), f"{len(ids)} of 95")
    check("... with rows per page set to the most (50)", ysrv.sizes == [50], ysrv.sizes)
    check("... newest first, each with its date, link and cover", ids[0] == shorts[0]["id"] and all(r["at"] for r in rows)
          and rows[0]["url"] == f"https://www.youtube.com/shorts/{shorts[0]['id']}"
          and all(r["thumb"].endswith(f"/cover/{r['id']}.jpg") for r in rows), rows[:1])
    check("... complete, back to the oldest", rep.get("complete") is True and abs(rep["oldest"] - shorts[-1]["at"]) < 86400 * 1.5, rep)
    ysrv.shutdown()
finally:
    p = studio_auto._state.get("proc")
    if p:
        p.kill()

print("PASSED" if not failures else f"FAILED: {len(failures)}: " + "; ".join(failures))
sys.exit(1 if failures else 0)
