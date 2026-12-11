# Post coverage: what Clip Radar's post records hold (10 Dec 2026)

Phase 0, check A of [clip-intelligence-primary.md](../plans/clip-intelligence-primary.md). Read-only: it read the
owner's `performance.json` and the project folders on disk (`D:\clipsnvods`), changed nothing, and made no requests
to TikTok or YouTube. Counts only; no captions, links or handles are recorded here. Clip Radar 5.40.0.

## Summary

- **1,225 posts** are tracked: 1,146 on TikTok (1,124 on one account), 79 on YouTube.
- Only **19% of TikTok posts** (220) are linked to a moment. The other **926** came from reading TikTok Studio's list
  (`how = studio_list`) and carry a caption, a posting time and views, but no streamer, moment or video length.
- **80% of those 926 captions name a streamer** whose stream is on disk. Streamer-level attribution (§6, "streamer
  only") will cover most of them.
- **Moment-level matching will cover few of them.** Only 116 kept clips are still described on disk (68 project folders;
  829 suggestions were skipped). Caption-to-title word overlap: 53 posts at 0.8 or more, 94 at 0.6–0.8, 779 below 0.6.
  Most of these posts' reviews were already deleted with their VODs: this is audit item 5 happening.
- **Video length is missing for 81% of TikTok posts**, and a cover for 72%, so §6's "very high" evidence (length and
  cover against a rendered file; 397 `.mp4` files are on disk) is unavailable for most posts until both are kept.
- **Views over time are thin for old posts:** 1,005 TikTok posts have a single reading (785 are past their first week
  and were read once, by design). Learning from views (Phase 5) can only use posts with a 7-day reading.
- No duplicate posts within a platform. No takedown verdicts recorded.

## Numbers

| | TikTok | YouTube |
|---|---|---|
| Posts | 1,146 | 79 |
| Found by: Studio list / uploaded by Clip Radar / pasted or matched | 928 / 216 / 2 | 9 / 70 / 0 |
| Linked to a moment (`clip.key`) | 220 (19%) | 49 (62%) |
| Has caption | 100% | 99% |
| Has posting time | 100% | 100% |
| Has video length | 19% | 89% |
| Has cover | 28% | 99% |
| Has at least one views reading | 98% | 97% |
| One reading only | 1,005 | 5 |
| Posted in the last 30 days / 30–90 days | 556 / 590 | 79 / 0 |
| State: done / collecting / waiting / other | 877 / 247 / 19 / 3 | 9 / 51 / 1 / 18 |
| Recorded failures | 26 limited, 1 unknown | 54 gone, 65 unknown |

## What changes in the plan

1. **Phase 2 aims at streamers first.** Streamer-only links will be the bulk (about 745 of 926). Moment links are
   a bonus: about 50 strong caption matches to confirm, about 90 weaker suggestions.
2. **Keep video length and covers from now on.** `performance.numbers` drops yt-dlp's `duration`; keep it. Fetch the
   cover for every post Studio lists, as `fill_thumbs` already does for some.
3. **Ship Phase 1 soon.** Every VOD deleted before the ledger reads it removes moments that posts could have matched.
4. **YouTube's "unknown" and "gone" failures** (119 between them, on 79 posts) are worth a look in Phase 0: they may be
   real deletions, or readings that should be retried.

## Also measured

Deep scan speed on this PC (`deepscan_speed.json`, from earlier scans): **61 seconds of stream per second** with the
small model on Vulkan. A 3-hour stream transcribes in about 3 minutes, a 6-hour one in about 6. Whole-stream
transcription is cheap here, which answers check F1 of [clip-intelligence-future.md](../plans/clip-intelligence-future.md)
for this PC (other GPUs will differ; `listening.GUESS` holds the defaults).

## Not covered

- A live re-read of TikTok Studio and the public profiles. That needs Clip Radar running with its signed-in window;
  the records above are what those reads already produced.
- Whether yt-dlp returns `duration` for every TikTok post. To check in Phase 0 with a handful of posts.
