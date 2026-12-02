import { useEffect, useState } from 'react'
import { checkSpelling, fixSpelling, loadFixes, type Fixes } from './spelling'

/** Under a title or post caption: the spelling it would fix ("dont → don't"), and Fix to make them. 5.16.0: besides
 *  Clip Radar's list it asks Windows' own spell checker (a moment after you stop typing), so any typo Windows has a
 *  close fix for shows here, not only the ~200 on the list. */
export function SpellHint({ text, onFix, disabled }: { text: string; onFix: (fixed: string) => void; disabled?: boolean }) {
  const [fixes, setFixes] = useState<Fixes>({})
  const [found, setFound] = useState<Fixes>({})
  useEffect(() => { let on = true; void loadFixes().then(f => { if (on) setFixes(f) }); return () => { on = false } }, [])
  useEffect(() => {
    if (disabled || !text.trim()) { setFound({}); return }
    let on = true
    const t = setTimeout(() => { void checkSpelling(text).then(f => { if (on) setFound(f) }) }, 400)
    return () => { on = false; clearTimeout(t) }
  }, [text, disabled])
  const [fixed, changes] = fixSpelling(text, { ...found, ...fixes })
  if (disabled || !changes.length) return null
  const shown = changes.slice(0, 4).map(([a, b]) => `${a} → ${b}`).join(', ') + (changes.length > 4 ? `, and ${changes.length - 4} more` : '')
  return (
    <span className="spell" role="status" data-testid="spell-hint">
      <span><b>Spelling</b> {shown}</span>
      <button type="button" className="btn sm" onClick={() => onFix(fixed)}>Fix spelling</button>
    </span>
  )
}
