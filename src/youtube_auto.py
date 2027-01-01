"""
Upload an exported VOD to YouTube Studio for you (moved from studio_auto.py, hardening phase 6; no changes): Clip
Radar's own browser window opens YouTube Studio's upload dialog, puts the video in and types the title and
description. Without opts it stops there; with them (Settings › YouTube) it goes on to who it's for, the visibility and
Publish. 6.31.0: several videos go up on one Studio page, and nothing optional (the language) stops an upload.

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


_ANY_SHOWN = "(function shown(e) { return !!e && (e.getClientRects().length > 0 || [...e.children].some(shown)) })"
# 6.52.0: the upload dialog the video went into (upload_youtube keeps it), or before that the newest open one. Everything typed, picked or pressed for a
# video is looked for in it alone. Controls were taken from anywhere on the page: the dialog of the video before, or the
# video list behind it. (The whole page only when YouTube has no element of that name at all.)
WIZARD = ("(() => { const shown = " + _ANY_SHOWN + ", all = [...document.querySelectorAll('ytcp-uploads-dialog')].filter(e => shown(e)), "
          "mine = window.__clipradar_dialog; if (!mine) return all.pop() || null; if (all.includes(mine)) return mine; "
          "return all.filter(d => ![...d.querySelectorAll('ytcp-uploads-file-picker')].some(e => shown(e))).pop() || null })()")
_IN = f"({WIZARD} || (document.querySelector('ytcp-uploads-dialog') ? document.createElement('i') : document))"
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
# 6.31.0: the box you can see first. One Studio page now takes several uploads, and the dialogs of the ones before can
# stay in it, hidden: their boxes, link and "Video published" are never this video's.
DESC_BOX = ("(() => { const all = [..." + _IN + ".querySelectorAll('#description-textarea #textbox, ytcp-video-description "
            "[contenteditable=true], [contenteditable=true][aria-label*=viewers i]')]; "
            "return all.find(e => e.getClientRects().length) || all[0] || null })()")
TITLE_BOX = ("(() => { const d = " + DESC_BOX + "; "
             "const w = " + _IN + "; const all = [...w.querySelectorAll('#title-textarea #textbox'), ...w.querySelectorAll("
             "'ytcp-video-title [contenteditable=true]'), ...w.querySelectorAll('[contenteditable=true][aria-label*=title i]'), "
             "...w.querySelectorAll('[contenteditable=true]')]"
             ".filter(e => e !== d && !e.closest('#description-textarea, ytcp-video-description')); "
             "return all.find(e => e.getClientRects().length) || all[0] || null })()")
TITLE_SETTLE = 3            # times the title is looked at again after the description: YouTube may put the file's name back
# 5.1: the rest of the dialog, for a clip uploaded with Settings › YouTube's choices. Kept apart from YT because the
# saved fingerprint of YouTube's real page (tests/assets/studio_fingerprints/2026-11-17-youtube.json) was taken before
# these were looked for: a fingerprint records both (studio_auto._site_selectors), and the next one saved on the owner's
# PC (scripts/studio_check.py --site youtube) checks them against YouTube itself.
def _dialog_control(selector: str) -> str:
    """The active instance of a Studio control; old steps can leave hidden duplicates in the DOM."""
    return (f"[...{_IN}.querySelectorAll({json.dumps(selector)})].find(e => e.getClientRects().length "
            "&& getComputedStyle(e).visibility === 'visible') || null")


def _radio_control(name: str) -> str:
    return _dialog_control(f"tp-yt-paper-radio-button[name={name}], ytcp-radio-button[name={name}], "
                           f"[role=radio][name={name}], #{name.lower()}-radio-button")


YT_DIALOG = {
    "kids_no": _radio_control("VIDEO_MADE_FOR_KIDS_NOT_MFK"),
    "kids_yes": _radio_control("VIDEO_MADE_FOR_KIDS_MFK"),
    "more": _dialog_control("#toggle-button"),                                # "Show more", where the tags are
    "tags": _dialog_control("#tags-container input, ytcp-free-text-chip-bar input, input[aria-label*=tags i]"),
    "next": _dialog_control("#next-button, ytcp-button[aria-label=Next], button[aria-label=Next]"),
    "visibility": _radio_control("PUBLIC"),
    "done": _dialog_control("#done-button, ytcp-button[aria-label=Publish], ytcp-button[aria-label=Save], button[aria-label=Publish], button[aria-label=Save]"),
    # A vanished wizard can mean navigation, rejection or a closed draft, not publication.
    # Require a dedicated confirmation dialog rather than the absence of any control.
    # Shown (6.31.0): the one of the video before stays in the page once it's closed.
    "published": ("[...document.querySelectorAll('ytcp-video-share-dialog, ytcp-uploads-still-processing-dialog')].find("
                  "function shown(e) { return e.getClientRects().length > 0 || [...e.children].some(shown) })"
                  " || [...document.querySelectorAll('ytcp-toast, tp-yt-paper-toast, [role=status], ytcp-dialog, [role=dialog]')]"
                  ".find(e => e.getClientRects().length && !e.closest('ytcp-uploads-dialog') && "
                  "/^(?:your )?video (?:has been |was |is )?(?:published|scheduled|saved as (?:private|unlisted))(?:[.!\\s]|$)/i.test((e.innerText || '').trim()))"),
}
# 5.33.0: pressing Publish (or Schedule) while YouTube is still running its copyright checks brings up "We're still
# checking your content" with Go back and Publish anyway: it sat there, and the upload ended "YouTube didn't say it's out".
# With Press Post for me on, Publish anyway is pressed (you chose to publish).
# 6.52.0: YouTube changed that question: Publish anyway is where it was, in the other button's place, or not there at all
# (only Got it). It was found by the place of its button, so Got it was pressed, and only in the first such dialog, which
# could be an old one left in the page. Publish anyway is now found by its words in every dialog that's open; the place
# is only for a language not listed here, and never a button that says Got it or Go back.
_CHECKS_WORDS = "still checking|weiterhin|todavía|toujours en cours|ancora|ainda|nog steeds|まだ|仍在|여전히"
_ANYWAY = r"\banyway|trotzdem|de todos modos|de todas formas|quand même|comunque|mesmo assim|\btoch\b|このまま|仍然|仍要|그래도"
_GOT_IT = (r"^(got it|ok|okay|understood|close|dismiss|verstanden|alles klar|schließen|entendido|aceptar|cerrar|compris|j'ai compris|"
           r"fermer|ho capito|chiudi|entendi|fechar|begrepen|sluiten|わかりました|閉じる|知道了|关闭|확인|닫기)[.!]?$")
_GO_BACK = r"^(go back|back|cancel|zurück|abbrechen|volver|atrás|cancelar|retour|annuler|indietro|annulla|voltar|terug|annuleren|戻る|キャンセル|返回|取消|돌아가기|취소)$"
_DIALOGS = "ytcp-prechecks-warning-dialog, ytcp-dialog, ytcp-confirmation-dialog, tp-yt-paper-dialog, [role=dialog], [role=alertdialog]"
_OUT_DIALOGS = "ytcp-video-share-dialog, ytcp-uploads-still-processing-dialog"
# the questions open over the upload dialog, the newest first: [{d: the dialog, buttons: those that can be seen}]. Never the
# upload dialog itself (its Checks step says it's checking too) or "Video published"; one with nothing to press isn't open
_ASKED = (
    "(() => { const seen = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility === 'visible'; "
    f"return [...document.querySelectorAll({json.dumps(_DIALOGS)})].reverse().filter(d => !d.closest({json.dumps(_OUT_DIALOGS)}) && "
    f"!d.querySelector({json.dumps('ytcp-uploads-dialog, #done-button, #next-button, #title-textarea, ' + _OUT_DIALOGS)}))"
    ".map(d => ({d, buttons: [...d.querySelectorAll('button, ytcp-button, tp-yt-paper-button, [role=button]')].filter(b => seen(b) && "
    "!b.querySelector('button'))})).filter(q => q.buttons.length) })()")
_SAYS = "(b => (b.innerText || b.textContent || '').trim() || (b.getAttribute('aria-label') || '').trim())"
_CHECKING = (f"{_ASKED}.filter(q => q.d.closest('ytcp-prechecks-warning-dialog') || q.d.querySelector('ytcp-prechecks-warning-dialog') || "
             f"(!q.d.closest('ytcp-uploads-dialog') && new RegExp({json.dumps(_CHECKS_WORDS)}, 'i').test(q.d.innerText || '')))")
YT_CHECKS = {
    "checks_dialog": f"(({_CHECKING})[0] || {{}}).d || null",
    "publish_anyway": (
        f"(() => {{ const says = {_SAYS}, is = (b, re) => new RegExp(re, 'i').test(says(b)); "
        f"const any = {_ASKED}.flatMap(q => q.buttons).find(b => is(b, {json.dumps(_ANYWAY)}) || b.closest('#publish-anyway-button')); "
        f"if (any) return any; const all = {_CHECKING}.flatMap(q => q.buttons); "
        "return all.find(b => is(b, '^(publish|schedule|save)\\\\b')) || all.find(b => b.closest('#publish-button, #secondary-action-button') "
        f"&& !is(b, {json.dumps(_GOT_IT)}) && !is(b, {json.dumps(_GO_BACK)})) || null }})()"),
    # only when it's all there is to press: with another button beside it, it's a question that isn't known
    "got_it": (f"(() => {{ const says = {_SAYS}; const all = (({_CHECKING})[0] || {{buttons: []}}).buttons"
               ".filter(b => says(b) && !/^(close|x|×|learn more)$/i.test(says(b)));"
               f" return all.length === 1 && new RegExp({json.dumps(_GOT_IT)}, 'i').test(says(all[0])) ? all[0] : null }})()"),
}
GOT_IT_AFTER = 2.0           # seconds the question gets to show Publish anyway before Got it is all there is
CHECKS_AGAIN = 20.0          # seconds between presses of Publish once YouTube only said Got it
CHECKS_GIVE = 300            # seconds YouTube's checks get, in all, after a Got it
PRESS_AGAIN = 6.0            # seconds after a press the page didn't react to before it's pressed again (6.31.1)
PRESSES = 3                  # times Publish, and Publish anyway, are pressed at most
CHECKS_WAIT = 60             # seconds after Publish for YouTube to say it's out, or to ask about its checks
VISIBILITY = {"public": "PUBLIC", "unlisted": "UNLISTED", "private": "PRIVATE"}
# 5.13.0 (scheduled posting, phase B): the visibility step's Schedule, a date and a time. GUESSES until checked against
# YouTube Studio on a signed-in PC (a failed scheduled upload records a fingerprint with them): Who posts it starts on
# Clip Radar, and anything that doesn't match falls back to Clip Radar publishing it at the time.
YT_SCHEDULE = {
    "schedule_option": _dialog_control("#schedule-radio-button, tp-yt-paper-radio-button[name=SCHEDULE], "
                                       "ytcp-video-visibility-select #second-container-expand-button"),
    "schedule_date": "document.querySelector('#datepicker-trigger input, ytcp-date-picker input, #datepicker-trigger tp-yt-paper-input input')",
    "schedule_time": "document.querySelector('#time-of-day-container input, #time-of-day-trigger input, ytcp-time-of-day-picker input')",
    "schedule_button": _dialog_control("#done-button"),
}
# 5.9.0 (docs/plans/learning-from-views.md): the new video's link, which the details step shows next to the preview as
# soon as the file is in (before Publish). Kept apart from YT for the same reason as YT_DIALOG.
YT_LINK = {
    # the link's span was .video-url-fadeable, then (2026-11-30) .ytcpVideoInfoVideoUrlFadeable: matched by its stem
    "link": (f"[...{_IN}.querySelectorAll('ytcp-video-info a[href*=youtu], [class*=VideoUrlFadeable] a[href*=youtu], "
             ".video-url-fadeable a[href*=youtu]')].find(a => a.getClientRects().length)"
             f" || [...{_IN}.querySelectorAll('a'), ...document.querySelectorAll('ytcp-video-share-dialog a, ytcp-uploads-still-processing-dialog a')].find(a => a.getClientRects().length && /youtu\\.be\\/|youtube\\.com\\/(shorts|watch|video)/.test(a.href))"),
}
# 6.69.0: a Short's Related video, the long video it links to: in the upload dialog's details when YouTube shows it there, else on
# the Short's own page (Content › the Short) once it's out. Picked and saved on YouTube's real page on 2026-12-31
# (scripts/studio_check.py --site youtube --related LINK checks its parts); the field in the upload dialog hasn't been seen yet. Kept apart from YT, as YT_LINK is. By its element, else by the words
# "Related video" with something to press beside them. No such field is what a channel without advanced features has.
_RELATED_BOX = (f"(() => {{ const root = {_IN}, seen = {_ANY_SHOWN}, can = 'button, [role=button], ytcp-button, ytcp-dropdown-trigger, ytcp-icon-button'; "
                "const own = [...root.querySelectorAll('ytcp-shorts-content-links-picker, #linked-video-editor-link, #linked-video')].find(e => seen(e)); "
                "if (own) return own; const label = [...root.querySelectorAll('*')].find(e => seen(e) && !e.children.length && "
                "!e.closest('[role=tooltip], [contenteditable]') && /^related video$/i.test((e.textContent || '').trim())); "
                "for (let p = label, i = 0; p && p !== root && i < 6; p = p.parentElement, i++) "
                "if (p.matches(can) || [...p.querySelectorAll(can)].some(e => seen(e))) return p; return null })()")
# the video list it opens: the newest dialog with a search box or videos to be seen in it, never the upload dialog. Not by the
# dialog itself: closed, YouTube's stays in the page and still counts as shown, with only what's in it hidden
_RELATED_DIALOG = (f"([...document.querySelectorAll('ytcp-video-pick-dialog, ' + {json.dumps(_DIALOGS)})].reverse().find(d => "
                   "!d.querySelector('ytcp-uploads-dialog, #title-textarea, #next-button') && "
                   "[...d.querySelectorAll('input:not([type=file]):not([type=checkbox]):not([type=radio]), ytcp-entity-card')]"
                   ".some(e => e.getClientRects().length)) || null)")
_RELATED_CARDS = (f"[...(({_RELATED_DIALOG}) || document.createElement('i')).querySelectorAll('ytcp-entity-card, [role=option], [role=listitem], "
                  f"[role=row], tp-yt-paper-item, [video-id], [role=button]')].filter({_ANY_SHOWN})")
YT_RELATED = {
    "related_field": (f"(b => !b ? null : [...b.querySelectorAll('button, [role=button], ytcp-button, ytcp-dropdown-trigger, ytcp-icon-button')]"
                      f".find({_ANY_SHOWN}) || b)({_RELATED_BOX})"),
    "related_dialog": _RELATED_DIALOG,
    "related_search": (f"(d => !d ? null : [...d.querySelectorAll('input:not([type=file]):not([type=checkbox]):not([type=radio])')]"
                       f".find(e => e.getClientRects().length) || null)({_RELATED_DIALOG})"),
    # a video in that list is told by the id in its picture's address, never by its title: another video can have the same one
    "related_card": f"{_RELATED_CARDS}.find(e => /\\/vi(?:_\\w+)?\\/[\\w-]{{11}}\\//.test(e.outerHTML)) || null",
    "related_save": ("[...document.querySelectorAll('ytcp-button#save, #save, ytcp-button[aria-label=Save], button[aria-label=Save]')]"
                     ".find(e => e.getClientRects().length && !e.closest('ytcp-uploads-dialog, [role=dialog]')) || null"),
}
_RELATED_DONE = (f"([...(({_RELATED_DIALOG}) || document.createElement('i')).querySelectorAll('button, ytcp-button')].find(e => e.getClientRects().length && "
                 f"/^(done|save|select|add|apply)$/i.test({_SAYS}(e))) || null)")
_RELATED_CLOSE = (f"([...(({_RELATED_DIALOG}) || document.createElement('i')).querySelectorAll('button, ytcp-button, ytcp-icon-button')].find(e => "
                  f"e.getClientRects().length && (/close|cancel/i.test(e.id) || /^(close|cancel)$/i.test({_SAYS}(e)))) || null)")
# what the field shows, to see that a pick was taken
_RELATED_SHOWS = f"(b => !b ? '' : [b.innerText, ...[...b.querySelectorAll('img')].map(i => i.src)].join('|'))({_RELATED_BOX})"
# ... and the video set there now, as the real page said it on 2026-12-31: its title, or "None" (no picture, and no id)
_RELATED_NOW = rf"(b => !b ? '' : (b.innerText || '').trim().replace(/^related video\s*/i, '').trim())({_RELATED_BOX})"
_RELATED_HAS = f"(t => !!t && !/^none$/i.test(t))({_RELATED_NOW})"
EDIT_URL = "https://studio.youtube.com/video/{id}/edit"
RELATED_OPEN = 45            # seconds the Short's own page gets to load
RELATED_SAVE = 20            # seconds that page gets to save it
HAS_WAIT = 3                 # seconds a video that's set already gets to show, before "None" is believed
RELATED_WAIT = 8             # seconds each of the field, its list and a search in it gets
LINK_WAIT = 10               # seconds the link gets to show after the title box
NEXT_WAIT = 90               # seconds Next has, in all, to get to the visibility step (it was 4 presses, 6 s each)
NEXT_EVERY = 0.5             # after a Next, how long the visibility step gets to show before Next is pressed again
# 6.6.5: a Studio tab that was given a video keeps sending it after the dialog is done (Publish doesn't wait for the
# upload). Opening the upload page again in that tab cancelled it: the next upload uses another tab until this one has
# had time to send the file, at a slow 1 MB/s plus 5 minutes.
SENDING_BPS = 1_000_000
SENDING_MARGIN = 300
_sending: dict = {}          # a tab's target id -> time.time() until which it may still be sending a video
_used: dict = {}             # a tab's target id -> time.time() of the last video it was given
STALE = 2 * 3600             # 6.41.0: a page nothing was put in for this long is opened again: one left overnight took the file and
#                              then never showed the title box
OPEN_TRIES = 3               # tries to get a working Studio tab before the video is put in (never after)
LANGUAGE_WAIT = 8.0          # seconds setting the Video language gets, in all: it never holds up the upload (6.31.0)
DETAILS_TRIES = 3            # times the details are gone on with when the window's connection drops (6.31.0)
SENT_QUIET = 4               # looks in a row with nothing being sent before the videos count as sent
SENT_STALL = 15 * 60         # seconds without any progress before waiting for the videos to be sent is given up


# 6.31.0: Studio takes one video after another on the same page (Create › Upload videos), and goes on sending the ones
# before. Each used to get a tab of its own: nine segments, nine tabs.
# the empty "Select files" step you can see (a hidden one, or a thumbnail's file box, is never it)
# 6.52.0: in the dialog the rest is done in: with two open, the video went into one and its title was looked for in the other
PICKER = (f"([...{_IN}.querySelectorAll('ytcp-uploads-file-picker')].filter({_ANY_SHOWN})"
          ".map(e => e.querySelector('input[type=file]')).find(e => e && !e.files.length) || null)")
# what's open over the page from the upload before: "Video published" (or still processing), then its dialog
_OVER = (f"([...document.querySelectorAll('ytcp-video-share-dialog, ytcp-uploads-still-processing-dialog')].find({_ANY_SHOWN})"
         f" || [...document.querySelectorAll('ytcp-uploads-dialog')].find({_ANY_SHOWN}) || null)")
_CLOSE = (f"(d => !d ? null : [...d.querySelectorAll('#close-button, #close-icon-button, [aria-label=Close i], [aria-label=\"Save and close\" i], "
          "button, ytcp-button')].find(e => e.getClientRects().length && (/^close/.test(e.id) || /^(close|save and close)$/i.test("
          f"(e.getAttribute('aria-label') || e.innerText || '').trim()))) || null)({_OVER})")
# what YouTube says is wrong with the upload, in its dialog ("Daily upload limit reached")
_PROBLEM = (f"(([...{_IN}.querySelectorAll('.error-area, .error-short, "
            "[class*=error-message]')].filter(e => e.getClientRects().length).map(e => (e.innerText || '').trim()).find(Boolean)) || '')"
            ".replace(/\\s+/g, ' ').slice(0, 200)")
_LIMIT = re.compile(r"daily (?:video )?upload limit|upload limit reached|too many uploads", re.I)
# how far each video still being sent is: the percentages Studio shows, but not those of its processing and checks
_SENDING = ("[...document.querySelectorAll('ytcp-video-upload-progress, ytcp-multi-progress-monitor, ytcp-uploads-mini-indicator')]"
            ".filter(e => e.getClientRects().length).flatMap(e => (e.innerText || '').split('\\n'))"
            ".filter(t => !/process|check/i.test(t)).flatMap(t => [...t.matchAll(/(\\d{1,3})\\s*%/g)].map(m => +m[1])).filter(n => n < 100)")


def video_link(page: cdp.Page, check: Callable[[], None], seconds: float = LINK_WAIT) -> str:
    """The uploading video's link from the dialog ('' if it isn't shown in time). Only reads the page."""
    if seconds and not studio_auto._wait(page, YT_LINK["link"], seconds, check, every=0.5):
        return ""
    try:
        # Some Studio builds show the address in a read-only field or plain text beside Copy link.
        candidates = (f"(() => {{ const link = {YT_LINK['link']}; "
                      "const fields = [...document.querySelectorAll('ytcp-video-info, ytcp-video-share-dialog, "
                      "ytcp-uploads-still-processing-dialog, [class*=VideoUrlFadeable], #video-url')].filter(e => e.getClientRects().length && "
                      f"(!e.closest('ytcp-uploads-dialog') || e.closest('ytcp-uploads-dialog') === {WIZARD})); "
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
    """A title YouTube takes: one line, no angle brackets (YouTube refuses them), at most 100 characters. 6.52.0: a date in it
    has real slashes (file names can't, so theirs only look like it: a search for the date didn't find the video), and a
    long title is cut before the date at its end, not through it."""
    t = re.sub(r"\s+", " ", (text or "").replace("<", "").replace(">", "").replace("\u2215", "/")).strip()
    date = re.search(r"\s\d{1,4}[/.\-]\d{1,2}[/.\-]\d{2,4}$", t)
    if len(t) > YT_TITLE_MAX and date:
        return t[:YT_TITLE_MAX - len(date[0])].rstrip() + date[0]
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
        # 6.41.0: on top of the videos it's sending already: a short one after a long one said the tab was done early
        now = time.time()
        _sending[page.id] = max(now + SENDING_MARGIN, _sending.get(page.id, 0.0)) + size / SENDING_BPS
        _used[page.id] = now


def _yt_tab(port: int, url: str, check: Callable[[], None] = lambda: None) -> tuple:
    """(a tab for YouTube's upload page, whether it's ready for a file). A tab already on YouTube Studio (or on `url`)
    is used again, on the page it's on (6.31.0). When that can't be done, one that may still be sending an earlier video
    is left alone (6.6.5: opening the upload page there would cancel it). The TikTok tab is left alone."""
    tabs = [t for t in cdp.targets(port) if t.get("type") == "page" and t.get("webSocketDebuggerUrl")
            and _is_studio(t.get("url", ""), url)]
    for t in tabs:
        page = cdp.Page(t["webSocketDebuggerUrl"], t.get("id", ""))
        if time.time() - _used.get(page.id, time.time()) > STALE and not _busy(page):
            return page, False
        # 6.31.0: Studio takes the next video on the page it has open, also while it sends the ones before
        if _same_page(page, check):
            return page, True
        if not _busy(page):
            return page, False                  # nothing to lose: the upload page is opened in it again
        page.close()
    t = cdp.new_tab(port, url)
    return cdp.Page(t["webSocketDebuggerUrl"], t.get("id", "")), True


def _same_page(page: cdp.Page, check: Callable[[], None]) -> bool:
    """6.31.0: the next upload's "Select files" on the page the last one used, without loading it again: what the last
    one left open is closed (a video that wasn't published stays a private draft in Studio), then Create › Upload videos.
    False when the page can't be brought there; nothing was put in, and a video still being sent is left alone."""
    try:
        studio_auto._clear_dialog(page)
        page.call("Page.enable")
        page.call("Page.bringToFront")
        page.eval("window.__clipradar_dialog = null, true", timeout=5)
        for _ in range(6):
            check()
            if page.eval(f"!!({PICKER})", timeout=5):
                return True
            if not page.eval(f"!!({_OVER})", timeout=5):
                break
            if not studio_auto._click_ready(page, _CLOSE, check, 3):
                return False
            time.sleep(0.4)
        if page.eval(f"!!({_OVER}) || !!({YT_CHECKS['checks_dialog']})", timeout=5):
            return False                    # the last video's dialog won't go: its buttons would be taken for the next one's
        return _create_menu(page, check) and studio_auto._wait(page, PICKER, 10, check)
    except (cdp.CDPError, OSError):
        return False


def _busy(page: cdp.Page) -> bool:
    """Loading this tab again could cancel a video: it may still be sending one, or its page says it is (6.41.0: a big video
    on a slow line outlasts the guess)."""
    if _still_sending(page.id):
        return True
    try:
        return bool(sending(page))
    except (cdp.CDPError, OSError):
        return False


def sending(page: cdp.Page) -> list:
    """How far (percent) each video Studio is still sending on this page is. Only reads the page."""
    return page.eval(_SENDING, timeout=10) or []


def wait_sent(url: str, step: Callable[[str], None], check: Callable[[], None]) -> bool:
    """6.31.0: Publish doesn't wait for the video to be sent, so after the last one, wait until Studio has them all:
    closing the window before that loses them. False when it stopped moving or the window went away. Presses nothing."""
    port = studio_auto._state["port"]
    if not port or not cdp.alive(port):
        return False
    pages = []
    try:
        for t in cdp.targets(port):
            if t.get("type") == "page" and t.get("webSocketDebuggerUrl") and _is_studio(t.get("url", ""), url):
                pages.append(cdp.Page(t["webSocketDebuggerUrl"], t.get("id", "")))
        quiet, last, moved = 0, None, time.time()
        while quiet < SENT_QUIET:
            check()
            left = [n for p in pages for n in sending(p)]
            quiet = 0 if left else quiet + 1
            if left != last:
                last, moved = left, time.time()
            if left:
                step(f"YouTube is still receiving {len(left)} video{'' if len(left) == 1 else 's'} "
                     f"({round(sum(left) / len(left))}%). Keep Clip Radar's browser window open.")
                if time.time() - moved > SENT_STALL:
                    return False
            time.sleep(0.5)
        for p in pages:
            _sending.pop(p.id, None)
        return True
    except (cdp.CDPError, OSError):
        return False
    finally:
        for p in pages:
            p.close()


def _is_studio(tab_url: str, url: str) -> bool:
    return tab_url.startswith("https://studio.youtube.com") or tab_url.startswith(re.sub(r"[?#].*$", "", url))


# 6.66.0: the day's upload limit is remembered. Only the upload that met it stopped: Upload all pressed again five minutes
# later put six more videos in, and the four YouTube wouldn't publish were left as drafts in Studio. YouTube lifts the
# limit 24 hours later, so YouTube uploads wait until then; nothing is put in before.
LIMIT_SECONDS = 24 * 3600
LIMIT_FILE = "youtube_limit.json"


def _limit_path() -> str:
    import paths
    return os.path.join(str(paths.DATA_DIR), LIMIT_FILE)


def note_limit(at: float | None = None) -> None:
    """YouTube just said the channel reached its upload limit for today."""
    import persist
    try:
        persist.write_json(_limit_path(), {"at": float(time.time() if at is None else at)})
    except OSError:
        pass


def limit_until(now: float | None = None) -> float:
    """When YouTube uploads may start again (time.time()), or 0 when the limit wasn't met in the last 24 hours."""
    import persist
    data = persist.read_json(_limit_path(), {}) or {}
    try:
        at = float(data.get("at") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0.0
    now = time.time() if now is None else now
    if at > now + 3600:                       # a clock that went back: don't hold uploads for days
        return 0.0
    return at + LIMIT_SECONDS if now < at + LIMIT_SECONDS else 0.0


def clear_limit() -> None:
    """Upload to YouTube again now, before the 24 hours are up."""
    try:
        os.remove(_limit_path())
    except OSError:
        pass


def _clock(t: float) -> str:
    """A time as the PC's clock shows it, for a message: 12:15 PM."""
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


def limit_wait(now: float | None = None) -> None:
    """Raises the "limit" StudioError while the day's limit from the last 24 hours holds; nothing is opened."""
    until = limit_until(now)
    if until:
        raise studio_auto.StudioError("limit", f"YouTube said this channel reached its upload limit for today at "
                                      f"{_clock(until - LIMIT_SECONDS)}. YouTube uploads wait until {_clock(until)} "
                                      "tomorrow, so no video is left as a draft. To try before then: Settings › YouTube › "
                                      "Upload again now.")


def _refused(page: cdp.Page, only_limit: bool = False) -> None:
    """Stops the upload when YouTube's dialog says what's wrong with it. only_limit: only the day's limit."""
    said = str(page.eval(_PROBLEM, timeout=10) or "")
    if _LIMIT.search(said):
        note_limit()
        raise studio_auto.StudioError("limit", "YouTube says this channel has reached its upload limit for today. "
                                      f"YouTube uploads wait until {_clock(time.time() + LIMIT_SECONDS)} tomorrow.")
    if said and not only_limit:
        raise studio_auto.StudioError("upload", f"YouTube couldn't take the video: {said}")


def _yt_put(page: cdp.Page, box: str, text: str) -> bool:
    """Replace what's in one of YouTube's rich text boxes with text. True when the box then says it."""
    want = studio_auto._caption_words(text)
    for _ in range(4):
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


def _inner(what: str) -> str:
    """6.52.0: the button inside YouTube's own button element, once both can be pressed. A click on the element alone doesn't
    reach what listens on the button in it; one on the button reaches both."""
    return (f"(e => {{ if (!({studio_auto._enabled('e')})) return e; "
            f"return [...e.querySelectorAll('button')].find(b => {studio_auto._enabled('b')}) || e }})({what})")


def _click(page: cdp.Page, what: str) -> bool:
    return studio_auto._click_ready(page, _inner(what), lambda: None, 0)


def _picked(what: str) -> str:
    """JavaScript: whether YouTube's radio button `what` is the one chosen (a paper radio button says so in aria-checked
    and its checked attribute; 6.31.1: or the button inside it does)."""
    return ("(e => { if (!e) return false; const on = x => x.getAttribute('aria-checked') === 'true' || x.hasAttribute('checked') "
            "|| x.checked === true; return on(e) || [...e.querySelectorAll('[role=radio], input[type=radio]'), "
            f"...(e.shadowRoot ? e.shadowRoot.querySelectorAll('[role=radio], input[type=radio]') : [])].some(on) }})({what})")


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


def _out_or_anyway(page: cdp.Page, check: Callable[[], None], out: dict, seconds: float = 0.0, button: str = "") -> bool:
    """5.33.0: after Publish or Schedule was pressed: wait for YouTube to say it's out. When it asks first ("We're still
    checking your content"), Publish anyway is pressed (out["anyway"] says so) and the wait goes on. True once out.
    6.31.1: when the page didn't react (button, the one pressed, is still there to press and nothing was asked), it's pressed
    again: the same video in the same dialog, so it can't go out twice.
    6.52.0: when all YouTube offers is Got it (out["got_it"]), that is pressed, then Publish again every CHECKS_AGAIN seconds
    while its checks run, for CHECKS_GIVE at most."""
    done = YT_DIALOG["published"]
    seconds = seconds or CHECKS_WAIT
    end = time.time() + seconds
    pressed, anyway, last, asked = 1, 0, time.time(), 0.0
    while time.time() < end:
        check()
        if page.eval(f"!!({YT_CHECKS['publish_anyway']})", timeout=10):
            asked = 0.0
            if (not anyway or (anyway < PRESSES and time.time() - last >= PRESS_AGAIN)) and _click(page, YT_CHECKS["publish_anyway"]):
                out["anyway"] = True
                anyway += 1
                last = time.time()
                if anyway == 1:
                    end = max(end, last + seconds)        # the checks' dialog took some of it: the full wait again
            time.sleep(0.5)
            continue
        # 6.41.0: before anything that only says it's still checking. YouTube's own "Video published" says that too, while the
        # checks go on: it was taken for the question, waited on for the whole minute, and the video counted as not out
        if page.eval(f"!!({done})", timeout=10):
            return True
        if page.eval(f"!!({YT_CHECKS['checks_dialog']})", timeout=10):
            asked = asked or time.time()
            if time.time() - asked >= GOT_IT_AFTER and _click(page, YT_CHECKS["got_it"]):
                if not out.get("got_it"):
                    out["got_it"], end = True, time.time() + CHECKS_GIVE
                last, asked = time.time(), 0.0
            time.sleep(0.5)
            continue
        asked = 0.0
        if out.get("got_it") and time.time() - last > PRESS_AGAIN and not page.eval(f"!!({WIZARD})", timeout=10):
            return False                    # it took the video and closed: nothing here says whether it went out
        again = CHECKS_AGAIN if out.get("got_it") else PRESS_AGAIN
        if button and (pressed < PRESSES or out.get("got_it")) and time.time() - last >= again and _click(page, button):
            pressed += 1
            last = time.time()
        time.sleep(0.5)
    return False


def _submit(page: cdp.Page, button: str, check: Callable, out: dict) -> bool:
    """Losing the connection after a final click is never a reason to start another upload."""
    try:
        if not studio_auto._click_ready(page, _inner(button), check, 60):
            return False
        out["pressed"] = True
        return _out_or_anyway(page, check, out, button=button)
    except (cdp.CDPError, OSError):
        raise studio_auto.StudioError("publish", "Lost contact with YouTube during submission. "
                                      "Check YouTube Studio before trying again to avoid a duplicate.") from None


_no_language: list = []      # not empty: the last page looked at had no Video language list


def _set_english(page: cdp.Page, step: Callable, check: Callable) -> str:
    """Video language set to English: "en" once the picker shows it, else "". 6.31.0: a nicety, so it gets LANGUAGE_WAIT
    seconds and never holds up the upload. It used to stop there: every segment was left on Details, not published."""
    step("Setting the video language to English")
    # by its element, its own label, or (6.31.0) "Video language" written beside it
    language = ("[...document.querySelectorAll('ytcp-dropdown-trigger, [role=combobox], button[aria-haspopup=listbox]')]"
                ".find(e => { if (!e.getClientRects().length) return false; "
                "if (e.closest('ytcp-video-language-select, #video-language, #video-language-dropdown, #video-language-select')) return true; "
                "const is = t => /^video language/i.test((t || '').trim()); "
                "if (is(e.getAttribute('aria-label')) || is(e.getAttribute('label')) || is(e.innerText)) return true; "
                "for (let p = e.parentElement, i = 0; p && i < 6; p = p.parentElement, i++) { "
                "if (p.querySelectorAll('ytcp-dropdown-trigger, [role=combobox], button[aria-haspopup=listbox]').length > 1) return false; "
                "if (is(p.innerText) || is(p.getAttribute('label'))) return true } return false })")
    selected = (f"((e) => !!e && [e.textContent, e.getAttribute('aria-valuetext'), e.getAttribute('value')]"
                f".some(v => /^(?:video language\\s*:?\\s*)?(?:english(?:\\s*\\([^)]*\\))?|en)$/i.test((v || '').trim())))({language})")
    english = ("[...document.querySelectorAll('tp-yt-paper-item, ytcp-text-menu-item, [role=option]')]"
               ".filter(e => e.getClientRects().length)"
               ".sort((a,b) => (b.textContent.trim() === 'English') - (a.textContent.trim() === 'English'))"
               ".find(e => e.getAttribute('value') === 'en' || /^English(?:\\s*\\([^)]*\\))?$/.test(e.textContent.trim()))")
    # Show more is open when the tags box (in the same section) can be seen
    more_open = studio_auto._shown(YT_DIALOG["tags"])
    end = time.monotonic() + LANGUAGE_WAIT
    left = lambda most: max(0.0, min(most, end - time.monotonic()))         # noqa: E731
    try:
        while time.monotonic() < end:
            check()
            if not page.eval(f"!!({language})", timeout=5) and not page.eval(more_open, timeout=5):
                _click(page, YT_DIALOG["more"])
            # a page that didn't have it for the video before gets a shorter look
            if not studio_auto._wait(page, studio_auto._shown(language), left(0.8 if _no_language else 3), check):
                _no_language.append(1)
                break                           # this page doesn't have it
            _no_language.clear()
            if page.eval(selected, timeout=5):
                return "en"
            if studio_auto._click_ready(page, language, check, left(2)) and studio_auto._click_ready(page, english, check, left(3)) \
                    and studio_auto._wait(page, selected, left(2), check):
                return "en"
            # a list left open is closed; never with Escape, which closes the whole upload dialog when no list is open
            if page.eval(f"!!({english})", timeout=5):
                _click(page, language)
            time.sleep(0.3)
    except cdp.CDPError as e:
        if not str(e).startswith(studio_auto.PAGE_SCRIPT):
            raise                               # the window went away: that isn't about the language
    return ""


# 6.39.0: the Details step's thumbnail box (a picture's file box, never the video's), in the dialog that's open
_THUMB_BOXES = ("ytcp-thumbnail-uploader, ytcp-thumbnail-editor, ytcp-thumbnails-compact-editor-uploader, "
                "ytcp-thumbnails-compact-editor, ytcp-video-thumbnail-editor")
YT_THUMB = (f"([...{_IN}.querySelectorAll('input[type=file]')].find(e => !e.closest('ytcp-uploads-file-picker') && "
            f"(/image/i.test(e.accept) || e.closest('{_THUMB_BOXES}'))) || null)")
# 6.52.0: what that box shows: its pictures, buttons and state. It changes once YouTube has the picture. "" while the
# picture is still going in, "refused" when YouTube says something's wrong with it
_THUMB_SHOWS = (f"(e => {{ if (!e) return ''; const b = e.closest('{_THUMB_BOXES}') || e.parentElement; "
                "if (/OngoingTransfer/i.test(b.className + [...b.querySelectorAll('*')].map(x => x.getAttribute('class') || '').join(' '))) return ''; "
                "if (/too (large|big)|couldn.t|can.t be|failed|try again|not supported/i.test(b.innerText || '')) return 'refused'; "
                "const seen = x => x.getClientRects().length > 0; return JSON.stringify([/Selected/.test(b.className), "
                "[...b.querySelectorAll('img')].filter(seen).map(i => i.currentSrc || i.src).filter(Boolean), "
                "[...b.querySelectorAll('*')].filter(seen).map(x => x.style.backgroundImage).filter(x => x && x !== 'none'), "
                f"[...b.querySelectorAll('button')].filter(seen).map({_SAYS})]) }})({YT_THUMB})")
# the picture's own "crop it" window, when YouTube opens one
_THUMB_DONE = ("([...document.querySelectorAll('ytcp-image-editor-dialog, ytcp-thumbnail-editor-dialog')].filter(" + _ANY_SHOWN + ")"
               ".flatMap(d => [...d.querySelectorAll('button')]).find(b => /^(done|save|apply)$/i.test(" + _SAYS + "(b)) || "
               "b.closest('#done-button, #save-button')) || null)")
THUMB_WAIT = 8              # seconds for that box to show
THUMB_SHOW = 10             # seconds YouTube gets to show the picture in it, before it's put in again, once
THUMB_LEFT = ("YouTube didn't show the thumbnail, so it may be missing. Check it in YouTube Studio: the picture is in the Pictures "
              "folder next to your projects.")


def _put_thumbnail(page: cdp.Page, path: str, step: Callable[[str], None], check: Callable[[], None], out: dict) -> bool:
    """The thumbnail put in its box. Never stops an upload: YouTube takes one only from an account with a checked phone
    number, and a page without the box is left for you. 6.52.0: True only once YouTube shows it. Having put it in was
    taken for that, and a box YouTube draws again while it reads the video loses it. out["thumb_shown"]: what it showed."""
    step("Adding the thumbnail")
    try:
        if not os.path.isfile(path) or not studio_auto._wait(page, f"!!{YT_THUMB}", THUMB_WAIT, check):
            return False
        before = out.setdefault("thumb_before", page.eval(_THUMB_SHOWS, timeout=10) or "")
        for _ in range(2):
            # emptied first: a box that has this file already says nothing when it's given it again
            page.eval(f"(e => {{ if (e) e.value = ''; return true }})({YT_THUMB})", timeout=10)
            if not studio_auto._attach_file(page, YT_THUMB, path, check):
                return False
            end = time.monotonic() + THUMB_SHOW
            while time.monotonic() < end:
                check()
                _click(page, _THUMB_DONE)
                now = page.eval(_THUMB_SHOWS, timeout=10) or ""
                if now == "refused":
                    return False
                if now and now != before:
                    out["thumb_shown"] = now
                    return True
                time.sleep(0.25)
        return False
    except cdp.CDPError as e:
        if not str(e).startswith(studio_auto.PAGE_SCRIPT):
            raise                           # the window's connection: _details goes on in a new one
        return False


def _thumbnail(page: cdp.Page, path: str, step: Callable[[str], None], check: Callable[[], None], out: dict) -> str:
    """The thumbnail put in: "", or what's left to do, with what the page looked like in the error log."""
    if _put_thumbnail(page, path, step, check, out):
        return ""
    studio_auto._record_failure("youtube", studio_auto.StudioError("thumbnail", THUMB_LEFT),
                                studio_auto.fingerprint(page, "youtube", private=(path,)))
    return THUMB_LEFT


def _pick_related(page: cdp.Page, want: dict, check: Callable[[], None], seconds: float, keep: bool = False) -> str:
    """Related video set to want ({"id", "title"}) on the page that's open: "set", "missing" (no such field), "not listed" (the
    list hasn't that video) or "failed". Its list is always closed again: left open, it would cover Next and Publish.
    keep (6.71.0): a video that's there already stays: "had"."""
    if not studio_auto._wait(page, studio_auto._shown(YT_RELATED["related_field"]), seconds, check):
        return "missing"
    if keep:
        if studio_auto._wait(page, _RELATED_HAS, HAS_WAIT, check):
            return "had"
        if not page.eval(_RELATED_NOW, timeout=10):
            return "failed"         # it doesn't say: left alone
    before = page.eval(_RELATED_SHOWS, timeout=10) or ""
    if want["id"] in before:
        return "set"
    if not studio_auto._click_ready(page, _inner(YT_RELATED["related_field"]), check, 4) or \
            not studio_auto._wait(page, YT_RELATED["related_dialog"], RELATED_WAIT, check):
        return "failed"
    has_id = json.dumps(r"(^|[^\w-])" + re.escape(want["id"]) + r"([^\w-]|$)")
    # the smallest match: a row around several videos has every one of their ids in it
    card = (f"({_RELATED_CARDS}.filter(e => new RegExp({has_id}).test(e.outerHTML))"
            ".sort((a, b) => a.outerHTML.length - b.outerHTML.length)[0] || null)")
    try:
        found = studio_auto._wait(page, card, 2, check)
        for words in (want["title"], want["id"]):
            if found or not words or not page.eval(f"(e => {{ if (!e) return false; e.focus(); e.select(); return true }})({YT_RELATED['related_search']})",
                                                   timeout=10):
                break
            page.call("Input.insertText", text=words)
            found = studio_auto._wait(page, card, RELATED_WAIT, check)
        if not found:
            return "not listed"
        if not studio_auto._click_ready(page, card, check, 4):
            return "failed"
        if not studio_auto._wait(page, f"!({_RELATED_DIALOG})", 2, check):
            _click(page, _RELATED_DONE)
        taken = f"(s => s.includes({json.dumps(want['id'])}) || (!!s && s !== {json.dumps(before)}))({_RELATED_SHOWS})"
        return "set" if studio_auto._wait(page, f"!({_RELATED_DIALOG}) && {taken}", RELATED_WAIT, check) else "failed"
    finally:
        if page.eval(f"!!({_RELATED_DIALOG})", timeout=5):
            _click(page, _RELATED_CLOSE)
            studio_auto._wait(page, f"!({_RELATED_DIALOG})", 3, lambda: None)


def _edit_page(port: int, video_id: str, check: Callable[[], None]) -> cdp.Page:
    """A tab of its own on a video's page in Studio, loaded: the upload's tab goes on sending its video."""
    t = cdp.new_tab(port, EDIT_URL.format(id=video_id))
    page = cdp.Page(t["webSocketDebuggerUrl"], t.get("id", ""))
    try:
        page.call("Page.enable")
        page.call("Page.bringToFront")
        if not studio_auto._wait(page, f"({studio_auto._shown(TITLE_BOX)}) || ({YT['login']})", RELATED_OPEN, check):
            raise studio_auto.StudioError("related", "The video's page in YouTube Studio didn't open.")
        return page
    except BaseException:
        _drop_tab(port, page)
        raise


def _drop_tab(port: int, page: cdp.Page) -> None:
    page.close()
    cdp.close_tab(port, page.id)


def _related_after(port: int, url: str, want: dict, step: Callable[[str], None], check: Callable[[], None], keep: bool = False) -> str:
    """Related video on the Short's own page, once it's out: what _pick_related says, "set" only when the page saved it. The
    Short is out already, so nothing here is ever an error of the upload."""
    m = re.search(r"(?:shorts/|v=|youtu\.be/|/video/)([\w-]{11})(?![\w-])", url or "")
    if not m:
        return "failed"
    step("Setting Related video")
    page, got = None, "failed"
    try:
        page = _edit_page(port, m[1], check)
        got = _pick_related(page, want, check, RELATED_WAIT, keep)
        if got == "set" and page.eval(studio_auto._enabled(YT_RELATED["related_save"]), timeout=10):
            saved = _click(page, YT_RELATED["related_save"]) and \
                studio_auto._wait(page, f"!({studio_auto._enabled(YT_RELATED['related_save'])})", RELATED_SAVE, check)
            got = "set" if saved else "failed"
        elif got == "set" and want["id"] not in (page.eval(_RELATED_SHOWS, timeout=10) or ""):
            got = "failed"                  # picked, and nothing to save it with
    except Exception:       # noqa: BLE001  also a cancel: the Short is published, and that's what the upload says
        got = "failed"
    if got not in ("set", "had"):
        studio_auto._record_failure("youtube", studio_auto.StudioError("related", f"Related video: {got}"),
                                    studio_auto.fingerprint(page, "youtube", private=(want["title"],)) if page else None)
    if page is not None:
        _drop_tab(port, page)
    return got


def check_related(port: int, video_id: str, check: Callable[[], None] = lambda: None) -> tuple:
    """For scripts/studio_check.py: a Short's page as it is, then with Related video's list open, then with another video
    picked, to see Save light up. Save is never pressed: the page is left with its change thrown away. Returns (the page's
    fingerprint, the list's, the names of the elements in both, whether Save lit up, what happened, the video set now as the
    app reads it, "" for none)."""
    names = ("[...new Set([...document.querySelectorAll('*')].filter(e => e.tagName.includes('-') && e.getClientRects().length)"
             ".map(e => e.tagName.toLowerCase() + (e.id && !/\\d/.test(e.id) ? '#' + e.id : '')))].sort()")
    # every word of the titles in it is blanked ("/" would make the fingerprint take them for a file's path)
    said = lambda what: re.sub(r"[/\\]", " ", str(page.eval(f"(({what}) || {{}}).innerText || ''", timeout=10) or ""))      # noqa: E731
    page = _edit_page(port, video_id, check)
    try:
        studio_auto._wait(page, studio_auto._shown(YT_RELATED["related_field"]), RELATED_WAIT, check)
        now = page.eval(_RELATED_NOW, timeout=10) if studio_auto._wait(page, _RELATED_HAS, HAS_WAIT, check) else ""
        first = studio_auto.fingerprint(page, "youtube", private=(said(_RELATED_BOX),))
        found, second = page.eval(names, timeout=10) or [], None
        if studio_auto._click_ready(page, _inner(YT_RELATED["related_field"]), check, 2):
            studio_auto._wait(page, YT_RELATED["related_card"], RELATED_WAIT, check)
            second = studio_auto.fingerprint(page, "youtube", private=(said(_RELATED_BOX), said(_RELATED_DIALOG)))
            found = sorted(set(found) | set(page.eval(names, timeout=10) or []))
        lit, got = _try_pick(page, check) if second else (False, "its list didn't open")
        return first, second, found, lit, got, str(now or "")
    finally:
        try:
            studio_auto._navigate(page, "about:blank", check, 10)       # answers "Leave site?", which would keep the tab open
        finally:
            _drop_tab(port, page)


def _try_pick(page: cdp.Page, check: Callable[[], None]) -> tuple:
    """(whether Save can be pressed once a video other than the one set is picked, what happened). The list is open."""
    other = page.eval(f"(now => {_RELATED_CARDS}.filter(e => !now || !(e.innerText || '').includes(now))"
                      ".map(e => (e.outerHTML.match(/\\/vi(?:_\\w+)?\\/([\\w-]{11})\\//) || [])[1]).find(id => id) || '')"
                      f"({_RELATED_NOW})", timeout=10)
    _click(page, _RELATED_CLOSE)
    studio_auto._wait(page, f"!({_RELATED_DIALOG})", 3, check)
    if not other:
        return False, "no other video in the list to pick"
    if page.eval(studio_auto._enabled(YT_RELATED["related_save"]), timeout=10):
        return False, "Save could be pressed before anything was picked"
    got = _pick_related(page, {"id": other, "title": ""}, check, RELATED_WAIT)
    if got != "set":
        return False, f"a video couldn't be picked ({got})"
    lit = studio_auto._wait(page, studio_auto._enabled(YT_RELATED["related_save"]), RELATED_WAIT, check)
    return bool(lit), "Save lit up, and wasn't pressed" if lit else "picked, but Save didn't light up"


def _finish(page: cdp.Page, opts: dict, step: Callable[[str], None], check: Callable[[], None], out: dict | None = None) -> dict:
    """5.1, for a clip: the rest of the dialog as Settings › YouTube has it. Who it's for (made for kids or not),
    the tags, then Next to the visibility step, where public, unlisted or private is picked, and Publish pressed
    only when "Publish for me" is on. Any part YouTube's page doesn't show is left for you, never guessed at:
    {"audience", "tags", "visibility", "published": done?, "left": what's left to do in the window, "url": the link}.
    out (6.31.0): what's done already, when this goes on after the window's connection dropped."""
    out = out if out is not None else {}
    for k, v in {"audience": False, "tags": False, "visibility": False, "published": False, "left": "", "url": ""}.items():
        out.setdefault(k, v)
    if opts.get("thumbnail") and "thumbnail" not in out:
        out["thumbnail"] = _thumbnail(page, str(opts["thumbnail"]), step, check, out)
    if not out["audience"]:
        step("Setting who it's for")
        audience = YT_DIALOG["kids_yes" if opts.get("kids") else "kids_no"]
        if studio_auto._wait(page, studio_auto._enabled(audience), 15, check):
            out["audience"] = _pick(page, audience, check)
    tags = [x.strip() for x in str(opts.get("tags") or "").split(",") if x.strip()]
    if tags and not out["tags"]:
        step("Adding the tags")
        shown = f"(e => !!e && e.offsetParent !== null)({YT_DIALOG['tags']})"      # behind "Show more" until it's pressed
        if not page.eval(shown, timeout=10):
            _click(page, YT_DIALOG["more"])
            studio_auto._wait(page, shown, 5, check)
        if page.eval(f"(() => {{ const e = {YT_DIALOG['tags']}; if (!e) return false; e.focus(); return true }})()", timeout=10):
            out["tags"] = True                  # before: typed twice, they'd be there twice
            page.call("Input.insertText", text=", ".join(tags)[:500] + ",")
    if "language" not in out:
        out["language"] = ""
        out["language"] = _set_english(page, step, check)
    if opts.get("related") and "related" not in out:
        try:                                    # 6.69.0: no wait: a dialog without the field is the usual one
            out["related"] = _pick_related(page, opts["related"], check, 0.5)
        except cdp.CDPError as e:
            if not str(e).startswith(studio_auto.PAGE_SCRIPT):
                raise                           # the window's connection: _details goes on in a new one
            out["related"] = "failed"
    # The optional link can appear during the wizard. Never hold up an upload waiting for it.
    out["url"] = video_link(page, check, seconds=0)
    # 6.52.0: still there after the rest of the details? The box as it was before means YouTube let it go: once more
    if out.get("thumb_shown") and page.eval(_THUMB_SHOWS, timeout=10) == out["thumb_before"]:
        out["thumbnail"] = _thumbnail(page, str(opts["thumbnail"]), step, check, out)
    step("Going to the visibility step")
    visibility = studio_auto._shown(YT_DIALOG["visibility"])
    end, gone, had = time.monotonic() + NEXT_WAIT, 0, page.eval(f"!!({WIZARD})", timeout=10)
    while time.monotonic() < end:
        check()
        if page.eval(visibility, timeout=10):
            break
        # 6.52.0: a dialog that's gone, or the day's limit, ends it here. Next was looked for the whole 90 s
        _refused(page, only_limit=True)
        gone = gone + 1 if had and not page.eval(f"!!({WIZARD})", timeout=10) else 0
        if gone >= 5:
            raise studio_auto.StudioError("details", "YouTube closed its upload window before the video was published. If it's "
                                          "in YouTube Studio as a draft, publish it there; otherwise upload it again.")
        if not out["url"]:
            out["url"] = video_link(page, check, seconds=0)
        # Next can be disabled or replaced between steps. Never click a hidden step.
        _click(page, YT_DIALOG["next"])
        if studio_auto._wait(page, visibility, NEXT_EVERY, check, every=0.1):
            break
    if not out["url"]:
        out["url"] = video_link(page, check, seconds=0)
    if not page.eval(visibility, timeout=10):
        _refused(page)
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
        _refused(page)
        out["left"] = "YouTube did not enable Publish. Check the upload in the YouTube window."
    elif out.get("got_it"):
        out["left"] = ("YouTube is still checking this video and wouldn't publish it yet. Look at it in YouTube Studio: if it "
                       "says Draft, publish it there once the checks are done.")
    else:
        _refused(page, only_limit=True)
        out["left"] = "Clip Radar pressed Publish, but YouTube didn't say it's out. Check the YouTube window."
    return out


# Studio's Create button, and Upload videos in its menu (by its place there, "text-item-0", in another language)
_CREATE = ("([...document.querySelectorAll('ytcp-button#create-icon, #create-icon, button[aria-label=Create], ytcp-button[aria-label=Create], "
           "#create-icon button')].find(e => e.getClientRects().length) || [...document.querySelectorAll('button, ytcp-button')]"
           ".find(e => e.getClientRects().length && /^create$/i.test((e.innerText || '').trim())) || null)")
_UPLOAD_ITEM = ("([...document.querySelectorAll('#upload-video, #upload-beta, ytcp-ve[aria-label=\"Upload videos\"], [role=menuitem], "
                "ytcp-text-menu-item, tp-yt-paper-item')].filter(e => e.getClientRects().length).sort((a, b) => "
                "(b.id === 'text-item-0') - (a.id === 'text-item-0')).find(e => /^upload-/.test(e.id) || e.id === 'text-item-0' || "
                "/^upload videos?$/i.test((e.innerText || e.getAttribute('aria-label') || '').trim())) || null)")


def _create_menu(page: cdp.Page, check: Callable[[], None]) -> bool:
    """Create › Upload videos pressed."""
    # A menu can already be open if Studio restored its previous tab.
    if not page.eval(f"!!({_UPLOAD_ITEM})", timeout=5) and not studio_auto._click_ready(page, _CREATE, check, 4):
        return False
    return studio_auto._click_ready(page, _UPLOAD_ITEM, check, 8)


def _upload_picker(page: cdp.Page, check: Callable[[], None], seconds: float) -> str:
    """Studio can land on its dashboard instead of opening the upload dialog. Use its Create menu there."""
    found = studio_auto._first(page, {"file": YT["file"], "login": YT["login"],
                                     "create": studio_auto._shown(_CREATE)}, seconds, check)
    if found != "create":
        return found
    if not _create_menu(page, check):
        return ""
    return studio_auto._first(page, {"file": YT["file"], "login": YT["login"]}, seconds, check)


def _again(port: int, page: cdp.Page) -> cdp.Page:
    """A new connection to the same tab."""
    page.close()
    time.sleep(1.0)
    for t in cdp.targets(port):
        if t.get("id") == page.id and t.get("webSocketDebuggerUrl"):
            return cdp.Page(t["webSocketDebuggerUrl"], page.id)
    raise cdp.CDPError("the tab was closed")


def _details(page: cdp.Page, title: str, description: str, opts: dict | None, step: Callable[[str], None],
             check: Callable[[], None], done: dict) -> tuple:
    """From the video being in to the end: (title typed?, description typed?, what _finish did). done keeps what's done,
    so it can go on after a dropped connection."""
    if "typed" not in done:
        if studio_auto._first(page, {"title": studio_auto._shown(TITLE_BOX), "problem": f"!!({_PROBLEM})"}, 120, check) != "title":
            _refused(page)
            raise studio_auto.StudioError("details", "YouTube didn't show the title box after selecting the file. "
                                         "Check Studio for an existing draft before trying again.")
        step("Typing the title")
        typed = bool(title) and _yt_put(page, TITLE_BOX, title)
        wrote = False
        if description:
            step("Typing the description")
            if studio_auto._wait(page, studio_auto._shown(DESC_BOX), 5, check):
                wrote = _yt_put(page, DESC_BOX, description)
        if title:
            typed = _keep_title(page, title, check)
        if (title and not typed) or (description and not wrote):
            _refused(page)
            raise studio_auto.StudioError("details", "YouTube did not keep the title or description. Check the draft in Studio.")
        done.update(typed=typed, wrote=wrote, link=video_link(page, check, seconds=0))
    # 5.9.0: a clip's link, to read its views later (5.14.0: read in _finish, once the details are set)
    if opts is not None:
        rest = _finish(page, opts, step, check, done)
    else:
        rest = {"language": _set_english(page, step, check), "url": video_link(page, check, seconds=0)}
    # Studio was brought forward before selecting the file. A closed tab at this point
    # does not invalidate a confirmed publish.
    rest["url"] = rest.get("url") or done["link"] or video_link(page, check, seconds=0)
    return done["typed"], done["wrote"], {k: v for k, v in rest.items() if k not in ("typed", "wrote", "link", "thumb_before", "thumb_shown")}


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
    limit_wait()                              # 6.66.0: before anything opens or is put in
    step = watch = studio_auto.Watch(step)
    title = youtube_title(title)
    description = (description or "").replace("<", "").replace(">", "").strip()       # 6.31.0: YouTube refuses them here too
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
                    page, fresh = _yt_tab(port, url, check)

                def empty_picker():
                    return fresh or bool(page.eval(
                        f"!!({YT['file']}) && !({studio_auto._shown(TITLE_BOX)}) && !({YT['file']}).files.length", timeout=5))

                page = studio_auto._prepare_tab(port, page, url, check, empty_picker)
                studio_auto.show_window(page)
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
        box = PICKER if page.eval(f"!!({PICKER})", timeout=5) else YT["file"]
        page.eval(f"(e => {{ window.__clipradar_dialog = e && e.closest('ytcp-uploads-dialog'); return true }})({box})", timeout=10)
        if not studio_auto._attach_file(page, box, path, check):
            raise studio_auto.StudioError("file box", "Couldn't find YouTube Studio's upload box.")
        done: dict = {}
        for attempt in range(DETAILS_TRIES):
            try:
                typed, wrote, rest = _details(page, title, description, opts, step, check, done)
                break
            except (cdp.CDPError, OSError) as e:
                # 6.31.0: the window's connection dropped with the video in: its dialog is still open there, so go on in
                # it. Never once Publish was pressed (_submit), and never by putting the file in again.
                if done.get("pressed") or attempt == DETAILS_TRIES - 1 or str(e).startswith(studio_auto.PAGE_SCRIPT):
                    raise
                step("Reconnecting to YouTube Studio")
                page = _again(port, page)
        if opts and opts.get("related") and rest.get("related") in ("missing", "failed"):
            out_now = rest.get("published") or rest.get("scheduled")
            # one left for you to publish isn't a Short with a page yet: its field is yours to set
            rest["related"] = _related_after(port, rest.get("url", ""), opts["related"], step, check) if out_now else "failed"
        if opts and opts.get("publish") and not rest.get("published") and not rest.get("scheduled"):
            # 6.31.1: left for you though it was to go out: what the page looked like goes into the error log
            studio_auto._record_failure("youtube", studio_auto.StudioError("left", rest.get("left") or "It wasn't published."),
                                        studio_auto.fingerprint(page, "youtube", private=(title, description, path)))
        return dict({"ready": True, "title": typed, "description": wrote}, **dict(rest, took=watch.took("YouTube")))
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
