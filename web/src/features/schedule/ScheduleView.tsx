import { AnimatePresence, motion, useIsPresent } from 'motion/react'
import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { Ok, SchedBest, Schedule, type SchedPost } from '../../api/schemas'
import { BestTimesRow } from './BestTimesRow'
import { useConfirm } from '../../components/Confirm'
import { Help, Tip } from '../../components/Tip'
import { POSTED_TIP } from '../exports/AlreadyPosted'
import { useToast } from '../../components/Toasts'
import { usePoll } from '../../hooks/usePoll'
import { getPref, setPref } from '../../prefs'
import { ClipPic } from '../../components/ClipPic'
import { Seg } from '../../components/Seg'
import { MoveDialog } from './MoveDialog'
import { Week, type Slot } from './Week'
import { SrcStrip } from '../../components/SrcStrip'
import { useTimings } from '../../motion'
import { DAYS, PENDING, PLAT_NAME, PLAT_SHORT, byDay, clock, dayHeading, localOf, stateText, timeOf, whenLabel } from './schedule'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const loadSchedule = () => api(Schedule, '/api/schedule')
/** 6.12.1: Phase 6's best posting times. Once a minute is plenty: they change when a post's week of views comes in */
const loadBest = () => api(SchedBest, '/api/schedule/best_times')

/** One platform's rules in a line: "12:30 PM, 6:30 PM · every day · up to 3 a day, 2 h apart" */
export function rulesLine(r: Schedule['rules']['platforms']['tiktok'], site = 'TikTok'): string {
  if (!r.on || !r.times.length) return 'off'
  const days = r.days.length === 7 ? 'every day' : r.days.join(',') === '0,1,2,3,4' ? 'Mon to Fri'
    : r.days.join(',') === '5,6' ? 'weekends' : r.days.map(d => DAYS[d]).join(', ')
  const gap = r.gap_min % 60 === 0 && r.gap_min ? `${r.gap_min / 60} h` : `${r.gap_min} min`
  return `${r.times.map(clock).join(', ')} · ${days} · up to ${r.per_day} a day${r.gap_min ? `, ${gap} apart` : ''}${r.who === 'native' ? ` · ${site} posts them` : ''}`
}

/** Schedule (5.11.0): every scheduled post by day and time, what needs you at the top, the free posting times.
 *  docs/plans/scheduled-posting.md, section 3.1 */
