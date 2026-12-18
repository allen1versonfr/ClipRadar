import { readFileSync } from 'node:fs'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { QueueItem, Schedule } from '../../api/schemas'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { SchedBox } from './SchedBox'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const NOW = new Date('2026-11-30T12:00:00').getTime() / 1000
const at = (local: string) => new Date(`${local}:00`).getTime() / 1000
const plat = { on: true, times: ['21:00'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 3, gap_min: 120 }
const sched = { rules: { agreed: 0, paused: false, keep_awake: true, missed: 'respread', discord: '', platforms: { tiktok: plat, shorts: plat } },
  posts: [], now: NOW, free: { tiktok: [at('2026-11-30T21:00')], shorts: [at('2026-12-01T21:00')] }, missed: null, needs_you: 0, paused: false,
  available: true, events: [], labels: {}, autostart: { can: true, on: false } } as unknown as Schedule
const q = { id: 'a', status: 'done', platform: 'tiktok', title: 'Viewer won the bet', views: [], history: [] } as unknown as QueueItem
const show = (o: Partial<QueueItem> = {}, s: Schedule = sched) =>
  render(<ToastProvider><ConfirmProvider><SchedBox q={{ ...q, ...o } as QueueItem} sched={s} onChanged={async () => {}} /></ConfirmProvider></ToastProvider>)

describe('Exports › Schedule box (5.11.0)', () => {
  it('explains TikTok, Shorts and Both on hover, and says the times it would take', () => {
    localStorage.setItem('vc_scheduleWhere', JSON.stringify('both'))
    show()
    const hints = [...document.querySelectorAll('.sched-box .tip-bubble')].map(b => b.textContent)
    expect(hints[0]).toContain('next free TikTok time')
    expect(hints[1]).toContain('as a Short')
    expect(screen.getByTestId('sched-next').textContent).toBe('TikTok today 9:00 PM · Shorts tomorrow 9:00 PM')
  })

  it('asks once that Clip Radar may post for you, then schedules', async () => {
    const calls: Array<[string, unknown]> = []
    let n = 0
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, JSON.parse(String(init?.body ?? '{}'))])
      if (path === '/api/schedule/add' && n++ === 0) return new Response(JSON.stringify({ error: 'agree_first' }), { status: 409 })
      return new Response(JSON.stringify({ scheduled: [{ id: 'p', item: 'a', platform: 'tiktok', local: '2026-11-30T21:00', at: 1 }], skipped: [] }), { status: 200 })
    }))
    show()
    fireEvent.click(screen.getByTestId('sched-add'))
    expect((await screen.findByText(/even though Press Post for me is off/)).textContent).toContain("TikTok's terms don't allow automated posting")
    fireEvent.click(screen.getByTestId('confirm-yes'))
    // then whether Clip Radar should open when Windows starts, so posts after a restart still go out
    expect((await screen.findByText(/opens by itself in the notification area/)).textContent).toContain('power cut')
    fireEvent.click(screen.getByRole('button', { name: 'Open it when Windows starts' }))
    await waitFor(() => expect(calls.at(-1)).toEqual(['/api/schedule/add', { item: 'a', where: 'tiktok', agree: true, autostart: true }]))
  })

  it('"Not now" leaves Windows alone', async () => {
    const calls: Array<[string, unknown]> = []
    let n = 0
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, JSON.parse(String(init?.body ?? '{}'))])
      if (path === '/api/schedule/add' && n++ === 0) return new Response(JSON.stringify({ error: 'agree_first' }), { status: 409 })
      return new Response(JSON.stringify({ scheduled: [], skipped: [] }), { status: 200 })
    }))
    show()
    fireEvent.click(screen.getByTestId('sched-add'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    fireEvent.click(await screen.findByRole('button', { name: 'Not now' }))
    await waitFor(() => expect(calls.at(-1)).toEqual(['/api/schedule/add', { item: 'a', where: 'tiktok', agree: true }]))
  })

  it("is off for a platform that isn't on a schedule, and says where to turn it on", () => {
    show({}, { ...sched, rules: { ...sched.rules, platforms: { ...sched.rules.platforms, tiktok: { ...plat, on: false } } } } as Schedule)
    expect((screen.getByTestId('sched-add') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText(/Turn on Post on a schedule for TikTok/)).toBeTruthy()
  })

  it("says the preset's length rule and offers Schedule anyway", () => {
    show({ warning: 'TikTok allows up to 0:30; this clip is 0:44. Trim it, or pick another preset.' })
    expect(screen.getByTestId('sched-add').textContent).toBe('Schedule anyway')
  })

  it('shows what is scheduled, with Unschedule and See in Schedule', () => {
    show({}, { ...sched, posts: [{ id: 'p_1', item: 'a', platform: 'tiktok', local: '2026-11-30T21:00', at: 1, state: 'scheduled', by: 'you', tries: [],
      title: '', thumb: '', source_title: '', item_status: 'done', checked: 0, recheck: 0, retry_why: '' }] } as unknown as Schedule)
    expect(screen.getByTestId('sched-mine').textContent).toContain('TikTok today 9:00 PM')
    expect(screen.getByRole('link', { name: 'See in Schedule' }).getAttribute('href')).toBe('#schedule/p_1')
  })

  it('6.0.0: says nothing about hands-free scheduling, even for an old clip that has its record', () => {
    show({ auto_log: [{ t: 1, event: 'render_done', step: 'schedule_post', outcome: 'held', why: 'Held for review: Hate slur (xx)', ms: 0 }] } as Partial<QueueItem>)
    expect(screen.queryByTestId('sched-held-why')).toBeNull()
  })

  it("isn't offered for the 16:9 YouTube edit", () => {
    show({ platform: 'youtube' })
    expect(screen.queryByTestId('sched-box')).toBeNull()
  })
})

