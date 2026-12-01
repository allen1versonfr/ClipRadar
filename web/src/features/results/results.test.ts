import { describe, expect, it } from 'vitest'
import { PerfNeeded, PerfPost, PerfResults } from '../../api/schemas'
import { against, basis, chartLabel, etaText, groupPosts, niceMax, searchNote, summary, usualFor, whyNeeded } from './results'

const post = (o: Record<string, unknown>) => PerfPost.parse({ key: 'tiktok:1', platform: 'tiktok', ...o })
const need = (o: Record<string, unknown>) => PerfNeeded.parse({ item: 'q', platform: 'tiktok', ...o })
const results = (o: Record<string, unknown> = {}) => PerfResults.parse({ progress: {}, ...o })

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
    expect(against(post({ views: 40 })).text).toBe('Collecting')
    expect(against(post({})).text).toBe('Waiting')
    expect(against(post({ state: 'gone', pct: 80 })).text).toBe('Post gone')
    expect(against(post({ state: 'unreadable' }))).toEqual({ text: "Couldn't read", tone: 'warn', pct: null })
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
