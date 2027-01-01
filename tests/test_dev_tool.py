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
check("--exact: only the file with that name, with or without test_",
      dev.pick(files, ["vodexport"], [], True) == files[:1] and dev.pick(files, ["test_live.py"], [], True) == files[2:] and dev.pick(files, ["web"], [], True) == [])
check("the slowest go first, before them the ones never timed",
      dev.slowest_first(files, {"test_vodexport.py": 3, "test_web_vodexport.py": 40}) == [files[2], files[1], files[0]])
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

T = "2026-12-31T21:04:0%d.1234567Z "
log = "".join(T % min(i, 9) + ln + "\n" for i, ln in enumerate((
    "##[group]tests/test_a.py", "[FAIL] only the first time", "##[endgroup]", "[failed once] tests/test_a.py (exit 1 after 2 s): running it again by itself",
    "##[group]tests/test_a.py (again)", "[ok] fine", "\x1b[31m[FAIL] the box: [0.1, 0.2]\x1b[0m", "  what led to it", "##[endgroup]", "[FAILED twice] tests/test_a.py (exit 1, then 1)",
    "##[group]tests/test_b.py", "another file's line", "##[endgroup]", "[ok] tests/test_b.py (1 s)", "##[error]Process completed with exit code 1.")))
got = dev.failed_lines(log)
check("ci: the failed test's own lines, each with its time, without its passes or the other files'",
      got == ["21:04:04 ##[group]tests/test_a.py (again)", "21:04:06 [FAIL] the box: [0.1, 0.2]", "21:04:07 what led to it",
              "21:04:09 [FAILED twice] tests/test_a.py (exit 1, then 1)"], got)
got = dev.failed_lines("".join(T % 5 + ln + "\n" for ln in ["Traceback (most recent call last):"] + ["fine"] * 30 + ["ValueError: x", "##[error]Process completed with exit code 1.", "cleaning up"]))
check("ci: in a job without test files, the failures and what led to the end", got[0] == "21:04:05 Traceback (most recent call last):"
      and got[-2:] == ["21:04:05 ValueError: x", "21:04:05 ##[error]Process completed with exit code 1."] and len(got) < 20, got)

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
# 1/1/2027: release --rides, two fixes sent out as one release
check("--rides: an app change without a version is merged, and makes no release of its own",
      dev.releases(["src/render.py", "tests/test_gpu.py"], rides=True) is False)
try:
    dev.releases(["src/version.py", "src/render.py"], rides=True)
    check("--rides with a version of its own: not merged", False)
except SystemExit as e:
    check("--rides with a version of its own: not merged", "leave out --rides" in str(e), str(e))
LOG = "# Changelog\n\n## [Unreleased]\n\n### Fixed\n- a fix\n\n### Development\n- a tool\n\n## [6.73.0] - 01/01/2027\n\n### Added\n- x\n"
check("[Unreleased]'s app notes are found, not its Development ones", dev.unreleased_app(LOG) == ["Fixed"], dev.unreleased_app(LOG))
check("... none when it has only Development, or no [Unreleased]",
      dev.unreleased_app(LOG.replace("### Fixed\n- a fix\n\n", "")) == [] and dev.unreleased_app("## [6.73.0]\n### Fixed\n- y\n") == [])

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

