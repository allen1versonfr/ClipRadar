import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { Ok, type PlatRules, Schedule, SchedRules } from '../../api/schemas'
import { Help, Tip } from '../../components/Tip'
import { Seg } from '../../components/Seg'
import { useToast } from '../../components/Toasts'
import { DAY_NAMES, DAYS, clock, localOf, whenLabel } from '../schedule/schedule'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const GAPS: Array<[number, string]> = [[30, '30 min'], [60, '1 hour'], [120, '2 hours'], [180, '3 hours'], [240, '4 hours']]

/** Settings › Posting › Posting schedule (5.11.0): when Clip Radar may post the clips you schedule, per platform, and
 *  what it does when it can't. docs/plans/scheduled-posting.md, section 3.2 */
export function SchedulePanel() {
  const toast = useToast()
  const [d, setD] = useState<Schedule>()
  const [hook, setHook] = useState('')
  const [hookErr, setHookErr] = useState('')
  const seq = useRef(0)              // a change made after a read started wins over what that read brings back
  const [lost, setLost] = useState('')
  const load = () => {
    const mine = seq.current
    return api(Schedule, '/api/schedule').then(x => { if (mine === seq.current) { setD(x); setHook(x.rules.discord); setLost('') } })
      .catch(e => { setLost(err(e)); toast(err(e), 'err') })
  }
  useEffect(() => { void load() }, [])         // eslint-disable-line react-hooks/exhaustive-deps
  // 6.23.0: until there's an answer it asks again; one lost answer used to leave "Loading…" up for good
  useEffect(() => {
    if (d || !lost) return
    const t = setInterval(() => { void api(Schedule, '/api/schedule').then(x => { setD(x); setHook(x.rules.discord); setLost('') }, e => setLost(err(e))) }, 2000)
    return () => clearInterval(t)
  }, [d, lost])

  async function save(patch: object) {
    const mine = ++seq.current
    setD(x => (x ? { ...x, rules: { ...x.rules, ...(patch as Partial<Schedule['rules']>), platforms: x.rules.platforms } } : x))
    try {
      const r = await api(SchedRules, '/api/schedule/rules', patch)
      if ('autostart' in patch || 'agree' in patch) { void load(); return true }
      if (mine === seq.current) {
        setD(x => (x ? { ...x, rules: r } : x))
        void load()                             // the next free times follow the new rules
      }
      return true
    } catch (e) { toast(err(e), 'err'); return false }
  }
  const plat = (p: 'tiktok' | 'shorts', patch: Partial<PlatRules>) => {
    // shown at once; the server's answer follows
    setD(x => (x ? { ...x, rules: { ...x.rules, platforms: { ...x.rules.platforms, [p]: { ...x.rules.platforms[p], ...patch } } } } : x))
    return save({ platforms: { [p]: patch } })
  }

  if (!d) return <section className="panel set" aria-labelledby="set-schedule"><header><h2 id="set-schedule">Posting schedule</h2></header>{lost ? <p className="err-tx" role="alert">{lost} Trying again…</p> : <p className="muted">Loading…</p>}</section>
  const r = d.rules
  return (
    <section className="panel set" aria-labelledby="set-schedule" data-testid="set-schedule">
      <header>
        <h2 id="set-schedule">Posting schedule</h2>
        <p className="muted">When Clip Radar posts the clips you schedule. It posts them itself while it's open, in the same window as Upload
          to TikTok and Upload to YouTube; with posts scheduled, closing its window hides it in the notification area instead of quitting.
          Your scheduled posts are on the <a href="#schedule">Schedule</a> screen.</p>
      </header>
      <div className="tag-cols">
        <PlatCard name="TikTok" id="tiktok" r={r.platforms.tiktok} free={d.free.tiktok} now={d.now} onChange={patch => plat('tiktok', patch)} />
        <PlatCard name="YouTube Shorts" id="shorts" r={r.platforms.shorts} free={d.free.shorts} now={d.now} onChange={patch => plat('shorts', patch)} />
      </div>

      <h3 className="sub">When a post is due</h3>
      <label className="chk">
        <input type="checkbox" checked={r.keep_awake} onChange={e => void save({ keep_awake: e.target.checked })} data-testid="sched-awake" />
        <span><b>Keep the PC awake while a post is due</b>
          <small>From 15 minutes before a post until it's done. The screen can still turn off. Clip Radar doesn't wake a PC that's asleep.</small></span>
      </label>
      {d.autostart.can && (
        <label className="chk">
          <Tip text="Adds Clip Radar to the programs Windows opens when you sign in, started in the notification area. Off by default. It doesn't wake the PC or sign you in: the PC has to be on and signed in for posts to go out.">
            <input type="checkbox" checked={d.autostart.on} data-testid="sched-autostart"
                   onChange={e => { const on = e.target.checked; setD(x => (x ? { ...x, autostart: { ...x.autostart, on } } : x)); void save({ autostart: on }) }} />
          </Tip>
          <span><b>Open Clip Radar when Windows starts</b>
            <small>It opens by itself in the notification area (no window) when your PC starts, so posts after a restart or a power cut
              still go out. Off: after a restart, posts wait until you open Clip Radar, then missed ones move to the next free times.</small></span>
        </label>
      )}
      <label className="fld" style={{ maxWidth: 420 }}>
        <span className="lbl">Posts missed while Clip Radar was closed
          <Help label="Posts missed while Clip Radar was closed" text="If Clip Radar was closed (or the PC asleep) when a post was due. Moving spreads them over your next free times, one per time, never all at once. A post missed by more than a day always waits for you under Needs you." /></span>
        <select className="input" value={r.missed} onChange={e => void save({ missed: e.target.value })} data-testid="sched-missed-rule">
          <option value="respread">Move them to the next free times</option>
          <option value="ask">Leave them for me to decide</option>
        </select>
      </label>

      <h3 className="sub">If it can't post</h3>
      <p className="fine">A failed post is tried once more, then put under Needs you. Once Post has been pressed it never tries again on its
        own: the clip may have gone out.{' '}
        <Help label="If it can't post" text="Clip Radar checks you're signed in 10 minutes before each post, and once more 5 minutes later if you weren't. A post that fails is tried again 15 minutes later." /></p>
      <label className="fld">
        <span className="lbl">Also tell me on Discord
          <Help label="Also tell me on Discord" text="A Discord webhook for your own channel or DMs. Clip Radar sends a message there when a post needs you, so you hear about it away from the PC." /></span>
        <span className="row">
          <input className="input grow" placeholder="https://discord.com/api/webhooks/…" spellCheck={false} value={hook} data-testid="sched-discord"
                 onChange={e => { setHook(e.target.value); setHookErr('') }}
                 onBlur={() => { if (hook.trim() !== r.discord) void save({ discord: hook.trim() }).then(ok => { if (!ok) setHookErr("That isn't a Discord webhook link.") }) }} />
          <button className="btn" disabled={!hook.trim()} onClick={() => void api(Ok, '/api/schedule/discord_test', { webhook: hook.trim() })
            .then(() => toast('Sent a test message to Discord.'), e => setHookErr(err(e)))}>Send a test</button>
        </span>
        {hookErr && <span className="err-tx" role="alert">{hookErr}</span>}
      </label>

      <p className="fine">Press Post for me is used for every scheduled post, even when it's off for uploads you start yourself, and scheduled
        Shorts go out Public. TikTok's terms don't allow automated posting, so heavy use could get an account flagged. Each post goes out
        within 4 minutes either side of its time, so posts don't land on the same minute every day.</p>
    </section>
  )
}

