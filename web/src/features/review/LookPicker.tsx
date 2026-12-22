import { Tip } from '../../components/Tip'
import { LOOK_OPTIONS, lookFilter } from './look'

/** Layout › Look as six small pictures of this clip, each in its look at full strength (6.22.0). Still pictures the
 *  window colours once, not frames of the playing video. */
export function LookPicker({ value, thumb, onChange }: { value: string; thumb: string; onChange: (v: string) => void }) {
  return (
    <div className="rv-looks" role="radiogroup" aria-label="Look">
      {LOOK_OPTIONS.map(([v, l, hint]) => (
        <Tip key={v} text={hint}>
          <button role="radio" aria-checked={value === v} className={value === v ? 'on' : ''} onClick={() => onChange(v)}>
            <span className="rv-look-pic">{thumb && <img src={thumb} alt="" style={{ filter: lookFilter({ look: v }) || undefined }} />}</span>{l}
          </button>
        </Tip>
      ))}
    </div>
  )
}
