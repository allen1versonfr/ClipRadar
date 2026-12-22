# Clipping in the background while gaming: plan

**Closed on 2026-12-22, shipped in 6.18.0 to 6.20.0.** What was measured, built and left out is in
[the report](../audits/gaming-2026-12-22.md).

The goal: Clip Radar clips a live stream while the owner plays a game on the same PC, and the game doesn't notice.
Moments are still found and saved, and the clips are finished, either during the game where that costs the game
nothing, or right after it.

**The main problem is the graphics card.** What the owner notices during a game is stutter when Clip Radar starts
work on the card. This plan measures each of those spikes, finds where it comes from, and removes it. CPU, memory and
disk come second.

This replaces a December 2026 draft, "Rust/C++ Architecture & Performance Optimization Roadmap". That draft wanted
the infrastructure moved to Rust and the media work to C++. §1 says why this plan doesn't do that wholesale. §8 says
where native code does earn its place. It builds on the [efficiency audit plan](efficiency-audit.md) (#47) and its
[measured results](../audits/efficiency-audit-2026-11-08.md). Read [`README.md`](README.md) in this folder first.

**Target machine:** the owner's PC. Ryzen 5 5600X (6 cores, 12 threads), RX 7600 XT (16 GB). Line numbers are
from 6.12.1 and will drift; search for the function names. **Checked against `main` at 6.17.0 on 2026-12-22**; what
changed is under [Before phase 1](#checked-on-2026-12-22-6170).

## 1. Why not a full Rust and C++ rewrite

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

Moving all the Python to Rust would speed up the "under 15 min" row and leave the rows above it as they are. It
wouldn't touch the GPU spikes either: those come from how the native programs are started and scheduled, not from
the language that starts them. §8 is the targeted version of the draft's idea.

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
| The page not drawing while minimized or in the notification area | `window_vis.py` (6.12.3) |
| A record of the card's load, and whether a game was in front | `diagnostics.py` (6.12.5): a sample every 30 s, the card's counters every 60 s. Too coarse for spikes (§3.2) |

**Out of scope here:** macOS, Intel Quick Sync, VideoToolbox, lower-end PCs, 72-hour runs, and percentage targets
("25–50% less CPU") set without a baseline.

**Kept from the draft:** benchmark before and after every change; don't assume Python is the problem; one policy
that decides what runs while the PC is busy (§4); native code where it measurably helps (§8); keep the old path
until the new one is measured; the packaging rules (one Setup `.exe`, the updater untouched).

## 2. Budgets

The measure that matters is the game, not Clip Radar's own numbers. These are set before phase 1 measures anything,
so the benchmark can't grade itself. Measured with a game in front and Clip Radar clipping one live stream (a
replayed session, §3):

| Measure | Budget |
|---|---|
| Game's average FPS | within 3% of the game alone |
| Game's 1% low FPS | within 5% of the game alone |
| Frame-time spikes over 50 ms that the game alone doesn't have | 0 per hour |
| Frames where the game waited on the card while Clip Radar had work on it | Set after phase 1; the report gives the count |
| Clip Radar's 3D and compute load on the card, between moments | 0% (nothing of Clip Radar's draws or computes on the card between moments) |
| Clip Radar's VRAM while the game is in front | ≤ 0.5 GB. Today a title loads about 3 GB of `large-v3` each time |
| Clip Radar's CPU (all its processes), between moments | ≤ 15% of one core on average (#47's live budget) |
| Clip Radar's RAM, between moments | ≤ 1 GB |
| A moment found during the game | Its footage cut and saved within 60 s of airing |
| Moments lost | 0: each one found is saved, and finished by the end of the session |

## Before phase 1: check the plan against `main`

Other updates ship between this plan (6.12.1) and its start. Before phase 1, a short pass against the `main` of that
day, with the changes committed to this plan in its own small PR:

- Re-read the CHANGELOG since 6.12.1 for anything that touches the card, Whisper, Gaming mode, renders, the live
  session or the window's timers.
- Update §3.1's table: add any new work that runs on the card, and drop or change rows the updates fixed.
- Update §1's "already exists" table and the function names the phases point to (`whispercpp.transcribe`,
  `render_queue._gaming_mode`, `gpu.game_up`, `LiveSession._measure` and the others), so each still names real code.
- If an update already did part of a phase, mark that part done instead of building it again.

