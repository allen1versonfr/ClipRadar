# Views baseline, 2026-12-17

Can a model trained on how the owner's posted clips did after 7 days put the better posts above the worse ones? This is
the offline check from `docs/plans/learning-from-views.md` §8.4. Its verdict sets the default for **Use views when
ranking clips** in Settings › Views.

**What this measures:** only clips that were posted. Clip Radar can't know how the moments that were skipped would have
done, so this can't prove views find better moments overall. It shows whether, among posted clips, a model put the ones
that did better above the ones that didn't. Counts are each site's public ones.

## How it was run

```
python scripts/eval_views.py DATA --out views_eval
```

- **Data:** a copy of the owner's data folder taken on 2026-12-17 (the originals were never opened for writing). The
  ledger was copied with SQLite's backup API and migrated to schema 4 on the copy.
- **Samples:** 402 Shorts with a true 7-day milestone reading (354 TikTok, 48 YouTube), one TikTok and one YouTube
  account. 279 of them have a moment with signals, the rest predate signals being kept.
- **Rolling origin:** from the 21st post on, each post is predicted by a model trained only on posts whose 7-day reading
  was a week or more older. 51 posts were predicted.
- **Run time:** 5.7 s.

## Result

| Method | Concordance | Spearman | Top-half hit rate |
|---|---|---|---|
| Views model | 0.460 | -0.116 | 0.440 |
| Coin toss | 0.500 | 0.000 | 0.520 |
| Clip Radar's grade | 0.545 | 0.134 | 0.560 |
| Keep/skip model | 0.571 | 0.197 | 0.680 |
| Shorter first | 0.514 | 0.043 | 0.560 |

Views model minus each baseline, concordance, with a 90% bootstrap interval:

| Against | Difference | 90% interval |
|---|---|---|
| Coin toss | -0.040 | -0.120 to +0.043 |
| Clip Radar's grade | -0.085 | -0.207 to +0.039 |
| Keep/skip model | -0.111 | -0.234 to +0.011 |
| Shorter first | -0.054 | -0.180 to +0.072 |

Sanity: shuffled labels gave 0.491 (about 0.5 expected), and no post was learned from after it was predicted.

Leaving each signal out barely moved the views model (the biggest drop, scream, was 0.021), so no signal carries it.

## Verdict

**Default: Off.** The bar was 60 posts or more and beating Clip Radar's grade by 0.05 with the interval above 0. The
views model did worse than a coin toss here. The app's own self-check agrees: on the newest 70 posts it got 52% of
pairs right, so even with the setting on it would move nothing yet.

What did show up is not about the clips' moments: one streamer's clips did clearly worse than the others (42% against
65%, 188 and 193 posts), and posting between 22:00 and 01:00 did clearly better on TikTok. Both are shown on Results as
"What's working" and "When your posts did best", which don't touch ranking.

Run this again once there are a few hundred more posts with signals; if the views model clears the bar, the default can
become A little.
