"""
What working on Clip Radar repeats, one command each. For development only: nothing in the app uses it, and neither the
installer nor the portable version has it.

  python scripts/dev.py tree NAME BRANCH        a new checkout beside this one on a new branch of main, ready to test in
  python scripts/dev.py test [NAME ...]         test files whose name has NAME in it, or those for what changed; 3 at a time
  python scripts/dev.py web                     type check, unit tests and build of the screens
  python scripts/dev.py bump X.Y.Z [PART ...]   the version, the README badge, the changelog heading and the routes list. PART:
                                                its parts there, like Changed Fixed (Added for X.Y.0, else Fixed)
  python scripts/dev.py check                   what a pull request forgets most: versions, lint, routes, split modules,
                                                and a commit with an email that isn't GitHub's noreply one
                                                (ruff is installed if it's missing, or lint is skipped and says why)
  python scripts/dev.py ci PR [--wait MIN]      wait for a pull request's checks (40 minutes at most, saying how they stand
                                                each minute), and show why one failed as soon as it does; exit 2 if
                                                they're still running. Run it in the background, or with --wait 9 where a
                                                command may take 10 minutes
  python scripts/dev.py release PR              merge it and wait until its release has its files (notes, tests and scripts
                                                are only merged). Only once the owner said so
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
                                                commit message with it (Co-Authored-By: ...)
  python scripts/dev.py clean [--yes]           list the finished checkouts, and why the others stay. --yes removes them: merged,
                                                nothing in them that isn't on GitHub, and not used for a day
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import glob
import json
import os
import re
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REPO = "allen1versonfr/ClipRadar"
WHY = re.compile(r"\[FAIL|FAILED|Traceback|^\w*(Error|Exception)\b|##\[error\]|Fatal Python|✗|AssertionError")


def out(*cmd: str, cwd: str = ROOT, ok: bool = True) -> str:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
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


# ---------------------------------------------------------------- code

def tree(name: str, branch: str) -> int:
    path = os.path.normpath(os.path.join(os.path.dirname(main_checkout()), name))
    out("git", "fetch", "-q", "origin")
    out("git", "worktree", "add", "--no-track", "-b", branch, path, "origin/main")
    mods = os.path.join(main_checkout(), "web", "node_modules")
    if os.name == "nt" and os.path.isdir(mods):
        out("cmd", "/c", "mklink", "/J", os.path.normpath(os.path.join(path, "web", "node_modules")), os.path.normpath(mods))
        print(f'Remove web\\node_modules with: cmd /c rmdir "{os.path.normpath(os.path.join(path, "web", "node_modules"))}" before deleting the folder.')
    print(path)
    return 0


def pick(files: list, names: list, changed: list) -> list:
    """The test files whose name has one of the names in it; without names, the changed ones and the changed modules' own."""
    want = [n.removesuffix(".py") for n in names]
    if not names:
        want = [os.path.basename(c)[:-3] for c in changed if re.fullmatch(r"(src|tests|scripts)/\w+\.py", c)]
    return [f for f in files if any(w in os.path.basename(f) for w in want)]


def changed_files() -> list:
    base = out("git", "merge-base", "HEAD", "origin/main")
    return sorted(set(out("git", "diff", "--name-only", base).split("\n") + out("git", "ls-files", "-o", "--exclude-standard").split("\n")) - {""})


def why(text: str, most: int = 12) -> list:
    return [ln.strip()[:300] for ln in text.splitlines() if WHY.search(ln.strip())][:most]


def test(names: list) -> int:
    files = pick(sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))), names, [] if names else changed_files())
    if not files:
        print("No test file matches.")
        return 1
    env, logs = test_env(), tempfile.mkdtemp(prefix="cr_tests_")

    def one(f: str) -> tuple:
        log, t0 = os.path.join(logs, os.path.basename(f) + ".txt"), time.monotonic()
        with open(log, "w", encoding="utf-8") as fh:
            try:
                code = subprocess.run([sys.executable, f], cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=900).returncode
            except subprocess.TimeoutExpired:
                code = "stopped after 15 minutes"
        return f, code, time.monotonic() - t0, log
    bad = 0
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        for f, code, took, log in ex.map(one, files):
            print(f"[{'ok' if code == 0 else 'FAILED'}] {os.path.basename(f)} ({took:.0f} s)", flush=True)
            if code != 0:
                bad += 1
                with open(log, encoding="utf-8", errors="replace") as fh:
                    print("\n".join("    " + ln for ln in why(fh.read())) + f"\n    exit {code}, all of it: {log}", flush=True)
    print(f"{len(files) - bad} of {len(files)} passed.")
    return 1 if bad else 0


