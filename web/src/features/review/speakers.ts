import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { type Clip, Speakers } from '../../api/schemas'
import type { RenderOpts } from '../../prefs'
import { chunksFor } from './draw'

// Text › Captions › A colour for each person (6.28.0): who says each word (src/speakers.py), and your corrections to it.
// A word's sp is who says it; auto marks one Clip Radar worked out, which is never saved as yours.

export const MAX_PEOPLE = 4
export type SaidWord = Clip['words'][number] & { sp?: number | undefined; auto?: boolean | undefined }
export type Turn = [number, number, number]

/** The words with who says each: the turn it's in, or the nearest (speakers.tag). A word you gave someone keeps them. */
export function tagWords(words: Clip['words'], turns: Turn[]): Clip['words'] {
  if (!turns.length) return words
  return (words as SaidWord[]).map(w => {
    if (w.sp != null && !w.auto) return w
    const m = (w.start + w.end) / 2
    let best = turns[0]!, d = Infinity
    for (const t of turns) { const x = Math.max(t[0] - m, m - t[1], 0); if (x < d) { d = x; best = t } }
    return { ...w, sp: best[2], auto: true }
  })
}
/** A word as it's saved: with who says it only when you said so. */
export const spOut = (w: { sp?: number | undefined; auto?: boolean | undefined }): { sp?: number } => (w.sp != null && !w.auto ? { sp: w.sp } : {})

/** Line i is said by `who`. */
export function setLineWho(c: Clip, i: number, who: number, o: RenderOpts): Partial<Clip> | null {
  const row = chunksFor(c, o)[i]
  if (!row) return null
  const mine = new Set(row.words.map(w => `${w.start}|${w.end}`))
  const words = (c.words as SaidWord[]).map(w => (mine.has(`${w.start}|${w.end}`) ? { ...w, sp: who, auto: false } : { ...w }))
  return { words, wordsEdited: true, wordsOrig: c.wordsEdited ? c.wordsOrig : c.words.map(w => ({ ...w })) }
}
/** The main person and `who` swap places in the lines you set yourself (the server swaps the ones it worked out). */
export const swapMain = (words: Clip['words'], who: number): Clip['words'] =>
  (words as SaidWord[]).map(w => (w.sp == null || w.auto || (w.sp !== 0 && w.sp !== who) ? w : { ...w, sp: w.sp === 0 ? who : 0 }))

/** Everyone in the clip, the main person first. */
export const peopleIn = (c: Clip): number[] => [...new Set((c.words as SaidWord[]).filter(w => w.start >= c.start - 0.2 && w.start < c.end)
  .map(w => w.sp ?? 0))].sort((a, b) => a - b)

export interface Who { turns: Turn[] | null; note: string; error: boolean }
/** Who talks when in the clip on screen: asked for when the setting is on, and again while it's being worked out. */
export function useSpeakers(c: Clip | undefined, o: RenderOpts): Who & { setMain: (who: number) => Promise<void> } {
  const [got, setGot] = useState<Record<string, Speakers>>({})
  const last = useRef<{ clip: string; turns: Turn[] }>(undefined)
  const on = !!c && !!o.speakers && !!o.captions
  const key = on ? [c.pid, c.id, c.start.toFixed(2), c.end.toFixed(2), c.listened, (c.wordsOrig ?? c.words).length > 0].join('|') : ''
  const body = (x: Clip) => ({ pid: x.pid, id: x.id, start: x.start, end: x.end })
  useEffect(() => {
    if (!c || !key || got[key]?.state === 'ready') return
    let off = false, t: ReturnType<typeof setTimeout>
    const ask = () => {
      api(Speakers, '/api/speakers', body(c)).then(r => {
        if (off) return
        setGot(m => ({ ...m, [key]: r }))
        if (r.state === 'working') t = setTimeout(ask, 1000)
      }).catch(() => { if (!off) t = setTimeout(ask, 5000) })
    }
    t = setTimeout(ask, 250)                 // a trim still going: wait for it
    return () => { off = true; clearTimeout(t) }
  }, [key])
  const r = key ? got[key] : undefined
  const clip = c ? `${c.pid}|${c.id}` : ''
  if (r?.state === 'ready') last.current = { clip, turns: r.turns as Turn[] }
  // a trim keeps showing who was found until the new answer is there, so the captions don't flash back to one colour
  const turns = !on ? null : last.current?.clip === clip ? last.current.turns : null
  async function setMain(who: number) {
    if (!c) return
    const n = await api(Speakers, '/api/speakers/main', { ...body(c), person: who })
    last.current = undefined
    setGot({ [key]: n })                     // everyone's turns changed: other clips are asked about again
  }
  return { turns, error: r?.state === 'error', note: !on || !r || r.state === 'ready' ? '' : r.state === 'working' ? `${r.step || 'Telling the voices apart'}…` : r.state === 'error' ? r.error
    : 'Waiting for the clip to be listened to…', setMain }
}
