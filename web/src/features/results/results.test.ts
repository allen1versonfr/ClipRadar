import { describe, expect, it } from 'vitest'
import { PerfNeeded, PerfPost, PerfResults } from '../../api/schemas'
import { SPANS, against, bandWord, basis, chartLabel, dayLabel, dayOf, daysLine, etaText, postsPerDay, groupPosts, niceMax, pausedLine, searchNote, spanBefore, summary, usualFor, usualLine, usualRange, VIEW_SPANS, viewTotals, viewsAt, viewsBetween, viewsToday, startOfDay, whyNeeded } from './results'

const post = (o: Record<string, unknown>) => PerfPost.parse({ key: 'tiktok:1', platform: 'tiktok', ...o })
const need = (o: Record<string, unknown>) => PerfNeeded.parse({ item: 'q', platform: 'tiktok', ...o })
const results = (o: Record<string, unknown> = {}) => PerfResults.parse({ progress: {}, ...o })

describe('posts each day (5.31.0)', () => {
  it('counts each post on the day it went up, the ones waiting for a link too', () => {
    const now = Math.floor(Date.now() / 1000)
    const r = results({ items: [post({ posted_at: now }), post({ key: 'youtube:1', platform: 'youtube', posted_at: now }),
      post({ key: 'tiktok:2', posted_at: now - 86400 }), post({ key: 'tiktok:3', posted_at: null })], needed: [need({ at: now })] })
    const per = postsPerDay(r)
    expect(per.get(dayOf(now))).toBe(3)
    expect(per.get(dayOf(now - 86400))).toBe(1)
    expect([...per.values()].reduce((a, b) => a + b, 0)).toBe(4)                 // one without a time isn't counted
    expect(dayLabel(dayOf(now), now)).toBe('Today')
    expect(dayLabel(dayOf(now - 86400), now)).toBe('Yesterday')
    expect(dayLabel('2026-12-03', Date.UTC(2026, 11, 20) / 1000)).toBe('Thu 3 Dec')
    expect(dayOf(null)).toBe('')
  })
})

