import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ScheduleView } from './ScheduleView'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const NOW = new Date('2026-11-30T12:00:00').getTime() / 1000
const at = (local: string) => new Date(`${local}:00`).getTime() / 1000
const P = (o: Record<string, unknown>) => ({ id: 'p_a', item: 'a', platform: 'tiktok', local: '2026-11-30T18:30', at: at('2026-11-30T18:30'),
  state: 'scheduled', by: 'you', tries: [], title: 'Rage quit', thumb: '', source_title: 'Raid night', ...o })
const rules = { agreed: 1, paused: false, keep_awake: true, missed: 'respread', discord: '',
  platforms: { tiktok: { on: true, times: ['12:30', '18:30'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 3, gap_min: 120 },
               shorts: { on: false, times: [], days: [0, 1, 2, 3, 4, 5, 6], per_day: 2, gap_min: 60 } } }
const base = { rules, now: NOW, free: { tiktok: [at('2026-12-01T12:30')], shorts: [] }, missed: null, needs_you: 0, paused: false,
  available: true, events: [], labels: {},
  posts: [P({}), P({ id: 'p_b', item: 'b', title: 'Jump scare', platform: 'shorts', local: '2026-11-30T21:00', at: at('2026-11-30T21:00') }),
          P({ id: 'p_c', item: 'c', title: 'Callout', local: '2026-12-01T18:30', at: at('2026-12-01T18:30') })] }

function server(calls: Array<[string, unknown]>, body: Record<string, unknown> = base) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    return new Response(JSON.stringify(path.startsWith('/api/schedule') && !init?.body ? body : { ok: true }), { status: 200 })
  })
}
const show = (select?: string) => render(<ToastProvider><ConfirmProvider><ScheduleView select={select} /></ConfirmProvider></ToastProvider>)

