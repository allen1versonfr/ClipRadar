import { useId, useState } from 'react'
import { api } from '../../api/client'
import { HistoryLabels, MomentCallbacks, type HistoryLabel, type HistoryRow } from '../../api/schemas'
import { SrcStrip } from '../../components/SrcStrip'
import { useToast } from '../../components/Toasts'
import { qClass } from '../review/model'
import { fmtCount } from '../exports/postViews'
import { useLoad } from './useLoad'
import { STAGE_WORD, SITE_WORD, bestWords, clock, dayOf, familyWords, sourceWords } from './history'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** One moment in History: its title (opens its family), who and where, its labels, its stage, and its best number. */
export function MomentRow({ r, open, onToggle, accounts, labels, onLabels, picked, onPick }: {
  r: HistoryRow; open: boolean; onToggle: () => void; accounts: Record<string, string>; labels: string[]
  onLabels: (id: number, labels: HistoryLabel[]) => void
  /** picking clips for a compilation: ticked or not; undefined when not picking */
  picked?: boolean | undefined; onPick?: () => void
}) {
  const id = useId()
  const hasFile = r.versions.some(v => v.file === 'present')
  const b = bestWords(r.best)
  const fam = familyWords(r)
  const where = [r.game, r.stream.started_at ? dayOf(r.stream.started_at) : r.when ? dayOf(r.when) : '',
    r.start != null ? `at ${clock(r.start)}` : ''].filter(Boolean)
  return (
    <li className={`hs-item${open ? ' open' : ''}`} data-testid="history-row" data-moment={r.moment_id}>
      <div className="hs-row">
        <div className="hs-main">
          {picked !== undefined && <label className="hs-tick">
            <input type="checkbox" checked={picked} disabled={!hasFile && !picked} onChange={onPick} data-testid="history-pick" />
            <span className="t2">{picked ? 'In the compilation' : hasFile ? 'Add to the compilation' : 'Not rendered, so it can’t be added'}</span></label>}
          <button className="hs-open" aria-expanded={open} aria-controls={`${id}-d`} onClick={onToggle} data-testid="history-open">
            <span className="t1">{r.title || 'Untitled moment'}</span>
          </button>
          <div className="t2 hs-where">
            {r.streamer && <a className="name-link" href={`#streamers/${encodeURIComponent(r.streamer)}`}>{r.streamer}</a>}
            {where.map(w => <span key={w}>{w}</span>)}
            {fam && <span>{fam}</span>}
          </div>
          <SrcStrip at={r.start ?? r.peak} len={r.stream.duration} />
          {!!r.labels.length && <div className="hs-labels" role="group" aria-label="Labels">
            {r.labels.map(l => <span key={l.label} className="hs-label">{l.label}</span>)}</div>}
        </div>
        <div className="hs-stage t2" data-testid="history-stage">{STAGE_WORD[r.stage] ?? r.stage}</div>
        <div className="hs-best">
          {b.score != null
            ? <span className={`qpill ${qClass(b.score)}`} title={`Score ${b.score} of 100`}>{b.main}</span>
            : <span className={`hs-num${b.tone ? ` ${b.tone}` : ''}`}>{b.main}</span>}
          {b.sub && <span className="t2">{b.sub}</span>}
        </div>
      </div>
      {open && <Family r={r} id={`${id}-d`} accounts={accounts} labels={labels} onLabels={onLabels} />}
    </li>
  )
}

