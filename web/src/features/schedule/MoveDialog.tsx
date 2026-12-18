import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import type { BestTimes } from '../../api/schemas'
import { SURE } from '../results/Learned'
import { HourStrip } from './BestTimesRow'
import { bestLine, isBestHour, lineText, nextBestSlot } from './best'
import { PLAT_NAME, localOf, timeOf, whenLabel } from './schedule'

/** Move… on a post, and Pick a time… in Exports: a time of your own, or one of the next free posting times. A time
 *  that breaks the cap per day or the gap says why, and can be kept anyway (it's yours).
 *  6.12.1: given the platform's best times (Schedule's Move…, and Exports' Pick a time… since 6.12.2), it marks the best hours and offers the next best slot. */
export function MoveDialog({ title, platform, current, free, onPick, onClose, heading, best, now }: {
  title: string; platform: 'tiktok' | 'shorts'; current?: string | undefined; free: number[]
  onPick: (local: string, force: boolean) => Promise<void>; onClose: () => void; heading?: string
  /** the platform's best times: undefined leaves them out, null is "worked out later" */
  best?: BestTimes | null | undefined
  now?: number | undefined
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
  const line = best === undefined ? null : bestLine(best)
  const slot = best ? nextBestSlot(best, now ?? Date.now() / 1000, free) : null
  const picked = /T(\d\d):/.exec(val)?.[1]
  const pickedHour = picked ? Number(picked) : null
  return (
    <div className="modal-back" onKeyDown={e => { if (e.key === 'Escape') onClose() }}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="mv-h" ref={box} data-testid="move-dialog">
        <h2 id="mv-h">{heading ?? `Move to another time`}</h2>
        <p>“{title}” on {PLAT_NAME[platform]}.</p>
        <label className="fld">When
          <input className="input" type="datetime-local" value={val} onChange={e => { setVal(e.target.value); setWhy('') }} data-testid="move-at" />
        </label>
        {line && (
          <div className="fld best-pick" data-testid="move-best">
            <span className="lbl">Best hours on {PLAT_NAME[platform]}</span>
            {line.kind === 'best' && best && <HourStrip bt={best} picked={pickedHour} />}
            <p className="fine" data-testid="move-best-line">
              {line.kind === 'best' ? <>Your posts did best {line.text.replace(/^best /, '')}{' '}
                <span className={`rs-sure ${line.sure}`} title={SURE[line.sure][1]}>({SURE[line.sure][0].toLowerCase()})</span>.
                {pickedHour != null && <> {isBestHour(best, pickedHour) ? 'The time picked is a best hour.' : 'The time picked isn\u2019t a best hour.'}</>}</>
                : <>{lineText(line).replace(/^\w/, c => c.toUpperCase())}.</>}
            </p>
            {slot != null && (
              <div className="chips">
                <button className="btn sm" data-testid="move-next-best" onClick={() => { setVal(localOf(slot)); setWhy('') }}>
                  Next best time: {whenLabel(localOf(slot), new Date((now ?? Date.now() / 1000) * 1000))}</button>
              </div>
            )}
          </div>
        )}
        {free.length > 0 && (
          <div className="fld"><span className="lbl">Next free times</span>
            <div className="chips">{free.slice(0, 5).map(t => {
              const good = isBestHour(best, new Date(t * 1000).getHours())
              return (
                <button key={t} className={`btn sm${good ? ' best' : ''}`} onClick={() => void go(localOf(t))}>
                  {day(t)} {timeOf(localOf(t))}{good && <span className="best-mark"> · best hour</span>}</button>
              )
            })}</div>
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
