import { describe, expect, it } from 'vitest'
import { HistoryRow } from '../../api/schemas'
import { EMPTY, bestWords, clock, coverageLine, familyWords, isEmpty, queryString, sameFilters, sourceWords } from './history'

const row = (more: object = {}) => HistoryRow.parse({ moment_id: 1, best: { by: 'score', score: 70 }, stream: { platform: 'twitch' }, start: 3723, ...more })

describe('History helpers (6.11.0)', () => {
  it('queryString: only what is set, stages as a list, Newest left out, paging added', () => {
    expect(queryString(EMPTY)).toBe('')
    expect(queryString({ ...EMPTY, q: 'boss fight', stages: ['kept', 'rendered'], sort: 'best' })).toBe('?q=boss+fight&stages=kept%2Crendered&sort=best')
    expect(queryString(EMPTY, { offset: 100, limit: 100 })).toBe('?offset=100&limit=100')
  })
  it('sameFilters ignores the order stages were picked in; isEmpty ignores the sort', () => {
    expect(sameFilters({ ...EMPTY, stages: ['rendered', 'kept'] }, { ...EMPTY, stages: ['kept', 'rendered'] })).toBe(true)
    expect(sameFilters({ ...EMPTY, game: 'X' }, EMPTY)).toBe(false)
    expect(isEmpty({ ...EMPTY, sort: 'best' })).toBe(true)
    expect(isEmpty({ ...EMPTY, label: 'Funny' })).toBe(false)
  })
  it('bestWords: better than N% when posted and compared, views when not compared yet, score when not posted', () => {
    expect(bestWords({ by: 'pct', pct: 91, views: 41200 })).toEqual({ main: 'Better than 91%', sub: '41.2k views', tone: 'hi' })
    expect(bestWords({ by: 'pct', pct: 20, views: null }).tone).toBe('lo')
    expect(bestWords({ by: 'pct', pct: 50, views: 10 }).tone).toBe('')
    expect(bestWords({ by: 'views', views: 900 })).toEqual({ main: '900 views', sub: 'Not compared yet', tone: '' })
    expect(bestWords({ by: 'score', score: 81 })).toEqual({ main: 'Score 81', sub: 'Not posted', tone: '', score: 81 })
  })
  it('clock, the source link words and the family line', () => {
    expect(clock(3723)).toBe('1:02:03')
    expect(clock(65)).toBe('1:05')
    expect(clock(null)).toBe('')
    expect(sourceWords(row())).toBe('Open at 1:02:03 on Twitch')
    expect(sourceWords(row({ start: null, peak: 30, stream: { platform: 'kick' } }))).toBe('Open at 0:30 on Kick')
    expect(familyWords(row())).toBe('')
    expect(familyWords(row({ versions: [{ version_id: 'a' }, { version_id: 'b' }], posts: [{ post_id: 'p' }] }))).toBe('2 versions · 1 post')
  })
  it('the coverage line, and nothing when there are no posts', () => {
    expect(coverageLine({ posts: 1629, moment: 679, streamer_only: 745, none: 205 })).toBe('1,629 posts: 679 linked to a moment, 745 to a streamer only, 205 not yet')
    expect(coverageLine({})).toBe('')
  })
})
