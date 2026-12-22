# Ranking: a reaction that keeps going, 2026-12-22

The [2026-11-18 baseline](ranking-baseline-2026-11-18.md) suggested looking for signals that see a sustained build and not
only a spike. This adds one: the average reaction in the 45 s around a second counts towards that second's score
(`HELD_*` in `src/analysis.py`).

**Status: not final.** The held-out VODs haven't been scored yet. The change ships only once they have, and their result
belongs here, passing or not.

## How it was run

- 17 of the 20 main VODs could be downloaded again; 15 have at least 8 truth moments and are scored. Some have fewer
  viewers' clips than in November, so these numbers aren't comparable with the baseline's: both sides were scored on the
  same new corpus.
- The app's defaults ("Any stream", Normal sensitivity), the laughter detector on, the viewers' clips switched off.

## Results on the main VODs

| Metric | Before | After |
|---|---|---|
| Weighted recall@10 | 0.255 | 0.319 |
| Recall@20 | 0.359 | 0.464 |
| Payoff kept | 0.696 | 0.751 |
| Clips on Automatic | 26.3 | 20.2 |
| Recall of the Automatic list | 0.402 | 0.457 |

## What was tried

- Windows of 20 to 45 s and several weights: all better than before, 30 to 45 s best, with little between them.
- Less loudness, or more chat, without the new signal: no better than before.
- The first version averaged the whole score. `tests/test_reactions.py` caught it making a clip of a song chat was
  vibing to, so plain loudness is left out of the average, and reactions under 0.5 points don't count towards it. The
  results are within noise of the first version's.

## Limits

- The settings were picked on these VODs, which is why the held-out ones matter.
- Not used live (the seconds after a moment aren't there yet) or on videos without chat (none were tested).
- Only the default stream type was scored.
