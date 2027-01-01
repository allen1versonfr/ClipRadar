import type { PerfEstimate, PerfEstimateScore, PerfNeeded, PerfPost, PerfResults, PerfSnap } from '../../api/schemas'
import { fmtCount, viewsNote } from '../exports/postViews'

// 5.10.0 (docs/plans/learning-from-views.md, phase 2): what the Results screen says. Plain words, the account's own
// posts as the yardstick, and nothing that claims more than the numbers show.

export const SITE: Record<string, string> = { tiktok: 'TikTok', youtube: 'YouTube' }
export const SHORTS: Record<string, string> = { tiktok: 'TikTok', youtube: 'YouTube Shorts' }
export const MILESTONES = [['1h', '1 hour'], ['1d', '1 day'], ['3d', '3 days'], ['7d', '7 days']] as const
/** 6.73.0: every reading a post can have, for its table: 3, 6 and 12 hours are shown only when it has them */
export const READINGS = [['1h', '1 hour'], ['3h', '3 hours'], ['6h', '6 hours'], ['12h', '12 hours'], ['1d', '1 day'], ['3d', '3 days'], ['7d', '7 days']] as const
const CHECK_WORDS: Record<string, string> = { '1h': '1 hour', '3h': '3 hours', '6h': '6 hours', '12h': '12 hours', '1d': '1 day' }
const NEXT_CHECK: Record<string, string> = { '1h': '3 hours', '3h': '6 hours', '6h': '12 hours', '12h': '1 day' }

/** 6.73.0: "9.1k to 18k", a range of views as Results writes counts. */
export function range(e: { low: number; high: number }): string {
  const lo = fmtCount(e.low), hi = fmtCount(e.high)
  return lo === hi ? lo : `${lo} to ${hi}`
}

/** 6.73.0: the quiet line under a post's views while it's in its first week: "heading for 9.1k to 18k". */
export function headingFor(p: PerfPost): string {
  const e = p.estimate
  if (!e || e.final != null || ['gone', 'private', 'stopped'].includes(p.state)) return ''
  return `heading for ${range(e)}`
}

/** 6.73.0: what the detail says about the estimate, in two lines: the range, then how sure and what's next. */
export function estimateLines(e: PerfEstimate): { head: string; body: string } {
  const at = CHECK_WORDS[e.at] ?? e.at
  if (e.final != null) {
    const verdict = e.landed == null ? '' : e.landed ? ' It landed in the range.' : ` It ended ${e.final > e.high ? 'above' : 'below'} the range.`
    return { head: `Guessed ${range(e)} at ${at}`, body: `It got ${fmtCount(e.final)} at 7 days.${verdict}` }
  }
  const next = NEXT_CHECK[e.at]
  const sure = e.early ? ` An early guess: it's from ${e.n} posts, and gets surer with more.` : ''
  return {
    head: `${range(e)} at 7 days`,
    body: `Most likely about ${fmtCount(e.mid)}. Guessed at ${at}${next ? `; the range narrows at ${next}` : ', where it stops changing'}.${sure}`,
  }
}

/** 6.73.0: "At 6 hours, 24 of its last 30 guesses landed in the range, usually 22% off." */
export function scoreLine(s: PerfEstimateScore): string {
  return `At ${s.words}, ${s.landed} of its last ${s.guesses} guesses landed in the range; the middle one was usually ${Math.round(s.off * 100)}% off.`
}
const plural = (n: number, w: string, many = `${w}s`) => `${n} ${n === 1 ? w : many}`

