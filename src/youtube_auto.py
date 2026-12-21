"""
Upload an exported VOD to YouTube Studio for you (moved from studio_auto.py, hardening phase 6; no changes): Clip
Radar's own browser window opens YouTube Studio's upload dialog, puts the video in and types the title and
description. It stops there: audience, visibility and Publish are choices only you can make, so they're never pressed.

  upload_youtube(path, title, description, url, step, check)   {"ready", "title", "description"}; raises StudioError
  youtube_title(text)                                           a title YouTube takes (one line, no <>, 100 characters)
  YT                                                            how YouTube Studio's dialog is recognised (selectors)

The browser plumbing it shares with TikTok's upload (the window, its tabs, waiting for the page, the fingerprint of a
failed upload, one upload at a time) stays in studio_auto.py and is read here as studio_auto.<name> at call time, so
a change to one site's page can't break the other's code, and a test that swaps a plumbing name on studio_auto
reaches this code too. A test that swaps a name defined here swaps youtube_auto.<name>.
"""

from __future__ import annotations

import sys

if "studio_auto" not in sys.modules:
    # imported before studio_auto: studio_auto imports this module itself (at its end), so studio_auto is imported first
    # and this copy steps aside (the import then gives back the copy studio_auto loaded in full)
    del sys.modules[__name__]
    import studio_auto  # noqa: E402,F401

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
from typing import Callable  # noqa: E402
import cdp  # noqa: E402
import studio_auto  # noqa: E402  shared plumbing, read as studio_auto.<name> at call time


# ---------------------------------------------------------------- YouTube Studio (Export VOD)

YT_TITLE_MAX = 100            # YouTube's title limit (characters)


# How YouTube Studio's upload dialog is recognised. Each is a JavaScript expression run in the page.
YT = {
    # the hidden file box behind "Select files"
    "file": "document.querySelector('ytcp-uploads-file-picker input[type=file]') || document.querySelector('input[type=file]')",
    # Google asking you to sign in first
    "login": "location.hostname === 'accounts.google.com' || /ServiceLogin|\\/signin/i.test(location.pathname)",
    # the details step, once YouTube has the file: the title and description boxes (rich text)
    "title": ("document.querySelector('#title-textarea #textbox') || document.querySelector('ytcp-video-title [contenteditable=true]')"
              " || document.querySelector('[contenteditable=true][aria-label*=title i]')"),
    "description": ("document.querySelector('#description-textarea #textbox')"
                    " || document.querySelector('ytcp-video-description [contenteditable=true]')"
                    " || document.querySelector('[contenteditable=true][aria-label*=viewers i]')"),
}
# 5.19.0: the title box, never the description's. The title was typed into the description box (one of the title's
# ways in found it) and the title kept the name YouTube gives a video from its file. The title is the first text box
# of the details step; the description's own box is never taken for it.
TITLE_BOX = ("(() => { const d = " + YT["description"] + "; "
             "const all = [" + YT["title"].replace(" || ", ", ") + ", "
             "...document.querySelectorAll('ytcp-uploads-dialog [contenteditable=true], #textbox[contenteditable=true]')]; "
             "return all.find(e => e && e !== d) || null })()")
TITLE_SETTLE = 3            # times the title is looked at again after the description: YouTube may put the file's name back
# 5.1: the rest of the dialog, for a clip uploaded with Settings › YouTube's choices. Kept apart from YT because the
# saved fingerprint of YouTube's real page (tests/assets/studio_fingerprints/2026-11-17-youtube.json) was taken before
# these were looked for: a fingerprint records both (studio_auto._site_selectors), and the next one saved on the owner's
# PC (scripts/studio_check.py --site youtube) checks them against YouTube itself.
def _dialog_control(selector: str) -> str:
    """The active instance of a Studio control; old steps can leave hidden duplicates in the DOM."""
    return (f"[...document.querySelectorAll({json.dumps(selector)})].find(e => e.getClientRects().length "
            "&& getComputedStyle(e).visibility === 'visible') || null")


