# Making full use of the ledger

**Status:** phase 1 built in 6.52.2, phase 2 in 6.53.0, phase 3 in 6.54.0. Phases 4 and 5 were checked early on 2026-12-30: nothing to change yet. Measured on a copy of the owner's ledger on 2026-12-28, with the code of 6.48.0.

**In short:** the ledger's 5,653 decisions don't improve ranking just by being read. Letting the keep/skip model see all of
them changed nothing measurable. What's scarce is moments Clip Radar *missed*: 106, from 9 VODs, with nothing saved about
why. So the plan is to fix and widen what's collected first, then change ranking only when a test passes.

## What's there

| | |
|---|---|
| Streams | 241 (146 live recordings, 14 Twitch VODs, 50 YouTube, 31 files) |
| Moments | 10,037, first seen 29 Nov to 28 Dec 2026, all with signals |
| Decisions | 817 kept, 4,836 skipped, 4,384 never decided |
| Streamers | 34 after merges, 15 with 40 or more decisions; the biggest has 2,334 (41%) |
| Posts | 1,908, posted 12 Oct to 28 Dec 2026 (1,870 Shorts, 919 of them linked to a moment) |
| Posts with a 7-day reading | 965 (945 Shorts, 797 linked to a moment) |
| Moments viewers clipped | 176 on 11 VODs: 70 suggested, 106 missed (60%) |
| Skips with a reason | 29 |

## What was measured

**Keeps and skips.** Each stream's decisions were ranked by a model fitted only on earlier ones. The number is how often a
kept clip ranks above a skipped one in the same stream (0.5 is a coin toss). 123 streams; the shift learning had already
put in each saved score was taken out.

| Ranking | | Against today, 90% interval |
|---|---|---|
| Score alone, no learning | 0.717 | -0.016 to +0.007 |
| **Today** (one name, last 600) | **0.721** | |
| Whole ledger, merged streamers | 0.721 | -0.006 to +0.005 |
| Same, without skips made 3 or more in one second | 0.725 | -0.007 to +0.016 |
| Fitted within each stream | 0.711 | -0.024 to +0.002 |
| Same, with labels (Funny, Rage, ...) | 0.707 | -0.029 to -0.001 |
| Score plus the words said | 0.732 | -0.006 to +0.029 |

- The 600 cap isn't what holds learning back. Two streamers have reached it.
- Today's keep/skip learning itself isn't clearly better than the score alone.
- Words are the only lead, and not proven: several versions were tried on the same data.
- 3,109 of the skips tested were made 3 or more in one second, so they may say "clear the rest", not "bad clip".

**Views.** Already on and using all 797 linked posts. `scripts/eval_views.py`: 0.531, against 0.500 for a coin toss and
0.527 for "shorter first". Small, and more ledger data isn't waiting to be used here.

**Missed moments.** 35 of the 106 are within 30 seconds of a suggestion (perhaps cut in the wrong place), 23 within two
minutes, 48 further away. Why can't be worked out now: all 11 videos are deleted and no signals were kept. "Suggested" is
also flattered, because viewers' clips help rank a VOD.

## Gaps in what's collected

1. **Live recordings have no viewer clips.** `twitchclips.refresh` is only called for VODs (`acquire.py`), so the 146 live
   recordings, most of what gets clipped, never say what was missed.
2. **A missed moment keeps no signals**, so it can't be learned from once the video is gone.
3. **The ledger and `learning.json` disagree.** Of 3,363 learned decisions, 382 (11%) are undecided in the ledger, 73 aren't
   in it, and 13 are the opposite. Until they agree, the ledger can't replace `learning.json`. Cause found in phase 1.

## Phases (one pull request each)

### 1. Trust the ledger, and keep the test
- Find why the 382 decisions are missing. Fix the cause, and restore them only where the evidence is clear.
- Add the test above as `scripts/eval_decisions.py`, run on a copy as `eval_views.py` is.
- **Done when** new decisions agree in both places, with a test for the cause.
- **Found (6.52.2):** a project file saved before a decision but read after it took the decision back in the ledger
  (`ledger._decide`), and live moments' decisions weren't saved to their file once the stream was over
  (`/api/clip_state`), so their file stayed out of date. On a copy, undecided went from 341 to 93 of 3,568 and opposite from
  13 to 10. The 93 can't be told from the ledger alone: 85 were decided on live moments whose file never had them and that
  the ledger has no decision for, and 8 were put back to review by a restart. 66 more are from folders deleted before the
  ledger existed.

### 2. Save why a moment was missed
- `viewer_moments` gains the signals at that moment, its score, and the reason: below the bar, merged into another clip, cut
  in the wrong place, or no peak. Saved while the video is analysed. This is a new ledger version, with a migration.
