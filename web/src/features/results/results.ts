import type { PerfNeeded, PerfPost, PerfResults, PerfSnap } from '../../api/schemas'
import { fmtCount, viewsNote } from '../exports/postViews'

// 5.10.0 (docs/plans/learning-from-views.md, phase 2): what the Results screen says. Plain words, the account's own
// posts as the yardstick, and nothing that claims more than the numbers show.

export const SITE: Record<string, string> = { tiktok: 'TikTok', youtube: 'YouTube' }
export const SHORTS: Record<string, string> = { tiktok: 'TikTok', youtube: 'YouTube Shorts' }
export const MILESTONES = [['1h', '1 hour'], ['1d', '1 day'], ['3d', '3 days'], ['7d', '7 days']] as const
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

/** The "Against your usual" column, or the post's state while there's nothing to compare yet. */
export function against(p: PerfPost): { text: string; tone: '' | 'warn' | 'lo'; pct: number | null } {
  if (p.state === 'gone') return { text: 'Post gone', tone: '', pct: null }
  if (p.state === 'private') return { text: 'Post is private', tone: '', pct: null }
  if (p.state === 'stopped') return { text: 'Not tracked', tone: '', pct: null }
  if (p.state === 'unreadable') return { text: "Couldn't read", tone: 'warn', pct: null }
  if (p.state === 'public_wait') return { text: 'Not public yet', tone: '', pct: null }
  if (p.pct != null) return { text: `Better than ${p.pct}%`, tone: p.pct < 50 ? 'lo' : '', pct: p.pct }
  if (p.v7 != null) return { text: 'Week done', tone: '', pct: null }
  return { text: p.views != null ? 'Collecting' : 'Waiting', tone: '', pct: null }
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

/** "Your usual" for a platform: the account with the most posts there (or the one picked). */
export function usualFor(r: PerfResults, platform: string, account: string) {
  const rows = r.usual.filter(u => u.platform === platform && (!account || u.key === account))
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

// ---------------------------------------------------------------- 5.16.0: early reads, Studio, and the charts

const EARLY_AT: Record<string, string> = { '1d': '1 day', '3d': '3 days', '7d': '7 days' }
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
export function studioResult(r: { linked: number; offered: number; added: number; read: number }, site: string): string {
  if (!r.read) return `No posts showed in ${site}'s list. Are you signed in to the right account?`
  const parts = [r.linked ? plural(r.linked, 'link') + ' found' : '', r.offered ? plural(r.offered, 'clip') + ' to pick a post for' : '',
    r.added ? plural(r.added, 'older post') + ' added' : ''].filter(Boolean)
  return `Read ${plural(r.read, 'post')}: ${parts.join(', ') || 'nothing new'}.`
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

/** Ticks of a log-scale views axis up to top: 1, 10, 100, 1K… (at least 10). */
export function logTicks(top: number): number[] {
  const out = [1]
  while (out[out.length - 1]! < Math.max(10, top)) out.push(out[out.length - 1]! * 10)
  return out
}
