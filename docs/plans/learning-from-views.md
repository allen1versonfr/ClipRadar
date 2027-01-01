# Learning from views: how posted clips do on TikTok and YouTube Shorts

**Goal:** Clip Radar learns from the clips you keep, skip and post (`src/learning.py`). This plan adds a second
teacher: how the posted clips actually do. After a clip goes up on TikTok or YouTube Shorts, Clip Radar reads its
public view, like and comment counts a few times in its first week. It compares each post with the account's own
usual and, once there are enough posts, uses that to:

- move moments like your best-performing posts up the list, a little and with a cap,
- say plainly what has done well (signals, titles, length, posting time), and
- give the scheduled-posting plan its "suggested times".

Platforms: **TikTok and YouTube Shorts only.** No Instagram Reels, no Kick. Nothing leaves the PC except requests
that read public pages.

Read [`README.md`](README.md) in this folder first. Line numbers are from Clip Radar 5.8.7 and will drift. The
function names are what to search for.

**Contents:** [1 The answer: a new Results screen](#1-where-it-lives-a-new-results-screen) ·
[2 What exists today](#2-what-exists-today) · [3 What yt-dlp really returns](#3-what-yt-dlp-really-returns-checked) ·
[4 Screens and states](#4-every-screen-and-state) · [5 Knowing where each clip went](#5-knowing-where-each-clip-went) ·
[6 Collecting the numbers](#6-collecting-the-numbers) · [7 Scoring](#7-scoring-fairly) ·
[8 Using the scores](#8-using-the-scores) · [9 API and schemas](#9-api-routes-and-zod-schemas) ·
[10 Evaluation](#10-evaluation-checking-it-helps-without-fooling-ourselves) · [11 Phases](#11-phases) ·
[12 Risks](#12-risks) · [13 Open questions](#13-open-questions-for-the-owner)

---

## 1. Where it lives: a new Results screen

**Recommendation: a new top-level screen called "Results", in the rail between Exports and Export VOD**, plus small
additions to Exports and Settings. Not a panel squeezed into an existing screen.

```
Home · Moments · Exports · Results · Export VOD · Segments · Settings
```

![The Results screen with a week of numbers](../images/plans/learning-from-views/results.png)

### Why a screen of its own

1. **It answers a different question.** Moments is "which moments are good", Exports is "is my clip rendered and
   posted". Results is "how did my posts do, and what's working", across weeks and many VODs. That deserves its own
   place, the same way Export VOD and Segments got theirs.
2. **Exports can't hold history.** Exports is a working list. People empty it with Clear queue (5.8.7 added Clear list
   to two more screens for the same reason) and Remove from list. A post's numbers arrive over 7 days and are useful
   for months, so they must outlive the queue item. Results reads `performance.json`, not the queue.
3. **Settings › Clip ranking is the wrong size and the wrong kind of place.** It's a settings panel with one row per
   streamer. Results needs a sortable list of posts, a detail panel with a chart, and per-account summaries. The
   ranking part (what views taught the model) still goes in Clip ranking's "What it learned", next to the rest of
   what ranking learned, so there is still one place that explains ranking.
4. **It follows the app's one structure** (DESIGN.md, RHYTHM 2): a view header with filters, a list, and a detail
   panel on the right, like Exports and Export VOD. Nothing new to learn.

### The parts that live in existing screens

| Where | What | Why there |
|---|---|---|
| **Exports**, list | A **Views** column after Posted | You see a fresh post's numbers where you posted it, without switching screens. |
| **Exports**, clip panel | **How it's doing** (numbers per platform, "Better than N%") and **Links to the posts** (always shown once posted, not only for a campaign) | Paste a missing link right where you posted it. |
| **Settings › Posting › Views** (new section) | On/off, how much ranking uses views, accounts and Forget | Settings stay in Settings (DESIGN.md); Results links to it. |
| **Settings › Clip ranking**, What it learned | "What views taught it (learned)" | One place explains everything ranking learned. |

**Why "Results" and not "Performance" or "Insights":** Settings already has a **Performance** section (renders and
downloads at once, the encoder), so a Performance screen would make the search box and the docs ambiguous.
"Insights" is marketing language. "Results" is the word a streamer uses ("how did that clip do?"). The heading under
it says what it is. Alternatives are in [open questions](#13-open-questions-for-the-owner).

**Rail badge:** Results shows the existing grey `.rail .badge` with the number of posted clips whose link is needed
(as Moments shows moments to go through). It shows nothing otherwise: views going up isn't something to act on.

**Address:** `#results`, and `#results/<post key>` selects a post (the way `#review/<pid>` opens a video), so
"See in Results" in Exports links straight to it.

---

## 2. What exists today

- **Learning** (`src/learning.py`). `record(streamer, key, feat, action)` stores a sample per decision:
  `{"k": key, "f": {FEATURES…}, "y": 0|1, "w": 1|2}` (posting weighs 2). `_fit` is a small L2 logistic regression in
  numpy. `adjuster(streamer)` returns `trust * MAX_SHIFT * tanh(2.2 * (p - keep_rate))` per clip, MAX_SHIFT = 2.5,
  trust full at 40 decisions, starting at 8. `explain()` feeds Settings › Clip ranking › What it learned
  (`LearningPanel.tsx`, `Explanation`), sorted into facts, learned and built in. `forget(streamer)`.
- **The features** are `analysis.clip_features` (`src/analysis.py:1007`): chat, audio, laugh, scream, cheer, speech,
  emotes, length (minutes), clipreq, pos. They are on each clip as `d["feat"]`; `server.record_feedback` builds the
  learning key as `f"{live or source}|{int(at)}"`.
- **The queue item** (`render_queue.queue_add`) has `id, pid, clip_id, title, post, platform ("tiktok" | "youtube"),
  start, end, source_title, link`, but no streamer and no features. It is saved in `queue.json` and goes away with
  Remove from list or Clear queue.
- **TikTok posting** (`routes.py` `/api/handoff`). Auto: `studio_auto.upload(...)` returns `{"posted", "pressed"}`
  and sets `it["handoff"]["auto"]` to `posted | pressed | ready | failed`. `posted` is only true when TikTok's
  confirmation was seen (`SELECTORS["posted"]`, which includes landing on `/tiktokstudio/content`). Pass-through
  (`studio.handoff`) only opens TikTok Studio, so `it["handoff"] = {"at", "url"}` and Clip Radar never learns
  whether you posted. Both record `post` feedback.
- **YouTube posting** (`ytclips.start_upload`, `youtube_auto.upload_youtube`). Since 5.1.3 a TikTok clip can also go
  up as a Short (`YouTubeBox`), so **one queue item can have two posts**. `it["yt"]["auto"]` is `published | ready |
  failed`. Publish is only pressed with "Publish for me"; otherwise you press it.
- **The pasted link** (`/api/queue/post_url`, `it["post_url"]`) exists only for campaigns: `SubmitPanel` returns null
  without one. It is a single field, so it can't hold a TikTok link and a Shorts link.
- **The posting automation** goes through Clip Radar's own signed-in browser window (CDP, `cdp.py`), with selectors
  kept in one place (`SELECTORS`, `YT`, `YT_DIALOG`) and checked against saved fingerprints of the real pages
  (`tests/assets/studio_fingerprints/`, `scripts/studio_check.py`).
- **yt-dlp** is used two ways (`acquire.py`): the standalone `yt-dlp.exe` the app keeps updated, then the Python
  module. `probe_url` already reads metadata without downloading.
- **App start** fires `autopilot.APP_STARTED`; steps are registered in `autopilot_steps.py` (for example
  `cleanup_start`). `outcome.log` writes one Outcome line per attempt at something outside, for
  `scripts/reliability_report.py`.

---

## 3. What yt-dlp really returns (checked)

Checked on 30 Nov 2026 against **yt-dlp 2026.11.23**, by reading its source (`yt_dlp/extractor/tiktok.py`,
`yt_dlp/extractor/youtube/_video.py`) and by running it from a cloud machine (a datacenter IP, which TikTok and
YouTube trust less than a home PC) on public posts.

### TikTok

| Call | What came back | Notes |
|---|---|---|
| One post (`/@user/video/ID`), `skip_download` | `view_count` 160,500, `like_count` 35,200, `comment_count` 5,835, `repost_count` 1,542, `save_count` 651, `timestamp`, `uploader`, `channel_id` (the account's `secUid`) | Large counts are **rounded** (to about four figures); small ones are exact. Fine for comparing a post with the account's own usual. |
| A profile (`/@user`), `extract_flat`, newest first | Per post: `id`, `url`, `view_count`, `like_count`, `comment_count`, `timestamp`, the caption as `title` (cut at 72 characters; `description` has all of it) | **One request gives 15 posts**, with exact small counts. Good for checking several posts at once and for finding a post by caption and time. |

From the source:

- The page is read from TikTok's embedded data (`webapp.video-detail` → `itemStruct.stats`: `playCount`,
  `diggCount`, `commentCount`, `shareCount`, `collectCount`; `createTime`).
- Requests use browser impersonation (`impersonate=True`), which needs `curl_cffi`. The official `yt-dlp.exe`
  includes it; the `yt-dlp[default]` pip extra (our `requirements.txt`) **does not**. So the collector uses the
  standalone exe first, like downloads do, and the module only as a fallback.
- TikTok sometimes answers with a JavaScript challenge; yt-dlp solves it itself
  (`_solve_challenge_and_set_cookies`) or fails with "Unable to extract universal data". Treat that as "limited, try
  later", not "gone".
- Status codes tell us what happened: `10216` private post, `10222` private account, `10204` "your IP address is
  blocked", any other non-zero code "Video not available" (deleted, or a hiccup: confirm before believing it, §6).
  A redirect to `/login` means TikTok wants a sign-in for this request.
- **Renamed accounts don't break links.** The URL pattern accepts any handle, even an empty one
  (`https://www.tiktok.com/@/video/7668…` is in yt-dlp's own tests), so the video ID is what matters. The account is
  identified by `channel_id` (`secUid`), which doesn't change when the handle does.
- The profile listing uses TikTok's internal list API with a made-up device id; yt-dlp has code for when TikTok
  "keeps sending the same page". It's the less reliable of the two calls, so the single-post page is the fallback for
  each post.

### YouTube Shorts

| Call | What came back | Notes |
|---|---|---|
| One Short (`/shorts/ID`), `skip_download`, `ignore_no_formats_error` | `view_count` 6,567,424 (exact), `like_count` 90,994, `comment_count` 2,300 (rounded) | From the cloud machine YouTube answered **429 Too Many Requests** and "Sign in to confirm you're not a bot", and **still** gave the counts (from the watch page's own data). `timestamp`, `channel_id` and `availability` were missing in that case. |
| A channel's Shorts tab (`/@handle/shorts`), `extract_flat` | Per Short: `id`, `url`, `title`, `view_count` rounded (3,100,000), no likes, no date | Good for **finding** a Short by its title; not for the numbers. |

From the source: `view_count` comes from `videoDetails.viewCount` (exact), the like count from the like button's
accessible text, the comment count from the comments header (shown rounded, "2.3K"). `media_type` is `short` when
YouTube says the video is Shorts-eligible. Private and removed videos raise errors with "Private video" / "Video
unavailable". Since March 2025 a Short's "views" count every start and replay; Studio's "engaged views" aren't public.
That's fine as long as Shorts are only compared with Shorts.

**Without a JavaScript runtime** yt-dlp warns that YouTube extraction is deprecated and formats may be missing. We
don't need formats, and the counts came back without one. Phase 1 must still check this on the test PC with the
bundled exe, because YouTube changes this often.

### What this means for the design

- Public counts are enough to learn from, **with no sign-in and no cookies**. The collector never passes
  `--cookies-from-browser`, even though downloads can.
- Rounding and Shorts' replay-counting mean only **relative** numbers are trusted: each post against the same
  account on the same platform.
- Retention, watch time, where viewers came from and followers gained are only in each site's Studio analytics
  (signed in). That is a possible later phase (§11, phase 6), not part of this plan's scope.

---

## 4. Every screen and state

All wording is in the app's voice: plain, short, no jargon. Every control whose effect isn't obvious has a hover
explanation (DESIGN.md "Settings explain themselves"); the texts are given below in full. Colours are only the
existing tokens: data is drawn in greys, green stays for the selection, the main action and progress, the existing
`--warn` yellow marks "link needed" and "couldn't read". No new hues.

### 4.1 Results, with numbers

![Results with numbers](../images/plans/learning-from-views/results.png)

**Header** (`.view-head`, as Exports):

| Control | Wording | Hover explanation |
|---|---|---|
| Title + summary | **Results** · "71 posts · checked 4 min ago" (or "· 1 link needed") | none |
| Account | dropdown: All accounts, then each account ("@novaclips.daily (TikTok)", "Nova Clips Daily (YouTube)") | none (obvious) |
| Platform | `Seg`: Both / TikTok / YouTube Shorts | none (obvious) |
| Posted in | dropdown: Last 30 days / Last 90 days / Everything | none |
| **Check now** (ghost button) | "Check now" | `Tip`: "Reads the numbers for posts that are due a check now, instead of waiting. Posts checked in the last 15 minutes are skipped, so it can't flood TikTok or YouTube with requests." |

**Tiles** (four `.tile`s, a stat-tile row, no charts):

1. **Posts tracked**: 71, "45 TikTok · 26 YouTube Shorts".
2. **Your usual on TikTok** `<Help>`: 18.0k, "views at 7 days (middle of your last 60)". Help: "Half of your last 60
   TikTok posts got more views than this by their 7th day, half got fewer. Each post is compared with this, not with
   other accounts: your audience is what matters, and it changes as you grow."
3. **Your usual on YouTube Shorts**: same, for Shorts. A platform with fewer than 5 posts with a week shows "Not yet",
   "needs 5 posts with a week of views".
4. **Ranking uses views**: "52%", "of the full effect · full at 100 posts"; or "Not yet" (below 20), "Off" (Settings),
   or "Paused" with "it didn't pass the check on your posts" (§8.1).

**What's working** panel (§4.6 has the wording rules), with `<Help>`: "Clip Radar compares your posts that did better
than your usual with those that didn't: what the moment had, the kind of title, the length. Only differences that hold
up across enough posts are shown. It can't tell why a post did well, so read these as hints."

**When your posts did best** panel: one sentence naming the best window, the certainty chip, and a 24-bar chart of
how posts did by the hour they went up (local time). Bar height is the median "better than" of posts that went up in
that hour, smoothed over the hour either side; an hour with no posts is an empty baseline tick, so "no posts then"
never looks like "did badly then". Bars in `--bg4`, the best window in `--tx1`. The chart has an `aria-label` with
the sentence, and the numbers are in a table under "Show as table" (DESIGN: identity never by colour alone; dataviz:
a table view). "Scheduled posting suggests these times" appears only when that feature exists (§8.4).

**Your posts** table (`.ex-table`, sortable by Posted, Views and Against your usual):

| Column | Shows |
|---|---|
| (thumbnail) | the clip's thumbnail, kept in `performance.json` as a small file path (§6.1) |
| Clip | title, platform chip (`.plat`), streamer under it |
| Posted | "Tue 26 Nov, 19:40" (local time from the site's own post time) |
| Views | latest views; under it "7-day", "so far · 2 days", "first check at 13:02", "at 3 days" for one that's gone |
| Against your usual `<Help>` | a small grey track with a mark at the post's place and a tick at the middle, and "Better than 91%". Help: "Better than 91%: this post had more views at 7 days than 91% of your last 60 posts on the same platform. 50% is an ordinary post for you." Before 7 days: "Collecting" / "Waiting". |

**Detail panel** (right, 320 px, like Exports' clip panel):

- the clip's preview (the rendered file if it's still on the PC, else the thumbnail), title, streamer, post time,
  length;
- **Views in its first week**: a line through the 1 h / 1 d / 3 d / 7 d readings, 2 px, ≥ 8 px points, one dashed
  line for "your usual at 7 days", direct label on the last point only; under it a compact table of views, likes and
  comments at each check (the table view of the chart);
- the fine print: "Better than 91% of your last 60 TikTok posts at 7 days. Counts are TikTok's public ones, rounded the
  way TikTok shows them.";
- **What the moment had**: Title ("A line said on stream" / "Viewers' clip title" / "Chat's phrase" / "A mood line" /
  "Your own"), Length, Signals (the features above the streamer's usual, in `explain()`'s labels), Score;
- buttons: **Open post** (opens the link in the browser), **Change link**, **Stop tracking** with `Tip`: "Clip Radar
  stops checking this post and leaves it out of what it learns. Its numbers so far stay until you forget the
  account."

Selecting a row is the same as in Exports (row highlight `--bg3`, panel on the right). Below 900 px wide the panel
drops under the list, like `.ex-split`.

### 4.2 Exports with views

![Exports with the Views column and How it's doing](../images/plans/learning-from-views/exports-views.png)

- **Views** column, after Posted, right-aligned: the latest views of the item's own platform's post, with one small
  line: "Better than 91%" (a week old), "2 days so far", "First check at 13:02", **"Link needed"** in `--warn`, or
  nothing when it isn't posted. A TikTok clip that also went up as a Short shows its TikTok number; the panel shows
  both. Header `<Help>`: "The post's views on TikTok or YouTube, checked a few times in its first week while Clip Radar
  is open. Compared with your usual once it's a week old."
- **How it's doing** (in the clip panel, after the posting boxes): per platform the chip, "7 days · checked Tue 3 Dec",
  three small numbers (views, likes, comments) and "Better than 91% of your TikTok posts", then **See in Results** and
  **Open post**.
- **Links to the posts**: one field per platform the clip went to (TikTok, YouTube Shorts), shown for every posted
  clip, **not only with a campaign**. Its hint says where the link came from: "Found by Clip Radar after TikTok said it
  was posted", "Read from YouTube Studio while uploading", "Matched on your profile by caption and time", "Pasted by
  you". The campaign box (`SubmitPanel`) keeps its own "Link to your post" field, but both write the same place
  (§5.4), so you paste once.
- The **Posted** cell gains "Shorts ✓" when the clip went up as a Short too (today it shows only TikTok's state).

### 4.3 Not enough posts yet

![Not enough posts yet](../images/plans/learning-from-views/not-enough.png)

- The What's working and When panels are replaced by one panel, **Not enough posts yet**, with a progress meter (green
  is allowed: it's progress): "**9 of 20** posts have a full week of views", and on the right "5 more are still in
  their first week".
- Under it: "At 20, Clip Radar starts saying what's working and starts nudging the ranking a little. The nudge grows
  until 100 posts. At the pace you post (about 4 a week on TikTok) that's around **mid-January**." The date is only
  shown when there are at least 4 posts in the last 30 days to estimate the pace from; otherwise the sentence stops
  after "100 posts".
- A grey box: "Until then: views are collected for every post Clip Radar knows the link to. Each is checked after about
  1 hour, 1 day, 3 days and 7 days, while Clip Radar is open. Missed checks are caught up when you open it."
- Tiles: Posts tracked, **Links needed** (with "posts Clip Radar couldn't find"), Ranking uses views "Not yet".
- The list works as usual, with a Status column instead of "Against your usual": Waiting / Collecting / Week done.
- The 20 is counted **per platform** for "your usual" (5 needed, §7) but **across both** for the ranking model (it
  learns from the moment, whichever platform it went to).

**Nothing posted yet** (no posts at all): the `.empty` message "No posted clips yet. When you post a clip from Exports
(Upload to TikTok, Upload to YouTube, or Open TikTok Studio), its views show up here." and a button **Go to Exports**.

**Switched off** (Settings › Views unchecked): "Clip Radar isn't checking your posts' views." with the primary
button **Turn it on** and "Numbers collected before are kept." Turning it on here is the same setting as in
Settings; the button is the only place outside Settings that changes it, because it's the screen's main action.

### 4.4 A link that's missing, or couldn't be read

![Link needed, with candidates and paste-a-link](../images/plans/learning-from-views/link-missing.png)

- A `.notice` at the top while any link is needed: "1 posted clip has no link, so its views can't be checked. Pick the
  post or paste its link on the right." It disappears once every link is known or dismissed.
- The row's Status says **Link needed** (`--warn`). The panel says why, in words that fit what happened:
  - finished by hand in TikTok Studio: "You finished this one in TikTok Studio yourself, so Clip Radar didn't see the
    post go up.";
  - Clip Radar pressed Post but couldn't read the link: "TikTok said it was posted, but Clip Radar couldn't read the
    link from TikTok Studio.";
  - YouTube, Publish left to you: "Clip Radar uploaded it, and you published it in YouTube Studio." (the link is
    usually known already, §5.2; this shows only when it isn't).
- **Which post is it?** Up to three candidates from the account's public profile that went up around then (caption,
  time, length; "caption matches" when it does), each with **This one**. The best match's button is primary. Shown only
  when there is more than one candidate, or one that isn't certain (§5.3). The account comes from earlier links; with
  none yet, this part is skipped and only the paste field shows.
- **Or paste the link to the post**, placeholder "https://www.tiktok.com/@you/video/…" (or a Shorts link), hint "Open
  the post on TikTok, press Share › Copy link, and paste it here." **Save link** checks the link is TikTok or YouTube
  and the right platform, else says so ("That's a YouTube link; this clip went to TikTok.").
- **I didn't post it**, `Tip`: "Stops looking for this post, and counts the clip as one you kept rather than posted."
  (it re-records the learning decision as `keep`, §8.1).
- Fine print: "Clip Radar looks for a post by reading your public TikTok profile: the caption and the time it went up.
  It never signs in to do this, and it never picks a post for you unless only one matches."

**Couldn't read** (the link is known but the numbers didn't come): Status "Couldn't read" (`--warn`) with "Trying again
at 15:00", or "TikTok is limiting checks; trying again tomorrow". Panel: the last numbers read and when, and "Clip Radar
tries again on its own. If this keeps happening, update yt-dlp in Settings › Downloads and tools." (yt-dlp.exe updates
fix most of these.)

**Post gone** (deleted or private, confirmed twice): Status "Post gone", "Deleted or made private". Its numbers so far
stay visible; it's **left out** of "your usual", the insights and the model (a post deleted on day 2 says nothing about
how it would have done). Panel: "This post is gone or private now. If you made it private on purpose, that's all
there is to it; if it's back, press Check now."

### 4.5 Settings

![Settings › Views, and Clip ranking's What it learned](../images/plans/learning-from-views/settings-views.png)

**Settings › Posting › Views** (new section, id `views`, after YouTube; search words "views likes comments results
tiktok youtube shorts performance how did my clips do accounts forget statistics analytics"):

- Header checkbox **Check how my posts do** (on by default; see open questions). The paragraph under it explains it,
  so no extra hover: "After you post a clip, Clip Radar reads its public view, like and comment counts from TikTok and
  YouTube a few times in its first week, while it's open. It reads public pages only: it never signs in, and nothing
  about you is sent anywhere."
- **Use views when ranking clips** `<Help>`: "How much what did well on TikTok and YouTube moves similar moments up
  Clip Radar's list. It never adds or removes moments, and it stays off until there are enough posts to be useful."
  A `Seg` with a hint on each option:
  - **Off**: "Views are still collected and shown in Results, but clip ranking ignores them."
  - **A little** (default): "Moments like your best-performing posts move up the list, by at most 1.5 points (strong
    moments score 3 to 8). It only starts once 20 posts have a week of views, and only if it passes a check on your own
    posts."
  - **More**: "Moves moments by up to 2.5 points, as much as your keeps and skips can. Worth it once you have 100 or
    more posts and Clip ranking says the check passed."
- **Accounts** table: name + platform chip, "45 posts tracked · first Sep 30", **Forget** (confirm dialog: title
  "Forget @novaclips.daily?", body "Its 45 posts' numbers are deleted from this PC and taken out of ranking. Your
  posts on TikTok aren't touched.", danger button Forget). **Forget everything** (danger), with the line "Forget deletes
  that account's numbers from this PC and takes them out of ranking. Your posts aren't touched."
- Turning the checkbox off stops all checking and link-finding at once; nothing is deleted. Results then shows its
  off state (§4.3).

**Settings › Clip ranking › What it learned** gets one more block between "What ranking does with it" and the rules:

> **What views taught it** (learned from 52 posts with a week of views)
> - Chat reaction moves clips up clearly
> - Clip length moves clips down slightly (shorter did better)
> - At 52% of its full effect; full at 100 posts. Checked on your 13 newest posts: it put the better-viewed one first in
>   63% of pairs (a coin toss is 50%).

When it doesn't pass the check: "Views didn't help predict which of your newest posts did better (51% of pairs, a coin
toss is 50%), so ranking doesn't use them yet. It checks again as more posts reach a week." The `ex-status` line stays
about keeps and skips; views add their own line, so it's clear which teacher did what.

**A note from building the mockups:** `.seg` has `overflow: hidden` (`app.css:170`), which clipped a `Seg` option's
hint bubble in the mockup until it was allowed to overflow. Check the real `Seg` hints in phase 4 and, if they're
clipped there too, fix it in `app.css` (it would affect every `Seg` hint since 5.7.4).

### 4.6 How "what's working" stays honest

Data here is few, noisy and heavy-tailed, and the app can't see most of what makes a post do well (the sound, the
thumbnail frame, the hook in the first second, the algorithm's mood that day). The wording rules, enforced by
`performance.insights()` and its tests, not left to each string:

1. **Past tense, about your posts, never about cause.** "Clips where chat reacted hard **did better**." Never
   "gets you more views", "makes", "causes", "boost", "secret", "best".
2. **Both sides' numbers and counts, every time.** "Usually better than 64% of your posts, against 41% for the rest ·
   38 and 33 posts."
3. **A certainty chip on each, and nothing below the lower bar.** "Early sign" or "Clear pattern" (§7.3). A
   difference that's neither is not shown at all, rather than shown with a weak label.
4. **At most three**, the clearest first. Fewer is fine; "Nothing stands out yet" is a real answer.
5. **Name the obvious confounder.** If 70% or more of the better group is one streamer's clips, the line ends
   "(mostly nova_plays's clips)", because "chat reacted hard" may just mean "nova's chat is bigger".
6. **Per platform when it differs.** A length pattern that holds on TikTok but not on Shorts says "on TikTok".
7. **One fixed footer:** "These are patterns in your own posts, not proof. A clip can do well for reasons Clip Radar
   can't see (the sound, the thumbnail, what else was trending), so treat them as hints. They get surer as more posts
   reach a week."
8. **No predictions about moments.** Moments never shows views, and nothing says a moment "will get 20k views". 6.73.0
   changed this for posts, at the owner's request (1 Jan 2027): a post already up gets a range for its 7-day views,
   from its own first-day numbers, with how good the last 30 such guesses were (`src/viewsestimate.py`).

Sentences come from fixed templates per kind (signal / title source / length / streamer / time), filled in with labels
from `learning.LABELS` and the title source names, so the wording is reviewed once and tested.

### 4.7 Turning it off and forgetting

| You want to | Do |
|---|---|
| Stop all checking | Settings › Views › uncheck "Check how my posts do". Kept numbers stay; Results says it's off. |
| Keep the numbers but not let them change ranking | Settings › Views › Use views when ranking clips › Off. |
| Stop one post | Results › the post › Stop tracking. |
| Forget an account | Settings › Views › Forget on its row: its posts are deleted from `performance.json` and the views model is refitted without them. |
| Forget everything | Settings › Views › Forget everything. |
| Forget all learning | Settings › Clip ranking › Forget everything still only forgets keeps and skips; it says so in its confirm text ("Views from your posts are kept: forget those in Settings › Views."). |

---

## 5. Knowing where each clip went

The numbers are only as good as the link. Four ways, tried in this order; each records `how` so the UI can say where
the link came from.

### 5.1 TikTok, after Clip Radar presses Post

`studio_auto._upload_once` already waits for `SELECTORS["posted"]`, which is true when TikTok lands on
`/tiktokstudio/content`, the list of your posts. That list shows the new post first, with a link to it.

- Add `SELECTORS["post_link"]`: the first content row's `a[href*="/video/"]`, and `SELECTORS["post_row_caption"]` to
  read that row's caption. Like every selector, they go in `SELECTORS` and in the fingerprint
  (`studio_auto._site_selectors`), and `scripts/studio_check.py` checks them on the test PC.
- After `posted`, wait up to 20 s for a row whose caption starts like ours (TikTok may still be processing and show the
  previous post first). Take its link only if the caption matches (normalised, first 40 characters). `upload()`
  returns `{"posted", "pressed", "url"}`.
- If the page shows the toast but not the list (the other branch of `SELECTORS["posted"]`), or nothing matches, fall
  back to §5.3.
- Never navigate away or click anything to find it: the window may still be uploading the next clip
  (`_one_at_a_time`).

### 5.2 YouTube, from the upload dialog

YouTube Studio shows the new video's link in the details step's side panel as soon as the file is in, before Publish
(the "Video link" under the preview).

- Add `YT["link"]`: `ytcp-video-info a[href*="youtu"]` (with a fallback on the side panel's link text). Read it in
  `upload_youtube` once `YT["title"]` is there, and return it as `"url"`. Add it to the YouTube fingerprint.
- This works for every upload Clip Radar does, Publish pressed or not. If Publish is left to you, the post is tracked
  as **"Waiting for it to go public"**: a private or unlisted video reads as `private` (§6.4) and is retried daily for
  7 days before "Link needed / not public" is shown.
- For the pass-through (Open YouTube Studio), Clip Radar never sees the dialog: §5.3.

### 5.3 Matching on the account's public profile

For clips you finished by hand (TikTok pass-through, or Post pressed by you in Clip Radar's window, or YouTube's
pass-through), and as the fallback above.

- **Which account.** The accounts Clip Radar knows from earlier links (§6.1). With none yet, matching can't run, and
  the clip asks for a pasted link (that first paste teaches the account). Optional: read the signed-in handle from
  Clip Radar's own TikTok window (`a[href^="/@"]` in Studio's header) when it's open anyway; never open it just for
  this.
- **TikTok:** the profile listing (§3), newest first, one request. Candidates: posts created between 10 minutes before
  the handoff and 48 hours after it, not already linked to another clip.
- **YouTube:** the channel's Shorts tab, flat (§3): newest first, title only. Candidates: Shorts not already linked,
  newer than the newest linked one, at most 15.
- **Score each candidate:** caption/title similarity (the share of our caption's words found in theirs, after the same
  normalising as `studio_auto._caption_words`) and, for TikTok, length within 1.5 s and time order.
- **Attach automatically only when exactly one candidate is strong** (similarity ≥ 0.8 and, on TikTok, length
  matches). Otherwise store up to three candidates for "Which post is it?" (§4.4).
- **When:** 30 minutes after the handoff, then 3 h, 12 h, 24 h, 48 h. After that the clip stays "Link needed" until you
  paste or dismiss it. Each try is one request, under the same rate limits (§6.3).

### 5.4 Pasted links (the fallback, and older posts)

- New route `POST /api/performance/link {item, platform, url}` (§9). Accepts `tiktok.com/@x/video/ID`,
  `vm.tiktok.com/…` and `tiktok.com/t/…` short links (resolved by one request to follow the redirect),
  `youtube.com/shorts/ID`, `youtu.be/ID`, `youtube.com/watch?v=ID`. Rejects anything else with a sentence.
- `/api/queue/post_url` (campaigns) keeps working and also calls the same code when its URL is a TikTok or YouTube
  link, so the campaign field and Links to the posts never disagree.
- **Older posts:** on first start of phase 1, every queue item with a `post_url` (from campaigns) is added as a
  tracked post. Its post time comes from the site (`timestamp`). A post older than 10 days gets one reading, kept for
  display, and is used for "your usual" only if it's within the last 60 posts by date; it has no 1 h–3 d curve.

### 5.5 What counts as "posted"

| Event | Tracked as |
|---|---|
| TikTok auto, `posted` | posted; link from §5.1 |
| TikTok auto, `pressed` (no confirmation seen) | maybe posted; §5.3 at 30 min |
| TikTok auto, `ready` (Post left to you) / pass-through | maybe posted; §5.3; "I didn't post it" offered |
| YouTube auto, `published` | posted; link from §5.2 |
| YouTube auto, `ready` | uploaded, waiting to go public; link from §5.2 |
| YouTube pass-through | maybe posted; §5.3 |
| Scheduled posting (other plan) | posted at the scheduled time; it calls `performance.track()` (§8.4) |

---

## 6. Collecting the numbers

### 6.1 `performance.json`

In the data folder, written with `persist.write_json` (atomic), like `learning.json`. A new module,
`src/performance.py`, owns it.

```json
{
  "version": 1,
  "enabled": true,
  "use": "little",
  "accounts": {
    "tiktok:MS4wLjABAAAA…": {"platform": "tiktok", "name": "@novaclips.daily", "handles": ["novaclips.daily"],
                             "first": 1727654400, "updated": 1733200000}
  },
  "posts": {
    "tiktok:7714000000000000000": {
      "platform": "tiktok", "video_id": "7714000000000000000",
      "url": "https://www.tiktok.com/@novaclips.daily/video/7714000000000000000",
      "account": "tiktok:MS4wLjABAAAA…", "how": "studio",
      "posted_at": 1732646400, "posted_at_from": "site",
      "item": "a1b2c3d4",
      "clip": {"streamer": "nova_plays", "source": "https://www.twitch.tv/videos/…", "key": "<learning key>",
               "title": "He really thought that would work", "title_from": "said", "title_words": 6,
               "length": 27.0, "score": 84, "feat": {"chat": 2.1, "audio": 0.8, "laugh": 0.7, "…": 0},
               "thumb": "thumbs/7714000000000000000.jpg"},
      "snaps": [
        {"t": 1732650100, "age_h": 1.03, "views": 9100, "likes": 610, "comments": 22, "shares": 40, "saves": 12,
         "via": "page"}
      ],
      "state": "collecting",
      "next": 1732732800,
      "tries": 0,
      "fails": [{"t": 1732700000, "kind": "limited"}],
      "missed": []
    }
  },
  "pending": {
    "a1b2c3d4:tiktok": {"since": 1732646400, "tries": 2, "next": 1732690000, "why": "by_hand",
                        "candidates": [{"video_id": "…", "caption": "…", "at": 1732647060, "length": 33, "sim": 0.92}]}
  }
}
```

- **Keys** are `platform:video_id`. A video ID never changes; URLs and handles can.
- **`clip`** is a copy of what learning and insights need, taken when the post is tracked, so the numbers stay useful
  after the clip leaves Exports, the project is deleted or the VOD cleaned up. `feat` is the clip's `d["feat"]`;
  `key` is the same key `server.record_feedback` uses, so a post can be tied to its keep/skip sample. The thumbnail is
  copied (small JPEG, under `performance/thumbs/` in the data folder) because the queue's thumbnail can be cleaned up.
- **`title_from`** is set when the clip is queued: `said` (the title is `quote`), `viewer` (`viewer_title`), `chat`
  (`chat_title`), `mood` (any other generated title), `yours` (edited). `titles.generate` already returns the
  first three; `render_queue.queue_add` compares the queued title with them. **`length`** is seconds.
- **`state`**: `waiting` (posted, no reading yet) · `collecting` · `done` (7-day reading in) · `public_wait`
  (YouTube not public yet) · `unreadable` (gave up on a milestone, still trying the next) · `gone` · `private` ·
  `stopped` (Stop tracking).
- **Size:** about 1.5 KB a post; 1,000 posts is 1.5 MB. Posts older than 400 days drop their snaps except the 7-day
  one.

**New queue item fields** (in `queue.json`, and in `QueueItem`'s zod schema):

```
it["posts"] = {
  "tiktok":  {"key": "tiktok:7714…", "url": "…", "how": "studio|youtube_dialog|matched|pasted|campaign",
              "state": "found|maybe|needed|dismissed", "at": 1732646400},
  "youtube": {…}
}
it["streamer"] = "nova_plays"          # needed for the copy in performance.json; today it isn't on the item
it["feat"] = {…}                       # the clip's features at queue time
it["title_from"] = "said"
it["score"] = 84
```

`post_url` stays for campaigns.

### 6.2 When it checks

A collector thread in `performance.py`, started by an `APP_STARTED` step in `autopilot_steps.py` (the way
`cleanup_start` is), wakes every 60 s and does at most one request per site per wake.

**Milestones** after `posted_at`, each with a window: a reading taken inside the window counts for that milestone
(with its real `age_h`); outside it, the milestone is `missed`.

| Milestone | Taken from | Counts until |
|---|---|---|
| 1 hour | 1 h | 6 h |
| 1 day | 24 h | 36 h |
| 3 days | 72 h | 108 h |
| 7 days | 168 h | 240 h (10 days) |

- **Only while the app runs.** On start, everything due is caught up, oldest milestone first, under the rate limits;
  a missed early milestone isn't faked from a later reading.
- The **7-day reading is what scoring uses.** Taken at 6.5 to 10 days, it's used as-is (most of a short's views come
  in its first days; the real age is stored and shown as "at 8 days"). A post whose 7-day window passes while the app
  is closed is kept for display and left out of scoring.
- After 7 days a post is `done`. No more requests for it. (A 30-day reading is a possible later addition; not needed to
  learn.)

### 6.3 Rate limits and retries

- **One request at a time per site**, at least 20 s apart plus 0–10 s of jitter, at most 60 an hour per site. Real
  load is far lower: 4 posts a day on each platform is 16 readings a day per site.
- **TikTok in batches.** When 3 or more posts of one account are due **now** (catching up at start is the usual
  case), one profile listing reads them all (the 15 newest posts). A post the listing doesn't contain is read from its
  own page next time. (Built in 5.9.0 this way: reading a post an hour early would take it outside its milestone's
  window, so "due within the next hour" was dropped. A second page isn't fetched.)
- **YouTube one by one** (the Shorts tab's numbers are rounded to two figures: useful for finding, not for counting).
- **yt-dlp:** the standalone exe first (`acquire.which("yt-dlp")`, kept updated by the app, has `curl_cffi`), with
  `--dump-single-json --skip-download --ignore-no-formats-error --no-playlist --no-warnings` (and `--flat-playlist
  --playlist-end 15` for a profile), and a 60 s timeout. The module (`yt_dlp.YoutubeDL` with the same options) only if
  there is no exe. **No cookies** and no browser sign-in, ever.
- **Retries** inside a milestone's window: after a `limited` or network failure, 15 min, then 1 h, then 4 h. Three
  `limited` in a row on a site pause that site for 24 h, and the status bar says "TikTok is limiting view checks;
  trying again tomorrow at 15:00". `limited` never marks a post gone.
- Every attempt writes `outcome.log("views", result, site=…, kind=…)`, so `reliability_report.py` shows the success
  rate per site (add `views` to `outcome.FEATURES`).

### 6.4 What a failure means

| What yt-dlp says | Kind | What happens |
|---|---|---|
| TikTok status 10216 / 10222, "Private video" (YouTube) | `private` | Confirm once 6 h later; then `private` (YouTube not yet public: `public_wait`, §5.2) |
| TikTok "Video not available, status code N", YouTube "Video unavailable" / "removed" | `gone?` | Confirm twice, 6 h apart (TikTok gives this on a bad day too); then `gone` |
| HTTP 429, "Sign in to confirm you're not a bot", TikTok 10204, `/login` redirect, "Unable to extract universal data", challenge failures | `limited` | Back off (§6.3). **If `view_count` came back anyway (YouTube often does, §3), the reading counts.** |
| Network down, timeout | `network` | Try at the next wake; doesn't count as a try |
| Anything else | `unknown` | Retried like `limited`; logged to the error log with the yt-dlp version |

A post comes back from `gone` / `private` if Check now reads it again.

### 6.5 Renamed and new accounts

- Accounts are keyed by the site's stable id: TikTok's `channel_id` (`secUid`), YouTube's `channel_id`, falling back
  to `uploader_id` (YouTube omitted `channel_id` under the bot check in §3; the next good reading fills it in and the
  two records merge).
- A new handle on an existing account updates `name` and is appended to `handles`. Links stored with the old handle
  keep working (§3). Profile matching uses the newest handle; if the profile URL fails as not found, it tries the
  account's latest post's page to learn the current handle.
- A post on an account not seen before creates it. Two different accounts on one platform are kept apart everywhere
  (each has its own usual).

---

## 7. Scoring fairly

### 7.1 One number per post: "better than N%"

Accounts grow, and views are heavy-tailed (one post with 2M views and ten with 3k is normal). So a post is compared
only with **the same account's own posts on the same platform**, by rank, not by raw views:

- `v7(p)` = views at the 7-day reading.
- `B(p)` = that account+platform's posts **posted before p** with a `v7`, the newest 60 (not gone, not stopped).
- `pct(p)` = `100 × (#{q in B(p): v7(q) < v7(p)} + ½ #{q: v7(q) = v7(p)}) / |B(p)|`.
- Needs `|B(p)| ≥ 5`. The first 5 posts of an account set its usual and aren't scored themselves.
- **"Your usual"** shown in the UI is the median `v7` of the newest 60.

Using only *earlier* posts means a post's score never changes later, and growth is handled: a post is judged against
what was normal when it went up. Ranks make one viral post count as "better than 100%", not 600 times the rest.

### 7.2 The label the model learns

- `y = 1` if `pct > 50` ("beat your usual"), else `0`.
- Weight `w = 0.5 + |pct − 50| / 100` (0.5 for an ordinary post, 1.0 for one at the top or bottom): an ordinary post
  says little either way.
- A clip posted to both platforms gives two samples, each scored against its own platform.

### 7.3 Certainty for the insights

For a split of posts into two groups (for example chat in the streamer's top third vs the rest):

- Each group needs **at least 8 posts**; the difference in median `pct` must be **at least 10 points**.
- A permutation test on the difference of medians (2,000 shuffles, numpy, on the PC).
- About 15 splits are tried each time (§8.3), so p-values are Holm-corrected across them.
- **Clear pattern**: corrected p < 0.05 and both groups ≥ 15 posts. **Early sign**: uncorrected p < 0.1. Below that:
  not shown.
- *As built (6.12.0):* the early sign uses the corrected p < 0.1 too; uncorrected, it failed §10.4's false-alarm bar.
  The permutation test runs 200 shuffles first and stops there when p is plainly above 0.3.

---

## 8. Using the scores

### 8.1 Ranking: a second model, blended and capped

In `learning.py`, kept apart from the keep/skip samples so each can be forgotten on its own:

- `performance.samples()` returns `[{"k": key, "f": feat, "y": y, "w": w, "t": posted_at}]` from posts with a `pct`.
- **One views model for all your accounts together** (profile `_views`): the question it learns is "which moments
  beat the account's usual", and the label is already relative to each account. Per-streamer views models would need
  20 posts per streamer; that can come later.
- Fit with the existing `_fit`, with stronger smoothing (`lam = 3.0` instead of 1.0) because the label is noisier
  than a keep/skip. `length` is in `FEATURES` already, so the model can learn "shorter did better".
- **Trust:** `vtrust = 0` below `VIEWS_MIN = 20` posts with a score, then `min(1, n / VIEWS_FULL)` with
  `VIEWS_FULL = 100` (so 0.2 at 20, full at 100).
- **The self-check (a gate).** On each refit: the posts sorted by `posted_at`; fit on the older 75%, predict the newest
  25% (at least 8). Concordance = the share of pairs of those newest posts where the one the model scores higher had
  the higher `pct`. The views model is used only if concordance ≥ **0.55**. Otherwise `vtrust = 0` and explain() says
  it didn't pass. This stops a model that learned noise from moving anything.
- **Blending** in `adjuster(streamer)`:

  ```
  keep_shift  = (today's formula, unchanged)
  views_shift = vtrust * VMAX * tanh(2.2 * (p_views - 0.5))       # VMAX: Off 0, A little 1.5, More 2.5
  shift       = clamp(keep_shift + views_shift, -MAX_SHIFT, MAX_SHIFT)   # MAX_SHIFT = 2.5, as now
  ```

  Centred on 0.5 because "beat your usual" is true for half the posts by construction. The total cap stays 2.5, so a
  moment can never move further than today's learning alone can move it.
- `adjuster` returns `None` only when both models are off or empty. `tuned` on each clip (`pick_clips`) keeps its
  meaning: the total shift.
- **"I didn't post it"** calls `learning.record(…, "keep")` for that clip's key, replacing the `post` sample.

**`explain()`** gains a `views` block, and `describe()` a `views` summary for Moments' "tuned" note:

```python
"views": {"status": "off|not_enough|failed_check|on", "posts": 52, "needed": 0, "trust": 0.52,
          "check": {"pairs": 78, "concordance": 0.63, "newest": 13},
          "learned": [{"key": "chat", "label": "Chat reaction", "direction": "up", "strength": "clearly"}],
          "text": "…"}
```

`method` adds: "Views: a second model of the same kind, fitted on how your posts did against your own usual. It only
counts once it beats a coin toss on your newest posts, and together with the first it can't move a clip more than 2.5
points."

**`ranking-eval.md`'s rule:** `eval_ranking.py` scores with `adjust=None`, so this doesn't change its numbers. The
phase 4 PR still runs `score --baseline main` and shows it unchanged, and says (as that rule asks) that this change is
made for TikTok reasons and is measured by §10 instead.

### 8.2 Titles

- `title_from` and simple style facts (`title_words`, a question mark, all capitals, has the streamer's name, an
  emoji) are stored per post.
- Phase 5 shows them as insights only (§8.3): "Titles that quote the streamer did a little better than mood lines."
- Clip Radar does **not** change which title it picks on its own. If a title source is a clear pattern for 60+ posts,
  Settings › Titles and captions could offer it as a choice ("Prefer: lines said on stream"); that's a later,
  separate decision (open question 5).

### 8.3 What's working (insights)

`performance.insights(account=None, platform=None, days=90) -> list[dict]`, at most 3, each:

```python
{"kind": "signal|title|length|streamer|grade", "text": "Clips where chat reacted hard did better.",
 "detail": "Usually better than 64% of your posts, against 41% for the rest · 38 and 33 posts",
 "sure": "early|clear", "a": {"pct": 64, "n": 38}, "b": {"pct": 41, "n": 33}, "platform": "", "mostly": ""}
```

Splits tried: each moment feature's top third vs the rest (chat, laugh, scream, cheer, clipreq, emotes, audio);
length under 30 s vs 30 s and longer (and under 20 s vs 20–30 s on TikTok); title source (each vs the rest, groups
≥ 8); Clip Radar score 80 and up vs under; each streamer vs the rest (when there are several). Ranked by certainty,
then size of the difference. Wording per §4.6.

### 8.4 Best posting times, and the interface with scheduled posting

`docs/plans/scheduled-posting.md` is being written at the same time in another session. The contract between the two,
which both plans should state the same way:

**Performance gives** (`src/performance.py`):

```python
def best_times(platform: str, account: str | None = None) -> dict:
    """When this account's posts did best, in the PC's local time.
    {"basis": "yours" | "not_enough",
     "n": 17,                                  # posts with a score on this platform (and account)
     "windows": [{"start": 18, "end": 21,      # hours, local, end exclusive; can wrap midnight (22 -> 2)
                  "pct": 63, "n": 17, "sure": "early" | "clear"}],     # best first, at most 3
     "hours": [{"hour": 0, "pct": 41 | None, "n": 2}, …],              # 24 entries, for a chart
     "tz": "Europe/Paris"}
    """
```

- `GET /api/performance/best_times?platform=tiktok&account=…` returns the same.
- `basis` is `not_enough` below 20 scored posts on that platform, or when no window passes the "early sign" bar; then
  `windows` is empty and the scheduler uses its own defaults and must not say "your best time".
- Windows are 3 hours, scored like any insight (§7.3), against all other hours.
- Weekdays are left out for now (7 × 8 windows needs hundreds of posts). Added later as an optional `days` field,
  which the scheduler must ignore if absent.

**Scheduled posting gives**, whatever path posts a clip (its own, or today's buttons):

- It sets `it["posts"][platform]` with `how = "scheduled"` and calls
  `performance.track(item, platform, url: str = "", posted_at: float)` when the post goes out. If it knows the link it
  passes it; if not, §5.3 finds it.
- It records when a post went up as the site's real time where it can. `performance` prefers the site's `timestamp`
  over the one it was given.
- **It doesn't only post in the best window.** If every post goes up at 7 pm, no other hour ever gets data, and "7 pm
  did best" becomes self-fulfilling. The scheduler's suggestions should leave about one post in five at another
  reasonable time, or at least label the best window "based on the hours you've posted at". This is the scheduler's
  call; this plan asks for it.

### 8.5 Clip length

Length is a model feature already (8.1) and an insight (8.3). The plan doesn't change `smart_bounds` or the presets'
lengths from views: that would be tuning cuts on noisy data. Revisit with the §10 numbers after phase 5.

---

## 9. API routes and zod schemas

All under `routes.py`, GET in `do_GET`, POST in `do_POST`, in the style of `/api/learning`.

| Route | Body / query | Returns |
|---|---|---|
| `GET /api/performance` | `account`, `platform` (`tiktok` / `youtube` / empty), `days` (30 / 90 / 0) | `Performance` |
| `GET /api/performance/post` | `key` | `PerfPost` with all snaps |
| `POST /api/performance/link` | `{item, platform, url}` or `{item, platform, video_id}` (a candidate) | `{ok, post: PerfPost}` or an error sentence |
| `POST /api/performance/dismiss` | `{item, platform}` ("I didn't post it") | `{ok}` |
| `POST /api/performance/check` | `{key?}` (one post, or everything due) | `{queued: n}` |
| `POST /api/performance/stop` | `{key}` | `{ok}` |
| `POST /api/performance/settings` | `{enabled?, use?: "off" \| "little" \| "more"}` | `PerfSettings` |
| `POST /api/performance/forget` | `{account}` (empty = everything) | `PerfSettings` |
| `GET /api/performance/best_times` | `platform`, `account` | `BestTimes` (§8.4) |
| `GET /api/queue` (existing) | | each item gains `posts` and a short `views` summary |

zod, in `web/src/api/schemas.ts` (loose objects, as the others):

```ts
export const PerfSnap = z.looseObject({ t: z.number(), age_h: z.number(), views: z.number().nullable(),
  likes: z.number().nullable(), comments: z.number().nullable() })
export const PerfPost = z.looseObject({
  key: z.string(), platform: z.enum(['tiktok', 'youtube']), url: z.string(), account: z.string(),
  account_name: z.string(), posted_at: z.number(), title: z.string(), streamer: z.string(), length: z.number(),
  title_from: z.enum(['said', 'viewer', 'chat', 'mood', 'yours', '']).default(''), score: z.number().nullish(),
  thumb: z.string().default(''), state: z.enum(['waiting', 'collecting', 'done', 'public_wait', 'unreadable',
    'gone', 'private', 'stopped']),
  views: z.number().nullable(), basis: z.string(),        // "7-day", "so far · 2 days", "first check at 13:02"
  pct: z.number().nullable(), next: z.number().nullable(), fail: z.string().default(''),
  signals: z.array(z.string()).default([]), snaps: z.array(PerfSnap).default([]) })
export const PerfNeeded = z.looseObject({ item: z.string(), platform: z.enum(['tiktok', 'youtube']), title: z.string(),
  why: z.enum(['by_hand', 'no_link_read', 'not_public', 'no_account']), at: z.number(),
  candidates: z.array(z.looseObject({ video_id: z.string(), caption: z.string(), at: z.number(),
    length: z.number().nullish(), sure: z.boolean() })).default([]) })
export const Insight = z.looseObject({ kind: z.string(), text: z.string(), detail: z.string(),
  sure: z.enum(['early', 'clear']), platform: z.string().default(''), mostly: z.string().default('') })
export const BestTimes = z.looseObject({ basis: z.enum(['yours', 'not_enough']), n: z.number(), tz: z.string(),
  windows: z.array(z.looseObject({ start: z.number(), end: z.number(), pct: z.number(), n: z.number(),
    sure: z.enum(['early', 'clear']) })), hours: z.array(z.looseObject({ hour: z.number(), pct: z.number().nullable(),
    n: z.number() })) })
export const PerfSettings = z.looseObject({ enabled: z.boolean(), use: z.enum(['off', 'little', 'more']),
  accounts: z.array(z.looseObject({ key: z.string(), platform: z.string(), name: z.string(), posts: z.number(),
    first: z.number() })) })
export const Performance = PerfSettings.extend({
  posts: z.array(PerfPost), needed: z.array(PerfNeeded), insights: z.array(Insight),
  usual: z.record(z.string(), z.looseObject({ views: z.number().nullable(), n: z.number() })),   // per account:platform
  progress: z.looseObject({ scored: z.number(), collecting: z.number(), min: z.number(), full: z.number(),
    eta: z.number().nullable() }),
  ranking: z.looseObject({ status: z.string(), trust: z.number() }),
  checked: z.number().nullable(), paused: z.record(z.string(), z.number()).default({}) })
```

`QueueItem` gains `posts` (per platform `{key, url, how, state}`) and `views` (`{platform, views, basis, pct}[]`).
`Explain` gains the optional `views` block (§8.1). `tests/test_api_contract.py` covers every new route against these.

---

## 10. Evaluation: checking it helps without fooling ourselves

### 10.1 The honest limit

The app only sees how **posted** clips did. It can't know how the moments you skipped would have done. So no check
here can prove that ranking with views finds better moments overall; it can only show that, **among clips you posted**,
the model puts the ones that did better above the ones that didn't. Every report says so, as `ranking-eval.md` does
for its Twitch bias.

### 10.2 The offline check (developer tool, phase 3)

`scripts/eval_views.py PERF_JSON [--learning LEARNING_JSON] --out views_eval`: run on the test PC with their
data (it stays there, like the ranking corpus's media). Writes `report.md` and `report.json`.

- **Rolling origin, no peeking.** Posts in `posted_at` order. To predict post *k*, train only on posts whose 7-day
  reading existed at *k*'s post time (posted at least 7 days before it). Start at the 21st scored post.
- **Metrics:** pairwise concordance with `pct` (the headline), Spearman correlation, and "top-half hit rate" (of the
  posts the model put in its top half, the share that beat the usual).
- **Against these baselines**, on the same posts:
  1. a coin toss (0.5),
  2. Clip Radar's own score for the clip (`clip.score`): "the ranking we already have",
  3. the keep/skip model's probability for the clip,
  4. clip length alone (shorter = better), as a dumb but real competitor.
- **Bootstrap** (2,000 resamples of posts) for a 90% interval on each difference.
- **The bar for turning it on by default ("A little"):** concordance beats baseline 2 by at least **0.05** and its
  interval doesn't include 0, on at least 60 scored posts. If it doesn't, "Use views when ranking clips" ships with Off
  as the default and the Results screen still ships (insights and times don't depend on it).
- **Ablation:** each feature dropped in turn, to see if one (for example `pos`) carries it for a silly reason.
- **Sanity checks the tool runs:** no post's features depend on its own views (they're from before posting); no post
  is both train and test; shuffled labels give about 0.5.

### 10.3 In the app

The same concordance on the newest 25% is the gate in §8.1, shown in What it learned. It's a guard, not a proof: on
13 posts a 0.63 can be luck, which is why the cap and the slow trust ramp exist.

### 10.4 Insights

`tests/test_performance.py` includes a check that the insight test doesn't cry wolf: 500 synthetic accounts with
labels unrelated to features must show a "clear pattern" in under 5% of them, and an "early sign" in under 25%.

---

## 11. Phases

One pull request each. Collecting ships first, because the data takes weeks to build up.

### Phase 1: know where clips went, and collect (release, 5.9.0, built)

- `src/performance.py`: the store, `track()`, the collector thread (`APP_STARTED` step), milestones, rate limits,
  retries, failure kinds, accounts, renames; `outcome` lines (`views`).
- Link capture: §5.1 (TikTok `post_link`) and §5.2 (YouTube `link`), with the selectors in `SELECTORS` / `YT`, added
  to the fingerprints; §5.4 pasted links and `/api/queue/post_url` writing the same place; importing older campaign
  links.
- Queue items gain `posts`, `streamer`, `feat`, `title_from`, `score`.
- UI: **Exports** Views column, How it's doing, Links to the posts (with paste); **Settings › Views** (on/off,
  accounts, Forget) without the ranking control yet; hover texts per §4.2 and §4.5.
- Phase 1 starts with a short spike on the test PC: run the bundled `yt-dlp.exe` on 5 of their own TikTok posts and
  5 Shorts (one post page each, one profile listing) and record what came back in the PR, since the cloud check (§3)
  ran from a datacenter IP.
- Tests: `tests/test_performance.py` (store round-trip and migration; milestone windows and catch-up after the app was
  closed, with a fake clock; rate limiter; batching; each failure kind from canned yt-dlp outputs taken from §3,
  including the YouTube "bot check but counts present" case; gone needs two confirmations; rename merges; forget),
  `tests/test_perf_links.py` (TikTok content page and YouTube dialog link read from `tests/fake_studio.py` pages;
  pasted URL forms and refusals), additions to `test_studio_fingerprints.py` and `test_api_contract.py`,
  `test_web_exports.py`; vitest for the Views cell text (`postStatus`-style helper), How it's doing, the links box,
  the new schemas.

#### Phase 1 as built (5.9.0)

What building it changed or settled, for phase 2 to start from:

- **Selectors.** `studio_auto.POST_LINK` and `youtube_auto.YT_LINK` are kept apart from `SELECTORS` / `YT`, like
  `YT_DIALOG`: `tests/test_studio_fingerprints.py` requires every `SELECTORS` key in the saved fingerprints of the real
  pages, which were taken before these existed. They are recorded in new fingerprints (`_site_selectors`), so the next
  `scripts/studio_check.py` run on the test PC shows whether TikTok's and YouTube's pages have them.
  `studio_auto.post_link()` reads the newest six post links on `/tiktokstudio/content` with the text around each and
  takes the one whose text has at least 75% of the caption's first 8 words; nothing matching in 20 s means "link
  needed". The stand-in pages (`tests/fake_studio.py`, `test_youtube_auto.py`) now show a posts list and a video link.
- **Where the title came from** needed one more field on the clip: `server._title_clip` stores
  `d["title_src"] = {"said", "viewer", "chat"}` (the quote, viewers' title and chat's title, masked like the titles),
  and `performance.title_from()` compares the queued title with them (`mood` for another title Clip Radar wrote,
  `yours` otherwise).
- **Queue item fields**: `posts` (per platform `{key, url, how, state: found | needed | dismissed, why, at}`),
  `streamer`, `feat`, `score` (the clip's grade, `d["quality"]`), `title_from`, `learn_key` (the key
  `server.record_feedback` uses). `feat` and `learn_key` are left out of `/api/queue`. Each item's `views` there is
  `performance.views_for()`.
- **Thumbnails** aren't copied yet: a post keeps the queue's thumbnail path. Phase 2 copies them when Results needs
  them (§6.1).
- **Routes in 5.9.0**: `GET /api/performance` (Settings › Views: on/off, accounts, post count, paused sites),
  `POST /api/performance/link`, `/dismiss`, `/settings {enabled}`, `/forget {account}`, `/check {key?}`. The full
  Results payload (§9) is phase 2's; `stop` and `best_times` come with the screens that use them.
- **Links to the posts** shows for every rendered clip, not only posted ones, so a clip posted from a phone can still
  get its link pasted. A clip handed to TikTok Studio or YouTube Studio by hand says **Link needed** at once, because
  profile matching (§5.3) is phase 2.
- **Check now** is in Settings › Views for now; it moves to Results in phase 2.
- **Open post** needed `/api/open_url` to allow `youtube.com` and `youtu.be` (it allowed TikTok and GitHub only).
- **"I didn't post it"** re-records the clip's learning decision as `keep` through `server.record_feedback`. Its hover
  bubble sits at the left of the narrow clip panel, where a centred bubble ran off the edge, so `<Tip>` got a `start`
  option (the bubble starts at the control's left edge).

The real app in 5.9.0, with made-up posts:

![Exports with views, 5.9.0](../images/plans/learning-from-views/built/exports-views-5.9.0.png)
![How it's doing, 5.9.0](../images/plans/learning-from-views/built/exports-how-doing-5.9.0.png)
![Link needed, 5.9.0](../images/plans/learning-from-views/built/exports-link-needed-5.9.0.png)
![Settings › Views, 5.9.0](../images/plans/learning-from-views/built/settings-views-5.9.0.png)

### Phase 2: the Results screen and finding links (release, 5.10.0, built)

- The **Results** screen (§4.1, 4.3, 4.4): list, detail with the chart and its table, tiles, states (nothing posted,
  off, not enough, link needed, couldn't read, gone); rail entry and badge; `#results/<key>`.
- Scoring (§7.1): `pct`, "your usual", progress and the date estimate.
- Profile matching (§5.3) and "Which post is it?"; "I didn't post it".
- New CSS in `app.css` from `docs/images/plans/learning-from-views/mockups/mock.css` (tiles, insight rows, the small
  track, the hour bars, candidates), using only existing tokens.
- Tests: scoring (`pct` with ties, earlier posts only, warm-up of 5, gone/stopped left out), matching (one strong
  candidate attaches; two don't; already-linked posts skipped; time window), `tests/test_web_results.py` (Playwright,
  like `test_web_exports.py`), `tests/test_web_a11y.py` for the new screen, vitest for `ResultsView`, the empty, off
  and not-enough states, the chart's aria-label and table.

#### Phase 2 as built (5.10.0)

- **Tiles.** Posts tracked, your usual on TikTok and on YouTube Shorts (the account with the most posts there, or the
  one picked), and **Links needed** when any, else "With a week of views". The **Ranking uses views** tile waits for
  phase 4, and **What's working** / **When your posts did best** for phase 5; until then the not-enough panel says
  those come "in later versions".
- **Scoring** is `performance.scores()`: `pct` from the account's earlier posts on that platform (newest 60, at least
  5), ties counting half; your usual is the median of the newest 60. Gone, private and stopped posts count for neither.
  Computed on each request, not stored.
- **Finding links** (`performance.find_links`) runs in the collector only when that site has no reading due, so
  readings always go first. It reads the account's profile (TikTok) or Shorts tab (YouTube) once for all the clips
  waiting on that platform. The account is the one with the most tracked posts; with none known yet, nothing is sent and
  the clip waits for a pasted link. **Pinned posts** come first on TikTok's lists (seen on the test PC, #155): posts
  are judged by their own time, never their place in a list, and `studio_auto.post_link` now reads 9 posts, not 6.
  A clip whose TikTok post was confirmed but whose link wasn't read is marked `no_link_read` ("TikTok said it was
  posted, but…") and looked for the same way.
- **Thumbnails** are copied to `performance/thumbs/` in the data folder when a post is first tracked and served at
  `/files/_views/<name>`; Forget deletes them.
- **Routes** added: `GET /api/performance/results` (the whole screen; `items` are the posts), `POST
  /api/performance/stop`, `/relink` (Change link: a new post under the same clip, its readings starting over), and
  `/link` with `video_id` (This one). `GET /api/performance/post` and `best_times` weren't needed yet.
- **Rail:** Home · Moments · Exports · Results · Export VOD · Segments · Settings. Scheduled posting will put Schedule
  between Exports and Results. `#results/<key>` opens a post (keys are `platform:id`, so the route allows `:` there).

The real app in 5.10.0, with made-up posts:

![Results, 5.10.0](../images/plans/learning-from-views/built/results-5.10.0.png)
![Results with a link needed, 5.10.0](../images/plans/learning-from-views/built/results-link-needed-5.10.0.png)
![Results, not enough posts yet, 5.10.0](../images/plans/learning-from-views/built/results-not-enough-5.10.0.png)

### Phase 3: the offline check (developer tool; not a release)

- `scripts/eval_views.py` and its metric module, §10.2, unit-tested on synthetic posts (`tests/test_eval_views.py`,
  added to CI like `test_rankmetrics.py`). No app change, so no version bump; it follows how `eval_ranking.py` landed.
- Then, once the owner has about 60 scored posts (roughly 2–3 months at 4–5 posts a week across both platforms),
  run it on their data and write `docs/audits/views-baseline-<date>.md`. That report decides phase 4's default.

### Phase 4: ranking uses views (release)

- The views model, the self-check gate, blending and the cap (§8.1); "Use views when ranking clips" in Settings ›
  Views with its hints; What views taught it in Clip ranking; the Ranking uses views tile.
- The default (A little or Off) is set from phase 3's report.
- Tests: `_fit` on views samples; the gate (a noise dataset stays off; a planted signal turns on); `vtrust` at 19, 20,
  60, 100 posts; the combined shift never exceeds 2.5; `use = off` gives today's shifts exactly; forget refits;
  `explain()` texts per status; `test_ranking_explain.py`; vitest for the LearningPanel's new block and the `Seg`
  hints (and the clipping check from §4.5). The PR includes `eval_ranking.py score --baseline main` showing no change.

### Phase 5: what's working, best times, and the scheduled-posting interface (release)

- `insights()` with the splits, the certainty test and the wording templates (§4.6, §7.3, §8.3); `best_times()` and
  its route (§8.4); the two panels on Results.
- Tests: the wording rules (no banned words in any template; both counts always present; the "mostly" note at 70%);
  the false-alarm rate on synthetic data (§10.4); Holm correction; `best_times` windows wrapping midnight and
  `not_enough`; vitest for the panels.
- Coordinate with whoever builds scheduled posting: whichever lands second adds the integration test that a scheduled
  post calls `track()` and that suggestions read `best_times()`.

**As built (6.12.0):** phases 3 to 5 shipped together as Phase 6 of
[clip-intelligence-primary.md](clip-intelligence-primary.md), on the ledger's samples; that section says what
differs. `eval_views.py` takes a data folder (`python scripts/eval_views.py DATA --out DIR`), its metrics are in
`scripts/viewsmetrics.py`, and the baseline is `docs/audits/views-baseline-2026-12-17.md`: the views model didn't beat
a coin toss, so the default is **Off**. The hours chart draws ordinary hours in `--tx2` and the best stretch in `--tx0`
rather than `--bg4` and `--tx1` (§4.1): `--bg4` bars were too faint to read (1.3:1). Scheduled posting is handed the
best times (`schedule.suggested_times`), but nothing on the Schedule screen shows them yet. `eval_ranking.py` ranks
with `adjust=None`, and with views Off the adjuster gives exactly the keep/skip shifts of before (tested), so ranking
by default is unchanged.

### Phase 6 (optional, later): Studio analytics

Retention, average watch time and where viewers came from exist only in TikTok Studio and YouTube Studio analytics,
signed in. Clip Radar's own window is already signed in to both for uploading, so it could read them **locally** from
those pages. It's a bigger and more fragile step (more selectors on pages that change), so it's a separate plan, only
if phases 1–5 show views alone are too noisy to learn from.

Each release phase bumps `src/version.py`, the README badge and `CHANGELOG.md` (Keep a Changelog: Added / Changed),
per CLAUDE.md. This planning PR changes no app code and bumps nothing.

---

## 12. Risks

- **TikTok changes its pages.** The profile listing and the post page both break from time to time; yt-dlp usually
  fixes it within days, and the app already keeps `yt-dlp.exe` updated. Readings are retried, never invented; a gap in
  the 1 h or 1 d readings costs nothing, because scoring uses the 7-day one.
- **Being rate-limited or flagged.** The volume is tiny (§6.3), no sign-in is used, and requests stop for a day after
  repeated refusals. The owner's own TikTok account isn't involved in reading (no cookies), so a refusal can't affect
  it.
- **Studio selectors for the links (§5.1, §5.2).** New selectors can break like the others. Matching (§5.3) and
  pasting (§5.4) cover a broken one, and the fingerprint check catches it.
- **Too few posts to learn anything.** Likely for a while. The gate (§8.1), the slow trust ramp, the cap and the
  "not shown below early sign" rule are there so that a small, noisy dataset does nothing rather than something wrong.
- **Feedback loops.** If ranking pushes "chat reacted hard" clips, more posts will be like that, and the comparison
  gets thinner on the other side. The cap keeps other moments in the list; the insights report group sizes so a
  thinning group is visible. Posting times: §8.4's request to the scheduler.
- **Selection bias** (§10.1) is permanent and stated in every report.
- **A wrong match** would teach the model the wrong thing. Only one strong candidate attaches automatically; anything
  else asks.
- **Privacy.** All requests read public pages, without cookies; the account handle is only sent to the site it
  belongs to (that's what reading the profile is). Nothing goes to any other server. `performance.json` stays in the
  data folder, next to `learning.json`.

---

## 13. Open questions for the owner

1. **Name:** "Results" for the new screen? (Other options: "Views", "How clips did".) "Performance" is taken by
   Settings › Performance.
2. **On by default?** Plan: **Check how my posts do** on by default (it only reads public pages); **Use views when
   ranking clips** default set by phase 3's numbers. Or should checking also start off and be offered once?
3. **Rail badge** for links needed: yes (plan), or no badge on Results at all?
4. **Ask for your TikTok and YouTube names once** in Settings › Views, so matching works from the first hand-finished
   post, instead of learning them from the first link?
5. **Titles:** keep title findings as hints only (plan), or later offer "Prefer lines said on stream" in Settings ›
   Titles when the data clearly says so?
6. **Phase 6 (Studio analytics, signed in, read locally):** worth a plan later, or leave it out?
