# Does the picture check see what it should? (24/12/2026, for 6.32.0)

`src/visual.py` looks at a frame every 2 seconds. A flag needs the same thing in two frames in a row. The numbers below are
from public picture sets and the code as shipped, on a 4-core Linux machine. No clips of real streams with these things in them
were tested.

## False alarms

| What | Looked at | Flagged |
| --- | --- | --- |
| Gameplay videos (Apex, Arc Raiders, Battlefield, Counter-Strike 2, Cyberpunk 2077, Elden Ring, Minecraft, Valheim and others) | 16 videos, up to a minute of each | 0. Two single frames looked like a real gun, never two in a row |
| Game pictures | 516 | 0 |
| Everyday photos (people doing things, objects, rooms) | 403 | 3: two as a gun, one as nudity |
| Photos of people not smoking, picked to look alike | 47 | 0 |

The game pictures and everyday photos were run with the smoking limit at 0.5. At the 0.3 that ships, other pictures from the same sets
(522 game pictures and about 2,000 photos) gave no smoking flag in games and 2 per 1,000 or fewer in photos.

## What it catches

| What | Pictures | Caught |
| --- | --- | --- |
| Real weapons, two sets | 208 | 104 (50%) |
| Smoking | 150 | 47 (31%) |

These are single pictures. A clip gives it several chances, but it also needs two frames in a row, so the share for clips isn't
known. The smoking limit was lowered from 0.5 to 0.3 after looking at pictures from the same set, so its 31% may be a little kind.

**Nudity wasn't measured here**: only that everyday and game pictures aren't taken for it. Its model's makers publish 98.56% right on
their own 20,000 test pictures. Clip Radar asks a second model to agree, which makes it miss more than that.

## Left out

- **Fights:** about 15% caught.
- **Blood, pills and other drugs:** no test pictures good enough to say.
- **A game's guns** are left alone on purpose.

## Cost

The two models take about 0.14 s a frame on one or two cores, so 4 seconds for a minute of clip, plus reading the frames: under a second when the
video has a keyframe every 2 seconds, as Twitch VODs do, and about 4 seconds for a minute when it hasn't. It runs beside the encode.
