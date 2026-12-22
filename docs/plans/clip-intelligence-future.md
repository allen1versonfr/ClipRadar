# Clip Intelligence, part 2: later

The larger ideas from the Clip Radar Intelligence proposal, kept so they aren't lost. **This is a roadmap, not active
work.** Nothing here is built as part of [clip-intelligence-primary.md](clip-intelligence-primary.md), and the primary
plan adds no table, field or hook only to prepare for it.

Each item says what it is, why it's worth having, what it needs from the primary plan, and what has to be true before
it's started. When one is picked up, it gets its own plan in this folder, in the usual format (what exists, design,
phases, tests, risks).

## Order of readiness

Most items depend on history piling up, so they're listed roughly in the order they become useful:

| Item | Needs | Can start after |
|---|---|---|
| F1. Deep scan cost check | Nothing | Mostly answered (see F1) |
| F2. Collaborators, detected | Primary Phase 1, F1 helps | Primary Phase 4 |
| F3. Context panel in Review | F2, primary Phase 5 | F2 |
| F4. Continuity: callbacks to earlier streams | Primary Phase 5, F1 | A few months of history |
| F5. Storylines | F4 | F4 |
| F6. The same event across streamers | Primary Phase 1 (`started_at`) | Primary Phase 5 |
| F7. Community knowledge | F2, F4 | F4 |
| F8. Untapped potential and the opportunities board | Primary Phase 4 | Primary Phase 4 has data for several streamers |
| F9. Channel and business numbers | Primary Phase 2 | Primary Phase 2 |
| F10. Compilations and "Make again" | Primary Phase 5, F5 or F6 helps | Primary Phase 5 |
| F11. Controlled A/B posts | Primary Phase 6 | Primary Phase 6 |
| F12. Watch time from Studio analytics | Primary Phase 6 | Views alone prove too noisy |
| F13. Knowledge graph and Obsidian export | Primary Phase 5 | Any time after |
| F14. Questions in plain English | Primary Phase 5 saved questions | After F13 or alone |
| F15. Smaller ideas | Varies | Varies |
| F16. Analytics exports and posting windows | Account-day import shipped in v6.6.4 | Continue per-post matching after Primary Phase 2 |
| F17. Results data coverage | Daily estimate counts shipped in v6.6.3 | Continue once Ledger can report post and measurement states |
| F18. Moments it missed | F1-F3 | Shipped in 6.15.0 |

---

## F1. Deep scan cost check

**What:** time Deep scan (whole-stream transcription) on the Windows test PC for 1, 3 and 6-hour streams, and write
`docs/audits/deep-scan-cost-<date>.md`.
**Why:** F4, F5 and F7 find passing mentions ("remember the haircut?") that get no chat reaction and so never become
clips. They only work on streams that were transcribed in full. The answer decides whether that's every stream, an
opt-in per target, or on demand.
**Default until measured:** whole-stream transcription stays opt-in, as Deep scan is today.
**Measured so far (10 Dec 2026, [post-coverage-2026-12-10.md](../audits/post-coverage-2026-12-10.md)):** the test
PC hears about 61 seconds of stream per second (small model, Vulkan), so a 6-hour stream takes about 6 minutes.
Left to check: larger models, and slower PCs (`listening.GUESS`).

## F2. Collaborators, detected

**What:** suggest who else is in a stream from @names in its title and channel names said out loud (matched against
known streamers), shown on the streamer page for you to confirm. The primary plan only has them typed in.
**Why:** collaborations are some of the best-performing clips, and F3, F6 and F7 build on knowing who was there.
**Rule:** suggestions only; a rejected name isn't suggested again for that streamer.

## F3. Context panel in Review

**What:** beside the clip in Review: the stream's title and game, who else is in it, earlier moments with the same
people or phrases, and the streamer's recurring jokes (F7).
**Why:** some moments make no sense without background. The panel gives it while you decide.

## F4. Continuity: callbacks to earlier streams

**What:** find words or phrases that are rare in general but recur for one streamer (a nickname, a running bit),
scored by how unusual they are across all their history (a TF-IDF style score), plus chat lines like "again" or
"remember when". Link today's moment to the earlier one: "This connects to a moment from 18 Nov."
**Why:** a callback is content a single-moment detector can't see, and it's a ready-made title hook ("part 2").
**Limit:** only finds what was transcribed (F1).

**Status:** shipped in 6.15.0 from the words of moments already in the ledger (`src/callbacks.py`): History › Running
jokes, a History row's "Connects to", and Review's "Callback". Not done: chat lines like "remember when", single words
(a nickname on its own), and passing mentions that never became a moment (F1).

## F5. Storylines

**What:** follow a recurring thread (a feud, a challenge, "Day 12 of the subathon"). Its page lists every moment in
order with its stream and timestamp, and doubles as a compilation script (F10).
**Why:** multi-stream stories can become a series.

## F6. The same event across streamers

