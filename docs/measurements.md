# Clip Radar measurements

**Updated 2026-12-31 UTC.** This is the running record for Live, recorded broadcasts (VOD), and edited vlogs. Start with what the picker found and how often a suggestion hit. Always name the evidence used for grading.

| Mode | Viral coverage | Development benchmark | Pick hit rate | Distinct moments caught |
| --- | --- | --- | ---: | ---: |
| Live | Unmeasured | Twitch viewer clips, 19 recorded streams replayed as Live, 6.67.0, sound events and emotes on | 56.74% | 49.00% |
| Automatic VOD | Unmeasured | Same 19 streams, full recording available | 66.14% | 47.40% |
| Vlogs | Unmeasured | 57 vlogs, 6.50.0 first five Automatic, replay hidden | 41.9% | 30.9% |
| Vlogs, scene experiment | Unmeasured | Same 57, first five Automatic, replay hidden | 43.7% | 33.8% |

**The first viral pilot found no verified viral moments to grade.** A grade needs at least one independently confirmed viral moment. A viewer clipping a stream, someone replaying a scene and a short going viral are three different outcomes. Twitch rates average recordings equally. Replay rates pool clips and peaks. Comparing the percentages across those tests would mix different questions.

[Grading rules](#how-we-grade-viral-clips) · [Published clips](#published-clip-results) · [Live and VOD](#live-and-vod) · [Vlog replay tests](#vlog-replay-tests) · [Run history](#run-history)

## How we grade viral clips

**Find at least 75% of the distinct moments that went viral from each vlog.** If eight different moments went viral, a picker that keeps six of the payoffs passes that vlog. If a source has four qualifying moments, three caught pass. The same grading rule applies to Live and VOD when source-linked publication evidence exists. The four Twitch targets have their own scorecard below.

1. **Freeze predictions first.** For the initial comparison use up to five 30-second clips per source, at most 150 seconds. Save candidate timestamps, order, final cuts and version before matching posts. Hide replay graphs, future engagement, viewer labels and published outcomes. In Live, commit each pick using only information already received. Do not sort the entire broadcast after the fact.
2. **Find independent examples.** Record the platforms, accounts and search window in advance. Look for clips published within 30 days after each source upload and allow a further seven days for readings. Include posts made independently of Clip Radar. Review unlinked clips and record the number still unresolved.
3. **Require both tests on one post.** At seven days the clip must reach **at least 100,000 views** and **at least 3× the posting account’s usual views**. Use the median seven-day views of its last 20 comparable earlier posts on that platform in that format, with at least 10 mature readings available at posting time. These are the starting settings. Record absolute, relative and joint counts separately. At 120,000 views, a median of 30,000 passes both tests and a median of 60,000 passes only the first. Missing history leaves the relative test unknown. Lifetime totals cannot substitute for day seven.
4. **Verify and deduplicate.** Match each post back to source times with frames, audio or transcript. Reviewers mark the essential payoff without seeing predictions and resolve disputed matches. Merge duplicate edits and reposts of the same event. Count that event once if at least one post passes both tests. Never add views across reposts or take the two tests from different posts.
5. **Grade the actual moment.** Coverage is distinct qualifying moments whose full marked payoff appears in a pick divided by distinct verified qualifying moments from that source. Pick hit rate is suggestions containing a verified qualifying payoff divided by suggestions on graded sources. Track duplicate picks separately. For privacy, publish the distribution of source scores without account names or individual rows. Record each source’s fraction, the fraction of sources reaching 75%, and pooled counts separately. With seven verified moments a pass requires six. Flag budgets that cannot reach the goal. One pick can capture several moments.
6. **Keep unknowns visible.** Without a qualifying moment the source has no coverage score. Report missing evidence separately. With qualifying moments and no suggestions, coverage is zero and pick hit rate is undefined. The denominator reflects what the independent search found. An unpublished moment has no observed outcome.

### How to validate predictions

The pilot ranks moments using source signals. A future model can learn from comparable published clips with mature outcomes, including ordinary posts that missed the joint threshold. Treat unpublished and missing outcomes as unlabeled. Group related edits together, balance by source and review a random sample of overlooked scenes. People choose what to publish, so success among those clips can overstate performance on new suggestions.

Start with a simple logistic model. Separate older training sources, later calibration sources and a final fresh test with unseen creators. Keep each source and its reposts together. Freeze the thresholds, inputs and budgets first. Compare the released picker, the scene experiment and random clips with equal time and count. Check coverage before ranking and after selection. Report results per creator and uncertainty by resampling whole sources. Check probability bands against observed success and compare mean squared probability error (Brier score) with always predicting the base rate. Show rank only until probabilities are reliable. Require fresh, independently graded evidence before claiming 75%.

## Published clip results

### 2026-12-29 · first viral pilot

**Viral coverage and viral pick hit rate are unmeasured in all modes.** No post with verified outcomes cleared both thresholds. That leaves the viral denominator empty. The two samples below overlap.

| Development sample | Frozen picks | Linked posts / distinct moments / uploads with links | Seven-day posts / moments | Unknown day seven | Absolute passes | Relative passes | Verified joint positives |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requested 44 uploads | 220 | 13 / 9 / 4 | 9 / 5 | 4 | 0/9 | 1/5 | 0 |
| Broader 98 unique uploads | 490 | 20 / 16 / 6 | 11 / 7 | 9 | 0/11 | 2/7 | 0 |

On each set, four posts with day-seven readings lacked enough prior history for the relative test. A separate search screened 43 official-channel Shorts. Of the 39 in plausible publication windows none reached the absolute floor by public total. We excluded them from grading because seven-day readings were unavailable.

The local pilot froze predictions with comments and replay hidden. It used differences between preview images during pauses, changes in speaking pace, caption cues, available reactions and 29 seconds of context. Its score is an untrained ranking. Nine of the 44 uploads had audio analysis. The remaining 35 used timing or preview data, including two with only preview images. The experiment ran locally against the scene branch. Frozen file SHA-256 prefix `7acbaf09ba55`.

### Did the picker cover previously published scenes?

These checks use any linked published range, regardless of performance. Past picks may have influenced what got posted. Human reviewers have yet to verify the payoffs.

| Trial | Picks touching a range on uploads with links | Distinct ranges touched | Last 10 seconds fully kept | Ranges touched before final ranking |
| --- | ---: | ---: | ---: | ---: |
| Requested 44, four with links | 6/20 | 5/9 | 2/9 | 9/9 |
| Broader 98, six with links | 9/30 | 8/16 | 3/16 | 16/16 |

Two of the 20 picks touched the same source moment. The trial contained 3/9 range centres and covered at least half of 2/9 ranges. The scene baseline touched 5/9, kept 2/9 endings and covered at least half of 4/9. The trial considered up to 25 candidates before choosing five. One post that cleared only the relative bar was first touched by the sixth suggestion. Its saved peak fell outside that cut. These small samples justify checking which scenes move down the list and which cuts lose their payoff.

The [2026-12-28 post-ranking check](plans/ledger-full-use.md) had 965 seven-day readings, including 797 linked to a moment. Pairwise ordering accuracy was 0.531 for the model, 0.527 for shorter clips first and 0.500 for chance. That grades the relative ordering of published posts.

## Live and VOD

### 2026-12-29 · first paired Twitch replay

**Four independent goals of at least 75% in the same build** apply to Live pick hits, Live major moments caught, Automatic VOD pick hits and Automatic VOD major moments caught. None reached the target on this run.

- **Pick hit rate (precision)** counts suggestions overlapping any viewer clip for a positive duration, divided by all suggestions. A pick gets one credit even when many viewers clipped it.
- **Major moments caught (recall)** counts distinct qualifying events found, divided by the number of qualifying events. Group viewer clips that overlap or end within 20 seconds of one another, including chains. A group qualifies with two distinct clippers or 500 total views. Require positive overlap with the final 10 seconds of the most viewed clip. Count a moment once. **Full payoff** means one suggestion contains that entire interval.
- Calculate each rate per recording, then average recordings equally. A recording with major moments and no picks has zero recall and undefined precision. Keep it in the recall result. Show exclusions and empty outputs. Pooled counts in the next tables give larger streams more weight, which explains why dividing them can differ from the headline rates.

**Primary development set** — 19 of 20 recordings had at least eight major moments, for 306 total. Every scored recording had picks. VOD top 10 means the first ten from a request for twenty picks.

| Mode | Hits / picks | Mean hit rate | Caught / major | Mean coverage | Full payoffs / caught | Clip seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Live replay | 222/367 | 61.16% | 56/306 | 22.74% | 18/56 | 9,153 |
| Automatic VOD | 252/375 | 66.14% | 121/306 | 47.40% | 85/121 | 18,381 |
| VOD top 10 | 137/190 | 72.11% | 81/306 | 33.17% | 61/81 | 10,720 |
| VOD requested 20 | 253/380 | 66.58% | 123/306 | 48.29% | 89/123 | 18,470 |

- Live reached 75% on hits on 6/19 recordings, coverage on 0/19 and both on 0/19. Automatic VOD reached those marks on 7/19, 3/19 and 1/19 respectively.
- Both modes caught 47 major moments, Live alone 9, Automatic VOD alone 74 and neither 176. Running both caught **130/306** pooled, averaging **50.51%** per recording. One major moment drew multiple Live picks, zero did in Automatic VOD.
- Suggestions overlapping a **major payoff** were 57/367 Live and 117/375 Automatic VOD. Live proposed clips a median of 16 seconds after their scored peak. The 90th percentile was 28.8 seconds.

**Separate single-channel development comparison** — four of five recordings qualified, with 42 major moments. All four had picks. Keep this sample separate from the primary set.

| Mode | Hits / picks | Mean hit rate | Caught / major | Mean coverage | Full payoffs / caught | Clip seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Live replay | 42/152 | 28.21% | 9/42 | 22.19% | 2/9 | 3,523 |
| Automatic VOD | 36/124 | 28.50% | 17/42 | 40.94% | 12/17 | 5,131 |
| VOD top 10 | 10/40 | 25.00% | 7/42 | 19.69% | 5/7 | 1,965 |
| VOD requested 20 | 25/80 | 31.25% | 13/42 | 33.75% | 8/13 | 3,469 |

Both caught eight, Live alone one, Automatic alone nine and neither 24. Together they caught **18/42**. No recording cleared either target in Live or Automatic VOD. No major event drew repeat suggestions within either mode. Live median and 90th-percentile proposal delays were 15 and 26.9 seconds.

**Limits of this first run.** The [Live replay](../tests/live_replay.py) consumed cached sound levels and chat in timestamp order with automatic cadence and chat delay. VOD used the whole recording, Any stream and Normal sensitivity. Viewer clips were hidden during selection. Live sound-event detection was off, VOD sound events were on and VOD spent twice as much clip time on the primary set. Delay measures recorded time from peak to proposal, excluding rendering. Successful saved cuts, matched budgets and a fair sound comparison remain open.

For the next paired run, freeze the revision and limits before playback, disable manual and learned adjustments, give both modes identical event inputs and match **both seconds and count** per recording. Check missed setups, repeats, actual cut failures and tail delay. Resample paired recordings for uncertainty. Check the single-channel and fixed budgets separately. Keep the unseen test sealed until one final evaluation.

[Pairing plan #330](https://github.com/allen1versonfr/ClipRadar/issues/330) · [Four separate targets #333](https://github.com/allen1versonfr/ClipRadar/issues/333) · [Twitch scoring](../scripts/rankmetrics.py) · [VOD evaluator](../scripts/eval_ranking.py)

### 2026-12-31 · Live with sound events and emotes, and clips that end 10 seconds later

The first run gave Live neither sound events nor channel emotes. This one gives it both, each sound reading only once Live's own scanner would have made it. With both off, the same script gives the first run's Live numbers exactly (222/367, 56/306). Same scoring as above. [Script](../scripts/eval_live.py).

| Set | Mode | Hits / picks | Mean hit rate | Caught / major | Mean coverage | Full payoffs | Clip seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 19 development | Live, 6.66.0 | 358/687 | 53.53% | 83/306 | 31.93% | 31 | 16,516 |
| | **Live, 6.67.0** | 372/674 | **56.74%** | 133/306 | **49.00%** | 101 | 24,609 |
| | Control: 6.66.0 starting 10 s sooner | 365/681 | 55.25% | 94/306 | 36.39% | 37 | 23,052 |
| | Automatic VOD, both versions | 252/375 | 66.14% | 121/306 | 47.40% | | 18,381 |
| 9 held out | Live, 6.66.0 | 172/306 | 54.89% | 39/150 | 28.74% | 13 | 7,942 |
| | **Live, 6.67.0** | 179/305 | **57.58%** | 57/150 | **41.33%** | 40 | 11,585 |
| | Automatic VOD, both versions | 132/190 | 69.55% | 56/150 | 39.96% | | |
| 4 single-channel | Live, 6.66.0 | 53/235 | 22.68% | 17/42 | 43.44% | 7 | 5,734 |
| | **Live, 6.67.0** | 57/236 | **24.37%** | 26/42 | **64.69%** | 16 | 8,443 |

- **Why 6.66.0 missed 223 development moments:** clip there without the payoff 116, under the bar 95, too close to another pick 5, no peak 4, only one or two people in chat 2, other 1. Live has no list to fill. 106 of the 116 had a candidate, none of the 95 did.
- **Change in coverage** (95% range from resampling recordings): +17.1 points (11.3 to 23.0) on development, up on 16 of 19 and down on none; +12.6 (7.8 to 17.3) held out, up on 8 of 9 and down on none. Hit rate held out: +2.7 (-0.4 to 6.4).
- The bar was set before the change was built, and the held-out set was opened once, with the code frozen. Longer clips overlap more by themselves, which the control is there to show. Live now spends more clip time than Automatic VOD.
- Viewers' clips of one moment can chain into a long stretch, so some picks counted as cut short may be of an earlier part of it.

## Vlog replay tests

### 2026-12-29 · 57 development vlogs

A **clip hit** means positive overlap with a replay segment scoring at least 0.45. A **peak** must score at least 0.55, start after the first minute and end more than 30 seconds from the end. Keep the highest centres more than 30 seconds apart. A clip gets three seconds of tolerance around a peak. Each clip counts once for hits and each peak once for coverage. One upload had no qualifying peak, so 56 can be graded on both. The last column records the old diagnostic of 75% on each replay measure on the same upload.

| Picker and budget | Clip hits | Peaks caught | Both replay checks |
| --- | ---: | ---: | ---: |
| 6.50.0, first five Automatic | 117/279 (41.9%) | 85/275 (30.9%) | 1/56 |
| Scene experiment, first five Automatic | 122/279 (43.7%) | 93/275 (33.8%) | 2/56 |
| 6.50.0, all Automatic | 166/481 (34.5%) | 111/275 (40.4%) | 0/56 |
| Scene experiment, all Automatic | 175/481 (36.4%) | 121/275 (44.0%) | 0/56 |
| 6.50.0, five × 30 s | 113/285 (39.6%) | 71/275 (25.8%) | 0/56 |
| Scene experiment, five × 30 s | 116/285 (40.7%) | 74/275 (26.9%) | 0/56 |
| Replay supplied, first five Automatic | 229/285 (80.4%) | 208/275 (75.6%) | 30/56 |
| Replay supplied, all Automatic | 311/486 (64.0%) | 259/275 (94.2%) | 20/56 |
| Replay supplied, five × 30 s | 232/285 (81.4%) | 193/275 (70.2%) | 25/56 |

The graph was hidden during selection except where marked supplied. Supplying the answer key checks graph following. Automatic can return fewer than five. First-five runtime rose from 11,973 to 12,480 seconds. The fixed budget kept both runs at 8,550 seconds. The local scene experiment used preview-image changes, dialogue pacing and surrounding context. Its entire candidate list reached 123/275 peaks (44.7%). Even taking every candidate, just 22/56 eligible uploads reached 75% replay coverage.

<details>
<summary>Other budgets and comparison sets, 6.50.0 → scene experiment</summary>

| Hidden replay | Clip hits | Peaks caught |
| --- | ---: | ---: |
| First three Automatic | 83/171 → 86/171 | 65/275 → 70/275 |
| First six Automatic | 132/329 → 141/327 | 92/275 → 103/275 |
| Request five in the app | 109/285 → 116/285 | 72/275 → 79/275 |
| Fewer, stronger | 91/233 → 96/234 | 55/275 → 59/275 |
| Before selection | 334/1,036 → 356/1,053 | 115/275 → 123/275 |
| Separate 16 gaming and challenge uploads, first five | 33/80 → 37/80 | 20/69 → 22/69 |
| Same 16, all Automatic | 58/181 → 62/182 | 34/69 → 36/69 |
| Same 16, five × 30 s | 33/80 → 33/80 | 15/69 → 16/69 |

On the original 57 at five × 30 seconds, prioritising viewer timestamp agreement produced 102/285 hits and 57/275 peaks. Matching quotes yielded 110/285 and 67/275. Reaction cues gave 114/285 and 67/275. The released baseline had 113/285 and 71/275. At identical cached inputs across 20 Twitch recordings and five separate recordings, Automatic and fixed picks stayed identical before and after the scene change.

</details>

### Two channel lists and one tour

Nine of 44 uploads had replay data for grading. Thirty-five were ungraded. Nine had saved sound analysis, including three with grades. The scene experiment used captions and previews together on 42 uploads and returned picks for 43. One chapter-only upload required manual review.

| Five × 30 s, replay hidden | Graphs / uploads | Hits, 6.50.0 → scenes | Peaks, 6.50.0 → scenes |
| --- | ---: | ---: | ---: |
| Channel A | 7/15 | 10/35 → 11/35 | 5/24 → 3/24 |
| Channel B | 1/28 | 1/5 → 5/5 | 1/6 → 3/6 |
| Long tour | 1/1 | 0/5 → 1/5 | 0/1 → 0/1 |
| All requested inputs | 9/44 | 11/45 → 17/45 | 6/31 → 6/31 |

No graded upload passed both replay checks. On the three graded uploads with audio, hits fell from 4/15 to 3/15 and coverage from 2/5 to 1/5. With both replay and timestamped comments withheld, picks caught 10/120 → 16/120 viewer marks on 14 uploads in A and 2/14 → 3/14 on 11 in B.

Three uploads overlap the original 57. Across **98 unique uploads**, 63 had replay data. The original 57 were selected for that reason. The six extra graded cases used timing only. Pooled fixed-length hits rose **120/315 → 130/315 (38.1% → 41.3%)** and peaks **75/301 → 79/301 (24.9% → 26.2%)**. Zero of 62 with peaks cleared both replay checks. The other 16 comparison uploads stay separate.

### Stricter pilot with comments and replay hidden

Five 30-second slots per upload. Removing comments changes the inputs. Use this table only for comparisons within this run.

| Sample | 6.50.0 hits / peaks | Scenes hits / peaks | Pilot hits / peaks |
| --- | --- | --- | --- |
| Original 57 | 103/285 · 59/275 | 103/285 · 57/275 | 92/285 · 53/275 |
| Requested nine with graphs | 10/40 · 8/31 | 16/40 · 6/31 | 11/45 · 3/31 |
| All 63 unique graded uploads | 111/310 · 65/301 | 115/310 · 61/301 | 101/315 · 55/301 |

6.50.0 used a timing approximation where cached audio was missing. The scene run returned picks on eight of nine graded uploads. The pilot caught 16 of 147 withheld viewer timestamps on 26 of the 44 requested uploads. The original and scene runs scored 12/134 and 19/134 on 25. Viewer timestamps are sparse. A low timestamp score can reflect a missing public label.

## Run history

Each row keeps its original test set and budget. The VOD figures below predate the paired test. The stored December 22 results are historical aggregates. The current experiments used development recordings only.

| Date (UTC) | Test | What changed |
| --- | --- | --- |
| 2026-11-18 | [4.52.1 VOD, 19 scored of 20](audits/ranking-baseline-2026-11-18.md) | Top 10 hit rate 70%, coverage 26%, weighted coverage 27%. Top five coverage 15%, top 20 coverage 38%, Automatic coverage 40%. |
| 2026-12-22 | [Sustained reaction test](audits/ranking-held-2026-12-22.md), 15 development VODs | Top 10 hit rate 69% → 73%, coverage 23% → 29%, weighted coverage 25.5% → 31.9%. Top 20 coverage 36% → 46%, full payoffs 70% → 75%, Automatic coverage 40% → 46%. |
| 2026-12-22 | Same published test, eight previously held back | Top 10 hits 74% → 75%, coverage 24% → 28%, weighted coverage 30.0% → 33.7%. Top 20 coverage 33% → 41%, full payoffs 59% → 74%, Automatic coverage 36% → 41%. |
| 2026-12-28 | [6.48.0, 57 vlogs](audits/vlog-picks-2026-12-28.md), hidden replay, Automatic | Hits 154/561 → 167/504, peaks 97/275 → 109/275. Mean length 30 → 36 seconds. 31 development and 26 comparison uploads. |
| 2026-12-29 | [6.49.0, same 57](audits/vlog-scenes-2026-12-29.md), Automatic | Hidden hits 167/512, peaks 109/275. Supplied replay raised peaks from 232/275 to 259/275. |
| 2026-12-29 | [6.50.0, same 57](audits/vlog-fallback-2026-12-29.md), hidden replay | Automatic peaks 109 → 111 of 275, hits 167/512 → 166/481. Five × 30 s hits 108 → 113 of 285, peaks 68 → 71 of 275. |
| 2026-12-29 | Local scenes, paired Twitch replay and published-clip pilot | Results above. The scene test and pilot are development experiments. The Twitch comparison uses saved proposals before export. |
| 2026-12-31 | [Live with sound events and emotes, 6.66.0 → 6.67.0](#2026-12-31--live-with-sound-events-and-emotes-and-clips-that-end-10-seconds-later), 19 development streams | Live hits 53.53% → 56.74%, coverage 31.93% → 49.00%. Nine held out: 54.89% → 57.58%, 28.74% → 41.33%. VOD unchanged. |

### Evidence and future updates

- [Vlog objective #206](https://github.com/allen1versonfr/ClipRadar/issues/206) · [Grading protocol](https://github.com/allen1versonfr/ClipRadar/issues/206#issuecomment-8200318068) · [Replay and timestamp results](https://github.com/allen1versonfr/ClipRadar/issues/206#issuecomment-8200316374) · [Replay scorer](../scripts/eval_vlogs.py)
- [Live versus VOD measurement #330](https://github.com/allen1versonfr/ClipRadar/issues/330) · [Live and VOD goals #333](https://github.com/allen1versonfr/ClipRadar/issues/333) · [Ranking plan](plans/ranking-eval.md)

Append a dated row and detailed results here for every run, including regressions. Record the revision, mode, data split, input signals, withheld labels, pick count, total seconds, exclusions, baseline and change. Include hit and coverage numerators and denominators, eligible and unknown counts, per-source pass rates and uncertainty. Link the scorer and evidence. Keep prior runs intact when a definition changes and rerun the baseline under the new rule. Publish only aggregates. Keep recordings, account histories and source matches private.
