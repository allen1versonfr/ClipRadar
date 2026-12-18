"""
Run test files one after another, each in its own Python, and run a file that fails once more by itself (6.12.2).
Only a second failure counts. A fluke (a dropped connection to a test server, a slow shared runner) no longer
fails the job, and a file that fails twice still does. Every re-run is named in the log, as a warning on the run
and in the job summary, so a file that keeps needing one stays visible.

  python scripts/ci_tests.py tests/test_a.py tests/test_b.py ...

Each file's output goes straight to the log as it runs. Every file runs, even after one has failed twice, so
one run shows every file that fails. Exit code 1 when any file failed twice.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time


def run(path: str) -> tuple[int, float]:
    t0 = time.monotonic()
    code = subprocess.call([sys.executable, path])
    return code, time.monotonic() - t0


def main(files: list[str]) -> int:
    if not files:
        print("usage: python scripts/ci_tests.py tests/test_a.py ...")
        return 2
    rerun_ok: list[str] = []
    failed: list[str] = []
    for f in files:
        print(f"::group::{f}", flush=True)
        code, took = run(f)
        print("::endgroup::", flush=True)
        if code == 0:
            print(f"[ok] {f} ({took:.0f} s)", flush=True)
            continue
        print(f"[failed once] {f} (exit {code} after {took:.0f} s): running it again by itself", flush=True)
        print(f"::group::{f} (again)", flush=True)
        code2, took2 = run(f)
        print("::endgroup::", flush=True)
        if code2 == 0:
            rerun_ok.append(f)
            print(f"[ok on the re-run] {f} ({took2:.0f} s)", flush=True)
            print(f"::warning title=Passed on the re-run::{f} failed once (exit {code}) and passed when run again by itself", flush=True)
        else:
            failed.append(f)
            print(f"[FAILED twice] {f} (exit {code}, then {code2})", flush=True)
            print(f"::error title=Failed twice::{f} failed, and failed again when run by itself", flush=True)
    lines = [f"{len(files)} test files: {len(files) - len(rerun_ok) - len(failed)} passed the first time, "
             f"{len(rerun_ok)} passed on the re-run, {len(failed)} failed twice."]
    lines += [f"- passed on the re-run: `{f}`" for f in rerun_ok]
    lines += [f"- failed twice: `{f}`" for f in failed]
    print("\n".join(lines), flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("### Unit tests\n\n" + "\n".join(lines) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