# release's retest: a test that fails for a tool this PC doesn't have is skipped and named, every other failure counts
with tempfile.TemporaryDirectory(prefix="vc_tools_") as d:
    have = os.path.join(d, "ffmpeg" + (".exe" if os.name == "nt" else ""))
    open(have, "w").close()
    os.chmod(have, 0o755)
    files = []
    for name, text in (("test_gone", "# yt-dlp\nraise SystemExit(1)"), ("test_standin", "# yt-dlp"), ("test_there", "# FFmpeg\nraise SystemExit(1)"),
                       ("test_plain", "raise SystemExit(1)")):
        files.append(os.path.join(d, name + ".py"))
        with open(files[-1], "w", encoding="utf-8") as f:
            f.write(text)
    real_env, dev.test_env = dev.test_env, lambda: dict(os.environ, PATH=d)
    try:
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            got = dev._test(files, {}, False, True), dev._test(files, {}, False)
    finally:
        dev.test_env = real_env
    check("test --skip-missing: only the one that fails without its tool is skipped, and it's named", got[0] == (2, ["test_gone.py"])
          and "[skipped] test_gone.py: it fails here, without yt-dlp." in said.getvalue(), (got, said.getvalue()))
    check("test: without it, that one fails too", got[1] == (3, []), got)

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
put(home, ".gitignore", "__pycache__/\nprojects/\nsrc/temp/\nweb/node_modules/\n")
put(home, "web/a.ts", "1")
put(home, "src/a.py", "")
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
order = os.path.join(box, "ran.txt")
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
    opened.append({"html_url": "https://x/pull/1", "number": 1})
    asked.clear()
    real_checks, dev.checks = dev.checks, lambda pr: []          # its checks: none yet
    put(work, "web/a.ts", "3")
    got = said_by(lambda: dev.open_pr("More"))
    check("pr: an open one gets the commit, not a second pull request", "Pushed to https://x/pull/1" in got[0]
          and not any("POST" in a for a in asked) and git("log", "-1", "--format=%s", "origin/feat/x", cwd=work) == "More", got)
    # 1/1/2027: check runs first, and a push doesn't start over checks still running with none failed
    put(work, "web/a.ts", "3b")
    got = said_by(lambda: dev.open_pr("Checked", precheck=lambda: 1))
    check("pr: check failing stops it, nothing committed or pushed", "check found" in got[1] and "--no-check" in got[1]
          and git("log", "-1", "--format=%s", "origin/feat/x", cwd=work) == "More" and git("status", "--porcelain", cwd=work), got)
    ran = []
    dev.checks = lambda pr: ran.append(pr) or [{"name": "build", "bucket": "pending", "link": ""},
                                                                         {"name": "checks", "bucket": "pass", "link": ""}]
    got = said_by(lambda: dev.open_pr("Mid-round", precheck=lambda: 0))
    check("pr: not pushed while its checks run and none has failed", "still running (1 of 2 done)" in got[1] and "--restart" in got[1]
          and ran == ["1"] and git("log", "-1", "--format=%s", "origin/feat/x", cwd=work) == "More", got)
    got = said_by(lambda: dev.open_pr("Mid-round", restart=True, precheck=lambda: 0))
    check("pr: --restart pushes anyway, after check passed", "Pushed to" in got[0]
          and git("log", "-1", "--format=%s", "origin/feat/x", cwd=work) == "Mid-round", got)
    dev.checks = lambda pr: [{"name": "build", "bucket": "pending", "link": ""}, {"name": "checks", "bucket": "fail", "link": ""}]
    check("busy: once one has failed, a push costs nothing", dev.busy("1") == "")
    dev.checks = lambda pr: [{"name": "build", "bucket": "pass", "link": ""}]
    check("busy: nor once they've all finished", dev.busy("1") == "")
    dev.checks = real_checks
    put(work, "web/a.ts", "4")
    git("commit", "-q", "-a", "-m", "by hand", cwd=work)
    got = said_by(lambda: dev.open_pr("T"))
    check("pr: a commit made by hand with a personal email isn't pushed", "personal email" in got[1]
          and git("log", "-1", "--format=%s", "origin/feat/x", cwd=work) == "Mid-round", got)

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
    put(finished, "src/temp/songs/song_0a1b.flac", "fetched again")
    earlier = copy("earlier", merged=False)         # left at a commit before the one its pull request was merged with
    git("commit", "-q", "--allow-empty", "-m", "pushed from elsewhere", cwd=earlier)
    heads += [git("rev-parse", "HEAD", cwd=earlier), "0" * 40]         # and a merged one this repository doesn't have
    git("reset", "-q", "--hard", "HEAD~1", cwd=earlier)
    chat = copy("chat")
    put(chat, "src/temp/songs/song_0a1b.flac", "fetched again")
    put(chat, "src/temp/chat/saved.json", "only here")
    shared = os.path.join(home, "web", "node_modules")
    put(shared, "pkg/index.js", "shared")
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(linked, "web", "node_modules"), shared], capture_output=True, check=True)
    git("worktree", "remove", "--force", copy("old"), cwd=home)
    started = copy("started", merged=False, commit=False)
    open_ = copy("open", merged=False)
    after, edited, extra, results, locked = (copy(n) for n in ("after", "edited", "extra", "results", "locked"))
    put(after, "web/b.ts", "after the merge")
    git("add", ".", cwd=after)
    git("commit", "-q", "-m", "after the merge", cwd=after)
    amended = copy("amended")           # merged, then its commit was written again with the same files
    git("commit", "-q", "--amend", "-m", "the same, said better", cwd=amended)
    put(edited, "web/a.ts", "not committed")
    put(extra, "new.txt", "not added")
    put(results, "projects/clip.mp4", "ignored, and only here")
    git("worktree", "lock", locked, cwd=home)
    app = copy("home/.claude/worktrees/app")
    dev.ROOT = here = copy("here")
    dev.gh = lambda *a, ok=True: "\n".join(heads)
    everything = [finished, linked, earlier, amended, chat, started, open_, after, edited, extra, results, locked, app, here]
    got = said_by(lambda: dev.clean(True))
    check("clean: what was used today stays, even with --yes", got[1] == 0 and "1 removed" in got[0] and "branch b/old" in got[0]
          and all(map(os.path.isdir, everything)), got)
    real_used, dev.last_used = dev.last_used, lambda path, claude="": time.time() - 48 * 3600
    got = said_by(lambda: dev.clean(False))
    listed = [os.path.normpath(ln.split("] ", 1)[1]) for ln in got[0].splitlines() if ln.startswith("[finished]") and "] branch " not in ln]
    check("clean: lists the finished ones only", listed == [amended, earlier, finished, linked], got[0])
    check("clean: and the branches that go with them, which --yes removes too", "8 finished." in got[0]
          and all(f"[finished] branch b/{n} " in got[0] for n in ("finished", "linked", "earlier", "amended")), got[0])
    check("clean: says which files keep one", all(x in got[0] for x in ("only there: web/a.ts\n", "only there: new.txt\n", "only there: projects/\n",
                                                                       "only there: src/temp/chat/saved.json\n")), got[0])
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
          and [p for p in everything if not os.path.isdir(p)] == [finished, linked, earlier, amended], got)
    check("clean: the main checkout and the packages it shares are untouched",
          os.path.isfile(os.path.join(shared, "pkg", "index.js")) and os.path.isfile(os.path.join(home, "web", "a.ts")))
    left = git("branch", "--format=%(refname:short)", cwd=home).split()
    check("clean: their branches are gone too, and one merged long ago without a checkout; every other branch stays",
          not {"b/finished", "b/linked", "b/earlier", "b/amended", "b/old"} & set(left) and {"main", "b/started", "b/open", "b/after", "b/edited", "b/extra", "b/results", "b/locked"} <= set(left), left)
    dev.last_used = real_used

    # bump's warning, renumber and release, where two branches took 6.2.0 and the other one was merged first
    def write(folder, v, part, code):
        put(folder, "src/version.py", f'VERSION = "{v}"\n')
        put(folder, "README.md", f'badge/version-{v}-blue alt="Version {v}"\n')
        put(folder, "CHANGELOG.md", "# Changelog\n\n" + part + "## [6.1.0] - 01/12/2026\n\n### Fixed\n- Old, as in 6.2.0.\n")
        put(folder, "src/a.py", code)
        put(folder, "docs/api-routes.md", f"routes of {v}\n")
    put(home, "scripts/api_routes.py", "import re\nprint('routes of', re.search('\"(.+)\"', open('src/version.py').read())[1])\n")
    write(home, "6.1.0", "", "# 1\n# 2\n# 3\n# 4\n# 5\n")
    git("add", ".", cwd=home)
    git("commit", "-q", "-m", "6.1.0", cwd=home)
    git("push", "-q", "origin", "main", cwd=home)
    dev.ROOT = mine = os.path.join(box, "mine")
    git("worktree", "add", "-q", "--no-track", "-b", "feat/mine", mine, "origin/main", cwd=home)
    write(mine, "6.2.0", "## [6.2.0] - 31/12/2026\n\n### Fixed\n- Mine, new in 6.2.0.\n\n", "# 1\n# 6.2.0: mine, not 16.2.0 or 6.2.01\n# 3\n# 4\n# 5\n")
    git("commit", "-q", "-a", "-m", "mine", cwd=mine)
    write(home, "6.2.0", "## [6.2.0] - 30/12/2026\n\n### Fixed\n- Theirs.\n\n", "# 1\n# 2\n# 3\n# 4\n# 6.2.0: theirs\n")
    git("commit", "-q", "-a", "-m", "theirs", cwd=home)
    git("push", "-q", "origin", "main", cwd=home)
    prs = json.dumps([{"number": 5, "title": "Other", "html_url": "https://x/pull/5", "head": {"ref": "feat/other", "sha": "abc"}},
                      {"number": 6, "title": "This one", "html_url": "https://x/pull/6", "head": {"ref": "feat/mine", "sha": "def"}}])
    dev.gh = lambda *a, ok=True: 'VERSION = "6.3.0"' if "ref=abc" in a[1] else 'VERSION = "6.9.0"' if "ref=def" in a[1] else prs
    got = said_by(lambda: dev.bump("6.3.0", ("Fixed",)))
    check("bump: warns when an open pull request has the version, and says the next free one", got[1] == 0 and "[WARNING] 6.3.0 is taken: pull request https://x/pull/5" in got[0]
          and "Free: 6.4.0" in got[0], got)
    got = said_by(lambda: dev.bump("6.2.0"))
    check("bump: and when main has it", "main is at 6.2.0" in got[0], got)
    git("checkout", "-q", "--", ".", cwd=mine)
    got = said_by(lambda: dev.bump("6.9.0"))
    check("bump: not for this branch's own pull request", "WARNING" not in got[0], got)
    check("renumber: not with files that aren't committed", "Commit first" in str(said_by(dev.renumber)[1]))
    git("checkout", "-q", "--", ".", cwd=mine)
    check("renumber: not to a version that's taken", "6.3.0 is taken" in str(said_by(lambda: dev.renumber("6.3.0"))[1]))
    got = said_by(dev.renumber)

    def text(name):
        with open(os.path.join(mine, name), encoding="utf-8") as f:
            return f.read()
    check("renumber: the next free version in the version file, the badge and the routes, with main merged", got[1] == 0 and dev.version() == "6.4.0"
          and text("README.md") == 'badge/version-6.4.0-blue alt="Version 6.4.0"\n' and text("docs/api-routes.md") == "routes of 6.4.0\n"
          and not git("status", "--porcelain", cwd=mine) and git("merge-base", "HEAD", "origin/main", cwd=mine) == git("rev-parse", "origin/main", cwd=mine), got)
    check("renumber: both changelog parts, this one on top; what it wrote is renumbered, what others wrote isn't", text("CHANGELOG.md") ==
          "# Changelog\n\n## [6.4.0] - 31/12/2026\n\n### Fixed\n- Mine, new in 6.4.0.\n\n## [6.2.0] - 30/12/2026\n\n### Fixed\n- Theirs.\n\n"
          "## [6.1.0] - 01/12/2026\n\n### Fixed\n- Old, as in 6.2.0.\n", text("CHANGELOG.md"))
    check("renumber: code comments too, whole numbers only", text("src/a.py") == "# 1\n# 6.4.0: mine, not 16.2.0 or 6.2.01\n# 3\n# 4\n# 6.2.0: theirs\n", text("src/a.py"))
    check("renumber: with the private email", dev.personal(git("log", "origin/main..HEAD", "--format=%h %ae %ce", "-2", cwd=mine)) == [])

    # release: what stops it, with GitHub made up and git real
    steps, head = [], git("rev-parse", "HEAD", cwd=mine)
    state = {"state": "OPEN", "baseRefName": "main", "isDraft": False, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "number": 6, "title": "T",
             "headRefOid": head, "files": [{"path": "src/version.py"}]}
    was = {k: getattr(dev, k) for k in ("pr_view", "version_at", "ci", "checks", "_main_runs", "release_view", "try_merge", "merge")}
    vars(dev).update(pr_view=lambda pr: dict(state), version_at=lambda sha: "6.4.0", ci=lambda pr: steps.append("ci") or 0, checks=lambda pr: [{"bucket": "pass"}],
                     _main_runs=list, release_view=lambda tag: {}, try_merge=lambda *a: steps.append("try"),
                     merge=lambda d: steps.append("merge") or (_ for _ in ()).throw(SystemExit("MERGED")))
    try:
        got = said_by(lambda: dev.release("6"))
        check("release: waits for the checks, tests the merge, then merges", got[1] == "MERGED" and steps == ["ci", "try", "merge"], (got, steps))
        for v, words in (("6.2.0", "already"), ("6.1.9", "further")):
            steps.clear()
            dev.version_at = lambda sha, v=v: v
            got = said_by(lambda: dev.release("6"))
            check(f"release: {v} isn't released onto 6.2.0, and nothing is waited for", words in str(got[1]) and "renumber" in str(got[1]) and not steps, got)
        check("release: 6.10.0 is newer than 6.9.0", dev.too_low("6.10.0", "6.9.0") == "")
        dev.version_at, dev.ci = lambda sha: "6.4.0", lambda pr: 1
        steps.clear()
        check("release: a failed check stops it", "haven't all passed" in str(said_by(lambda: dev.release("6"))[1]) and not steps)
        dev.ci = lambda pr: 0
        steps.clear()
        looks, naps = [[{"status": "in_progress"}], [{"status": "in_progress"}], [{"status": "completed"}]], []
        dev._main_runs = lambda: looks.pop(0) if len(looks) > 1 else looks[0]
        got = said_by(lambda: dev.release("6", sleep=naps.append))
        check("release: waits for the release before it to be built, then merges", got[1] == "MERGED" and naps == [30, 30]
              and "Waiting for the release before it" in got[0] and steps == ["try", "merge"], (got, naps, steps))
        dev._main_runs = list
        steps.clear()

        def moved(*a):
            put(home, "other.txt", "new on main")
            git("add", "other.txt", cwd=home)
            git("commit", "-q", "-m", "someone else's", cwd=home)
            git("push", "-q", "origin", "main", cwd=home)
        # another session's release has its turn: this one tests and merges nothing until that one is done
        other = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {os.path.dirname(dev.__file__)!r}); import dev\n"
                                  f"dev.main_checkout = lambda: {dev.main_checkout()!r}\n"
                                  "with dev.turn('release 5'):\n    print('has it', flush=True); input()\n"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        other.stdout.readline()
        before_it = []

        def until(s):
            before_it.append(list(steps))
            if len(before_it) == 2:
                other.communicate("\n")
        got = said_by(lambda: dev.release("6", sleep=until))
        check("release: waits for the session whose turn it is, says which, then tests and merges", before_it == [[], []] and steps == ["try", "merge"]
              and "after release 5" in got[0] and got[1] == "MERGED", (before_it, steps, got))
        steps.clear()
        got = said_by(lambda: dev.release("6", sleep=lambda s: (_ for _ in ()).throw(AssertionError("waited"))))
        check("release: one that stopped doesn't keep its turn", got[1] == "MERGED", got)
        steps.clear()
        dev.try_merge = moved
        got = said_by(lambda: dev.release("6"))
        check("release: main moved while it was tested: not merged", "main moved" in str(got[1]) and not steps, got)

        # the merge with the newest main, really made: the checkout's own dev.py is a stand-in that says how it was called
        dev.try_merge = was["try_merge"]
        put(home, "scripts/dev.py", "import os, sys\nprint(*sys.argv[1:], os.path.isfile('other.txt'), open('src/version.py').read(), file=open(r'" + order + "', 'a'))\n"
            "sys.exit(os.path.isfile('src/bad.py'))\n")
        git("add", "scripts/dev.py", cwd=home)
        git("commit", "-q", "-m", "tool", cwd=home)
        git("push", "-q", "origin", "main", cwd=home)
        git("push", "-q", "origin", "HEAD:refs/pull/6/head", cwd=mine)
        before = len(git("worktree", "list", cwd=home).splitlines())
        got = said_by(lambda: dev.try_merge("6", head, dev.newest_main()))
        with open(order) as f:
            ran = f.read()
        check("release: the tests run on the two merged", ran.startswith('check True VERSION = "6.4.0"') and isinstance(got[0], str) and got[1] is None, (ran, got))
        put(mine, "src/bad.py", "")
        git("add", ".", cwd=mine)
        git("commit", "-q", "-m", "bad", cwd=mine)
        git("push", "-q", "origin", "HEAD:refs/pull/7/head", cwd=mine)
        got = said_by(lambda: dev.try_merge("7", git("rev-parse", "HEAD", cwd=mine), dev.newest_main()))
        check("release: not merged when they fail together", "check fails" in str(got[1]), got)
        # a browser test that changed, and nothing in web/: the screens are built first, in that checkout
        git("rm", "-q", "src/bad.py", cwd=mine)
        put(mine, "tests/test_page.py", "from playwright.sync_api import sync_playwright\n")
        git("add", ".", cwd=mine)
        git("commit", "-q", "-m", "page", cwd=mine)
        git("push", "-q", "origin", "HEAD:refs/pull/8/head", cwd=mine)
        real_build, built = dev.build_screens, []
        dev.build_screens = lambda path: built.append(os.path.isfile(os.path.join(path, "tests", "test_page.py")))
        os.remove(order)
        try:
            got = said_by(lambda: dev.try_merge("8", git("rev-parse", "HEAD", cwd=mine), dev.newest_main()))
        finally:
            dev.build_screens = real_build
        with open(order) as f:
            ran = f.read()
        check("release: the screens are built for browser tests, which then run", built == [True] and got[1] is None
              and "test --exact --skip-missing" in ran and "test_page.py" in ran, (built, ran, got))
        check("release: its checkout is gone again", len(git("worktree", "list", cwd=home).splitlines()) == before)
        got = said_by(lambda: dev.try_merge("6", git("rev-parse", "origin/main", cwd=home), dev.newest_main()))
        check("release: nothing to test again when the newest main is in it", "exactly this" in got[0], got)
    finally:
        vars(dev).update(was)
    git("reset", "-q", "--hard", "HEAD~1", cwd=home)
    real_main, dev.main_checkout = dev.main_checkout, lambda: home
    check("the main checkout behind origin/main is said", "lacks 1 commits" in dev.behind(), dev.behind())
    git("reset", "-q", "--hard", "origin/main", cwd=home)
    check("and not when it isn't", dev.behind() == "")
    # update: main gets a changed file and one that's ignored here
    put(home, "web/a.ts", "newer")
    put(home, "src/temp/x.txt", "theirs")
    git("add", "-f", "web/a.ts", "src/temp/x.txt", cwd=home)
    git("commit", "-q", "-m", "newer", cwd=home)
    git("push", "-q", "origin", "main", cwd=home)
    git("reset", "-q", "--hard", "HEAD~1", cwd=home)
    old = git("rev-parse", "HEAD", cwd=home)
    for name in ("web/a.ts", "src/temp/x.txt"):
        put(home, name, "mine")
        got = said_by(dev.update)
        with open(os.path.join(home, name), encoding="utf-8") as f:
            check(f"update: {name}, not committed, stops it and stays", "failed" in str(got[1]) and f.read() == "mine"
                  and git("rev-parse", "HEAD", cwd=home) == old, got)
        git("checkout", "-q", "--", "web/a.ts", cwd=home)
    os.remove(os.path.join(home, "src", "temp", "x.txt"))
    git("checkout", "-q", "-b", "other", cwd=home)
    got = said_by(dev.update)
    check("update: not on another branch", "is on other, not main" in str(got[1]) and git("rev-parse", "HEAD", cwd=home) == old, got)
    git("checkout", "-q", "main", cwd=home)
    put(home, "mine.txt", "not in the way")
    got = said_by(dev.update)
    check("update: the main checkout is at GitHub's main, other files left alone", got[1] == 0 and "1 new commits" in got[0] and dev.behind() == ""
          and os.path.isfile(os.path.join(home, "mine.txt")), got)
    check("update: again changes nothing", "already at" in said_by(dev.update)[0])
    dev.main_checkout = real_main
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

