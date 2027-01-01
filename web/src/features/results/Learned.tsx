import { useState } from 'react'
import type { BestTimes, Insight, Insights, ViewsRanking } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { SHORTS } from './results'

// Phase 6 of docs/plans/clip-intelligence-primary.md (learning-from-views.md §4.1, §4.6, §8.3, §8.4): what Results
// learned from your posts' views. The sentences and their numbers come from the server (viewslearn.py), which keeps the
// wording rules; this file only lays them out.

export const WORKING_TIP = 'Clip Radar compares your posts that did better than your usual with those that didn\'t: what '
  + 'the moment had, the kind of title, the length, whether it opened with the payoff, the streamer, the game and the edit settings. Only differences that hold '
  + 'up across enough posts are shown. A clear pattern has at least 15 posts on each side and a difference chance would make '
  + 'less than 1 time in 20, counting every comparison tried; an early sign is weaker and could still go away. It can\'t '
  + 'tell why a post did well, so read these as hints.'

export const SURE: Record<Insight['sure'], [string, string]> = {
  clear: ['Clear pattern', 'At least 15 posts on each side, and a difference that chance would make less than 1 time in 20, counting every comparison tried.'],
  early: ['Early sign', 'Fewer posts or a smaller margin than a clear pattern: it could still go away as more posts reach a week.'],
}

/** The Ranking uses views tile (§4.1): how much ranking uses views now, in a word and a line. */
export function rankingTile(rk: ViewsRanking | null | undefined): { v: string; s: string } {
  if (!rk) return { v: 'Not yet', s: 'works out once Results has loaded' }
  switch (rk.status) {
    case 'off': return { v: 'Off', s: 'Settings › Views › Use views when ranking clips' }
    case 'failed_check': return { v: 'Paused', s: 'it didn’t pass the check on your posts' }
    case 'on': return { v: `${Math.round(rk.trust * 100)}%`, s: `of the full effect · full at ${rk.full} posts` }
    default: return { v: 'Not yet', s: `${rk.posts} of ${rk.min} posts with a week of views and the moment’s signals` }
  }
}

export function rankingTip(rk: ViewsRanking | null | undefined): string {
  const min = rk?.min ?? 20, full = rk?.full ?? 100
  return `How much your posts' views move similar moments up Clip Radar's list. It starts at ${min} posts with a week of `
    + 'views and the moment\'s signals, and only while it puts the better-viewed post first more often than a coin toss on '
    + `your newest posts; it grows to its full effect at ${full}. It never adds or removes moments. How much is set in `
    + 'Settings › Views.'
}

/** "22:00" for an hour of the day (0 to 23; 24 wraps to 0). */
export const hourWord = (h: number) => `${String(((h % 24) + 24) % 24).padStart(2, '0')}:00`

/** Whether hour h is inside a window that starts at start and ends (exclusive) at end, which can wrap midnight. */
export function inWindow(h: number, start: number, end: number): boolean {
  return start < end ? h >= start && h < end : h >= start || h < end
}

/** The one sentence over the hours chart. */
export function bestSentence(platform: string, bt: BestTimes): string {
  const where = SHORTS[platform] ?? platform
  if (bt.basis !== 'yours') return `Needs 20 ${where} posts with a week of views (${bt.n} so far).`
  const w = bt.windows[0]
  if (!w) return `No time of day stands out yet for your ${where} posts.`
  return `Your ${where} posts that went up between ${hourWord(w.start)} and ${hourWord(w.end)} did better than the rest: `
    + `the middle one beat ${w.pct}% of your posts (${w.n} posts).`
}

/** What's working (§4.1, §4.6): up to three differences that held up, each with both sides' numbers and a certainty chip. */
export function WhatsWorking({ ins }: { ins: Insights | null | undefined }) {
  if (!ins) return null
  return (
    <figure className="rs-fig rs-wide" data-testid="results-whats-working">
      <figcaption><h2 className="th-help">What's working<Help label="What's working" text={WORKING_TIP} /></h2></figcaption>
      {ins.status === 'not_enough'
        ? <p className="fine" data-testid="whats-working-few">Clip Radar says what's working once {ins.min} posts picked above
            have a week of views ({ins.posts} so far). Pick a longer time or Both at the top to count more.</p>
        : ins.items.length === 0
          ? <p className="rs-lead" data-testid="whats-working-none">Nothing stands out yet. A difference shows here once it
              holds up across enough of your {ins.posts} posts.</p>
          : <ul className="rs-insights">
              {ins.items.map(it => (
                <li key={`${it.kind}:${it.key}`} data-testid="insight">
                  <span className={`rs-sure ${it.sure}`} title={SURE[it.sure][1]}>{SURE[it.sure][0]}</span>
                  <span className="tx">{it.text}</span>
                  <span className="fine">{it.detail}</span>
                </li>
              ))}
            </ul>}
      {ins.footer && ins.status === 'ok' && <p className="fine">{ins.footer}</p>}
    </figure>
  )
}

