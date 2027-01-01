"""
YouTube Studio as one page that takes several uploads (6.31.0), for the tests of Upload all: unlike fake_youtube.py's
page (one upload each time it loads), this one behaves as Studio does over a whole batch:

  - Create › Upload videos opens a new upload dialog, on the same page; the dialog before it stays in the page, hidden
  - publishing shows the "Video published" dialog (kept in the page, hidden, once closed), and the video goes on being
    sent afterwards, shown in the progress list at the bottom; loading the page again cancels what isn't sent
  - closing an unpublished dialog leaves a private draft

What the page did is on the server: srv.videos_ [{title, description, vis, kids, language, state}] by the order they
came in ("draft", "published"; "cancelled" when the page was left while it was still being sent), srv.loads (times the
upload page was loaded) and srv.tabs (pages open at once, at most).

    srv = fake_youtube_page.start(language="missing", send=2.0)
    language  "ok" | "missing" (no Video language picker) | "named" (its label is only text beside it)
              | "deaf" (choosing a language does nothing)
    send      seconds each video takes to be sent
    limit     how many videos YouTube takes before "Daily upload limit reached"
    late      YouTube puts the file's name back as the title a moment after it's typed
    checks    True: Publish asks "We're still checking your content" first, with YouTube's own button ids: Go back is
              the primary button, Publish anyway the secondary one (6.31.1). "words": in a language Clip Radar doesn't know
              "published": it publishes, and "Video published" says it's still checking (6.41.0)
              6.52.0: "swap": an old question without buttons still in the page, and the new one has Publish anyway as the
              primary button and Got it as the secondary; "gotit": Got it is all there is, the first two times Publish is
              pressed; "gotit-closes": Got it closes the upload dialog too
    next      "vanish": Next closes the dialog; "limit": Next says the day's limit is reached (6.52.0)
    deaf_publish  how many presses of Publish do nothing (6.31.1)
    thumb     False: no box for a thumbnail (6.39.0; what went in the box is "thumb" in videos_). 6.52.0: "drops": the first
              one put in is ignored; "loses": it's gone again once who it's for is chosen, once; "never": it's never taken
    create    False: no Create button (the page can only be loaded again)
    related   6.69.0, where a Short's Related video is: "" (nowhere: no advanced features), "dialog" (the upload dialog's
              details), "edit" (only on the Short's own page, /video/<id>/edit: srv.edit_url), "words" (as "edit", found by its
              words alone), "nosave" (that page's Save does nothing), "deaf" (picking a video does nothing)
    had       the long video a Short's own page shows as set already, by its id; "?": the field says nothing
    library   [(id, title)]: the channel's videos in its list; what was set is "related" in videos_, by its id

Its elements have the names YouTube's real page had on 2026-12-31 (scripts/studio_check.py --related); "dialog" is a guess.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

PAGE = r"""<!doctype html><html lang=en><meta charset=utf-8><title>Channel content - YouTube Studio</title>
<body><h1>Channel content</h1>
<ytcp-button id=create-icon role=button aria-label=Create>Create</ytcp-button>
<div id=menu hidden><tp-yt-paper-item id=text-item-0 role=menuitem>Upload videos</tp-yt-paper-item>
<tp-yt-paper-item id=text-item-1 role=menuitem>Go live</tp-yt-paper-item></div>
<ytcp-multi-progress-monitor hidden></ytcp-multi-progress-monitor>
<script>
const O = %(opts)s;
const me = Math.random().toString(36).slice(2);
const post = (path, d) => fetch(path, {method: 'POST', body: JSON.stringify(Object.assign({page: me}, d)), keepalive: true});
post('/open', {});
addEventListener('pagehide', () => navigator.sendBeacon('/close', JSON.stringify({page: me})));
const videos = [];
// a Short's Related video: a field that opens a list of the channel's videos, with a search in it
function relatedField(picked) {
  const f = document.createElement(O.related === 'words' ? 'div' : 'ytcp-shorts-content-links-picker');
  f.innerHTML = '<div><span>Related video</span></div><div class=now>None</div>'
    + (O.related === 'words' ? '<button class=open>Edit</button>' : '<ytcp-text-dropdown-trigger id=linked-video-editor-link class=open role=button aria-label=Select style="display:inline-block;width:60px;height:20px"></ytcp-text-dropdown-trigger>');
  // as the real page: "None" first, then the title of the video that's set
  if (O.had) setTimeout(() => { f.querySelector('.now').innerText = O.had === '?' ? '' : O.library.find(v => v[0] === O.had)[1]; }, 800);
  f.querySelector('.open').onclick = () => setTimeout(() => {
    const p = document.createElement('ytcp-video-pick-dialog');
    // closed, YouTube's leaves everything in the page with only the inner box hidden (seen 2026-12-31)
    const shut = () => { p.querySelector('tp-yt-paper-dialog').style.display = 'none'; };
    p.innerHTML = '<ytcp-dialog id=inner-dialog><tp-yt-paper-dialog role=dialog><button id=close aria-label=Close>x</button><input placeholder="Search your videos"><div class=cards></div></tp-yt-paper-dialog></ytcp-dialog>';
    const draw = q => {
      p.querySelector('.cards').innerHTML = '';
      for (const [id, title] of O.library.filter(v => q ? v[1].toLowerCase().includes(q.toLowerCase()) : true).slice(0, 2)) {
        const c = document.createElement('ytcp-entity-card');
        c.innerHTML = `<img width=40 height=22 src="/vi/${id}/mqdefault.jpg"><span></span>`; c.querySelector('span').innerText = title;
        c.onclick = () => { shut(); if (O.related === 'deaf') return;
          f.querySelector('.now').innerText = title; picked(id); };
        p.querySelector('.cards').append(c);
      }
    };
    p.querySelector('input').oninput = e => setTimeout(() => draw(e.target.value), 200);
    p.querySelector('#close').onclick = shut;
    draw(''); document.body.append(p);
  }, 150);
  return f;
}
function monitor() {
  const m = document.querySelector('ytcp-multi-progress-monitor');
  const busy = videos.filter(v => v.file);
  m.hidden = !busy.length;
  m.innerHTML = busy.map(v => `<div class=row><span class=progress-label>${v.pct < 100 ? 'Uploading ' + v.pct + '%%' : 'Checks complete. No issues found.'}</span></div>`).join('');
  for (const v of videos) if (v.label) v.label.innerText = v.pct < 100 ? 'Uploading ' + v.pct + '%% ... 1 minute left' : 'Checks running ...';
}
function send(v) {
  const t0 = performance.now();
  const t = setInterval(() => {
    v.pct = Math.min(100, Math.floor((performance.now() - t0) / (O.send * 10)));
    monitor();
    if (v.pct >= 100) { clearInterval(t); post('/sent', {n: v.n}); }
  }, 100);
}
function radio(name, text, on) {
  const r = document.createElement('tp-yt-paper-radio-button');
  r.setAttribute('name', name); r.innerText = text;
  r.onclick = () => { for (const o of r.parentElement.children) o.setAttribute('aria-checked', 'false'); r.setAttribute('aria-checked', 'true'); on(name); };
  return r;
}
function dialog() {
  const v = {n: 0, pct: 0, step: 0, kids: '', vis: '', language: '', state: ''};
  const d = document.createElement('ytcp-uploads-dialog');
  d.innerHTML = `<button id=close-button aria-label=Close>x</button><div class=error-area></div>
    <ytcp-uploads-file-picker><button>Select files</button><input type=file name=Filedata multiple style="display:none"></ytcp-uploads-file-picker>
    <div class=details hidden>
      <div id=title-textarea><div id=textbox contenteditable=true aria-label="Add a title that describes your video"></div></div>
      <div id=description-textarea><div id=textbox contenteditable=true aria-label="Tell viewers about your video"></div></div>
      <ytcp-video-info><a></a></ytcp-video-info>
      <ytcp-thumbnail-uploader class=thumbs><button>Upload file</button><input type=file accept="image/*" style="display:none"></ytcp-thumbnail-uploader>
      <div class=kids></div>
      <ytcp-button id=toggle-button>Show more</ytcp-button>
      <div class=more hidden><div id=tags-container><input id=text-input aria-label=Tags></div><div class=lang></div></div>
    </div>
    <div class=other hidden>Video elements</div><div class=vis hidden></div>
    <div class=foot hidden><ytcp-video-upload-progress><span class="progress-label"></span></ytcp-video-upload-progress>
      <ytcp-button id=next-button>Next</ytcp-button><ytcp-button id=done-button hidden>Publish</ytcp-button></div>`;
  const $ = s => d.querySelector(s);
  $('.kids').append(radio('VIDEO_MADE_FOR_KIDS_MFK', "Yes, it's made for kids", () => { v.kids = 'yes'; }),
                    radio('VIDEO_MADE_FOR_KIDS_NOT_MFK', "No, it's not made for kids", () => { v.kids = 'no'; }));
  for (const [n, t] of [['PRIVATE', 'Private'], ['UNLISTED', 'Unlisted'], ['PUBLIC', 'Public']])
    $('.vis').append(radio(n, t, x => { v.vis = x; }));
  $('#toggle-button').onclick = () => { $('.more').hidden = !$('.more').hidden; $('#toggle-button').innerText = $('.more').hidden ? 'Show more' : 'Show less'; };
  let drops = O.thumb === 'drops' ? 1 : O.thumb === 'never' ? 99 : 0, loses = O.thumb === 'loses';
  if (O.thumb) $('.thumbs input').onchange = e => {
    if (drops-- > 0) return;
    v.thumb = e.target.files[0].name;
    const i = document.createElement('img'); i.src = URL.createObjectURL(e.target.files[0]); i.width = 40; i.height = 22;
    setTimeout(() => $('.thumbs').append(i), 400);
  }; else $('.thumbs').remove();
  $('.kids').addEventListener('click', () => { if (loses) { loses = false; v.thumb = ''; $('.thumbs img').remove(); } });
  if (O.language !== 'missing') {
    const trig = document.createElement('ytcp-dropdown-trigger'), list = document.createElement('div');
    trig.setAttribute('role', 'button'); trig.innerText = 'Select'; list.hidden = true;
    if (O.language !== 'named') trig.setAttribute('aria-label', 'Video language');
    for (const w of ['Danish', 'English (Australia)', 'English', 'French']) {
      const i = document.createElement('tp-yt-paper-item'); i.innerText = w;
      i.onclick = () => { list.hidden = true; if (O.language !== 'deaf') { trig.innerText = w; v.language = w; } };
      list.append(i);
    }
    trig.onclick = () => { setTimeout(() => { list.hidden = false; }, 150); };
    const box = document.createElement('div'), label = document.createElement('span');
    label.innerText = 'Video language'; box.append(label, trig); $('.lang').append(box, list);
  }
  if (O.related === 'dialog') $('.details').append(relatedField(id => { v.related = id; }));
  const title = d.querySelector('#title-textarea #textbox'), desc = d.querySelector('#description-textarea #textbox');
  $('input[type=file]').addEventListener('change', async e => {
    v.file = e.target.files[0].name.replace(/\.[^.]+$/, '');
    const r = await (await post('/file', {name: v.file})).json();
    if (r.limit) { v.file = ''; $('.error-area').innerText = 'Daily upload limit reached'; return; }
    v.n = r.n; v.label = $('.progress-label'); videos.push(v); send(v);
    setTimeout(() => {
      $('ytcp-uploads-file-picker').hidden = true; $('.details').hidden = false; $('.foot').hidden = false;
      title.innerText = v.file;
      const a = $('ytcp-video-info a'); a.href = a.innerText = 'https://youtu.be/video' + String(v.n).padStart(6, '0');
      if (O.late) setTimeout(() => { title.innerText = v.file; }, 900);
    }, 300);
  });
  $('#next-button').onclick = () => {
    if (O.next === 'vanish') { d.remove(); return; }
    if (O.next === 'limit') { $('.error-area').innerText = 'Daily upload limit reached'; return; }
    v.step++;
    $('.details').hidden = true; $('.other').hidden = v.step >= 3; $('.vis').hidden = v.step < 3;
    if (v.step >= 3) { $('#next-button').hidden = true; $('#done-button').hidden = false; }
  };
  const save = state => post('/save', {n: v.n, title: title.innerText, description: desc.innerText, vis: v.vis, kids: v.kids, language: v.language, thumb: v.thumb || '', related: v.related || '', state});
  $('#close-button').onclick = () => { if (v.n && !v.state) { v.state = 'draft'; save('draft'); } d.hidden = true; };
  let deaf = O.deaf_publish, sure = false, gotit = String(O.checks).startsWith('gotit') ? 2 : 0;
  $('#done-button').onclick = async () => {
    if (!v.kids || !v.vis || v.state === 'published') return;
    if (deaf > 0) { deaf--; return; }
    if (gotit > 0) {
      gotit--;
      const c = document.createElement('ytcp-prechecks-warning-dialog');
      c.innerHTML = "<tp-yt-paper-dialog role=dialog><h2>We're still checking your content</h2><ytcp-button id=primary-action-button><button>Got it</button></ytcp-button></tp-yt-paper-dialog>";
      c.querySelector('button').onclick = () => { c.hidden = true; if (O.checks === 'gotit-closes') d.hidden = true; };
      document.body.append(c);
      return;
    }
    if (O.checks === 'swap' && !sure) {
      const old = document.createElement('ytcp-prechecks-warning-dialog');
      old.innerHTML = "<tp-yt-paper-dialog role=dialog>We're still checking your content</tp-yt-paper-dialog>";
      const c = document.createElement('ytcp-prechecks-warning-dialog');
      c.innerHTML = `<tp-yt-paper-dialog role=dialog><h2>We're still checking your content</h2>
        <ytcp-button id=secondary-action-button><button>Got it</button></ytcp-button>
        <ytcp-button id=primary-action-button><button><div>Publish anyway</div></button></ytcp-button></tp-yt-paper-dialog>`;
      c.querySelector('#secondary-action-button button').onclick = () => { c.hidden = true; post('/gotit', {}); };
      c.querySelector('#primary-action-button button').onclick = () => { c.hidden = true; sure = true; $('#done-button').onclick(); };
      document.body.append(old, c);
      return;
    }
    if (O.checks && !/^(published|gotit)/.test(O.checks) && !sure) {
      const w = O.checks === 'words' ? ['Još provjeravamo', 'Natrag', 'Svejedno objavi'] : ["We're still checking your content", 'Go back', 'Publish anyway'];
      const c = document.createElement('ytcp-prechecks-warning-dialog');
      c.innerHTML = `<tp-yt-paper-dialog><h2>${w[0]}</h2><div id=dialog-buttons><ytcp-button id=primary-action-button><button>${w[1]}</button></ytcp-button>
        <ytcp-button id=secondary-action-button><button>${w[2]}</button></ytcp-button></div></tp-yt-paper-dialog>`;
      c.querySelector('#primary-action-button').onclick = () => { c.hidden = true; };
      c.querySelector('#secondary-action-button').onclick = () => { c.hidden = true; sure = true; $('#done-button').onclick(); };
      document.body.append(c);
      return;
    }
    v.state = 'published'; await save('published'); d.hidden = true;
    const s = document.createElement(O.checks === 'published' ? 'ytcp-uploads-still-processing-dialog' : 'ytcp-video-share-dialog');
    s.innerHTML = '<tp-yt-paper-dialog role=dialog><h2>Video published</h2>' + (O.checks === 'published' ? "<p>We're still checking your content for copyright issues.</p>" : '')
      + '<ytcp-button id=close-button>Close</ytcp-button></tp-yt-paper-dialog>';
    s.querySelector('#close-button').onclick = () => { s.hidden = true; };
    document.body.append(s);
  };
  document.body.append(d);
}
const menu = document.getElementById('menu');
document.getElementById('create-icon').onclick = () => { menu.hidden = !menu.hidden; };
document.getElementById('text-item-0').onclick = () => { menu.hidden = true; setTimeout(dialog, 200); };
if (!O.create) document.getElementById('create-icon').remove();
dialog();
</script>"""


# a video's own page, opened from Content
EDIT = PAGE.split("<body>")[0] + r"""<body><h1>Video details</h1><div id=title-textarea><div id=textbox contenteditable=true>A Short</div></div>
<ytcp-button id=save role=button disabled><button disabled>Save</button></ytcp-button><div id=side></div>
<script>const id = location.pathname.split('/')[2], save = document.getElementById('save');
let now = '', changed = false;
const can = on => { for (const e of [save, save.querySelector('button')]) e.toggleAttribute('disabled', !on); };
""" + "const O = %(opts)s;\nfunction relatedField" + PAGE.split("function relatedField")[1].split("function monitor")[0] + r"""
if (O.related && O.related !== 'dialog') setTimeout(() => document.getElementById('side').append(relatedField(v => { now = v; if (O.related !== 'nolight') { can(true); changed = true; } })), 300);
addEventListener('beforeunload', e => { if (changed) { e.preventDefault(); e.returnValue = 'x'; } });
save.querySelector('button').onclick = async () => { if (O.related === 'nosave') return;
  await fetch('/related', {method: 'POST', body: JSON.stringify({id, related: now})}); can(false); changed = false; };