### Checked on 2026-12-22 (6.17.0)

**Already done by an update:**

- **The window, when minimized or closed to the notification area** (6.12.3, `window_vis.py`). Not covered: a window
  left open behind a full-screen game. Phase 3's window step is now only about that.
- **Most timers skip their work while the page is hidden** (`usePoll`, Schedule, most of Review). Still without that
  check: Results every 2 s while links are being found, History every 4 s while folders are read, the live clock.

**New work since 6.12.1:**

- **On the card:** compilations (6.15.0) encode with the same encoder as renders and don't go through the render queue,
  so Gaming mode doesn't hold them. The owner starts them by hand, so they're unlikely during a game.
- **On the processor only:** facecams that follow (6.16.0), the chat in the picture (6.16.0), cutting cleaned VODs
  (6.12.8, `smarttrim.py`) and Save picture (6.17.0). Looks (6.17.0) add a CPU filter to a render.
- **Diagnostics** (6.12.5) starts `typeperf` once a minute, game or no game. One run took 1.6 s here, most of it
  `typeperf`'s own one-second wait. `gpu.gpu_load` starts it too, before a title. Both get a row in §3.1.

**Wrong or missing in this plan, now fixed below:**

- Automatic sends the song eraser to the CPU when the card is busy, **except** when Clip Radar's own Whisper has the
  card (`gpu.own_card_work`). Then it shares the card, even with a game in front.
- `tests/live_replay.py` feeds the detector faster than real time and cuts nothing, so it can't be the benchmark's
  stream. The app's own Replay can: `LiveSession(replay=1.0)` reads a file at real speed (`-readrate`).
- `win32pdh` isn't installed on the owner's PC or shipped. `pdh.dll` through `ctypes` reads the same counters.

**What the owner's PC has recorded so far** (`diagnostics/performance.jsonl`, 21 to 22 December, 1,718 samples):

| With a full-screen program in front | Samples | Compute load on the card, median | Card memory in use, median |
|---|---|---|---|
| Everything | 485 | 15% | 6.8 GB |
| A live session going | 31 | 0% | 4.0 GB |
| Whisper on the card | 13 | 82% | 6.9 GB |

It fits Whisper being the biggest suspect, and proves nothing yet: 13 samples, whole-PC numbers, card readings up to a
minute old, no frame times, and "full screen" can be a video. No render ran in any sample. In the log, the last eight
live titles spent 22 to 34 s each in Whisper on the card.

## 3. Phase 1: the gaming benchmark and the GPU spike hunt (one PR)

Nothing has measured Clip Radar beside a game. #47's live budgets are both "not measured". This phase builds the
measurement and changes no app behaviour.

### 3.1 What Clip Radar puts on the graphics card

Every source the code has today. Each one gets a row in the phase 1 report: how often it runs, how long each spike
lasts, which engine of the card it uses, how much VRAM it takes, and the game's frame times while it runs.

| Source | Code | What it does to the card | Suspect because |
|---|---|---|---|
| **Whisper for titles** | `whispercpp.transcribe`: a new `whisper-cli.exe` per title (`subprocess.Popen`), `command()` with `-bs 5` | Loads the whole model (about 3 GB for `large-v3`) into VRAM, runs Vulkan compute flat out, frees it. Every title | The biggest suspect. Each title is a VRAM upload plus a compute burst on the queue the game draws with. 6.1.1 keeps titles on the card while a game is in front, and the changelog records titles taking up to 17 minutes beside a game |
| **Song eraser** | `songerase.py`, DirectML (`DML`) when "runs on" picks the card | DirectX 12 compute: the same 3D/compute engine the game uses | Runs during exports, which Keep the PC responsive doesn't hold. With Whisper already on the card it joins it there, game or not (`gpu.own_card_work`) |
| **Render decode** | `HW_DECODE = ["-hwaccel", "auto"]` in `render.py` | Decodes on the video engine, then copies each frame back to system memory for the CPU filters (crop, scale, captions) | The copies go over the same memory bandwidth the game uses. Short, but once per frame |
| **Render encode** | AMF (`h264_amf`) | The video encode engine, separate from the 3D engine | Probably cheap (OBS records the same way), but it shares VRAM and memory bandwidth with the game |
| **The app window**, left open behind the game | WebView2 (`app.py`, `webview.start`) | Draws the page on the card | Minimized or in the notification area it stops (6.12.3). Behind a game nothing tells the page it's hidden, unless WebView2 notices by itself: check that first. If it doesn't, every timer and animation keeps drawing, and Review and the timelines draw on every frame |
| **Encoder checks** | The encoder probe at the first render of a session (`_probe_hw` in `render.py`) | A short AMF session | Once per session; check it doesn't land during a game |
| **Compilations** (6.15.0) | `compilation.py`, `engine.video_encoder` | AMF, once per clip joined | Outside the render queue, so Gaming mode doesn't hold it. Started by hand |
| **Reading the card's load** | `typeperf` from `diagnostics._gpu_metrics` (every 60 s, 6.12.5) and `gpu._read_gpu_load` (before a title) | No drawing. It lists every process's use of the card | A new process each time, on a steady beat, during games too. Probably cheap; run 5 decides |

