import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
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
    expect(tip.hasAttribute('data-open')).toBe(true)
    fireEvent.scroll(window)
    expect(tip.hasAttribute('data-open')).toBe(false)              // not left behind over what scrolled there
    fireEvent.pointerLeave(tip.parentElement!)
    fireEvent.pointerEnter(tip.parentElement!)
    expect(tip.hasAttribute('data-open')).toBe(true)               // shown again next time the pointer rests on it
    fireEvent.pointerLeave(tip.parentElement!)
    expect(tip.hasAttribute('data-open')).toBe(false)
  })
  it('5.20.1: only ever shown when opened (and placed), never by the stylesheet on its own', async () => {
    const css = (await import('node:fs')).readFileSync('src/styles/app.css', 'utf8')   // vitest runs from web/
    expect(css).toContain('.tip-bubble[data-open] { display: block')
    expect(css).not.toMatch(/\.tip:(hover|focus-within|has\([^)]*\)) > \.tip-bubble/)
  })
  it('5.20.1: a clicked checkbox keeps no bubble once the pointer has gone, whatever happens to its focus later', () => {
    render(<label><Tip text="Adds Clip Radar to the programs Windows opens."><input type="checkbox" /></Tip>Open when Windows starts</label>)
    const box = screen.getByRole('checkbox'), tip = screen.getByRole('tooltip')
    // as in the browser: a click's focus isn't the keyboard's (jsdom counts any focus as :focus-visible)
    const real = Element.prototype.matches
    const spy = vi.spyOn(Element.prototype, 'matches').mockImplementation(function (this: Element, q: string) {
      return q === ':focus-visible' ? false : real.call(this, q)
    })
    fireEvent.pointerEnter(tip.parentElement!)
    box.focus()
    fireEvent.click(box)
    fireEvent.pointerLeave(tip.parentElement!)
    expect(tip.hasAttribute('data-open')).toBe(false)
    spy.mockRestore()                                               // a key pressed later, the window back in front:
    fireEvent.keyDown(box, { key: 'Shift' })                        // now it's the keyboard's focus, with no focus event
    expect(tip.hasAttribute('data-open')).toBe(false)
  })
  it("5.20.1: the keyboard's focus arriving opens it", () => {
    render(<Tip text="Explains."><button>Go</button></Tip>)
    screen.getByRole('button').focus()                              // jsdom: :focus-visible, as a Tab would be
    expect(screen.getByRole('tooltip').hasAttribute('data-open')).toBe(true)
  })
  it('5.24.0: shown only once placed on its setting: opened with nothing to place it on, it never shows in the corner', async () => {
    const css = (await import('node:fs')).readFileSync('src/styles/app.css', 'utf8')
    expect(css).toContain('.tip-bubble[data-open] { display: block; visibility: hidden; }')
    expect(css).toContain('.tip-bubble[data-open][data-placed] { visibility: visible;')
    render(<Tip text="Explains."><button>Go</button></Tip>)
    const tip = screen.getByRole('tooltip'), wrap = tip.parentElement!
    // jsdom lays nothing out: opened, but not placed, so not shown
    fireEvent.pointerEnter(wrap)
    expect(tip.hasAttribute('data-open') && !tip.hasAttribute('data-placed')).toBe(true)
    fireEvent.pointerLeave(wrap)
    // laid out, as in the app: placed by its setting, then it shows
    const w = vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(100)
    const box = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      return (this === wrap ? { left: 300, right: 340, top: 400, bottom: 420, width: 40, height: 20 }
        : { left: 0, right: 100, top: 0, bottom: 30, width: 100, height: 30 }) as DOMRect
    })
    fireEvent.pointerEnter(wrap)
    expect(tip.hasAttribute('data-placed')).toBe(true)
    expect([tip.style.left, tip.style.top]).toEqual(['270px', '362px'])        // above it, centred, not at 0, 0
    w.mockRestore(); box.mockRestore()
  })
  it.each([['the window losing the front', () => fireEvent.blur(window)], ['another page', () => fireEvent(window, new HashChangeEvent('hashchange'))],
    ['a click somewhere', () => fireEvent.pointerDown(document.body)], ['the window resized', () => fireEvent(window, new Event('resize'))],
    ['the app hidden', () => fireEvent(document, new Event('visibilitychange'))]])(
    '5.24.0: an open bubble goes with %s, though the pointer never left its setting', (_, happen) => {
      render(<Tip text="Explains."><button>Go</button></Tip>)
      const tip = screen.getByRole('tooltip')
      fireEvent.pointerEnter(tip.parentElement!)
      expect(tip.hasAttribute('data-open')).toBe(true)
      happen()
      expect(tip.hasAttribute('data-open') || tip.hasAttribute('data-placed')).toBe(false)
    })
  it("5.24.1: placed again when its screen finishes sliding in, so it doesn't jump away from its setting", () => {
    render(<Tip text="Explains."><button>Go</button></Tip>)
    const tip = screen.getByRole('tooltip'), wrap = tip.parentElement!
    const w = vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(100)
    // mid-slide the screen has a transform, so the bubble at 0,0 lands at the screen's corner (here 200, -500: Settings
    // scrolled down); once the slide ends it lands at the window's corner
    let origin = { x: 200, y: -500 }
    const box = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      if (this === wrap) return { left: 300, right: 340, top: 400, bottom: 420, width: 40, height: 20 } as DOMRect
      const x = parseFloat(tip.style.left) + origin.x, y = parseFloat(tip.style.top) + origin.y
      return { left: x, right: x + 100, top: y, bottom: y + 30, width: 100, height: 30 } as DOMRect
    })
    fireEvent.pointerEnter(wrap)
    expect([tip.style.left, tip.style.top]).toEqual(['70px', '862px'])         // right for the sliding screen
    origin = { x: 0, y: 0 }
    fireEvent.animationEnd(document.body)                                       // the slide ends
    expect([tip.style.left, tip.style.top]).toEqual(['270px', '362px'])        // still on its setting
    // closed, it no longer listens
    fireEvent.pointerLeave(wrap)
    origin = { x: 200, y: -500 }
    fireEvent.animationEnd(document.body)
    expect(tip.style.left).toBe('270px')
    w.mockRestore(); box.mockRestore()
  })
  it("5.24.1: a setting's name with a \"?\" in it still names its box, and clicking the \"?\" leaves the box alone", () => {
    render(<label><span>At most a day <Help label="At most a day" text="The most clips a day." /></span><input type="checkbox" /></label>)
    const box = screen.getByRole('checkbox', { name: /At most a day/ })                 // the label is the box's
    expect(box.closest('label')!.control).toBe(box)
    fireEvent.click(screen.getByText('At most a day', { exact: false }))
    expect((box as HTMLInputElement).checked).toBe(true)                               // its name goes to the box
    fireEvent.click(screen.getByRole('button', { name: 'What this does' }))
    expect((box as HTMLInputElement).checked).toBe(true)                               // the "?" doesn't
  })
})
