import { describe, expect, it } from 'vitest'
import { cantSplit, split, splitName, addCut, editLen, gainToVolume, kept, linesFrom, merge, mergeNext, move, pastCut, playlist, step, type Segment } from './model'

const seg = (p: Partial<Segment>): Segment => ({ id: 'a', name: '', start: 0, end: 60, cuts: [], gain_db: 0, on: true, lines: null, ...p })

describe('kept', () => {
  it('is the whole segment with no cuts', () => expect(kept(seg({ start: 10, end: 40 }))).toEqual([[10, 40]]))
  it('leaves the cuts out, in order, whatever order they were made in', () =>
    expect(kept(seg({ cuts: [[40, 50], [10, 20]] }))).toEqual([[0, 10], [20, 40], [50, 60]]))
  it('drops what a cut leaves too short to see', () => expect(kept(seg({ cuts: [[0.2, 60]] }))).toEqual([]))
  it('overlapping cuts count once', () => expect(kept(seg({ cuts: [[10, 30], [20, 40]] }))).toEqual([[0, 10], [40, 60]]))
})

describe('the edit', () => {
  const segs = [seg({ id: 'a', start: 100, end: 160, cuts: [[110, 120]] }), seg({ id: 'b', start: 10, end: 40, on: false }), seg({ id: 'c', start: 500, end: 530 })]
  it('is as long as the ticked segments, cuts left out', () => expect(editLen(segs)).toBe(50 + 30))
  it('plays the ticked segments in their order, not the video\'s', () =>
    expect(playlist(segs)).toEqual([{ seg: 'a', a: 100, b: 110 }, { seg: 'a', a: 120, b: 160 }, { seg: 'c', a: 500, b: 530 }]))
  it('jumps to the next part at the end of one, and stops after the last', () => {
    const list = playlist(segs)
    expect(step(list, 0, 105)).toEqual({ i: 0 })
    expect(step(list, 0, 110)).toEqual({ i: 1, seek: 120 })
    expect(step(list, 2, 530)).toEqual({ i: 2, stop: true })
  })
})

describe('editing', () => {
  it('moves a segment', () => expect(move(['a', 'b', 'c'], 2, 0)).toEqual(['c', 'a', 'b']))
  it('leaves the order alone for a move off the end', () => expect(move(['a', 'b'], 1, 2)).toEqual(['a', 'b']))
  it('joins a cut with one it touches, and keeps it inside the segment', () => {
    const s = addCut(addCut(seg({ start: 10, end: 50 }), 20, 30), 28, 60)
    expect(s.cuts).toEqual([[20, 50]])
  })
  it('5.45.0: a cut chosen backwards (to before from) cuts the same stretch', () => {
    expect(addCut(seg({ start: 10, end: 50 }), 30, 20).cuts).toEqual([[20, 30]])
  })
  it('skips a cut while a segment plays', () => {
    expect(pastCut(seg({ cuts: [[10, 20]] }), 12)).toBe(20)
    expect(pastCut(seg({ cuts: [[10, 20]] }), 25)).toBeNull()
  })
  it('turns a segment down in the player, never up', () => {
    expect(gainToVolume(0)).toBe(1)
    expect(gainToVolume(6)).toBe(1)
    expect(gainToVolume(-6)).toBeCloseTo(0.501, 2)
  })
})

describe('caption lines', () => {
  const words = [{ start: 1, end: 1.4, word: 'no' }, { start: 1.5, end: 1.9, word: 'way' }, { start: 2, end: 2.3, word: 'he' }, { start: 5, end: 5.5, word: 'did' }]
  it('groups the words heard in the segment, each line shown until the next (the last a moment past its last word)', () =>
    expect(linesFrom(words, 2, 0, 10)).toEqual([{ start: 1, end: 2, text: 'no way' }, { start: 2, end: 6.1, text: 'he did' }]))
  it('leaves out words outside the segment', () => expect(linesFrom(words, 3, 1.8, 4).map(l => l.text)).toEqual(['he']))
})

