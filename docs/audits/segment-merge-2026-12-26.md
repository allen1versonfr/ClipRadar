# Does Suggest segments keep one long activity together? (26/12/2026, for 6.41.0)

Reported: a giveaway of about three hours came out as some 20 segments. The app's log for that stream says 58 parts, and 33 of them were inside
the giveaway.

## Why

Each cut was judged on the six minutes around it. A giveaway that keeps going between a wheel, a list and a chat window looks different at every
one of those, so each got a cut, and nothing looked back at whether the stream as a whole had changed. Now every cut the picture alone made has
to be worth it over the whole stream (`segscan.worth`, at the cost `segscan.CUT_COST` already had). Cuts from the talk, a long pause, a new
game or your own segments are never dropped by it.

## Four long streams, against the segments their owner made

Learned from the other three streams each time, so none was judged with its own answers.

| Stream | Parts, 6.40.3 | 6.41.0 | The owner's edges found within 90 s, 6.40.3 | 6.41.0 | Within 4 min, 6.41.0 | Cuts too many, 6.40.3 | 6.41.0 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 (the shortest, 3.6 hours) | 12 | 5 | 4 of 5 | 3 of 5 | 3 of 5 | 4 | 0 |
| 2 | 38 | 20 | 6 of 6 | 5 of 6 | 6 of 6 | 31 | 14 |
| 3 | 15 | 13 | 6 of 6 | 6 of 6 | 6 of 6 | 8 | 6 |
| 4 (the giveaway) | 58 | 15 | 8 of 8 | 5 of 8 | 7 of 8 | 49 | 9 |
| **All** | **123** | **53** | **24 of 25** | **19 of 25** | **22 of 25** | **92** | **29** |

The giveaway itself went from 33 parts to 4.

**What it costs.** Three edges of 25 are no longer found at all. One is between two parts the owner gave the same name; the other two are around
six-minute parts on the shortest stream, which are now joined to what's beside them. Three more are found, but up to four minutes off.

## Five two-hour recordings, picture only

| Recording | Parts with no Twitch category, 6.40.3 | 6.41.0 | In Just Chatting, 6.40.3 | 6.41.0 |
| --- | --- | --- | --- | --- |
| 1 | 3 | 3 | 4 | 4 |
| 2 | 4 | 4 | 7 | 7 |
| 3 | 4 | 4 | 5 | 5 |
| 4 | 4 | 4 | 4 | 4 |
| 5 | 5 | 4 | 7 | 7 |

These weren't cut too much to begin with, and are left alone. Nobody has marked where their parts really change, so this says only that nothing
that was found there is lost.

## What it still gets wrong

- Stream 2 still has 14 cuts too many.
- A short part (six minutes or so) in the middle of a stream that looks much like the one beside it can be joined to it. Right-click a part to
  split it in two.