export function ScheduleView({ select }: { select?: string | undefined }) {
  const poll = usePoll(loadSchedule, 3000)
  const best = usePoll(loadBest, 60_000)
  const toast = useToast()
  const confirm = useConfirm()
  const d = poll.data
  const [plat, setPlat] = useState<'' | 'tiktok' | 'shorts'>(() => getPref('schedulePlatform', ''))
  const [selId, setSelId] = useState<string | undefined>(select)
  const [moving, setMoving] = useState<SchedPost>()
  const [showPast, setShowPast] = useState(false)
  const [later, setLater] = useState(false)
  // 6.23.0: the next seven days as columns, or every post in a list
  const [view, setView] = useState<'week' | 'list'>(() => getPref('scheduleView', 'week'))
  const week = view === 'week'
  const pickView = (v: 'week' | 'list') => { setView(v); setPref('scheduleView', v) }
  useEffect(() => { if (select) setSelId(select) }, [select])
  const listRef = useRef<HTMLDivElement>(null)

  const now = d?.now ?? Date.now() / 1000
  const today = new Date(now * 1000)
  const all = (d?.posts ?? []).filter(p => !plat || p.platform === plat)
  const needs = all.filter(p => p.state === 'needs')
  const todayKey = localOf(now).slice(0, 10)
  const past = all.filter(p => p.state === 'posted' && p.local.slice(0, 10) < todayKey)
  const upcoming = all.filter(p => p.state !== 'needs' && !past.includes(p))
  const horizon = localOf(now + 7 * 86400).slice(0, 10)
  const shown = later && !week ? upcoming : upcoming.filter(p => p.local.slice(0, 10) < horizon)
  const hiddenLater = upcoming.length - shown.length
  const nextId = upcoming.find(p => PENDING.includes(p.state) && p.state !== 'posting')?.id
  const order = [...needs, ...shown, ...(showPast && !week ? past : [])]
  const sel = order.find(p => p.id === selId) ?? (week ? undefined : needs[0] ?? shown.find(p => p.id === nextId) ?? shown[0])
  // 6.43.0: the panel slides away when closed. Its column stays until it has, so it doesn't drop under the days on the way out.
  const [panelUp, setPanelUp] = useState(false)
  if (sel && !panelUp) setPanelUp(true)
  const pending = all.filter(p => PENDING.includes(p.state)).length
  const nextP = upcoming.find(p => PENDING.includes(p.state))

  // the free posting times of the next two days, shown as dashed rows where Schedule all would put clips
  const freeRows = d ? (['tiktok', 'shorts'] as const).filter(p => !plat || plat === p)
    .flatMap(p => d.free[p].filter(t => t < now + 2 * 86400).map(t => ({ platform: p, local: localOf(t), at: t }))) : []

  const weekFree: Slot[] = d && week ? (['tiktok', 'shorts'] as const).filter(p => !plat || plat === p)
    .flatMap(p => (d.free_week ?? d.free)[p].map(t => ({ platform: p, local: localOf(t) }))) : []

  const act = useCallback(async (path: string, body: object, done?: string) => {
    try {
      await api(Ok, path, body)
      if (done) toast(done)
    } catch (e) { toast(err(e), 'err') }
    await poll.refresh()
  }, [poll, toast])

  async function unschedule(p: SchedPost) {
    try {
      await api(Ok, '/api/schedule/remove', { post: p.id })
      toast(`Unscheduled ${p.title} from ${PLAT_NAME[p.platform]}.`, '', [{ label: 'Undo', fn: () => {
        void api(Ok, '/api/schedule/add', { item: p.item, where: p.platform, at: p.local, force: true, agree: true })
          .then(() => poll.refresh(), e => toast(err(e), 'err'))
      } }])
    } catch (e) { toast(err(e), 'err') }
    await poll.refresh()
  }
  /** 6.23.0: dropped on another time in the week. The rules are checked as Move does; Undo puts it back where it was */
  async function drop(p: SchedPost, local: string) {
    try {
      await api(Ok, '/api/schedule/move', { post: p.id, at: local, force: false })
      toast(`Moved to ${whenLabel(local, today)}.`, '', [{ label: 'Undo', fn: () => {
        void api(Ok, '/api/schedule/move', { post: p.id, at: p.local, force: true }).then(() => poll.refresh(), e => toast(err(e), 'err'))
      } }])
    } catch (e) { toast(`Not moved to ${whenLabel(local, today)}. ${err(e)}`, 'err', [{ label: 'Pick a time', fn: () => setMoving(p) }]) }
    await poll.refresh()
  }
  /** 5.13.0: a post handed to the platform's own schedule: forgotten here, after saying it stays there */
  async function forget(p: SchedPost) {
    const site = p.platform === 'tiktok' ? 'TikTok' : 'YouTube'
    if (!await confirm({ title: 'Forget it here?', ok: 'Forget it here', danger: true,
      body: `“${p.title}” is in ${site} Studio's schedule, so ${site} still posts it at its time unless you delete or change it there. Clip Radar stops following it.` })) return
    await act('/api/schedule/remove', { post: p.id, forget: true }, 'Forgotten here. It is still in ' + site + ' Studio.')
  }
  async function postNow(p: SchedPost) {
    if (!await confirm({ title: `Post it to ${PLAT_NAME[p.platform]} now?`, ok: 'Post now',
      body: `“${p.title}” goes straight to your ${p.platform === 'tiktok' ? 'TikTok account' : 'YouTube channel'}, ${p.platform === 'tiktok' ? 'with Post pressed' : 'Public'}.` })) return
    await act('/api/schedule/post_now', { post: p.id }, `Posting to ${PLAT_NAME[p.platform]}…`)
  }
  async function signIn(p: SchedPost) {
    // opens Clip Radar's own window on the site: Upload's window, where you signed in before
    await act('/api/schedule/sign_in', { platform: p.platform },
      `${p.platform === 'tiktok' ? 'TikTok' : 'YouTube'} is opening in Clip Radar's window. Sign in there, then press Post now or Move.`)
  }

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement).closest('input, textarea, select')) return
    const i = sel ? order.indexOf(sel) : -1
    if (e.key === 'Escape' && week && sel) { e.preventDefault(); setSelId(undefined) }
    else if (week && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {      // the day before or after with a post in it
      e.preventDefault()
      const day = sel?.local.slice(0, 10) ?? '', right = e.key === 'ArrowRight'
      const n = right ? shown.find(p => p.local.slice(0, 10) > day) : [...shown].reverse().find(p => p.local.slice(0, 10) < day)
      if (n) setSelId(n.id)
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const n = order[Math.max(0, Math.min(order.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))]
      if (n) setSelId(n.id)
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault()
      const n = e.key === 'Home' ? order[0] : order.at(-1)
      if (n) setSelId(n.id)
    } else if (sel && (e.key === 'Delete' || e.key === 'Backspace') && sel.state !== 'posted' && sel.state !== 'posting') {
      e.preventDefault(); void unschedule(sel)
    } else if (sel && e.key.toLowerCase() === 'p' && sel.state !== 'posted' && sel.state !== 'posting') {
      e.preventDefault(); void postNow(sel)
    } else if (sel && e.key.toLowerCase() === 'm' && sel.state !== 'posted' && sel.state !== 'posting') {
      e.preventDefault(); setMoving(sel)
    }
  }
  useEffect(() => { listRef.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView?.({ block: 'nearest' }) }, [sel?.id])

  const summary = !d ? '' : d.paused ? `Posting paused · ${pending} scheduled`
    : needs.length ? `${needs.length} post${needs.length === 1 ? ' needs' : 's need'} you · ${pending} scheduled`
    : pending ? `${pending} post${pending === 1 ? '' : 's'} scheduled · next: ${PLAT_NAME[nextP!.platform]} ${whenLabel(nextP!.local, today)}`
    : 'Nothing scheduled'

  const row = (p: SchedPost, inNeeds = false) => {
    const st = stateText(p, now, p.id === nextId)
    const on = p.id === sel?.id
    return (
      <div key={p.id} role="option" aria-selected={on} tabIndex={-1} data-testid="sched-row" data-id={p.id} data-state={p.state}
           className={`sched-row${on ? ' sel' : ''}${p.state === 'posted' ? ' done' : ''}`} onClick={() => setSelId(p.id)}>
        <span className="when">{inNeeds && p.local.slice(0, 10) !== todayKey ? whenLabel(p.local, today).replace(/^\w/, c => c.toUpperCase()) : timeOf(p.local)}</span>
        <span className="vt">{p.thumb && <img src={p.thumb} alt="" loading="lazy" decoding="async" />}</span>
        <div><div className="t1 ellipsis">{p.title}</div><div className="t2 ellipsis">{inNeeds ? <span className="err-tx">{p.why}</span> : p.source_title}</div>
          {!inNeeds && <SrcStrip at={p.src_at} len={p.src_len} />}</div>
        <span><span className={`plat ${p.platform}`}>{PLAT_SHORT[p.platform]}</span></span>
        {!inNeeds && (
          <span className={`sched-st ${st.tone}`} data-testid="sched-state">
            <span>{st.text}</span>
            {p.state === 'posting' && <span className="meter busy" role="progressbar" aria-label={st.small}><i /></span>}
            {st.small && <small>{st.small}</small>}
          </span>
        )}
      </div>
    )
  }

  return (
    <section className="exports schedule" aria-labelledby="sc-title" data-testid="schedule">
      <header className="view-head">
        <h1 id="sc-title">Schedule</h1>
        <span className="muted" data-testid="sched-summary">{summary}</span>
        {d && d.posts.length > 0 && (
          <label className="ex-source">Platform
            <select className="input" value={plat} data-testid="sched-platform"
                    onChange={e => { const v = e.target.value as '' | 'tiktok' | 'shorts'; setPlat(v); setPref('schedulePlatform', v) }}>
              <option value="">TikTok and Shorts ({d.posts.length})</option>
              <option value="tiktok">TikTok ({d.posts.filter(p => p.platform === 'tiktok').length})</option>
              <option value="shorts">Shorts ({d.posts.filter(p => p.platform === 'shorts').length})</option>
            </select>
          </label>
        )}
        {d && d.posts.length > 0 && <Seg label="View" value={view} onChange={v => pickView(v as 'week' | 'list')}
          options={[['week', 'Week', 'The next seven days side by side. Drag a clip to a free time to move it.'], ['list', 'List', 'Every post by day, with its state in full, the ones further ahead and the last 7 days.']]} />}
        {d && (
          <Tip text={d.paused ? 'Scheduled posts go out again at their times. Posts whose time passed while paused stay under Needs you.'
            : 'Stops every scheduled post until you resume. Posts whose time passes while paused go to Needs you, so nothing goes out late on its own.'}>
            <button className="btn ghost" aria-pressed={d.paused} data-testid="sched-pause"
                    onClick={() => void act('/api/schedule/pause', { paused: !d.paused }, d.paused ? 'Posting resumed.' : 'Posting paused.')}>
              {d.paused ? 'Resume posting' : 'Pause posting'}</button>
          </Tip>
        )}
      </header>
      {d && (
        <div className="sched-sum" data-testid="sched-rules">
          <span><b>TikTok</b> {rulesLine(d.rules.platforms.tiktok)}</span>
          <span><b>Shorts</b> {rulesLine(d.rules.platforms.shorts, 'YouTube')}</span>
          {d.rules.keep_awake && <span>PC kept awake while a post is due</span>}
          {Object.keys(d.reach).length > 0 && (
            <Tip text="The last post still to go on each platform. Clips you schedule now go after the free times before it, or after it when there are none.">
              <span tabIndex={0} data-testid="sched-reach">Scheduled up to {(['tiktok', 'shorts'] as const).filter(p => d.reach[p])
                .map(p => `${PLAT_SHORT[p]} ${whenLabel(d.reach[p]!, today)}`).join(' · ')}</span>
            </Tip>
          )}
          <a href="#settings/schedule">Change posting times</a>
        </div>
      )}
      {d && <BestTimesRow data={best.data} error={best.error} plat={plat} onRetry={() => void best.refresh()} />}
      {poll.error && <p className="banner err" role="alert">{poll.error}</p>}
      {!d && !poll.error && <p className="muted pad">Loading…</p>}
      {d && !d.available && (
        <p className="banner err" role="alert">Scheduled posting needs Microsoft Edge or Google Chrome: Clip Radar posts in a browser window of its own.</p>
      )}
      {d?.missed && d.missed.count > 0 && (
        <div className="notice missed" role="status" data-testid="sched-missed">
          <p><b>{d.missed.count} post{d.missed.count === 1 ? ' was' : 's were'} missed while Clip Radar was closed</b> ({d.missed.from.map(x => whenLabel(x, today)).join(' and ')}).
            {' '}{d.missed.count === 1 ? "It's" : "They've"} moved to {d.missed.to.map(x => whenLabel(x, today)).join(' and ')}.</p>
          <span className="row">
            <button className="btn sm" onClick={() => void act('/api/schedule/missed', { action: 'ask' })}>Leave them for me instead</button>
            <button className="ibtn" aria-label="Hide this" title="Hide this" onClick={() => void act('/api/schedule/missed', { action: 'dismiss' })}>×</button>
          </span>
        </div>
      )}
      {d && !d.posts.length && <Empty rules={d.rules} />}
      {d && d.posts.length > 0 && (
        <div className={`sched-split${week ? ' week' : ''}${sel || panelUp ? ' open' : ''}`}>
          <div className="sched-body" role="group" aria-label="Scheduled posts: arrow keys move, P posts now, M moves, Delete unschedules" tabIndex={0} ref={listRef} onKeyDown={onKey} data-testid="sched-list">
            {week && <>
              {needs.length > 0 && (
                <section className="needs line" aria-labelledby="needs-h" data-testid="sched-needs">
                  <h2 id="needs-h">Needs you</h2>
                  <ul>{needs.map(p => {
                    const out = /signed out/i.test(p.why ?? '')
                    return <li key={p.id}>
                      <button className="link" onClick={() => setSelId(p.id)}>{p.title}</button>
                      <span>{PLAT_SHORT[p.platform]}, due {whenLabel(p.local, today)}. {p.why}</span>
                      <button className="btn sm" onClick={() => out ? void signIn(p) : setMoving(p)}>{out ? `Sign in to ${p.platform === 'tiktok' ? 'TikTok' : 'YouTube'}` : 'Move…'}</button></li>
                  })}</ul>
                </section>
              )}
              <Week now={now} posts={shown} free={weekFree} sel={sel?.id} nextId={nextId} onSelect={setSelId} onDrop={(p, local) => void drop(p, local)} />
              {(hiddenLater > 0 || past.length > 0) && (
                <p className="row wrap muted small">
                  {hiddenLater > 0 && <button className="link" onClick={() => { pickView('list'); setLater(true) }}>{hiddenLater} more after this week</button>}
                  {past.length > 0 && <button className="link" onClick={() => { pickView('list'); setShowPast(true) }}>{past.length} posted in the last 7 days</button>}
                </p>)}
            </>}
            {!week && needs.length > 0 && (
              <section className="needs" aria-labelledby="needs-h" data-testid="sched-needs">
                <h2 id="needs-h">Needs you</h2>
                <div role="listbox" aria-labelledby="needs-h">{needs.map(p => row(p, true))}</div>
              </section>
            )}
            {!week && byDay([...shown, ...freeRows.map(f => ({ ...f, free: true }) as unknown as SchedPost)].sort((a, b) => a.local.localeCompare(b.local)))
              .map(g => {
                const [h, sub] = dayHeading(g.posts[0]!.local, today)
                return (
                  <div key={g.day}>
                    <h2 className="sched-day" id={`day-${g.day}`}>{h} <span>{sub}</span></h2>
                    <div role="listbox" aria-labelledby={`day-${g.day}`}>{g.posts.map(p => (p as unknown as { free?: boolean }).free
                      ? <div key={`free-${p.platform}-${p.local}`} className="sched-row free" aria-hidden="true">
                          <span className="when">{timeOf(p.local)}</span><span className="vt" />
                          <div className="t2">Free. Schedule all fills it with the next clip.</div>
                          <span><span className={`plat ${p.platform}`}>{PLAT_SHORT[p.platform]}</span></span><span />
                        </div>
                      : row(p))}</div>
                  </div>
                )
              })}
            {!week && hiddenLater > 0 && <button className="btn ghost sm" onClick={() => setLater(true)}>Show later posts ({hiddenLater})</button>}
            {!week && past.length > 0 && (
              <details className="adv" open={showPast} onToggle={e => setShowPast(e.currentTarget.open)}>
                <summary>Posted in the last 7 days ({past.length})</summary>
                {showPast && byDay(past).map(g => {
                  const [h, sub] = dayHeading(g.day + 'T12:00', today)
                  return <div key={g.day}><h2 className="sched-day" id={`past-${g.day}`}>{h} <span>{sub}</span></h2><div role="listbox" aria-labelledby={`past-${g.day}`}>{g.posts.map(p => row(p))}</div></div>
                })}
              </details>
            )}
          </div>
          <AnimatePresence initial={false} onExitComplete={() => setPanelUp(false)}>
          {sel && <Detail key="detail" p={sel} {...(week ? { onClose: () => setSelId(undefined) } : {})} now={now} today={today} sibling={all.find(x => x.item === sel.item && x.id !== sel.id)}
                          onSelect={setSelId} onPostNow={() => void postNow(sel)} onMove={() => setMoving(sel)}
                          onRemove={() => void unschedule(sel)} onSignIn={() => void signIn(sel)} onForget={() => void forget(sel)}
                          nativeOn={d.rules.platforms[sel.platform].who === 'native'} />}
          </AnimatePresence>
        </div>
      )}
      {moving && d && (
        <MoveDialog title={moving.title} platform={moving.platform} current={moving.local} free={d.free[moving.platform]}
                    best={best.data ? best.data[moving.platform] ?? null : undefined} now={now}
                    onClose={() => setMoving(undefined)}
                    onPick={async (local, force) => {
                      await api(Ok, '/api/schedule/move', { post: moving.id, at: local, force })
                      toast(`Moved to ${whenLabel(local, today)}.`)
                      await poll.refresh()
                    }} />
      )}
    </section>
  )
}

