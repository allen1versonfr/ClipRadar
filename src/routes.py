"""
Clip Radar's HTTP routes: the request handler for the local server.

Moved out of server.py so routing and the app's work (projects, jobs, the render queue, live
sessions) live apart. Everything the handler uses from server.py is read as S.<name> at request
time, so tests that swap a server function or setting (server.WEB_DIR = ...) still reach the handler;
what moved out of server.py is called where it lives now (render_queue.queue_add, ...), so swapping
render_queue.<name> reaches it too. The full route list: docs/api-routes.md.
"""

from __future__ import annotations

import copy
import json
import math
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, unquote, urlparse

from version import VERSION
import audio_events
import checkflow
import callbacks
import cleanup
import compilation
import errorlog
import diagnostics
import detect
import discordhook
import engine
import analysis
import related
import related_old
import render
import whisper
import exports
import framing
import hashtags
import history
import home
import hotkey
import learning
import ledger
import performance
import locations
import storage
import streamers
import streamsearch
import posting
import poster
import schedule
import paths
import payoff
import missed
import persist
import safety
import spelling
import thumbnail
import titleemotes
import titlelearn
import studio
import studio_auto
import youtube_auto
import tools_setup
import twitchauth
import updater
import segments
import vodexport
import voicekeep
import songerase
import stills
import autoexport
import targets
import ytclips
import remote
import session
import sfx
import speakers
import widebackup
import watermarks

import render_queue
import server as S
import previews
import live_glue
import listening


_ui_errors: list = []        # when the UI last reported errors (/api/client_error)


_HANDOFF_KEYS = {"/api/handoff": "handoff", "/api/yt_handoff": "yt"}
_handoff_start = threading.Lock()  # serialize button requests only until a job has been registered
_uploads_cache = {"at": 0.0, "v": {}}


def _to_post(S, item_id) -> dict | None:
    """What an upload button sends: a rendered clip in Exports, or a compilation (6.37.0). None when there's no such file."""
    if str(item_id or "").startswith("compilation-"):
        return compilation.post_item(S, str(item_id))
    with S.queue_lock:
        return next((x for x in S.queue if x["id"] == item_id and x["status"] == "done"), None)


def _uploads_now() -> dict:
    """Whether Clip Radar can upload for you (a browser it can drive), checked at most every 30 s."""
    if time.time() - _uploads_cache["at"] > 30:
        ok = studio_auto.available()
        _uploads_cache.update(at=time.time(), v={"tiktok": ok, "youtube": ok, "press_post": studio_auto.load_settings()["press_post"],
                                                  "publish": ytclips.load()["publish"]})
    return _uploads_cache["v"]