def _radio_control(name: str) -> str:
    return _dialog_control(f"tp-yt-paper-radio-button[name={name}], ytcp-radio-button[name={name}], "
                           f"[role=radio][name={name}], #{name.lower()}-radio-button")


YT_DIALOG = {
    "kids_no": _radio_control("VIDEO_MADE_FOR_KIDS_NOT_MFK"),
    "kids_yes": _radio_control("VIDEO_MADE_FOR_KIDS_MFK"),
    "more": "document.querySelector('#toggle-button')",                       # "Show more", where the tags are
    "tags": ("document.querySelector('#tags-container input') || document.querySelector('ytcp-free-text-chip-bar input')"
             " || document.querySelector('input[aria-label*=tags i]')"),
    "next": _dialog_control("#next-button, ytcp-button[aria-label=Next], button[aria-label=Next]"),
    "visibility": _radio_control("PUBLIC"),
    "done": _dialog_control("#done-button, ytcp-button[aria-label=Publish], ytcp-button[aria-label=Save], button[aria-label=Publish], button[aria-label=Save]"),
    # A vanished wizard can mean navigation, rejection or a closed draft, not publication.
    # Require a dedicated confirmation dialog rather than the absence of any control.
    "published": ("document.querySelector('ytcp-video-share-dialog') || document.querySelector('ytcp-uploads-still-processing-dialog')"
                  " || [...document.querySelectorAll('ytcp-toast, tp-yt-paper-toast, [role=status], ytcp-dialog, [role=dialog]')]"
                  ".find(e => e.getClientRects().length && !e.closest('ytcp-uploads-dialog') && "
                  "/^(?:your )?video (?:has been |was |is )?(?:published|scheduled)(?:[.!\\s]|$)/i.test((e.innerText || '').trim()))"),
}
# 5.33.0: pressing Publish (or Schedule) while YouTube is still running its copyright checks brings up "We're still
# checking your content" with Go back and Publish anyway: it sat there, and the upload ended "YouTube didn't say it's out".
# With Press Post for me on, Publish anyway is pressed (you chose to publish). Found by its element, else by a shown
# dialog that says it's still checking; its button by id, else by its words. Kept apart from YT_DIALOG as YT_LINK is.
_CHECKS_WORDS = "still checking|weiterhin|todavía|toujours en cours|ancora|ainda|nog steeds|まだ|仍在|여전히"
YT_CHECKS = {
    # never the upload dialog itself, whose Checks step also says it's checking
    # shown: it or something in it takes up room (YouTube's own elements can be display: contents, or kept once closed)
    "checks_dialog": ("((shown => [...document.querySelectorAll('ytcp-prechecks-warning-dialog')].find(shown) || [...document."
                      "querySelectorAll('tp-yt-paper-dialog, ytcp-dialog, [role=dialog]')].find(d => shown(d) && "
                      "!d.closest('ytcp-uploads-dialog') && !d.querySelector('ytcp-uploads-dialog, #done-button') && "
                      "new RegExp('" + _CHECKS_WORDS + "', 'i').test(d.innerText || '')))(function shown(e) { "
                      "return e.getClientRects().length > 0 || [...e.children].some(shown) }) || null)"),
}
YT_CHECKS["publish_anyway"] = (
    "(d => !d ? null : ((d.matches('ytcp-prechecks-warning-dialog') && d.querySelector('#publish-button, #primary-action-button, "
    "#confirm-button')) || [...d.querySelectorAll('button, ytcp-button, tp-yt-paper-button, [role=button]')].find(b => "
    "/anyway|trotzdem|de todos modos|quand même|comunque|mesmo assim|toch|このまま|仍然|그래도/i.test(b.innerText || "
    "b.getAttribute('aria-label') || '')) || null))(" + YT_CHECKS["checks_dialog"] + ")")
