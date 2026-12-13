import { describe, expect, it } from 'vitest'
import type { QueueItem, SchedPost } from '../../api/schemas'
import { byDay, clock, dayHeading, eligibleForScheduleAll, inWords, schedCells, schedulable, stateText, whenLabel } from './schedule'
import { rulesLine } from './ScheduleView'

const now = new Date('2026-11-30T12:00:00')       // a Monday
const nowS = now.getTime() / 1000
const post = (o: Partial<SchedPost>): SchedPost => ({ id: 'p_1', item: 'a', platform: 'tiktok', local: '2026-11-30T18:30', at: nowS + 6.5 * 3600,
  state: 'scheduled', by: 'you', tries: [], title: 'Clip', thumb: '', source_title: '', item_status: 'done', checked: 0, recheck: 0, retry_why: '', ...o })

describe('scheduled posting words (5.11.0)', () => {
  it('says times and days the way the app does', () => {
    expect(clock('18:30')).toBe('6:30 PM')
    expect(clock('00:05')).toBe('12:05 AM')
    expect(whenLabel('2026-11-30T18:30', now)).toBe('today 6:30 PM')
    expect(whenLabel('2026-12-01T09:00', now)).toBe('tomorrow 9:00 AM')
    expect(whenLabel('2026-12-03T12:30', now)).toBe('Thu 12:30 PM')
    expect(whenLabel('2026-12-20T21:00', now)).toBe('Dec 20, 9:00 PM')
    expect(dayHeading('2026-11-30T18:30', now)).toEqual(['Today', 'Monday 30 November'])
    expect(dayHeading('2026-12-02T18:30', now)).toEqual(['Wednesday', '2 December'])
    expect(inWords(42 * 60)).toBe('42 min')
    expect(inWords(2 * 3600 + 12 * 60)).toBe('2 h 12 min')
  })

  it("says each post's state, never by colour alone", () => {
    expect(stateText(post({}), nowS, true)).toEqual({ text: 'Next · in 6 h 30 min', small: 'Sign-in check at 6:20 PM', tone: 'next' })
    expect(stateText(post({}), nowS, false).text).toBe('Scheduled')
    expect(stateText(post({ moved_from: '2026-11-29T18:30' }), nowS, false).small).toBe('Moved: missed 6:30 PM')
    expect(stateText(post({ state: 'posting', step: 'Typing the caption' }), nowS, false)).toEqual({ text: 'Posting now', small: 'Typing the caption', tone: 'now' })
    expect(stateText(post({ state: 'needs', why: "You're signed out of TikTok." }), nowS, false).tone).toBe('needs')
    expect(stateText(post({ state: 'posted', platform: 'shorts' }), nowS, false).small).toBe('YouTube confirmed it')
    expect(stateText(post({ state: 'retry', retry_why: 'TikTok was slow' }), nowS, false).tone).toBe('warn')
    expect(stateText(post({ state: 'verifying' }), nowS, false).text).toBe('Checking whether it went up')
    // 5.13.0: handed to the platform's own schedule
    expect(stateText(post({ state: 'handing' }), nowS, false).text).toBe('Handing it to TikTok')
    expect(stateText(post({ state: 'handed' }), nowS, false)).toEqual({ text: 'In TikTok\u2019s schedule', small: 'TikTok posts it at its time: your PC can be off', tone: 'posted' })
    expect(stateText(post({ state: 'handed', unsure: true }), nowS, false).tone).toBe('warn')
    expect(stateText(post({ native_why: 'it showed 18:35' }), nowS, false).small).toBe('Clip Radar posts it: TikTok didn\u2019t take the schedule')
  })

  it('groups posts by day', () => {
    const g = byDay([post({ id: 'a' }), post({ id: 'b', local: '2026-11-30T21:00' }), post({ id: 'c', local: '2026-12-01T12:30' })])
    expect(g.map(x => [x.day, x.posts.map(p => p.id)])).toEqual([['2026-11-30', ['a', 'b']], ['2026-12-01', ['c']]])
  })

  it("puts a clip's scheduled posts in Exports' Posted column", () => {
    const q = { id: 'a', status: 'done', platform: 'tiktok', sched: {
      tiktok: { id: 'p1', local: '2026-11-30T18:30', slot: 0, state: 'scheduled', why: '' },
      shorts: { id: 'p2', local: '2026-12-01T21:00', slot: 0, state: 'needs', why: 'signed out' } } } as unknown as QueueItem
    expect(schedCells(q, now).map(c => [c.text, c.tone])).toEqual([['TikTok 6:30 PM', 'sched'], ['Shorts needs you', 'err']])
    expect(schedCells(q, now)[0]!.title).toBe('Scheduled for Monday 30 November, 6:30 PM')
  })

  it('counts the clips Schedule all would take', () => {
    const q = (o: object) => ({ id: 'a', status: 'done', platform: 'tiktok', ...o }) as unknown as QueueItem
    expect(eligibleForScheduleAll(q({}), 'both')).toBe(true)
    expect(eligibleForScheduleAll(q({ handoff: { auto: 'posted' } }), 'shorts')).toBe(false)
    expect(eligibleForScheduleAll(q({ yt: { auto: 'published' } }), 'tiktok')).toBe(false)
    expect(eligibleForScheduleAll(q({ tiktok: { state: 'done', mode: 'draft' } }), 'both')).toBe(true)
    expect(eligibleForScheduleAll(q({ tiktok: { state: 'done' } }), 'both')).toBe(false)
    expect(eligibleForScheduleAll(q({ sched: { tiktok: { state: 'posted' } } }), 'shorts')).toBe(false)
    expect(eligibleForScheduleAll(q({ views: [{ link: 'found', url: 'https://youtu.be/example' }] }), 'tiktok')).toBe(false)
    expect(schedulable(q({}), 'tiktok')).toBe(true)
    expect(schedulable(q({ status: 'rendering' }), 'tiktok')).toBe(false)
    expect(schedulable(q({ platform: 'youtube' }), 'shorts')).toBe(false)           // the 16:9 edit isn't a Short
    expect(schedulable(q({ handoff: { at: 1, auto: 'posted' } }), 'tiktok')).toBe(false)
    expect(schedulable(q({ handoff: { at: 1, auto: 'posted' } }), 'both')).toBe(true)  // Shorts is still open
    expect(schedulable(q({ sched: { tiktok: { id: 'p', local: '', slot: 0, state: 'scheduled', why: '' } } }), 'tiktok')).toBe(false)
  })

  it("says a platform's rules in a line", () => {
    expect(rulesLine({ on: true, times: ['12:30', '18:30'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 3, gap_min: 120, who: 'clipradar' as const }))
      .toBe('12:30 PM, 6:30 PM · every day · up to 3 a day, 2 h apart')
    expect(rulesLine({ on: true, times: ['17:30'], days: [0, 1, 2, 3, 4], per_day: 2, gap_min: 30, who: 'clipradar' as const })).toBe('5:30 PM · Mon to Fri · up to 2 a day, 30 min apart')
    expect(rulesLine({ on: false, times: ['17:30'], days: [0], per_day: 2, gap_min: 30, who: 'clipradar' as const })).toBe('off')
    expect(rulesLine({ on: true, times: ['17:30'], days: [0, 1, 2, 3, 4], per_day: 2, gap_min: 30, who: 'native' as const }, 'YouTube'))
      .toBe('5:30 PM · Mon to Fri · up to 2 a day, 30 min apart · YouTube posts them')
  })
})
