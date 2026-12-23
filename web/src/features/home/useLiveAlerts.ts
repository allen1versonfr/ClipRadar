import { useEffect } from 'react'
import type { LiveAlert } from '../../api/schemas'
import { useToast } from '../../components/Toasts'
import { liveUrl } from '../../handoff'
import { getPref, setPref } from '../../prefs'

/** 5.23.0: a target went live: said once on whatever screen is open (Home › Targets › Alerts › In Clip Radar),
 *  with a button to Home, where its live clipping shows. Each alert once, even after the window is opened again. */
export function useLiveAlerts(alerts: LiveAlert[] | undefined) {
  const toast = useToast()
  useEffect(() => {
    if (!alerts?.length) return
    const seen = getPref<string[]>('liveAlertsSeen', [])
    const fresh = alerts.filter(a => !seen.includes(a.id))
    if (!fresh.length) return
    setPref('liveAlertsSeen', [...seen, ...fresh.map(a => a.id)].slice(-50))
    for (const a of fresh) {
      if (a.text) {                              // 6.28.0: about a recording: gone wrong, or fine again
        toast(a.text, a.bad ? 'err' : '', a.live ? [{ label: 'Open the recording', fn: () => { location.hash = liveUrl(a.live) } }] : [])
        continue
      }
      toast(`${a.name} is live on ${a.platform === 'youtube' ? 'YouTube' : 'Twitch'}${a.test ? ' (a test)' : '. Clip Radar is clipping it.'}`, '',
        a.test ? [] : [{ label: 'Open Home', fn: () => { location.hash = '#home' } }])
    }
  }, [alerts, toast])
}
