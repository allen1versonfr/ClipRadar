import { describe, expect, it } from 'vitest'
import { aim, backdrop, faceCrop, H, layout, lookOf, place, preset, stand, W } from './draw'

const wide = (t: string) => t.length * 60          // a letter is 0.6 of its height wide
const frame = (x: object = {}) => ({ id: '1', t: 1, title: '', words: 'we got *lost*', face: null, cam: null, round: 1, ...x })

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
  it('cuts the streamer out on four of the six and boxes two; without a cut-out they are all boxed', () => {
    const six = (x: object) => [0, 1, 2, 3, 4, 5].map(n => preset(frame(x), n).look)
    expect(six({ ...CAM, person })).toEqual(['cut', 'cut', 'box', 'cut', 'cut', 'box'])
    expect(six(CAM)).toEqual(Array(6).fill('box'))
    expect(six({})).toEqual(Array(6).fill('full'))
    expect(preset(frame({ face: [0.6, 0.2, 0.9, 0.8] }), 1)).toMatchObject({ look: 'full', side: 'left' })
    expect(preset(frame({ face: [0.1, 0.2, 0.4, 0.8] }), 0)).toMatchObject({ look: 'full', side: 'right' })
  })
  it('a look the frame picked cannot have falls back', () => {
    expect([lookOf(frame({ ...CAM, person }), 'cut'), lookOf(frame(CAM), 'cut'), lookOf(frame(), 'cut'), lookOf(frame(CAM), 'full')]).toEqual(['cut', 'box', 'full', 'full'])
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
  it('keeps the whole circle on the picture', () => expect(aim(-50, 9999)).toEqual({ x: 75, y: 645 }))
})