describe('Schedule (5.11.0)', () => {
  it('lists posts by day, the next one with its sign-in check, and free times as dashed rows', async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    const rows = await screen.findAllByTestId('sched-row')
    expect(rows.map(r => r.dataset.id)).toEqual(['p_a', 'p_b', 'p_c'])
    expect(within(rows[0]!).getByText('Next · in 6 h 30 min')).toBeTruthy()
    expect(within(rows[0]!).getByText('Sign-in check at 6:20 PM')).toBeTruthy()
    expect(screen.getByText('Today')).toBeTruthy()
    expect(screen.getByText('Tomorrow')).toBeTruthy()
    expect(screen.getByText(/Free\. Schedule all fills it/)).toBeTruthy()
    expect(screen.getByTestId('sched-summary').textContent).toBe('3 posts scheduled · next: TikTok today 6:30 PM')
    expect(screen.getByTestId('sched-rules').textContent).toContain('12:30 PM, 6:30 PM · every day · up to 3 a day, 2 h apart')
    expect(screen.getByTestId('sched-rules').textContent).toContain('Shorts off')
  })

  it('puts posts that need you first, with why and the fix, and explains Pause posting', async () => {
    vi.stubGlobal('fetch', server([], { ...base, needs_you: 1, posts: [...base.posts, P({ id: 'p_n', item: 'n', title: 'Lag', state: 'needs',
      why: "You're signed out of TikTok.", local: '2026-11-30T09:00', at: at('2026-11-30T09:00') })] }))
    show()
    const needs = await screen.findByTestId('sched-needs')
    expect(within(needs).getByText("You're signed out of TikTok.")).toBeTruthy()
    expect(within(screen.getByTestId('sched-detail')).getByRole('button', { name: 'Sign in to TikTok' })).toBeTruthy()
    expect(screen.getByTestId('sched-summary').textContent).toBe('1 post needs you · 3 scheduled')
    expect(screen.getByTestId('sched-detail').textContent).toContain('Was due')        // the one that needs you is selected
    const pause = screen.getByTestId('sched-pause')
    expect(document.getElementById(pause.getAttribute('aria-describedby')!)!.textContent).toContain('Stops every scheduled post')
  })

  it('says what was missed while closed, and where it went', async () => {
    vi.stubGlobal('fetch', server([], { ...base, missed: { count: 1, from: ['2026-11-29T18:30'], to: ['2026-12-01T12:30'] } }))
    show()
    const n = await screen.findByTestId('sched-missed')
    expect(n.textContent).toContain('1 post was missed while Clip Radar was closed (yesterday 6:30 PM)')
    expect(n.textContent).toContain("It's moved to tomorrow 12:30 PM")
  })

  it('moves through posts with the arrow keys, and Delete unschedules with Undo', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show()
    await screen.findAllByTestId('sched-row')
    const list = screen.getByTestId('sched-list')
    fireEvent.keyDown(list, { key: 'ArrowDown' })
    expect(screen.getAllByTestId('sched-row')[1]!.getAttribute('aria-selected')).toBe('true')
    fireEvent.keyDown(list, { key: 'Delete' })
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/schedule/remove' && (b as { post: string }).post === 'p_b')).toBe(true))
    fireEvent.click(await screen.findByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/schedule/add' && (b as { at: string }).at === '2026-11-30T21:00')).toBe(true))
  })

  it('says how far ahead the posts reach; 6.0.0: an old hands-free post shows, with no hands-free setting or held list', async () => {
    vi.stubGlobal('fetch', server([], { ...base, rules: { ...rules, hands_free: 'both' }, reach: { tiktok: '2026-12-01T18:30' },
      held: [{ item: 'h1', title: 'Spicy one', why: 'Held for review: Hate slur (xx)', t: 1, auto: true }],
      posts: [P({ by: 'hands_free' })] }))
    show()
    expect((await screen.findByTestId('sched-reach')).textContent).toBe('Scheduled up to TikTok tomorrow 6:30 PM')
    expect(screen.queryByTestId('sched-hf')).toBeNull()
    expect(screen.queryByTestId('sched-held')).toBeNull()
    expect(screen.getByTestId('sched-state').textContent).toContain('Scheduled on its own')
    expect(screen.getByTestId('sched-rules').textContent).not.toMatch(/hands-free/i)
  })

  it('a post handed to TikTok: says TikTok posts it, offers only Forget it here, which says it stays in TikTok Studio (5.13.0)', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...base, posts: [P({ state: 'handed' })] }))
    show()
    const d = await screen.findByTestId('sched-detail')
    expect(within(d).getByTestId('sched-handed').textContent).toContain("Clip Radar won't post it itself")
    expect(within(d).queryByTestId('sched-post-now')).toBeNull()
    expect(within(d).queryByTestId('sched-move')).toBeNull()
    fireEvent.click(within(d).getByTestId('sched-forget'))
    expect((await screen.findByText(/still posts it at its time unless you delete or change it there/)).textContent).toContain('TikTok Studio')
    fireEvent.click(screen.getByTestId('confirm-yes'))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/remove', { post: 'p_a', forget: true }]))
  })

  it('a post going to TikTok\u2019s own schedule says so; one it refused says Clip Radar posts it (5.13.0)', async () => {
    const native = { ...rules, platforms: { ...rules.platforms, tiktok: { ...rules.platforms.tiktok, who: 'native' } } }
    vi.stubGlobal('fetch', server([], { ...base, rules: native, posts: [P({}), P({ id: 'p_r', item: 'r', native_why: 'it showed 18:35 instead of 18:30',
      local: '2026-11-30T21:00', at: at('2026-11-30T21:00') })] }))
    show()
    expect((await screen.findByTestId('sched-native-hint')).textContent).toContain("TikTok's own schedule")
    expect(screen.getByTestId('sched-rules').textContent).toContain('TikTok posts them')
    fireEvent.click(screen.getAllByTestId('sched-row')[1]!)
    expect((await screen.findByTestId('sched-fallback')).textContent).toContain('Clip Radar posts it itself at the time')
  })

  it('is empty with the steps to start', async () => {
    vi.stubGlobal('fetch', server([], { ...base, posts: [] }))
    show()
    expect((await screen.findByTestId('sched-empty')).textContent).toContain('Pick your posting times')
  })

  it('6.7.2: a post whose moment is posted already says so, the warning apart from the note', async () => {
    vi.stubGlobal('fetch', server([], { ...base, posts: [P({ already: { warn: 'Posted on this account on 3 Dec, 41k views', note: 'Posted on YouTube on 2 Dec, 2.1k views' } }),
      ...base.posts.slice(1)] }))
    show('p_a')
    const warn = await screen.findByTestId('sched-posted')
    expect(warn.textContent).toContain('Posted on this account on 3 Dec, 41k views')
    expect(warn.className).toContain('warn-tx')
    expect(screen.getByTestId('sched-posted-note').textContent).toBe('Posted on YouTube on 2 Dec, 2.1k views')
    fireEvent.click(screen.getAllByTestId('sched-row')[1]!)
    await waitFor(() => expect(screen.queryByTestId('sched-posted')).toBeNull())
  })
  it("6.9.0: a post of a streamer who declined, or with no agreement covering it, warns in its row, with why on hover", async () => {
    vi.stubGlobal('fetch', server([], { ...base, posts: [P({ already: { warn: '', note: '', perm_warn: 'You marked jason as declined.' } }), ...base.posts.slice(1)] }))
    show('p_a')
    const w = await screen.findByTestId('sched-perm')
    expect(w.textContent).toContain('You marked jason as declined.')
    expect(w.className).toContain('warn-tx')
    expect(within(w).getByLabelText('What this does')).toBeTruthy()
  })
})
