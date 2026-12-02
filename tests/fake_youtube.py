"""
A stand-in for YouTube Studio's upload dialog, for tests of youtube_auto (the real one needs a Google account). Moved
out of tests/test_youtube_auto.py (5.13.0) so the scheduling tests use the same page. Modes: login, channel,
renamedlink, deafkids, nodetails (see the page's script); 5.13.0: "schedule" (the visibility step's Schedule section,
in English: "Dec 1, 2026" and "6:30 PM"), "schedule-de" (German: "01.12.2026" and "18:30"), "schedule-off" (no
Schedule section), "schedule-wrong" (the time box keeps its own value: what was typed isn't what it shows); 5.19.0:
"renamedboxes" and "latename" (see the page's script).

    srv = fake_youtube.start(mode)     # srv.url, srv.shutdown(); the page sets window.__scheduled = {date, time}
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

UPLOAD = """<!doctype html><meta charset=utf-8><title>Channel content - YouTube Studio</title>
<body><h1>Upload videos</h1>
<ytcp-uploads-file-picker><button onclick="document.getElementById('f').click()">Select files</button>
<input id=f type=file name=Filedata style="display:none"></ytcp-uploads-file-picker>
<div id=details hidden>
  <div id=title-textarea><div id=textbox contenteditable=true aria-label="Add a title that describes your video"></div></div>
  <ytcp-video-info>Video link <a href="https://youtube.com/shorts/BGQWPY4IigY">https://youtube.com/shorts/BGQWPY4IigY</a></ytcp-video-info>
  <div id=description-textarea><div id=textbox contenteditable=true aria-label="Tell viewers about your video"></div></div>
  <div id=audience>Is this video made for kids? <input type=radio name=kids id=kids-yes> <input type=radio name=kids id=kids-no>
    <tp-yt-paper-radio-button name=VIDEO_MADE_FOR_KIDS_MFK onclick="window.__kids = 'yes'; pick(this)">Yes, it's made for kids</tp-yt-paper-radio-button>
    <tp-yt-paper-radio-button name=VIDEO_MADE_FOR_KIDS_NOT_MFK onclick="window.__kids = 'no'; pick(this)">No, it's not made for kids</tp-yt-paper-radio-button></div>
  <button id=toggle-button onclick="document.getElementById('tags-container').hidden = false">Show more</button>
  <div id=tags-container hidden><input id=text-input aria-label=Tags></div>
  <button id=publish onclick="window.__published = true">Publish</button>
</div>
<ytcp-uploads-dialog>
  <button id=next-button onclick="window.__step++; if (window.__step >= 3) { this.hidden = true; document.getElementById('vis').hidden = false }">Next</button>
  <div id=vis hidden>
    <tp-yt-paper-radio-button name=PRIVATE onclick="window.__vis = 'PRIVATE'; pick(this)">Private</tp-yt-paper-radio-button>
    <tp-yt-paper-radio-button name=UNLISTED onclick="window.__vis = 'UNLISTED'; pick(this)">Unlisted</tp-yt-paper-radio-button>
    <tp-yt-paper-radio-button name=PUBLIC onclick="window.__vis = 'PUBLIC'; pick(this)">Public</tp-yt-paper-radio-button>
    <div id=schedule-section>
      <tp-yt-paper-radio-button name=SCHEDULE id=schedule-radio-button onclick="pick(this); window.__sched = true; document.getElementById('sched-pickers').hidden = false; document.getElementById('done-button').innerText = SCHED_WORD">Schedule</tp-yt-paper-radio-button>
      <div id=sched-pickers hidden>
        <ytcp-text-dropdown-trigger id=datepicker-trigger><input id=sdate></ytcp-text-dropdown-trigger>
        <div id=time-of-day-container><input id=stime></div>
      </div>
    </div>
    <button id=done-button onclick="done(this)">Publish</button>
  </div>
