"""
Updates from GitHub Releases.

Clip Radar checks the latest release of the repository and compares its tag
(vX.Y.Z) with the running version. Installed copies download the new
ClipRadar-Setup.exe and run it silently; the installer closes Clip Radar,
upgrades it in place and opens it again. Portable and source copies just point
to the release page.

6.10.0, going back: Settings › Updates › All versions can also install an OLDER
release, for when an update broke something. The installer (or, for a portable
copy, the portable zip, unpacked next to this one) is checked against GitHub's
size and sha256, the data folder is copied to rollback-backups/ first, and
automatic update checks are turned off in update.json (every version reads its
"auto") so the older version isn't updated straight back. Ledgers since 6.1.0
open read-only when a newer Clip Radar made them, so the older version never
writes to a newer history.

CLIPRADAR_UPDATE_API overrides the release URL (tests).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import paths
from version import VERSION

REPO = "allen1versonfr/ClipRadar"
API = os.environ.get("CLIPRADAR_UPDATE_API", f"https://api.github.com/repos/{REPO}/releases/latest")
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
SETUP_ASSET = "ClipRadar-Setup.exe"
OLD_ASSET = "VodClipper-Setup.exe"         # read-only compatibility with genuine pre-4.0 release archives
PORTABLE_ASSET = "ClipRadar-portable.zip"
AUTO_EVERY = 6 * 3600                      # background check interval
PREFS = paths.DATA_DIR / "update.json"
DOWNLOADS = paths.DATA_DIR / "updates"
BACKUPS = paths.DATA_DIR / "rollback-backups"
KEEP_BACKUPS = 3
# what each version does with ledger.db: the newest SCHEMA it knows (versions before 6.1.0 don't open it)
LEDGER_SCHEMAS = (((6, 53, 0), 6), ((6, 14, 0), 5), ((6, 11, 0), 4), ((6, 9, 0), 3), ((6, 7, 0), 2), ((6, 1, 0), 1))

_lock = threading.Lock()
state = {
    "current": VERSION,
    "state": "idle",          # idle | checking | downloading | ready | preparing | installing | error
    "available": False,
    "latest": "",
    "notes": "",
    "page": RELEASES_PAGE,
    "published": "",
    "size": 0,
    "progress": 0.0,
    "error": "",
    "checked": 0.0,
    "rollback": False,        # the chosen version is older than this one (going back)
}
_asset: dict = {}
_file = [""]


def parse_version(v: str) -> tuple:
    """'v2.10.1' -> (2, 10, 1). Anything after the numbers (-beta) is ignored."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", v or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def newer(a: str, b: str) -> bool:
    """True when version a is newer than version b."""
    pa, pb = parse_version(a), parse_version(b)
    n = max(len(pa), len(pb))
    return pa + (0,) * (n - len(pa)) > pb + (0,) * (n - len(pb))


def installed() -> bool:
    """Installed with Setup (so it can update itself): the uninstaller sits next to the exe."""
    return paths.FROZEN and sys.platform == "win32" and any(
        (paths.APP_DIR / n).is_file() for n in ("unins000.exe", "unins001.exe"))


def portable() -> bool:
    """A portable copy (ClipRadar.exe without Setup's uninstaller): it can go back by unpacking another copy."""
    return paths.FROZEN and sys.platform == "win32" and not installed()


def prefs() -> dict:
    """auto: check for updates on its own. held: went back to an older version ({version, from, at, backup}), so
    automatic checks are off until the owner resumes them. Older versions only read and write "auto"."""
    try:
        p = json.loads(PREFS.read_text("utf-8"))
        held = p.get("held") if isinstance(p.get("held"), dict) and p["held"].get("version") else None
        return {"auto": bool(p.get("auto", True)), "held": held}
    except Exception:
        return {"auto": True, "held": None}


def _write_prefs(p: dict):
    try:
        PREFS.parent.mkdir(parents=True, exist_ok=True)
        tmp = PREFS.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: v for k, v in p.items() if v is not None}), "utf-8")
        os.replace(tmp, PREFS)
    except OSError:
        pass


