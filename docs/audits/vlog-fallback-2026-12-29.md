# Picking vlogs without Most replayed, 29 December 2026

[Issue 206](https://github.com/allen1versonfr/ClipRadar/issues/206). Compared 6.49.0 with 6.50.0 on
[the same 57 uploads](vlog-scenes-2026-12-29.md). The replay graph was removed from the inputs before ranking.
A pick counts if it comes within three seconds of a peak. The other measure counts clips that overlap any
rewatched section (value at least 0.45). A clip can catch several peaks. This measures replay behaviour.
A viewer still needs to judge whether the story works.

## Where the misses happen

In 6.49.0, 980 candidates reached the trimming step and covered 112 of 275 peaks. The final 512 clips kept
109. Of 166 missed peaks, 163 were already absent before final selection. The other three were lost between
candidate cuts and the final list.

With the automatic entry threshold removed and twice the candidate limit, 4,343 candidates covered 233 peaks.
That exposed 121 of the 163 earlier misses. Only 13 extra peaks reached the output. That took 581 final clips
and 20,904 seconds, with 187/581 overlapping replayed parts. The share fell and the budget grew, so we kept
the original threshold. The diagnostic used the candidate spans before learning or merging, the same three-second
tolerance and the original count and quality settings on the final list.

## Predictions with the graph hidden

| 57 vlogs | Version | Peaks covered | Clips on a replayed section | Total seconds |
|---|---|---|---|---|
| Five clips of 30 s each | 6.49 | 68/275 | 108/285 (37.9%) | 8,550 |
| Five clips of 30 s each | 6.50 | 71/275 | 113/285 (39.6%) | 8,550 |
| Automatic | 6.49 | 109/275 | 167/512 (32.6%) | 17,658 |
| Automatic | 6.50 | 111/275 | 166/481 (34.5%) | 17,767 |

The fixed test gives every video the same number of seconds. Automatic uses 31 fewer clips, about 109 more
seconds in total, and one fewer clip overlaps a replayed part. The automatic share rises because the list shrank.
The gain is small. We compared several ideas on these same uploads, so this is an exploratory result.
When the graph was visible, both versions covered 259/275 with 311/486 clips on a replayed part.

Run `python scripts/eval_vlogs.py score CORPUS --count 5 --length 30` for the fixed test, or omit both flags for
automatic. Use `--src OTHER/src` to compare versions. Use the two saved groups of seven and fifty uploads as
described in the previous check, keeping each original graph outside the analysis cache. The fixed test disables
silence snapping to spend exactly 150 seconds per upload. The separate 16 challenge and gaming uploads went
from 34/69 to 34/69 on automatic with the graph hidden, 56/182 to 58/181 for clip overlap.

## Creator review

The second set contains 44 public uploads. Four have cached sound events. The remaining 40 use a developer
timing pass over captions, chapters, available comments and replay data. Those time ranges are for review.
Reading the setup, peak and end of the saved captions exposed an answer cut short and a greeting that runs
into the next topic. A quick exchange in the long tour works as a short setup and correction, even though
the proposed clip runs on for another half minute. These are transcript checks without the picture.

Of the three uploads with no picks in the earlier timing pass, one had no timed words, timestamps or graph.
A chapter heading alone gives no evidence of an event inside it. The second had 3,313 words in 32 lines with
a score spread of 0.3 below the 0.5 requirement. The third had 3,082 words in a single sentence. Splitting only
flat, run-on captions into shorter groups recovered three candidates each for the latter two. One setup in
the second still starts too late and the cast reveal in the third needs a separate manual check. Of 44 uploads,
43 produced a total of 129 proposed ranges in the review pass. The graph was available on nine.

## Length

Five hours caps the ranking matrix at 18,000 rows. Beyond one hour require words starting in at least half
the seconds. Vlogs with a chat, no sound-event analysis, too few words or an out-of-range duration keep the
usual fallback. The original fit used 15 to 50 minute uploads. Long-video eligibility is a tested extension.
On a CPU, median of five runs from features through picking was 0.021 s at one hour, 0.023 s at 70:40 and
0.116 s at five hours. Traced peak allocation for the feature calculation was 4.03 MB at five hours.
The test repeated cached sound events against synthetic timings and used the linked tour's actual caption
timings at 70:40. It excludes acquisition, sound detection, transcription, and rendering.

Next, collect independent judgements of full clips, particularly visual reveals without dialogue. The hidden
automatic test still misses 164 peaks.

