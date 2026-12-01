# Plan: scheduled posting to TikTok and YouTube Shorts

Status: **A0 + A1 built (5.11.0), A2 (5.12.0), B (5.13.0)**; C not started. Written against Clip Radar 5.8.7, built on 5.10.0. Line
numbers will drift, so search by the function names. The owner's answers to the open questions are in
[section 10](#10-the-owners-decisions-2026-12-01), and what was built (and where it differs from this plan) is in
[A0 + A1 as built](#a0--a1-as-built-5110).

Platforms: **TikTok and YouTube Shorts only.** No Instagram Reels, and never Kick. No code signing work.

---

## 0. The short answer: where it lives and what it looks like

**A new top-level screen, "Schedule", placed right after Exports in the rail.** It works alongside two
smaller pieces, each where you'd look for it:

| Piece | Where | What it's for |
|---|---|---|
| **Schedule** (new screen, `#schedule`) | Rail: Home · Moments · Exports · **Schedule** · Results · Export VOD · Segments · Settings (Results came in 5.10.0) | Every post that's due, by day and time, across all sources and both platforms. *Needs you* at the top. Pause posting. |
| **Schedule box** (new, in Exports' clip panel) + **Schedule all** (Exports header) | Exports | Where you decide that a clip goes out: TikTok, Shorts or Both, at the next free time or one you pick. |
| **Posting schedule** (new Settings section) | Settings › Posting, between YouTube and Campaigns | The rules: posting times, days, a cap per day and the minimum gap for each platform, plus what happens on failure and in hands-free mode. |

![The Schedule screen](../images/plans/scheduled-posting/schedule-main.png)

**Why a new screen, and not a part of Exports:**

1. **Exports answers "what rendered", and Schedule answers "what goes out when".** Exports is newest-first,
   one row per render, and filtered by source and platform. A schedule is ordered by time. It runs across
   every source, and one clip can show twice in it (TikTok at 6:30 PM, Shorts at 9:00 PM). Putting time
   order into the Exports table would need a second sort mode, a second grouping (by day) and rows that
   aren't renders (free times). That's a second screen inside the first.
2. **"Needs you" has to be visible from anywhere.** A post that failed at 6:30 PM matters while you're in
   Moments. The rail's badge is the app's existing way of saying "something here wants you" (Moments
   counts clips to go through, Exports counts renders). Schedule gets a red badge only for posts that need
   you, so it never becomes noise.
3. **The Exports header is already full.** It has a summary, Retry failed, Platform, Source, Clear queue and
   Open clips folder. Exports gets only the two controls you act with (Schedule, Schedule all) and one
   status cell. The list of posts lives elsewhere.
4. **The settings live in Settings, the way every other setting does** (DESIGN.md's "settings explain
   themselves" applies the same way there). Settings search finds them ("schedule", "posting times",
   "when to post"). The Schedule screen shows a one-line summary of the rules, with a "Change posting
   times" link to `#settings/schedule`, so you never hunt for them.

**Alternatives considered:**

- **A "Scheduled" tab inside Exports.** It's cheaper to build, but it hides the *Needs you* state behind a
  screen and a tab, and it mixes two orderings in one screen. Rejected.
- **Everything in Settings, with no list.** This doesn't work: a schedule you can't see is one you can't
  trust.
- **Posting times edited on the Schedule screen itself.** This is tempting, since you'd tune them while
  looking at the posts. But then the rules would live outside Settings, which breaks the app's one place
  for settings, and a second copy would drift. The summary line plus the link gets most of the benefit.

---

## 1. What exists today (what the plan builds on)

| Piece | Where | What matters for scheduling |
|---|---|---|
| TikTok upload | `routes.py`, `/api/handoff` with `auto` (the `go()` closure); `studio_auto.upload` | Drives TikTok Studio in Clip Radar's own browser window (`studio-browser` profile). Presses Post only when `press_post` is passed. Sets `it["handoff"] = {at, url, auto, job, step?, error?}` with `auto` in `working / ready / pressed / posted / failed`. **The job body is an inline closure in the route**: scheduling needs it as a function. |
| YouTube upload of a clip | `ytclips.start_upload(S, it)` → `youtube_auto.upload_youtube(..., opts=upload_opts(cfg))` | Same window. Sets `it["yt"] = {at, url, auto, job, left?, error?}` with `auto` in `working / ready / published / failed`. `upload_opts` forces Public and "not made for kids" when `publish` is on. |
| **Shorts** | A TikTok item's `yt` slot (5.1.3: `YouTubeBox` "YouTube Shorts" under the TikTok panel, `/api/yt_handoff`) | A vertical clip uploaded to YouTube *is* the Short. Items with `platform == "youtube"` are the separate **16:9 YouTube edit**, which isn't a Short and is **out of scope** here (see open questions). |
| One upload at a time | `studio_auto._one_at_a_time` (a `threading.Lock`), taken by `_upload`, `upload_youtube` and `check_page` | TikTok and YouTube share it, because they share one window. A second upload says "Waiting for the upload before it to finish" and polls `check()`. |
| Sign-in check with nothing uploaded | `studio_auto.check_page(site, url, wait)` → `{"signed_in", "ok", ...}` | Hardening phase 2. Takes the same lock, opens the upload page, types and presses nothing. This is the pre-check. |
| Fingerprints | `studio_auto.fingerprint`, `_record_failure` → `errors.jsonl` | A failed scheduled post gets them for free. |
| Press Post for me | `studio.json` `press_post` (TikTok), `youtube.json` `publish` (YouTube) | Both are off by default. Scheduling must press Post without changing your setting for manual uploads. |
| Render queue | `server.queue`, `queue.json` (`save_queue_soon`, `load_queue`, `persist.restore_queue`); `render_queue.queue_add`, `queue_public` | Items persist across restarts. Scheduled state lives on them (section 4.2). |
| Automation core | `autopilot.py` (`EVENTS`, `Step`, `gate`, `gate_item`, `record`, `auto_log`); `autopilot_steps.STEPS` | `RENDER_DONE` plus an `outward=True` step gives the content-check and campaign gate for free (`gate_item`). The record shows in Exports' "What happened". |
| Campaigns | `campaigns.length_warning(c, seconds)`, the `min_len`/`max_len` rules; `it["campaign"]` | The gate already turns a length warning into a `Hold("campaign", ...)` for outward steps. |
| Discord | `discordhook.send(webhook, content, ...)`, `valid_webhook` | Reused for the optional "needs you" message. |
| Outcomes | `outcome.log("upload", result, site=..., step=...)` | Each scheduled attempt logs one, with `scheduled=yes`. |
| Quitting | `app.py` `on_closing` asks only when `server.busy()`. Browser mode quits after `IDLE_MINUTES` with no ping and `not server.busy()` | **Nothing keeps Clip Radar open for a post.** Both must count "a post is due" as busy (section 4.6). |
| Sleep | Nothing calls `SetThreadExecutionState` today | New (section 4.6). |
| Timezones | Nothing uses `zoneinfo`, and `tzdata` isn't a dependency (Windows has no IANA database) | Use local wall time through the OS (`time.mktime` with `tm_isdst=-1`), not `zoneinfo` (section 4.7). |

---

## 2. How it behaves (Phase A: Clip Radar posts at the time)

1. You set posting times per platform in Settings › Posting schedule, for example TikTok at 12:30 PM,
   6:30 PM and 9:00 PM every day, at most 3 a day and at least 2 hours apart.
2. In Exports you press **Schedule** on a rendered clip (TikTok, Shorts or Both), or **Schedule all**. Each
   post takes the **next free time** on its platform. A free time is a posting time on an allowed day that
   isn't taken, isn't past, keeps the day's cap and keeps the gap from every other post on that platform.
   You can also **Pick a time…** of your own; the cap and the gap are checked, and it says so if a time
   breaks them.
3. **10 minutes before** a post, Clip Radar runs `check_page` for that site: is the window there, are you
   signed in, does the page still have what an upload needs? If that fails it **tries once more** 5 minutes
   later. If that fails too, the post goes to **Needs you** with a toast, the rail badge, and a Discord
   message if you set one. Nothing is uploaded.
4. **At the time**, the post worker starts the same upload as Upload to TikTok / Upload to YouTube, with
   Post (or Publish) pressed. If an upload is already running (yours or another scheduled one), it waits
   for the lock as uploads do today.
5. If the upload fails **before Post was pressed**, it tries **once more 15 minutes later** (the gap rule
   doesn't move it). If that fails too, it goes to *Needs you*. If it fails **after Post was pressed**, it
   is **never retried**: it may have posted (the 4.45 rule in `studio_auto._upload`), so it goes straight
   to *Needs you* with "Check your profile before posting it again".
6. **While a post is due** (from 15 minutes before until it ends), Windows is kept awake, and closing Clip
   Radar asks first.
7. **Posts missed while Clip Radar was closed** are, by default, moved into the next free times, one per
   free time, in their original order. They are never all posted at once. A post missed by **more than 24
   hours** goes to *Needs you* instead ("Missed: post it now, move it, or unschedule it"), because a stream
   moment from two days ago may not be worth posting.

---

## 3. Every screen and state

Wording follows the app's voice: plain, second person, no jargon, with real numbers. Every non-obvious
setting has its hover explanation written out below (DESIGN.md › Settings explain themselves).

### 3.1 The Schedule screen (`#schedule`)

![Schedule, with posts today and tomorrow](../images/plans/scheduled-posting/schedule-main.png)

**Header** (`view-head`, same as Exports):

- **Schedule** (h1), followed by a summary in `muted`. Examples: "9 posts in the next 3 days · next: TikTok at
  6:30 PM", "2 posts need you · 6 scheduled", "Posting paused · 6 scheduled", "Nothing scheduled".
- **Platform** select: "TikTok and Shorts (9)", "TikTok (6)", "Shorts (3)". It's kept in prefs as
  `schedulePlatform`, like `exportsPlatform`.
- **Pause posting** (`btn ghost`, `aria-pressed`). Pressed, it reads **Resume posting** and the summary says
  "Posting paused". Hover text (`<Tip>`): "Stops every scheduled post until you resume. Posts whose time
  passes while paused go to Needs you, so nothing goes out late on its own."

**Rules line** (`sched-sum`, one line under the header): "**TikTok** 12:30 PM, 6:30 PM, 9:00 PM · every day ·
up to 3 a day, 2 h apart **Shorts** 5:30 PM, 9:00 PM · Mon to Fri · up to 2 a day · PC kept awake while a
post is due", with **Change posting times** (link to `#settings/schedule`) on the right. A platform with
scheduling off reads "**Shorts** off".

**Body**: a list and a detail panel (the `ex-split` pattern, 320 px panel).

- **Needs you** comes first, in a red-bordered box (`.needs`), only when something needs you. Each row
  shows the time it was due, the thumbnail, the title and source, and the platform pill. Under each row is
  one line saying why, with the one button that fixes it ("Signed out of TikTok. **Sign in to TikTok**").
- Then a **day heading** for each day ("Today Monday 30 November", "Tomorrow Tuesday 1 December", "Wednesday 2
  December"), styled like `set-group-label`. The next 7 days are shown, then "**Show later posts (4)**".
- **Rows** (`.sched-row`, a grid): time | thumbnail | title + source | platform pill (`TikTok` / `Shorts`)
  | state. Posts at the same time are ordered TikTok first.
- **Free times** in the next 2 days are shown as dashed rows: "Free. Schedule all fills it with the next
  clip." They make the rules concrete and show where Schedule all will put things. They can't be
  selected. A "Show free times" checkbox isn't worth it: it's two days only.
- **Posted** rows stay in their day with a dimmed look. Days before today fold into "**Posted in the last
  7 days (12)**" at the bottom, collapsed by default.

**Row states** (`.sched-st`):

| State | Text | Small line | Colour |
|---|---|---|---|
| Scheduled | Scheduled | (none), or "Moved: missed Sun 6:30 PM", or "Waits for you to sign in" when another post on that site needs a sign-in | `--tx1` |
| Next (the first upcoming one) | Next · in 42 min | Sign-in check at 6:20 PM | `--tx0`, 500 |
| Checking sign-in | Checking you're signed in… | (step) | `--tx0` |
| Posting now | Posting now + busy meter | the step ("Typing the title") | `--tx0` |
| Waiting for another upload | Waiting for the upload before it | (the other clip's title) | `--tx1` |
| Retry pending | Trying again at 6:45 PM | the first failure, one line | `--warn` |
| Posted | Posted 12:31 PM | TikTok confirmed it / YouTube confirmed it | accent (`--ok`) |
| Pressed, not confirmed | Post pressed 6:31 PM | TikTok hadn't confirmed it. Check your profile. | `--tx0`, and it goes to Needs you |
| Needs you | (in the Needs you box) | why | `--danger` |
| Paused | Paused | Goes to Needs you if its time passes | `--tx2` |

Colour is never the only signal: every state has its words (DESIGN.md's grades rule).

**Detail panel** (the selected post), top to bottom:

- The clip's preview (`.phone`, 300 px high), the title (h2), then facts as a `dl`: **Where** TikTok;
  **When** Today 6:30 PM (in 42 min); **Sign-in check** 6:20 PM; **Also** "YouTube Shorts, today 9:00 PM" (a
  link that selects the sibling post).
- One sentence on what will happen: "At 6:20 PM Clip Radar checks you're still signed in to TikTok. At
  6:30 PM it uploads the clip in its own TikTok window and presses Post."
- Buttons: **Post now** · **Move…** · **Unschedule** (ghost).
  - **Post now** asks first ("Post *Streamer rage quits mid-raid* to TikTok now? It goes straight to your
    account.") and runs the post at once. The gap rule is not checked: you asked for it.
  - **Move…** opens a small dialog (`modal`) with a `datetime-local` input, defaulting to the next free time,
    plus a list of the next 5 free times as buttons. If the chosen time breaks the cap or the gap: "That's
    1 h 10 min after *Best callout* on TikTok; your gap is 2 hours. Move it anyway?" (allowed: it's yours).
  - **Unschedule** needs no confirmation and shows a toast with **Undo** (an existing `ToastAction`).
- The **caption** (TikTok) or **title and description** (Shorts), editable in place, saved to the same fields
  Exports uses (`it["post"]`, `it["yt_text"]`). Hint: "Changes here are used when it posts. The same caption
  is in Exports."
- For a Needs you post: the `err-box` with the reason, a short list of what was tried (with times), the fix
  button as **primary**, and **Details** (the attempts, the error, and the fingerprint's summary line if
  there is one).

![Needs you, a missed-while-closed notice, and the toast](../images/plans/scheduled-posting/schedule-needs-you.png)

**Missed while closed** (`.notice`, warn border, above Needs you, shown until dismissed or until the moved
posts go out): "**2 posts were missed while Clip Radar was closed** (yesterday 6:30 PM and 9:00 PM). They've
moved to tomorrow 12:30 PM and 6:30 PM." With **Leave them for me instead**, which moves them to Needs you,
and ×. Each moved row says "Moved: missed Sun 6:30 PM".

**Signed out**: the post's Needs you line says "Signed out of TikTok" (or "of YouTube") with **Sign in to
TikTok**, which opens Clip Radar's window on the site (`studio_auto.open_browser(url)`). Once a later check
finds you signed in, Needs you posts with this reason offer "**Post now**" or "**Move to the next free
time**". They are never posted on their own after a failure.

**Empty** (nothing scheduled, nothing posted in the last 7 days):

![Empty](../images/plans/scheduled-posting/schedule-empty.png)

"**Nothing scheduled yet.** Clip Radar can post your clips to TikTok and YouTube Shorts at set times, so you
don't have to be there when they go out." Three numbered steps (posting times, Schedule in Exports, leave
Clip Radar open), then **Go to Exports** (primary) and **Posting times**. If no posting times are set at all,
step 1 is bold and the Schedule buttons in Exports say why they're off (section 3.3).

**Loading**: "Loading…" in `muted pad`, as Exports does. **Error** (the request failed): `banner err`, as Exports.

**No browser** (`studio_auto.available()` false): the screen shows "Scheduled posting needs Microsoft Edge or
Google Chrome: Clip Radar posts in a browser window of its own." Nothing can be scheduled.

**Badge**: the rail's Schedule entry gets a `badge err` (red, `#1a0506` on `--danger`, 11:1) with the number of
posts that need you, and `aria-label="2 posts need you"`. There's no badge for "scheduled": that's a normal
state, not a call to act.

**Status bar**: "Posting to TikTok: *title*" while a post runs (it links to `#schedule`), and "2 posts need you"
with a red dot when any do. When nothing else is running, it shows "Next post 6:30 PM" in place of the
version.

**Toasts**: "A TikTok post needs you: you're signed out of TikTok." with an **Open Schedule** action (8 s,
`err`). Also "Posted on TikTok: *title*" (normal), and only when the window is focused: a toast for each
success would be noise over a day, so successes show only in the list.

### 3.2 Settings › Posting › Posting schedule (`#settings/schedule`)

![Settings › Posting schedule, with the hover explanation on "At least apart"](../images/plans/scheduled-posting/schedule-settings.png)

New `SECTIONS` entry: `{ id: 'schedule', title: 'Posting schedule', group: 'Posting', words: 'schedule
scheduled posting times when to post days per day gap queue later timer auto post calendar' }`, between
YouTube and Campaigns. Panel `SchedulePanel.tsx`, `panel set`.

Intro: "When Clip Radar posts the clips you schedule. It posts them itself while it's open, in the same window
as Upload to TikTok and Upload to YouTube. Your scheduled posts are on the [Schedule](#schedule) screen."

**One card per platform** (`tag-cols` of `plat-card`): **TikTok** and **YouTube Shorts**.

| Control | Wording | Hover explanation |
|---|---|---|
| Checkbox (card header) | **Post on a schedule** | (none: says what it does). Off: that platform's times are kept but nothing new can be scheduled there, and posts already scheduled stay unless you unschedule them. |
| Time chips + **+ Add a time** | **Post at** | `<Help>`: "The times of day a scheduled clip can go out. Each clip takes the next free one. Your PC's clock and time zone are used." **+ Add a time** opens an `<input type="time">` in place; Enter adds it, Esc cancels. Each chip's × has `aria-label="Remove 6:30 PM"`. At most 12 times. |
| Day toggles Mon to Sun (`aria-pressed` buttons, one group, `aria-label="Days"`) | **On these days** | (none: obvious) |
| Number (1 to 12) | **At most a day** | `<Help>`: "The most clips that go out on this platform in one day, whatever you schedule. Extra clips wait for the next day with a free time." |
| Select: 30 min, 1 hour, 2 hours, 3 hours, 4 hours | **At least apart** | `<Help>`: "Two posts never go out closer than this, even when you schedule by hand or a post was moved after a miss. Posting close together tends to split the views between the two." |
| Line under the card | Next free times: **today 9:00 PM**, tomorrow 9:00 PM, Wed 6:30 PM | Live: it shows what the rules give right now. |

**When a post is due**

| Control | Wording | Hover explanation |
|---|---|---|
| Checkbox (`chk`, with small text) | **Keep the PC awake while a post is due**: "From 15 minutes before a post until it's done. The screen can still turn off." | (small text suffices) |
| Select | **Posts missed while Clip Radar was closed**: "Move them to the next free times" / "Leave them for me to decide" | `<Help>`: "If Clip Radar was closed when a post was due. Moving spreads them out over your next free times, never all at once. A post missed by more than a day always waits for you." |

**If it can't post**: a fixed `fine` line, not a setting: "Clip Radar checks you're signed in 10 minutes
before each post. If a post fails, it tries once more 15 minutes later, then puts it under Needs you." Then:

| Control | Wording | Hover explanation |
|---|---|---|
| Text + **Send a test** | **Also tell me on Discord** (placeholder `https://discord.com/api/webhooks/…`) | `<Help>`: "A Discord webhook for your own channel or DMs. Clip Radar sends a message there when a post needs you, so you hear about it away from the PC. Not your campaign's webhook: that one gets clips." Invalid: "That isn't a Discord webhook link." (`discordhook.valid_webhook`). |

**Hands-free clips** (Phase A2)

| Control | Wording | Hover explanation (Seg third entry) |
|---|---|---|
| `Seg` | **Schedule hands-free clips as they render** | **Off**: "Hands-free clips wait in Exports for you to schedule them." **TikTok**: "Each hands-free clip that renders takes the next free TikTok time." **Shorts**: "Each hands-free clip that renders takes the next free Shorts time." **Both**: "Each takes the next free time on both. A clip goes out at most once on each." |
| Hint under it | "Clips the content check holds back are never scheduled on their own: they wait for you in Moments." | |

**Account warning** (`fine`, always shown): "Press Post for me is used for every scheduled post, even when it's off
for uploads you start yourself. TikTok's terms don't allow automated posting, so heavy use could get an account
flagged." This repeats the existing Press Post for me warning, because scheduling is automated posting.

**First time scheduling** (any Schedule press with `schedule.json` `agreed` unset): a `Confirm` dialog appears
once: "**Clip Radar will post for you.** At each time, it uploads the clip and presses Post (or Publish on
YouTube), even though Press Post for me is off for your own uploads. TikTok's terms don't allow automated
posting, so heavy use could get an account flagged. Check captions before you schedule." Buttons: **Schedule**
/ Cancel.

### 3.3 Exports: the Schedule box, Schedule all and the list cell

![Exports with Schedule all, the Schedule box and scheduled clips](../images/plans/scheduled-posting/exports-schedule.png)

**Schedule box** (`.sched-box`, in the clip panel of a rendered **TikTok** item, under the TikTok panel's
buttons and Press Post for me, above the preview):

- **Schedule** (h3).
- `Seg` **Where**: **TikTok** / **Shorts** / **Both**. Hover text: TikTok: "Posts the clip on TikTok at the
  next free TikTok time." Shorts: "Uploads it to YouTube as a Short at the next free Shorts time, with the
  title and description below." Both: "Each platform at its own next free time." The choice is remembered
  (pref `scheduleWhere`). A platform with scheduling off is disabled, with hover text "Turn on Post on a
  schedule for TikTok in Settings › Posting schedule".
- A line with the times it would take: "TikTok **today 9:00 PM** · Shorts **tomorrow 9:00 PM**".
- **Schedule** (`btn`, not primary: Upload to TikTok keeps the panel's one accent) and **Pick a time…**
  (ghost, the same dialog as Move…).
- Hint: "Clip Radar presses Post for these, even with Press Post for me off. It posts while Clip Radar is
  open."

Once the clip is scheduled, the box reads: "**Scheduled**: TikTok today 6:30 PM · Shorts today 9:00 PM", with
**Move…**, **Unschedule** and **See in Schedule** (link `#schedule/<post id>`). Once a post has gone out, its
platform shows "Posted 6:31 PM" there, and the Seg offers only the platform not yet posted or scheduled.

If you press **Upload to TikTok** by hand on a clip scheduled for TikTok, Clip Radar asks first: "This clip is
scheduled for TikTok at 6:30 PM. Upload it now and take it off the schedule?" with **Upload now** / Cancel.

A clip **held** by the gate shows the box disabled, with the reason ("Held for review: slur (…). Review it in
Moments first.") and a link. If a campaign's length rule fails, the box shows the warning and **Schedule
anyway** (manual scheduling isn't gated by the campaign, as sending to Discord by hand isn't).

A **YouTube 16:9 item** (`platform == "youtube"`) gets no Schedule box in phase A.

**Schedule all (N)** (`btn`, in the Exports header after the summary, shown when N > 0). N counts the rendered
TikTok items in the current filter (source and platform) that aren't scheduled or posted on the platforms that
the remembered Where covers. Hover text: "Puts the N clips that aren't scheduled yet into the next free posting
times, oldest clip first: TikTok today 9:00 PM, tomorrow 9:00 PM, Wed 6:30 PM. Change the times in Settings ›
Posting schedule." Pressing it shows a confirm listing each clip → time (up to 8, then "and 4 more"),
then a toast: "Scheduled 3 clips. [See in Schedule]". Held clips are skipped and counted: "2 held for review
weren't scheduled."

**List cell** (the "Posted" column, `handoffCell`): a scheduled post shows `tt-cell sched` "◷ TikTok 9:00 PM"
or "◷ Shorts Tue 5:30 PM". The ◷ is decorative (`aria-hidden`), and the title attribute is "Scheduled for
Tuesday 1 December, 5:30 PM". Each platform has its own cell, so a clip on both shows two. Today's posts show
the time only; other days show the weekday and the time; beyond 6 days, "Dec 8, 6:30 PM". Needs you shows
`tt-cell err` "TikTok needs you". Posted is unchanged ("Posted").

Removing a scheduled item (× or Clear queue) asks first: "*Title* is scheduled for TikTok at 6:30 PM. Removing
it unschedules it." **Clear queue keeps scheduled items** unless you tick "Also unschedule 3 scheduled clips"
in its confirm.

### 3.4 Quitting with posts due

> **Decided 2026-12-01: the notification area instead.** With posts scheduled, closing the window hides Clip Radar in
> the notification area and it keeps posting; **Open Clip Radar** and **Quit** are on its icon's menu (`src/tray.py`,
> `pystray`). The question below is the fallback, used only when the icon can't be shown, and by the Quit button.

![Quit with posts scheduled](../images/plans/scheduled-posting/quit-with-posts.png)

`on_closing` in `app.py` (and the Quit button) treats "a post is due in the next 12 hours" like a running job
and asks: "**Quit Clip Radar?** 3 posts are scheduled for today, the next at 6:30 PM. Clip Radar has to be open
to post them. If you quit, they'll be moved to free times after you open it again." **Keep it open** / **Quit**
(danger). Minimising is fine and needs no question.

### 3.5 Keyboard and accessibility

- The list is a `role="grid"` with one row per post (`aria-selected`), like Exports' table. ↑/↓ move the
  selection and Home/End go to the first and last. Day headings are `h2`, so screen reader users can jump
  between days. Free-time rows are `aria-hidden` from the grid's navigation but read as text ("Free time,
  TikTok, 9:00 PM").
- On the selected post: **P** for Post now (it still confirms), **M** for Move…, **Delete** for Unschedule
  (with Undo). These only work when focus is in the list, never while typing.
- State changes are announced through one `aria-live="polite"` region ("Posting to TikTok: *title*",
  "Posted", "Needs you: signed out of TikTok"). Needs you uses `role="alert"` only at the moment it appears.
- Every hover explanation is also the control's `aria-describedby` (`<Tip>` does this). The day toggles are
  `aria-pressed` buttons with full names (`aria-label="Monday"`). The time chips' × buttons say which time.
- The busy meter is `role="progressbar"` with the step as its label (the existing pattern). Reduce motion
  stops it, as today.
- Contrast: the red badge reaches 11:1. `--danger` text on `.needs` (6% red over `--bg1`) is at least 4.9:1.
  The `--tx2` small lines meet AA (DESIGN.md).
- Touch: rows and buttons are at least 44 px under `pointer: coarse`, as elsewhere.

---

## 4. Data and backend

### 4.1 `schedule.json` (data folder): the rules

```json
{
  "version": 1,
  "agreed": 1764500000,
  "paused": false,
  "platforms": {
    "tiktok": {"on": true, "times": ["12:30", "18:30", "21:00"], "days": [0,1,2,3,4,5,6], "per_day": 3, "gap_min": 120},
    "shorts": {"on": true, "times": ["17:30", "21:00"], "days": [0,1,2,3,4], "per_day": 2, "gap_min": 60}
  },
  "keep_awake": true,
  "missed": "respread",
  "discord": "",
  "hands_free": "off"
}
```

- New module **`src/schedule.py`**: `load()`, `clean(d)`, `save(patch)` (via `persist.write_json` with a lock,
  as `studio_auto.save_settings` does), and the pure functions `free_times(platform, posts, now, n)`,
  `fits(platform, at, posts)`, `respread(missed, posts, now)` and `local_to_epoch(local)`. Days are Monday=0.
  Times are `"HH:MM"`, 24 h, wall clock. `discord` is checked with `discordhook.valid_webhook`, and it's
  blanked in anything logged.
- Defaults: both platforms **off**, no times, `keep_awake` true, `missed` `"respread"`, `hands_free` `"off"`.
  Nothing is posted until you set times.

### 4.2 The posts: on the queue item

The posts live **on the queue item**, not in `schedule.json`. The upload needs the item (its file, caption, YouTube
texts, handoff state), and `queue.json` already persists items and restores them on start.

```python
it["sched"] = {
  "tiktok": {"id": "p_3f9a", "local": "2026-11-30T18:30", "at": 1764523800.0, "state": "scheduled",
             "by": "you" | "all" | "hands_free" | "respread",
             "tries": [{"t": 1764523200.0, "what": "check", "ok": False, "why": "signed out"}],
             "moved_from": "2026-11-29T18:30",          # when moved after a miss
             "why": "",                                  # Needs you reason
             "job": ""},
  "shorts": {...}
}
```

`state` is one of `scheduled`, `checking`, `waiting` (for the lock), `posting`, `retry`, `posted`, `needs`
or `paused`. The handoff state for the result stays where it is: `it["handoff"]` (TikTok) and `it["yt"]` (Shorts).
So Exports' existing cells and panels keep working, and `sched` only says *when* and *how it went*.

- `queue_public` passes `sched` through. `restore_queue` keeps it.
- `local` is the source of truth. `at` is recomputed from `local` on load, on wake, and whenever the clock's
  offset changes (section 4.7).
- A post `id` (`p_` + 4 hex) gives the UI a stable key and `#schedule/<id>` a target.

### 4.3 The worker

**`src/poster.py`** (new) has one daemon thread, started by `server.main` after `load_queue`.

```
loop every 20 s (and woken by schedule_wake Event on any change):
    now = time.time()
    if offset changed since last loop: recompute every pending post's `at` from `local`
    for each pending post, by `at`:
        if paused and at <= now: state = needs, why = "paused"            (never posts late on its own)
        elif at - 10 min <= now < at and no check yet:      start pre-check (thread), state = checking
        elif check failed once and now >= first check + 5 min: second check
        elif at <= now and state in (scheduled, checking-ok, retry-due):  start post (thread)
    keep_awake(any pending post with at - 15 min <= now, or a post running)
```

- **One upload at a time** stays `studio_auto._one_at_a_time`. The worker never adds a second lock or a queue
  of its own. Posts due at the same moment start in `at` order, **TikTok first**, and the second waits on the
  lock with state `waiting` ("Waiting for the upload before it"). A manual upload running at the slot is the
  same case: the scheduled post waits, then runs. A **wait longer than 30 min** gives up and goes to Needs you
  ("Another upload took too long"). That's rare, because the upload itself times out at 15 min.
- **The upload is the same code as the button.** Phase A1 first **moves the job bodies out of the route**: the
  `go()` closure in `/api/handoff` becomes `posting.tiktok_job(S, it, press_post) -> job` in a new
  `src/posting.py`. `ytclips.start_upload` gains `publish: Optional[bool] = None` (None means use the setting).
  The route calls the same function. Scheduled posts pass `press_post=True` / `publish=True`, **for that post
  only**: `studio.json` and `youtube.json` aren't touched (section 5.5).
- **Result**: `posted` / `published` → `state = "posted"`. `pressed` but not confirmed → `state = "needs"`,
  `why = "pressed"` ("Clip Radar pressed Post at 6:31 PM, but TikTok hadn't confirmed it. Check your profile
  before posting it again."). `ready` (YouTube's `left`, for example "YouTube didn't take who it's for") →
  `needs` with `left` as the reason. A `StudioError` with step ≠ `post` → `retry` once (`at + 15 min`), then
  `needs`. A `StudioError` with step `post` → `needs`, never retried.
- **What a failure does on screen**: today a failed manual upload calls `studio.reveal()` (File Explorer) and
  may open your own browser. **A scheduled post must not** pop windows while you're away: the worker passes
  `quiet=True` (new flag), which skips `reveal` / `open_studio` and keeps the message. The clip's panel offers
  **Show in folder** as today.
- Each attempt writes `outcome.log("upload", ..., site=..., scheduled="yes")` and an `autopilot.record(it,
  "post_due", "scheduled_post", outcome, why)` line, so Exports' "What happened" shows it.
- The **pre-check** is `studio_auto.check_page(site, url, wait=30)`. `signed_in` false → "signed out".
  `ok` false with signed in → "the page changed" (the fingerprint is already recorded by `check_page`'s
  callers; here we call `_record_failure` the same way). No browser → "Clip Radar's browser window didn't
  open". The check takes the lock too, so it waits for a running upload. A check that can't finish
  before `at` counts as passed (the upload has its own sign-in wait).

### 4.4 Needs you, notifications

- `state = "needs"` → `poster.notify(it, platform, why)`: it bumps a counter on `/api/status`
  (`status.needs_you`, which the rail badge and status bar read, polled every 5 s already), adds an entry
  to a small `poster.events` ring that the UI turns into toasts (`/api/schedule` returns events newer than
  the client's `since`), and sends Discord if `schedule.json` `discord` is set: "Clip Radar: a TikTok post
  needs you. *Streamer rage quits mid-raid* (due 6:30 PM): you're signed out of TikTok." This goes through
  `discordhook.send` on its own thread. A failure is logged, not shown.
- A Needs you post **never posts on its own afterwards.** You press Post now, Move, or Unschedule.

### 4.5 Restart and missed posts

On start (`poster.start()` after `load_queue`):

1. Recompute every pending `at` from `local`.
2. Posts with `at < now` that never ran are **missed**. Those missed by over 24 h → `needs` ("Missed while
   Clip Radar was closed"). The rest, if `missed == "respread"` → `schedule.respread`: in original order,
   each takes the next free time on its platform from *now + 10 min* on, keeping the cap and the gap and
   counting posts already scheduled. Set `moved_from` and `by = "respread"`. If `missed == "ask"` → `needs`.
3. A post that was `posting` when the app closed: if the item's `handoff.auto` (or `yt.auto`) is `pressed` or
   `posted`, or `working` with `at["pressed"]` unknown → `needs` ("Clip Radar closed while posting. Check your
   profile before posting it again."). It's **never re-run automatically**: it may have gone out. Before
   Post was pressed (`handoff.step` known and ≠ `post`) → the retry rule applies.
4. Note the missed batch for the **Missed while closed** notice (`/api/schedule` `missed: {count, from, to}`).

### 4.6 Staying awake and staying open

- **`poster.keep_awake(on)`** calls `ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS |
  ES_SYSTEM_REQUIRED)` from the worker thread while on, and `ES_CONTINUOUS` to release. (The flags apply per
  thread, so the same thread must set and clear them; the worker loop owns it.) No `ES_DISPLAY_REQUIRED`:
  the screen may turn off. It's a no-op off Windows. It's on from `at - 15 min` until the post ends, only
  when `keep_awake`.
- It **doesn't wake a sleeping PC.** A wake timer (`CreateWaitableTimer` + `SetWaitableTimer(fResume=True)`)
  is possible, but Windows' "Allow wake timers" is off on many laptops, and waking a PC to post is a surprise.
  It's left to Phase B (the PC can be off), and listed as an open question.
- **`server.busy()`** gains `or poster.due_soon(hours=12)` for the *quit question only* (a new
  `server.quit_question()`, so the idle-quit in browser mode uses `poster.due_soon(hours=0.25)`). Otherwise
  browser mode would stay up all day for a post at 9 PM. In browser mode, the idle-quit simply waits while
  a post is within 15 minutes or running.
- **After sleep**: the loop notices a gap (`time.monotonic` vs. `time.time` jump > 60 s) and handles posts
  whose time passed during sleep as **missed** (section 4.5), not as "post now".

### 4.7 Clock, time zone and DST

- Rules and posts are stored in **local wall time** (`"18:30"`, `"2026-11-30T18:30"`). `at` comes from
  `time.mktime((y, m, d, H, M, 0, 0, 0, -1))`, which uses Windows' own time zone rules. No `zoneinfo` or
  `tzdata` is needed.
- **Time zone changed or DST began/ended**: each loop compares `time.localtime().tm_gmtoff` with the last one.
  On a change, every pending post's `at` is recomputed from `local`: **a 6:30 PM post stays at 6:30 PM on
  the wall clock.** A post the change pushes into the past is treated as missed (section 4.5).
- **A local time that doesn't exist** (spring forward, 02:30) → the next valid minute (03:00). **A time that
  happens twice** (fall back) → the first one. `mktime` with `-1` already does both on Windows. A test pins
  this with `TZ` set on Linux (the CI runs Linux).
- **Clock jumped forward** (fixed by time sync): same as sleep. **Clock jumped backward**: nothing is
  posted twice, because `posted` is final.

### 4.8 The hands-free step (Phase A2)

A new `RENDER_DONE` step in `autopilot_steps.STEPS`, after `discord`:

```python
Step("schedule_post", RENDER_DONE, enabled=hands_free_schedule_on, run=schedule_post, outward=True,
     concerns=_hands_free_item)
```

- `enabled`: `schedule.load()["hands_free"] != "off"` and the platform(s) are on with at least one time.
- `concerns=_hands_free_item`: only `it["auto"]` renders (hands-free). A clip you rendered yourself is never
  scheduled on its own.
- `outward=True` means `autopilot._run` calls `gate_item(it)` first: **the content check's hold, unreviewed
  flags and the campaign's length rule all stop it**, recorded as `held` with the reason ("Held for review:
  …"). That clip then waits in Exports, unscheduled.
- `run`: `poster.schedule(it, platforms, by="hands_free")` takes the next free times. If there are none in the
  next 7 days → `"skipped", "no free time in the next 7 days"`.
- The **gate runs again at post time** for hands-free posts (`gate_item` in `poster` just before uploading):
  a flag you reopened in Moments after it was scheduled stops it (→ Needs you, "Held for review").

### 4.9 Campaigns

- **Manual scheduling isn't gated by a campaign's length rule** (as sending to Discord by hand isn't), but
  the Schedule box shows the warning (`it["warning"]` already carries `campaigns.length_warning`) and the button
  reads **Schedule anyway**.
- **Hands-free scheduling is gated** (section 4.8).
- After a scheduled post is confirmed, the campaign's Discord isn't sent the post link: TikTok doesn't give
  Clip Radar the URL. That's unchanged from manual uploads.

### 4.10 API routes (all in `routes.py`, listed in `docs/api-routes.md`)

| Method | Route | Body / answer |
|---|---|---|
| GET | `/api/schedule` | `{rules, posts: [Post], free: {tiktok: [at…], shorts: [at…]}, missed, needs_you, paused, events, available}`, where `?since=` filters `events` |
| POST | `/api/schedule/rules` | a patch of `schedule.json` → `rules` (clean) |
| POST | `/api/schedule/add` | `{items: [id], where: "tiktok" \| "shorts" \| "both", at?: "YYYY-MM-DDTHH:MM", force?: bool}` → `{scheduled: [Post], skipped: [{id, why}]}`. Without `at`: next free times, oldest item first. With `at` that breaks a rule and no `force`: 409 with `{why}` |
| POST | `/api/schedule/move` | `{post, at, force?}` → `Post` |
| POST | `/api/schedule/remove` | `{post}` → `{ok}` (the UI keeps what it needs for Undo, and Undo is an `add` with `at`) |
| POST | `/api/schedule/post_now` | `{post}` → `{job}` |
| POST | `/api/schedule/pause` | `{paused: bool}` → `{paused}` |
| POST | `/api/schedule/missed` | `{action: "ask"}` moves the last respread batch to Needs you; `{action: "dismiss"}` hides the notice |
| POST | `/api/schedule/discord_test` | `{webhook}` → `{ok}` or an error |
| POST | `/api/test/clock` | (with `CLIPRADAR_TEST=1`) `{now}` fakes `poster`'s clock |

`Post` = `{id, item, platform: "tiktok" | "shorts", local, at, state, by, why, moved_from, tries, title, thumb,
source_title, step?}`.

**zod** (`web/src/api/schemas.ts`):

```ts
export const SchedPost = z.looseObject({
  id: z.string(), item: z.string(), platform: z.enum(['tiktok', 'shorts']),
  local: z.string(), at: z.number(), state: z.string(), by: z.string().default('you'),
  why: z.string().default(''), moved_from: z.string().nullish(), step: z.string().nullish(),
  tries: z.array(z.looseObject({ t: z.number(), what: z.string(), ok: z.boolean(), why: z.string().default('') })).default([]),
  title: z.string().default(''), thumb: z.string().default(''), source_title: z.string().default(''),
})
const PlatRules = z.looseObject({ on: z.boolean().default(false), times: z.array(z.string()).default([]),
  days: z.array(z.number()).default([0, 1, 2, 3, 4, 5, 6]), per_day: z.number().default(3), gap_min: z.number().default(120) })
export const SchedRules = z.looseObject({ agreed: z.number().nullish(), paused: z.boolean().default(false),
  platforms: z.looseObject({ tiktok: PlatRules, shorts: PlatRules }), keep_awake: z.boolean().default(true),
  missed: z.enum(['respread', 'ask']).catch('respread'), discord: z.string().default(''),
  hands_free: z.enum(['off', 'tiktok', 'shorts', 'both']).catch('off') })
export const Schedule = z.looseObject({ rules: SchedRules, posts: z.array(SchedPost).default([]),
  free: z.looseObject({ tiktok: z.array(z.number()).default([]), shorts: z.array(z.number()).default([]) }),
  missed: z.looseObject({ count: z.number(), from: z.array(z.string()), to: z.array(z.string()) }).nullish(),
  needs_you: z.number().default(0), paused: z.boolean().default(false), available: z.boolean().default(true),
  events: z.array(z.looseObject({ t: z.number(), kind: z.string(), text: z.string(), post: z.string().nullish() })).default([]) })
// on QueueItem: sched: z.looseObject({ tiktok: SchedPost.partial().optional(), shorts: SchedPost.partial().optional() }).optional().catch(undefined)
// on Status: needs_you: z.number().default(0), next_post: z.number().nullish()
```

`tests/test_api_contract.py` gets the new routes.

---

## 5. Edge cases

1. **The same clip on both platforms.** That's two posts on one item (`sched.tiktok`, `sched.shorts`), each
   with its own free time, so the gap rule never puts them at the same minute unless you pick that. The
   detail panel links the two ("Also"). Unscheduling one leaves the other. Posting to TikTok doesn't change
   the Short's text (`yt_text`).
2. **The 16:9 YouTube edit** (`platform == "youtube"` items) isn't a Short and gets no Schedule box in Phase A
   (see open questions).
3. **Clip deleted after scheduling.** If the item is removed (×, Clear queue with the box ticked, or
   `delete_skipped_render`), its posts go with it. The UI asks first (section 3.3). If **the file is gone
   but the item stays** (deleted in Explorer, or storage cleanup), the pre-check also checks
   `os.path.isfile(it["path"])` → Needs you, "The clip's file isn't there any more. Render it again." The
   upload's own `StudioError("file", ...)` catches it otherwise. Storage cleanup (`cleanup.py`) **skips
   files with a pending post**.
4. **Clip re-rendered after scheduling** (Retry on an item, or a captions retry). It's the same item `id`, so
   `sched` stays. Its `status` goes back to `queued`/`rendering`. At post time, a post whose item isn't `done`
   **waits up to 30 min** (state "Waiting for the clip to finish rendering"), then goes to Needs you. A clip
   kept again from Moments is a **new** item, so the old one's schedule is unaffected. The Schedule box on the
   new one offers "Move the schedule from the earlier render" when the old item has the same `pid` +
   `clip_id` and a pending post.
5. **Clock, time zone, DST**: section 4.7.
6. **Two clips due at once / an upload already running**: section 4.3. They go one after the other, in
   time-then-TikTok-first order. The gap rule keeps manual scheduling from creating this on one platform.
   Across platforms it's normal.
7. **Press Post for me off.** Scheduling presses Post (and Publish) **for scheduled posts only**, and says so
   three times: in the Schedule box hint, in Settings, and in the first-time confirm. `studio.json` and
   `youtube.json` aren't changed. (Turning the setting on would also change what your manual uploads do,
   which you didn't ask for.) On YouTube this means Public and "not made for kids", as `upload_opts` already
   forces when `publish` is on, whatever Settings › YouTube's visibility says. The Settings › YouTube panel
   gets a line: "Scheduled Shorts always go out Public."
8. **TikTok or YouTube changes their page.** The pre-check catches most of it 10 minutes early
   (`check_page`'s `ok`) → Needs you, "TikTok's page has changed, so Clip Radar can't post on it. Post it
   yourself in TikTok Studio, or wait for an update." The fingerprint goes to `errors.jsonl` as today. When
   one post fails for this reason, **all of that platform's posts in the next 2 hours** are marked "Waits:
   TikTok's page changed" and checked again before each, so a broken page doesn't fail ten posts one by one.
9. **Signed out at 3 AM.** It goes to Needs you plus Discord. Later posts on that platform still run their
   own pre-check, and pass once you sign in.
10. **TikTok asks to confirm** ("Post now" after its content check): already handled by `_upload_once`.
11. **Paused, then resumed**: posts whose time passed while paused are in Needs you. Resuming doesn't post
    them, and offers "**Move 3 paused posts to the next free times**".
12. **Posting rules changed** with posts scheduled: posts keep their times. If any now break the new rules (a
    removed time, a smaller cap, a day turned off), Settings shows "4 scheduled posts don't fit the new times.
    **Move them to the next free times** · Leave them".
13. **Server mode** (another device): Schedule works the same from the phone. Posting still happens on the PC.
14. **Live clipping running**: posting uses the browser window, not FFmpeg, so it runs alongside. It's set
    to below-normal priority like other background work.

---

## 6. Phase B: platform-native scheduling (the PC can be off) ([as built](#b-as-built-5130))

At the slot time minus a lead, or **at scheduling time** when you choose it, Clip Radar uploads the clip now and
sets the platform's own schedule in TikTok Studio / YouTube Studio. Then the platform posts it, and the PC
can be off.

- **TikTok Studio**: the "When to post" option → "Schedule", then its date and time pickers. TikTok only
  allows scheduling from about **15 minutes to 10 days** ahead (to check again when building: TikTok has
  changed it before), so Phase B applies only to posts in that window. Others stay Phase A until they enter it.
- **YouTube Studio**: the Visibility step → "Schedule", then date, time and time zone. YouTube allows much
  further ahead. The Short is uploaded as Private with a publish time.
- **Fragile**: the date and time pickers are custom widgets, and they differ by language and locale. Each
  gets selectors in `SELECTORS` / `YT_DIALOG` and an `EXPECT` stage (`"schedule"`) for `check_page`, plus
  fake pages in `tests/fake_studio.py` (mode `"schedule"`) and the YouTube fake.
- **Verify, then trust**: after setting it, read the scheduled time back from the page (TikTok shows it on
  the content list; YouTube on the video's row). If it doesn't match to the minute, or anything fails before
  the final button, Clip Radar **falls back to Phase A** for that post: the draft is discarded where
  possible, and the post stays on Clip Radar's own timer. The row says "Scheduled on TikTok" (with the
  platform's time) or "Clip Radar will post it" (fallback).
- A new per-platform setting, `Seg`: **Who posts it**: "Clip Radar" (hover: "Clip Radar uploads it at the time.
  Your PC has to be on and Clip Radar open.") / "TikTok" (hover: "Uploaded now and scheduled in TikTok Studio,
  so your PC can be off. Only up to 10 days ahead; later posts wait until they're inside that.").
- Moving or unscheduling a natively scheduled post means editing it on the platform. Phase B ships **Unschedule
  only** (it deletes the scheduled video in Studio, after asking), and Move is "Unschedule, then schedule again".
- States added: `uploaded` ("On TikTok, posts 6:30 PM"), and a Needs you when the read-back fails.

## 7. Phase C: suggested posting times (interface only)

> **Built in 5.11.0: the hook only.** `schedule.set_suggester(fn)` and `schedule.suggested_times(platform)`, where `fn`
> is [`performance.best_times`](learning-from-views.md) (§8.4 there: `{"basis": "yours" | "not_enough", "n", "windows":
> [{"start", "end", "pct", "n", "sure"}], "hours", "tz"}`), asked for `"youtube"` when the platform is Shorts. That
> contract replaces the shape sketched below: suggestions are 3-hour windows, not single times. Scheduled posts already
> call `performance.track(item, platform, how="scheduled")` as §8.4 asks. When Phase C is built it should leave about
> one post in five outside the best window, as §8.4 asks, so other hours keep getting data.

The "learning from views" plan (written in another session) feeds this. The interface first sketched here was:

```python
# src/schedule.py
def suggested_times(platform: str) -> list[dict]:
    """[{"day": 0..6 | None, "time": "HH:MM", "score": 0..1, "why": str, "n": int}], best first. Empty when
    there isn't enough data. Filled by the learning module through set_suggester(fn)."""

def set_suggester(fn: Callable[[str], list[dict]]) -> None: ...
```

- `GET /api/schedule` adds `suggested: {tiktok: [...], shorts: [...]}`.
- Settings › Posting schedule shows, under each card when there are suggestions, "**Suggested from your
  views**: Tue 7:00 PM, Fri 9:30 PM" as chips with **+**. Hover text on each chip is its `why` ("Your clips
  posted around 7 PM on Tuesdays got about twice your usual views, across 14 posts"). Nothing is changed
  without you pressing +.
- `n` below 10 shows "Not enough posts yet to suggest times (4 of 10)".
- What the learning module needs from this feature: each post's `at`, `platform` and item id are recorded on
  `posted` in `outcome.log` and on the item (`sched.<platform>.posted_at`), so views fetched later can be joined
  to the time they went out.

---

## 8. Phases, tests and releases

Each phase is one pull request. A phase marked **release** bumps `src/version.py`, the README badge and
`CHANGELOG.md` (Keep a Changelog) and adds the tests listed (CLAUDE.md). This plan itself is docs only: no
version bump.

### A0: move the upload jobs out of the routes (not a release: no user-visible change)

- `posting.tiktok_job(S, it, press_post, quiet=False)` from the `/api/handoff` closure.
  `ytclips.start_upload(S, it, publish=None, quiet=False)`. The routes call them.
- **Tests**: the existing `test_studio_handoff.py`, `test_youtube_clips.py` and `test_web_exports.py` pass
  unchanged. New `tests/test_posting.py`: `press_post=True` presses Post even with `studio.json` off, and
  doesn't change `studio.json`. `quiet=True` never calls `studio.reveal` or `open_studio` (checked with
  `CLIPRADAR_NO_BROWSER=1` and `studio.opened`).

### A1: scheduled posting, by hand (release, minor: 5.11.0, with A0)

- `schedule.py`, `poster.py` (worker, pre-check, retry, Needs you, keep-awake, missed and respread, clock
  changes), routes, `queue_public` / `restore_queue` changes, the Exports Schedule box, Schedule all and the
  list cell, the Schedule screen, Settings › Posting schedule, the rail badge, the status bar, the quit
  question and the first-time confirm.
- **Python tests**:
  - `tests/test_schedule.py` (pure): `free_times` keeps times, days, the cap and the gap. Skips the past. Counts
    posts already there. `respread` keeps order and spreads, never two in one time. Spring-forward and
    fall-back times (`TZ=Europe/Paris`, `time.tzset()`). `clean` drops bad times, and clamps `per_day` and
    `gap_min`.
  - `tests/test_poster.py`, with a fake clock (`/api/test/clock` or `poster.NOW`) and `fake_studio.py`:
    - a due post uploads with Post pressed, then `state=posted`, with `handoff.auto=posted`;
    - the pre-check signed out (`?login=1`) gives a second check, then Needs you, and nothing is uploaded;
    - a failure before Post gives a retry after 15 min, then Needs you;
    - a failure after Post (fake mode that drops the window after the click) goes to Needs you with no retry;
    - two posts due at once run one after the other, and a manual upload holding the lock makes the
      scheduled one wait;
    - a restart with a missed post gives a respread within 24 h, and Needs you beyond;
    - a restart with `posting` and `handoff.auto=working` goes to Needs you and is never re-run;
    - paused, then the time passes, gives Needs you;
    - an offset change recomputes `at`;
    - keep-awake is called on and off (stubbed `SetThreadExecutionState`);
    - Discord is sent on Needs you (`discordhook._fake`);
    - a file gone gives Needs you;
    - an item re-rendering makes it wait, then post.
  - `tests/test_api_contract.py`: the new routes and shapes.
  - `tests/test_startup.py`: `poster` starts after `load_queue`. `server.quit_question()` is true with a post
    in 12 h, and the idle-quit isn't blocked by it.
- **vitest** (`web/`):
  - `features/schedule/ScheduleView.test.tsx`: grouping by day, state texts (each row of the table in section
    3.1), Needs you box, missed notice, empty and loading, keyboard (↑/↓, Delete then Undo), and the badge count.
  - `features/exports/ExportsView.test.tsx`: the Schedule box (Seg hover text, disabled platform, held clip,
    Schedule anyway), Schedule all (N) and its confirm, the scheduled list cell, and removing a scheduled
    clip asks.
  - `features/exports/postStatus.test.ts`: `schedCell` texts (today, weekday, a later date, needs you).
  - `features/settings/SchedulePanel.test.tsx`: add and remove times, days, every `<Help>` present with its
    text, the next free times line, the Discord check.
  - `features/settings/sections.test.ts`: "posting times" finds Posting schedule.
- **Playwright** (`tests/test_web_*.py`): `test_web_schedule.py`, which schedules a clip against
  `fake_studio`, fakes the clock to the slot, and sees it posted. `test_web_a11y.py` gains the Schedule
  screen.
- **Ships**: schedule clips by hand to TikTok and Shorts, and Clip Radar posts them while it's open.

### A2: hands-free clips are scheduled automatically (release, minor: 5.12.0; [as built](#a2-as-built-5120))

- `schedule_post` step, the Seg in Settings, the re-gate at post time.
- **Tests**: `tests/test_autopilot.py`: a hands-free render is scheduled, a held one (content check, unreviewed,
  campaign length) isn't and records `held` with the reason, and one you rendered yourself isn't. Re-gate at
  post time → Needs you. vitest: the Seg's hover text.
- **Ships**: "Hands-free clips can be scheduled as they render."

### B: platform-native scheduling (release, minor; TikTok and YouTube may be two PRs)

- Selectors and `EXPECT["…"]["schedule"]`, `check_page` stage, fake pages with pickers (two locales), read-back,
  fallback to A, and the "Who posts it" Seg.
- **Tests**: `test_studio_auto.py` / `test_youtube_auto.py` against the fake pickers. The read-back mismatch
  falls back to Phase A. The 10-day window. `test_studio_fingerprints.py` covers the schedule stage.
- **Ships**: "Your PC can be off: scheduled posts can be set in TikTok Studio and YouTube Studio."

### C: suggested times (release, patch or minor, after "learning from views")

- `suggested_times`, `set_suggester`, the chips in Settings. Tests: an empty suggester shows nothing, and the
  chips add a time.

---

## 9. Risks

- **Account risk.** Unattended posting at fixed times is easier for TikTok to spot than a person pressing
  Upload. Mitigations: off by default, an explicit first-time confirm, and the cap and gap rules. An open
  question is whether to add a small random offset (±0 to 4 minutes) to each post.
- **Page changes fail posts while you're away.** Mitigations: the pre-check, Needs you plus Discord, the
  2-hour platform hold (section 5.8), and the fingerprints.
- **"It didn't post" because the PC slept or Clip Radar was closed.** Mitigations: keep-awake, the quit
  question, the missed notice, and Phase B.

---

## 10. The owner's decisions (2026-12-01)

1. **Notification area: yes.** With posts scheduled, closing the window hides Clip Radar there and it keeps posting;
   quitting is from the icon's menu. `pystray` (LGPL-3.0, used unchanged; brings Pillow), collected by PyInstaller in
   `build.yml`. If the icon can't be shown, closing asks first (section 3.4).
2. **Wake the PC for a post: no.** Phase B is the answer for a PC that's off.
3. **Missed by more than 24 hours: Needs you.**
4. **The 16:9 YouTube edit: left out.** Shorts only (the vertical clip uploaded to YouTube).
5. **Random offset: yes, ±0–4 minutes per post.** The Schedule screen still shows the posting time.
6. **Default posting times: none.** Both platforms start off with no times.

Also: A0 + A1 ship as **5.11.0** (main was at 5.10.0); A2 is the next release. Results (5.10.0) came first in the
rail, so Schedule goes **between Exports and Results**.

---

## A0 + A1 as built (5.11.0)

| Piece | Where |
|---|---|
| The upload jobs, shared by the buttons and scheduled posts | `src/posting.py` (`tiktok_job`), `ytclips.start_upload(..., publish, quiet, how)` |
| Rules and free-time arithmetic | `src/schedule.py` (`schedule.json`) |
| The worker | `src/poster.py`: `tick()` every 20 s (and on any change), `restore()` and `handle_missed()` at start, `view()` for the screen |
| The notification-area icon | `src/tray.py`; `app.py` `on_closing` → `to_tray()`; `--tray` at start |
| Surviving a restart | `poster.restore`, `went_up`, `_verify`, `_persist`, `history()`; `posting.kept_step`; `schedule.json.bak`; `src/autostart.py` |
| Routes | `GET /api/schedule`; `POST /api/schedule/{rules,add,move,remove,post_now,pause,missed,discord_test,sign_in}`; `POST /api/test/clock` (tests only); `/api/status` gains `needs_you`, `next_post`, `posting` |
| UI | `web/src/features/schedule/` (`ScheduleView`, `SchedBox`, `MoveDialog`, `schedule.ts`, `events.ts`), `settings/SchedulePanel.tsx` |
| Tests | `tests/test_posting.py`, `test_schedule.py`, `test_poster.py`, `test_schedule_restart.py`, `test_web_schedule.py` (real browser, `fake_studio`, fake clock); vitest `schedule.test.ts`, `ScheduleView.test.tsx`, `SchedBox.test.tsx`, `SchedulePanel.test.tsx` |

Where it differs from the plan above:

- **A post's fields** on `it["sched"][platform]`: `local` (wall clock, the source of truth), `slot` (its epoch),
  `jitter` and `go` (when it actually goes out: `slot + jitter`, ±240 s), `state`, `by`, `why`, `step`, `tries`,
  `checked`, `check_fail`, `recheck`, `moved_from`, `posted_at`, `job`. `state` is `scheduled`, `checking`, `posting`,
  `retry`, `posted` or `needs` (no separate `waiting`/`paused` states: a post waiting for another upload says so in
  `step`, and a paused one goes to Needs you once its time passes).
- **One check or upload at a time from the worker**, in time order, TikTok first: a second post due at the same
  moment waits ("Waiting for the upload before it") rather than queueing on the lock. An upload you start by hand
  still shares `studio_auto._one_at_a_time`, so a scheduled one waits for it. The plan's 30-minute give-up on a long
  wait wasn't built: the upload's own 15-minute limits end it.
- **A missed post** counts from `go`, 2 minutes late or more. It's moved to the first free time from 10 minutes after
  start (so its sign-in check fits). The free times now also keep a 1-minute minimum from now.
- **The 2-hour hold of a platform whose page changed** (edge case 8) wasn't built: each post runs its own check.
- **The first-time agreement** is asked by `/api/schedule/add` answering 409 `agree_first`; the UI asks and sends
  `agree: true`, which saves `agreed`.
- **The detail panel doesn't edit the caption in place**: it says the clip's caption (and YouTube title and
  description) in Exports are used, and links there. One place to edit, as today.
- **Sign in to TikTok / YouTube** opens Clip Radar's own browser window on the site (`/api/schedule/sign_in`), where
  the check and the upload run.
- **Cleanup isn't told about scheduled files yet**; a clip whose file is gone at the check goes to Needs you (and one
  whose file went while Clip Radar was closed is kept for that: see [Surviving a restart](#surviving-a-restart-added-2026-12-01-built-in-5110)).
- **Quit button**: asks when posts are scheduled, saying they can't go out while Clip Radar is closed.
- **Time zone, testable on Windows**: `schedule.ZONE` (None in the app: the PC's own zone through the OS) takes a
  `zoneinfo.ZoneInfo` in the tests, with `tzdata` installed in CI, so the spring-forward and fall-back checks run on
  the Windows runners (Python has no `time.tzset` there).
- **Browser mode** (no app window) has no notification-area icon; its idle quit waits while a post is due within 15
  minutes or running.

## B as built (5.13.0)

| Piece | Where |
|---|---|
| The setting | `schedule.json` `platforms[p].who`: `clipradar` (default) or `native`; Settings › Posting schedule's **Who posts it** `Seg` per platform card |
| Dates and times | `src/native_schedule.py`: `date_text` / `parse_date` (YYYY-MM-DD, MM/DD/YYYY for US English, DD/MM/YYYY, DD.MM.YYYY, "Dec 1, 2026"), `time_text` / `parse_time` (24 h, 12 h), `WINDOW` (TikTok 30 min to 9 days ahead, inside its 15 min to 10 days; Shorts to 300 days), `HANDOFF_LEAD` 45 min, `SET_VALUE` / `READ_VALUE` |
| TikTok | `studio_auto.SCHEDULE` (`schedule_option`, `schedule_date`, `schedule_time`, `schedule_button`), `set_schedule()` (choose Schedule, write, read back, raise `ScheduleRefused` on anything else), `upload(..., schedule_at=)` → `{"scheduled", "at"}`; `EXPECT["tiktok"]["schedule"]`; `check_page(..., schedule=True)`; `scripts/studio_check.py --file … --schedule` |
| YouTube | `youtube_auto.YT_SCHEDULE`, `_finish` with `opts["schedule_at"]` (the visibility step's Schedule; who it's for must be taken first, as for Publish) |
| The handover | `poster`: a pending post whose platform is `native` and that didn't fall back is handed over (`_start_handoff`, state `handing`) once `in_window`; `too_far` waits; `too_soon` falls back. `_finish_handoff`: scheduled → `handed`; Schedule pressed but not confirmed → `handed` with `unsure`; anything before the press → `_fall_back` (phase A, `native_why`, the item's upload record restored) |
| After the handover | `handed` isn't pending (no keep-awake, no tray, not paused): `_follow_handed` / `_look` read your profile from 20 min after its time, every 30 min, for 48 h (`went_up`, off the worker's thread); found → Posted with `performance.track(..., posted_at=slot)` and the history; not found → Needs you, never posted. The item's `posts[...]["at"]` is set to its time, so Results looks then |
| Never twice | Pressing Schedule maps to the `post` / `publish` step, saved before the click (`posting.kept_step`); `restore()` turns a `handing` post with that step (or `auto: scheduled`) into `handed` (`unsure` unless confirmed), else falls back. `remove` (without `forget`), `move` and `post_now` refuse on handed posts, saying to change it in the Studio; `POST /api/schedule/remove` takes `forget: true` |
| UI | `ScheduleView` ("In TikTok's schedule", "Handing it to TikTok", "May be in TikTok's schedule", the fallback's reason, **Forget it here** with a confirm), `rulesLine` ("· TikTok posts them"), Exports' `handoffCell` / `handoffStatus` and the YouTube panels (`auto: scheduled`) |
| Tests | `tests/test_native_schedule.py` (formats; TikTok in English and Spanish, YouTube in English and German, against `fake_studio` / `fake_youtube` in a headless browser; no Schedule option and a time that won't stick are refused with nothing pressed; `check_page --schedule`), `tests/test_poster_native.py` (window, handover, fallback, lost after press, restart mid-handoff, handed after restart, Forget, Shorts, found → Posted with link), `test_schedule_restart.py` (handed across a hard kill), `test_web_schedule.py` (Who posts it in Settings; a clip handed over in Clip Radar's TikTok window on the stand-in page; the row and Forget it here; not posted at its time); vitest. The YouTube stand-in moved to `tests/fake_youtube.py` |

Where it differs from the plan:

- **The selectors are guesses.** They can't be checked against a signed-in TikTok Studio or YouTube Studio from the
  cloud. So Who posts it starts on Clip Radar, the hover text says the platform option is new, every refusal falls
  back to phase A and is recorded with a fingerprint, and TikTok's boxes can be checked on the owner's PC with
  `studio_check.py --file … --schedule`. YouTube's can't be checked that way (a file put in makes a draft); a refused
  scheduled upload's fingerprint shows them instead.
- **Who posts it applies to every post not handed over yet**, not only new ones; posts already handed stay with the
  platform.
- **A handed post goes out at its posting time exactly** (no ±4 min offset): the platform's picker sets the minute.
  If the picker only takes some minutes and reads back different, the post falls back to phase A.
- **Moving or unscheduling a handed post isn't automated** in the Studios: Clip Radar says to do it there, then
  Forget it here.
- **Pause posting doesn't stop a handed post**: the platform has it.

## A2 as built (5.12.0)

| Piece | Where |
|---|---|
| The setting | `schedule.json` `hands_free`: `off` (default), `tiktok`, `shorts`, `both`; `schedule.hands_free_platforms(rules)` |
| The automation step | `autopilot_steps.schedule_post`, on `render_done`, after `latency_render`; `outward=True` (the gate first); `concerns=hands_free_schedule_on` (off: not run, nothing recorded) |
| The gate again at post time | `poster.regate`, for posts with `by == "hands_free"`, every tick from 10 minutes before (before the sign-in check, and while it waits to post) and before a retry |
| First-time agreement | `POST /api/schedule/rules` with `hands_free` other than off answers 409 `agree_first` until agreed; Settings asks `AGREE` (and `AUTOSTART`), then sends `agree: true` |
| The Schedule screen | `GET /api/schedule` gains `reach` (the last post still to go, per platform) and `held` (clips whose last `schedule_post` record from a render is held or skipped, and that aren't scheduled) |
| UI | `SchedulePanel` (the `Seg`, a hint per option), `ScheduleView` ("Scheduled up to …", "Hands-free clips: …", **Not scheduled on their own**, "Scheduled on its own (hands-free)" on a row), `SchedBox` ("Not scheduled on its own: …", `heldWhy`) |
| Tests | `tests/test_schedule_handsfree.py` (the real server's queue and steps, a fake clock, Europe/Paris through `tzdata`); `test_autopilot.py` (the step list); `test_web_schedule.py` (the Settings choice, a hands-free render scheduled, a held one explained in Exports and on Schedule); vitest for the panel, the screen and the box |

Where it differs from the plan:

- **A clip you rendered yourself** is recorded as `held` ("You rendered it yourself: …"), as asked, rather than not
  recorded: the step runs for every render while hands-free scheduling is on, and says why it left a clip alone. When
  it's off, nothing is recorded.
- **The 16:9 YouTube edit** is recorded as `skipped` (it isn't a Short).
- **No free time in the next 60 days** (`schedule.AHEAD_DAYS`) is recorded as `skipped` with that reason, and the clip
  shows under Not scheduled on their own.
- **A post you scheduled yourself isn't re-gated**: your choice, as sending to Discord by hand isn't gated.
- **The re-gate's Needs you** says what holds it and that it was scheduled on its own; Post now there posts it as you
  ask (not re-gated).

## Surviving a restart (added 2026-12-01, built in 5.11.0)

The owner's requirement: **if Clip Radar closes completely and opens again, it remembers everything and carries on
where it left off**, whether it was quit from the notification area, crashed, was killed, or the PC restarted or lost
power.

**Saved as it changes, atomically.** Every change is on disk at once through `persist.write_json` (a temporary file,
fsync, then a rename: a crash or power cut leaves the old file or the new one, never half). Nothing waits for a clean
shutdown.

| What | Where |
|---|---|
| The rules, Pause posting | `schedule.json`, and a copy in `schedule.json.bak` written with it |
| Every post: platform, posting time, its offset (`jitter`, `go`), state, why it needs you, what was tried (`tries`, which counts retries), when it was checked | the clip's queue item, `it["sched"][platform]`, in `queue.json`, saved at once (`poster._persist` → `server.save_queue`, not the usual 0.3 s delay) at every change |
| The caption, the YouTube title and description | the item, as before (Exports saves them) |
| Each step of an upload, including **Pressing Post / Publishing, saved before the click** | `it["handoff"]["step"]`, `it["yt"]["step"]` (`posting.kept_step`) |
| What was posted | `schedule_history.json` (the newest 500), so removing a clip from Exports doesn't forget it went out |

**On the next start the worker resumes by itself** (`poster.restore`, from `server.start` after `load_queue`):
- Future posts carry on, with the same offsets. Missed ones follow section 4.5: within 24 h they move to the next
  free times, never all at once; beyond that they go to Needs you. The Schedule screen shows what it showed before,
  plus the missed notice.
- A clip whose file went while Clip Radar was closed keeps its post (`persist.restore_queue` no longer drops it), which
  then needs you ("the clip's file isn't there any more").

**An upload that was cut off never posts twice.** A post that was `posting` (or `verifying`) when Clip Radar closed is
looked at before anything else happens:

| What was saved | What Clip Radar does |
|---|---|
| `handoff.auto` / `yt.auto` says posted / published | Posted |
| Post (Publish) was never pressed: its upload saved every step, and none was the press | It can't have gone out: scheduled again, checked first like any post, counted as a failed try (twice: Needs you) |
| Post may have been pressed (`step` is post/publish, or `auto` is pressed) | Clip Radar looks for it on your public profile (`poster.went_up`: `performance.read("profile")` and `performance.candidates`, as Results finds a post you finished by hand). Found clearly: **Posted**, with its link tracked (`performance.track(..., "scheduled")`), so its views are followed. Not there, or the profile can't be read: **Needs you**, "It may have posted: check your profile before posting it again". Never retried blindly. |

The profile is used rather than TikTok Studio's content list because it needs no browser window and no sign-in, it
covers YouTube Shorts the same way, and it's the reading Results already relies on. A post that went up seconds
before the crash may not be on the public profile yet: that case is Needs you, never a second post.

**Open Clip Radar when Windows starts** (`src/autostart.py`): off by default, in Settings › Posting schedule with a
hover explanation, and asked right after the first-time agreement ("Not now" leaves it off). Clip Radar had no such
setting before. On, it adds `"ClipRadar.exe" --tray` to the current user's Run key; started that way, Clip Radar opens
in the notification area with its window hidden (`app.py`). It doesn't wake the PC or sign you in.

**Tests** (`tests/test_schedule_restart.py`): a process holding a schedule is killed with `os._exit` (no shutdown) and
started again; each interrupted-upload outcome (never pressed, found, not there, unreadable); a half-written, damaged
or wrong-shaped `schedule.json` (its backup, then the defaults); the Schedule screen's posts the same after the
restart; the worker carrying on to post at the next time; a change on disk at once. `tests/test_posting.py`: Pressing
Post is saved before the click.

---

## Mockups

Static HTML built on the app's own `web/src/styles/tokens.css` and `app.css` (sources in
[`../images/plans/scheduled-posting/mockups/`](../images/plans/scheduled-posting/mockups/); `mock.css` there holds
the proposed `sched-*` classes), shot with Playwright at deviceScaleFactor 2.

| | |
|---|---|
| Schedule, upcoming posts | ![](../images/plans/scheduled-posting/schedule-main.png) |
| Needs you, missed while closed, toast | ![](../images/plans/scheduled-posting/schedule-needs-you.png) |
| Settings › Posting schedule | ![](../images/plans/scheduled-posting/schedule-settings.png) |
| Exports: Schedule box, Schedule all, list cells | ![](../images/plans/scheduled-posting/exports-schedule.png) |
| Empty | ![](../images/plans/scheduled-posting/schedule-empty.png) |
| Quit with posts due | ![](../images/plans/scheduled-posting/quit-with-posts.png) |