# the lock: a second session waits for the first, and what the first starts doesn't wait for it
lock_dir = tempfile.mkdtemp(prefix="vc_lock_")
os.makedirs(os.path.join(lock_dir, ".git"))
held_before = os.environ.pop(dev.HELD, None)
real_main, dev.main_checkout = dev.main_checkout, lambda: lock_dir
HOLD = (f"import sys, os; sys.path.insert(0, {os.path.dirname(dev.__file__)!r}); import dev; dev.main_checkout = lambda: {lock_dir!r}\n"
        "with dev.alone('bench x'):\n    print('has it', flush=True); input()\n")
try:
    other = subprocess.Popen([sys.executable, "-c", HOLD], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    other.stdout.readline()
    naps = []

    def nap(s):
        naps.append(s)
        if len(naps) == 3:
            other.communicate("\n")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), dev.alone("tests", nap):
        inside = bool(os.environ.get(dev.HELD))
        with dev.alone("one inside"):
            pass
    check("heavy work waits for the session that has the PC, and says which", len(naps) == 3 and "Waiting for bench x" in buf.getvalue(), (naps, buf.getvalue()))
    check("what it starts itself doesn't wait for it, and it lets go after", inside and dev.HELD not in os.environ)
    other = subprocess.Popen([sys.executable, "-c", HOLD], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    other.stdout.readline()
    other.kill()
    other.wait()
    # a short run goes beside heavy work, one at a time, but not beside a bench
    def hold(text):
        p = subprocess.Popen([sys.executable, "-c", HOLD.replace("dev.alone('bench x')", text)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        p.stdout.readline()
        return p

    def waits(letting_go, short=True):
        """How often it had to wait; letting_go ends the session it waits for."""
        n = []
        with contextlib.redirect_stdout(io.StringIO()), dev.alone("mine", lambda s: n.append(s) or letting_go.communicate("\n"), short=short):
            pass
        return len(n)
    bench = hold("dev.alone('bench x')")
    check("a short run waits for a bench", waits(bench) == 1)
    long = hold("dev.alone('40 test files')")
    check("a short run goes beside other heavy work", waits(long) == 0)
    first = hold("dev.alone('1 test files', short=True)")
    check("and a second short one waits for the first", waits(first) == 1)
    check("a long one still waits", waits(long, short=False) == 1)
    with dev.alone("after a crash", lambda s: naps.append("waited") or time.sleep(0.2)):
        check("a session that was stopped doesn't keep it", naps.count("waited") < 25)
finally:
    dev.main_checkout = real_main
    if held_before:
        os.environ[dev.HELD] = held_before
    shutil.rmtree(lock_dir, ignore_errors=True)

p = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {os.path.dirname(dev.__file__)!r}); import dev, os, subprocess; dev.go_low()\n"
                    "code = 'import ctypes; k = ctypes.WinDLL(\"kernel32\"); k.GetCurrentProcess.restype = ctypes.c_void_p; "
                    "k.GetPriorityClass.argtypes = [ctypes.c_void_p]; print(k.GetPriorityClass(k.GetCurrentProcess()))' if os.name == 'nt' else 'import os; print(os.nice(0))'\n"
                    "print(subprocess.run([sys.executable, '-c', code], capture_output=True, text=True).stdout.strip(), os.environ['CLIPRADAR_TIME_SLACK'])"],
                   capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "CLIPRADAR_TIME_SLACK"})