def set_prefs(auto: bool):
    """Turning automatic checks back on also ends a hold (Resume updates)."""
    p = prefs()
    _write_prefs({"auto": bool(auto), "held": None if auto else p["held"]})


def restore_prefs(p: dict):
    """Put back what prefs() returned (going back didn't happen after all)."""
    _write_prefs({"auto": bool(p.get("auto", True)), "held": p.get("held")})


def hold(version: str, backup: str = ""):
    """Going back to version: stop automatic checks so it isn't updated straight back to the latest."""
    _write_prefs({"auto": False, "held": {"version": version, "from": VERSION, "at": time.time(), "backup": backup}})


def release_hold(log=print) -> bool:
    """At start-up: a hold for a version older than this one is over (the owner updated again), so automatic
    checks come back on. Returns True when it did that."""
    h = prefs()["held"]
    if h and newer(VERSION, str(h.get("version") or "")):
        set_prefs(True)
        log(f"Updated again from {h.get('version')} to {VERSION}: automatic update checks are back on")
        return True
    return False


def view() -> dict:
    with _lock:
        v = dict(state)
        has_asset = bool(_asset.get("browser_download_url"))
    v["can_install"] = installed() and (has_asset if v["available"] else True)
    tok = get_token()
    v["token"] = bool(tok)
    v["token_hint"] = ("…" + tok[-4:]) if tok else ""
    p = prefs()
    v["auto"] = p["auto"]
    h = p["held"]
    v["held"] = {"version": str(h.get("version") or ""), "from": str(h.get("from") or ""),
                 "backup": str(h.get("backup") or "")} if h and h.get("version") == VERSION else None
    v["portable"] = portable()
    v["history"] = history_note(v["latest"]) if v["rollback"] else ""
    v["backups"] = str(BACKUPS)
    v["beside"] = str(paths.APP_DIR.parent) if v["portable"] else ""
    v["app_dir"] = str(paths.APP_DIR) if v["portable"] else ""
    return v


TOKEN_FILE = paths.DATA_DIR / "github.dat"


def get_token() -> str:
    """GitHub access token for a private repository (stored encrypted), or ''."""
    try:
        from secret import unprotect
        return unprotect(TOKEN_FILE.read_bytes()).decode("utf-8").strip()
    except Exception:
        return ""


def set_token(tok: str):
    tok = (tok or "").strip()
    if not tok:
        try:
            TOKEN_FILE.unlink()
        except OSError:
            pass
        return
    if not re.fullmatch(r"(ghp_|github_pat_|gho_|ghs_)[A-Za-z0-9_]{20,255}", tok):
        raise ValueError("That doesn't look like a GitHub token. They start with github_pat_ or ghp_.")
    from secret import protect
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_bytes(protect(tok.encode("utf-8")))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _request(url: str, timeout: float = 15, accept: str = "application/vnd.github+json", auth: bool = True):
    headers = {"Accept": accept, "User-Agent": f"Clip Radar/{VERSION}", "X-GitHub-Api-Version": "2022-11-28"}
    tok = get_token() if auth else ""
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(url, headers=headers)
    if tok:
        try:
            return urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            if not loc:
                raise
            loc = urllib.parse.urljoin(url, loc)
            if urllib.parse.urlsplit(loc).netloc == urllib.parse.urlsplit(url).netloc:
                # same API host: a renamed or moved repository. Keep the token.
                return _request(loc, timeout, accept=accept, auth=True)
            # private assets redirect to a signed download link that must NOT get the token
            return _request(loc, timeout, accept="application/octet-stream", auth=False)
    return urllib.request.urlopen(req, timeout=timeout)


def _plain_notes(md: str) -> str:
    """Release notes for display: drop the download footer and markdown emphasis."""
    md = (md or "").split("\n---", 1)[0]
    md = re.sub(r"\*\*(.+?)\*\*", r"\1", md)
    md = re.sub(r"`([^`]+)`", r"\1", md)
    md = re.sub(r"^#+\s*", "", md, flags=re.M)
    return md.strip()


