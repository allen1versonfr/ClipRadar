"""
A stand-in for TikTok Studio's upload page, for tests of studio_auto (the real one needs a TikTok
account). It behaves like the parts Clip Radar relies on: a hidden video file box; once a file is in, a
rich text caption box that starts with the file's name; a Post button that's off while the video
"uploads"; a "Post now" confirmation; the content page after posting. ?login=1 asks to sign in first.
Modes (4.36): "leave" asks "Leave site?" once a video is in; "fails" says the upload failed; "short" keeps only
the first 120 characters of a caption (TikTok's limit, smaller); "es" is the page in Spanish, without the
Post button's data-e2e. "emoji" (4.40) draws the caption's emoji as pictures and puts invisible characters
around its hashtags, so the box's text isn't exactly what was typed. "suggest" picks a hashtag suggestion when
the box is left with the caret right after a hashtag; "lines" drops line breaks from typed text (pasting keeps
them); "nopaste" also ignores pasting, so only typing line by line works. "laggy" (4.50.2) learns about a select-all late, so
Backspace straight after Ctrl+A deletes one letter instead of the caption TikTok started with ("suggest" does too).
"changed" has no file box (TikTok redesigned the page); "throws" is that page with a script that breaks
document.documentElement. "popups" (6.31.0) opens a tour and an offer over the editor. 5.13.0: every page has When to post (Now / Schedule) with a date and a time box, in English
(12/01/2026, 6:30 PM) or Spanish with "es" or "sched-es" (01/12/2026, 18:30); "schedoff" has no Schedule, "schedwrong"
puts its own time back. A scheduled post is recorded with scheduled_for (what the boxes showed). Every page shows a signed-in account (ACCOUNT_NAME, ACCOUNT_HANDLE) in its header.
5.24.0: start(listed=[{"vid", "caption"}, …], newest first) makes the content page TikTok Studio's real list of posts:
virtualised (only the rows near the screen are in the page, about 30, the rest are dropped as they scroll away) inside
a scrolling box of its own, loading PAGE more each time it's scrolled to its bottom (after LOAD_MS, as TikTok's
requests take a moment); srv.most is the most rows it ever had in the page at once. Each row has its cover image (/cover/<id>.jpg; srv.covers counts the requests). end_marker=True
shows "No more videos" once everything is loaded. list_page() is that page, for tests that only need the HTML.

    srv = fake_studio.start()          # srv.url, srv.posted (what was posted), srv.shutdown()
    srv = fake_studio.start(listed=fake_studio.many(900))     # srv.list_url: the content page
"""

from __future__ import annotations

import html
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# the signed-in account, as TikTok's header shows it: a fingerprint of the page (studio_auto.fingerprint) must not have it
ACCOUNT_NAME, ACCOUNT_HANDLE = "Mira Okonkwo", "@miraclips_77"
HEADER = (f'<header data-e2e=nav-profile><img class=avatar alt="{ACCOUNT_NAME}" width=8 height=8>'
          f'<span data-e2e=profile-nickname>{ACCOUNT_NAME}</span> <button data-e2e=account-menu>{ACCOUNT_HANDLE}</button></header>'
          f'<button class=switcher>{ACCOUNT_NAME} ▾</button>')