check("--low: what it starts only gets what nothing else wants, and timed tests get longer", p.stdout.split() == ["64" if os.name == "nt" else "19", "3"], p.stdout + p.stderr)

# web: a failed unit test doesn't stop the build; a failed build says the screens are old
box = tempfile.mkdtemp(prefix="vc_web_")
os.makedirs(os.path.join(box, "web"))
os.makedirs(os.path.join(box, "src", "web"))
open(os.path.join(box, "src", "web", "index.html"), "w").close()
ran, failing = [], "vitest"


def fake(cmd, **k):
    ran.append(cmd)
    return subprocess.CompletedProcess(cmd, int(failing in cmd), "", "")


real_run, dev.ROOT, dev.alone, real_alone = dev.subprocess.run, box, lambda what: contextlib.nullcontext(), dev.alone
try:
    dev.subprocess.run = fake
    got = said_by(dev.web)
    check("web: still builds when a unit test fails, and still fails", got[1] == 1 and ran[-1] == "npm run build" and "OLD SCREENS" not in got[0]
          and "src/web is this code" in got[0], got)
    failing = "build"
    got = said_by(dev.web)
    check("web: a failed build says the screens are old, and from when", got[1] == 1 and "[OLD SCREENS]" in got[0] and time.strftime("%d/%m") in got[0], got)