- "What it missed" in History shows the reason.
- **Done when** a new VOD's missed moments all carry a reason after its video is deleted.
- **Built in 6.53.0:** `missed.explain` works it out each time the project is saved, and `viewer_moments` (ledger version 6)
  keeps `why`, `score` and `signals`. Two reasons were added to the four above: the list was already full, and the moment was
  in the first or last minute, which an automatic list skips. On 18 real videos' curves with made-up viewer moments, every
  missed one got a reason, in 9 ms at most. The 106 missed before this have none: their analysis is gone.

### 3. Viewer clips for live recordings
- **Check first, on about 10 past streams:** can Twitch's clips be placed in a recording by time to within a few seconds?
  102 of the 146 have a known start time. If not, stop here.
- Then fetch them after a stream ends and fill in `viewer_moments`. They're used as an answer key, never to rank that
  recording, and nothing waits on them.
- **Done when** live recordings show up in "What it missed".
- **The check (2026-12-30), 12 recordings, by matching the sound of viewers' clips with saved moments:** counting from the
  recording's start, 81 of 83 solid matches were within 5 s. That hid a trap: a recording that loses its connection is shorter
  than the broadcast from then on, by 26 s on one stream and 53 minutes on another. Each live moment knows when it aired, which
  corrects it: on 7 of the recordings, checked again, every solid match was within 4.1 s, also after the 53 minutes.
- **Built in 6.54.0:** `ledger._fill_live_clips` asks Twitch once per recording, a day after its last moment, and
  `missed.of_live` places the clips. Clips inside a hole or after the last moment are left out. No reason is saved for these:
  the recording's analysis is gone by then. Nothing is written in the recording's folder.
- **On a copy of the owner's ledger:** 70 recordings asked about, 57 with a VOD still on Twitch, 51 with clips that count: 547
  moments viewers clipped, 246 suggested (45%), 301 missed. Before this it was 176 moments on 11 VODs.

### 4. Change how moments are found (waits for data)
- **Starts at** 300 missed moments with reasons, from 30 streams and 8 streamers.
- Fix the most common reason first. It ships only if it passes the ranking rule in [README.md](README.md).
- **Checked early (2026-12-30): no change to how moments are found.** No missed moment had a reason yet, so the live log was
  used instead: 19 recordings of 4 streamers, 21 to 28 Dec, 134 missed moments. "By chance" is the same viewers' moments moved
  3 to 10 minutes.

  | What the detector did | Times | Clipped by viewers | By chance |
  |---|---|---|---|
  | Suggested it | 2,326 | 11.7% | 6.7% |
  | Passed: same moment as another clip | 251 | 10.8% | 5.6% |
  | Passed: not like the clips you keep | 605 | 6.9% | 5.8% |
  | Passed: score too low | 930 | 7.3% | 7.5% |
  | Passed: one or two people in chat | 295 | 7.5% | 7.6% |

  What it turns away for its score or its chat is no better than chance, so a lower bar would mostly add clips to skip.
  The "same moment" ones are next to a clip already. 55% of the misses on all 51 recordings are within 30 s of a suggestion,
  but so are 55% of the same moments moved, so that says nothing about where clips are cut.
- **Built in 6.55.0, to reach the 300:** a live recording notes what it passes on (`passed.jsonl` in its folder), and
  `missed.live_reasons` gives its missed moments their reason. Phase 3 saved none, and most missed moments are live ones.

### 5. Keep/skip learning from the ledger (waits for a pass)
- Run `eval_decisions.py` again at 1,600 keeps, about twice today's. Try words, and leaving out skips made in bulk.
- **Run early (2026-12-30), 944 keeps, 127 streams: nothing passes.** Today 0.718; score alone 0.715 (-0.014 to +0.008);
  whole ledger 0.717 (-0.006 to +0.004); without bulk skips 0.722 (-0.007 to +0.016); with words 0.731 (-0.004 to +0.030).
- Move learning to the ledger only if a version beats today's with the interval above 0 on streams made after this plan.
- If the score alone still does as well by then, consider removing keep/skip ranking instead.

## Left out
- Raising the 600 cap, or merging names in learning: measured, no gain.
- A bigger model: the richer ones tried did no better.
- More weight on views: "shorter first" does as well.

## Risks
- One streamer is 41% of decisions, so an overall gain can be theirs alone. Report the biggest four separately.
- You only decide on what was suggested, so keeps and skips can't show what was missed. Phases 2 and 3 can.
- Phase 3 depends on Twitch's public clip lists, which only give 100 a page without signing in.
