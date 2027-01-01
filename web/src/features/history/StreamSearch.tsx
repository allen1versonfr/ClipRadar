import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { z } from 'zod'
import { api } from '../../api/client'
import { Clip, JobStarted, Ok, Safety, SearchLines, SearchPage, SearchStatus, TitlePrefs, type HistoryFacets, type HistoryFilters, type Job, type SearchLine, type SearchStream } from '../../api/schemas'
import { CancelButton } from '../../components/CancelButton'
import { EmptyState } from '../../components/EmptyState'
import { Seg } from '../../components/Seg'
import { Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { go, reviewUrl } from '../../handoff'
import { useJob } from '../../hooks/useJob'
import { usePoll } from '../../hooks/usePoll'
import { getPref, renderOpts, setPref } from '../../prefs'
import { addToDraft, plural } from '../compilations/draft'
import { gate, keepBody, postFor, prep } from '../review/model'
import { clock, dayOf } from './history'
import { Pick } from './Pick'
import { useLoad } from './useLoad'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const BEFORE = 5            // seconds a result plays from before its line
const WHERE: Array<[string, string, string]> = [
  ['both', 'Said and chat', 'What was said, and what chat wrote.'],
  ['said', 'Said', 'Only what was said on stream.'],
  ['chat', 'Chat', 'Only chat messages. Who wrote them isn’t kept. Streams Clip Radar recorded live have no saved chat.'],
]
const Made = z.object({ clips: z.array(z.object({ pid: z.string(), moment_id: z.number().nullable(), clip: Clip })), failed: z.array(z.string()) })
const Hearing = z.object({ pid: z.string(), job: z.string() })

/** "2 h 10 min", "45 min" */
export function span(s: number): string {
  const m = Math.max(1, Math.round(s / 60))
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`
}

const query = (q: string, f: HistoryFilters, where: string, extra: Record<string, string | number> = {}) => {
  const p = new URLSearchParams({ q, where })
  for (const [k, v] of Object.entries({ streamer: f.streamer, since: f.since, until: f.until, ...extra })) if (v !== '') p.set(k, String(v))
  return p.toString()
}

/** A job that's followed across screens: its id is kept, so leaving History and coming back still finishes it. */
function useKeptJob(key: string, onDone: (j: Job, what: string) => unknown) {
  const [kept, setKept] = useState(() => getPref<{ id: string; what: string } | null>(key, null))
  const keep = useCallback((v: { id: string; what: string } | null) => { setPref(key, v); setKept(v) }, [key])
  const { job, error } = useJob(kept?.id)
  const toast = useToast()
  const done = useRef(onDone)
  done.current = onDone
  useEffect(() => {
    if (!kept) return
    if (error.includes('job is gone')) return keep(null)            // Clip Radar was restarted
    if (!job || job.status === 'running' || job.id !== kept.id) return
    keep(null)
    if (job.status === 'done') void done.current(job, kept.what)
    else if (job.status === 'error') toast(job.error || 'That didn’t work. Try again.', 'err')
  }, [kept, job, error, keep, toast])
  return { kept, job, keep }
}

/** 6.74.0: the words said and the chat of every saved stream, not only the moments found in it. */
export function StreamSearch({ f, set, facets }: { f: HistoryFilters; set: (p: Partial<HistoryFilters>) => void; facets: HistoryFacets }) {
  const toast = useToast()
  const q = f.q.trim()
  const [where, setWhere] = useState(() => getPref<string>('streamSearchWhere', 'both'))
  const status = usePoll(useCallback(() => api(SearchStatus, '/api/search/status'), []), 5000).data
  const key = [q, f.streamer, f.since, f.until, where].join('|')
  const latest = useRef(key)
  latest.current = key
  /** One answer stops after 100 ms. With nothing found yet it goes on by itself, so something said once, long ago, comes up. */
  const ask = async (cursor = ''): Promise<SearchPage> => {
    for (;;) {
      const r = await api(SearchPage, `/api/search?${query(q, f, where, { cursor })}`)
      if (r.streams.length || !r.cursor || latest.current !== key) return r
      cursor = r.cursor
    }
  }
  const page = useLoad(() => ask(), key, !!q)
  const [older, setOlder] = useState<SearchPage>()
  const [more, setMore] = useState<Record<number, { lines: SearchLine[]; more: Record<string, number | null> }>>({})
  const [busy, setBusy] = useState('')
  const [picked, setPicked] = useState<Map<number, { stream: number; t: number; where: string }>>(new Map())
  const [playing, setPlaying] = useState<number>()
  useEffect(() => { setOlder(undefined); setMore({}); setPicked(new Map()); setPlaying(undefined) }, [key])

  const d = q ? page.data : undefined
  const streams = useMemo(() => [...(d?.streams ?? []), ...(older?.streams ?? [])], [d, older])
  const next = older ?? d
  const filling = status?.state === 'filling'

  async function run(what: string, fn: () => Promise<void>) {
    setBusy(what)
    try { await fn() } catch (e) { toast(err(e), 'err') } finally { setBusy('') }
  }
  const goOn = () => run('older', async () => {
    const r = await ask(next?.cursor)
    if (latest.current === key) setOlder(o => ({ ...r, streams: [...(o?.streams ?? []), ...r.streams] }))
  })
  const moreOf = (s: SearchStream, kind: string, after: number) => run(`${s.id}${kind}`, async () => {
    const r = await api(SearchLines, `/api/search?${query(q, f, kind, { stream: s.id, after })}`)
    if (latest.current === key) setMore(m => ({ ...m, [s.id]: { lines: [...(m[s.id]?.lines ?? []), ...r.lines], more: { ...(m[s.id]?.more ?? s.more), [kind]: r.more } } }))
  })

  /** Keep each clip as Moments does: rendered in your current style, unless the content check wants you to look first. */
  async function keepAll(j: Job) {
    const r = Made.parse(j.result)
    const [safety, titles] = await Promise.all([api(Safety, '/api/safety'), api(TitlePrefs, '/api/titles')])
    const ids: number[] = []
    let look = 0
    for (const x of r.clips) {
      const c = prep(x.clip)
      try {
        if (c.state !== 'kept') {
          if (gate(c, safety) !== 'ok') { look++; continue }
          await api(Ok, '/api/queue/add', keepBody(c, postFor(c, titles.hashtags), renderOpts(), false))
          await api(Ok, '/api/feedback', { pid: c.pid, clip: c.id, action: 'keep' })
        }
        if (x.moment_id != null) ids.push(x.moment_id)
      } catch (e) { r.failed.push(err(e)) }
    }
    if (ids.length) addToDraft(ids)
    if (look) toast(`${plural(look, 'clip')} left in Moments: the content check wants you to look first.`, 'err')
    for (const why of r.failed) toast(why, 'err')
    setPicked(new Map())
    if (!ids.length) return
    toast(`${plural(ids.length, 'clip')} added to your compilation, rendering now.`)
    go('#compilations')
  }
  const make = useKeptJob('streamSearchMake', (j, what) => {
    if (what === 'compile') return keepAll(j).catch(e => toast(err(e), 'err'))
    const one = Made.parse(j.result).clips[0]
    if (one) go(reviewUrl(one.pid, one.clip.id))
  })
  const hear = useKeptJob('streamSearchHear', (j, what) => {
    if (what.startsWith('open:')) hear.keep({ id: Hearing.parse(j.result).job, what: what.slice(5) })
    else toast('Heard the rest. It can be searched in a minute or so.')
  })
  const start = (what: string, items: Array<{ stream: number; t: number; where: string }>) => run('make', async () => {
    const o = renderOpts()
    const r = await api(JobStarted, '/api/search/clips', { items, hear: what === 'compile', model: String(o.whisper_model), language: String(o.language) })
    make.keep({ id: r.job, what })
  })
  const hearRest = (s: SearchStream) => run('hear', async () => {
    const r = await api(JobStarted, '/api/search/hear', { stream: s.id, language: String(renderOpts().language) })
    hear.keep({ id: r.job, what: `open:${s.title}` })
  })
  const making = !!make.kept || busy === 'make'
  const toggle = (s: SearchStream, l: SearchLine) => setPicked(p => {
    const n = new Map(p)
    if (!n.delete(l.id)) n.set(l.id, { stream: s.id, t: l.t, where: l.where })
    return n
  })

  return (
    <>
      <div className="hs-filters" role="group" aria-label="Filters">
        <div className="hs-selects">
          <div className="hs-pick"><span>Search in</span><Seg label="Search in" value={where} options={WHERE} onChange={v => { setWhere(v); setPref('streamSearchWhere', v) }} /></div>
          <Pick label="Streamer" value={f.streamer} onChange={v => set({ streamer: v })} options={facets.streamers.map(s => [s.name, s.name])} testId="ss-streamer" />
          <label className="hs-date">From<input className="input" type="date" value={f.since} max={f.until || undefined} onChange={e => set({ since: e.target.value })} data-testid="ss-since" /></label>
          <label className="hs-date">To<input className="input" type="date" value={f.until} min={f.since || undefined} onChange={e => set({ until: e.target.value })} data-testid="ss-until" /></label>
        </div>
      </div>
      {filling && <p className="hint" role="status" data-testid="ss-filling">
        {status.total ? `Reading your saved streams: ${status.done} of ${status.total}. More will show up.` : 'Reading your saved streams. Results will show up as they’re read.'}</p>}
      {!q && <EmptyState title="Find anything said on a saved stream" testId="ss-start">
        Type a word in the box above, or a phrase in "quotes". {status && status.streams > 0
          ? `${plural(status.streams, 'stream')} can be searched${status.partly ? `; ${status.partly} only partly heard so far` : ''}.`
          : 'Streams show up here once Clip Radar has heard some of them, or saved their chat.'}</EmptyState>}
      {q && page.state === 'error' && <p className="banner err" role="alert" data-testid="ss-error">{page.error}
        <button className="btn sm hs-retry" onClick={page.reload}>Try again</button></p>}
      {q && !d && page.state === 'loading' && <p className="muted pad" aria-busy="true" data-testid="ss-loading">Searching…</p>}
      {d && !streams.length && page.state === 'done' && <p className="muted pad" role="status" data-testid="ss-none">
        Nobody said “{q.replace(/^["“]|["”]$/g, '')}”{where === 'said' ? '' : ' or wrote it in chat'} in the streams Clip Radar has heard.
        {f.streamer || f.since || f.until ? ' Clear a filter to look further.' : ' It matches whole words, so try another form of the word.'}</p>}

      {!!streams.length && <ul className="hs-rows ss-streams" aria-label="Streams" aria-busy={page.state === 'loading'} data-testid="ss-results">
        {streams.map(s => {
          const extra = more[s.id]
          const lines = [...s.lines, ...(extra?.lines ?? [])].sort((a, b) => a.t - b.t)
          const rest = s.length - s.heard
          return (
            <li key={s.id} className="ss-stream" data-testid="ss-stream">
              <h2>{s.title || 'Untitled stream'}</h2>
              <div className="hs-where t2"><span>{s.streamer || 'Unknown streamer'}</span><span>{dayOf(s.started)}</span>
                {rest > 0.02 * s.length && <><span>{s.heard > 0 ? `Heard ${span(s.heard)} of ${span(s.length)}` : 'Not heard yet'}</span>
                  <Tip text={s.video ? `Listens to the parts of this stream that haven’t been heard${status?.rate ? `, about ${span(rest / status.rate)} on this PC` : ''}. It runs in the background and waits while you play a game.`
                    : 'The video isn’t on this PC any more, so the rest can’t be heard.'}>
                    <button className="btn sm ghost" disabled={!s.video || !!hear.kept || busy === 'hear'} onClick={() => void hearRest(s)} data-testid="ss-hear">{s.heard > 0 ? 'Hear the rest' : 'Hear it'}</button></Tip></>}
                {!s.video && <span data-testid="ss-gone">Video not on this PC any more</span>}</div>
              <ul className="ss-lines">
                {lines.map(l => <Line key={l.id} s={s} l={l} picked={picked.has(l.id)} playing={playing === l.id} making={making} onPick={() => toggle(s, l)}
                  onPlay={() => setPlaying(playing === l.id ? undefined : l.id)} onMake={() => void start('clip', [{ stream: s.id, t: l.t, where: l.where }])} />)}
              </ul>
              {(['said', 'chat'] as const).map(kind => {
                const after = (extra?.more ?? s.more)[kind]
                return after != null && <button key={kind} className="btn sm ghost" disabled={busy === `${s.id}${kind}`} onClick={() => void moreOf(s, kind, after)} data-testid={`ss-more-${kind}`}>
                  {kind === 'said' ? 'More said in this stream' : 'More chat from this stream'}</button>
              })}
            </li>
          )
        })}
      </ul>}
      {q && next?.cursor && <div className="row hs-more"><button className="btn" disabled={busy === 'older'} onClick={() => void goOn()} data-testid="ss-older">{busy === 'older' ? 'Searching…' : 'Search older streams'}</button>
        <span className="t2">Searched back to {dayOf(next.back_to)}</span></div>}
      {(make.kept || hear.kept || picked.size > 0) && <div className="ss-bar">
        {make.kept && <div className="row wrap hs-analytics hs-picking" role="status" data-testid="ss-making">
          <span>{make.kept.what === 'compile' ? 'Making your clips' : 'Making your clip'}{make.job?.step ? `: ${make.job.step}` : '…'}</span>
          <CancelButton job={make.job ?? { id: make.kept.id }} className="btn sm ghost" /></div>}
        {hear.kept && <div className="row wrap hs-analytics hs-picking" role="status" data-testid="ss-hearing">
          <span>{hear.kept.what.startsWith('open:') ? `Opening ${hear.kept.what.slice(5)}` : `Hearing the rest of ${hear.kept.what}`}{hear.job?.step ? `: ${hear.job.step}` : '…'}</span>
          <CancelButton job={hear.job ?? { id: hear.kept.id }} label="Stop" className="btn sm ghost" testId="ss-hear-stop" /></div>}
        {picked.size > 0 && <div className="row wrap hs-analytics hs-picking" role="group" aria-label="Lines you picked" data-testid="ss-bar">
          <span role="status">{plural(picked.size, 'line')} picked</span>
          <Tip text="Makes a clip at each line, renders them in your current style and adds them to your compilation. You press Make there when they’re ready.">
            <button className="btn sm primary" disabled={making} onClick={() => void start('compile', [...picked.values()])} data-testid="ss-compile">Make a compilation ({picked.size})</button></Tip>
          <button className="btn sm ghost" onClick={() => setPicked(new Map())}>Clear</button></div>}
      </div>}
    </>
  )
}

function Line({ s, l, picked, playing, making, onPick, onPlay, onMake }: {
  s: SearchStream; l: SearchLine; picked: boolean; playing: boolean; making: boolean; onPick: () => void; onPlay: () => void; onMake: () => void
}) {
  const [broken, setBroken] = useState(false)
  const from = Math.max(0, l.t - BEFORE)
  const words = <>{l.where === 'chat' && <span className="t2">Chat: </span>}{l.text.map((x, i) => (i % 2 ? <mark key={i}>{x}</mark> : x))}</>
  return (
    <li className={`ss-line${picked ? ' on' : ''}`} data-testid="ss-line">
      <input type="checkbox" checked={picked} disabled={!s.video} onChange={onPick} aria-label={`Pick ${clock(l.t)}, ${l.text.join('')}`} />
      <span className="tnum t2">{clock(l.t)}</span>
      {s.video ? <button className="hs-open" aria-expanded={playing} aria-label={`Play from ${clock(from)}: ${l.text.join('')}`} onClick={onPlay} data-testid="ss-play">{words}</button>
        : <span className="ss-text">{words}</span>}
      {s.video ? <button className="btn sm" disabled={making} onClick={onMake} data-testid="ss-make">Make a clip here</button>
        : l.link ? <a className="btn sm ghost" href={l.link} target="_blank" rel="noreferrer">Open at {clock(l.t)}</a> : <span />}
      {playing && (broken
        ? <p className="ss-player t2" role="status">This window can’t play that video file. Make a clip here to watch it in Moments.</p>
        : <video className="ss-player" src={`/api/search/video/${s.id}`} controls autoPlay preload="metadata" aria-label={`${s.title} from ${clock(from)}`}
                 onLoadedMetadata={e => { e.currentTarget.currentTime = from }} onError={() => setBroken(true)} data-testid="ss-video" />)}
    </li>
  )
}
