import { useEffect, useMemo, useState } from 'react'
import type { LiveView } from '../../api/schemas'
import { plural } from '../../format'
import { LIVE_LABEL, LIVE_ON, behindText, liveStatus, vodNote } from './live'
import { fmt } from './model'
import { RecBadge } from '../../components/RecBadge'
import { MinScoreSelect } from '../../components/ScoreSelect'

/** A live session's header: its state, what's recorded, chat, moments, and the controls (lowest score, how many
 *  clips, Hands-free, Clip last 30s, Stop). */
export function LiveHead({ live: L, moments, onSettings, onClip, onStop }: {
  live: LiveView; moments: number
  onSettings: (body: Record<string, unknown>) => void; onClip: () => void; onStop: () => void
}) {
  const on = ['recording', 'reconnecting'].includes(L.status), active = LIVE_ON.includes(L.status)
  const vod = vodNote(L)
  // 5.39.0: the forming moments' countdowns tick each second between polls. The server's clock is read off each poll
  // (offset), so a phone on Remote with its own clock counts the same
  const offset = useMemo(() => (L.now ? L.now - Date.now() / 1000 : 0), [L.now])
  const counting = L.forming.some(f => f.ready_at != null)
  const [now, setNow] = useState(() => Date.now() / 1000 + offset)
  useEffect(() => {
    setNow(Date.now() / 1000 + offset)
    if (!counting) return
    const t = setInterval(() => setNow(Date.now() / 1000 + offset), 1000)
    return () => clearInterval(t)
  }, [offset, counting])
  return (
    <div className="rv-live" data-testid="rv-live">
      <div className="rv-live-row">
        <span className={`live-tag${on ? '' : ' off'}`} data-testid="rv-live-state"><i />{LIVE_LABEL[L.status] ?? L.status}</span>
        <RecBadge vod={L.vod.state} active={on} />
        {L.in_ad && L.status === 'recording' && <span className="muted small">Ad break: left out</span>}
        <span className="rv-facts-head muted small">
          <span>Recorded <b className="tnum">{fmt(L.recorded)}</b></span>
          <span>Chat <b className="tnum">{L.chat_connected ? L.chat_per_min : '–'}</b>/min</span>
          {on && <span title="From something happening on stream to Clip Radar reading it, Twitch's own delay included when it says"
                       data-testid="rv-live-behind">Behind live <b className="tnum">{behindText(L)}</b></span>}
          <span><b className="tnum">{moments}</b> {moments === 1 ? 'moment' : 'moments'}</span>
          {L.songs.on && <span title={L.songs.pending ? `${plural(L.songs.pending, 'music stretch', 'music stretches')} still being recognised` : 'Songs recognised while recording, named in Export VOD'}
                               data-testid="rv-live-songs">Songs <b className="tnum">{L.songs.named}</b></span>}
          {L.ads_skipped > 0 && <span title="Ads Twitch put in the stream, kept out of the recording">Ads skipped <b className="tnum">{fmt(L.ads_skipped)}</b></span>}
        </span>
      </div>
      {/* 5.42.0: a stream that has stopped keeps only what it found: no controls for clipping it, no chat or delay */}
      {active && <div className="rv-live-row">
        <MinScoreSelect value={L.min_quality} any="Any score" prefix="Score " onChange={v => onSettings({ min_quality: v })} />
        <select className="input" aria-label="How many clips to make" value={L.frequency} onChange={e => onSettings({ frequency: e.target.value })}>
          <option value="fewer">Fewer clips</option><option value="normal">Normal</option><option value="more">More clips</option><option value="lots">Lots of clips</option>
        </select>
        <label className="fld inline" title="Title, check and render every moment by itself">
          <input type="checkbox" checked={L.hands_free} onChange={e => onSettings({ hands_free: e.target.checked })} data-testid="rv-live-auto" />Hands-free
        </label>
        <span className="grow" />
        <button className="btn" disabled={L.status !== 'recording'} onClick={onClip} title="Clip the last 30 seconds (C)" data-testid="rv-live-clip">Clip last 30s</button>
        <button className="btn" onClick={onStop} data-testid="rv-live-stop">Stop</button>
      </div>}
      <p className="muted small rv-live-status">
        {active && liveStatus(L, L.now ? now : 0).map((b, i) => <span key={i} className={b.tone === 'warn' ? 'warn-tx' : ''} title={b.title}>{b.text}</span>)}
        {L.status === 'error' && L.error && <span className="err-tx">{L.error}</span>}
        {vod && <span className={vod.tone === 'warn' ? 'warn-tx' : vod.tone === 'err' ? 'err-tx' : ''} title={vod.title}
                      data-testid="rv-live-vod">{vod.text}{vod.href && <> · <a href={vod.href}>Open in Export VOD</a></>}</span>}
        {!active && moments > 0 && <span>{plural(moments, 'moment')} stay here to review.</span>}
      </p>
    </div>
  )
}