export function postedAt(t: number | null | undefined): string {
  if (!t) return ''
  const d = new Date(t * 1000)
  return `${d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}, ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
}

export function ago(t: number | null | undefined, now = Date.now() / 1000): string {
  if (!t) return ''
  const s = Math.max(0, now - t)
  if (s < 90) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return plural(Math.round(s / 3600), 'hour') + ' ago'
  return plural(Math.round(s / 86400), 'day') + ' ago'
}

/** "71 posts · 1 link needed · checked 4 min ago" */
export function summary(r: PerfResults, now = Date.now() / 1000): string {
  return [plural(r.items.length, 'post'), r.needed.length ? plural(r.needed.length, 'link') + ' needed' : '',
    r.checked ? `checked ${ago(r.checked, now)}` : ''].filter(Boolean).join(' · ')
}

// ---------------------------------------------------------------- 5.31.0: how many posts went up each day

/** "2026-12-04": the day (on this PC's clock) a time falls on, or '' for none. */
export function dayOf(t: number | null | undefined): string {
  if (!t) return ''
  const d = new Date(t * 1000)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
/** How many posts went up on each day: each post counted (a clip on TikTok and on YouTube is 2 posts), and the
 *  ones still waiting for their link too. */
export function postsPerDay(r: Pick<PerfResults, 'items' | 'needed'>): Map<string, number> {
  const out = new Map<string, number>()
  for (const t of [...r.items.map(p => p.posted_at), ...r.needed.map(n => n.at)]) {
    const d = dayOf(t)
    if (d) out.set(d, (out.get(d) ?? 0) + 1)
  }
  return out
}
/** "Today", "Yesterday", or "Thu 3 Dec" for the heading over a day's posts. */
export function dayLabel(day: string, now = Date.now() / 1000): string {
  if (day === dayOf(now)) return 'Today'
  if (day === dayOf(now - 86400)) return 'Yesterday'
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y!, m! - 1, d!).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
}

// ---------------------------------------------------------------- 5.32.0: Total views and Views a day (on average)

/** Which posts Total views and Views a day on average add up, the buttons on Results: [days, label, what it means]. */
export const VIEW_SPANS: Array<[string, string, string]> = [
  ['7', '1 wk', 'The views of the posts that went up in the last 7 days, added up. Views a day on average is that over 7 days.'],
  ['14', '2 wks', 'The views of the posts that went up in the last 2 weeks, added up. Views a day on average is that over 14 days.'],
  ['21', '3 wks', 'The views of the posts that went up in the last 3 weeks, added up. Views a day on average is that over 21 days.'],
  ['30', '1 month', 'The views of the posts that went up in the last month (30 days), added up. Views a day on average is that over 30 days.'],
  ['90', '3 months', 'The views of the posts that went up in the last 3 months (90 days), added up. Views a day on average is that over 90 days.'],
  ['365', '1 year', 'The views of the posts that went up in the last year, added up. Views a day on average is that over 365 days.'],
  ['0', 'All time', 'The views of every post you have, added up. Views a day on average is that over the days since your first post.'],
]

/** The views a post has now: its latest reading (its 7-day one when that's all there is). */
export const viewsNow = (p: PerfPost) => p.views ?? p.v7 ?? null

export interface ViewTotals { total: number; tiktok: number; youtube: number; posts: number; days: number; perDay: number | null }

/** Total views and Views a day: the views the posts that went up in the last `span` days have now (0: every post),
 *  added up, and that over the days in the span. A span that goes back before your first post counts from that post,
 *  so a month picked a week after you started posting is over 7 days, not 30 (it would look 4 times too low). */
export function viewTotals(items: PerfPost[], span: number, now = Date.now() / 1000): ViewTotals {
  const firsts = items.map(p => p.posted_at).filter((t): t is number => !!t)
  const first = firsts.length ? Math.min(...firsts) : null
  const from = span ? now - span * 86400 : -Infinity
  const ps = items.filter(p => viewsNow(p) != null && (span ? !!p.posted_at && p.posted_at >= from : true))
  const sum = (pl?: string) => ps.filter(p => !pl || p.platform === pl).reduce((a, p) => a + viewsNow(p)!, 0)
  const total = sum()
  if (first == null) return { total, tiktok: sum('tiktok'), youtube: sum('youtube'), posts: ps.length, days: 0, perDay: null }
  const days = Math.max(1, (now - Math.max(from, first)) / 86400)
  return { total, tiktok: sum('tiktok'), youtube: sum('youtube'), posts: ps.length, days, perDay: total / days }
}

/** "over 7 days", "over 3 days, since your first post" */
export function daysLine(t: ViewTotals, span: number): string {
  if (!t.days) return 'no post dates yet'
  const n = Math.max(1, Math.round(t.days))
  return `over ${plural(n, 'day')}${!span || n < span ? ', since your first post' : ''}`
}

/** 6.25.0: the posts that went up in the last `span` days (0: every post, those with no date too). */
export const inSpan = (items: PerfPost[], span: number, now = Date.now() / 1000) =>
  span ? items.filter(p => !!p.posted_at && p.posted_at >= now - span * 86400) : items

const BEFORE: Record<number, string> = { 7: 'the week', 14: 'the 2 weeks', 21: 'the 3 weeks', 30: 'the month', 90: 'the 3 months', 365: 'the year' }
/** "42k more than the posts from the week before": this time's total against the same length of time just before it.
 *  Null for all time, and while your posts don't go back over all of that earlier time (it would be against a part). */
export function beforeLine(items: PerfPost[], span: number, now = Date.now() / 1000): string | null {
  const from = now - 2 * span * 86400, dated = items.filter(p => p.posted_at)
  if (!span || !BEFORE[span] || !dated.some(p => p.posted_at! <= from)) return null
  const sum = (ps: PerfPost[]) => ps.reduce((a, p) => a + (viewsNow(p) ?? 0), 0)
  const earlier = dated.filter(p => p.posted_at! >= from && p.posted_at! < now - span * 86400)
  if (!earlier.some(p => viewsNow(p) != null)) return null
  const diff = sum(inSpan(dated, span, now)) - sum(earlier)
  return diff ? `${fmtCount(Math.abs(diff))} ${diff > 0 ? 'more' : 'fewer'} than the posts from ${BEFORE[span]} before` : `The same as the posts from ${BEFORE[span]} before`
}

/** The line under a post's views: "7-day", "so far · 2 days", "first check at 13:02", "at 3 days" for a gone one. */
export function basis(p: PerfPost): string {
  if (p.views != null && p.milestone === '7d' && !['gone', 'private'].includes(p.state)) return '7-day'
  const note = viewsNote({ ...p, link: 'found', url: p.url, how: p.how } as never).text
  if (p.views != null && ['gone', 'private', 'stopped', 'unreadable'].includes(p.state)) {
    const at = MILESTONES.find(m => m[0] === p.milestone)?.[1]
    return at ? `at ${at}` : 'last read'
  }
  if (p.views != null) return `so far · ${note.replace(/ so far$/, '')}`
  return note.charAt(0).toLowerCase() + note.slice(1)
}

/** 5.26.0: which of your posts "your usual" is from, the buttons on Results: [days, label, what it means]. */
export const SPANS: Array<[string, string, string]> = [
  ['7', '1 wk', 'Your usual is the posts that reached 7 days old in the last week, and each post is compared with the ones that went up in the week before it. The most up to date, but if you post a few times a week there may be too few to go on.'],
  ['14', '2 wks', 'The posts from the last 2 weeks (that reached 7 days old in them). Each post is compared with the ones that went up in the 2 weeks before it.'],
  ['21', '3 wks', 'The posts from the last 3 weeks (that reached 7 days old in them). Each post is compared with the ones that went up in the 3 weeks before it.'],
  ['30', '1 month', 'The posts from the last month (that reached 7 days old in it). Each post is compared with the ones that went up in the month before it. Recent, and usually enough posts.'],
  ['0', 'All time', 'Every post you have, however old. Steadiest, but if your account has grown, old posts from when you were smaller pull your usual down.'],
]
const SPAN_WORDS: Record<number, string> = { 7: 'the last week', 14: 'the last 2 weeks', 21: 'the last 3 weeks', 30: 'the last month', 90: 'the last 3 months', 365: 'the last year' }
/** "the last month", "all time" */
export const spanWords = (span: number) => SPAN_WORDS[span] ?? 'all time'
/** "posts in the week before it", "all earlier posts": what a post was compared with. */
export const spanBefore = (span: number) => (span ? `posts that went up in ${spanWords(span).replace('the last ', 'the ')} before it` : 'all your earlier posts')

type Usual = { views?: number | null | undefined; low?: number | null | undefined; high?: number | null | undefined; n: number; at: string; need?: number; total?: number }
/** No usual only because the time picked is too short: there are enough older posts. */
export const tooShort = (u: Usual | undefined, span: number) => !!span && u?.views == null && u?.at === '7d' && (u.total ?? 0) >= (u.need ?? 5)
/** "900 – 4,000": where the middle half of your posts lands, or null while there's no usual. */
export function usualRange(u: Usual | undefined): string | null {
  if (u?.views == null) return null
  return u.low != null && u.high != null && u.low !== u.high ? `${fmtCount(u.low)} – ${fmtCount(u.high)}` : fmtCount(u.views)
}

/** The small line under a "Your usual" tile: what the range is from, or why there isn't one. */
export function usualLine(u: Usual | undefined, span: number): string {
  const when = span ? ` in ${spanWords(span)}` : ''
  if (u?.views == null) {
    if (tooShort(u, span)) return u!.n ? `only ${plural(u!.n, 'post')} reached 7 days old${when}: pick a longer range`
      : `no posts reached 7 days old${when}: pick a longer range`
    return 'needs 5 posts with a week of views, or 3 with a day'
  }
  const mid = `middle ${fmtCount(u.views)}`
  return u.at === '7d' ? `views at 7 days · ${mid} · from ${plural(u.n, 'post')}${when}`
    : `early: views at ${atWords(u.at)} · ${mid} · from ${plural(u.n, 'post')}, until 5 posts have a week`
}

/** Above / within / below your usual: past the middle half of the posts it was compared with, or in it. */
export function bandWord(pct: number): { word: string; tone: 'hi' | '' | 'lo' } {
  return pct > 75 ? { word: 'Above usual', tone: 'hi' } : pct < 25 ? { word: 'Below usual', tone: 'lo' } : { word: 'Normal', tone: '' }
}

/** The "Against your usual" column, or the post's state while there's nothing to compare yet. */
export function against(p: PerfPost): { text: string; tone: '' | 'warn' | 'lo'; pct: number | null } {
  // 5.28.0: what you (or Studio's list) said happened to it
  if (p.takedown?.verdict === 'removed') return { text: 'Taken down', tone: 'warn', pct: null }
  if (p.takedown?.verdict === 'restricted' && p.state !== 'gone') return { text: 'Held back', tone: 'warn', pct: null }
  if (p.takedown?.verdict === 'mine' && p.state === 'gone') return { text: 'You deleted it', tone: '', pct: null }
  if (p.state === 'gone') return { text: 'Post gone', tone: '', pct: null }
  if (p.state === 'private') return { text: 'Post is private', tone: '', pct: null }
  if (p.state === 'stopped') return { text: 'Not tracked', tone: '', pct: null }
  if (p.state === 'unreadable') return { text: "Couldn't read", tone: 'warn', pct: null }
  if (p.state === 'public_wait') return { text: 'Not public yet', tone: '', pct: null }
  if (p.pct != null) return { text: `Better than ${p.pct}%`, tone: p.pct < 50 ? 'lo' : '', pct: p.pct }
  if (p.few) return { text: 'Too few posts before it', tone: '', pct: null }
  if (p.v7 != null) return { text: 'Week done', tone: '', pct: null }
  return { text: p.views != null ? 'Collecting' : 'Waiting', tone: '', pct: null }
}

/** 5.28.0: the reasons a site gives for taking a post down, as the content check's kinds of flag (Results › Taken down). */
export const TAKEDOWN_WHY: Array<[string, string]> = [
  ['', "Didn't say"], ['slurs', 'Hate speech'], ['harassment', 'Harassment or self-harm'], ['violence', 'Violence'],
  ['sexual', 'Sexual'], ['drugs', 'Drugs'], ['gambling', 'Gambling'], ['dangerous', 'Dangerous acts'],
  ['eating', 'Disordered eating'], ['scams', 'Scam'], ['spam', 'Spam'], ['extremism', 'Hate groups'], ['personal', 'Personal info'],
  ['profanity', 'Swearing'],
]

/** 5.28.0: the sentence about a post that was taken down, held back or deleted, in Results. */
export function takedownLine(p: PerfPost, site: string): string {
  const t = p.takedown
  if (!t) return ''
  const by = t.how === 'studio' ? `${site} Studio's list says so` : 'you said so'
  const why = TAKEDOWN_WHY.find(([k]) => k && k === t.why)?.[1]
  if (t.verdict === 'removed') return `${site} took this post down${why ? ` (${why.toLowerCase()})` : ''}: ${by}. The content check learns from what it said.`
  if (t.verdict === 'restricted') return `${site} is holding this post back (not on For You, or 18+ only): ${by}. The content check learns from what it said.`
  return "You deleted this post yourself, so it isn't learned from."
}