describe('Results wording', () => {
  it('says how old a post’s number is, and why there is none', () => {
    expect(basis(post({ views: 84200, milestone: '7d', state: 'done' }))).toBe('7-day')
    expect(basis(post({ views: 22400, milestone: '1d', age_h: 50, state: 'collecting' }))).toBe('so far · 2 days')
    expect(basis(post({ views: null, state: 'waiting', next: 1790003600 }))).toMatch(/^first check at /)
    expect(basis(post({ views: 2200, milestone: '3d', state: 'gone' }))).toBe('at 3 days')
  })

  it('compares a post with your usual only once it can, and says what it is otherwise', () => {
    expect(against(post({ pct: 91 }))).toEqual({ text: 'Better than 91%', tone: '', pct: 91 })
    expect(against(post({ pct: 22 })).tone).toBe('lo')
    expect(against(post({ v7: 900, pct: null })).text).toBe('Week done')            // one of the account's first 5
    expect(against(post({ v7: 900, pct: null, few: true })).text).toBe('Too few posts before it')   // 5.26.0
    expect(against(post({ views: 40 })).text).toBe('Collecting')
    expect(against(post({})).text).toBe('Waiting')
    expect(against(post({ state: 'gone', pct: 80 })).text).toBe('Post gone')
    expect(against(post({ state: 'unreadable' }))).toEqual({ text: "Couldn't read", tone: 'warn', pct: null })
  })

  it('shows your usual as a range from the posts in the time picked (5.26.0)', () => {
    expect(SPANS.map(s => s[1])).toEqual(['1 wk', '2 wks', '3 wks', '1 month', 'All time'])
    expect(SPANS.every(s => s[2].length > 20)).toBe(true)                            // each button explains itself
    const u = { views: 1500, low: 900, high: 4000, n: 23, at: '7d', need: 5 }
    expect(usualRange(u)).toBe('900 – 4k')
    expect(usualRange({ ...u, low: 1500, high: 1500 })).toBe('1.5k')
    expect(usualRange({ ...u, views: null })).toBeNull()
    expect(usualLine(u, 30)).toBe('views at 7 days · middle 1.5k · from 23 posts in the last month')
    expect(usualLine(u, 0)).toBe('views at 7 days · middle 1.5k · from 23 posts')
    expect(usualLine({ views: null, n: 3, at: '7d', need: 5, total: 40 }, 7)).toBe('only 3 posts reached 7 days old in the last week: pick a longer range')
    expect(usualLine({ views: null, n: 0, at: '7d', need: 5, total: 40 }, 14)).toBe('no posts reached 7 days old in the last 2 weeks: pick a longer range')
    expect(usualLine({ views: null, n: 2, at: '7d', need: 5, total: 2 }, 7)).toBe('needs 5 posts with a week of views, or 3 with a day')   // a new account
    expect(usualLine(undefined, 30)).toBe('needs 5 posts with a week of views, or 3 with a day')
    expect(spanBefore(30)).toBe('posts that went up in the month before it')
    expect(spanBefore(0)).toBe('all your earlier posts')
    expect([bandWord(91).word, bandWord(50).word, bandWord(25).word, bandWord(10).word]).toEqual(['Above usual', 'Normal', 'Normal', 'Below usual'])
  })

  it('says why a link is needed, and what the search found', () => {
    expect(whyNeeded(need({ why: 'by_hand' }))).toMatch(/finished this one in TikTok Studio yourself/)
    expect(whyNeeded(need({ why: 'no_link_read' }))).toMatch(/^TikTok said it was posted/)
    expect(whyNeeded(need({ platform: 'youtube', why: 'by_hand' }))).toMatch(/YouTube Studio yourself/)
    expect(searchNote(need({ candidates: [{ video_id: '1' }] }), '@nova')).toBe('These posts on @nova went up around then:')
    expect(searchNote(need({ tries: 0 }), '')).toMatch(/about 30 minutes after/)
    expect(searchNote(need({ tries: 5 }), '')).toMatch(/didn’t find it/)
  })

  it('sums up the screen', () => {
    const r = results({ items: [post({}), post({ key: 'tiktok:2' })], needed: [need({})], checked: 1000 })
    expect(summary(r, 1000 + 240)).toBe('2 posts · 1 link needed · checked 4 min ago')
  })

  it('gives a rough date for 20 posts only with a pace to go on', () => {
    expect(etaText(results())).toBe('')
    const jan = Date.UTC(2027, 0, 15, 12) / 1000
    expect(etaText(results({ progress: { eta: jan, per_week: 4.2 } }))).toBe("At the pace you post (about 4 a week) that's around mid-January.")
  })

  it('picks the usual of the account with most posts on a platform', () => {
    const r = results({ usual: [{ key: 'tiktok:a', platform: 'tiktok', views: 100, n: 3 }, { key: 'tiktok:b', platform: 'tiktok', views: 9000, n: 40 }] })
    expect(usualFor(r, 'tiktok', '')?.views).toBe(9000)
    expect(usualFor(r, 'tiktok', 'tiktok:a')?.views).toBe(100)
    expect(usualFor(r, 'youtube', '')).toBeUndefined()
  })

  it('scales the chart to a round number, and says what it shows', () => {
    expect([niceMax(0), niceMax(8800), niceMax(84200), niceMax(150_000)]).toEqual([10, 10_000, 100_000, 150_000])
    expect(chartLabel([{ m: '1h', views: 9100 }, { m: '7d', views: 84200 }] as never, 18000))
      .toBe('Views in the first week: 9.1k after 1 hour, 84.2k after 7 days. Your usual at 7 days is 18k.')
  })
})

