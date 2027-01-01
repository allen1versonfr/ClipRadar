import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { CompilationClips, CompilationPlan, JobStarted, LastMonth, type CompilationClip, type Job } from '../../api/schemas'
import { CancelButton } from '../../components/CancelButton'
import { EmptyState } from '../../components/EmptyState'
import { useConfirm } from '../../components/Confirm'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { fmtTime } from '../exports/renderStatus'
import { renderOpts } from '../../prefs'
import { useLoad } from '../history/useLoad'
import { moved, plural, type Draft } from './draft'
import { Pic } from './Pic'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const PAGE = 60
const BEST = 10
const MORE = 200
const monthName = (m: string) => new Date(`${m}-15T12:00:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
const SCORES = [90, 80, 70, 60, 50]
const ORDERS: Array<[string, string, string]> = [
  ['picked', 'Mine', 'The order you put them in: drag a clip, or use its arrows.'],
  ['oldest', 'Oldest first', 'In the order they happened: good for a running joke or a story.'],
  ['newest', 'Newest first', 'The latest stream first.'],
  ['best', 'Best first', 'By Clip Radar’s score out of 100, the highest first.'],
]
const SHAPES: Array<[string, string, string]> = [
  ['', 'Auto', 'Horizontal when most of the clips can be shown as they were streamed, else the shape most of them have.'],
  ['vertical', 'Vertical', '1080 × 1920, for TikTok and Shorts. Uses your finished vertical clips, edits and all. Horizontal clips get bars above and below.'],
  ['horizontal', 'Horizontal', '1920 × 1080, for a YouTube video. Uses each clip’s horizontal backup: as it was streamed, with none of the clip’s edits.'],
]
const CENSORS: Array<[string, string, string]> = [
  ['mute', 'Mute', 'Goes silent on each word.'],
  ['bleep', 'Bleep', 'Plays a tone over each word.'],
  ['off', 'Leave in', 'Nothing is censored: every word is in the video. Quicker, since it doesn’t have to listen.'],
]
const SORTS: Array<[string, string, string]> = [['newest', 'Newest', 'The clips rendered last come first.'], ['best', 'Best', 'By Clip Radar’s score out of 100, the highest first.']]

/** Pick clips on the left; on the right, the video they'll make: its order, name and shape. */
export function Maker({ draft, setDraft, job, running, onStarted, made, onSeeMade, onNew }: {
  draft: Draft; setDraft: (p: (d: Draft) => Partial<Draft>) => void
  job: Job | undefined; running: boolean; onStarted: (id: string) => void
  /** the one just made, by its file's name */
  made: string; onSeeMade: () => void; onNew: () => void
}) {
  const toast = useToast()
  const confirm = useConfirm()
  const who = useRef<HTMLSelectElement>(null)
  const [typed, setTyped] = useState('')
  const [q, setQ] = useState('')
  const [streamer, setStreamer] = useState('')
  // so many days back ("30"), or a month ("2026-12")
  const [time, setTime] = useState('0')
  const [score, setScore] = useState('0')
  const [sort, setSort] = useState('newest')
  const [shown, setShown] = useState(PAGE)
  const [busy, setBusy] = useState(false)
  const [watching, setWatching] = useState(false)
  useEffect(() => { const t = setTimeout(() => setQ(typed.trim()), 250); return () => clearTimeout(t) }, [typed])
  useEffect(() => setShown(PAGE), [q, streamer, time, score, sort])
  const ask = (extra: Record<string, string>) => api(CompilationClips, `/api/compilation/clips?${new URLSearchParams({ q, streamer, ...(time.includes('-') ? { month: time } : { days: time }), score, sort, ...extra })}`)
  // "Show more" asks for a longer list
  const clips = useLoad(() => ask({ limit: String(shown) }), [q, streamer, time, score, sort, shown].join('|'))
  const { moments, order } = draft
  const plan = useLoad(() => api(CompilationPlan, '/api/compilation/plan', { moments, order, shape: draft.shape }), `${moments.join()}|${order}|${draft.shape}`, moments.length > 0)
  // what the server said, less what was taken out since it was asked
  const picked = moments.length ? (plan.data?.clips ?? []).filter(c => moments.includes(c.moment_id)) : []
  const rendering = moments.length ? plan.data?.rendering_ids ?? [] : []
  const gone = moments.length ? (plan.data?.missing_ids ?? []).filter(id => !rendering.includes(id)) : []
  const waiting = rendering.length, again = plan.reload
  useEffect(() => {                       // 6.74.0: clips from a stream search join as their renders finish
    if (!waiting) return
    const t = setInterval(again, 5000)
    return () => clearInterval(t)
  }, [waiting, again])
  const reloadClips = clips.reload, before = useRef(waiting)
  useEffect(() => {                       // one finished: it's on the wall too
    if (waiting < before.current) reloadClips()
    before.current = waiting
  }, [waiting, reloadClips])
  const how = (k: string) => picked.filter(c => c.how === k).length
  const shape = draft.shape || (plan.data?.shape ?? ''), censor = draft.censor || (plan.data?.censor ?? 'mute')
  const total = picked.reduce((a, c) => a + c.length, 0)
  const allIn = !!clips.data?.total && clips.data.clips.length === clips.data.total && clips.data.clips.every(c => moments.includes(c.moment_id))

  const toggle = (id: number) => {
    setDraft(d => ({ moments: d.moments.includes(id) ? d.moments.filter(x => x !== id) : [...d.moments, id] }))
  }
  const place = (from: number, to: number) => {
    if (from !== to && to >= 0 && to < picked.length) setDraft(() => ({ moments: moved(picked.map(c => c.moment_id), from, to), order: 'picked' }))
  }
  async function addBest() {
    try {
      const best = await ask({ sort: 'best', limit: String(BEST + moments.length) })
      setDraft(d => ({ moments: [...d.moments, ...best.clips.map(c => c.moment_id).filter(id => !d.moments.includes(id)).slice(0, BEST)] }))
    } catch (e) { toast(err(e), 'err') }
  }
  /** Every clip that matches, in the order they're shown, on screen yet or not. */
  async function addAll() {
    try {
      const all = (await ask({ limit: '0' })).clips.map(c => c.moment_id)
      if (all.every(id => moments.includes(id))) toast('They’re all in the video already.')
      else {
        const had = all.filter(id => moments.includes(id)).length
        setDraft(d => ({ moments: [...new Set([...d.moments, ...all])] }))
        if (had) toast(`Added ${all.length - had}. ${had} ${had === 1 ? 'was' : 'were'} in the video already.`)
      }
    } catch (e) { toast(err(e), 'err') }
  }
  /** 6.62.0: every clip out of the video, matching what's picked above or not. Undo puts them back in their order. */
  function clearAll() {
    const { moments: had, best = false } = draft
    setWatching(false)
    setDraft(() => ({ moments: [], best: false }))
    toast(`${plural(had.length, 'clip')} taken out.`, '', [{ label: 'Undo', fn: () => setDraft(d => ({ moments: [...new Set([...had, ...d.moments])], best })) }])
  }
  /** 6.61.0: last month's best 10 of the streamer picked, wide, best first, with a name. Nothing is made or uploaded yet. */
  async function lastMonth() {
    const name = streamer || (d?.streamers.length === 1 ? d.streamers[0]!.name : '')
    if (!name) { toast('Pick a streamer first.', 'err'); who.current?.focus(); return }
    try {
      const got = await api(LastMonth, `/api/compilation/last_month?${new URLSearchParams({ streamer: name })}`)
      if (moments.length && !await confirm({ title: 'Replace the clips in your video?', ok: 'Replace', body: `${plural(moments.length, 'clip')} ${moments.length === 1 ? 'makes' : 'make'} way for ${name}’s best from ${monthName(got.month)}. The clips themselves are kept.` })) return
      setTyped(''); setQ(''); setScore('0'); setStreamer(name); setTime(got.month); setSort('best'); setWatching(false)
      setDraft(() => ({ moments: got.moments, name: got.name, order: 'picked', shape: 'horizontal', best: true }))
    } catch (e) { toast(err(e), 'err') }
  }
  async function make() {
    setBusy(true)
    try {
      onStarted((await api(JobStarted, '/api/compilation', { moments, name: draft.name, order, shape: draft.shape, censor, best: draft.best,
        whisper_model: String(renderOpts().whisper_model || 'small'), language: String(renderOpts().language || '') })).job)
    } catch (e) { toast(err(e), 'err') } finally { setBusy(false) }
  }

  const d = clips.data
  if (d && !d.any && !waiting && !(moments.length && plan.state === 'loading')) {
    return d.ledger === 'off' || d.ledger === 'broken'
      ? <EmptyState title="Clip Radar's history is off" testId="cp-off">Compilations are made from the clips Clip Radar remembers making. Its history is switched off or couldn't be opened, so it doesn't know which those are.</EmptyState>
      : <EmptyState title="No clips to join yet" testId="cp-empty" action={{ href: '#review', label: 'Go to Moments' }}>
          Clips you keep and render show up here. Pick a few and they become one longer video.</EmptyState>
  }
  return (
    <div className="ex-split cp-split">
      <div className="ex-items cp-items">
        <div className="cp-pick">
          <div className="cp-bar" role="group" aria-label="Find clips">
            <input className="input" type="search" value={typed} onChange={e => setTyped(e.target.value)} placeholder="Search titles and what was said"
                   aria-label="Search your clips" spellCheck={false} data-testid="cp-search" />
            <select ref={who} className="input" aria-label="Streamer" value={streamer} onChange={e => setStreamer(e.target.value)} data-testid="cp-streamer">
              <option value="">All streamers</option>
              {streamer && !d?.streamers.some(s => s.name === streamer) && <option value={streamer}>{streamer}</option>}
              {d?.streamers.map(s => <option key={s.name} value={s.name}>{s.name} ({s.clips})</option>)}
            </select>
            <select className="input" aria-label="Time" value={time} onChange={e => setTime(e.target.value)} data-testid="cp-days">
              <option value="0">Any time</option>
              <optgroup label="Rendered in the"><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="365">Last year</option></optgroup>
              {(!!d?.months.length || time.includes('-')) && <optgroup label="Streamed in">
                {time.includes('-') && !d?.months.some(m => m.month === time) && <option value={time}>{monthName(time)}</option>}
                {d?.months.map(m => <option key={m.month} value={m.month}>{monthName(m.month)} ({m.clips})</option>)}
              </optgroup>}
            </select>
            <select className="input" aria-label="Score" value={score} onChange={e => setScore(e.target.value)} data-testid="cp-score">
              <option value="0">Any score</option>{SCORES.map(n => <option key={n} value={n}>{n} and up</option>)}
            </select>
            <Seg label="Sort by" value={sort} options={SORTS} onChange={setSort} />
            <Tip text={`Adds the ${BEST} highest scored clips that match what’s picked above and aren’t in the video yet.`}>
              <button className="btn" onClick={() => void addBest()} disabled={!d?.total} data-testid="cp-best">Add the best {BEST}</button></Tip>
            <Tip text="Adds every clip that matches what’s picked above, in the order shown.">
              <button className="btn" onClick={() => void addAll()} disabled={allIn || !d?.total} data-testid="cp-all">Select all</button></Tip>
            <Tip text="Takes every clip out of your video, also ones that don’t match what’s picked above. Its name and settings stay.">
              <button className="btn" onClick={clearAll} disabled={running || !moments.length} data-testid="cp-none">Unselect all</button></Tip>
            <Tip text={`Starts a horizontal video with the ${BEST} highest scored clips from the picked streamer’s streams last month, best first. Fills in the name, YouTube description and thumbnail for you to check. Nothing uploads until you press Upload.`}>
              <button className="btn" onClick={() => void lastMonth()} disabled={running || !d} data-testid="cp-last-month">Best of last month</button></Tip>
          </div>
          {clips.state === 'error' && <p className="banner err" role="alert">{clips.error} <button className="btn sm" onClick={clips.reload}>Try again</button></p>}
          {!d && clips.state === 'loading' && <p className="muted" role="status">Loading…</p>}
          {d && !d.total && <p className="muted" role="status" data-testid="cp-nomatch">{d.any ? 'No clip matches. Clear the search, or pick another streamer, time or score.' : 'Your clips show up here as they finish rendering.'}</p>}
          {!!d?.clips.length && <ul className="cp-wall" aria-label="Your clips" aria-busy={clips.state === 'loading'}>
            {d.clips.map(c => <Card key={c.moment_id} c={c} n={picked.findIndex(p => p.moment_id === c.moment_id) + 1} on={moments.includes(c.moment_id)} onToggle={() => toggle(c.moment_id)} />)}
          </ul>}
          {d && d.clips.length < d.total && <button className="btn cp-more" onClick={() => setShown(shown + MORE)}>Show more</button>}
        </div>
      </div>

      <aside className="ex-detail cp-reel" aria-label="Your video">
        {made && !running ? <Done name={made} onSee={onSeeMade} onNew={onNew} /> : <>
          <div className="cp-sum">
            <h2>Your video</h2>
            <span className="tnum" role="status" data-testid="cp-count">{picked.length ? `${plural(picked.length, 'clip')} · ${fmtTime(total)}` : ''}</span>
          </div>
          {watching && picked.length > 0 && <Through clips={picked} shape={shape} onClose={() => setWatching(false)} />}
          {!moments.length && <p className="cp-none">Click clips to add them. They play in the order you add them, and you can move them after.</p>}
          {plan.state === 'error' && moments.length > 0 && <p className="err-tx" role="alert">{plan.error}</p>}
          {waiting > 0 && <p className="cp-gone" role="status" data-testid="cp-rendering">{plural(waiting, 'clip')} still rendering. {waiting === 1 ? 'It joins' : 'They join'} the video here when done; made now, it goes without {waiting === 1 ? 'it' : 'them'}.</p>}
          {gone.length > 0 && <p className="cp-gone">{plural(gone.length, 'clip')} left out: the file isn’t on this PC any more.
            <button className="btn sm" onClick={() => setDraft(x => ({ moments: x.moments.filter(id => !gone.includes(id)) }))}>Take {gone.length === 1 ? 'it' : 'them'} out</button></p>}
          <Again clips={picked} twice={(plan.data?.twice ?? []).filter(t => moments.includes(t.moment_id))} onOut={toggle} />
          {picked.length > 0 && <>
            <Order clips={picked} onMove={place} onOut={toggle} disabled={running} />
            <div className="row wrap">
              <button className="btn sm" onClick={() => setWatching(!watching)} aria-pressed={watching} data-testid="cp-watch">{watching ? 'Stop watching' : 'Watch it through'}</button>
              <button className="btn sm ghost" onClick={clearAll} disabled={running}>Take all out</button>
            </div>
            <div className="cp-set"><span>Order</span><Seg label="Order" value={order} options={ORDERS} onChange={v => setDraft(() => (v === 'picked' ? { order: v, moments: picked.map(c => c.moment_id) } : { order: v }))} /></div>
            <div className="cp-set"><span>Shape</span><Seg label="Shape" value={draft.shape} options={SHAPES} onChange={v => setDraft(() => ({ shape: v }))} />
              {shape === 'horizontal' && picked.some(c => c.how) && <ul className="cp-how" data-testid="cp-how">
                {how('wide') > 0 && <li>{plural(how('wide'), 'clip')} from {how('wide') === 1 ? 'its backup' : 'their backups'}</li>}
                {how('remake') > 0 && <li>{plural(how('remake'), 'clip')} made wide from {how('remake') === 1 ? 'its stream' : 'their streams'} first, which takes longer</li>}
                {how('edited') > 0 && <li>{plural(how('edited'), 'clip')} with {how('edited') === 1 ? 'its' : 'their'} edits still on: no unedited copy and no stream on this PC</li>}
                {how('blur') > 0 && <li>{plural(how('blur'), 'clip')} on a blurred background: {how('blur') === 1 ? 'its stream isn’t' : 'their streams aren’t'} on this PC any more</li>}
              </ul>}</div>
            <div className="cp-set"><span className="th-help">Censoring <Help label="Censoring" text="Clip Radar listens to every clip in this video and censors the words it finds, whatever you did in the clips themselves. Which words is up to Settings › Content check, under Censor. It takes a little longer for each clip. It can miss a word, so listen before you post." /></span>
              <Seg label="Censoring" value={censor} options={CENSORS} onChange={v => setDraft(() => ({ censor: v }))} /></div>
            <label className="fld">Name
              <input className="input" value={draft.name} onChange={e => setDraft(() => ({ name: e.target.value }))} maxLength={80} placeholder="Best of December" data-testid="cp-name" /></label>
          </>}
          {running
            ? <div className="cp-making" role="status" data-testid="cp-progress">
                <span>{job?.step || 'Starting'}</span><b className="tnum">{Math.round((job?.progress ?? 0) * 100)}%</b>
                <span className="meter wide" role="progressbar" aria-label="Making the compilation" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((job?.progress ?? 0) * 100)}>
                  <i style={{ transform: `scaleX(${job?.progress ?? 0})` }} /></span>
                {job && <CancelButton job={job} className="btn sm" />}
              </div>
            : picked.length > 0 && <div className="cp-go">
                <button className="btn primary" disabled={busy || picked.length < 2 || plan.state === 'loading'} onClick={() => { setWatching(false); void make() }} data-testid="cp-make">Make the video</button>
                {picked.length < 2 && <span className="t2">Add one more clip to join them.</span>}
              </div>}
        </>}
      </aside>
    </div>
  )
}

function Card({ c, n, on, onToggle }: { c: CompilationClip; n: number; on: boolean; onToggle: () => void }) {
  return (
    <li className={`ex-card${on ? ' sel' : ''}`}>
      <button className="ex-open" aria-pressed={on} onClick={onToggle} data-testid="cp-clip" data-id={c.moment_id}>
        <span className="ex-poster"><Pic src={`/api/compilation/pic/${c.moment_id}`} />
          {on && <b className="cp-n tnum">{n || ''}</b>}
          {c.length > 0 && <span className="cp-len tnum">{fmtTime(c.length)}</span>}</span>
        <span className="t1">{c.title}</span>
      </button>
      <span className="t2">{[c.streamer, c.score != null && `score ${c.score}`].filter(Boolean).join(' · ')}</span>
      {c.used.length > 0 && <span className="t2" data-testid="cp-used">In {c.used[0]}{c.used.length > 1 && ` and ${c.used.length - 1} more`}</span>}
    </li>
  )
}

/** 6.61.0: clips that are in twice, or were in a compilation you made before. It never stops you making the video. */
function Again({ clips, twice, onOut }: { clips: CompilationPlan['clips']; twice: CompilationPlan['twice']; onOut: (id: number) => void }) {
  const before = new Map<string, string[]>()
  for (const c of clips) for (const n of c.used) before.set(n, [...(before.get(n) ?? []), c.title])
  if (!twice.length && !before.size) return null
  const names = [...before].slice(0, 3)
  return (
    <div className="cp-again" role="status" data-testid="cp-again-warn">
      {twice.map(t => <p key={t.moment_id} className="cp-gone">{t.title === t.with ? `“${t.title}” is in twice.` : `“${t.title}” is the same moment as “${t.with}”.`}
        <button className="btn sm" onClick={() => onOut(t.moment_id)}>Take one out</button></p>)}
      {names.map(([name, titles], i) => <p key={name} className="warn-tx">
        {titles.length === 1 ? `“${titles[0]}” was` : `${titles.length} of these clips were`} in {name}.
        {i === names.length - 1 && <>{before.size > 3 && ` Some were in ${plural(before.size - 3, 'other compilation')} too.`} <Help label="Used before" text="Clip Radar looks at the compilations on this PC, and at ones you deleted after uploading them. One made before 6.24.0 can’t say which clips are in it. You can still use the clip." /></>}</p>)}
    </div>
  )
}

/** The clips in the order they'll play. Drag one, or use its arrows. */
function Order({ clips, onMove, onOut, disabled }: {
  clips: CompilationPlan['clips']; onMove: (from: number, to: number) => void; onOut: (id: number) => void; disabled: boolean
}) {
  const [drag, setDrag] = useState<number>()
  const [over, setOver] = useState<number>()
  const end = () => { setDrag(undefined); setOver(undefined) }
  return (
    <ol className="cp-order" aria-label="The clips in order" data-testid="cp-order">
      {clips.map((c, i) => (
        <li key={c.moment_id} data-testid="cp-item" data-id={c.moment_id} draggable={!disabled}
            className={[drag === i && 'dragging', over === i && drag !== undefined && drag !== i && (drag < i ? 'after' : 'before')].filter(Boolean).join(' ')}
            onDragStart={e => { setDrag(i); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', c.title) }}
            onDragOver={e => { if (drag !== undefined) { e.preventDefault(); setOver(i) } }}
            onDrop={e => { e.preventDefault(); if (drag !== undefined) onMove(drag, i); end() }} onDragEnd={end}>
          <span className="cp-i tnum">{i + 1}</span>
          <span className="vt"><Pic src={`/api/compilation/pic/${c.moment_id}`} /></span>
          <span className="cp-t"><span className="t1">{c.title}</span>{c.length > 0 && <span className="t2 tnum">{fmtTime(c.length)}</span>}</span>
          <button className="ibtn" aria-label={`Move ${c.title} up`} title="Earlier" disabled={disabled || i === 0} onClick={() => onMove(i, i - 1)}><Arrow /></button>
          <button className="ibtn" aria-label={`Move ${c.title} down`} title="Later" disabled={disabled || i === clips.length - 1} onClick={() => onMove(i, i + 1)}><Arrow down /></button>
          <button className="ibtn" aria-label={`Take out ${c.title}`} title="Take out" disabled={disabled} onClick={() => onOut(c.moment_id)}>×</button>
        </li>
      ))}
    </ol>
  )
}

const Arrow = ({ down = false }: { down?: boolean }) => (
  <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true" style={down ? { transform: 'rotate(180deg)' } : undefined}><path d="M6 2 10.5 8h-9z" fill="currentColor" /></svg>
)

/** The clips played one after another from their own files, so you hear how they follow each other before making anything. */
function Through({ clips, shape, onClose }: { clips: CompilationPlan['clips']; shape: string; onClose: () => void }) {
  const [at, setAt] = useState(clips[0]!.moment_id)
  const [bad, setBad] = useState(false)
  const i = Math.max(0, clips.findIndex(c => c.moment_id === at))
  const c = clips[i]!
  const go = (n: number) => { setBad(false); const x = clips[n]; if (x) setAt(x.moment_id); else onClose() }
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { box.current?.scrollIntoView?.({ block: 'nearest' }) }, [])
  return (
    <div className="cp-through" ref={box} data-testid="cp-through">
      <video key={c.moment_id} src={`/api/compilation/clip/${c.moment_id}?shape=${shape}`} autoPlay controls playsInline onEnded={() => go(i + 1)} onError={() => setBad(true)} aria-label={c.title} />
      {bad && <p className="err-tx" role="alert">This clip can’t be played here. It still goes in the video.</p>}
      <div className="row"><span className="cp-t"><span className="t1">{c.title}</span><span className="t2 tnum">Clip {i + 1} of {clips.length}</span></span>
        <button className="btn sm" disabled={i === 0} onClick={() => go(i - 1)}>Back</button>
        <button className="btn sm" disabled={i === clips.length - 1} onClick={() => go(i + 1)}>Next</button></div>
    </div>
  )
}

function Done({ name, onSee, onNew }: { name: string; onSee: () => void; onNew: () => void }) {
  return (
    <div className="cp-through" role="status" data-testid="cp-done">
      <h2>Saved {name.replace(/\.mp4$/i, '')}</h2>
      <video src={`/api/compilation/made/${encodeURIComponent(name)}`} controls playsInline aria-label={name} />
      <div className="row wrap"><button className="btn primary" onClick={onSee} data-testid="cp-see">See it in Made</button>
        <button className="btn" onClick={onNew}>Start another</button></div>
    </div>
  )
}
