import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { LiveAlert } from '../../api/schemas'
import { ToastProvider } from '../../components/Toasts'
import { useLiveAlerts } from './useLiveAlerts'

function Shows({ alerts }: { alerts: LiveAlert[] }) { useLiveAlerts(alerts); return null }
const A = (id: string, name: string): LiveAlert => ({ id, target: 't1', name, platform: 'twitch', source: '', at: 1, test: false, text: '', live: '', bad: false })
afterEach(() => { cleanup(); localStorage.clear() })

describe('5.23.0: a target went live, said on every screen', () => {
  it('each alert once, with a way to Home, even after the window is opened again', () => {
    const { rerender } = render(<ToastProvider><Shows alerts={[A('t1:111', 'shroud')]} /></ToastProvider>)
    expect(screen.getByTestId('toasts').textContent).toContain('shroud is live on Twitch. Clip Radar is clipping it.')
    expect(screen.getByTestId('toast-action').textContent).toBe('Open Home')
    rerender(<ToastProvider><Shows alerts={[A('t1:111', 'shroud'), A('t2:5', 'pokimane')]} /></ToastProvider>)
    expect(screen.getByTestId('toasts').textContent.match(/shroud is live/g)).toHaveLength(1)
    expect(screen.getByTestId('toasts').textContent).toContain('pokimane is live')
    cleanup()
    render(<ToastProvider><Shows alerts={[A('t1:111', 'shroud')]} /></ToastProvider>)
    expect(screen.getByTestId('toasts').textContent).not.toContain('shroud')
  })
  it('6.28.0: a recording gone wrong is said as that, with a way to the recording', () => {
    render(<ToastProvider><Shows alerts={[{ ...A('rec:1', 'x'), text: "shroud's recording has stalled. No new video for 3 minutes.", live: 'L1', bad: true }]} /></ToastProvider>)
    const t = screen.getByTestId('toasts')
    expect(t.textContent).toContain('recording has stalled')
    expect(t.textContent).not.toContain('is live')
    expect(t.querySelector('.toast.err')).toBeTruthy()
    screen.getByTestId('toast-action').click()
    expect(location.hash).toBe('#review/live/L1')
  })
})
