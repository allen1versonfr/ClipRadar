import type { Agreement, StreamerRow } from '../../api/schemas'

export const SITE_NAME: Record<string, string> = { tiktok: 'TikTok', youtube: 'YouTube' }

/** The statuses, in the order Status sorts them: furthest along first, declined before nobody asked yet. */
export const STATUS_ORDER = ['approved', 'replied', 'contacted', 'declined', '']
export const STATUS_WORD: Record<string, string> = {
  '': 'Not contacted', contacted: 'Contacted', replied: 'Replied', approved: 'Approved', declined: 'Declined',
}

export type SortBy = 'posts' | 'status' | 'pct' | 'name'

/** The list in the order picked. Ties fall back to most posts, then the name, so the order never jumps. */
export function sortRows(rows: StreamerRow[], by: SortBy): StreamerRow[] {
  const posts = (a: StreamerRow, b: StreamerRow) => b.posts - a.posts || b.moments - a.moments || a.name.localeCompare(b.name)
  const out = [...rows]
  if (by === 'name') return out.sort((a, b) => (a.display || a.name).localeCompare(b.display || b.name))
  if (by === 'status') return out.sort((a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || posts(a, b))
  if (by === 'pct') return out.sort((a, b) => (b.median_pct ?? -1) - (a.median_pct ?? -1) || posts(a, b))
  return out.sort(posts)
}

export const pctWords = (n: number | null | undefined) => (n == null ? '' : `Better than ${n}%`)

/** "TikTok, YouTube · @me only", for an agreement's line. */
export function agreementCovers(a: Agreement, accounts: Array<{ key: string; name: string }>): string {
  const where = a.platforms.map(p => SITE_NAME[p] ?? p).join(', ') || 'No platform'
  const who = a.accounts.length ? a.accounts.map(k => accounts.find(x => x.key === k)?.name || k).join(', ') : 'all your accounts'
  return `${where} · ${who}`
}

/** "2 Dec 2026" for a Unix time, or for '2026-12-02'. */
export function dayWords(t: number | string): string {
  const d = typeof t === 'number' ? new Date(t * 1000) : new Date(`${t}T12:00:00`)
  if (Number.isNaN(d.getTime())) return String(t)
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** Today as '2026-12-16', on this PC's clock. */
export function today(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
