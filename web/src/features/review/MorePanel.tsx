import { type ReactNode, useEffect, useRef, useState } from 'react'

/** What's used now and then, behind ⋯. Closes on Escape, a click elsewhere, or when what's inside asks. */
export function MorePanel({ label, children }: { label: string; children: (close: () => void) => ReactNode }) {
  const [open, setOpen] = useState(false)
  const wrap = useRef<HTMLDivElement>(null), btn = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false) }
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); btn.current?.focus() } }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key, true)
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', key, true) }
  }, [open])
  return (
    <div className="rv-more" ref={wrap}>
      <button ref={btn} className="ibtn" aria-expanded={open} aria-label={label} title={label} onClick={() => setOpen(o => !o)} data-testid="rv-more">⋯</button>
      <div className="rv-more-panel" role="group" aria-label={label} hidden={!open}>{children(() => { setOpen(false); btn.current?.focus() })}</div>
    </div>
  )
}