/** Why a link is needed, said for what happened. */
export function whyNeeded(n: PerfNeeded): string {
  const site = SITE[n.platform]
  switch (n.why) {
    case 'no_link_read': return n.platform === 'tiktok'
      ? 'TikTok said it was posted, but Clip Radar couldn’t read the link from TikTok Studio.'
      : 'Clip Radar uploaded it, but couldn’t read its link from YouTube Studio.'
    default: return `You finished this one in ${site === 'TikTok' ? 'TikTok Studio' : 'YouTube Studio'} yourself, so Clip Radar didn’t see the post go up.`
  }
}

/** What the search on the profile found, in a sentence (or why it hasn't looked). */
export function searchNote(n: PerfNeeded, account: string): string {
  if (n.candidates.length) return `These posts${account ? ` on ${account}` : ''} went up around then:`
  if (!n.tries) return n.platform === 'tiktok'
    ? 'Clip Radar looks for it on your TikTok profile about 30 minutes after it was handed over, then a few more times over 2 days.'
    : 'Clip Radar looks for it on your channel’s Shorts about 30 minutes after it was handed over, then a few more times over 2 days.'
  if (n.tries >= 5) return 'Clip Radar looked on your profile for 2 days and didn’t find it. Paste the link if you posted it.'
  return 'Nothing that matches yet. Clip Radar looks again later.'
}

