import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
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

  it("says a campaign's length rule and offers Schedule anyway", () => {
    show({ warning: 'This campaign wants clips under 0:30; this one lasts 0:44.' })
    expect(screen.getByTestId('sched-add').textContent).toBe('Schedule anyway')
  })

  it('shows what is scheduled, with Unschedule and See in Schedule', () => {
    show({}, { ...sched, posts: [{ id: 'p_1', item: 'a', platform: 'tiktok', local: '2026-11-30T21:00', at: 1, state: 'scheduled', by: 'you', tries: [],
      title: '', thumb: '', source_title: '', item_status: 'done', checked: 0, recheck: 0, retry_why: '' }] } as unknown as Schedule)
    expect(screen.getByTestId('sched-mine').textContent).toContain('TikTok today 9:00 PM')
    expect(screen.getByRole('link', { name: 'See in Schedule' }).getAttribute('href')).toBe('#schedule/p_1')
  })

  it('says why hands-free scheduling held a clip back (5.12.0)', () => {
    show({ auto_log: [{ t: 1, event: 'render_done', step: 'schedule_post', outcome: 'held', why: 'Held for review: Hate slur (xx)', ms: 0 }] } as Partial<QueueItem>)
    expect(screen.getByTestId('sched-held-why').textContent).toBe('Not scheduled on its own: Held for review: Hate slur (xx)')
  })

  it("isn't offered for the 16:9 YouTube edit", () => {
    show({ platform: 'youtube' })
    expect(screen.queryByTestId('sched-box')).toBeNull()
  })
})