// 6.12.2: Pick a time… gets the best posting times Schedule's Move… got in 6.12.1, for the platform being scheduled
describe('Exports › Pick a time… with the best times (6.12.2)', () => {
  const hours = Array.from({ length: 24 }, (_, hour) => ({ hour, n: 5, pct: 50 }))
  const TT = { basis: 'yours', n: 354, tz: 'GMT Standard Time', hours, windows: [{ start: 22, end: 1, pct: 70, n: 111, sure: 'clear' }] }
  const YT = { basis: 'yours', n: 48, tz: 'GMT Standard Time', hours, windows: [{ start: 20, end: 23, pct: 91, n: 15, sure: 'early' }] }
  const FEW = { basis: 'not_enough', n: 12, tz: 'GMT Standard Time', hours, windows: [] }
  /** the app's server: the best times (or never an answer, or an error) and every POST */
  function server(calls: Array<[string, unknown]>, best: unknown = { later: false, tiktok: TT, shorts: YT }, status = 200) {
    return vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      if (path === '/api/schedule/best_times') {
        if (best === 'never') return new Promise<Response>(() => {})
        return new Response(JSON.stringify(status === 200 ? best : { error: 'busy' }), { status })
      }
      return new Response(JSON.stringify({ scheduled: [{ id: 'p', item: 'a', platform: 'tiktok', local: '2026-11-30T22:00', at: 1 }], skipped: [] }), { status: 200 })
    })
  }
  const asks = (calls: Array<[string, unknown]>) => calls.filter(c => c[0] === '/api/schedule/best_times').length
  const agreed = { ...sched, rules: { ...sched.rules, agreed: 1 } } as unknown as Schedule

  it('marks the best hours for the platform scheduled, and Next best time picks the slot, saved with Use this time', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show({}, agreed)
    fireEvent.click(screen.getByTestId('sched-pick'))
    const dlg = screen.getByTestId('move-dialog')
    expect(within(dlg).getByRole('heading').textContent).toBe('Pick a time')
    await waitFor(() => expect(within(dlg).getByTestId('best-strip')).toBeTruthy())
    const on = [...within(dlg).getByTestId('best-strip').querySelectorAll('i.on')].map(i => Number((i as HTMLElement).dataset.hour))
    expect(on).toEqual([0, 22, 23])
    expect(within(dlg).getByTestId('best-strip').querySelector('i.cur')?.getAttribute('data-hour')).toBe('21')
    expect(within(dlg).getByTestId('move-best').textContent).toContain('Best hours on TikTok')
    expect(within(dlg).getByTestId('move-best-line').textContent).toBe('Your posts did best 10 PM–1 AM (clear pattern). The time picked isn\u2019t a best hour.')
    expect(within(dlg).getByText('(clear pattern)').getAttribute('title')).toContain('At least 15 posts on each side')
    // the only free time (9 PM) is outside the window: the next whole hour inside it, today 10 PM
    expect(within(dlg).getByTestId('move-next-best').textContent).toBe('Next best time: today 10:00 PM')
    fireEvent.click(within(dlg).getByTestId('move-next-best'))
    expect((within(dlg).getByTestId('move-at') as HTMLInputElement).value).toBe('2026-11-30T22:00')
    expect(within(dlg).getByTestId('move-best-line').textContent).toContain('The time picked is a best hour.')
    fireEvent.click(within(dlg).getByTestId('move-ok'))
    await waitFor(() => expect(calls).toContainEqual(['/api/schedule/add', { item: 'a', where: 'tiktok', at: '2026-11-30T22:00', force: false }]))
    expect(asks(calls)).toBe(1)
  })

  it('Shorts gets the Shorts times, and a free time inside them is marked and offered first', async () => {
    localStorage.setItem('vc_scheduleWhere', JSON.stringify('shorts'))
    vi.stubGlobal('fetch', server([]))
    show({}, agreed)
    fireEvent.click(screen.getByTestId('sched-pick'))
    const dlg = screen.getByTestId('move-dialog')
    await waitFor(() => expect(within(dlg).getByTestId('move-best-line').textContent).toContain('Your posts did best 8 PM–11 PM (early sign).'))
    expect(within(dlg).getByTestId('move-best').textContent).toContain('Best hours on YouTube Shorts')
    expect(within(dlg).getByRole('button', { name: /Tue 9:00 PM · best hour/ })).toBeTruthy()
    expect(within(dlg).getByTestId('move-next-best').textContent).toBe('Next best time: tomorrow 9:00 PM')
  })

  it('not enough posts yet: says how many of 20, with no strip and no slot', async () => {
    vi.stubGlobal('fetch', server([], { later: false, tiktok: FEW, shorts: YT }))
    show({}, agreed)
    fireEvent.click(screen.getByTestId('sched-pick'))
    const dlg = screen.getByTestId('move-dialog')
    await waitFor(() => expect(within(dlg).getByTestId('move-best-line').textContent).toBe('Not enough posts yet (12 of 20).'))
    expect(within(dlg).queryByTestId('best-strip')).toBeNull()
    expect(within(dlg).queryByTestId('move-next-best')).toBeNull()
  })

  it('while clipping or rendering with nothing kept: says they\u2019re worked out after', async () => {
    vi.stubGlobal('fetch', server([], { later: true, tiktok: null, shorts: null }))
    show({}, agreed)
    fireEvent.click(screen.getByTestId('sched-pick'))
    const dlg = screen.getByTestId('move-dialog')
    await waitFor(() => expect(within(dlg).getByTestId('move-best-line').textContent).toBe('Worked out once clipping and rendering finish.'))
    expect(within(dlg).queryByTestId('move-next-best')).toBeNull()
  })

  it('no answer yet, or an error: the picker works as before, without them', async () => {
    vi.stubGlobal('fetch', server([], 'never'))
    show({}, agreed)
    fireEvent.click(screen.getByTestId('sched-pick'))
    expect(screen.queryByTestId('move-best')).toBeNull()
    expect(screen.getByTestId('move-ok')).toBeTruthy()
    cleanup()
    vi.stubGlobal('fetch', server([], undefined, 500))
    show({}, agreed)
    fireEvent.click(screen.getByTestId('sched-pick'))
    await new Promise(r => setTimeout(r, 20))
    expect(screen.queryByTestId('move-best')).toBeNull()
  })

  it('asks only when the button is pointed at, focused or pressed, and once a minute at most', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show({}, agreed)
    expect(asks(calls)).toBe(0)                          // opening the panel asks nothing
    fireEvent.pointerEnter(screen.getByTestId('sched-pick'))
    fireEvent.focus(screen.getByTestId('sched-pick'))
    fireEvent.click(screen.getByTestId('sched-pick'))
    await waitFor(() => expect(screen.getByTestId('best-strip')).toBeTruthy())
    fireEvent.keyDown(screen.getByTestId('move-dialog'), { key: 'Escape' })
    fireEvent.click(screen.getByTestId('sched-pick'))
    expect(screen.getByTestId('best-strip')).toBeTruthy()  // the answer is kept: no gap while it's asked again
    expect(asks(calls)).toBe(1)
  })

  it('works from the keyboard: focus asks, the slot is a real button, the strip is hidden from readers, Escape closes', async () => {
    vi.stubGlobal('fetch', server([]))
    show({}, agreed)
    const pick = screen.getByTestId('sched-pick')
    pick.focus()
    fireEvent.click(pick)                                // Enter on a focused button is a click
    const dlg = screen.getByTestId('move-dialog')
    expect(document.activeElement).toBe(within(dlg).getByTestId('move-at'))
    const next = await within(dlg).findByTestId('move-next-best')
    expect(next.tagName).toBe('BUTTON')
    expect(next.tabIndex).toBe(0)
    expect(within(dlg).getByTestId('best-strip').getAttribute('aria-hidden')).toBe('true')
    fireEvent.keyDown(next, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByTestId('move-dialog')).toBeNull())
  })

  it('fits a phone: the same picker and styles as Schedule\u2019s (the strip shrinks, the dialog fits the width)', () => {
    const css = readFileSync('src/styles/app.css', 'utf8')        // vitest runs from web/
    expect(css).toMatch(/\.best-strip \.cells \{[^}]*repeat\(24, minmax\(0, 1fr\)\)/)
    expect(css).toMatch(/\.modal \{[^}]*width: min\(440px, 100%\)/)
    expect(css).toMatch(/\.chips \{[^}]*flex-wrap: wrap/)
  })
})
