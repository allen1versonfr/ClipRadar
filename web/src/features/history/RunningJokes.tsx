import { api } from '../../api/client'
import { RunningJokes as Data } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { dayOf } from './history'
import { useLoad } from './useLoad'

const TIP = 'Unusual phrases this streamer said on at least two different streams, that no other streamer you clip says. Things said on '
  + 'nearly every stream (a greeting, a habit) are left out. Click one to see its moments. It only knows moments whose words Clip Radar has, '
  + 'and some will be a game’s own words, not a joke.'

/** 6.15.0: the phrases one streamer keeps coming back to (callbacks.running). A click searches the phrase. */
export function RunningJokes({ streamer, onPick }: { streamer: string; onPick: (phrase: string) => void }) {
  const d = useLoad(() => api(Data, `/api/history/running?streamer=${encodeURIComponent(streamer)}`), streamer)
  return (
    <section className="hs-analytics" aria-labelledby="hs-jokes-h" aria-busy={d.state === 'loading'} data-testid="history-jokes">
      <h2 id="hs-jokes-h" className="th-help">Running jokes<Help label="Running jokes" text={TIP} /></h2>
      {d.state === 'error' && <p className="err-tx" role="alert">{d.error}</p>}
      {!d.data && d.state === 'loading' && <p className="muted">Looking through what was said…</p>}
      {d.data && !d.data.phrases.length && <p className="t2" data-testid="history-jokes-none">
        {d.data.streams < 2 ? 'Clip Radar needs moments with words from at least two of their streams.' : `Nothing came back across ${d.data.streams} streams yet.`}</p>}
      {!!d.data?.phrases.length && <ul className="hs-jokes">
        {d.data.phrases.map(p => <li key={p.phrase}>
          <button className="btn sm hs-chip" onClick={() => onPick(p.phrase)} data-testid="history-joke">{p.phrase} <span className="t2 tnum">{p.streams} streams</span></button>
          {p.last && <span className="t2">last on {dayOf(p.last)}</span>}
        </li>)}
      </ul>}
    </section>
  )
}