def web() -> int:
    for cmd in ("npx tsc -b --noEmit", "npx vitest run", "npm run build"):
        p = subprocess.run(cmd, cwd=os.path.join(ROOT, "web"), shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(f"[{'FAILED' if p.returncode else 'ok'}] {cmd}", flush=True)
        if p.returncode:
            print((p.stdout + p.stderr)[-4000:])
            return 1
    return 0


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


def bump(new: str, parts: tuple = ()) -> int:
    if not re.fullmatch(r"\d+\.\d+\.\d+", new):
        raise SystemExit("A version is three numbers, like 6.66.0.")
    if set(parts) - set(PARTS):
        raise SystemExit(f"The changelog's parts are {', '.join(PARTS)}.")
    old = version()
    _edit("src/version.py", lambda s: s.replace(f'"{old}"', f'"{new}"'))
    _edit("README.md", lambda s: s.replace(f"badge/version-{old}-", f"badge/version-{new}-").replace(f'alt="Version {old}"', f'alt="Version {new}"'))
    _edit("CHANGELOG.md", lambda s: bumped(s, new, datetime.date.today().strftime("%d/%m/%Y"), parts))
    routes()
    print(f"{old} -> {new}. Fill in its part of CHANGELOG.md.")
    return 0


def routes() -> None:
    text = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "api_routes.py")], cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"),
                          capture_output=True, text=True, encoding="utf-8", check=True).stdout
    _edit("docs/api-routes.md", lambda s: text.replace("\n", "\r\n") if "\r\n" in s else text)


def personal(commits: str) -> list:
    """The commits (git log's "%h %ae %ce", one a line) whose author's or committer's email isn't a noreply one."""
    ok = re.compile(r"(.+@users\.noreply\.github\.com|noreply@(github|anthropic)\.com)", re.I)
    return [c.split()[0] for c in commits.splitlines() if not all(ok.fullmatch(e) for e in c.split()[1:])]


