"""
Results › Find links in TikTok Studio / YouTube Studio (5.16.0): Clip Radar reads the list of your posts in its own
Studio window, where you're already signed in to upload, and takes the links from there.

The public profile (performance.find_links) is read without signing in, so TikTok often refuses it or leaves the time
out, and it only shows the newest 15. Studio's own list doesn't have those limits, and it has the posts made before
Clip Radar kept links (5.9.0) too. It opens a tab of its own in that window, scrolls the list, reads each post's link,
caption and time, and closes the tab. It never clicks a post, never changes anything, and waits for an upload in that
window to finish first.

5.24.0: TikTok's list is virtualised (only about 30 rows are in the page at once), so the posts are added up as the
list scrolls past them, a part of a screen at a time, until its bottom stops loading more; YouTube's comes in pages, 50
rows each, read with Next page. Each row's cover image is kept too (performance.fill_thumbs saves it).

What's read is handed to performance.from_studio, which links the clips waiting for theirs and adds your older posts.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Callable, Optional

import cdp
import studio_auto

MOST = 3000                   # posts read from the list, newest first. 5.20.0: the whole account (it was the newest 60)
READ_FOR = 20 * 60            # seconds the whole read gets at most (5.24.0: 20 min; 900 TikTok posts take about 3)
END_QUIET = 8.0               # seconds at the list's bottom with nothing new before it counts as read to its end
STUCK = 60.0                  # seconds of scrolling with nothing new, away from the bottom, before it gives up
STEP = 0.8                    # 5.24.0: how far one scroll goes, in screens of the list: less than one, so no row is skipped
PAUSE = (0.25, 0.8)           # seconds between two reads: when the last one found new posts, when it didn't
TT_LIST = "https://www.tiktok.com/tiktokstudio/content"
YT_HOME = "https://studio.youtube.com/"

# 5.24.0: TikTok Studio's list is virtualised: only the rows near the screen are in the page (about 30), and the rest are
# dropped as they scroll away. So each read takes what's there now, and read_list adds them up across reads.
# LIST_JS: {rows: every post link on the page with the text around it (its caption), its cover image and, on YouTube,
# its row's date; top, height, screen: where the list is scrolled to; end: an "end of the list" note is showing}.
# TikTok: links to /@you/video/<id>. YouTube Studio: links to /video/<id>/… inside a row (ytcp-video-row), its title in
# #video-title. The list's own scrolling box is the nearest one around the links that scrolls (else the page).
_SCROLLER = r"""const box = (() => { const o = window.__crList;
    if (o && o.isConnected && o.scrollHeight > o.clientHeight) return o;
    const a = document.querySelector('a[href*="/video/"]');
    for (let e = a && a.parentElement; e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (/(auto|scroll|overlay)/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 4) return window.__crList = e }
    return document.scrollingElement || document.documentElement })();"""
_COVER = r"""const cover = e => { if (!e) return '';
    for (const i of e.querySelectorAll('img')) { const u = i.currentSrc || i.src || ''; if (/^https?:/.test(u)) return u }
    for (const x of e.querySelectorAll('[style*="background-image"]')) { const m = /url\(["']?(https?:[^"')]+)/.exec(x.style.backgroundImage); if (m) return m[1] }
    return '' };"""
_WHERE = r"""const end = !!document.querySelector('[data-e2e*="no-more" i], [class*="no-more" i], [class*="NoMore"]');
  return {rows: out, top: box.scrollTop, height: box.scrollHeight, screen: box.clientHeight, end} })()"""
LIST_JS = {
    "tiktok": r"""(() => { const out = [], seen = new Set(); """ + _SCROLLER + _COVER + r"""
  for (const a of document.querySelectorAll('a[href*="/video/"]')) {
    const m = a.href.match(/\/video\/(\d{8,25})/); if (!m || seen.has(m[1])) continue; seen.add(m[1]);
    let e = a, t = ''; for (let i = 0; i < 6 && e; i++) { t = e.innerText || ''; if (t.length > 12) break; e = e.parentElement }
    // 5.28.0: the whole row too (the widest box with only this post in it), for its status: a violation, not on For You
    let row = e; for (let i = 0; i < 8 && row && row.parentElement; i++) { const p = row.parentElement;
      const ids = new Set([...p.querySelectorAll('a[href*="/video/"]')].map(x => (x.href.match(/\/video\/(\d{8,25})/) || [])[1]));
      if (ids.size > 1) break; row = p }
    out.push({id: m[1], href: a.href, text: t.slice(0, 600), all: ((row && row.innerText) || t).slice(0, 800), thumb: cover(a) || cover(e)}) }
  """ + _WHERE,
    "youtube": r"""(() => { const out = [], seen = new Set(); """ + _SCROLLER + _COVER + r"""
  for (const a of document.querySelectorAll('a[href*="/video/"]')) {
    const m = a.href.match(/\/video\/([\w-]{11})(?:[\/?#]|$)/); if (!m || seen.has(m[1])) continue; seen.add(m[1]);
    const row = a.closest('ytcp-video-row') || a.closest('[role=row]') || a.parentElement;
    const title = ((row && row.querySelector('#video-title')) || a).innerText || '';
    const cell = row && row.querySelector('.tablecell-date, [class*=date i]');
    const when = cell ? (cell.innerText || '').split('\n')[0].trim() : '';
    const ms = when ? Date.parse(when) : NaN;
    // 6.8.0: the video's length, the "1:02:03" on its thumbnail (long-form videos are matched by title and length)
    let len = ''; for (const e of (row ? row.querySelectorAll('*') : [])) { if (e.children.length) continue;
      const t = (e.textContent || '').trim(); if (/^\d{1,2}(?::\d{2}){1,2}$/.test(t)) { len = t; break } }
    out.push({id: m[1], href: a.href, text: title.slice(0, 600), at: isNaN(ms) ? null : ms / 1000, thumb: cover(row), len}) }
  """ + _WHERE,
}
# 5.24.0: scrolls the list's own box by part of a screen (STEP), so the rows in between are on screen at some read.
# Before, it jumped to the last link and 2000 px past it (the page, not the list's box)
SCROLL_JS = r"""((by) => { """ + _SCROLLER + r"""
  const was = box.scrollTop; box.scrollTop = was + Math.max(120, box.clientHeight * by);
  if (box.scrollTop === was && box !== document.scrollingElement) window.scrollBy(0, Math.max(120, innerHeight * by));
  return box.scrollTop - was })(%s)"""
# YouTube Studio's footer: Rows per page (#page-size, 10, 30 or 50) and Next page (#navigate-after)
YT_PAGE_SIZE_OPEN = r"""(() => { const s = document.querySelector('ytcp-table-footer #page-size, #page-size');
  if (!s) return false; (s.querySelector('#trigger, [role=button], ytcp-dropdown-trigger') || s).click(); return true })()"""
YT_PAGE_SIZE_PICK = r"""(() => { const its = [...document.querySelectorAll('tp-yt-paper-item, [role=option]')]
    .map(e => [e, parseInt((e.innerText || '').trim(), 10)]).filter(x => x[1] > 0 && x[1] <= 500);
  if (!its.length) return 0; its.sort((a, b) => b[1] - a[1]); its[0][0].click(); return its[0][1] })()"""
YT_NEXT = r"""(() => { const b = document.querySelector('ytcp-table-footer #navigate-after, #navigate-after');
  if (!b || b.disabled || b.hasAttribute('disabled') || b.getAttribute('aria-disabled') === 'true') return false;
  b.click(); return true })()"""
YT_LAST = r"""(() => { const b = document.querySelector('ytcp-table-footer #navigate-after, #navigate-after');
  return !b || b.disabled || b.hasAttribute('disabled') || b.getAttribute('aria-disabled') === 'true' })()"""
YT_CHANNEL = r"""((location.pathname.match(/\/channel\/(UC[\w-]{20,})/) || [])[1] || '')"""
SIGNED_OUT = {
    "tiktok": studio_auto.SELECTORS["login"],
    "youtube": "/accounts\\.google\\.com/.test(location.host) || /ServiceLogin|signin/i.test(location.href)",
}
SITE = {"tiktok": "TikTok Studio", "youtube": "YouTube Studio"}


class NotSignedIn(studio_auto.StudioError):
    def __init__(self, platform: str):
        super().__init__("sign-in", f"Sign in to {SITE[platform]} in the window that opened, then press the button again.")


def rows_of(platform: str, raw) -> list:
    """The posts the page listed, as [{id, url, caption, at, thumb}] (at: when it was posted, or None; thumb: its cover
    image's address on the page, or ''), newest first. raw is what LIST_JS gave (or just its rows)."""
    out = []
    if isinstance(raw, dict):
        raw = raw.get("rows")
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict) or not r.get("id"):
            continue
        vid = str(r["id"])
        if platform == "tiktok":
            at = studio_auto.tiktok_time(vid)
            m = re.search(r"/@([\w.-]+)/video/", str(r.get("href") or ""))
            url = f"https://www.tiktok.com/@{m.group(1) if m else ''}/video/{vid}"
        else:
            at = r.get("at") if isinstance(r.get("at"), (int, float)) else None
            url = f"https://www.youtube.com/shorts/{vid}"
        thumb = str(r.get("thumb") or "")
        text = re.sub(r"\s+", " ", str(r.get("text") or "")).strip()
        # 5.28.0: status_text: the row's whole text, for what Studio says about the post (takedowns.status_of)
        whole = re.sub(r"\s+", " ", str(r.get("all") or "")).strip() or text
        out.append({"id": vid, "url": url, "caption": text[:300], "status_text": whole[:800],
                    "at": float(at) if at else None, "thumb": thumb if re.match(r"^https?://", thumb) else "",
                    "length": clock(str(r.get("len") or ""))})
    if platform == "tiktok":
        out.sort(key=lambda x: -(x["at"] or 0))
    return out


def clock(text: str) -> Optional[float]:
    """Seconds in a length written as YouTube writes it ("1:02:03", "12:05"), or None."""
    if not re.fullmatch(r"\d{1,2}(?::\d{2}){1,2}", text.strip()):
        return None
    secs = 0
    for part in text.strip().split(":"):
        secs = secs * 60 + int(part)
    return float(secs)


def _tab(port: int, url: str) -> cdp.Page:
    t = cdp.new_tab(port, url)
    return cdp.Page(t["webSocketDebuggerUrl"], t.get("id", ""))


def _close(port: int, page: cdp.Page) -> None:
    try:
        page.call("Page.close", timeout=5)
    except cdp.CDPError:
        pass
    page.close()


def month(at) -> str:
    """'Mar 2024' for a time, '' for none."""
    return time.strftime("%b %Y", time.localtime(float(at))) if at else ""


def oldest(rows: list):
    """When the oldest post read went up, or None."""
    ts = [r["at"] for r in rows if r.get("at")]
    return min(ts) if ts else None


class _Gathered:
    """5.24.0: the posts read so far, added up across reads of the list (a virtualised list only has the rows near the
    screen in the page, so one read is never the whole list). By id; the first caption, date and cover seen are kept,
    later ones only fill in what was missing."""

    def __init__(self, platform: str):
        self.platform, self.by_id, self.widest = platform, {}, 0

    def add(self, rows: list) -> int:
        self.widest = max(self.widest, len(rows))     # the most the page had at once (scripts/studio_check.py --list)
        new = 0
        for r in rows:
            old = self.by_id.get(r["id"])
            if old is None:
                self.by_id[r["id"]] = dict(r)
                new += 1
            else:
                for k in ("caption", "at", "thumb"):
                    if not old.get(k) and r.get(k):
                        old[k] = r[k]
        return new

    def rows(self) -> list:
        out = list(self.by_id.values())
        if self.platform == "tiktok" or all(r.get("at") for r in out):
            out.sort(key=lambda x: -(x["at"] or 0))       # stable: YouTube rows without a date keep the list's order
        return out

    def said(self) -> str:
        """'412 so far, back to Jul 2026'"""
        rows = list(self.by_id.values())
        back = month(oldest(rows))
        return f"{len(rows)} so far" + (f", back to {back}" if back else "")


def _read(page: cdp.Page, platform: str) -> dict:
    """One read of the list: {rows, top, height, screen, end} ({} when the page didn't answer)."""
    try:
        got = page.eval(LIST_JS[platform], timeout=15)
    except cdp.CDPError:
        return {}
    if isinstance(got, list):                     # an older page script's answer: just the rows
        got = {"rows": got}
    return got if isinstance(got, dict) else {}


def _at_bottom(where: dict) -> bool:
    if where.get("end"):
        return True
    try:
        return float(where["top"]) + float(where["screen"]) >= float(where["height"]) - 2
    except (KeyError, TypeError, ValueError):
        return False


def _scroll_list(page: cdp.Page, platform: str, step: Callable[[str], None], check: Callable[[], None], most: int,
                 until: float, got: _Gathered) -> str:
    """TikTok Studio: scroll the list to its end, a part of a screen at a time, adding up the posts as they go past.
    Returns why it stopped: '' at the end of the list, else 'time', 'cap' or 'stuck'."""
    by, last_ids = STEP, set()
    quiet = time.time()
    nudged = 0.0
    while True:
        check()
        if time.time() >= until:
            return "time"
        where = _read(page, platform)
        rows = rows_of(platform, where)
        ids = {r["id"] for r in rows}
        new = got.add(rows)
        if new:
            quiet = time.time()
            step(f"Reading your posts in {SITE[platform]}: {got.said()}")
        if len(got.by_id) >= most:
            return "cap"
        # a scroll that went past more rows than the page keeps: the ones in between were never seen. Back up a little
        # and go in smaller steps from now on
        if new and last_ids and ids and not (ids & last_ids) and by > 0.3:
            by /= 2
            last_ids = ids
            try:
                page.eval(SCROLL_JS % (-by), timeout=10)
            except cdp.CDPError:
                pass
            continue
        if ids:
            last_ids = ids
        bottom = _at_bottom(where)
        idle = time.time() - quiet
        if bottom and not new and idle >= END_QUIET:
            return ""
        if not bottom and idle >= STUCK:
            return "stuck"
        try:
            if bottom and idle >= 2 and time.time() - nudged >= 2:
                # at the bottom, waiting for the next ones: a little up and down again, for a list that loads the next
                # posts when its last row comes into view (rather than on any scroll)
                nudged = time.time()
                page.eval(SCROLL_JS % (-0.5), timeout=10)
                time.sleep(0.15)
            page.eval(SCROLL_JS % by, timeout=10)
        except cdp.CDPError:
            pass
        time.sleep(PAUSE[0] if new else PAUSE[1])


def _resized(page: cdp.Page, size: int, check: Callable[[], None], wait: float = 15.0) -> None:
    """Waits until the table has redrawn with size rows a page. YouTube keeps the old rows up meanwhile: pressing Next page
    then went on from row 51 with only the first 30 read (6.76.1, 20 videos missed on a real channel)."""
    end, last_for = time.time() + wait, 0
    while time.time() < end:
        check()
        if len(rows_of("youtube", _read(page, "youtube"))) >= size:
            return
        try:                                      # fewer videos than that: one page, for over a second (not only while it loads)
            last_for = last_for + 1 if page.eval(YT_LAST, timeout=10) else 0
        except cdp.CDPError:
            last_for = 0
        if last_for > 5:
            return
        time.sleep(0.25)


def _youtube_pages(page: cdp.Page, step: Callable[[str], None], check: Callable[[], None], most: int, until: float,
                   got: _Gathered) -> str:
    """YouTube Studio: its list comes in pages. Rows per page is set to the most it offers (50), then every page is read
    with Next page. Returns why it stopped: '' after the last page, else 'time', 'cap' or 'stuck' (also when a later page
    has more rows than the first: the first wasn't read whole)."""
    platform = "youtube"
    try:
        if page.eval(YT_PAGE_SIZE_OPEN, timeout=10):
            for _ in range(10):
                time.sleep(0.3)
                size = page.eval(YT_PAGE_SIZE_PICK, timeout=10)
                if size:
                    _resized(page, size, check)
                    break
    except cdp.CDPError:
        pass                                      # 30 a page, then
    shown, full, missed = "", 0, False
    while True:
        check()
        if time.time() >= until:
            return "time"
        # the page's rows, once the table has them (it redraws a moment after a change of page or page size)
        first, rows, end = "", [], time.time() + 20
        while time.time() < end:
            rows = rows_of(platform, _read(page, platform))
            first = rows[0]["id"] if rows else ""
            if first and first != shown:
                time.sleep(0.4)                   # the rest of the page's rows
                rows = rows_of(platform, _read(page, platform)) or rows
                break
            time.sleep(0.25)
        else:
            return "stuck" if shown else ""
        shown = first
        full = full or len(rows)
        missed = missed or len(rows) > full
        if got.add(rows):
            step(f"Reading your posts in {SITE[platform]}: {got.said()}")
        if len(got.by_id) >= most:
            return "cap"
        try:
            if not page.eval(YT_NEXT, timeout=10):
                return "stuck" if missed else ""
        except cdp.CDPError:
            return "stuck"


VIDEOS = "youtube_videos"     # 6.8.0: the job of Find YT video links: YouTube Studio's long-form Videos list


def read_list(platform: str, step: Callable[[str], None] = lambda s: None, check: Callable[[], None] = lambda: None,
              most: int = MOST, report: Optional[dict] = None, videos: bool = False) -> list:
    """Your posts on platform from its Studio, newest first, read in Clip Radar's window: the whole list (5.20.0), up
    to most. TikTok's list is scrolled to its end, YouTube's read page by page (5.24.0: the posts are added up as they
    go past; before, only the most the page held at once was kept, about 34). report, if given, is filled in with
    {complete, stopped: '' | 'time' | 'cap' | 'stuck', oldest, widest: the most posts the page
    had at once, covers: how many came with their cover image}. videos (6.8.0, YouTube only): the long-form Videos
    list instead of Shorts, read the same way (once per press, a page at a time); each row has its length and a
    watch?v= link. Raises studio_auto.StudioError
    (NotSignedIn when Studio wants you to sign in first: the tab is left open on that page for you)."""
    report = report if report is not None else {}
    if not studio_auto._one_at_a_time.acquire(blocking=False):
        step("Waiting for the upload in the Studio window to finish")
        while not studio_auto._one_at_a_time.acquire(timeout=1.0):
            check()
    try:
        step(f"Opening {SITE[platform]}")
        first = TT_LIST if platform == "tiktok" else YT_HOME
        port = studio_auto.open_browser(first)
        page = _tab(port, first)
        keep_open = False
        try:
            page.call("Page.enable")
            found = studio_auto._first(page, {"out": SIGNED_OUT[platform], "list": "!!document.querySelector('a[href*=\"/video/\"]')",
                                              "chan": f"!!{YT_CHANNEL}" if platform == "youtube" else "false"}, 40, check, every=0.5)
            if found == "out":
                keep_open = True
                raise NotSignedIn(platform)
            if platform == "youtube":
                chan = page.eval(YT_CHANNEL, timeout=10) or ""
                if not chan:
                    raise studio_auto.StudioError("list", "YouTube Studio didn't show your channel. Is this the right account?")
                origin = page.eval("location.origin", timeout=10) or "https://studio.youtube.com"
                studio_auto._navigate(page, f"{origin}/channel/{chan}/videos/{'upload' if videos else 'short'}", check)
                studio_auto._wait(page, "!!document.querySelector('a[href*=\"/video/\"]')", 30, check, every=0.5)
            elif found != "list":
                studio_auto._wait(page, "!!document.querySelector('a[href*=\"/video/\"]')", 20, check, every=0.5)
            step(f"Reading your posts in {SITE[platform]}")
            got = _Gathered(platform)
            until = time.time() + READ_FOR
            if platform == "tiktok":
                why = _scroll_list(page, platform, step, check, most, until, got)
            else:
                why = _youtube_pages(page, step, check, most, until, got)
            rows = got.rows()[:most]
            if videos:
                for r in rows:
                    r["url"] = f"https://www.youtube.com/watch?v={r['id']}"
            report.update(complete=not why, stopped=why, oldest=oldest(rows), widest=got.widest,
                          covers=sum(1 for r in rows if r.get("thumb")))
            return rows
        finally:
            if not keep_open:
                _close(port, page)
    except cdp.CDPError as e:
        raise studio_auto.StudioError("list", f"Lost Clip Radar's Studio window ({e}). Try again.") from None
    finally:
        studio_auto._one_at_a_time.release()


# ---------------------------------------------------------------- the background job Results starts

_jobs: dict = {}
_lock = threading.Lock()


def status() -> dict:
    """{platform: {running, step, at, result | error}} for Results."""
    with _lock:
        return {k: dict(v) for k, v in _jobs.items()}


def start(platform: str, finish: Callable[[str, list], dict], videos: bool = False) -> bool:
    """Read platform's Studio list in the background and hand the rows to finish(platform, rows) (its answer is the
    result Results shows). False when one is already going for that platform. videos (6.8.0): YouTube Studio's
    long-form Videos list, its own job (status key VIDEOS). Only a press in Results starts one: nothing reads Studio in
    the background (the plan's §5 request budget)."""
    key = VIDEOS if videos else platform
    with _lock:
        cur = _jobs.get(key) or {}
        if cur.get("running"):
            return False
        _jobs[key] = {"running": True, "step": "Starting", "at": time.time()}

    def step(s: str):
        with _lock:
            _jobs[key]["step"] = s

    def run():
        res: dict = {"running": False, "at": time.time()}
        try:
            rep: dict = {}
            rows = read_list(platform, step, report=rep, videos=videos)
            step(f"Read {len(rows)} posts" + (f", back to {month(rep.get('oldest'))}" if rep.get("oldest") else "")
                 + ": adding them")
            # 5.24.0: how far back it got, and whether it stopped before the end of the list (and why)
            res["result"] = dict(finish(platform, rows), read=len(rows), oldest=rep.get("oldest"),
                                 complete=bool(rep.get("complete", True)), stopped=rep.get("stopped", ""),
                                 most=MOST, minutes=round(READ_FOR / 60))
        except studio_auto.StudioError as e:
            res["error"] = str(e)
        except Exception as e:                       # never leave it "running"
            res["error"] = f"Couldn't read {SITE[platform]}: {e}"
            try:
                import errorlog
                errorlog.record("studio_links", str(e) or type(e).__name__, exc=e)
            except Exception:
                pass
        with _lock:
            _jobs[key] = res
    threading.Thread(target=run, name=f"studio-links-{key}", daemon=True).start()
    return True