def check(log=print) -> dict:
    """Ask GitHub for the latest release. Never raises; problems land in state['error']."""
    with _lock:
        if state["state"] in ("checking", "downloading", "preparing", "installing"):
            return dict(state)
        state.update(state="checking", error="")
    try:
        with _request(API) as r:
            rel = json.load(r)
        tag = rel.get("tag_name") or ""
        if not parse_version(tag):
            raise ValueError(f"unexpected release tag {tag!r}")
        asset = _pick_asset(rel.get("assets") or [])
        avail = newer(tag, VERSION)
        with _lock:
            _asset.clear()
            _asset.update(asset)
            state.update(state="ready" if (avail and _file[0] and _file[0].endswith(f"-{tag.lstrip('v')}.exe")) else "idle",
                         available=avail, rollback=False, latest=tag.lstrip("v"), notes=_plain_notes(rel.get("body", "")),
                         page=rel.get("html_url") or RELEASES_PAGE, published=rel.get("published_at") or "",
                         size=int(asset.get("size") or 0), checked=time.time(), error="")
        log(f"Update check: latest {tag}, running {VERSION}{' (update available)' if avail else ''}")
    except urllib.error.HTTPError as e:
        has_tok = bool(get_token())
        if e.code == 401:
            msg = "GitHub didn't accept your access token. Check it (or remove it) under Private repository below."
        elif e.code in (403, 429):
            msg = "GitHub is limiting update checks right now. Try again in an hour."
        elif e.code == 404:
            msg = ("Your access token can't see Clip Radar's releases. Give it read access to the repository's contents."
                   if has_tok else "Couldn't find Clip Radar's releases. The repository is private: add a GitHub "
                   "access token under Private repository below, or make the repository public.")
        else:
            msg = f"Couldn't check for updates (GitHub said {e.code})."
        with _lock:
            state.update(state="error", error=msg, checked=time.time())
    except ValueError as e:
        log(f"Update check: {e}")
        with _lock:
            state.update(state="error", available=False, checked=time.time(),
                         error="The latest release on GitHub doesn't have a version number, so it was skipped.")
    except Exception as e:
        log(f"Update check failed: {e}")
        with _lock:
            state.update(state="error", error="Couldn't reach GitHub to check for updates. Check your internet connection.",
                         checked=time.time())
    return view()


_versions = {"at": 0.0, "list": []}
LIST_API = API.rsplit("/latest", 1)[0] + "?per_page=100"


def _pick_asset(assets: list) -> dict:
    return next((a for a in assets if a.get("name") == SETUP_ASSET), None) or \
        next((a for a in assets if a.get("name") == OLD_ASSET), {})


def _named(assets: list, name: str) -> dict:
    return next((a for a in assets if a.get("name") == name and a.get("browser_download_url")), {})


def ledger_schema(version: str) -> int:
    """The ledger layout a version writes; 0 for versions that don't keep one (before 6.1.0)."""
    pv = parse_version(version)
    return next((n for since, n in LEDGER_SCHEMAS if pv >= since), 0)


def history_note(version: str) -> str:
    """What going back to version does to History (ledger.db), in a sentence; '' when nothing changes."""
    try:
        import ledger
        now = ledger.SCHEMA
    except Exception:       # noqa: BLE001
        now = ledger_schema(VERSION)
    then = ledger_schema(version)
    if then >= now:
        return ""
    if then == 0:
        return (f"Version {version} doesn't keep a History, so History won't change while you use it. "
                "When you update again, it adds clips from that time from your project folders.")
    return (f"Version {version} can show your History but won't add to it, because a newer version made it. "
            "When you update again, it adds clips from that time from your project folders.")