function Family({ r, id, accounts, labels, onLabels }: {
  r: HistoryRow; id: string; accounts: Record<string, string>; labels: string[]; onLabels: (id: number, labels: HistoryLabel[]) => void
}) {
  return (
    <div className="hs-family" id={id} data-testid="history-family">
      {r.reason && <p className="t2 hs-reason">{r.reason}</p>}
      {(r.skip_why || r.found_by) && <p className="t2" data-testid="history-picked">
        {[r.skip_why && `You skipped it: ${r.skip_why.toLowerCase()}`, r.found_by && `Found by Clip Radar ${r.found_by}`].filter(Boolean).join(' · ')}</p>}
      <Connects id={r.moment_id} />
      <div className="hs-fam-cols">
        <section aria-label="Versions">
          <h3>Versions</h3>
          {r.versions.length ? <ul className="hs-list">
            {r.versions.map(v => <li key={v.version_id}>
              {v.title || 'Rendered'}<span className="t2"> · {SITE_WORD[v.platform] ?? 'Clip'}{v.rendered_at ? ` · ${dayOf(v.rendered_at)}` : ''}
                {v.length != null ? ` · ${Math.round(v.length)} s` : ''}{v.file === 'deleted' ? ' · file deleted' : ''}</span></li>)}
          </ul> : <p className="t2">Not rendered.</p>}
        </section>
        <section aria-label="Posts">
          <h3>Posts</h3>
          {r.posts.length ? <ul className="hs-list">
            {r.posts.map(p => <li key={p.post_id}>
              <a href={`#results/${p.post_id}`} className="name-link">{SITE_WORD[p.platform] ?? p.platform}{accounts[p.account] ? ` ${accounts[p.account]}` : ''}</a>
              {/* no leading "·": on a phone these numbers wrap under the link as one piece */}
              <span className="t2">{[p.posted_at ? dayOf(p.posted_at) : '', p.gone ? 'deleted' : p.views != null ? `${fmtCount(p.views)} views` : '',
                p.pct != null ? `better than ${p.pct}%` : ''].filter(Boolean).join(' · ')}</span>
            </li>)}
          </ul> : <p className="t2">Not posted.</p>}
        </section>
      </div>
      <div className="row wrap hs-fam-foot">
        {r.link
          ? <a className="btn sm" href={r.link} target="_blank" rel="noreferrer" data-testid="history-source">{sourceWords(r)}</a>
          : <span className="t2">{r.stream.platform === 'local' || r.stream.kind === 'file' || !r.stream.source ? 'From a video on this PC: no link to open.' : 'No link to this point of the stream.'}</span>}
      </div>
      <LabelEditor r={r} labels={labels} onLabels={onLabels} />
    </div>
  )
}

/** 6.15.0: the running jokes in this moment, and where else they were said (callbacks.of_moment). Nothing when none. */
function Connects({ id }: { id: number }) {
  const d = useLoad(() => api(MomentCallbacks, `/api/history/callbacks?moment=${id}`), String(id))
  if (!d.data?.links.length) return null
  return (
    <section aria-label="Connects to" data-testid="history-connects">
      <h3>Connects to</h3>
      {d.data.links.map(l => <div key={l.phrase}>
        <p className="t2 hs-reason">“{l.phrase}” was also said in {l.count === 1 ? 'another moment' : `${l.count} other moments`}:</p>
        <ul className="hs-list">{l.moments.map(m => <li key={m.moment_id}>
          {m.link ? <a className="name-link" href={m.link} target="_blank" rel="noreferrer">{m.title || 'Untitled moment'}</a> : m.title || 'Untitled moment'}
          <span className="t2"> · {dayOf(m.when)}{m.start != null ? ` at ${clock(m.start)}` : ''}</span></li>)}</ul>
      </div>)}
    </section>
  )
}

/** The moment's labels, each with a way to take it off (it stays off), and a box to add your own. */
function LabelEditor({ r, labels, onLabels }: { r: HistoryRow; labels: string[]; onLabels: (id: number, labels: HistoryLabel[]) => void }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const listId = useId()
  async function send(label: string, on: boolean) {
    setBusy(true)
    try {
      const out = await api(HistoryLabels, '/api/history/label', { moment_id: r.moment_id, label, on })
      onLabels(r.moment_id, out.labels)
      if (on) setText('')
    } catch (e) {
      toast(err(e), 'err')
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="hs-label-edit" role="group" aria-label="Labels of this moment">
      <h3>Labels</h3>
      <div className="row wrap">
        {r.labels.map(l => (
          <span key={l.label} className="hs-label edit">
            {l.label}{l.by === 'auto' && <span className="t2">· found</span>}
            <button className="ibtn" aria-label={`Take off ${l.label}`} title="Take this label off. It stays off." disabled={busy}
                    onClick={() => void send(l.label, false)} data-testid="history-label-remove">×</button>
          </span>
        ))}
        {!r.labels.length && <span className="t2">No labels.</span>}
      </div>
      <form className="row wrap" onSubmit={e => { e.preventDefault(); if (text.trim()) void send(text.trim(), true) }}>
        <input className="input" list={listId} value={text} onChange={e => setText(e.target.value)} maxLength={40}
               placeholder="Wholesome, Drama…" aria-label="Add a label" data-testid="history-label-input" />
        <datalist id={listId}>{labels.map(l => <option key={l} value={l} />)}</datalist>
        <button className="btn sm" disabled={busy || !text.trim()} data-testid="history-label-add">Add label</button>
      </form>
    </div>
  )
}