class Handler(BaseHTTPRequestHandler):
    server_version = "Clip Radar"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > S.MAX_BODY:
            raise ValueError("body too large")
        if not n:
            return {}
        # JSON only: a page on another site can't send this type without a CORS preflight
        # (which this server never answers), so it can't reach the API even if Origin is missing.
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            # read what was sent before refusing it (5.8.0): on Windows, closing a connection with the body still
            # unread resets it, and the client could lose the 415 answer
            self.rfile.read(n)
            raise ValueError("expected application/json")
        return json.loads(self.rfile.read(n) or b"{}")

    def _err(self, msg, code=400):
        if code >= 500:          # the app's own failures (not a bad request or a missing page)
            errorlog.record("request", msg, path=urlparse(self.path).path, status=code)
        self._json({"error": msg}, code)

    def _remote_ok(self) -> bool:
        """Server mode's listener (5.2, remote.py): from another device on the network. Only Clip Radar's own page may
        send (Origin is the address it was opened at), and only a device signed in with the access code gets anything
        but the sign-in page."""
        u = urlparse(self.path)
        if self.command == "POST":
            origin = self.headers.get("Origin") or ""
            if origin and origin != f"http://{self.headers.get('Host') or ''}":
                self._err("forbidden", 403)
                return False
        if u.path in ("/remote-login", "/api/remote/login", "/favicon.ico"):
            return True
        if remote.signed_in(self.headers.get("Cookie") or ""):
            return True
        if self.command == "GET" and not u.path.startswith(("/api/", "/vod/", "/files/", "/export/", "/thumb")):
            self.send_response(303)
            self.send_header("Location", "/remote-login")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False
        self._err("Sign in with the access code first.", 401)
        return False

    def _local_only(self) -> bool:
        if getattr(self.server, "remote", False):
            return self._remote_ok()
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in ("127.0.0.1", "localhost", "::1"):
            self._err("forbidden", 403)
            return False
        if self.command == "POST":
            origin = self.headers.get("Origin")
            if origin and not re.match(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", origin):
                self._err("forbidden", 403)
                return False
        return True

    def _send_file(self, path: str, ctype=None, cache=False):
        if not os.path.isfile(path):
            return self._err("not found", 404)
        size = os.path.getsize(path)
        ctype = ctype or mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype in ("application/javascript", "text/javascript", "text/css", "text/html") and "charset" not in ctype:
            ctype += "; charset=utf-8"
        if path.lower().endswith(".mkv"):
            ctype = "video/webm"  # lets Chrome/Edge try to play Matroska
        rng = self.headers.get("Range")
        start, end, code = 0, size - 1, 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):
                    start = max(0, size - int(m.group(2)))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache if isinstance(cache, str) else "max-age=3600" if cache else "no-cache")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        # The file is opened for each chunk and closed before the chunk is sent. A <video> asks for the
        # whole file, then stops reading once it has buffered enough, which blocks the write; holding the
        # file open meanwhile made it impossible to delete on Windows (Delete VODs, cleanup) for as long
        # as the page kept the video loaded.
        try:
            pos, left = start, length
            while left > 0:
                with open(path, "rb") as f:
                    f.seek(pos)
                    chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                pos += len(chunk)
                left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def _compilation_file(self, src: str, pic: bool):
        """A clip or a compilation itself, or a small picture of it (6.24.0)."""
        if not src:
            return self._err("not found", 404)
        if not pic:
            return self._send_file(src)
        try:
            return self._send_file(compilation.pic(src), "image/jpeg", cache=True)
        except Exception as e:      # noqa: BLE001
            return self._err(str(e)[:200], 500)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        # 5.29.1: a GET that failed sent no answer at all (the connection just closed), so a screen polling it (Running
        # now, Results, Exports) showed "Failed to fetch" with nothing in the log saying why. It answers like a POST does
        try:
            return self._get()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            raise
        except Exception as e:
            errorlog.exc("request", path=urlparse(self.path).path)
            try:
                return self._err(f"Something went wrong: {str(e)[:200]}", 500)
            except Exception:           # noqa: BLE001  the answer had started already
                self.close_connection = True

    def _get(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        p = unquote(u.path)
        q = parse_qs(u.query)
        if p == "/remote-login":
            data = remote.LOGIN_PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if p == "/api/obs":
            if getattr(self.server, "remote", False):
                return self._err("Manage recordings on the PC itself.", 403)
            return self._json(S.obs.view())
        if p == "/api/remote":
            v = remote.view()
            if getattr(self.server, "remote", False):
                v = {k: v[k] for k in ("on", "running")}       # the code and addresses only on this PC
            return self._json(dict(v, here=not getattr(self.server, "remote", False)))

        built = S.web_available()
        if p in ("/", "/index.html", "/next", "/next/", "/next/index.html") or (p.startswith("/next/") and "." not in p.rsplit("/", 1)[-1]):
            # the app (its screens switch by #hash); /next/ is where 4.25 to 4.42 also served it
            if built:
                return self._send_file(str(S.WEB_DIR / "index.html"), "text/html; charset=utf-8")
            return self._err("The UI isn't built: run npm ci and npm run build in web/.", 503)
        if p == "/favicon.ico":
            return self._send_file(str(S.HERE / "ui" / "icon.svg"), "image/svg+xml", cache=True)
        if built and not p.startswith(S._UI_PREFIXES):
            # files from the React build: hashed bundles under /assets/ never change, so cache them
            # for good; anything else at the top (robots.txt, a manifest) is served as is; a path with
            # no file extension is a client-side route and gets the app's index.html.
            base = os.path.realpath(S.WEB_DIR)
            path = os.path.realpath(os.path.join(base, p.lstrip("/")))
            if not path.startswith(base + os.sep):
                return self._err("forbidden", 403)
            if os.path.isfile(path):
                return self._send_file(path)
            if "." not in p.rsplit("/", 1)[-1]:
                return self._send_file(str(S.WEB_DIR / "index.html"), "text/html; charset=utf-8")
            return self._err("not found", 404)
        if p.startswith("/assets/") and S.web_available():
            base = os.path.realpath(S.WEB_DIR / "assets")
            path = os.path.realpath(os.path.join(base, p[len("/assets/"):]))
            if path.startswith(base + os.sep):
                return self._send_file(path, cache="public, max-age=31536000, immutable")
            return self._err("forbidden", 403)
        if p.startswith("/ui/"):
            base = os.path.realpath(S.HERE / "ui")
            path = os.path.realpath(os.path.join(base, p[4:]))
            if path.startswith(base + os.sep):
                ctype = "font/woff" if path.endswith(".woff") else None
                return self._send_file(path, ctype, cache=path.endswith((".svg", ".ico", ".png", ".woff")))
            return self._err("forbidden", 403)
        m = re.fullmatch(r"/wmimg/([\w.-]+)", p)
        if m:
            # a watermark layer's image, for the preview: only Clip Radar's own copies
            for img in (os.path.join(watermarks.image_dir(), m.group(1)), os.path.join(str(paths.DATA_DIR), m.group(1))):
                if watermarks.clean_mark({"kind": "image", "image": img}):
                    return self._send_file(img, cache=True)
            return self._err("no watermark image", 404)
        if p == "/api/gpu":
            import gpu
            return self._json(gpu.status())
        if p == "/api/status":
            ts = tools_setup.status()
            return self._json({
                "ffmpeg": ts["ffmpeg"],
                "ytdlp": ts["ytdlp_exe"] or S._has("yt_dlp", load=False),
                "whisper": S._has("faster_whisper", load=False),
                "laughter": S._has("onnxruntime", load=False) and audio_events.model_path() is not None,
                "music_remover": S._has("onnxruntime", load=False) and voicekeep.model_path() is not None,
                "song_eraser": S._has("onnxruntime", load=False) and songerase.model_path() is not None,
                "restoring": session.state["restoring"],
                "live_alerts": targets.recent_alerts(),   # 5.23.0: a target went live, told on every screen
                "remote": bool(getattr(self.server, "remote", False)),   # opened from another device (server mode, 5.2)        # videos still being opened where you left off (5.0.2)
                "twitchdownloader": ts["twitchdownloader"],
                "can_download_tools": ts["can_download"],
                "workroot": S.WORKROOT,
                "locations_warn": [x["problem"] for x in locations.problems()],
                "window": S.MODE["window"],
                "frozen": paths.FROZEN,
                "version": VERSION,
                "api": S.API_VERSION,
                "ui": S.ui_mode(), "next": S.web_available(),
                "running": S.busy(),
                # 5.11.0: scheduled posting, for the rail's badge and the status bar
                "needs_you": poster.needs_count(S), "next_post": poster.next_post(S),
                "compilation_due": compilation.due(),          # 6.77.0: the reminder in Compilations
                "posting": next(({"platform": pl, "title": it_.get("title", "")} for it_, pl, pp in poster.posts(S)
                                 if pp.get("state") == "posting"), None),
                "live": (live_glue.live_active().id if live_glue.live_active() else ""),
                # vod: whether the full stream is being saved (5.5: shown in the status bar, so you know it is)
                "lives": [{"id": x.id, "title": x.title, "status": x.status, "vod": (getattr(x, "vod", None) or {}).get("state", "off")}
                          for x in live_glue.live_list()],
                "hotkey": hotkey.status(),
            })
        if p == "/api/update":
            return self._json(updater.view())
        if p == "/api/update/versions":
            return self._json(updater.versions(refresh="refresh" in (urlparse(self.path).query or ""), log=S._say))
        if p == "/api/safety":
            return self._json(safety.public_config())
        if p == "/api/hotkey":
            return self._json(hotkey.status())
        if p == "/api/studio":
            return self._json(dict(studio_auto.describe(), **studio_auto.load_settings()))
        if p == "/api/ping":
            S.last_ping[0] = time.time()
            return self._json({"ok": True})
        if p == "/api/recent":
            return self._json(home.recent())
        if p == "/api/overview":
            return self._json(home.overview())          # 6.21.0: Home's counts
        m = re.fullmatch(r"/api/recent/thumb/(\w+)", p)
        if m:
            pic = home.cover(m.group(1))
            return self._send_file(pic, "image/jpeg", cache=True) if pic else self._err("No picture for that video.", 404)
        m = re.fullmatch(r"/api/live/(\w+)", p)
        if m:
            sess = S.live_sessions.get(m.group(1))
            return self._json(live_glue.live_view(sess)) if sess else self._err("That live session is gone.", 404)
        if p == "/api/twitch":
            return self._json(twitchauth.status(refresh="refresh" in q))
        if p == "/api/learning":
            return self._json(learning.summary())
        if p == "/api/ledger":
            return self._json(ledger.status())          # 6.1.0: the ledger's state and first import (no screen yet)
        if p == "/api/performance":
            return self._json(performance.view())         # 5.9.0: Settings › Views
        if p == "/api/performance/best_times":
            # Phase 6 (learning-from-views.md §8.4): when your posts did best, for scheduled posting
            plat = (q.get("platform") or [""])[0]
            if plat not in performance.PLATFORMS:
                return self._err("Ask for tiktok or youtube.")
            return self._json(performance.best_times(plat, (q.get("account") or [""])[0] or None))
        if p == "/api/performance/results":
            # 5.10.0: the Results screen
            try:
                days = int((q.get("days") or ["90"])[0])
            except ValueError:
                days = 90
            try:        # 5.26.0: days of posts your usual is from (0: all)
                span = int((q.get("span") or [str(performance.USUAL_SPAN)])[0])
            except ValueError:
                span = performance.USUAL_SPAN
            try:        # 6.25.0: days of posts What's working looks at, apart from the list's
                patterns = int(q["patterns"][0]) if q.get("patterns") else None
            except ValueError:
                patterns = None
            from datetime import date
            try:
                through = date.fromisoformat((q.get("through") or [""])[0])
                if through.year < 2005:
                    through = None
            except ValueError:
                through = None
            with S.queue_lock:
                items = list(S.queue)
            return self._json(performance.results(items, (q.get("account") or [""])[0], (q.get("platform") or [""])[0], days,
                                                  span=span, through=through, patterns=patterns))
        if p == "/api/titles":
            return self._json(dict(S.title_prefs(), learned=titlelearn.summary()))
        if p == "/api/hashtags":
            return self._json(S.hashtags_view((q.get("streamer") or [""])[0]))
        if p == "/api/cleanup":
            return self._json({"config": cleanup.load(), "last": cleanup.last})
        if p == "/api/learning/explain":
            return self._json(learning.explain((q.get("streamer") or [""])[0]))
        if p.startswith("/api/streamers"):
            # 6.9.0 (Phase 4): streamer pages
            name = (q.get("name") or [""])[0]
            try:
                if p == "/api/streamers":
                    return self._json(streamers.streamer_list())
                if p == "/api/streamers/page":
                    return self._json(streamers.page(name))
                if p == "/api/streamers/vod-views":
                    return self._json(streamers.vod_views(name))
            except KeyError:
                return self._err("Clip Radar doesn't know a streamer by that name.", 404)
            except ledger.Unavailable as e:
                return self._err(str(e), 409)
            except ValueError as e:
                return self._err(str(e))
        if p.startswith("/api/history"):
            # 6.11.0 (Phase 5): History
            one = lambda k: (q.get(k) or [""])[0]       # noqa: E731
            num = lambda k, d: int(one(k)) if one(k).isdigit() else d       # noqa: E731
            filters = {k: one(k) for k in ("q", "stages", "streamer", "game", "account", "label", "since", "until",
                                           "sort", "special")}
            try:
                if p == "/api/history":
                    return self._json(history.query(filters, num("offset", 0), num("limit", history.PAGE)))
                if p == "/api/history/facets":
                    return self._json(history.facets())
                if p == "/api/history/analytics":
                    return self._json(history.analytics(filters))
                if p == "/api/history/confirm":
                    return self._json(history.to_confirm())
                if p == "/api/history/running":
                    return self._json(callbacks.running(one("streamer")))
                if p == "/api/history/missed":
                    return self._json(missed.summary(one("streamer")))
                if p == "/api/history/callbacks":
                    # 6.15.0: what a moment connects to (a History row), or Review's callbacks for the open video
                    if one("moment").isdigit():
                        return self._json(callbacks.of_moment(int(one("moment"))))
                    pr = S.projects.get(one("pid"))
                    return self._json(callbacks.in_project(pr) if pr is not None else {})
                if p == "/api/history/posted-in":
                    # Review's "Posted before": the open video's moments already posted
                    # a video that isn't among the open projects (a live recording's, one being closed) has
                    # nothing to show: Review works without it, so it's an empty answer, not an error
                    pr = S.projects.get(one("pid"))
                    return self._json(history.posted_in(pr) if pr is not None else {})
            except ValueError as e:
                return self._err(str(e))
        if p == "/api/search":
            # 6.76.0: History › Whole streams: the words and chat of every saved stream (streamsearch.py)
            one = lambda k: (q.get(k) or [""])[0]       # noqa: E731
            where = one("where") if one("where") in ("said", "chat") else "both"
            try:
                if one("stream"):
                    return self._json(streamsearch.safe(streamsearch.more_lines, one("q"), int(one("stream")), where, int(one("after") or 0)))
                return self._json(streamsearch.safe(streamsearch.search, one("q"), one("streamer"), one("since"), one("until"), where, one("cursor")))
            except ValueError:
                return self._err("Search again.")
            except RuntimeError as e:
                return self._err(str(e), 503)
        if p == "/api/search/status":
            return self._json(streamsearch.status())
        m = re.fullmatch(r"/api/search/video/(\w+)", p)
        if m:
            return self._send_file(streamsearch.video_path(int(m.group(1))) if m.group(1).isdigit() else "")
        if p == "/api/posted-before":
            # 6.7.2: an Exports clip's moment already posted, on the account it would go to or elsewhere (ledger.posted_before)
            try:
                return self._json(poster.posted_view(S, (q.get("item") or [""])[0]))
            except KeyError as e:
                return self._err(str(e.args[0] if e.args else e), 404)
        if p == "/api/related":
            # 6.69.0: the long video a Short links to on YouTube, and what else it can be (related.view)
            it = _to_post(S, (q.get("item") or [""])[0])
            return self._json(related.view(it)) if it else self._err("That clip isn't in Exports any more.", 404)
        if p == "/api/related/old":
            # 6.71.0: your Shorts that are up already, the long video each would link to, and how the run stands. Opens nothing
            return self._json(dict(related_old.plan(), job=related_old.status()))
        if p == "/api/schedule":
            # 5.11.0: the Schedule screen (poster.view): every post, the free times, what needs you
            try:
                since = float((q.get("since") or ["0"])[0])
            except ValueError:
                since = 0.0
            return self._json(poster.view(S, since))
        if p == "/api/schedule/best_times":
            # 6.12.1: Schedule's best posting times (Phase 6's, never worked out while clipping or rendering)
            return self._json(performance.schedule_best_times(S.busy()))
        if p == "/api/queue/summary":
            return self._json(render_queue.queue_summary())
        if p == "/api/queue":
            with S.queue_lock:
                items = [render_queue.queue_public(it) for it in S.queue]
            # 5.1: whether Clip Radar can upload for you, with the list, so Exports' buttons are right from the start
            # (they used to appear a moment after the list, and "Open TikTok Studio" got pressed in their place)
            why = render_queue.queue_note()        # 5.7.4: what the time left rests on, and what's holding it back
            return self._json({"items": items, "eta": render_queue.queue_eta(), "eta_note": why["note"], "held": why["held"],
                               "why": render_queue.gamehold.why(),     # 6.23.0: said on each waiting clip
                               "workers": render_queue.MAX_WORKERS[0],
                               "uploads": _uploads_now()})
        if p == "/api/export":
            return self._json(S.export_view())
        if p == "/api/youtube":
            return self._json(dict(ytclips.load(), tokens=list(ytclips.TOKENS), defaults=ytclips.DEFAULTS,
                                   limit_until=youtube_auto.limit_until()))
        if p == "/api/targets":
            # Home › Targets: the streamers clipped on their own as soon as they go live (5.5, targets.py)
            return self._json(targets.view(S))
        if p == "/api/title-emotes":
            # 6.26.0: Moments › 7TV: emotes for a title, the streamer's own channel's first (titleemotes.py)
            pr = S.projects.get((q.get("pid") or [""])[0]) or {}
            return self._json(titleemotes.search((q.get("q") or [""])[0], *titleemotes.of_project(pr)))
        if p == "/api/title-emotes/picture":
            # one emote's picture: by its id (the picker), or by the name a title has (the preview, found as the render finds it)
            eid, name = (q.get("id") or [""])[0], (q.get("name") or [""])[0]
            if not eid and titleemotes.names(f":{name}:"):
                eid = titleemotes.find(name, *titleemotes.of_project(S.projects.get((q.get("pid") or [""])[0]) or {}))
            path = titleemotes.picture(eid)
            return self._send_file(path, "image/png", cache=bool(q.get("id"))) if path else self._err("7TV doesn't have that emote.", 404)
        if p == "/api/sfx":
            # 6.28.0: Moments › Sounds: Clip Radar's own sounds, and the ones in your Sound effects folder
            return self._json({"sounds": [{"key": k, "label": v} for k, v in sfx.SOUNDS.items()]
                               + [{"key": k, "label": os.path.splitext(k[3:])[0], "mine": True} for k in sfx.mine()]})
        if p == "/api/sfx/sound":
            data = sfx.wav((q.get("key") or [""])[0])
            if not data:
                return self._err("That sound isn't there any more.", 404)
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
            return None
        if p == "/api/spelling":
            # the spelling fixes (spelling.py), for suggestions as you type a title or post caption
            return self._json(spelling.view())
        if p == "/api/errors":
            # Settings › About › Error log: every failure recorded, newest first (errorlog.py)
            return self._json(errorlog.view())
        if p == "/api/sources":
            return self._json(live_glue.sources_view())
        if p == "/api/locations":
            return self._json(locations.view())
        m = re.fullmatch(r"/api/framing/(\w+)", p)
        if m:
            # Layout › Auto-frame: what fits this video (a facecam, a person filling the frame, or neither)
            pr = S.projects.get(m.group(1))
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            if not framing.available():
                return self._json({"layout": "", "reason": "Face finding isn't available in this copy.", "available": False})
            try:
                res = framing.suggest(pr["video"], float(pr["info"].get("duration") or 0) or 60.0,
                                      cache_dir=locations.temp_dir(os.path.basename(pr["workdir"]), "framing"))
            except Exception as e:
                return self._err(f"Couldn't look for faces: {str(e)[:160]}")
            # with the layout you're on (?layout=&cam=&layout_auto=&aspect=&auto=): what to change for it, and why
            lay = (q.get("layout") or [""])[0]
            if lay:
                try:
                    cam = [float(x) for x in (q.get("cam") or [""])[0].split(",")]
                except ValueError:
                    cam = None
                flag = lambda k: (q.get(k) or [""])[0] in ("1", "true")  # noqa: E731
                res = dict(res, **framing.fit(res, lay, cam, picked=not framing.untouched(lay, cam, flag("layout_auto")),
                                               auto=flag("auto"), aspect=(q.get("aspect") or ["9:16"])[0]))
            return self._json(dict(res, available=True))
        if p == "/api/vodexport":
            return self._json(vodexport.view(S))
        if p == "/api/thumbnail":
            # 6.40.0: the thumbnail of an exported segment (file) or a compilation (made)
            path = segments.exported((q.get("file") or [""])[0])
            name = (q.get("made") or [""])[0]
            made = compilation.made_path(name)
            if not path and not made:
                return self._err("That video isn't there any more.", 404)
            try:
                pr = (thumbnail.of_file(path, segments._default_title(os.path.basename(path)), lambda: segments.clips_in(S, path)) if path else
                      thumbnail.of_file(made, os.path.splitext(name)[0], lambda: compilation.clips_in(name), mixed=True))
            except Exception as e:      # noqa: BLE001  gone just now, or not a video that can be read
                return self._err(str(e)[:300])
            return self._json(thumbnail.file_view(S, pr))
        if p == "/api/thumbnail/frame":
            # a frame of the thumbnail maker (6.39.0)
            pr = thumbnail.project(S, (q.get("video") or [""])[0])
            return self._send_file(thumbnail.frame_path(pr, (q.get("id") or [""])[0], bool(q.get("person"))) if pr else "",
                                   "image/png" if q.get("person") else "image/jpeg", cache=True)
        if p == "/api/segments":
            return self._json(dict(segments.view(S), uploads=_uploads_now()))
        if p == "/api/perf":
            return self._json(S.perf_view())
        if p == "/api/timings":
            return self._json({"items": S.timing.recent()})
        m = re.fullmatch(r"/api/strip/(\w+)", p)
        if m:
            # what the editing timeline draws for a stretch of the video: loudness, laughter, chat
            pr = S.projects.get(m.group(1))
            if not pr or ("analysis" not in pr and not pr.get("light")):
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                a, b = float(q.get("a", ["0"])[0]), float(q.get("b", ["0"])[0])
            except ValueError:
                return self._err("bad range")
            out = S.strip_data(pr, a, b)  # export-only and restored live projects can have no analysis
            out["music"] = vodexport.music_curve(pr, out["start"], out["b"])     # Export VOD's timeline (5.0)
            return self._json(out)
        m = re.fullmatch(r"/api/autopilot/(\w+)/(\w+)", p)
        if m:
            # what Clip Radar did with this clip on its own: titled, held, rendered, sent (autopilot.py)
            rec = S.autopilot_record(m.group(1), int(m.group(2))) if m.group(2).isdigit() else None
            if rec is None:
                return self._err("That clip isn't open any more.", 404)
            return self._json(rec)
        m = re.fullmatch(r"/api/project/(\w+)", p)
        if m:
            if m.group(1) not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            if S.projects[m.group(1)].get("analysis") is None:
                return self._err("This recording has no saved analysis. Open it with Find clips first.")
            return self._json(S.project_view(m.group(1)))
        m = re.fullmatch(r"/api/clips/(\w+)", p)
        if m:
            pr = S.projects.get(m.group(1))
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            lj = S.jobs.get(pr.get("listen_job", ""))
            return self._json({"clips": pr["clips"], "gems": pr.get("gems", []), "deep": listening.deep_status(pr),
                               "listening": bool(lj and lj["status"] == "running"),
                               "step": lj["step"] if lj else ""})
        if p == "/api/storage":
            st = S._storage_all()
            st["uninstaller"] = bool(S.uninstaller_path())
            return self._json(st)
        if p == "/api/storage/files":
            # 6.56.0: the videos in VODs › Recorded streams or Exported VODs, each with what has it open
            what = (q.get("what") or [""])[0]
            if what not in locations.SUBFOLDERS:
                return self._err("Unknown folder.")
            folder = locations.folder(what)
            here = {os.path.normcase(os.path.abspath(pr.get("video") or "")) for pr in list(S.projects.values())}
            rows = storage.folder_videos(folder)
            for r in rows:
                if os.path.normcase(os.path.abspath(os.path.join(folder, r["file"]))) in here:
                    r["open"].insert(0, "Clip Radar")
            return self._json({"files": rows})
        m = re.fullmatch(r"/api/job/(\w+)", p)
        if m:
            job = S.jobs.get(m.group(1))
            return self._json(S.job_public(job)) if job else self._err("That job is gone. Start it again.", 404)
        m = re.fullmatch(r"/export/(\w+)", p)
        if m:
            with S.queue_lock:
                it = next((x for x in S.queue if x["id"] == m.group(1)), None)
            if not it or it["status"] != "done":
                return self._err("not found", 404)
            return self._send_file(it.get("path", ""))
        m = re.fullmatch(r"/vod/(\w+)", p)
        if m and m.group(1) in S.projects:
            pr = S.projects[m.group(1)]
            if q.get("exported"):
                path_ = vodexport.trim_source(pr)
                if not path_ or (q.get("name") and q["name"][0] != os.path.basename(path_)):
                    return self._err("That export changed or was removed.", 404)
                return self._send_file(path_, "video/mp4")
            if q.get("preview") and os.path.isfile(previews.preview_path(pr)):
                return self._send_file(previews.preview_path(pr), "video/mp4")   # the copy the window can play
            return self._send_file(pr["video"])
        m = re.fullmatch(r"/api/queue/thumb/(\w+)", p)
        if m:
            # 5.45.0: a frame of the rendered clip itself, for an Exports row whose thumbnail went with its recorded VOD
            # (the VOD's thumbs folder is deleted with it, so rows were blank while the clips were all still there)
            with S.queue_lock:
                it = next((x for x in S.queue if str(x.get("id")) == m.group(1)), None)
            made = (it or {}).get("path") or ""
            if not made or not os.path.isfile(made):
                return self._err("not found", 404)
            out = os.path.join(str(paths.DATA_DIR), "export_thumbs", f"{m.group(1)}.jpg")
            # 6.23.0: made again when the clip has been rendered again since
            if not os.path.isfile(out) or os.path.getmtime(out) < os.path.getmtime(made):
                os.makedirs(os.path.dirname(out), exist_ok=True)
                try:
                    analysis.make_thumb(made, 1.0, out, width=320)        # exact: a clip may have one keyframe, at 0 s
                except Exception as e:      # noqa: BLE001
                    return self._err(str(e), 500)
            return self._send_file(out, "image/jpeg", cache=True)
        if p == "/api/compilation":
            # 6.24.0: the Compilations screen: the ones made, the clips that can go in one, and their files
            return self._json(dict(compilation.state(S), uploads=_uploads_now()))
        if p == "/api/compilation/clips":
            g = lambda k, d="": (q.get(k) or [d])[0]        # noqa: E731
            try:
                return self._json(compilation.clips(g("q")[:200], g("streamer")[:80], int(g("days", "0")), g("sort", "newest"),
                                                    int(g("offset", "0")), int(g("limit", "60")), int(g("score", "0")), g("month")))
            except ValueError:
                return self._err("That request isn't complete.")
        if p == "/api/compilation/last_month":
            try:
                return self._json(compilation.last_month((q.get("streamer") or [""])[0][:80]))
            except ValueError as e:
                return self._err(str(e))
        m = re.fullmatch(r"/api/compilation/(clip|pic)/(\w+)", p)
        if m:
            return self._compilation_file(compilation.clip_path(m.group(2), (q.get("shape") or [""])[0]), m.group(1) == "pic")
        m = re.fullmatch(r"/api/compilation/(made|cover)/([^/]{1,250})", p)
        if m:
            return self._compilation_file(compilation.made_path(m.group(2)), m.group(1) == "cover")
        m = re.fullmatch(r"/api/frame/(\w+)", p)
        if m and m.group(1) in S.projects:
            pr = S.projects[m.group(1)]
            try:
                t = float(q.get("t", ["0"])[0])
            except ValueError:
                t = 0.0
            # 6.16.0: to a tenth of a second: Layout shows the moment you're paused at
            t = round(min(max(t, 0.0), 1e7), 1) if math.isfinite(t) else 0.0
            out = os.path.join(pr["workdir"], "thumbs", f"frame_{pr.get('thumb_prefix', '')}{t:.1f}.jpg")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            if not os.path.exists(out):
                try:
                    analysis.make_thumb(pr["video"], t, out, width=1280)
                except Exception as e:
                    return self._err(str(e), 500)
            return self._send_file(out, "image/jpeg", cache=True)
        m = re.fullmatch(r"/files/(\w+)/(.+)", p)
        workdir = ""
        if m and m.group(1) == "_views":
            # 5.10.0: the thumbnails posts keep (performance.thumb_dir), after their project is gone
            base = os.path.realpath(performance.thumb_dir())
            path = os.path.realpath(os.path.join(base, m.group(2)))
            if not path.startswith(base + os.sep):
                return self._err("forbidden", 403)
            return self._send_file(path, cache=True)
        if m:
            if m.group(1) in S.projects:
                workdir = S.projects[m.group(1)]["workdir"]
            else:   # Exports after a restart: the clip's VOD isn't open, but its folder is known
                with S.queue_lock:
                    workdir = next((x.get("workdir") or "" for x in S.queue if x.get("pid") == m.group(1)), "")
        if m and workdir:
            base = os.path.realpath(workdir)
            if m.group(2).startswith("preview/"):          # exact previews live with the temporary files
                base = os.path.realpath(locations.temp_dir(os.path.basename(workdir)))
            path = os.path.realpath(os.path.join(base, m.group(2)))
            if not path.startswith(base + os.sep):
                return self._err("forbidden", 403)
            return self._send_file(path, cache="/thumbs/" in path.replace("\\", "/"))
        return self._err("not found", 404)

    def do_POST(self):
        if not self._local_only():
            return
        if urlparse(self.path).path == "/api/remote/login":
            try:
                code = str(self._body().get("code") or "")
            except (ValueError, json.JSONDecodeError):
                return self._err("bad request")
            try:
                token = remote.check_code(self.client_address[0], code)
            except PermissionError as e:
                return self._err(str(e), 429)
            if not token:
                return self._err("That code is wrong.", 401)
            data = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Set-Cookie", f"{remote.COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={remote.SESSION_DAYS * 86400}")
            self.end_headers()
            self.wfile.write(data)
            return
        if urlparse(self.path).path == "/api/remote":
            if getattr(self.server, "remote", False):
                return self._err("Turn server mode on or off on the PC itself.", 403)
            try:
                v = remote.save(self._body(), S.make_server)
            except ValueError as e:
                return self._err(str(e))
            return self._json(dict(v, here=True))
        p = urlparse(self.path).path
        try:
            body = self._body()
        except Exception as e:
            self.close_connection = True          # the body may be unread: don't reuse this connection
            if "too large" in str(e):
                return self._err("Request too large.", 413)
            if "application/json" in str(e):
                return self._err("Send JSON (Content-Type: application/json).", 415)
            return self._err("bad request")
        if not isinstance(body, dict):
            return self._err("bad request")
        try:
            if p in _HANDOFF_KEYS:
                # A reload or a second client can send the same request before the first reply.
                with _handoff_start:
                    key = _HANDOFF_KEYS[p]
                    record = (_to_post(S, body.get("item")) or {}).get(key) or {}
                    job = S.jobs.get(record.get("job"))
                    if job and job["status"] == "running":
                        if body.get("auto"):
                            return self._json({"job": job["id"], "already": True})
                        return self._err("An upload for this clip is already running.")
                    return self._post(p, body)
            return self._post(p, body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            raise
        except (KeyError, TypeError, ValueError) as e:
            errorlog.exc("request", path=p)
            return self._err(f"Bad request ({type(e).__name__}: {str(e)[:120]})")
        except Exception as e:
            errorlog.exc("request", path=p)
            return self._err(f"Something went wrong: {str(e)[:200]}", 500)

    def _schedule_post(self, act: str, body: dict):
        """POST /api/schedule/<act> (5.11.0, scheduled posting; docs/api-routes.md)."""
        def item(iid):
            with S.queue_lock:
                return next((x for x in S.queue if x["id"] == iid), None)

        def when(v):
            if v in (None, ""):
                return None
            if isinstance(v, (int, float)):
                return float(v)
            return schedule.local_to_epoch(str(v))
        try:
            if act == "rules":
                body = dict(body) if isinstance(body, dict) else {}
                body.pop("agree", None)
                if "autostart" in body:
                    # Open Clip Radar when Windows starts: kept in Windows' own Run key (autostart.py)
                    import autostart
                    try:
                        autostart.set(bool(body.pop("autostart")))
                    except OSError as e:
                        return self._err(f"Couldn't change that in Windows: {e}")
                r = schedule.save(body)
                poster.wake()
                return self._json(r)
            if act == "add":
                where = body.get("where") or "tiktok"
                plats = list(schedule.PLATFORMS) if where == "both" else [where]
                if any(x not in schedule.PLATFORMS for x in plats):
                    return self._err("Pick TikTok, Shorts or Both.")
                ids = body.get("items") if isinstance(body.get("items"), list) else [body.get("item")]
                at = when(body.get("at"))
                done, skipped = [], []
                if not schedule.load()["agreed"] and not body.get("agree"):
                    return self._err("agree_first", 409)
                if body.get("agree"):
                    schedule.save({"agreed": time.time()})
                    if body.get("autostart"):
                        import autostart
                        try:
                            autostart.set(True)
                        except OSError:
                            pass
                # oldest clip first: Schedule all keeps the order the clips were made in
                its = sorted([x for x in (item(i) for i in ids) if x], key=lambda x: x.get("created", 0))
                for it in its:
                    for plat in plats:
                        try:
                            p_ = poster.schedule_post(S, it, plat, at=at, force=bool(body.get("force")))
                            done.append(dict(id=p_["id"], item=it["id"], platform=plat, local=p_["local"], at=p_["slot"]))
                        except ValueError as e:
                            skipped.append({"item": it["id"], "platform": plat, "why": str(e)})
                if at is not None and not done and skipped:
                    return self._err(skipped[0]["why"], 409)
                return self._json({"scheduled": done, "skipped": skipped})
            if act == "move":
                p_ = poster.move(S, str(body.get("post") or ""), when(body.get("at")), force=bool(body.get("force")))
                return self._json({"ok": True, "local": p_["local"], "at": p_["slot"]})
            if act == "remove":
                return self._json(poster.remove(S, str(body.get("post") or ""), forget=bool(body.get("forget"))))
            if act == "post_now":
                p_ = poster.post_now(S, str(body.get("post") or ""))
                return self._json({"ok": True, "job": p_.get("job", "")})
            if act == "pause":
                r = schedule.save({"paused": bool(body.get("paused"))})
                poster.wake()
                return self._json({"paused": r["paused"]})
            if act == "missed":
                if body.get("action") == "ask":
                    return self._json({"ok": True, "moved": poster.ask_missed(S)})
                poster.missed_note.clear()
                return self._json({"ok": True})
            if act == "sign_in":
                # Clip Radar's own window on the site, where uploads and the sign-in check run, to sign in there
                url = studio.STUDIO_URL if body.get("platform") == "tiktok" else ytclips.UPLOAD_URL
                if not studio_auto.available():
                    return self._err("Clip Radar needs Microsoft Edge or Google Chrome for this.")
                threading.Thread(target=lambda: studio_auto.open_browser(url), daemon=True).start()
                return self._json({"ok": True})
            if act == "discord_test":
                import discordhook
                hook = str(body.get("webhook") or "").strip()
                if not discordhook.valid_webhook(hook):
                    return self._err("That isn't a Discord webhook link.")
                try:
                    discordhook.send(hook, "Clip Radar: this is where you'll hear when a scheduled post needs you.")
                except RuntimeError as e:
                    return self._err(str(e))
                return self._json({"ok": True})
        except KeyError as e:
            return self._err(str(e.args[0]) if e.args else "That post isn't scheduled any more.", 404)
        except ValueError as e:
            return self._err(str(e), 409)
        return self._err("Not found", 404)

    def _post(self, p: str, body: dict):

        if p == "/api/obs":
            if getattr(self.server, "remote", False):
                return self._err("Manage recordings on the PC itself.", 403)
            if not isinstance(body.get("folder"), str):
                return self._err("Choose a recordings folder.")
            try:
                S.obs.configure(body["folder"])
            except ValueError as e:
                return self._err(str(e))
            except OSError:
                return self._err("Can’t read the folder or save the setting. Check access and try again.")
            return self._json(S.obs.view())

        if p == "/api/analyze":
            src = (body.get("source") or "").strip()
            same = [j for j in list(S.jobs.values()) if j["kind"] == "analyze"
                    and live_glue._same_source((j.get("body") or {}).get("source", ""), src)]
            dup = next((j for j in same if j["status"] == "running" and not j.get("cancel")), None)
            if dup:
                return self._json({"job": dup["id"], "already": True})     # opening it already
            # 5.29.1: opened again right after Cancel or Pause: that one was handed back (and ended as cancelled), so
            # opening it again seemed to do nothing. Now its tools are given a moment to stop, then it starts afresh
            dying = [j for j in same if j.get("cancel") and S.job_thread_alive(j)]
            end = time.time() + 5
            while dying and time.time() < end and any(S.job_thread_alive(j) for j in dying):
                time.sleep(0.1)
            if any(S.job_thread_alive(j) and not j.get("detached") for j in dying):
                return self._err("The last try at this video is still stopping. Open it again in a few seconds.", 409)
            job = S.new_job("analyze")
            job["body"] = dict(body)
            S.run_job(job, lambda: S.do_analyze(job, body))
            return self._json({"job": job["id"]})

        if p == "/api/locations":
            if live_glue.live_list() or S.busy():
                return self._err("Wait for downloads, renders and live clipping to finish, then change folders.", 409)
            res = locations.save(body or {})
            S._set_workroot()
            return self._json(dict(locations.view(), errors=res["errors"]))

        if p == "/api/storage/clear_cache":
            keep = live_glue.buffers()
            res = locations.clear_temp(keep=tuple(keep))
            part = locations.stale_partials([locations.path("downloads")] + locations.project_roots())
            freed2, _ = engine._remove(part)
            res["freed"] += freed2
            return self._json(dict(res, locations=locations.view()["locations"]))

        if p == "/api/sources/pause":
            job = S.jobs.get(body.get("job", ""))
            if job and job["kind"] == "analyze" and job["status"] == "running":
                S.cancel_job(job, pause=True)
            return self._json(live_glue.sources_view())

        if p == "/api/sources/resume":
            old = S.jobs.get(body.get("job", ""))
            if not old or old["kind"] != "analyze" or old["status"] not in ("paused", "error", "cancelled"):
                return self._err("Nothing to resume.")
            if S.job_thread_alive(old):
                # 5.29.1: Cancel gave up waiting for its last step; starting again now would download into the same files
                return self._err("It's still stopping the last step. Try again in a few seconds.")
            job = S.new_job("analyze")
            job["body"] = dict(old.get("body") or {})
            if "obs_version" in old:
                job["obs_version"] = old["obs_version"]
                S.run_job(job, lambda: S.obs.analyze(S, job))
            else:
                S.run_job(job, lambda: S.do_analyze(job, job["body"]))
            S.jobs.pop(old["id"], None)
            return self._json({"job": job["id"]})

        if p == "/api/sources/forget":
            # Hide (5.29.1: or Clear, every one that isn't running). A finished video stays open in Review: it's only
            # taken off Home's list; a stopped or failed one is forgotten
            def forget(job):
                if job["status"] == "done":
                    job["hidden"] = True
                elif job["status"] != "running" and not S.job_thread_alive(job):
                    S.jobs.pop(job["id"], None)
            def drop(sess):
                if sess.status not in live_glue.LIVE_ON:
                    sess.hidden = True                  # its moments stay in Review, as a finished video does (6.52.0)
            if body.get("all"):
                for job in [j for j in list(S.jobs.values()) if j.get("kind") == "analyze"]:
                    forget(job)
                for sess in list(S.live_sessions.values()):
                    drop(sess)
            else:
                job = S.jobs.get(body.get("job", ""))
                if job:
                    forget(job)
                sess = S.live_sessions.get(body.get("live", ""))
                if sess:
                    drop(sess)
            return self._json(live_glue.sources_view())

        if p == "/api/setup_tools":
            want = [w for w in body.get("want", []) if w in ("ffmpeg", "twitchdownloader", "ytdlp", "deno", "laughter", "music_remover", "song_eraser")]
            if not want:
                return self._err("Nothing to download.")
            job = S.new_job("setup")

            def go():
                log, step = S.job_logger(job), S.job_step(job)
                step("Downloading tools")
                models = [w for w in want if w in ("laughter", "music_remover", "song_eraser")]
                tools = [w for w in want if w not in models]
                share = 0.8 if tools and models else 1.0 if tools else 0.0
                res = tools_setup.setup(tools, log=log, progress=S.job_progress(job, 0, share),
                                        check=S.job_check(job)) if tools else {}
                step_ = (1 - share) / max(1, len(models))
                for i, w in enumerate(models):
                    bar = S.job_progress(job, share + i * step_, share + (i + 1) * step_)
                    if w == "laughter" and not audio_events.available():
                        audio_events.download(log, progress=bar)
                    if w == "music_remover" and not voicekeep.available():
                        step("Downloading the music remover")
                        voicekeep.download(log, progress=bar)
                    if w == "song_eraser" and not songerase.available():
                        step("Downloading the song eraser")
                        songerase.download(log, progress=bar)
                return res
            S.run_job(job, go)
            return self._json({"job": job["id"]})

        if p == "/api/gpu/install":
            # Settings › Performance › GPU support: what this card needs for Whisper (gpu.install)
            import gpu
            job = S.new_job("gpu")

            def go_gpu():
                S.job_step(job)("Downloading GPU support for Whisper")
                res = gpu.install(progress=S.job_progress(job, 0, 1), log=S.job_logger(job), check=S.job_check(job))
                whisper.release_whisper()          # loaded on the CPU: the next one loads on the GPU
                return res
            S.run_job(job, go_gpu)
            return self._json({"job": job["id"]})

        if p == "/api/gpu/remove":
            import gpu
            whisper.release_whisper()
            return self._json(gpu.remove())

        if p == "/api/gpu/mode":
            # Settings › Performance: Whisper on Automatic, the graphics card or the CPU
            import gpu
            try:
                return self._json(gpu.set_mode(str(body.get("mode") or "")))
            except ValueError as e:
                return self._err(str(e), 400)

        if p == "/api/watermark/image":
            # a watermark layer's image: a copy is kept, so moving the original doesn't break exports
            try:
                img = watermarks.store_file(str(body.get("path") or ""))
            except (ValueError, OSError) as e:
                return self._err(str(e) if isinstance(e, ValueError) else f"Couldn't copy the image: {e}")
            return self._json({"image": img, "url": "/wmimg/" + os.path.basename(img)})

        if p == "/api/import":
            # a Clip Radar watermark file shared in Discord, or an image for a layer,
            # from a file on this PC or from its link
            try:
                if body.get("url"):
                    data = discordhook.download(str(body["url"]))
                else:
                    src = str(body.get("path") or "")
                    if not os.path.isfile(src):
                        return self._err("That file isn't there.")
                    if os.path.getsize(src) > watermarks.MAX_PACK:
                        return self._err("That file is too big to be a Clip Radar file.")
                    with open(src, "rb") as f:
                        data = f.read()
                if watermarks.image_kind(data):
                    img = watermarks.store_image(data)
                    return self._json({"kind": "image", "image": img, "url": "/wmimg/" + os.path.basename(img)})
                pre = watermarks.read_pack(watermarks.parse(data))
            except (ValueError, RuntimeError, OSError) as e:
                return self._err(str(e))
            ex = exports.load()
            keep = [x for x in ex["wm_presets"] if x["name"].lower() != pre["name"].lower()]
            exports.save({"wm_presets": keep + [pre]})        # saved; the window puts it in use
            return self._json({"kind": "watermark", "name": pre["name"], "marks": pre["marks"], "export": S.export_view()})

        if p == "/api/watermark/share":
            # Settings › Watermark › Share: one file with the layers and their images, for Discord
            pack = watermarks.make_pack(str(body.get("name") or "Watermark"), body.get("marks") or [])
            if not pack["marks"]:
                return self._err("Add a text or image layer first.")
            return self._json(S._share_file(pack, f"{watermarks.safe_name(pack['name'])} - watermark.json"))

        if p in ("/api/performance/link", "/api/performance/dismiss"):
            # 5.9.0: Exports › Links to the posts: a link pasted for one platform, or "I didn't post it"
            platform = str(body.get("platform") or "")
            if platform not in performance.PLATFORMS:
                return self._err("Pick TikTok or YouTube.")
            with S.queue_lock:
                it = next((x for x in S.queue if x["id"] == body.get("item")), None)
            if not it:
                it = next((item for item in performance.external_items() if item["id"] == body.get("item")), None)
            if not it:
                return self._err("That clip isn't in Exports any more.")
            if p.endswith("/dismiss"):
                performance.dismiss(it, platform)
                try:
                    S.record_feedback(it["pid"], it.get("clip_id"), "keep")     # kept, not posted, after all
                except Exception:
                    pass
            else:
                try:
                    if body.get("video_id"):            # 5.10.0: "This one", a post found on your profile
                        performance.pick(it, platform, str(body["video_id"]))
                    else:
                        performance.link(it, platform, str(body.get("url") or "")[:300])
                except ValueError as e:
                    return self._err(str(e))
            if it.get("result_kind"):
                performance._save()
                return self._json({"ok": True})
            S.save_queue_soon()
            return self._json({"ok": True, "item": render_queue.queue_public(it)})
        if p == "/api/performance/settings":
            if "use" in body:       # Phase 6: Use views when ranking clips
                try:
                    out = performance.set_use(str(body["use"]))
                except ValueError as e:
                    return self._err(str(e))
                S._refresh_live_learning()
                if "enabled" not in body:
                    return self._json(out)
            if "enabled" in body:
                return self._json(performance.set_enabled(bool(body["enabled"])))
            return self._json(performance.view())
        if p == "/api/performance/studio-report" and isinstance(body.get("files"), list):
            # 6.9.0: several reports in one import (TikTok's four zips together)
            account, end = body.get("account", ""), body.get("end_date", "")
            if not isinstance(account, str) or not isinstance(end, str) or not all(
                    isinstance(f, dict) for f in body["files"]):
                return self._err("Choose Studio report files and an account.")
            try:
                return self._json(performance.import_studio_reports(account, body["files"], end))
            except ValueError as e:
                return self._err(str(e))
        if p == "/api/performance/studio-report":
            fields = [body.get(k, "") for k in ("account", "name", "content", "end_date")]
            if not all(isinstance(v, str) for v in fields):
                return self._err("Choose a Studio report file and an account.")
            try:
                return self._json(performance.import_studio_report(*fields))
            except ValueError as e:
                return self._err(str(e))
        if p.startswith("/api/streamers/"):
            # 6.9.0 (Phase 4): what you fill in on a streamer's page
            name = str(body.get("name") or "")
            try:
                if p == "/api/streamers/update":
                    return self._json(streamers.update(name, {k: body[k] for k in ("status", "notes", "collaborators",
                                                                                   "others") if k in body}))
                if p == "/api/streamers/log":
                    return self._json(streamers.add_log(name, str(body.get("note") or ""), str(body.get("day") or "")))
                if p == "/api/streamers/log/remove":
                    return self._json(streamers.remove_log(name, int(body.get("id"))))
                if p == "/api/streamers/forget":
                    return self._json(streamers.forget(name, bool(body.get("history"))))
                # 6.11.0 (Phase 5): merging duplicates (a VOD or clips channel, a YouTube handle)
                if p == "/api/streamers/merge":
                    return self._json(streamers.merge(list(body.get("names") or []), str(body.get("keep") or "")))
                if p == "/api/streamers/split":
                    return self._json(streamers.split(name))
                if p == "/api/streamers/not-same":
                    return self._json(streamers.not_same(list(body.get("names") or [])))
            except KeyError as e:
                return self._err(str(e.args[0]) if e.args else "That isn't there any more.", 404)
            except ledger.Unavailable as e:
                return self._err(str(e), 409)
            except ValueError as e:
                return self._err(str(e))
        if p.startswith("/api/history/"):
            # 6.11.0 (Phase 5): History: confirming matches, Which streamer?, labels, saved questions
            try:
                if p == "/api/history/match":
                    return self._json(history.confirm(str(body.get("post_id") or ""), str(body.get("level") or ""),
                                                      str(body.get("target") or ""), str(body.get("state") or "")))
                if p == "/api/history/assign":
                    ids = body.get("post_ids") if isinstance(body.get("post_ids"), list) else []
                    return self._json(history.assign(ids, str(body.get("streamer") or "")))
                if p == "/api/history/label":
                    fn = history.add_label if body.get("on", True) else history.remove_label
                    return self._json(fn(int(body.get("moment_id")), str(body.get("label") or "")))
                if p == "/api/history/question":
                    return self._json({"questions": history.save_question(
                        str(body.get("name") or ""), body.get("filters") if isinstance(body.get("filters"), dict) else {},
                        body.get("pinned", True) is not False, str(body.get("id") or ""))})
                if p == "/api/history/question/remove":
                    return self._json({"questions": history.remove_question(str(body.get("id") or ""))})
            except KeyError:
                return self._err("That isn't there any more.", 404)
            except ledger.Unavailable as e:
                return self._err(str(e), 409)
            except (TypeError, ValueError) as e:
                return self._err(str(e) if isinstance(e, ValueError) and str(e) and not str(e).startswith("invalid literal")
                                 else "That request isn't complete.")
        if p == "/api/compilation/plan":
            try:
                order, shape = str(body.get("order") or "oldest"), str(body.get("shape") or "")
                shape = shape or compilation.pick_shape(body.get("moments"), order)
                r = compilation.plan(body.get("moments"), order, shape)
            except ValueError as e:
                return self._err(str(e))
            return self._json({"clips": [{k: x[k] for k in ("moment_id", "title", "length", "how", "used")} for x in r["clips"]],
                               "twice": r["twice"],
                               "missing": r["missing"], "missing_ids": r["missing_ids"], "shape": shape,
                               "rendering_ids": compilation.rendering(r["missing_ids"], S.queue),
                               "censor": compilation.censor_default()})
        if p == "/api/compilation/chapters":
            # 6.61.0: the description as it's typed, its chapters checked against YouTube's rules
            return self._json(compilation.check_description(str(body.get("name") or ""), str(body.get("description") or "")[:5000]))
        if p == "/api/compilation/reminder":
            try:
                return self._json(compilation.set_reminder(body))
            except ValueError as e:
                return self._err(str(e))
        if p == "/api/compilation/delete":
            try:
                compilation.delete(str(body.get("name") or ""), S)
            except ValueError as e:
                return self._err(str(e))
            return self._json({"ok": True})
        if p == "/api/compilation":
            try:
                return self._json({"job": compilation.start(S, body)["id"]})
            except ValueError as e:
                return self._err(str(e))
        if p == "/api/performance/forget":
            return self._json(performance.forget(str(body.get("account") or "")))
        if p == "/api/performance/stop":
            # 5.10.0: Results › Stop tracking
            if not performance.stop(str(body.get("key") or "")):
                return self._err("That post isn't tracked any more.")
            return self._json({"ok": True})
        if p == "/api/performance/relink":
            # 5.10.0: Results › Change link
            try:
                k = performance.relink(str(body.get("key") or ""), str(body.get("url") or "")[:300])
            except ValueError as e:
                return self._err(str(e))
            S.save_queue_soon()
            return self._json({"ok": True, "key": k})
        if p == "/api/performance/takedown":
            # 5.28.0: Results › Was it taken down? (takedowns.py learns from the answer)
            try:
                return self._json(performance.set_takedown(str(body.get("key") or ""), str(body.get("verdict") or ""),
                                                           str(body.get("why") or "")))
            except ValueError as e:
                return self._err(str(e))
        if p == "/api/performance/check":
            return self._json({"queued": performance.check_now(str(body.get("key") or ""))})
        if p == "/api/related/old":
            # 6.71.0: set Related video on the Shorts you picked ({"picks": {Short: long video}}), or {"stop": true}
            if body.get("stop") is True:
                related_old.stop()
                return self._json({"ok": True})
            try:
                return self._json({"ok": True, "already": not related_old.start(body.get("picks"))})
            except ValueError as e:
                return self._err(str(e))
        if p == "/api/performance/studio":
            # 5.16.0: Results › Find links in TikTok Studio / Find Shorts links in YouTube Studio, in the background
            import studio_links
            platform = str(body.get("platform") or "")
            if platform not in performance.PLATFORMS:
                return self._err("Pick TikTok or YouTube.")
            # 6.8.0: videos: Find YT video links (YouTube Studio's long-form Videos list, for Export VOD and Segments)
            videos = platform == "youtube" and body.get("videos") is True
            finish = ((lambda pl, rows: performance.from_studio_videos(rows)) if videos
                      else (lambda pl, rows: performance.from_studio(pl, rows)))
            if not studio_links.start(platform, finish, videos=videos):
                return self._json({"ok": True, "already": True})
            return self._json({"ok": True})
        if p == "/api/title-emotes/pick":
            try:
                titleemotes.pick(str(body.get("name") or ""), str(body.get("id") or ""))
            except ValueError as e:
                return self._err(str(e))
            return self._json({"ok": True})
        if p == "/api/spelling/check":
            # 5.16.0: Windows' own spell checker on a title, caption or description, for Fix spelling
            return self._json({"fixes": spelling.check(str(body.get("text") or "")[:6000])})

        if p == "/api/diagnostics":
            if getattr(self.server, "remote", False):
                return self._err("Diagnostics settings are available on this PC only.", 403)
            try:
                return self._json(diagnostics.configure(body["limit_mb"]) if "limit_mb" in body else diagnostics.view())
            except (ValueError, OSError) as e:
                return self._err(str(e))

        if p == "/api/diagnostics/export":
            if getattr(self.server, "remote", False):
                return self._err("Export diagnostics on the PC running Clip Radar.", 403)
            try:
                path_ = diagnostics.export()
            except Exception as e:
                errorlog.exc("diagnostics:export")
                return self._err(f"Couldn't save diagnostics: {e}", 500)
            studio.reveal(path_)
            return self._json({"path": path_})

        if p == "/api/backup/make":                  # 5.46.0: Settings › Backup
            import backup
            try:
                path_ = backup.make(body.get("prefs") if isinstance(body.get("prefs"), dict) else {}, bool(body.get("learned")))
            except OSError as e:
                return self._err(f"The backup couldn't be saved: {e}")
            studio.reveal(path_)
            return self._json({"ok": True, "path": path_})
        if p == "/api/backup/restore":
            import backup
            path_ = str(body.get("path") or "") or S.pick_file("backup")
            if not path_:
                return self._json({"ok": False, "cancelled": True})
            try:
                return self._json(dict(backup.restore(path_), ok=True))
            except ValueError as e:
                return self._err(str(e))

        if p == "/api/pick_file":
            kind = body.get("kind", "video")
            return self._json({"path": S.pick_file(kind)})

        if p == "/api/update/check":
            return self._json(updater.check(log=S._say))
        if p == "/api/update/token":
            try:
                updater.set_token(str(body.get("token") or ""))
            except ValueError as e:
                return self._err(str(e))
            return self._json(updater.check(log=S._say))
        if p == "/api/update/settings":
            updater.set_prefs(bool(body.get("auto", True)))
            return self._json(updater.view())
        if p == "/api/update/install":
            back = bool(body.get("version")) and updater.newer(VERSION, str(body["version"]))
            if body.get("version") and not back and not updater.newer(str(body["version"]), VERSION):
                return self._err("That's the version you have.", 400)
            if not (updater.installed() or (back and updater.portable())):
                return self._err("This copy of Clip Radar wasn't installed with Setup, so it can't update itself. "
                                 "Download the new version from GitHub instead.", 400)
            if body.get("version") and updater.view()["state"] not in ("downloading", "preparing", "installing"):
                try:
                    updater.choose(str(body["version"]))      # a particular version, newer or older, from All versions
                except ValueError as e:
                    return self._err(str(e), 400)
            v = updater.view()
            if not v["available"]:
                return self._err("You already have the latest version.", 400)
            if v["state"] in ("downloading", "preparing", "installing"):
                return self._json(v)
            if S.busy(include_live=False):
                return self._err("Finish or stop the active download or render, then "
                                 + ("go back." if updater.state.get("rollback") else "update."), 409)
            if not S._update_running.acquire(blocking=False):
                return self._json(updater.view())
            with updater._lock:     # show progress right away
                updater.state.update(state="downloading", progress=0.0, error="")
            threading.Thread(target=S._install_update, daemon=True).start()
            return self._json(updater.view())

        if p == "/api/window/show":       # 5.41.0: Clip Radar opened again: this copy shows itself instead
            if getattr(self.server, "remote", False):
                return self._err("forbidden", 403)
            threading.Thread(target=lambda: S.show_hook[0](), daemon=True).start()
            return self._json({"ok": True})

        if p == "/api/quit" and getattr(self.server, "remote", False):
            return self._err("Quit Clip Radar on the PC itself.", 403)
        if p == "/api/quit":
            self._json({"ok": True})
            threading.Timer(0.3, lambda: S.shutdown_hook[0]()).start()
            return

        if p == "/api/recent/remove":
            src_ = str(body.get("source") or "")
            n = sum(storage.hide_recent(root, src_) for root in (locations.project_roots() or [S.WORKROOT]))
            return self._json({"ok": bool(n), "removed": n})

        if p == "/api/delete":
            what = body.get("what")
            if what not in ("vods", "clips", "segments") + tuple(locations.SUBFOLDERS):
                return self._err("Unknown delete request.")
            one = ""
            if body.get("file"):
                # 6.56.0: one video of the folder. Live clipping doesn't use the finished ones, so it can go on
                one = storage.video_in(locations.folder(what), str(body["file"])) if what in locations.SUBFOLDERS else ""
                if not one:
                    return self._err("That video isn't there any more.", 404)
            if live_glue.live_active() and not one:
                return self._err("Stop live clipping first, then delete.", 409)
            if S.busy(include_live=not one):
                return self._err("Wait for the current download or render to finish (or cancel it), then try again.", 409)
            if what in ("vods", "recorded"):
                left = widebackup.waiting(one or ("" if what == "vods" else locations.folder("recorded")))
                if left:
                    return self._err(f"{left} horizontal backup{'s are' if left != 1 else ' is'} still to be saved from {'this video' if one else 'these videos'}. Try again in "
                                     "a few minutes, or turn off Save horizontal backups in Settings › Export format first.", 409)
            if what in locations.SUBFOLDERS or what == "segments":
                # 5.45.0: VODs › Recorded streams or Exported VODs. A video with a job running on it is left alone.
                using = [pr.get("video") for pid, pr in S.projects.items() if vodexport.busy(S, pid, pr)]
                if one and any(v and os.path.normcase(os.path.abspath(v)) == os.path.normcase(os.path.abspath(one)) for v in using):
                    return self._err("Clip Radar is still working on this video. Wait for it to finish, then try again.", 409)
                res = storage.delete_video(one) if one else storage.delete_folder(locations.folder(what), keep=using)
                for pid, pr in list(S.projects.items()):
                    if pr.get("video") and not os.path.exists(pr["video"]):
                        S.projects.pop(pid, None)
                res["storage"] = S._storage_all()
                return self._json(res)
            # stop background listening so it isn't reading a VOD while it's deleted
            for j in list(S.jobs.values()):
                if j["kind"] in ("listen", "deepscan") and j["status"] == "running":
                    S.cancel_job(j)
            end_wait = time.time() + 8
            while time.time() < end_wait and any(j["kind"] in ("listen", "deepscan") and j["status"] == "running"
                                                 for j in list(S.jobs.values())):
                time.sleep(0.1)
            fn = engine.delete_vods if what == "vods" else engine.delete_clips
            res = {"deleted": 0, "freed": 0, "failed": []}
            tries = 4
            for attempt in range(1, tries + 1):
                failed = []
                for root in locations.project_roots() or [S.WORKROOT]:
                    r_ = fn(root)
                    if attempt == 1:
                        res["deleted"] += r_["deleted"]
                    res["freed"] += r_["freed"]
                    failed += r_["failed"]
                left = engine.storage_summary(S.WORKROOT)["vods" if what == "vods" else "clips"]["bytes"]
                if not left or attempt == tries:
                    res["failed"] = failed if left else []
                    break
                # Windows can keep a file open for a moment after it was read (a preview, a scan,
                # a just-finished render): wait a little longer each time and try again
                print(f"  Some files were busy ({left // 1_000_000} MB); trying again", flush=True)
                time.sleep(2.5 * attempt)
            closed = []
            if what == "vods":
                # projects whose downloaded VOD is gone can't be previewed or rendered any more
                for pid, pr in list(S.projects.items()):
                    if not os.path.exists(pr["video"]):
                        S.projects.pop(pid, None)
                        closed.append(pid)
            with S.queue_lock:
                ledger.versions_seen(S.queue)       # 6.1.0: finished renders are in the ledger before any leaves
                S.queue[:] = [it for it in S.queue if not (it["status"] == "done" and persist.file_gone(it.get("path", "")))
                            and not (it["status"] == "error" and it["pid"] in closed)]
            S.save_queue_soon()
            res["closed"] = closed
            res["storage"] = S._storage_all()
            return self._json(res)

        if p == "/api/uninstall":
            exe = S.uninstaller_path()
            if not exe:
                return self._err("No uninstaller found. If you're using the portable version, just delete its folder.", 404)
            try:
                subprocess.Popen([exe], close_fds=True)
            except Exception as e:
                return self._err(f"Couldn't start the uninstaller: {e}", 500)
            self._json({"ok": True})
            threading.Timer(0.5, lambda: S.shutdown_hook[0]()).start()
            return

        if p == "/api/live/start":
            src = (body.get("source") or "").strip()
            on = live_glue.live_list()
            if any(live_glue._same_source(sess.source, src) for sess in on):
                return self._err("That stream is already being clipped.", 409)
            limit = exports.load()["lives"]
            if len(on) >= limit:
                return self._err(f"Already clipping {len(on)} stream{'s' if len(on) != 1 else ''}. Stop one first, or allow more under "
                                 "Settings › Performance › Live streams at once.", 409)
            if not engine.which("ffmpeg"):
                return self._err("ffmpeg is missing. Download the tools first.")
            try:
                sess = live_glue.start_live_session(src, dict(body))
            except ValueError as e:
                return self._err(str(e))
            return self._json(live_glue.live_view(sess))

        m = re.fullmatch(r"/api/live/(\w+)/(stop|clip|settings)", p)
        if m:
            sess = S.live_sessions.get(m.group(1))
            if not sess:
                return self._err("That live session is gone.", 404)
            act = m.group(2)
            if act == "stop":
                sess.extra["user_stopped"] = True
                if sess.status == "waiting":
                    sess._set_status("stopped")
                threading.Thread(target=sess.stop, daemon=True).start()
            elif act == "clip":
                if sess.status not in ("recording", "reconnecting"):
                    return self._err("Recording hasn't started yet." if sess.status == "starting" else "The stream isn't recording.")
                sess.clip_now(float(body.get("seconds", 30)))
            else:
                if "opts" in body:
                    sess.extra["opts"] = dict(body["opts"] or {})
                level = body.get("frequency") or body.get("sensitivity")
                if level:
                    sess.set_frequency(level)
                if "min_quality" in body:
                    try:
                        sess.set_min_quality(body["min_quality"])          # 5.45.0: says what it brings back
                    except (TypeError, ValueError):
                        pass
                for k in ("keep_watching",):
                    if k in body:
                        sess.extra[k] = bool(body[k])
                if "auto_export" in body:
                    # Export when saved (5.18.0): changed while it records, and for its next stream with Keep watching
                    c = autoexport.clean(body["auto_export"]) if sess.save_vod else autoexport.clean(None)
                    sess.extra["auto_export"] = c
                    sess.extra.setdefault("params", {})["auto_export"] = c
                for k in ("model", "language"):
                    if k in body:
                        sess.extra[k] = body[k]
            return self._json(live_glue.live_view(sess))

        if p == "/api/youtube":
            # Settings › YouTube: how clips go to YouTube (5.1)
            if body and body.get("clear_limit"):
                youtube_auto.clear_limit()          # 6.66.0: Upload again now, before YouTube's 24 hours are up
                body = {k: v for k, v in body.items() if k != "clear_limit"}
            cfg = ytclips.save(body) if body else ytclips.load()
            _uploads_cache["at"] = 0.0
            return self._json(dict(cfg, tokens=list(ytclips.TOKENS), defaults=ytclips.DEFAULTS,
                                   limit_until=youtube_auto.limit_until()))

        if p == "/api/autoexport/remove":
            # Export VOD: a stream waiting to be exported on its own isn't (5.18.0)
            autoexport.remove(str(body.get("id") or ""))
            return self._json({"ok": True})

        if p == "/api/targets/alerts":
            # Home › Targets › Alerts (5.23.0): how you're told a target went live; test: one sent now, to see it
            try:
                a = targets.set_alerts(body) if any(k in body for k in targets.ALERT_DEFAULTS) else targets.alerts()
            except ValueError as e:
                return self._err(str(e))
            if body.get("test"):
                got = targets.alert({"id": "test", "name": "A streamer", "platform": "twitch", "source": "https://www.twitch.tv/",
                                     "on": True}, "", a, test=True)
                return self._json(dict(targets.view(S), tested=got))
            return self._json(targets.view(S))
        m = re.fullmatch(r"/api/targets/(add|update|remove)", p)
        if m:
            # Home › Targets (5.5): add a streamer, change one's settings or switch it off, remove one
            try:
                if m.group(1) == "add":
                    targets.add(str(body.get("source") or ""), body.get("settings"), body.get("params"))
                elif m.group(1) == "update" and body.get("id") == "*":
                    targets.set_params(body.get("params") or {})
                elif m.group(1) == "update":
                    targets.update(str(body.get("id") or ""), body)
                else:
                    targets.remove(str(body.get("id") or ""))
            except ValueError as e:
                return self._err(str(e))
            except KeyError as e:
                return self._err(str(e.args[0]) if e.args else "That target is gone.", 404)
            return self._json(targets.view(S))

        if p == "/api/queue/post-selected":
            platform, ids = body.get("platform"), body.get("items")
            if platform not in ("tiktok", "shorts") or not isinstance(ids, list) or not ids or not all(isinstance(x, str) for x in ids):
                return self._err("Choose a posting platform and at least one clip.")
            with _handoff_start:
                if any(j["kind"] == "post-selected" and j["status"] == "running" for j in list(S.jobs.values())):
                    return self._err("A batch is already posting.")
                batch = S.new_job("post-selected")

            def post_selected():
                posted, skipped, failed, why = 0, 0, 0, ""
                key = "handoff" if platform == "tiktok" else "yt"
                for iid in dict.fromkeys(ids):
                    S.job_check(batch)()
                    with _handoff_start:
                        with S.queue_lock:
                            it = next((x for x in S.queue if x["id"] == iid), None)
                        if (not it or it["status"] != "done" or it.get("platform", "tiktok") != "tiktok"
                                or (it.get("sched") or {}).get(platform)
                                or (it.get(key) or {}).get("auto") in ("posted", "published", "working", "pressed", "ready", "scheduled")
                                or ytclips.may_be_out(it.get(key) or {})
                                or (platform == "tiktok" and (it.get("tiktok") or {}).get("state") == "done")):
                            skipped += 1
                            continue
                        S.job_step(batch)(f"Posting {posted + 1}: {it.get('title') or 'Clip'}")
                        try:
                            child = (posting.tiktok_job(S, it, True, quiet=True) if platform == "tiktok"
                                     else posting.youtube_job(S, it, True, quiet=True))
                        except RuntimeError as e:
                            return {"posted": posted, "skipped": skipped, "failed": failed + 1, "error": str(e)}
                    job = S.jobs[child["job"]]
                    while job["status"] == "running":
                        if batch["cancel"]:
                            job["cancel"] = True
                        time.sleep(0.25)
                    result = job.get("result") or {}
                    if not result.get("posted" if platform == "tiktok" else "published"):
                        # 6.31.0: one that fails doesn't stop the rest, except where they'd all fail the same way
                        failed += 1
                        why = why or f"{it.get('title') or 'A clip'}: " + (job.get("error") or result.get("left")
                                or "Studio did not confirm the post. Check the Studio window before retrying.")
                        if (it.get(key) or {}).get("step") in ("sign-in", "browser", "limit"):
                            break
                        continue
                    posted += 1
                if platform == "shorts" and posted:
                    youtube_auto.wait_sent(ytclips.UPLOAD_URL, S.job_step(batch), S.job_check(batch))
                return {"posted": posted, "skipped": skipped, "failed": failed, **({"error": why} if why else {})}

            S.run_job(batch, post_selected)
            return self._json({"job": batch["id"]})

        if p == "/api/yt_handoff":
            # a clip's YouTube version to YouTube: Open YouTube Studio (pass-through), or Upload to YouTube (auto)
            it = _to_post(S, body.get("item"))
            if not it:
                return self._err("That clip isn't rendered yet.")
            if isinstance(body.get("title"), str) or isinstance(body.get("description"), str):
                it["yt_text"] = {"title": str(body.get("title") or "")[:200], "description": str(body.get("description") or "")[:5000]}
                if str(it["id"]).startswith("compilation-"):        # never sent with chapters YouTube wouldn't take
                    it["yt_text"]["description"] = compilation.check_description(os.path.basename(it["path"]), it["yt_text"]["description"])["description"]
            try:
                r = ytclips.start_upload(S, it) if body.get("auto") else ytclips.pass_through(it)
            except RuntimeError as e:
                return self._err(str(e))
            posting.save(S, it)
            try:
                S.record_feedback(it["pid"], it.get("clip_id"), "post")
            except Exception:
                pass
            return self._json(r)

        if p == "/api/post_text":
            # 6.63.0: what you type for a clip is kept as you type it, so Schedule and Post selected send it too
            it = _to_post(S, body.get("item"))
            if not it:
                return self._err("That clip isn't rendered yet.")
            if isinstance(body.get("caption"), str):
                it["post"] = body["caption"].strip()[:2200]
            if isinstance(body.get("title"), str):
                it["yt_text"] = {"title": body["title"].strip()[:200], "description": str(body.get("description") or "")[:5000]}
            if isinstance(body.get("related"), str):
                try:
                    related.pick(it, body["related"])
                except ValueError as e:
                    return self._err(str(e))
            posting.save(S, it)
            return self._json({"ok": True})

        if p == "/api/handoff":
            # TikTok Studio: copy the caption (in the window), show the file, open the upload page
            it = _to_post(S, body.get("item"))
            if not it:
                return self._err("That clip isn't rendered yet.")
            if isinstance(body.get("caption"), str):
                it["post"] = body["caption"].strip()[:2200]       # the caption you wrote is kept with the clip
                if it.get("learn_key") and it.get("platform", "tiktok") != "youtube":
                    titlelearn.record(it.get("streamer", ""), it["learn_key"], {}, post=it["post"])   # 5.23.0
            if body.get("auto"):
                # Clip Radar's own TikTok window: the video put in and the caption typed for you, and
                # Post pressed when Settings › TikTok says so. A step that fails leaves it to you.
                if not studio_auto.available():
                    return self._err("Clip Radar needs Microsoft Edge or Google Chrome to upload for you.")
                press = studio_auto.load_settings()["press_post"]
                try:
                    r = posting.tiktok_job(S, it, press)              # 5.11.0: shared with scheduled posts
                except RuntimeError as e:
                    return self._err(str(e))
                try:
                    S.record_feedback(it["pid"], it.get("clip_id"), "post")
                except Exception:
                    pass
                return self._json(r)
            try:
                r = studio.handoff(it.get("path", ""), it.get("title", ""), it.get("post", ""),
                                   reveal_file=body.get("reveal", True) is not False)
            except RuntimeError as e:
                return self._err(str(e))
            it["handoff"] = {"at": r["opened_at"], "url": r["url"]}
            performance.track(it, "tiktok", how="by_hand")           # 5.9.0: you post it there; paste its link
            posting.save(S, it)
            try:
                S.record_feedback(it["pid"], it.get("clip_id"), "post")    # you chose to post it: a strong "keep"
            except Exception:
                pass
            return self._json(r)

        if p == "/api/preview":
            # the window can't play this video: make (or reuse) a copy it can play, for the preview only
            pid = str(body.get("pid") or "")
            if pid not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            return self._json(previews.start_preview(pid))

        if p == "/api/studio":
            if "press_post" in body:
                studio_auto.save_settings(press_post=bool(body["press_post"]))
                _uploads_cache["at"] = 0.0
            return self._json(dict(studio_auto.describe(), **studio_auto.load_settings()))

        if p == "/api/open_url":
            url = str(body.get("url", ""))
            # 5.9.0: a post's link on YouTube too (Exports › How it's doing › Open post)
            if re.match(r"^https://([a-z0-9-]+\.)*(tiktok\.com|github\.com|youtube\.com|youtu\.be)/", url):
                threading.Thread(target=lambda: webbrowser.open(url), daemon=True).start()
                return self._json({"ok": True})
            return self._err("That link isn't allowed.", 400)

        if p == "/api/cancel":
            # 5.24.0: every tool the job started ends at once; a paused one ends as cancelled; the job's state comes back,
            # so the button shows "Cancelling…" from the answer, not from the next look at the job
            job = S.jobs.get(body.get("job", ""))
            if not job:
                return self._json({"ok": False, "job": None})
            S.cancel_job(job)
            return self._json({"ok": True, "job": S.job_public(job)})

        if p == "/api/repick":
            pid = body.get("pid")
            if pid not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            pr = S.projects[pid]
            an = pr.get("analysis")
            if an is None:
                return self._err("This video has no saved moment analysis. Open the recording with Find clips first.")
            det = pr.get("detect") or detect.settings({})
            if isinstance(body.get("detect"), dict):
                base = dict(det)
                if body["detect"].get("preset") and body["detect"]["preset"] != det.get("preset"):
                    base.pop("min_len", None)          # a new stream type brings its own clip lengths
                    base.pop("max_len", None)
                det = detect.settings(dict(base, **{k: v for k, v in body["detect"].items() if v is not None}))
            if body.get("dry_run"):
                # "Try": what these settings would suggest, compared with the list you have now
                return self._json(S._compare_settings(pr, det, float(body.get("chat_weight", an.chat_weight_pct)),
                                                    int(body.get("count", 0) or 0), float(body.get("length", 0) or 0)))
            an.combine(float(body.get("chat_weight", an.chat_weight_pct)), detect.preset(det["preset"]))
            recut = det != pr.get("detect")          # new settings: clips you haven't touched get new cuts
            pr["detect"] = det
            length = float(body.get("length", 0) or 0)
            pr["length"] = length
            clips = S._pick(pr, int(body.get("count", 0) or 0), length, det)
            # clips you kept, skipped, trimmed, retitled or added stay whatever the sliders say
            mine = [c for c in pr["clips"] if persist.touched(c)]
            cur = {c["id"]: c for c in pr["clips"]}
            taken = {c["id"] for c in mine}
            clips = [c for c in clips if not any(c.start < u["end"] - 2 and c.end > u["start"] + 2 for u in mine)]
            S._number(pr, clips, "hype", taken)
            gone = S._removed_nums(pr)                 # clips you removed don't come back
            clips = [c for c in clips if c.id not in gone]
            fresh, order = [], []
            for c in clips:
                o = cur.get(c.id)
                if o and not o.get("manual"):
                    # the same moment: it keeps its number, title and transcript
                    o.update(score=c.score, reason=c.reason, feat=c.feat, tuned=c.tuned)
                    if o.get("len_mode", 0) != length or recut:     # new length or settings: new cuts
                        # 5.45.0: heard again only when its cut moved. A new stream type re-titled all 40 clips with
                        # large-v3 when most cuts stayed where they were, and held up every other job behind it.
                        moved = abs(float(o.get("start", 0)) - c.start) > 0.5 or abs(float(o.get("end", 0)) - c.end) > 0.5
                        o.update(start=c.start, end=c.end, peak=c.peak, len_mode=length, orig=[c.start, c.end])
                        if moved:
                            o["listened"] = False
                    order.append(o)
                else:
                    fresh.append(c)
                    order.append(c)
            made = {d["id"]: d for d in S.clip_dicts(pid, fresh)}
            for d in made.values():
                d["len_mode"] = length
            new = [made[x.id] if isinstance(x, analysis.Clip) else x for x in order]
            for u in mine:                     # yours slot in by score
                at = next((i for i, c in enumerate(new) if c.get("score", 0) < u.get("score", 0)), len(new))
                new.insert(at, u)
            pr["clips"] = new
            S.regrade(pr)
            pr["clips_ver"] = pr.get("clips_ver", 0) + 1
            S.save_project_soon(pid)
            return self._json(S.project_view(pid))

        if p == "/api/add_clip":
            pid = body.get("pid")
            if pid not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                return self._json(S.add_clip(pid, float(body["t"]), float(body.get("length", 0) or 0)))
            except RuntimeError as e:
                return self._err(str(e))

        if p == "/api/search/clips":
            # 6.76.0: a clip at each line picked in History › Whole streams
            try:
                items = streamsearch.clean_items(body.get("items"))
            except ValueError as e:
                return self._err(str(e))
            job = S.new_job("searchclips")
            S.run_job(job, lambda: streamsearch.make_clips(S, job, items, body.get("hear") is True, str(body.get("model") or "small"),
                                                           str(body.get("language") or "")))
            return self._json({"job": job["id"]})

        if p == "/api/search/hear":
            try:
                n = int(body.get("stream"))
            except (TypeError, ValueError):
                return self._err("Search again.")
            job = S.new_job("searchhear")
            S.run_job(job, lambda: streamsearch.hear_rest(S, job, n, str(body.get("language") or "")))
            return self._json({"job": job["id"]})

        if p == "/api/check":
            # Content Check review actions on one clip, or a few at once (leave, dismiss, exclude)
            pid = body.get("pid")
            pr = S.projects.get(pid)
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            cfg = safety.load_config()
            has_audio = pr["info"].get("has_audio", True)
            ids = body["ids"] if isinstance(body.get("ids"), list) else [body.get("id")]
            action = str(body.get("action") or "")
            if len(ids) > 1 and action not in ("leave", "dismiss", "exclude", "fix_all"):
                return self._err("That can't be done to several clips at once.")
            out, fix, fixed = [], None, 0
            preview = action == "fix" and bool((body.get("args") or {}).get("preview"))
            for cid in ids:
                d = S._find_clip(pr, cid)
                if not d:
                    continue
                if preview:          # what a fix would do, without doing it
                    d = copy.deepcopy(d)
                if len(ids) == 1 and any(k in body for k in ("start", "title", "state", "words_edit", "postText")):
                    # the clip as it is in the app right now (a preview is of a copy: it doesn't count as a save)
                    S._apply_clip_state(pr, d, dict(body, save=None) if preview else body)
                if d.get("state") == "kept" and action in ("fix", "undo", "fix_all"):
                    if len(ids) > 1:
                        out.append(S._check_view(d))       # a clip already rendering is left as it is
                        continue
                    return self._err("This clip is already in the render queue. Remove it from the queue to change it.")
                if not d.get("safety") and action not in ("", "recheck", "exclude"):
                    checkflow.check(d, cfg, has_audio)
                try:
                    fix = checkflow.act(d, action, body.get("args") or {}, cfg, has_audio) if action else None
                except ValueError as e:
                    return self._err(str(e))
                if action == "fix_all" and fix:
                    fixed += fix["count"]
                if action in ("", "recheck") or (action in ("fix", "undo", "fix_all") and cfg.get("auto_recheck", True)):
                    if action in ("", "recheck") and not preview:
                        import screen
                        import visual
                        screen.ensure(d, pr.get("video") or "", cfg)     # 5.28.0: the text on screen too
                        visual.ensure(d, pr.get("video") or "", cfg)    # 6.32.0: and what the picture shows
                    checkflow.check(d, cfg, has_audio)
                else:
                    checkflow.refresh(d, cfg, has_audio)
                    if action in ("fix", "undo", "fix_all"):
                        checkflow.mark_changed(d)
                if action == "exclude" and (body.get("args") or {}).get("on", True):
                    if S._drop_from_queue(pid, d["id"]) and d.get("state") == "kept":
                        d["state"] = "todo"
                out.append(S._check_view(d))
            if not pr.get("live") and not preview:
                S.save_project_soon(pid, 0.2)
            return self._json({"clips": out, "fix": fix, "fixed": fixed})

        if p in ("/api/clip_remove", "/api/clip_restore"):
            # F: take a clip out of the project (its source video and rendered files stay), or undo that
            pid = body.get("pid")
            pr = S.projects.get(pid)
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            cid = body.get("id")
            if p == "/api/clip_remove":
                d = S._find_clip(pr, cid)
                if not d:
                    return self._err("That clip is gone.", 404)
                for key in ("clips", "gems"):
                    if d in pr.get(key, []):
                        pr[key].remove(d)
                pr.setdefault("removed", []).append(d)
                for m in (pr.get("book") or {}).get("moments", []):
                    if m["num"] == d["id"]:
                        m["removed"] = True
                S._drop_from_queue(pid, d["id"])
                checkflow.log(d, "remove", "Removed from the project")
            else:
                d = next((x for x in pr.get("removed", []) if x.get("id") == cid), None)
                if not d:
                    return self._err("That clip can't be brought back.", 404)
                pr["removed"].remove(d)
                key = "gems" if d.get("kind") == "gem" else "clips"
                lst = pr.setdefault(key, [])
                at = next((i for i, c in enumerate(lst) if c.get("score", 0) < d.get("score", 0)), len(lst))
                lst.insert(at, d)
                for m in (pr.get("book") or {}).get("moments", []):
                    if m["num"] == d["id"]:
                        m.pop("removed", None)
                checkflow.log(d, "restore", "Put back in the project")
            pr["clips_ver"] = pr.get("clips_ver", 0) + 1
            if not pr.get("live"):
                S.save_project_soon(pid, 0.2)
            return self._json({"ok": True, "clip": d if p == "/api/clip_restore" else None})

        if p == "/api/vodexport/combine":
            try:
                return self._json(vodexport.combine_recordings(S, body.get("paths")))
            except ValueError as e:
                return self._err(str(e))
        if p == "/api/vodexport/open":
            # Export VOD: a VOD downloaded before (by its id) or a video file anywhere on this PC (by its path),
            # made ready to export without scoring it for clips
            try:
                return self._json({"pid": vodexport.open_video(S, str(body.get("pid") or ""), str(body.get("path") or ""))})
            except RuntimeError as e:
                return self._err(str(e))
        if p == "/api/vodexport/clear":
            # Export VOD › Clear list: every video off the list, files kept, one with a job running left (5.8.7)
            return self._json(vodexport.clear(S))
        if p == "/api/seglearn/forget":
            # Suggest segments › Forget: what it learned from your segments (5.22.0)
            import seglearn
            return self._json(seglearn.forget())
        if p.startswith("/api/thumbnail/"):
            # Make a thumbnail (6.39.0) for an exported VOD, a segment or a compilation (6.40.0)
            act, pr = p[len("/api/thumbnail/"):], thumbnail.project(S, str(body.get("video") or ""))
            if not pr:
                return self._err("That video isn't there any more.")
            try:
                if act == "find":           # the best frames of the video, or six others
                    return self._json({"job": thumbnail.start(S, str(body["video"]))["id"]})
                if act == "grab":           # the moment on screen as a frame
                    return self._json(thumbnail.add_frame(pr, float(body.get("t") or 0)))
                if act == "save":           # the finished picture, for the upload
                    return self._json(thumbnail.save(pr, str(body.get("image") or ""), body.get("design")))
                if act == "forget":         # no thumbnail after all
                    return self._json(thumbnail.forget(pr))
            except (RuntimeError, ValueError, OSError) as e:
                return self._err(str(e))
            return self._err("Not found.", 404)
        if p.startswith("/api/segments/"):
            # Segments: a part of a video sent from Export VOD, an edit saved, opened (its video), deleted,
            # one segment listened to for its captions, and the edit exported as one video
            act = p[len("/api/segments/"):]
            eid = str(body.get("id") or "")
            try:
                if act == "add":
                    receipt = {}
                    segments.add(S, str(body.get("pid") or ""), body.get("start"), body.get("end"),
                                 str(body.get("name") or ""), str(body.get("edit") or ""), receipt=receipt)
                    return self._json(receipt)
                if act == "undo_add":
                    return self._json(segments.undo_add(S, body))
                if act == "add_many":
                    # Suggest segments: the parts ticked, each a segment, into one new edit (or the one named) (5.0.3)
                    e = segments.add_many(S, str(body.get("pid") or ""), body.get("parts") or [],
                                          str(body.get("edit") or ""), str(body.get("name") or ""))
                    return self._json({"id": e["id"], "name": e["name"], "added": len(e["segments"])})
                if act == "youtube":
                    # an exported segment to YouTube: Upload to YouTube or Open YouTube Studio (5.1.3)
                    return self._json(segments.to_youtube(S, eid, body))
                if act == "chapters":
                    # Add chapters: from the moments and activity changes in an exported segment (6.75.0)
                    return self._json(segments.file_chapters(S, eid, body.get("file")))
                if act == "check_chapters":
                    # the description as it's typed, its chapters checked against YouTube's rules (6.75.0)
                    return self._json(segments.check_description(eid, body.get("file"), str(body.get("description") or "")[:5000]))
                if act == "youtube_all":
                    # Upload all to YouTube: every exported segment of the edit, one after another (6.8.0)
                    return self._json(segments.upload_all(S, eid, body))
                if act == "save":
                    return self._json({"ver": segments.save(body, S)["ver"]})
                if act == "delete":
                    segments.delete(eid)
                    return self._json({"ok": True})
                if act == "clear":
                    # Segments › Clear list: every edit deleted but one running (5.8.7)
                    return self._json(segments.clear(S))
                if act == "open":
                    e = segments._find(eid)
                    segments.ensure_open(S, e)
                    return self._json({"pid": e["pid"]})
                if act == "hear":
                    return self._json({"job": segments.start_hear(S, eid, str(body.get("segment") or ""), body)["id"]})
                if act == "export":
                    return self._json({"job": segments.start_export(S, eid, body)["id"]})
                if act == "estimate":
                    # how long exporting the edit would take, and what's holding it back (5.7.4)
                    return self._json(segments.estimate_export(S, eid, body))
            except segments.Conflict as e:
                return self._err(str(e), 409)
            except LookupError as e:
                return self._err(str(e), 404)
            except (ValueError, RuntimeError) as e:
                return self._err(str(e))
            return self._err("not found", 404)
        if p.startswith("/api/vodexport/"):
            # Export VOD: the copyright (music) scan, the flagged words check, a stretch heard for the preview,
            # the exact preview, the whole video exported, and the exported file handed to YouTube Studio
            act = p[len("/api/vodexport/"):]
            pid = body.get("pid", "")
            if not vodexport.usable(S.projects.get(pid)):
                return self._err("That video isn't open any more. Pick it again in Export VOD.", 404)
            if act == "youtube":
                try:
                    return self._json(vodexport.to_youtube(S, pid, body))
                except RuntimeError as e:
                    return self._err(str(e))
            if act == "scan":
                return self._json({"job": vodexport.start_scan(S, pid)["id"]})
            if act == "everywhere":
                # Look for songs everywhere (5.7): songs the music scan didn't hear, found with Shazam and their recordings
                return self._json({"job": vodexport.start_scan(S, pid, everywhere=True)["id"]})
            if act == "recognise":
                # which song each music stretch is (5.3), on the last scan
                return self._json({"job": vodexport.start_scan(S, pid, recognise_only=True)["id"]})
            if act == "segfind":
                # Suggest segments: the video split into its parts, by topic, pauses and games (5.0.3)
                return self._json({"job": vodexport.start_segfind(S, pid, body)["id"]})
            if act == "found_merge":
                # Merge with next (5.25.0): two parts Suggest segments found, side by side, as one
                try:
                    return self._json(vodexport.merge_found(S.projects[pid], body))
                except ValueError as e:
                    return self._err(str(e))
            if act == "found_split":
                # right-click › Split (6.29.0): a part Suggest segments found, as two
                try:
                    return self._json(vodexport.split_found(S.projects[pid], body))
                except ValueError as e:
                    return self._err(str(e))
            if act == "music":
                # the music as you left it on the screen (moved, marked by hand), so Segments uses it too (5.0)
                return self._json(vodexport.save_music(S.projects[pid], body))
            if act == "trim":
                try:
                    return self._json({"job": vodexport.start_trim(S, pid, body)["id"]})
                except (RuntimeError, ValueError) as e:
                    return self._err(str(e))
            if act == "start":
                try:
                    return self._json({"job": vodexport.start_export(S, pid, body)["id"]})
                except RuntimeError as e:
                    return self._err(str(e))
            if act == "estimate":
                # how long the export would take with these choices, and what's holding it back (5.7.4)
                return self._json(vodexport.estimate_export(S, pid, body))
            if act == "words":
                return self._json({"job": vodexport.start_words(S, pid, body)["id"]})
            if act == "hear":
                return self._json({"job": vodexport.start_hear(S, pid, body)["id"]})
            if act == "preview":
                return self._json({"job": vodexport.start_preview(S, pid, body)["id"]})
            return self._err("not found", 404)
        if p == "/api/preview_render":
            # a few seconds rendered exactly like the export, to check an edit without exporting
            pid = body.get("pid")
            if pid not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                job = previews.start_preview_render(pid, body.get("clip") or {}, body.get("opts") or {}, float(body.get("at", 0)))
            except RuntimeError as e:
                return self._err(str(e))
            return self._json({"job": job["id"]})

        if p == "/api/still":
            # 6.17.0: Save picture: the moment you're paused at, at the video's full size (stills.py)
            pr = S.projects.get(body.get("pid"))
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                return self._json(stills.save(pr, float(body.get("t") or 0), str(body.get("title") or ""),
                                              S._ropts({k: (body.get("opts") or {}).get(k) for k in ("look", "look_amount")})))
            except Exception as e:      # noqa: BLE001
                return self._err(f"The picture couldn't be saved: {str(e)[:300]}", 500)

        if p == "/api/titles":
            # 5.23.0: learn: on or off; forget: what was learned from your titles and captions, cleared
            if "learn" in body:
                titlelearn.set_enabled(body["learn"] is not False)
            if body.get("forget"):
                titlelearn.forget()
            return self._json(dict(S.set_title_prefs(body), learned=titlelearn.summary()))
        if p == "/api/cleanup":
            cfg = cleanup.save(body.get("config") or {})
            if body.get("run"):
                S.run_cleanup(wait=True)
            return self._json({"config": cfg, "last": cleanup.last})
        if p == "/api/hashtags":
            hashtags.save({k: v for k, v in body.items() if k in ("file", "post")})
            return self._json(S.hashtags_view(str(body.get("streamer") or "")))

        if p == "/api/framing/track":
            # where the crop will be over a clip (Layout › Follow face), for the preview
            pr = S.projects.get(body.get("pid"))
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                a, b = float(body["start"]), float(body["end"])
            except (KeyError, TypeError, ValueError):
                return self._err("Bad clip.")
            ro = S._ropts(dict(body.get("opts") or {}, track="auto"))
            fr = previews._framing_for(pr, a, b, ro) if b - a >= 1 else None
            if fr is None:
                return self._json({"path": [], "reason": "Follow face works with the Whole frame layout." if render.effective_layout(ro) != "full"
                                   else "Face finding isn't available in this copy.", "confidence": 0})
            return self._json(fr)

        if p in ("/api/framing/cams", "/api/framing/fix", "/api/framing/faces"):
            # Layout › Facecam and Follow face (6.16.0): where the boxes are over a clip, your corrections, and who's in the picture
            pr = S.projects.get(body.get("pid"))
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                if p == "/api/framing/faces":
                    return self._json({"faces": previews.faces_at(pr, float(body["t"]))})
                a, b = float(body["start"]), float(body["end"])
                if not (math.isfinite(a) and math.isfinite(b)) or b <= a:
                    raise ValueError("Bad clip.")
                if p == "/api/framing/fix":
                    return self._json(previews.fix_framing(pr, a, b, dict(body.get("fix") or {})))
            except (KeyError, TypeError, ValueError) as e:
                return self._err(str(e) if isinstance(e, ValueError) and str(e).endswith(".") else "Bad clip.")
            return self._json(previews.cams_view(pr, a, b, dict(body.get("opts") or {})))

        if p == "/api/preview/extras":
            # Review's live preview: the punch-in beats and the followed face for one clip (previews.preview_extras)
            pr = S.projects.get(body.get("pid"))
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                a, b = float(body["start"]), float(body["end"])
            except (KeyError, TypeError, ValueError):
                return self._err("Bad clip.")
            if not (math.isfinite(a) and math.isfinite(b)) or b <= a:
                return self._err("Bad clip.")
            return self._json(previews.preview_extras(str(body.get("pid")), pr, a, b, dict(body.get("opts") or {})))

        if p == "/api/sfx/folder":
            # your own sounds: the folder they go in, opened
            studio.reveal(sfx.readme())
            return self._json({"ok": True, "folder": sfx.folder()})

        if p in ("/api/sfx/plan", "/api/speakers", "/api/speakers/main", "/api/payoff"):
            # 6.28.0: one clip's sounds (previews.sounds_of), and who talks when in it (previews.who_talks)
            pid = str(body.get("pid"))
            pr = S.projects.get(pid)
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            if p == "/api/speakers/main":
                try:
                    speakers.make_main(pr, int(body.get("person")))
                except (TypeError, ValueError):
                    return self._err("Bad person.")
            try:
                a, b = float(body["start"]), float(body["end"])
            except (KeyError, TypeError, ValueError):
                return self._err("Bad clip.")
            if not (math.isfinite(a) and math.isfinite(b)) or not a < b <= a + 3600:
                return self._err("Bad clip.")
            if p == "/api/payoff":
                # Moments › Open with the payoff: what this clip would open with, and where it then ends
                mx = exports.PRESETS[exports.settings(exports.load())["preset"]].get("max_len")
                t, why = payoff.for_clip(pr, S._find_clip(pr, body.get("id")) or {}, a, b, mx)
                return self._json({"teaser": t, "why": why})
            if p == "/api/sfx/plan":
                return self._json({"cues": previews.sounds_of(pr, body.get("id"), a, b, str(body.get("amount") or "normal"))})
            return self._json(previews.who_talks(pid, pr, body.get("id"), a, b))

        if p == "/api/export":
            prefs = exports.save(body)
            render_queue.apply_perf(prefs)
            if "wide_backup" in body:
                widebackup.settings_changed()
            return self._json(S.export_view(body.get("sample")))

        if p == "/api/streamer":
            # the streamer's name as it should appear in titles (Title B) and descriptions
            pid = body.get("pid")
            pr = S.projects.get(pid)
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()[:40]
            if name and not re.fullmatch(r"[\w.\- ]{2,40}", name):
                return self._err("Use letters, numbers, spaces, dots, dashes or underscores.")
            pr["streamer_display"] = name
            if not pr.get("live"):
                engine._save_meta(pr["workdir"], streamer_display=name)
            used: set = set()
            for d in pr.get("clips", []) + pr.get("gems", []):
                S._title_clip(pr, d, d.get("words") or [], used)
            if not pr.get("live"):
                S.save_project_soon(pid)
            return self._json({"name": name, "clips": [{k: d.get(k) for k in ("id", "title", "title_a", "title_b", "title_b_named",
                                                                                  "titles", "description", "hashtags", "post")}
                                                         for d in pr.get("clips", []) + pr.get("gems", [])]})

        if p == "/api/clip_state":
            # what you did to a clip in the app (keep, skip, trims, title, captions), saved with the VOD
            pr = S.projects.get(body.get("pid"))
            if not pr:
                return self._err("This session expired. Press Find clips again.", 404)
            d = S._find_clip(pr, body.get("id"))
            if not d:
                return self._err("That clip is gone.", 404)
            S._apply_clip_state(pr, d, body)
            S.save_project_soon(body["pid"], float(body.get("delay", 0.5) or 0))    # 6.52.2: a live moment too
            return self._json({"ok": True})

        if p == "/api/listen":
            pid = body.get("pid")
            if pid not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            job = listening.start_listening(pid, [int(i) for i in body.get("order", [])],
                                  body.get("model") or "small", body.get("language") or "")
            return self._json({"job": job["id"]})

        if p == "/api/queue/add":
            pid = body.get("pid")
            if pid not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            try:
                it = render_queue.queue_add(pid, body.get("clip") or {}, body.get("opts") or {}, sound=body.get("sound", True) is not False)
                y = body.get("youtube")
                if isinstance(y, dict):
                    # 5.4: the YouTube edit as you made it in Moments: its own cut, title, description, captions and style
                    render_queue.queue_add(pid, y.get("clip") or body.get("clip") or {}, y.get("opts") or body.get("opts") or {},
                                           sound=False, platform="youtube", made=True, yt_text=y.get("text"))
                elif y:
                    # 5.1, Moments' "YouTube too": a second edit of the same moment for YouTube (16:9, full picture)
                    render_queue.queue_add(pid, body.get("clip") or {}, body.get("opts") or {}, sound=False, platform="youtube")
            except (KeyError, TypeError, ValueError):
                return self._err("Bad clip.")
            except RuntimeError as e:
                return self._err(str(e))
            return self._json(render_queue.queue_public(it))

        if p.startswith("/api/schedule/"):
            # 5.11.0: scheduled posting (poster.py, schedule.py)
            act = p[len("/api/schedule/"):]
            if (act == "rules" or act == "add" or act == "move" or act == "remove" or act == "post_now" or act == "pause"
                    or act == "missed" or act == "discord_test" or act == "sign_in"):
                return self._schedule_post(act, body)
            return self._err("not found", 404)

        if p == "/api/queue/remove":
            with S.queue_lock:
                it = next((x for x in S.queue if x["id"] == body.get("id")), None)
                if it and it["status"] == "rendering":
                    render_queue.cancel_item(it)     # the worker drops it once its tools have stopped
                elif it:
                    ledger.version_done(it)         # 6.1.0: the ledger keeps the render after it leaves Exports
                    S.queue.remove(it)
            S.save_queue_soon()
            return self._json({"ok": True})

        if p == "/api/queue/clear":
            # Exports › Clear queue: every clip off the list (the rendered files stay where they are), and
            # those waiting to render are cancelled. A clip rendering right now finishes; cancel it on its
            # own. With a pid, only that video's clips (Exports › Source)
            removed = left = kept = 0
            with S.queue_lock:
                for it in list(S.queue):
                    if body.get("pid") and it.get("pid") != body["pid"]:
                        continue
                    if it["status"] == "rendering":
                        left += 1
                        continue
                    # 5.11.0: a clip with a post scheduled stays, unless you ticked Also unschedule
                    if poster.pending_count(it) and not body.get("unschedule"):
                        kept += 1
                        continue
                    ledger.version_done(it)         # 6.1.0
                    S.queue.remove(it)
                    removed += 1
            S.save_queue_soon()
            return self._json({"ok": True, "removed": removed, "rendering": left, "scheduled_kept": kept})

        if p == "/api/queue/retry":
            n = 0
            with S.queue_lock:
                for it in S.queue:
                    redo = it["status"] == "error" or (it["status"] == "done" and it.get("captions_skipped"))
                    # "all" with a pid: every failed clip from that video (Exports › Source)
                    mine = not body.get("pid") or it.get("pid") == body["pid"]
                    if redo and (body.get("id") == it["id"] or (body.get("id") == "all" and mine)):
                        # Drop stale render state so a retry starts a fresh attempt, not a
                        # half-finished UI lifecycle. Keep the chosen output name for replacement.
                        it.update(status="queued", stage="queued", progress=0.0, error="", detail="", step="Waiting",
                                  cancel=False, eta=None, attempts=it.get("attempts", 0), interrupted=0)
                        it.pop("error_kind", None)
                        it.pop("retryable", None)
                        if it.pop("captions_skipped", None):
                            it.pop("warning", None)
                        n += 1
            S.queue_wake.set()
            S.save_queue_soon()
            if not n:
                return self._err("Nothing to retry.", 404)
            return self._json({"ok": True, "retried": n})

        if p.startswith("/api/test/") and os.environ.get("CLIPRADAR_TEST") == "1":
            act = p[len("/api/test/"):]
            if act in ("fail_next_render", "break_next_output"):
                render_queue.TEST_HOOKS[act] = True
                return self._json({"ok": True})
            if act == "hotkey":
                return self._json({"ok": hotkey.simulate()})
            if act == "clock":
                # 5.11.0: scheduled posting's clock (poster.NOW), then one pass of its worker
                poster.NOW[0] = float(body["now"]) if body.get("now") is not None else None
                poster.tick(S)
                return self._json({"ok": True, "now": poster.now()})
            if act == "yt_hls":
                # stands in for YouTube: live links resolve to this playlist (a local test stream)
                os.environ["CLIPRADAR_TEST_YT_HLS"] = str(body.get("url") or "")
                os.environ["CLIPRADAR_TEST_YT_CHAT"] = str(body.get("chat") or "")      # a recorded live chat to play back
                return self._json({"ok": True})
            return self._err("not found", 404)

        if p == "/api/safety":
            cfg = safety.save_config(body or {})
            if (body or {}).get("picture") and cfg.get("picture"):
                import visual
                visual.download_soon()          # 6.32.0: switched on: its models, if they aren't here yet
            S.rescan_all()
            return self._json(safety.public_config())
        if p == "/api/safety/scan":
            ws = S._clean_words(body.get("words")) or []
            return self._json(safety.scan(ws, str(body.get("title") or ""), str(body.get("post") or "")))
        if p == "/api/hotkey":
            hotkey.set_enabled(bool(body.get("enabled", True)))
            return self._json(hotkey.status())

        if p == "/api/deepscan":
            pid = body.get("pid")
            if pid not in S.projects:
                return self._err("This session expired. Press Find clips again.", 404)
            if body.get("cancel"):
                j = S.jobs.get(S.projects[pid].get("deep_job", ""))
                if j and j["status"] == "running":
                    S.cancel_job(j)
                return self._json(listening.deep_status(S.projects[pid]))
            try:
                listening.start_deep_scan(pid, body.get("model") or "auto", body.get("language") or "")
            except RuntimeError as e:
                return self._err(str(e))
            return self._json(listening.deep_status(S.projects[pid]))

        if p == "/api/feedback":
            action = str(body.get("action") or "")
            if action == "reason":
                S.record_skip_reason(body.get("pid"), body.get("clip"), str(body.get("reason") or ""))
                return self._json({"ok": True})
            S.record_feedback(body.get("pid"), body.get("clip"), action)
            return self._json({"ok": True})
        if p == "/api/learning":
            if "enabled" in body:
                learning.set_enabled(bool(body["enabled"]))
            return self._json(learning.summary())
        if p == "/api/learning/forget":
            learning.forget(str(body.get("streamer") or ""))
            S._refresh_live_learning()
            return self._json(learning.summary())

        if p == "/api/twitch/token":
            try:
                return self._json(twitchauth.set_token(str(body.get("token") or "")))
            except ValueError as e:
                return self._err(str(e))
            except RuntimeError as e:
                return self._err(str(e), 502)
        if p == "/api/twitch/logout":
            return self._json(twitchauth.set_token(""))
        if p == "/api/twitch/login":
            if not twitchauth.login_impl[0]:
                return self._err("Signing in through a window needs the Clip Radar app window. Paste your token instead.")
            job = S.new_job("twitchlogin")
            S.run_job(job, lambda: twitchauth.login_with_window())
            return self._json({"job": job["id"]})

        if p == "/api/client_error":
            # a failure in the UI (a script error, an answer it couldn't use): into the error log too.
            # At most 30 a minute, so a page stuck in a loop can't fill the disk
            now = time.time()
            _ui_errors[:] = [t for t in _ui_errors if now - t < 60]
            if len(_ui_errors) < 30:
                _ui_errors.append(now)
                message = str(body.get("message") or "")[:1000]
                activity = {}
                if message.startswith(("Review video", "Review preview copy")):
                    activity["running_jobs"] = sorted(str(j.get("kind") or "") for j in list(S.jobs.values())
                                                      if j.get("status") == "running")[:20]
                    activity["whisper_cpu_busy"] = bool(whisper.busy_with("cpu"))
                    activity["whisper_gpu_busy"] = bool(whisper.busy_with("card"))
                    with S.queue_lock:
                        activity["render_stages"] = sorted(str(it.get("stage") or "") for it in S.queue
                                                          if it.get("status") == "rendering")[:20]
                errorlog.record("ui", message, str(body.get("detail") or "")[:6000],
                                page=str(body.get("page") or "")[:200], ui=str(body.get("ui") or "")[:20], **activity)
            return self._json({"ok": True})

        if p == "/api/open_folder":
            folder = body.get("folder", "")
            if folder == "root":
                folder = S.WORKROOT
            elif folder in locations.OWN_FOLDER or folder in locations.SUBFOLDERS:
                folder = locations.folder(folder)
                os.makedirs(folder, exist_ok=True)       # shown even before the first export lands in it
            elif folder in locations.KEYS:
                folder = locations.path(folder) or S.WORKROOT
            if folder and os.path.isdir(folder) and any(os.path.realpath(folder) == r_ or os.path.realpath(folder).startswith(r_ + os.sep)
                                                        for r_ in S._allowed_roots()):
                # 5.45.0: with the file's name, it's shown selected (Show in folder opened the folder and left you to find it)
                name = os.path.basename(str(body.get("name") or ""))
                if name and os.path.isfile(os.path.join(folder, name)) and studio.reveal(os.path.join(folder, name)):
                    return self._json({"ok": True})
                if studio._quiet():               # tests: nothing opens on the PC (5.45.0)
                    studio.opened.append(("folder", folder))
                    return self._json({"ok": True})
                try:
                    if sys.platform == "win32":
                        os.startfile(folder)  # type: ignore[attr-defined]
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", folder])
                    else:
                        subprocess.Popen(["xdg-open", folder])
                except Exception as e:
                    return self._err(str(e), 500)
                return self._json({"ok": True})
            return self._err("Folder not found.", 404)

        return self._err("not found", 404)
