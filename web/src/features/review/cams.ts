import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { CamsView, FramingFixed, type CamSeg, type Clip } from '../../api/schemas'
import type { RenderOpts } from '../../prefs'
import { layoutOf } from './draw'

// Layout › Facecam › Follow by itself (6.16.0): the boxes Clip Radar found over a clip (src/framecams.py), the same ones
// the export uses, for the preview and the Layout tab, and your corrections to them.

export const CAM_LAYOUTS = ['split', 'cam', 'square_cam']
/** This clip's facecam boxes are found by Clip Radar, not only drawn (render.cam_track). */
export const followsCams = (o: RenderOpts) => o.cam_track === 'auto' && CAM_LAYOUTS.includes(layoutOf(o))
const picksFace = (o: RenderOpts) => layoutOf(o) === 'full' && o.track !== 'off'

export type Fix = { do: 'move' | 'remove' | 'add' | 'change' | 'drop' | 'follow' | 'unfollow' | 'reset' | 'learn'; [k: string]: unknown }
/** What was found, in the video's own seconds: a trim keeps showing it while the new one is worked out. */
export interface Cams { segs: CamSeg[]; reason: string; fixed: number; follow: Array<{ t: number; x: number; y: number }>; available: boolean }

/** The boxes at a second of the video: the last change before it. Null when nothing was found. */
export function camsAt(segs: CamSeg[] | null | undefined, t: number): CamSeg | null {
  if (!segs?.length) return null
  let at = segs[0]!
  for (const s of segs) { if (s.t <= t + 1e-3) at = s; else break }
  return at
}
/** The boxes of a stretch where they are at a second of it: one that glides after its face moves in straight lines between
 *  its places, as the render's crop does (framecams.glide). */
export function boxesAt(seg: CamSeg, t: number): number[][] {
  return seg.rects.map((r, i) => {
    const m = seg.moves?.[i]
    if (!m?.length) return r
    const k = m.findIndex(p => p[0]! > t), [, x, y] = k < 0 ? m.at(-1)! : m[k]!
    if (k <= 0) return [x!, y!, r[2]!, r[3]!]
    const [t0, x0, y0] = m[k - 1]!, f = (t - t0!) / (m[k]![0]! - t0!)
    return [x0! + (x! - x0!) * f, y0! + (y! - y0!) * f, r[2]!, r[3]!]
  })
}
/** While a clip's own boxes are being looked for (6.40.3): the ones nearest to it in time that are known, from the clips
 *  looked at already. A streamer's camera is mostly where it just was; the box drawn in Layout often isn't on it, so the
 *  first moments of a clip showed the wrong part of the picture. Not a box added by hand: that's for its own clip. */
export function nearbyCams(known: Array<CamSeg[]>, start: number): CamSeg[] | null {
  let best: CamSeg | null = null, far = Infinity
  for (const segs of known) {
    if (!segs.length) continue
    const seg = segs[0]!.t > start ? segs[0]! : camsAt(segs, start)!, d = Math.abs(seg.t - start)
    if (d < far && seg.src.some(s => !s.startsWith('added'))) { best = seg; far = d }
  }
  if (!best) return null
  const keep = best.src.map((s, i) => (s.startsWith('added') ? -1 : i)).filter(i => i >= 0)
  return [{ ...best, moves: undefined, t: start, rects: keep.map(i => best.rects[i]!), faces: keep.map(i => best.faces[i] ?? null), src: keep.map(i => best.src[i]!) }]
}
/** The most facecams at once: captions keep one place through the clip (render.build_filter). */
export const mostCams = (segs: CamSeg[] | null | undefined) => Math.max(0, ...(segs ?? []).map(s => s.rects.length))
/** The settings with these boxes in place of the drawn ones. */
export const withCams = (o: RenderOpts, rects: number[][]): RenderOpts => (rects.length ? { ...o, cam: rects[0]!, cams: rects.slice(1) } : o)

export const holds = (box: number[], f: number[] | null | undefined) =>
  !!f && f[0]! >= box[0]! && f[0]! <= box[0]! + box[2]! && f[1]! >= box[1]! && f[1]! <= box[1]! + box[3]!
/** The correction that a box dragged in the picker is: of a box you added, or of the camera it's around. Around another of
 *  the cameras found, it's that one's (6.41.0: it was kept for the one selected, and then put on it in every clip). */
export function moveFix(seg: CamSeg, i: number, box: number[]): Fix | null {
  const added = /^added:(\d+)$/.exec(seg.src[i] ?? '')
  if (added) return { do: 'change', i: Number(added[1]), box }
  const face = holds(box, seg.faces[i]) ? seg.faces[i] : seg.faces.find(f => holds(box, f)) ?? seg.faces[i]
  return face ? { do: 'move', face, box } : null
}
export function removeFix(seg: CamSeg, i: number): Fix | null {
  const added = /^added:(\d+)$/.exec(seg.src[i] ?? '')
  if (added) return { do: 'drop', i: Number(added[1]) }
  const face = seg.faces[i]
  return face ? { do: 'remove', face } : null
}

