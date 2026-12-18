import type { BestTimes } from '../../api/schemas'
import { SURE, inWindow } from '../results/Learned'

// 6.12.1: the best posting times Phase 6 works out from your posts (viewslearn.best_times), on the Schedule screen and
// in its time picker. Read only: they never change when a post goes out. Pure, for the tests.

/** Posts with a week of views a platform needs before its best times are worked out (viewslearn.MIN_POSTS). */
export const MIN_POSTS = 20

/** "10 PM", "1 AM", "midnight", "noon" for an hour of the day (24 wraps to 0). */
export function hourName(h: number): string {
  const x = ((h % 24) + 24) % 24
  if (x === 0) return 'midnight'
  if (x === 12) return 'noon'
  return `${x % 12} ${x < 12 ? 'AM' : 'PM'}`
}

/** "10 PM–1 AM", "9 PM–midnight": a window's hours, its end exclusive (it can wrap midnight). */
export const spanWord = (w: { start: number; end: number }) => `${hourName(w.start)}–${hourName(w.end)}`

/** What the summary says for one platform. */
export type BestLine =
  | { kind: 'later' }
  | { kind: 'few'; n: number }
  | { kind: 'none'; n: number }
  | { kind: 'best'; text: string; sure: keyof typeof SURE }

export function bestLine(bt: BestTimes | null | undefined): BestLine {
  if (!bt) return { kind: 'later' }
  if (bt.basis === 'yours' && bt.windows.length) {
    const [w, ...more] = bt.windows
    return { kind: 'best', sure: w!.sure, text: `best ${spanWord(w!)}${more.length ? `, also ${more.map(spanWord).join(', ')}` : ''}` }
  }
  return bt.n < MIN_POSTS ? { kind: 'few', n: bt.n } : { kind: 'none', n: bt.n }
}

/** The words for a line, without the platform's name. */
export function lineText(l: BestLine): string {
  switch (l.kind) {
    case 'later': return 'worked out once clipping and rendering finish'
    case 'few': return `not enough posts yet (${l.n} of ${MIN_POSTS})`
    case 'none': return 'no time of day stands out yet'
    case 'best': return l.text
  }
}

/** Whether hour h is one of the suggested hours (inside any window that held up). */
export const isBestHour = (bt: BestTimes | null | undefined, h: number) =>
  !!bt && bt.basis === 'yours' && bt.windows.some(w => inWindow(h, w.start, w.end))

/** The next suggested slot after now (epoch seconds), or null with none: the first free posting time inside a best
 *  window (it already keeps the cap per day and the gap), else the next whole hour inside one, at least 15 minutes
 *  away so there's time to save it. Local time on this machine, like the picker. */
export function nextBestSlot(bt: BestTimes | null | undefined, now: number, free: number[]): number | null {
  if (!bt || bt.basis !== 'yours' || !bt.windows.length) return null
  const hourOf = (t: number) => new Date(t * 1000).getHours()
  const freeIn = [...free].sort((a, b) => a - b).find(t => t > now && isBestHour(bt, hourOf(t)))
  if (freeIn != null) return freeIn
  const d = new Date((now + 15 * 60) * 1000)
  if (d.getMinutes() || d.getSeconds()) d.setHours(d.getHours() + 1, 0, 0, 0)
  for (let i = 0; i < 48; i++, d.setHours(d.getHours() + 1)) {
    if (isBestHour(bt, d.getHours())) return Math.floor(d.getTime() / 1000)
  }
  return null
}

/** The hover explanation: where the times come from and how sure they are (Results' certainty words). */
export function bestTip(tz: string): string {
  return 'Worked out from your own posts\u2019 views a week after they went up, by the hour they went up on this PC\u2019s '
    + `clock${tz ? ` (${tz})` : ''}. A 3-hour stretch is named only when it held up against all the other hours, `
    + `under the same rules as Results \u203a What\u2019s working. ${SURE.clear[0]}: ${SURE.clear[1]} ${SURE.early[0]}: `
    + `${SURE.early[1]} Each platform needs ${MIN_POSTS} posts with a week of views first. It says when your posts did `
    + 'well, not that the hour made them, and it never moves a scheduled post. Results \u203a When your posts did best '
    + 'shows every hour.'
}

export const BEST_PLATFORMS = ['tiktok', 'shorts'] as const
export const platName = (p: 'tiktok' | 'shorts') => (p === 'tiktok' ? 'TikTok' : 'Shorts')
