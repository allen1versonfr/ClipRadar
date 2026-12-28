import { describe, expect, it } from 'vitest'
import { aim, backdrop, faceCrop, H, halves, layout, lookOf, place, preset, stand, tiles, W } from './draw'

const wide = (t: string) => t.length * 60          // a letter is 0.6 of its height wide
const frame = (x: object = {}) => ({ id: '1', t: 1, title: '', words: 'we got *lost*', face: null, face2: null as number[] | null, cam: null, round: 1, ...x })

describe('thumbnail', () => {
  it('puts starred words on a line of their own, in colour, and short words together', () => {
    expect(layout('this is *impossible* ok', wide).map(l => [l.text, l.hit])).toEqual([['THIS IS', false], ['IMPOSSIBLE', true], ['OK', false]])
    expect(layout('', wide)).toEqual([])
    expect(layout('**', wide)).toEqual([])
    expect(layout('half *open', wide).map(l => l.text)).toEqual(['HALF OPEN'])
  })
  it('fits any words in their side', () => {
    for (const w of ['a', '*supercalifragilistic* words', 'one two three four five six seven eight nine ten eleven']) {
      const l = layout(w, wide)
      expect(Math.max(...l.map(x => x.width))).toBeLessThanOrEqual(590.01)
      expect(l.reduce((n, x) => n + x.size * 0.98, 0)).toBeLessThanOrEqual(600.01)
    }
  })
  it("keeps a facecam's box inside the facecam, and any other inside the frame", () => {
    const c = faceCrop([0.05, 0.75, 0.12, 0.9], [0, 0.7, 0.2, 0.3], 1920, 1080, 60, 1)
    expect(c.x).toBeGreaterThanOrEqual(0)
    expect(c.x + c.w).toBeLessThanOrEqual(384.01)
    expect(c.y).toBeGreaterThanOrEqual(755.99)
    expect(c.y + c.h).toBeLessThanOrEqual(1080.01)
    const f = faceCrop([0.9, 0, 1, 0.2], null, 1920, 1080, 100, 1)
    expect([f.x + f.w <= 1920.01, f.y >= 0]).toEqual([true, true])
  })
  it('always fills the picture, whatever shape the video is', () => {
    for (const [w, h] of [[1920, 1080], [608, 1080], [1440, 1080]] as const) for (const size of [100, 250]) for (const fx of [320, 960]) {
      const r = place([0.4, 0.2, 0.6, 0.6], w, h, fx, size)
      expect(r.x <= 0 && r.y <= 0 && r.x + r.w >= W - 0.01 && r.y + r.h >= H - 0.01).toBe(true)
    }
  })
  const CAM = { face: [0.05, 0.8, 0.12, 0.95], cam: [0, 0.7, 0.2, 0.3] }
  const person = { box: [0, 0.7, 0.2, 0.3], left: false, right: true }
  it('mixes cut-outs, boxes and a call; two people in a frame get two calls', () => {
    const six = (x: object) => [0, 1, 2, 3, 4, 5].map(n => preset(frame(x), n).look)
    expect(six({ ...CAM, person })).toEqual(['cut', 'cut', 'call', 'react', 'cut', 'box'])
    expect(six(CAM)).toEqual(['box', 'box', 'call', 'box', 'box', 'box'])
    expect(six({ ...CAM, face2: [0.6, 0.2, 0.8, 0.5] })).toEqual(['box', 'box', 'call', 'box', 'split', 'call'])
    expect(preset(frame({ ...CAM, person }), 3)).toMatchObject({ look: 'react', other: '' })
    expect(preset(frame(CAM), 2)).toMatchObject({ other: '', color: '#ffe03c' })
    expect(preset(frame({ ...CAM, face2: [0.6, 0.2, 0.8, 0.5] }), 2).other).toBe('same')
    expect(six({})).toEqual(Array(6).fill('full'))
    expect(preset(frame({ face: [0.6, 0.2, 0.9, 0.8] }), 1)).toMatchObject({ look: 'full', side: 'left' })
    expect(preset(frame({ face: [0.1, 0.2, 0.4, 0.8] }), 0)).toMatchObject({ look: 'full', side: 'right' })
  })
  it('a look the frame picked cannot have falls back', () => {
    expect([lookOf(frame({ ...CAM, person }), 'cut'), lookOf(frame(CAM), 'cut'), lookOf(frame(), 'cut'), lookOf(frame(CAM), 'full'),
      lookOf(frame(CAM), 'react'), lookOf(frame(), 'split')]).toEqual(['cut', 'box', 'full', 'full', 'box', 'full'])
  })
  it('stands the cut-out on the bottom edge, and puts a side that cuts them off at the edge of the picture', () => {
    for (const size of [60, 100, 180]) {
      const r = stand(frame({ ...CAM, person }), 1920, 1080, 960, size)
      expect(r.y + r.h).toBeGreaterThanOrEqual(H)
      expect(r.x + r.w).toBeGreaterThan(W)
    }
  })
  it('keeps the facecam itself out of the background when it can, and still fills it', () => {
    for (const cam of [[0, 0.7, 0.2, 0.3], [0.75, 0, 0.25, 0.25], [0.3, 0.3, 0.5, 0.5]]) {
      const r = backdrop(cam, 1920, 1080)
      expect(r.x <= 0.01 && r.y <= 0.01 && r.x + r.w >= W - 0.01 && r.y + r.h >= H - 0.01).toBe(true)
    }
    const r = backdrop([0, 0.7, 0.2, 0.3], 1920, 1080)
    expect(r.x + 0.2 * r.w).toBeLessThanOrEqual(0.01)
  })
  it('lays a call out on the picture, and splits two people in one frame between their tiles', () => {
    for (const two of [true, false]) for (const side of ['left', 'right'] as const) for (const b of tiles(two, side))
      expect(b.x >= 0 && b.y >= 0 && b.x + b.w <= W && b.y + b.h <= H).toBe(true)
    expect(halves([0.25, 0.2, 0.375, 0.5], [0.625, 0.2, 0.75, 0.5])).toEqual([[0, 0, 0.5, 1], [0.5, 0, 0.5, 1]])
    expect(halves([0.625, 0.2, 0.75, 0.5], [0.25, 0.2, 0.375, 0.5])).toEqual([[0.5, 0, 0.5, 1], [0, 0, 0.5, 1]])
  })
  it('keeps the whole circle on the picture', () => expect(aim(-50, 9999)).toEqual({ x: 75, y: 645 }))
})
