import { useCallback, useState } from 'react'
import { getPref, setPref } from '../../prefs'

/** The compilation being put together. Kept, so it's still there after looking for more clips in History, or tomorrow. */
export type Draft = { moments: number[]; name: string; order: string; shape: string; /** 'mute', 'bleep' or 'off'; '' until you pick one */ censor?: string; /** started from Best of last month */ best?: boolean }
const EMPTY: Draft = { moments: [], name: '', order: 'picked', shape: '' }
const KEY = 'compilationDraft'

export function useDraft(): [Draft, (patch: (d: Draft) => Partial<Draft>) => void] {
  const [d, setD] = useState<Draft>(() => ({ ...EMPTY, ...getPref<Partial<Draft>>(KEY, {}) }))
  const change = useCallback((patch: (d: Draft) => Partial<Draft>) => setD(x => {
    const next = { ...x, ...patch(x) }
    setPref(KEY, next)
    return next
  }), [])
  return [d, change]
}

/** `list` with the item at `from` put where `to` is. */
export function moved<T>(list: T[], from: number, to: number): T[] {
  const out = [...list]
  const [x] = out.splice(from, 1)
  if (x !== undefined) out.splice(Math.max(0, Math.min(out.length, to)), 0, x)
  return out
}

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