### 3.2 How it's measured

Once-a-second counters hide spikes: a 150 ms burst reads as 15% for that second. So:

- **The game's frame times** from PresentMon, Intel's open-source frame-time logger. It writes a row per frame with
  the frame time and how long the frame waited on the card. FPS, 1% lows and spikes come from that file. PresentMon
  needs admin rights or the "Performance Log Users" group; the script says so if it can't start it.
- **The card's load per process and engine every 100 ms**: 3D, compute, copy, video encode and video decode, for the
  game, FFmpeg, whisper-cli and WebView2 separately, plus each one's dedicated VRAM. This uses the
  `GPU Engine` and `GPU Process Memory` counters through `pdh.dll` (`ctypes`, nothing to install) at 100 ms, not
  `Get-Counter` or `typeperf` (1 s at best). First check that Windows really refreshes these counters that often; if it
  doesn't, the GPU trace below is what times the spikes. The app's own once-a-minute reading is left on: it's part of
  what's being measured.
- **A GPU trace for the worst spikes.** For the three worst spikes of a run, a Windows Performance Recorder trace
  (`wpr` with the GPU profile), opened in Windows Performance Analyzer. It shows each process's work on each queue,
  to the millisecond. It answers whether the game waited behind Clip Radar's work or lost VRAM to it.
- **Clip Radar's own steps** as `Timer` lines with times to the millisecond, so each spike can be named:
  "title 3, whisper-cli loading the model".
