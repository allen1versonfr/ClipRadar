import { useRef, useState } from 'react'
import { api, ApiError } from '../../api/client'
import { Ok, type QueueItem, SchedAdded, SchedBest, type Schedule } from '../../api/schemas'
import type { Ask } from '../../components/Confirm'
import { useConfirm } from '../../components/Confirm'
import { Seg } from '../../components/Seg'
import { useToast } from '../../components/Toasts'
import { getPref, setPref } from '../../prefs'
import { MoveDialog } from './MoveDialog'
import type { PostedState } from '../exports/AlreadyPosted'
import { keepTyped } from '../exports/Posting'
import { PENDING, PLAT_NAME, PLAT_SHORT, localOf, timeOf, whenLabel } from './schedule'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
export type Where = 'tiktok' | 'shorts' | 'both'

/** The one-time agreement (scheduled posts press Post even with Press Post for me off), asked the first time. */
export const AGREE: Ask = {
  title: 'Clip Radar will post for you', ok: 'Schedule',
  body: "At each time, Clip Radar uploads the clip and presses Post (or Publish on YouTube, as Public), even though Press Post for me is off for your own uploads. TikTok's terms don't allow automated posting, so heavy use could get an account flagged. Check captions before you schedule.",
}

/** Asked straight after, the first time: posts can't go out after a restart unless Clip Radar opens again by itself. */
export const AUTOSTART: Ask = {
  title: 'Open Clip Radar when Windows starts?', ok: 'Open it when Windows starts', cancel: 'Not now',
  body: "Clip Radar has to be running to post. With this on, it opens by itself in the notification area (no window) when your PC starts, so posts after a restart or a power cut still go out. You can change it in Settings › Posting schedule.",
}

/** POST /api/schedule/add, asking the one-time questions first when the server says they haven't been answered. */
export async function addPosts(body: Record<string, unknown>, confirm: (a: Ask) => Promise<boolean>, canAutostart = false): Promise<SchedAdded | null> {
  await keepTyped()                 // the caption as it's typed now
  try {
    return await api(SchedAdded, '/api/schedule/add', body)
  } catch (e) {
    if (e instanceof ApiError && e.status === 409 && e.message === 'agree_first') {
      if (!await confirm(AGREE)) return null
      const autostart = canAutostart && await confirm(AUTOSTART)
      return api(SchedAdded, '/api/schedule/add', { ...body, agree: true, ...(autostart ? { autostart: true } : {}) })
    }
    throw e
  }
}

/** Exports › a clip's panel › Schedule (5.11.0): TikTok, Shorts or Both, at the next free time or one you pick.
 *  docs/plans/scheduled-posting.md, section 3.3 */