CHECKS_WAIT = 60             # seconds after Publish for YouTube to say it's out, or to ask about its checks
VISIBILITY = {"public": "PUBLIC", "unlisted": "UNLISTED", "private": "PRIVATE"}
# 5.13.0 (scheduled posting, phase B): the visibility step's Schedule, a date and a time. GUESSES until checked against
# YouTube Studio on a signed-in PC (a failed scheduled upload records a fingerprint with them): Who posts it starts on
# Clip Radar, and anything that doesn't match falls back to Clip Radar publishing it at the time.
YT_SCHEDULE = {
    "schedule_option": ("document.querySelector('#schedule-radio-button, tp-yt-paper-radio-button[name=SCHEDULE], "
                        "ytcp-video-visibility-select #second-container-expand-button')"),
    "schedule_date": "document.querySelector('#datepicker-trigger input, ytcp-date-picker input, #datepicker-trigger tp-yt-paper-input input')",
    "schedule_time": "document.querySelector('#time-of-day-container input, #time-of-day-trigger input, ytcp-time-of-day-picker input')",
    "schedule_button": "document.querySelector('#done-button')",
}
# 5.9.0 (docs/plans/learning-from-views.md): the new video's link, which the details step shows next to the preview as
# soon as the file is in (before Publish). Kept apart from YT for the same reason as YT_DIALOG.
YT_LINK = {
    # the link's span was .video-url-fadeable, then (2026-11-30) .ytcpVideoInfoVideoUrlFadeable: matched by its stem
    "link": ("document.querySelector('ytcp-video-info a[href*=youtu]')"
             " || document.querySelector('[class*=VideoUrlFadeable] a[href*=youtu], .video-url-fadeable a[href*=youtu]')"
             " || [...document.querySelectorAll('ytcp-uploads-dialog a, ytcp-video-info a, ytcp-video-upload-dialog a, ytcp-video-share-dialog a, ytcp-uploads-still-processing-dialog a')].find(a => /youtu\\.be\\/|youtube\\.com\\/(shorts|watch|video)/.test(a.href))"),
}
LINK_WAIT = 10               # seconds the link gets to show after the title box
NEXT_WAIT = 60               # seconds Next has, in all, to get to the visibility step (it was 4 presses, 6 s each)
NEXT_EVERY = 0.5             # after a Next, how long the visibility step gets to show before Next is pressed again
# 6.6.5: a Studio tab that was given a video keeps sending it after the dialog is done (Publish doesn't wait for the
# upload). Opening the upload page again in that tab cancelled it: the next upload uses another tab until this one has
# had time to send the file, at a slow 1 MB/s plus 5 minutes.
SENDING_BPS = 1_000_000
SENDING_MARGIN = 300
_sending: dict = {}          # a tab's target id -> time.time() until which it may still be sending a video
OPEN_TRIES = 3               # tries to get a working Studio tab before the video is put in (never after)
LANGUAGE_TRIES = 3           # times the Video language is chosen before English is left for you


def video_link(page: cdp.Page, check: Callable[[], None], seconds: float = LINK_WAIT) -> str:
    """The uploading video's link from the dialog ('' if it isn't shown in time). Only reads the page."""
    if seconds and not studio_auto._wait(page, YT_LINK["link"], seconds, check, every=0.5):
        return ""
    try:
        # Some Studio builds show the address in a read-only field or plain text beside Copy link.
        candidates = (f"(() => {{ const link = {YT_LINK['link']}; "
                      "const fields = [...document.querySelectorAll('ytcp-video-info, ytcp-video-share-dialog, "
                      "ytcp-uploads-still-processing-dialog, [class*=VideoUrlFadeable], #video-url')]; "
                      "return [link?.href, ...fields.flatMap(e => [e.innerText, e.value, "
                      "...Array.from(e.querySelectorAll('input, a[href]'), f => f.value || f.href)])].filter(Boolean) })()")
        values = page.eval(candidates, timeout=10) or []
        # Only accept a concrete video ID; a channel, help or upload-page URL is not this post.
        pattern = re.compile(r"https?://(?:(?:www\.)?youtube\.com/(?:shorts/|watch\?v=)|youtu\.be/|studio\.youtube\.com/video/)[\w-]{11}(?:/edit)?(?=[^\w-]|$)", re.I)
        for value in values:
            m = pattern.search(str(value))
            if m:
                return m.group(0)
        return ""
    except cdp.CDPError:
        return ""


