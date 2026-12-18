import type { BestTimes, SchedBest } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { SURE } from '../results/Learned'
import { BEST_PLATFORMS, bestLine, bestTip, hourName, isBestHour, lineText, platName } from './best'

/** Schedule's row of best posting times (6.12.1), one line per platform shown, under the posting rules. */
export function BestTimesRow({ data, error, plat, onRetry }: {
  data: SchedBest | undefined; error: string; plat: '' | 'tiktok' | 'shorts'; onRetry: () => void
}) {
  const sites = BEST_PLATFORMS.filter(p => !plat || p === plat)
  const tz = data?.tiktok?.tz || data?.shorts?.tz || ''
  return (
    <div className="sched-sum sched-best" data-testid="sched-best" aria-live="polite">
      <span className="lead"><b>When your posts did best</b><Help label="When your posts did best" text={bestTip(tz)} /></span>
      {error && !data
        ? <span className="err-tx" data-testid="best-error">Couldn&rsquo;t load them ({error}).
            {' '}<button className="link" onClick={onRetry} data-testid="best-retry">Try again</button></span>
        : !data
          ? <span className="muted" data-testid="best-loading">Loading&hellip;</span>
          : sites.map(p => {
              const l = bestLine(data[p])
              return (
                <span key={p} data-testid="best-line" data-platform={p} data-kind={l.kind} className={l.kind === 'best' ? '' : 'muted'}>
                  <b>{platName(p)}:</b> {lineText(l)}
                  {l.kind === 'best' && <> <span className={`rs-sure ${l.sure}`} title={SURE[l.sure][1]}>{SURE[l.sure][0].toLowerCase()}</span></>}
                </span>
              )
            })}
      {data && <a href="#results">Every hour in Results</a>}
    </div>
  )
}

/** The time picker's 24 hours, the suggested ones filled and the picked one ringed. The words beside it say the
 *  same, so the strip itself is hidden from screen readers. */
export function HourStrip({ bt, picked }: { bt: BestTimes; picked: number | null }) {
  return (
    <div className="best-strip" aria-hidden="true" data-testid="best-strip">
      <div className="cells">
        {Array.from({ length: 24 }, (_, h) => (
          <i key={h} data-hour={h} className={`${isBestHour(bt, h) ? 'on' : ''}${picked === h ? ' cur' : ''}`}
             title={`${hourName(h)}${isBestHour(bt, h) ? ': a best hour' : ''}`} />
        ))}
      </div>
      <div className="axis"><span>12 AM</span><span>6 AM</span><span>noon</span><span>6 PM</span></div>
    </div>
  )
}
