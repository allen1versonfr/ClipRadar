import type { Overview, QueueSummary, RecentItem } from '../../api/schemas'
import type { z } from 'zod'

/** Where your clips are, from found to posted, each number opening its screen (6.21.0). Not there until there's something to count. */
export function Counts({ recent, counts, queue, onOpen }: {
  recent: RecentItem[] | undefined; counts: z.infer<typeof Overview> | undefined; queue: QueueSummary | undefined; onOpen: (source: string) => void }) {
  const todo = (recent ?? []).reduce((n, r) => n + (r.review?.todo ?? 0), 0)
  const next = recent?.find(r => r.review?.todo)
  const held = queue?.held ?? 0, active = queue?.active ?? 0
  if (!recent || !counts || (!recent.length && !active && !counts.ready && !counts.scheduled && !counts.posted)) return null
  const cell = (n: number, words: string, href: string, id: string, note = '') => (
    <a className={`count${n ? '' : ' none'}`} href={href} data-testid={`count-${id}`}><b>{n}</b><span>{words}{note && <small>{note}</small>}</span></a>)
  return (
    <nav className="counts" aria-label="Your clips">
      {next ? <button className="count lead" onClick={() => onOpen(next.source)} title={`Open ${next.title}`} data-testid="count-todo"><b>{todo}</b><span>to go through</span></button>
        : <a className="count lead none" href="#review" data-testid="count-todo"><b>0</b><span>to go through</span></a>}
      {cell(active - held, 'rendering', '#exports', 'rendering', held ? `${held} waiting` : '')}
      {cell(counts.ready, 'ready to post', '#exports', 'ready')}
      {cell(counts.scheduled, 'scheduled', '#schedule', 'scheduled')}
      {cell(counts.posted, 'posted in 7 days', '#results', 'posted')}
    </nav>
  )
}
