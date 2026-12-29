# Vlog scenes and Most replayed, 29 December 2026

[Issue 206](https://github.com/allen1versonfr/ClipRadar/issues/206). Same 57 vlogs and 16 comparison uploads as
[the previous check](vlog-picks-2026-12-28.md), using their saved sound analysis, captions, comments and chapter times.
Automatic count and length. The seven earlier vlogs have the graph in the parent folder's youtube.json. Their
analysis is in cache_main, where the graph was deliberately blanked. Read the graph separately for scoring.

| Videos | Graph | Version | Peaks covered | Clips touching a replayed part | Mean length |
|---|---|---|---|---|---|
| 57 vlogs | visible | 6.48 | 232/275 | 261/552 | 46 s |
| 57 vlogs | visible | 6.49 | 259/275 | 311/486 | 37 s |
| 57 vlogs | hidden | 6.48 | 109/275 | 167/504 | 36 s |
| 57 vlogs | hidden | 6.49 | 109/275 | 167/512 | 34 s |
| 16 gaming/challenge | visible | 6.48 | 56/69 | 78/173 | 43 s |
| 16 gaming/challenge | visible | 6.49 | 68/69 | 93/156 | 35 s |
| 16 gaming/challenge | hidden | 6.48 | 33/69 | 56/181 | 35 s |
| 16 gaming/challenge | hidden | 6.49 | 34/69 | 56/182 | 34 s |

Run `python scripts/eval_vlogs.py score CORPUS --replay` to measure how well the picks follow the supplied graph.
Omit `--replay` to measure how well the app predicts it. The same graph supplies both the input and the measure in
the first case. The 94% coverage there says nothing about whether a human would post the clips.

The graph already contributed to the score. Now a local high can put its centre forward even if the scene is quiet.
Chapters and gaps of at least two seconds between caption lines guide automatic boundaries. These are clues to a
scene change. There is no picture analysis. This uses the existing vlog eligibility rules, including 300 caption
words, audio events, up to one hour and no chat.

Without the graph, boosting the strongest reaction in each scene caught one extra peak at the cost of 20 more clips
on the same 57 vlogs. Kept the previous ordering instead. The graph-hidden result still leaves 166 peaks uncovered.
Next check: judge whether the setup makes sense and the payoff finishes on a familiar vlog.