function Empty({ rules }: { rules: Schedule['rules'] }) {
  const none = !rules.platforms.tiktok.times.length && !rules.platforms.shorts.times.length
  return (
    <div className="sched-empty" data-testid="sched-empty">
      <h2>Nothing scheduled yet</h2>
      <p>Clip Radar can post your clips to TikTok and YouTube Shorts at set times, so you don't have to be there when they go out.</p>
      <ol className="sched-steps">
        <li className={none ? 'cur' : ''}>Pick your posting times in <a href="#settings/schedule">Settings › Posting schedule</a>. TikTok and Shorts have their own.</li>
        <li>In <a href="#exports">Exports</a>, press <b>Schedule</b> on a clip, or <b>Schedule all</b>. Each one takes the next free time.</li>
        <li>Leave Clip Radar open. Closing its window hides it in the notification area while posts are scheduled. It checks you're signed in 10 minutes before each post, then posts it.</li>
      </ol>
      <div className="row"><a className="btn primary" href="#exports">Go to Exports</a><a className="btn" href="#settings/schedule">Posting times</a></div>
    </div>
  )
}

function Detail({ p, onClose, now, today, sibling, onSelect, onPostNow, onMove, onRemove, onSignIn, onForget, nativeOn }: {
  p: SchedPost; now: number; today: Date
  /** the week shows this panel only while a post is picked */
  onClose?: () => void; sibling: SchedPost | undefined; onSelect: (id: string) => void
  onPostNow: () => void; onMove: () => void; onRemove: () => void; onSignIn: () => void; onForget: () => void
  /** 5.13.0: Who posts it is the platform, for this post's platform */
  nativeOn: boolean
}) {
  const live = p.state === 'posting' || p.state === 'checking' || p.state === 'handing'
  const done = p.state === 'posted'
  const handed = p.state === 'handed'
  const site = p.platform === 'tiktok' ? 'TikTok' : 'YouTube'
  const toPlatform = nativeOn && !p.native_why && p.state === 'scheduled'
  const tm = useTimings()
  const present = useIsPresent()
  return (
    <motion.aside className="ex-detail sched-detail" aria-label="Selected post" data-testid="sched-detail"
                  initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0, transition: tm.enter }} exit={{ opacity: 0, x: 12, transition: tm.leave }}
                  inert={!present} {...(present ? {} : { 'aria-hidden': true })} style={{ pointerEvents: present ? 'auto' : 'none' }}>
      {onClose && <button className="ibtn sched-close" aria-label="Close" title="Close (Esc)" onClick={onClose}>×</button>}
      <div className="phone">{p.thumb || p.item_status === 'done' ? <ClipPic key={p.item} item={p.item} rendered={p.item_status === 'done'} thumb={p.thumb} /> : <span className="phone-empty">No preview</span>}</div>
      <h2>{p.title}</h2>
      <dl className="sched-facts">
        <dt>Where</dt><dd>{PLAT_NAME[p.platform]}</dd>
        <dt>{p.state === 'needs' ? 'Was due' : done ? 'Was due' : 'When'}</dt>
        <dd>{whenLabel(p.local, today).replace(/^\w/, c => c.toUpperCase())}{PENDING.includes(p.state) && p.at > now && <span className="muted"> (in {Math.round((p.at - now) / 60) < 90 ? `${Math.max(1, Math.round((p.at - now) / 60))} min` : `${Math.round((p.at - now) / 3600)} h`})</span>}</dd>
        {PENDING.includes(p.state) && !live && !toPlatform && <><dt>Sign-in check</dt><dd>{timeOf(localOf(p.at - 600))}</dd></>}
        {p.moved_from && <><dt>Moved from</dt><dd>{whenLabel(p.moved_from, today)}</dd></>}
        {sibling && <><dt>Also</dt><dd><button className="link" onClick={() => onSelect(sibling.id)}>{PLAT_NAME[sibling.platform]}, {whenLabel(sibling.local, today)}</button></dd></>}
      </dl>
      {toPlatform && (
        <p className="hint" data-testid="sched-native-hint">Clip Radar uploads it ahead and hands it to {site}'s own schedule{p.platform === 'tiktok' ? ' once it\u2019s within 10 days' : ''},
          so {site} posts it at {timeOf(p.local)} and your PC can be off then. If {site}'s page doesn't take the time, Clip Radar posts it itself instead.</p>
      )}
      {p.native_why && PENDING.includes(p.state) && (
        <p className="hint warn-tx" data-testid="sched-fallback">{site}'s own schedule didn't take it ({p.native_why}), so Clip Radar posts it itself at the time.</p>
      )}
      {p.already?.warn && PENDING.includes(p.state) && (
        <p className="hint warn-tx" data-testid="sched-posted">{p.already.warn}<Help label="Already posted" text={POSTED_TIP} /></p>)}
      {p.already?.note && PENDING.includes(p.state) && <p className="hint" data-testid="sched-posted-note">{p.already.note}</p>}
      {handed && (
        <div className={p.unsure ? 'err-box' : 'post-status'} data-testid="sched-handed">
          <p>{p.unsure ? `Clip Radar closed (or lost its window) after pressing Schedule, so ${site} may have it.`
            : `In ${site} Studio's schedule for ${whenLabel(p.local, today)}. ${site} posts it then, so your PC can be off.`}</p>
          <p className="muted">Clip Radar won't post it itself. It looks for it on your profile after its time, for Results. To change or
            cancel it, do it in {site} Studio, then forget it here.</p>
          <div className="row"><Tip text={`Takes it off Clip Radar's schedule. It stays in ${site} Studio's schedule, so ${site} still posts it unless you delete it there.`}>
            <button className="btn ghost" onClick={onForget} data-testid="sched-forget">Forget it here</button></Tip></div>
        </div>
      )}
      {PENDING.includes(p.state) && !live && !toPlatform && (
        <p className="hint">At {timeOf(localOf(p.at - 600))} Clip Radar checks you're still signed in to {site}. At about {timeOf(p.local)} (give or take a few minutes) it
          uploads the clip in its own {site} window and presses {p.platform === 'tiktok' ? 'Post' : 'Publish'}.</p>
      )}
      {live && <p className="post-status" aria-live="polite"><span className="row"><span className="meter busy" role="progressbar" aria-label={p.step || 'Posting'}><i /></span>{p.step || 'Posting'}</span></p>}
      {done && <p className="post-status"><span>{stateText(p, now, false).text}. {site} confirmed it.</span><a href={`#results`}>See it in Results</a></p>}
      {p.state === 'needs' && (
        <div className="err-box" role="alert" data-testid="sched-why">
          <p><b>{p.why}</b></p>
          {p.tries.length > 0 && (
            <ol className="sched-steps">{p.tries.map((t, i) => <li key={i}>{timeOf(localOf(t.t))} {t.what === 'check' ? 'sign-in check' : 'upload'}: {t.ok ? 'ok' : (t.why || 'failed')}</li>)}</ol>
          )}
          {/signed out/i.test(p.why ?? '') && <div className="row"><button className="btn primary" onClick={onSignIn}>Sign in to {site}</button></div>}
        </div>
      )}
      {!done && !live && !handed && (
        <div className="row wrap">
          <Tip text={`Uploads it to ${site} straight away and presses ${p.platform === 'tiktok' ? 'Post' : 'Publish'}. The gap between posts isn't checked.`}>
            <button className="btn" onClick={onPostNow} data-testid="sched-post-now">Post now</button>
          </Tip>
          <button className="btn" onClick={onMove} data-testid="sched-move">Move…</button>
          <button className="btn ghost" onClick={onRemove} data-testid="sched-remove">Unschedule</button>
        </div>
      )}
      {!done && !handed && <p className="fine">It posts with the clip's {p.platform === 'shorts' ? 'YouTube title and description' : 'caption'} as they are in Exports. Change {p.platform === 'shorts' ? 'them' : 'it'} there before it posts.</p>}
    </motion.aside>
  )
}

