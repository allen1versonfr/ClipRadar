import { useState } from 'react'
import { api } from '../../api/client'
import { PerfChecked, Performance } from '../../api/schemas'
import { useConfirm } from '../../components/Confirm'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { plural } from '../../format'
import { usePoll } from '../../hooks/usePoll'

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e))
const SITE: Record<string, string> = { tiktok: 'TikTok', youtube: 'YouTube' }
const day = (t: number | null | undefined) => (t ? new Date(t * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' }) : '')
/** 6.12.0: Use views when ranking clips (learning-from-views.md §4.5); each option's hint is what it does */
export const USES: Array<[string, string, string]> = [
  ['off', 'Off', 'Views are still collected and shown in Results, but clip ranking ignores them.'],
  ['little', 'A little', 'Moments like your best-performing posts move up the list, by at most 1.5 points (strong moments score 3 to 8). It only starts once 20 posts have a week of views, and only while it passes a check on your own posts.'],
  ['more', 'More', 'Moves moments by up to 2.5 points, as much as your keeps and skips can. Worth it once you have 100 or more posts and Results says Ranking uses views is past Not yet and Paused.'],
]

/** One line under the setting: what ranking does with views right now. */
export function useLine(P: Performance): string {
  const r = P.ranking
  if (!r || r.status === 'off') return 'Ranking ignores views.'
  if (r.status === 'not_enough') return `Not used yet: ${r.posts} of ${r.min} posts have a week of views and the moment's signals.`
  if (r.status === 'failed_check') {
    const c = r.check?.concordance
    return `Paused: views didn't help predict which of your newest posts did better${c == null ? '' : ` (${Math.round(c * 100)}% of pairs, a coin toss is 50%)`}. It checks again as more posts reach a week.`
  }
  return `In use at ${Math.round(r.trust * 100)}% of its full effect (full at ${r.full} posts).`
}

const clock = (t: number) => new Date(t * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' })

/** Settings › Posting › Views (5.9.0, docs/plans/learning-from-views.md): reading how posted clips do, the accounts
 *  their posts are on, and forgetting them. */
export function ViewsPanel() {
  const toast = useToast()
  const confirm = useConfirm()
  const poll = usePoll(() => api(Performance, '/api/performance'), 60_000)
  const [onNow, setOnNow] = useState<boolean>()
  const [useNow, setUseNow] = useState<string>()
  const P = poll.data
  const on = onNow ?? P?.enabled ?? true

  async function post(path: string, body: unknown, done?: () => void) {
    try {
      await api(path === '/api/performance/check' ? PerfChecked : Performance, path, body)
      done?.()
    } catch (e) {
      toast(errText(e), 'err')
    }
    await poll.refresh()
  }
  async function forget(key: string, name: string, platform: string, n: number) {
    const all = !key
    if (!await confirm({
      title: all ? 'Forget every post’s numbers?' : `Forget ${name}?`,
      body: all ? 'Every post’s numbers are deleted from this PC. Your posts on TikTok and YouTube aren’t touched.'
        : `The numbers of its ${plural(n, 'post')} are deleted from this PC. Your posts on ${SITE[platform] ?? platform} aren’t touched.`,
      ok: 'Forget', danger: true,
    })) return
    await post('/api/performance/forget', { account: key }, () => toast(all ? 'Forgot every post’s numbers.' : `Forgot ${name}.`))
  }

  const paused = Object.entries(P?.paused ?? {})
  return (
    <section className="panel set" aria-labelledby="set-views" data-testid="set-views">
      <header className="row">
        <h2 id="set-views" className="grow">Views</h2>
        <label className="chk"><input type="checkbox" checked={on} disabled={!P} data-testid="views-on" onChange={e => {
          const enabled = e.target.checked
          setOnNow(enabled)
          void post('/api/performance/settings', { enabled }).finally(() => setOnNow(undefined))
        }} /><span>Check how my posts do</span></label>
        <Help label="Check how my posts do" text="It reads them from TikTok and YouTube about 1 hour, 1 day, 3 days and 7 days after a post: a few requests a day, one at a time and spaced out, only while Clip Radar is open. Public pages only: it never signs in, and nothing about you is sent anywhere. Use views when ranking clips, below, decides whether clip ranking learns from them. Off: nothing is read, and the numbers already read are kept." />
      </header>
      {/* 5.42.0: the rest of this note joined the "?" beside the switch, rather than a second "?" */}
      <p className="muted">After you post a clip, Clip Radar reads its public view, like and comment counts. You see them in Results and Exports.</p>
      {P && (
        <div className="fld" data-testid="views-use">
          <span className="lbl th-help">Use views when ranking clips<Help label="Use views when ranking clips" text="How much what did well on TikTok and YouTube moves similar moments up Clip Radar's list. It never adds or removes moments, and it stays off until there are enough posts to be useful." /></span>
          <Seg label="Use views when ranking clips" value={useNow ?? P.use} options={USES} onChange={use => {
            setUseNow(use)
            void post('/api/performance/settings', { use }).finally(() => setUseNow(undefined))
          }} />
          <span className="hint" data-testid="views-use-line">{useLine(P)}</span>
        </div>
      )}
      {paused.length > 0 && (
        <p className="warn-tx small" role="status" data-testid="views-paused">{paused.map(([s, t]) => `${SITE[s] ?? s} is limiting checks; trying again ${clock(t)}.`).join(' ')}</p>
      )}
      {P && (P.accounts.length ? (
        <table className="table static compact" data-testid="views-accounts">
          <thead><tr><th>Account</th><th>Posts</th><th aria-label="Forget" /></tr></thead>
          <tbody>
            {P.accounts.map(a => (
              <tr key={a.key}>
                <td><b>{a.name}</b><span className={`plat ${a.platform}`}>{SITE[a.platform] ?? a.platform}</span></td>
                <td className="muted">{plural(a.posts, 'post')} tracked{a.first ? ` · first ${day(a.first)}` : ''}</td>
                <td className="r"><button className="btn sm" aria-label={`Forget ${a.name}`}
                                          onClick={() => void forget(a.key, a.name, a.platform, a.posts)}>Forget</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <p className="muted small">{P.posts ? `${plural(P.posts, 'post')} waiting for a first reading.`
        : 'No posts yet. When you post a clip from Exports, it shows up here.'}</p>)}
      {P && P.posts > 0 && (
        <div className="row wrap">
          <Tip text="Reads the posts that are due a check now, instead of waiting for their time. Posts read in the last 15 minutes are skipped, so it can't flood TikTok or YouTube with requests.">
            <button className="btn sm" onClick={() => void post('/api/performance/check', {}, () => toast('Checking now.'))}>Check now</button>
          </Tip>
          <button className="btn sm danger" onClick={() => void forget('', '', '', P.posts)}>Forget everything</button>
          <span className="muted small">Forget deletes the numbers from this PC. Your posts aren't touched.</span>
        </div>
      )}
    </section>
  )
}
