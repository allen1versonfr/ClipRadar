# Local audit of 5.7.1 to 5.7.5 on the owner's PC (2026-11-29)

Issue 139: everything 5.7.1 to 5.7.5 changed was built and timed on a 4-core cloud machine with no graphics card and
test videos. This checks it on the PC Clip Radar actually runs on, with the owner's own streams, and fixes what's
clear (5.8.4).

**How it was measured, and why not with `scripts\speed_audit.bat`.**
- While this ran, the owner's Clip Radar was recording two live streams (one 4 h 38 min in), and titling each moment
  with Whisper `large-v3` on the graphics card.
- The speed audit script loads the PC for an hour or more. It would have skewed its own numbers, competed with the
  live titling, and (see the 11/08 audit) it writes to the real `D:\`.
- So the numbers come from two places:
  - **Real use:** the app's own log (`clipradar.log`, 10/14 to 11/29) and its learned speeds (`export_speeds.json`,
    `song_eraser_device.json`). This covers 5 real Export VOD and Segments runs on 5.7.8.
  - **Short, targeted runs** (minutes each, below normal priority), on the owner's real stream audio and video:
    - the song eraser on the card and on the processor;
    - the processor's threads, spinning or not;
    - the 720p picture in 1 and in 3 pieces.

  Every run's raw numbers are in the appendix.
- Nothing was uploaded to YouTube, and no settings or projects were changed.

## 1. Machine and inputs

| | |
|---|---|
| CPU | AMD Ryzen 5 5600X, 6 cores, 12 threads |
| GPU | AMD Radeon RX 7600 XT, 16 GB, driver 32.0.32029.2010 |
| RAM | 16 GB |
| Windows | 11 Pro, build 26200 |
| Disks | Projects, recordings and exports on `D:\`: WD10EADS, a 1 TB SATA **hard drive**. System and temp: Kingston NV2 1 TB NVMe |
| App | Installed Clip Radar **5.7.8** (running since 11/22; it hasn't been restarted to take 5.8.0 to 5.8.3). Its build ships `onnxruntime_directml-1.24.4` with `DirectML.dll` |

| Input | Length | Source | Chat | Used for |
|---|---|---|---|---|
| `meily stream 2026-11-23 22-57.mp4` | 6:05:53, 1080p60 H.264, 6.1 Mb/s | Saved live stream (Clip Radar) | no | Music scan: 191 stretches, 4:22:32. Eraser blocks, the 720p picture |
| `meily stream 2026-11-25 22-31.mp4` | 4:01:33 | Saved live stream | no | Original-size Export VOD, real use |
| `meily stream 2026-11-27 00-01.mp4` | 4:12:29 | Saved live stream | no | Original-size Export VOD, real use |
| `meily stream 2026-11-23 01-17` | about 3 h | Saved live stream | no | Export VOD with songs, real use (11/23) |

**Busy while measuring:** the owner's Clip Radar, recording and titling two live streams. 2 to 11 of 12 threads
were busy elsewhere before each run. So the processor numbers here are **a busy PC**, not an idle one. That's the case
the processor path is for (see finding 1), but an idle-PC number is still missing.

## 2. The issue's checklist

| # | Check | Result |
|---|---|---|
| 1a | DirectML used on the 7600 XT? | **Yes.** `song_eraser_device.json`: `gpu`, AMD Radeon RX 7600 XT, 5.01 s a block (CPU 17.1 s at trial time). A real export logged "The song eraser ran on the graphics card (about 5.0 s a block)" |
| 1b | Seconds per 10 s block, card vs 5600X | **Card: 4.4 s** in a real export (866 blocks in 1:03:42), 5.4 s with live Whisper sharing the card. **5600X, busy PC: 55 s** (spinning off, the 5.8.4 setting), 80 to 116 s spinning (5.7.5). Idle: not measured (17.1 s at the card's trial) |
| 1c | Same result on the card as on the CPU? | **Yes.** Four real blocks of song with talking: card vs CPU 129 to 150 dB apart, which is rounding. YouTube check card vs CPU: not compared (it runs the same model) |
| 1d | CPU fallback with a game, driver reset, out of memory | **Not measured** (no game run; a driver reset wasn't forced on the owner's PC mid-recording). Covered by `tests/test_eraser_gpu.py` (5.7.5, 5.7.6) |
| 1e | Build ships `onnxruntime-directml`; music scan and face framing still work | **Yes.** In the installed build. Since then: music scans on 11/23 and 11/24, and "Framing: following the face (87% of frames)" |
| 2a | Eraser on the CPU keeps all 12 threads busy? | **No, and it shouldn't.** Spinning: 6.5 to 7.9 of 12 threads busy, and twice as slow. Without spinning: 3.9 busy, 55 s. Finding 1 |
| 2b | PC responsive during a CPU erase with Keep the PC responsive? | **Partly.** A normal-priority single-thread task ran at **57%** of its speed beside the spinning eraser (below normal priority), so priority alone doesn't protect it. Part of that is two threads sharing a core, which priority can't change |
| 2c | Picture in 3 pieces vs one FFmpeg | 270 s of 1080p60 to 720p, AMF, Balanced: **1 piece 50.3 to 51.8 s, 3 pieces 46.8 to 48.9 s** (5 to 7% quicker; cloud: 17%). 7.2 vs 8.5 to 8.8 threads busy |
| 3a | Original, picture copied, 8 h: est. 5 to 10 min | **Fail: 15 to 23 min.** 4:01:33 in 7:17 (33×), 4:12:29 in 11:50 (21×); the app learned 25.6×, so 19 min for 8 h. Bound by the hard drive (finding 3) |
| 3b | 720p with AMF, 8 h: est. 45 min to 1.5 h | **About 1 h 25 min** (5.2 to 5.8× real time), the top of the range |
| 3c | 1 h of unrecognised song through the eraser: est. 10 to 30 min on the card, 1.5 h on the CPU | **Card: 27 min** (real export). CPU on a busy PC: 5.5 h (55 s a block); idle: about 1.7 h if the trial's 17.1 s holds |
| 3d | Look for songs everywhere: est. 6 to 8 min | **3 to 13 min**: 11/22 13 min (a sample every 30 s, then 43 songs looked for), 11/23 3 min (20 songs) |
| 3e | Segments, many parts, two at a time | Copied: 3 videos (6:04:27) in 14:20, 2 videos (4:11:53) in 16:52. Memory and the bar: not measured |
| 4a | Estimate before Export vs real | **5.7.8 was hours off, from the YouTube check alone**: 11/23 said 7 h 52 min (7 h 24 of it the check) and took about 1 h 25 min. The other steps were close: known songs planned about 10 min, took 9:19; eraser planned 70 min, took 64 min. 5.8.3 fixed the check's estimate, but the installed 5.7.8 doesn't have it yet |
| 4b to 4d | Time left steady; held-back reasons; clip queue note | **Not measured**: they need someone watching an export. The held-back reasons logged were right (the check, the eraser on the card) |
| 5a | Songs left, YouTube upload | **Not done**: uploading is publishing on the owner's channel, so it waits for the owner. From the log: before 5.7.8's fix, 11/22's exports still had a song recognisable after erasing in 17 and 118 places (muted, 3:01 and 23:08) |
| 5b | Changed music list, then Look for songs everywhere | Not measured |
| 6a | Never sits at one percent; Stop works | 5.7.6's limits are in. No stuck export in the log since 5.7.8 |
| 6b | A failing copy, eraser or check doesn't fail the export | **Yes**: no export failed after 5.7.8. 11/22 (5.7.7) showed the failure 5.7.8 fixed: "The song eraser failed ('erase'): 325 stretches muted instead" |
| 6c | OBS `.ts`/`.flv` segments in sync | Not measured (no OBS recordings on this PC) |
| 6d | Saved live streams land in Exported VODs | **Yes**: four, in `D:\clipsnvods\Exported VODs\` |
| 7a | Hover explanations right and placed well | Export VOD's, Segments' and Settings › Performance's read right against the code. Placement at the window's edges: not checked in a window |
| 7b | Settings that still need one | **Layout** (Blur fit and Square blur aren't obvious) and **How many clips** (live and Targets). Added in 5.8.4 |

## 3. The plan's §1 budgets, from a week of real use

These are clip paths, not exports. Only the rows the log answers are shown. Real use, 11/22 to 11/29 on 5.7.8,
Whisper `large-v3` on the card.

| Path | Budget | Measured | |
|---|---|---|---|
| Per title, time not inside Whisper | ≤ 0.5 s | median 1.6 s, p90 1.7 s (485 titles) | fail |
| Render a clip, captions already heard | ≤ 10 s (30 s clip) | median 12.5 s, p90 18.8 s (37 renders, clips of any length) | fail, near |
| Render a clip that still needs its captions heard | ≤ 25 s | median 43.6 s, p90 78.9 s (13 renders) | fail |
| The rest | | not measured (needs the audit script on an idle PC) | |

## 4. Findings, worst first

**1. The song eraser on the processor spins, and a busy PC makes that twice as slow** (fixed in 5.8.4; sure).
- **Evidence:** one real 10 s block of song, below normal priority, with the PC recording live:

  | Threads | Spinning | Seconds | Threads busy |
  |---|---|---|---|
  | 12 | yes (5.7.5) | 115.7 | 6.5 |
  | 12 | no | 54.7 | 3.9 |
  | 11 | no | 54.0 | 4.2 |
  | 6 | yes | 75.2 | 3.7 |
  | 6 | no | 68.4 | 3.1 |

  The four-block run (spinning) took 80 to 100 s a block.
- **Why:** a spinning thread at below normal priority gets paused for the other work. The rest then spin, waiting
  for it at every step of the model.
- **Why it matters:** the card is used when it's free, so the processor runs the eraser exactly when the PC is busy:
  Automatic leaves the card to a game, or the card failed. On this PC, an hour of song goes from about 11 h to 5.5 h
  in that case.
- **Code:** `src/songerase.py`, `_cpu_session` (`session.intra_op.allow_spinning`).
- **Fix:** no spinning, every core (`SPIN = "0"`).
- **Not known:** an idle PC. The cloud's 41.3 s against 51.8 s mixed spinning with a fourth thread.

**2. The installed app is 5.7.8, a week behind.** It has run since 11/22, and the log says "update available" each
day since 5.8.0.
- So the estimate fix (5.8.3), the quicker YouTube check (5.8.3), recognising songs while recording (5.8.0) and
  saved streams opening with their moments (5.8.1) aren't in use.
- **Fix:** none in code; restart Clip Radar to update. Worth a look: whether a running app could offer the update
  between streams.

**3. An Original-size export is held by the hard drive, not by Clip Radar** (sure of the cause; no code fix).
- **Evidence:** 21 to 33× real time.
  - Each export reads about 10.7 GB from `D:\` (WD10EADS) and writes about the same back to it: about 49 MB/s both ways.
  - Nothing else was recording when they ran, yet the second took 63% longer for 4% more video. A hard drive's speed
    changes with where on the disk a file sits; the processor doesn't explain it.
- So "5 to 10 min" for 8 h was wrong: it's 15 to 23 min.
- **Changed in 5.8.4:** Original's hover text says "a few minutes for each hour of stream", not "minutes even for a
  long stream".
- **For the owner:** exports to the NVMe drive, or a faster drive for recordings, would be quicker. Settings ›
  Storage picks where exports go.

**4. Most of a recognised song isn't found in its stretch, so the eraser does it anyway** (likely; needs a look).
- **Evidence, 11/23:** "Recognised 25 of 105 music stretches, 105 with the recording found".
  - Look for songs everywhere then gave recordings to 80 more stretches.
  - Taking the known songs out took 9:19, and then "The recording wasn't heard in 109 parts".
  - Of 2:45 of music, 2:20:16 (85%) went to the eraser model: 64 of the export's 85 minutes.
  - The "not found from" ranges are mostly the whole stretch. So the recordings handed out by Look for songs
    everywhere are mostly not what's playing there.
- **Code:** `src/vodexport.py`, the Look for songs everywhere step ("Found the recognised songs in … more of the
  video"); `songref.erase_known`.
- **Fix:** not clear yet. Check one stretch by hand: is it the matcher or the timing? If a recording is only given to a
  stretch where it's actually found, the known-songs step gets quicker. Then the eraser's 85% is the real figure.

**5. One export's YouTube check left no trace** (open; 5.8.4 adds what's needed to tell).
- 11/23's estimate counted the check (7 h 24 min), and the code path is the same as an export that logged it. But
  between "Songs erased" and "The picture is copied" (the same second) there's no check line: not "Checked", "Still
  recognisable" or "Couldn't check".
- This wasn't explained from the code.
- 5.8.4 logs the check's start and its time, so the next export settles it.

**6. Three pieces side by side gain little on this PC** (measured; low priority).
- 5 to 7% quicker for a 720p export, against 17% in the cloud.
- The source is already decoded on the card (`-hwaccel auto`, `src/render.py:983`), but its frames come back to
  memory to be scaled on the processor, then go back to the card's encoder. That round trip and the scaling are the
  likely limit, not the number of FFmpegs.
- **Code:** `src/vodexport.py`, `picture_pieces`, `_Picture`; `src/render.py`, `HW_DECODE`.
- **Fix:** keep the frames on the card for a plain resize (no captions drawn), scaling them there. Low to medium
  confidence until timed.

**7. Each title spends 1.6 s outside Whisper that its timing doesn't show** (budget 0.5 s).
- The parts timed add up to about 0.1 s; the rest is around Whisper's run (starting it, loading `large-v3` on the
  card).
- **Code:** `src/titles.py` and `src/whispercpp.py`.
- **Fix:** time Whisper's start apart, then keep it loaded between live moments. About 2 min a day at about 80 titles
  a day.

## 5. What to fix next, by time saved in the owner's real use

1. **Restart to take 5.8.x** (finding 2): hours off the estimate, quicker checks. No risk.
2. **The eraser not spinning** (finding 1, done in 5.8.4): hours on any export that falls to the processor. Low risk.
3. **Recognised songs found where they play** (finding 4): up to about an hour on an export with lots of music, if the
   recordings are right. Medium risk; needs a look first.
4. **The card's decoder for an export's picture** (finding 6): maybe 10 to 20 min on an 8 h 720p export. Medium risk.
5. **Whisper kept loaded between live moments** (finding 7): about 2 minutes a day of quicker titles. Medium risk.
6. **Exports to the NVMe drive** (finding 3): the owner's choice in Settings › Storage.

Still to measure, on an idle PC or with the owner: the eraser on an idle 5600X; the fallback with a game running; a
YouTube upload of a re-erased export (5a); OBS segments (6c); the time left and the bar during a real export (4b to 4d);
and the hover explanations at the window's edges.

## Appendix: raw numbers

The song eraser on four real 10 s blocks of song with talking. Taken at 455, 4415, 8377 and 16450 s into the 11/23
22-57 stream (speech share 0.53, 0.44, 0.45, 0.69). Card: DirectML, device 0. CPU: 12 threads, spinning (5.7.5).

| Block | Card s | CPU s | CPU threads busy | Card vs CPU (dB) | Level taken out (dB) |
|---|---|---|---|---|---|
| 1 | 5.36 | 96.3 | 7.0 | 131.7 | 3.0 |
| 2 | 5.44 | 100.4 | 6.7 | 142.7 | 0.6 |
| 3 | 5.42 | 89.3 | 7.3 | 129.1 | 1.6 |
| 4 | 5.41 | 80.4 | 7.9 | 150.3 | 0.0 |

A normal-priority single-thread task: 51,416 loops a second alone, 29,111 beside the CPU eraser (57%).

The 720p picture (`vodexport._Picture`, 270 s from 1:00:00, AMF, Balanced):

| Pieces | Wall s | × real time | Threads busy (median) |
|---|---|---|---|
| 1 | 51.8 | 5.21 | 7.3 |
| 3 | 48.9 | 5.52 | 8.8 |
| 1 | 50.3 | 5.37 | 7.2 |
| 3 | 46.8 | 5.77 | 8.5 |

`export_speeds.json`: `vodknown` 16.0 (s of song a second), `vodclaim` 0.44 (5.7.8's check, the speed 5.8.3 no
longer reads), `vodcopy` 25.6 (× real time).

Real exports in the log (5.7.8):

| Date | What | Took |
|---|---|---|
| 11/23 | Export VOD with songs. Estimate 7 h 52 min. Known songs 9:19; eraser on the card 2:20:16 of song in 1:03:42 (866 blocks); picture copied | 1:18:43 from the save |
| 11/24 | Segments, 3 videos, 6:04:27 in all, copied | 14:20 |
| 11/29 | Export VOD, 4:01:33, copied | 7:17 |
| 11/29 | Export VOD, 4:12:29, copied | 11:50 |
| 11/29 | Segments, 2 videos, 4:11:53 in all, copied | 16:52 |