def versions(refresh: bool = False, log=print) -> dict:
    """Every release on GitHub, newest first (Settings › Updates › All versions). Cached for 10 minutes."""
    if refresh or time.time() - _versions["at"] > 600 or not _versions["list"]:
        try:
            with _request(LIST_API) as r:
                rels = json.load(r)
            out = []
            for rel in rels if isinstance(rels, list) else []:
                tag = rel.get("tag_name") or ""
                if not parse_version(tag) or rel.get("draft"):
                    continue                        # the laughter-model download (models-v1) isn't a version
                assets = rel.get("assets") or []
                a = _pick_asset(assets)
                out.append({"version": tag.lstrip("v"), "name": rel.get("name") or tag, "published": rel.get("published_at") or "",
                            "notes": _plain_notes(rel.get("body", "")), "page": rel.get("html_url") or RELEASES_PAGE,
                            "setup": a, "archive": not a,
                            # going back only with today's file names: VodClipper's installer goes to another folder
                            "back": _named(assets, SETUP_ASSET), "portable": _named(assets, PORTABLE_ASSET)})
            out.sort(key=lambda x: parse_version(x["version"]), reverse=True)
            _versions.update(at=time.time(), list=out, error="")
        except Exception as e:
            log(f"Couldn't list versions: {e}")
            _versions["error"] = "Couldn't get the list of versions from GitHub. Check your internet connection."
    can = installed()
    port = portable()
    rows = []
    for x in _versions["list"]:
        is_newer = newer(x["version"], VERSION)
        older = newer(VERSION, x["version"])
        back_file = (x.get("portable") if port else x.get("back")) or {}
        rows.append({k: v for k, v in x.items() if k not in ("setup", "back", "portable")} | {
            "current": x["version"] == VERSION, "newer": is_newer,
            "installable": can and is_newer and bool(x["setup"].get("browser_download_url")),
            "can_go_back": older and (can or port) and bool(back_file),
            "history": history_note(x["version"]) if older else ""})
    return {"current": VERSION, "versions": rows, "error": _versions.get("error", ""), "can_install": can,
            "can_go_back": can or port, "portable": port}


def choose(version: str):
    """Install this version instead of the latest (Settings › Updates › All versions): a newer one, or an older one
    to go back to when an update broke something."""
    if version == VERSION or not parse_version(version):
        raise ValueError("That's the version you have.")
    back = newer(VERSION, version)
    if back and not (installed() or portable()):
        raise ValueError("This copy of Clip Radar wasn't installed with Setup, so it can't go back to another version.")
    if not _versions["list"]:
        versions(refresh=True)
    rel = next((x for x in _versions["list"] if x["version"] == version), None)
    if not rel:
        raise ValueError(_versions.get("error") or f"Couldn't find version {version} on GitHub.")
    asset = ((rel.get("portable") if portable() else rel.get("back")) or {}) if back else rel["setup"]
    if not asset.get("browser_download_url"):
        what = "portable copy" if back and portable() else "installer"
        raise ValueError(f"Version {version} can't be installed from here: its release on GitHub has no {what}.")
    with _lock:
        _asset.clear()
        _asset.update(asset)
        state.update(available=True, latest=version, notes=rel["notes"], page=rel["page"], published=rel["published"],
                     size=int(asset.get("size") or 0), state="idle", error="", rollback=back)
        if _file[0] and Path(_file[0]).name != _dest_name(version, asset):
            _file[0] = ""


def _dest_name(ver: str, asset: dict) -> str:
    return f"ClipRadar-portable-{ver}.zip" if str(asset.get("name") or "").endswith(".zip") else f"ClipRadar-Setup-{ver}.exe"


def ready_file() -> str:
    """The chosen version's download when it's already here and checked, else ''."""
    with _lock:
        f, ver, a = _file[0], state["latest"], dict(_asset)
    return f if f and os.path.isfile(f) and Path(f).name == _dest_name(ver, a) else ""


def _looks_right(path: Path, zip_: bool):
    """Past size and checksum: an installer is a Windows program; a portable zip opens and has Clip Radar in it."""
    if zip_:
        import zipfile
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                if any(n.startswith(("/", "\\")) or ":" in n or ".." in n.replace("\\", "/").split("/") for n in names):
                    raise RuntimeError("the portable copy isn't Clip Radar (it has files outside its folder)")
                if z.testzip() is not None or not any(n.lower().endswith("clipradar.exe") for n in names):
                    raise RuntimeError("the portable copy is damaged or isn't Clip Radar")
        except zipfile.BadZipFile:
            raise RuntimeError("the portable copy is damaged or isn't Clip Radar") from None
    else:
        with open(path, "rb") as f:
            if f.read(2) != b"MZ":
                raise RuntimeError("the download isn't a Windows installer")


