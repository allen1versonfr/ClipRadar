import { LayoutGroup, motion, type Transition } from 'motion/react'
import type { ReactNode } from 'react'
import type { QueueItem } from '../../api/schemas'
import { ClipPic } from '../../components/ClipPic'
import { useTimings } from '../../motion'
import { pendingPosts, schedCells, wentOut } from '../schedule/schedule'
import { postedCells } from './postStatus'
import { fmtTime, statusText } from './renderStatus'

export type Group = 'making' | 'ready' | 'scheduled' | 'posted'
const HEADS: Array<[Group, string]> = [['making', 'Being made'], ['ready', 'Ready to post'], ['scheduled', 'Scheduled'], ['posted', 'Posted']]

/** Where a clip stands on the wall. One posted in one place and scheduled in another is still going out: Scheduled. */
export const groupOf = (q: QueueItem): Group => q.status !== 'done' ? 'making' : pendingPosts(q) ? 'scheduled' : wentOut(q) ? 'posted' : 'ready'

/** Finished and still to post (6.26.0, Select all unposted): not posted or scheduled anywhere, and not on its way: a clip
 *  uploading now, or with Post pressed and not confirmed, may be up already. */
export const unposted = (q: QueueItem) => groupOf(q) === 'ready' && ![q.handoff?.auto, q.yt?.auto].some(a => ['working', 'pressed', 'scheduled'].includes(a ?? ''))

/** The wall's groups in order, empty ones left out. Being made runs in the order clips will be done, failed ones last;
 *  the others newest first. `items` is the queue as it is, oldest first. */
export function groups(items: QueueItem[]): Array<{ key: Group; head: string; items: QueueItem[] }> {
  const turn = (q: QueueItem) => q.status === 'rendering' ? 0 : q.status === 'queued' ? 1 : 2
  return HEADS.map(([key, head]) => {
    const mine = items.filter(q => groupOf(q) === key)
    return { key, head, items: key === 'making' ? mine.sort((a, b) => turn(a) - turn(b)) : mine.reverse() }
  }).filter(g => g.items.length)
}

/** Exports as a wall of posters (6.23.0, docs/plans/fresh-look.md §4). */
export function Wall({ items, now, hold = '', sel, onSelect, ticked, onTick, onRetry, showSource, actions = {} }: {
  items: QueueItem[]; now: number
  /** what waiting clips wait for, when it isn't their turn: a game, or Gaming mode */
  hold?: '' | 'game' | 'gaming' | undefined
  sel: string | undefined; onSelect: (id: string) => void
  ticked: Set<string>; onTick: (id: string, on: boolean) => void; onRetry: (id: string) => void
  /** clips of more than one video are listed, so each says which */
  showSource: boolean
  /** a group's own button, on its heading */
  actions?: Partial<Record<Group, ReactNode>>
}) {
  const tm = useTimings()
  return (
    // 6.42.0: a poster slides to its new place (finished, so off to Ready to post; posted, so on to Posted) instead of
    // jumping, and the others close up behind it. Each card keeps its clip's id across the groups, so it's the same card moving.
    <LayoutGroup id="ex-wall">
    <div className={`ex-wall${ticked.size ? ' ticking' : ''}`} data-testid="exports-wall">
      {groups(items).map(g => {
        const failed = g.items.filter(q => q.status === 'error').length
        const count = g.key === 'making' && failed ? [g.items.length - failed || '', `${failed} failed`].filter(Boolean).join(', ') : g.items.length
        return (
          <section key={g.key} aria-labelledby={`ex-g-${g.key}`} data-testid={`ex-group-${g.key}`}>
            <div className="ex-head"><h2 id={`ex-g-${g.key}`}>{g.head} <span className="muted">{count}</span></h2>{actions[g.key]}</div>
            <ul>{g.items.map(q => <Card key={q.id} q={q} group={g.key} move={tm.move} now={now} hold={hold} on={q.id === sel} onSelect={() => onSelect(q.id)}
              ticked={ticked.has(q.id)} onTick={on => onTick(q.id, on)} onRetry={() => onRetry(q.id)} showSource={showSource} />)}</ul>
          </section>
        )
      })}
    </div>
    </LayoutGroup>
  )
}

