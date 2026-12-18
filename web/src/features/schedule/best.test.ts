import { describe, expect, it } from 'vitest'
import type { BestTimes } from '../../api/schemas'
import { bestLine, bestTip, hourName, isBestHour, lineText, nextBestSlot, spanWord } from './best'

const at = (local: string) => new Date(`${local}:00`).getTime() / 1000
const hours = Array.from({ length: 24 }, (_, hour) => ({ hour, n: 5, pct: 50 }))
const BT = (o: Partial<BestTimes> = {}): BestTimes => ({ basis: 'yours', n: 111, tz: 'GMT Standard Time', hours,
  windows: [{ start: 22, end: 1, pct: 70, n: 111, sure: 'clear' }], ...o })

describe('best posting times, in words (6.12.1)', () => {
  it('says hours the way the owner does, midnight and noon by name, wrapping midnight', () => {
    expect([0, 1, 11, 12, 13, 21, 24].map(hourName)).toEqual(['midnight', '1 AM', '11 AM', 'noon', '1 PM', '9 PM', 'midnight'])
    expect(spanWord({ start: 22, end: 1 })).toBe('10 PM–1 AM')
    expect(spanWord({ start: 21, end: 0 })).toBe('9 PM–midnight')
  })

  it('a line per platform: best first, then any others', () => {
    expect(lineText(bestLine(BT()))).toBe('best 10 PM–1 AM')
    const two = bestLine(BT({ windows: [{ start: 22, end: 1, pct: 70, n: 111, sure: 'clear' }, { start: 12, end: 15, pct: 60, n: 40, sure: 'early' }] }))
    expect(two).toMatchObject({ kind: 'best', sure: 'clear' })
    expect(lineText(two)).toBe('best 10 PM–1 AM, also noon–3 PM')
  })

  it('not enough posts, nothing standing out, and not worked out yet each say so', () => {
    expect(lineText(bestLine(BT({ basis: 'not_enough', n: 12, windows: [] })))).toBe('not enough posts yet (12 of 20)')
    expect(lineText(bestLine(BT({ basis: 'not_enough', n: 48, windows: [] })))).toBe('no time of day stands out yet')
    expect(bestLine(null).kind).toBe('later')
    expect(bestLine(undefined).kind).toBe('later')
  })

  it('the hover says where they come from and how sure, in Results\' words, on this PC\'s clock', () => {
    const tip = bestTip('GMT Standard Time')
    expect(tip).toContain('(GMT Standard Time)')
    expect(tip).toContain('Clear pattern: At least 15 posts on each side')
    expect(tip).toContain('Early sign: Fewer posts or a smaller margin')
    expect(tip).toContain('20 posts with a week of views')
    expect(tip).not.toContain('\u2014')
  })

  it('marks the hours inside any window, wrapping midnight', () => {
    expect([21, 22, 23, 0, 1].map(h => isBestHour(BT(), h))).toEqual([false, true, true, true, false])
    expect(isBestHour(BT({ basis: 'not_enough', windows: [] }), 22)).toBe(false)
    expect(isBestHour(null, 22)).toBe(false)
  })

  it('the next suggested slot: a free time inside a window first, else the next whole hour in one', () => {
    const now = at('2026-11-30T12:00')
    expect(nextBestSlot(BT(), now, [at('2026-11-30T18:30'), at('2026-11-30T23:30')])).toBe(at('2026-11-30T23:30'))
    expect(nextBestSlot(BT(), now, [at('2026-11-30T18:30')])).toBe(at('2026-11-30T22:00'))
    // already inside the window: the next whole hour at least 15 minutes away
    expect(nextBestSlot(BT(), at('2026-11-30T22:50'), [])).toBe(at('2026-12-01T00:00'))
    expect(nextBestSlot(BT(), at('2026-11-30T22:40'), [])).toBe(at('2026-11-30T23:00'))
    // a free time already gone doesn't count
    expect(nextBestSlot(BT(), now, [at('2026-11-30T11:00')])).toBe(at('2026-11-30T22:00'))
    expect(nextBestSlot(BT({ basis: 'not_enough', windows: [] }), now, [])).toBeNull()
  })
})