UPLOAD = """<!doctype html><html lang=en><meta charset=utf-8><title>TikTok Studio</title>
<body>""" + HEADER + """<h1>Upload video</h1>
<div id=pick><button onclick="document.getElementById('f').click()">Select video</button>
<input id=f type=file accept="video/*" style="display:none"></div>
<div id=editor hidden>
  <div data-e2e=caption_container><div class="public-DraftEditor-content" contenteditable=true id=cap></div></div>
  <div class=upload-status id=status>Uploading 0%</div>
  <div id=when data-e2e=schedule_container>When to post
    <label><input type=radio name=when value=now checked> <span>Now</span></label>
    <label id=sched-label><input type=radio name=when value=schedule id=sched-radio> <span id=sched-word>Schedule</span></label>
    <div id=pickers hidden><div data-e2e=schedule-date-input><input id=sdate></div><div data-e2e=schedule-time-input><input id=stime></div></div>
  </div>
  <button id=draft>Save draft</button> <button data-e2e=post_video_button id=post disabled>Post</button>
</div>
<div id=confirm hidden>Your video may not be eligible for the For You feed. <button id=postnow>Post now</button></div>
<script>
let file = null;
const FLAKY = location.search.includes('flaky=1');      // a page that ignores the first file and the first typing
const MODE = document.body.dataset.mode || '';
if (MODE === 'es') {
  document.getElementById('post').removeAttribute('data-e2e');
  document.getElementById('post').innerText = 'Publicar';
  document.getElementById('postnow').innerText = 'Publicar ahora';
  document.getElementById('draft').innerText = 'Guardar borrador';
}
// 5.13.0: When to post: Now or Schedule, with a date and a time box in the page's language: English (month first,
// 12-hour), Spanish (day first, 24-hour). 'schedoff': no Schedule; 'schedwrong': the time box keeps its own time.
(() => {
  const es = MODE === 'es' || MODE === 'sched-es';
  if (MODE === 'schedoff') { document.getElementById('when').remove(); return; }
  if (es) { document.documentElement.lang = 'es'; document.getElementById('sched-word').innerText = 'Programar'; }
  const d = document.getElementById('sdate'), t = document.getElementById('stime');
  const soon = new Date(Date.now() + 20 * 60000), p = x => String(x).padStart(2, '0');
  d.value = es ? `${p(soon.getDate())}/${p(soon.getMonth() + 1)}/${soon.getFullYear()}` : `${p(soon.getMonth() + 1)}/${p(soon.getDate())}/${soon.getFullYear()}`;
  const h = soon.getHours(), m = Math.floor(soon.getMinutes() / 5) * 5;
  t.value = es ? `${p(h)}:${p(m)}` : `${(h % 12) || 12}:${p(m)} ${h < 12 ? 'AM' : 'PM'}`;
  if (MODE === 'schedwrong') t.addEventListener('change', () => { setTimeout(() => { t.value = es ? '12:00' : '12:00 PM'; }, 0); });
  document.getElementById('sched-radio').addEventListener('change', () => {
    document.getElementById('pickers').hidden = false;
    document.getElementById('post').innerText = es ? 'Programar' : 'Schedule';
  });
  document.getElementById('sched-label').addEventListener('click', () => { document.getElementById('sched-radio').checked = true;
    document.getElementById('sched-radio').dispatchEvent(new Event('change')); });
})();
if (MODE === 'short') {
  document.getElementById('cap').addEventListener('input', () => {
    const c = document.getElementById('cap');
    if (c.innerText.length > 120) c.innerText = c.innerText.slice(0, 120);
  });
}
if (MODE === 'emoji') {     // a rich editor: emoji drawn as pictures, hashtags with invisible characters around them
  document.getElementById('cap').addEventListener('input', () => setTimeout(() => {
    const c = document.getElementById('cap');
    c.innerHTML = c.innerText.replace(/[&<>]/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[m])
      .replace(/\\p{Extended_Pictographic}\\ufe0f?/gu, m => `<img alt="${m}" width=16 height=16>`)
      .replace(/#\\w+/g, m => '\\u200b' + m + '\\u200b').replace(/\\n/g, '<br>');
  }, 50));
}
if (MODE === 'suggest') {  // TikTok's hashtag list: open while the caret is right after "#word"; leaving the box picks
  const cap = document.getElementById('cap');      // its top suggestion. Escape doesn't close it.
  cap.addEventListener('blur', () => {
    const t = cap.innerText;
    if (/#\\w+$/.test(t)) cap.innerText = t + 'viral';
  });
}
if (MODE === 'lines' || MODE === 'nopaste') {   // a rich editor that drops line breaks in typed text (pasting keeps them)
  const cap = document.getElementById('cap');
  cap.addEventListener('beforeinput', e => {
    if ((e.inputType === 'insertText' || e.inputType === 'insertCompositionText') && e.data && e.data.includes('\\n')) {
      e.preventDefault();
      document.execCommand('insertText', false, e.data.replace(/\\n/g, ''));
    }
  });
}
// 6.2.4: like TikTok's Draft.js editor, a delete it didn't handle itself (a script's execCommand('delete'), not a
// key) breaks it, and the page falls back to its error screen with only Upload and Retry left
(() => {
  const cap = document.getElementById('cap');
  let keyDelete = false;
  cap.addEventListener('keydown', e => { if (e.key === 'Backspace' || e.key === 'Delete') keyDelete = true; });
  cap.addEventListener('keyup', () => setTimeout(() => { keyDelete = false; }, 0));
  cap.addEventListener('input', e => {
    if (!(e.inputType || '').startsWith('delete') || keyDelete) return;
    document.getElementById('editor').remove();
    document.getElementById('pick').remove();
    document.body.insertAdjacentHTML('beforeend', '<p>Something went wrong</p><button id=retry>Retry</button>');
  });
})();
document.getElementById('cap').addEventListener('paste', e => {   // as Draft.js does: the pasted text, line breaks kept
  if (MODE === 'nopaste') return;
  const t = e.clipboardData && e.clipboardData.getData('text/plain');
  if (!t) return;
  e.preventDefault();
  t.split('\\n').forEach((ln, i) => { if (i) document.execCommand('insertParagraph'); if (ln) document.execCommand('insertText', false, ln); });
});
if (MODE === 'laggy' || MODE === 'suggest') {   // an editor (like Draft.js) that learns about a new selection a moment
  const cap = document.getElementById('cap');      // late: Backspace right after Ctrl+A deletes one letter, not all
  let selAt = -1e9;
  cap.addEventListener('keydown', e => {
    if (e.key === 'a' && (e.ctrlKey || e.metaKey)) selAt = performance.now();
    if (e.key === 'Backspace' && performance.now() - selAt < 60) {
      e.preventDefault();
      const t = cap.innerText;
      cap.innerText = t.slice(0, -1);
      const r = document.createRange(); r.selectNodeContents(cap); r.collapse(false);
      getSelection().removeAllRanges(); getSelection().addRange(r);
    }
  });
}
let ignoredFile = false, ignoredTyping = false;
document.getElementById('cap').addEventListener('input', () => {
  if (FLAKY && !ignoredTyping) { ignoredTyping = true; setTimeout(() => { document.getElementById('cap').innerText = file.name; }, 100); }
});
document.getElementById('f').addEventListener('change', e => {
  if (FLAKY && !ignoredFile) { ignoredFile = true; e.target.value = ''; return; }
  file = e.target.files[0];
  if (MODE === 'leave') window.addEventListener('beforeunload', ev => { ev.preventDefault(); ev.returnValue = ''; });
  document.getElementById('pick').hidden = true;
  document.getElementById('editor').hidden = false;
  document.getElementById('cap').innerText = file.name.replace(/\\.[^.]+$/, '');   // TikTok starts with the file name
  let pct = 0;
  if (MODE === 'fails') { setTimeout(() => { document.getElementById('status').innerText = "Couldn't upload. The video format isn't supported."; }, 400); return; }
  const t = setInterval(() => { pct += 25; document.getElementById('status').innerText = pct < 100 ? 'Uploading ' + pct + '%' : 'Uploaded';
    if (pct >= 100) { clearInterval(t); document.getElementById('post').disabled = false; } }, 300);
});
// 6.31.0 'popups': a tour and an offer to turn content checks on open over the editor and keep the caption box from
// getting any typing until they're closed; Turn on or Discard would be wrong
if (MODE === 'popups') document.getElementById('f').addEventListener('change', () => {
  for (const [text, buttons] of [['New: edit your cover here', ['Got it']], ['Turn on automatic content checks?', ['Cancel', 'Turn on']]]) {
    const d = document.createElement('div'); d.setAttribute('role', 'dialog'); d.innerHTML = '<p>' + text + '</p>';
    for (const w of buttons) { const b = document.createElement('button'); b.innerText = w; d.append(b);
      b.onclick = () => { d.remove(); if (w === 'Turn on') document.getElementById('post').remove(); }; }
    document.body.append(d);
  }
  document.getElementById('cap').addEventListener('beforeinput', e => { if (document.querySelector('[role=dialog]')) e.preventDefault(); });
});
if (MODE === 'blockedkeys') {
  document.getElementById('cap').addEventListener('keydown', e => { if (e.key === 'Backspace') e.preventDefault(); });
}
document.getElementById('post').onclick = () => {
  document.getElementById('confirm').hidden = false;
  if (MODE === 'blockedkeys') {
    const b = document.getElementById('postnow');
    b.disabled = true;
    setTimeout(() => { b.disabled = false; }, 850);
  }
};
document.getElementById('postnow').onclick = async () => {
  const sched = document.getElementById('sched-radio');
  await fetch('/posted', { method: 'POST', body: JSON.stringify({ name: file.name, size: file.size,
    caption: document.getElementById('cap').innerText,
    scheduled_for: sched && sched.checked ? document.getElementById('sdate').value + ' ' + document.getElementById('stime').value : '' }) });
  location.href = '/tiktokstudio/content';
};
</script>"""
LOGIN = """<!doctype html><meta charset=utf-8><title>Log in | TikTok</title>
<div id=login-modal><button id=signin onclick="document.cookie='signed=1; path=/'; location.href='/tiktokstudio/upload'">Log in</button></div>"""
CONTENT = "<!doctype html><meta charset=utf-8><title>Posts</title><p>Your video has been uploaded.</p>"
CHANGED = ("<!doctype html><html lang=en><meta charset=utf-8><title>TikTok Studio</title>" + HEADER +
           "<p>A redesigned page with no file box.</p><button data-e2e=new_upload_button>Upload</button>")
