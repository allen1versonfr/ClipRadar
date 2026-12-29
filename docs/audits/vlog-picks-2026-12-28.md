# Better automatic picks on vlogs, 2026-12-28

[Issue 206](https://github.com/allen1versonfr/ClipRadar/issues/206): on YouTube videos without chat, automatic picks missed
about half of the moments viewers rewatch most. This changes the order moments are ranked in (`src/vlogrank.py`, 6.47.0).

**Result:** more rewatched moments caught with fewer clips, on vlogs it was tuned on and on vlogs it had never seen. It is
an improvement, not a solution: well over half are still missed.

## How it was measured

- 57 vlogs with a Most replayed graph, from seven channels: the seven saved for the picture study of the same day, and 50
  new ones (sound, captions and comments only). 26 of the new ones were set aside before any result was seen.
- The graph is the answer key and is taken out before ranking. The scoring rules are issue 206's
  (`scripts/eval_vlogs.py`), and give the same 19/36 and 26/64 as before on the seven saved vlogs.
- **Random** is what as many clips of the same lengths catch when put anywhere. Longer clips catch more by luck alone. One
  version here seemed to catch 134 moments, and it was only because its clips were twice as long.
- Two versions were chosen on the tuning vlogs and tried once on the ones set aside. The better one was then cut down to
  eleven signals, and how scores are handed out and where clips are cut were settled with both groups in view. So the
  figures for the set-aside vlogs below are a little kinder than a first look would be.

## Results (Automatic, as the app runs it)

| Videos | | Moments caught | Random | Clips on a rewatched part | Random | Clip length |
|---|---|---|---|---|---|---|
| Tuning (31) | before | 61/137 | 32 | 90/316 (28%) | 62 | 30 s |
| | after | 67/137 | 34 | 93/284 (33%) | 61 | 36 s |
| Set aside (26) | before | 36/138 | 28 | 64/245 (26%) | 57 | 30 s |
| | after | 42/138 | 27 | 74/220 (34%) | 53 | 35 s |
| **All vlogs (57)** | before | 97/275 | 59 | 154/561 (27%) | 119 | 30 s |
| | **after** | **109/275** | 61 | **167/504 (33%)** | 113 | 36 s |
| Gaming and challenge videos (16) | before | 31/69 | 18 | 50/196 (26%) | 41 | 27 s |
| | after | 33/69 | 21 | 56/181 (31%) | 43 | 35 s |

- Above random, all vlogs: 10.6 more moments (90% interval 0.1 to 21.4) and 18.3 more clips on a rewatched part (3.7 to
  33.2). The first only just clears luck.
- Gaming and challenge videos: no real difference above random, 0.9 fewer moments (-8.4 to 6.4) and 4.1 more clips on a
  rewatched part (-2.4 to 11.5). They were only checked to see that they didn't get worse.
- With the real graph used, as the app does when YouTube has one: 218 to 232 of 275 caught, 264/612 (43%) to 261/552 (47%).
- Streams with chat don't use it: 197 automatic picks on 8 Twitch streams are identical.

## What the missed moments share

How well a signal separates rewatched seconds from the rest, on the first 15 new vlogs (0.5 is a coin flip):

| Signal | |
|---|---|
| Less talking than usual | 0.66 |
| Comments that name a time | 0.60 |
| The whole score, before | 0.57 |
| Captions that land | 0.53 |
| Loudness | 0.46 |

- **Loudness said little.** It looked useful on the first seven vlogs (0.70) and didn't hold on other channels.
- **Rewatched parts have less talking**: something is happening, or being shown.
- **Any comment nearby matters more than its likes.** Only giving comments more weight made the picks no better.
- What's on screen, as new scenes or moving faces, didn't help in a separate study of the seven saved vlogs.

## The change

A fixed formula (logistic regression, eleven weights, no model file) orders the moments of a video with no chat, with
captions, and up to an hour long. The video's own scores are then handed out in that order, so 0-100 scores and the lowest
score you set mean what they did. Where a clip starts and ends still comes from the sound.

## What it doesn't show

- Rewatched isn't the same as a good clip. Some parts are gone back to because people skipped an advert.
- 2% of clips had almost nobody speaking before, and 7 to 9% did in the larger version tried first.
- The recordings were scored without their picture, so nobody has judged the new clips by eye.
