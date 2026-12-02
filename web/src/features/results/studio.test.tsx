import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PerfPost } from '../../api/schemas'
import { ToastProvider } from '../../components/Toasts'
import { ResultsView } from './ResultsView'
import { buildUp, logTicks, studioResult, whatWorked, whyExtra } from './results'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  history.replaceState(null, '', '#')
})

const post = (o: Record<string, unknown>) => PerfPost.parse({ key: 'tiktok:1', platform: 'tiktok', ...o })
const snaps = (v: number) => [{ m: '1h', views: v }, { m: '1d', views: v * 4 }]

describe('5.16.0: Results helpers', () => {
  it('builds the first-week curve from the middle of your posts, per platform, leaving older posts out', () => {
    const s = buildUp([post({ key: 'a', snaps: snaps(100) }), post({ key: 'b', snaps: snaps(300) }), post({ key: 'c', snaps: snaps(9e6), old: true }),
      post({ key: 'y', platform: 'youtube', snaps: snaps(5) })])
    expect(s).toEqual([{ platform: 'tiktok', pts: [{ m: '1h', views: 200, n: 2 }, { m: '1d', views: 800, n: 2 }] }])
  })
  it('says what did better only with 3 compared posts in a group, clearest first', () => {
    const ps = [10, 20, 30].map((pct, i) => post({ key: `l${i}`, pct, length: 15, title_kind: 'Your own' }))
      .concat([90, 80, 85].map((pct, i) => post({ key: `s${i}`, pct, length: 45, early: '1d' })))
    const rows = whatWorked(ps)
    expect(rows.map(r => [r.label, r.pct, r.n])).toEqual([['Length: 40 s and over', 85, 3], ['Title: Your own', 20, 3], ['Length: Under 20 s', 20, 3]])
    expect(rows[0]!.early).toBe(3)
  })
  it('log ticks, Studio results and the new reasons a link is needed', () => {
    expect(logTicks(84200)).toEqual([1, 10, 100, 1000, 10000, 100000])
    expect(studioResult({ linked: 2, offered: 0, added: 1, read: 40 }, 'TikTok Studio')).toBe('Read 40 posts: 2 links found, 1 older post added.')
    expect(studioResult({ linked: 0, offered: 0, added: 0, read: 0 }, 'TikTok Studio')).toMatch(/signed in/)
    expect(whyExtra('wrong_post', 'tiktok')).toMatch(/older post/)
    expect(whyExtra('by_hand', 'tiktok')).toBe('')
  })
})

const base = {
  enabled: true, posts: 1, checked: null, paused: {}, accounts: [],
  items: [{ key: 'tiktok:1', platform: 'tiktok', title: 'Early one', state: 'collecting', views: 900, milestone: '1d', pct: 70, early: '1d',
    snaps: [{ m: '1d', views: 900 }], posted_at: 1790000000, account: 'tiktok:A' }],
  needed: [], usual: [{ key: 'tiktok:A', platform: 'tiktok', views: 400, n: 3, at: '1d' }],
  progress: { week: 0, collecting: 1, min: 20, full: 100, eta: null, per_week: 4 },
}

describe('5.16.0: Results', () => {
  it('says something before a full week, marked early', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(base), { status: 200 })))
    render(<ToastProvider><ResultsView /></ToastProvider>)
    const row = (await screen.findAllByTestId('results-row'))[0]!
    expect(within(row).getByText('Better than 70%')).toBeTruthy()
    expect(within(row).getByText(/early, at 1 day/)).toBeTruthy()
    expect(screen.getByText(/early: views at 1 day/)).toBeTruthy()
  })
  it('has a Find links button for TikTok Studio and for YouTube Studio, and shows how it went', async () => {
    const calls: unknown[] = []
    let body: Record<string, unknown> = base
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/performance/studio') {
        calls.push(JSON.parse(String(init?.body)))
        body = { ...base, studio: { youtube: { running: false, result: { linked: 1, offered: 0, added: 4, read: 30 } } } }
        return new Response('{"ok":true}', { status: 200 })
      }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ResultsView /></ToastProvider>)
    expect(await screen.findByTestId('results-studio-tiktok')).toBeTruthy()
    fireEvent.click(screen.getByTestId('results-studio-youtube'))
    await waitFor(() => expect(calls).toEqual([{ platform: 'youtube' }]))
    expect(await screen.findByText('YouTube Studio: Read 30 posts: 1 link found, 4 older posts added.')).toBeTruthy()
  })
})
