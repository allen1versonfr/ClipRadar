import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { api } from '../../api/client'
import { StreamerPage as Page, type StreamerRow } from '../../api/schemas'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const shown = (r: StreamerRow) => r.display || r.name
const counts = (r: StreamerRow) => [`${r.posts} post${r.posts === 1 ? '' : 's'}`, `${r.moments} moment${r.moments === 1 ? '' : 's'}`].join(', ')

/** Merge streamers (6.11.0, Phase 5): several names one streamer goes by (their VOD or clips channel, a YouTube
 *  handle) counted as one. You pick the name to keep; its status stays. Nothing is deleted, and Split on the kept
 *  streamer's page puts a name back. `others`: when set (a page's "Merge with…"), the streamer to merge with is
 *  picked from them; `picked` is then the page's own streamer. */
export function MergeDialog({ picked, rows, others, keep: keep0, onDone, onClose }: {
  picked: string[]; rows: StreamerRow[]; others?: StreamerRow[] | undefined; keep?: string | undefined
  onDone: (p: Page) => void; onClose: () => void
}) {
  const [extra, setExtra] = useState('')
  const names = [...picked, ...(extra ? [extra] : [])]
  const known = (n: string) => rows.find(r => r.name === n) ?? others?.find(r => r.name === n)
  const [keep, setKeep] = useState(keep0 ?? picked[0] ?? '')
  const [busy, setBusy] = useState(false)
  const [why, setWhy] = useState('')
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    box.current?.querySelector<HTMLElement>('select, input[type=radio]:checked')?.focus()
    return () => before?.focus()
  }, [])

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
    } else if (e.key === 'Tab') {           // keep the focus in the dialog
      const all = [...(box.current?.querySelectorAll<HTMLElement>('select, input[type=radio]:checked, button:not(:disabled)') ?? [])]
      const i = all.indexOf(document.activeElement as HTMLElement)
      e.preventDefault()
      all[(i + (e.shiftKey ? all.length - 1 : 1)) % all.length]?.focus()
    }
  }

  async function go() {
    setBusy(true); setWhy('')
    try {
      onDone(await api(Page, '/api/streamers/merge', { names, keep }))
      onClose()
    } catch (e) {
      setWhy(err(e))
    } finally {
      setBusy(false)
    }
  }

  const kept = known(keep)
  const keptName = kept ? shown(kept) : keep
  const otherStatus = names.filter(n => n !== keep).map(known).filter((r): r is StreamerRow => !!r?.status)
  return (
    <div className="modal-back" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal st-merge" role="dialog" aria-modal="true" aria-labelledby="mg-h" aria-describedby="mg-what"
           ref={box} onKeyDown={onKey} data-testid="merge-dialog">
        <h2 id="mg-h">{others ? `Merge ${keptName} with another streamer` : 'Merge streamers'}</h2>
        {others && (
          <label className="fld">Merge with
            <select className="input" value={extra} onChange={e => { setExtra(e.target.value); setWhy('') }} data-testid="merge-with">
              <option value="">Pick a streamer…</option>
              {others.map(r => <option key={r.name} value={r.name}>{shown(r)} ({counts(r)})</option>)}
            </select>
          </label>
        )}
        {names.length > 1 && (
          <fieldset className="fld st-keep" data-testid="merge-keep">
            <legend className="lbl">Name to keep</legend>
            {names.map(n => {
              const r = known(n)
              return (
                <label key={n} className="chk">
                  <input type="radio" name="mg-keep" value={n} checked={keep === n} onChange={() => setKeep(n)} />
                  <span>{r ? shown(r) : n} <span className="t2">{r ? counts(r) : ''}{r?.status ? ` · ${r.status_word}` : ''}</span></span>
                </label>
              )
            })}
          </fieldset>
        )}
        <p id="mg-what" className="t1">
          {names.length > 1
            ? `Everything is counted together on ${keptName}'s page: moments, posts, views, channels and the log, and in History. `
              + `${keptName}'s status${kept?.status ? ` (${kept.status_word})` : ''} stays.`
              + (otherStatus.length ? ` ${otherStatus.map(shown).join(' and ')}'s status and notes are kept with ${otherStatus.length === 1 ? 'it' : 'them'} and shown on the page.` : '')
              + ' Nothing is deleted: Split on the page puts a name back as it was.'
            : 'Pick the streamer to merge with.'}
        </p>
        {why && <p className="err-tx" role="alert" data-testid="merge-why">{why}</p>}
        <div className="row modal-actions">
          <button className="btn" onClick={onClose} data-testid="merge-cancel">Cancel</button>
          <button className="btn primary" disabled={busy || names.length < 2} onClick={() => void go()} data-testid="merge-ok">
            {names.length > 2 ? `Merge ${names.length} into ${keptName}` : `Merge into ${keptName}`}</button>
        </div>
      </div>
    </div>
  )
}
