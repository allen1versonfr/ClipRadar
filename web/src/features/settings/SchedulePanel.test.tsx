import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { SchedulePanel } from './SchedulePanel'
import { SECTIONS, matches } from './sections'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const plat = { on: true, times: ['18:30'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 3, gap_min: 120, who: 'clipradar' }
const rules = { agreed: 0, paused: false, keep_awake: true, missed: 'respread', discord: '', hands_free: 'off', platforms: { tiktok: plat, shorts: { ...plat, on: false } } }
const body = { rules, posts: [], now: new Date('2026-11-30T12:00:00').getTime() / 1000,
  free: { tiktok: [new Date('2026-11-30T18:30:00').getTime() / 1000], shorts: [] }, needs_you: 0, available: true, events: [], labels: {},
  autostart: { can: true, on: false } }

function server(calls: Array<[string, unknown]>) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const b = init?.body ? JSON.parse(String(init.body)) : undefined
    calls.push([path, b])
    if (path === '/api/schedule/rules') {
      const p = b.platforms ? { ...rules.platforms, tiktok: { ...plat, ...b.platforms.tiktok } } : rules.platforms
      if (b.discord === 'nope') return new Response(JSON.stringify({ error: "That isn't a Discord webhook link." }), { status: 409 })
      return new Response(JSON.stringify({ ...rules, ...b, platforms: p }), { status: 200 })
    }
    return new Response(JSON.stringify(body), { status: 200 })
  })
}

describe('Settings › Posting schedule (5.11.0)', () => {
  it('explains every setting that needs it, on hover', async () => {
    vi.stubGlobal('fetch', server([]))
    render(<ToastProvider><SchedulePanel /></ToastProvider>)
    await screen.findByTestId('sched-card-tiktok')
    const helps = [...document.querySelectorAll<HTMLElement>('.help-dot')].map(b => b.dataset.help)
    for (const h of ['Post at', 'At most a day', 'At least apart', 'Posts missed while Clip Radar was closed', 'Also tell me on Discord'])
      expect(helps).toContain(h)
    expect(screen.getByTestId('sched-free-tiktok').textContent).toBe('Next free times: today 6:30 PM')
    expect(screen.getByTestId('sched-free-shorts').textContent).toBe('Off: nothing new can be scheduled here.')
  })

  it('adds and removes times, and turns days off', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><SchedulePanel /></ToastProvider>)
    const card = await screen.findByTestId('sched-card-tiktok')
    fireEvent.click(within(card).getByTestId('sched-add-time-tiktok'))
    fireEvent.change(within(card).getByTestId('sched-time-input-tiktok'), { target: { value: '12:30' } })
    fireEvent.click(within(card).getByTestId('sched-time-ok-tiktok'))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/rules', { platforms: { tiktok: { times: ['12:30', '18:30'] } } }]))
    fireEvent.click(within(card).getByRole('button', { name: 'Remove 6:30 PM' }))
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/schedule/rules' && JSON.stringify(b).includes('"times":['))).toBe(true))
    fireEvent.click(within(card).getByRole('button', { name: 'Sunday' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/rules', { platforms: { tiktok: { days: [0, 1, 2, 3, 4, 5] } } }]))
  })

  it('offers Open Clip Radar when Windows starts, off, explained on hover', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><SchedulePanel /></ToastProvider>)
    const box = await screen.findByTestId('sched-autostart') as HTMLInputElement
    expect(box.checked).toBe(false)
    expect(document.getElementById(box.getAttribute('aria-describedby')!)!.textContent).toContain("doesn't wake the PC")
    fireEvent.click(box)
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/rules', { autostart: true }]))
  })

  it('schedules hands-free clips only once allowed, each choice explained on hover (5.12.0)', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><ConfirmProvider><SchedulePanel /></ConfirmProvider></ToastProvider>)
    const hf = await screen.findByTestId('sched-handsfree')
    expect(within(hf).getByRole('radio', { name: 'Off' }).getAttribute('aria-checked')).toBe('true')
    const hints = [...hf.querySelectorAll('.tip-bubble')].map(b => b.textContent)
    expect(hints).toHaveLength(4)
    expect(hints[1]).toContain('next free TikTok time')
    expect(hf.textContent).toContain('clips you rendered yourself')
    fireEvent.click(within(hf).getByRole('radio', { name: 'Both' }))
    expect((await screen.findByText(/even though Press Post for me is off/)).textContent).toContain("TikTok's terms")
    fireEvent.click(screen.getByTestId('confirm-yes'))
    fireEvent.click(await screen.findByRole('button', { name: 'Not now' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/rules', { hands_free: 'both', agree: true }]))
  })

  it('Who posts it: Clip Radar by default; the platform is new and explained (5.13.0)', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><ConfirmProvider><SchedulePanel /></ConfirmProvider></ToastProvider>)
    const who = await screen.findByTestId('sched-who-tiktok')
    expect(within(who).getByRole('radio', { name: 'Clip Radar' }).getAttribute('aria-checked')).toBe('true')
    const hints = [...who.querySelectorAll('.tip-bubble')].map(b => b.textContent)
    expect(hints[0]).toContain('Your PC has to be on')
    expect(hints[1]).toContain('New in 5.13')
    expect(hints[1]).toContain('up to 10 days ahead')
    expect(hints[1]).toContain('Clip Radar posts it itself instead')
    fireEvent.click(within(who).getByRole('radio', { name: 'TikTok (new)' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/rules', { platforms: { tiktok: { who: 'native' } } }]))
  })

  it('is found by the words people look for it by', () => {
    const s = SECTIONS.find(x => x.id === 'schedule')!
    expect(s.group).toBe('Posting')
    expect(matches(s, 'posting times')).toBe(true)
    expect(matches(s, 'when to post')).toBe(true)
  })
})
