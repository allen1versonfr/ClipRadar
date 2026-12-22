import type { RecentItem } from '../../api/schemas'
import { NavIcon } from '../../components/NavIcon'
import { Tip } from '../../components/Tip'
import { ago, sourceWord } from '../../format'
import { fmtTime } from '../exports/renderStatus'
import { Signal } from './Signal'

/** How far you got with it, in words. */
export function progressWords(r: RecentItem): string {
  const v = r.review
  if (!v || !(v.todo || v.kept || v.skipped)) return ''
  const kept = v.kept ? `${v.kept} kept` : ''
  return v.todo ? [`${v.todo} to go through`, kept].filter(Boolean).join(', ') : ['All done', kept].filter(Boolean).join(', ')
}

/** Home › Your streams (6.21.0, called Recent before): the last videos you opened, with a picture, how loud each was and
 *  where its clips are. */
export function Streams({ list, error, onOpen, onRemove }: { list: RecentItem[] | undefined; error: string; onOpen: (src: string) => void; onRemove: (src: string) => void }) {
  return (
    <section className="streams" aria-labelledby="streams-h">
      <h2 id="streams-h" className="display">Your streams</h2>
      {!list ? <p className={error ? 'err-tx' : 'muted'} role={error ? 'alert' : undefined}>{error ? `Couldn't list your streams: ${error}` : 'Loading your streams…'}</p>
        : !list.length ? <p className="muted" data-testid="streams-empty">Nothing here yet. Paste a link above, and it shows up here with its clips.</p>
        : <ul className="stream-list" data-testid="recent-table">
          {list.map(r => {
            const more = !!r.review?.todo, words = progressWords(r)
            return (
              <li key={r.source} className="stream" data-testid="recent-row">
                <span className="stream-pic"><NavIcon id="vod" />{r.thumb && <img src={r.thumb} alt="" loading="lazy" decoding="async" onError={e => { e.currentTarget.hidden = true }} />}</span>
                <div className="stream-main">
                  <div className="stream-top"><b className="ellipsis" title={r.title}>{r.title}</b>
                    <span className="tnum">{r.duration ? fmtTime(r.duration) : ''}</span></div>
                  {r.signal && r.signal.v.length > 1 && <Signal v={r.signal.v} clips={r.signal.clips} />}
                  <div className="stream-sub">{words && <span>{words}</span>}
                    <span className="stream-when" title={r.source}>{[sourceWord(r.source), r.updated ? ago(r.updated) : ''].filter(Boolean).join(', ')}</span></div>
                </div>
                <div className="stream-acts">
                  <button className="btn" aria-label={`${more ? 'Carry on with' : 'Open'} ${r.title}`} onClick={() => onOpen(r.source)} data-testid="recent-open">{more ? 'Carry on' : 'Open'}</button>
                  <Tip text="Takes it off this list. Nothing is deleted, and it comes back when you open it again.">
                    <button className="ibtn" aria-label={`Remove ${r.title} from Your streams`} data-testid="recent-remove" onClick={() => onRemove(r.source)}>×</button></Tip>
                </div>
              </li>
            )
          })}
        </ul>}
    </section>
  )
}
