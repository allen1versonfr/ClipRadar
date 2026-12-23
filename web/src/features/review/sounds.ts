import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { type Clip, type Cue, SoundPlan } from '../../api/schemas'
import type { RenderOpts } from '../../prefs'

// Moments › Sounds (6.28.0): the sound effects on a clip, the same ones the export mixes in (src/sfx.py), and the preview
// playing them as the video goes past.

export const soundsOn = (o: RenderOpts) => o.sfx === 'auto' || o.sfx === 'manual'
/** The clip's sounds in order, with one added, changed or taken off. */
export const withCue = (cues: Cue[], i: number | null, cue: Cue | null): Cue[] =>
  [...cues.filter((_, j) => j !== i), ...(cue ? [{ ...cue, t: Math.round(cue.t * 100) / 100 }] : [])].sort((a, b) => a.t - b.t).slice(0, 40)
/** The sounds the video has just gone past, from `was` to `now` (seconds of the video). A jump (a seek, a new clip) plays none. */
export const passed = (cues: Cue[], was: number, now: number): Cue[] =>
  (now > was && now - was < 0.6 ? cues.filter(c => c.t > was && c.t <= now) : [])

/** This clip's sounds: yours when you've changed them, else (By itself) the ones found for it. null: still looking. */
export function useCues(c: Clip | undefined, o: RenderOpts): { cues: Cue[] | null; own: boolean } {
  const [found, setFound] = useState<Record<string, Cue[]>>({})
  const own = Array.isArray(c?.sfx)
  const key = c && o.sfx === 'auto' && !own ? [c.pid, c.id, c.start.toFixed(2), c.end.toFixed(2), String(o.sfx_amount), c.listened, c.words.length].join('|') : ''
  useEffect(() => {
    if (!c || !key || key in found) return
    let off = false
    const t = setTimeout(() => {
      api(SoundPlan, '/api/sfx/plan', { pid: c.pid, id: c.id, start: c.start, end: c.end, amount: o.sfx_amount })
        .then(r => r.cues, () => [] as Cue[]).then(cues => { if (!off) setFound(m => ({ ...m, [key]: cues })) })
    }, 200)
    return () => { off = true; clearTimeout(t) }
  }, [key, key in found])      // the key holds everything the answer depends on
  if (!c || !soundsOn(o)) return { cues: [], own }
  if (own) return { cues: (c.sfx as Cue[]).filter(x => x.t >= c.start && x.t < c.end), own }
  return { cues: o.sfx === 'manual' ? [] : found[key] ?? null, own }
}

/** Plays a sound in the preview. One audio context for the page, made on the first play (a browser wants a click first). */
let ctx: AudioContext | null = null
const loaded = new Map<string, Promise<AudioBuffer | null>>()
const playing = new Set<AudioBufferSourceNode>()
function load(key: string): Promise<AudioBuffer | null> {
  let p = loaded.get(key)
  if (!p) {
    p = fetch(`/api/sfx/sound?key=${encodeURIComponent(key)}`).then(r => (r.ok ? r.arrayBuffer() : Promise.reject(new Error('gone'))))
      .then(b => ctx!.decodeAudioData(b)).catch(() => { loaded.delete(key); return null })
    loaded.set(key, p)
  }
  return p
}
export function playSound(key: string, volume: number, rate = 1): Promise<void> {
  try { ctx ??= new AudioContext() } catch { return Promise.resolve() }
  void ctx.resume()
  const asked = ctx.currentTime
  return load(key).then(buf => {
    if (!buf || !ctx || ctx.currentTime - asked > 1.5) return        // it took too long to arrive: late is worse than not at all
    const src = ctx.createBufferSource(), g = ctx.createGain()
    src.buffer = buf; src.playbackRate.value = rate; g.gain.value = volume
    src.connect(g).connect(ctx.destination)
    playing.add(src); src.onended = () => { playing.delete(src) }
    src.start()
  })
}
export function hushSounds() { for (const s of playing) { try { s.stop() } catch { /* over already */ } } playing.clear() }

/** The clip's sounds, heard as the preview plays past them, as loud as the player is set. */
export function usePlayCues(cues: Cue[] | null, volume: number, video: () => HTMLVideoElement | null, level: () => number) {
  const now = useRef({ cues, volume, level })
  now.current = { cues, volume, level }
  const any = !!cues?.length
  useEffect(() => {
    if (!any) return
    let raf = 0, was = -1
    const tick = () => {
      raf = requestAnimationFrame(tick)
      const v = video()
      if (!v || v.paused || v.seeking) { if (was >= 0) hushSounds(); was = -1; return }
      const t = v.currentTime
      if (was < 0) {
        // starting right on a sound (the clip's first moment, or Jump to it) plays it too
        was = t - 0.03
        try { ctx ??= new AudioContext() } catch { return }
        now.current.cues?.forEach(c => { void load(c.s) })           // fetched before they're needed
      }
      const { cues: cs, volume: vol, level: lv } = now.current
      if (t < was || t - was >= 0.6) hushSounds()
      for (const c of passed(cs ?? [], was, t)) { const l = lv(); if (l > 0) void playSound(c.s, l * vol / 100, v.playbackRate) }
      was = t
    }
    raf = requestAnimationFrame(tick)
    return () => { cancelAnimationFrame(raf); hushSounds() }
  }, [any, video])
}