const clipKey = (c: Clip, o: RenderOpts) => `${c.pid}|${c.id}|${followsCams(o) ? 'cams' : 'face'}`
const keyFor = (c: Clip, o: RenderOpts, ver: number) => JSON.stringify([c.pid, c.start.toFixed(2), c.end.toFixed(2),
  ...(followsCams(o) ? [layoutOf(o), o.aspect, o.cam_height] : ['face']), ver])

/** The boxes over the clip on screen. loading: being looked for; ver goes up with each correction. The clip after it is
 *  looked at too once this one is done, so its boxes are there when you get to it. early (6.68.1): the Layout tab is open
 *  on a layout without a facecam, so the boxes are looked for now and are there when one with a facecam is picked. */
export function useCams(c: Clip | undefined, next: Clip | undefined, o: RenderOpts, onError: (m: string) => void, early = false) {
  const [found, setFound] = useState<Record<string, { key: string; cams: Cams | null }>>({})
  const [ver, setVer] = useState(0)
  const busy = useRef('')                                  // the look that's running, and the newest one asked for meanwhile
  const waiting = useRef<[Clip, string, RenderOpts] | null>(null)
  const wants = followsCams(o) || picksFace(o)
  const key = c && wants ? keyFor(c, o, ver) : ''
  const have = c ? found[clipKey(c, o)] : undefined
  const done = !!key && have?.key === key
  const soon = { ...o, layout: o.aspect === '16:9' ? 'cam' : 'split' } as RenderOpts
  const soonKey = c && early && !followsCams(o) && followsCams(soon) && (!key || done) ? keyFor(c, soon, ver) : ''
  const nextKey = next && done && followsCams(o) ? keyFor(next, o, ver) : ''

  // One at a time: a browser opens six connections to the app, and a look takes seconds. A few trims in a row filled them
  // all, and your edits (Undo all edits too) weren't saved until the looks were done.
  const look = (x: Clip, k: string, opts = o) => {
    if (busy.current) { waiting.current = busy.current === k ? null : [x, k, opts]; return }
    busy.current = k
    api(CamsView, '/api/framing/cams', { pid: x.pid, start: x.start, end: x.end, opts })
      .then(r => ({ segs: r.cams.map(s => ({ ...s, t: s.t + x.start, moves: s.moves?.map(m => m.map(([t, bx, by]) => [t! + x.start, bx!, by!])) })), reason: r.reason, fixed: r.fixes.boxes, follow: r.fixes.follow, available: r.available }))
      .catch(() => null)              // the drawn boxes are shown, as they'd be rendered
      .then(cams => {
        busy.current = ''
        setFound(m => ({ ...m, [clipKey(x, opts)]: { key: k, cams } }))
        const w = waiting.current
        waiting.current = null
        if (w) look(...w)
      })
  }
  useEffect(() => {
    if (!c || !key || done) return
    const t = setTimeout(() => look(c, key), have ? 350 : 60)       // a trim or a drag still going: wait for it
    return () => clearTimeout(t)
  }, [key, done])
  useEffect(() => {
    if (!c || !soonKey || found[clipKey(c, soon)]?.key === soonKey) return
    const t = setTimeout(() => look(c, soonKey, soon), 60)
    return () => clearTimeout(t)
  }, [soonKey])
  useEffect(() => {
    if (!next || !nextKey || found[clipKey(next, o)]?.key === nextKey) return
    const t = setTimeout(() => look(next, nextKey), 1200)
    return () => clearTimeout(t)
  }, [nextKey])

  /** Send a correction. show: the boxes as they are after it, so nothing jumps while the clip is worked out again. */
  async function fix(f: Fix, show?: (segs: CamSeg[]) => CamSeg[]) {
    if (!c) return
    const k = clipKey(c, o), was = found[k]
    if (show && was?.cams) setFound(m => ({ ...m, [k]: { ...was, cams: { ...was.cams!, segs: show(was.cams!.segs) } } }))
    try {
      await api(FramingFixed, '/api/framing/fix', { pid: c.pid, start: c.start, end: c.end, fix: f })
    } catch (e) {
      if (was) setFound(m => ({ ...m, [k]: was }))
      onError(e instanceof Error ? e.message : String(e))
      return
    }
    if (f.do !== 'learn') setVer(v => v + 1)
  }
  // what the preview draws: this clip's boxes, or until they're found the nearest known ones
  const near = useMemo(() => (c && followsCams(o) && !have
    ? nearbyCams(Object.entries(found).filter(([k, f]) => k.startsWith(`${c.pid}|`) && f.cams).map(([, f]) => f.cams!.segs), c.start) : null),
  [c?.pid, c?.start, !!have, found, followsCams(o)])
  const cams = wants ? have?.cams ?? null : null, loading = !!key && !done
  /** nothing to show yet: the drawn box may be from another video, so it isn't shown as this clip's (6.68.1) */
  const looking = followsCams(o) && loading && !cams && !near
  return { cams, near, loading, looking, ver, fix }
}