# a redesigned page whose own script breaks what a fingerprint reads first (document.documentElement)
THROWS = CHANGED + ("<script>Object.defineProperty(document, 'documentElement', "
                    "{ get() { throw new Error('page broke') } })</script>")


PAGE = 30          # posts the list loads at a time
LOAD_MS = 400      # how long loading the next ones takes
ROW_PX = 40        # a row's height
OVER = 8           # rows kept in the page above and below the screen (TikTok's list keeps about 30 in all)
# TikTok Studio's list of posts, as it behaves: only the rows near the screen exist; scrolling its own box to the bottom
# loads the next PAGE. Captions and ids are filled in from window.ALL
LIST = """<!doctype html><html lang=en><meta charset=utf-8><title>Posts | TikTok Studio</title>
<style>body{margin:0;font:14px sans-serif} #box{position:absolute;top:60px;bottom:0;left:0;right:0;overflow-y:auto}
.row{position:absolute;left:0;right:0;height:%(row)dpx;display:flex;gap:8px;align-items:center}
.row img{width:22px;height:36px;background:#333} #more{position:absolute;left:0;height:40px}</style>
<body>%(header)s<div id=box><div id=inner></div></div>
<script>
const ALL = %(all)s, PAGE = %(page)d, LOAD_MS = %(load)d, ROW = %(row)d, OVER = %(over)d, END_MARKER = %(end)s;
let loaded = Math.min(PAGE, ALL.length), loading = false;
const box = document.getElementById('box'), inner = document.getElementById('inner');
window.__most = 0;                       // the most rows the page ever had at once
function render() {
  inner.style.height = (loaded * ROW + (loaded < ALL.length || END_MARKER ? 40 : 0)) + 'px';
  const first = Math.max(0, Math.floor(box.scrollTop / ROW) - OVER);
  const last = Math.min(loaded, Math.ceil((box.scrollTop + box.clientHeight) / ROW) + OVER);
  inner.innerHTML = '';
  for (let i = first; i < last; i++) {
    const p = ALL[i], r = document.createElement('div');
    r.className = 'row'; r.style.top = (i * ROW) + 'px';
    r.innerHTML = `<a href="https://www.tiktok.com/@fake.account/video/${p.vid}"><img src="/cover/${p.vid}.jpg" alt=""></a>` +
      `<div><p class=cap></p><span>${new Date(p.at * 1000).toDateString()}</span></div>`;
    r.querySelector('.cap').innerText = p.caption;
    inner.append(r);
  }
  if (loaded < ALL.length || END_MARKER) {
    const m = document.createElement('div'); m.id = 'more'; m.style.top = (loaded * ROW) + 'px';
    m.innerText = loaded < ALL.length ? 'Loading…' : 'No more videos';
    if (loaded >= ALL.length) m.setAttribute('data-e2e', 'no-more-videos');
    inner.append(m);
  }
  const n = document.querySelectorAll('a[href*="/video/"]').length;
  if (n > window.__most) { window.__most = n; fetch('/most?n=' + n); }
}
box.addEventListener('scroll', () => {
  render();
  if (!loading && loaded < ALL.length && box.scrollTop + box.clientHeight >= box.scrollHeight - 10) {
    loading = true;
    setTimeout(() => { loaded = Math.min(ALL.length, loaded + PAGE); loading = false; render(); }, LOAD_MS);
  }
});
render();
</script>"""