def youtube_title(text: str) -> str:
    """A title YouTube takes: one line, no angle brackets (YouTube refuses them), at most 100 characters."""
    t = re.sub(r"\s+", " ", (text or "").replace("<", "").replace(">", "")).strip()
    return t[:YT_TITLE_MAX].rstrip()


def _still_sending(target_id: str) -> bool:
    """6.6.5: whether that tab may still be sending a video it was given. Forgets tabs whose time is up."""
    now = time.time()
    for k in [k for k, until in _sending.items() if until <= now]:
        _sending.pop(k, None)
    return bool(target_id) and target_id in _sending


def _mark_sending(page: cdp.Page, path: str) -> None:
    """6.6.5: the tab was given this video: leave it alone until it has had time to send it."""
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    if page is not None and page.id:
        _sending[page.id] = time.time() + size / SENDING_BPS + SENDING_MARGIN


def _yt_tab(port: int, url: str) -> tuple:
    """(a tab for YouTube's upload page, whether it was just opened on it). A tab already on YouTube Studio (or on
    `url`) is used again unless it may still be sending an earlier video (6.6.5): opening the upload page there would
    cancel that upload. The TikTok tab is left alone."""
    for t in cdp.targets(port):
        u = t.get("url", "")
        if t.get("type") == "page" and t.get("webSocketDebuggerUrl") and not _still_sending(t.get("id", "")) and (
                u.startswith("https://studio.youtube.com") or u.startswith(re.sub(r"[?#].*$", "", url))):
            return cdp.Page(t["webSocketDebuggerUrl"], t.get("id", "")), False
    t = cdp.new_tab(port, url)
    return cdp.Page(t["webSocketDebuggerUrl"], t.get("id", "")), True


def _yt_put(page: cdp.Page, box: str, text: str) -> bool:
    """Replace what's in one of YouTube's rich text boxes with text. True when the box then says it."""
    want = studio_auto._caption_words(text)
    for _ in range(2):
        ok = page.eval(f"(() => {{ const e = {box}; if (!e) return false; e.focus(); const r = document.createRange(); "
                       "r.selectNodeContents(e); const s = getSelection(); s.removeAllRanges(); s.addRange(r); return true })()",
                       timeout=10)
        if not ok:
            return False
        page.call("Input.insertText", text=text)
        end = time.monotonic() + 0.6
        while True:
            if studio_auto._caption_words(page.eval(f"(({box}) || {{}}).innerText || ''", timeout=10) or "") == want:
                return True
            if time.monotonic() >= end:
                break
            time.sleep(0.1)
    return False


def _keep_title(page: cdp.Page, title: str, check: Callable[[], None], wait: float = 0.5) -> bool:
    """5.19.0: the title still says what was typed once the description is in. YouTube names a new video after its file
    while it reads it, sometimes after the title was typed: that name is replaced again. True when the title is right."""
    want = studio_auto._caption_words(title)
    ok = False
    for _ in range(TITLE_SETTLE):
        check()
        time.sleep(wait)
        ok = studio_auto._caption_words(page.eval(f"(({TITLE_BOX}) || {{}}).innerText || ''", timeout=10) or "") == want
        if not ok:
            ok = _yt_put(page, TITLE_BOX, title)
    return ok


def _click(page: cdp.Page, what: str) -> bool:
    return studio_auto._click_ready(page, what, lambda: None, 0)


def _picked(what: str) -> str:
    """JavaScript: whether YouTube's radio button `what` is the one chosen (a paper radio button says so in aria-checked
    and its checked attribute)."""
    return (f"(e => !!e && (e.getAttribute('aria-checked') === 'true' || e.hasAttribute('checked') || e.checked === true))"
            f"({what})")


def _pick(page: cdp.Page, what: str, check: Callable[[], None]) -> bool:
    """5.8.2: choose one of YouTube's radio buttons, and only say so once the page shows it chosen. A click YouTube
    didn't take (the page still busy with the file) is tried again, three times at most."""
    for _ in range(3):
        if page.eval(_picked(what), timeout=10):
            return True
        if not studio_auto._click_ready(page, what, check, 4):
            return False
        if studio_auto._wait(page, _picked(what), 2, check):
            return True
    return False


