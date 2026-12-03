import type { FoundSong, MusicSpan } from '../../api/schemas'
import { fmtTime } from '../exports/renderStatus'
import { plural } from '../../format'

/** What happens to a stretch of music: the song erased (talking and game sound kept), all of it silenced, or left
 *  alone. "voice" is the name the server has always used for erasing. */
export type MusicAction = 'voice' | 'mute' | 'keep'
export const ACTIONS: Array<[MusicAction, string, string]> = [
  ['voice', 'Erase song', "The song goes and the talking and the game's sound stay, like YouTube Studio's Erase song. A recognised song's own recording is taken out; others go through the song eraser model (slower)."],
  ['mute', 'Mute all sound', 'Silence for the whole stretch, talking included. Quick, and nothing can be claimed there.'],
  ['keep', 'Keep', 'Left as it is. YouTube may claim it if it hears a song.']]

/** A stretch of music on Export VOD: one the scan found (with how sure it was and how much talking it heard), or
 *  one you marked yourself (mine). Its edges can be moved on the timeline. */
export interface Song { start: number; end: number; act: MusicAction; confidence?: number; speech?: number; mine?: boolean
  /** which song it is, when you said (5.3): a YouTube link or a song file on the PC, over what was recognised */
  song?: string
  /** the song it was recognised as (5.3), with its recording on YouTube when that was found */
  found?: FoundSong | null | undefined }

/** The recording Erase song takes out of a stretch: the one you named, else the one recognised. "" for neither. */
export const songSource = (s: Song) => (isSongSource(s.song) ? s.song!.trim() : s.found?.url && isSongSource(s.found.url) ? s.found.url : '')

/** A link (http or https) or a full path to a file: what the server accepts as "which song". */
export const isSongSource = (v: string | undefined) => !!v && (/^https?:\/\/\S+$/i.test(v.trim()) || /^([a-z]:[\\/]|[\\/])/i.test(v.trim()))

/** "1:02:10 to 1:05:40 (3:30)" */
export const spanLabel = (s: Pick<MusicSpan, 'start' | 'end'>) => `${fmtTime(s.start)} to ${fmtTime(s.end)} (${fmtTime(s.end - s.start)})`

/** The music on the video and what will happen to it:
 *  "4 music stretches, 12:30 in all. 2 erased, 1 muted, 1 kept." */
export function musicSummary(spans: Array<Pick<MusicSpan, 'start' | 'end'>>, acts: MusicAction[]): string {
  if (!spans.length) return 'No music found.'
  const total = spans.reduce((t, s) => t + s.end - s.start, 0)
  const n = (a: MusicAction) => acts.filter(x => x === a).length
  const all = (a: MusicAction) => n(a) === spans.length
  const what = all('voice') ? (spans.length === 1 ? 'Erased.' : 'All erased.')
    : all('mute') ? (spans.length === 1 ? 'Muted.' : 'All muted.')
    : all('keep') ? (spans.length === 1 ? 'Kept.' : 'All kept.')
    : [n('voice') ? `${n('voice')} erased` : '', n('mute') ? `${n('mute')} muted` : '', n('keep') ? `${n('keep')} kept` : '']
      .filter(Boolean).join(', ') + '.'
  return `${plural(spans.length, 'music stretch', 'music stretches')}, ${fmtTime(total)} in all. ${what}`
}

export interface Word { start: number; end: number; word: string }

/** The caption on screen at time t: the group of `per` words it falls in, the way the export breaks them into lines. */
export function captionAt(words: Word[], t: number, per: number): Word[] {
  const n = Math.max(1, Math.round(per))
  for (let i = 0; i < words.length; i += n) {
    const group = words.slice(i, i + n)
    const next = words[i + n]
    const end = Math.min(group.at(-1)!.end + 0.6, next ? next.start : Infinity)
    if (t >= group[0]!.start && t < end) return group
    if (group[0]!.start > t) break
  }
  return []
}

/** Whether second t has been listened to already. */
export const heardAt = (covered: number[][], t: number) => covered.some(([a, b]) => t >= a! && t < b!)

/** Whether at least half of a stretch is inside the others (a stretch whose edges you moved still covers the one the
 *  scan found). 5.7.3: the stretches the scan gains after you changed your list are the ones that aren't covered. */
export const covered = (x: { start: number; end: number }, others: { start: number; end: number }[]) => {
  if (x.end <= x.start) return true
  const inside = others.reduce((n, o) => n + Math.max(0, Math.min(x.end, o.end) - Math.max(x.start, o.start)), 0)
  return inside >= 0.5 * (x.end - x.start)
}

export interface SentPart { start: number; end: number; name: string; edit: string; id: string }

/** 5.14.0: the parts of a video already sent to Segments, in every edit, for Export VOD's timeline. */
export function sentParts(edits: Array<{ id: string; pid: string; name: string; segments: Array<{ name: string; start: number; end: number }> }>,
  pid: string): SentPart[] {
  return edits.filter(e => e.pid === pid)
    .flatMap(e => e.segments.map((s, i) => ({ start: s.start, end: s.end, name: s.name || `Segment ${i + 1}`, edit: e.name, id: e.id })))
}

type Span = { start: number; end: number }
const SLACK = 1                                  // seconds: an edge a second past its segment's still counts as inside

/** 5.23.0: the segment a smaller part sits inside: the shortest of the others that holds it and is longer than it,
 *  or undefined. A part inside a segment is drawn on the timeline's third row. */
export function parentOf<T extends Span>(x: Span, others: T[]): T | undefined {
  let best: T | undefined
  for (const o of others) {
    if (o === x || o.end - o.start <= x.end - x.start + SLACK) continue
    if (x.start >= o.start - SLACK && x.end <= o.end + SLACK && (!best || o.end - o.start < best.end - best.start)) best = o
  }
  return best
}

/** A part marked on the third row, kept inside the segment it was started in. */
export function clampInside(a: number, b: number, parent: Span): { a: number; b: number } {
  const s = Math.max(parent.start, Math.min(a, b)), e = Math.min(parent.end, Math.max(a, b))
  return { a: +s.toFixed(2), b: +e.toFixed(2) }
}