def many(n: int, every: float = 4 * 3600, now: float = 0.0) -> list:
    """n posts, newest first, one every `every` seconds going back from now: [{vid, caption, at}] with TikTok-style ids
    (the time in their top 32 bits)."""
    now = int(now or time.time()) - 600
    return [{"vid": str(((now - int(i * every)) << 32) + 7 + i), "caption": f"Clip number {n - i} #fortnite #clips",
             "at": now - int(i * every)} for i in range(n)]


def list_page(listed: list, end_marker: bool = False) -> str:
    return LIST % {"row": ROW_PX, "header": HEADER, "all": json.dumps(listed), "page": PAGE, "load": LOAD_MS,
                   "over": OVER, "end": "true" if end_marker else "false"}


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body: str, code=200):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        srv = self.server
        signed = "signed=1" in (self.headers.get("Cookie") or "")
        if u.path == "/tiktokstudio/upload":
            if srv.mode == "changed":
                return self._send(CHANGED)
            if srv.mode == "throws":
                return self._send(THROWS)
            if (srv.mode == "login" or parse_qs(u.query).get("login")) and not signed:
                self.send_response(302)
                self.send_header("Location", "/login?redirect_url=/tiktokstudio/upload")
                self.end_headers()
                return
            if srv.mode == "flaky" and "flaky=1" not in u.query:
                self.send_response(302)
                self.send_header("Location", "/tiktokstudio/upload?flaky=1")
                self.end_headers()
                return
            return self._send(UPLOAD.replace("<body>", f"<body data-mode={srv.mode or 'none'}>", 1))
        if u.path == "/login":
            return self._send(LOGIN)
        if u.path.startswith("/cover/"):
            srv.covers += 1
            b = COVER
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if u.path == "/most":            # the most rows the list had in the page at once
            srv.most = max(srv.most, int(parse_qs(u.query).get("n", ["0"])[0]))
            return self._send("ok")
        if u.path == "/tiktokstudio/content" and srv.listed:
            return self._send(list_page(srv.listed, srv.end_marker))
        if u.path == "/tiktokstudio/content":
            # 5.9.0: the list of your posts, newest first, each with its link and caption (studio_auto.post_link)
            rows = "".join(f'<div class=row><a href="https://www.tiktok.com/@fake.account/video/{p.get('vid') or ((int(time.time()) << 32) + i)}">'
                           f'<img alt=""></a><p>{html.escape(p.get("caption", ""))}</p></div>'
                           for i, p in reversed(list(enumerate(srv.posted))))
            return self._send(CONTENT + rows)
        self._send("not here", 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if self.path == "/posted":
            self.server.posted.append(dict(json.loads(self.rfile.read(n) or b"{}"), vid=str((int(time.time()) << 32) + len(self.server.posted))))   # 5.16.0: an id made now, as TikTok's are
        self._send("ok")


# the smallest JPEG there is: what a cover request gets
COVER = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c"
                      "20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f00000105010101010101"
                      "0000000000000000010203040506070809000affda0008010100003f00d2cf20ffd9")


def start(mode: str = "", listed: list | None = None, end_marker: bool = False) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    srv.daemon_threads = True
    srv.posted, srv.mode = [], mode
    srv.listed, srv.end_marker, srv.covers, srv.most = list(listed or []), end_marker, 0, 0
    srv.url = f"http://127.0.0.1:{srv.server_address[1]}/tiktokstudio/upload"
    srv.list_url = f"http://127.0.0.1:{srv.server_address[1]}/tiktokstudio/content"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
