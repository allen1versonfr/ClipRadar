import { describe, expect, it } from 'vitest'
import { type Box, dragEdge, hitBox, laneAt } from './VodTimeline'

const B = (id: string, start: number, end: number, lane: 0 | 1 | 2 = 0, edit = true): Box => ({ id, start, end, lane, kind: 'voice', edit })

describe('Export VOD and Segments timeline', () => {
  it('finds the edge under the pointer, within 7 px', () => {
    const boxes = [B('a', 10, 20), B('b', 30, 40)]
    expect(hitBox(boxes, 10.05, 0, 0.01)).toMatchObject({ box: { id: 'a' }, part: 's' })
    expect(hitBox(boxes, 19.95, -1, 0.01)).toMatchObject({ box: { id: 'a' }, part: 'e' })
    expect(hitBox(boxes, 15, 0, 0.01)).toMatchObject({ box: { id: 'a' }, part: 'body' })
    expect(hitBox(boxes, 15, 1, 0.01)).toBeNull()                         // the other row
    expect(hitBox(boxes, 25, 0, 0.01)).toBeNull()
  })
  it("a stretch that can't be moved has no edges to drag, but can still be picked", () => {
    expect(hitBox([B('a', 10, 20, 0, false)], 10, 0, 0.01)).toMatchObject({ part: 'body' })
  })
  it('the selected stretch wins where two meet', () => {
    const boxes = [B('a', 10, 20), B('b', 20, 30)]
    expect(hitBox(boxes, 20, 0, 0.01, 'b')).toMatchObject({ box: { id: 'b' }, part: 's' })
    expect(hitBox(boxes, 20, 0, 0.01, 'a')).toMatchObject({ box: { id: 'a' }, part: 'e' })
  })
  it('an edge stays inside the video and never crosses the other edge', () => {
    expect(dragEdge({ start: 10, end: 20 }, 's', -5, 100)).toEqual({ start: 0, end: 20 })
    expect(dragEdge({ start: 10, end: 20 }, 's', 25, 100)).toEqual({ start: 19.5, end: 20 })
    expect(dragEdge({ start: 10, end: 20 }, 'e', 150, 100)).toEqual({ start: 10, end: 100 })
    expect(dragEdge({ start: 10, end: 20 }, 'e', 3, 100)).toEqual({ start: 10, end: 10.5 })
  })
  it('5.23.0: the third row, for parts inside a segment, is its own row', () => {
    expect(laneAt(60, 3)).toBe(0)
    expect(laneAt(90, 3)).toBe(1)
    expect(laneAt(115, 3)).toBe(2)
    expect(laneAt(115, 2)).toBe(1)                                         // two rows: below the first is the second
    expect(laneAt(20, 3)).toBe(-1)
    const boxes = [B('outer', 0, 600, 1), B('inner', 100, 200, 2)]
    expect(hitBox(boxes, 100, 2, 0.01)).toMatchObject({ box: { id: 'inner' }, part: 's' })
    expect(hitBox(boxes, 0, 2, 0.01)).toBeNull()                           // the segment's edge is on the row above
    expect(hitBox(boxes, 100, 1, 0.01)).toMatchObject({ box: { id: 'outer' }, part: 'body' })
    expect(hitBox(boxes, 150, 2, 0.01)).toMatchObject({ box: { id: 'inner' }, part: 'body' })
  })
})
