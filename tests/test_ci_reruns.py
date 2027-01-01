"""
CI that doesn't fail on flukes (6.12.2):
  - scripts/ci_tests.py runs a test file that fails once more by itself; only a second failure fails the job, and
    the log, its warnings and the job summary name every file that passed on the re-run
  - a file that fails twice fails the job, and the files after it still run
  - tests/ci_slack.py: time limits as written without CLIPRADAR_TIME_SLACK (the owner's PC), × it in CI, never tighter
  - the checks job runs its unit tests through the runner, and the test jobs set the slack
  - 1/1/2027: every render, app and upload part runs its files through the runner too, the end-to-end test has a job of
    its own that the release waits for, and the installed packages are cached without weakening any check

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

# 7. 1/1/2027: the render parts go through the runner, nothing is left out, and the end-to-end test is a job of its own
import yaml  # noqa: E402

jobs = yaml.safe_load(wf)["jobs"]
render = jobs["render"]
parts = render["strategy"]["matrix"]["include"]
runs = [s["run"] for s in render["steps"] if "run" in s]
check("each render part runs its files with scripts/ci_tests.py", len(runs) == 1 and "python scripts/ci_tests.py ${{ matrix.tests }}" in runs[0], runs)
check("... and no render step runs a test file outside it", not any(re.search(r"^\s*python tests/", r, re.M) for r in runs), runs)
named = [t for p in parts for t in p["tests"].split()]
check("every part names only test files that exist", all(os.path.isfile(os.path.join(ROOT, t)) for t in named),
      [t for t in named if not os.path.isfile(os.path.join(ROOT, t))])
check("no test file is in two parts", len(named) == len(set(named)), sorted({t for t in named if named.count(t) > 1}))
check("the media and upload tests are split in halves, the UI smoke test is in app",
      {p["part"] for p in parts} == {"media-1", "media-2", "app", "uploads-1", "uploads-2"}
      and "tests/test_ui.py" in next(p for p in parts if p["part"] == "app")["tests"].split())
check("Vitest runs in one part only", render["steps"][1].get("with", {}).get("web-tests") == "${{ matrix.part == 'app' }}", render["steps"][1])
e2e = jobs.get("e2e", {})
e2e_runs = "\n".join(s.get("run", "") for s in e2e.get("steps", []))
check("the end-to-end test has a job of its own, skipped like the render tests", "python tests/e2e.py" in e2e_runs
      and e2e.get("if") == render["if"], e2e.get("if"))
check("... built the same way as the packaged app", {"uses": "./.github/actions/build-exe"} in e2e.get("steps", [])
      and {"uses": "./.github/actions/build-exe"} in jobs["build"]["steps"])
check("... and no longer in the build job", "tests/e2e.py" not in "\n".join(s.get("run", "") for s in jobs["build"]["steps"]))
rel = jobs["release"]
check("the release waits for the end-to-end test, and needs it passed unless the pull request tested it",
      "e2e" in rel["needs"] and "needs.e2e.result == 'success' || (needs.e2e.result == 'skipped' && needs.gate.outputs.tested == 'true')" in rel["if"])
setup = yaml.safe_load(open(os.path.join(ROOT, ".github", "actions", "setup", "action.yml"), encoding="utf-8"))["runs"]["steps"]
names = [s.get("name") or s.get("id") or s.get("uses") for s in setup]
dml = next(s for s in setup if s.get("name") == "ONNX Runtime has DirectML")
check("restored packages are still checked for DirectML", "if" not in dml and "DmlExecutionProvider" in dml["run"], dml)
save = next(s for s in setup if str(s.get("uses", "")).startswith("actions/cache/save"))
check("the packages are saved right after they're installed, before a job changes them",
      names.index("Save the packages for the next jobs") == names.index("ONNX Runtime with DirectML") + 1 and save.get("if"), names)

print("PASSED" if not failures else "FAILED: " + ", ".join(failures))
sys.exit(1 if failures else 0)
