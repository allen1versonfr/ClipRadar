# Working on Clip Radar

- UI design rules are in `DESIGN.md`. In particular: **every setting whose effect isn't obvious gets a hover explanation**
  (`Seg` option hints, `<Help>`, `<Tip>` in `web/src/components/Tip.tsx`); add or update one whenever a setting is added
  or changed.
- Each update bumps `src/version.py`, the README badge and `CHANGELOG.md` (Keep a Changelog), with tests for what changed.
  A big change also gets a line in the README's Timeline, and a plan that ships leaves its What's next.
- **Nothing private in the repo:** no real names, email addresses, user folders, the owner's
  TikTok or YouTube accounts, or keys (their GitHub name is fine).
  Commit with a `noreply` address.
- **Always merge and release, without asking.** Once a pull request's CI is green and it has no conflicts, mark it
  ready, squash-merge it into `main` and let the release publish (the build workflow releases a new
  `src/version.py` version on its own). Then check the release job finished and the release is on the Releases page.
  The owner doesn't want to be asked or reminded about this.
- **Turn on Auto-fix for every pull request you open** (`mcp__ccd_pr__set_monitor`, `auto_fix: true`), right after
  opening it, then fix CI failures, conflicts and review comments as they come in. If the app refuses, say so once and
  carry on; the owner turns it on from the pull request's row.
- **`python scripts/dev.py`** does what every session repeats: `tree` (a new checkout), `test`, `web`, `bump`, `check`
  (before a push), `ci PR`, `release PR` (once it may be released), `lab SCRIPT` (try a bug on a throwaway app with made-up
  uploads) and `export VIDEO`. Use it instead of writing those steps again; add a command only for something repeated often.
- **Running tests on the owner's PC.** A worktree has no `tools` folder, so put the main checkout's on the PATH before
  running tests that need FFmpeg, ffprobe, yt-dlp or TwitchDownloaderCLI: in PowerShell
  `$env:PATH = "$env:USERPROFILE\code\vodclipper\tools;$env:PATH"`, in Git Bash
  `export PATH="$HOME/code/vodclipper/tools:$PATH"`. The main Python (`python`) has Playwright 1.65.2 with
  Chromium and `tzdata`, so browser tests (`tests/test_web_*.py`, after `cd web && npm run build`) and the schedule and
  poster tests run here; don't report them as skipped or failing for a missing tool.
- **New code is Python by default.** Python decides what to do; native programs (FFmpeg, whisper.cpp, ONNX Runtime)
  do the heavy work. Write a new piece in Rust or C++ only when all of these hold: it does heavy work on video, sound
  or the graphics card that no existing native library already does; a measurement shows Python itself is the
  bottleneck, not the work it hands off; a prototype halves that cost on the same inputs; and it's a small, separate
  piece with a clear boundary, built in CI and shipped inside the Setup build (the owner installs no compiler or
  runtime). Keep the Python path as the fallback until the native one is measured. Details:
  `docs/plans/background-clipping.md` §8.