export function SchedBox({ q, sched, onChanged, posted }: {
  q: QueueItem; sched: Schedule | undefined; onChanged: () => Promise<void>
  /** 6.7.2: this clip's moment already posted (Exports asks once for the whole panel) */
  posted?: PostedState | undefined
}) {
  const toast = useToast()
  const confirm = useConfirm()
  const [where, setWhere] = useState<Where>(() => getPref<Where>('scheduleWhere', 'tiktok'))
  const [picking, setPicking] = useState(false)
  // 6.12.2: the best posting times for Pick a time…, asked when the button is pointed at, focused or pressed (not with
  // the panel: most panels never open the picker), once a minute at most. The route only looks up a kept answer
  // while clipping or rendering. Unanswered or failed: the picker leaves them out, as Schedule's does.
  const [best, setBest] = useState<SchedBest | undefined>(undefined)
  const asked = useRef(0)
  function askBest() {
    if (Date.now() - asked.current < 60_000) return
    asked.current = Date.now()
    api(SchedBest, '/api/schedule/best_times').then(setBest, () => { asked.current = 0 })
  }
  if (q.status !== 'done' || q.platform !== 'tiktok' || !sched) return null
  const today = new Date((sched.now || Date.now() / 1000) * 1000)
  const rules = sched.rules.platforms
  const mine = sched.posts.filter(p => p.item === q.id)
  const has = (pl: 'tiktok' | 'shorts') => mine.find(p => p.platform === pl)
  const postedTT = q.handoff?.auto === 'posted', postedYT = q.yt?.auto === 'published'
  const open = (['tiktok', 'shorts'] as const).filter(pl => !has(pl) && !(pl === 'tiktok' ? postedTT : postedYT))
  const plats = (where === 'both' ? ['tiktok', 'shorts'] as const : [where] as const).filter(pl => open.includes(pl))
  const offFor = plats.filter(pl => !rules[pl].on || !rules[pl].times.length)
  const freeFor = (pl: 'tiktok' | 'shorts') => sched.free[pl][0]
  const warn = q.warning && /allows|lasts|must/i.test(q.warning) ? q.warning : ''
  // 6.7.2: the moment is on the account a chosen platform would post to: said, and the button says so (never blocked)
  const again = posted?.state === 'done' ? plats.map(pl => posted.data[pl]?.text && !posted.data[pl]!.this_clip ? `${PLAT_SHORT[pl]}: ${posted.data[pl]!.text}` : '').filter(Boolean) : []

  // 6.23.0: the button says what it will do: "Schedule for 6:40 PM", "Schedule for tomorrow 6:40 PM"
  const at0 = plats.length === 1 && !offFor.length ? freeFor(plats[0]!) : undefined
  const sayWhen = plats.length === 2 ? 'Schedule both' : at0 ? `Schedule for ${whenLabel(localOf(at0), today).replace(/^today /, '')}` : 'Schedule'

  async function add(at?: string, force = false) {
    const r = await addPosts({ item: q.id, where: plats.length === 2 ? 'both' : plats[0], ...(at ? { at, force } : {}) }, confirm,
      sched!.autostart.can && !sched!.autostart.on)
    if (!r) return
    if (r.scheduled.length) toast(`Scheduled: ${r.scheduled.map(s => `${PLAT_NAME[s.platform]} ${whenLabel(s.local, today)}`).join(', ')}.`)
    for (const s of r.skipped) toast(`${PLAT_NAME[s.platform]}: ${s.why}`, 'err')
    await onChanged()
  }
  async function unschedule(id: string) {
    try { await api(Ok, '/api/schedule/remove', { post: id }); toast('Unscheduled.') } catch (e) { toast(err(e), 'err') }
    await onChanged()
  }

  const opts: Array<[string, string, string]> = [
    ['tiktok', 'TikTok', 'Posts the clip on TikTok at the next free TikTok time.'],
    ['shorts', 'Shorts', 'Uploads it to YouTube as a Short at the next free Shorts time, with its YouTube title and description.'],
    ['both', 'Both', 'Each platform at its own next free time.'],
  ]
  return (
    <section className="sched-box" aria-labelledby={`sb-${q.id}`} data-testid="sched-box">
      <h3 id={`sb-${q.id}`}>Schedule</h3>
      {mine.length > 0 && (
        <ul className="sched-mine">
          {mine.map(p => (
            <li key={p.id} data-testid="sched-mine">
              <span className={p.state === 'needs' ? 'err-tx' : ''}>{PLAT_SHORT[p.platform]} {p.state === 'posted' ? `posted ${p.posted_at ? timeOf(localOf(p.posted_at)) : ''}`
                : p.state === 'needs' ? 'needs you' : whenLabel(p.local, today)}</span>
              {PENDING.includes(p.state) && p.state !== 'posting' && p.state !== 'checking' && (
                <button className="link" onClick={() => void unschedule(p.id)}>Unschedule</button>)}
              <a href={`#schedule/${p.id}`}>See in Schedule</a>
            </li>
          ))}
        </ul>
      )}
      {open.length > 0 && <>
        <Seg label="Where" value={where} options={opts}
             onChange={v => { setWhere(v as Where); setPref('scheduleWhere', v) }} />
        {offFor.length > 0
          ? <p className="hint">Turn on Post on a schedule for {offFor.map(pl => PLAT_NAME[pl]).join(' and ')} in <a href="#settings/schedule">Settings › Posting schedule</a>, and add posting times.</p>
          : plats.length > 0 && <p className="when-line" data-testid="sched-next">{plats.map((pl, i) => (
              <span key={pl}>{i > 0 && ' · '}{PLAT_SHORT[pl]} {freeFor(pl) ? <b>{whenLabel(localOf(freeFor(pl)!), today)}</b> : 'no free time'}</span>))}</p>}
        {warn && <p className="hint warn-tx">{warn}</p>}
        {again.map(t => <p key={t} className="hint warn-tx" data-testid="sched-posted">{t}</p>)}
        <div className="row wrap">
          <button className="btn primary" disabled={!plats.length || offFor.length > 0} onClick={() => void add().catch(e => toast(err(e), 'err'))} data-testid="sched-add">
            {warn || again.length ? 'Schedule anyway' : sayWhen}</button>
          <button className="btn ghost" disabled={plats.length !== 1} title={plats.length !== 1 ? 'Pick TikTok or Shorts to choose a time' : undefined}
                  onPointerEnter={askBest} onFocus={askBest}
                  onClick={() => { askBest(); setPicking(true) }} data-testid="sched-pick">Pick a time…</button>
        </div>
        <span className="hint">Clip Radar presses {plats.includes('shorts') && !plats.includes('tiktok') ? 'Publish' : 'Post'} for these, even with Press Post for me off. It posts while Clip Radar is open.</span>
      </>}
      {picking && plats.length === 1 && (
        <MoveDialog heading="Pick a time" title={q.title} platform={plats[0]!} free={sched.free[plats[0]!]} onClose={() => setPicking(false)}
                    onPick={(local, force) => add(local, force)} best={best ? best[plats[0]!] ?? null : undefined} now={sched.now || undefined} />
      )}
    </section>
  )
}
