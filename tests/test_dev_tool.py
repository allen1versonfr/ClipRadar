"""
scripts/dev.py, the commands development repeats: which tests a change needs, the changelog's new heading, what stops a
release, and that a script tried in the lab gets a throwaway app whose uploads go nowhere.

  python tests/test_dev_tool.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import dev  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)


files = ["tests/test_vodexport.py", "tests/test_web_vodexport.py", "tests/test_live.py"]
check("tests by a part of their name", dev.pick(files, ["live"], []) == files[2:])
check("without a name, those of the changed modules", dev.pick(files, [], ["src/vodexport.py", "README.md"]) == files[:2])
check("nothing changed that has tests: none", dev.pick(files, [], ["README.md"]) == [])

log = "# Changelog\r\n\r\n## [6.1.0] - 01/12/2026\r\n\r\n- a\r\n"
new = dev.bumped(log, "6.2.0", "02/12/2026")
check("a version's heading goes above the newest", new.index("## [6.2.0] - 02/12/2026\r\n") < new.index("## [6.1.0]") and new.endswith(log[13:]), new)
check("its part: Fixed for a patch, Added for a new minor version, or those asked for",
      "### Added\r\n- " in new and "### Fixed" not in new and "### Fixed" in dev.bumped(log, "6.1.1", "d")
      and dev.bumped(log, "6.2.0", "d", ("Changed", "Fixed")).count("\r\n### ") == 2, new)
check("check: a commit with a personal email, as author or committer, is caught; GitHub's own aren't",
      dev.personal("a1 1+me@users.noreply.github.com noreply@github.com\nb2 me@example.com noreply@github.com\n"
                   "c3 1+me@users.noreply.github.com me@example.com\nd4 x@users.noreply.github.com.example.com noreply@github.com")
      == ["b2", "c3", "d4"])
check("and only once", dev.bumped(new, "6.2.0", "03/12/2026") == new)
check("a log's failures are found", dev.why("fine\n[FAIL] a: 1\nValueError: x\nok") == ["[FAIL] a: 1", "ValueError: x"])

# 6.66.0: without GraphQL, gh pr checks answers nothing: the check runs come from the REST API instead
answers = {"pr checks": "", "api repos/allen1versonfr/ClipRadar/pulls/7": '{"head": {"sha": "abc"}}',
           "api repos/allen1versonfr/ClipRadar/commits/abc/check-runs?per_page=100": '{"check_runs": ['
           '{"name": "checks", "status": "in_progress", "conclusion": null, "html_url": "https://x/runs/1/job/2"},'
           '{"name": "build", "status": "completed", "conclusion": "failure", "html_url": "https://x/runs/1/job/3"},'
           '{"name": "gate", "status": "completed", "conclusion": "success", "html_url": ""},'
           '{"name": "docs", "status": "completed", "conclusion": "skipped", "html_url": ""}]}'}
real_gh = dev.gh
dev.gh = lambda *a, ok=True: next((v for k, v in answers.items() if " ".join(a).startswith(k)), "")
try:
    got = dev.checks("7")
finally:
    dev.gh = real_gh
check("checks: read from the REST API when gh pr checks answers nothing",
      [(c["name"], c["bucket"]) for c in got] == [("checks", "pending"), ("build", "fail"), ("gate", "pass"), ("docs", "skipping")]
      and got[1]["link"].endswith("/job/3"), got)
check("checks: a cancelled run is cancel", dev.bucket({"status": "completed", "conclusion": "cancelled"}) == "cancel")

# 6.66.0: release without GraphQL: the pull request read from the REST API, in gh pr view's words
f = dev.pr_fields({"number": 9, "title": "T", "state": "open", "draft": True, "merged": False, "mergeable": True,
                   "mergeable_state": "clean", "base": {"ref": "main"}, "head": {"sha": "abc"}}, [{"path": "src/version.py"}])
check("release: the REST API's pull request in gh's words, and ready to merge once it's out of draft",
      (f["state"], f["isDraft"], f["mergeable"], f["mergeStateStatus"], f["baseRefName"], f["headRefOid"]) ==
      ("OPEN", True, "MERGEABLE", "CLEAN", "main", "abc") and dev.not_ready(f, [{"bucket": "pass"}], False) == "", f)
check("release: merged and conflicting ones read as such",
      dev.pr_fields({"state": "closed", "merged": True}, [])["state"] == "MERGED"
      and dev.pr_fields({"state": "open", "mergeable": False}, [])["mergeable"] == "CONFLICTING")

# 6.66.0: lint with no ruff installs the one CI uses, or is skipped and says why, instead of failing check
calls = []


def fake_run(answers):
    def run(cmd, **k):
        calls.append(cmd)
        code, text = answers.pop(0)
        return subprocess.CompletedProcess(cmd, code, text, "")
    return run


none = (1, "/usr/bin/python3: No module named ruff")
found, why = dev.run_lint(fake_run([none, (0, ""), (0, "All checks passed!")]))
check("lint: ruff missing is installed, at CI's version, and lint runs", (found, why) == ("", "") and len(calls) == 3
      and calls[1][-1] == f"ruff=={dev.ruff_version()}" and dev.ruff_version(), calls)
calls.clear()
found, why = dev.run_lint(fake_run([none, (1, "ERROR: Could not find a version that satisfies the requirement")]))
check("lint: when it can't be installed, it's skipped and says why", found == "" and "couldn't be" in why and "satisfies" in why, why)
found, why = dev.run_lint(fake_run([(1, "src/a.py:1:1: F401 unused import")]))
check("lint: what ruff finds still fails check", "F401" in found and why == "", (found, why))

# 6.66.0: ci says how the checks stand while it waits, and stops after its time instead of being killed
t = [0.0]
states = [[{"name": "build", "bucket": "pending", "link": ""}, {"name": "gate", "bucket": "pass", "link": ""}]] * 40
real_checks = dev.checks
dev.checks = lambda pr: states[min(int(t[0] // 30), len(states) - 1)]
import io  # noqa: E402
import contextlib  # noqa: E402
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        code = dev.ci("7", wait=3, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
finally:
    dev.checks = real_checks
said = buf.getvalue().splitlines()
check("ci: stops after its time with exit 2, saying what's still running and how to go on",
      code == 2 and "Still waiting after 3 min" in said[-1] and "build" in said[-1] and "dev.py ci 7" in said[-1], said)
check("ci: says how they stand about once a minute", 3 <= len(said) - 1 <= 4 and said[0].startswith("1 of 2 checks done"), said)
check("ci: waits longer than the checks take unless told", dev.CI_WAIT >= 30)
slept = []
dev.checks = lambda pr: [{"name": "build", "bucket": "pending", "link": ""}, {"name": "lint", "bucket": "fail", "link": "https://x/job/3"}]
dev.gh = lambda *a, ok=True: "2026-01-01T00:00:00Z AssertionError: y\n"
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        code = dev.ci("7", sleep=slept.append)
finally:
    dev.checks, dev.gh = real_checks, real_gh
check("ci: a failed check is said at once, with why, while others still run", code == 1 and not slept
      and "AssertionError: y" in buf.getvalue() and "[pending] build" in buf.getvalue(), buf.getvalue())

# 6.66.0: which changes skip the render tests and the Windows build (build.yml's gate)
check("app-change: notes and the dev tool alone skip the full build",
      not dev.app_change(["scripts/dev.py", "tests/test_dev_tool.py", "CHANGELOG.md", "docs/plans/x.md", "CLAUDE.md"]))
for f in ("src/live.py", "web/src/App.tsx", "tests/test_live.py", "scripts/ci_tests.py", "scripts/release_assets.py",
          "scripts/build_exe.bat", ".github/workflows/build.yml", "installer/setup.iss", "requirements.txt", "src/web/README.md"):
    check(f"app-change: {f} gets the full build", dev.app_change(["scripts/dev.py", f]))
check("app-change: no files known: the full build", dev.app_change([]) and dev.app_change(["", " "]))
p = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "dev.py"), "app-change"], input="README.md\nscripts/dev.py\n",
                   capture_output=True, text=True)
check("app-change: as build.yml calls it", p.returncode == 0 and p.stdout.strip() == "false", p.stdout + p.stderr)

pr = {"state": "OPEN", "baseRefName": "main", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN"}
ok = [{"bucket": "pass"}, {"bucket": "skipping"}]
check("a pull request that's ready is merged", dev.not_ready(pr, ok, False) == "")
for what, args in {"no checks yet": (pr, [], False), "one still running": (pr, ok + [{"bucket": "pending"}], False),
                   "one failed": (pr, ok + [{"bucket": "fail"}], False), "a conflict": (dict(pr, mergeable="CONFLICTING"), ok, False),
                   "merged already": (dict(pr, state="MERGED"), ok, False), "onto another branch": (dict(pr, baseRefName="x"), ok, False),
                   "the last release still being built": (pr, ok, True)}.items():
    check(f"not merged: {what}", bool(dev.not_ready(*args)))

check("a version of its own makes a release, notes and scripts don't",
      dev.releases(["src/version.py", "src/live.py"]) and not dev.releases(["CLAUDE.md", "scripts/dev.py", "tests/test_x.py"]))
try:
    dev.releases(["src/live.py"])
    check("the app changed without a new version: not merged", False)
except SystemExit:
    check("the app changed without a new version: not merged", True)

import sqlite3  # noqa: E402
c = sqlite3.connect(":memory:")
c.executescript("""CREATE TABLE streams(stream_id, streamer); CREATE TABLE moments(moment_id, decision, feat);
CREATE TABLE moment_links(a, b); CREATE TABLE events(subject, kind);
CREATE TABLE viewer_moments(stream_id, found, why);
INSERT INTO streams VALUES ('a', 'Nova'), ('b', 'nova'), ('c', 'kai');
INSERT INTO moments VALUES (1, 'kept', 'x'), (2, 'kept', ''), (3, 'skipped', 'x'), (4, '', 'x'), (5, 'kept', 'x');
INSERT INTO moment_links VALUES (1, 5); INSERT INTO events VALUES ('m:1', 'kept'), ('m:5', 'kept');
INSERT INTO viewer_moments VALUES ('a', 0, 'below'), ('b', 0, 'below'), ('b', 0, 'cut'), ('c', 0, ''), ('c', 1, '');""")
d = dev.ledger_counts(c)
check("the ledger's counts: a missed moment without a reason and a keep without details or counted twice don't count towards the plan",
      d == {"kept": 3, "skipped": 1, "missed": 4, "reasons": 3, "streams": 2, "streamers": 1, "keeps": 1, "why": [("below", 2), ("cut", 1)]}, d)

# pr and clean, on a made-up repository whose git is set to a personal email, like the owner's PC
import json  # noqa: E402
import shutil  # noqa: E402
import time  # noqa: E402
box = os.path.realpath(tempfile.mkdtemp(prefix="vc_git_"))
conf = os.path.join(box, "gitconfig")
with open(conf, "w", encoding="utf-8") as f:
    f.write("[user]\n\tname = Real Name\n\temail = me@example.com\n[init]\n\tdefaultBranch = main\n")
os.environ.update(GIT_CONFIG_GLOBAL=conf, GIT_CONFIG_NOSYSTEM="1")


def git(*a, cwd):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def put(folder, name, text):
    os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        f.write(text)


def said_by(run):
    """(what it printed, its exit code or why it stopped)"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            code = run()
        except SystemExit as e:
            code = str(e)
    return buf.getvalue(), code


