import type { QueueItem, SchedPost, Schedule } from '../../api/schemas'

// Scheduled posting (5.11.0): what the Schedule screen and Exports say about a post. Pure, for the tests.

export const PLAT_NAME: Record<string, string> = { tiktok: 'TikTok', shorts: 'YouTube Shorts' }
export const PLAT_SHORT: Record<string, string> = { tiktok: 'TikTok', shorts: 'Shorts' }
export const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
export const DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
export const PENDING = ['scheduled', 'checking', 'posting', 'retry', 'verifying', 'handing']

/** "18:30" -> "6:30 PM" */
export function clock(hm: string): string {
  const [h, m] = hm.split(':').map(Number) as [number, number]
  return `${(h % 12) || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`
}

/** "2026-11-30T18:30" -> "6:30 PM" */
export const timeOf = (local: string) => clock(local.slice(11, 16))

const dateOf = (local: string) => new Date(`${local.slice(0, 10)}T12:00:00`)

/** How far a local date is from today's (days). */
export function daysFrom(local: string, now: Date): number {
  const d = dateOf(local), t = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12)
  return Math.round((d.getTime() - t.getTime()) / 86_400_000)
}

/** A day's heading: ["Today", "Monday 30 November"], ["Tomorrow", …], ["Wednesday", "2 December"] */
export function dayHeading(local: string, now: Date): [string, string] {
  const d = dateOf(local), n = daysFrom(local, now)
  const name = DAY_NAMES[(d.getDay() + 6) % 7]!
  const date = d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })
  if (n === 0) return ['Today', `${name} ${date}`]
  if (n === 1) return ['Tomorrow', `${name} ${date}`]
  if (n === -1) return ['Yesterday', `${name} ${date}`]
  return [name, date]
}

/** "today 6:30 PM", "tomorrow 9:00 PM", "Wed 6:30 PM", "Dec 8, 6:30 PM" */
export function whenLabel(local: string, now: Date): string {
  const n = daysFrom(local, now), t = timeOf(local), d = dateOf(local)
  if (n === 0) return `today ${t}`
  if (n === 1) return `tomorrow ${t}`
  if (n === -1) return `yesterday ${t}`
  if (n > 1 && n < 7) return `${DAYS[(d.getDay() + 6) % 7]} ${t}`
  return `${d.toLocaleDateString('en-US', { month: 'short' })} ${d.getDate()}, ${t}`
}

/** The epoch of a local time from the server, as "YYYY-MM-DDTHH:MM" on this machine (the PC's own, in server mode
 *  the phone's: the server's labels are used where it matters). */
export function localOf(at: number): string {
  const d = new Date(at * 1000)
  const p = (x: number) => String(x).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

export function inWords(seconds: number): string {
  const m = Math.max(1, Math.round(seconds / 60))
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60), r = m % 60
  return r ? `${h} h ${r} min` : `${h} h`
}

/** A row's state: the words, a small line under them, and its tone. */
export function stateText(p: SchedPost, now: number, next: boolean): { text: string; small: string; tone: '' | 'posted' | 'now' | 'next' | 'needs' | 'warn' } {
  const site = p.platform === 'tiktok' ? 'TikTok' : 'YouTube'
  switch (p.state) {
    case 'posted': return { text: `${p.platform === 'tiktok' ? 'Posted' : 'Published'} ${p.posted_at ? timeOf(localOf(p.posted_at)) : ''}`.trim(), small: `${site} confirmed it`, tone: 'posted' }
    case 'posting': return { text: 'Posting now', small: p.step || 'Starting', tone: 'now' }
    case 'checking': return { text: "Checking you're signed in…", small: '', tone: 'now' }
    case 'verifying': return { text: 'Checking whether it went up', small: 'Clip Radar closed while it was posting', tone: 'now' }
    case 'handing': return { text: `Handing it to ${site}`, small: p.step || 'Uploading it and setting its schedule', tone: 'now' }
    case 'handed': return p.unsure
      ? { text: `May be in ${site}\u2019s schedule`, small: `Clip Radar closed after pressing Schedule. Check ${site} Studio`, tone: 'warn' }
      : { text: `In ${site}\u2019s schedule`, small: `${site} posts it at its time: your PC can be off`, tone: 'posted' }
    case 'retry': return { text: `Trying again at ${timeOf(localOf(p.at > now ? p.at : now + 60))}`, small: p.retry_why || '', tone: 'warn' }
    case 'needs': return { text: 'Needs you', small: p.why || '', tone: 'needs' }
  }
  if (p.step) return { text: 'Scheduled', small: p.step === 'Waiting for the upload before it' ? 'Waiting for the upload before it' : p.step, tone: '' }
  const small = p.moved_from ? `Moved: missed ${timeOf(p.moved_from)}` : p.native_why ? `Clip Radar posts it: ${site} didn\u2019t take the schedule`
    : p.by === 'hands_free' ? 'Scheduled on its own' : ''   // posts from before 6.0.0
  if (next && p.at > now) {
    return { text: `Next · in ${inWords(p.at - now)}`, small: small || `Sign-in check at ${timeOf(localOf(p.at - 600))}`, tone: 'next' }
  }
  return { text: 'Scheduled', small, tone: '' }
}

