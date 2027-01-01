import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CamSeg, Clip } from '../../api/schemas'
import { RENDER_DEFAULTS, type RenderOpts } from '../../prefs'
import { boxesAt, camsAt, followsCams, mostCams, moveFix, nearbyCams, removeFix, useCams, withCams } from './cams'
import { drawLayout } from './draw'

const A = [0, 0.7, 0.2, 0.3], B = [0.7, 0, 0.3, 0.4], fa = [0.1, 0.85, 0.05, 0.1], fb = [0.85, 0.2, 0.1, 0.18]
const segs: CamSeg[] = [{ t: 100, rects: [A], faces: [fa], src: ['auto'] }, { t: 115, rects: [B, A], faces: [fb, null], src: ['fixed', 'added:2'] }]
const o = (p: Record<string, unknown> = {}) => ({ ...RENDER_DEFAULTS, ...p }) as RenderOpts

describe('looking for the facecam (6.52.1)', () => {
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })
  it('one look at a time, then only the newest one asked for: trims in a row leave the connections free for saving', async () => {
    vi.useFakeTimers()
    const starts: number[] = [], answer: Array<() => void> = []
    vi.stubGlobal('fetch', vi.fn((_: string, init: RequestInit) => new Promise(ok => {
      starts.push(JSON.parse(String(init.body)).start)
      answer.push(() => ok(new Response(JSON.stringify({ cams: [], reason: '', fixes: { boxes: 0, follow: [] }, available: true }))))
    })))
    const opts = o({ layout: 'split', cam_track: 'auto' }), clip = (start: number) => ({ pid: 'p', id: 1, start, end: 60 }) as Clip
    const { result, rerender } = renderHook(({ s }) => useCams(clip(s), undefined, opts, () => {}), { initialProps: { s: 1 } })
    const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(400) })
    await settle()
    for (const s of [2, 3, 4]) { rerender({ s }); await settle() }
    expect(starts).toEqual([1])
    answer[0]!()
    await settle()
    expect(starts).toEqual([1, 4])
    expect(result.current.loading).toBe(true)
    answer[1]!()
    await settle()
    expect(starts).toEqual([1, 4])
    expect(result.current.loading).toBe(false)
  })
  it('6.67.1: with the Layout tab open the boxes are looked for before a facecam layout is picked, and a face look never stands in for them', async () => {
    vi.useFakeTimers()
    const layouts: string[] = [], answer: Array<(cams: unknown[]) => void> = []
    vi.stubGlobal('fetch', vi.fn((_: string, init: RequestInit) => new Promise(ok => {
      layouts.push(JSON.parse(String(init.body)).opts.layout)
      answer.push(cams => ok(new Response(JSON.stringify({ cams, reason: '', fixes: { boxes: 0, follow: [] }, available: true }))))
    })))
    const clip = { pid: 'p', id: 1, start: 100, end: 160 } as Clip, stale = [0.4, 0.3, 0.2, 0.3]
    const { result, rerender } = renderHook(({ layout, tab }) => useCams(clip, undefined, o({ layout, cam: stale, cam_track: 'auto', track: 'auto' }), () => {}, tab),
      { initialProps: { layout: 'full', tab: false } })
    const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(400) })
    await settle()
    answer[0]!([])
    await settle()
    expect(layouts).toEqual(['full'])                    // the Layout tab isn't open: only who to follow
    rerender({ layout: 'full', tab: true })
    await settle()
    expect(layouts).toEqual(['full', 'split'])
    rerender({ layout: 'split', tab: true })             // picked before that look is done
    await settle()
    expect([result.current.cams, result.current.looking]).toEqual([null, true])
    answer[1]!([{ t: 0, rects: [A], faces: [fa], src: ['auto'] }])
    await settle()
    expect([result.current.cams?.segs[0]?.rects, result.current.looking, result.current.loading]).toEqual([[A], false, false])
    rerender({ layout: 'cam', tab: true })               // another facecam layout: on the webcam from the first moment
    expect([result.current.cams?.segs[0]?.rects, result.current.looking]).toEqual([[A], false])
  })
})

