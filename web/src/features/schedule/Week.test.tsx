import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ScheduleView } from './ScheduleView'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const at = (local: string) => new Date(`${local}:00`).getTime() / 1000
const P = (id: string, local: string, o: Record<string, unknown> = {}) => ({ id, item: id, platform: 'tiktok', local, at: at(local), state: 'scheduled', by: 'you',
  tries: [], title: `Clip ${id}`, thumb: '', source_title: 'Raid night', item_status: 'done', ...o })
const plat = { on: true, times: ['12:30', '18:30'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 3, gap_min: 120 }
const free = { tiktok: [at('2026-12-01T12:30'), at('2026-12-05T18:30')], shorts: [at('2026-12-02T17:00')] }
const base = { rules: { agreed: 1, paused: false, keep_awake: true, missed: 'respread', discord: '', platforms: { tiktok: plat, shorts: plat } },
  now: at('2026-11-30T12:00'), free: { tiktok: free.tiktok.slice(0, 1), shorts: [] }, free_week: free, missed: null, needs_you: 0, paused: false, available: true,
  events: [], labels: {}, posts: [P('a', '2026-11-30T18:30'), P('b', '2026-12-01T18:30'), P('h', '2026-12-02T18:30', { state: 'handed' }), P('far', '2026-12-20T18:30')] }

function show(body: Record<string, unknown> = {}, refuse = '') {
  const calls: Array<[string, unknown]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    if (refuse && path === '/api/schedule/move') return new Response(JSON.stringify({ error: refuse }), { status: 400 })
    return new Response(JSON.stringify(path === '/api/schedule' || path.startsWith('/api/schedule?') ? { ...base, ...body } : { ok: true }), { status: 200 })
  }))
  render(<ToastProvider><ConfirmProvider><ScheduleView /></ConfirmProvider></ToastProvider>)
  return calls
}
const post = (id: string) => screen.getAllByTestId('sched-row').find(r => r.dataset.id === id)!
const dt = () => ({ dataTransfer: { setData: () => {}, effectAllowed: '', dropEffect: '' } })

describe('Schedule as a week (6.23.0)', () => {
  it('has seven days from today, each with its posts and free times in order', async () => {
    show()
    await screen.findByTestId('sched-week')
    const days = screen.getAllByTestId('wk-day')
    expect(days.map(d => d.querySelector('h2')!.textContent)).toEqual(['Today 30', 'Tue 1', 'Wed 2', 'Thu 3', 'Fri 4', 'Sat 5', 'Sun 6'])
    expect(days[1]!.textContent).toMatch(/12:30 PM.*free.*6:30 PM.*Clip b/)
    expect(screen.getAllByTestId('wk-free')).toHaveLength(3)
    expect(screen.queryByTestId('sched-detail')).toBeNull()               // the days have the width until a post is picked
    fireEvent.click(screen.getByText('1 more after this week'))
    expect(screen.queryByTestId('sched-week')).toBeNull()                 // in the list, with the later ones open
    expect(screen.getAllByTestId('sched-row').map(r => r.dataset.id)).toContain('far')
  })

  it('moves a post dropped on a free time, with Undo', async () => {
    const calls = show()
    await screen.findByTestId('sched-week')
    fireEvent.dragStart(post('a'), dt())
    const slot = screen.getAllByTestId('wk-free').find(f => f.dataset.at === '2026-12-05T18:30')!
    fireEvent.dragOver(slot, dt())
    fireEvent.drop(slot, dt())
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/move', { post: 'a', at: '2026-12-05T18:30', force: false }]))
    fireEvent.click(await screen.findByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/move', { post: 'a', at: '2026-11-30T18:30', force: true }]))
  })

  it('keeps the time when dropped on another day, says why one is refused, and never on the other platform\'s time', async () => {
    const calls = show({}, 'That day is full.')
    await screen.findByTestId('sched-week')
    fireEvent.dragStart(post('a'), dt())
    const shorts = screen.getAllByTestId('wk-free').find(f => f.dataset.at === '2026-12-02T17:00')!
    expect(shorts.className).not.toContain('fits')
    fireEvent.drop(screen.getAllByTestId('wk-day')[3]!, dt())
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/move', { post: 'a', at: '2026-12-03T18:30', force: false }]))
    expect(await screen.findByText(/That day is full\./)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Pick a time' }))
    expect(await screen.findByTestId('move-dialog')).toBeTruthy()
  })

  it("doesn't let a post in TikTok's own schedule be dragged", async () => {
    show()
    await screen.findByTestId('sched-week')
    expect(post('a').getAttribute('draggable')).toBe('true')
    expect(post('h').getAttribute('draggable')).toBe('false')
  })

  it('works from the keyboard: arrows by post and by day, Escape closes the panel', async () => {
    show()
    await screen.findByTestId('sched-week')
    const list = screen.getByTestId('sched-list'), on = () => screen.getAllByTestId('sched-row').find(r => r.getAttribute('aria-selected') === 'true')?.dataset.id
    fireEvent.keyDown(list, { key: 'ArrowDown' })
    expect(on()).toBe('a')
    fireEvent.keyDown(list, { key: 'ArrowRight' })
    expect(on()).toBe('b')
    fireEvent.keyDown(list, { key: 'ArrowLeft' })
    expect(on()).toBe('a')
    expect(screen.getByTestId('sched-detail')).toBeTruthy()
    fireEvent.keyDown(list, { key: 'Escape' })
    expect(on()).toBeUndefined()
    await waitFor(() => expect(screen.queryByTestId('sched-detail')).toBeNull())    // 6.43.0: after it has slid away
  })

  it('puts what needs you in one line at the top, with the button that fixes it', async () => {
    show({ needs_you: 1, posts: [...base.posts, P('n', '2026-11-30T09:00', { state: 'needs', why: "You're signed out of TikTok." })] })
    const needs = await screen.findByTestId('sched-needs')
    expect(needs.textContent).toContain("You're signed out of TikTok.")
    expect(within(needs).getByRole('button', { name: 'Sign in to TikTok' })).toBeTruthy()
  })
})
