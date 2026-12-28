# Clip Radar design direction

Set by the product owner on 2026-10-23 (answers to four questions). Applies to the app's UI (`web/`). Values marked *chosen by the agent* were
picked to carry out the owner's answers and can be changed here.

On 2026-12-22 the owner asked for a change and approved [a new look](docs/plans/fresh-look.md), which replaces some of these
rules. It ships in four updates. The first (6.21.0) brought the colours, lettering, menu and Home described here; the
screens it hasn't reached yet keep their old layout in the new colours.

## Identity

- **Personality: energetic creator app.** Punchy and confident: bigger type, more contrast, feels fast.
  It is still a tool you work in for hours, so the energy comes from type, contrast and one strong
  accent, not from decoration.
- **Theme: dark only.** Footage reads best on dark, like a video editor. No light theme.
- **Motion: subtle.** Short transitions when screens and panels change. Nothing moves on its own except
  progress. Everything respects "reduce motion" in Windows.

## Colour

- **One accent: electric green.** It replaced the old signature yellow. Used only for the
  main action on a screen, the current selection (the menu's current screen stays green, the owner's
  choice on 2026-12-04), and progress, never as decoration. Set by the owner on 2026-12-04: states that
  are the usual outcome (Ready, Posted) are plain text in lists, so green on a screen points at what to do.
  - `--accent: #2fe36f` (*chosen by the agent*: a saturated green that reads as "go" and holds 10:1+
    contrast on the graphite surfaces)
  - `--accent-2: #22c75d` (hover / pressed)
  - `--accent-soft: rgba(47, 227, 111, .12)` (selected rows, active tab backgrounds)
  - `--on-accent: #06140b` (text on green)
- **Greys have a slight green tint** (2026-12-22; graphite before): `--bg0 #080c0a`, `--bg1 #0e1411`, `--bg2 #161e19`,
  `--bg3 #212c25`, `--bg4 #2e3c34`, lines `#212c25` / `#3a4a41`.
- **Solid shapes, few outlines.** A panel or a main button is a block of colour. Outlines are for boxes you type in, and
  small secondary buttons.
- **Text:** `--tx0 #f0f5f2`, `--tx1 #bdc8c1`, and `--tx2 #9aa89f`, the dimmest, which still meets WCAG AA (4.5:1) on every
  surface, `--bg0` to `--bg4`. Something switched off is drawn in `--tx2`, never made see-through.
- **Measured contrast**, worst to best over `--bg4` to `--bg0`: accent 6.8 to 11.6:1, `--tx1` 6.7 to 11.4:1, `--tx2` 4.7 to 7.9:1, danger
  4.8 to 8.1:1; text on green 11.1:1 (8.4:1 on hover).
- **Status colours keep their meaning:** danger `#fb8285`, warning `#e3a33b`, live recording `#f2484d`.
  Success / ready uses the accent where it's news (a toast, an update that's ready), but in a list of
  clips the usual state is plain and only what needs you is coloured: warning yellow for something
  waiting on you (press Post or Publish in Studio), danger red for what failed.
- **Platform names** (TikTok, YouTube) are a dim word, not a box with an outline.
- **Clip score grades** (set by the owner on 2026-11-05, an exception to "green only for actions"):
  80 and up in the accent green, 70 to 79 in the warning yellow, under 50 in the danger red, 50 to 69
  plain. They reuse the status colours rather than adding new ones, and the number is always shown, so
  the grade never depends on colour alone.

## Frame and empty screens

Set by the owner on 2026-12-04 (5.35.0):