/** "At the pace you post (about 4 a week) that's around mid-January." */
export function etaText(r: PerfResults): string {
  const e = r.progress.eta
  if (!e) return ''
  const d = new Date(e * 1000)
  const part = d.getDate() <= 10 ? 'early' : d.getDate() <= 20 ? 'mid' : 'late'
  return `At the pace you post (about ${Math.round(r.progress.per_week)} a week) that's around ${part}-${d.toLocaleDateString('en-GB', { month: 'long' })}.`
}

/** A YouTube video, not a clip: compared with your others (performance._long_video) */
export const isVideo = (p: { kind?: string | undefined; platform: string }) => p.kind === 'vod' || (p.kind === 'compilation' && p.platform === 'youtube')

/** "Your usual" for a platform: the account with the most posts there (or the one picked). */
export function usualFor(r: PerfResults, platform: string, account: string, vod = false) {
  const key = vod ? `${account}/vod` : account
  const rows = r.usual.filter(u => u.platform === platform && (u.kind === 'vod') === vod && (!account || u.key === key))
  return rows.sort((a, b) => b.n - a.n)[0]
}

/** The y scale of a post's first-week chart: a round top above its views and the usual line. */
export function niceMax(v: number): number {
  if (v <= 0) return 10
  const p = 10 ** Math.floor(Math.log10(v))
  const m = [1, 1.5, 2, 3, 5, 7.5, 10].find(x => x * p >= v)!
  return m * p
}

