import { useEffect, useRef } from 'react'
import { api } from '../../api/client'
import { Schedule } from '../../api/schemas'
import { useToast } from '../../components/Toasts'

/** 5.11.0: a scheduled post that needs you, or went out, as a toast on any screen. Asks only while something is
 *  scheduled (on), every 10 s, for what happened since the last answer. */
export function useScheduleEvents(on: boolean) {
  const toast = useToast()
  const since = useRef<number | null>(null)
  useEffect(() => {
    if (!on) return
    let stop = false
    async function look() {
      try {
        const d = await api(Schedule, `/api/schedule?since=${since.current ?? 0}`)
        if (since.current !== null && !stop) {
          for (const e of d.events) {
            if (e.kind === 'needs') toast(e.text, 'err', [{ label: 'Open Schedule', fn: () => { location.hash = `#schedule/${e.post ?? ''}` } }])
            else if (e.kind === 'posted' && document.hasFocus()) toast(e.text)
          }
        }
        since.current = Math.max(since.current ?? 0, d.now, ...d.events.map(e => e.t))
      } catch { /* the next look tries again */ }
    }
    void look()
    const t = setInterval(() => { if (!document.hidden) void look() }, 10_000)
    return () => { stop = true; clearInterval(t) }
  }, [on, toast])
}