- **No top bar.** The menu on the left holds the name at its top and Quit at its foot; the screen gets the height.
- **One focal point per screen.** Where a screen has several numbers or cards, one leads (Home's link box,
  Results' views, set very big) and the rest are smaller.
- **Empty screens give the next step.** What the screen is for in a heading and one line, and one button to where
  it starts (`EmptyState` in `web/src/components/EmptyState.tsx`). An ended session is said calmly, not as an error.
- **Long explanations go behind a "?"** (`<Help>`); a panel or card shows a one-line summary. A note that warns about a
  consequence (posting for you, an unencrypted connection) stays in full.
- **Controls show only while they can do something.** A stopped stream keeps what it found, not its live controls; a
  main button that can't be pressed yet looks plain, not like a dimmed call to act.
- **Where a clip came from** is a tick on a thin strip under its source (`SrcStrip`), only when the video's length
  is known.
- **Waiting is quiet** (5.38.0): something waiting (a target whose streamer is offline) is dim, with one word for
  its state, and its row's buttons are plain words until pointed at. What's happening (live, running) keeps full
  colour.
- **A source in a list is one word** (`sourceWord`: Twitch, YouTube, File...), the full link or path on hover.
- **Long work says how far it's got in real units** (GB written, time left) when there's a real number to give.

- **The menu** is 76 px wide, with the app's logo at the top: an icon with its name under it, in three groups (clips, posting, long videos). The current
  screen's icon is green, on a lighter block. The names always show, so nobody has to learn the icons.
- **Moments** (6.22.0): the video is as tall as the window allows, on a soft blur of its own picture (drawn once per clip, never a
  live blur). Skip is on its left and Keep on its right, outside the picture so a drag never presses them, and they don't move from
  clip to clip or when "why?" shows. Everything about time is in the bar along the bottom, the clip's settings on the right.
  Messages come up over the clip list. What's used now and then is behind ⋯.
- **Exports** (6.23.0): a wall of 9:16 posters, grouped by what happens to each clip next. The picture leads; the title and one small
  line go under it. Words over a picture sit on a dark box. A clip being made is grey and fills with colour from the bottom, only
  while there's a real percentage. The panel leads with one main button.
- **Schedule** (6.23.0): seven columns from today, today's lighter. Free times are dashed: the one use of a dashed outline. The panel is
  there only while a post is picked. Anything that can be dragged can be done from the keyboard too.
- **Both keep a List**, for going through many at once, and the app remembers the choice.
- **The bar at the bottom** is there only when it has something to say.
- **The signal** (`Signal.tsx`) is the app's own mark: how loud a stream was from start to end, clips in green.

## Type

- **Inter** for everything (bundled in `src/ui/fonts/`; chosen for legibility of numbers and small labels in a dense tool).
  Screen names and big numbers stand out by size and weight, in sentence case. The owner tried capital Anton for them in 6.21.0
  and dropped it the same day: caption fonts are for clips, not for the app.
- Scale (*chosen by the agent*): body 14px; screen names 24px / 700 (Home's 36px, the open stream's on Moments 17px); headings on
  Home 18px / 700; big numbers 30px / 700; section titles 15px / 650; primary buttons 600 weight.

## Dials

`Dial: ENERGY 3 / RHYTHM 2 / MOTION 2`

- ENERGY 3 (2 until 2026-12-22): a very big video, solid blocks and one loud accent. Still a work tool: the volume is in the
  clip and the choice about it, not in the small controls.
- RHYTHM 2: screens share one structure (list + detail, cards for inputs) with deliberate breaks where
  the content needs them (the clip preview, the timeline).
- MOTION 2: 120-180 ms transitions on screen and panel changes; progress animates; no ambient motion.
  Since 6.43.0, moves and leaving use Motion (`web/src/motion.ts`), with Fluent 2's curves (@fluentui/tokens): what
  arrives slows into place (150 ms), what leaves speeds away (120 ms), what moves eases at both ends (180 ms). With reduce
  motion on, all of them are instant. CSS keeps the simple ones (a screen coming in, hover colours).

## Settings explain themselves

Set by the product owner on 2026-11-22: **a setting whose effect isn't obvious from its name gets a short explanation
that comes up when the pointer rests on it** (or it has the keyboard's focus). From now on every new or changed setting
follows this, and settings are given one when they're touched.

- An option in a row of choices (`Seg`) carries it as its third entry: `['fast', 'Fast', 'Quickest to make: ...']`.
- A setting whose control can't carry one (a dropdown, a number) gets a small "?" next to its name: `<Help label text />`.
- Any other control: wrap it in `<Tip text>` (`web/src/components/Tip.tsx`). The text is also read out with the control.
- One or two plain sentences: what it does, what it costs (time, quality, file size), and when you'd pick it.
  Real numbers where they help ("about a third of the time"). No jargon a streamer wouldn't use, unless it's what
  they'd search for (an encoder name, in brackets).
- Not for settings that say what they do already (a checkbox whose label and small text explain it, Cancel, Export).

## Not changed without asking

- The app icon / logo (`src/ui/icon.svg`).
- Caption colours offered for the clips themselves (`CAP_TEMPLATES`, `SWATCHES` in `web/src/features/review/StylePanels.tsx`):
  those style the video, not the app.