export function chartLabel(snaps: PerfSnap[], usual: number | null | undefined): string {
  const parts = MILESTONES.map(([m, w]) => {
    const s = snaps.find(x => x.m === m)
    return s?.views != null ? `${fmtCount(s.views)} after ${w}` : ''
  }).filter(Boolean)
  return `Views in the first week: ${parts.join(', ') || 'none read yet'}.${usual != null ? ` Your usual at 7 days is ${fmtCount(usual)}.` : ''}`
}

/** One clip in the Results list (5.14.0): its post on each platform it went to. `key` names the row. */
export interface PostGroup { key: string; posts: PerfPost[] }

/** The posts as Results lists them: one row per clip, so a clip posted on TikTok and as a YouTube Short shows both
 *  counts side by side. A post's clip is `p.item` (the Exports item it came from; '' for a post Clip Radar knows
 *  only by its link). Rows keep the order the server sent the posts in. */
export function groupPosts(items: PerfPost[]): PostGroup[] {
  const out = new Map<string, PostGroup>()            // a Map keeps the order clips first show up in
  for (const p of items) {
    const k = p.item ? `item:${p.item}` : `post:${p.key}`
    const g = out.get(k) ?? { key: k, posts: [] }
    g.posts.push(p)
    out.set(k, g)
  }
  for (const g of out.values()) g.posts.sort((a, b) => Number(a.platform !== 'tiktok') - Number(b.platform !== 'tiktok'))
  return [...out.values()]
}

/** A clip's views on every platform it went to, added up; null while none are read. */
export function groupViews(g: PostGroup): number | null {
  const vs = g.posts.map(viewsNow).filter((v): v is number => v != null)
  return vs.length ? vs.reduce((a, v) => a + v, 0) : null
}
/** 6.25.0: best first; the ones with no views yet last, newest first as they came. */
export const bestFirst = (groups: PostGroup[]) => [...groups].sort((a, b) => (groupViews(b) ?? -1) - (groupViews(a) ?? -1))

// ---------------------------------------------------------------- 5.16.0: early reads, Studio, and the charts

const EARLY_AT: Record<string, string> = { '1h': '1 hour', '1d': '1 day', '3d': '3 days', '7d': '7 days' }
/** "1 day" for a milestone name. */
export const atWords = (m: string) => EARLY_AT[m] ?? m

/** Why a link is needed (5.16.0's two new reasons). */
export function whyExtra(why: string, platform: string): string {
  const studio = platform === 'tiktok' ? 'TikTok Studio' : 'YouTube Studio'
  if (why === 'wrong_post') return `The link read from ${studio} was for an older post with a similar caption, so it was dropped.`
  if (why === 'before_links') return `Sent to ${studio} before Clip Radar kept the links to posts.`
  return ''
}

/** What a Find links in Studio run says when it's done. */
/** 'Mar 2024' for a time in seconds. */
export const monthYear = (t: number) => new Date(t * 1000).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })

/** What Find links in Studio did: "Read 900 posts, back to Mar 2024: 2 links found, 898 older posts added." 5.24.0: how far
 *  back it got, and, when it stopped before the end of the list, that it did and why, so it never looks complete. */
export function studioResult(r: { linked: number; offered: number; added: number; read: number; oldest?: number | null | undefined;
  complete?: boolean | undefined; stopped?: string | undefined; most?: number | null | undefined; minutes?: number | null | undefined }, site: string): string {
  if (!r.read) return `No posts showed in ${site}'s list. Are you signed in to the right account?`
  const parts = [r.linked ? plural(r.linked, 'link') + ' found' : '', r.offered ? plural(r.offered, 'clip') + ' to pick a post for' : '',
    r.added ? plural(r.added, 'older post') + ' added' : ''].filter(Boolean)
  const back = r.oldest ? `, back to ${monthYear(r.oldest)}` : ''
  const said = `Read ${plural(r.read, 'post')}${back}: ${parts.join(', ') || 'nothing new'}.`
  if (r.complete !== false) return said
  const before = r.oldest ? `Posts from before ${monthYear(r.oldest)} weren't read` : 'Older posts weren\'t read'
  const why = r.stopped === 'cap' ? `it reads at most ${r.most ?? 3000} posts`
    : r.stopped === 'time' ? `it ran out of time (${r.minutes ?? 20} minutes)`
      : `${site}'s list stopped loading more`
  return `${said} It stopped before the end of the list: ${why}. ${before}${r.stopped === 'stuck' ? '; try again later' : ''}.`
}