finally:
    dev.subprocess.run, dev.ROOT, dev.alone = real_run, real_root, real_alone
    shutil.rmtree(box, ignore_errors=True)

# bench: alternating pairs, each with its own version's modules
box = tempfile.mkdtemp(prefix="vc_bench_")
for name, secs in (("a", 2.0), ("b", 1.0)):
    put(box, f"{name}/src/thing.py", f"SECS = {secs}\n")
put(box, "time.py", "import thing, sys\nopen(sys.argv[1], 'a').write(str(thing.SECS)[0])\nseconds = thing.SECS\n")
put(box, "wrong.py", f"import sys; sys.path.insert(0, {os.path.join(box, 'a', 'src')!r})\nimport thing\n")
order = os.path.join(box, "order.txt")
real_alone, dev.alone = dev.alone, lambda what: contextlib.nullcontext()
try:
    got = said_by(lambda: dev.bench(os.path.join(box, "a"), os.path.join(box, "b"), os.path.join(box, "time.py"), [order], 3))
    with open(order) as f:
        ran = f.read()
    check("bench: one uncounted run each, then pairs that take turns going first", got[1] == 0 and ran == "21" + "21" + "12" + "21", (ran, got))
    check("bench: median, range and the change in each pair", "2.00 s (from 2.00 to 2.00)" in got[0] and "1.00 s (from 1.00 to 1.00)" in got[0]
          and "-50.0%" in got[0] and "don't agree" not in got[0], got[0])
    got = said_by(lambda: dev.bench(os.path.join(box, "a"), os.path.join(box, "b"), os.path.join(box, "wrong.py"), [], 3))
    check("bench: a script that brings another version's modules is refused", "another version's modules" in str(got[1]), got)