def check() -> int:
    v, bad = version(), []
    for c in personal(out("git", "log", "origin/main..HEAD", "--format=%h %ae %ce")):
        bad.append(f"commit {c} has a personal email: git config user.email to your ...@users.noreply.github.com one, then "
                   "git rebase origin/main --exec \"git commit --amend --no-edit --reset-author\"")
    for name, want in (("README.md", f"badge/version-{v}-"), ("CHANGELOG.md", f"## [{v}]")):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            if want not in f.read():
                bad.append(f"{name} doesn't have {v}")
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
DEV_ONLY = (r"[^/]*\.md", r"docs/.*\.md", r"docs/images/.*", r"anti-slop/.*", r"\.claude/.*", r"scripts/dev\.py",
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


CI_WAIT = 40         # minutes ci waits at most: the checks take about 24
CI_EVERY = 30        # seconds between looks


def progress(got: list, minutes: float) -> str:
    """One line on how the checks stand: how many are done, and which are still running."""
    left = [c["name"] for c in got if c["bucket"] == "pending"]
    done = len(got) - len(left)
    return (f"{done} of {len(got)} checks done after {minutes:.0f} min" + (f"; still running: {', '.join(left)}" if left else "")
            if got else f"No checks yet after {minutes:.0f} min")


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
        log = re.sub(r"(?m)^\S+Z ", "", re.sub(r"\x1b\[[0-9;]*m", "", log))
        print(f"\n{c['name']}: {c['link']}\n" + "\n".join("    " + ln for ln in why(log, 25)))
    return 0 if got and not bad else 1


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


def releases(files: list) -> bool:
    """Whether a pull request with these files makes a release: it has a version of its own. Raises for one that changes
    the app without."""
    if "src/version.py" in files:
        return True
    app = [f for f in files if f.startswith(("src/", "web/", "installer/")) or f == "requirements.txt"]
    if app:
        raise SystemExit(f"Not merged. It changes the app ({app[0]}) without a new version: python scripts/dev.py bump X.Y.Z")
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


def release(pr: str) -> int:
    d = pr_view(pr)
    no = not_ready(d, checks(pr), any(r["status"] != "completed" for r in _main_runs()))
    if no:
        raise SystemExit(f"Not merged. {no}")
    makes = releases([f["path"] for f in d["files"]])
    raw = gh("api", f"repos/{REPO}/contents/src/version.py?ref={d['headRefOid']}", "-H", "Accept: application/vnd.github.raw")
    v = re.search(r'VERSION = "([^"]+)"', raw)[1]
    if makes and release_view(f"v{v}"):
        raise SystemExit(f"Not merged. {v} is released already: this one needs a version of its own.")
    sha = merge(d)
    if not makes:
        print(f"Merged as {sha[:7]}. It has no version of its own, so nothing is released.")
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


def open_pr(title: str, body: str = "", trailers: tuple = ()) -> int:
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
    if git("status", "--porcelain"):
        who = {f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER") for k, v in (("NAME", OWNER), ("EMAIL", EMAIL))}
        p = subprocess.run(["git", "commit", "-q", "-a", "-m", title, *(x for t in trailers for x in ("--trailer", t))], cwd=ROOT,
                           env=dict(os.environ, **who), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise SystemExit(f"Not committed: {(p.stderr or p.stdout).strip()[-600:]}")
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
MADE_AGAIN = re.compile(r"(.*/)?(__pycache__|\.ruff_cache)/|src/web/|web/(node_modules|dist)/?|.*\.tsbuildinfo|src/models/[^/]+\.onnx")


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
    # main squash-merges, so a finished branch is the head of a merged pull request; one that's in main has only been started
    if t["HEAD"] not in merged:
        return "its last commit isn't the one a pull request was merged with"
    left = git("-c", "core.quotePath=false", "status", "--porcelain", "--ignored").splitlines()
    left = [ln.split(None, 1) for ln in left]           # [how it differs, which file or folder]
    work = [f.strip('"') for how, f in left if how != "!!" or not MADE_AGAIN.fullmatch(f.strip('"'))]
    if work:
        return f"files that are only there: {', '.join(work[:3])}" + (f" and {len(work) - 3} more" if len(work) > 3 else "")
    hours = (now - last_used(path, claude)) / 3600
    return f"used {max(hours, 0):.0f} h ago" if hours < QUIET_H else ""


def remove(path: str, main: str) -> str:
    """Removes a finished checkout, its branch stays. Why it couldn't, or ''."""
    aside = path + ".removing"
    try:                                    # Windows refuses while a program has a file or its folder open in there
        os.rename(path, aside)
        os.rename(aside, path)
    except OSError as e:
        return f"a program is using it ({e.strerror})"
    mods = os.path.join(path, "web", "node_modules")
    if os.path.isjunction(mods):            # tree's link to the main checkout's packages: only the link goes
        os.rmdir(mods)
    p = subprocess.run(["git", "worktree", "remove", path], cwd=main, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stderr.strip()[-300:] if p.returncode else ""


def clean(yes: bool) -> int:
    trees = worktrees(out("git", "worktree", "list", "--porcelain", cwd=ROOT))
    main, now = trees[0]["worktree"], time.time()
    merged = set(gh("api", "--paginate", f"repos/{REPO}/pulls?state=closed&base=main&per_page=100",
                    "--jq", ".[] | select(.merged_at) | .head.sha").split())
    done = failed = 0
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
    sub.add_parser("test").add_argument("names", nargs="*")
    sub.add_parser("web")
    p = sub.add_parser("bump")
    p.add_argument("version")
    p.add_argument("parts", nargs="*", type=str.capitalize, metavar="PART", help=", ".join(PARTS))
    sub.add_parser("check")
    sub.add_parser("app-change", help="for build.yml: true if the changed files (one a line, on stdin) need the full build")
    p = sub.add_parser("ci")
    p.add_argument("pr")
    p.add_argument("--wait", type=float, default=CI_WAIT, help=f"minutes to wait at most (default {CI_WAIT})")
    sub.add_parser("release").add_argument("pr")
    p = sub.add_parser("lab")
    p.add_argument("script")
    p.add_argument("args", nargs=argparse.REMAINDER)
    p = sub.add_parser("export")
    p.add_argument("video")
    p.add_argument("--erase", action="append", default=[], metavar="FROM-TO")
    p.add_argument("--check-songs", action="store_true")
    sub.add_parser("ledger").add_argument("file", nargs="?", default="")
    sub.add_parser("estimate").add_argument("file", nargs="?", default="")
    p = sub.add_parser("pr")
    p.add_argument("title")
    p.add_argument("--body", default="", metavar="FILE")
    p.add_argument("--trailer", action="append", default=[], metavar="LINE")
    sub.add_parser("clean").add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    return {"tree": lambda: tree(a.name, a.branch), "test": lambda: test(a.names), "web": web, "bump": lambda: bump(a.version, tuple(a.parts)), "check": check, "app-change": lambda: print("true" if app_change(sys.stdin.read().splitlines()) else "false") or 0,
            "ci": lambda: ci(a.pr, a.wait), "release": lambda: release(a.pr), "lab": lambda: lab(a.script, a.args),
            "export": lambda: export(a.video, a.erase, a.check_songs), "ledger": lambda: ledger(a.file), "estimate": lambda: estimate(a.file),
            "pr": lambda: open_pr(a.title, a.body, tuple(a.trailer)), "clean": lambda: clean(a.yes)}[a.cmd]()


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    _code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(_code)         # the app's own background threads don't hold it up
