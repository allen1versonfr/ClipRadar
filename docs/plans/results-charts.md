# Results: bring the charts back into view

**Status:** dropped on 2026-12-31 (issue 327, not planned). Nothing built. Checked against 6.48.0 on 2026-12-28.

**In short:** no chart was ever removed from Results. 6.25.0 moved them from above the list of posts to the bottom of the page,
where they're easy to take for gone. The code, the data and the tests are all still there, so this is a layout change, not new
charts.

## What Results has had

| Chart | Since | Now |
|---|---|---|
| A post's first week, in the panel on the right | 5.10.0 | Still beside the list |
| Views on each post (first called "Views by the day they went up") | 5.16.0 | Bottom of the page |
| How views build up | 5.16.0 | Bottom of the page |
| What did better | 5.16.0 | Bottom of the page |
| Views each week (or month) | 5.20.0 | Bottom of the page |
| Posts and views by day | 6.6.x (#236) | Bottom of the page |
| When your posts did best | 6.12.0 | Bottom of the page |

What changed on the way:

- **5.20.0** redrew them at the size they're shown, and swapped the log scale for an ordinary one.
- **6.25.0** (#286, [fresh-look.md](fresh-look.md) §6) made one very big number and the posts from best to worst lead the page.
  That plan says the charts "stay, under the list". Nobody decided to drop them.

## Why they look gone

Measured in a 1366 × 860 window, on a copy of a real account's numbers, with the list at its first ten posts:

- **Charts and patterns** starts about 2,000 px down, and the first chart about 2,300 px down: more than two and a half screens.
- Above it are the list, **Posts missing?**, **Your usual from** and six tiles. **Show more** pushes it further down.
- Nothing at the top of the page says there are charts.
- All of them drew without errors, so nothing is broken.

There are also three separate time pickers: **Views from** at the top, **Posted in** beside the charts, and a date on the daily chart.

## The plan (one pull request each)

### 1. A Posts / Charts switch at the top
- A `Seg` in the Results header: **Posts** (today's page, without the charts) and **Charts**. The choice is remembered with
  `setPref`, as the other Results choices are.
- **Charts** holds the big number, What's working, and the six page charts from `Charts.tsx` and `Learned.tsx`, unchanged. The post panel stays on
  the right, so clicking a mark still opens that post.
- **Views from** sets the time for the charts too, and **Posted in** goes. The daily chart keeps its own date.
- **Done when** the first chart shows without scrolling at 1366 × 860, no chart is missing, and `tests/test_web_results.py`
  checks both.

### 2. One small chart on Posts (only if step 1 isn't enough)
- **Posts and views by day**, short, between the big number and the list. Clicking it opens **Charts**.
- The number still leads: `DESIGN.md` allows one focal point per screen.
- **Done when** at least the first post in the list still shows without scrolling at 1366 × 860.

### 3. Tidy the charts
- The TikTok Studio reports panel takes a third of the row and leaves the rest empty. Give it a neighbour or the full width.
- Marks on **Views on each post** can only be clicked with a mouse. Make them work from the keyboard.
- Give **Views on each post**, **Views each week** and **How views build up** a "Show as table", as **When your posts did best** has.

## Decide before starting

- **A switch, or charts back above the list?** The switch is recommended: it keeps the 6.25.0 page and is one click. Moving them back
  up is less work, but pushes the posts about 2,600 px down.

## Left out

- New kinds of charts, and a chart library: today's are plain SVG and cover what's collected.
- Bringing back the log scale: 5.20.0 dropped it because it was hard to read.
- Changes to the server: everything the charts need is already sent.

## Risks

- Someone used to scrolling down for the charts won't find them there. Say so in the changelog.
- Drawing all the charts takes work on an account with many posts. Draw them only while **Charts** is open.
