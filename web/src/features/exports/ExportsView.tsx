import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { Job, JobStarted, Ok, Queue, QueueCleared, type QueueItem, Schedule, YtHandoff } from '../../api/schemas'
import { postedCells } from './postStatus'
import { SrcStrip } from '../../components/SrcStrip'
import { PostLinks } from './Views'
import { WhatHappened } from '../autopilot/WhatHappened'
import { TikTokPanel, YouTubeBox, YouTubePanel, keepTyped, typedFor, useCopy } from './Posting'
import { usePoll } from '../../hooks/usePoll'
import { useNow } from '../../hooks/useNow'
import { useConfirm } from '../../components/Confirm'
import { useToast } from '../../components/Toasts'
import { attemptLine, statusText, summary } from './renderStatus'
import { fmtTime } from './renderStatus'
import { getPref, setPref } from '../../prefs'
import { Seg } from '../../components/Seg'
import { Tip } from '../../components/Tip'
import { Wall, groupOf, unposted } from './Wall'
import { SchedBox, addPosts, type Where } from '../schedule/SchedBox'
import { AlreadyPosted, usePostedBefore } from './AlreadyPosted'
import { RelatedVideo } from './RelatedVideo'
import { PLAT_NAME, canSchedule, eligibleForScheduleAll, localOf, pendingPosts, schedCells, schedulable, whenLabel } from '../schedule/schedule'
import { EmptyState } from '../../components/EmptyState'
import { fill } from '../../format'

/** The Exports preview plays at the level you set for the Review preview (vc_volume, vc_muted), and its own
 *  controls set that same level, as in the original page. */
function atPreviewLevel(v: HTMLVideoElement | null) {
  if (!v) return
  v.volume = Math.min(1, Math.max(0, Number(getPref('volume', 1)) || 0))
  v.muted = !!getPref('muted', false)
}

const loadQueue = () => api(Queue, '/api/queue')

/** Which video a render came from: its project, or its title for items saved without one. */
export const sourceKey = (q: QueueItem) => q.pid || q.source_title || ''

/** Exports › Source: each video in the queue, with how many of its clips are there, in the order they
 *  were first queued. Clipping several videos at once no longer mixes their clips in one list. */
export function sources(items: QueueItem[]): Array<{ key: string; label: string; count: number }> {
  const out = new Map<string, { key: string; label: string; count: number }>()
  for (const q of items) {
    const k = sourceKey(q)
    const s = out.get(k) ?? { key: k, label: q.source_title || 'Untitled video', count: 0 }
    s.count++
    out.set(k, s)
  }
  return [...out.values()]
}