hub, home = os.path.join(box, "hub.git"), os.path.join(box, "home")
git("init", "-q", "--bare", hub, cwd=box)
git("clone", "-q", hub, home, cwd=box)
put(home, ".gitignore", "__pycache__/\nprojects/\nweb/node_modules/\n")
put(home, "web/a.ts", "1")
git("add", ".", cwd=home)
git("commit", "-q", "-m", "start", cwd=home)
git("push", "-q", "origin", "main", cwd=home)
work = os.path.join(box, "work")
git("worktree", "add", "-q", "--no-track", "-b", "feat/x", work, "origin/main", cwd=home)
put(box, "body.md", "What it does")
body = os.path.join(box, "body.md")
asked, opened = [], []


def pr_gh(*a, ok=True):
    asked.append(a)
    return json.dumps({"html_url": "https://x/pull/1"}) if "POST" in a else json.dumps(opened)


real_root = dev.ROOT
dev.gh, dev.ROOT = pr_gh, home
try:
    check("pr: not from main", "branch of its own" in said_by(lambda: dev.open_pr("T", body))[1])
    dev.ROOT = work
    check("pr: nothing changed, nothing opened", "nothing to open" in said_by(lambda: dev.open_pr("T", body))[1])
    put(work, "web/a.ts", "2")
    put(work, "notes.txt", "private")
    check("pr: a new file that isn't added stops it", "notes.txt" in said_by(lambda: dev.open_pr("T", body))[1])
    os.remove(os.path.join(work, "notes.txt"))
    check("pr: a new one needs a description", "--body" in said_by(lambda: dev.open_pr("T"))[1])
    check("pr: and none of those committed or pushed", git("rev-parse", "HEAD", cwd=work) == git("rev-parse", "main", cwd=home)
          and not git("ls-remote", "--heads", "origin", "feat/x", cwd=work) and not any("POST" in a for a in asked))
    os.environ.update(GIT_AUTHOR_EMAIL="env@example.com", GIT_COMMITTER_EMAIL="env@example.com")
    got = said_by(lambda: dev.open_pr("Title", body, ("Co-Authored-By: A <a@example.com>",)))
    del os.environ["GIT_AUTHOR_EMAIL"], os.environ["GIT_COMMITTER_EMAIL"]
    made = git("log", "-1", "--format=%an|%ae|%cn|%ce|%s|%(trailers:only,unfold)", "origin/feat/x", cwd=work).strip()
    check("pr: the commit has the private email and name, whatever git is set to",
          made == f"{dev.OWNER}|{dev.EMAIL}|{dev.OWNER}|{dev.EMAIL}|Title|Co-Authored-By: A <a@example.com>", made)
    post = next(a for a in asked if "POST" in a)
    check("pr: opened as a draft onto main, with its description", got[1] == 0 and "https://x/pull/1" in got[0] and "draft=true" in post
          and "base=main" in post and "head=feat/x" in post and f"body=@{body}" in post, post)
    opened.append({"html_url": "https://x/pull/1"})
    asked.clear()
    put(work, "web/a.ts", "3")
    got = said_by(lambda: dev.open_pr("More"))
    check("pr: an open one gets the commit, not a second pull request", "Pushed to https://x/pull/1" in got[0]
          and not any("POST" in a for a in asked) and git("log", "-1", "--format=%s", "origin/feat/x", cwd=work) == "More", got)
    put(work, "web/a.ts", "4")
    git("commit", "-q", "-a", "-m", "by hand", cwd=work)
    got = said_by(lambda: dev.open_pr("T"))
    check("pr: a commit made by hand with a personal email isn't pushed", "personal email" in got[1]
          and git("log", "-1", "--format=%s", "origin/feat/x", cwd=work) == "More", got)

    # clean: one checkout for each reason to stay, and finished ones
    git("worktree", "remove", "--force", work, cwd=home)
    heads = []

    def copy(name, merged=True, commit=True):
        path = os.path.normpath(os.path.join(box, name))
        git("worktree", "add", "-q", "--no-track", "-b", "b/" + os.path.basename(name), path, "origin/main", cwd=home)
        if commit:
            put(path, "web/a.ts", name)
            git("commit", "-q", "-a", "-m", name, cwd=path)
        if merged:
            heads.append(git("rev-parse", "HEAD", cwd=path))
        return path
    finished, linked = copy("finished"), copy("linked")
    put(finished, "web/__pycache__/a.pyc", "x")
    shared = os.path.join(home, "web", "node_modules")
    put(shared, "pkg/index.js", "shared")
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(linked, "web", "node_modules"), shared], capture_output=True, check=True)
    started = copy("started", merged=False, commit=False)
    open_ = copy("open", merged=False)
    after, edited, extra, results, locked = (copy(n) for n in ("after", "edited", "extra", "results", "locked"))
    git("commit", "-q", "--allow-empty", "-m", "after the merge", cwd=after)
    put(edited, "web/a.ts", "not committed")
    put(extra, "new.txt", "not added")
    put(results, "projects/clip.mp4", "ignored, and only here")
    git("worktree", "lock", locked, cwd=home)
    app = copy("home/.claude/worktrees/app")
    dev.ROOT = here = copy("here")
    dev.gh = lambda *a, ok=True: "\n".join(heads)
    everything = [finished, linked, started, open_, after, edited, extra, results, locked, app, here]
    got = said_by(lambda: dev.clean(True))
    check("clean: what was used today stays, even with --yes", got[1] == 0 and "0 removed" in got[0]
          and all(map(os.path.isdir, everything)), got)
    real_used, dev.last_used = dev.last_used, lambda path, claude="": time.time() - 48 * 3600
    got = said_by(lambda: dev.clean(False))
    listed = [os.path.normpath(ln.split("] ", 1)[1]) for ln in got[0].splitlines() if ln.startswith("[finished]")]
    check("clean: lists the finished ones only", listed == [finished, linked], got[0])
    check("clean: says which files keep one", all(x in got[0] for x in ("only there: web/a.ts\n", "only there: new.txt\n", "only there: projects/\n")), got[0])
    check("clean: and removes nothing without --yes", all(map(os.path.isdir, everything)) and "clean --yes" in got[0])
    if os.name == "nt":
        busy = subprocess.Popen([sys.executable, "-c", "input()"], cwd=finished, stdin=subprocess.PIPE)
        time.sleep(1)
        got = said_by(lambda: dev.clean(True))
        busy.communicate(b"\n")
        check("clean: one a program runs in stays whole", got[1] == 1 and "a program is using it" in got[0]
              and os.path.isfile(os.path.join(finished, "web", "a.ts")) and not os.path.isdir(linked), got)
    got = said_by(lambda: dev.clean(True))
    check("clean --yes: the finished ones are gone, every other one is whole", got[1] == 0
          and [p for p in everything if not os.path.isdir(p)] == [finished, linked], got)
    check("clean: the main checkout and the packages it shares are untouched",
          os.path.isfile(os.path.join(shared, "pkg", "index.js")) and os.path.isfile(os.path.join(home, "web", "a.ts")))
    check("clean: their branches stay", "b/finished" in git("branch", "--format=%(refname:short)", cwd=home).split())
    dev.last_used = real_used
    talks = os.path.join(box, "talks")
    for d, _dirs, names in os.walk(open_):
        for p in [d, *(os.path.join(d, n) for n in names)]:
            os.utime(p, (1, 1))
    os.utime(git("rev-parse", "--path-format=absolute", "--git-path", "logs/HEAD", cwd=open_), (1, 1))
    check("clean: when nothing in it changed lately", dev.last_used(open_, talks) == 1, dev.last_used(open_, talks))
    put(talks, "".join(c if c.isascii() and c.isalnum() else "-" for c in open_) + "/s.jsonl", "{}")
    check("clean: a Claude Code session talking there counts as use", time.time() - dev.last_used(open_, talks) < 600)