finally:
    dev.alone = real_alone
    shutil.rmtree(box, ignore_errors=True)

# facecams: where two versions' boxes differ
import facecam_check as fcheck  # noqa: E402
still = [{"t": 0.0, "rects": [[0.0, 0.7, 0.2, 0.3]]}]
later = [{"t": 0.0, "rects": [[0.0, 0.7, 0.2, 0.3]]}, {"t": 6.0, "rects": [[0.5, 0.0, 0.2, 0.3]]}]
glides = [{"t": 0.0, "rects": [[0.0, 0.7, 0.2, 0.3]], "moves": [[[0.0, 0.0, 0.7], [10.0, 0.4, 0.7]]]}]
check("facecams: the same boxes are the same, also a few pixels off", fcheck.changed(still, [{"t": 0.0, "rects": [[0.003, 0.7, 0.2, 0.3]]}], 10) == [])
check("facecams: only from where one moved", fcheck.changed(still, later, 10) == [6, 7, 8, 9])
check("facecams: a box found by one version only is a change, as is one that glides", fcheck.changed(still, [], 3) == [0, 1, 2]
      and fcheck.boxes_at(glides, 5.0) == [[0.2, 0.7, 0.2, 0.3]] and fcheck.changed(still, glides, 4) == [1, 2, 3])