function PlatCard({ name, id, r, free, now, onChange }: {
  name: string; id: string; r: PlatRules; free: number[]; now: number; onChange: (p: Partial<PlatRules>) => Promise<boolean>
}) {
  const [adding, setAdding] = useState(false)
  const [t, setT] = useState('18:30')
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { if (adding) input.current?.focus() }, [adding])
  const today = new Date((now || Date.now() / 1000) * 1000)
  function add() {
    if (t && !r.times.includes(t)) void onChange({ times: [...r.times, t].sort() })
    setAdding(false)
  }
  return (
    <div className="plat-card" data-testid={`sched-card-${id}`}>
      <header>
        <h3>{name}</h3>
        <label className="fld inline switch"><input type="checkbox" checked={r.on} onChange={e => void onChange({ on: e.target.checked })} data-testid={`sched-on-${id}`} />Post on a schedule</label>
      </header>
      <div className="fld">
        <span className="lbl">Post at
          <Help label="Post at" text="The times of day a scheduled clip can go out. Each clip takes the next free one. Your PC's clock and time zone are used, and a 6:30 PM post stays at 6:30 PM when the clocks change." /></span>
        <div className="chips">
          {r.times.map(x => (
            <span key={x} className="chip tnum" data-testid={`sched-time-${id}`}>{clock(x)}
              <button className="ibtn" aria-label={`Remove ${clock(x)}`} onClick={() => void onChange({ times: r.times.filter(y => y !== x) })}>×</button></span>
          ))}
          {adding
            ? <span className="row"><input ref={input} className="input" type="time" value={t} onChange={e => setT(e.target.value)} data-testid={`sched-time-input-${id}`}
                                           onKeyDown={e => { if (e.key === 'Enter') add(); if (e.key === 'Escape') setAdding(false) }} />
                <button className="btn sm" onClick={add} data-testid={`sched-time-ok-${id}`}>Add</button></span>
            : r.times.length < 12 && <button className="btn sm ghost" onClick={() => setAdding(true)} data-testid={`sched-add-time-${id}`}>+ Add a time</button>}
        </div>
      </div>
      <div className="fld">
        <span className="lbl">On these days</span>
        <div className="days" role="group" aria-label="Days">
          {DAYS.map((dn, i) => (
            <button key={dn} aria-pressed={r.days.includes(i)} aria-label={DAY_NAMES[i]}
                    onClick={() => void onChange({ days: r.days.includes(i) ? r.days.filter(x => x !== i) : [...r.days, i].sort() })}>{dn}</button>
          ))}
        </div>
      </div>
      <div className="num-row">
        <label className="fld"><span className="lbl">At most a day
          <Help label="At most a day" text="The most clips that go out on this platform in one day, whatever you schedule. Extra clips wait for the next day with a free time." /></span>
          <input className="input tnum" type="number" min={1} max={12} value={r.per_day} data-testid={`sched-perday-${id}`}
                 onChange={e => { const v = Number(e.target.value); if (v >= 1 && v <= 12) void onChange({ per_day: v }) }} /></label>
        <label className="fld"><span className="lbl">At least apart
          <Help label="At least apart" text="Two posts never go out closer than this, even when you schedule by hand or a post was moved after a miss. Posting close together tends to split the views between the two." /></span>
          <select className="input" value={r.gap_min} onChange={e => void onChange({ gap_min: Number(e.target.value) })} data-testid={`sched-gap-${id}`}>
            {GAPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            {!GAPS.some(([v]) => v === r.gap_min) && <option value={r.gap_min}>{r.gap_min} min</option>}
          </select></label>
      </div>
      <div className="fld" data-testid={`sched-who-${id}`}>
        <span className="lbl">Who posts it</span>
        <Seg label={`Who posts it on ${name}`} value={r.who} onChange={v => void onChange({ who: v as PlatRules['who'] })} options={[
          ['clipradar', 'Clip Radar', `Clip Radar uploads it at the time and presses ${id === 'tiktok' ? 'Post' : 'Publish'}. Your PC has to be on and Clip Radar open then.`],
          ['native', `${id === 'tiktok' ? 'TikTok' : 'YouTube'} (new)`,
            `New in 5.13: Clip Radar uploads it ahead and sets ${id === 'tiktok' ? 'TikTok' : 'YouTube'} Studio's own schedule, so ${id === 'tiktok' ? 'TikTok' : 'YouTube'} posts it and your PC can be off then.${id === 'tiktok' ? ' TikTok only schedules up to 10 days ahead: later posts wait until they\u2019re in range.' : ''} If its page doesn't take the time exactly, Clip Radar posts it itself instead. Applies to every post not handed over yet. Not yet checked on every account's page, so it's off unless you choose it.`],
        ]} />
      </div>
      <p className="preview-line" data-testid={`sched-free-${id}`}>{!r.on ? 'Off: nothing new can be scheduled here.' : !r.times.length ? 'Add a posting time to schedule clips.'
        : free.length ? <>Next free times: <b>{whenLabel(localOf(free[0]!), today)}</b>{free.slice(1, 3).map(f => `, ${whenLabel(localOf(f), today)}`).join('')}</>
        : 'No free time in the next 60 days.'}</p>
    </div>
  )
}