- **A replayed live session** through the app's own Replay (`LiveSession(replay=1.0)`), which reads a recording at real
  speed, with its chat, so moments arrive at the same times in every run (#47's input D). 20 minutes, with at least 6
  moments. Not `tests/live_replay.py`: it runs faster than real time and cuts nothing.

### 3.3 Runs

Each run three times, median kept:

1. The game alone.
2. The game, plus Clip Radar recording with no moments (the steady cost).
3. The game, plus Clip Radar with moments and today's settings.
4. As 3, with Gaming mode on.
5. **One source at a time**: the game, plus only that source from §3.1, run by hand (one title, one render, the song
   eraser, the window open on Results, a post). This gives each source's own spike, without the others mixed in.

Two games: one that loads the graphics card, one that loads the CPU. Each uses a repeatable scene or its own
built-in benchmark, looped, so runs 1 to 4 need nobody playing and can run unattended (about 8 hours in all). Of the
games installed on the owner's PC, Cyberpunk 2077 has a built-in benchmark and loads the card. The second is still to be
picked and checked: Assetto Corsa is the first to try for the CPU.

**Output:** `docs/audits/gaming-<date>.md`. It fills in the §2 table, gives §3.1's table with real numbers, and
lines up each frame-time spike against what Clip Radar was doing in that 100 ms. The ranking of fixes comes from
that report. A `gaming-audit` skill, like `speed-audit`, runs it on the owner's PC.

## 4. Phase 2: Gaming mode follows the game (one PR)

**Today:** Gaming mode is a choice in Settings › Performance. It holds every queued render until the owner changes
the mode back (`render_queue._gaming_mode`). Recording and detection carry on. Titles still run during a game, on
the card. Compilations don't go through the queue, so nothing holds them.

**Change:** with the default setting (Keep the PC responsive), a game in front turns on a background policy by
itself. It turns off once no game has been in front for 60 s. This takes most of §3.1 off the card at once, before
the finer fixes in §5.

| Group | Work | While a game is in front |
|---|---|---|
| Always | Recording, sound measuring, laughter detection (CPU), chat and emotes, finding moments, cutting a moment's footage (stream copy, no card), saving, the ledger | Runs, as today |
| If phase 1 shows it's free | Rendering with AMF, one at a time, layouts without face tracking | Runs only if its own run (§3.3, run 5) shows no frame-time cost |
| Held | Whisper on the card or the CPU, the song eraser, face tracking, CPU renders, compilations | Waits. Resumes strongest moment first (`live_gate`'s priority) once the game closes |

- **Whisper lets go of its models when a game starts**, instead of after 10 minutes. The game gets the VRAM back.
- The choice in Settings stays as three options: Keep the PC responsive (the policy above), Gaming mode (always
  hold, for games the check doesn't see), and Finish faster (no holding). The hover text (`<Tip>`, DESIGN.md) says
  what each one holds.
- Home and the tray say what's waiting: "6 clips will be finished when the game closes".
- **Tests:** `game_up` stubbed. Held work waits and the "always" work doesn't. Work resumes 60 s after the game,
  strongest first. No moment is dropped across a game of an hour.

## 5. Phase 3: removing the GPU spikes (one PR per source, in the order phase 1 ranks them)

Phase 2 holds the work. This phase makes the work that does run on the card gentle enough to run beside a game, so
less has to be held. Each fix is measured with §3.3's run 5 for its source, before and after.

- **First: a lighter model for titles, `large-v3-turbo`.** Clip Radar's list (`MODELS` in `whispercpp.py`) goes from
  `medium` straight to `large-v3`. Turbo keeps `large-v3`'s encoder and cuts its decoder from 32 layers to 4. The files
  are in the model repository at the revision Clip Radar already pins:

  | File | Size | Against `large-v3` |
  |---|---|---|
  | `ggml-large-v3.bin` (today) | 3095 MB | |
  | `ggml-large-v3-turbo.bin` | 1625 MB | about half |
  | `ggml-large-v3-turbo-q8_0.bin` | 874 MB | under a third |
  | `ggml-large-v3-turbo-q5_0.bin` | 574 MB | under a fifth |

  - **Not measured yet:** its speed on this card. No reliable whisper.cpp figure for AMD over Vulkan was found.
    Published accuracy is close to `large-v3` and slightly lower.
  - **Test on the card:** the same 20 titles' sound with each file, at beam 5 and beam 1. Record the time per title,
    the time spent loading the model, peak VRAM, and the game's frame times (§3.3, run 5).
  - **Test the titles:** `scripts/eval_titles.py --baseline main`. Turbo is there to be lighter, not to write better
    titles, so the 60% rule is turned round: it ships if `large-v3`'s titles win fewer than 60% of the comparisons that
    aren't a tie. Include noisy clips.
  - **Titles only.** Captions stay on the full model.
  - **Can start before phase 1.** The speed, VRAM and title tests don't need a game. Only the frame times do.
  - If turbo passes, the fixes below are measured again with it before any of them is built. It may make §8's N1
    unnecessary.
- **Whisper loads the model once, not per title.** Every title starts a new `whisper-cli.exe`, which uploads about
  3 GB to the card and frees it again. A Whisper that stays loaded between titles has no upload spike, and its work
  can be split into short slices with gaps between them. The first step needs no new code: the same pinned
  whisper.cpp release builds `whisper-server`, which keeps the model loaded and takes audio over a local
  connection. Add it to `.github/workflows/whisper-vulkan.yml` next to `whisper-cli.exe`. If that isn't enough, §8's
  N1 is the native version.
- **A smaller footprint while a game is in front.** If titles run during a game at all (§6), they use a smaller
  model and beam 1: turbo `q5_0` if it passed its test, or else `small`. Both files are over or near the 0.5 GB VRAM
  budget (§2) before Whisper's working memory is added, so measure the real peak. If neither fits, titles stay held.
- **The card's scheduling priority for Clip Radar's processes.** Windows lets a process lower its own priority on the
  card (`D3DKMTSetProcessSchedulingPriorityClass`, below normal or idle). Set it on whisper-cli or whisper-server,
  FFmpeg and the song eraser while a game is in front, so the game's frames go first. It's a small `ctypes` call;
  measure whether the AMD driver honours it.
- **Renders: fewer copies back and forth (the FFmpeg test).** FFmpeg stays; nothing better replaces it. The owner's
  copy (9.0.2) has `vpp_amf` and `scale_d3d11`, which resize on the card. `vpp_amf` has no crop option and neither
  draws captions, so a cropped or captioned clip can't stay on the card from start to finish this way. Render the same
  clips three ways, on a layout that crops, one that only resizes, and with captions on and off:
  1. Today's path: decode with `-hwaccel auto`, CPU filters, AMF encode.
  2. Decode on the CPU, CPU filters, AMF encode. Nothing is copied back from the card.
  3. Decode on the card and resize there first, wherever the layout allows it, then CPU filters and AMF encode.

  Record the render time, CPU, the card's copy, 3D and decode load, VRAM, and the game's frame times (§3.3, run 5). The
  picture must match today's at SSIM 0.995 or better (#47 §5). The path that costs the game least wins, even if the
  render is slower. Check that the FFmpeg shipped in Setup has the same filters as the owner's copy.
- **The window stops drawing behind a game.** Minimized and in the notification area are done (6.12.3). Left: a window
  still open behind a full-screen game. With a game in front, tell the page it's hidden the same way
  (`window_vis.page_visible`) and show it again when the game goes, but not when Clip Radar is on a second monitor,
  where the owner can see it. The timers that don't check `document.hidden` yet do then. If WebView2 still draws on the
  card while hidden, test it with GPU drawing off (`--disable-gpu` through
  `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`). The UI is light enough for the CPU.
- **The song eraser on the CPU during a game.** Its "runs on: Automatic" already moves it to the CPU when the card
  is busy, but not when it's Clip Radar's own Whisper that has it. Make a game in front count as busy, whatever the
  card's load reads and whoever has it.
- **Reading the card's load without a new process.** If `typeperf` shows up in run 5, read `pdh.dll` directly, or skip
  the once-a-minute reading while a game is in front.

Not a gaming problem: nobody posts while they play. Posting's Chromium (`studio_auto.py`) is left out of the spike
hunt. If `--disable-gpu` makes posting lighter at no cost, it can go in as a small extra.

## 6. Phase 4: titles during a game (one PR, after phases 2 and 3)

Holding titles (phase 2) costs the game nothing, but the clips wait. If the owner wants titles during the game,
the benchmark chooses between:

1. **Whisper kept loaded, turbo `q5_0` or `small`, beam 1, low card priority** (phase 3's fixes together).
2. **A small model on 2 CPU threads at idle priority.** Find segments' "base" at beam 1 heard 10 minutes of talking
   in 18 s on 4 CPU cores. A CPU-bound game may mind this more than the card option.
3. **Titles from chat and viewers' clips only, no Whisper**, if `titles.py` can make one without the words. These
   are marked to be redone with Whisper after the game.

Each option is judged first on frame times (§2), then on titles with `scripts/eval_titles.py --baseline main`, with
the usual 60% rule. #47's F2 (beam 1 for titles in general, still open) is decided in the same blind test. Captions
stay held: they keep beam 5 and the full model.

## 7. Phase 5: the steady cost of a live session (one PR per fix, only those phase 1 ranks)

- **One FFmpeg per segment for the sound.** `LiveSession._measure` (`live.py`) launches FFmpeg for each segment:
  every 4 s during a moment, 10 s otherwise, so 360 to 900 launches an hour. One FFmpeg kept running, reading the
  segments in order, replaces them.
- **The laughter detector's threads.** `audio_events.Scanner` uses up to 4 threads (`min(4, cpu_count - 1)`). With a
  game in front, 1 is probably enough.
- **Windows efficiency mode (EcoQoS)** for Clip Radar's processes and FFmpeg while a game is in front
  (`SetProcessInformation(ProcessPowerThrottling)`). Check that it helps on a desktop Ryzen with no efficiency cores.
- **Disk.** If the game loads from the same hard drive as the recording, measure the clash and say so in
  Settings › Storage.

## 8. Native code where it makes a real difference

The rewrite isn't worth it (§1), but a few parts of Clip Radar could gain from native code. Each candidate below has
the problem it would fix, what triggers it, and the cheaper step that comes first. A candidate is built only when:

1. Phase 1 (or a later run of the benchmark) shows its problem among the three largest costs to the game.
2. The cheaper step before it has been tried and measured, and wasn't enough.
3. A prototype, measured on the same inputs, halves that cost.
4. It ships inside the existing Setup build, built in CI the way `whisper-vulkan.yml` builds whisper.cpp today. The
   owner never installs a compiler or a runtime.

| # | Candidate | Language | Fixes | Cheaper step first | Likely? |
|---|---|---|---|---|---|
| N1 | **A Whisper worker built on whisper.cpp's library**: keeps the model loaded, takes audio from Clip Radar, runs in short slices, and asks Vulkan for a low-priority queue (`VK_EXT_global_priority`, if the AMD driver offers it) | C++ | The title spikes: the per-title model upload, and compute bursts the game waits behind. `whisper-cli` and `whisper-server` don't expose queue priority or slicing | `large-v3-turbo` for titles, then `whisper-server` plus the Windows priority call (all §5) | **The strongest candidate.** It sits on the main problem, and the CI already builds whisper.cpp |
| N2 | **The render's picture path on the card**: decode, crop, scale and encode without frames leaving VRAM, through FFmpeg's libraries | C++ | The per-frame copies in §3.1 | The FFmpeg test (§5): decoding on the CPU, or resizing on the card first. `vpp_amf` can't crop, so N2 is what's left if both still cost the game frames | Medium |
| N3 | **Chat, emote and analysis scoring as a Rust extension** (PyO3, built with maturin into a wheel the build bundles) | Rust | Python holding the GIL in long loops. The 2026-11-08 audit saw the main thread waiting for the GIL while face tracking warmed up | py-spy on a busy live session; numpy or a background process for the loop it finds | Low. A Twitch chat is a few hundred messages a second at most |
| N4 | **Live sound measuring in-process**: decode each segment's sound and feed the laughter detector without FFmpeg launches | Rust | The 360 to 900 launches an hour | One FFmpeg kept running (§7) | Low |

Not candidates: face tracking and the laughter detector (already ONNX Runtime in C++), FFmpeg's own work, the
ledger (SQLite is C), the UI, posting, and the queues. If N1 is built, it replaces `whispercpp.py`'s launches behind
the same `transcribe()` call, and `whisper-cli.exe` stays as the fallback until N1 has passed the benchmark.

## 9. Phase 6: re-run and close (one PR)

Re-run phase 1 with the same games and the same replay. Publish the before and after table in
`docs/audits/gaming-<date>.md`, with §3.1's table filled in again. Update this plan's row in `README.md`. Mark #47's
live rows with the new numbers.

## 10. Rules

- From #47 §5: before and after on the same inputs, median of three; no quality setting lowered to meet a budget
  without the owner's say; a budget that's met gets a cheap test, so it stays met.
- **Frame times decide.** A change that makes Clip Radar faster and the game choppier doesn't ship.
- **No moment is lost.** Holding work never drops a moment, its footage or its place in the queue, across a game,
  a crash or a restart.
- **Native code only through §8's four conditions.**
- A change to how moments are found or cut follows README's ranking rule (`scripts/eval_ranking.py`).

## 11. Risks

- **`game_up()` misses some games.** `SHQueryUserNotificationState` sees full-screen and most borderless games, but
  not a game in a window. Gaming mode (always hold) covers those. If it happens often, add a list of game programs
  in Settings › Performance.
- **The AMD driver may ignore lower GPU priority**, both the Windows call and Vulkan's queue priority. Phase 3
  measures it before anything relies on it. Without it, holding the work (phase 2) is the fix.
- **AMF during a game may still cost frames** through shared memory bandwidth and VRAM. Run 5 decides; without a
  clear result, renders are held too.
- **A Whisper that stays loaded holds VRAM.** During a game that's worse than loading per title. So it's unloaded
  when a game starts (phase 2), and stays loaded only between titles outside a game, or with `small` if titles run
  during one.
- **Clips finish later.** Scheduled posts and Discord messages for clips made during a game move to after it. Home
  says so (phase 2).
- **Two games aren't every game.** The policy only depends on whether a game is in front, so it doesn't need tuning
  per game. The budgets are only proven for the two games tested.
- **PresentMon and WPR need elevated rights.** If the owner can't grant them, the benchmark falls back to the
  100 ms counters, and the report says frame times weren't measured.