describe('one row per clip (5.14.0)', () => {
  const tt1 = post({ key: 'tiktok:1', platform: 'tiktok', item: 'q1' })
  const yt1 = post({ key: 'youtube:1', platform: 'youtube', item: 'q1' })
  const tt2 = post({ key: 'tiktok:2', platform: 'tiktok', item: 'q2' })
  const loose = post({ key: 'youtube:9', platform: 'youtube', item: '' })
  const loose2 = post({ key: 'tiktok:8', platform: 'tiktok', item: '' })

  it("puts a clip's TikTok and YouTube posts in one row, TikTok first", () => {
    expect(groupPosts([yt1, tt2, tt1]).map(g => g.posts.map(p => p.key))).toEqual([['tiktok:1', 'youtube:1'], ['tiktok:2']])
  })
  it('keeps the order the posts came in, by where each clip first shows', () => {
    expect(groupPosts([tt2, yt1, tt1]).map(g => g.posts[0]!.key)).toEqual(['tiktok:2', 'tiktok:1'])
  })
  it('a post with no clip is a row of its own, never joined to another', () => {
    expect(groupPosts([loose, loose2, tt1]).map(g => g.posts.map(p => p.key))).toEqual([['youtube:9'], ['tiktok:8'], ['tiktok:1']])
  })
  it('row keys are all different', () => {
    const keys = groupPosts([tt1, yt1, tt2, loose, loose2]).map(g => g.key)
    expect(new Set(keys).size).toBe(keys.length)
  })
})

describe('Total views and Views a day on average (5.32.0)', () => {
  const now = 1_800_000_000
  const day = 86400
  const items = [
    post({ key: 'tiktok:a', views: 1000, posted_at: now - 2 * day }),
    post({ key: 'youtube:b', platform: 'youtube', views: 500, posted_at: now - 10 * day }),
    post({ key: 'tiktok:c', v7: 300, posted_at: now - 20 * day }),                      // only a 7-day reading
    post({ key: 'tiktok:d', views: 9000, v7: 4000, posted_at: now - 40 * day }),        // latest reading, not the 7-day one
    post({ key: 'tiktok:e', posted_at: now - day }),                                    // nothing read yet
  ]
  it('adds up the views the posts from the time picked have now, each platform apart', () => {
    expect(viewTotals(items, 7, now)).toMatchObject({ total: 1000, tiktok: 1000, youtube: 0, posts: 1, days: 7 })
    expect(viewTotals(items, 14, now)).toMatchObject({ total: 1500, tiktok: 1000, youtube: 500, posts: 2 })
    expect(viewTotals(items, 21, now).total).toBe(1800)
    expect(viewTotals(items, 30, now).total).toBe(1800)
    expect(viewTotals(items, 0, now)).toMatchObject({ total: 10800, posts: 4 })
  })
  it('views a day: the total over the days in the time picked, or since the first post', () => {
    expect(viewTotals(items, 7, now).perDay).toBeCloseTo(1000 / 7)
    expect(viewTotals(items, 30, now).perDay).toBeCloseTo(1800 / 30)
    expect(viewTotals(items, 0, now).perDay).toBeCloseTo(10800 / 40)
    const fresh = [post({ key: 'tiktok:x', views: 600, posted_at: now - 3 * day })]
    expect(viewTotals(fresh, 30, now)).toMatchObject({ total: 600, days: 3, perDay: 200 })    // started 3 days ago: not 600/30
    expect(daysLine(viewTotals(fresh, 30, now), 30)).toBe('over 3 days, since your first post')
    expect(daysLine(viewTotals(items, 7, now), 7)).toBe('over 7 days')
    expect(daysLine(viewTotals(items, 0, now), 0)).toBe('over 40 days, since your first post')
  })
  it('a post from minutes ago is over a day, never a fraction of one; no posts at all is no number', () => {
    expect(viewTotals([post({ views: 50, posted_at: now - 60 })], 7, now)).toMatchObject({ days: 1, perDay: 50 })
    expect(viewTotals([], 7, now)).toMatchObject({ total: 0, posts: 0, perDay: null })
    expect(daysLine(viewTotals([], 7, now), 7)).toBe('no post dates yet')
  })
  it('offers 1 wk, 2 wks, 3 wks, 1 month and all time, each explained', () => {
    expect(VIEW_SPANS.map(([v, l]) => [v, l])).toEqual([['7', '1 wk'], ['14', '2 wks'], ['21', '3 wks'], ['30', '1 month'], ['0', 'All time']])
    expect(VIEW_SPANS.every(([, , hint]) => hint.length > 20)).toBe(true)
  })
})

