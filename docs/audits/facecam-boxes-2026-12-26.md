# Do the facecam boxes fit, and keep up? (26/12/2026, for 6.41.0)

Reported: the facecam is drawn too big, and moving facecams aren't followed.

## How it was measured

Nine recordings: five two-hour ones in low resolution (284 x 160), and four streamers' own moments in 1080p. Seven clips of up to 45 seconds
from each, in two rounds with different clips: 126 clips, 5,287 frames, one a second. In each frame the same face detector looked for people,
and what a Cam + game clip shows of the box at that second (moved, if it glides) was compared with it. Clips that got worse were looked at
one by one between runs, which found four faults in the new code; the numbers are from the finished code, on the same clips.

- **Whole face**: at least 90% of a face is in the box. **Cut off**: part of it is. **Empty**: a face is in the picture, but not in the box.
- **Past the border**: how much of what's shown is outside the camera's own border, where one was found.
- **Drift**: how far the face is from the middle of the box, in box widths.

## Results

| | Frames with a face | Whole face, 6.40.3 | 6.41.0 | Cut off, 6.40.3 | 6.41.0 | Empty, 6.40.3 | 6.41.0 | Past the border, 6.40.3 | 6.41.0 | Drift, 6.40.3 | 6.41.0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Round 1 | 2,408 | 1,937 | **2,092** | 166 | **80** | 305 | **236** | 11.1% | **0%** | 0.114 | **0.087** |
| Round 2 | 2,367 | 1,901 | **2,079** | 132 | **61** | 334 | **227** | 13.7% | **0%** | 0.119 | **0.109** |
| **Both** | **4,775** | **80%** | **87%** | **298** | **141** | **639** | **463** | | | | |

| Recording | Whole face, round 1, 6.40.3 | 6.41.0 | Round 2, 6.40.3 | 6.41.0 | Boxes that glide |
| --- | --- | --- | --- | --- | --- |
| Low resolution 1 | 202 of 222 | 202 | 197 of 209 | 197 | 2 |
| Low resolution 2 | 238 of 279 | 279 | 241 of 275 | 254 | 13 |
| Low resolution 3 | 232 of 277 | 252 | 163 of 264 | 207 | 16 |
| Low resolution 4 | 179 of 226 | 181 | 167 of 208 | 168 | 8 |
| Low resolution 5 | 206 of 253 | 224 | 172 of 249 | 188 | 12 |
| 1080p, 1 (changes scene a lot) | 186 of 289 | 246 | 241 of 312 | 290 | 10 |
| 1080p, 2 (out and about) | 271 of 299 | 282 | 213 of 262 | 219 | 12 |
| 1080p, 3 | 164 of 298 | 168 | 246 of 300 | 271 | 11 |
| 1080p, 4 | 259 of 265 | 258 | 261 of 288 | 285 | 5 |

## What was wrong

1. **Too big.** Boxes cut the way you cut them before were never held inside the camera's border; only automatic ones were. On one recording 39%
   of what was shown was the page behind the camera.
2. **Off the face.** A box was cut to its place around its own middle, not around the face.
3. **On an empty corner.** When a scene changed from a small camera to one filling the picture, the bigger face was thrown out as someone in a
   video, and the box stayed where the camera had been.
4. **Not moving.** A box only ever jumped between places, so someone walking about in front of a camera that fills the picture left it.
5. **One camera of a call.** Two cameras side by side aren't in a corner, so the second was thrown out.
6. **Corrections on the wrong camera.** A box dragged around one person was kept for another, and used in every clip.

## Rendering

The filters FFmpeg is given were compared for 144 combinations of layout, shape, cameras, punch-in and boxes. All are the same as in 6.40.3,
apart from Cam only with several cameras in a wide clip, which is changed on purpose. A box that glides is one moving crop inside FFmpeg: 9.8
seconds for a 30-second clip, against 9.7 to 10.1 for a still one. No Python runs per frame. The bigger titles do cost something: about 0.8 seconds
more on a 30-second clip on the processor, for a title that now fills two lines. Without a title, both versions take the same.

## What it still gets wrong

- In one frame in ten with a face, no box is on one. Some of those are people in a video being watched, which is right; others are a
  camera seen for only a few seconds.
- Someone very close to the camera, moving a lot, is still cut off now and then: a place that's wide and low has no room to spare.
- A camera next to a page that never changes (a call in a chat app) may have no border found at its bottom, and the box then runs past it. Drag
  a box around the camera to fix it for the whole video.
- Two clips of the 126 have a whole face in at least four frames fewer than before.
- Where a face is, is looked at about every two seconds, so someone who runs across the picture is out of the box for a moment.
