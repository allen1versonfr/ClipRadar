import { useCallback } from 'react'
import { api } from '../../api/client'
import { JobStarted, Ok, Sources, type Source } from '../../api/schemas'
import { useToast } from '../../components/Toasts'
import { go, liveUrl, reviewUrl } from '../../handoff'
import { usePoll } from '../../hooks/usePoll'
import { CancelButton } from '../../components/CancelButton'
import { RecBadge } from '../../components/RecBadge'
import { Tip } from '../../components/Tip'
import { fmtLeft, fmtTime } from '../exports/renderStatus'
import { fill } from '../../format'

const LIVE_ON = ['recording', 'reconnecting', 'starting', 'waiting']
const ST: Record<string, string> = {
  running: 'Working', done: 'Ready', error: 'Failed', cancelled: 'Cancelled', paused: 'Paused', starting: 'Connecting',
  waiting: 'Waiting for the stream', recording: 'Recording', reconnecting: 'Reconnecting', ended: 'Stream ended', stopped: 'Stopped',
}
const plural = (n: number, w: string) => `${n} ${n === 1 ? w : w + 's'}`

/** The line under a source's name (as in the original page). */
export function sourceDetail(x: Source): string {
  if (x.type === 'live') {
    const st = x.status === 'recording' ? `Recording ${fmtTime(x.recorded)}` : ST[x.status] ?? x.status
    return `${st} · ${plural(x.moments, 'moment')}${x.chat_state === 'quiet' || x.chat_state === 'offline' ? ' · no chat' : ''}`
  }
  if (x.status === 'running') return `${x.step} · ${Math.round(x.progress * 100)}%${x.eta != null ? ' · ' + fmtLeft(x.eta) : ''}`
  return x.error || ST[x.status] || x.status
}

/** 5.29.1: what's really going on now: a video being opened, or a stream being recorded. Everything else (ready, failed,
 *  paused, cancelled, a stream that ended) went in the same list and clogged it; it's under "Finished and stopped". */
export const isActive = (x: Source) => (x.type === 'live' ? LIVE_ON.includes(x.status) : x.status === 'running')

export function RunningNow() {
  const toast = useToast()
  const load = useCallback(() => api(Sources, '/api/sources'), [])
  const poll = usePoll(load, 1500)
  const items = (poll.data?.items ?? []).filter(x => !x.hidden)
  if (!items.length) return null
  const active = items.filter(isActive)
  const rest = items.filter(x => !isActive(x))

  async function act(path: string, body: object) {
    try {
      if (path === '/api/sources/resume') await api(JobStarted, path, body)
      else await api(Ok, path, body)
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
    await poll.refresh()
  }

  const lim = poll.data?.limits
  return (
    <section className={`panel src-dash${active.length ? '' : ' idle'}`} aria-labelledby="run-h" data-testid="running-now">
      <header>
        <h2 id="run-h">Running now</h2>
        {lim && <span className="hint">{lim.downloads ? `Up to ${plural(lim.downloads, 'download')}` : 'Any number of downloads'} and {plural(lim.lives, 'live stream')} at once (Settings › Performance)</span>}
      </header>
      {!active.length && <p className="muted small" data-testid="running-none">Nothing running right now.</p>}
      {active.map(row)}
      {rest.length > 0 && (
        <details className="src-done" data-testid="source-done">
          <summary>Finished and stopped ({rest.length})</summary>
          {rest.map(row)}
          <Tip text="Takes every one of these off this list. Videos that are ready stay open in Review; stopped and failed ones are forgotten (open the link again to carry on).">
            <button className="btn sm ghost" onClick={() => act('/api/sources/forget', { all: true })} data-testid="source-clear">Clear all</button>
          </Tip>
        </details>
      )}
    </section>
  )

  function row(x: Source) {
    const live = x.type === 'live'
    const on = isActive(x)
    return (
      <div key={`${x.type}-${x.id}`} className={`src-row ${x.status}`} data-testid="source-row">
        <span className={`src-dot${on ? ' on' : ''}${live ? ' live' : ''}`} aria-hidden="true" />
        <div className="src-main">
          <b title={x.source}>{x.title || x.source}</b>
          <small>{x.label} · {sourceDetail(x)}</small>
          {live && x.trouble?.text && <small className="warn-tx" role="status" data-testid="source-trouble">{x.trouble.text}</small>}
          {live && <RecBadge vod={x.vod} active={['recording', 'reconnecting'].includes(x.status)} />}
          {!live && x.status === 'running' && <span className="meter wide"><i style={fill(x.progress)} /></span>}
        </div>
        <span className="src-acts">
          {live ? <>
            <button className="btn sm" onClick={() => go(liveUrl(x.id))} data-src-open-live={x.id}>Open</button>
            {on ? <button className="btn sm ghost" onClick={() => act(`/api/live/${x.id}/stop`, {})}>Stop</button>
              : <button className="btn sm ghost" onClick={() => act('/api/sources/forget', { live: x.id })}>Hide</button>}
          </> : x.status === 'running' ? <>
            {!x.cancelling && <button className="btn sm ghost" title="Stop for now; Resume carries on where it left off" onClick={() => act('/api/sources/pause', { job: x.id })}>Pause</button>}
            <CancelButton job={x} className="btn sm ghost danger-text" onAsked={poll.refresh} testId="source-cancel" />
          </> : x.status === 'done' ? <>
            <button className="btn sm" onClick={() => go(reviewUrl(x.pid))}>Open</button>
            <button className="btn sm ghost" onClick={() => act('/api/sources/forget', { job: x.id })}>Hide</button>
          </> : <>
            <button className="btn sm" onClick={() => act('/api/sources/resume', { job: x.id })}>{x.status === 'error' ? 'Try again' : 'Resume'}</button>
            <button className="btn sm ghost" onClick={() => act('/api/sources/forget', { job: x.id })}>Hide</button>
          </>}
        </span>
      </div>
    )
  }
}
