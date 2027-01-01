"""
A stand-in for YouTube Studio's upload dialog, for tests of youtube_auto (the real one needs a Google account). Moved
out of tests/test_youtube_auto.py (5.13.0) so the scheduling tests use the same page. Modes: login, channel,
renamedlink, deafkids, nodetails (see the page's script); 5.13.0: "schedule" (the visibility step's Schedule section,
in English: "Dec 1, 2026" and "6:30 PM"), "schedule-de" (German: "01.12.2026" and "18:30"), "schedule-off" (no
Schedule section), "schedule-wrong" (the time box keeps its own value: what was typed isn't what it shows); 5.19.0:
"renamedboxes" and "latename" (see the page's script); 5.33.0: "checking" (Publish asks first: "We're still checking
your content", Go back or Publish anyway).

    srv = fake_youtube.start(mode)     # srv.url, srv.shutdown(); the page sets window.__scheduled = {date, time}

5.24.0: start(shorts=[{"id", "title", "at"}, …], newest first) adds YouTube Studio's channel pages: srv.home_url is the
channel's dashboard (/channel/<CHANNEL>/), and /channel/<CHANNEL>/videos/short its list of Shorts, in pages of 30 rows
(10, 30 or 50, chosen in the footer's "Rows per page", #page-size) with a Next page button (#navigate-after, aria-disabled
on the last page). Each row is a ytcp-video-row with its link, title, date and cover image (/cover/<id>.jpg; srv.covers
counts the requests). srv.sizes records the page sizes chosen.
6.8.0: start(videos=[{"id", "title", "at", "length"}, …]) adds the long-form list, /channel/<CHANNEL>/videos/upload,
the same table with each video's length ("1:02:03") on its thumbnail, as YouTube Studio's Videos tab shows it.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

UPLOAD = """<!doctype html><meta charset=utf-8><title>Channel content - YouTube Studio</title>
<body><h1>Upload videos</h1>
<ytcp-uploads-file-picker><button onclick="document.getElementById('f').click()">Select files</button>
<input id=f type=file name=Filedata style="display:none"></ytcp-uploads-file-picker>
<ytcp-uploads-dialog>
<div id=details hidden>
  <div id=title-textarea><div id=textbox contenteditable=true aria-label="Add a title that describes your video"></div></div>
  <ytcp-video-info>Video link <a href="https://youtube.com/shorts/BGQWPY4IigY">https://youtube.com/shorts/BGQWPY4IigY</a></ytcp-video-info>
  <div id=description-textarea><div id=textbox contenteditable=true aria-label="Tell viewers about your video"></div></div>
  <div id=audience>Is this video made for kids? <input type=radio name=kids id=kids-yes> <input type=radio name=kids id=kids-no>
    <tp-yt-paper-radio-button name=VIDEO_MADE_FOR_KIDS_MFK onclick="window.__kids = 'yes'; pick(this)">Yes, it's made for kids</tp-yt-paper-radio-button>
    <tp-yt-paper-radio-button name=VIDEO_MADE_FOR_KIDS_NOT_MFK onclick="window.__kids = 'no'; pick(this)">No, it's not made for kids</tp-yt-paper-radio-button></div>
  <button id=toggle-button onclick="document.getElementById('tags-container').hidden = !document.getElementById('tags-container').hidden">Show more</button>
  <div id=tags-container hidden>
    <input id=text-input aria-label=Tags>
    <button id=video-language role=combobox aria-label="Video language" onclick="setTimeout(() => document.getElementById('english').hidden = false, 150)">Select</button>
    <button role=option id=english value=en hidden onclick="window.__language = 'en'; document.getElementById('video-language').textContent = this.textContent; this.hidden = true">English (United States)</button>
  </div>
  <button id=publish onclick="window.__published = true">Publish</button>
