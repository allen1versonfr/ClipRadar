# A new look: big video, posters and one voice

**Goal:** Clip Radar has looked the same for a long time: grey panels, thin outlines, a text menu, a small video. This plan
gives it a look of its own, built from what the app works with: tall clips, loud moments and caption lettering.

On 2026-12-22 the owner asked for a change, was happy to change old rules, kept green, and picked **option 3** (fresh colours,
a new Home and a rearranged Moments), asking for something more creative. **They approved this plan and its mock-ups the
same day**. Phase 1 is in 6.21.0, phase 2 (Moments) in 6.22.0 phase 3 (Exports and Schedule) in 6.23.0 and phase 4 (Results and the rest) in 6.25.0. **The plan is finished.** **The capital lettering in the
pictures was dropped** at the owner's request once they'd used it: everything is in Inter. The pictures below are mock-ups. Every name,
number and drawing in them is made up.

**Contents:** [1 The ideas](#1-the-ideas) · [2 Moments](#2-moments) · [3 Home](#3-home) · [4 Exports](#4-exports) ·
[5 Schedule](#5-schedule) · [6 Results](#6-results) · [7 The other screens](#7-the-other-screens) ·
[8 Rules that change](#8-rules-that-change-in-designmd) · [9 Speed](#9-speed-nothing-gets-slower) · [10 Phases](#10-phases) ·
[11 Tests](#11-tests) · [12 Risks](#12-risks) · [13 Decisions](#13-decisions) ·
[14 Kept in step with releases](#14-kept-in-step-with-releases)

---

## 1. The ideas

| Idea | What it means | Why |
|---|---|---|
| **The video is the star** | On Moments the clip is about 70% taller, with everything else around it | You judge a clip by watching it, and today it plays in a small box with black at both sides |
| **Skip and Keep are gates** | Two tall buttons either side of the video: Skip on the left, Keep on the right | It's the choice you make hundreds of times, so it sits next to what you're judging, like a swipe |
| **The room takes the clip's colour** | The space behind the video is a soft blur of that clip | Each clip feels different, and the black box goes. Only on Moments |
| **Clips look like clips** | Lists of clips become tall posters | You recognise a clip by its picture, not its file name |
| **The signal** | The loudness line, with green where clips were found, runs through Home and Moments | It's what the app really does, shown the same way everywhere |

Green stays the one accent: the main button, what's selected, progress and good scores.

## 2. Moments

![Moments with a tall clip](../images/plans/fresh-look/moments.png)

- **Left:** the clips as posters with title, score and length. The stream's name is at the top, so the title bar goes and the
  video gets its height.
- **Middle:** the clip, with Skip (`X`) and Keep (`Enter`) either side.
- **Right:** the title, then Clip, Captions, Text and Layout. **Look** shows six small pictures of this clip instead of six words.
- **Bottom, full width:** play, trimming and the whole stream. The first sample of option 3 squeezed the trimming bar into
  the right column. Here it's wider than it is today, so fine cuts get easier.
- **Behind ⋯:** what's used now and then: detection settings, deep scan, several at once, keyboard shortcuts. The −1f and +1f
  buttons and Set stay in the bottom bar on a wide window, and move to ⋯ on a small one.

- **After a skip**, the "why did you skip it" buttons (6.14.0) show for a moment under the Skip gate, where your eyes already are.
- **A running joke** in the clip (6.15.0) keeps its line and link, under the title on the right.
- **Drawing on the video**: dragging a facecam box and **Pick someone** (6.16.0) work on the big video. The gates sit outside
  the picture, so a drag never presses one.

**A wide YouTube edit** fills the width, and the gates move underneath:

![Moments with a wide YouTube edit](../images/plans/fresh-look/moments-wide.png)

**A small window** (1024 × 680) tucks the clip list behind a button, so the video and tools keep their room:

![Moments in a small window](../images/plans/fresh-look/moments-small.png)

**As built in 6.22.0**, with these differences: the −1f, +1f and Set buttons stay in the bottom bar at every size, "several at once"
stays on the clip list and the shortcuts stay in the Clip tab, where they were easy to reach. The Look pictures come from the
clip's thumbnail. Pop-up messages moved over the clip list, off the trim buttons.

**In the code:** `ReviewView.tsx` moves `rv-editor` and `Overview` into a new dock, and `rv-decide` into the stage. The state,
the shortcuts and the saving don't change. Posters are cropped from the wide thumbnails the app already makes, until a clip is
rendered and has its own.

## 3. Home

![Home](../images/plans/fresh-look/home.png)

- **One box for everything.** Today a finished video and a live stream have a card each. Here you paste any link, the switch
  under it moves to **Finished video** or **Live right now**, and the button's words follow. You can flip it yourself.
- **Settings are one line** with **Change** beside it. Everything that's there today is still there, Advanced and its **Use the
  chat in the picture** (6.16.0) included.
- **Where your clips are:** to go through, rendering, ready to post, scheduled, posted in the last 7 days. Each opens its screen; the first opens the
  newest video with clips left to go through.
- **Your streams** show a picture and the signal. **Carry on** opens one where you left off.
- **Watching for** is today's Targets, with their settings opening from the row.
- **Clips waiting for a game** (6.18.0) aren't rendering, so that count says "3 waiting" beside it, like the badge on Exports.

**In the code:** `VodCard` and `LiveCard` keep their settings and requests, and share one box. A Twitch channel link is live and
`/videos/` is finished. A YouTube link can be either, so it starts on Finished video. New: `/api/recent` sends a small curve
(about 120 points) and a thumbnail for each video, saved when it's analysed. Older videos show no signal until opened again.
The counts come from the queue, the schedule and Results, in one new `/api/overview` route.

## 4. Exports

![Exports as a wall of posters](../images/plans/fresh-look/exports.png)

- A clip being made **fills with colour from the bottom** as it renders, with the percentage on it.
  The number sits on a dark box: over real footage (a chess board) it couldn't be read without one.
- A clip held back by a game (6.18.0) stays grey and says **Waiting for the game to close**, or for Gaming mode to be turned off.
- A failed clip stays with the ones being made, marked in red with **Try again**.
- The panel on the right leads with one button that says what will happen: **Schedule for 6:40 pm**.
- **List** keeps today's table for ticking many at once. The app remembers which you use.

**As built in 6.23.0**, with these differences: scheduled and posted clips have groups of their own, so Ready to post holds only
what's left to do. TikTok and YouTube Shorts are two tabs in the panel. Uploading now is the TikTok tab's own buttons, as before.

## 5. Schedule

![Schedule as a week](../images/plans/fresh-look/schedule.png)

- The week as seven columns with the clip's poster at its time. Free times are dashed. Drag a clip to move it, or use the
  keyboard as today (`M` moves, `P` posts now, `Delete` unschedules).
- What needs you is one line at the top with the button that fixes it.
- **List** keeps today's view.

**As built in 6.23.0**, with these differences: a post can also be dropped on a day, where it keeps its time, and every move has Undo.
The posting rules are checked as for Move. In a narrow window the days go one under the other.

## 6. Results

![Results](../images/plans/fresh-look/results.png)

- One very big number, what it's compared with, then posts from best to worst with their pictures.
- The charts, reports and "Not enough posts yet" stay, under the list.

**As built (6.25.0):** the time picked at the top (1 wk to All time, the last month to start with) sets both the number and the list.
It's compared with the same length of time before, only when your posts go back that far. **Newest first** keeps the old order by day.
The list shows ten at a time. A clip on both sites is one row, ranked by its views together.

## 7. The other screens

Streamers, History, Export VOD, Segments and Settings get the new colours, lettering, buttons and menu, and keep their layout.
Settings keeps its search and every "?" explanation. That covers what History gained in 6.14.0 and 6.15.0: skip reasons,
Running jokes, Pick for a compilation and What it missed. Compilations (6.24.0) was built in the new look from the start.

**As built (6.25.0):** the last old greys and blues went from the timelines, ticks are green everywhere, stray "?" buttons sit beside
their label, and Settings marks where you are with a block, like the menu.

**The bar at the bottom stays**, though the mock-ups leave it out. It's where the app says what's recording, rendering, posting or
waiting for a game (6.18.0), and that there's an update. It shows on every screen while there's something to say and is gone
when there isn't, so the big video gets that height back. On Moments it sits under the trimming bar.

## 8. Rules that change in `DESIGN.md`

| Rule today | New rule |
|---|---|
| Greys: graphite, unchanged | Greys with a slight green tint |
| Inter for everything | Unchanged: Anton for big names was tried in 6.21.0 and dropped in 6.22.0 |
| A text menu, 160 px wide | The logo, then an icon with its name under it, 76 px wide, in three groups |
| The menu's current screen is green | Its icon is green, on a lighter block |
| Panels and buttons have thin outlines | Solid shapes. Outlines only on boxes you type in |
| Danger `#f05a5e` | `#fb8285`, readable on the new surfaces (at least 4.5:1) |
| The video sits on black | The video sits on a soft blur of itself, on Moments only |

Kept: dark only, one green accent, quiet motion, score colours, every setting explains itself, the app icon.

`Dial: ENERGY 3 / RHYTHM 2 / MOTION 2` (energy was 2).

## 9. Speed: nothing gets slower

- **Exports:** not touched. This is only how the app looks, so a clip takes as long to make as before.
- **The blur** is the clip's thumbnail shrunk to a few pixels and stretched, made once per clip. No live blur filter.
- **The bigger preview** must hold the frame rate it has today, measured before and after with a Look on. If it can't, the
  preview keeps drawing at today's size and is only shown larger.
- **Posters** load as they scroll into view.
- **Beside a game:** since 6.18.1 the window stops drawing behind a full-screen game. The new look must keep that, so nothing new
  gets a timer or animation of its own that runs while the window is hidden or behind a game.

## 10. Phases

Each is its own release, so the app always works and one can be undone without the others. Other
updates ship in between, so a phase takes the next free version number when it's ready.

| Phase | What | State |
|---|---|---|
| 1 | Colours, lettering, buttons, menu, and Home | **Done, 6.21.0** |
| 2 | Moments: big video, gates, bottom bar, Look pictures, and the logo in the menu | **Done, 6.22.0** |
| 3 | Exports wall and Schedule week | **Done, 6.23.0** |
| 4 | Results, then a pass over the other screens and new README pictures | **Done, 6.25.0** |

An early sample of phase 1 in the real app is kept in [commit 4e0e447](https://github.com/allen1versonfr/ClipRadar/commit/4e0e447)
as a starting point. It came before the mock-ups, so the mock-ups win where they differ.

## 11. Tests

- The browser tests for each screen, updated in the same phase, and every shortcut checked again on Moments.
- The accessibility test (`tests/test_web_a11y.py`) on every screen: contrast, keyboard and focus.
- Pictures of every screen at 1920, 1366 and 1024 wide and at phone width, with nothing cut off or scrolling sideways.
- Each screen empty, loading and failed, not only full.
- Preview frame rate before and after.

## 12. Risks

| Risk | What we do |
|---|---|
| You reach for a button that moved | Shortcuts don't change, and the release notes show old and new places |
| Something used often ends up behind ⋯ | Phase 2 ships alone, so it's quick to move back |
| A crop hides the face in a poster | Use the clip's own framing when it's known, the middle when it isn't |
| Gates get pressed by accident | Undo works as today, and Skip can always be moved back to review |

## 13. Decisions

Settled when the owner approved the plan on 2026-12-22:

1. Build it as the mock-ups show it.
2. Skip is on the left and Keep on the right.
3. Exports opens on the wall the first time, then on whichever view was used last.

## 14. Kept in step with releases

Other updates ship while this is being built. Each one is checked against this plan, and again right before each phase starts.

**Checked up to 6.31.1 on 2026-12-23.** The last part shipped in 6.25.0. Nothing more needs checking against this plan.

| Version | What it means here |
|---|---|
| 6.13.0 | Nothing: Export VOD keeps its layout |
| 6.14.0 | The skip reasons need a place beside the Skip gate (§2) |
| 6.15.0 | The running joke line on Moments (§2); History's new parts keep their layout (§7) |
| 6.16.0 | Facecam boxes and Pick someone on the bigger video (§2); a new choice in Home's Advanced (§3) |
| 6.17.0 | Looks, which §2 shows as pictures, and Save picture, which stays in the Clip tab |
| 6.18.0 | Clips and titles wait for a game: Home's count (§3), Exports (§4) and the bar at the bottom (§7) |
| 6.18.1 | The window stops drawing behind a game, and the new look must keep that (§9) |
| 6.18.2 | Nothing: fixes to time estimates and song checks |
| 6.19.0 | Nothing: titles use a lighter model |
| 6.20.0 | **Make titles while I play** in Settings keeps its place and explanation (§7). Exports of whole VODs and segments wait for a game too; their screens keep their layout |
| 6.21.0 | Phase 1 of this plan |
| 6.22.0 | Phase 2 of this plan, and the capital lettering taken out |
| 6.23.0 | Phase 3 of this plan |
| 6.23.1 | Nothing: a fix to captions that timed out |
| 6.24.0 | Compilations, a screen of its own in the new look, with Exports' posters. The menu has eleven screens (§7) |
| 6.25.0 | Phase 4 of this plan, the last |
| 6.26.0 | A 7TV button beside the title on Moments (§2), and Select all unposted on Exports' Ready heading (§4). Both use the new look |
| 6.27.0 | Nothing: facecams are found better, on the same screens |
| 6.28.0 | A fifth tab, Sounds, on Moments (§2), who says each line in its Captions tab, and one more tick under Targets' Alerts (§3). The preview's text is the finished video's size. All in the new look |
| 6.29.0 | Right-click menus on Segments' and Export VOD's timelines and lists, to split a segment, and a Split button. In the new look |
| 6.30.0 | In Segments, green moves from Export to Upload all to YouTube once there's a set to upload: one main action, as the plan has it |
| 6.31.0 | Uploads finish by themselves on one YouTube page: only wording and a progress line changed on screen, in the plan's plain text |
| 6.31.1 | YouTube uploads get past its "still checking" question, and the upload window always shows: nothing on screen changed |
| 6.32.0 | Look at the picture, a setting under Settings › Content check, and its flags in Moments. In the new look |
| 6.33.0 | Nothing: Suggest segments finds more changes of place, on the same screen |
| 6.34.0 | Select all, a score list and months in the time list on Compilations, beside Add the best 10, with the same button. No limit on clips, so the list of picked ones scrolls on its own |
| 6.35.0 | Save horizontal backups in Settings › Export format, a row in Storage, and a few lines under Shape on Compilations. The same controls as around them |
| 6.36.0 | Horizontal backups are unedited: the same controls, one hover text reworded |
| 6.37.0 | Upload buttons on Compilations › Made: Exports' own panels, behind the same TikTok and YouTube tabs |
| 6.38.0 | Compilations: a Censoring choice under Shape, the same segmented control |
| 6.39.0 | Export VOD: a Thumbnail panel, and its editor in a big window: preview and choices left, controls right |
| 6.40.0 | The same thumbnail panel, smaller, in the YouTube boxes on Segments and Compilations; Make all thumbnails is a plain button beside the green Upload all |