describe('Views today (5.36.0)', () => {
  const h = 3600
  const t0 = 1_800_000_000
  const p = post({ posted_at: t0, snaps: [{ m: '1h', t: t0 + h, views: 100 }, { m: '1d', t: t0 + 25 * h, views: 2500 }] })
  it('a post starts at 0 and goes in a straight line from one reading to the next, then stays at its last', () => {
    expect(viewsAt(p, t0 - h)).toBe(0)
    expect(viewsAt(p, t0)).toBe(0)
    expect(viewsAt(p, t0 + h / 2)).toBeCloseTo(50)
    expect(viewsAt(p, t0 + 13 * h)).toBeCloseTo(1300)        // halfway from 100 to 2,500
    expect(viewsAt(p, t0 + 100 * h)).toBe(2500)              // not read since: not guessed
    expect(viewsAt(post({ views: 40 }), t0)).toBeNull()      // no reading with a time
  })
  it('adds up what each post got between two times; a recount down is none', () => {
    const q = post({ key: 'tiktok:2', posted_at: t0, snaps: [{ m: '1h', t: t0 + h, views: 900 }, { m: '1d', t: t0 + 25 * h, views: 800 }] })
    expect(viewsBetween([p, q], t0 + h, t0 + 13 * h)).toEqual({ views: 1200, posts: 1 })
    expect(viewsBetween([p, q], t0, t0 + h)).toEqual({ views: 1000, posts: 2 })
    expect(viewsBetween([], t0, t0 + h)).toEqual({ views: 0, posts: 0 })
  })
  it('today is from midnight to now on this PC, yesterday the day before', () => {
    const now = new Date(2026, 11, 4, 18, 0, 0).getTime() / 1000
    const mid = new Date(2026, 11, 4).getTime() / 1000
    expect(startOfDay(now)).toBe(mid)
    const r = post({ posted_at: mid - 86400, snaps: [{ m: '1d', t: mid + 6 * h, views: 3000 }] })   // 30 h: 100 an hour
    const { today, yesterday } = viewsToday([r], now)
    expect(today.views).toBe(600)                            // midnight to its reading at 6 am; nothing read after
    expect(yesterday.views).toBe(2400)
  })
})

describe('a paused site (5.40.0)', () => {
  const now = new Date(2026, 11, 9, 14, 0).getTime() / 1000
  it('says until when: the time today, the day too when it is later', () => {
    expect(pausedLine({ tiktok: now + 2 * 3600 }, now)).toMatch(/^TikTok turned away too many view checks, so its numbers are paused until \d{1,2}:\d\d/)
    expect(pausedLine({ tiktok: now + 2 * 3600 }, now)).not.toMatch(/Wed|Thu/)
    expect(pausedLine({ tiktok: now + 24 * 3600 }, now)).toMatch(/until Thu /)
  })
  it('a pause that is over, or none, says nothing', () => {
    expect(pausedLine({ tiktok: now - 60 }, now)).toBe('')
    expect(pausedLine({}, now)).toBe('')
    expect(pausedLine(undefined, now)).toBe('')
  })
  it('both sites, soonest first', () => {
    const t = pausedLine({ youtube: now + 3 * 3600, tiktok: now + 3600 }, now)
    expect(t.indexOf('TikTok')).toBeLessThan(t.indexOf('YouTube'))
  })
})
