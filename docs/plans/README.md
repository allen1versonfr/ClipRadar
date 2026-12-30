# Plans

Detailed implementation plans for larger work, written for the developer who builds it. Each plan says
what exists today (with file and function names), the design, the phases (one pull request each), the
tests, and the risks.

| Plan | Issue | Status |
|---|---|---|
| [One core for the automated features](issue-50-automation-core.md) | #50 | Done |
| [Optional local LLM: titles, quiet gems, content-check context](issue-49-local-llm.md) | #49 | Closed: the model won 38–40% against the built-in titles |
| [Titles v2: better built-in titles and post captions, no model](titles-v2.md) | — | Done in 4.48.0 (titles 63%, captions 85% in a blind test) |
| [Efficiency and speed audit](efficiency-audit.md) | #47 | Phase 1 done: [docs/audits/efficiency-audit-2026-11-08.md](../audits/efficiency-audit-2026-11-08.md) |
| [Score how well Clip Radar picks moments](ranking-eval.md) | — | Phases 1–4 done: baseline in [docs/audits/ranking-baseline-2026-11-18.md](../audits/ranking-baseline-2026-11-18.md), rule below |
| [Harden what's there before adding more](hardening.md) | — | Done (phases 1–6) |
| [Learning from views: how posted clips do on TikTok and YouTube Shorts](learning-from-views.md) | — | Phases 1–2 done (5.9.0, 5.10.0) |
| [Scheduled posting to TikTok and YouTube Shorts](scheduled-posting.md) | — | A0 + A1 built (5.11.0), A2 (5.12.0), B (5.13.0) |
| [Clip Intelligence, part 1: memory, streamers, history, learning from views](clip-intelligence-primary.md) | — | Phases 0–2 shipped in v6.0.0, v6.1.0 and v6.7.0. Phases 3–6 (Studio data and YouTube uploads, streamer pages, History, learning from views) have no date. |
| [Clip Intelligence, part 2: later](clip-intelligence-future.md) | — | Roadmap with shipped daily Results coverage and Studio report import marked through v6.6.4 |
| [Clipping in the background while gaming](background-clipping.md) | — | **Done (6.18.0 to 6.20.0).** Heavy work waits for a game, titles use a lighter Whisper, and Make titles while I play is optional. Native code wasn't needed: [docs/audits/gaming-2026-12-22.md](../audits/gaming-2026-12-22.md). Replaces the Rust/C++ draft of December 2026 |
| [A new look: big video, posters and one voice](fresh-look.md) | — | **Done (6.21.0 to 6.25.0)**, with mock-ups: colours, menu and Home, then Moments, then Exports and Schedule, then Results and the rest |
| [Making full use of the ledger](ledger-full-use.md) | #325 | Phase 1 built (6.52.2), the rest waits |
| [Results: bring the charts back into view](results-charts.md) | #327 | Someday: nothing built |

**Clip Intelligence** is split in two on purpose. Part 1 tracks the shipped ledger foundation and the planned matching, streamer pages, History tab, and learning from views. Its phase 5 carries out phases 3–5 of
[learning-from-views.md](learning-from-views.md), using that plan's thresholds. Part 2 keeps the larger ideas
(storylines, cross-stream events, opportunity rankings, compilations, Obsidian, questions in plain English) without
committing to them. Part 1 never builds anything only to prepare for part 2.

## Order

1. **#50, phases 1–3.** This pins today's hands-free behaviour with tests, then moves the chain (title →
   check → render → Discord → cleanup) into `src/autopilot.py`. It gives #49 one hook (`clip_titled`)
   instead of another hand-threaded callback.
2. **#49, phase 0 and phase 1.** Phase 0 checks with a script whether a local model writes clearly better
   titles at all. Phase 1 adds viewers' clip titles as title candidates (no model needed) and ships either way.
3. **#49, phases 2–3**, only if phase 0 says yes. This is the runtime (`src/llm.py`) and smarter titles, as a
   `clip_titled` step.
4. **#50, phases 4–6** and **#49, phases 4–6** in either order.

Line numbers in the plans are from Clip Radar 4.45.1 and will drift. The function names are what to search for.

## Changing how moments are ranked

From [ranking-eval.md](ranking-eval.md), phase 4. A pull request that changes how moments are found or cut
has to show it doesn't make that worse. That covers `engine.Analysis.combine`, `engine.pick_clips`,
`engine.smart_bounds`, `estimate` and `standout_bar`, the presets' weights in `detect.PRESETS`, or a signal
(`detect.enrich`, `audio_events`, `chatsignal`, emotes).

Run this on a corpus built from `scripts/ranking_corpus.txt`:

```
python scripts/eval_ranking.py score CORPUS --baseline main --out rank_out
```

Put the report's "Against `main`" table in the pull request. The report says whether the change passes.
It ships only if, against `main`:

- **weighted recall@10** doesn't drop by more than **0.02**,
- **no category's** weighted recall@10 drops by more than **0.05**. Only categories with at least 3 scored VODs
  are judged: with one or two, one moment changes the number that much. Today that leaves chatting, variety and IRL.
- **payoff kept** doesn't drop by more than **0.02**. One moment on one VOD moves it about 0.01, so "must not
  drop at all" would fail on noise.

The thresholds are `RULE_*` in `scripts/rankmetrics.py`; change them there and here together.

Also:

- **Look at the held-out VODs only when the change is otherwise ready.** Run `score --holdout --baseline main`
  once, and put that result in the pull request too, passing or not. If a change passes on the main VODs but not
  on the held-out ones, it was tuned to the main VODs.
- **Gains count only if they're bigger than the noise.** Across 19 VODs the spread is about ±0.2 per VOD, so
  read a change of a few hundredths in one metric as no change, not as a win.
- **The viewers' clips signal (`twitchclips`) is switched off while scoring**: it's the answer key. A change to it
  can't be scored this way. Show instead where the clips land against the VOD's own sound (as in the baseline's
  "Where a clip is in its VOD"), and that `score --baseline main` is unchanged.
- **This measures the moments viewers clipped on Twitch.** It isn't a measure of what does well on TikTok. A change
  made for TikTok reasons that costs recall can still be the right call, but the pull request says so and gives the
  numbers.
