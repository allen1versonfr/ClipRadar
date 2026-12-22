import { canvasScale } from '../../shell'
import { useEffect, useRef, useState } from 'react'
import type { Clip } from '../../api/schemas'
import { fmt, isGem, keyOf } from './model'
import { clipAt, heatLevel, markers, ownSpan, type Span } from './streamMap'

const accent = (el: Element) => getComputedStyle(el).getPropertyValue('--accent').trim() || '#2fe36f'
/** Where the hover label sits against the pointer: centred on it, but kept inside the bar at either end
 *  (it used to be cut in half there). */
export const tagShift = (x: number, w: number) => (x < 90 ? '0' : x > w - 90 ? '-100%' : '-50%')
const rgba = (hex: string, a: number) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})` }

/** The whole stream under the player: how hyped each moment was, and where the clips are. Click a clip to
 *  open it, anywhere else to preview that moment (the original page's timeline dock). */
export function Overview({ clips, curve, dur, cur, free, playhead, onClip, onPreview, span = ownSpan, live }: {
  clips: Clip[]; curve: number[]; dur: number; cur: string | undefined; free: boolean
  playhead: () => number | null; onClip: (c: Clip) => void; onPreview: (t: number) => void
  /** where a clip is in the stream; a live session also marks the live edge while it records */
  span?: Span; live?: { recording: boolean }
}) {
  const ref = useRef<HTMLCanvasElement>(null)
  const [hover, setHover] = useState<{ x: number; w: number; text: string } | null>(null)
  const args = useRef({ clips, curve, dur, cur, free, playhead, span, live })
  args.current = { clips, curve, dur, cur, free, playhead, span, live }
  const dirty = useRef(true)
  dirty.current = true                               // what's drawn changed: drawn on the next frame

  useEffect(() => {
    let raf = 0, last = -1
    const draw = () => {
      const el = ref.current
      if (!el) return
      const { clips, curve, dur, cur, free, playhead, span, live } = args.current
      const ph = playhead()
      const Wd = el.clientWidth, Ht = el.clientHeight
      if (!Wd || !Ht) return
      if (!dirty.current && (ph ?? -1) === last) return
      dirty.current = false; last = ph ?? -1
      const dpr = canvasScale()
      if (el.width !== Math.round(Wd * dpr) || el.height !== Math.round(Ht * dpr)) { el.width = Math.round(Wd * dpr); el.height = Math.round(Ht * dpr) }
      const g = el.getContext('2d')
      if (!g) return
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, Wd, Ht)
      const D = Math.max(1, dur), n = curve.length, base = Ht - 14, acc = accent(el)
      for (const c of clips) {                         // clip ranges
        const [sa, sb] = span(c), a = sa / D * Wd, b = Math.max(a + 2, sb / D * Wd), on = keyOf(c) === cur && !free
        g.fillStyle = on ? rgba(acc, 0.18) : c.state === 'kept' ? rgba(acc, 0.07) : c.state === 'skipped' ? 'rgba(255,255,255,.025)'
          : isGem(c) ? 'rgba(201,167,255,.10)' : 'rgba(255,255,255,.06)'
        g.fillRect(a, 0, b - a, base)
        if (on) { g.fillStyle = acc; g.fillRect(a, 0, b - a, 2) }
      }
      // the signal: the hottest moments brightest, in greys (green is for the selected and kept clips)
      const hi = Math.max(3, ...curve), bw = Wd / Math.max(1, n)
      for (let i = 0; i < n; i++) {
        const v = Math.max(0, curve[i]! / hi), h = Math.max(1, v * (base - 8)), lv = heatLevel(v)
        g.fillStyle = lv === 2 ? '#c3cfc8' : lv === 1 ? '#5f7268' : '#34423a'
        g.fillRect(i * bw, base - h, Math.max(1, bw - (bw > 3 ? 1 : 0)), h)
      }
      g.font = '600 10.5px Inter, system-ui, sans-serif'; g.textAlign = 'center'
      for (const { c, x, label } of markers(clips, cur, D, Wd, span, !!live)) {
        g.fillStyle = keyOf(c) === cur && !free ? '#f0f5f2' : c.state === 'kept' ? acc : c.state === 'skipped' ? '#4a584f' : isGem(c) ? '#c9a7ff' : '#9aa89f'
        g.fillText(label, x, Ht - 2)
      }
      if (ph != null) { g.fillStyle = '#f0f5f2'; g.fillRect(Math.round(ph / D * Wd) - 1, 0, 2, base) }
      if (live?.recording) { g.fillStyle = '#f2484d'; g.fillRect(Wd - 2, 0, 2, base) }      // the live edge
    }
    let t = 0
    // the playhead moves about four times a second; anything else is drawn on the next frame
    const tick = (now: number) => { raf = requestAnimationFrame(tick); if (dirty.current || now - t > 250) { t = now; draw() } }
    raf = requestAnimationFrame(tick)
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => { dirty.current = true })
    if (ref.current) ro?.observe(ref.current)
    return () => { cancelAnimationFrame(raf); ro?.disconnect() }
  }, [])
  const at = (e: React.MouseEvent) => {
    const r = e.currentTarget.getBoundingClientRect()
    return { x: e.clientX - r.left, w: r.width, t: (e.clientX - r.left) / Math.max(1, r.width) * dur }
  }
  return (
    <div className="rv-overview" data-testid="rv-overview">
      <span className="tnum muted small">0:00</span>
      <canvas ref={ref} aria-label="Hype across the stream" data-testid="rv-heat"
              title={live ? 'Whole stream so far. Click a moment to review it.' : 'The whole stream. Click a highlighted range to review it, or anywhere else to preview.'}
              onClick={e => { const { t } = at(e), hit = clipAt(clips, t, span); if (hit) onClip(hit); else onPreview(t) }}
              onMouseMove={e => { const { x, w, t } = at(e), hit = clipAt(clips, t, span); setHover({ x: x + e.currentTarget.offsetLeft, w: w + 2 * e.currentTarget.offsetLeft, text: hit ? `${fmt(t)}  ${hit.title || 'clip'}` : fmt(t) }) }}
              onMouseLeave={() => setHover(null)} />
      <span className="tnum muted small">{fmt(dur)}</span>
      {hover && <div className="rv-ov-tag tnum" style={{ left: hover.x, transform: `translateX(${tagShift(hover.x, hover.w)})` }}>{hover.text}</div>}
    </div>
  )
}
