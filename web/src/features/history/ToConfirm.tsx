import { useId, useState } from 'react'
import { api } from '../../api/client'
import { HistoryConfirm, Ok, type ConfirmPost } from '../../api/schemas'
import { EmptyState } from '../../components/EmptyState'
import { Help } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { fmtCount } from '../exports/postViews'
import { SITE_WORD, clock, dayOf } from './history'
import { useLoad } from './useLoad'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const load = () => api(HistoryConfirm, '/api/history/confirm')

/** Posts made before Clip Radar kept a history (plan §6): links the matcher wasn't sure of, to confirm or reject, and
 *  posts it couldn't give a streamer ("Which streamer?"), grouped by their hashtag so a group gets one at once. */
export function ToConfirm({ onChanged }: { onChanged: () => void }) {
  const d = useLoad(load, 'confirm')
  const toast = useToast()
  const [busy, setBusy] = useState('')
  async function send(path: string, body: Record<string, unknown>, said: string, key: string) {
    setBusy(key)
    try {
      await api(Ok, path, body)
      toast(said)
      d.reload()
      onChanged()
    } catch (e) {
      toast(err(e), 'err')
    } finally {
      setBusy('')
    }
  }
  if (d.state === 'error' && !d.data) return <p className="banner err" role="alert" data-testid="confirm-error">{d.error}</p>
  if (!d.data) return <p className="muted pad" aria-busy="true" data-testid="confirm-loading">Loading…</p>
  const c = d.data
  const groups = c.which.groups, loose = c.which.untagged
  if (!c.suggestions.length && !c.which.posts) {
    return <EmptyState title="Nothing to confirm" testId="confirm-empty">Every post Clip Radar found is linked to a moment or a streamer, or you've answered for it.</EmptyState>
  }
  return (
    <div className="hs-confirm" aria-busy={d.state === 'loading'}>
      {!!c.suggestions.length && <section className="hs-block" aria-labelledby="hs-sugg">
        <h2 id="hs-sugg">Is this the moment? <span className="t2 tnum">{c.suggestions.length}</span>
          <Help label="Match suggestions" text="Posts made before Clip Radar kept a history, and the moment or streamer they might be of. Clip Radar links a post on its own only when the evidence is strong; these it wasn't sure of. What you answer is kept: a later check never changes it." /></h2>
        <ul className="hs-cards">
          {c.suggestions.map(s => (
            <li key={s.post_id} className="hs-card" data-testid="confirm-suggestion">
              <PostLine p={s} />
              <ul className="hs-options">
                {s.options.map(o => {
                  const key = `${s.post_id}|${o.level}|${o.target}`
                  return (
                    <li key={key}>
                      <div>{o.level === 'moment'
                        ? <><b>{o.title || 'A moment'}</b><span className="t2">{[o.streamer, o.when ? dayOf(o.when) : '', o.at != null ? `at ${clock(o.at)}` : ''].filter(Boolean).map(x => ` · ${x}`).join('')}</span></>
                        : <><span className="t2">Streamer </span><b>{o.streamer}</b></>}
                        {o.evidence && <div className="t2">{o.evidence}</div>}</div>
                      <div className="row">
                        <button className="btn sm" disabled={!!busy} data-testid="confirm-yes"
                                onClick={() => void send('/api/history/match', { post_id: s.post_id, level: o.level, target: o.target, state: 'confirmed' }, 'Linked.', key)}>Yes, it's this</button>
                        <button className="btn sm ghost" disabled={!!busy} data-testid="confirm-no"
                                onClick={() => void send('/api/history/match', { post_id: s.post_id, level: o.level, target: o.target, state: 'rejected' }, "Won't be suggested again.", key)}>No</button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </li>
          ))}
        </ul>
      </section>}
      {!!c.which.posts && <section className="hs-block" aria-labelledby="hs-which">
        <h2 id="hs-which">Which streamer? <span className="t2 tnum">{c.which.posts}</span>
          <Help label="Which streamer?" text="Posts nothing names a streamer for. Posts with the same hashtag are grouped, so you can give a whole group its streamer at once. It counts for that streamer's page and History, and a later check never changes it." /></h2>
        <ul className="hs-cards">
          {groups.map(g => (
            <li key={g.tag} className="hs-card" data-testid="which-group">
              <Assign label={`#${g.tag}`} sub={`${g.n} post${g.n === 1 ? '' : 's'}`} streamers={c.streamers} busy={!!busy}
                      guess={c.streamers.find(n => n.replace(/[^a-z0-9]/g, '') === g.tag.replace(/[^a-z0-9]/g, '')) ?? ''}
                      onAssign={name => void send('/api/history/assign', { post_ids: g.posts.map(p => p.post_id), streamer: name }, `${g.n} post${g.n === 1 ? '' : 's'} given to ${name}.`, g.tag)} />
              <details><summary className="t2">See the posts</summary>
                <ul className="hs-list">{g.posts.map(p => <li key={p.post_id}><PostLine p={p} /></li>)}</ul></details>
            </li>
          ))}
          {loose.map(p => (
            <li key={p.post_id} className="hs-card" data-testid="which-post">
              <PostLine p={p} />
              <Assign label="" sub="" streamers={c.streamers} busy={!!busy} guess=""
                      onAssign={name => void send('/api/history/assign', { post_ids: [p.post_id], streamer: name }, `Given to ${name}.`, p.post_id)} />
            </li>
          ))}
        </ul>
      </section>}
    </div>
  )
}

function PostLine({ p }: { p: ConfirmPost }) {
  return (
    <div className="hs-post">
      <div className="t1 hs-caption">{p.caption || 'No caption'}</div>
      <div className="t2">{[SITE_WORD[p.platform] ?? p.platform, p.posted_at ? dayOf(p.posted_at) : '', p.views != null ? `${fmtCount(p.views)} views` : ''].filter(Boolean).join(' · ')}
        {p.url && <> · <a className="name-link" href={p.url} target="_blank" rel="noreferrer">Open the post</a></>}</div>
    </div>
  )
}

function Assign({ label, sub, streamers, guess, busy, onAssign }: {
  label: string; sub: string; streamers: string[]; guess: string; busy: boolean; onAssign: (name: string) => void
}) {
  const [name, setName] = useState(guess)
  const listId = useId()
  return (
    <form className="row wrap hs-assign" onSubmit={e => { e.preventDefault(); if (name.trim()) onAssign(name.trim()) }}>
      {label && <span className="hs-assign-tag"><b>{label}</b> <span className="t2">{sub}</span></span>}
      <input className="input" list={listId} value={name} onChange={e => setName(e.target.value)} placeholder="Streamer's channel name"
             aria-label={label ? `Streamer for ${label}` : 'Streamer for this post'} spellCheck={false} data-testid="which-name" />
      <datalist id={listId}>{streamers.map(s => <option key={s} value={s} />)}</datalist>
      <button className="btn sm" disabled={busy || !name.trim()} data-testid="which-assign">{label ? 'Give them this streamer' : 'Give it this streamer'}</button>
    </form>
  )
}
