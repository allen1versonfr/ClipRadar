import { useCallback } from 'react'
import { api } from '../api/client'
import { type QueueSummary, type Status, Update } from '../api/schemas'
import { usePoll } from '../hooks/usePoll'
import { plural } from '../format'

/** The bar at the bottom: what's running (a live recording, renders), and an update when there is one. 6.21.0: gone
 *  while it has nothing to say. */
export function StatusBar({ status, error, queue }: { status: Status | undefined; error: string | undefined; queue: QueueSummary | undefined }) {
  const upd = usePoll(useCallback(() => api(Update, '/api/update'), []), 60_000).data
  if (error) return <footer className="status-bar"><span className="err-tx">{error}</span></footer>
  // each task links to where it's shown: a live session's Review, or Exports
  const tasks: Array<{ text: string; href: string; rec?: boolean; err?: boolean }> = []
  for (const l of status?.lives ?? []) {
    const href = `#review/live/${l.id}`
    // the full stream being saved too (5.5): said, so you know the whole recording is being kept
    if (l.status === 'recording') tasks.push({ text: `Recording ${l.title || 'a live stream'}${l.vod === 'keeping' ? ' · saving the full stream' : ''}`, href, rec: l.vod === 'keeping' })
    else if (l.status === 'waiting') tasks.push({ text: `Waiting for ${l.title || 'the stream'} to go live`, href })
    else if (l.status === 'starting' || l.status === 'reconnecting') tasks.push({ text: l.status === 'starting' ? 'Connecting to stream' : 'Reconnecting', href })
  }
  const held = queue?.held ?? 0
  const active = (queue?.active ?? 0) - held
  if (active) tasks.push({ text: `Rendering ${plural(active, 'clip')}`, href: '#exports' })
  const waiting = [held && plural(held, 'clip'), queue?.titles && plural(queue.titles, 'title')].filter(Boolean).join(' and ')
  if (waiting) tasks.push({ text: `${waiting} waiting for ${queue?.why === 'game' ? 'the game to close' : 'Gaming mode to be turned off'}`,
                            href: queue?.why === 'game' ? '#exports' : '#settings/perf' })
  // 5.11.0: scheduled posting
  if (status?.posting) tasks.push({ text: `Posting to ${status.posting.platform === 'tiktok' ? 'TikTok' : 'YouTube Shorts'}: ${status.posting.title || 'a clip'}`, href: '#schedule' })
  if (status?.needs_you) tasks.push({ text: `${plural(status.needs_you, 'post')} ${status.needs_you === 1 ? 'needs' : 'need'} you`, href: '#schedule', err: true })
  if (status?.compilation_due) tasks.push({ text: `Your ${status.compilation_due}ly compilation is due`, href: '#compilations' })
  if (!tasks.length && status?.next_post != null) {
    tasks.push({ text: `Next post ${new Date(status.next_post * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`, href: '#schedule' })
  }
  const update = upd?.available && (!upd.rollback || ['downloading', 'preparing', 'installing'].includes(upd.state))
  // the region stays in the page (empty, no height): a screen reader only reads news out from one that was already there
  return (
    <footer className={`status-bar${tasks.length || update ? '' : ' empty'}`} data-testid="status-bar">
      <span className="sb-tasks" aria-live="polite">{tasks.map(t => <a key={t.text} className={`task${t.rec ? ' rec' : ''}${t.err ? ' err' : ''}`} href={t.href} data-testid={t.rec ? 'sb-rec' : undefined}><i />{t.text}</a>)}</span>
      {update && (
        <a className="sb-update" href="#settings/updates" data-testid="sb-update">
          {upd.rollback ? `Going back to ${upd.latest}…`
            : upd.state === 'downloading' ? `Downloading update ${Math.round(upd.progress * 100)}%`
            : upd.state === 'preparing' || upd.state === 'installing' ? 'Installing update…' : `Update to ${upd.latest}`}
        </a>
      )}
    </footer>
  )
}