</ytcp-uploads-dialog>
<script>
// a paper radio button: chosen when clicked (aria-checked), the others in its group not; 'deafkids' ignores the click
function pick(e) {
  if (MODE === 'deafkids' && /KIDS/.test(e.getAttribute('name'))) return;
  for (const o of e.parentElement.querySelectorAll('tp-yt-paper-radio-button')) o.setAttribute('aria-checked', 'false');
  e.setAttribute('aria-checked', 'true');
}
window.__published = false; window.__step = 0; window.__kids = ''; window.__vis = ''; window.__sched = false; window.__scheduled = null;
// 5.13.0: the visibility step's Schedule: a date and a time box in the page's language (English: "Dec 1, 2026", "6:00
// PM"; German with 'schedule-de': "01.12.2026", "18:00"); 'schedule-off': no Schedule; 'schedule-wrong': the time box
// puts its own time back. Done (now saying Schedule) records what the boxes showed in window.__scheduled.
const DE = MODE === 'schedule-de';
const SCHED_WORD = DE ? 'Planen' : 'Schedule';
if (DE) document.documentElement.lang = 'de';
if (MODE === 'schedule-off') document.getElementById('schedule-section').remove();
else {
  document.getElementById('sdate').value = DE ? '01.12.2026' : 'Dec 1, 2026';
  document.getElementById('stime').value = DE ? '18:00' : '6:00 PM';
  if (MODE === 'schedule-wrong') document.getElementById('stime').addEventListener('change', e => { setTimeout(() => { e.target.value = '6:00 PM'; }, 0); });
}
function done(b) {
  if (window.__sched) window.__scheduled = { date: document.getElementById('sdate').value, time: document.getElementById('stime').value };
  else window.__published = true;
  b.remove(); document.body.append(document.createElement('ytcp-video-share-dialog'));
}
// 5.19.0: 'renamedboxes': the title and description boxes without the ids and labels looked for first (the description
// in its own ytcp-video-description); 'latename': YouTube names the video after its file again a moment after the
// title was typed (as it does while it reads a long file)
const titleBox = document.querySelector('#title-textarea #textbox');
if (MODE === 'renamedboxes') {
  const t = document.getElementById('title-textarea'), d = document.getElementById('description-textarea');
  t.removeAttribute('id'); titleBox.removeAttribute('aria-label');
  const w = document.createElement('ytcp-video-description'); d.replaceWith(w); w.append(d); d.removeAttribute('id');
}
const f = document.getElementById('f');
f.addEventListener('change', () => {
  if (MODE === 'nodetails') return;
  const name = f.files[0].name.replace(/\\.[^.]+$/, '');
  setTimeout(() => {
    document.getElementById('details').hidden = false;
    titleBox.innerText = name;
    if (MODE === 'latename') setTimeout(() => { titleBox.innerText = name; }, 1200);
  }, 300);
});
</script>"""


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        mode = self.server.mode
        if u.path == "/signin":
            self.server.signed = True
            return self._send("<!doctype html><title>Signed in</title><script>location.href='/upload'</script>")
        if u.path.startswith("/upload"):
            if mode == "login" and not self.server.signed:
                return self._send("<!doctype html><title>Sign in</title><body>Sign in to continue to YouTube"
                                  "<script>history.replaceState(null, '', '/signin-page'); window.__login = 1</script>")
            if mode == "channel":
                return self._send("<!doctype html><html lang=en><title>Create your channel</title><body>"
                                  "<ytd-channel-name>Mira Okonkwo</ytd-channel-name> Create a channel first"
                                  "<button>Create channel</button><button aria-label='Account'>Mira Okonkwo</button>")
            page = UPLOAD.replace("<script>", f"<script>const MODE = {mode!r};", 1)
            if mode == "renamedlink":
                # YouTube Studio's markup on 2026-11-30: the link's span is ytcpVideoInfoVideoUrlFadeable, and only
                # the fallback finds it when the ytcp-video-info element isn't there
                page = page.replace(
                    '<ytcp-video-info>Video link <a href="https://youtube.com/shorts/BGQWPY4IigY">https://youtube.com/shorts/BGQWPY4IigY</a></ytcp-video-info>',
                    '<div class=ytcpVideoInfoRow><div class=ytcpVideoInfoValue><span class="ytcpVideoInfoVideoUrlFadeable '
                    'ytcpVideoInfoVideoUrlFadeableShown"><a href="https://youtu.be/BGQWPY4IigY">https://youtu.be/BGQWPY4IigY</a>'
                    '</span></div></div>')
            return self._send(page)
        self._send("not found", 404)

    def _send(self, html, code=200):
        b = html.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def start(mode=""):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    srv.mode, srv.signed = mode, False
    srv.url = f"http://127.0.0.1:{srv.server_address[1]}/upload"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
