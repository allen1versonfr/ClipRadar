import { api } from '../../api/client'
import { HistoryAnalytics, type HistoryFilters, type HistorySplit } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { queryString, withFilters } from './history'
import { useLoad } from './useLoad'

export const ANALYTICS_TIP = 'Each post of these moments against your usual: better than N% means it had more views than N% of your '
  + 'earlier posts on the same account. The middle one of a group is shown, with how many posts it\'s from. A group needs 8 '
  + 'posts to be shown. "Above your usual" or "below" is said only when its middle one is 10 points or more from 50% and '
  + 'that\'s more than chance, counting every group compared at once.'

/** The analytics panel (plan §7): how the posts of History's filtered moments did, split by label, streamer, game and
 *  edit setting. Loaded when it's opened, and again when the filters change while it's open. */
export function Analytics({ filters, open }: { filters: HistoryFilters; open: boolean }) {
  const qs = queryString(filters)
  const a = useLoad(() => api(HistoryAnalytics, withFilters('/api/history/analytics', filters)), qs, open)
  if (!open) return null
  // an error stands even with an older answer to hand: that answer was for other filters
  if (a.state === 'error') return <p className="hint err-tx" role="alert" data-testid="history-analytics-error">{a.error}</p>
  if (!a.data) return <p className="hint" aria-busy="true" data-testid="history-analytics-loading">Working out how they did…</p>
  const d = a.data
  if (!d.posts) {
    return <><p className="hint" data-testid="history-analytics-none">None of these moments has a post with a number against your usual yet.</p>
      <Picks p={d.picks} /></>
  }
  return (
    <div className="hs-analytics" aria-busy={a.state === 'loading'} data-testid="history-analytics">
      <p className="hs-lead"><b className="tnum">Better than {d.median}%</b>
        <span className="t2"> is the middle of {d.posts.toLocaleString()} post{d.posts === 1 ? '' : 's'} of these moments</span></p>
      <div className="hs-splits">
        {d.splits.map(s => <Split key={s.kind} s={s} min={d.min} />)}
        {d.settings_need_streamer && <section className="hs-split" data-testid="history-settings-need">
          <h3>Edit settings</h3>
          <p className="t2">Pick one streamer to compare edit settings. A setting you use mostly for one streamer would look good or bad because of them.</p>
        </section>}
      </div>
      <Picks p={d.picks} />
    </div>
  )
}

const PICKS_TIP = 'From the clips you kept or skipped. The share you kept shows whether an update finds more of what you like, '
  + 'but different streams give different clips, so a small difference means little. Clips found before 6.14.0, and ones you '
  + 'added yourself, have no version.'

/** 6.14.0: why you skipped, and how much you kept of what each version found. */
function Picks({ p }: { p: HistoryAnalytics['picks'] }) {
  if (!p.reasons.length && !p.versions.length && !p.few.length) return null
  return (
    <div className="hs-splits" data-testid="history-picks">
      {!!p.reasons.length && <section className="hs-split">
        <h3>Why you skipped</h3>
        <table className="hs-split-t">
          <thead><tr><th>Reason</th><th className="r">Clips</th></tr></thead>
          <tbody>{p.reasons.map(r => <tr key={r.label}><td>{r.label}</td><td className="r tnum">{r.n.toLocaleString()}</td></tr>)}</tbody>
        </table>
        {p.unsaid > 0 && <p className="t2">{p.unsaid.toLocaleString()} more skipped without a reason.</p>}
      </section>}
      {(!!p.versions.length || !!p.few.length) && <section className="hs-split">
        <h3 className="th-help">Kept, by version<Help label="Kept, by version" text={PICKS_TIP} /></h3>
        {!!p.versions.length && <table className="hs-split-t">
          <thead><tr><th>Found by</th><th className="r">You kept</th><th className="r">Clips</th></tr></thead>
          <tbody>{p.versions.map(v => <tr key={v.name}><td>{v.name}</td><td className="r tnum">{v.kept}%</td><td className="r tnum">{v.decided.toLocaleString()}</td></tr>)}</tbody>
        </table>}
        {!!p.few.length && <p className="t2">Not enough picks yet (under {p.min}): {p.few.map(v => `${v.name} (${v.decided})`).join(', ')}</p>}
      </section>}
    </div>
  )
}

function Split({ s, min }: { s: HistorySplit; min: number }) {
  if (!s.groups.length && !s.few.length) return null
  return (
    <section className="hs-split" data-testid="history-split" data-kind={s.kind}>
      <h3>{s.title}</h3>
      {!!s.groups.length && <table className="hs-split-t">
        <thead><tr><th>{s.title}</th><th className="r">Middle post</th><th className="r">Posts</th></tr></thead>
        <tbody>
          {s.groups.map(g => (
            <tr key={g.name}>
              <td>{g.name}{g.differs && <span className={`hs-differs ${g.differs}`}>{g.differs === 'above' ? ' · above your usual' : ' · below your usual'}</span>}</td>
              <td className="r tnum">Better than {g.median}%</td>
              <td className="r tnum">{g.posts}</td>
            </tr>
          ))}
        </tbody>
      </table>}
      {!!s.few.length && <p className="t2" data-testid="history-few">Not enough posts yet (under {min}): {s.few.map(f => `${f.name} (${f.posts})`).join(', ')}</p>}
    </section>
  )
}

export const AnalyticsHelp = () => <Help label="How they did" text={ANALYTICS_TIP} />
