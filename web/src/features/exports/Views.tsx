import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { PerfLinked, type PostViews, type QueueItem } from '../../api/schemas'
import { Tip } from '../../components/Tip'
import { linkHint, linkPlatforms } from './postViews'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Exports › Links to the posts (5.9.0): where the clip went, one box per platform, saved as you type. A link Clip
 *  Radar read itself is filled in; one it couldn't is pasted here. */
export function PostLinks({ q, onChanged }: { q: QueueItem; onChanged: () => Promise<void> }) {
  if (q.status !== 'done') return null
  return (
    <section className="post-panel" aria-labelledby={`pl-${q.id}`} data-testid="post-links">
      <h3 id={`pl-${q.id}`}>Links to the posts</h3>
      {linkPlatforms(q).map(p => (
        <LinkBox key={`${q.id}-${p.platform}`} q={q} platform={p.platform} label={p.label} onChanged={onChanged} />
      ))}
    </section>
  )
}

function LinkBox({ q, platform, label, onChanged }: {
  q: QueueItem; platform: PostViews['platform']; label: string; onChanged: () => Promise<void>
}) {
  const v = q.views.find(x => x.platform === platform)
  const [url, setUrl] = useState(v?.link === 'found' ? v.url : '')
  const [error, setError] = useState('')
  const t = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => { setUrl(v?.link === 'found' ? v.url : ''); setError('') }, [q.id, v?.url, v?.link])
  useEffect(() => () => clearTimeout(t.current), [])
  function typed(next: string) {
    setUrl(next)
    clearTimeout(t.current)
    t.current = setTimeout(() => {
      api(PerfLinked, '/api/performance/link', { item: q.id, platform, url: next.trim() })
        .then(() => { setError(''); void onChanged() }, e => setError(err(e)))
    }, 600)
  }
  async function notPosted() {
    try {
      await api(PerfLinked, '/api/performance/dismiss', { item: q.id, platform })
      await onChanged()
    } catch (e) {
      setError(err(e))
    }
  }
  if (v?.link === 'dismissed') return null
  const id = `pl-${q.id}-${platform}`
  return (
    <div className="fld" data-testid={`link-${platform}`}>
      <label htmlFor={id}>{label}</label>
      <input id={id} className="input" maxLength={300} spellCheck={false} value={url} onChange={e => typed(e.target.value)}
             placeholder={platform === 'tiktok' ? 'https://www.tiktok.com/@you/video/…' : 'https://youtube.com/shorts/…'} />
      <span className="hint">{linkHint(v, platform)}</span>
      {error && <span className="err-tx" role="alert">{error}</span>}
      {/* 5.14.0: the post's views are on the Results screen */}
      {v?.key && v.link === 'found' && <span className="row"><a className="btn sm" href={`#results/${v.key}`} data-testid={`results-${platform}`}>See its views in Results</a></span>}
      {v?.link === 'needed' && !url && (
        <span className="row">
          <Tip start text="Stops asking for this link, and counts the clip as one you kept rather than posted.">
            <button className="btn sm ghost" onClick={() => void notPosted()} data-testid={`not-posted-${platform}`}>I didn't post it</button>
          </Tip>
        </span>
      )}
    </div>
  )
}
