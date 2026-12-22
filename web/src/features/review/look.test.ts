import { describe, expect, it } from 'vitest'
import { RENDER_DEFAULTS, type RenderOpts } from '../../prefs'
import { drawLayout } from './draw'
import { LOOK_OPTIONS, LOOKS, lookFilter, lookValues } from './look'

// the same table as tests/test_look.py (the render's side)
const CASES: Array<[string, number, [number, number, number] | null]> = [
  ['none', 100, null], ['nope', 100, null], ['bright', 0, null],
  ['bright', 100, [1.22, 0.92, 1.15]], ['bright', 50, [1.11, 0.96, 1.075]], ['vivid', 100, [1.02, 1.08, 1.3]],
  ['punchy', 100, [1.03, 1.2, 1.1]], ['soft', 100, [1.03, 0.9, 0.85]], ['bw', 100, [1, 1.08, 0]], ['bw', 25, [1, 1.02, 0.75]],
]
const o = (over: object) => ({ ...RENDER_DEFAULTS, ...over }) as RenderOpts

describe('looks', () => {
  it('come to the same numbers as the render', () => {
    for (const [look, look_amount, want] of CASES) {
      const got = lookValues({ look, look_amount })
      if (!want) expect(got).toBeNull()
      else want.forEach((w, i) => expect(got![i]).toBeCloseTo(w, 9))
    }
  })
  it('off by default, and every option is one the render knows', () => {
    expect(lookFilter(RENDER_DEFAULTS)).toBe('')
    expect(LOOK_OPTIONS.map(x => x[0])).toEqual(['none', ...Object.keys(LOOKS)])
    expect(lookFilter({ look: 'bw' })).toBe('saturate(0.0000) contrast(1.0800) brightness(1.0000)')
    expect(lookFilter({ look: 'vivid' })).toBe('contrast(1.0800) brightness(1.0200) saturate(1.3000)')
  })
  it('go once over the finished picture, in every layout, and not at all when off', () => {
    for (const layout of ['split', 'full', 'cam', 'blur', 'square', 'square_cam']) {
      const drawn: Array<[unknown, string]> = [], canvas = {}
      const g = { canvas, filter: 'none', drawImage: (src: unknown) => { drawn.push([src, g.filter]) }, fillRect: () => {},
        save: () => {}, restore: () => { g.filter = 'none' } }
      const draw = (over: object) => {
        drawn.length = 0
        return drawLayout(g as unknown as CanvasRenderingContext2D, {} as CanvasImageSource, 1920, 1080, 540, 960, o({ layout, ...over }), null, null)
      }
      const off = draw({}), plain = drawn.length
      expect(drawn.every(([src, f]) => src !== canvas && f === 'none')).toBe(true)
      expect(draw({ look: 'vivid' })).toBe(off)                    // captions sit where they did
      expect(drawn).toHaveLength(plain + 1)
      expect(drawn.at(-1)).toEqual([canvas, lookFilter({ look: 'vivid' })])
      expect(g.filter).toBe('none')                                // nothing drawn after it is coloured
    }
  })
})
