"""
The contract between the app's local server and the UI it serves (the React build in src/web): the
UI must be able to treat the API as stable, and the server must serve a Vite build correctly.

  - every API path a UI's source builds exists on the server (scripts/api_routes.py --ui)
  - every GET route answers JSON without crashing, with an id that doesn't exist too
  - POST bodies must be JSON, bounded in size, from this PC (Host and Origin checks)
  - /api/status reports the API version and which UI is served
  - a React build in WEB_DIR is served at /, with hashed /assets/ cached for good, client-side routes
    answered with index.html, module scripts with a JavaScript type; with no build, / says how to make one

  python tests/test_api_contract.py
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
os.environ["CLIPRADAR_DATA"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = "http://127.0.0.1:9/none"
os.environ["CLIPRADAR_NO_BROWSER"] = "1"
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import api_routes  # noqa: E402
import server  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


srv, url = server.start(7991)
PORT = srv.server_address[1]      # the one it got: another run may have 7991


def req(method, path, body=None, headers=None, host=f"127.0.0.1:{PORT}"):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    h = {"Host": host}
    h.update(headers or {})
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, data


def post(path, obj, headers=None):
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    return req("POST", path, json.dumps(obj).encode(), h)


try:
    # ---------------------------------------------------------------- UI ↔ server paths
    routes = api_routes.server_routes()
    check("the route list was read from routes.py", len(routes) > 60, len(routes))
    calls = sorted(set(api_routes.ui_calls()))
    check("UI sources were scanned", len(calls) > 40, len(calls))
    missing = [(f, p) for f, p in calls if not api_routes.route_for(p, routes)]
    check("every API path the UI calls exists on the server", not missing, missing[:5])
    table = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "api_routes.py")], capture_output=True,
                           text=True, encoding="utf-8").stdout
    with open(os.path.join(ROOT, "docs", "api-routes.md"), encoding="utf-8") as fh:
        check("docs/api-routes.md lists today's routes (python scripts/api_routes.py > docs/api-routes.md)",
              table.splitlines() == fh.read().splitlines())
    # 5.8.6: the preview's captions were the only reader of the words heard so far, and they went in 5.1.2
    check("GET /api/vodexport/words is gone (the POST that listens stays)",
          not any(r["method"] == "GET" and r["path"] == "/api/vodexport/words" for r in routes)
          and any(r["method"] == "POST" and r["path"] == "/api/vodexport/words" for r in routes))

    # ---------------------------------------------------------------- GET routes answer JSON
    skip = {"/api/update/versions", "/api/ping"}           # network / side effects
    crashed, not_json = [], []
    for r in routes:
        if r["method"] != "GET" or not r["path"].startswith("/api/") or r["path"] in skip:
            continue
        path = r["path"] if r["pattern"] is None else r["path"].replace("{id}", "nosuchid0")
        code, h, data = req("GET", path)
        if code >= 500:
            crashed.append((path, code))
        if not h.get("content-type", "").startswith("application/json"):
            not_json.append((path, h.get("content-type")))
        elif r["pattern"] is not None:
            try:
                ok = code == 404 and "error" in json.loads(data)
            except ValueError:
                ok = False
            if not ok and not path.startswith("/api/frame/"):
                crashed.append((path, code))
    check("no GET route fails with a server error", not crashed, crashed[:5])
    check("every GET API route answers JSON", not not_json, not_json[:5])
    code, h, _ = req("GET", "/api/status")
    check("API answers aren't cached by the window", h.get("cache-control") == "no-store", h.get("cache-control"))
    code, h, data = req("GET", "/api/nosuchroute")
    check("an unknown API route is a JSON 404", code == 404 and json.loads(data).get("error"), (code, data[:80]))

    st = json.loads(req("GET", "/api/status")[2])
    check("status reports the API version", st.get("api") == server.API_VERSION, st.get("api"))
    check("status reports which UI is served", st.get("ui") == server.ui_mode() and st.get("ui") in ("web", "missing"), st.get("ui"))

    # ---------------------------------------------------------------- jobs: only their public fields
    code, _, data = post("/api/analyze", {"source": os.path.join(tempfile.gettempdir(), "no_such_video_x.mp4")})
    jid = json.loads(data).get("job", "")
    code, _, data = req("GET", f"/api/job/{jid}")
    j = json.loads(data) if code == 200 else {}
    check("a job comes back with exactly its public fields", set(j) == set(server.JOB_PUBLIC), sorted(j))
    check("and not the request it was started with or its cancel flag", "body" not in j and "cancel" not in j, sorted(j))

    # ---------------------------------------------------------------- POST hardening
    code, _, data = post("/api/nosuchroute", {})
    check("an unknown POST route is a JSON 404", code == 404 and b"error" in data, (code, data[:80]))
    code, _, data = req("POST", "/api/hotkey", b'{"on": false}', {"Content-Type": "text/plain"})
    check("a POST body that isn't JSON is refused (415)", code == 415, (code, data[:80]))
    code, _, data = req("POST", "/api/hotkey", b"", {"Content-Type": "text/plain"})
    check("an empty POST needs no content type", code != 415, (code, data[:80]))
    code, _, data = req("POST", "/api/hotkey", b"x" * 10,
                        {"Content-Type": "application/json", "Content-Length": str(server.MAX_BODY + 1)})
    check("an oversized POST is refused without reading it (413)", code == 413, (code, data[:80]))
    code, _, _ = post("/api/hotkey", {}, {"Origin": "https://evil.example"})
    check("a POST from another site is refused", code == 403, code)
    code, _, _ = post("/api/hotkey", {}, {"Origin": "null"})
    check("a POST from a sandboxed page (Origin: null) is refused", code == 403, code)
    code, _, _ = post("/api/hotkey", {}, {"Origin": "http://localhost:5173"})
    check("a POST from the Vite dev server (localhost, any port) is allowed", code != 403, code)
    code, _, _ = req("GET", "/api/status", host="evil.example")
    check("a request for another host name is refused (DNS rebinding)", code == 403, code)
    code, _, data = req("POST", "/api/hotkey", b"[1,2]", {"Content-Type": "application/json"})
    check("a JSON body that isn't an object is a 400", code == 400, (code, data[:80]))

    # ---------------------------------------------------------------- serving a React build
    old_web = server.WEB_DIR
    server.WEB_DIR = Path(tempfile.mkdtemp(prefix="vc_noweb_"))       # first, as if it was never built
    code, h, data = req("GET", "/")
    check("with no React build, / says how to build it", code == 503 and b"npm run build" in data, (code, data[:80]))
    st = json.loads(req("GET", "/api/status")[2])
    check("and status says the UI is missing", st.get("ui") == "missing" and st.get("next") is False, st.get("ui"))
    code, _, data = req("GET", "/legacy/")
    check("the previous page is gone (4.43.0)", code != 200 and b"/ui/app.js" not in data, code)
    code, _, _ = req("GET", "/ui/app.js")
    check("and its script with it", code == 404, code)

    web = Path(tempfile.mkdtemp(prefix="vc_web_"))
    (web / "assets").mkdir()
    (web / "index.html").write_text('<!doctype html><div id="root"></div>'
                                    '<script type="module" src="/assets/index-a1b2c3.js"></script>', encoding="utf-8")
    (web / "assets" / "index-a1b2c3.js").write_text("console.log('hi')", encoding="utf-8")
    (web / "assets" / "index-a1b2c3.css").write_text("body{}", encoding="utf-8")
    (web / "robots.txt").write_text("User-agent: *", encoding="utf-8")
    server.WEB_DIR = web
    try:
        # with a build, the app is at /; /next/, its address in 4.25 to 4.42, still works
        code, h, data = req("GET", "/")
        check("with a React build, / is the app", code == 200 and b'id="root"' in data, (code, data[:60]))
        code, h, data = req("GET", "/next/")
        check("and /next/ still opens it", code == 200 and b'id="root"' in data, (code, data[:60]))
        code, h, data = req("GET", "/")
        check("its index.html is never cached (updates show up)", h.get("cache-control") == "no-cache", h.get("cache-control"))
        code, h, data = req("GET", "/assets/index-a1b2c3.js")
        check("a hashed bundle is served", code == 200 and data == b"console.log('hi')", code)
        check("as JavaScript (module scripts need it)", h.get("content-type", "").startswith("text/javascript"),
              h.get("content-type"))
        check("and cached for good", "immutable" in h.get("cache-control", ""), h.get("cache-control"))
        code, h, _ = req("GET", "/assets/index-a1b2c3.css")
        check("stylesheets are text/css", h.get("content-type", "").startswith("text/css"), h.get("content-type"))
        code, _, data = req("GET", "/robots.txt")
        check("other files in the build are served", code == 200 and data.startswith(b"User-agent"), code)
        for route in ("/review", "/settings/storage", "/exports/"):
            code, h, data = req("GET", route)
            check(f"client-side route {route} gets the app", code == 200 and b'id="root"' in data, code)
        code, _, _ = req("GET", "/assets/missing-zzz.js")
        check("a missing bundle is a 404, not the app page", code == 404, code)
        code, _, _ = req("GET", "/nope.png")
        check("a missing top-level file is a 404", code == 404, code)
        code, _, _ = req("GET", "/assets/..%2F..%2Fserver.py")
        check("paths can't climb out of the build folder", code in (403, 404), code)
        code, _, _ = req("GET", "/..%2Fserver.py")
        check("nor out of the build root", code in (403, 404), code)
        code, h, _ = req("GET", "/ui/fonts/Inter-Regular.woff")
        check("the UI's fonts load from /ui/fonts/", code == 200 and h.get("content-type") == "font/woff", (code, h.get("content-type")))
        code, h, _ = req("GET", "/ui/fonts/captions/Anton-Regular.ttf")
        check("and the caption fonts the renderer shares", code == 200, code)
        st = json.loads(req("GET", "/api/status")[2])
        check("status says the UI is served", st.get("ui") == "web" and st.get("next") is True, st.get("ui"))
        code, h, _ = req("GET", "/api/nosuchroute")
        check("API 404s stay JSON", code == 404 and h.get("content-type") == "application/json", code)
        # 6.11.0: Review asks Posted before for any video it shows, a live recording's too: one that isn't among the
        # open projects has nothing to show, not an error the page logs
        code, _, body = req("GET", "/api/history/posted-in?pid=notopen")
        check("Posted before for a video that isn't open: an empty answer", code == 200 and json.loads(body) == {},
              (code, body[:80]))
        code, _, data = req("GET", "/legacy/")
        check("an old /legacy/ link opens the app", code == 200 and b'id="root"' in data, code)
    finally:
        server.WEB_DIR = old_web
finally:
    server.SHUTTING_DOWN[0] = True
    srv.shutdown()

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
