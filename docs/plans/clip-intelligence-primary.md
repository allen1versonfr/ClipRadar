# Clip Intelligence, part 1: memory, streamers, history, and learning from views

Clip Radar keeps a local ledger of streams, moments, rendered versions, and posts. This plan records the shipped
foundation and the work still needed to build on it:

1. **Memory:** every moment, decision, export and post is kept, including after its VOD and clips are deleted.
2. **Analytics:** how posts did, split by streamer, kind of moment, game and edit settings.
3. **Streamer intelligence:** a page per streamer with their numbers and your relationship with them.
4. **Discovery:** search every moment ever found, warn before posting a moment twice, list kept-but-unposted ones.
5. **Learning:** finish [learning-from-views.md](learning-from-views.md) phases 3 to 5 on the ledger's data.

**Status: finished with v6.12.0.** Phase 0's removals and safeguards shipped in v6.0.0. The SQLite ledger and
background import shipped in v6.1.0. Phase 2, matching posts made before the ledger, shipped in v6.7.0. Phase 3
(Studio data and YouTube uploads) in v6.8.0, Phase 4 (streamer pages) in v6.9.0, Phase 5 (History) in v6.11.0 and
Phase 6 (learning from views) in v6.12.0. The later Results improvements listed in §8 shipped independently during
the 6.x series. What's left is in [clip-intelligence-future.md](clip-intelligence-future.md).

Everything larger (storylines, cross-stream events, opportunity rankings, compilations, Obsidian, questions in plain
English) is in [clip-intelligence-future.md](clip-intelligence-future.md). Nothing here is built only to serve that plan.

The product-level version of this plan, written for the owner, is the "Clip Radar Intelligence: the plan" doc. This
file is its implementation counterpart. Read [`README.md`](README.md) in this folder first. Function names are from
Clip Radar 5.40.0; search for them rather than trusting line numbers.

**Ground rule:** the intelligence layer never sits in front of finding, reviewing, rendering or posting a clip. If the
ledger is missing, broken or switched off, core clipping and posting continue to work.

---

## 1. Historical baseline (5.40.0)

This is the pre-ledger inventory used for the original audit. See §8 for the shipped changes.

| What | Where | Kept until |
|---|---|---|
| A VOD's review: suggestions, keep/skip, trims, titles, reasons, `feat` signals, `kind` | `<workdir>/project.json` (`persist.project_payload`, `load_project`) | `storage._prune` removes the folder once it has no VOD and no clips |
| A VOD's facts: title, streamer, `game` and `games` chapters, `uploaded` (yt-dlp sources, a date) | `<workdir>/meta.json` (`engine._save_meta`, `acquire._chat_games`) | Same |
| Rendered clips and their posts' link state | `DATA_DIR/queue.json` (`render_queue.queue_add`, `persist.queue_payload`) | Removed from Exports, or Clear queue |
| Each post: link, account, readings at 1 h / 1 d / 3 d / 7 d, takedown, and `clip_info()` (streamer, source, `key`, title, score, `feat`, words, flags) | `DATA_DIR/performance.json` (`performance._load`, `_save`) | Lasts; `forget(account)` removes an account's |
| Older posts found in TikTok Studio or YouTube Studio (link, caption, time, cover, takedown status), up to 3,000 | `studio_links.read_list` → `performance.from_studio` | Lasts, with an empty `clip` (no streamer, source or key) |
| Older posts found on the public profile or channel through yt-dlp, up to `ALL_MOST` (3,000) | `performance.read("all", …)` | Lasts |
| Keep/skip/post decisions with signals, per streamer | `DATA_DIR/learning.json` (`learning.record`) | Lasts |
| Kept titles and captions | `titlelearn.py` | Lasts |
| Watched streamers, campaigns, schedule | `targets.json`, `campaigns.json`, `schedule.json` | Lasts (campaigns removed in Phase 0) |
| Results screen: views against your usual, finding links | `web/src/features/results/`, `performance.results` | — |

**The moment key that already exists.** A kept clip's `learn_key` is `"<pr.live or pr.source>|<int(at or peak)>"`. It
doesn't change on trim. `performance.clip_info` and `titlelearn` already use it. It's built in two places
(`server.record_feedback` and `render_queue.queue_add`), which is audit item 2 below.

**Uninstall** (`installer/clipradar.iss`, `CurUninstallStepChanged`) deleted the data folder without asking in the 5.40.0 baseline. Since v6.0.0, uninstall asks whether to keep it, with **keep** as the default (§9).

## 2. Audit of 5.40.0: fix or pin before building

| # | Priority | Finding | Fix | Phase |
|---|---|---|---|---|
| 1 | High | `performance._load` and `learning._load` treat an unreadable file as empty, and the next save overwrites it. One bad read erases all view history. | Keep `<file>.bak` and fall back to it, as `schedule.py` does. Never save over a file that failed to read; log it. | 0 |
| 2 | High | The moment key is built by two copies of the same expression. | One function, `ledger.moment_key(pr, d)`, used by both, plus a test pinning its output for VOD, live and local sources. | 0 |
| 3 | Medium | A local file's key includes its path, so moving or renaming the file makes every moment look new. | The ledger identifies local files by size and duration (§3). Old keys become aliases. | 1 |
| 4 | Medium | A Twitch VOD's start time (`createdAt`) is fetched by `twitchclips.fetch` but not saved. yt-dlp sources save only a date. | Save `started_at` (UTC epoch) in `meta.json` at download. Import fills older VODs (§5). | 1 |
| 5 | Medium | Delete VODs removes `chat.json` and `analysis.npz` at once, and `_prune` removes the folder with `project.json` once it's empty. History not yet in the ledger is lost. | `delete_vods` and `delete_clips` call `ledger.catch_up(pdir)` for each folder before removing anything. | 1 |
| 6 | Medium | No direct tests for `learning.json` saving, what the delete buttons remove, or `performance.from_studio` matching. | Characterisation tests that pin today's behaviour, as #50 did. | 0 |
| 7 | Low | `learning._save` writes its own `.tmp` without fsync instead of `persist.write_json`. | Use `persist.write_json`. | 0 |
| 8 | Low | A live clip's key uses the random session id, so it can't be matched to the same moment in the saved VOD. | Link by `started_at` + offset; check what the `vc-offset` branch already does. | 1 (link), 4 (shown) |
| 9 | Verify | FTS5 works in the dev Python (SQLite 3.49.1). Not yet checked in the PyInstaller build or the macOS port. | A build step that runs one FTS5 query inside the packaged app. | 0 |
| 10 | Verify | A post's key changes on `performance.relink`; `forget(account)` removes posts. | The ledger follows both (§9), each with a test. | 2 |