</script>"""


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body: str, kind: str = "text/html; charset=utf-8", code: int = 200):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if urlparse(self.path).path.startswith("/video/"):
            self.server.edits += 1
            return self._send(EDIT % {"opts": json.dumps(self.server.opts)})
        if not urlparse(self.path).path.startswith("/upload"):
            return self._send("not found", code=404)
        self.server.loads += 1
        self._send(PAGE % {"opts": json.dumps(self.server.opts)})

    def do_POST(self):
        s = self.server
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        out: dict = {}
        with s.lock:
            if self.path == "/open":
                s.open.add(d["page"])
                s.tabs = max(s.tabs, len(s.open))
            elif self.path == "/close":
                s.open.discard(d["page"])
                for v in s.videos_:
                    if v.get("page") == d["page"] and not v["sent"]:
                        v["state"] = "cancelled"
            elif self.path == "/file":
                if s.opts["limit"] and len(s.videos_) >= s.opts["limit"]:
                    out = {"limit": True}
                else:
                    s.videos_.append({"page": d["page"], "file": d["name"], "title": d["name"], "state": "draft", "sent": False})
                    out = {"n": len(s.videos_)}
            elif self.path == "/save":
                v = s.videos_[d["n"] - 1]
                if v["state"] != "cancelled":
                    v.update({k: x for k, x in d.items() if k not in ("page", "n")})
                    v["times"] = v.get("times", 0) + (d["state"] == "published")
            elif self.path == "/related":
                s.videos_[int(d["id"].removeprefix("video")) - 1]["related"] = d["related"]
            elif self.path == "/gotit":
                s.gotit += 1
            elif self.path == "/sent":
                s.videos_[d["n"] - 1]["sent"] = True
        self._send(json.dumps(out), "application/json")


def start(language: str = "ok", send: float = 1.0, limit: int = 0, late: bool = False, create: bool = True,
          checks=False, deaf_publish: int = 0, thumb=True, next: str = "", related: str = "", library=(), had: str = ""):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
    srv.daemon_threads = True
    srv.opts = {"language": language, "send": send, "limit": limit, "late": late, "create": create,
                "checks": checks, "deaf_publish": deaf_publish, "thumb": thumb, "next": next, "related": related, "library": list(library), "had": had}
    srv.gotit = srv.edits = 0
    srv.lock, srv.videos_, srv.open, srv.loads, srv.tabs = threading.Lock(), [], set(), 0, 0
    srv.url = f"http://127.0.0.1:{srv.server_address[1]}/upload"
    srv.edit_url = f"http://127.0.0.1:{srv.server_address[1]}/video/{{id}}/edit"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
