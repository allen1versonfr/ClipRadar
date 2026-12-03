import { useEffect } from 'react'
import type { LiveAlert } from '../../api/schemas'
import { useToast } from '../../components/Toasts'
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
      toast(`${a.name} is live on ${a.platform === 'youtube' ? 'YouTube' : 'Twitch'}${a.test ? ' (a test)' : '. Clip Radar is clipping it.'}`, '',
        a.test ? [] : [{ label: 'Open Home', fn: () => { location.hash = '#home' } }])
    }
  }, [alerts, toast])
}
