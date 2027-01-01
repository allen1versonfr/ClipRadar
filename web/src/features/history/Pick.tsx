import { Help } from '../../components/Tip'

/** A filter that's one of a list, or Any. */
export function Pick({ label, value, onChange, options, testId, help }: {
  label: string; value: string; onChange: (v: string) => void; options: Array<[string, string]>; testId: string; help?: string
}) {
  return (
    <label className="hs-pick">
      <span className="th-help">{label}{help && <Help label={label} text={help} />}</span>
      <select className="input" value={value} onChange={e => onChange(e.target.value)} data-testid={testId}>
        <option value="">Any</option>
        {value && !options.some(([v]) => v === value) && <option value={value}>{value}</option>}
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  )
}
