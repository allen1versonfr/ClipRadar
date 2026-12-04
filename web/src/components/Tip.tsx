import { cloneElement, isValidElement, useEffect, useId, useRef, type ReactElement, type ReactNode } from 'react'

type Box = { left: number; top: number; right: number; bottom: number }

/** Where a bubble w by h goes for a control at `at`, in a window vw by vh (5.15.1): above the control, centred on it
 *  (or from its left edge with start), kept 8 px inside the window; below it when there's no room above. */
export function placeTip(at: Box, w: number, h: number, vw: number, vh: number, start = false) {
  const gap = 8
  const want = start ? at.left : (at.left + at.right) / 2 - w / 2
  const x = Math.max(gap, Math.min(want, vw - w - gap))
  const above = at.top - gap - h
  const y = above >= gap ? above : Math.min(at.bottom + gap, Math.max(gap, vh - h - gap))
  return { x, y }
}

/** What closes an open bubble, and where it's heard: anything scrolling, the window losing the front or changing size,
 *  the page changing, the app hidden, a click anywhere (on the setting too: it's been read, and the click does something). */
const GONE: Array<[string, () => EventTarget]> = [['scroll', () => window], ['blur', () => window], ['resize', () => window],
  ['hashchange', () => window], ['popstate', () => window], ['visibilitychange', () => document], ['pointerdown', () => document]]

/** What moves an open bubble's setting without anything scrolling, so the bubble is placed again (5.24.1): a screen
 *  finishing its slide in (app.css, screen-in). While a screen slides it has a transform, and a fixed box inside one is
 *  placed from the screen's corner, not the window's: a bubble placed then was off by as much as the screen is from the
 *  window's corner (and by how far it's scrolled) once the slide ended, away from its setting or in the window's corner. */
const MOVED = ['animationend', 'animationcancel', 'transitionend']

/** A short explanation that comes up when the pointer rests on a setting, or it has the keyboard's focus (5.7.4).
 *  Wraps the control itself; the text is also read out with it (aria-describedby). No text: the control as it is.
 *  5.15.1: the bubble is fixed to the window and placed when it shows, so a panel that scrolls or the window's edge
 *  no longer cuts it off. */
export function Tip({ text, children, wide, start }: { text?: ReactNode; children: ReactElement; wide?: boolean; start?: boolean }) {
  const id = useId()
  const wrap = useRef<HTMLSpanElement>(null)
  const bubble = useRef<HTMLSpanElement>(null)
  // one handler for the life of the tip, so it can be taken off again (and is, when the tip goes).
  // 5.24.0: it also goes when the window loses the front, the page changes (another screen, another Settings page),
  // the window is resized, or there's a click somewhere else: none of those moves the pointer off the setting, so the
  // bubble could be left up over whatever came next
  const placeNow = useRef<() => void>(() => {})
  const again = useRef(() => placeNow.current())
  const off = () => {
    for (const [what, on] of GONE) on().removeEventListener(what, hide.current, { capture: true })
    for (const what of MOVED) document.removeEventListener(what, again.current, { capture: true })
  }
  const hide = useRef(() => {
    bubble.current?.removeAttribute('data-open')
    bubble.current?.removeAttribute('data-placed')
    off()
  })
  useEffect(() => off, [])
  if (!text || !isValidElement(children)) return children
  const child = cloneElement(children as ReactElement<{ 'aria-describedby'?: string }>, { 'aria-describedby': id })
  const place = () => {
    const b = bubble.current, t = wrap.current
    if (!b || !t || !b.hasAttribute('data-open') || !b.offsetWidth) return   // not open, or no layout (tests)
    const at = t.getBoundingClientRect()
    // 5.19.1: a control that isn't on screen any more (its section closed, its page left) has no bubble
    if (!at.width && !at.height) { hide.current(); return }
    // measured from where it lands at 0,0: the app's zoom on big screens (tokens.css) and a screen still easing in
    // (a transform) both move and scale a fixed box, and this takes both into account
    b.style.left = '0px'; b.style.top = '0px'
    const o = b.getBoundingClientRect(), k = o.width / b.offsetWidth || 1
    const { x, y } = placeTip(at, o.width, o.height, innerWidth, innerHeight, start)
    b.style.left = `${(x - o.left) / k}px`; b.style.top = `${(y - o.top) / k}px`
    b.setAttribute('data-placed', '')   // 5.24.0: only now can it show (app.css): never unplaced, in the window's corner
  }
  placeNow.current = place
  // 5.20.1: the bubble shows only when it's opened here, and it's placed as it opens. Before, the stylesheet showed it
  // on its own whenever its control had the keyboard's focus: a checkbox clicked earlier gets that as soon as a key is
  // pressed or the window comes back to the front, with no focus event, so the bubble came up unplaced, in the window's
  // top corner, and stayed there. It goes when the pointer leaves, the focus moves on, or anything scrolls under it.
  const open = () => {
    bubble.current?.setAttribute('data-open', '')
    place(); requestAnimationFrame(place)
    for (const [what, on] of GONE) on().addEventListener(what, hide.current, { capture: true, passive: true })
    for (const what of MOVED) document.addEventListener(what, again.current, { capture: true, passive: true })
  }
  const keyboard = (el: EventTarget) => {
    try { return (el as Element).matches(':focus-visible') } catch { return false }
  }
  return (
    // start (5.9.0): the bubble starts at the control's left edge instead of centring on it
    <span ref={wrap} className={'tip' + (wide ? ' tip-wide' : '')} onPointerEnter={open}
          onFocus={e => { if (keyboard(e.target)) open() }}
          onWheel={hide.current} onPointerLeave={() => { if (!wrap.current?.contains(document.activeElement) || !keyboard(document.activeElement!)) hide.current() }}
          onBlur={() => { if (!wrap.current?.matches(':hover')) hide.current() }}>
      {child}
      <span ref={bubble} role="tooltip" id={id} className="tip-bubble">{text}</span>
    </span>
  )
}

/** A small "?" next to a setting's name, for a setting whose control can't carry the explanation itself.
 *  Its own name never repeats the setting's ("What this does", the explanation read with it): a name with the setting
 *  in it would be found in place of the setting itself by anything looking the setting up by its name.
 *  5.24.1: not a <button>. A setting's name and its box are often one <label>, and a label belongs to the first
 *  button, box or list inside it: the "?" took the label, so the box had no name (a screen reader read "At most a day"
 *  as nothing) and clicking the setting's name went to the "?" instead of its box. A click on the "?" itself doesn't
 *  go on to the label's box either (preventDefault). */
export function Help({ text, label }: { text: ReactNode; label: string }) {
  return (
    <Tip text={text} wide>
      <span role="button" tabIndex={0} className="help-dot" aria-label="What this does" data-help={label}
            onClick={e => e.preventDefault()}>?</span>
    </Tip>
  )
}

/** Rank by (audio ↔ chat), on Home's video card and Review's stream tools (5.29.0). */
export const RANK_BY_TIP = 'How much chat counts against the stream\'s own sound (loudness, laughter, screams). A chat of only a few '
  + 'messages a minute (a small stream) counts for up to half of what you set here, and laughter and screams for a bit more: '
  + 'there, one regular typing a few times says less than the streamer laughing.'