def _out_or_anyway(page: cdp.Page, check: Callable[[], None], out: dict, seconds: float = 0.0) -> bool:
    """5.33.0: after Publish or Schedule was pressed: wait for YouTube to say it's out. When it asks first ("We're still
    checking your content"), Publish anyway is pressed (once; out["anyway"] says so) and the wait goes on. True once out."""
    done = YT_DIALOG["published"]
    seconds = seconds or CHECKS_WAIT
    end = time.time() + seconds
    while time.time() < end:
        check()
        if not out.get("anyway") and page.eval(f"!!({YT_CHECKS['checks_dialog']})", timeout=10):
            if _click(page, YT_CHECKS["publish_anyway"]):
                out["anyway"] = True
                end = max(end, time.time() + seconds)        # the checks' dialog took some of it: the full wait again
            time.sleep(0.5)
            continue
        if page.eval(f"!!({done}) && !({YT_CHECKS['checks_dialog']})", timeout=10):
            return True
        time.sleep(0.5)
    return False


def _submit(page: cdp.Page, button: str, check: Callable, out: dict) -> bool:
    """Losing the connection after a final click is never a reason to start another upload."""
    try:
        if not studio_auto._click_ready(page, button, check, 60):
            return False
        out["pressed"] = True
        return _out_or_anyway(page, check, out)
    except (cdp.CDPError, OSError):
        raise studio_auto.StudioError("publish", "Lost contact with YouTube during submission. "
                                      "Check YouTube Studio before trying again to avoid a duplicate.") from None