def download(log=print) -> str:
    """Download the chosen version's installer, or portable zip (resumes nothing; small enough to fetch again).
    Checks its size and GitHub's sha256 when the release lists one. Returns its path."""
    with _lock:
        if not state["available"] or not _asset.get("browser_download_url"):
            raise RuntimeError("There's no update to download.")
        url, size, digest = _asset["browser_download_url"], int(_asset.get("size") or 0), _asset.get("digest") or ""
        api_url = _asset.get("url") or ""
        ver = state["latest"]
        name = _dest_name(ver, _asset)
        state.update(state="downloading", progress=0.0, error="")
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    for old in [*DOWNLOADS.glob("ClipRadar-Setup-*"), *DOWNLOADS.glob("VodClipper-Setup-*"),
                *DOWNLOADS.glob("ClipRadar-portable-*")]:        # earlier updates
        try:
            old.unlink()
        except OSError:
            pass
    dest = DOWNLOADS / name
    part = dest.with_suffix(".part")
    try:
        h = hashlib.sha256()
        got = 0
        src = _request(api_url, timeout=60, accept="application/octet-stream") if (api_url and get_token()) \
            else _request(url, timeout=60, auth=False)
        with src as r, open(part, "wb") as f:
            total = size or int(r.headers.get("Content-Length") or 0)
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if total:
                    with _lock:
                        state["progress"] = min(got / total, 1.0)
        if size and got != size:
            raise RuntimeError(f"the download was incomplete ({got} of {size} bytes)")
        if digest.startswith("sha256:") and h.hexdigest() != digest.split(":", 1)[1].lower():
            raise RuntimeError("the download didn't match GitHub's checksum")
        _looks_right(part, name.endswith(".zip"))
        os.replace(part, dest)
    except Exception as e:
        try:
            part.unlink()
        except OSError:
            pass
        log(f"Update download failed: {e}")
        with _lock:
            state.update(state="error", error=f"Couldn't download version {ver}: {e}." if isinstance(e, RuntimeError)
                         else f"Couldn't download version {ver}. Check your internet connection and try again.")
        raise RuntimeError(state["error"]) from None
    _file[0] = str(dest)
    with _lock:
        state.update(state="ready", progress=1.0)
    log(f"Update {ver} downloaded to {dest}")
    return str(dest)


# ------------------------------------------------------------------------------------------------- going back

# never copied: downloads, tools, models, browser profiles and caches (large, and fetched again when needed)
_SKIP_DIRS = {"tools", "models", "whisper-vulkan", "studio-browser", "temp", "downloading", "updates", "webview",
              "rollback-backups", "backups", "__pycache__"}
_BIG_DIR = 200 << 20


def _dir_size(d: str, stop: int) -> int:
    """Bytes in d, stopping once past stop (a large folder isn't walked to the end)."""
    n = 0
    for root, _dirs, files in os.walk(d):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
            if n > stop:
                return n
    return n


def _skip_file(name: str) -> bool:
    low = name.lower()
    return (low.endswith((".log", ".tmp", ".part", "-wal", "-shm", "-journal")) or ".db.bak" in low
            or ".broken-" in low or low == "ledger.db")


