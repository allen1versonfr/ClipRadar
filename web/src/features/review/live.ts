import type { LiveView } from '../../api/schemas'
import { fmt } from './model'

// Review on a live session: what its header says (the original page's updateLiveHead and liveStatusText).

export const LIVE_ON = ['recording', 'reconnecting', 'starting', 'waiting']
export const LIVE_LABEL: Record<string, string> = { starting: 'Connecting', waiting: 'Waiting for stream', recording: 'Live',
  reconnecting: 'Reconnecting', ended: 'Stream ended', stopped: 'Stopped', error: 'Error' }
const LAT_LABEL: Record<string, string> = { ingest: 'recording', detect: 'spotting', context: 'waiting for the reaction',
  cut: 'cutting', title: 'captions and title', render: 'rendering' }

export interface Bit { text: string; tone?: 'warn' | 'muted' | 'err'; title?: string; href?: string }

/** What happens to the whole stream: being saved while it records, where it went once it ended, or why not. */
export function vodNote(L: LiveView): Bit | null {
  const v = L.vod, active = LIVE_ON.includes(L.status)
  switch (v.state) {
    case 'keeping':
      return active ? { text: 'Saving the full stream. It opens in Export VOD when the stream ends.' } : null
    case 'stopped':
      return { text: `Disk nearly full: the full stream stopped saving at ${fmt(v.upto ?? 0)}.`
        + (active ? ' Moments are still clipped.' : ''), tone: 'warn' }
    case 'saving':
      return { text: 'Joining the full stream into one video.' }
    case 'saved':
      // 5.42.0: the file's name, with the whole path on hover: a full path ran the header onto a second line
      return { text: `Full stream saved: ${v.path.split(/[\\/]/).pop()}`, title: v.path, href: '#vod' }
    case 'failed':
      return { text: v.note, tone: 'err' }
    default:
      return v.note && active ? { text: v.note, tone: 'warn' } : null
  }
}

/** Seconds as the live header says them: "23 s" under a minute (like Chat delay), "1:05" past it. */
const secs = (s: number) => (Math.round(s) < 60 ? `${Math.max(0, Math.round(s))} s` : fmt(s))

/** 5.39.0: a forming moment's countdown, "in the list in 23 s", from its ready time and the server's clock now;
 *  '' while there's nothing to go by (no moment made yet this session), never a guess. */
export function readyIn(readyAt: number | null | undefined, now: number): string {
  if (readyAt == null || !now) return ''
  const left = Math.round(readyAt - now)
  return left > 0 ? `in the list in ${secs(left)}` : 'in the list any second'
}

/** 5.39.0: how far behind the stream Clip Radar is reading, for the header ("8 s"); '–' while it can't tell. */
export function behindText(L: LiveView): string {
  return L.behind == null ? '–' : secs(L.behind)
}

/** The line under the live controls: chat, moments forming, how soon a clip is ready, what was passed on.
 *  now: the server's clock at this instant (the countdowns tick between polls). */
export function liveStatus(L: LiveView, now: number = L.now): Bit[] {
  const bits: Bit[] = []
  // 5.45.0: a session that's over isn't reading chat on purpose: no red "Chat not connected" after Stop
  const over = ['stopped', 'ended', 'error'].includes(L.status)
  const chat = over ? undefined : ({ offline: "Chat not connected: clipping from the stream's sound",
    quiet: "Chat went quiet: clipping from the stream's sound until it's back" } as Record<string, string>)[L.chat_state]
  if (chat) bits.push({ text: chat, tone: 'warn' })
  else if (L.chat_state === 'ok' && !over) bits.push({ text: `Chat delay ${Math.round(L.chat_delay)} s${L.delay_auto ? (L.delay_sure ? ' (worked out)' : ' (working it out)') : ''}` })
  for (const f of L.forming.slice(-2)) {
    const eta = readyIn(f.ready_at, now)
    const text = `Moment forming at ${fmt(f.at)} · score ${f.quality}`
    bits.push(eta ? { text: `${text} · ${eta}`, title: 'Going by how long the last moments took to reach the list' } : { text })
  }
  const lat = L.latency
  // 5.45.0: when a moment is in the list (cut), which is what you wait for; rendering its video (hands-free) is said
  // apart. "Ready about 77 s after it happens" was the render, while moments were in the list in 10 to 13 s.
  if (lat.context != null) {
    const parts = Object.keys(LAT_LABEL).filter(k => lat[k] != null).map(k => `${LAT_LABEL[k]} ${lat[k]} s`).join(' · ')
    const listed = Math.round((lat.ingest ?? 0) + (lat.detect ?? 0) + lat.context + (lat.cut ?? 0))
    bits.push({ text: `In the list about ${listed} s after it happens`
      + (lat.total != null ? `, its video about ${Math.round(lat.total)} s after` : ''), title: parts })
  }
  const sk = L.skipped, passed = (sk.confidence ?? 0) + (sk.crowd ?? 0) + (sk.learned ?? 0)
  if (passed || sk.repeat) bits.push({ text: `Passed on ${passed + (sk.repeat ?? 0)}`,
    title: `Under your lowest score: ${sk.confidence ?? 0} · only one or two people in chat: ${sk.crowd ?? 0} · unlike your picks: ${sk.learned ?? 0} · repeats: ${sk.repeat ?? 0}` })
  return bits
}
