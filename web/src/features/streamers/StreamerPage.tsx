import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../../api/client'
import { Forgot, StreamerPage as Page, VodViews, type Agreement } from '../../api/schemas'
import { useConfirm } from '../../components/Confirm'
import { Help } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { fmtCount } from '../exports/postViews'
import { AgreementForm, type AgreementDraft } from './AgreementForm'
import { agreementCovers, dayWords, pctWords, today } from './streamers'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
type Load = { state: 'loading' } | { state: 'error'; error: string; missing: boolean } | { state: 'done'; page: Page }
type Vod = { state: 'idle' | 'asking' } | { state: 'done'; v: VodViews } | { state: 'error'; error: string }

/** One streamer's page (6.9.0, Phase 4): what Clip Radar knows of them (one focal number: your posts of them against
 *  your usual), and what you fill in: status, notes, a dated log, agreements. Forget a streamer at its foot. */
export function StreamerPage({ name }: { name: string }) {
  const [load, setLoad] = useState<Load>({ state: 'loading' })
  const [vod, setVod] = useState<Vod>({ state: 'idle' })
  const [busy, setBusy] = useState('')
  const toast = useToast()
  const confirm = useConfirm()
  const q = encodeURIComponent(name)

  const fetchPage = useCallback(async () => {
    try {
      setLoad({ state: 'done', page: await api(Page, `/api/streamers/page?name=${q}`) })
    } catch (e) {
      setLoad({ state: 'error', error: err(e), missing: e instanceof ApiError && e.status === 404 })
    }
  }, [q])
  useEffect(() => { setLoad({ state: 'loading' }); setVod({ state: 'idle' }); void fetchPage() }, [fetchPage])

  // §5: Twitch is asked at most once a day (the server keeps the last answer); the page shows it quietly meanwhile
  const twitch = load.state === 'done' ? load.page.twitch : ''
  useEffect(() => {
    if (!twitch) return
    let live = true
    setVod({ state: 'asking' })
    api(VodViews, `/api/streamers/vod-views?name=${q}`)
      .then(v => { if (live) setVod({ state: 'done', v }) })
      .catch(e => { if (live) setVod({ state: 'error', error: err(e) }) })
    return () => { live = false }
  }, [twitch, q])

  async function send(path: string, body: Record<string, unknown>, said?: string): Promise<boolean> {
    setBusy(path)
    try {
      const page = await api(Page, path, { name, ...body })
      setLoad({ state: 'done', page })
      if (said) toast(said)
      return true
    } catch (e) {
      toast(err(e), 'err')
      return false
    } finally {
      setBusy('')
    }
  }

  const back = <a className="btn ghost sm" href="#streamers" data-testid="streamer-back">All streamers</a>
  if (load.state === 'loading') {
    return <section className="streamer" aria-busy="true"><header className="view-head">{back}<h1>{name}</h1></header>
      <p className="muted pad" data-testid="streamer-loading">Loading…</p></section>
  }
  if (load.state === 'error') {
    return <section className="streamer"><header className="view-head">{back}<h1>{name}</h1></header>
      {load.missing
        ? <p className="muted pad" data-testid="streamer-missing">Clip Radar doesn't know a streamer called {name}. Their page starts once it finds moments in one of their streams, or you add them as a target.</p>
        : <p className="banner err" role="alert" data-testid="streamer-error">{load.error}</p>}</section>
  }
  const p = load.page
  return (
    <section className="streamer" aria-labelledby="streamer-title">
      <header className="view-head">
        {back}
        <h1 id="streamer-title" data-testid="streamer-title">{p.display || p.name}</h1>
        <label className="ex-source"><span className="th-help">Status<Help label="Status" text="Where you are with them. Declined makes Exports and Schedule warn before a clip of theirs is posted, and holds a scheduled one that would go out without you seeing it." /></span>
          <select className="input" value={p.status} disabled={!!busy} data-testid="streamer-status"
                  onChange={e => void send('/api/streamers/update', { status: e.target.value }, `Status: ${p.statuses.find(s => s.value === e.target.value)?.label ?? e.target.value}.`)}>
            {p.statuses.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </label>
      </header>
      <div className="st-body">
        <div className="st-main">
          <Numbers p={p} vod={vod} />
          <Knows p={p} />
          <Agreements p={p} busy={busy} send={send} confirm={confirm} />
        </div>
        <div className="st-side">
          <Notes p={p} busy={busy} send={send} />
          <Log p={p} busy={busy} send={send} confirm={confirm} />
          <ForgetBox p={p} busy={busy} setBusy={setBusy} confirm={confirm} toast={toast} reload={fetchPage} />
        </div>
      </div>
    </section>
  )
}

type Send = (path: string, body: Record<string, unknown>, said?: string) => Promise<boolean>
type Ask = ReturnType<typeof useConfirm>

function Numbers({ p, vod }: { p: Page; vod: Vod }) {
  const st = p.stats
  const td = st.takedowns.removed + st.takedowns.restricted
  return (
    <div className="rs-tiles lead" data-testid="streamer-numbers">
      <div className="rs-tile big" data-testid="streamer-pct">
        <span className="k">Your posts of them<Help label="Against your usual" text='The middle "better than N%" of your posts of this streamer: each post against your earlier posts on the same account, as Results shows it. 50% is an ordinary post for you. It needs posts with a week of views.' /></span>
        <span className="v">{st.median_pct != null ? pctWords(st.median_pct) : st.posts ? 'Not enough posts yet' : 'No posts yet'}</span>
        <span className="s">{st.pct_n ? `middle of ${st.pct_n} post${st.pct_n === 1 ? '' : 's'} compared with your usual` : 'compared with your usual once they have a week of views'}</span>
      </div>
      <div className="rs-tile" data-testid="streamer-views">
        <span className="k">Median views</span>
        <span className="v">{st.median_views != null ? fmtCount(st.median_views) : ''}</span>
        <span className="s">{st.views_n ? `of ${st.views_n} post${st.views_n === 1 ? '' : 's'}` : 'no views read yet'}</span>
      </div>
      <div className="rs-tile" data-testid="streamer-posts">
        <span className="k">Posts<Help label="Posts" text="Shorts of this streamer: the ones made from Clip Radar's clips, and older posts Clip Radar matched to them by their caption (their hashtag, @name or channel name). Long videos from Export VOD and Segments are counted apart." /></span>
        <span className="v">{st.posts}</span>
        <span className="s">{[st.made_here ? `${st.made_here} from clips made here` : '', st.matched ? `${st.matched} matched by caption` : '',
          st.long.posts ? `and ${st.long.posts} long video${st.long.posts === 1 ? '' : 's'}` : ''].filter(Boolean).join(', ')}</span>
      </div>
      <div className="rs-tile" data-testid="streamer-moments">
        <span className="k">Moments</span>
        <span className="v">{p.moments.found}</span>
        <span className="s">{`${p.moments.kept} kept, ${p.moments.posted} posted, from ${p.moments.streams} stream${p.moments.streams === 1 ? '' : 's'}`}</span>
      </div>
      {td > 0 && <div className="rs-tile" data-testid="streamer-takedowns">
        <span className="k">Taken down</span><span className="v warn-tx">{td}</span>
        <span className="s">{[st.takedowns.removed ? `${st.takedowns.removed} removed` : '', st.takedowns.restricted ? `${st.takedowns.restricted} held back` : ''].filter(Boolean).join(', ')}</span>
      </div>}
      {p.twitch && <VodTile vod={vod} saved={p.vod_views} />}
    </div>
  )
}

function VodTile({ vod, saved }: { vod: Vod; saved: Page['vod_views'] }) {
  const v = vod.state === 'done' ? vod.v : saved
  return (
    <div className="rs-tile" data-testid="streamer-vod" aria-busy={vod.state === 'asking' || undefined}>
      <span className="k">Their Twitch VODs<Help label="Their Twitch VODs" text="The average views of their last 20 past broadcasts on Twitch. Clip Radar asks Twitch at most once a day for each streamer, when you open their page, and shows the last answer with its date." /></span>
      <span className="v">{v?.avg != null ? fmtCount(v.avg) : v?.at ? 'None' : ''}</span>
      <span className="s">{vod.state === 'asking' && v?.avg == null ? 'Reading Twitch…'
        : vod.state === 'error' ? `Couldn't read Twitch: ${vod.error}`
          : v?.avg != null ? `average of ${v.n} broadcasts${v.at ? `, read ${dayWords(v.at)}` : ''}${v.error ? `. ${v.error}` : ''}`
            : [v?.error ?? '', v?.at ? `Read ${dayWords(v.at)}.` : ''].filter(Boolean).join(' ')}</span>
    </div>
  )
}

function Knows({ p }: { p: Page }) {
  const l = p.learned
  return (
    <div className="panel st-panel" data-testid="streamer-knows">
      <h2>What Clip Radar knows</h2>
      {p.channels.length > 0 && <p><span className="t2">Channels </span>
        {p.channels.map((c, i) => <span key={`${c.platform}:${c.channel}`}>{i ? ', ' : ''}<a href={c.source} target="_blank" rel="noreferrer">
          {c.platform === 'youtube' ? 'YouTube' : 'Twitch'} {c.channel}</a>{c.target ? ' (a target)' : ''}</span>)}</p>}
      {p.first != null && <p><span className="t2">Streams clipped </span>{p.moments.streams} stream{p.moments.streams === 1 ? '' : 's'}, {p.first === p.last ? dayWords(p.first) : `${dayWords(p.first)} to ${dayWords(p.last ?? p.first)}`}</p>}
      {p.games.length > 0 && <div><span className="t2">Games, by how many streams</span>
        <ul className="st-games">{p.games.map(g => <li key={g.game}>{g.game} <span className="t2">{g.streams} stream{g.streams === 1 ? '' : 's'}, {g.moments} moment{g.moments === 1 ? '' : 's'}</span></li>)}</ul></div>}
      {l && <div data-testid="streamer-learned"><span className="t2">What it learned from your picks </span>
        {l.status_text || `${l.facts.kept} kept, ${l.facts.skipped} skipped`}
        {l.learned.length > 0 && <ul className="st-games">{l.learned.slice(0, 4).map(x => <li key={x.label}>{x.label} moves clips {x.direction === 'up' ? 'up' : 'down'} {x.strength}</li>)}</ul>}
        <a href="#settings/learn" className="small">All of it in Settings › Clip ranking</a></div>}
      {!p.channels.length && !p.games.length && !l && <p className="muted">Nothing yet beyond their name.</p>}
    </div>
  )
}

function Agreements({ p, busy, send, confirm }: { p: Page; busy: string; send: Send; confirm: Ask }) {
  const [editing, setEditing] = useState<number | 'new' | null>(null)
  async function save(a: AgreementDraft, id?: number) {
    if (await send('/api/streamers/agreement', { agreement: a, ...(id != null ? { id } : {}) }, id != null ? 'Agreement saved.' : 'Agreement added.')) setEditing(null)
  }
  async function revoke(a: Agreement) {
    if (!await confirm({ title: 'Revoke it today?', ok: 'Revoke', body: `From today the agreement counts as none: Exports and Schedule warn before a clip of ${p.display || p.name} is posted, and the credit text is no longer added.` })) return
    await send('/api/streamers/agreement', { id: a.id, agreement: { ...a, revoked: today() } }, 'Agreement revoked.')
  }
  async function remove(a: Agreement) {
    if (!await confirm({ title: 'Remove this agreement?', ok: 'Remove', danger: true, body: 'It is deleted, not revoked: nothing records that it ever existed.' })) return
    await send('/api/streamers/agreement/remove', { id: a.id }, 'Agreement removed.')
  }
  return (
    <div className="panel st-panel" data-testid="streamer-agreements">
      <header className="row"><h2 className="grow">Agreements</h2>
        {editing === null && <button className="btn sm" onClick={() => setEditing('new')} data-testid="agreement-add">Add an agreement</button>}</header>
      {!p.agreements.length && editing === null && <p className="muted">None on file. Exports and Schedule say so quietly; add one when a streamer agrees to your clips.</p>}
      <ul className="st-agreements">
        {p.agreements.map(a => editing === a.id
          ? <li key={a.id}><AgreementForm initial={a} accounts={p.accounts} busy={!!busy} onSave={d => void save(d, a.id)} onCancel={() => setEditing(null)} /></li>
          : (
            <li key={a.id} data-testid="agreement">
              <div className="row wrap"><b>{agreementCovers(a, p.accounts)}</b>
                <span className={a.in_force ? '' : 'warn-tx'} data-testid="agreement-state">{a.state}</span></div>
              <div className="t2">{[`from ${dayWords(a.start)}`, a.end ? `to ${dayWords(a.end)}` : '', a.monetisation ? 'monetisation allowed' : 'no monetisation',
                a.compilations ? 'compilations allowed' : 'no compilations'].filter(Boolean).join(' · ')}</div>
              {a.credit && <div className="small">Credit: {a.credit}</div>}
              {a.note && <div className="small t2">{a.note}</div>}
              <div className="row">
                <button className="btn ghost sm" onClick={() => setEditing(a.id ?? null)} disabled={editing !== null}>Change</button>
                {a.in_force && <button className="btn ghost sm" onClick={() => void revoke(a)} disabled={!!busy}>Revoke</button>}
                <button className="btn ghost sm" onClick={() => void remove(a)} disabled={!!busy}>Remove</button>
              </div>
            </li>
          ))}
      </ul>
      {editing === 'new' && <AgreementForm accounts={p.accounts} busy={!!busy} onSave={d => void save(d)} onCancel={() => setEditing(null)} />}
    </div>
  )
}

function Notes({ p, busy, send }: { p: Page; busy: string; send: Send }) {
  const [f, setF] = useState({ notes: p.notes, collaborators: p.collaborators, others: p.others })
  useEffect(() => { setF({ notes: p.notes, collaborators: p.collaborators, others: p.others }) }, [p.notes, p.collaborators, p.others])
  const dirty = f.notes !== p.notes || f.collaborators !== p.collaborators || f.others !== p.others
  return (
    <form className="panel st-panel" aria-labelledby="st-notes" data-testid="streamer-notes"
          onSubmit={e => { e.preventDefault(); void send('/api/streamers/update', f, 'Saved.') }}>
      <h2 id="st-notes">Your notes</h2>
      <label className="fld">Notes<textarea className="input" rows={4} value={f.notes} maxLength={4000}
        onChange={e => setF({ ...f, notes: e.target.value })} data-testid="streamer-notes-text" /></label>
      <label className="fld"><span className="th-help">Collaborators<Help label="Collaborators" text="Streamers they often stream with, typed by you. Clip Radar doesn't look for them on its own yet." /></span>
        <input className="input" value={f.collaborators} maxLength={4000} onChange={e => setF({ ...f, collaborators: e.target.value })} placeholder="Names, separated by commas" /></label>
      <label className="fld">Who else clips them<input className="input" value={f.others} maxLength={4000}
        onChange={e => setF({ ...f, others: e.target.value })} placeholder="Other clip channels you've seen" /></label>
      <div className="row"><button className="btn" type="submit" disabled={!dirty || !!busy} data-testid="streamer-notes-save">Save notes</button></div>
    </form>
  )
}

function Log({ p, busy, send, confirm }: { p: Page; busy: string; send: Send; confirm: Ask }) {
  const [note, setNote] = useState('')
  const [day, setDay] = useState(today())
  async function add() {
    if (await send('/api/streamers/log', { note, day }, 'Added to the log.')) setNote('')
  }
  async function remove(id: number) {
    if (!await confirm({ title: 'Remove this log entry?', ok: 'Remove', danger: true, body: 'It is deleted from the log.' })) return
    await send('/api/streamers/log/remove', { id })
  }
  return (
    <div className="panel st-panel" data-testid="streamer-log">
      <h2>Log</h2>
      <form className="row wrap" onSubmit={e => { e.preventDefault(); void add() }} aria-label="Add to the log">
        <label className="fld">Date<input className="input" type="date" required value={day} onChange={e => setDay(e.target.value)} /></label>
        <label className="fld grow">What happened<input className="input" value={note} maxLength={4000} onChange={e => setNote(e.target.value)}
          placeholder="Sent them a DM" data-testid="streamer-log-text" /></label>
        <button className="btn" type="submit" disabled={!note.trim() || !!busy} data-testid="streamer-log-add">Add</button>
      </form>
      {p.log.length > 0 ? (
        <ol className="st-log" data-testid="streamer-log-list">
          {p.log.map(e => (
            <li key={e.id}><span className="t2 nowrap">{dayWords(e.at)}</span> <span className="grow">{e.note}</span>
              <button className="btn ghost sm" aria-label={`Remove the entry of ${dayWords(e.at)}`} onClick={() => void remove(e.id)} disabled={!!busy}>Remove</button></li>
          ))}
        </ol>
      ) : <p className="muted">Nothing logged yet.</p>}
    </div>
  )
}

function ForgetBox({ p, busy, setBusy, confirm, toast, reload }: {
  p: Page; busy: string; setBusy: (s: string) => void; confirm: Ask; toast: ReturnType<typeof useToast>; reload: () => Promise<void>
}) {
  const [history, setHistory] = useState(false)
  const who = p.display || p.name
  async function forget() {
    const body = history
      ? `Deleted: your notes, log and agreements, and their history: ${p.moments.found} moment${p.moments.found === 1 ? '' : 's'} and ${p.stats.posts + p.stats.long.posts} post${p.stats.posts + p.stats.long.posts === 1 ? '' : 's'} with their views, from Clip Radar's history. Results keeps listing the posts until you forget the account in Settings › Views. This can't be undone.`
      : `Deleted: your status, notes, log and agreements with ${who}. Their moments and posts stay. This can't be undone.`
    if (!await confirm({ title: `Forget ${who}?`, ok: 'Forget', danger: true, body })) return
    setBusy('forget')
    try {
      await api(Forgot, '/api/streamers/forget', { name: p.name, history })
      toast(`Forgot ${who}.`)
      if (history) location.hash = '#streamers'
      else await reload()
    } catch (e) {
      toast(err(e), 'err')
    } finally {
      setBusy('')
    }
  }
  return (
    <details className="panel st-panel st-forget" data-testid="streamer-forget">
      <summary>Forget this streamer</summary>
      <label className="fld inline"><input type="checkbox" checked={history} onChange={e => setHistory(e.target.checked)} data-testid="streamer-forget-history" />
        <span className="th-help">Also their history<Help label="Also their history" text="Also deletes their moments, renders, posts and views from Clip Radar's history, so they're gone from the numbers here and from what Clip Radar remembers after a VOD is deleted. Reading your files again doesn't bring them back. Without it, only what you filled in is deleted." /></span></label>
      <div className="row"><button className="btn danger" onClick={() => void forget()} disabled={!!busy} data-testid="streamer-forget-go">Forget {who}</button></div>
    </details>
  )
}