**What:** convert each moment to real-world time (`started_at` + offset). Spikes from different streamers within about
30 s, in overlapping streams, make a candidate event. An event page shows each streamer's reaction with a link to the
right second. Viewers' Twitch clips, which carry their creation time, show other points of view without downloading
those streams.
**Why:** group streams (Friendsgiving and the like) produce the same moment from several angles.
**Rules:** two chats reacting at once isn't proof of the same event: show the evidence (time gap, words in common, who
was in both streams) and a confidence, and let you confirm. Clocks aren't perfectly in sync, so the window is a range,
not a second.

## F7. Community knowledge

**What:** per streamer, the emotes and words their chat uses most, inside jokes that keep recurring, groups of streamers
who keep appearing together (worked out from F2), recurring events, and important community people (typed in).
**Why:** a moment can be meaningless without its community context, and titles land better when they use the
community's words.

## F8. Untapped potential and the opportunities board

**What:** a ranked list of streamers with the reasons on each row, grouped rather than reduced to one score:
- high audience, little clipping competition;
- high audience, crowded;
- smaller audience, strong engagement or an underserved niche;
- proven on your own accounts (good median `pct`).

Factors: average VOD views and live viewers, viewers' clips per stream, operators you've logged, your results, and
permission (declined is left out). Next to it, a board of ideas tracked by hand: streamers who need a clip channel,
upcoming events, formats to test, clip channels that went quiet.
**Why:** points limited time at the streamers most worth it. A 100k-view streamer isn't automatically better than a
15k one with nobody clipping them.
**Limit:** checking other people's TikTok channels automatically means scraping TikTok, which risks the owner's own
accounts and IP. That part stays manual.

## F9. Channel and business numbers