describe('merge (5.25.0)', () => {
  it('two segments side by side become one, named like the first', () => {
    const m = merge(seg({ id: 'a', name: 'Lunch', start: 0, end: 60 }), seg({ id: 'b', name: 'League', start: 60, end: 200 }))
    expect(m).toMatchObject({ id: 'a', name: 'Lunch', start: 0, end: 200, cuts: [] })
  })
  it('the gap between two apart is cut out, so it plays what the two played', () => {
    const m = merge(seg({ start: 0, end: 60 }), seg({ id: 'b', start: 100, end: 160 }))
    expect(m.cuts).toEqual([[60, 100]])
    expect(kept(m)).toEqual([[0, 60], [100, 160]])
  })
  it('keeps the stretches either had cut out', () => {
    const m = merge(seg({ start: 0, end: 60, cuts: [[10, 20]] }), seg({ id: 'b', start: 60, end: 120, cuts: [[90, 95]] }))
    expect(kept(m)).toEqual([[0, 10], [20, 90], [95, 120]])
  })
  it('works whichever comes first in the video, and overlapping ones count once', () => {
    const m = merge(seg({ start: 50, end: 100 }), seg({ id: 'b', start: 0, end: 70 }))
    expect([m.start, m.end, m.cuts]).toEqual([0, 100, []])
  })
  it('is ticked if either was', () => expect(merge(seg({ on: false }), seg({ id: 'b', start: 60, end: 90 })).on).toBe(true))
  it('in a list: the next one goes into it, the rest stay in order', () => {
    const list = [seg({ id: 'a', end: 10 }), seg({ id: 'b', start: 10, end: 20 }), seg({ id: 'c', start: 20, end: 30 })]
    expect(mergeNext(list, 0).map(s => [s.id, s.start, s.end])).toEqual([['a', 0, 20], ['c', 20, 30]])
    expect(mergeNext(list, 2)).toBe(list)
  })
})

describe('split (6.29.0)', () => {
  const s: Segment = { id: 'a', name: 'Boss fight', start: 100, end: 200, cuts: [[110, 120], [140, 160]], gain_db: 3, on: false,
    lines: [{ start: 101, end: 104, text: 'one' }, { start: 148, end: 152, text: 'two' }, { start: 180, end: 183, text: 'three' }] }
  const z: Segment = { ...s, id: 'z', name: 'After', start: 300, end: 400, cuts: [], lines: null }
  it('ends the segment there and puts a new one right under it; each side keeps its cuts, lines, volume and tick', () => {
    const [a, b, c] = split([s, z], 'a', 150, 'n')
    expect(a).toMatchObject({ id: 'a', name: 'Boss fight', start: 100, end: 150, cuts: [[110, 120], [140, 150]], gain_db: 3, on: false,
      lines: [{ text: 'one' }, { text: 'two', end: 150 }] })
    expect(b).toMatchObject({ id: 'n', name: 'Boss fight part 2', start: 150, end: 200, cuts: [[150, 160]], gain_db: 3, on: false, lines: [{ text: 'three' }] })
    expect(c).toBe(z)
    expect(editLen([a!, b!].map(x => ({ ...x, on: true })))).toBeCloseTo(editLen([{ ...s, on: true }]))      // nothing lost
  })
  it('says why it can not: outside, by an edge, or one side all cut out', () => {
    expect(cantSplit(s, 150)).toBeUndefined()
    expect(cantSplit(s, 250)).toMatch(/inside/)
    expect(cantSplit(s, 100.4)).toMatch(/at least a second/)
    expect(cantSplit({ ...s, cuts: [[100, 130]] }, 120)).toMatch(/cut out/)
    expect(split([s], 'a', 250, 'n')).toEqual([s])
  })
  it('names the new one after it, never the same as another', () => {
    expect(splitName('Boss fight', ['Boss fight'])).toBe('Boss fight part 2')
    expect(splitName('Boss fight part 2', ['Boss fight', 'boss fight Part 2'])).toBe('Boss fight part 3')
    expect(splitName('x'.repeat(80), [])).toHaveLength(80)
  })
})
