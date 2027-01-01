import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { Reminder } from '../../api/schemas'
import { Help, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { getPref, setPref } from '../../prefs'
import { plural, type Draft } from './draft'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const nth = (n: number) => `${n}${['st', 'nd', 'rd'][n % 10 - 1] && ![11, 12, 13].includes(n) ? ['st', 'nd', 'rd'][n % 10 - 1] : 'th'}`
const date = (t: number) => new Date(t * 1000).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })

function useSend(onChanged: () => void) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const send = async (body: object) => {
    setBusy(true)
    try { await api(Reminder, '/api/compilation/reminder', body); onChanged() }
    catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    finally { setBusy(false) }
  }
  return { busy, send }
}

/** 6.77.0: how often you make a compilation, beside the screen's name. */
export function RemindMe({ r, onChanged }: { r: Reminder; onChanged: () => void }) {
  const { busy, send } = useSend(onChanged)
  return (
    <div className="cp-remind">
      <span className="th-help">Remind me <Help label="Remind me" text="On the day you pick, the bar at the bottom says your compilation is due, on every screen. Open Compilations and the clips since your last one are picked already. Nothing is made until you press Make the video. Clip Radar has to be open to remind you." /></span>
      <select className="input" aria-label="How often" value={r.every} disabled={busy} data-testid="cp-every"
              onChange={e => void send({ every: e.target.value, day: e.target.value === 'month' ? 1 : 0 })}>
        <option value="">Never</option><option value="week">Every week</option><option value="month">Every month</option>
      </select>
      {r.every && <select className="input" aria-label="On which day" value={r.day} disabled={busy} data-testid="cp-day"
                          onChange={e => void send({ every: r.every, day: Number(e.target.value) })}>
        {r.every === 'week' ? DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)
          : <>{Array.from({ length: 28 }, (_, i) => <option key={i} value={i + 1}>{nth(i + 1)}</option>)}<option value={0}>Last day</option></>}
      </select>}
      {r.every && !r.due && <span className="t2" data-testid="cp-next">Next: {date(r.next)}</span>}
    </div>
  )
}

/** 6.77.0: the compilation is due. Its clips go in by themselves, once, when you have none picked. */
export function Due({ r, draft, setDraft, onPick, onChanged }: {
  r: Reminder; draft: Draft; setDraft: (p: (d: Draft) => Partial<Draft>) => void; onPick: () => void; onChanged: () => void
}) {
  const { busy, send } = useSend(onChanged)
  const pick = () => setDraft(d => d.moments.length ? { moments: [...new Set([...d.moments, ...r.moments])] } : { moments: r.moments, order: 'oldest', best: false })
  const empty = !draft.moments.length
  useEffect(() => {
    if (!r.moments.length || getPref('compilationDue', 0) === r.due) return
    setPref('compilationDue', r.due)
    if (empty) pick()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [r.due])
  const n = r.moments.length, has = r.moments.filter(id => draft.moments.includes(id)).length
  const since = r.last ? 'since your last one' : `from the ${r.every} before`
  return (
    <div className="cp-due" role="status" data-testid="cp-due">
      <p><b>Your {r.every}ly compilation is due.</b> {!n ? `No new clips ${since}.`
        : has === n ? `${plural(n, 'clip')} ${since}, picked and ready to check.` : `${plural(n, 'clip')} ${since}, ${has || 'none'} of them picked.`}</p>
      {has < n && <button className="btn sm" onClick={() => { pick(); onPick() }} data-testid="cp-due-pick">Pick {n === 1 ? 'it' : `all ${n}`}</button>}
      <Tip text={`Hides this until the next one is due, on ${date(r.next)}. Your picked clips stay.`}>
        <button className="btn sm ghost" disabled={busy} onClick={() => void send({ skip: true })} data-testid="cp-due-skip">Not this time</button></Tip>
    </div>
  )
}
