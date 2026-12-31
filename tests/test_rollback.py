"""
Going back to an older version (6.10.0; this copy as 6.11.0), against a fake GitHub releases API: the list (which versions can be gone back
to, what each does to History), the download and its checks (size, sha256, a real installer or zip), a release missing
its file, no network, the data-folder backup (the ledger copied whole while open), the hold on automatic update checks
and resuming them, the ledger's guard against a newer layout, a portable copy unpacked beside this one, and the order
the install thread does it in.

  python tests/test_rollback.py
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import types
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SETUP = b"MZ" + b"older installer " * 4000
BAD_SETUP = b"MZ" + b"tampered " * 100
NOT_EXE = b"<html>sign in</html>"
_zb = io.BytesIO()
with zipfile.ZipFile(_zb, "w") as _z:
    _z.writestr("ClipRadar/ClipRadar.exe", b"MZ portable")
    _z.writestr("ClipRadar/_internal/base_library.zip", b"x" * 100)
PORTABLE = _zb.getvalue()
_eb = io.BytesIO()
with zipfile.ZipFile(_eb, "w") as _z:
    _z.writestr("../escape/ClipRadar.exe", b"MZ")
EVIL = _eb.getvalue()

BLOBS = {"setup": SETUP, "bad": BAD_SETUP, "html": NOT_EXE, "portable": PORTABLE, "evil": EVIL}
HITS = {"list": 0, "download": 0}


def _asset(host, name, key, *, size=None, digest=True):
    b = BLOBS[key]
    a = {"name": name, "size": len(b) if size is None else size, "browser_download_url": f"http://{host}/dl/{key}/{name}"}
    if digest:
        a["digest"] = "sha256:" + hashlib.sha256(SETUP if key == "bad" else b).hexdigest()   # bad: GitHub's sum is the real one
    return a


def releases(host):
    def rel(tag, assets):
        return {"tag_name": tag, "name": f"Clip Radar {tag}", "draft": False, "html_url": f"https://github.test/{tag}",
                "published_at": "2026-11-01T00:00:00Z", "body": f"Notes for {tag}.\n\n---\n**Download:** x", "assets": assets}
    return [
        rel("v7.0.0", [_asset(host, "ClipRadar-Setup.exe", "setup")]),                    # newer than this copy
        rel("v6.11.0", []),                                                                  # this copy (History layout 4)
        rel("v6.10.0", [_asset(host, "ClipRadar-Setup.exe", "setup")]),                    # History layout 3
        rel("v6.9.0", [_asset(host, "ClipRadar-Setup.exe", "setup")]),                     # History layout 3
        rel("v6.8.0", [_asset(host, "ClipRadar-Setup.exe", "setup"), _asset(host, "ClipRadar-portable.zip", "portable")]),
        rel("v6.7.1", [_asset(host, "ClipRadar-Setup.exe", "bad")]),                        # checksum won't match
        rel("v6.7.0", [_asset(host, "ClipRadar-Setup.exe", "setup", size=len(SETUP) + 5)]),  # shorter than GitHub says
        rel("v6.6.0", [_asset(host, "ClipRadar-Setup.exe", "html", digest=False)]),          # not an installer
        rel("v6.5.0", [_asset(host, "ClipRadar-Setup.exe", "setup", digest=False)]),         # older release: no digest
        rel("v6.4.0", [{"name": "ClipRadar-6.4.0-source.zip", "size": 3, "browser_download_url": f"http://{host}/x"}]),
        rel("v6.0.0", [_asset(host, "ClipRadar-Setup.exe", "setup"), _asset(host, "ClipRadar-portable.zip", "evil")]),
        rel("v3.11.0", [_asset(host, "VodClipper-Setup.exe", "setup")]),                     # old name: another folder
        rel("models-v1", []),
    ]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        host = self.headers.get("Host")
        if "/releases" in self.path:
            HITS["list"] += 1
            body = json.dumps(releases(host)).encode()
        elif self.path.startswith("/dl/"):
            HITS["download"] += 1
            body = BLOBS[self.path.split("/")[2]]
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
DATA = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_DATA"] = DATA
os.environ["CLIPRADAR_WORK"] = tempfile.mkdtemp(prefix="vc_test_")
os.environ["CLIPRADAR_UPDATE_API"] = f"http://127.0.0.1:{srv.server_address[1]}/repos/o/r/releases/latest"
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import ledger  # noqa: E402
import paths  # noqa: E402
import updater  # noqa: E402
import version  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


def raises(fn, *words):
    try:
        fn()
    except (ValueError, RuntimeError) as e:
        return all(w in str(e) for w in words) or str(e)
    return "didn't raise"


quiet = dict(log=lambda m: None)
updater.VERSION = "6.11.0"
updater.installed = lambda: True
updater.portable = lambda: False

# ------------------------------------------------------------------------------------------------- the list
v = updater.versions(refresh=True, **quiet)
by = {x["version"]: x for x in v["versions"]}
check("the list has every version, newest first", [x["version"] for x in v["versions"]][:5] == ["7.0.0", "6.11.0", "6.10.0", "6.9.0", "6.8.0"])
check("an older version with an installer can be gone back to", by["6.8.0"]["can_go_back"] and not by["6.8.0"]["installable"])
check("newer and this version aren't 'go back'", not by["7.0.0"]["can_go_back"] and not by["6.11.0"]["can_go_back"])
check("a release with no installer can't be gone back to", not by["6.4.0"]["can_go_back"] and by["6.4.0"]["archive"])
check("VodClipper's installer isn't used to go back (it installs elsewhere)", not by["3.11.0"]["can_go_back"])
check("the list says the copy can go back", v["can_go_back"] and not v["portable"])
check("6.9.0 and 6.10.0 (layout 3) can't add to a layout 4 History", by["6.10.0"]["can_go_back"]
      and all("won't add to it" in by[x]["history"] for x in ("6.9.0", "6.10.0")), by["6.10.0"]["history"])
real_table = updater.LEDGER_SCHEMAS
updater.LEDGER_SCHEMAS = (((6, 10, 0), ledger.SCHEMA),) + real_table[1:]        # as if 6.10.0 had written this layout
check("same History layout: no note", updater.history_note("6.10.0") == "")
updater.LEDGER_SCHEMAS = real_table
check("6.8.x (layout 2): History is shown, not added to", "won't add to it" in by["6.8.0"]["history"], by["6.8.0"]["history"])
check("an older layout: History is shown, not added to", "won't add to it" in by["6.5.0"]["history"], by["6.5.0"]["history"])
check("before the ledger: History doesn't change", "doesn't keep a History" in by["6.0.0"]["history"], by["6.0.0"]["history"])
check("the layout each version writes", (updater.ledger_schema("6.0.0"), updater.ledger_schema("6.1.0"), updater.ledger_schema("6.6.9"),
                                          updater.ledger_schema("6.7.0"), updater.ledger_schema("6.8.5"),
                                          updater.ledger_schema("6.9.0"), updater.ledger_schema("6.10.0"),
                                          updater.ledger_schema("6.11.0"), updater.ledger_schema("6.14.0"),
                                          updater.ledger_schema("6.53.0")) == (0, 1, 1, 2, 2, 3, 3, 4, 5, 6))
check("the table matches the ledger this copy writes", updater.ledger_schema(version.VERSION) == ledger.SCHEMA)
lists = HITS["list"]
updater.versions(**quiet)
check("the list is cached (no extra trips to GitHub)", HITS["list"] == lists)

# ------------------------------------------------------------------------------------------------- choose and download
check("this version can't be chosen", raises(lambda: updater.choose("6.11.0"), "the version you have") is True)
check("a release missing its installer says so", raises(lambda: updater.choose("6.4.0"), "no installer") is True)
check("an unknown version says so", raises(lambda: updater.choose("6.3.3"), "Couldn't find") is True)
updater.choose("6.8.0")
st = updater.view()
check("choosing an older version sets up going back", st["rollback"] and st["available"] and st["latest"] == "6.8.0", st)
check("the view says what it does to History (6.8.0 can't add to a layout 4 ledger)", "won't add to it" in st["history"])
updater.choose("6.10.0")
check("going back to 6.10.0 says History is shown, not added to", "won't add to it" in updater.view()["history"])
updater.choose("6.8.0")
path = updater.download(**quiet)
check("downloads that version's installer", Path(path).name == "ClipRadar-Setup-6.8.0.exe" and Path(path).read_bytes() == SETUP)
check("and remembers it, so trying again doesn't download it twice", updater.ready_file() == path)
updater.choose("7.0.0")
check("choosing the latest again is an update, not going back", not updater.state["rollback"] and updater.ready_file() == "")
for ver, words in (("6.7.1", "checksum"), ("6.7.0", "incomplete"), ("6.6.0", "isn't a Windows installer")):
    updater.choose(ver)
    r = raises(lambda: updater.download(**quiet), *words)
    left = list(updater.DOWNLOADS.glob("*"))
    check(f"a bad download is refused ({words})", r is True and updater.view()["state"] == "error"
          and not any(p.suffix in (".exe", ".part") for p in left), (r, left))
updater.choose("6.5.0")
check("an older release without a checksum still checks its size and that it's an installer",
      Path(updater.download(**quiet)).read_bytes() == SETUP)

# no network: the list keeps what it had and says so; a fresh copy can't choose
real_list = updater.LIST_API
s_ = socket.socket()
s_.bind(("127.0.0.1", 0))
dead = s_.getsockname()[1]
s_.close()
updater.LIST_API = f"http://127.0.0.1:{dead}/repos/o/r/releases?per_page=100"
v = updater.versions(refresh=True, **quiet)
check("no network: the list says so", "internet" in v["error"], v["error"])
updater._versions.update(list=[], at=0.0)
check("no network: going back explains instead of failing oddly", raises(lambda: updater.choose("6.8.0"), "internet") is True)
updater.LIST_API = real_list
updater.versions(refresh=True, **quiet)
updater.choose("6.8.0")
real_dl = updater._asset["browser_download_url"]
updater._asset["browser_download_url"] = f"http://127.0.0.1:{dead}/dl/setup/ClipRadar-Setup.exe"
updater._file[0] = ""
check("no network during the download: it says so", raises(lambda: updater.download(**quiet), "internet connection") is True)
updater._asset["browser_download_url"] = real_dl

# ------------------------------------------------------------------------------------------------- backup of the data folder
data = Path(DATA)
(data / "queue.json").write_text('{"items": [1, 2]}', "utf-8")
(data / "update.json").write_text('{"auto": true}', "utf-8")
(data / "clipradar.log").write_text("log", "utf-8")
(data / "performance").mkdir(exist_ok=True)
(data / "performance" / "a.json").write_text("{}", "utf-8")
for big in ("tools", "models", "studio-browser", "temp", "updates"):
    (data / big).mkdir(exist_ok=True)
    (data / big / "f.bin").write_bytes(b"x" * 10)
db = data / "ledger.db"
c = sqlite3.connect(str(db))
c.execute("PRAGMA journal_mode=WAL")
c.execute("CREATE TABLE t (x)")
c.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(500)])
c.execute("PRAGMA user_version = 2")
c.commit()                    # left open, with its rows in the WAL: the copy has to include them
(data / "ledger.db.bak1").write_bytes(b"old backup")
updater.choose("6.8.0")
folder = Path(updater.prepare_rollback(**quiet))
got = sorted(p.name for p in folder.iterdir())
check("the backup has settings, lists and small folders", {"queue.json", "update.json", "performance", "ledger.db"} <= set(got), got)
check("but not logs, tools, models, browser profiles, temp files or old ledger backups",
      not ({"clipradar.log", "tools", "models", "studio-browser", "temp", "updates", "ledger.db.bak1"} & set(got)), got)
bc = sqlite3.connect(str(folder / "ledger.db"))
check("the ledger is copied whole, while it's open", bc.execute("SELECT count(*) FROM t").fetchone()[0] == 500
      and bc.execute("PRAGMA user_version").fetchone()[0] == 2)
bc.close()
check("the backup is named for the versions", folder.name.endswith("6.11.0 to 6.8.0") and folder.parent == updater.BACKUPS, folder.name)
for _ in range(4):
    newest = Path(updater.backup_data("6.8.0", **quiet))
check("only the last few backups are kept", len([d for d in updater.BACKUPS.iterdir() if d.is_dir()]) == updater.KEEP_BACKUPS)
check("the newest is kept", newest.is_dir(), newest)
c.close()

# ------------------------------------------------------------------------------------------------- hold and resume
p = updater.prefs()
check("going back turns automatic checks off", p["auto"] is False and p["held"]["version"] == "6.8.0"
      and p["held"]["from"] == "6.11.0" and p["held"]["backup"] == str(folder), p)
raw = json.loads((data / "update.json").read_text("utf-8"))
check("older versions read the same 'auto' switch", raw["auto"] is False)
check("this version doesn't show the hold (it's for 6.8.0)", updater.view()["held"] is None)
updater.VERSION = "6.8.0"
h = updater.view()["held"]
check("the version gone back to shows it, with the backup", h and h["from"] == "6.11.0" and h["backup"] == str(folder), h)
check("the start-up check leaves a hold alone on that version", updater.release_hold(**quiet) is False and not updater.prefs()["auto"])
updater.set_prefs(False)
check("turning checks off again keeps the hold", updater.prefs()["held"] is not None)
updater.set_prefs(True)
check("Resume updates: checks back on, hold gone", updater.prefs() == {"auto": True, "held": None})
updater.hold("6.8.0", str(folder))
(data / "update.json").write_text(json.dumps({"auto": True}), "utf-8")    # what an older version writes when its box is ticked
check("an older version that turns checks back on ends the hold", updater.prefs()["held"] is None)
updater.hold("6.8.0", str(folder))
updater.VERSION = "6.11.0"
check("updating again ends the hold at start-up", updater.release_hold(**quiet) is True and updater.prefs()["auto"] is True
      and updater.prefs()["held"] is None)
(data / "update.json").write_text("{not json", "utf-8")
check("a damaged update.json reads as the defaults", updater.prefs() == {"auto": True, "held": None})

# ------------------------------------------------------------------------------------------------- the ledger guard
# a ledger a newer Clip Radar made: an older one (SCHEMA lower) shows it and never writes to it
guard = Path(tempfile.mkdtemp(prefix="vc_test_")) / "ledger.db"
g = sqlite3.connect(str(guard))
g.execute("PRAGMA journal_mode=DELETE")    # not WAL, so any change at all (even to the journal mode) shows in the file
g.execute("CREATE TABLE t (x)")
g.execute("INSERT INTO t VALUES (1)")
g.execute(f"PRAGMA user_version = {ledger.SCHEMA + 1}")
g.commit()
g.close()
before = hashlib.sha256(guard.read_bytes()).hexdigest()
ledger._reset_state()
r = ledger._open(str(guard))
check("a newer ledger opens read-only", r is None and ledger._state["mode"] == "readonly" and "newer" in ledger._state["readonly_why"])
check("and isn't changed at all (no migration, no backup, no WAL)", hashlib.sha256(guard.read_bytes()).hexdigest() == before
      and not os.path.exists(str(guard) + ".bak1") and not os.path.exists(str(guard) + "-wal"))
real_schema = ledger.SCHEMA
ledger.SCHEMA = 1           # as 6.1.0 to 6.6.x are, opening a 6.7.0+ ledger
g = sqlite3.connect(str(guard))
g.execute("PRAGMA user_version = 2")
g.commit()
g.close()
before = hashlib.sha256(guard.read_bytes()).hexdigest()
ledger._reset_state()
check("a 6.1 to 6.6 layout app opens a 6.7 ledger read-only, unchanged", ledger._open(str(guard)) is None
      and ledger._state["mode"] == "readonly" and hashlib.sha256(guard.read_bytes()).hexdigest() == before)
ledger.SCHEMA = 2           # as 6.7.0 to 6.8.x are, opening a 6.9.0+ ledger (layout 3)
g = sqlite3.connect(str(guard))
g.execute("PRAGMA user_version = 3")
g.commit()
g.close()
before = hashlib.sha256(guard.read_bytes()).hexdigest()
ledger._reset_state()
check("a 6.7 to 6.8 layout app opens a 6.9 ledger read-only, unchanged", ledger._open(str(guard)) is None
      and ledger._state["mode"] == "readonly" and hashlib.sha256(guard.read_bytes()).hexdigest() == before)
ledger.SCHEMA = 3           # as 6.9.0 and 6.10.0 are, opening a 6.11.0+ ledger (layout 4)
g = sqlite3.connect(str(guard))
g.execute("PRAGMA user_version = 4")
g.commit()
g.close()
before = hashlib.sha256(guard.read_bytes()).hexdigest()
ledger._reset_state()
check("a 6.9 to 6.10 layout app opens a 6.11 ledger read-only, unchanged", ledger._open(str(guard)) is None
      and ledger._state["mode"] == "readonly" and hashlib.sha256(guard.read_bytes()).hexdigest() == before)
ledger.SCHEMA = 5           # as 6.14.0 to 6.52.x are, opening a 6.53.0+ ledger (layout 6)
g = sqlite3.connect(str(guard))
g.execute("PRAGMA user_version = 6")
g.commit()
g.close()
before = hashlib.sha256(guard.read_bytes()).hexdigest()
ledger._reset_state()
check("a 6.14 to 6.52 layout app opens a 6.53 ledger read-only, unchanged", ledger._open(str(guard)) is None
      and ledger._state["mode"] == "readonly" and hashlib.sha256(guard.read_bytes()).hexdigest() == before)
ledger.SCHEMA = real_schema
ledger._reset_state()

# ------------------------------------------------------------------------------------------------- a portable copy
updater.installed = lambda: False
updater.portable = lambda: True
app = Path(tempfile.mkdtemp(prefix="vc_test_")) / "ClipRadar"
app.mkdir()
real_app = paths.APP_DIR
paths.APP_DIR = app
v = updater.versions(refresh=True, **quiet)
by = {x["version"]: x for x in v["versions"]}
check("a portable copy goes back with portable zips", by["6.8.0"]["can_go_back"] and not by["6.5.0"]["can_go_back"] and v["portable"])
check("a release with no portable zip says so", raises(lambda: updater.choose("6.5.0"), "no portable copy") is True)
updater.choose("6.8.0")
z = updater.download(**quiet)
check("the portable zip is downloaded and checked", Path(z).name == "ClipRadar-portable-6.8.0.zip")
exe = Path(updater.unpack_portable(z, **quiet))
check("it's unpacked beside this copy, which isn't touched", exe.name == "ClipRadar.exe" and exe.read_bytes() == b"MZ portable"
      and app.parent / "ClipRadar 6.8.0" in exe.parents and not any(app.iterdir()), exe)
exe2 = Path(updater.unpack_portable(z, **quiet))
check("going back twice doesn't overwrite the first", "ClipRadar 6.8.0 (2)" in str(exe2))
updater.choose("6.0.0")
r = raises(lambda: updater.download(**quiet), "isn't Clip Radar")
check("a portable zip with files outside its folder is refused", r is True or "outside" in str(r), r)
bad = updater.DOWNLOADS / "evil.zip"
bad.write_bytes(EVIL)
r = raises(lambda: updater.unpack_portable(str(bad), **quiet), "outside its folder")
check("and unpacking one never writes outside", r is True and not (app.parent.parent / "escape").exists(), r)
opened = []
updater._open_after_exit = lambda e: opened.append(e)
updater.choose("6.8.0")
updater.launch_installer(str(exe), **quiet)
check("the other copy opens once this one closes", opened == [str(exe)] and updater.view()["state"] == "installing")
check("and the panel says so", updater.view()["portable"] and updater.view()["beside"] == str(app.parent))
paths.APP_DIR = real_app
updater.installed = lambda: True
updater.portable = lambda: False

# ------------------------------------------------------------------------------------------------- the install thread
import server  # noqa: E402

launched, closed = [], []
server.shutdown_hook[0] = lambda: closed.append(1)
updater.launch_installer = lambda path, log=print: launched.append((path, dict(updater.prefs()), updater.state["state"]))
server.busy = lambda include_live=True: False
server.time = types.SimpleNamespace(sleep=lambda s: None, time=time.time)
(data / "update.json").write_text(json.dumps({"auto": True}), "utf-8")
updater.state.update(state="idle")
updater.versions(refresh=True, **quiet)
updater.choose("6.8.0")
server._update_running.acquire()
server._install_update()
check("going back: the data is copied and checks are held before the installer starts",
      launched and launched[0][1]["auto"] is False and launched[0][1]["held"]["version"] == "6.8.0"
      and Path(launched[0][1]["held"]["backup"]).is_dir() and closed, launched)
check("and it shows as busy the whole time (no idle gap after the download)", launched and launched[0][2] == "preparing")
server._update_running.release()

launched.clear()
(data / "update.json").write_text(json.dumps({"auto": True}), "utf-8")
updater.choose("6.8.0")
updater.prepare_rollback = lambda log=print: (_ for _ in ()).throw(RuntimeError("Couldn't copy your data before going back"))
server._update_running.acquire()
server._install_update()
check("a failed backup installs nothing and leaves checks as they were", not launched and updater.prefs()["auto"] is True
      and "Couldn't copy" in updater.view()["error"] and server._update_running.acquire(blocking=False))
server._update_running.release()

updater.prepare_rollback = lambda log=print: updater.hold("6.8.0", "x") or "x"
updater.launch_installer = lambda path, log=print: (_ for _ in ()).throw(RuntimeError("Setup didn't start"))
(data / "update.json").write_text(json.dumps({"auto": True}), "utf-8")
updater.choose("6.8.0")
server._update_running.acquire()
server._install_update()
check("if the installer doesn't start, automatic checks come back", updater.prefs() == {"auto": True, "held": None}
      and "didn't start" in updater.view()["error"])

server.live_sessions["x"] = types.SimpleNamespace(_finished=False, replay=False, recording_of="1", stop_flag=threading.Event())
updater.choose("6.8.0")
server._update_running.acquire()
server._install_update()
check("going back waits for a live recording to finish", "live recording" in updater.view()["error"]
      and updater.prefs()["auto"] is True)
server.live_sessions.pop("x")

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
