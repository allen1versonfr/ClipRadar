import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { type QueueItem, RelatedView } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { typedFor } from './Posting'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const KIND: Record<string, string> = { segment: 'Segment', compilation: 'Compilation', vod: 'Full VOD' }

export const RELATED_TIP = 'The link YouTube shows on the Short, to one of your own long videos. Clip Radar fills in the uploaded segment '
  + 'this clip is in. If there isn’t one, it takes a compilation with this clip, then the stream’s full VOD. A scheduled post keeps '
  + 'the video shown here. YouTube only takes it on a channel with advanced features.'

/** 6.69.0: the long video a Short links to on YouTube (src/related.py): the match filled in, another of yours, or None.
 *  Nothing for a clip that doesn't go up as a Short. */
export function RelatedVideo({ q, onChanged }: { q: QueueItem; onChanged: () => Promise<void> }) {
  const [view, setView] = useState<RelatedView>()
  const [error, setError] = useState('')
  const state = q.yt?.auto ?? ''
  useEffect(() => {
    let live = true
    setView(undefined); setError('')
    api(RelatedView, `/api/related?item=${encodeURIComponent(q.id)}`)
      .then(v => { if (live) setView(v) }).catch(e => { if (live) setError(err(e)) })
    return () => { live = false }
  }, [q.id, state])
  if (view && !view.short) return null
  const sent = ['working', 'published', 'scheduled'].includes(state)
  const pick = (related: string) => { setView(v => v && { ...v, related }); typedFor(q.id, { related }, onChanged) }
  return (
    <div className="fld" data-testid="related">
      <span className="th-help"><label htmlFor={`related-${q.id}`}>Related video</label><Help label="Related video" text={RELATED_TIP} /></span>
      <select id={`related-${q.id}`} className="input" value={view?.related ?? ''} disabled={!view || sent} aria-busy={!view && !error}
              onChange={e => pick(e.target.value)} data-testid="related-pick">
        <option value="">{view || error ? 'None' : 'Looking for its long video…'}</option>
        {view?.options.map(o => <option key={o.id} value={o.id}>{`${KIND[o.kind] ?? 'Video'}: ${o.title}${o.id === view.match ? ' (match)' : ''}`}</option>)}
      </select>
      {error && <p className="err-tx" role="alert">Couldn’t look up your long videos: {error}</p>}
      {view && !view.options.length && <span className="hint">You haven’t uploaded a long video with Clip Radar yet.</span>}
      {q.yt?.related_note && <p className="hint warn-tx" role="status" data-testid="related-note">{q.yt.related_note}</p>}
    </div>
  )
}