export function ExportsView() {
  const queue = usePoll(loadQueue, 1500)
  const all = queue.data?.items ?? []
  const srcs = sources(all)
  const [srcPick, setSrcPick] = useState<string>(() => getPref('exportsSource', ''))
  // a source that has left the queue shows everything again
  const src = srcs.some(s => s.key === srcPick) ? srcPick : ''
  // 5.1: TikTok and YouTube exports apart (a moment kept with Moments › YouTube too has one of each)
  const [plat, setPlat] = useState<'' | 'tiktok' | 'youtube'>(() => getPref('exportsPlatform', ''))
  const fromSrc = src ? all.filter(q => sourceKey(q) === src) : all
  const nPlat = (p: string) => fromSrc.filter(q => q.platform === p).length
  const items = plat ? fromSrc.filter(q => q.platform === plat) : fromSrc
  const active = items.some(q => q.status === 'queued' || q.status === 'rendering')
  const now = useNow(1000, active)
  const [selId, setSelId] = useState<string>()
  const toast = useToast()
  const confirm = useConfirm()
  // newest first, like the original page
  const rows = items.slice().reverse()
  // 5.46.0: tick several clips to retry or remove them together
  const [ticked, setTicked] = useState<Set<string>>(() => new Set())
  const tickedItems = items.filter(q => ticked.has(q.id))
  const [batchStep, setBatchStep] = useState('')
  const batchBusy = useRef(false)
  const candidates = (platform: 'tiktok' | 'shorts') => tickedItems.filter(q => {
    const state = platform === 'tiktok' ? q.handoff?.auto : q.yt?.auto
    return schedulable(q, platform) && !['working', 'pressed', 'ready'].includes(state ?? '') &&
      !(platform === 'tiktok' && q.tiktok?.state === 'done')
  })

  async function postSelected(platform: 'tiktok' | 'shorts') {
    const clips = candidates(platform)
    if (!clips.length || batchBusy.current) return
    batchBusy.current = true
    const name = platform === 'tiktok' ? 'TikTok' : 'YouTube Shorts'
    try {
      if (!await confirm({ title: `Post ${clips.length} to ${name}?`, ok: 'Post selected',
        body: 'Clip Radar will publish the eligible selected clips one at a time. If Studio needs your help, the batch will stop.' })) return
      setBatchStep('Starting posts…')
      await keepTyped()
      const { job } = await api(JobStarted, '/api/queue/post-selected', { platform, items: clips.map(q => q.id) })
      let status = await api(Job, `/api/job/${job}`)
      while (status.status === 'running') {
        setBatchStep(status.step || 'Posting…')
        await new Promise(resolve => setTimeout(resolve, 1000))
        status = await api(Job, `/api/job/${job}`)
      }
      const result = status.result as { posted?: number; skipped?: number; failed?: number; error?: string } | undefined
      const error = result?.error || status.error
      toast(`Posted ${result?.posted ?? 0} to ${name}.${result?.skipped ? ` Skipped ${result.skipped}.` : ''}${result?.failed ? ` ${result.failed} didn't go up.` : ''}${error ? ` ${error}` : ''}`, error ? 'err' : '')
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    finally { batchBusy.current = false; setBatchStep(''); void queue.refresh() }
  }

  const tick = (id: string, on: boolean) => setTicked(cur => { const n = new Set(cur); if (on) n.add(id); else n.delete(id); return n })
  const allTicked = rows.length > 0 && rows.every(q => ticked.has(q.id))
  // 6.23.0: a wall of posters, or the table for working through many at once
  const [view, setView] = useState<'wall' | 'list'>(() => getPref('exportsView', 'wall'))
  const sel = rows.find(q => q.id === selId) ?? (view === 'wall' ? rows.find(q => groupOf(q) === 'ready') : undefined) ?? rows[0]
  // the clip picked for you stays picked: another finishing its render mustn't take the caption box from under you
  useEffect(() => { if (view === 'wall' && sel?.status === 'done' && sel.id !== selId) setSelId(sel.id) }, [view, sel, selId])
  const failed = items.filter(q => q.status === 'error').length
  const notPosted = items.filter(unposted)
  // 5.11.0: scheduled posting, for the Schedule box, Schedule all and the Posted column
  const sched = usePoll(useCallback(() => api(Schedule, '/api/schedule'), []), 5000, all.length > 0)
  const where = getPref<Where>('scheduleWhere', 'tiktok')
  const toSchedule = items.filter(q => eligibleForScheduleAll(q, where))
  const refreshAll = useCallback(async () => { await Promise.all([queue.refresh(), sched.refresh()]) }, [queue, sched])

  /** Exports › Schedule all: the clips not yet scheduled into the next free times, oldest first (5.11.0). */
  async function scheduleAll() {
    const n = toSchedule.length
    const r0 = sched.data
    const today = new Date((r0?.now ?? Date.now() / 1000) * 1000)
    const plats = where === 'both' ? ['tiktok', 'shorts'] as const : [where] as const
    const when = plats.map(pl => {
      const f = r0?.free[pl] ?? []
      return `${PLAT_NAME[pl]}: ${f.slice(0, Math.min(n, 3)).map(t => whenLabel(localOf(t), today)).join(', ')}${n > 3 ? '…' : ''}`
    }).join('. ')
    if (!await confirm({ title: `Schedule ${n} clip${n === 1 ? '' : 's'}?`, ok: 'Schedule',
      body: `Each takes the next free posting time, oldest clip first. ${when}.` })) return
    try {
      const r = await addPosts({ items: toSchedule.map(q => q.id), where }, confirm, !!r0?.autostart.can && !r0.autostart.on)
      if (r) {
        const held = r.skipped.length
        toast(`Scheduled ${r.scheduled.length} post${r.scheduled.length === 1 ? '' : 's'}.${held ? ` ${held} couldn't be: ${r.skipped[0]!.why}` : ''}`,
          held ? 'err' : '', [{ label: 'See in Schedule', fn: () => { location.hash = '#schedule' } }])
      }
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    await refreshAll()
  }

  /** Exports › Clear queue: the list emptied (files stay), waiting renders cancelled, the one rendering left to finish. */
  async function clearQueue() {
    const waiting = items.filter(q => q.status === 'queued').length
    const running = items.filter(q => q.status === 'rendering').length
    const kept = items.filter(q => pendingPosts(q) > 0 && q.status !== 'rendering').length
    const what = src ? `this video's ${items.length} clip${items.length === 1 ? '' : 's'}` : `all ${items.length} clip${items.length === 1 ? '' : 's'}`
    const body = [`Takes ${what} off the list. Rendered files stay in your clips folder.`,
      waiting ? `${waiting} waiting to render ${waiting === 1 ? 'is' : 'are'} cancelled.` : '',
      running ? `${running === 1 ? 'The clip' : `The ${running} clips`} rendering now ${running === 1 ? 'finishes' : 'finish'}; cancel ${running === 1 ? 'it' : 'them'} with × if you don't want ${running === 1 ? 'it' : 'them'}.` : '',
      kept ? `${kept === 1 ? 'The clip' : `The ${kept} clips`} with a post scheduled ${kept === 1 ? 'stays' : 'stay'}: unschedule ${kept === 1 ? 'it' : 'them'} on the Schedule screen first.` : ''].filter(Boolean).join(' ')
    if (!await confirm({ title: 'Clear the queue?', body, ok: 'Clear queue', danger: waiting > 0 })) return
    try {
      const r = await api(QueueCleared, '/api/queue/clear', src ? { pid: src } : {})
      toast(`Cleared ${r.removed} clip${r.removed === 1 ? '' : 's'}.${r.scheduled_kept ? ` ${r.scheduled_kept} with a post scheduled ${r.scheduled_kept === 1 ? 'stays' : 'stay'}.` : ''}`)
      setSelId(undefined)
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
    await queue.refresh()
  }

  /** × on a clip: one with a post scheduled asks first, since the post goes with it (5.11.0) */
  async function removeItem(q: QueueItem) {
    const n = pendingPosts(q)
    if (n && !await confirm({ title: 'Remove a scheduled clip?', ok: 'Remove and unschedule', danger: true,
      body: `“${q.title}” has ${n === 1 ? 'a post' : `${n} posts`} scheduled. Removing it from Exports unschedules ${n === 1 ? 'it' : 'them'}.` })) return
    await act('/api/queue/remove', { id: q.id })
    await sched.refresh()
  }

  async function retryTicked() {
    const failed = tickedItems.filter(q => q.status === 'error')
    for (const q of failed) {
      try { await api(Ok, '/api/queue/retry', { id: q.id }) } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    }
    toast(`Rendering ${failed.length} again…`)
    setTicked(new Set())
    await queue.refresh()
  }

  async function removeTicked() {
    const n = tickedItems.length
    const posts = tickedItems.filter(q => pendingPosts(q) > 0).length
    const running = tickedItems.filter(q => q.status === 'rendering' || q.status === 'queued').length
    const body = [`Takes ${n} clip${n === 1 ? '' : 's'} off the list. Rendered files stay in your clips folder.`,
      running ? `${running} not finished ${running === 1 ? 'is' : 'are'} cancelled.` : '',
      posts ? `${posts} with a post scheduled ${posts === 1 ? 'is' : 'are'} unscheduled.` : ''].filter(Boolean).join(' ')
    if (!await confirm({ title: `Remove ${n} clip${n === 1 ? '' : 's'}?`, body, ok: 'Remove', danger: posts > 0 || running > 0 })) return
    for (const q of tickedItems) {
      try { await api(Ok, '/api/queue/remove', { id: q.id }) } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    }
    if (selId && ticked.has(selId)) setSelId(undefined)
    setTicked(new Set())
    await queue.refresh()
    await sched.refresh()
  }

  async function act(path: string, body: object, done?: string) {
    try {
      await api(Ok, path, body)
      if (done) toast(done)
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
    await queue.refresh()
  }

  const scheduleBtn = toSchedule.length > 0 && sched.data && (
          <Tip wide text={`Schedules eligible clips for ${where === 'both' ? 'TikTok and Shorts' : PLAT_NAME[where]}, oldest first. Clips with a confirmed post are skipped. Change posting times in Settings › Posting schedule.`}>
            <button className="btn" data-testid="schedule-all" onClick={() => void scheduleAll()}>Schedule all ({toSchedule.length})</button>
          </Tip>
        )
  const retryBtn = failed > 0 && (
          <button className="btn" data-testid="retry-all" onClick={() => act('/api/queue/retry', src ? { id: 'all', pid: src } : { id: 'all' }, 'Rendering again…')}>
            {failed > 1 ? `Retry ${failed} failed` : 'Retry failed'}
          </button>
        )
  // 6.26.0: ticks what's still to post, for the buttons that then come up
  const pickBtn = notPosted.length > 0 && (
          <Tip wide text="Ticks every finished clip in this list that hasn't been posted or scheduled anywhere. Then post them together with the buttons that come up.">
            <button className="btn" data-testid="select-unposted" disabled={notPosted.length === tickedItems.length && notPosted.every(q => ticked.has(q.id))}
                    onClick={() => setTicked(new Set(notPosted.map(q => q.id)))}>Select all unposted ({notPosted.length})</button>
          </Tip>
        )
  // on the wall each button sits on the heading it acts on; without that heading, or in the list, at the top
  const onHeads = new Set(view === 'wall' ? items.map(groupOf) : [])

  return (
    <section className="exports" aria-labelledby="ex-title">
      <header className="view-head">
        <h1 id="ex-title">Exports</h1>
        <span className="muted" data-testid="exports-summary">{summary(items, queue.data?.eta ?? null)}</span>
        {!onHeads.has('ready') && pickBtn}
        {!onHeads.has('ready') && scheduleBtn}
        {!onHeads.has('making') && retryBtn}
        <label className="ex-source">Platform
          <select className="input" data-testid="exports-platform" value={plat}
                  onChange={e => { const v = e.target.value as '' | 'tiktok' | 'youtube'; setPlat(v); setPref('exportsPlatform', v); setSelId(undefined) }}>
            <option value="">TikTok and YouTube ({fromSrc.length})</option>
            <option value="tiktok">TikTok ({nPlat('tiktok')})</option>
            <option value="youtube">YouTube ({nPlat('youtube')})</option>
          </select>
        </label>
        {srcs.length > 1 && (
          <label className="ex-source">Source
            <select className="input" data-testid="exports-source" value={src}
                    onChange={e => { setSrcPick(e.target.value); setPref('exportsSource', e.target.value); setSelId(undefined) }}>
              <option value="">All sources ({all.length})</option>
              {srcs.map(s => <option key={s.key} value={s.key}>{s.label} ({s.count})</option>)}
            </select>
          </label>
        )}
        {all.length > 0 && <Seg label="View" value={view} onChange={v => { setView(v as 'wall' | 'list'); setPref('exportsView', v) }}
          options={[['wall', 'Wall', 'Your clips as posters, grouped by what happens to them next.'], ['list', 'List', 'A row per clip, with its length, status and posts side by side. Quicker for going through many.']]} />}
        {items.length > 0 && <button className="btn ghost" data-testid="clear-queue" onClick={() => void clearQueue()}>Clear queue</button>}
        <button className="btn ghost" onClick={() => act('/api/open_folder', { folder: 'root' })}>Open clips folder</button>
      </header>
      {/* 5.7.4: what the time left rests on, and anything notable holding the clips back */}
      {items.some(q => q.status === 'queued' || q.status === 'rendering') && (queue.data?.eta_note || (queue.data?.held ?? []).length > 0) && (
        <div className="vodx-estimate" data-testid="exports-eta">
          {queue.data?.eta_note && <small className="muted">{queue.data.eta_note}</small>}
          {(queue.data?.held ?? []).length > 0 && (
            <ul className="vodx-held small" aria-label="What's taking the time">{queue.data!.held!.map(h => <li key={h}>{h}</li>)}</ul>)}
        </div>
      )}
      {queue.error && <p className="banner err" role="alert">{queue.error}</p>}
      {!queue.data && !queue.error && <p className="muted pad">Loading…</p>}
      {queue.data && !items.length && !(plat && fromSrc.length) && (
        <EmptyState title="Nothing exported yet" testId="exports-empty" action={{ href: '#review', label: 'Go to Moments' }}>
          Keep a clip in Moments and it renders here, ready to post.</EmptyState>
      )}
      {queue.data && !items.length && plat && fromSrc.length > 0 && (
        <p className="empty" data-testid="exports-empty">{plat && fromSrc.length
          ? `No ${plat === 'youtube' ? 'YouTube' : 'TikTok'} exports${plat === 'youtube' ? '. Turn on YouTube too in Moments to make a YouTube edit of each clip you keep' : ''}.`
          : null}</p>
      )}
      {tickedItems.length > 0 && (
        <div className="row wrap bulk-bar" role="toolbar" aria-label="Ticked clips" data-testid="ex-bulk">
          <span>{tickedItems.length} ticked</span>
          {(['tiktok', 'shorts'] as const).map(platform => (
            <button key={platform} className="btn sm" disabled={!!batchStep || !candidates(platform).length}
                    onClick={() => void postSelected(platform)}>
              Post selected to {platform === 'tiktok' ? 'TikTok' : 'Shorts'}
            </button>
          ))}
          {batchStep && <span role="status">{batchStep}</span>}
          {tickedItems.some(q => q.status === 'error') &&
            <button className="btn sm" onClick={() => void retryTicked()} data-testid="ex-bulk-retry">
              Render {tickedItems.filter(q => q.status === 'error').length} failed again</button>}
          <button className="btn sm ghost" onClick={() => void removeTicked()} data-testid="ex-bulk-remove">Remove from list</button>
          <button className="btn sm ghost" onClick={() => setTicked(new Set())}>Untick all</button>
        </div>)}
      {items.length > 0 && (
        <div className="ex-split">
          <div className="ex-items" data-testid="exports-items">
          {view === 'wall' ? <Wall items={items} now={now} hold={queue.data?.why} sel={sel?.id} onSelect={setSelId} ticked={ticked} onTick={tick} showSource={srcs.length > 1 && !src} actions={{ ready: <>{pickBtn}{scheduleBtn}</>, making: retryBtn }}
                                   onRetry={id => void act('/api/queue/retry', { id }, 'Rendering again…')} />
          : <div className="table-scroll">
            <table className="ex-table" data-testid="exports-table">
              <thead>
                {/* 5.14.0: views are on the Results screen now, not here */}
                <tr><th className="tick"><label className="cell-chk"><input type="checkbox" aria-label="Tick every clip" checked={allTicked} data-testid="ex-tick-all"
                  onChange={e => setTicked(e.target.checked ? new Set(rows.map(q => q.id)) : new Set())} /></label></th>
                  <th aria-label="Thumbnail" /><th>Clip</th><th className="r">Length</th><th>Status</th><th>Posted</th>
                  <th aria-label="Remove" /></tr>
              </thead>
              <tbody>
                {rows.map(q => (
                  <Row key={q.id} q={q} now={now} selected={q.id === sel?.id} onSelect={() => setSelId(q.id)}
                       ticked={ticked.has(q.id)} onTick={on => tick(q.id, on)}
                       onRemove={() => void removeItem(q)}
                       onRetry={() => act('/api/queue/retry', { id: q.id }, 'Rendering again…')} />
                ))}
              </tbody>
            </table>
          </div>}
          </div>
          {sel && <Detail q={sel} onChanged={queue.refresh} uploads={queue.data?.uploads}
                          onRetry={() => act('/api/queue/retry', { id: sel.id }, 'Rendering again…')}
                          onRemove={() => void removeItem(sel)} sched={sched.data} onSched={refreshAll}
                          onShow={() => act('/api/open_folder', { folder: sel.folder ?? 'root', name: sel.name ?? '' })} />}
        </div>
      )}
    </section>
  )
}

interface RowProps {
  q: QueueItem
  now: number
  selected: boolean
  onSelect: () => void
  onRemove: () => void
  onRetry: () => void
  ticked: boolean
  onTick: (on: boolean) => void
}

function Row({ q, now, selected, onSelect, onRemove, onRetry, ticked, onTick }: RowProps) {
  const st = statusText(q, now)
  const fallback = q.history.at(-1)?.fallback
  const removeLabel = q.status === 'done' ? 'Remove from list (the file stays)' : q.status === 'error' ? 'Remove' : 'Cancel'
  return (
    <tr className={selected ? 'sel' : ''} data-testid="export-row" data-id={q.id} data-status={q.status}
        onClick={onSelect} aria-selected={selected}>
      <td className="tick" onClick={e => e.stopPropagation()}>
        <label className="cell-chk"><input type="checkbox" aria-label={`Tick ${q.title || 'clip'}`} checked={ticked} onChange={e => onTick(e.target.checked)} data-testid="export-tick" /></label></td>
      {/* 5.45.0: when the thumbnail went with its recorded VOD, a frame of the clip itself */}
      <td><span className="vt">{(q.thumb || q.status === 'done') && <img src={q.thumb || `/api/queue/thumb/${q.id}`} alt="" loading="lazy" decoding="async"
        onError={e => { const im = e.currentTarget; if (q.status === 'done' && !im.src.includes('queue/thumb/')) im.src = `/api/queue/thumb/${q.id}` }} />}</span></td>
      <td>
        <div className="t1">{q.title || `Clip ${q.rank ?? ''}`.trim()}
          <span className={`plat ${q.platform}`} data-testid="export-platform">{q.platform === 'youtube' ? 'YouTube' : 'TikTok'}</span></div>
        <div className="t2">{q.source_title}</div>
        <SrcStrip at={q.start} len={q.src_len} />
      </td>
      <td className="r tnum">{fmtTime(q.duration)}</td>
      <td>
        <div className="st-cell">
          <span className={`st ${q.status}`} data-testid="export-status">{st.label}</span>
          {q.status === 'done' && fallback?.includes('used the CPU') && <span className="muted small" title={fallback}>CPU fallback</span>}
          {q.status === 'rendering' && (
            st.fraction === null
              ? <span className="meter busy" role="progressbar" aria-label={st.label}><i /></span>
              : <span className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={100}
                      aria-valuenow={Math.round(st.fraction * 100)} aria-label={st.label}>
                  <i style={fill(st.fraction)} />
                </span>
          )}
          {q.status === 'error' && <span className="why" title={q.error}>{q.error}</span>}
          {q.warning && q.status !== 'error' && <span className="why warn" title={q.warning}>{q.warning}</span>}
          {(q.status === 'error' || q.captions_skipped) && (
            <button className="btn sm" data-testid="export-retry" onClick={e => { e.stopPropagation(); onRetry() }}>Retry</button>
          )}
        </div>
      </td>
      <td>
        {/* 5.14.0: which platform each line is about, TikTok or YouTube, by name */}
        {postedCells(q).map(c => (
          <span key={c.platform} className={`tt-cell pc ${c.tone}`} title={c.title || undefined} data-testid="export-posted" data-platform={c.platform}>
            <span className={`plat ${c.platform}`}>{c.platform === 'youtube' ? 'YouTube' : 'TikTok'}</span>{c.text}</span>
        ))}
        {!postedCells(q).length && !q.sched && <span className="tt-cell">Not yet</span>}
        {schedCells(q, new Date()).map(c => <span key={c.text} className={`tt-cell ${c.tone}`} title={c.title} data-testid="export-sched">{c.text}</span>)}
      </td>
      <td>
        <button className="ibtn" aria-label={removeLabel} title={removeLabel}
                onClick={e => { e.stopPropagation(); onRemove() }}>×</button>
      </td>
    </tr>
  )
}

function Detail({ q, onChanged, onRetry, onRemove, onShow, uploads, sched, onSched }: {
  q: QueueItem; onChanged: () => Promise<void>; onRetry: () => void; onRemove: () => void; onShow: () => void
  uploads: Queue['uploads']; sched?: Schedule | undefined; onSched?: () => Promise<void>
}) {
  const confirm = useConfirm()
  const toast = useToast()
  /** Upload to TikTok on a clip scheduled for TikTok: asks, and takes it off the schedule (5.11.0) */
  async function beforeUpload(): Promise<boolean> {
    const p = sched?.posts.find(x => x.item === q.id && x.platform === 'tiktok' && ['scheduled', 'retry', 'needs'].includes(x.state))
    if (!p) return true
    const today = new Date((sched?.now ?? Date.now() / 1000) * 1000)
    if (!await confirm({ title: 'Upload it now?', ok: 'Upload now',
      body: `This clip is scheduled for TikTok ${whenLabel(p.local, today)}. Upload it now and take it off the schedule?` })) return false
    try { await api(Ok, '/api/schedule/remove', { post: p.id }) } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err'); return false }
    await onSched?.()
    return true
  }
  const [more, setMore] = useState(false)
  // 6.7.2: this moment posted before, asked again once this clip is posted somewhere
  const posted = usePostedBefore(q.id, `${q.handoff?.auto ?? ''}|${q.yt?.auto ?? ''}`)
  const copy = useCopy()
  const attempts = q.history.map(attemptLine).join('\n')
  const details = [q.detail && q.detail !== q.error ? q.detail : '', attempts].filter(Boolean).join('\n\n')
  // a clip that came out with a warning (a layout that fell back): what failed first, for a bug report
  const ff = q.history.at(-1)?.first_failure
  const firstFailure = ff ? `${ff.layout} failed, exit ${ff.exit}:\n${ff.reason}\n\nFilter graph:\n${ff.filter}` : ''
  const quiet = canSchedule(q, sched)
  const [tab, setTab] = useState<'tiktok' | 'youtube'>(() => getPref('exportsTab', 'tiktok'))
  const buttons = (
    <div className="row wrap">
      {q.status === 'done' && <button className="btn sm" onClick={onShow}>Show in folder</button>}
      {/* a finished clip's is in the TikTok panel, with the caption as edited there (this one copied it unedited) */}
      {q.status !== 'done' && (q.post || q.title) && <button className="btn sm" onClick={() => void copy(q.post || q.title)}>Copy caption</button>}
      {q.link && <button className="btn sm" title="A link to the original video at this moment, to credit the source"
                         onClick={() => void copy(q.link!, 'Source link')}>Copy source link</button>}
      <button className="btn sm ghost" onClick={onRemove}>{q.status === 'done' ? 'Remove from list' : q.status === 'error' ? 'Remove' : 'Cancel'}</button>
    </div>
  )
  const top = (
    <div className={`ex-top${q.platform === 'youtube' ? ' wide' : ''}`} data-testid="ex-col-preview">
      <div className="phone">
        {q.status === 'done' && q.url
          ? <video key={q.url} src={q.url} controls preload="metadata" data-testid="ex-video" ref={atPreviewLevel}
                   onVolumeChange={e => { setPref('volume', e.currentTarget.volume); setPref('muted', e.currentTarget.muted) }} />
          : <div className="phone-empty">{q.status === 'error' ? 'Not rendered' : q.status === 'queued' ? 'Waiting to render' : 'Rendering…'}</div>}
      </div>
      <div className="ex-about">
        <h2>{q.title || `Clip ${q.rank ?? ''}`.trim()}</h2>
        <span className="muted small">{fmtTime(q.duration)}{q.source_title ? ` from ${q.source_title}` : ''}</span>
        {q.name && <span className="file small" title={q.name}>{q.name}</span>}
        {buttons}
      </div>
    </div>
  )
  const trouble = (
    <>
      {q.status === 'done' && q.warning && firstFailure && (
        <div className="row">
          <button className="btn ghost" aria-expanded={more} onClick={() => setMore(!more)}>{more ? 'Hide details' : 'Details'}</button>
          {more && <pre className="details" data-testid="export-details">{`${attempts}\n\n${firstFailure}`}</pre>}
        </div>
      )}
      {q.status === 'error' && (
        <div className="err-box" role="alert">
          <p data-testid="export-error">{q.error}</p>
          {q.retryable === false && <p className="muted">Retrying won't help until that's fixed.</p>}
          <div className="row">
            <button className="btn primary" onClick={onRetry}>Retry</button>
            {details && <button className="btn ghost" aria-expanded={more} onClick={() => setMore(!more)}>{more ? 'Hide details' : 'Details'}</button>}
          </div>
          {more && <pre className="details" data-testid="export-details">{details}</pre>}
        </div>
      )}
    </>
  )
  if (q.status !== 'done') {
    return <aside className="ex-detail" data-testid="export-detail" aria-label="Selected clip">{top}{trouble}<WhatHappened entries={q.auto_log} /></aside>
  }
  // 6.23.0: one column, led by Schedule, with TikTok and YouTube behind tabs. (5.33.0 had them side by side, so YouTube wasn't
  // far down the page: tabs keep it one click away and leave the wall its room.) Both stay on the page, so what you've typed
  // in one is there when you come back to it.
  return (
    <aside className="ex-detail" data-testid="export-detail" aria-label="Selected clip">
      {top}
      {trouble}
      {q.platform === 'tiktok' && <SchedBox q={q} sched={sched} onChanged={onSched ?? onChanged} posted={posted} />}
      {q.platform === 'youtube'
        ? <div className="ex-col" data-testid="ex-col-youtube">
            <AlreadyPosted st={posted} platform="shorts" />
            <YouTubePanel q={q} onChanged={onChanged} uploads={uploads} />
            <PostLinks q={q} onChanged={onChanged} /></div>
        : <>
            <div className="seg ex-tabs" role="tablist" aria-label="Where to post it">
              {([['tiktok', 'TikTok'], ['youtube', 'YouTube Shorts']] as const).map(([v, l]) => (
                <button key={v} role="tab" id={`ex-tab-${v}`} aria-controls={`ex-pane-${v}`} aria-selected={tab === v} className={tab === v ? 'on' : ''}
                        onClick={() => { setTab(v); setPref('exportsTab', v) }} data-testid={`ex-tab-${v}`}>{l}</button>))}
            </div>
            <div className="ex-col" role="tabpanel" id="ex-pane-tiktok" aria-labelledby="ex-tab-tiktok" hidden={tab !== 'tiktok'} data-testid="ex-col-tiktok">
              <AlreadyPosted st={posted} platform="tiktok" />
              <TikTokPanel q={q} onChanged={onChanged} uploads={uploads} beforeUpload={beforeUpload} quiet={quiet} />
              <PostLinks q={q} onChanged={onChanged} /></div>
            {/* 5.1.3: a TikTok clip can go to YouTube too, as a Short */}
            <div className="ex-col" role="tabpanel" id="ex-pane-youtube" aria-labelledby="ex-tab-youtube" hidden={tab !== 'youtube'} data-testid="ex-col-youtube">
              <AlreadyPosted st={posted} platform="shorts" />
              <YouTubeBox id={q.id} label="YouTube Shorts" title0={q.yt_texts?.title ?? q.title} desc0={q.yt_texts?.description ?? ''} quiet={quiet}
                          state={q.yt} can={uploads?.youtube ?? true} publish={uploads?.publish ?? false} onDone={onChanged}
                          onType={(title, description) => typedFor(q.id, { title, description }, onChanged)}
                          send={async (auto, title, description) => {
                            await keepTyped()       // a Related video picked just now goes with it
                            return api(YtHandoff, '/api/yt_handoff', { item: q.id, title, description, auto })
                          }}><RelatedVideo q={q} onChanged={onChanged} /></YouTubeBox></div>
          </>}
      <WhatHappened entries={q.auto_log} />
    </aside>
  )
}