**What:** per account: posts a week, median views at 7 days, takedowns, growth over time; **estimated earnings** from
pay per 1,000 views × views, for any deal typed on a streamer page (campaigns are removed in the primary plan's Phase 0); your costs, typed in; return on effort per streamer. "Changes worth
knowing" on Home, only for real changes with their post counts ("Meily's clips doubled your usual this week, 9 posts").
**Why:** for running several channels.
**Limit:** real payouts can't be read; earnings are estimates or typed in.

**Account analytics:** With imported exports (F16), show daily profile visits, net follower changes, and new versus
returning viewers. Show profile visits per 1,000 views alongside raw views. Keep account-day activity separate from
individual post results. A profile visit or follow cannot be attributed to a particular clip from these exports alone.

## F10. Compilations and "Make again"

**What:** collections of moments in order (best of the month, two streamers' best interactions, a storyline, reactions
to one event, a streamer's progress over time), assembled into one longer render. "Make again" downloads only the
needed part of a stream whose VOD was deleted locally, to repost or make a 16:9 version.
**Why:** more posts from work already done.
**Limits:** only offered when the source is still online (Twitch VODs expire; deleted videos are gone); the ledger
keeps the metadata either way and says when the source is unavailable. Check whether `acquire.py` can already download
one section.

**Status:** compilations shipped in 6.15.0 (`src/compilation.py`): rendered clips picked in History, joined in one video.
"Make again" isn't built.

## F11. Controlled A/B posts

**What:** post two versions of one moment that differ in one thing (caption style, framing, length), recorded as an
experiment, and compare them.
**Why:** passive comparisons (primary Phase 6) show what goes with better views; only an experiment shows what causes it.
**Rules:** same platform and same account, at comparable times (different accounts have different audiences, which
spoils the comparison); TikTok's handling of near-duplicate uploads must be checked first; enough pairs before any
conclusion, under the same certainty rules as learning-from-views §7.3.

## F12. Watch time from Studio analytics

**What:** learning-from-views.md phase 6: read retention and average watch time from TikTok Studio and YouTube Studio,
signed in, in Clip Radar's own window.
**Why:** the best signal of whether an edit works. Views alone don't show it.
**When:** only if views alone prove too noisy to learn from. More selectors on pages that change make it fragile.

**Status (2026-12-22):** the owner wants it, later. The 2026-12-17 views baseline (46% against a coin toss's 50%, on 51
posts) points the same way as "too noisy", but 51 posts can't settle it. First step when it starts: check by hand, signed
in, which watch-time numbers each site's Studio page shows for one post, and after how long. Then store them as readings of
their own, never mixed with views, and use them in learning only once they beat views on the same held-out posts.

## F18. Moments it missed

**Shipped in 6.15.0** (`src/missed.py`, History › What it missed). The ledger keeps the moments viewers clipped on Twitch
and the ones you added by hand, and whether Clip Radar had suggested each. **Next, only if it proves useful:** what the
missed ones have in common (quiet chat, a game, a time of the stream), as leads for ranking changes. It's a list to look
through, not a training set: viewers' clips already feed the ranking, and they aren't the owner's taste.

## F13. Knowledge graph and Obsidian export

**What:** a one-way export, one Markdown note per streamer, stream, event, moment and channel, linked with
`[[wikilinks]]`. In Obsidian, its graph view shows the connections. Clip Radar owns the fields at the top of each note;
anything you write below a marker line is never overwritten.
**Why:** a visual map for people who want it, and a readable backup that doesn't need Clip Radar.
**Rule:** Clip Radar never reads its data back from the vault, and nothing in Clip Radar depends on it. Deleting the
folder breaks nothing.

## F14. Questions in plain English

**What:** type a question ("best moments from the last month with Jason and his collabs") and a small model on the PC
turns it into History's filters, shown so you can check and fix them.
**Why:** quicker than clicking filters for one-off questions.
**Rules:** starts with a test: about 50 real questions with the right filters written down, and it ships only if it
gets enough right (issue #49's local model lost to the built-in titles, so this is proven first). The model only
translates; what "best" or "untapped" means stays in tested code. A cloud model is not the default: data would leave
the PC and each question would cost money.

## F15. Smaller ideas

- **Guest names in titles and hashtags:** with confirmed collaborators (F2), suggest "with Dub" and `#dub` as title
  and hashtag candidates.
- **"Story so far" intro:** when F4 finds a callback, offer the earlier clip as a 2-second intro or a caption line
  ("3 weeks ago…").
- **CSV export of the ledger.**
- **Cross-platform and editing-style comparison views** for one moment's versions, beyond the counts primary Phase 5
  shows.


## F16. Analytics exports and posting windows

**Shipped in v6.6.4:** Results imports TikTok Analytics Overview and YouTube Studio daily account-view reports.
Studio totals replace estimates for the covered account and date. Reports are imported locally on demand and stored
with Results data in `performance.json`; account-day totals do not match individual posts.

**Next:** expand the import to metrics beyond daily views and to TikTok Studio Content, Viewers, and Followers files. Match Content
rows by platform and video ID to Ledger posts. Retain the metric, snapshot date, reporting window, and source. Use
account and date for account totals, and date, hour, and time zone for follower activity. Deduplicate repeated imports
and show coverage, including how many posts were matched and which dates or metrics are missing. Preserve missing values
and keep lifetime snapshots separate from readings taken at a known post age.

**Results:** show reach and shares per 1,000 views alongside raw views and shares. Compare posts on the same account
and platform at comparable ages, such as one hour or one day. Show sample sizes, especially for bulk posts and posts with
few views. Imported account totals feed F9. If watch time or retention becomes available later, treat it as a separate
metric under F12.

**Schedule:** show follower activity by hour, with the date range and source time zone visible. If the export does not
identify its time zone, ask for it before mapping hours to local posting slots. Suggest a few windows to test and leave
the existing schedule under the user's control. Use F11 for controlled experiments once enough matched posts exist.

**Performance:** import and aggregate in the background when the user imports data. Results and Schedule read those
aggregates. Recording, clip detection, and rendering do no extra work.

**Why:** a historical Clip Radar account export showed a high-view clip and a much more shared clip per view, as well
as a broad follower activity window that shifted when one day was removed. Treat old exports as historical evidence and
show how fresh the data is before making scheduling suggestions.


## F17. Results data coverage

**Shipped:** v6.6.3 added daily estimate contributor counts. v6.6.4 identifies dates with Studio totals and keeps
reported zero distinct from missing data. The daily view chart can contain both reported account totals and post-based
estimates. Contributor counts apply to the estimate portion.

**Next:** show coverage for the selected batch or date range, account, and platform. Count uploads, confirmed posts,
posts matched to platform IDs, and posts measured at one hour, one day, three days, and seven days. Use unique post
IDs for measurement counts. Let users open the list behind each count.

**Why stats are missing:** show a reason per post and metric, with the next action where available.

| Reason | What Results shows |
|---|---|
| Publishing has yet to be confirmed | Upload state and a link to check in Studio |
| Post link missing or unmatched | Find the post in Studio or paste its link |
| Measurement window has yet to open | The next scheduled check |
| Platform rate-limited the check | The next retry time, if known |
| Post is private, removed, or unreadable | Last known state and a retry option where available |
| Measurement window was missed | A current total if available, labeled by observation time |
| Import omits the metric or excludes the post | The source, date range, and import coverage |

**Chart sample sizes:** every post-based chart shows how many distinct posts contributed to its calculation and how many
were eligible in the selected group. For example, show **18 of 140 posts measured at one day**. Show counts per series,
group, or age bucket when they differ, and in tooltips for individual points. Report the baseline sample separately when
comparing against earlier posts. Account-only charts show days covered and mark post counts as unavailable for that
aggregate. Derive the counts from the data actually plotted after filters and exclusions. Missing values stay missing,
and recovered lifetime totals stay separate from age-based measures.

**Performance:** use existing Ledger and collector state. Aggregate on import or when measurements change, with no
additional requests per chart and no work in recording, clip detection, or rendering.