box = tempfile.mkdtemp(prefix="vc_clips_")
for name in ("live_ana_1", "live_bo_2"):
    for n in range(4):
        put(box, f"{name}/moments/moment_{n:04d}.mp4", "x")
        os.utime(os.path.join(box, name, "moments", f"moment_{n:04d}.mp4"), (1, 1))
    put(box, f"{name}/moments.json", json.dumps({"v": 1, "moments": [{"id": n, "start": n, "end": n + 9} for n in range(5)]}))
put(box, "live_ana_1/moments/moment_0001.mp4", "being written")
got = fcheck.clips(box, 5, 9, time.time())
check("facecams: the clips that are there, not one still being written", sorted((c["who"], c["start"]) for c in got)
      == [("ana", 0.0), ("ana", 2.0), ("ana", 3.0), ("bo", 0.0), ("bo", 1.0), ("bo", 2.0), ("bo", 3.0)] and len(fcheck.clips(box, 1, 2, time.time())) == 2, got)
check("facecams: no hand-checked clips where there's no folder of them", fcheck.checked(box) == [])
put(box, "clips.json", json.dumps([{"video": "a.mp4", "start": 5, "end": 15, "who": "ana", "stream": "s", "right": [[0.0, 0.7, 0.2, 0.3]]}]))
one = fcheck.checked(box)[0]
check("facecams: a hand-checked clip is right with a box on each webcam and no other, at its middle",
      one["video"] == os.path.join(box, "a.mp4") and fcheck.right(dict(one, segs=still)) and not fcheck.right(dict(one, segs=later[1:]))
      and not fcheck.right(dict(one, segs=[{"t": 0.0, "rects": [[0.0, 0.7, 0.2, 0.3], [0.5, 0.0, 0.2, 0.3]]}])) and not fcheck.right(dict(one, segs=[]))
      and not fcheck.right(one) and fcheck.right(dict(one, segs=[{"t": 0.0, "rects": [[0.0, 0.7, 0.2, 0.29]]}])))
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


