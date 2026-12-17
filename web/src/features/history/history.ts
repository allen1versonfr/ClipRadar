import type { HistoryFilters, HistoryRow } from '../../api/schemas'
import { fmtCount } from '../exports/postViews'

/** A moment's stages, in the order it goes through them. Skipped is an ending, so it's last. */
export const STAGES: Array<[string, string, string]> = [
  ['found', 'Found', 'Found and not kept or skipped yet.'],
  ['kept', 'Kept', 'Kept, but not rendered yet.'],
  ['rendered', 'Rendered', 'Rendered, never posted.'],
  ['posted', 'Posted', 'Posted, and its first week isn’t measured yet.'],
  ['tracked', 'Tracked', 'Posted, with its week of views measured, so it counts against your usual.'],
  ['skipped', 'Skipped', 'You skipped it.'],
]
export const STAGE_WORD: Record<string, string> = Object.fromEntries(STAGES.map(([v, l]) => [v, l]))

export const SORTS: Array<[string, string, string]> = [
  ['new', 'Newest', 'The newest streams first, and in a stream, in the order things happened.'],
  ['best', 'Best', 'Posted moments by their best post against your usual first, then the rest by their score out of 100.'],
]

export const EMPTY: HistoryFilters = { q: '', stages: [], streamer: '', game: '', account: '', label: '', since: '', until: '', sort: 'new', special: '' }

/** The filters as the server reads them: only the ones that are set. */
export function queryString(f: HistoryFilters, extra: Record<string, string | number> = {}): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(f)) {
    const s = Array.isArray(v) ? v.join(',') : String(v ?? '')
    if (s && !(k === 'sort' && s === 'new')) p.set(k, s)
  }
  for (const [k, v] of Object.entries(extra)) p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

/** An API path with the filters added: withFilters('/api/history', f). The path stays a whole string, so the API
 *  contract check (scripts/api_routes.py) reads it. */
export const withFilters = (path: string, f: HistoryFilters, extra: Record<string, string | number> = {}) => path + queryString(f, extra)

/** Two sets of filters ask the same question (the order stages were ticked in doesn't matter). */
export function sameFilters(a: HistoryFilters, b: HistoryFilters): boolean {
  const norm = (f: HistoryFilters) => JSON.stringify({ ...EMPTY, ...f, stages: [...(f.stages ?? [])].sort() }, Object.keys(EMPTY).sort())
  return norm(a) === norm(b)
}

export const isEmpty = (f: HistoryFilters) => sameFilters({ ...f, sort: 'new' }, EMPTY)

/** What a row's number is: better than N% when it was posted, its score out of 100 when it wasn't (the row says
 *  which, plan Phase 5). */
export function bestWords(b: HistoryRow['best']): { main: string; sub: string; tone: '' | 'hi' | 'lo'; score?: number } {
  if (b.by === 'pct' && b.pct != null) {
    return { main: `Better than ${b.pct}%`, sub: b.views != null ? `${fmtCount(b.views)} views` : '',
      tone: b.pct > 75 ? 'hi' : b.pct < 25 ? 'lo' : '' }
  }
  if (b.by === 'views') return { main: b.views != null ? `${fmtCount(b.views)} views` : 'Posted', sub: 'Not compared yet', tone: '' }
  if (b.score != null) return { main: `Score ${b.score}`, sub: 'Not posted', tone: '', score: b.score }
  return { main: '', sub: 'Not posted', tone: '' }
}

/** "1:02:03" or "4:05" */
export function clock(s: number | null | undefined): string {
  if (s == null || !Number.isFinite(s)) return ''
  const t = Math.max(0, Math.floor(s)), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${m}:${String(sec).padStart(2, '0')}`
}

export const SITE_WORD: Record<string, string> = { tiktok: 'TikTok', youtube: 'YouTube', twitch: 'Twitch', kick: 'Kick', x: 'X' }

/** "Open at 1:02:03 on Twitch", for the source link of a moment. */
export function sourceWords(r: HistoryRow): string {
  const at = r.start ?? r.peak
  const site = SITE_WORD[r.stream.platform] ?? (r.stream.platform ? r.stream.platform : 'the source')
  return `Open at ${clock(at)} on ${site}`
}

/** The §6 coverage line: "1,629 posts: 679 linked to a moment, 745 to a streamer only, 205 not yet". */
export function coverageLine(c: { posts?: number; moment?: number; streamer_only?: number; none?: number }): string {
  if (!c.posts) return ''
  const n = (x: number | undefined) => (x ?? 0).toLocaleString()
  return `${n(c.posts)} posts: ${n(c.moment)} linked to a moment, ${n(c.streamer_only)} to a streamer only, ${n(c.none)} not yet`
}

/** "3 Dec 2026" */
export function dayOf(t: number | null | undefined): string {
  if (!t) return ''
  return new Date(t * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** The family in one line: "2 versions · 1 post". */
export function familyWords(r: HistoryRow): string {
  const v = r.versions.length, p = r.posts.length
  return [v ? `${v} version${v === 1 ? '' : 's'}` : '', p ? `${p} post${p === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ')
}