def backup_data(target: str, log=print) -> str:
    """Copy the data folder's settings, lists and History to rollback-backups/<date> <from> to <target>, before going
    back. The ledger is copied through SQLite (whole, even while it's open). Keeps the last few. Returns the folder."""
    import shutil
    import sqlite3
    src = paths.DATA_DIR
    stamp = time.strftime("%Y-%m-%d %H%M%S")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    dest = tmp = BACKUPS / f"{stamp} {VERSION} to {target}"
    n = 2
    while tmp.exists():
        dest = tmp = BACKUPS / f"{stamp} {VERSION} to {target} ({n})"
        n += 1
    try:
        tmp.mkdir()
        for e in os.scandir(src):
            if e.is_dir(follow_symlinks=False):
                if e.name.lower() in _SKIP_DIRS or e.name.startswith(".") or _dir_size(e.path, _BIG_DIR) > _BIG_DIR:
                    continue
                shutil.copytree(e.path, tmp / e.name, ignore=lambda _d, names: [n for n in names if _skip_file(n)])
            elif e.is_file(follow_symlinks=False) and not _skip_file(e.name):
                shutil.copy2(e.path, tmp / e.name)
        db = src / "ledger.db"
        if db.is_file():
            c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
            out = sqlite3.connect(str(tmp / "ledger.db"))
            try:
                c.backup(out)
            finally:
                out.close()
                c.close()
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        log(f"Backup before going back failed: {e}")
        raise RuntimeError("Couldn't copy your data before going back, so nothing was changed. "
                           "Check there's free space on the drive and try again.") from None
    old = sorted((d for d in BACKUPS.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime)
    for d in old[:-KEEP_BACKUPS]:
        shutil.rmtree(d, ignore_errors=True)
    log(f"Copied the data folder to {dest} before going back to {target}")
    return str(dest)


def prepare_rollback(log=print) -> str:
    """Before an older version is installed: back up the data folder, then stop automatic update checks."""
    with _lock:
        target = state["latest"]
    folder = backup_data(target, log)
    hold(target, folder)
    return folder


def unpack_portable(zip_path: str, log=print) -> str:
    """Unpack a portable zip to "ClipRadar <version>" next to this copy (or a numbered one when that's taken).
    Returns the ClipRadar.exe in it. Nothing is written outside that folder."""
    import shutil
    import zipfile
    with _lock:
        ver = state["latest"]
    base = paths.APP_DIR.parent
    dest = base / f"ClipRadar {ver}"
    n = 2
    while dest.exists():
        dest = base / f"ClipRadar {ver} ({n})"
        n += 1
    tmp = base / f".{dest.name}.partial"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_path) as z:
            root = tmp.resolve()
            for m in z.infolist():
                out = (tmp / m.filename).resolve()
                if out != root and root not in out.parents:
                    raise RuntimeError("the portable copy has files outside its folder")
            z.extractall(tmp)
        exe = next((p for p in tmp.rglob("*.exe") if p.name.lower() == "clipradar.exe"), None)
        if not exe:
            raise RuntimeError("the portable copy has no ClipRadar.exe")
        rel = exe.relative_to(tmp)
        os.replace(tmp, dest)
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        log(f"Unpacking {zip_path} failed: {e}")
        raise RuntimeError(f"Couldn't unpack version {ver}: {e}." if isinstance(e, RuntimeError)
                           else f"Couldn't unpack version {ver} next to this copy. Check there's free space.") from None
    log(f"Unpacked version {ver} to {dest}")
    return str(dest / rel)


def launch_installer(path: str, log=print):
    """Run Setup silently. It waits for Clip Radar to close, upgrades it, then opens it again. For a portable copy
    going back, path is the other copy's ClipRadar.exe: it opens once this one has closed."""
    if path.lower().endswith("clipradar.exe") and portable():
        _open_after_exit(path)
        with _lock:
            state.update(state="installing")
        log(f"Version {state['latest']} opens once this copy closes")
        return
    if not installed():
        raise RuntimeError("This copy of Clip Radar wasn't installed with Setup, so it can't update itself.")
    args = [path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1",
            f"/LOG={DOWNLOADS / 'update-install.log'}"]
    flags = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, close_fds=True, creationflags=flags, cwd=str(DOWNLOADS))
    with _lock:
        state.update(state="installing")
    log(f"Started the installer for {state['latest']}")


def _open_after_exit(exe: str):
    """Start exe once this process has ended (it would otherwise just bring this window forward)."""
    q = exe.replace("'", "''")
    script = f"Wait-Process -Id {os.getpid()} -Timeout 120 -ErrorAction SilentlyContinue; Start-Process -FilePath '{q}'"
    import base64
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    flags = 0x00000008 | 0x00000200 | 0x08000000    # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
                     close_fds=True, creationflags=flags, cwd=str(Path(exe).parent))


def start_background(log=print):
    """Check shortly after start-up, then every few hours, while automatic checks are on."""
    release_hold(log)

    def loop():
        time.sleep(8)
        while True:
            if prefs()["auto"]:
                check(log)
            time.sleep(AUTO_EVERY)
    threading.Thread(target=loop, daemon=True, name="update-check").start()
