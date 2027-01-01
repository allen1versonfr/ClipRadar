"""
What working on Clip Radar repeats, one command each. For development only: nothing in the app uses it, and neither the
installer nor the portable version has it.

  python scripts/dev.py tree NAME BRANCH        a new checkout beside this one on a new branch of main, ready to test in
  python scripts/dev.py update                  brings the main checkout up to GitHub's main. Changes nothing when it's on another
                                                branch, has commits of its own, or a file in the way that isn't committed
  python scripts/dev.py test [NAME ...]         test files whose name has NAME in it, or those for what changed; 3 at a time, the
                                                slowest first. --exact: only the file with exactly that name.
                                                --skip-missing (what release uses): one that fails and names a tool this
                                                PC doesn't have (FFmpeg, yt-dlp, ...) is said to be skipped, not failed
  python scripts/dev.py web                     type check, unit tests and build of the screens: all three, also when one fails
  python scripts/dev.py bump X.Y.Z [PART ...]   the version, the README badge, the changelog heading and the routes list. PART:
                                                its parts there, like Changed Fixed (Added for X.Y.0, else Fixed). Warns when
                                                main, an open pull request or another checkout has that version
  python scripts/dev.py renumber [X.Y.Z]        after a clash: merges main, keeps both changelog parts and gives this branch
                                                X.Y.Z (the next free one) everywhere it wrote its old version, comments too
  python scripts/dev.py check                   what a pull request forgets most: versions, lint, routes, split modules,
                                                and a commit with an email that isn't GitHub's noreply one
                                                (ruff is installed if it's missing, or lint is skipped and says why)
  python scripts/dev.py ci PR [--wait MIN]      wait for a pull request's checks (40 minutes at most, saying how they stand
                                                each minute), and show the failed test's lines as soon as it does; exit 2 if
                                                they're still running. Run it in the background, or with --wait 9 where a
                                                command may take 10 minutes
  python scripts/dev.py release PR              wait for its checks, test it merged with the newest main, merge it and wait until
                                                its release has its files (notes, tests and scripts are only merged). Stops if
                                                main moved meanwhile or has its version or a newer one. Only once the owner said so.
                                                One at a time on this PC: once its checks passed it has its turn until it's out,
                                                and another session's release waits before it tests or merges anything
                                                --rides: an app change without a version of its own is merged, and goes out with
                                                the next release (its notes under [Unreleased], which check has that version take)
  python scripts/dev.py lab SCRIPT [ARG ...]    run a script against a throwaway copy of the app where uploads are made up:
                                                it gets S (the server), D (its folder), project(video) and uploads (what was sent)
  python scripts/dev.py export VIDEO [--erase 10-40 ...] [--check-songs]
                                                Export VOD on one file, without the app. --check-songs sends the erased
                                                parts' sound to Shazam, as the app does
  python scripts/dev.py ledger [FILE]           the owner's keeps, skips and missed moments, against what the ledger plan
                                                (issue 325, steps 4 and 5) waits for. Only reads
  python scripts/dev.py estimate [FILE]         how good the views estimate's guesses would have been on the owner's posts
                                                (performance.json): of the last 30 at each check, how many landed in the
                                                range and how far off the middle guess was. Only reads
  python scripts/dev.py pr TITLE [--body FILE]  commit every change, always with the owner's private GitHub email, push the
                                                branch and open a draft pull request (--body: its description). With one open
                                                already it gets the commit. git add new files first. --trailer LINE ends the
                                                commit message with it (Co-Authored-By: ...). Runs check first (--no-check
                                                skips it), and won't push while that pull request's checks run with none
                                                failed, which would start them over (--restart pushes anyway)
  python scripts/dev.py timings [--days N]      how long a round of checks takes now (default: the last 7 days of passing pull
                                                request runs): the round, each job and the slowest steps. Only reads
  python scripts/dev.py clean [--yes]           list the finished checkouts and branches, and why the others stay. --yes removes
                                                them: merged, nothing in them that isn't on GitHub, and not used for a day
  python scripts/dev.py bench [--pairs N] BEFORE AFTER SCRIPT [ARG ...]
                                                how long SCRIPT takes with each version of src, in alternating pairs, so a
                                                recording running meanwhile slows both alike: the median and range. A version is
                                                a folder or a branch, tag or commit. SCRIPT imports the app's modules without
                                                touching sys.path; a global called seconds in it is taken instead of its time
  python scripts/dev.py facecams BEFORE [AFTER] the facecam boxes of two versions (AFTER: this checkout) on real clips, which are only
                                                read, and a picture of every clip whose box changed. --streams N --per N
                                                Then the same on the hand-checked clips (D:\\clipradar-facecams), with how many each
                                                version has right; exit 1 if one got worse. --streams 0: only those

test, web, check, lab, export and facecams take --low (before the other words of lab): one test at a time, a third of the
processor and only what nothing else wants. For when the owner is live.
Heavy work (test, web, lab, export, bench, facecams, and what release runs) goes one at a time on this PC: a second session waits.
Only a short test run (under two minutes of tests, as last timed) goes ahead, one at a time too, unless a bench is measuring.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import datetime
import glob
import json
import os
import re
import runpy
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REPO = "allen1versonfr/ClipRadar"
WHY = re.compile(r"\[FAIL|FAILED|Traceback|^\w*(Error|Exception)\b|##\[error\]|Fatal Python|✗|AssertionError")


def out(*cmd: str, cwd: str = "", ok: bool = True) -> str:
    p = subprocess.run(cmd, cwd=cwd or ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if ok and p.returncode:
        raise SystemExit(f"{' '.join(cmd[:4])} failed: {(p.stderr or p.stdout).strip()[-600:]}")
    return p.stdout.strip()


def gh(*a: str, ok: bool = True) -> str:
    exe = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    return out(exe, *a, ok=ok)


def main_checkout() -> str:
    """The first checkout, which has the tools and the screens' packages; the others are its worktrees."""
    return os.path.dirname(out("git", "rev-parse", "--path-format=absolute", "--git-common-dir"))


def test_env() -> dict:
    return dict(os.environ, PYTHONUTF8="1", PATH=os.path.join(main_checkout(), "tools") + os.pathsep + os.environ["PATH"])


def shared(name: str) -> str:
    """A file every checkout of this repository sees."""
    return os.path.join(main_checkout(), ".git", name)


def behind() -> str:
    """A warning when the main checkout is behind GitHub's main, as last fetched; '' when it isn't."""
    n = out("git", "rev-list", "--count", "HEAD..origin/main", cwd=main_checkout(), ok=False)
    return f"[behind] the main checkout ({main_checkout()}) lacks {n} commits of origin/main. Update it: python scripts/dev.py update" if n not in ("", "0") else ""


# ---------------------------------------------------------------- sharing the PC

HELD = "CLIPRADAR_DEV_LOCK"         # set for what a command that has the lock starts, so a dev.py in there doesn't wait for itself


def _grab(f) -> bool:
    """Locks the open file for this process, unless another has it. Windows and Linux let go when the process ends."""
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _who(note: str) -> str:
    with contextlib.suppress(OSError), open(note, encoding="utf-8") as n:
        return n.read()
    return ""


def _sign(note: str, what: str) -> None:
    with open(note, "w", encoding="utf-8") as n:
        n.write(f"{what} in {os.path.basename(ROOT)}, since {time.strftime('%H:%M')} (process {os.getpid()})")


@contextlib.contextmanager
def turn(what: str, sleep=time.sleep):
    """One release at a time on this PC, so main doesn't move while one is tested. Apart from alone's lock, which the
    tests inside it still wait for."""
    note, waited = shared("clipradar-release.txt"), 0
    with open(shared("clipradar-release.lock"), "ab") as f:
        while not _grab(f):
            if waited % 60 == 0:
                print(f"Waiting for its turn, after {_who(note)}", flush=True)
            sleep(2)
            waited += 2
        _sign(note, what)
        yield


@contextlib.contextmanager
def alone(what: str, sleep=time.sleep, short: bool = False):
    """Heavy work, one at a time on this PC: waits for the session that has it, saying who every minute. short: goes
    beside it, one short one at a time, unless that's a bench, whose times it would change."""
    if os.environ.get(HELD):
        yield
        return
    note, waited = shared("clipradar-heavy.txt"), 0
    with open(shared("clipradar-heavy.lock"), "ab") as f, open(shared("clipradar-short.lock"), "ab") as g:
        while not _grab(f):
            who = _who(note)
            if short and who and not who.startswith("bench") and _grab(g):
                note = shared("clipradar-short.txt")
                break
            if waited % 60 == 0:
                print(f"Waiting for {who}", flush=True)
            sleep(2)
            waited += 2
        _sign(note, what)
        os.environ[HELD] = "1"
        try:
            yield
        finally:
            del os.environ[HELD]


def go_low() -> None:
    """This process, and all it starts, only gets what nothing else wants, on a third of the processor."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
        me, cores = k.GetCurrentProcess(), os.cpu_count() or 1
        some = max(1, cores // 3)
        if not k.SetPriorityClass(me, 0x40) or not k.SetProcessAffinityMask(me, ((1 << some) - 1) << (cores - some)):      # IDLE_PRIORITY_CLASS
            raise SystemExit(f"Nothing done. Windows didn't allow low load (error {ctypes.get_last_error()}).")
    else:
        os.nice(19)
    os.environ.setdefault("CLIPRADAR_TIME_SLACK", "3")      # as in CI: timed tests get longer


# ---------------------------------------------------------------- code

def link_packages(path: str) -> str:
    """The main checkout's web packages in this one, as a link; where it is, or ''."""
    mods, link = (os.path.normpath(os.path.join(d, "web", "node_modules")) for d in (main_checkout(), path))
    if os.name != "nt" or not os.path.isdir(mods):
        return ""
    out("cmd", "/c", "mklink", "/J", link, mods)
    return link


