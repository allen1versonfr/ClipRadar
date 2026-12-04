import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { tagShift } from './Overview'

describe('5.30.1: Moments layout glitches', () => {
  it("the whole-stream bar's hover time stays inside the bar at either end", () => {
    expect(tagShift(3, 1000)).toBe('0')            // at the very start it hangs to the right of the pointer
    expect(tagShift(500, 1000)).toBe('-50%')       // centred in the middle
    expect(tagShift(997, 1000)).toBe('-100%')      // and to the left at the very end
  })

  it('with a clip open, the clip list fits above the whole-stream bar and scrolls inside', () => {
    const css = readFileSync('src/styles/app.css', 'utf8')   // vitest runs from web/
    const wide = css.slice(css.indexOf('@media (min-width: 1001px)'))
    expect(wide).toContain('.review:has(.rv-main.has-insp) > .rv-grid > .rv-list { max-height: 100%; min-height: 0; }')
    expect(wide).toMatch(/\.rv-list > \.rv-rows \{[^}]*min-height: 0;[^}]*max-height: none;/)
  })
})