function Card({ q, group, move, now, hold, on, onSelect, ticked, onTick, onRetry, showSource }: {
  q: QueueItem; group: Group; move: Transition; now: number; hold: '' | 'game' | 'gaming'; on: boolean; onSelect: () => void
  ticked: boolean; onTick: (on: boolean) => void; onRetry: () => void; showSource: boolean
}) {
  const st = statusText(q, now)
  if (q.status === 'queued' && hold) st.label = hold === 'game' ? 'Waiting for the game to close' : 'Waiting for Gaming mode to be turned off'
  const title = q.title || `Clip ${q.rank ?? ''}`.trim()
  const pic = { item: q.id, rendered: q.status === 'done', thumb: q.thumb, stamp: q.status === 'done' ? q.stage_at : 0 }
  const part = q.status === 'rendering' ? st.fraction : null
  const posts = group === 'posted' || group === 'scheduled' ? postedCells(q) : postedCells(q).filter(c => c.tone !== 'ok')
  const needs = Object.values(q.sched ?? {}).some(p => p.state === 'needs')
  return (
    <motion.li layoutId={q.id} layout="position" transition={move} initial={false}
               className={`ex-card ${q.status}${on ? ' sel' : ''}`} data-testid="export-row" data-id={q.id} data-status={q.status}>
      <button className="ex-open" aria-pressed={on} onClick={onSelect}>
        <span className="ex-poster">
          <ClipPic key={q.status} {...pic} />
          {/* it fills with colour from the bottom as FFmpeg gets through it; only while there's a real percentage */}
          {part !== null && <span className="ex-fill" style={{ clipPath: `inset(${(1 - part) * 100}% 0 0 0)` }}><ClipPic {...pic} /></span>}
          {part !== null && <i className="ex-line" style={{ transform: `translateY(${(1 - part) * 100}%)` }} />}
          {part !== null && <b className="ex-tag big">{Math.round(part * 100)}%</b>}
          {q.status === 'rendering' && part === null && <b className="ex-tag">Preparing</b>}
          {q.status === 'queued' && <b className="ex-tag">Waiting</b>}
          {q.status === 'error' && <b className="ex-tag err">Failed</b>}
          {needs && <b className="ex-tag err">Needs you</b>}
          {q.platform === 'youtube' && <b className="ex-tag plat-tag">YouTube</b>}
        </span>
        <span className="t1">{title}</span>
      </button>
      {showSource && <span className="t2 ellipsis" title={q.source_title}>{q.source_title}</span>}
      <span className={`st ${q.status}`} data-testid="export-status">
        {q.status === 'done' ? <><span className="sr-only">{st.label}, </span>{fmtTime(q.duration)}</> : st.label}</span>
      {q.status === 'error' && <span className="why" title={q.error}>{q.error}</span>}
      {q.warning && q.status !== 'error' && <span className="why warn" title={q.warning}>{q.warning}</span>}
      {posts.map(c => <span key={c.platform} className={`tt-cell ${c.tone}`} title={c.title || undefined} data-testid="export-posted" data-platform={c.platform}>
        {c.platform === 'youtube' ? 'YouTube' : 'TikTok'}: {c.text}</span>)}
      {schedCells(q, new Date()).map(c => <span key={c.text} className={`tt-cell ${c.tone}`} title={c.title} data-testid="export-sched">{c.text}</span>)}
      {(q.status === 'error' || q.captions_skipped) && <button className="btn sm" data-testid="export-retry" onClick={onRetry}>Try again</button>}
      <label className="ex-tick"><input type="checkbox" aria-label={`Tick ${title}`} checked={ticked} onChange={e => onTick(e.target.checked)} data-testid="export-tick" /></label>
    </motion.li>
  )
}