def tree(name: str, branch: str) -> int:
    path = os.path.normpath(os.path.join(os.path.dirname(main_checkout()), name))
    out("git", "fetch", "-q", "origin")
    out("git", "worktree", "add", "--no-track", "-b", branch, path, "origin/main")
    link = link_packages(path)
    if link:
        print(f'Remove web\\node_modules with: cmd /c rmdir "{link}" before deleting the folder.')
    print(path)
    return 0


def update() -> int:
    """Fast-forwards the main checkout. Git refuses, changing nothing, when that would write over a file that isn't committed."""
    main = main_checkout()
    on = out("git", "branch", "--show-current", cwd=main)
    if on != "main":
        raise SystemExit(f"Nothing changed. {main} is on {on or 'no branch'}, not main.")
    out("git", "fetch", "-q", "origin", "main", cwd=main)
    n = out("git", "rev-list", "--count", "HEAD..origin/main", cwd=main)
    # an ignored file in the way would be written over without the second option
    out("git", "merge", "--ff-only", "--no-overwrite-ignore", "-q", "origin/main", cwd=main)
    print(f"{main}: {n + ' new commits, now at' if n != '0' else 'already at'} {out('git', 'log', '-1', '--format=%h %s', cwd=main)}")
    return 0


def pick(files: list, names: list, changed: list, exact: bool = False) -> list:
    """The test files whose name has one of the names in it (exact: is one); without names, the changed ones and the
    changed modules' own."""
    want = [n.removesuffix(".py") for n in names]
    if exact:
        return [f for f in files if os.path.basename(f)[:-3].removeprefix("test_") in [w.removeprefix("test_") for w in want]]
    if not names:
        want = [os.path.basename(c)[:-3] for c in changed if re.fullmatch(r"(src|tests|scripts)/\w+\.py", c)]
    return [f for f in files if any(w in os.path.basename(f) for w in want)]


def changed_files() -> list:
    base = out("git", "merge-base", "HEAD", "origin/main")
    return sorted(set(out("git", "diff", "--name-only", base).split("\n") + out("git", "ls-files", "-o", "--exclude-standard").split("\n")) - {""})


def why(text: str, most: int = 12) -> list:
    return [ln.strip()[:300] for ln in text.splitlines() if WHY.search(ln.strip())][:most]


QUICK = 20               # seconds of tests, as last timed, that needn't wait for another session's heavy work


def slowest_first(files: list, took: dict) -> list:
    """The ones never timed first, then the slowest: a slow one started last is waited for alone."""
    return sorted(files, key=lambda f: -took.get(os.path.basename(f), 1e9))


TOOLS = ("ffmpeg", "ffprobe", "yt-dlp", "TwitchDownloaderCLI")


def lacking(source: str, path: str) -> list:
    """The tools a test file names that aren't on this PATH."""
    return [t for t in TOOLS if t.lower() in source.lower() and not shutil.which(t, path=path)]


SHORT = 120              # and these go beside another session's heavy work, one at a time


def test(names: list, exact: bool = False, low: bool = False, skip_missing: bool = False) -> int:
    if exact and not names:
        raise SystemExit("--exact needs a name.")
    files = pick(sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))), names, [] if names else changed_files(), exact)
    if not files:
        print("No test file matches.")
        return 1
    times = shared("clipradar-test-times.json")
    try:
        with open(times, encoding="utf-8") as fh:
            took = json.load(fh)
    except (OSError, ValueError):
        took = {}
    quick = sum(took.get(os.path.basename(f), QUICK) for f in files) < QUICK
    secs = [took.get(os.path.basename(f)) for f in files]
    short = None not in secs and sum(secs) < SHORT      # one never timed here could take long
    with contextlib.nullcontext() if quick else alone(f"{len(files)} test files", short=short):
        bad, skipped = _test(slowest_first(files, took), took, low, skip_missing)
    with contextlib.suppress(OSError):          # another session saving at the same moment: its times are as good
        with open(f"{times}.{os.getpid()}", "w", encoding="utf-8") as fh:
            json.dump(took, fh, indent=1, sort_keys=True)
        os.replace(fh.name, times)
    print(f"{len(files) - bad - len(skipped)} of {len(files)} passed."
          + (f" SKIPPED, not tested here: {', '.join(skipped)}." if skipped else ""))
    return 1 if bad else 0


def _test(files: list, took: dict, low: bool, skip_missing: bool = False) -> tuple:
    """Runs them and puts how long each took in took. (How many failed, the names of those skipped for a missing tool)."""
    env, logs, most = test_env(), tempfile.mkdtemp(prefix="cr_tests_"), 45 if low else 15

    def one(f: str) -> tuple:
        log, t0 = os.path.join(logs, os.path.basename(f) + ".txt"), time.monotonic()
        with open(log, "w", encoding="utf-8") as fh:
            try:
                code = subprocess.run([sys.executable, f], cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=most * 60).returncode
            except subprocess.TimeoutExpired:
                code = f"stopped after {most} minutes"
        return f, code, time.monotonic() - t0, log
    bad, skipped = 0, []
    with concurrent.futures.ThreadPoolExecutor(1 if low else 3) as ex:
        for done in concurrent.futures.as_completed([ex.submit(one, f) for f in files]):
            f, code, secs, log = done.result()
            # after it ran: one that only names a tool, or has a stand-in for it, passes without it
            need = lacking(Path(f).read_text(encoding="utf-8"), env["PATH"]) if code and skip_missing else []
            if need:
                skipped.append(os.path.basename(f))
                print(f"[skipped] {os.path.basename(f)}: it fails here, without {' and '.join(need)}. All of it: {log}", flush=True)
                continue
            print(f"[{'ok' if code == 0 else 'FAILED'}] {os.path.basename(f)} ({secs:.0f} s)", flush=True)
            if code == 0:
                took[os.path.basename(f)] = round(secs, 1)
            else:
                bad += 1
                with open(log, encoding="utf-8", errors="replace") as fh:
                    print("\n".join("    " + ln for ln in why(fh.read())) + f"\n    exit {code}, all of it: {log}", flush=True)
    return bad, skipped