finally:
    dev.gh, dev.ROOT = real_gh, real_root
    shutil.rmtree(box, ignore_errors=True)

script = os.path.join(tempfile.mkdtemp(prefix="vc_test_"), "try.py")
with open(script, "w", encoding="utf-8") as f:
    f.write("import sys, paths, studio_auto, youtube_auto\n"
            "assert str(paths.DATA_DIR).startswith(D) and str(paths.WORKROOT).startswith(D), paths.DATA_DIR\n"
            "studio_auto.upload('a.mp4', 'one', True, '', print)\n"
            "youtube_auto.upload_youtube('b.mp4', 'two', '', '', print)\n"
            "print('SENT', [u['site'] for u in uploads], sys.argv[1:])\n")
p = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "dev.py"), "lab", script, "x"], capture_output=True, text=True, encoding="utf-8")
check("the lab: a throwaway app, and uploads that go nowhere", p.returncode == 0 and "SENT ['tiktok', 'youtube'] ['x']" in p.stdout, p.stdout[-800:] + p.stderr[-800:])
with open(script, "a", encoding="utf-8") as f:
    f.write("raise ValueError('broken')\n")
p = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "dev.py"), "lab", script], capture_output=True, text=True, encoding="utf-8")
check("a script that breaks says so", p.returncode == 1 and "ValueError: broken" in p.stderr, p.stderr[-500:])

