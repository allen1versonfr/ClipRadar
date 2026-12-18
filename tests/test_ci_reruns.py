"""
CI that doesn't fail on flukes (6.12.2):
  - scripts/ci_tests.py runs a test file that fails once more by itself; only a second failure fails the job, and
    the log, its warnings and the job summary name every file that passed on the re-run
  - a file that fails twice fails the job, and the files after it still run
  - tests/ci_slack.py: time limits as written without CLIPRADAR_TIME_SLACK (the owner's PC), × it in CI, never tighter
  - the checks job runs its unit tests through the runner, and the test jobs set the slack

  python tests/test_ci_reruns.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
failures: list[str] = []


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FAIL'}] {name}" + ("" if ok else f"  -> {detail}"))
    if not ok:
        failures.append(name)


tmp = tempfile.mkdtemp(prefix="vc_reruns_")


def script(name: str, body: str) -> str:
    p = os.path.join(tmp, name)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(body)
    return p


good = script("t_good.py", "print('fine')\n")
# fails the first time only: a fluke
flaky = script("t_flaky.py", "import os, sys\nm = __file__ + '.ran'\nif not os.path.exists(m):\n"
               "    open(m, 'w').close(); print('dropped connection'); sys.exit(1)\nprint('fine now')\n")
broken = script("t_broken.py", "import sys\nprint('really broken'); sys.exit(3)\n")
after = script("t_after.py", "print('ran after the broken one')\n")
runner = os.path.join(ROOT, "scripts", "ci_tests.py")


def run(*files: str) -> tuple[int, str, str]:
    summary = os.path.join(tmp, f"summary_{len(os.listdir(tmp))}.md")
    env = dict(os.environ, GITHUB_STEP_SUMMARY=summary)
    p = subprocess.run([sys.executable, runner, *files], capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    return p.returncode, p.stdout, open(summary, encoding="utf-8").read() if os.path.exists(summary) else ""


# 1. all pass
code, out, summ = run(good, good)
check("every file passing: the job passes", code == 0, out)
check("... and nothing is run twice", out.count("fine") == 2 and "again" not in out, out)

# 2. a fluke: failed once, passed by itself
code, out, summ = run(good, flaky, good)
check("a file that fails once and passes when run again doesn't fail the job", code == 0, out)
check("... the log says it plainly", f"[ok on the re-run] {flaky}" in out
      and f"::warning title=Passed on the re-run::{flaky} failed once (exit 1)" in out, out)
check("... the first run's output is kept, then the re-run's", out.index("dropped connection") < out.index("fine now"), out)
check("... and the job summary names it", f"passed on the re-run: `{flaky}`" in summ and "1 passed on the re-run" in summ, summ)

# 3. failed twice: the job fails, the files after it still run
code, out, summ = run(good, broken, after)
check("a file that fails twice fails the job", code == 1, (code, out))
check("... it is run exactly twice", out.count("really broken") == 2, out)
check("... named as failed twice, never as a re-run pass", f"::error title=Failed twice::{broken}" in out
      and "ok on the re-run" not in out and f"failed twice: `{broken}`" in summ, out)
check("... and the files after it still run", "ran after the broken one" in out, out)

# 4. no files is a mistake, not a pass
code, out, _ = run()
check("given no files it fails", code == 2, (code, out))

# 5. the slack
sl = [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from ci_slack import limit; print(limit(100))", HERE]
for env_val, want in ((None, "100.0"), ("3", "300.0"), ("0.5", "100.0"), ("", "100.0"), ("x", "100.0")):
    env = {k: v for k, v in os.environ.items() if k != "CLIPRADAR_TIME_SLACK"}
    if env_val is not None:
        env["CLIPRADAR_TIME_SLACK"] = env_val
    got = subprocess.run(sl, capture_output=True, text=True, env=env).stdout.strip()
    check(f"limit(100) with CLIPRADAR_TIME_SLACK={env_val!r} is {want}", got == want, got)

# 6. the workflow: the checks job's unit tests go through the runner, and test jobs get the slack
wf = open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8").read()
checks = wf[wf.index("\n  checks:"):wf.index("\n  render:")]
unit = checks[checks.index("- name: Unit tests"):]
check("the checks job runs its unit tests with scripts/ci_tests.py", "python scripts/ci_tests.py" in unit, unit[:400])
check("... every one of them (no file run outside it)", not re.search(r"^\s*python tests/", unit, re.M), unit[:400])
check("... this test among them", "tests/test_ci_reruns.py" in unit)
check("the checks and render jobs give timing limits CI's room", checks.count('CLIPRADAR_TIME_SLACK: "3"') == 1
      and wf[wf.index("\n  render:"):wf.index("\n  build:")].count('CLIPRADAR_TIME_SLACK: "3"') == 1)
check("the build and release jobs don't", 'CLIPRADAR_TIME_SLACK' not in wf[wf.index("\n  build:"):])

print("PASSED" if not failures else "FAILED: " + ", ".join(failures))
sys.exit(1 if failures else 0)