/** The best number a post has: its 7-day (or older post's) views, else its latest reading. */
export const bestViews = (p: PerfPost) => p.v7 ?? p.views ?? null

const median = (xs: number[]) => {
  if (!xs.length) return null
  const s = [...xs].sort((a, b) => a - b), m = s.length >> 1
  return s.length % 2 ? s[m]! : (s[m - 1]! + s[m]!) / 2
}

/** How views build up in a post's first week: the middle of your posts' views at each check, per platform (a check
 *  needs 2 posts to show). Older posts from Studio have no first-week checks, so they don't count. */
export function buildUp(items: PerfPost[]): Array<{ platform: string; pts: Array<{ m: string; views: number; n: number }> }> {
  return (['tiktok', 'youtube'] as const).map(platform => ({
    platform,
    pts: MILESTONES.map(([m]) => {
      const vals = items.filter(p => p.platform === platform && !p.old)
        .map(p => p.snaps.find(s => s.m === m)?.views).filter((v): v is number => v != null)
      return { m, views: median(vals) ?? 0, n: vals.length }
    }).filter(x => x.n >= 2),
  })).filter(s => s.pts.length > 0)
}

const LENGTHS: Array<[number, number, string]> = [[0, 20, 'Under 20 s'], [20, 40, '20 to 40 s'], [40, 1e9, '40 s and over']]

/** What did better: the middle "better than N%" of posts by where the title came from, length and what the moment
 *  had. A group needs 3 compared posts; at most 8 rows, the clearest first. */
export function whatWorked(items: PerfPost[], least = 3): Array<{ label: string; pct: number; n: number; early: number }> {
  const groups = new Map<string, PerfPost[]>()
  const add = (k: string, p: PerfPost) => groups.set(k, [...(groups.get(k) ?? []), p])
  for (const p of items) {
    if (p.pct == null) continue
    if (p.title_kind) add(`Title: ${p.title_kind}`, p)
    if (p.length != null) add(`Length: ${LENGTHS.find(([a, b]) => p.length! >= a && p.length! < b)![2]}`, p)
    for (const s of p.signals) add(`Had: ${s}`, p)
  }
  return [...groups.entries()].filter(([, ps]) => ps.length >= least)
    .map(([label, ps]) => ({ label, pct: Math.round(median(ps.map(p => p.pct!))!), n: ps.length, early: ps.filter(p => p.early).length }))
    .sort((a, b) => Math.abs(b.pct - 50) - Math.abs(a.pct - 50)).slice(0, 8)
}

/** 5.20.0: the views axis: 0 and round steps (1, 2, 2.5 or 5 times a power of ten) up to at least top, 3 to 5 lines. */
export function niceTicks(top: number, want = 4): number[] {
  const max = Math.max(top, 10)
  const raw = max / want, p = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw)!
  const out = [0]
  while (out.at(-1)! < max) out.push(Math.round((out.at(-1)! + step) * 1e6) / 1e6)
  return out
}

/** The top of the views-per-post chart: everything fits, unless one or two posts are far above the rest (a viral
 *  post), then those sit on the top line with their count and the rest get the room. capped says so. */
export function viewsCap(values: number[], usual: number[] = []): { top: number; capped: boolean } {
  const s = [...values].sort((a, b) => a - b)
  const max = Math.max(1, s.at(-1) ?? 1, ...usual)
  if (s.length >= 8) {
    // the posts above the 95th (90th for a few posts) are the ones that may sit on the top line
    const hi = Math.max(s[Math.floor((s.length >= 20 ? 0.95 : 0.9) * (s.length - 1))]!, ...usual)
    // only those far above it (2.5 times) sit on the top line; everything else fits under it
    if (max > 2.5 * hi) return { top: Math.max(...s.filter(v => v <= 2.5 * hi), ...usual) * 1.05, capped: true }
  }
  return { top: max * 1.05, capped: false }
}

/** Dates along the bottom of a chart from t0 to t1 (seconds), at most n: the 1st of each month for a long span, Mondays
 *  for a few weeks, days for a short one, thinned evenly. */
