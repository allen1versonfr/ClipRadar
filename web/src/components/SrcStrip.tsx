import { fmtTime } from '../features/exports/renderStatus'

/** 5.35.0: where in the video a clip came from, as a tick on a thin strip under its source (Exports, Schedule): the
 *  same strip Export VOD and Segments draw. Nothing when the video's length isn't known (a stream still being
 *  recorded, or a clip exported before 5.35.0), rather than a guess. */
export function SrcStrip({ at, len }: { at?: number | null | undefined; len?: number | null | undefined }) {
  if (at == null || !len || len <= 0 || at < 0) return null
  const f = Math.min(1, at / len)
  const label = `At ${fmtTime(at)} of ${fmtTime(len)}`
  return (
    <span className="src-strip" role="img" aria-label={label} title={label} data-testid="src-strip">
      <i style={{ left: `${(f * 100).toFixed(2)}%` }} />
    </span>
  )
}
