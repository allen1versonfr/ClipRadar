import { readFileSync } from 'node:fs'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ScheduleView } from './ScheduleView'

// 6.12.1: Schedule's best posting times (Phase 6's best_times), in its summary and its time picker

// these are about the list; the picture views have their own tests
beforeEach(() => localStorage.setItem('vc_scheduleView', '"list"'))
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const NOW = new Date('2026-11-30T12:00:00').getTime() / 1000
const at = (local: string) => new Date(`${local}:00`).getTime() / 1000
const P = (o: Record<string, unknown>) => ({ id: 'p_a', item: 'a', platform: 'tiktok', local: '2026-11-30T18:30', at: at('2026-11-30T18:30'),
  state: 'scheduled', by: 'you', tries: [], title: 'Rage quit', thumb: '', source_title: 'Raid night', ...o })
const plat = { on: true, times: ['12:30', '18:30'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 3, gap_min: 120 }
const sched = { rules: { agreed: 1, paused: false, keep_awake: true, missed: 'respread', discord: '', platforms: { tiktok: plat, shorts: plat } },
  now: NOW, free: { tiktok: [at('2026-11-30T18:30'), at('2026-11-30T23:30')], shorts: [] }, missed: null, needs_you: 0, paused: false,
  available: true, events: [], labels: {},
  posts: [P({}), P({ id: 'p_b', item: 'b', title: 'Jump scare', platform: 'shorts', local: '2026-11-30T21:00', at: at('2026-11-30T21:00') })] }
const hours = Array.from({ length: 24 }, (_, hour) => ({ hour, n: 5, pct: 50 }))
const TT = { basis: 'yours', n: 354, tz: 'GMT Standard Time', hours, windows: [{ start: 22, end: 1, pct: 70, n: 111, sure: 'clear' }] }
const YT = { basis: 'yours', n: 48, tz: 'GMT Standard Time', hours, windows: [{ start: 21, end: 0, pct: 91, n: 15, sure: 'early' }] }
const FEW = { basis: 'not_enough', n: 12, tz: 'GMT Standard Time', hours, windows: [] }
const BEST = { later: false, tiktok: TT, shorts: YT }

/** The app's server: Schedule, its best times (or a stand-in answer, a status, or never), and every POST. */
function server(calls: Array<[string, unknown]>, best: unknown = BEST, status = 200) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    if (path === '/api/schedule/best_times') {
      if (best === 'never') return new Promise<Response>(() => {})
      return new Response(JSON.stringify(status === 200 ? best : { error: 'The ledger is busy' }), { status })
    }
    return new Response(JSON.stringify(path.startsWith('/api/schedule') && !init?.body ? sched : { ok: true }), { status: 200 })
  })
}
const show = () => render(<ToastProvider><ConfirmProvider><ScheduleView /></ConfirmProvider></ToastProvider>)
const line = (p: string) => screen.getAllByTestId('best-line').find(l => l.dataset.platform === p)!