def web() -> int:
    bad = []
    with alone("the screens' checks"):
        for cmd in ("npx tsc -b --noEmit", "npx vitest run", "npm run build"):
            p = subprocess.run(cmd, cwd=os.path.join(ROOT, "web"), shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
            print(f"[{'FAILED' if p.returncode else 'ok'}] {cmd}", flush=True)
            if p.returncode:
                bad.append(cmd)
                print((p.stdout + p.stderr)[-4000:], flush=True)
    if "npm run build" in bad:
        page = os.path.join(ROOT, "src", "web", "index.html")
        print("[OLD SCREENS] The build failed, so src/web " + (f"is still the one from {time.strftime('%d/%m %H:%M', time.localtime(os.path.getmtime(page)))}."
              if os.path.isfile(page) else "has no screens.") + " What a browser test or the app shows isn't this code.")
    elif bad:
        print("The screens were built all the same: src/web is this code.")
    return 1 if bad else 0


# ---------------------------------------------------------------- a version

def _edit(name: str, change) -> None:
    with open(os.path.join(ROOT, name), encoding="utf-8", newline="") as f:
        s = f.read()
    with open(os.path.join(ROOT, name), "w", encoding="utf-8", newline="") as f:
        f.write(change(s))


PARTS = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security", "Development")      # Keep a Changelog's, and ours


def bumped(changelog: str, version: str, day: str, parts: tuple = ()) -> str:
    """The changelog with this version's heading above the newest one, unless it's there. Without parts: Added for a new
    minor or major version, Fixed for a patch."""
    if f"## [{version}]" in changelog:
        return changelog
    nl = "\r\n" if "\r\n" in changelog else "\n"
    body = "".join(f"### {p}{nl}- {nl}{nl}" for p in parts or (("Added",) if version.endswith(".0") else ("Fixed",)))
    return re.sub(r"(?m)^## \[\d", lambda m: f"## [{version}] - {day}{nl}{nl}{body}{m[0]}", changelog, count=1)


def version() -> str:
    with open(os.path.join(ROOT, "src", "version.py"), encoding="utf-8") as f:
        return re.search(r'VERSION = "([^"]+)"', f.read())[1]


def key(v: str) -> tuple:
    return tuple(int(n) for n in v.split("."))


def _version_in(text: str) -> str:
    m = re.search(r'VERSION = "([^"]+)"', text)
    return m[1] if m else ""


def main_version() -> str:
    return _version_in(out("git", "show", "origin/main:src/version.py"))


def version_at(sha: str) -> str:
    """The version of a commit on GitHub."""
    return _version_in(gh("api", f"repos/{REPO}/contents/src/version.py?ref={sha}", "-H", "Accept: application/vnd.github.raw", ok=False))


def versions_taken() -> dict:
    """{version: who has it}: the open pull requests, then the other checkouts here, whose branches may not be pushed yet."""
    mine, got = out("git", "branch", "--show-current"), {}
    for t in worktrees(out("git", "worktree", "list", "--porcelain")):
        with contextlib.suppress(OSError):
            if os.path.realpath(t["worktree"]) != os.path.realpath(ROOT):
                with open(os.path.join(t["worktree"], "src", "version.py"), encoding="utf-8") as f:
                    got[_version_in(f.read())] = f"the checkout {t['worktree']}"
    try:
        prs = _json(gh("api", f"repos/{REPO}/pulls?state=open&per_page=100"), [])
    except (SystemExit, OSError) as e:
        print(f"[not checked] versions of open pull requests: {str(e)[:200]}")
        prs = []
    for p in prs:
        if p["head"]["ref"] != mine:
            got[version_at(p["head"]["sha"])] = f"pull request {p['html_url']} ({p['title']})"
    return got


def next_free(now: str, like: str, taken: dict) -> str:
    """The first version after main's (now) that nobody has: a new minor one when like is one (X.Y.0), else a patch."""
    a, b, c = key(now)
    while True:
        b, c = (b + 1, 0) if like.endswith(".0") else (b, c + 1)
        if f"{a}.{b}.{c}" not in taken:
            return f"{a}.{b}.{c}"


def bump(new: str, parts: tuple = ()) -> int:
    if not re.fullmatch(r"\d+\.\d+\.\d+", new):
        raise SystemExit("A version is three numbers, like 6.66.0.")
    if set(parts) - set(PARTS):
        raise SystemExit(f"The changelog's parts are {', '.join(PARTS)}.")
    out("git", "fetch", "-q", "origin", ok=False)
    now, taken = main_version(), versions_taken()
    if key(new) <= key(now) or new in taken:
        print(f"[WARNING] {new} is taken: {f'main is at {now}' if key(new) <= key(now) else taken[new]}. Free: {next_free(now, new, taken)}", flush=True)
    old = version()
    _edit("src/version.py", lambda s: s.replace(f'"{old}"', f'"{new}"'))
    _edit("README.md", lambda s: s.replace(f"badge/version-{old}-", f"badge/version-{new}-").replace(f'alt="Version {old}"', f'alt="Version {new}"'))
    _edit("CHANGELOG.md", lambda s: bumped(s, new, datetime.date.today().strftime("%d/%m/%Y"), parts))
    routes()
    print(f"{old} -> {new}. Fill in its part of CHANGELOG.md.")
    return 0


def _added(base: str) -> dict:
    """{file: the numbers of the lines this branch added or changed since base}."""
    got: dict = {}
    for ln in out("git", "-c", "core.quotePath=false", "diff", "-U0", "--no-renames", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", base, "HEAD").splitlines():
        if ln.startswith("+++ "):
            name = ln[6:].rstrip("\t") if ln.startswith("+++ b/") else ""
        elif m := re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", ln):
            if name and os.path.basename(name) != "package-lock.json":
                got.setdefault(name, set()).update(range(int(m[1]), int(m[1]) + int(m[2] or 1)))
    return got


def _split_part(changelog: str, v: str) -> tuple:
    """(the changelog without v's part, v's part)"""
    m = re.search(rf"(?ms)^## \[{re.escape(v)}\].*?(?=^## \[|\Z)", changelog)
    return (changelog[:m.start()] + changelog[m.end():], m[0]) if m else (changelog, "")


CLASH = re.compile(r"(?ms)^<<<<<<< [^\n]*\n(.*?)^=======\r?\n(.*?)^>>>>>>> [^\n]*\n")


def renumber(new: str = "") -> int:
    """After another branch took this one's version: see the top."""
    def git(*a: str, ok: bool = True) -> str:
        return out("git", *a, cwd=ROOT, ok=ok)
    if new and not re.fullmatch(r"\d+\.\d+\.\d+", new):
        raise SystemExit("A version is three numbers, like 6.66.0.")
    if git("branch", "--show-current") in ("", "main"):
        raise SystemExit("Nothing done. Not on a branch of its own.")
    if git("status", "--porcelain"):
        raise SystemExit("Nothing done. Commit first: some files aren't.")
    git("fetch", "-q", "origin")
    old, now, base = version(), main_version(), git("merge-base", "HEAD", "origin/main")
    if old == _version_in(git("show", f"{base}:src/version.py")):
        raise SystemExit("Nothing done. This branch has no version of its own yet: python scripts/dev.py bump X.Y.Z")
    taken = versions_taken()
    new = new or next_free(now, old, taken)
    if key(new) <= key(now) or new in taken:
        raise SystemExit(f"Nothing done. {new} is taken: {taken.get(new) or f'main is at {now}'}. Free: {next_free(now, new, taken)}")

    # only on the lines this branch wrote: on main's, the old number is the other branch's
    was = re.compile(rb"(?<![\d.])" + re.escape(old).encode() + rb"(?!\d|\.\d)")
    for name, rows in _added(base).items():
        path = os.path.join(ROOT, name)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                lines = f.read().split(b"\n")
            got = [was.sub(new.encode(), ln) if i in rows else ln for i, ln in enumerate(lines, 1)]
            if got != lines:
                with open(path, "wb") as f:
                    f.write(b"\n".join(got))
                print(f"{name}: {sum(x != y for x, y in zip(got, lines))} lines")
    commit(f"Renumber {old} to {new}")

    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8", newline="") as f:
        rest, part = _split_part(f.read(), new)
    p = subprocess.run(["git", "-c", "merge.conflictStyle=merge", "merge", "--no-commit", "--no-ff", "origin/main"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=as_owner())
    clash = set(git("diff", "--name-only", "--diff-filter=U").splitlines())
    if p.returncode and not clash:
        raise SystemExit(f"Renumbered, but main didn't merge: {(p.stderr or p.stdout).strip()[-600:]}")

    # the changelog: main's, with what this branch changed in older parts, and this branch's own part on top
    with tempfile.TemporaryDirectory(prefix="cr_renumber_") as tmp:
        names = []
        for n, text in (("ours", rest), ("base", _raw(f"{base}:CHANGELOG.md")), ("main", _raw("origin/main:CHANGELOG.md"))):
            names.append(os.path.join(tmp, n))
            with open(names[-1], "w", encoding="utf-8", newline="") as f:
                f.write(text if "\r\n" in rest else text.replace("\r\n", "\n"))
        m = subprocess.run(["git", "merge-file", "-p", *names], cwd=ROOT, capture_output=True)
    if part and m.returncode == 0:
        text = m.stdout.decode("utf-8")
        _edit("CHANGELOG.md", lambda _: re.sub(r"(?m)^## \[\d", lambda h: part + h[0], text, count=1))
        git("add", "CHANGELOG.md")
        clash.discard("CHANGELOG.md")
    for name in ("src/version.py", "README.md"):        # a clash that's only about the number
        if name in clash:
            _edit(name, lambda s: CLASH.sub(lambda c: c[1] if c[1] == c[2].replace(now, new) else c[0], s))
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                if "<<<<<<< " not in f.read():
                    git("add", name)
                    clash.discard(name)
    if clash - {"docs/api-routes.md"}:
        print(f"{old} -> {new}, and main is being merged. Left for you: {', '.join(sorted(clash))}.\nThen: git add them, python scripts/dev.py bump {new} "
              "(the routes list), git commit --no-edit -a")
        return 1
    routes()
    git("add", "docs/api-routes.md")
    commit(f"Merge main into {git('branch', '--show-current')}")
    print(f"{old} -> {new}, with main merged. Both changelog parts are there. Next: python scripts/dev.py check")
    return 0


def _raw(what: str) -> str:
    """A file as git has it, with its own line ends."""
    return subprocess.run(["git", "show", what], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")


def routes() -> None:
    text = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "api_routes.py")], cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"),
                          capture_output=True, text=True, encoding="utf-8", check=True).stdout
    _edit("docs/api-routes.md", lambda s: text.replace("\n", "\r\n") if "\r\n" in s else text)


def personal(commits: str) -> list:
    """The commits (git log's "%h %ae %ce", one a line) whose author's or committer's email isn't a noreply one."""
    ok = re.compile(r"(.+@users\.noreply\.github\.com|noreply@(github|anthropic)\.com)", re.I)
    return [c.split()[0] for c in commits.splitlines() if not all(ok.fullmatch(e) for e in c.split()[1:])]


def unreleased_app(changelog: str) -> list:
    """The parts of CHANGELOG.md's [Unreleased] that are about the app (Added, Changed, Fixed...; not Development): what a
    pull request merged with release --rides put there, for the next version to take into its own part (1/1/2027)."""
    m = re.search(r"(?ms)^## \[Unreleased\][^\n]*\n(.*?)(?=^## \[|\Z)", changelog)
    return [p for p in re.findall(r"(?m)^### (.+?)\s*$", m[1] if m else "") if p.strip().lower() != "development"]


def check() -> int:
    v, bad = version(), []
    for c in personal(out("git", "log", "origin/main..HEAD", "--format=%h %ae %ce")):
        bad.append(f"commit {c} has a personal email: git config user.email to your ...@users.noreply.github.com one, then "
                   "git rebase origin/main --exec \"git commit --amend --no-edit --reset-author\"")
    for name, want in (("README.md", f"badge/version-{v}-"), ("CHANGELOG.md", f"## [{v}]")):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            text = f.read()
            if want not in text:
                bad.append(f"{name} doesn't have {v}")
    with contextlib.suppress(SystemExit, OSError, subprocess.SubprocessError):
        if (left := unreleased_app(text)) and key(v) > key(main_version()):
            bad.append(f"CHANGELOG.md's [Unreleased] has {', '.join(left)} from a pull request that rode with this release: "
                       f"move them into [{v}]")
    with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as f:
        ci_ = f.read()
    bad += [f"{os.path.basename(t)} isn't run in build.yml" for t in glob.glob(os.path.join(ROOT, "tests", "test_*.py"))
            if os.path.basename(t) not in ci_]
    lint, note = run_lint()
    if lint:
        bad.append("lint: " + lint)
    print("\n".join("[FAILED] " + b for b in bad) or f"[ok] versions, test list{' and lint' if not note else ''} ({v})")
    if note:
        print(f"[skipped] lint: {note}")
    return test(["test_api_contract", "test_engine_split"]) or (1 if bad else 0)


def ruff_version() -> str:
    """The ruff CI lints with (build.yml's pip install ruff==X), so a lint here matches it; '' if it isn't found."""
    try:
        with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as f:
            m = re.search(r"\bruff==([\w.]+)", f.read())
        return m[1] if m else ""
    except OSError:
        return ""


def run_lint(run=subprocess.run) -> tuple:
    """(what lint found, '') or ('', why lint was skipped). 6.66.0: with no ruff (a Claude Code session in the cloud), the
    version CI uses is installed once; if that fails, lint is skipped with the reason, as CI still lints every pull
    request, instead of failing check."""
    cmd = [sys.executable, "-m", "ruff", "check", "src", "tests", "scripts"]
    lint = run(cmd, cwd=ROOT, capture_output=True, text=True)
    said = (lint.stdout + lint.stderr).strip()
    if lint.returncode and "No module named ruff" in said:
        want = ruff_version()
        got = run([sys.executable, "-m", "pip", "install", "--quiet", f"ruff=={want}" if want else "ruff"],
                  cwd=ROOT, capture_output=True, text=True)
        if got.returncode:
            why = (got.stdout + got.stderr).strip().splitlines()
            return "", f"ruff isn't installed and couldn't be ({(why[-1] if why else 'pip failed')[:200]}); CI lints the pull request"
        lint = run(cmd, cwd=ROOT, capture_output=True, text=True)
        said = (lint.stdout + lint.stderr).strip()
    return (said[-1500:] if lint.returncode else ""), ""


# ---------------------------------------------------------------- which changes need the full build

# 6.66.0: a pull request (or a merge) that changes only these runs the quick checks (lint and unit tests) and skips the
# render tests and the Windows build. Anything else, the app, the tests, the installer, the workflows, the scripts the
# build or a test uses, still gets all of it.
DEV_ONLY = (r"[^/]*\.md", r"docs/.*\.md", r"docs/images/.*", r"anti-slop/.*", r"\.claude/.*", r"scripts/(dev|facecam_check)\.py",
            r"tests/test_dev_tool\.py")


def app_change(files: list) -> bool:
    """Whether these changed files need the full build and every test: True unless each one is in DEV_ONLY (none: True)."""
    files = [f.strip() for f in files if f.strip()]
    return not files or not all(any(re.fullmatch(p, f) for p in DEV_ONLY) for f in files)


# ---------------------------------------------------------------- GitHub

def bucket(run: dict) -> str:
    """gh pr checks' bucket (pass, fail, pending, skipping, cancel) for a check run as the REST API gives it."""
    if run.get("status") != "completed":
        return "pending"
    return {"success": "pass", "neutral": "pass", "skipped": "skipping", "cancelled": "cancel"}.get(run.get("conclusion"), "fail")


def _json(text: str, empty):
    try:
        return json.loads(text) if text else empty
    except ValueError:
        return empty


def checks(pr: str) -> list:
    got = _json(gh("pr", "checks", pr, "-R", REPO, "--json", "name,bucket,link", ok=False), [])
    if got:
        return got
    # 6.66.0: where gh can't use GitHub's GraphQL (a Claude Code session in the cloud), gh pr checks answers nothing,
    # and ci said "It has no checks" while they ran: the pull request's head commit's check runs, from the REST API
    sha = (_json(gh("api", f"repos/{REPO}/pulls/{pr}", ok=False), {}).get("head") or {}).get("sha")
    if not sha:
        return []
    runs = _json(gh("api", f"repos/{REPO}/commits/{sha}/check-runs?per_page=100", ok=False), {}).get("check_runs") or []
    return [{"name": r.get("name", ""), "bucket": bucket(r), "link": r.get("html_url") or ""} for r in runs]


CI_WAIT = 40         # minutes ci waits at most: the checks took about 24, about 17 since 1/1/2027
CI_EVERY = 30        # seconds between looks


def progress(got: list, minutes: float) -> str:
    """One line on how the checks stand: how many are done, and which are still running."""
    left = [c["name"] for c in got if c["bucket"] == "pending"]
    done = len(got) - len(left)
    return (f"{done} of {len(got)} checks done after {minutes:.0f} min" + (f"; still running: {', '.join(left)}" if left else "")
            if got else f"No checks yet after {minutes:.0f} min")


def failed_lines(log: str, most: int = 40) -> list:
    """What a failed job's log says of the test that failed, each line with its time: the last lines of each file that
    failed twice (scripts/ci_tests.py), without its passes; in a job without those, the failures and what led to the end."""
    rows = []                                                       # (time, line)
    for ln in re.sub(r"\x1b\[[0-9;]*m", "", log).splitlines():
        m = re.match(r"\ufeff?\S+T(\d\d:\d\d:\d\d)\S*Z ?(.*)", ln)
        rows.append((m[1], m[2]) if m else ("", ln))
    said = [(t, ln) for t, ln in rows if ln.strip() and not ln.startswith(("[ok]", "##[endgroup]"))]
    show = []
    for f in [m[1] for _, ln in rows if (m := re.match(r"\[FAILED twice\] (\S+)", ln))]:
        starts = [i for i, (_, ln) in enumerate(said) if ln in (f"##[group]{f}", f"##[group]{f} (again)")]
        if starts:
            end = next(i for i, (_, ln) in enumerate(said) if ln.startswith(f"[FAILED twice] {f}"))
            show += [said[starts[-1]], *said[starts[-1] + 1:end + 1][-most:]]
    if not show:
        stop = next((i for i, (_, ln) in enumerate(said) if ln.startswith("##[error]")), len(said) - 1)
        show = [r for i, r in enumerate(said[:stop + 1]) if i > stop - 15 or WHY.search(r[1].strip())][-most:]
    return [f"{t} {ln.strip()[:300]}".strip() for t, ln in show]


def ci(pr: str, wait: float = CI_WAIT, sleep=time.sleep, clock=time.monotonic) -> int:
    """Waits for a pull request's checks, saying how they stand each minute, and shows why one failed. 6.66.0: it stops
    after wait minutes (--wait) with exit code 2 and how they stand, instead of being killed by a command time limit.
    One that failed is said at once, without waiting for the others."""
    t0, said = clock(), -1.0
    got, none = checks(pr), 0
    while (any(c["bucket"] == "pending" for c in got) and not any(c["bucket"] == "fail" for c in got)) or (not got and none < 10):      # just pushed: they take a moment to show
        minutes = (clock() - t0) / 60
        if minutes >= wait:
            print(f"Still waiting after {wait:g} min: {progress(got, minutes)}. Run it again: python scripts/dev.py ci {pr}", flush=True)
            return 2
        if minutes - said >= 1 or said < 0:
            print(progress(got, minutes), flush=True)
            said = minutes
        none += not got
        sleep(CI_EVERY)
        got = checks(pr)
    bad = [c for c in got if c["bucket"] in ("fail", "cancel")]
    print("\n".join(f"[{c['bucket']}] {c['name']}" for c in got) or "It has no checks.", flush=True)
    for c in bad:
        job = c["link"].rsplit("/job/", 1)[-1]
        log = gh("api", "--allow-escape-sequences", f"repos/{REPO}/actions/jobs/{job}/logs", ok=False)
        print(f"\n{c['name']}: {c['link']} (times are UTC)\n" + "\n".join("    " + ln for ln in failed_lines(log)))
    return 0 if got and not bad else 1


def _minutes(a: str, b: str) -> float:
    t = [datetime.datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (a, b)]
    return (t[1] - t[0]).total_seconds() / 60


def timings(days: int = 7, most: int = 30) -> int:
    """1/1/2027: how long a round of checks takes now, from the newest passing pull request runs: the round, each job and
    the slowest steps, as medians in minutes. The longest job is what every pull request waits on. Only reads."""
    since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    runs = _json(gh("api", f"repos/{REPO}/actions/workflows/build.yml/runs?event=pull_request&status=success&per_page=100"
                           f"&created=>={since}", ok=False), {}).get("workflow_runs") or []
    rounds, jobs, steps = [], {}, {}
    for r in runs[:most]:
        got = _json(gh("api", f"repos/{REPO}/actions/runs/{r['id']}/attempts/{r.get('run_attempt', 1)}/jobs?per_page=100", ok=False),
                    {}).get("jobs") or []
        done = [j for j in got if j.get("conclusion") == "success" and j.get("started_at") and j.get("completed_at")]
        if not done or all(j["name"] == "gate" for j in done):
            continue
        rounds.append(_minutes(r["run_started_at"], max(j["completed_at"] for j in done)))
        for j in done:
            jobs.setdefault(j["name"], []).append(_minutes(j["started_at"], j["completed_at"]))
            for st in j.get("steps") or []:
                if st.get("conclusion") == "success" and st.get("started_at") and st.get("completed_at"):
                    steps.setdefault(f"{j['name']}: {st['name']}", []).append(_minutes(st["started_at"], st["completed_at"]))
    if not rounds:
        print(f"No passing pull request runs in the last {days} days.")
        return 1
    med = statistics.median
    print(f"A round of checks: {med(rounds):.1f} min (median of the newest {len(rounds)} passing pull request runs, {days} days)")
    for name, v in sorted(jobs.items(), key=lambda kv: -med(kv[1])):
        print(f"  {med(v):5.1f}  {name}")
    print("Slowest steps:")
    for name, v in sorted(steps.items(), key=lambda kv: -med(kv[1]))[:8]:
        print(f"  {med(v):5.1f}  {name}")
    return 0


def not_ready(pr: dict, got: list, main_busy: bool) -> str:
    """Why this pull request can't be merged now, or ''."""
    if pr["state"] != "OPEN":
        return f"It's {pr['state'].lower()}."
    if pr["baseRefName"] != "main":
        return f"It goes into {pr['baseRefName']}, not main."
    if not got or any(c["bucket"] not in ("pass", "skipping") for c in got):
        return "Its checks haven't all passed."
    if pr["mergeable"] != "MERGEABLE" or pr["mergeStateStatus"] != "CLEAN":
        return f"GitHub says it can't be merged cleanly ({pr['mergeStateStatus'].lower()})."
    return "The release before it is still being built." if main_busy else ""


def releases(files: list, rides: bool = False) -> bool:
    """Whether a pull request with these files makes a release: it has a version of its own. Raises for one that changes
    the app without, unless it rides with the next release (1/1/2027, release --rides: two fixes sent out as one
    release; the other pull request has the version, and its release has both)."""
    if "src/version.py" in files:
        if rides:
            raise SystemExit("Not merged. It has a version of its own, so it makes a release: leave out --rides.")
        return True
    app = [f for f in files if f.startswith(("src/", "web/", "installer/")) or f == "requirements.txt"]
    if app and not rides:
        raise SystemExit(f"Not merged. It changes the app ({app[0]}) without a new version: python scripts/dev.py bump X.Y.Z, "
                         "or --rides to send it out with the next release")
    return False


def _main_runs() -> list:
    return json.loads(gh("run", "list", "-R", REPO, "--branch", "main", "--event", "push", "--limit", "10", "--json", "databaseId,status,conclusion,headSha"))


# 6.66.0: where gh can't use GitHub's GraphQL (a Claude Code session in the cloud), gh pr view, pr ready, pr merge and
# release view fail. Each is tried first, as on the owner's PC, then done with the REST API.

def pr_view(pr: str) -> dict:
    """The pull request as gh pr view --json gives the fields release reads."""
    d = _json(gh("pr", "view", pr, "-R", REPO, "--json", "number,title,state,isDraft,baseRefName,mergeable,mergeStateStatus,headRefOid,files",
                 ok=False), {})
    if d:
        return d
    r = _json(gh("api", f"repos/{REPO}/pulls/{pr}"), {})
    files, page = [], 1
    while True:
        got = _json(gh("api", f"repos/{REPO}/pulls/{pr}/files?per_page=100&page={page}"), [])
        files += [{"path": f["filename"]} for f in got]
        if len(got) < 100:
            break
        page += 1
    return pr_fields(r, files)


def pr_fields(r: dict, files: list) -> dict:
    """The REST API's pull request in gh pr view's words."""
    m = r.get("mergeable")
    return {"number": r.get("number"), "title": r.get("title", ""),
            "state": "MERGED" if r.get("merged") else str(r.get("state", "")).upper(), "isDraft": bool(r.get("draft")),
            "baseRefName": (r.get("base") or {}).get("ref", ""), "headRefOid": (r.get("head") or {}).get("sha", ""),
            "mergeable": "MERGEABLE" if m is True else "CONFLICTING" if m is False else "UNKNOWN",
            "mergeStateStatus": str(r.get("mergeable_state") or "unknown").upper(), "files": files}


def release_view(tag: str) -> dict:
    """{'isDraft', 'assets': [{'name', 'size'}]} of a release, or {} when there's none."""
    d = _json(gh("release", "view", tag, "-R", REPO, "--json", "tagName,isDraft,assets", ok=False), {})
    if d:
        return d
    r = _json(gh("api", f"repos/{REPO}/releases/tags/{tag}", ok=False), {})
    if not r.get("tag_name"):
        return {}
    return {"tagName": r["tag_name"], "isDraft": bool(r.get("draft")),
            "assets": [{"name": a.get("name", ""), "size": a.get("size", 0)} for a in r.get("assets") or []]}


def merge(d: dict) -> str:
    """Marks it ready and squash-merges its head as it was checked. The merge commit's sha."""
    pr, title = str(d["number"]), f"{d['title']} (#{d['number']})"
    if d["isDraft"]:
        p = subprocess.run([shutil.which("gh") or "gh", "pr", "ready", pr, "-R", REPO], capture_output=True, text=True)
        if p.returncode:
            gh("api", "-X", "POST", f"repos/{REPO}/pulls/{pr}/ccr/ready_for_review")
    p = subprocess.run([shutil.which("gh") or "gh", "pr", "merge", pr, "-R", REPO, "--squash", "--match-head-commit", d["headRefOid"],
                        "--subject", title], capture_output=True, text=True)
    if p.returncode == 0:
        return json.loads(gh("pr", "view", pr, "-R", REPO, "--json", "mergeCommit"))["mergeCommit"]["oid"]
    r = _json(gh("api", "-X", "PUT", f"repos/{REPO}/pulls/{pr}/merge", "-f", "merge_method=squash", "-f", f"sha={d['headRefOid']}",
                 "-f", f"commit_title={title}"), {})
    if not r.get("merged"):
        raise SystemExit(f"Not merged: {r.get('message') or 'GitHub refused it'}")
    return r["sha"]


def too_low(v: str, now: str) -> str:
    """Why a pull request with version v can't be released onto main at version now, or ''."""
    if key(v) > key(now):
        return ""
    return f"It's {v} and main is {'already' if v == now else 'further, at'} {now}: python scripts/dev.py renumber, in its checkout."


def build_screens(path: str) -> None:
    """The screens of a checkout that has none yet, for its browser tests."""
    print("Building the screens, which its browser tests open.", flush=True)
    link_packages(path)
    with alone("the screens' build"):
        p = subprocess.run("npm run build", cwd=os.path.join(path, "web"), shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise SystemExit(f"Not merged. With the newest main in it, the screens don't build:\n{(p.stdout + p.stderr)[-4000:]}")


def try_merge(pr: str, head: str, newest: str) -> None:
    """Tests head merged into the newest main, in a checkout of its own. Not when main is in it already: its checks ran on that."""
    out("git", "fetch", "-q", "origin", f"pull/{pr}/head")
    base = out("git", "merge-base", newest, head)
    if base == newest:
        print("It has the newest main in it, so its checks were on exactly this.", flush=True)
        return
    print(f"Testing it merged with the newest main ({newest[:7]}).", flush=True)
    path = tempfile.mkdtemp(prefix="cr_merge_")
    out("git", "worktree", "add", "--detach", path, newest)
    try:
        p = subprocess.run(["git", "merge", "--no-edit", head], cwd=path, env=as_owner(), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise SystemExit(f"Not merged. It doesn't merge with the newest main: {(p.stdout or p.stderr).strip()[-600:]}")
        changed = [f for to in (newest, head) for f in out("git", "diff", "--name-only", base, to).splitlines()]
        tests = [os.path.basename(f) for f in pick(sorted(glob.glob(os.path.join(path, "tests", "test_*.py"))), [], changed)]
        todo = [["check"]]
        if any(f.startswith("web/") for f in changed):
            link_packages(path)
            todo.append(["web"])
        elif any("playwright" in Path(path, "tests", t).read_text(encoding="utf-8") for t in tests):
            build_screens(path)         # web builds them too, when it runs
        todo += [["test", "--exact", "--skip-missing", *tests]] if tests else []
        for cmd in todo:
            if subprocess.run([sys.executable, os.path.join(path, "scripts", "dev.py"), *cmd], cwd=path).returncode:
                raise SystemExit(f"Not merged. With the newest main in it, {cmd[0]} fails: merge main into its branch and fix it there.")
    finally:
        drop(path)


def newest_main() -> str:
    out("git", "fetch", "-q", "origin")
    return out("git", "rev-parse", "origin/main")


MAIN_WAIT = 30          # minutes release waits for the release before it to be built (about 8) before it gives up


def release(pr: str, sleep=time.sleep, rides: bool = False) -> int:
    def view() -> tuple:
        """(it, whether it makes a release, its version, main's commit); stops when it can't be released whatever its checks say"""
        d, newest = pr_view(pr), newest_main()
        if d["state"] != "OPEN" or d["baseRefName"] != "main":
            raise SystemExit(f"Not merged. {not_ready(d, [], False)}")
        makes, v = releases([f["path"] for f in d["files"]], rides), version_at(d["headRefOid"])
        if makes and (not v or too_low(v, main_version())):
            raise SystemExit(f"Not merged. {too_low(v, main_version()) if v else 'Its version could not be read.'}")
        return d, makes, v, newest
    view()
    if ci(pr):
        raise SystemExit("Not merged. Its checks haven't all passed.")
    with turn(f"release {pr}", sleep):          # until it's out: the next one would wait for its build anyway
        return _release(pr, view, sleep, rides)


def _release(pr: str, view, sleep, rides: bool) -> int:
    """release, once the checks passed and it's its turn."""
    # 1/1/2027: the release before this one still being built (about 8 minutes) is waited for, instead of stopping and
    # leaving the session to run release again
    for n in range(MAIN_WAIT * 2):
        if not any(r["status"] != "completed" for r in _main_runs()):
            break
        if not n:
            print("Waiting for the release before it to finish building.", flush=True)
        sleep(30)
    d, makes, v, newest = view()
    no = not_ready(d, checks(pr), any(r["status"] != "completed" for r in _main_runs()))
    if no:
        raise SystemExit(f"Not merged. {no}")
    if makes and release_view(f"v{v}"):
        raise SystemExit(f"Not merged. {v} is released already: this one needs a version of its own.")
    try_merge(pr, d["headRefOid"], newest)
    if newest_main() != newest:
        raise SystemExit(f"Not merged. main moved while this was tested. Run it again: python scripts/dev.py release {pr}")
    sha = merge(d)                  # only the commit that was checked: GitHub refuses it if the branch got another one
    if not makes:
        print(f"Merged as {sha[:7]}. " + ("It goes out with the next release: the next pull request merged with a version of its own."
                                          if rides else "It has no version of its own, so nothing is released."))
        return 0
    print(f"Merged as {sha[:7]}. Waiting for the release of {v}.", flush=True)
    for _ in range(180):                    # an hour and a half
        time.sleep(30)
        run = next((r for r in _main_runs() if r["headSha"] == sha), None)
        if run and run["status"] == "completed":
            break
    else:
        raise SystemExit("Merged, but its release build hasn't finished.")
    if run["conclusion"] != "success":
        raise SystemExit(f"Merged, but its release build ended as {run['conclusion']}: gh run view {run['databaseId']} -R {REPO}")
    r = release_view(f"v{v}") or {"isDraft": True, "assets": []}
    names = {a["name"] for a in r["assets"] if a["size"]}
    missing = {"ClipRadar-Setup.exe", "ClipRadar-portable.zip", f"ClipRadar-{v}-source.zip"} - names
    if r["isDraft"] or missing:
        raise SystemExit(f"Merged, but the release isn't whole: {'a draft' if r['isDraft'] else 'missing ' + ', '.join(sorted(missing))}.")
    print(f"{v} is out, with its installer, portable version and source.")
    return 0


# ---------------------------------------------------------------- a pull request, and the checkouts left behind

OWNER = REPO.split("/")[0]
EMAIL = f"187792572+{OWNER}@users.noreply.github.com"       # GitHub's private one: this PC's git is set to a personal one


def as_owner() -> dict:
    """The environment that makes git commit with the private email, whatever it's set to."""
    return dict(os.environ, **{f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER") for k, v in (("NAME", OWNER), ("EMAIL", EMAIL))})


def commit(title: str, trailers: tuple = ()) -> None:
    p = subprocess.run(["git", "commit", "-q", "-a", "-m", title, *(x for t in trailers for x in ("--trailer", t))], cwd=ROOT,
                       env=as_owner(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise SystemExit(f"Not committed: {(p.stderr or p.stdout).strip()[-600:]}")


def busy(pr: str) -> str:
    """Why pushing to this pull request now would waste a round of checks, or ''. 1/1/2027: a push cancels the checks still
    running and starts them all over; one pull request in four was pushed to again mid-round, 11 minutes in on average,
    before any check had failed. After a failure, or once they've all finished, a push costs nothing."""
    got = checks(pr)
    left = [c for c in got if c["bucket"] == "pending"]
    if not left or any(c["bucket"] == "fail" for c in got):
        return ""
    return (f"Nothing pushed. #{pr}'s checks are still running ({len(got) - len(left)} of {len(got)} done) and none has failed: "
            f"a push now cancels them and starts every one again. Wait for them (python scripts/dev.py ci {pr}), or push anyway "
            "with --restart.")


def open_pr(title: str, body: str = "", trailers: tuple = (), restart: bool = False, precheck=None) -> int:
    """Commits, pushes and opens a draft pull request (or pushes to the open one). 1/1/2027: precheck (check, from the
    command line) runs first, so what CI's quick checks would fail on (versions, the test list, lint) is found before
    a round of checks starts, not 24 minutes into it."""
    def git(*a: str, ok: bool = True) -> str:
        return out("git", *a, cwd=ROOT, ok=ok)
    branch = git("branch", "--show-current")
    if branch in ("", "main"):
        raise SystemExit("Not on a branch of its own: python scripts/dev.py tree NAME BRANCH")
    new = git("ls-files", "-o", "--exclude-standard")
    if new:
        raise SystemExit(f"Nothing done. git add these new files, or delete them:\n{new}")
    if body and not os.path.isfile(body):
        raise SystemExit(f"Nothing done. There's no {body}")
    there = json.loads(gh("api", f"repos/{REPO}/pulls?state=open&head={OWNER}:{branch}") or "[]")
    if not there and not body:
        raise SystemExit("Nothing done. A new pull request needs --body FILE, its description.")
    git("fetch", "-q", "origin")
    ok = ("noreply@github.com", "noreply@anthropic.com")
    bad = [c.split()[0] for c in git("log", "origin/main..HEAD", "--format=%h %ae %ce").splitlines()
           if not all(e in ok or e.endswith("@users.noreply.github.com") for e in c.split()[1:])]
    if bad:
        raise SystemExit(f"Nothing done. These commits have a personal email: {', '.join(bad)}. Give them the private one:\n"
                         f'git -c user.name={OWNER} -c user.email={EMAIL} rebase origin/main --exec "git commit --amend --no-edit --reset-author"')
    if there and not restart and (why_not := busy(str(there[0].get("number") or there[0]["html_url"].rsplit("/", 1)[-1]))):
        raise SystemExit(why_not)
    if precheck and precheck():
        raise SystemExit("Nothing pushed: check found what's above, which CI would fail on too. Fix it, or push anyway with --no-check.")
    if git("status", "--porcelain"):
        commit(title, trailers)
        print(git("show", "--stat", "--format=%h %s", "HEAD"))
    elif not git("log", "origin/main..HEAD", "--format=%h"):
        raise SystemExit("There's nothing to open a pull request with.")
    git("push", "-q", "-u", "origin", "HEAD")
    if there:
        print(f"Pushed to {there[0]['html_url']}")
        return 0
    made = json.loads(gh("api", "-X", "POST", f"repos/{REPO}/pulls", "-f", f"title={title}", "-f", f"head={branch}", "-f", "base=main",
                         "-F", "draft=true", "-F", f"body=@{os.path.abspath(body)}"))
    print(made["html_url"])
    return 0


QUIET_H = 24            # hours nothing in a checkout has changed for before clean takes it
# ignored files that are made again; any other (a project, results, a log) keeps its checkout
MADE_AGAIN = re.compile(r"(.*/)?(__pycache__|\.ruff_cache)/|src/web/|web/(node_modules|dist)/?|.*\.tsbuildinfo|src/models/[^/]+\.onnx"
                        r"|src/temp/songs/song_\w+\.flac")


def worktrees(porcelain: str) -> list:
    """git worktree list --porcelain as [{'worktree', 'HEAD', 'branch', 'locked', ...}]; the main checkout is the first."""
    return [dict((ln.split(" ", 1) + [""])[:2] for ln in part.splitlines()) for part in porcelain.strip().split("\n\n") if part]


def last_used(path: str, claude: str = "") -> float:
    """When something in this checkout, git's notes on it or a Claude Code session started in it last changed."""
    log = out("git", "rev-parse", "--path-format=absolute", "--git-path", "logs/HEAD", cwd=path)
    talks = os.path.join(claude or os.path.expanduser("~/.claude/projects"), re.sub(r"[^A-Za-z0-9]", "-", os.path.normpath(path)))
    seen = [log, *glob.glob(os.path.join(glob.escape(talks), "*.jsonl"))]
    for d, dirs, names in os.walk(path):
        dirs[:] = [x for x in dirs if x not in ("node_modules", ".git")]
        seen += [d, *(os.path.join(d, n) for n in names)]
    return max((os.lstat(f).st_mtime for f in seen if os.path.lexists(f)), default=time.time())


def stays(t: dict, main: str, merged: set, now: float, claude: str = "") -> str:
    """Why clean leaves this checkout alone; '' when it's finished."""
    path = t["worktree"]

    def git(*a: str) -> str:
        return out("git", "--no-optional-locks", *a, cwd=path)
    if os.path.realpath(path) in (os.path.realpath(main), os.path.realpath(ROOT)):
        return "the main checkout, or this one"
    if "locked" in t:
        return "locked"
    if os.path.realpath(path).startswith(os.path.join(os.path.realpath(main), ".claude") + os.sep):
        return "the Claude app's own, which it cleans up itself"
    if not os.path.isdir(path):
        return "its folder is gone already: git worktree prune"
    # main squash-merges, so a finished branch is a commit of a merged pull request; one that's in main has only been started
    if t["HEAD"] not in merged:
        return "neither its last commit nor its files are in a merged pull request"
    left = git("-c", "core.quotePath=false", "status", "--porcelain", "--ignored").splitlines()
    left = [ln.split(None, 1) for ln in left]           # [how it differs, which file or folder]
    if ["!!", "src/temp/"] in left:         # git names only the folder; song files in it are made again, chat isn't
        left.remove(["!!", "src/temp/"])
        left += [["!!", f.relative_to(path).as_posix()] for f in sorted(Path(path, "src", "temp").rglob("*")) if not f.is_dir()]
    work = [f.strip('"') for how, f in left if how != "!!" or not MADE_AGAIN.fullmatch(f.strip('"'))]
    if work:
        return f"files that are only there: {', '.join(work[:3])}" + (f" and {len(work) - 3} more" if len(work) > 3 else "")
    hours = (now - last_used(path, claude)) / 3600
    return f"used {max(hours, 0):.0f} h ago" if hours < QUIET_H else ""


def unlink_packages(path: str) -> None:
    """tree's link to the main checkout's packages: only the link goes, before anything deletes the folder through it."""
    mods = os.path.join(path, "web", "node_modules")
    if os.path.isjunction(mods):
        os.rmdir(mods)


def drop(path: str) -> None:
    """Removes a checkout this tool made for itself."""
    unlink_packages(path)
    p = subprocess.run(["git", "worktree", "remove", "--force", path], cwd=main_checkout(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        print(f"Left behind: {path} ({p.stderr.strip()[-200:]})")


def remove(path: str, main: str) -> str:
    """Removes a finished checkout. Why it couldn't, or ''."""
    aside = path + ".removing"
    try:                                    # Windows refuses while a program has a file or its folder open in there
        os.rename(path, aside)
        os.rename(aside, path)
    except OSError as e:
        return f"a program is using it ({e.strerror})"
    unlink_packages(path)
    p = subprocess.run(["git", "worktree", "remove", path], cwd=main, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stderr.strip()[-300:] if p.returncode else ""


def with_older(heads: set) -> set:
    """Merged pull requests' last commits, and the earlier ones in them that this repository has: a checkout can be left at
    one when the rest was pushed from elsewhere. Not main's own, which every pull request has too. And the branches whose
    files are exactly those of one of them: the commit was amended or rebased after."""
    p = subprocess.run(["git", "rev-list", "--ignore-missing", "--stdin", "--no-commit-header", "--format=%H %T"], input="\n".join([*heads, "^origin/main"]) + "\n", cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise SystemExit(f"git rev-list failed: {p.stderr.strip()[-600:]}")
    trees = dict(ln.split() for ln in p.stdout.splitlines())
    own = [ln.split() for ln in out("git", "for-each-ref", "--no-merged=origin/main", "--format=%(objectname) %(tree)", "refs/heads", cwd=ROOT).splitlines()]
    return heads | set(trees) | {sha for sha, files in own if files in trees.values()}


def clean(yes: bool) -> int:
    trees = worktrees(out("git", "worktree", "list", "--porcelain", cwd=ROOT))
    main, now = trees[0]["worktree"], time.time()
    merged = with_older(set(gh("api", "--paginate", f"repos/{REPO}/pulls?state=closed&base=main&per_page=100",
                               "--jq", ".[] | select(.merged_at) | .head.sha").split()))
    done = failed = 0
    freed = set()           # the branches of the checkouts that go
    for t in trees[1:]:
        path = t["worktree"]
        try:
            no = stays(t, main, merged, now)
        except (SystemExit, OSError) as e:
            no = f"couldn't be looked at: {e}"
        if no:
            print(f"[stays] {path}: {no}")
            continue
        no = remove(path, main) if yes else ""
        print(f"[FAILED] {path}: {no}" if no else f"[{'removed' if yes else 'finished'}] {path}", flush=True)
        done, failed = done + (not no), failed + bool(no)
        if not no:
            freed.add(t.get("branch"))
    # then the branches: at a merged pull request's commit, and in no checkout (any more). GitHub keeps the merged pull request
    used = {t.get("branch") for t in trees} - freed
    for row in out("git", "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", cwd=ROOT).splitlines():
        sha, ref = row.split(" ", 1)
        if sha in merged and ref not in used and ref != "refs/heads/main":
            name = ref.removeprefix("refs/heads/")
            if yes:
                out("git", "branch", "-D", name, cwd=main)
            print(f"[{'removed' if yes else 'finished'}] branch {name} (was {sha[:7]})")
            done += 1
    print(f"{done} {'removed' if yes else 'finished'}." + ("" if yes or not done else " Remove them: python scripts/dev.py clean --yes"))
    return 1 if failed else 0


# ---------------------------------------------------------------- one piece of the app, without the app

def _app(folder: str) -> dict:
    """The app's modules on a throwaway folder: none of the owner's settings, videos or accounts, and no real upload."""
    os.environ.update(CLIPRADAR_DATA=os.path.join(folder, "data"), CLIPRADAR_WORK=os.path.join(folder, "work"), CLIPRADAR_NO_BROWSER="1")
    os.environ["PATH"] = test_env()["PATH"]
    for d in ("data", "work"):
        os.makedirs(os.path.join(folder, d))
    sys.path.insert(0, os.path.join(ROOT, "src"))
    import engine
    import paths
    import server
    import songerase
    import studio_auto
    import youtube_auto
    model = os.path.join(os.environ.get("LOCALAPPDATA") or "", paths.DATA_NAME, "models", songerase.MODEL_NAME)
    if songerase.model_path() is None and os.path.isfile(model):        # the installed app's song eraser, only read
        songerase.model_path = lambda: Path(model)
    uploads: list = []

    def sent(site: str, answer: dict):
        def up(path, title, *a, **k):
            uploads.append({"site": site, "path": path, "title": title})
            return dict(answer)
        return up
    studio_auto.available = lambda: True
    studio_auto.upload = sent("tiktok", {"posted": True, "pressed": True, "url": ""})
    youtube_auto.upload_youtube = sent("youtube", {"ready": True, "url": ""})

    def project(video: str, pid: str = "p1", title: str = "") -> str:
        video = os.path.abspath(video)
        wd = os.path.join(folder, "work", pid)
        os.makedirs(wd, exist_ok=True)
        info = engine.probe(video)
        title = title or os.path.splitext(os.path.basename(video))[0]
        engine._save_meta(wd, source=video, title=title, duration=info["duration"])
        server.projects[pid] = {"video": video, "workdir": wd, "title": title, "info": info, "clips": [], "chat": [], "duration": info["duration"]}
        return pid
    return {"S": server, "D": folder, "project": project, "uploads": uploads}


def lab(script: str, args: list) -> int:
    app = _app(tempfile.mkdtemp(prefix="cr_lab_"))
    sys.argv = [script, *args]
    code = 0
    try:
        runpy.run_path(script, init_globals=app, run_name="__main__")
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else int(bool(e.code))
    except Exception:       # noqa: BLE001  the script's own error, as Python would show it
        import traceback
        traceback.print_exc()
        code = 1
    print(f"Made-up uploads: {len(app['uploads'])}. Its folder: {app['D']}")
    return code


def export(video: str, erase: list, songs: bool) -> int:
    if not os.path.isfile(video):
        raise SystemExit(f"There's no {video}.")
    spans = []
    for e in erase:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)", e)
        if not m or float(m[1]) >= float(m[2]):
            raise SystemExit("--erase takes seconds from and to, like 10-40.")
        spans.append([float(m[1]), float(m[2]), "voice"])
    if songs and not spans:
        raise SystemExit("--check-songs listens to the erased parts: say which with --erase.")
    app = _app(tempfile.mkdtemp(prefix="cr_export_"))
    import vodexport
    S, pid = app["S"], app["project"](video)
    job = S.new_job("vodexport")
    r = vodexport.run_export(S, job, pid, vodexport.options_for(S.projects[pid], {"music": spans, "claim_check": songs}))
    print(json.dumps({k: r[k] for k in ("path", "took", "copied", "voice_music", "muted_music", "warning")}, indent=2, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- two versions side by side

@contextlib.contextmanager
def version_folder(what: str):
    """A version's checkout: a folder as it is, or a branch, tag or commit in a checkout that's removed again."""
    if os.path.isdir(what):
        yield os.path.abspath(what)
        return
    path = tempfile.mkdtemp(prefix="cr_version_")
    out("git", "worktree", "add", "--detach", path, what)
    try:
        yield path
    finally:
        drop(path)


# runs the script with one version's modules and writes its seconds. Stops when modules of another version came in
TIMED = """
import json, os, runpy, sys, time
src, to, sys.argv = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.path.insert(0, src)
t = time.perf_counter()
g = runpy.run_path(sys.argv[0], run_name="__main__")
t = time.perf_counter() - t
mods = {os.path.normcase(os.path.dirname(os.path.realpath(f))) for m in list(sys.modules.values()) if (f := getattr(m, "__file__", None))}
other = [d for d in mods if os.path.basename(d) == "src" and d != os.path.normcase(os.path.realpath(src))]
if other:
    sys.exit(f"It used another version's modules: {other[0]}. Leave sys.path to bench.")
with open(to, "w") as f:
    json.dump(float(g.get("seconds", t)), f)
sys.stdout.flush()
os._exit(0)
"""


def spread(secs: list) -> str:
    return f"{statistics.median(secs):.2f} s (from {min(secs):.2f} to {max(secs):.2f})"


def bench(before: str, after: str, script: str, args: list, pairs: int = 5) -> int:
    if not os.path.isfile(script):
        raise SystemExit(f"There's no {script}.")
    if pairs < 3:
        raise SystemExit("Fewer than 3 pairs say nothing about the spread.")
    with version_folder(before) as a, version_folder(after) as b, tempfile.TemporaryDirectory(prefix="cr_bench_") as tmp, alone(f"bench {os.path.basename(script)}"):
        def run(path: str) -> float:
            to, where = os.path.join(tmp, "seconds"), tempfile.mkdtemp(dir=tmp)
            env = dict(test_env(), CLIPRADAR_DATA=os.path.join(where, "data"), CLIPRADAR_WORK=os.path.join(where, "work"), CLIPRADAR_NO_BROWSER="1")
            for d in ("CLIPRADAR_DATA", "CLIPRADAR_WORK"):
                os.makedirs(env[d])
            p = subprocess.run([sys.executable, "-c", TIMED, os.path.join(path, "src"), to, os.path.abspath(script), *args], env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if p.returncode:
                raise SystemExit(f"{script} failed in {path}: {(p.stderr or p.stdout).strip()[-1000:]}")
            with open(to, encoding="utf-8") as f:
                return json.load(f)
        run(a), run(b)                          # not counted: the first reads everything from the disk
        got: dict = {a: [], b: []}
        for i in range(pairs):
            for path in (a, b) if i % 2 == 0 else (b, a):
                got[path].append(run(path))
            print(f"pair {i + 1} of {pairs}: before {got[a][-1]:.2f} s, after {got[b][-1]:.2f} s", flush=True)
    change = [y / x - 1 for x, y in zip(got[a], got[b])]
    print(f"before ({before}): {spread(got[a])}\nafter ({after}): {spread(got[b])}\n"
          f"in each pair, after takes {statistics.median(change):+.1%} (from {min(change):+.1%} to {max(change):+.1%})"
          + ("" if max(change) < 0 or min(change) > 0 else ": the pairs don't agree, so this isn't a difference yet"))
    return 0


def facecams(before: str, after: str, folder: str, streams: int, per: int) -> int:
    import facecam_check
    with version_folder(before) as a, version_folder(after) as b, alone("facecams"):
        bad = 0
        if streams:
            bad = facecam_check.compare(a, b, facecam_check.newest(folder, streams, per), facecam_check.learned_here(), test_env())
        rows = facecam_check.checked()
        if not rows:
            print(f"[NOT SCORED] the hand-checked clips aren't there: {facecam_check.CHECKED}")
            return 1
        print("The hand-checked clips:", flush=True)
        return facecam_check.compare(a, b, rows, os.path.join(facecam_check.CHECKED, "camlearn.json"), test_env()) or bad


# ---------------------------------------------------------------- the owner's ledger

NEED = {"reasons": 300, "streams": 30, "streamers": 8, "keeps": 1600}        # docs/plans/ledger-full-use.md, steps 4 and 5


def ledger_counts(c: sqlite3.Connection) -> dict:
    one = lambda q: c.execute(q).fetchone()      # noqa: E731
    kept, skipped = one("SELECT coalesce(sum(decision='kept'), 0), coalesce(sum(decision='skipped'), 0) FROM moments")
    missed = "FROM viewer_moments v JOIN streams s ON s.stream_id = v.stream_id WHERE v.found = 0"
    n, streams, streamers = one(f"SELECT count(*), count(DISTINCT v.stream_id), count(DISTINCT lower(s.streamer)) {missed} AND v.why <> ''")
    return {"kept": kept, "skipped": skipped, "missed": one(f"SELECT count(*) {missed}")[0],
            "reasons": n, "streams": streams, "streamers": streamers,
            # as eval_decisions.py takes them: with what was measured of the clip and when, a live clip and its VOD's once
            "keeps": one("SELECT count(*) FROM moments WHERE decision = 'kept' AND feat <> '' AND moment_id NOT IN "
                         "(SELECT max(a, b) FROM moment_links) AND 'm:' || moment_id IN "
                         "(SELECT subject FROM events WHERE kind IN ('kept', 'skipped'))")[0],
            "why": c.execute(f"SELECT v.why, count(*) {missed} AND v.why <> '' GROUP BY 1 ORDER BY 2 DESC, 1").fetchall()}


def ledger(path: str) -> int:
    path = path or os.path.join(os.environ.get("LOCALAPPDATA") or "", "ClipRadar", "ledger.db")
    if not os.path.isfile(path):
        raise SystemExit(f"There's no ledger at {path}.")

    def read(p: str) -> dict:
        c = sqlite3.connect(Path(p).absolute().as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            return ledger_counts(c)
        finally:
            c.close()
    try:
        d = read(path)
    except sqlite3.OperationalError:            # closed without its helper files, which reading only can't make: from a copy
        with tempfile.TemporaryDirectory(prefix="cr_ledger_") as tmp:
            for end in ("", "-wal"):
                if os.path.isfile(path + end):
                    shutil.copy2(path + end, os.path.join(tmp, "ledger.db" + end))
            c = sqlite3.connect(os.path.join(tmp, "ledger.db"))
            try:
                d = ledger_counts(c)
            finally:
                c.close()
    print(f"Kept {d['kept']:,}, skipped {d['skipped']:,}, missed {d['missed']:,}.")

    def line(label: str, keys: dict) -> None:
        ready = all(d[k] >= NEED[k] for k in keys)
        print(f"[{'ready' if ready else 'waits'}] {label}: " + ", ".join(f"{d[k]:,} of {NEED[k]:,} {what}" for k, what in keys.items()))
    line("step 4, how moments are found", {"reasons": "missed moments with a reason", "streams": "streams", "streamers": "streamers"})
    line("step 5, learning from keeps and skips", {"keeps": "keeps it can learn from"})
    if d["why"]:
        print("Why they were missed: " + ", ".join(f"{w} {n}" for w, n in d["why"]) + " (what each means: WHY in src/missed.py)")
    return 0


def estimate(path: str) -> int:
    """The views estimate (src/viewsestimate.py) on a performance.json, worked out here: nothing is written."""
    path = path or os.path.join(os.environ.get("LOCALAPPDATA") or "", "ClipRadar", "performance.json")
    if not os.path.isfile(path):
        raise SystemExit(f"There's no performance.json at {path}.")
    with open(path, encoding="utf-8") as f:
        posts = (json.load(f) or {}).get("posts") or {}
    sys.path.insert(0, os.path.join(ROOT, "src"))
    import viewsestimate as E
    t = time.perf_counter()
    groups = E._work(posts)
    ms = (time.perf_counter() - t) * 1000
    done = sum(1 for p in posts.values() if E._usable(p) and E.final(p) is not None)
    print(f"{len(posts):,} posts, {done:,} Shorts with a 7-day reading to learn from; worked out in {ms:,.0f} ms.")
    rows = E.accuracy(groups=groups)
    if not rows:
        print(f"No estimate yet: a check needs {E.MIN_FIT} Shorts with a 7-day reading, and the rolling check "
              f"{E.MIN_BACK} more.")
    for r in rows:
        print(f"{r['platform']:8} at {r['words']:9} {r['landed']:2} of {r['guesses']} landed in the range, middle guess "
              f"{round(r['off'] * 100)}% off (fitted on {r['n']:,})")
    return 0


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    p = sub.add_parser("tree")
    p.add_argument("name")
    p.add_argument("branch")
    low = argparse.ArgumentParser(add_help=False)
    low.add_argument("--low", action="store_true", help="light on the PC, for when the owner is live")
    sub.add_parser("update")
    p = sub.add_parser("test", parents=[low])
    p.add_argument("names", nargs="*")
    p.add_argument("--exact", action="store_true")
    p.add_argument("--skip-missing", action="store_true")
    sub.add_parser("web", parents=[low])
    p = sub.add_parser("bump")
    p.add_argument("version")
    p.add_argument("parts", nargs="*", type=str.capitalize, metavar="PART", help=", ".join(PARTS))
    sub.add_parser("renumber").add_argument("version", nargs="?", default="")
    sub.add_parser("check", parents=[low])
    sub.add_parser("app-change", help="for build.yml: true if the changed files (one a line, on stdin) need the full build")
    p = sub.add_parser("ci")
    p.add_argument("pr")
    p.add_argument("--wait", type=float, default=CI_WAIT, help=f"minutes to wait at most (default {CI_WAIT})")
    p = sub.add_parser("release")
    p.add_argument("pr")
    p.add_argument("--rides", action="store_true", help="an app change without a version: merged, and sent out with the next release")
    p = sub.add_parser("timings")
    p.add_argument("--days", type=int, default=7)
    p = sub.add_parser("lab", parents=[low])
    p.add_argument("script")
    p.add_argument("args", nargs=argparse.REMAINDER)
    p = sub.add_parser("export", parents=[low])
    p.add_argument("video")
    p.add_argument("--erase", action="append", default=[], metavar="FROM-TO")
    p.add_argument("--check-songs", action="store_true")
    sub.add_parser("ledger").add_argument("file", nargs="?", default="")
    sub.add_parser("estimate").add_argument("file", nargs="?", default="")
    p = sub.add_parser("pr")
    p.add_argument("title")
    p.add_argument("--body", default="", metavar="FILE")
    p.add_argument("--trailer", action="append", default=[], metavar="LINE")
    p.add_argument("--no-check", action="store_true", help="push without running check first")
    p.add_argument("--restart", action="store_true", help="push even though its checks are still running, starting them over")
    sub.add_parser("clean").add_argument("--yes", action="store_true")
    p = sub.add_parser("bench")
    p.add_argument("--pairs", type=int, default=5)
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("script")
    p.add_argument("args", nargs=argparse.REMAINDER)
    p = sub.add_parser("facecams", parents=[low])
    p.add_argument("before")
    p.add_argument("after", nargs="?", default=ROOT)
    p.add_argument("--folder", default=r"D:\clipsnvods")
    p.add_argument("--streams", type=int, default=10, help="how many of the newest streams (default 10; 0: only the hand-checked clips)")
    p.add_argument("--per", type=int, default=2, help="clips of each (default 2)")
    a = ap.parse_args(argv)
    if a.cmd == "app-change":           # in build.yml, where there's nothing but this file
        print("true" if app_change(sys.stdin.read().splitlines()) else "false")
        return 0
    if a.cmd != "update" and (late := behind()):
        print(late, file=sys.stderr, flush=True)
    if getattr(a, "low", False):
        go_low()

    def heavy(what: str, run) -> int:
        with alone(what):
            return run()
    return {"tree": lambda: tree(a.name, a.branch), "update": update, "test": lambda: test(a.names, a.exact, a.low, a.skip_missing), "web": web,
            "bump": lambda: bump(a.version, tuple(a.parts)), "renumber": lambda: renumber(a.version), "check": check,
            "ci": lambda: ci(a.pr, a.wait), "release": lambda: release(a.pr, rides=a.rides), "timings": lambda: timings(a.days),
            "lab": lambda: heavy("lab " + os.path.basename(a.script), lambda: lab(a.script, a.args)),
            "export": lambda: heavy("export", lambda: export(a.video, a.erase, a.check_songs)), "ledger": lambda: ledger(a.file),
            "estimate": lambda: estimate(a.file),
            "pr": lambda: open_pr(a.title, a.body, tuple(a.trailer), a.restart, None if a.no_check else check), "clean": lambda: clean(a.yes),
            "bench": lambda: bench(a.before, a.after, a.script, a.args, a.pairs),
            "facecams": lambda: facecams(a.before, a.after, a.folder, a.streams, a.per)}[a.cmd]()


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    _code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(_code)         # the app's own background threads don't hold it up
