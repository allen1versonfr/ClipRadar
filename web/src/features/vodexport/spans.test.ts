import { describe, expect, it } from 'vitest'
import type { MusicSpan } from '../../api/schemas'
import { captionAt, clampInside, covered, heardAt, musicSummary, parentOf, sentParts, spanLabel } from './spans'

const S = (start: number, end: number): MusicSpan => ({ start, end, confidence: 0.9, speech: 0, suggest: 'mute' })

describe('music stretches', () => {
  it('says what the scan found and what happens to it', () => {
    const two = [S(60, 240), S(3600, 3660)]
    expect(musicSummary([], [])).toBe('No music found.')
    expect(musicSummary(two, ['mute', 'mute'])).toBe('2 music stretches, 4:00 in all. All muted.')
    expect(musicSummary(two, ['voice', 'voice'])).toBe('2 music stretches, 4:00 in all. All erased.')
    expect(musicSummary(two, ['voice', 'keep'])).toBe('2 music stretches, 4:00 in all. 1 erased, 1 kept.')
    expect(musicSummary([S(0, 30)], ['keep'])).toBe('1 music stretch, 0:30 in all. Kept.')
    expect(spanLabel(S(3730, 3940))).toBe('1:02:10 to 1:05:40 (3:30)')
  })
})

describe('the preview caption', () => {
  const words = [0, 1, 2, 3, 4, 5].map(i => ({ start: 10 + i * 0.5, end: 10.4 + i * 0.5, word: `w${i}` }))
  it('shows the group of words being said, broken the way the export breaks them', () => {
    expect(captionAt(words, 10.2, 3).map(w => w.word)).toEqual(['w0', 'w1', 'w2'])
    expect(captionAt(words, 11.6, 3).map(w => w.word)).toEqual(['w3', 'w4', 'w5'])
    expect(captionAt(words, 9, 3)).toEqual([])
    expect(captionAt(words, 20, 3)).toEqual([])
  })
  it('knows what has been listened to', () => {
    expect(heardAt([[0, 60]], 30)).toBe(true)
    expect(heardAt([[0, 60]], 61)).toBe(false)
  })
})

describe('a stretch covered by your list (5.7.3)', () => {
  it('is one at least half inside the others, edges moved or not', () => {
    expect(covered({ start: 60, end: 240 }, [{ start: 70, end: 230 }])).toBe(true)
    expect(covered({ start: 60, end: 240 }, [{ start: 0, end: 30 }])).toBe(false)
    expect(covered({ start: 3000, end: 3180 }, [{ start: 60, end: 240 }, { start: 3600, end: 3660 }])).toBe(false)
  })
})

describe('parts sent to Segments (5.14.0)', () => {
  const edits = [
    { id: 'e1', pid: 'p1', name: 'Best bits', segments: [{ name: 'Intro', start: 10, end: 70 }, { name: '', start: 100, end: 160 }] },
    { id: 'e2', pid: 'p2', name: 'Other stream', segments: [{ name: 'Elsewhere', start: 0, end: 30 }] },
  ]
  it("lists this video's parts from every edit, each with its edit", () => {
    expect(sentParts(edits, 'p1')).toEqual([
      { start: 10, end: 70, name: 'Intro', edit: 'Best bits', id: 'e1' },
      { start: 100, end: 160, name: 'Segment 2', edit: 'Best bits', id: 'e1' },
    ])
    expect(sentParts(edits, 'p3')).toEqual([])
  })
  it('a found part that was sent is covered by it, one that was not is not', () => {
    const sent = sentParts(edits, 'p1')
    expect(covered({ start: 11, end: 69 }, sent)).toBe(true)
    expect(covered({ start: 200, end: 260 }, sent)).toBe(false)
  })
})

describe('5.23.0: smaller parts inside a segment', () => {
  const game = { start: 600, end: 4200, name: 'plays Valorant' }, chat = { start: 0, end: 600, name: 'just chatting' }
  it('a part is inside the shortest segment that holds it', () => {
    const clutch = { start: 1200, end: 1290, name: 'the 1v4' }
    expect(parentOf(clutch, [chat, game, clutch])).toBe(game)
    expect(parentOf({ start: 1000, end: 1100 }, [chat, game, { start: 900, end: 1500 }])).toEqual({ start: 900, end: 1500 })
  })
  it("a segment isn't inside itself, one as long, or one it only overlaps", () => {
    expect(parentOf(game, [chat, game])).toBeUndefined()
    expect(parentOf({ start: 600, end: 4200 }, [game])).toBeUndefined()
    expect(parentOf({ start: 500, end: 700 }, [chat, game])).toBeUndefined()
  })
  it('an edge a second past its segment still counts as inside', () => {
    expect(parentOf({ start: 599.5, end: 700 }, [chat, game])).toBe(game)
  })
  it('a part marked on the third row stays inside its segment', () => {
    expect(clampInside(500, 900, game)).toEqual({ a: 600, b: 900 })
    expect(clampInside(4300, 4000, game)).toEqual({ a: 4000, b: 4200 })
  })
})

