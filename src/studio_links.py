"""
Results › Find links in TikTok Studio / YouTube Studio (5.16.0): Clip Radar reads the list of your posts in its own
Studio window, where you're already signed in to upload, and takes the links from there.

The public profile (performance.find_links) is read without signing in, so TikTok often refuses it or leaves the time
out, and it only shows the newest 15. Studio's own list doesn't have those limits, and it has the posts made before
Clip Radar kept links (5.9.0) too. It opens a tab of its own in that window, scrolls the list, reads each post's link,
caption and time, and closes the tab. It never clicks a post, never changes anything, and waits for an upload in that
window to finish first.

What's read is handed to performance.from_studio, which links the clips waiting for theirs and adds your older posts.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Callable

import cdp
import studio_auto

MOST = 3000                   # posts read from the list, newest first. 5.20.0: the whole account (it was the newest 60)
READ_FOR = 15 * 60            # seconds the list gets to load and scroll at most (it was 45: a big account was cut short)
STILL = 6                     # scrolls in a row that load nothing new before the list counts as read to its end
TT_LIST = "https://www.tiktok.com/tiktokstudio/content"
YT_HOME = "https://studio.youtube.com/"

# every post link on the page, with the text around it (its caption) and, on YouTube, its row's date. TikTok: links to
# /@you/video/<id>. YouTube Studio: links to /video/<id>/… inside a row (ytcp-video-row), its title in #video-title
LIST_JS = {
    "tiktok": r"""(() => { const out = [], seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/video/"]')) {
    const m = a.href.match(/\/video\/(\d{8,25})/); if (!m || seen.has(m[1])) continue; seen.add(m[1]);
    let e = a, t = ''; for (let i = 0; i < 6 && e; i++) { t = e.innerText || ''; if (t.length > 12) break; e = e.parentElement }
    out.push({id: m[1], href: a.href, text: t.slice(0, 600)}) }
  return out })()""",
    "youtube": r"""(() => { const out = [], seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/video/"]')) {
    const m = a.href.match(/\/video\/([\w-]{11})(?:[\/?#]|$)/); if (!m || seen.has(m[1])) continue; seen.add(m[1]);
    const row = a.closest('ytcp-video-row') || a.closest('[role=row]') || a.parentElement;
    const title = ((row && row.querySelector('#video-title')) || a).innerText || '';
    const cell = row && row.querySelector('.tablecell-date, [class*=date i]');
    const when = cell ? (cell.innerText || '').split('\n')[0].trim() : '';
    const ms = when ? Date.parse(when) : NaN;
    out.push({id: m[1], href: a.href, text: title.slice(0, 600), at: isNaN(ms) ? null : ms / 1000}) }
  return out })()""",
}
# scrolls the list to its last post, so the page loads the next ones
SCROLL_JS = r"""(() => { const a = [...document.querySelectorAll('a[href*="/video/"]')].pop();
  if (a) a.scrollIntoView({block: 'end'}); window.scrollBy(0, 2000); return !!a })()"""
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
    """The posts the page listed, as [{id, url, caption, at}] (at: when it was posted, or None), newest first."""
    out = []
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
        out.append({"id": vid, "url": url, "caption": re.sub(r"\s+", " ", str(r.get("text") or "")).strip()[:300],
                    "at": float(at) if at else None})
    if platform == "tiktok":
        out.sort(key=lambda x: -(x["at"] or 0))
    return out


def _tab(port: int, url: str) -> cdp.Page:
    t = cdp.new_tab(port, url)
    return cdp.Page(t["webSocketDebuggerUrl"], t.get("id", ""))


def _close(port: int, page: cdp.Page) -> None:
    try:
        page.call("Page.close", timeout=5)
    except cdp.CDPError:
        pass
    page.close()


def read_list(platform: str, step: Callable[[str], None] = lambda s: None, check: Callable[[], None] = lambda: None,
              most: int = MOST) -> list:
    """Your posts on platform from its Studio, newest first, read in Clip Radar's window: the whole list (5.20.0), up
    to most, scrolled until it stops loading more. Raises studio_auto.StudioError
    (NotSignedIn when Studio wants you to sign in first: the tab is left open on that page for you)."""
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
                studio_auto._navigate(page, f"https://studio.youtube.com/channel/{chan}/videos/short", check)
                studio_auto._wait(page, "!!document.querySelector('a[href*=\"/video/\"]')", 30, check, every=0.5)
            elif found != "list":
                studio_auto._wait(page, "!!document.querySelector('a[href*=\"/video/\"]')", 20, check, every=0.5)
            step(f"Reading your posts in {SITE[platform]}")
            rows: list = []
            end, still = time.time() + READ_FOR, 0
            while time.time() < end:
                check()
                try:
                    got = rows_of(platform, page.eval(LIST_JS[platform], timeout=15))
                except cdp.CDPError:
                    got = rows
                if len(got) > len(rows):
                    rows, still = got, 0
                    step(f"Reading your posts in {SITE[platform]}: {len(rows)} so far")
                else:
                    still += 1
                if len(rows) >= most or still >= STILL:
                    break
                try:
                    page.eval(SCROLL_JS, timeout=10)
                except cdp.CDPError:
                    pass
                time.sleep(1.2)
            return rows[:most]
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


def start(platform: str, finish: Callable[[str, list], dict]) -> bool:
    """Read platform's Studio list in the background and hand the rows to finish(platform, rows) (its answer is the
    result Results shows). False when one is already going for that platform."""
    with _lock:
        cur = _jobs.get(platform) or {}
        if cur.get("running"):
            return False
        _jobs[platform] = {"running": True, "step": "Starting", "at": time.time()}

    def step(s: str):
        with _lock:
            _jobs[platform]["step"] = s

    def run():
        res: dict = {"running": False, "at": time.time()}
        try:
            rows = read_list(platform, step)
            res["result"] = dict(finish(platform, rows), read=len(rows))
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
            _jobs[platform] = res
    threading.Thread(target=run, name=f"studio-links-{platform}", daemon=True).start()
    return True