describe('facecams that follow by themselves (6.16.0)', () => {
  it('uses the boxes from the last change before the moment shown', () => {
    expect(camsAt(segs, 90)).toBe(segs[0])          // a clip trimmed to start earlier, until it's worked out again
    expect(camsAt(segs, 114.9)).toBe(segs[0])
    expect(camsAt(segs, 115)).toBe(segs[1])
    expect(camsAt([], 5)).toBeNull()
    expect(camsAt(null, 5)).toBeNull()
  })
  it('until a clip has been looked at, shows the camera where the nearest clip had it (6.40.3)', () => {
    const later: CamSeg[] = [{ t: 300, rects: [B], faces: [fb], src: ['auto'] }]
    expect(nearbyCams([later, segs], 130)).toEqual([{ t: 130, rects: [B], faces: [fb], src: ['fixed'] }])       // not the box added by hand
    expect(nearbyCams([segs, later], 290)![0]!.src).toEqual(['auto'])
    expect(nearbyCams([segs], 40)![0]!.rects).toEqual([A])        // a clip before it: where that one starts
    expect(nearbyCams([[], [{ t: 5, rects: [A], faces: [null], src: ['added:0'] }]], 5)).toBeNull()
  })
  it('a box that glides is drawn where the render has it by then (6.41.0)', () => {
    const s: CamSeg = { ...segs[0]!, rects: [A, B], moves: [[[100, 0, 0.7], [102, 0.2, 0.7], [104, 0.2, 0.5]], []] }
    expect(boxesAt(s, 99)).toEqual([[0, 0.7, 0.2, 0.3], B])
    expect(boxesAt(s, 101)[0]![0]).toBeCloseTo(0.1)
    expect(boxesAt(s, 103)[0]![1]).toBeCloseTo(0.6)
    expect(boxesAt(s, 200)[0]).toEqual([0.2, 0.5, 0.2, 0.3])
    expect(boxesAt(segs[0]!, 105)).toEqual([A])
  })
  it('only for layouts with a facecam, and only when it is on', () => {
    expect(followsCams(o())).toBe(true)
    expect(followsCams(o({ layout: 'full' }))).toBe(false)
    expect(followsCams(o({ aspect: '16:9' }))).toBe(false)          // Cam + game on a wide clip is the whole frame
    expect(followsCams(o({ cam_track: 'off' }))).toBe(false)
  })
  it('sends a dragged box as a correction of what it was around', () => {
    expect(moveFix(segs[0]!, 0, B)).toEqual({ do: 'move', face: fa, box: B })
    expect(moveFix(segs[1]!, 1, B)).toEqual({ do: 'change', i: 2, box: B })
    // 6.41.0: around the other camera found: that one's, not the one selected
    const two: CamSeg = { t: 0, rects: [A, B], faces: [fa, fb], src: ['auto', 'auto'] }
    expect(moveFix(two, 0, B)).toEqual({ do: 'move', face: fb, box: B })
    expect(removeFix(segs[1]!, 0)).toEqual({ do: 'remove', face: fb })
    expect(removeFix(segs[1]!, 1)).toEqual({ do: 'drop', i: 2 })
  })
  it('draws them in place of the drawn box, with captions in one place through the clip', () => {
    const drawn: number[][] = []
    const g = new Proxy({}, { get: (_, k) => k === 'drawImage' ? (_s: unknown, ...a: number[]) => { drawn.push(a) } : () => {}, set: () => true }) as unknown as CanvasRenderingContext2D
    const cam = o({ layout: 'cam' }), src = {} as CanvasImageSource
    const one = drawLayout(g, src, 1000, 1000, 540, 960, withCams(cam, segs[0]!.rects), null, null, 1, 0.4, mostCams(segs))
    expect(drawn).toHaveLength(1)
    const two = drawLayout(g, src, 1000, 1000, 540, 960, withCams(cam, segs[1]!.rects), null, null, 1, 0.4, mostCams(segs))
    expect(drawn).toHaveLength(3)
    expect([one, two]).toEqual([480, 480])
    expect(withCams(cam, [])).toBe(cam)
  })
})