## 3. Identity: four levels

A peak second isn't a lasting identity on its own: re-analysis moves it by a second or two, and one moment can be
rendered and posted several times. The ledger separates four things:

| Level | Id | Built from |
|---|---|---|
| **Stream** | `stream_id` (text) | `twitch:<vod id>`, `youtube:<video id>`, `x:<id>`; a live session: `live:twitch:<channel>:<started_at>`; a local file: `file:<size>:<duration ms>`. Links are normalised first (no `?t=`, no mobile host). |
| **Moment** | `moment_id` (integer, the ledger's own) | One per real moment. Every `learn_key` seen for it is a row in `moment_aliases`. A new key on a known stream is checked with `persist.same_moment` (peaks within `MATCH_PEAK_S`, or half overlap) before a new moment is made. |
| **Version** | `version_id` = the queue item's `id` | One render: its cut (start, end), platform shape and `opts` (caption style, font, layout, punch-in). Several per moment. |
| **Post** | `post_id` = `performance.key_of(platform, video id)` | One upload. Belongs to a version when known, otherwise to a moment, otherwise to a streamer, otherwise to nothing yet (§6). |

A live moment and the same moment in that stream's saved VOD are linked when both streams carry `started_at`:
`started_at + offset` within 4 s, the same rule as `same_moment`.

## 4. The ledger

### 4.1 Storage

- `src/ledger.py`, standard library only (it has to port to the macOS repo as is). `DATA_DIR/ledger.db`, SQLite in WAL
  mode. Schema version in `PRAGMA user_version`; migrations go forward only, one function each, each tested from
  every earlier version. An older app that finds a newer schema opens it read-only and says so in History.
- Tables: `streams`, `moments`, `moment_aliases`, `versions`, `posts`, `readings`, `events`, `streamers`,
  `agreements`, `streamer_log`, `labels`, `imports`, and `moments_fts` (FTS5 over title, words, reason, streamer, game).
- Words are stored once per moment, not per event.

### 4.2 Where the data comes from, and why the JSON files stay first

The JSON files above are written first, atomically and with fsync (`persist.write_json`). The ledger is **derived**
from them. That answers the crash case: if Windows dies after a render finishes but before the ledger hears of it,
`queue.json` already has the item, and the next `ledger.catch_up()` adds it.

- **Live hooks** (fast path): one call each in `server.record_feedback` (keep/skip/post/undo), the project save
  (found), `render_queue` when an item reaches `done` (version), `performance._add` (post), `performance._record`
  (reading), `performance.set_takedown` and `from_studio`'s flagging (takedown). Each puts an event on an in-memory
  queue and returns at once. One writer thread drains it in batches, one transaction per batch.
- **Catch-up** (recovery path): `ledger.catch_up()` runs in the background at start and every 10 minutes. It re-reads
  any `project.json`, `meta.json`, `queue.json` and `performance.json` whose size or modified time changed since its
  last pass (kept in `imports`). It also runs synchronously for one folder before a delete (audit 5).
- **Idempotent:** every event has a natural unique key (`moment, kind, source, at`, or `post_id, milestone` for a
  reading), and inserts are `INSERT … ON CONFLICT DO NOTHING`. Hook and catch-up can both see the same thing.
- **Append-only:** events are never rewritten. A correction (you re-link a post, re-label a moment, confirm a match)
  is a new event with `by = 'you'`; the current state is the latest event of each kind. Every row records its
  `source`: `project`, `queue`, `performance`, `studio`, `profile`, `import`, `you`.
- **Never raises** into the caller: failures go to `outcome.log("ledger", "failed", step=…)`, so
  `scripts/reliability_report.py` counts them like other features.
- **Once the files are gone, the ledger is the only copy.** That's the owner's choice: history stays after deletes.

### 4.3 Health

- At start: `PRAGMA integrity_check`, then a backup through SQLite's backup API to `ledger.db.bak1`, rotating 3.
- Damaged: rename it `ledger.db.broken-<date>`, restore the newest good backup, run `catch_up()` over everything still
  on disk, and show one line in History saying what was recovered and from when.
- Speed budget: any History query under 100 ms at 50,000 moments on the Windows test PC; checked by a test that builds
  a 50,000-moment ledger.

## 5. Request budget

Almost no change to how TikTok and YouTube are read: the plan uses what `performance.py` and `studio_links.py` already
fetch, at their existing limits. The one new read is Phase 3's long-form button, which reads YouTube Studio's Videos
list the way the Shorts button reads its list: once per press, a page at a time, never in the background. Other new
requests are to Twitch's public GQL only:

| Request | When | At most |
|---|---|---|
| A VOD's `createdAt` (audit 4) | Once per Twitch VOD that lacks `started_at`, during import, then saved | 1 every 2 s; never repeated for a VOD |
| A channel's recent videos and their `viewCount` (streamer page) | When a streamer page opens and the cached value is older than a day | 1 per streamer per day |

Both go through `twitchclips._gql`'s existing timeout. A refusal is logged and the page shows the last value with its
date; nothing retries in a loop.

## 6. Matching posts made before the ledger

Old posts already in `performance.json` (from Studio lists, profile reads, or pasted links) get a streamer, a moment
and a version where the evidence allows. Each link records a **confidence** and **which evidence made it**, so a rule
that turns out wrong can be undone in one query.

| Evidence | Confidence | Linked automatically? |
|---|---|---|
| The post's `clip_info().key` (posts since 5.9.0) | Certain | Yes |
| The post's video matches a rendered file on disk: same duration within 0.3 s **and** cover perceptual-hash match to a frame of that file | Very high | Yes |
| Caption matches a kept clip's title or post text (`performance.similarity`, the same threshold `candidates` uses) **and** same streamer **and** posted after the clip was kept, within 14 days | High | Only if it's the single best candidate by a clear margin (`choose`); otherwise a suggestion |
| Caption alone | Low | No: offered as a suggestion only |
| Streamer's own hashtag, channel name or @mention in the caption | Very low for the moment, high for the **streamer** | Streamer only |
| Nothing | — | Listed under "Which streamer?" in History, assignable in bulk by hashtag |

- Rules: two posts are never linked to each other because they share a caption; a match you confirm or reject is never
  changed by a later run; running the matcher again only fills blanks.
- History shows coverage, e.g. "1,225 posts: 270 linked to a moment, 750 to a streamer only, 205 not yet".
- **What check A found** ([post-coverage-2026-12-10.md](../audits/post-coverage-2026-12-10.md)): most old posts will
  get a **streamer** link from the caption (about 745 of 926 unlinked TikTok posts name a streamer on disk), and few a
  moment (about 50 strong caption matches), because their reviews were deleted with their VODs.
- **Duration and cover:** 81% of TikTok posts have no video length and 72% no cover, so the "very high" row only works
  for posts from now on. `performance.numbers` drops yt-dlp's `duration` today; Phase 0 keeps it, and keeps the cover
  for every post Studio lists. Whether yt-dlp returns `duration` for TikTok posts is checked in Phase 0.

## 7. Two evaluations, kept apart

- **Detection quality:** unchanged. `scripts/eval_ranking.py`, the rule in [README.md](README.md). It measures the
  moments viewers clipped on Twitch, not TikTok success.
- **Publishing results:** [learning-from-views.md](learning-from-views.md) §7 and §10: each post scored against the
  same account's earlier posts on the same platform (`pct`), and `scripts/eval_views.py` as the offline check.

A change that touches ranking states both results in its pull request. Passing one doesn't count as passing the other.

**Thresholds come from learning-from-views.md and aren't replaced here:** ranking starts using views at 20 posts with a
week of data and reaches its full effect at 100; an insight compares groups of at least 8 posts with a median
difference of at least 10 points, Holm-corrected; the default for "Use views when ranking clips" is set from 60 scored
posts. New splits this plan adds (streamer, kind, game, edit settings) use the same rules.

**Confounding:** a setting you use mostly for one streamer looks good because of that streamer. Edit-setting insights
compare within one streamer and one account, and say "for Jason's clips" rather than in general.

## 8. Phases

Phase numbers describe dependencies and scope, in this order: Phase 3 (Studio data and YouTube uploads), Phase 4
(streamer pages), Phase 5 (History), Phase 6 (learning from views). The remaining phases have no date.

**Version numbers are assigned when a pull request merges, not when it starts.** A phase takes the next free minor
version (6.8.0, 6.9.0, ...); a fix that lands while a phase is open takes the next patch, and the phase's PR moves its
number and CHANGELOG entry above it when it merges `main` in. Merge `main` in; don't force-push.

**Small additions, shipped as patches between phases** (owner's choice, 16 Dec 2026):
- **The stream's date in segment names.** Segments gets `{date}` in segment and edit names, and a switch per edit,
  "Add the stream's date", filled from the stream's start (`started_at`, else the VOD's date), written the way
  export file names are (`12∕14∕2026`). Typed dates stay as typed. Tests: the date comes from the stream, not today;
  a name without `{date}` is unchanged.
- **"Already posted" in Exports and Schedule.** Using Phase 2's links: before a clip is posted or scheduled, if its
  moment already has a post on that account, Exports and Schedule warn (not block) with the date and views of that
  post: "Posted on this account on 3 Dec, 41k views". Another account or platform is a note, not a warning. Phase 5's
  "Posted before" in Review uses the same check. Tests: same moment and account warns; another account notes; a
  different moment of the same stream says nothing; a scheduled post that would go out unseen is held, as risky
  clips are.

| Shipped | Ledger or Results milestone |
|---|---|
| [v6.0.0](https://github.com/allen1versonfr/ClipRadar/releases/tag/v6.0.0) | Removed campaigns and hands-free clipping, added a keep-history uninstall prompt, and hardened history and measurement storage. |
| [v6.1.0](https://github.com/allen1versonfr/ClipRadar/releases/tag/v6.1.0) | Shipped the local SQLite ledger, background catch-up, and ledger status API. The History tab remains Phase 5. |
| [v6.4.0](https://github.com/allen1versonfr/ClipRadar/releases/tag/v6.4.0) | Results tracks VOD and Segments uploads, shows early comparisons, and can recover current totals without treating them as seven-day readings. |
| [v6.6.2](https://github.com/allen1versonfr/ClipRadar/releases/tag/v6.6.2) | Added search to Your posts in Results. |
| [v6.6.3](https://github.com/allen1versonfr/ClipRadar/releases/tag/v6.6.3) | Added posts and estimated views by calendar day, with counts of how many posts contributed to each estimate. |
| [v6.6.4](https://github.com/allen1versonfr/ClipRadar/releases/tag/v6.6.4) | Added local TikTok and YouTube Studio report import for account-day views. This is the shipped portion of F16. |
| [v6.7.0](https://github.com/allen1versonfr/ClipRadar/releases/tag/v6.7.0) | Phase 2: the ledger's matcher links old posts to a streamer, moment and version; schema 2 records each post's and reading's kind. |

### Phase 0: foundation and removals (shipped in v6.0.0)

- Audit items 1, 2, 6, 7 and 9.
- **Keep each post's video length and cover** from now on (`performance.numbers` stops dropping `duration`).
- **Check A, post data: done** (10 Dec 2026), from the records on disk:
  [post-coverage-2026-12-10.md](../audits/post-coverage-2026-12-10.md). 1,225 posts; 926 TikTok posts unlinked,
  80% of them naming a streamer on disk; few can reach a moment. What it changes: Phase 2 aims at streamer-level links
  first; posts keep their video length (`performance.numbers` stops dropping `duration`) and cover from now on; the
  119 YouTube "unknown" and "gone" failures are looked at here. Still to check: a live re-read of Studio and the
  public profiles with Clip Radar running, and whether yt-dlp returns `duration` for TikTok posts.
- **Remove campaigns:** `campaigns.py`, Settings › Campaigns (`CampaignsPanel`), the campaign parts of `exports.py`,
  `poster.py`, `render_queue.py`, `performance.py`, `discordhook.py` (campaign sends only; the go-live alert in
  `targets.py` stays), `routes.py`, `server.py`, `SchedBox`, `WatermarkPanel`, `ExportsView`, `Posting`,
  `postStatus`, `postViews`, `ReviewView`, `schemas.ts`, `sections.ts`, their tests and `docs/api-routes.md`. An
  existing `campaigns.json` is left on disk untouched, not read, and named in the CHANGELOG. Posts that recorded a
  campaign keep that field in `performance.json` (history isn't rewritten); nothing shows it.
- **Remove hands-free clipping:** `targets.MODES` loses `"hands"` (a target saved as hands-free loads as review);
  `live_glue` stops rendering on its own (`auto_render`, `hands_free`); the hands-free steps in `autopilot_steps.py`
  and their `autopilot` events go; Home › Live stream and Targets lose the switch; `LiveCard`, `LiveHead`,
  `WhatHappened`/`happened.ts` and Schedule lose their hands-free parts. **Kept:** live detection and review,
  scheduled posting, export-when-saved (`autoexport.py`), go-live alerts, the content check (`safety.py`), and the
  `autopilot` core itself, which these still use. Pin first: a test per kept feature that passes before and after.
- **Uninstall asks about history:** a page in `clipradar.iss`, like the clips question: "Keep your history (views,
  what Clip Radar learned, the ledger)?", default **keep**. Keep leaves the data folder; delete removes it as today.
  Silent uninstalls keep it.
- **Check B:** an FTS5 query inside the packaged exe (audit 9), added to `build.yml`.
- Tests: `.bak` fallback for both files (corrupt file, missing file, both bad); `moment_key` outputs; characterisation
  tests for `delete_vods`, `delete_clips`, `from_studio` and `learning._save`.
- **Accept:** a deliberately corrupted `performance.json` loads from its backup and the log says so; no screen,
  route or setting mentions campaigns or hands-free (search the built `web/dist` and `src/`); a target saved as
  hands-free in 5.40.0 opens as review; uninstall with the default keeps the data folder.

### Phase 1: the ledger (shipped in v6.1.0)

- `src/ledger.py` (§3, §4), hooks, `catch_up`, backups, `started_at` in `meta.json` (audit 4), delete hooks (audit 5),
  local-file identity (audit 3), live-to-VOD links (audit 8).
- First run imports every `project.json` and `meta.json` on disk, `queue.json` and `performance.json`, in the
  background at low priority. Progress is in `ledger.status()` for Phase 5 to show.
- Files: `src/ledger.py` (new), `server.py`, `render_queue.py`, `performance.py`, `storage.py`, `acquire.py`,
  `engine.py` (`_save_meta`), `app.py` (start the writer, flush on `SHUTTING_DOWN`), `docs/api-routes.md`.
- Tests (`tests/test_ledger.py`): each hook writes the right event; hook and catch-up together give one row; import
  twice adds nothing; a crash halfway through import resumes; a render whose hook was lost is recovered by
  `catch_up`; re-analysis with a peak 2 s away makes an alias, not a moment; a moved local file keeps its moments;
  every migration path; a damaged file is restored; 8 threads writing at once; the 50,000-moment speed test; the
  ledger raising inside a hook doesn't fail the render or the keep.
- **Real-data check:** import a copy of the owner's data folder (never the original) with `CLIPRADAR_DATA` pointed at
  the copy; a count report must match the files exactly: moments per stream, kept and skipped, versions, posts per
  account, readings per post. Any mismatch blocks the release.
- **Verification target from the original plan:** validate counts against a data copy and review reliability logs.
  **Checked 16 Dec 2026 (5 days on the owner's PC, v6.1.0 to v6.6.4):** no `ledger` entries in `errors.jsonl` or
  the logs; `integrity_check` ok; schema version 1; backups rotating (`.bak1` to `.bak3`). The live ledger holds 167
  streams, 5,422 moments, 534 versions, 1,600 posts (621 linked to a moment) and 2,841 readings. Phase 2 can start.

### What the 6.2 to 6.6 releases change for the remaining phases

These shipped after the ledger and each phase below must respect them:

- **VOD and Segments uploads are posts too (v6.4.0).** `performance.external_items()` tracks long-form uploads from
  Export VOD and Segments (`result_kind` `vod` or `segment`), and their baseline is a separate account (`account/vod`,
  `performance` key). They are not moments: Phase 2 never matches them to a moment or a clip, the ledger records
  them with their stream and kind (a `posts.kind` column: `short`, `vod`, `segment`, by a migration to schema 2), and
  Phase 5 and Phase 6 keep them out of Shorts `pct` baselines, splits and learning. History shows them on the
  stream's row, not as moments.
- **Current totals are not 7-day readings (v6.4.0).** A total fetched late, after the app was closed, is kept as a
  profile reading (`performance_days`). Phase 6 samples use only true milestone readings, as learning-from-views.md
  §7 already requires; the ledger stores the reading's kind so the two can't mix.
- **Account-day Studio reports (v6.6.4, F16).** Imported daily totals belong to an account and a day, not a post.
  They never enter per-post `pct` or Phase 6 samples. Matching report rows to posts is F16's next step, after Phase 2.
- **Results already searches posts (v6.6.2) and shows posts by day (v6.6.3).** Phase 5's History search is over
  moments; it reuses Results' search box and wording, and a History row links to the post in Results rather than
  repeating its numbers screen.
- **Moments up to five minutes with a length range (v6.5.0), and Gaming mode in the export queue (v6.6.0).** A
  version's `opts` now include the length range and Gaming mode; Phase 5's "per edit setting" split and Phase 6's
  insights treat both as edit settings.

### Phase 2: posts made before the ledger (shipped in v6.7.0)

- §6's matcher, `ledger.match_posts()`, run after import and after each Studio read. Streamer links first (check A:
  they're most of what old posts can get), then moment links and suggestions;
  following `relink` and `forget` (audit 10).
- Skips VOD and Segments uploads (they have no moment), and records each post's kind (above).
- Files: `ledger.py` (schema 2: `posts.kind`, reading kind), `performance.py` (`relink`, `forget` notify the ledger).
- Tests (`tests/test_ledger_match.py`), built from anonymised copies of real `performance.json` and `project.json`:
  each evidence row in §6 links at its confidence; two near-equal candidates give a suggestion, not a link; a caption
  alone never links; a confirmed match survives a re-run; a rejected one stays rejected; relink moves the post;
  forget removes the account's posts and readings and leaves moments.
- **Accept:** the coverage line for the owner's real data, recorded in the PR, close to check A's estimate (about 750
  streamer-only links, about 50 moment links among the old TikTok posts). Far off either way means a rule is wrong.
- **Checked 16 Dec 2026** on a copy of the owner's data (1,600 posts): 650 linked to a moment, 745 to a streamer
  only, 205 not yet. Among the 947 old TikTok posts with no clip key: **29 linked to a moment** (26 by length and
  cover, 3 by caption), **740 to a streamer only**, 178 not yet. Streamer links match check A. Moment links are
  fewer because check A's "about 50" counted overlap with titles of one or two words ("LOL") and with Clip Radar's
  templated post texts ("Nobody saw this coming 😳 Did you expect that? (x on Twitch)"), which match dozens of clips
  equally. Counted that way today it gives 428. What this changed in §6's rules:
  - a title or post text that another moment in the ledger also has is a template and is never matched on, and a
    title or post text needs at least 3 words;
  - a caption-only suggestion needs the same 0.8 overlap as a link (at 0.3, 851 of 947 posts got a suggestion);
  - the length and cover row works for old posts after all: 109 of them had both, and 26 matched one rendered file.
  The first pass on that data took about 5 minutes, decoding 268 rendered files once (their frame hashes are kept in
  the ledger); later passes take about 1 second.

### Phase 3: Studio data and YouTube uploads (built in 6.8.0)

What Clip Radar collects from Studio and how long videos go to YouTube. It comes before streamer pages because those
pages show these numbers.

- **Two YouTube Studio buttons in Results** (owner's request, 16 Dec 2026). Today's "Find links in YouTube Studio"
  becomes **Find Shorts links in YouTube Studio** and works as now. A new **Find YT video links in YouTube Studio**
  reads Studio's long-form Videos list and links what it finds to the long-form videos Clip Radar made: Export VOD
  and Segments uploads (`performance.external_items()`, `result_kind` `vod` or `segment`). Matching is by the
  uploaded file's title and length, the way Shorts are matched today, and each link goes into the ledger as a post of
  kind `vod` or `segment`, never linked to a moment (Phase 2's rule). TikTok's button is unchanged. Each button has a
  hover explanation of which videos it looks for (`DESIGN.md`).
- **Every TikTok Studio download, not only Overview** (owner's request, 16 Dec 2026). 6.6.4 imports TikTok's
  Analytics Overview (daily account views). This phase extends Results' **Import a Studio report** to every other report
  TikTok Studio lets you download. The owner's samples (16 Dec 2026) are four zips, each a CSV or several, and these
  are the layouts Clip Radar reads:
  - **Overview**: `Date, Video Views, Profile Views, Likes, Comments, Shares`, one row a day for a year.
  - **Viewers**: `Date, Total Viewers, New Viewers, Returning Viewers`, one row a day.
  - **Followers** (one zip, four files): `Date, Followers, Difference in followers from previous day`;
    `Gender, Distribution`; `Top territories, Distribution`; `Date, Hour, Active followers` (the last 7 days).
  - **Content**: `Time, Video title, Video link, Post time, Total likes, Total comments, Total shares, Total views`.
    It lists only 15 posts, the top ones by views, not every post.
  Dates carry no year ("December 15"); the year comes from the day the zip was exported (its files' date), else from
  the date you type. There's no LIVE download in the samples. Each file is recognised by its columns, so you never
  pick the report type, and one zip can hold several. Where the data goes:
  - **Per-post figures** (Content) are matched to ledger posts by link or video id, else by caption and post date
    under Phase 2's rules. They are stored as readings of a new kind, `report_total`, with the export date: never a
    milestone reading, the way a late total isn't.
  - **Account figures** (followers, profile views, likes, comments, shares per day) are stored per account and day
    next to the daily views 6.6.4 keeps, and never enter a post's readings or Phase 6's samples.
  - **Audience breakdowns** (where viewers are, when they're online, gender, age) are kept per account with their
    date range and shown in Results; nothing learns from them yet.
  - **LIVE reports**: not offered in the samples. If one appears, it's refused with a message that names it.
  A file that matches no known layout is refused with a message naming the columns it expected.
- **Content reports and old posts.** Importing a Content report re-runs `match_posts()`; links you confirmed or
  rejected stay as they are. Its video id names a post (so its totals land on the right post), but it says nothing
  about which moment or streamer the post came from, so it isn't new evidence for §6. On the owner's data
  (16 Dec 2026) all 15 posts in the Content report were already in the ledger, and it linked 0 of Phase 2's 205
  unlinked posts. A post the report lists that Clip Radar hasn't seen is added, the way a Studio read adds one.
- **Upload all to YouTube** (Segments). One button queues every exported segment of an edit, uploads them in order
  (each in its own Studio tab, 6.6.5's rule), and shows where each one is: waiting, uploading, ready, failed with why.
  A failed one doesn't stop the rest. Already-uploaded segments are skipped.
- **Chapters for the full-VOD upload.** When an edit's segments come from a VOD that's also exported, the VOD's YouTube
  description gets chapters from the segments: their start in the VOD and their names (`0:00 Stream starts`,
  `42:10 Plays League`). YouTube's rules apply: the first chapter at 0:00, at least three, each at least 10 seconds;
  when the segments don't meet them, no chapters are added and the upload box says why. You can edit the text first.
- **Request budget (§5):** the long-form button reads Studio's Videos list under the same limits as today's Shorts
  read: once per press, pages fetched one at a time, no background reads.
- Files: `studio_links.py` (the Videos list), `performance.from_studio`, `routes.py` (`/api/performance/studio`),
  `web/src/features/results/ResultsView.tsx` (`StudioFind`); `studio_reports.py`, `performance.import_studio_report`,
  `ledger.py` (reading kind `report_total`, re-match on import), `web/src/features/results/StudioReportImport.tsx`;
  `segments.py`, `ytclips.py`, `vodexport.py` (chapters), `web/src/features/segments/SegmentsView.tsx`,
  `web/src/features/vodexport/`.
- Tests: the long-form button against a fake Studio Videos list (links a VOD and a Segments upload, leaves Shorts
  alone, never makes a moment link) and the Shorts button unchanged; each TikTok report layout from anonymised sample
  files (recognised without picking a type, per-post totals never counted as milestones, account and audience figures
  never in a post's readings, an unknown layout refused by name, a Content report linking a post by video id); Upload
  all against the fake Studio (three segments in order, one failing without stopping the rest, an uploaded one
  skipped); chapters (written from segment starts, left out with a reason when YouTube's rules aren't met).
- **Accept:** on the owner's real data, recorded in the PR: how many Export VOD and Segments uploads the long-form
  button linked out of how many were uploaded; how many of the 205 unlinked posts a Content report linked; one real
  edit uploaded with Upload all.
- **Result (6.8.0, a copy of the owner's data, 16 Dec 2026).** Importing all four zips: 365 days of Overview, Viewers
  and Followers, the audience, and 15 Content totals, all on posts already in the ledger; every one of 2,910 earlier
  readings, 126 YouTube posts and every link unchanged; 0 of the 205 unlinked posts linked (see above). The long-form
  button: the data holds 13 Export VOD and Segments uploads Clip Radar knows of (2 VODs, 11 segments). Studio itself
  wasn't read from the build session (it would use the owner's signed-in channel), so the button was tested against
  the fake Studio's Videos list of 63 videos instead. Upload all wasn't tried on the owner's channel for the same
  reason; it's tested with a stand-in for the Studio upload.

### Phase 4: streamer pages (built in 6.9.0)

- Built after Phase 3, so each page's numbers include long-form uploads and TikTok's per-post reports.
- **Import every TikTok report at once** (owner's request, 17 Dec 2026). Results' **Import a Studio report** takes
  several files in one go: pick or drop the Overview, Content, Viewers and Followers zips together (6.8.0 takes one
  file per import). Each file is read and recognised as now; then they're saved together, so a file Clip Radar
  refuses doesn't stop the others. The result lists each file with what it added or why it was refused
  ("Overview: 365 days · Content: 15 posts · Followers: 4 files · notes.txt: not a TikTok report"). The account is
  picked once for all of them; files from different accounts can't be told apart, so the hint says to pick one
  account's reports. `match_posts()` runs once after the batch, not once per file. Tests: four zips in one import,
  one refused file among good ones, the same file twice (saved once), vitest for the file list and its states.
- A page per streamer, opened from Targets, Results and (after Phase 5) History.
- **Filled in by Clip Radar:** channels (Targets), games and how often (`meta.json` via the ledger), moments found,
  kept and posted, median `pct` and median views of your posts of them, takedowns, what `learning.py` learned for
  them (`learning.explain`), average VOD views (§5).
- **Filled in by you:** status (not contacted, contacted, replied, approved, declined); notes; a dated log; known
  collaborators (typed; detection is in the future plan); who else clips them.
- Agreements, the permission check and credit text were dropped (owner's decision, 17 Dec 2026).
- A list of every streamer, sortable by status and by median `pct`.
- Files: `ledger.py`, `routes.py` (routes for pages, notes and the log),
  `web/src/features/streamers/` (new), `web/src/api/`, menu entry in `web/src/App.tsx`, `docs/api-routes.md`.
- Tests: the page's numbers against a count by hand; the status is a label only (posting unchanged); Forget with
  and without history; vitest for the page's empty, loading, error and long states; `DESIGN.md` rules (one focal point: median `pct`; waiting is quiet; plain words for
  statuses).
- **Accept:** on the owner's real data, every streamer in Targets with posts has a page whose median views and post
  counts match a by-hand count from Results for two streamers, recorded in the PR.

### Phase 5: History, its own tab (built for 6.11.0)

- New menu entry **History** (owner's choice, not part of Results).
- **Search:** FTS5 over what was said, titles, reasons, streamer and game.
- **Filters:** stage (Found, Kept, Rendered, Posted, Tracked, Skipped; Skipped is an ending), streamer, game, account,
  date, label.
- **Labels, more than one per moment:** from detection (`analysis.KINDS`: laugh, hype, shock, confused, cringe, fail;
  laughter, scream and cheer from `audio_events`; chat answering the streamer; gaming) mapped to Funny, Rage,
  Unexpected, Awkward, Chat interaction, Gameplay; plus labels you add (Wholesome, Drama, anything). Each label
  records `auto` or `you`; one you remove stays removed.
- **Each row:** title, streamer, where it sits in the stream (`SrcStrip`), stage, best views and `pct`, versions and
  posts (the "family" of the moment), and a link to the source at that second (`sources.link_at`).
- **Saved questions:** a filter saved and pinned. "Best" means `pct` if posted, otherwise score; the row says which.
- **Discovery:**
  - *Posted before:* in Review, a suggestion that's the same moment as one already posted (same `moment_id`, or a
    re-upload of the same stream with matching words) shows "posted on 3 Dec, 41k views".
  - *Kept, never posted:* a saved question, built in.
  - *Did well, never posted elsewhere:* posts above your usual whose moment was never posted on the other platform.
  - *Which streamer?* (§6) and match suggestions to confirm.
- **Analytics panel** on History's filtered set: median `pct` per label, per streamer, per game, per edit setting,
  each with its post count and the §7 rules ("not enough posts yet" below them).
- **Merging duplicate streamers** (added by the owner on 17 Dec 2026): a streamer's main channel and their VOD, clips
  or YouTube channel (`@jasontheweenvod`) were separate streamers. In Streamers, tick two or more and **Merge**,
  picking the name to keep; a streamer page has **Merge with…**. Everything is counted together on the kept
  streamer's page (channels, moments, posts, links and match evidence, notes, the log, collaborators, who else clips
  them); its status stays, and the dialog says so. Merges are stored as names pointing at the kept streamer, never
  by rewriting rows, so new moments, posts and matcher runs from a merged channel land on the kept streamer, a
  confirmed or rejected match stays as you left it, and **Split** on the page restores both. *Possibly the same
  streamer* suggests names that match without "vod", "clips", "live", "tv", "@" and so on, or that the ledger ties
  together by their posts, with Merge and Not the same (remembered); nothing merges on its own. History's streamer
  filter, search and analytics, and Phase 6's samples, use the merged streamer (`ledger.merged()`).
- Files: `ledger.py` (queries), `routes.py`, `web/src/features/history/` (new), `web/src/features/review/` (posted
  before), `App.tsx`, `docs/api-routes.md`.
- Tests: search finds words, not only titles; each filter; labels add, remove and stay removed; posted-before fires on
  a same-moment and on a re-upload, and not on a different moment of the same stream; the analytics panel hides
  splits below 8 posts; the 100 ms budget; vitest for empty, loading, error and 5,000-row states, keyboard use and
  contrast.
- **As built (17 Dec 2026):** the queries are in `history.py` (new), not `ledger.py`, which keeps its writer and
  schema. Schema 4 adds `moments.quality` (the score out of 100 that "Best" falls back to) and two indexes;
  `updater.LEDGER_SCHEMAS` maps 6.11.0 to it. Labels come from each moment's reason, `feat` and chat tokens, set on
  the writer when a moment is written, and once over the whole ledger when the rules change (`LABEL_RULES`). "Tracked"
  means a post of the moment has its first week measured; "Posted" means posted, not measured yet. To stay under
  100 ms at 50,000 moments, a moment's stage is worked out only for the posted and rendered ones (every other
  moment's is its decision), the filters run once per request, and what changes only when the ledger is written is
  kept until it is (`PRAGMA data_version`). The analytics panel's "above / below your usual" uses an exact sign test
  with Holm's correction across the groups compared at once; edit settings are compared only within one streamer.
  Merges live in schema 4 too (`streamer_merges`, `streamer_not_same`, one bump for the release), followed to the
  end by `ledger.merged()`; the matcher compares names through it but writes each post's own, so Split hands a post
  back. `streamers.py` resolves every count through it, and so does `history.py` (kept with its other per-write
  values). A streamer's name is compared without its `@`, so a YouTube handle's page now opens (it didn't in 6.10.0).
  A narrow index (`moments_decision`) keeps History's first read after a write under budget on CI.
- **Real-data check (copy of the owner's data, 17 Dec 2026):** 5,763 moments, 180 streams, 1,642 posts. Every query
  15 ms or less (25 ms the first time after a write). 54 posts with 113 match suggestions to confirm; 159 posts for
  "Which streamer?" (51 in hashtag groups). Kept, never posted: 101. Did well, never posted elsewhere: 77. Keeping a
  clip costs the same 5 µs as in 6.10.0 (0.4 to 0.7 ms on the background writer either way); a render, the same.
  Duplicates (a fresh copy, migrated from layout 3): 7 *Possibly the same streamer* suggestions among 43 streamers:
  jasontheween with @jasontheweenirl, @jasontheweennews and @jasontheweenvod; astabush and @astabushvod; yugi2x and
  @yugi2xlive; santipulgaz, stableronaldo and yusuf7n with their "live" channels; cinna and @cinnaliive (tied by a
  post). Merging the jasontheween four gives 799 posts and 2,222 moments, the sum of the four, in 1.1 s; History's
  streamer filter then finds 2,222 in 17 ms; Split gives back all four pages exactly.

### Phase 6: learning from views (built for 6.12.0)

Carried out as designed in [learning-from-views.md](learning-from-views.md) §8 to §11, phases 3 to 5, with two
changes:

- Samples come from the ledger, so each post carries its moment's `feat`, streamer, labels, game and version `opts`,
  including old posts linked in Phase 2. That gives the 20, 60 and 100-post marks much sooner.
- `insights()` gains the splits from Phase 5's analytics panel, under the same certainty rules.

Phase 6 of that plan (Studio analytics: watch time) and controlled A/B posting stay out; both are in the future plan.

- **As built (17 Dec 2026):** `viewslearn.py` (new) builds the samples, the insights and the best times;
  `learning.py` holds the views model next to the keep/skip one. A sample is a Short (TikTok or YouTube Shorts, not a
  VOD or Segments upload) with a true `7d` milestone reading; `old_total`, `late_total` and `report_total` readings
  never count, and neither do posts gone, private or stopped. Each sample's `pct` is worked out again from those
  readings alone (Results' own `pct` also places old posts by their life totals). The moment's `feat` comes from the
  ledger, else from the post's clip; the streamer through `ledger.merged()`; labels, game and the version's `opts`
  from the ledger. Samples are kept until the ledger or `performance.json` changes.
- **Edit settings, not Gaming mode or the length range.** §8 above says a version's `opts` include both; they don't
  (the length range is a finding setting and Gaming mode a render priority, neither is stored per version), so the
  edit-setting splits are the ones History's analytics panel uses (`history.EDIT_SETTINGS`), per streamer and
  account with at least 16 posts, and length is compared as the cut's length (under 30 s against the rest; on TikTok,
  under 20 s against 20 to 30 s).
- **Keeping a clip never waits on views.** A keep refreshes live sessions' adjusters; the adjuster reads only what's
  already worked out and starts a refresh in the background (below normal priority) when the samples changed. The app
  works it out once, 45 s after starting.
- **The early bar is Holm-corrected too** (learning-from-views.md §7.3 said uncorrected p < 0.1): with about 15
  splits, an uncorrected 0.1 shows a false pattern on far more than the 10% of accounts §10.4 allows. With it,
  500 synthetic accounts with no real difference showed a clear pattern on 3.6% and any pattern on 8.2%.
- **Default Off** for Use views when ranking clips, from `docs/audits/views-baseline-2026-12-17.md`.
- **Real-data check (copy of the owner's data, 17 Dec 2026):** 402 samples (354 TikTok, 48 YouTube Shorts), 279 of
  them with a moment's signals, so the 20, 60 and 100-post marks are all passed. What the learner concludes: views
  don't yet predict which posts do better (its self-check put the better-viewed post first in 52% of 2,392 pairs on
  the newest 70 posts, a coin toss being 50%), so it moves nothing even with the setting on. What's working shows one
  clear pattern: one streamer's clips did worse than the rest (42% against 65%, 188 and 193 posts). When posts did
  best: on TikTok 22:00 to 01:00 (70%, 111 posts, clear), on YouTube Shorts 21:00 to 00:00 (91%, 15 posts, clear).
  Ranking of the newest stream's 34 moments: unchanged under Off, A little and More (the check fails). Forcing the
  check to pass, as a what-if: A little moves 24 of 34 moments (at most 9 places, 0.87 points), More moves 32 (at most
  12 places, 1.44 points); the top 10 stays the same 10 either way. Keeping a clip: 38 ms to record and 9 ms for the
  adjuster, the same as 6.11.0 measured the same way on the same copy; rendering code is unchanged. Results works
  its new panels out in about 0.6 s the first time and 45 ms after.

## 9. Deleting, forgetting, and what's kept

| Action | Ledger effect |
|---|---|
| Delete VODs, Delete all clips, remove from Exports, Clear queue | Ledger catches up first, then keeps everything. File paths are shown as "file deleted". |
| Stop tracking a post (`performance.stop`) | Post kept, marked stopped; no more readings. |
| "I didn't post it" (`performance.dismiss`) | No post is created; nothing else changes. |
| Forget an account (Settings › Views) | That account's posts and readings are deleted. Moments and versions stay. |
| Forget a streamer (new, on the streamer page) | Status, notes and log deleted. Moments stay unless "also their history" is ticked, which deletes their moments, versions, posts and readings. |
| Delete all history (new, Settings › Storage) | `ledger.db` and its backups deleted after a confirmation that names the counts. |
| Uninstall | Asks (Phase 0): keep your history (default) or delete it. Keep leaves the data folder, ledger included. |

The README's data section lists what the ledger keeps: what was said in each moment, titles, captions, links, views,
and your notes. Nothing leaves the PC.

## 10. Risks

- **Words kept for a long time.** Transcripts of other people's streams now outlive the VOD. Local only, listed in the
  README, removable per streamer and in full.
- **Matching that's wrong but confident.** Mitigated by §6's evidence rules, the stored evidence per link, and Phase 2's
  real-data coverage line. A bad rule is undone by its `source` in one query.
- **The writer falls behind.** The queue is bounded (10,000 events); beyond that, events are dropped and `catch_up`
  recovers them from the files. Logged.
- **Scope creep.** Anything in the future plan that seems to need "just a table now" waits until that plan's phase.
- **Slower app.** The 100 ms budget, background import, and a test that keeping a clip with the ledger on is no slower
  than with it off by more than 5 ms.

## 11. Open questions for the owner

Answered on 10 Dec 2026: uninstall asks, default keep (Phase 0); campaigns and hands-free are removed. Phone use stays
as today's server mode. On 17 Dec 2026 the owner dropped agreements, the permission check and credit text from
Phase 4. Nothing is open.
