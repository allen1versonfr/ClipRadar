import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { FREQS } from '../features/home/LiveCard'
import { LAYOUTS } from '../features/review/StylePanels'
import { Seg } from './Seg'
import { Help, placeTip, Tip } from './Tip'

afterEach(cleanup)

describe('a setting explained when the pointer rests on it (5.7.4)', () => {
  it("each option's explanation goes with it, and is read out with it", () => {
    render(<Seg label="Quality" value="fast" onChange={() => {}}
                options={[['fast', 'Fast', 'Quickest to make.'], ['high', 'Best', 'The sharpest picture.']]} />)
    const fast = screen.getByRole('radio', { name: 'Fast' })
    const tip = document.getElementById(fast.getAttribute('aria-describedby')!)
    expect(tip?.getAttribute('role')).toBe('tooltip')
    expect(tip?.textContent).toBe('Quickest to make.')
  })
  it('5.8.4 (issue 139): every layout and every "How many clips" (live, and each target) says what it does', () => {
    for (const [, label, hint] of [...LAYOUTS, ...FREQS]) expect(hint, label).toMatch(/\w{3,}.*\./)
    render(<Seg label="Layout" value="blur" onChange={() => {}} options={LAYOUTS} />)
    const blur = screen.getByRole('radio', { name: 'Blur fit' })
    expect(document.getElementById(blur.getAttribute('aria-describedby')!)?.textContent).toMatch(/never cropped/)
  })
  it('an option without one is left as it is', () => {
    render(<Seg label="Size" value="a" onChange={() => {}} options={[['a', 'A'], ['b', 'B']]} />)
    expect(screen.getByRole('radio', { name: 'A' }).getAttribute('aria-describedby')).toBeNull()
    expect(screen.queryByRole('tooltip')).toBeNull()
  })
  it('a "?" for a setting whose control carries none', () => {
    render(<><span>Size</span><Help label="Size" text="Original copies the picture." /></>)
    const dot = screen.getByRole('button', { name: 'What this does' })
    // its name doesn't repeat the setting's: looking the setting up by name finds the setting, not the "?"
    expect(screen.queryByLabelText(/Size/)).toBeNull()
    expect(document.getElementById(dot.getAttribute('aria-describedby')!)?.textContent).toBe('Original copies the picture.')
  })
  it('5.15.1: the bubble stays inside the window, and goes below a control at the top', () => {
    const at = { left: 100, right: 120, top: 300, bottom: 316 }
    expect(placeTip(at, 200, 60, 1200, 800)).toEqual({ x: 10, y: 232 })                  // above, centred
    expect(placeTip({ ...at, left: 0, right: 16 }, 200, 60, 1200, 800).x).toBe(8)       // not past the left edge
    expect(placeTip({ ...at, left: 1180, right: 1196 }, 200, 60, 1200, 800).x).toBe(992) // nor the right one
    expect(placeTip({ ...at, top: 20, bottom: 36 }, 200, 60, 1200, 800).y).toBe(44)     // no room above: below
    expect(placeTip(at, 200, 60, 1200, 800, true).x).toBe(100)                          // start: from its left edge
  })
  it('no text: just the control', () => {
    render(<Tip text=""><button>Go</button></Tip>)
    expect(screen.getByRole('button', { name: 'Go' }).parentElement?.className ?? '').not.toContain('tip')
  })
  it('5.19.1: a bubble goes when something scrolls under it, and comes back with the pointer', () => {
    render(<Tip text="Starts with Windows."><button>Start</button></Tip>)
    const tip = screen.getByRole('tooltip')
    fireEvent.pointerEnter(tip.parentElement!)
    fireEvent.scroll(window)
    expect(tip.style.display).toBe('none')                       // not left behind over what scrolled there
    fireEvent.pointerLeave(tip.parentElement!)
    expect(tip.style.display).toBe('')                           // shown again next time the pointer rests on it
    fireEvent.pointerEnter(tip.parentElement!)
    fireEvent.pointerLeave(tip.parentElement!)
    fireEvent.scroll(window)
    expect(tip.style.display).toBe('')                           // nothing hidden once the pointer has gone
  })
  it('5.19.1: shown for the keyboard, not for a click (a clicked "?" kept its bubble up)', async () => {
    const css = (await import('node:fs')).readFileSync('src/styles/app.css', 'utf8')   // vitest runs from web/
    expect(css).toContain('.tip:has(:focus-visible) > .tip-bubble')
    expect(css).not.toContain('.tip:focus-within > .tip-bubble')
  })
})
