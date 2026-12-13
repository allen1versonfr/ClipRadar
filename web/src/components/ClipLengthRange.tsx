import { useRef, useState, type PointerEvent } from 'react'
import { Help } from './Tip'

const MIN = 3
const MAX = 300

type Bounds = { min_len?: number | undefined; max_len?: number | undefined }
type Range = [number, number]

export function lengthRange(fixed: number, bounds: Bounds = {}, defaults: Range = [15, 120]): Range {
  const min = Math.min(MAX, Math.max(MIN, Math.round(fixed || bounds.min_len || defaults[0])))
  const max = Math.min(MAX, Math.max(min, Math.round(fixed || bounds.max_len || defaults[1])))
  return [min, max]
}

export function presetLengthRange(preset: string): Range {
  if (preset === 'podcasts') return [30, 150]
  if (preset === 'interviews') return [30, 120]
  return [preset === 'irl' ? 20 : 15, 120]
}

function duration(seconds: number) {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return m ? (s ? m + ' min ' + s + ' s' : m + ' min') : s + ' s'
}

export function ClipLengthRange({ value, onChange, disabled, commitOnly }: {
  value: Range; onChange: (range: Range) => void | Promise<void>; disabled?: boolean; commitOnly?: boolean
}) {
  const [draft, setDraft] = useState<Range>()
  const submitted = useRef<Range>(undefined)
  const track = useRef<HTMLDivElement>(null)
  const inputs = useRef<(HTMLInputElement | null)[]>([])
  const drag = useRef<{ initial: Range; next: Range; handle: number | undefined }>(undefined)
  const [min, max] = draft ?? value
  const pos = (seconds: number) => ((seconds - MIN) / (MAX - MIN) * 100) + '%'
  function update(next: Range) {
    if (commitOnly) setDraft(next)
    else onChange(next)
  }
  async function save(next: Range) {
    if (submitted.current === next) return
    submitted.current = next
    try {
      await onChange(next)
    } finally {
      setDraft(current => current === next ? undefined : current)
    }
  }

  function commit() {
    if (draft && !drag.current) void save(draft)
  }

  function move(e: PointerEvent<HTMLDivElement>) {
    const state = drag.current
    const rect = track.current?.getBoundingClientRect()
    if (!state || !rect?.width || !e.currentTarget.hasPointerCapture(e.pointerId)) return
    const [low, high] = state.initial
    const position = MIN + (e.clientX - rect.left) / rect.width * (MAX - MIN)
    const seconds = Math.round(Math.max(MIN, Math.min(MAX, position)))
    if (state.handle == null) {
      if (low === high && seconds === low) return
      state.handle = position < (low + high) / 2 ? 0 : 1
      inputs.current[state.handle]?.focus({ preventScroll: true })
    }
    state.next = state.handle === 0 ? [Math.min(seconds, high), high] : [low, Math.max(seconds, low)]
    setDraft(state.next)
  }

  function start(e: PointerEvent<HTMLDivElement>) {
    if (disabled || !e.isPrimary || e.button !== 0) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    const initial: Range = [min, max]
    drag.current = { initial, next: initial, handle: undefined }
    move(e)
  }

  function finish(e: PointerEvent<HTMLDivElement>) {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return
    move(e)
    const state = drag.current
    drag.current = undefined
    if (!state) return
    if (state.next[0] === state.initial[0] && state.next[1] === state.initial[1]) setDraft(undefined)
    else void save(state.next)
  }

  function cancelDrag() {
    if (!drag.current) return
    drag.current = undefined
    setDraft(undefined)
  }
  return (
    <div className="fld clip-length" role="group" aria-label="Clip length" aria-disabled={disabled}>
      <span className="th-help">Clip length<Help label="Clip length" text="Set the shortest and longest clip to suggest. Clip Radar finds the best cut in that range. Bring both handles together for one length." /></span>
      <div className="clip-length-slider" data-equal={min === max} onPointerDown={start} onPointerMove={move}
           onPointerUp={finish} onLostPointerCapture={cancelDrag} onKeyUp={commit} onBlur={commit}>
        <input type="range" ref={el => { inputs.current[0] = el }} min={MIN} max={MAX} value={min} disabled={disabled}
               aria-label="Minimum clip length" aria-valuetext={duration(min)}
               onChange={e => update([Math.min(e.target.valueAsNumber, max), max])} />
        <input type="range" ref={el => { inputs.current[1] = el }} min={MIN} max={MAX} value={max} disabled={disabled}
               aria-label="Maximum clip length" aria-valuetext={duration(max)}
               onChange={e => update([min, Math.max(e.target.valueAsNumber, min)])} />
        <div ref={track} className="clip-length-track" aria-hidden="true">
          <span className="clip-length-fill" style={{ left: pos(min), right: pos(MAX - max + MIN) }} />
          <span className="clip-length-thumb clip-length-min" style={{ left: pos(min) }} />
          <span className="clip-length-thumb clip-length-max" style={{ left: pos(max) }} />
        </div>
      </div>
      <span className="clip-length-values muted"><span>Min {duration(min)}</span><span>Max {duration(max)}</span></span>
    </div>
  )
}
