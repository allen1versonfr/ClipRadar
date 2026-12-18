# Clipping in the background while gaming: plan

The goal: Clip Radar clips a live stream while the owner plays a game on the same PC, and the game doesn't notice.
Moments are still found and saved, and the clips are finished, either during the game where that costs the game
nothing, or right after it.

This replaces a December 2026 draft, "Rust/C++ Architecture & Performance Optimization Roadmap". That draft wanted
the infrastructure moved to Rust and the media work to C++. §1 says why this plan doesn't, and what it keeps from it.
It builds on the [efficiency audit plan](efficiency-audit.md) (#47) and its
[measured results](../audits/efficiency-audit-2026-11-08.md). Read [`README.md`](README.md) in this folder first.

**Target machine:** the owner's PC. Ryzen 5 5600X (6 cores, 12 threads), RX 7600 XT. Whisper runs on the card
through whisper.cpp over Vulkan (`whispercpp.py`) or on the CPU through faster-whisper. Encoding uses AMF.
Line numbers are from 6.12.1 and will drift; search for the function names.

## 1. Why not the Rust and C++ rewrite

**The slow work already runs in native code.** Clip Radar's heavy work is FFmpeg (C), whisper.cpp (C++),
faster-whisper (CTranslate2, C++) and ONNX Runtime (C++). Python starts them and passes the results along. The
measurements say the same:

| From the 2026-11-08 audit | Number |
|---|---|
| Per title, time not inside Whisper | 0.18 s |
| Idle app, CPU | 0.0% average over 60 s |
| A week of real use: titles, Whisper on the card | 329 min |
| A week: captions heard again on the CPU | 188 min (fixed since: "Captions are heard ahead") |
| A week: Twitch download rewritten to MP4 | 47 min (fixed since: kept as MPEG-TS) |
| A week: encoding | 37 min |
| A week: everything else together | under 15 min |

Moving the Python to Rust would speed up the "under 15 min" row and leave the rows above it as they are.

**Much of the draft already exists:**

| Draft asks for | Already in Clip Radar |
|---|---|
| SQLite with WAL, migrations, backups | The ledger, `src/ledger.py` (6.1.0) |
| Durable task queue, interrupted-clip recovery | `queue.json`, the render queue's restart rules, resuming recordings after a restart (6.3.0) |
| Hardware encoder detection and fallback | AMF, NVENC and the CPU, with a fallback when the card fails (`render.py`) |
| Unloading models when idle | `WHISPER_IDLE` (`whisper.py`): released after 10 minutes |
| Background work at a lower priority | Keep the PC responsive (5.4.2), `render_queue.background_priority` |
| Knowing a game is running | `gpu.game_up()` (6.1.1) |
| Holding heavy work during a game | Gaming mode (6.6.0), `render_queue._gaming_mode` |
| Fewer CPU threads with a game in front | 6.6.1, `RESPONSIVE_CPU_THREADS` in `render.py` |
| Model threads that don't spin | `audio_events.Scanner`: `allow_spinning` off |

**What a rewrite would cost.** `src/` holds about 49,000 lines of Python. A Rust core and a C++ media engine add
two toolchains to the build, a process boundary or a binding layer between languages, and native crashes that the
current error handling can't catch. Every recovery path (recordings, the queue, uploads) would need re-testing.
All of that would be for one PC whose bottleneck isn't Python.

**Out of scope here:** macOS, Intel Quick Sync, VideoToolbox, lower-end PCs, 72-hour runs, and percentage targets
("25–50% less CPU") set without a baseline.

**Kept from the draft:** benchmark before and after every change; don't assume Python is the problem; one policy
that decides what runs while the PC is busy (§4, in Python, inside today's queues); keep the old path until the new
one is measured; the packaging rules (one Setup `.exe`, the updater untouched).

### The rule for native code

A part of Clip Radar moves to Rust or C++ only when all three hold:

1. The gaming benchmark (§3) shows it among the three largest costs to the game.
2. A prototype, measured on the same inputs, costs at least half as much on that measure.
3. It ships inside the existing Setup build. The owner never installs a compiler or a runtime.

Nothing meets the first condition today. The rule stays so the question can be answered with numbers later.

## 2. Budgets

The measure that matters is the game, not Clip Radar's CPU percentage. These are set before phase 1 measures
anything, so the benchmark can't grade itself. Measured with a game in front and Clip Radar clipping one live
stream (a replayed session, §3):

| Measure | Budget |
|---|---|
| Game's average FPS | within 3% of the game alone |
| Game's 1% low FPS | within 5% of the game alone |
| Frame-time spikes over 50 ms that the game alone doesn't have | 0 per hour |
| Clip Radar's CPU (all its processes), between moments | ≤ 15% of one core on average (#47's live budget) |
| Clip Radar's RAM, between moments | ≤ 1 GB |
| Clip Radar's VRAM while the game is in front | Set after phase 1. Today a held `large-v3` takes about 3 GB of the card's 16 |
| A moment found during the game | Its footage cut and saved within 60 s of airing |
| Moments lost | 0: each one found is saved, and finished by the end of the session |
| After the game closes | The held clips are finished at Clip Radar's normal speed. No extra budget |

## 3. Phase 1: the gaming benchmark (one PR)

Nothing has measured Clip Radar beside a game. #47's live budgets are both "not measured". This phase builds the
measurement and changes no app behaviour.

`scripts/audit_gaming.py`, using the same instruments as `scripts/audit_speed.py` (the audit hook for launches, the
resource sampler), adds:

- **The game's frame times** from PresentMon, Intel's open-source frame-time logger. It writes one CSV row per
  frame. FPS, 1% lows and spikes come from that file. PresentMon needs admin rights or the "Performance Log Users"
  group; the script says so if it can't start it.
- **GPU load per process and engine.** That's 3D, compute, video encode and video decode, for the game, FFmpeg and
  whisper.cpp separately. It reads `\GPU Engine(*)\Utilization Percentage` and `\GPU Process Memory(*)\Dedicated Usage`
  each second with `Get-Counter`. Sampling each second fixes the audit's `typeperf` problem, where processes started
  later weren't counted.
- **A replayed live session** through `tests/live_replay.py` and `tests/fake_twitch.py`, at real speed, so moments
  arrive at the same times in every run (#47's input D). One hour, with at least 8 moments.
- **The per-moment chain** as `Timer` steps: aired → found → cut → title → render → done.

Each run, three times, median kept:

1. The game alone.
2. The game, plus Clip Radar recording with no moments (the steady cost).
3. The game, plus Clip Radar with moments and today's settings.
4. As 3, with Gaming mode on.

Two games: one that loads the graphics card, one that loads the CPU. Each uses a repeatable scene or its own
built-in benchmark.

**Output:** `docs/audits/gaming-<date>.md`, with the §2 table filled in and each frame-time spike lined up against
what Clip Radar was doing that second. The ranking of fixes comes from that report. It isn't guessed here. A
`gaming-audit` skill, like `speed-audit`, runs it on the owner's PC.

## 4. Phase 2: Gaming mode follows the game (one PR)

**Today:** Gaming mode is a choice in Settings › Performance. It holds every queued render until the owner changes
the mode back (`render_queue._gaming_mode`, the `held` messages in `render_queue.py`). Recording and detection
carry on. Titles still run during a game, on the card (6.1.1: `gpu.decide` keeps them there while `game_up()`).
The changelog records live titles taking up to 17 minutes when a game slowed Whisper on the card.

**Change:** with the default setting (Keep the PC responsive), a game in front turns on a background policy by
itself. It turns off once no game has been in front for 60 s. Each kind of work falls in one of three groups:

| Group | Work | While a game is in front |
|---|---|---|
| Always | Recording, sound measuring, laughter detection, chat and emotes, finding moments, cutting a moment's footage (stream copy), saving, the ledger | Runs, as today |
| If phase 1 says it's free | Rendering on the hardware encoder, one at a time, for layouts without face tracking | Runs only if phase 1 shows no frame-time cost. AMF uses the card's video engine, not the 3D cores the game draws with; OBS records the same way |
| Held | Whisper (titles, captions, Deep scan), face tracking, the song eraser, song recognition, a render on the CPU encoder | Waits. Resumes strongest moment first (`live_gate`'s priority) once the game closes |

- The choice in Settings stays as three options: Keep the PC responsive (the policy above), Gaming mode (always
  hold, for games the check doesn't see), and Finish faster (no holding). The hover text (`<Tip>`, DESIGN.md) says
  what each one holds.
- **Whisper lets go of its models when a game starts**, instead of after 10 minutes, so the game gets the VRAM and
  RAM back. Loading again after the game costs a few seconds once.
- Home and the tray say what's waiting: "6 clips will be finished when the game closes".
- **Tests:** `game_up` stubbed. The held work waits and the "always" work doesn't. An AMF render runs and a CPU render
  waits. Work resumes after 60 s without a game, strongest first. No moment is dropped across a game of an hour.

## 5. Phase 3: titles during a game (one PR, after phase 2)

Holding titles (phase 2) costs the game nothing, but the clips wait. If the owner wants titles during the game,
the benchmark chooses between:

1. **Beam 1 for titles** on the card. This is #47's F2, still open: `whispercpp.py` uses beam 5 for titles, the same
   as captions. Deep scan already moved to beam 1 and lost almost no words (718 against 722).
2. **A small model on 2 CPU threads at idle priority**, while a game is in front. Find segments' "base" at beam 1 heard
   10 minutes of talking in 18 s on 4 CPU cores.
3. **Titles from chat and viewers' clips only, no Whisper**, if `titles.py` can make one without the words. This is
   marked to be redone with Whisper after the game.

Each option is judged first on frame times (§2), then on titles with `scripts/eval_titles.py --baseline main`, with
the usual 60% rule. Captions stay held: they keep beam 5 and the full model.

## 6. Phase 4: the steady cost of a live session (one PR per fix, only those phase 1 ranks)

Suspects, all cheap to check and none fixed before it's measured:

- **One FFmpeg per segment for the sound.** `LiveSession._measure` (`live.py`) launches FFmpeg for each segment:
  every 4 s during a moment, 10 s otherwise, so 360 to 900 launches an hour. One FFmpeg kept running, reading the
  segments in order, would replace them.
- **The laughter detector's threads.** `audio_events.Scanner` uses up to 4 threads
  (`min(4, cpu_count - 1)`). With a game in front, 1 is probably enough: it runs a few seconds of sound every few
  seconds.
- **The window polling while it's hidden.** While gaming, Clip Radar's window is behind the game. Some timers
  already skip a hidden page (`ReviewView`, `schedule/events.ts`). Others don't: Results every 2 s, History every 4 s,
  the Review and Segments timers. Make every timer stop while `document.hidden`, and refresh once when the window
  comes back.
- **Windows efficiency mode (EcoQoS).** Mark Clip Radar's background processes, and FFmpeg's, with
  `SetProcessInformation(ProcessPowerThrottling)` while a game is in front. Windows then runs them at lower clocks and
  schedules them after the game. Check that it helps on a desktop Ryzen with no efficiency cores.
- **Disk.** The recording writes to the project drive. If the game loads from the same hard drive, the two compete.
  Measure it, and say so in Settings › Storage if it matters.

## 7. Phase 5: re-run and close (one PR)

Re-run phase 1 with the same games and the same replay. Publish the before and after table in
`docs/audits/gaming-<date>.md`. Update this plan's row in `README.md`. Mark #47's live rows with the new numbers.

## 8. Rules

- From #47 §5: before and after on the same inputs, median of three; no quality setting lowered to meet a budget
  without the owner's say; a budget that's met gets a cheap test, so it stays met.
- **Frame times decide.** A change that makes Clip Radar faster and the game choppier doesn't ship.
- **No moment is lost.** Holding work never drops a moment, its footage or its place in the queue, across a game,
  a crash or a restart.
- A change to how moments are found or cut follows README's ranking rule (`scripts/eval_ranking.py`).

## 9. Risks

- **`game_up()` misses some games.** `SHQueryUserNotificationState` sees full-screen and most borderless games, but
  not a game in a window. Gaming mode (always hold) covers those. If it happens often, add a list of game programs
  in Settings › Performance.
- **AMF during a game may still cost frames** through shared memory bandwidth and VRAM. Phase 1 decides; without
  a clear result, renders are held too.
- **Clips finish later.** Scheduled posts and Discord messages for clips made during a game move to after it.
  Home says so (phase 2).
- **Two games aren't every game.** The policy only depends on whether a game is in front, so it doesn't need tuning
  per game. The budgets are only proven for the two games tested.
- **PresentMon needs elevated rights.** If the owner can't grant them, the benchmark falls back to the
  `GPU Engine` counters, and the report says that frame times weren't measured.