export function dateTicks(t0: number, t1: number, n: number): number[] {
  const days = (t1 - t0) / 86400
  const out: number[] = []
  const d = new Date(t0 * 1000)
  d.setHours(0, 0, 0, 0)
  if (days >= 60) {
    d.setDate(1)
    if (d.getTime() / 1000 < t0) d.setMonth(d.getMonth() + 1)
    while (d.getTime() / 1000 <= t1) { out.push(d.getTime() / 1000); d.setMonth(d.getMonth() + 1) }
  } else {
    const step = days >= 10 ? 7 : 1
    if (step === 7) d.setDate(d.getDate() + ((8 - d.getDay()) % 7))       // the next Monday
    if (d.getTime() / 1000 < t0) d.setDate(d.getDate() + step)
    while (d.getTime() / 1000 <= t1) { out.push(d.getTime() / 1000); d.setDate(d.getDate() + step) }
  }
  if (out.length <= n) return out.length ? out : [t0, t1]
  const k = Math.ceil(out.length / n)
  return out.filter((_, i) => i % k === 0)
}

export interface Period { start: number; label: string; tiktok: number; youtube: number; posts: number; partial: boolean }

/** 5.20.0: views by the week the posts went up (by the month past half a year), from the first post to now: the best
 *  number each post has, TikTok and YouTube apart. Weeks start on Monday; a week with no posts is 0. */
