import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { OldShorts as OldShortsView, Ok } from '../../api/schemas'
import { useConfirm } from '../../components/Confirm'
import { Help } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { openUrl } from '../settings/openUrl'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const KIND: Record<string, string> = { segment: 'Segment', compilation: 'Compilation', vod: 'Full VOD' }
const SAID: Record<string, string> = {
  set: 'Set', had: 'Already had one, left as it was', failed: 'Couldn’t be set', 'not listed': 'YouTube didn’t offer that video',
  missing: 'YouTube didn’t show Related video',
}
const done = (state: string) => state === 'set' || state === 'had'
const shorts = (n: number) => `${n} Short${n === 1 ? '' : 's'}`

const TIP = 'The link YouTube shows on a Short, to one of your own long videos. Each Short gets the uploaded segment it’s in, else a '
  + 'compilation with it, else the stream’s full VOD. Looking for matches opens nothing. Setting them takes about a minute a Short, in Clip '
  + 'Radar’s own browser window, and waits while you record a live stream.'

/** 6.71.0: the long video each of your uploaded Shorts would link to (src/related_old.py), to look over and change, then set. */
export function OldShorts() {
  const confirm = useConfirm()
  const toast = useToast()
  const [view, setView] = useState<OldShortsView>()
  const [picks, setPicks] = useState<Record<string, string>>({})
  const [all, setAll] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const running = !!view?.job.running

  async function load() {
    try {
      setView(await api(OldShortsView, '/api/related/old'))
      setError('')
    } catch (e) { setError(err(e)) }
  }
  async function act(body: unknown) {
    setBusy(true)
    try {
      await api(Ok, '/api/related/old', body)
      await load()
    } catch (e) { setError(err(e)) }
    setBusy(false)
  }
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => void load(), 3000)
    return () => clearInterval(t)
  }, [running])

  const of = (s: OldShortsView['shorts'][number]) => picks[s.id] ?? s.match
  const todo = view?.shorts.filter(s => of(s) && !done(s.state)) ?? []
  const without = view?.shorts.filter(s => !s.match && !picks[s.id]).length ?? 0
  const rows = view?.shorts.filter(s => all || s.match || picks[s.id] !== undefined) ?? []

  async function set() {
    if (!await confirm({ title: `Set Related video on ${shorts(todo.length)}?`, ok: 'Set Related video',
      body: 'This changes them on YouTube, one at a time. A Short that has a Related video already is left as it is.' })) return
    await act({ picks: Object.fromEntries(todo.map(s => [s.id, of(s)])) })
  }

  return (
    <section className="rs-more rs-old" aria-labelledby="rs-old-h" data-testid="old-shorts">
      <span className="th-help"><h2 id="rs-old-h">Related video on older Shorts</h2><Help label="Related video on older Shorts" text={TIP} /></span>
      <p className="muted">Link the Shorts you’ve already uploaded to the long videos they’re from.</p>
      <div className="row wrap">
        {!view && <button className="btn sm" disabled={busy} onClick={() => { setBusy(true); void load().then(() => setBusy(false)) }}>{busy ? 'Looking…' : 'Look for matches'}</button>}
        {view && !running && todo.length > 0 && <button className="btn sm primary" disabled={busy} onClick={() => void set()}>Set Related video on {shorts(todo.length)}</button>}
        {running && <button className="btn sm" disabled={busy} onClick={() => void act({ stop: true })}>Stop</button>}
      </div>
      {running && <p className="st" role="status">{view.job.at} of {view.job.total} done. {view.job.step}</p>}
      {error && <p className="err-tx" role="alert">{error}</p>}
      {view?.job.error && !running && <p className="warn-tx" role="status">{view.job.error}</p>}
      {view && !view.shorts.length && <p className="hint">No uploaded Shorts yet. Find Shorts links in YouTube Studio adds the ones Clip Radar doesn’t know.</p>}
      {rows.length > 0 && (
        <ul className="rs-old-list">
          {rows.map(s => (
            <li key={s.id}>
              <a href={s.url} onClick={e => { e.preventDefault(); void openUrl(s.url, toast) }}>{s.title || 'Short'}</a>
              {done(s.state) ? <span className="muted">{SAID[s.state]}</span> : (
                <span className="pick">
                  <select className="input" aria-label={`Related video for ${s.title || 'this Short'}`} value={of(s)} disabled={running}
                          onChange={e => setPicks(p => ({ ...p, [s.id]: e.target.value }))}>
                    <option value="">None</option>
                    {view?.options.map(o => <option key={o.id} value={o.id}>{`${KIND[o.kind] ?? 'Video'}: ${o.title}${o.id === s.match ? ' (match)' : ''}`}</option>)}
                  </select>
                  {s.state && <span className="warn-tx">{SAID[s.state] ?? s.state}</span>}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {view && (without > 0 || all) && (
        <button className="btn ghost sm" aria-expanded={all} onClick={() => setAll(a => !a)}>
          {all ? 'Hide the ones without a match' : `Show ${shorts(without)} without a match`}
        </button>
      )}
    </section>
  )
}
