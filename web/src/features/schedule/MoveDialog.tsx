import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import { PLAT_NAME, localOf, timeOf } from './schedule'

/** Move… on a post, and Pick a time… in Exports: a time of your own, or one of the next free posting times. A time
 *  that breaks the cap per day or the gap says why, and can be kept anyway (it's yours). */
export function MoveDialog({ title, platform, current, free, onPick, onClose, heading }: {
  title: string; platform: 'tiktok' | 'shorts'; current?: string | undefined; free: number[]
  onPick: (local: string, force: boolean) => Promise<void>; onClose: () => void; heading?: string
}) {
  const [val, setVal] = useState(current ?? (free[0] ? localOf(free[0]) : ''))
  const [why, setWhy] = useState('')
  const [busy, setBusy] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { box.current?.querySelector<HTMLInputElement>('input')?.focus() }, [])
  async function go(local: string, force = false) {
    setBusy(true); setWhy('')
    try { await onPick(local, force); onClose() } catch (e) {
      setWhy(e instanceof ApiError && e.status === 409 ? e.message : e instanceof Error ? e.message : String(e))
    } finally { setBusy(false) }
  }
  const day = (t: number) => new Date(t * 1000).toLocaleDateString('en-US', { weekday: 'short' })
  return (
    <div className="modal-back" onKeyDown={e => { if (e.key === 'Escape') onClose() }}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="mv-h" ref={box} data-testid="move-dialog">
        <h2 id="mv-h">{heading ?? `Move to another time`}</h2>
        <p>“{title}” on {PLAT_NAME[platform]}.</p>
        <label className="fld">When
          <input className="input" type="datetime-local" value={val} onChange={e => { setVal(e.target.value); setWhy('') }} data-testid="move-at" />
        </label>
        {free.length > 0 && (
          <div className="fld"><span className="lbl">Next free times</span>
            <div className="chips">{free.slice(0, 5).map(t => (
              <button key={t} className="btn sm" onClick={() => void go(localOf(t))}>{day(t)} {timeOf(localOf(t))}</button>))}</div>
          </div>
        )}
        {why && <p className="err-tx" role="alert" data-testid="move-why">{why}</p>}
        <div className="row modal-actions">
          <button className="btn" onClick={onClose} data-cancel>Cancel</button>
          {why ? <button className="btn primary" disabled={busy} onClick={() => void go(val, true)} data-testid="move-anyway">Keep this time anyway</button>
            : <button className="btn primary" disabled={busy || !val} onClick={() => void go(val)} data-testid="move-ok">Use this time</button>}
        </div>
      </div>
    </div>
  )
}
