# Does Suggest segments follow a stream out and about? (24/12/2026, for 6.33.0)

Three public Just Chatting streams by one streamer, who carries a camera about: a house, a car, a mall, a basketball court, a plane.
The changes of place or activity were written down from a picture a minute, before running anything on that stream. A cut within 90 seconds
of one counts. A cut near a smaller change, noted beforehand as fine either way, counts neither for nor against.

| Stream | Changes | 6.32.0 found | 6.33.0 found | Cuts too many, 6.32.0 | 6.33.0 |
| --- | --- | --- | --- | --- | --- |
| 9:22 hours, with everything said (Whisper base.en) | 12 | 2 | **10** | 10 | 5 |
| 6:15 hours, picture only | 10 | 4 | **7** | 3 | 2 |
| 4:03 hours, picture only | 7 | 4 | **7** | 0 | 0 |
| **All** | **29** | **10** | **24** | **13** | **7** |

Within 30 seconds, 6.33.0 found 18 of the 29.

**What this doesn't show.** The way of cutting was worked out on the first stream. How much a cut has to save (`segscan.CUT_COST`) was then
settled looking at all three, so other streams may do a little worse. It's one streamer's streams.

## What it still gets wrong

- Places that look alike: the living room to the kitchen, one lit room to another.
- A minute or two of silence still ends a part, which is most of the cuts too many on the first stream.
- A stream at a desktop, going between a browser, an editor and a waiting screen, is cut a lot: 28 parts in 5:50 hours in 6.32.0, and about as
  many now.

## Games

- A 5:55-hour VALORANT stream with its Twitch category is one part, before and after.
- With no category known, looking for stretches cut that stream at its matches: 14 parts, where 6.32.0 makes 4. So stretches are only
  looked for when the Twitch category is known, and never add a cut inside a game.
- The two made-up streams (`tests/fake_stream.py`) are cut exactly as before.

## How it works

`segscan.looks()` takes each frame's colours, rough layout and where it moves, and `segscan.stretches()` finds all the cuts together (kernel
change-point detection): the ones that leave each stretch most like itself, with every cut paid for. Before, each moment was compared with the
minutes around it, against a bar for that stream. The new part takes a few seconds on the 9-hour stream.

## One category all through (30/12/2026, for 6.56.1)

Stretches were only looked for when the category changed during the stream, so a VOD that was Just Chatting throughout was still cut the old
way. Two streams from issue 212 were run again, with what had been learned on the PC that uses the app (the start at 0:00 isn't counted):

| Stream | Tolerance | Changes | 6.56.0 found | Cuts too many | 6.56.1 found | Cuts too many |
| --- | --- | --- | --- | --- | --- | --- |
| 4:32 hours, one category | 60 s | 15 | 5 | 2 | **9** | 4 |
| 6:48 hours, three categories | 30 s | 13 | 7 | 4 | 7 | 4 |

The longest part of the first went from 2:11 hours to 0:49. The 2:04 hours of Fortnite in the second, taken as a stream of their own, went
from 3 parts to 1.

A stream recorded live has no category saved, so it's still cut the old way.

### The rest of issue 212

Three more changes, measured on those two streams and four streams recorded live (25 hours, no category saved), against the parts their
streamer's editor made by hand. What was learned from a stream was left out when it was scored. 53 changes, within 60 s:

| Version | Found | Cuts too many |
| --- | --- | --- |
| One category all through known | 40 | 38 |
| + a silence needs the picture to change a little too | 40 | 34 |
| + two changes can be 2 minutes apart, not 3 | **41** | **34** |

The hand-made parts favour what was there before: most were made from the suggestions, and joining two of them counts as a cut too many.

Tried and left out: a higher price for every cut (1.5 times: 11 fewer cuts too many, but 8 changes lost), a lower one (2 more found, 6 more too
many), the topic counting for more (1 more found, 10 more too many), and the camera's stretches on recordings with no category (1 fewer
found, 6 more too many). Knowing the category while recording was simulated and gained
nothing (40 found and 34 too many, or 38 and 33 with the stretches it turns on).

## Going back to what was on (issue 348, 30/12/2026, for 6.57.0)

The 30 cuts too many on the four recordings were looked at in pictures. About a third are real changes that were joined by hand (a match
starting inside a part named for something else), most of the others go back and forth inside one activity, and about 5 are the same room
with nothing new in it.

| | Recordings: found | Too many | Downloads: found | Too many |
| --- | --- | --- | --- | --- |
| 6.56.1 | 21 of 25 | 30 | 20 of 28 | 4 |
| 6.57.0 | 21 of 25 | **25** | 20 of 28 | 4 |

The limits (10 minutes, 0.15) were picked on these recordings. 10 to 12 minutes and 0.1 to 0.2 gave the same on them. A fifth
recording, not used for picking them, has 4 parts and none of them changed, so it says nothing either way.

Tried and left out: a smallest difference in the picture for any cut (it lost real changes on both downloads, whose rooms look alike), and
the rule on streams with a known category (it lost one change). The signals together, fitted on the other streams, could drop 7 to 9 of the
30 before losing more than one right cut. Rooms that look alike are not solved.

## Very long parts, and the same room (issue 348, 31/12/2026, for 6.58.0)

The two downloads were run again with their category hidden, the way a live recording of them would be. That cost far more than on the four
recordings from one desk: 20 of 28 changes found became 11. The stretches on every stream found 18, but lost 2 to 4 right cuts on the desk
recordings and cut a game into rounds. Looking for them only inside parts over an hour, with no game heard in them, keeps both:

| | Desk recordings (4): found | Too many | of which mistakes | Category hidden (2): found | Too many |
| --- | --- | --- | --- | --- | --- |
| 6.56.1 | 21 of 25 | 30 | 16 | 11 of 28 | 2 |
| 6.57.0 | 21 of 25 | 25 | 11 | 11 of 28 | 2 |
| 6.58.0 | 21 of 25 | **22** | **8** | **18 of 28** | 4 |

"Mistakes" are the cuts too many that show no real change in pictures taken either side of them, judged by eye. The others are real changes
that were joined by hand.

Where the second look finds nothing the camera stays put, and a cut with less than 0.3 between its two sides goes. On a fifth recording, not
used for picking any of this, that removed 2 of its 3 cuts, and the pictures show the same room and activity either side of both.
