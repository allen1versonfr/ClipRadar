import { useCallback, useEffect, useRef, useState } from 'react'

export type Loaded<T> = { state: 'loading'; data?: T | undefined } | { state: 'error'; error: string; data?: T | undefined } | { state: 'done'; data: T }

/** Load once for each key, and again on reload(). An answer that arrives after a newer request was made is dropped,
 *  so typing fast in the search box never shows an older search's rows. What was shown stays while the next answer
 *  comes (data on the loading state), so the list doesn't blink empty on every keystroke. */
export function useLoad<T>(load: () => Promise<T>, key: string, enabled = true): Loaded<T> & { reload: () => void } {
  const [s, setS] = useState<Loaded<T>>({ state: 'loading' })
  const seq = useRef(0)
  const loadRef = useRef(load)
  loadRef.current = load
  const run = useCallback(() => {
    const mine = ++seq.current
    setS(prev => ({ state: 'loading', data: prev.data }))
    loadRef.current()
      .then(data => { if (mine === seq.current) setS({ state: 'done', data }) })
      .catch((e: unknown) => {
        if (mine === seq.current) setS(prev => ({ state: 'error', error: e instanceof Error ? e.message : String(e), data: prev.data }))
      })
  }, [])
  useEffect(() => { if (enabled) run() }, [key, enabled, run])
  return { ...s, reload: run }
}