export function periods(items: PerfPost[], now = Date.now() / 1000): { unit: 'week' | 'month'; rows: Period[] } {
  const ps = items.filter(p => p.posted_at && bestViews(p) != null)
  if (!ps.length) return { unit: 'week', rows: [] }
  const first = Math.min(...ps.map(p => p.posted_at!))
  const end = Math.max(now, ...ps.map(p => p.posted_at!))
  const unit = end - first > 182 * 86400 ? 'month' : 'week'
  const d = new Date(first * 1000)
  d.setHours(0, 0, 0, 0)
  if (unit === 'month') d.setDate(1)
  else d.setDate(d.getDate() - ((d.getDay() + 6) % 7))
  const years = new Date(first * 1000).getFullYear() !== new Date(end * 1000).getFullYear()
  const rows: Period[] = []
  while (d.getTime() / 1000 <= end) {
    const start = d.getTime() / 1000
    if (unit === 'month') d.setMonth(d.getMonth() + 1)
    else d.setDate(d.getDate() + 7)
    const stop = d.getTime() / 1000
    const label = unit === 'month'
      ? new Date(start * 1000).toLocaleDateString('en-GB', years ? { month: 'short', year: '2-digit' } : { month: 'short' })
      : new Date(start * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
    const inP = ps.filter(p => p.posted_at! >= start && p.posted_at! < stop)
    const sum = (pl: string) => inP.filter(p => p.platform === pl).reduce((a, p) => a + bestViews(p)!, 0)
    rows.push({ start, label, tiktok: sum('tiktok'), youtube: sum('youtube'), posts: inP.length, partial: stop > now })
  }
  return { unit, rows }
}

/** 5.20.0: a What did better row in a sentence: "clips under 20 s", "titles from a line said on stream". */
export function leadText(label: string): string {
  const [kind, rest = ''] = label.split(/: (.*)/s)
  const r = rest.charAt(0).toLowerCase() + rest.slice(1)
  if (kind === 'Length') return /^\d/.test(rest) && !/over/.test(rest) ? `clips ${r} long` : `clips ${r}`
  if (kind === 'Title') return /^your own/i.test(rest) ? 'your own titles' : `titles from ${r.replace(/ title$/, ' titles')}`
  if (kind === 'Had') return `moments with ${r}`
  return label
}

/** 5.40.0: a site that refused view checks a few times in a row is left alone for a while (performance._site_result).
 *  Settings › Views said so; Results, where the numbers stop moving, didn't. One line per paused site, or "". */
export function pausedLine(paused: Record<string, number> | undefined, now: number = Date.now() / 1000): string {
  const at = (t: number) => {
    const d = new Date(t * 1000)
    const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    return dayOf(t) === dayOf(now) ? time : `${d.toLocaleDateString([], { weekday: 'short' })} ${time}`
  }
  return Object.entries(paused ?? {}).filter(([, t]) => t > now).sort((a, b) => a[1] - b[1])
    .map(([s, t]) => `${SITE[s] ?? s} turned away too many view checks, so its numbers are paused until ${at(t)}. Clip Radar picks them up again on its own.`)
    .join(' ')
}

/** 6.8.0: Find YT video links in YouTube Studio: what it read, and what it did with the long-form uploads. */
export function videosResult(r: { linked: number; offered: number; read: number; waiting?: number | null | undefined;
  complete?: boolean | undefined }): string {
  if (!r.read) return "No videos showed in YouTube Studio's Videos list. Are you signed in to the right channel?"
  const read = `Read ${plural(r.read, 'video')}`
  if (!r.waiting) return `${read}. No Export VOD or Segments upload was waiting for its link.`
  const parts = [r.linked ? `${plural(r.linked, 'upload')} linked` : '',
    r.offered ? `${plural(r.offered, 'upload')} to pick a video for` : ''].filter(Boolean)
  const left = r.waiting - r.linked - r.offered
  return `${read}: ${parts.join(', ') || 'no match for your uploads'}${left > 0 && parts.length ? `, ${left} not found` : ''}.`
    + (r.complete === false ? ' It stopped before the end of the list.' : '')
}

/** What each TikTok or YouTube Studio report is called, as Studio names it. */
export const REPORT_NAMES: Record<string, string> = {
  overview: 'Overview', viewers: 'Viewers', followers: 'Followers', gender: 'Follower gender',
  territories: 'Top territories', activity: 'Follower activity', content: 'Content', youtube: 'daily totals',
}

/** 6.9.0: one file of a several-file import, as the result lists it: "Overview: 365 days", "Content: 15 posts",
 *  "Followers, Follower gender, Top territories and Follower activity", "notes.txt: <why it was refused>", "<name>: the same file as <other>, read once". */
export function fileSaid(f: { name: string; found: string[]; days: number; account_days: number; posts: number;
  error: string; same_as: string }): string {
  if (f.error) return `${f.name}: ${f.error}`
  if (f.same_as) return `${f.name}: the same file as ${f.same_as}, read once`
  const what = listWords(f.found.map(k => REPORT_NAMES[k] ?? k)) || f.name
  if (f.found.includes('content')) return `${what}: ${f.posts} post${f.posts === 1 ? '' : 's'}`
  const days = Math.max(f.days, f.account_days)
  return days ? `${what}: ${days} day${days === 1 ? '' : 's'}` : what
}

/** '16 Dec 2026' for '2026-12-16'. */
export function shortDay(day: string): string {
  const [y, m, d] = day.split('-').map(Number)
  if (!y || !m || !d) return day
  return new Date(y, m - 1, d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

const listWords = (xs: string[]) => xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`

/** 6.8.0: what an imported Studio download added, in one or two sentences. */
export function reportImported(r: { found: string[]; skipped: string[]; days: number; account_days: number; first: string;
  through: string; posts: number; matched: number; added: number; other: number; exported: string }): string {
  const names = listWords(r.found.map(k => REPORT_NAMES[k] ?? k))
  const out: string[] = []
  const days = Math.max(r.days, r.account_days)
  if (days) out.push(`${plural(days, 'day')} of account figures, ${shortDay(r.first)} to ${shortDay(r.through)}`)
  if (r.found.some(k => ['gender', 'territories', 'activity'].includes(k))) out.push('your audience')
  if (r.posts) {
    const how = [r.matched ? `${r.matched} already in Results` : '', r.added ? `${r.added} added` : '',
      r.other ? `${r.other} on another account, left out` : ''].filter(Boolean).join(', ')
    out.push(`totals for ${plural(r.posts, 'post')} as of ${shortDay(r.exported)} (${how})`)
  }
  let said = `Imported ${names}: ${listWords(out)}.`
  if (r.posts) said += " TikTok's Content report lists your top posts, not every post."
  if (r.skipped.length) said += ` Not read: ${r.skipped.join(', ')}.`
  return said
}

/** Where "your usual at 7 days" goes on a post's chart: beside the dashed line, on the first side the post's own line and
 *  its number don't run through. Chart units: the words are about 145 wide and 12 tall, the drawing is 34 to 282 by 0 to 110. */
export function usualLabelAt(pts: Array<{ x: number; y: number }>, usualY: number): { x: number; y: number } {
  const last = pts.at(-1)
  const lineAt = (x: number) => {
    const i = pts.findIndex(p => p.x >= x)
    if (i < 0 || (i === 0 && pts[0]!.x > x)) return null
    const b = pts[i]!, a = pts[i - 1] ?? b
    return b.x === a.x ? b.y : a.y + (b.y - a.y) * (x - a.x) / (b.x - a.x)
  }
  const spots = [{ x: 38, y: usualY - 4 }, { x: 280, y: usualY - 4 }, { x: 38, y: usualY + 12 }, { x: 280, y: usualY + 12 }]
    .filter(s => s.y <= 108 && s.y >= 10)
  const clear = (s: { x: number; y: number }) => {
    const left = s.x > 150 ? s.x - 145 : s.x, right = left + 145
    for (let x = left; x <= right; x += 3) {
      const v = lineAt(x)
      if (v != null && v > s.y - 14 && v < s.y + 6) return false
    }
    const end = Math.min(262, last?.x ?? 0)          // the last reading's number, ending here, 8 above its dot
    return !last || right < end - 32 || left > end || Math.abs(last.y - 8 - s.y) > 11
  }
  return spots.find(clear) ?? spots[0] ?? { x: 38, y: usualY - 4 }
}
