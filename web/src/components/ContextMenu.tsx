import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

/** One line of a right-click menu. off: why it can't be used right now (greyed out, the reason under it). */
export interface MenuItem { label: string; fn: () => void; off?: string | undefined }
export interface MenuAt { x: number; y: number; label: string; items: MenuItem[] }

const GONE = ['scroll', 'wheel', 'blur', 'resize', 'hashchange'] as const

/** A right-click menu (6.29.0), at the pointer and kept inside the window. It goes when something is picked, on Escape or
 *  Tab, on a click anywhere else, and when anything scrolls or the window loses the front. Arrow keys move along it. */
export function ContextMenu({ at, onClose }: { at: MenuAt | null; onClose: () => void }) {
  return at && createPortal(<Menu key={`${at.x},${at.y}`} at={at} onClose={onClose} />, document.body)
}

function Menu({ at, onClose }: { at: MenuAt; onClose: () => void }) {
  const el = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState({ left: 0, top: 0 })
  const close = useRef(onClose)
  close.current = onClose
  useLayoutEffect(() => {
    // measured from where it lands at 0,0, so the app's zoom on big screens is taken into account (as in Tip)
    const m = el.current!, r = m.getBoundingClientRect(), k = r.width / m.offsetWidth || 1
    const x = Math.max(8, Math.min(at.x, innerWidth - r.width - 8)), y = Math.max(8, at.y + r.height + 8 > innerHeight ? at.y - r.height : at.y)
    setPos({ left: (x - r.left) / k, top: (y - r.top) / k })
  }, [at])
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    const first = el.current?.querySelector<HTMLElement>('button:not(:disabled)') ?? el.current
    first?.focus({ preventScroll: true })
    const gone = () => close.current()
    const away = (e: Event) => { if (!el.current?.contains(e.target as Node)) close.current() }
    for (const w of GONE) window.addEventListener(w, gone, { capture: true, passive: true })
    document.addEventListener('pointerdown', away, true)
    return () => {
      for (const w of GONE) window.removeEventListener(w, gone, { capture: true })
      document.removeEventListener('pointerdown', away, true)
      if (!document.activeElement || document.activeElement === document.body) before?.focus?.({ preventScroll: true })
    }
  }, [])
  function key(e: React.KeyboardEvent) {
    if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); onClose(); return }
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key]
    if (!step) return
    e.preventDefault()
    const all = [...el.current!.querySelectorAll<HTMLElement>('button:not(:disabled)')]
    all[(all.indexOf(document.activeElement as HTMLElement) + step + all.length) % all.length]?.focus()
  }
  return (
    <div ref={el} className="ctx-menu" role="menu" aria-label={at.label} tabIndex={-1} style={pos} data-testid="ctx-menu"
         onKeyDown={key} onContextMenu={e => e.preventDefault()}>
      {at.items.map(it => (
        <button key={it.label} role="menuitem" disabled={!!it.off} onClick={() => { onClose(); it.fn() }}>
          {it.label}{it.off && <small>{it.off}</small>}</button>
      ))}
    </div>
  )
}
