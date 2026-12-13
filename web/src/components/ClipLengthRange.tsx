import { useRef, useState } from 'react'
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
  const [min, max] = draft ?? value
  const pos = (seconds: number) => ((seconds - MIN) / (MAX - MIN) * 100) + '%'
  function update(next: Range) {
    if (commitOnly) setDraft(next)
    else onChange(next)
  }
  async function commit() {
    if (!draft || submitted.current === draft) return
    submitted.current = draft
    try {
      await onChange(draft)
    } finally {
      setDraft(current => current === draft ? undefined : current)
    }
  }
  return (
    <div className="fld clip-length" role="group" aria-label="Clip length" aria-disabled={disabled}>
      <span className="th-help">Clip length<Help label="Clip length" text="Set the shortest and longest clip to suggest. Clip Radar finds the best cut in that range. Bring both handles together for one length." /></span>
      <div className="clip-length-slider" onPointerUp={commit} onKeyUp={commit} onBlur={commit}>
        <div className="clip-length-track" aria-hidden="true"><span style={{ left: pos(min), right: 'calc(100% - ' + pos(max) + ')' }} /></div>
        <input type="range" min={MIN} max={MAX} value={min} disabled={disabled} aria-label="Minimum clip length"
               aria-valuetext={duration(min)} onChange={e => update([Math.min(e.target.valueAsNumber, max), max])} />
        <input type="range" min={MIN} max={MAX} value={max} disabled={disabled} aria-label="Maximum clip length"
               aria-valuetext={duration(max)} onChange={e => update([min, Math.max(e.target.valueAsNumber, min)])} />
      </div>
      <span className="clip-length-values muted"><span>Min {duration(min)}</span><span>Max {duration(max)}</span></span>
    </div>
  )
}