</div>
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
// 5.33.0: 'checking': YouTube is still checking the video, so Publish (or Schedule) asks first, with Go back and Publish
// anyway (the dialog stays in the page, hidden, once answered, as YouTube's does); 'checking-back' only Go back works
window.__asked = 0;
function done(b) {
  if (MODE.startsWith('checking') && !window.__anyway) {
    window.__asked++;
    let d = document.querySelector('ytcp-prechecks-warning-dialog');
    if (!d) {
      d = document.createElement('ytcp-prechecks-warning-dialog');
      d.innerHTML = "<tp-yt-paper-dialog><h2>We're still checking your content</h2><p>We'll let you know if we find any issues.</p>"
        + '<ytcp-button id=primary-action-button><button>Go back</button></ytcp-button>'
        + '<ytcp-button id=secondary-action-button><button>Publish anyway</button></ytcp-button></tp-yt-paper-dialog>';
      document.body.append(d);
      d.querySelector('#primary-action-button').onclick = () => { d.hidden = true; };
      if (MODE === 'checking') d.querySelector('#secondary-action-button').onclick = () => { d.hidden = true; window.__anyway = true; done(b); };
    }
    d.hidden = false;
    return;
  }
  if (MODE === 'lost-wizard') { b.remove(); return; }
  if (window.__sched) window.__scheduled = { date: document.getElementById('sdate').value, time: document.getElementById('stime').value };
  else window.__published = true;
  b.remove();
  if (MODE === 'moderncontrols') {
    const toast = document.createElement('div'); toast.setAttribute('role', 'status'); toast.textContent = 'Video published'; document.body.append(toast);
  } else document.body.append(document.createElement('ytcp-video-share-dialog'));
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
// 6.6.5 'lazylanguage': the Video language picker is drawn a second after Show more opens (YouTube builds that section
// when it's opened): pressing Show more again then closes it before the picker is there
if (MODE === 'lazylanguage') {
  const box = document.getElementById('tags-container');
  const lang = document.getElementById('video-language'), en = document.getElementById('english');
  lang.remove(); en.remove();
  new MutationObserver(() => { if (!box.hidden && !lang.isConnected) setTimeout(() => { if (!box.hidden) box.append(lang, en); }, 1000); })
    .observe(box, {attributes: true, attributeFilter: ['hidden']});
}
if (MODE === 'slowcontrols') {
  document.querySelector('ytcp-video-info').remove();
  const next = document.getElementById('next-button'), doneButton = document.getElementById('done-button');
  next.disabled = true;
  doneButton.disabled = true;
  next.addEventListener('click', () => {
    if (window.__step === 3) setTimeout(() => { doneButton.disabled = false; }, 750);
  });
  document.getElementById('f').addEventListener('change', () => setTimeout(() => { next.disabled = false; }, 2300));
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


CHANNEL = "UCfakechannel0000000000a"
HOME = "<!doctype html><meta charset=utf-8><title>Channel dashboard - YouTube Studio</title><body><h1>Channel dashboard</h1>"
SHORTS = """<!doctype html><meta charset=utf-8><title>Channel content - YouTube Studio</title>
<body><h1>Channel content</h1><div id=tabs>%(tabs)s</div>
<div id=rows></div>
<ytcp-table-footer>Rows per page:
  <ytcp-select id=page-size><div id=trigger role=button tabindex=0></div></ytcp-select>
  <span class=page-description></span>
  <ytcp-icon-button id=navigate-before aria-label="Previous page" role=button>&lt;</ytcp-icon-button>
  <ytcp-icon-button id=navigate-after aria-label="Next page" role=button>&gt;</ytcp-icon-button>
</ytcp-table-footer>
<script>
const ALL = %(all)s;
let size = 30, page = 0;
const fmt = t => new Date(t * 1000).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric'});
function show(after = 250) {        // YouTube redraws the table a moment after a change, as it fetches the page: until then the old rows stay
  setTimeout(() => {
    const rows = document.getElementById('rows');
    rows.innerHTML = '';
    for (const v of ALL.slice(page * size, (page + 1) * size)) {
      const r = document.createElement('ytcp-video-row');
      r.innerHTML = `<a href="/video/${v.id}/edit"><img src="/cover/${v.id}.jpg" alt="">` +
        (v.len ? `<div class=thumb-overlay><span id=overlay-time-status> ${v.len} </span></div>` : '') + `</a>` +
        `<div id=video-title></div><div class="tablecell-date">${fmt(v.at)}<br>Published</div>`;
      r.querySelector('#video-title').innerText = v.title;
      rows.append(r);
    }
    const last = (page + 1) * size >= ALL.length;
    document.querySelector('.page-description').innerText = `${page * size + 1}–${Math.min(ALL.length, (page + 1) * size)} of ${ALL.length}`;
    document.getElementById('navigate-after').setAttribute('aria-disabled', String(last));
    document.getElementById('trigger').innerText = String(size);
  }, after);
}
document.getElementById('navigate-after').onclick = e => {
  if (e.currentTarget.getAttribute('aria-disabled') === 'true') return;
  page++; show();
};
document.getElementById('trigger').onclick = () => {      // the menu opens in a popup at the end of the page
  const box = document.createElement('tp-yt-paper-listbox');
  box.setAttribute('role', 'listbox');
  for (const n of [10, 30, 50]) {
    const it = document.createElement('tp-yt-paper-item');
    it.setAttribute('role', 'option'); it.innerText = String(n);
    it.onclick = () => { size = n; page = 0; box.remove(); fetch('/size?n=' + n); show(1500); };
    box.append(it);
  }
  document.body.append(box);
};
show();
</script>"""


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        mode = self.server.mode
        if u.path.startswith("/cover/"):
            self.server.covers += 1
            return self._send("", content_type="image/jpeg")
        if u.path == "/size":
            self.server.sizes.append(int(u.query.split("=")[-1]))
            return self._send("ok")
        if u.path == f"/channel/{CHANNEL}/":
            return self._send(HOME)
        if u.path == f"/channel/{CHANNEL}/videos/short":
            import json
            return self._send(SHORTS % {"all": json.dumps(self.server.shorts), "tabs": '<a href="#">Videos</a> <b>Shorts</b>'})
        if u.path == f"/channel/{CHANNEL}/videos/upload":
            import json
            self.server.lists.append("upload")
            rows = [dict(v, len=_clock(v.get("length"))) for v in self.server.videos]
            return self._send(SHORTS % {"all": json.dumps(rows), "tabs": '<b>Videos</b> <a href="#">Shorts</a>'})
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
            if mode == "dashboard" and not u.query:
                return self._send("<!doctype html><button id='create-icon' onclick=\"document.getElementById('upload-video').hidden=false\">Create</button>"
                                  "<button id='upload-video' hidden onclick=\"location.href='/upload?picker=1'\">Upload videos</button>")
            page = UPLOAD.replace("<script>", f"<script>const MODE = {mode!r};", 1)
            if mode == "moderncontrols":
                page = page.replace("tp-yt-paper-radio-button", "ytcp-radio-button")
                page = page.replace("<ytcp-uploads-dialog>", "<ytcp-uploads-dialog><button id='next-button' hidden>Old next</button><button id='done-button' hidden>Old publish</button>", 1)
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

    def _send(self, html, code=200, content_type="text/html; charset=utf-8"):
        b = html.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def _clock(secs) -> str:
    if not secs:
        return ""
    secs = int(secs)
    h, m, x = secs // 3600, secs // 60 % 60, secs % 60
    return f"{h}:{m:02d}:{x:02d}" if h else f"{m}:{x:02d}"


def many(n: int, every: float = 2 * 86400, now: float = 0.0) -> list:
    """n Shorts, newest first, one every `every` seconds going back from now: [{id, title, at}] (11-character ids)."""
    import time
    now = int(now or time.time()) - 3600
    return [{"id": f"s{i:010d}", "title": f"Short number {n - i}", "at": now - int(i * every)} for i in range(n)]


def start(mode="", shorts=None, videos=None):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    srv.daemon_threads = True
    srv.mode, srv.signed = mode, False
    srv.shorts, srv.covers, srv.sizes = list(shorts or []), 0, []
    srv.videos, srv.lists = list(videos or []), []
    srv.url = f"http://127.0.0.1:{srv.server_address[1]}/upload"
    srv.home_url = f"http://127.0.0.1:{srv.server_address[1]}/channel/{CHANNEL}/"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
