---
name: gaming-audit
description: Measure what Clip Radar costs a game running beside it on this PC (the owner's Windows machine), write up the results and open a PR. Use when asked to "run the gaming audit", "test it with a game", or to find out whether Clip Radar makes games stutter.
---

# Gaming audit on this PC

The goal is phase 1 of `docs/plans/background-clipping.md`: the budget table in its §2 filled in, and each source in
its §3.1 ranked by what it does to a game's frames. Read §2 and §3 first. Don't change app code in this session.

## 1. Before you start

- **Ask the owner when.** The whole set takes about 8 hours and nobody can use the PC meanwhile. PresentMon needs
  administrator rights, so they may have to approve a Windows prompt.
- Clip Radar must be idle. The scripts refuse to start while it's live, rendering, listening or working on a video.
  Targets left switched on can start a recording halfway through: ask the owner to switch them off for the run.
- `python scripts/bench_whisper.py`, renders and other heavy programs must not run beside a measured run.
- PresentMon goes in `gaming_runs/presentmon/`. Download it only with the owner's yes, from GameTechDev/PresentMon's
  releases on GitHub, and check its SHA-256 against the one GitHub lists.
- Try everything for a minute first (`--seconds 60`, `--times 2`), and check that `frames` aren't empty.

## 2. The runs

Every run gets its own folder under `gaming_runs/` (gitignored). Three of each, median kept, the same scene and the
same graphics settings throughout. `GAME` is the game's .exe name, `PM` the path to PresentMon, and `VIDEO` a recorded
stream.

| Run | Command |
|---|---|
| 1. The game alone | `python scripts/bench_gaming.py record --out gaming_runs/1a --seconds 1200 --game GAME --presentmon PM` |
| 2. Recording, no moments | `python scripts/bench_replay.py VIDEO --out gaming_runs/2a --seconds 1200 --moments none --game GAME --presentmon PM` |
| 3. With moments | the same, without `--moments none`, and with `--render` |
| 4. Gaming mode | as 3, with the hold from phase 2 in the version being tested |
| 5. One source at a time | `python scripts/bench_sources.py SOURCE VIDEO --out gaming_runs/5-SOURCE --game GAME --presentmon PM` |

- Take turns (1, 2, 3, 1, 2, 3), so a PC that warms up doesn't count against the last kind.
- Run 5's sources: `title`, `render`, `cpudecode`, `eraser`, `reading`, `probe`. `title` takes `--model`.
- Run 5 can't open Clip Radar's window or post a clip. Record those with `bench_gaming.py record` and do them by hand.
- Games: Cyberpunk 2077's built-in benchmark for the card. Assetto Corsa is the first to try for the CPU.

`python scripts/bench_gaming.py report gaming_runs/3a --alone gaming_runs/1a` compares a run with the game alone.

## 3. Read the results

- A spike counts against a source only when it's there in run 5 and not in run 1. Games stutter by themselves.
- If the three runs of one kind differ by more than the budget they're judged on, the result is "can't tell".
- `sources.json` has when each go started and ended, on the same clock as the frames.

## 4. Write it up and finish

`docs/audits/gaming-<YYYY-MM-DD>.md`, in the style of the other audits: the machine, driver, games and settings; the
§2 table with measured, pass or fail; §3.1's table with real numbers; the sources ranked; what couldn't be measured and
why. No user folders, names or email addresses: `tests/test_docs_private.py` checks.

Branch `audit/gaming-<date>`, commit only the write-up, open a PR, and tell the owner the three worst sources and which
fix from §5 comes first.