# 1/1/2027: timings reads the newest passing runs and says how long a round, each job and the slowest steps take
def times_gh(*a, ok=True):
    path = a[1]
    if "/workflows/build.yml/runs?" in path:
        return json.dumps({"workflow_runs": [{"id": 1, "run_attempt": 1, "run_started_at": "2027-01-01T00:00:00Z"},
                                             {"id": 2, "run_attempt": 2, "run_started_at": "2027-01-01T01:00:00Z"}]})
    h = 0 if "/runs/1/" in path else 1
    step = lambda n, m: {"name": n, "conclusion": "success", "started_at": f"2027-01-01T0{h}:00:00Z", "completed_at": f"2027-01-01T0{h}:{m:02d}:00Z"}
    return json.dumps({"jobs": [
        {"name": "gate", "conclusion": "success", "started_at": f"2027-01-01T0{h}:00:00Z", "completed_at": f"2027-01-01T0{h}:00:30Z", "steps": []},
        {"name": "e2e", "conclusion": "success", "started_at": f"2027-01-01T0{h}:00:00Z", "completed_at": f"2027-01-01T0{h}:{16 + h * 2}:00Z",
         "steps": [step("End-to-end test", 12 + h * 2)]},
        {"name": "checks", "conclusion": "success", "started_at": f"2027-01-01T0{h}:00:00Z", "completed_at": f"2027-01-01T0{h}:10:00Z",
         "steps": [step("Unit tests", 9)]}]})


real_gh, dev.gh = dev.gh, times_gh
got = said_by(lambda: dev.timings(7))
dev.gh = real_gh
check("timings: the round, the longest job first, and the slowest steps", got[1] == 0 and "A round of checks: 17.0 min" in got[0]
      and got[0].index("17.0  e2e") < got[0].index("10.0  checks") and "13.0  e2e: End-to-end test" in got[0], got)


print("PASSED" if not failures else f"FAILED: {', '.join(failures)}")
sys.exit(1 if failures else 0)