def _set_english(page: cdp.Page, step: Callable, check: Callable) -> str:
    """Video language set to English: "en" once the picker shows it, else "". 6.6.5: tried LANGUAGE_TRIES times, and
    "Show more" is pressed only while it's closed (pressing it again closed the picker, and the upload waited for you)."""
    step("Setting the video language to English")
    language = ("[...document.querySelectorAll('ytcp-dropdown-trigger, [role=combobox], button[aria-haspopup=listbox]')]"
                ".find(e => e.getClientRects().length && "
                "(e.closest('ytcp-video-language-select, #video-language, #video-language-dropdown, #video-language-select') || "
                "/^video language$/i.test(e.getAttribute('aria-label') || e.getAttribute('label') || '')))")
    selected = (f"((e) => !!e && [e.textContent, e.getAttribute('aria-valuetext'), e.getAttribute('value')]"
                f".some(v => /^(?:video language\\s*:?\\s*)?(?:english(?:\\s*\\([^)]*\\))?|en)$/i.test((v || '').trim())))({language})")
    english = ("[...document.querySelectorAll('tp-yt-paper-item, ytcp-text-menu-item, [role=option]')]"
               ".filter(e => e.getClientRects().length)"
               ".sort((a,b) => (b.textContent.trim() === 'English') - (a.textContent.trim() === 'English'))"
               ".find(e => e.getAttribute('value') === 'en' || /^English(?:\\s*\\([^)]*\\))?$/.test(e.textContent.trim()))")
    # Show more is open when the tags box (in the same section) can be seen
    more_open = studio_auto._shown(YT_DIALOG["tags"])
    for _ in range(LANGUAGE_TRIES):
        check()
        if not page.eval(f"!!({language})", timeout=5) and not page.eval(more_open, timeout=5):
            _click(page, YT_DIALOG["more"])
        if not studio_auto._wait(page, studio_auto._shown(language), 4, check):
            continue
        if page.eval(selected, timeout=5):
            return "en"
        if studio_auto._click_ready(page, language, check, 2) and studio_auto._click_ready(page, english, check, 4) \
                and studio_auto._wait(page, selected, 3, check):
            return "en"
        try:
            page.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
            page.call("Input.dispatchKeyEvent", type="keyUp", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        except cdp.CDPError:
            pass                                # a list left open closes when the next try clicks the picker
        time.sleep(0.5)
    return ""


def _finish(page: cdp.Page, opts: dict, step: Callable[[str], None], check: Callable[[], None]) -> dict:
    """5.1, for a clip: the rest of the dialog as Settings › YouTube has it. Who it's for (made for kids or not),
    the tags, then Next to the visibility step, where public, unlisted or private is picked, and Publish pressed
    only when "Publish for me" is on. Any part YouTube's page doesn't show is left for you, never guessed at:
    {"audience", "tags", "visibility", "published": done?, "left": what's left to do in the window, "url": the link}."""
    out = {"audience": False, "tags": False, "visibility": False, "published": False, "left": "", "url": ""}
    step("Setting who it's for")
    audience = YT_DIALOG["kids_yes" if opts.get("kids") else "kids_no"]
    if studio_auto._wait(page, studio_auto._enabled(audience), 15, check):
        out["audience"] = _pick(page, audience, check)
    tags = [x.strip() for x in str(opts.get("tags") or "").split(",") if x.strip()]
    if tags:
        step("Adding the tags")
        shown = f"(e => !!e && e.offsetParent !== null)({YT_DIALOG['tags']})"      # behind "Show more" until it's pressed
        if not page.eval(shown, timeout=10):
            _click(page, YT_DIALOG["more"])
            studio_auto._wait(page, shown, 5, check)
        if page.eval(f"(() => {{ const e = {YT_DIALOG['tags']}; if (!e) return false; e.focus(); return true }})()", timeout=10):
            page.call("Input.insertText", text=", ".join(tags)[:500] + ",")
            out["tags"] = True
    out["language"] = _set_english(page, step, check)
    if opts.get("require_english") and not out["language"]:
        out["left"] = "YouTube did not confirm English. Set Video language in the Details step before continuing."
        return out
    # The optional link can appear during the wizard. Never hold up an upload waiting for it.
    out["url"] = video_link(page, check, seconds=0)
    step("Going to the visibility step")
    visibility = studio_auto._shown(YT_DIALOG["visibility"])
    end = time.monotonic() + NEXT_WAIT
    while time.monotonic() < end:
        check()
        if page.eval(visibility, timeout=10):
            break
        if not out["url"]:
            out["url"] = video_link(page, check, seconds=0)
        # Next can be disabled or replaced between steps. Never click a hidden step.
        _click(page, YT_DIALOG["next"])
        if studio_auto._wait(page, visibility, NEXT_EVERY, check, every=0.1):
            break
    if not out["url"]:
        out["url"] = video_link(page, check, seconds=0)
    if opts.get("schedule_at"):
        # 5.13.0: YouTube's own schedule instead of publishing now; set and read back before anything final is pressed
        if not page.eval(f"({visibility}) || ({studio_auto._shown(YT_SCHEDULE['schedule_option'])})", timeout=10):
            raise studio_auto.ScheduleRefused("the visibility step didn't show")
        if not out["audience"]:
            # as for Publish: YouTube won't schedule a video until it's told who it's for (it would stay a draft)
            raise studio_auto.ScheduleRefused("YouTube didn't take who it's for")
        step("Setting YouTube's schedule")
        lang = str(page.eval("document.documentElement.lang || navigator.language || ''", timeout=10) or "")
        shown = studio_auto.set_schedule(page, str(opts["schedule_at"]), YT_SCHEDULE, check, lang)
        step("Pressing Schedule")
        out["scheduled"] = _submit(page, YT_SCHEDULE["schedule_button"], check, out)
        if not out.get("pressed"):
            raise studio_auto.ScheduleRefused("YouTube did not enable Schedule")
        out["at"] = shown
        if not out["scheduled"]:
            out["left"] = "Clip Radar pressed Schedule, but YouTube didn't say it's scheduled. Check the YouTube window."
        return out
    vis = VISIBILITY.get(str(opts.get("visibility") or "public"), "PUBLIC")
    if page.eval(visibility, timeout=10):
        out["visibility"] = _pick(page, _radio_control(vis), check)
    if not out["visibility"]:
        out["left"] = "Choose who can see it and publish it in the YouTube window."
        return out
    if not opts.get("publish"):
        out["left"] = "Press Publish (or Save) in the YouTube window."
        return out
    if not out["audience"]:
        # 5.8.2: YouTube won't publish a video until it's told who it's for, and pressing Publish then leaves a draft
        out["left"] = ("YouTube didn't take who it's for, so it isn't published yet. Choose \"No, it's not made for kids\" "
                       "and press Publish in the YouTube window.")
        return out
    step("Publishing")
    if _submit(page, YT_DIALOG["done"], check, out):
        out["published"] = True
    elif not out.get("pressed"):
        out["left"] = "YouTube did not enable Publish. Check the upload in the YouTube window."
    else:
        out["left"] = "Clip Radar pressed Publish, but YouTube didn't say it's out. Check the YouTube window."
    return out


def _upload_picker(page: cdp.Page, check: Callable[[], None], seconds: float) -> str:
    """Studio can land on its dashboard instead of opening the upload dialog. Use its Create menu there."""
    create = "document.querySelector('ytcp-button#create-icon, #create-icon, button[aria-label=Create]')"
    upload = ("document.querySelector('#upload-video, #upload-beta, ytcp-ve[aria-label=\"Upload videos\"]') || "
              "[...document.querySelectorAll('[role=menuitem], ytcp-text-menu-item, tp-yt-paper-item')]"
              ".find(e => /^upload videos?$/i.test((e.innerText || '').trim()))")
    found = studio_auto._first(page, {"file": YT["file"], "login": YT["login"],
                                     "create": studio_auto._shown(create)}, seconds, check)
    if found != "create":
        return found
    # A menu can already be open if Studio restored its previous tab.
    if not page.eval(studio_auto._shown(upload), timeout=5):
        if not studio_auto._click_ready(page, create, check, 4):
            return ""
    if not studio_auto._click_ready(page, upload, check, 8):
        return ""
    return studio_auto._first(page, {"file": YT["file"], "login": YT["login"]}, seconds, check)


def upload_youtube(path: str, title: str, description: str, url: str, step: Callable[[str], None],
                   check: Callable[[], None] = lambda: None, opts: dict | None = None) -> dict:
    """Drive YouTube Studio's upload dialog in Clip Radar's own browser window: the video put in, the title and
    description typed and English selected. Without opts it stays on the Details step.
    With opts (a clip, 5.1: Settings › YouTube) it goes on: who it's for, the tags, the visibility, and Publish only
    when opts["publish"]. Returns {"ready": True, "title": typed?, "description": typed?} (and what _finish did);
    raises StudioError."""
    if not os.path.isfile(path):
        e = studio_auto.StudioError("file", "The exported file isn't there any more. Export the video again first.")
        studio_auto._record_failure("youtube", e, None)
        raise e
    title = youtube_title(title)
    if not studio_auto._one_at_a_time.acquire(blocking=False):
        step("Waiting for the upload before it to finish")
        while not studio_auto._one_at_a_time.acquire(timeout=1.0):
            check()
    page = None
    file_requested = False
    try:
        step("Opening YouTube Studio")
        # A stale Studio tab can drop its DevTools connection before the upload starts.
        # Only reopen before sending the file, so a lost response cannot create a second draft.
        for attempt in range(OPEN_TRIES):
            try:
                port = studio_auto.open_browser(url)
                if attempt:
                    tab = cdp.new_tab(port, url)
                    page, fresh = cdp.Page(tab["webSocketDebuggerUrl"], tab.get("id", "")), True
                else:
                    page, fresh = _yt_tab(port, url)
                    if not fresh and not page.eval(
                            f"!!({YT['file']}) && !({studio_auto._shown(TITLE_BOX)}) && !({YT['file']}).files.length", timeout=5):
                        page.close()
                        tab = cdp.new_tab(port, url)
                        page, fresh = cdp.Page(tab["webSocketDebuggerUrl"], tab.get("id", "")), True

                def empty_picker():
                    return fresh or bool(page.eval(
                        f"!!({YT['file']}) && !({studio_auto._shown(TITLE_BOX)}) && !({YT['file']}).files.length", timeout=5))

                page = studio_auto._prepare_tab(port, page, url, check, empty_picker)
                break
            except (cdp.CDPError, OSError) as e:
                # 6.6.5: three tries (it was two), each in a new tab: nothing was sent yet, so none can make a second draft
                if attempt == OPEN_TRIES - 1 or str(e).startswith(studio_auto.PAGE_SCRIPT):
                    raise
                if page is not None:
                    page.close()
                    page = None
                check()
                step("Reopening YouTube Studio")
                time.sleep(1.0 * (attempt + 1))
        first = _upload_picker(page, check, 45)
        if first == "login":
            step("Sign in to YouTube in the window that opened. Clip Radar carries on when you're in.")
            if not studio_auto._wait(page, f"!({YT['login']})", studio_auto.LOGIN_WAIT, check, every=1.0) or \
                    _upload_picker(page, check, 45) != "file":
                raise studio_auto.StudioError("sign-in", "YouTube Studio didn't open after signing in. Sign in in Clip Radar's "
                                             "browser window, then try again.")
        elif first != "file":
            raise studio_auto.StudioError("file box", "YouTube Studio's upload box didn't appear. If YouTube is asking something in "
                                          "the window (to create a channel, for example), answer it and try again.")
        step("Putting the video in")
        file_requested = True
        _mark_sending(page, path)  # a lost reply can still mean the file went in; keep the tab safe
        if not studio_auto._attach_file(page, YT["file"], path, check):
            raise studio_auto.StudioError("file box", "Couldn't find YouTube Studio's upload box.")
        if not studio_auto._wait(page, studio_auto._shown(TITLE_BOX), 120, check):
            raise studio_auto.StudioError("details", "YouTube didn't show the title box after selecting the file. "
                                         "Check Studio for an existing draft before trying again.")
        step("Typing the title")
        typed = bool(title) and _yt_put(page, TITLE_BOX, title)
        wrote = False
        if description.strip():
            step("Typing the description")
            if studio_auto._wait(page, studio_auto._shown(YT["description"]), 5, check):
                wrote = _yt_put(page, YT["description"], description.strip())
        if title:
            typed = _keep_title(page, title, check)
        if (title and not typed) or (description.strip() and not wrote):
            raise studio_auto.StudioError("details", "YouTube did not keep the title or description. Check the draft in Studio.")
        # 5.9.0: a clip's link, to read its views later (5.14.0: read in _finish, once the details are set)
        initial_link = video_link(page, check, seconds=0)
        rest = _finish(page, opts, step, check) if opts is not None else {"language": _set_english(page, step, check), "url": video_link(page, check, seconds=0)}
        # Studio was brought forward before selecting the file. A closed tab at this point
        # does not invalidate a confirmed publish.
        rest["url"] = rest.get("url") or initial_link or video_link(page, check, seconds=0)
        return dict({"ready": True, "title": typed, "description": wrote}, **rest)
    except studio_auto.StudioError as e:
        studio_auto._record_failure("youtube", e, studio_auto.fingerprint(page, "youtube", private=(title, description, path)) if page else None)
        raise
    except studio_auto.ScheduleRefused as e:
        # 5.13.0: recorded like a failed step, with what the page looked like (which schedule box was missing)
        studio_auto._record_failure("youtube", studio_auto.StudioError("schedule box", f"YouTube's schedule: {e.why}"),
                                    studio_auto.fingerprint(page, "youtube", private=(title, description, path)) if page else None)
        raise
    except (cdp.CDPError, OSError) as e:
        if str(e).startswith(studio_auto.PAGE_SCRIPT):
            err = studio_auto.StudioError("details", "YouTube Studio's page didn't respond as expected. YouTube may have changed "
                                         "the page: finish it in the YouTube window.")
            studio_auto._record_failure("youtube", err, studio_auto.fingerprint(page, "youtube", private=(title, description, path)) if page else None)
            raise err from None
        if file_requested:
            err = studio_auto.StudioError("details", "Lost contact with YouTube Studio after selecting the video. "
                                          "Check Studio for the draft before uploading again.")
        else:
            err = studio_auto.StudioError("browser", f"Lost Clip Radar's browser window ({e}). Try again.")
        studio_auto._record_failure("youtube", err, None)
        raise err from None
    finally:
        if page is not None:
            page.close()
        studio_auto._one_at_a_time.release()