describe('Schedule › When your posts did best (6.12.1)', () => {
  it('says each platform\u2019s best times in plain words, with how sure, and a hover on where they come from', async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    await waitFor(() => expect(screen.getAllByTestId('best-line')).toHaveLength(2))
    expect(line('tiktok').textContent).toBe('TikTok: best 10 PM–1 AM clear pattern')
    expect(line('shorts').textContent).toBe('Shorts: best 9 PM–midnight early sign')
    expect(within(line('tiktok')).getByText('clear pattern').getAttribute('title')).toContain('At least 15 posts on each side')
    const help = within(screen.getByTestId('sched-best')).getByRole('button', { name: 'What this does' })
    const tip = document.getElementById(help.closest('[aria-describedby]')?.getAttribute('aria-describedby') ?? '')
      ?? document.getElementById(help.getAttribute('aria-describedby') ?? '')
    expect(tip?.textContent).toContain('on this PC\u2019s clock (GMT Standard Time)')
    expect(tip?.textContent).toContain('Early sign: Fewer posts')
    expect(screen.getByTestId('sched-best').textContent).not.toContain('\u2014')
  })

  it('shows only the platform picked at the top', async () => {
    localStorage.setItem('vc_schedulePlatform', JSON.stringify('shorts'))
    vi.stubGlobal('fetch', server([]))
    show()
    await waitFor(() => expect(screen.getAllByTestId('best-line').map(l => l.dataset.platform)).toEqual(['shorts']))
  })

  it('not enough posts yet: says how many of 20, and the picker offers no slot', async () => {
    vi.stubGlobal('fetch', server([], { later: false, tiktok: FEW, shorts: { ...FEW, n: 48 } }))
    show()
    await waitFor(() => expect(line('tiktok').textContent).toBe('TikTok: not enough posts yet (12 of 20)'))
    expect(line('shorts').textContent).toBe('Shorts: no time of day stands out yet')
    fireEvent.click(await screen.findByTestId('sched-move'))
    expect(screen.getByTestId('move-best-line').textContent).toBe('Not enough posts yet (12 of 20).')
    expect(screen.queryByTestId('move-next-best')).toBeNull()
    expect(screen.queryByTestId('best-strip')).toBeNull()
  })

  it('loading, then an error with Try again that loads them', async () => {
    let fail = true
    const calls: Array<[string, unknown]> = []
    const ok = server(calls), bad = server(calls, BEST, 500)
    vi.stubGlobal('fetch', vi.fn((p: string, i?: RequestInit) => (p === '/api/schedule/best_times' && fail ? bad(p, i) : ok(p, i))))
    show()
    expect((await screen.findByTestId('best-error')).textContent).toContain('The ledger is busy')
    fail = false
    fireEvent.click(screen.getByTestId('best-retry'))
    await waitFor(() => expect(screen.getAllByTestId('best-line')).toHaveLength(2))
    expect(screen.queryByTestId('best-error')).toBeNull()
  })

  it('shows Loading while the answer is on its way', async () => {
    vi.stubGlobal('fetch', server([], 'never'))
    show()
    expect((await screen.findByTestId('best-loading')).textContent).toBe('Loading…')
  })

  it('while clipping or rendering with nothing kept: says they\u2019re worked out after', async () => {
    vi.stubGlobal('fetch', server([], { later: true, tiktok: null, shorts: YT }))
    show()
    await waitFor(() => expect(line('tiktok').textContent).toBe('TikTok: worked out once clipping and rendering finish'))
    expect(line('shorts').dataset.kind).toBe('best')
  })

  it('the time picker marks the best hours and a click picks the next best slot, saved with Use this time', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show()
    await waitFor(() => expect(screen.getAllByTestId('best-line')).toHaveLength(2))
    fireEvent.click(await screen.findByTestId('sched-move'))
    const dlg = screen.getByTestId('move-dialog')
    const on = [...within(dlg).getByTestId('best-strip').querySelectorAll('i.on')].map(i => Number((i as HTMLElement).dataset.hour))
    expect(on).toEqual([0, 22, 23])
    expect(within(dlg).getByTestId('best-strip').querySelector('i.cur')?.getAttribute('data-hour')).toBe('18')
    expect(within(dlg).getByTestId('move-best-line').textContent).toBe('Your posts did best 10 PM–1 AM (clear pattern). The time picked isn\u2019t a best hour.')
    // the free time at 11:30 PM is inside the window, so it's the next best slot, and its chip says so
    expect(within(dlg).getByRole('button', { name: /Mon 11:30 PM · best hour/ })).toBeTruthy()
    expect(within(dlg).getByTestId('move-next-best').textContent).toBe('Next best time: today 11:30 PM')
    fireEvent.click(within(dlg).getByTestId('move-next-best'))
    expect((within(dlg).getByTestId('move-at') as HTMLInputElement).value).toBe('2026-11-30T23:30')
    expect(within(dlg).getByTestId('move-best-line').textContent).toContain('The time picked is a best hour.')
    fireEvent.click(within(dlg).getByTestId('move-ok'))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/move', { post: 'p_a', at: '2026-11-30T23:30', force: false }]))
  })

  it('works from the keyboard: M opens the picker, its slot is a real button, the hover is focusable, Escape closes', async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    await waitFor(() => expect(screen.getAllByTestId('best-line')).toHaveLength(2))
    const help = within(screen.getByTestId('sched-best')).getByRole('button', { name: 'What this does' })
    expect(help.tabIndex).toBe(0)
    fireEvent.keyDown(screen.getByTestId('sched-list'), { key: 'm' })
    const dlg = await screen.findByTestId('move-dialog')
    expect(document.activeElement).toBe(within(dlg).getByTestId('move-at'))
    const next = within(dlg).getByTestId('move-next-best')
    expect(next.tagName).toBe('BUTTON')
    expect(next.tabIndex).toBe(0)
    expect(within(dlg).getByTestId('best-strip').getAttribute('aria-hidden')).toBe('true')   // the words say the same
    fireEvent.keyDown(next, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByTestId('move-dialog')).toBeNull())
  })

  it('fits a phone: lines wrap whole, the strip shrinks to fit, the hover has a 44 px target on touch', () => {
    const css = readFileSync('src/styles/app.css', 'utf8')        // vitest runs from web/
    expect(css).toMatch(/\.sched-sum \{[^}]*flex-wrap: wrap/)
    expect(css).toMatch(/\.sched-best > span \{[^}]*min-width: 0;[^}]*overflow-wrap: anywhere/)
    expect(css).toMatch(/\.best-strip \.cells \{[^}]*repeat\(24, minmax\(0, 1fr\)\)/)
    expect(css).toMatch(/\.modal \{[^}]*width: min\(440px, 100%\)/)
    expect(css).toMatch(/@media \(pointer: coarse\) \{[^@]*\.help-dot \{ width: 44px; height: 44px/)
  })
})