/** Posts grouped by day, in order. */
export function byDay(posts: SchedPost[]): Array<{ day: string; posts: SchedPost[] }> {
  const out: Array<{ day: string; posts: SchedPost[] }> = []
  for (const p of posts) {
    const day = p.local.slice(0, 10)
    const g = out.at(-1)
    if (g && g.day === day) g.posts.push(p)
    else out.push({ day, posts: [p] })
  }
  return out
}

/** Exports' Posted column: a clip's scheduled posts, one cell each. */
export function schedCells(q: QueueItem, now: Date): Array<{ text: string; tone: '' | 'sched' | 'err'; title: string }> {
  const out: Array<{ text: string; tone: '' | 'sched' | 'err'; title: string }> = []
  for (const plat of ['tiktok', 'shorts']) {
    const p = q.sched?.[plat]
    if (!p) continue
    if (p.state === 'needs') out.push({ text: `${PLAT_SHORT[plat]} needs you`, tone: 'err', title: p.why })
    else if (PENDING.includes(p.state) || p.state === 'handed') {
      const n = daysFrom(p.local, now)
      const date = dateOf(p.local).toLocaleDateString('en-US', { month: '2-digit', day: '2-digit', year: 'numeric' })
      const when = n === 0 ? timeOf(p.local)
        : n >= 7 || n < -1 ? `${date}, ${timeOf(p.local)}`
        : whenLabel(p.local, now).replace(/^tomorrow/, 'Tomorrow')
      out.push({ text: `${PLAT_SHORT[plat]} ${when}`, tone: 'sched',
        title: `${p.state === 'handed' ? `In ${plat === 'tiktok' ? 'TikTok' : 'YouTube'} Studio's schedule` : 'Scheduled'} for ${date}, ${timeOf(p.local)}` })
    }
  }
  return out
}

/** How many of a clip's posts are still to go out or need you. */
export const pendingPosts = (q: QueueItem) => Object.values(q.sched ?? {}).filter(p => PENDING.includes(p.state) || p.state === 'needs' || p.state === 'handed').length

/** Already posted somewhere, as far as Clip Radar knows. */
export const wentOut = (q: QueueItem) => q.handoff?.auto === 'posted' || q.yt?.auto === 'published' ||
  (q.tiktok?.state === 'done' && q.tiktok.mode !== 'draft') ||
  Object.values(q.sched ?? {}).some(p => p.state === 'posted') ||
  (q.views ?? []).some(post => post.link === 'found' && !!post.url)

/** Whether Schedule can take this clip now, on a platform with posting times: it's then the panel's main button (6.23.0). */
export const canSchedule = (q: QueueItem, sched: Schedule | undefined) => !!sched && (['tiktok', 'shorts'] as const).some(pl =>
  sched.rules.platforms[pl].on && sched.rules.platforms[pl].times.length > 0 && schedulable(q, pl))

/** Schedule all skips clips that have already gone out anywhere. */
export function eligibleForScheduleAll(q: QueueItem, where: 'tiktok' | 'shorts' | 'both'): boolean {
  return schedulable(q, where) && !wentOut(q)
}

/** A clip a platform can schedule: rendered, the TikTok version, not yet scheduled or posted on the platforms asked. */
export function schedulable(q: QueueItem, where: 'tiktok' | 'shorts' | 'both'): boolean {
  if (q.status !== 'done' || q.platform !== 'tiktok') return false
  const plats = where === 'both' ? ['tiktok', 'shorts'] : [where]
  return plats.some(pl => {
    const p = q.sched?.[pl]
    if (p && p.state !== 'posted') return false
    if (p?.state === 'posted') return false
    if (pl === 'tiktok' && q.handoff?.auto === 'posted') return false
    if (pl === 'shorts' && q.yt?.auto === 'published') return false
    return true
  })
}

