import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import { HistoryFacets, HistoryPage, HistoryQuestions, type HistoryFilters, type HistoryLabel, type HistoryQuestion, type HistoryRow } from '../../api/schemas'
import { EmptyState } from '../../components/EmptyState'
import { Seg } from '../../components/Seg'
import { Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { getPref, setPref } from '../../prefs'
import { Analytics, AnalyticsHelp } from './Analytics'
import { EMPTY, SORTS, STAGES, coverageLine, isEmpty, queryString, sameFilters, withFilters } from './history'
import { useDraft } from '../compilations/draft'
import { MomentRow } from './MomentRow'
import { Pick } from './Pick'
import { Missed } from './Missed'
import { RunningJokes } from './RunningJokes'
import { StreamSearch } from './StreamSearch'
import { ToConfirm } from './ToConfirm'
import { useLoad } from './useLoad'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const PAGE = 100
const loadFacets = () => api(HistoryFacets, '/api/history/facets')
type Tab = 'moments' | 'streams' | 'confirm'
const TABS: Tab[] = ['moments', 'streams', 'confirm']

/** 6.11.0 (Phase 5): History. Every moment Clip Radar has found, searchable and filtered, each with its family
 *  (versions and posts), its best number and a link to the source at that second; saved questions; how they did;
 *  and the posts made before Clip Radar kept a history, to confirm. */
export function HistoryView() {
  const facets = useLoad(loadFacets, 'facets')
  const [f, setF] = useState<HistoryFilters>(() => ({ ...EMPTY, ...getPref<Partial<HistoryFilters>>('historyFilters', {}) }))
  const [typed, setTyped] = useState(f.q)
  const [tab, setTab] = useState<Tab>(() => getPref<Tab>('historyTab', 'moments') === 'streams' ? 'streams' : 'moments')
  const [showAnalytics, setShowAnalytics] = useState(() => getPref<boolean>('historyAnalytics', false))

  // the search box asks once typing pauses, not on every key
  useEffect(() => {
    if (typed === f.q) return
    const t = setTimeout(() => setF(x => ({ ...x, q: typed })), 250)
    return () => clearTimeout(t)
  }, [typed, f.q])
  useEffect(() => { setPref('historyFilters', f) }, [f])
  // while Clip Radar is still reading folders (the status line says more will show up), ask again now and then
  const busy = facets.data?.status ?? ''
  const reloadFacets = facets.reload
  useEffect(() => {
    if (!busy) return
    const t = setInterval(reloadFacets, 4000)
    return () => clearInterval(t)
  }, [busy, reloadFacets])
  const open = (t: Tab) => { setTab(t); setPref('historyTab', t) }
  const set = (patch: Partial<HistoryFilters>) => setF(x => ({ ...x, ...patch }))

  const fd = facets.data
  const off = fd && (fd.ledger === 'off' || fd.ledger === 'broken')
  const toConfirm = fd?.to_confirm ?? 0
  const head = (
    <header className="view-head hs-head">
      <h1 id="hs-title">History</h1>
      {!off && <input className="input hs-search" type="search" value={typed} onChange={e => setTyped(e.target.value)}
             placeholder={tab === 'streams' ? 'A word, or "a phrase in quotes"' : 'Search what was said, titles, streamers, games'}
             aria-label={tab === 'streams' ? 'Search everything said and written in chat' : 'Search your moments'} spellCheck={false}
             data-testid="history-search" />}
    </header>
  )
  if (facets.state === 'error' && !fd) {
    return <section className="history" aria-labelledby="hs-title">{head}<p className="banner err" role="alert" data-testid="history-error">{facets.error}</p></section>
  }
  if (!fd) {
    return <section className="history" aria-labelledby="hs-title" aria-busy="true">{head}<p className="muted pad" data-testid="history-loading">Loading…</p></section>
  }
  if (off) {
    return <section className="history" aria-labelledby="hs-title">{head}
      <EmptyState title="Clip Radar's history is off" testId="history-off">History is built from the record Clip Radar keeps of every moment, render and post. It's switched off or couldn't be opened, so there's nothing to show.</EmptyState></section>
  }
  if (!fd.moments && !fd.coverage.posts) {
    return <section className="history" aria-labelledby="hs-title">{head}
      {fd.status && <p className="hint pad" role="status">{fd.status}</p>}
      <EmptyState title="No moments yet" testId="history-empty" action={{ href: '#home', label: 'Find moments in a stream' }}>
        Every moment Clip Radar finds is kept here, with what was said, whether you kept it, and how its posts did, even after the video is deleted.
      </EmptyState></section>
  }
  return (
    <section className="history" aria-labelledby="hs-title">
      {head}
      {fd.status && <p className="hint hs-status" role="status" data-testid="history-status">{fd.status}</p>}
      <div className="seg hs-tabs" role="tablist" aria-label="History" onKeyDown={e => {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
        const next = TABS[(TABS.indexOf(tab) + (e.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length]!
        open(next)
        document.getElementById(`hs-tab-${next}`)?.focus()
      }}>
        <button role="tab" id="hs-tab-moments" aria-selected={tab === 'moments'} tabIndex={tab === 'moments' ? 0 : -1} aria-controls="hs-panel" className={tab === 'moments' ? 'on' : ''}
                onClick={() => open('moments')} data-testid="history-tab-moments">Moments <span className="t2 tnum">{fd.moments.toLocaleString()}</span></button>
        <Tip text="Everything said on your saved streams, and their chat, not only the moments Clip Radar found.">
          <button role="tab" id="hs-tab-streams" aria-selected={tab === 'streams'} tabIndex={tab === 'streams' ? 0 : -1} aria-controls="hs-panel" className={tab === 'streams' ? 'on' : ''}
                  onClick={() => open('streams')} data-testid="history-tab-streams">Whole streams</button></Tip>
        <button role="tab" id="hs-tab-confirm" aria-selected={tab === 'confirm'} tabIndex={tab === 'confirm' ? 0 : -1} aria-controls="hs-panel" className={tab === 'confirm' ? 'on' : ''}
                onClick={() => open('confirm')} data-testid="history-tab-confirm">To confirm {toConfirm > 0 && <span className="t2 tnum">{toConfirm.toLocaleString()}</span>}</button>
      </div>
      <div id="hs-panel" role="tabpanel" aria-labelledby={`hs-tab-${tab}`} className="hs-body">
        {tab === 'streams' ? <StreamSearch f={f} set={set} facets={fd} /> : tab === 'confirm'
          ? <>{coverageLine(fd.coverage) && <p className="t2 hs-cover" data-testid="history-coverage">{coverageLine(fd.coverage)}</p>}
              <ToConfirm onChanged={facets.reload} /></>
          : <Moments f={f} count={fd.moments} set={set} setF={next => { setF(next); setTyped(next.q) }} facets={fd} reloadFacets={facets.reload}
                     showAnalytics={showAnalytics} setShowAnalytics={v => { setShowAnalytics(v); setPref('historyAnalytics', v) }} />}
      </div>
    </section>
  )
}

function Moments({ f, count, set, setF, facets, reloadFacets, showAnalytics, setShowAnalytics }: {
  f: HistoryFilters; count: number; set: (p: Partial<HistoryFilters>) => void; setF: (f: HistoryFilters) => void; facets: HistoryFacets
  reloadFacets: () => void; showAnalytics: boolean; setShowAnalytics: (v: boolean) => void
}) {
  const qs = queryString(f)
  const [extra, setExtra] = useState<HistoryRow[]>([])
  const [more, setMore] = useState<'idle' | 'loading' | string>('idle')
  // the list is asked again when the filters change, and when moments were added (an import running)
  const key = `${qs}|${count}`
  const page = useLoad(() => api(HistoryPage, withFilters('/api/history', f)), key)
  const [open, setOpen] = useState<Set<number>>(new Set())
  const [jokes, setJokes] = useState(false)
  const [missed, setMissed] = useState(false)
  // 6.24.0: ticking clips here adds them to the video being put together on Compilations
  const [picking, setPicking] = useState(false)
  const [draft, setDraft] = useDraft()
  const [patched, setPatched] = useState<Record<number, HistoryLabel[]>>({})
  useEffect(() => { setExtra([]); setMore('idle'); setOpen(new Set()); setPatched({}) }, [key])
  const accounts = useMemo(() => Object.fromEntries(facets.accounts.map(a => [a.account, a.name || a.account])), [facets.accounts])
  const labelNames = useMemo(() => [...new Set([...facets.auto_labels, ...facets.labels.map(l => l.label)])], [facets])

  const d = page.data
  const rows = useMemo(() => [...(d?.rows ?? []), ...extra].map(r => (patched[r.moment_id] ? { ...r, labels: patched[r.moment_id]! } : r)),
    [d, extra, patched])
  const showMore = useCallback(async () => {
    setMore('loading')
    try {
      const next = await api(HistoryPage, withFilters('/api/history', f, { offset: rows.length, limit: PAGE }))
      setExtra(x => [...x, ...next.rows])
      setMore('idle')
    } catch (e) {
      setMore(err(e))
    }
  }, [f, rows.length])
  const toggleStage = (s: string) => set({ stages: f.stages.includes(s) ? f.stages.filter(x => x !== s) : [...f.stages, s] })

  return (
    <>
      <Questions f={f} setF={setF} questions={facets.questions} onSaved={reloadFacets} />
      <div className="hs-filters" role="group" aria-label="Filters">
        <div className="hs-stages" role="group" aria-label="Stage">
          {STAGES.map(([v, l, hint]) => (
            <Tip key={v} text={hint}>
              <button className={`btn sm hs-chip${f.stages.includes(v) ? ' on' : ''}`} aria-pressed={f.stages.includes(v)} onClick={() => toggleStage(v)}
                      data-testid={`history-stage-${v}`}>{l} {d && <span className="tnum t2">{(d.stages[v] ?? 0).toLocaleString()}</span>}</button>
            </Tip>
          ))}
        </div>
        <div className="hs-selects">
          <Pick label="Streamer" value={f.streamer} onChange={v => set({ streamer: v })} options={facets.streamers.map(s => [s.name, `${s.name} (${s.moments})`])} testId="history-streamer" />
          {!!facets.games.length && <Pick label="Game" value={f.game} onChange={v => set({ game: v })} options={facets.games.map(g => [g.game, `${g.game} (${g.moments})`])} testId="history-game" />}
          {facets.accounts.length > 1 && <Pick label="Account" value={f.account} onChange={v => set({ account: v })} options={facets.accounts.map(a => [a.key, `${a.platform === 'youtube' ? 'YouTube' : 'TikTok'} ${a.name || a.account}`])} testId="history-account" />}
          <Pick label="Label" value={f.label} onChange={v => set({ label: v })} options={facets.labels.map(l => [l.label, `${l.label} (${l.moments})`])} testId="history-label"
                help="Found: Clip Radar labels moments from what it heard and how chat reacted (Funny, Rage, Unexpected, Awkward, Chat interaction, Gameplay). Yours: add any label to a moment from its row. A label you take off stays off." />
          <label className="hs-date">From<input className="input" type="date" value={f.since} max={f.until || undefined} onChange={e => set({ since: e.target.value })} data-testid="history-since" /></label>
          <label className="hs-date">To<input className="input" type="date" value={f.until} min={f.since || undefined} onChange={e => set({ until: e.target.value })} data-testid="history-until" /></label>
        </div>
        <div className="row wrap hs-sortbar">
          <span className="t2">Sort by</span>
          <Seg label="Sort by" value={f.sort} options={SORTS} onChange={v => set({ sort: v })} />
          {!isEmpty(f) && <button className="btn sm ghost" onClick={() => setF({ ...EMPTY, sort: f.sort })} data-testid="history-clear">Clear filters</button>}
        </div>
      </div>

      <div className="hs-summary">
        <p className="hs-count" role="status" data-testid="history-count">
          {d ? `${d.total.toLocaleString()} moment${d.total === 1 ? '' : 's'}` : ' '}
          {f.special === 'did_well' && <span className="t2"> above your usual, not on the other platform yet</span>}
        </p>
        <button className="btn sm ghost" aria-expanded={showAnalytics} onClick={() => setShowAnalytics(!showAnalytics)} data-testid="history-analytics-toggle">
          {showAnalytics ? 'Hide how they did' : 'How they did'}</button>
        <AnalyticsHelp />
        <Tip text={f.streamer ? 'Unusual phrases they keep coming back to on different streams.' : 'Pick a streamer above first: running jokes are one streamer’s own.'}>
          <button className="btn sm ghost" aria-expanded={jokes && !!f.streamer} disabled={!f.streamer} onClick={() => setJokes(!jokes)} data-testid="history-jokes-toggle">
            {jokes && f.streamer ? 'Hide running jokes' : 'Running jokes'}</button></Tip>
        <Tip text="Moments viewers clipped, or you added yourself, that Clip Radar hadn’t suggested.">
          <button className="btn sm ghost" aria-expanded={missed} onClick={() => setMissed(!missed)} data-testid="history-missed-toggle">
            {missed ? 'Hide what it missed' : 'What it missed'}</button></Tip>
        <Tip text="Tick rendered clips here, with these filters, to add them to the video you’re putting together on Compilations.">
          <button className="btn sm ghost" aria-pressed={picking} onClick={() => setPicking(!picking)} data-testid="history-compile">Pick for a compilation</button></Tip>
      </div>
      <Analytics filters={f} open={showAnalytics} />
      {missed && <Missed streamer={f.streamer} />}
      {jokes && f.streamer && <RunningJokes streamer={f.streamer} onPick={p => setF({ ...EMPTY, streamer: f.streamer, q: `"${p}"` })} />}
      {picking && <div className="row wrap hs-analytics hs-picking" role="group" aria-label="Pick for a compilation" data-testid="history-picking">
        <span role="status">{draft.moments.length ? `${draft.moments.length} clip${draft.moments.length === 1 ? '' : 's'} in your compilation` : 'Tick the clips you want in your compilation.'}</span>
        <a className="btn sm primary" href="#compilations" data-testid="history-to-compilations">Go to Compilations</a>
        <button className="btn sm ghost" onClick={() => setPicking(false)}>Done picking</button></div>}

      {page.state === 'error' && <p className="banner err" role="alert" data-testid="history-list-error">{page.error}
        <button className="btn sm hs-retry" onClick={page.reload}>Try again</button></p>}
      {!d && page.state === 'loading' && <p className="muted pad" aria-busy="true" data-testid="history-list-loading">Loading…</p>}
      {d && !rows.length && page.state !== 'error' && (
        <p className="muted pad" role="status" data-testid="history-nomatch">
          {f.q ? `No moment matches “${f.q}”` : 'No moment matches these filters'}{isEmpty(f) ? '.' : '. Clear a filter to see more.'}</p>
      )}
      {!!rows.length && <ul className="hs-rows" aria-label="Moments" aria-busy={page.state === 'loading'} data-testid="history-rows">
        {rows.map(r => <MomentRow key={r.moment_id} r={r} open={open.has(r.moment_id)} accounts={accounts} labels={labelNames}
          picked={picking ? draft.moments.includes(r.moment_id) : undefined}
          onPick={() => setDraft(d => ({ moments: d.moments.includes(r.moment_id) ? d.moments.filter(x => x !== r.moment_id) : [...d.moments, r.moment_id] }))}
          onToggle={() => setOpen(s => { const n = new Set(s); if (n.has(r.moment_id)) n.delete(r.moment_id); else n.add(r.moment_id); return n })}
          onLabels={(id, ls) => { setPatched(p => ({ ...p, [id]: ls })); reloadFacets() }} />)}
      </ul>}
      {d && rows.length < d.total && (
        <div className="row hs-more">
          <button className="btn" disabled={more === 'loading'} onClick={() => void showMore()} data-testid="history-more">
            {more === 'loading' ? 'Loading…' : `Show ${Math.min(PAGE, d.total - rows.length)} more`}</button>
          <span className="t2 tnum">{rows.length.toLocaleString()} of {d.total.toLocaleString()}</span>
          {more !== 'idle' && more !== 'loading' && <span className="err-tx small" role="alert">{more}</span>}
        </div>
      )}
    </>
  )
}

/** Saved questions (plan Phase 5): a filter saved and pinned. Two are built in (Kept, never posted; Did well, never
 *  posted elsewhere); the rest are yours. */
function Questions({ f, setF, questions, onSaved }: {
  f: HistoryFilters; setF: (f: HistoryFilters) => void; questions: HistoryQuestion[]; onSaved: () => void
}) {
  const [naming, setNaming] = useState(false)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const current = questions.find(q => sameFilters(q.filters, f))
  async function send(path: string, body: Record<string, unknown>, said: string) {
    setBusy(true)
    try {
      await api(HistoryQuestions, path, body)
      toast(said)
      onSaved()
      return true
    } catch (e) {
      toast(err(e), 'err')
      return false
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="hs-questions" role="group" aria-label="Saved questions">
      {questions.filter(q => q.pinned).map(q => (
        <span key={q.id} className="hs-q">
          <Tip text={q.tip || undefined}>
            <button className={`btn sm hs-chip${current?.id === q.id ? ' on' : ''}`} aria-pressed={current?.id === q.id}
                    onClick={() => setF(current?.id === q.id ? { ...EMPTY } : { ...EMPTY, ...q.filters })} data-testid="history-question">{q.name}</button>
          </Tip>
          {!q.built_in && <button className="ibtn" aria-label={`Remove the question ${q.name}`} title="Remove this question" disabled={busy}
                                  onClick={() => void send('/api/history/question/remove', { id: q.id }, `Removed ${q.name}.`)} data-testid="history-question-remove">×</button>}
        </span>
      ))}
      {!current && !isEmpty(f) && (naming
        ? <form className="row hs-name" onSubmit={async e => {
            e.preventDefault()
            if (await send('/api/history/question', { name, filters: f }, `Saved ${name.trim()}.`)) { setNaming(false); setName('') }
          }} onKeyDown={e => { if (e.key === 'Escape') setNaming(false) }}>
            <input className="input" autoFocus value={name} onChange={e => setName(e.target.value)} maxLength={60} placeholder="Name it"
                   aria-label="Name this question" data-testid="history-question-name" />
            <button className="btn sm" disabled={busy || !name.trim()} data-testid="history-question-save">Save</button>
            <button type="button" className="btn sm ghost" onClick={() => setNaming(false)}>Cancel</button>
          </form>
        : <button className="btn sm ghost" onClick={() => setNaming(true)} data-testid="history-question-new">Save these filters as a question</button>)}
    </div>
  )
}
