import { useEffect, useRef } from 'react'
import type { Clip } from '../../api/schemas'
import { Tip } from '../../components/Tip'

export const SKIP_REASONS = [['boring', 'Not interesting'], ['cut', 'Bad cut'], ['context', 'Needs context'], ['duplicate', 'Duplicate'], ['noise', 'Just noise']] as const
const ASK_MS = 8000

/** Skip and Keep, one either side of the video (under it when the video is wide or the window narrow). After a skip, why
 *  is asked under Skip for a few seconds: optional, and it stays while you're on it. */
export function Gates({ kept, skipped, queued, status, onSkip, onKeep, why, onWhy, onWhyDone }: {
  kept: boolean; skipped: boolean
  /** the clip has a place in Exports, and how its render is doing */
  queued: boolean; status: string | undefined
  onSkip: () => void; onKeep: () => void
  /** the clip just skipped, while it's asked about */
  why: Clip | null; onWhy: (reason: string) => void; onWhyDone: () => void
}) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!why) return
    let t = 0
    const wait = () => { t = window.setTimeout(() => { if (box.current?.matches(':hover, :focus-within')) wait(); else onWhyDone() }, ASK_MS) }
    wait()
    return () => clearTimeout(t)
  }, [why, onWhyDone])
  const skip = kept && queued ? 'Remove from queue' : kept || skipped ? 'Move back to review' : 'Skip'
  const keep = !kept ? 'Keep' : !queued ? 'Render again' : status === 'error' ? 'Retry render' : status === 'done' ? 'Rendered' : 'In render queue'
  const button = (
    <button className="rv-gate keep" onClick={onKeep} disabled={kept && queued && status !== 'error'} data-testid="rv-keep"
            {...(kept ? {} : { 'aria-label': 'Keep and render', title: 'Keep and render (Enter)' })}>
      {keep}{!kept && <kbd aria-hidden="true">Enter</kbd>}</button>
  )
  return (
    <>
      <div className="rv-side skip">
        <button className="rv-gate" onClick={onSkip} disabled={kept && status === 'done'} data-testid="rv-skip" title={skip === 'Skip' ? 'Skip (X)' : undefined}>
          {skip}{skip === 'Skip' && <kbd aria-hidden="true">X</kbd>}</button>
        {why && (
          <div className="rv-why" ref={box} role="group" aria-label="Why did you skip it? (optional)" data-testid="rv-why">
            <small>Skipped. Why?</small>
            {SKIP_REASONS.map(([r, l]) => <button key={r} onClick={() => { onWhy(r); onWhyDone() }}>{l}</button>)}
          </div>
        )}
      </div>
      <div className="rv-side keep">
        {kept && !queued ? <Tip text="You kept this clip and it was taken off Exports since. Renders it again, with the settings you have now.">{button}</Tip> : button}
      </div>
    </>
  )
}