/** When your posts did best (§4.1, §8.4): per platform, the best window in a sentence and 24 bars by the hour posts
 *  went up. An hour with no posts is an empty tick, so "no posts then" never looks like "did badly then". */
export function BestTimesPanel({ times }: { times: Record<string, BestTimes> }) {
  const sites = Object.keys(times).filter(p => p in SHORTS).sort()
  if (!sites.length) return null
  const tz = Object.values(times).find(t => t.tz)?.tz
  return (
    <figure className="rs-fig rs-wide" data-testid="results-best-times">
      <figcaption>
        <h2 className="th-help">When your posts did best<Help label="When your posts did best" text={`Each bar is the middle "better than" of the posts that went up in that hour, on this PC's clock${tz ? ` (${tz})` : ''}, evened out with the hour either side. 50% is an ordinary post for you. A 3-hour stretch is named only when it held up against all the other hours, under the same rules as What's working. It says when your posts did well, not that the hour made them.`} /></h2>
      </figcaption>
      {sites.map(p => <HourChart key={p} platform={p} bt={times[p]!} label={sites.length > 1} />)}
    </figure>
  )
}

function HourChart({ platform, bt, label }: { platform: string; bt: BestTimes; label: boolean }) {
  const [table, setTable] = useState(false)
  const sentence = bestSentence(platform, bt)
  const w = bt.windows[0]
  const shown = bt.basis === 'yours'
  const id = `bt-table-${platform}`
  return (
    <div className="rs-hours-block" data-testid="best-times" data-platform={platform}>
      {label && <h3 className="rs-sub">{SHORTS[platform]}</h3>}
      <p className="rs-lead">
        {w && <span className={`rs-sure ${w.sure}`} title={SURE[w.sure][1]}>{SURE[w.sure][0]}</span>}
        {sentence}
      </p>
      {shown && <>
        <div className="rs-hours" role="img" aria-label={`${sentence} Middle post by the hour it went up: ${bt.hours.map(h => `${hourWord(h.hour)} ${h.pct == null ? 'no posts' : `${h.pct}%`}`).join(', ')}.`}>
          <i className="mid" aria-hidden="true" />
          {bt.hours.map(h => {
            const best = !!w && inWindow(h.hour, w.start, w.end)
            return (
              <span key={h.hour} className="col" aria-hidden="true"
                    title={h.pct == null ? `${hourWord(h.hour)}: no posts` : `${hourWord(h.hour)}: the middle post beat ${h.pct}% · ${h.n} ${h.n === 1 ? 'post' : 'posts'}`}>
                {h.pct == null || !h.n ? <b className="none" /> : <b className={best ? 'best' : ''} style={{ height: `${Math.max(3, h.pct)}%` }} />}
              </span>
            )
          })}
        </div>
        <div className="rs-hours-axis" aria-hidden="true">{[0, 3, 6, 9, 12, 15, 18, 21].map(h => <span key={h}>{hourWord(h)}</span>)}</div>
        <p className="fine row wrap">
          <span className="grow">The dashed line is an ordinary post (50%). {w ? 'The brightest bars are the stretch named above.' : ''}</span>
          <button className="btn sm ghost" aria-expanded={table} aria-controls={id} onClick={() => setTable(t => !t)}>{table ? 'Hide table' : 'Show as table'}</button>
        </p>
        {table && (
          <table className="table static compact" id={id} data-testid="best-times-table">
            <thead><tr><th>Went up</th><th className="r">Posts</th><th className="r">Middle post beat</th></tr></thead>
            <tbody>{bt.hours.map(h => (
              <tr key={h.hour}><td>{hourWord(h.hour)} to {hourWord(h.hour + 1)}</td><td className="r tnum">{h.n}</td>
                <td className="r tnum">{h.pct == null || !h.n ? 'no posts' : `${h.pct}%`}</td></tr>
            ))}</tbody>
          </table>
        )}
      </>}
    </div>
  )
}