# estimate (6.73.0): the views estimate on a performance.json, read only
perf = os.path.join(tempfile.mkdtemp(prefix="vc_perf_"), "performance.json")
t0 = 1_780_000_000
fake = {}
for i in range(60):
    v1 = 100 + (i * 37) % 400
    fake[f"tiktok:{i}"] = {"platform": "tiktok", "account": "tiktok:me", "posted_at": t0 + i * 14400, "state": "done",
                           "snaps": [{"m": "1h", "age_h": 1.1, "t": t0 + i * 14400 + 3960, "views": v1},
                                     {"m": "1d", "age_h": 25, "t": t0 + i * 14400 + 90000, "views": v1 * 4},
                                     {"m": "7d", "age_h": 169, "t": t0 + i * 14400 + 608400, "views": v1 * (6 + i % 5)}]}
with open(perf, "w", encoding="utf-8") as f:
    json.dump({"posts": fake}, f)
before = os.path.getmtime(perf)
p = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "dev.py"), "estimate", perf], capture_output=True, text=True,
                   encoding="utf-8")
check("estimate: how the guesses did at each check, on the owner's posts", p.returncode == 0 and "60 Shorts with a 7-day reading" in p.stdout
      and "at 1 hour" in p.stdout and "landed in the range" in p.stdout and os.path.getmtime(perf) == before, p.stdout + p.stderr[-800:])
p = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "dev.py"), "estimate", perf + ".none"], capture_output=True,
                   text=True, encoding="utf-8")
check("estimate: no file, says so", p.returncode != 0 and "no performance.json" in (p.stdout + p.stderr), p.stderr[-300:])

print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
