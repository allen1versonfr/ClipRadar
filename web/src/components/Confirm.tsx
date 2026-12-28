import { AnimatePresence, motion, useIsPresent } from 'motion/react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { useTimings } from '../motion'

export interface Ask {
  title: string
  body: string
  ok?: string
  /** the second button's words (5.11.0: a question with a real "no", like "Not now"); Cancel by default */
  cancel?: string
  /** a destructive action: the button is red and Cancel has the focus, so Enter doesn't do it */
  danger?: boolean
}

const ConfirmContext = createContext<(a: Ask) => Promise<boolean>>(() => Promise.resolve(false))

/** "Are you sure?" before an action that can't be undone (the original page's ask()). */
export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState<Ask & { resolve: (v: boolean) => void }>()
  const confirm = useCallback((a: Ask) => new Promise<boolean>(resolve => setOpen({ ...a, resolve })), [])
  const close = (v: boolean) => {
    open?.resolve(v)
    setOpen(undefined)
  }
  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {/* 6.42.0: it fades away after an answer instead of vanishing (it still comes in as before, from the CSS) */}
      <AnimatePresence>{open && <Dialog key="ask" ask={open} onClose={close} />}</AnimatePresence>
    </ConfirmContext.Provider>
  )
}

function Dialog({ ask, onClose }: { ask: Ask; onClose: (v: boolean) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const before = useRef<HTMLElement | null>(null)
  // answered and fading: it takes no more clicks or keys, it's no longer a dialog to a screen reader, and the focus goes
  // back at once, not when it's gone
  const present = useIsPresent()
  const tm = useTimings()
  useEffect(() => {
    before.current = document.activeElement as HTMLElement | null
    box.current?.querySelector<HTMLButtonElement>(ask.danger ? '[data-cancel]' : '[data-ok]')?.focus()
    return () => before.current?.focus()
  }, [ask])
  useEffect(() => {
    if (present) return
    before.current?.focus()
    before.current = null           // once: not again when it's finally gone, by then you may be somewhere else
  }, [present])
  function onKey(e: KeyboardEvent) {
    if (!present) return
    if (e.key === 'Escape') {
      e.preventDefault()
      onClose(false)
    } else if (e.key === 'Tab') {           // keep the focus in the dialog
      const b = [...(box.current?.querySelectorAll('button') ?? [])]
      const i = b.indexOf(document.activeElement as HTMLButtonElement)
      e.preventDefault()
      b[(i + (e.shiftKey ? b.length - 1 : 1)) % b.length]?.focus()
    }
  }
  return (
    <motion.div className="modal-back" initial={false} exit={{ opacity: 0, transition: tm.leave }}
                inert={!present} {...(present ? {} : { 'aria-hidden': true })} style={{ pointerEvents: present ? 'auto' : 'none' }}
                onMouseDown={e => { if (present && e.target === e.currentTarget) onClose(false) }}>
      <div className="modal" role="alertdialog" aria-modal="true" aria-labelledby="ask-title" aria-describedby="ask-body"
           ref={box} onKeyDown={onKey}>
        <h2 id="ask-title">{ask.title}</h2>
        <p id="ask-body">{ask.body}</p>
        <div className="row modal-actions">
          <button className="btn" data-cancel data-testid="confirm-no" onClick={() => { if (present) onClose(false) }}>{ask.cancel ?? 'Cancel'}</button>
          <button className={`btn ${ask.danger ? 'danger' : 'primary'}`} data-ok data-testid="confirm-yes" onClick={() => { if (present) onClose(true) }}>{ask.ok ?? 'OK'}</button>
        </div>
      </div>
    </motion.div>
  )
}

export const useConfirm = () => useContext(ConfirmContext)
