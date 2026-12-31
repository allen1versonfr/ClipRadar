import { api } from '../../api/client'
import { MissedMoments } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { dayOf } from './history'
import { useLoad } from './useLoad'

const TIP = 'Counts moments two or more Twitch clips were made of, or with 500+ views, on VODs opened on Automatic and live '
  + 'recordings a day old. Deep scan finds count as '
  + 'suggested. Clip Radar also uses viewers’ clips to find moments, so this shows what it still left out. Not every one is a good clip: '
  + 'some are in-jokes or mistakes. It’s most viewed first, up to 30, and only the streamer filter applies. A row ends with why it was '
  + 'missed, for VODs opened since 6.53.0 and streams recorded since 6.55.0.'

/** missed.WHY, as a row says it. One this version doesn't know says nothing. */
const WHY: Record<string, string> = { no_peak: 'nothing stood out in chat or sound', below: 'scored too low', full: 'the clip list was full',
  merged: 'too close to another clip', cut: 'a clip there left out the main part', edge: 'in the first or last minute',
  crowd: 'only one or two people in chat', learned: 'not like the clips you usually keep' }

/** 6.15.0: moments viewers clipped, or you added, that Clip Radar hadn't suggested (missed.summary). */
export function Missed({ streamer }: { streamer: string }) {
  const d = useLoad(() => api(MissedMoments, `/api/history/missed?streamer=${encodeURIComponent(streamer)}`), streamer)
  const m = d.data
  return (
    <section className="hs-analytics" aria-labelledby="hs-missed-h" aria-busy={d.state === 'loading'} data-testid="history-missed">
      <h2 id="hs-missed-h" className="th-help">What it missed<Help label="What it missed" text={TIP} /></h2>
      {d.state === 'error' && <p className="err-tx" role="alert">{d.error}</p>}
      {!m && d.state === 'loading' && <p className="muted">Loading…</p>}
      {m && !m.clipped && !m.added && <p className="t2" data-testid="history-missed-none">
        Nothing to compare yet. It needs a Twitch VOD that viewers clipped, or a clip you added yourself.</p>}
      {!!m?.clipped && <p className="hs-lead" data-testid="history-missed-share"><b className="tnum">Suggested {m.found.toLocaleString()} of {m.clipped.toLocaleString()}</b>
        <span className="t2"> moments viewers clipped, on {m.streams.toLocaleString()} stream{m.streams === 1 ? '' : 's'}</span></p>}
      {!!m?.added && <p className="t2">You added {m.added.toLocaleString()} more that neither had.</p>}
      {!!m?.missed.length && <ul className="hs-missed">
        {m.missed.map((x, i) => {
          const name = x.title || 'Untitled moment'
          return <li key={i} data-testid="history-missed-row">
            {x.link ? <a className="name-link" href={x.link} target="_blank" rel="noreferrer">{name}</a> : <span>{name}</span>}
            <span className="t2 tnum">{[x.streamer, x.when ? dayOf(x.when) : '',
              x.clips ? `${x.clips} clip${x.clips === 1 ? '' : 's'}, ${x.views.toLocaleString()} view${x.views === 1 ? '' : 's'}` : '',
              x.added ? 'you added it' : '', WHY[x.why] ?? ''].filter(Boolean).join(' · ')}</span>
          </li>
        })}
      </ul>}
    </section>
  )
}
