import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import { SchedulePanel } from './SchedulePanel'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('6.23.0: Posting schedule asks again when its first answer is lost, and says why meanwhile', async () => {
  const plat = { on: false, times: [], days: [0], per_day: 3, gap_min: 120 }
  const body = { rules: { agreed: 0, paused: false, keep_awake: true, missed: 'respread', discord: '', platforms: { tiktok: plat, shorts: plat } },
    now: 1, free: { tiktok: [], shorts: [] }, missed: null, needs_you: 0, paused: false, available: true, events: [], labels: {}, posts: [], autostart: { can: true, on: false } }
  let n = 0
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    if (path === '/api/schedule' && n++ === 0) throw new TypeError('Failed to fetch')
    return new Response(JSON.stringify(path === '/api/schedule' ? body : {}), { status: 200 })
  }))
  render(<ToastProvider><SchedulePanel /></ToastProvider>)
  expect((await screen.findByText(/Trying again/)).textContent).toContain('Lost connection to Clip Radar')
  expect(await screen.findByTestId('sched-autostart', {}, { timeout: 4000 })).toBeTruthy()
})
