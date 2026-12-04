import { Tip } from './Tip'

/** 5.30.0: every score list in the app offers the same steps, 50 to 90 in fives (engine.SCORE_STEPS on the server). */
export const SCORE_STEPS = [50, 55, 60, 65, 70, 75, 80, 85, 90] as const

/** A saved score as one of the steps (0 stays 0, "any"). Older saved values, like 40, go to the nearest step, as the
 *  server does (engine.score_floor), so the list always shows what's really used. */
export function snapScore(v: number | string | null | undefined): number {
  const n = Number(v) || 0
  if (n <= 0) return 0
  return Math.min(90, Math.max(50, Math.round(n / 5) * 5))
}

const NOTE: Record<number, string> = { 50: ' (clear moments)', 75: ' (strong only)' }

export const MIN_SCORE_TIP = 'Moments are scored 0 to 100 on how much they stand out in this stream (chat, laughter, '
  + 'loudness). Ones scored under this are passed on, not clipped. 50 lets through every clear moment; 75 and up only '
  + 'the strongest. Any clips them all.'

/** The "Lowest score" list: Any, then 50 to 90 in fives. */
export function MinScoreSelect({ value, onChange, label = 'Lowest score a moment needs to be clipped', any = 'Any', prefix = '', testId }: {
  value: number | string; onChange: (v: number) => void; label?: string; any?: string; prefix?: string; testId?: string
}) {
  return (
    <Tip text={MIN_SCORE_TIP} wide>
      <select className="input" aria-label={label} value={String(snapScore(value))} data-testid={testId}
              onChange={e => onChange(Number(e.target.value))}>
        <option value="0">{any}</option>
        {SCORE_STEPS.map(v => <option key={v} value={String(v)}>{prefix}{v}{prefix ? '+' : NOTE[v] ?? ''}</option>)}
      </select>
    </Tip>
  )
}
