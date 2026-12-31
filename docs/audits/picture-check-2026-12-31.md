# The picture check, rebuilt (31/12/2026, for 6.60.0)

Issue 187: the check from 6.32.0 worked badly on real clips. This is what was wrong, what was tried and what ships. The first
measurements, on pictures only, are in [picture-check-2026-12-24.md](picture-check-2026-12-24.md).

"Clips" are the owner's own finished clips from recorded streams. The code was run as shipped, on the owner's PC (12 processor
threads), low priority, on copies of the settings.

## Before and after

| | 6.32.0 | 6.60.0 |
| --- | --- | --- |
| Real guns caught, large and clear (560 pictures) | 53% | 89% |
| Pictures with no gun taken for one (66) | 17% | 2% |
| Smoking caught, large and clear (610 pictures) | 14% | 70% |
| Pictures that only look like smoking, flagged (312) | not measured | 12% |
| Clips flagged wrongly | 11 of 195 (5.6%) | 1 of 160 (0.6%) |

- The new picture figures are for pictures the classifier wasn't fitted to (cross-validation).
- The two rows of clips are different clips. The 160 were picked at random from 37 streams, used for nothing else, and run once with
  the limits already fixed. The wrong flag is a game's drawn character taken for smoking.
- All 11 of the old wrong flags were nudity, on one stream with white clothes and a white room. None of them is flagged now.

## What it still misses

- **Small things.** Guns pasted into stream frames at a small size: 11% caught. Smoking: 8%.
- **The one real gun found in the clips**, in view for about 5 seconds, is still missed. It scores 1.7 where 2.0 is needed.
- **No clear smoking was found in the clips**, so how much it catches on a stream isn't known.
- **How much nudity it catches wasn't measured**: no nude pictures were used. The makers publish 98.56% (Marqo) and 99.5% on the
  highest level (Freepik). Both have to agree now, so it misses more than either alone.

## Cost

Time and processor time for a minute of clip, without FFmpeg reading the frames in the processor time (the same in both).

| | 6.32.0 | 6.60.0 |
| --- | --- | --- |
| Most clips: time | 2 s | 5 s |
| Most clips: processor time | 4 s | 7.5 s |
| Close-ups of a person on a bed or in light clothes: time | 7 s | 17 s in the middle, 29 s at worst |
| Processor threads at most | 4 | 2 |
| Memory while it looks, on top of the app | 270 MB | 680 MB |
| Memory it keeps afterwards | 230 MB, until the app closes | 60 MB |
| Download, once | 118 MB | 209 MB |

It doesn't use the graphics card. It's off unless switched on, and looks at each clip once.

Every other frame is looked at first. Something has to be in two frames in a row, so the ones between are only looked at beside a
hit. The flags are the same as looking at every frame (tests/test_visual.py goes through every case) for about half the work.

## How it works now

SigLIP 2 still turns each frame, and three closer squares of it, into numbers. Before, those were compared with written
descriptions. Now a small classifier fitted to pictures reads them (scripts/visual_heads.py, 7 kB). It was fitted to public pictures of
guns and smoking, look-alikes, and frames of clips without either. Limits: 2.0 for a gun, 1.8 for smoking.

## Tried and left out

| What | Result |
| --- | --- |
| OWLv2, which searches a frame for objects | Found 16 of 18 small guns, and the real one. Took a microphone arm and a fringed sleeve for guns too. 5 to 12 s a frame, and 1.9 GB of memory |
| SigLIP 2 on 15 closer squares | About 15% of small guns before the wrong flags got too many |
| Fights, a classifier on 319 security-camera videos | 82% caught, but 42% of calm videos taken for fights. With a stricter limit, 62% and 26% |
| Blood, pills | No sound test pictures, so nothing was built |

## If it's taken further

Small guns need a detector that is both light and trained on real rooms. A model like that would have to beat 11% on small guns, keep to
2 wrong flags in 100 clips, and take under 10 s for a minute of clip.
