# Ranking: a reaction that keeps going, 2026-12-22

The [2026-11-18 baseline](ranking-baseline-2026-11-18.md) suggested looking for signals that see a sustained build and not
only a spike. This adds one: the average reaction in the 45 s around a second counts towards that second's score
(`HELD_*` in `src/analysis.py`).

**Result:** it passes the rule for ranking changes (`docs/plans/README.md`) on the main VODs and on the held-out ones,
which were scored once, after the settings were final. The held-out gain is smaller.

## How it was run

- 17 of the 20 main VODs could be downloaded again; 15 have at least 8 truth moments and are scored. Some have fewer
  viewers' clips than in November, so these numbers aren't comparable with the baseline's: both sides were scored on the
  same new corpus.
- The app's defaults ("Any stream", Normal sensitivity), the laughter detector on, the viewers' clips switched off.

## Results

`score --baseline main` on each set, before and after.

| Metric | Main (15 VODs) | Held out (8 VODs) |
|---|---|---|
| Weighted recall@10 | 0.255 → 0.319 | 0.300 → 0.337 |
| Recall@10 | 0.23 → 0.29 | 0.24 → 0.28 |
| Recall@20 | 0.36 → 0.46 | 0.33 → 0.41 |
| Precision@10 | 0.69 → 0.73 | 0.74 → 0.75 |
| Payoff kept | 0.70 → 0.75 | 0.59 → 0.74 |
| Clips on Automatic | 26.3 → 20.2 | 24.9 → 21.5 |
| Recall of the Automatic list | 0.40 → 0.46 | 0.36 → 0.41 |
| Weighted recall@10, chatting | 0.248 → 0.283 (10 VODs) | 0.286 → 0.319 (5 VODs) |
| Weighted recall@10, variety | 0.392 → 0.551 (3 VODs) | not judged (1 VOD) |

Per VOD, weighted recall@10 went up on 16 of the 23, stayed on 5 and dropped on 2 (by 0.04 and 0.08).

## What was tried

- Windows of 20 to 45 s and several weights: all better than before, 30 to 45 s best, with little between them.
- Less loudness, or more chat, without the new signal: no better than before.
- The first version averaged the whole score. `tests/test_reactions.py` caught it making a clip of a song chat was
  vibing to, so plain loudness is left out of the average, and reactions under 0.5 points don't count towards it. The
  results are within noise of the first version's.

## Limits

- The changes in the top 10 are small next to the spread between VODs (about ±0.2). What makes them believable is that
  nearly every VOD moved the same way.
- One IRL VOD (`agaamuza_2924165363_0`) now gets 4 clips on Automatic, none of them clipped by viewers, though its top 10
  got better. The held-out IRL VOD gets 11. IRL has too few VODs here to judge.
- One held-out VOD couldn't be downloaded and three main ones couldn't be used.
- Not used live (the seconds after a moment aren't there yet) or on videos without chat (none were tested).
- Only the default stream type was scored.
