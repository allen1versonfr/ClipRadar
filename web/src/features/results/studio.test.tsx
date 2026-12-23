import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PerfPost } from '../../api/schemas'
import { ToastProvider } from '../../components/Toasts'
import { WhatWorked } from './Charts'
import { ResultsView, oldWaiting } from './ResultsView'
import { buildUp, dateTicks, leadText, niceTicks, periods, reportImported, studioResult, videosResult, viewsCap, whatWorked, whyExtra } from './results'

beforeEach(() => localStorage.setItem('vc_resultsViewSpan', '"0"'))      // the sample posts are older than a month
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  history.replaceState(null, '', '#')
})

const post = (o: Record<string, unknown>) => PerfPost.parse({ key: 'tiktok:1', platform: 'tiktok', ...o })
const snaps = (v: number) => [{ m: '1h', views: v }, { m: '1d', views: v * 4 }]

describe('5.16.0: Results helpers', () => {
  it('shows measured results for a fresh bulk upload without a comparison baseline', () => {
    render(<WhatWorked items={Array.from({ length: 140 }, (_, i) =>
      post({ key: String(i), snaps: [{ m: '1h', views: i * 10 }] }))} />)
    const table = within(screen.getByTestId('results-milestone-summary'))
    expect(table.getByText('1 hour')).toBeTruthy()
    expect(table.getByText('140')).toBeTruthy()
    expect(table.getByText('695')).toBeTruthy()
  })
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
  it('Studio results and the new reasons a link is needed', () => {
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
    expect(await screen.findByText('YouTube Studio Shorts: Read 30 posts: 1 link found, 4 older posts added.')).toBeTruthy()
  })
  it('6.8.0: a Shorts button and a long-video button for YouTube Studio, each explained on hover', async () => {
    const calls: unknown[] = []
    let body: Record<string, unknown> = base
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/performance/studio') {
        calls.push(JSON.parse(String(init?.body)))
        body = { ...base, studio: { youtube_videos: { running: false, result: { linked: 2, offered: 1, read: 63, waiting: 4 } } } }
        return new Response('{"ok":true}', { status: 200 })
      }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ResultsView /></ToastProvider>)
    expect((await screen.findByTestId('results-studio-youtube')).textContent).toBe('Find Shorts links in YouTube Studio')
    const videos = screen.getByTestId('results-studio-youtube_videos')
    expect(videos.textContent).toBe('Find YT video links in YouTube Studio')
    expect(screen.getByTestId('results-studio-tiktok').textContent).toBe('Find links in TikTok Studio')
    expect(document.getElementById(videos.getAttribute('aria-describedby') ?? '')?.textContent).toMatch(/Export VOD and Segments uploaded.*title and its length/)
    const shorts = screen.getByTestId('results-studio-youtube')
    expect(document.getElementById(shorts.getAttribute('aria-describedby') ?? '')?.textContent).toMatch(/Shorts list.*use Find YT video links for those/)
    fireEvent.click(videos)
    await waitFor(() => expect(calls).toEqual([{ platform: 'youtube', videos: true }]))
    expect(await screen.findByText('YouTube Studio videos: Read 63 videos: 2 uploads linked, 1 upload to pick a video for, 1 not found.')).toBeTruthy()
  })
  it('6.8.0: what the long-video read found, in words', () => {
    expect(videosResult({ linked: 0, offered: 0, read: 12, waiting: 0 })).toBe('Read 12 videos. No Export VOD or Segments upload was waiting for its link.')
    expect(videosResult({ linked: 0, offered: 0, read: 0 })).toMatch(/signed in to the right channel/)
  })
})

describe('6.8.0: TikTok Studio reports in Results', () => {
  it('says what an import added, and that Content lists top posts only', () => {
    expect(reportImported({ found: ['followers', 'gender', 'territories', 'activity'], skipped: [], days: 0, account_days: 365,
      first: '2025-12-16', through: '2026-12-15', posts: 0, matched: 0, added: 0, other: 0, exported: '' }))
      .toBe('Imported Followers, Follower gender, Top territories and Follower activity: 365 days of account figures, 16 Dec 2025 to 15 Dec 2026 and your audience.')
    expect(reportImported({ found: ['content'], skipped: ['LIVE.csv'], days: 0, account_days: 0, first: '', through: '',
      posts: 15, matched: 12, added: 2, other: 1, exported: '2026-12-16' }))
      .toBe("Imported Content: totals for 15 posts as of 16 Dec 2026 (12 already in Results, 2 added, 1 on another account, left out). TikTok's Content report lists your top posts, not every post. Not read: LIVE.csv.")
  })
  it('shows the account figures, the audience and a post\'s report total with plain labels', async () => {
    const body = { ...base,
      items: [{ ...base.items[0], report: { day: '2026-12-16', views: 200787, likes: 10957, comments: 53, shares: 469 } }],
      studio_figures: [{ account: 'tiktok:A', name: 'mira', platform: 'tiktok', through: '2026-12-15', since: '2026-11-16',
        figures: { followers: 185, followers_gained: 41, viewers_a_day: 12300, new_share: 0.4, profile_views: 9000, likes: 800, comments: 20, shares: 31 },
        audience: { gender: [['Male', 0.83], ['Female', 0.16]], territories: [['US', 0.551], ['GB', 0.039]], busiest_hour: 20,
          activity_from: '2026-12-09', activity_to: '2026-12-15' },
        content: { exported: '2026-12-16', posts: 15 } }] }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status: 200 })))
    render(<ToastProvider><ResultsView /></ToastProvider>)
    const panel = within(await screen.findByTestId('results-studio-figures'))
    expect(panel.getByText('Followers')).toBeTruthy()
    expect(panel.getByText('185, +41 in 30 days')).toBeTruthy()
    expect(panel.getByText('12.3k, 40% new')).toBeTruthy()
    expect(panel.getByText('Male 83% · Female 16%')).toBeTruthy()
    expect(panel.getByText(/around 8 PM/)).toBeTruthy()
    expect(panel.getByText(/top posts there, not every post/)).toBeTruthy()
    fireEvent.click((await screen.findAllByTestId('results-row'))[0]!)
    expect((await screen.findByTestId('results-report')).textContent).toMatch(/^TikTok's Content report, 16 Dec 2026: 201k views · 11k likes · 53 comments · 469 shares/)
  })
})

describe('5.20.0: charts anyone can read, and the whole account', () => {
  it('a views axis of round steps from 0', () => {
    expect(niceTicks(84200)).toEqual([0, 25000, 50000, 75000, 100000])
    expect(niceTicks(5600)).toEqual([0, 2000, 4000, 6000])
    expect(niceTicks(3)).toEqual([0, 2.5, 5, 7.5, 10])
  })
  it('a viral post sits on the top line instead of flattening the rest', () => {
    const vals = [900, 1200, 1500, 2000, 2200, 2500, 3000, 3100, 3300, 250000]
    const c = viewsCap(vals, [2000])
    expect(c.capped).toBe(true)
    expect(c.top).toBeLessThan(10000)
    expect(viewsCap([900, 1200, 1500, 2000, 2200, 2500, 3000, 3100, 3300, 5000]).capped).toBe(false)
    expect(viewsCap([10, 250000]).capped).toBe(false)               // too few posts to call one an outlier
  })
  it('dates along the bottom: months for a long span, Mondays for a few weeks, never too many', () => {
    const t0 = new Date(2026, 0, 15).getTime() / 1000, t1 = new Date(2026, 6, 20).getTime() / 1000
    const months = dateTicks(t0, t1, 10)
    expect(months.map(t => new Date(t * 1000).getDate())).toEqual([1, 1, 1, 1, 1, 1])
    expect(dateTicks(t0, t1, 3).length).toBeLessThanOrEqual(3)
    const weeks = dateTicks(t0, t0 + 30 * 86400, 10)
    expect(weeks.every(t => new Date(t * 1000).getDay() === 1)).toBe(true)
  })
  it('views each week, both platforms, empty weeks as 0, the current one marked as still going', () => {
    const mon = new Date(2026, 10, 2).getTime() / 1000          // a Monday
    const ps = [post({ key: 'a', posted_at: mon + 3600, v7: 100 }), post({ key: 'b', platform: 'youtube', posted_at: mon + 86400, views: 50 }),
      post({ key: 'c', posted_at: mon + 15 * 86400, v7: 300 })]
    const r = periods(ps, mon + 17 * 86400)
    expect(r.unit).toBe('week')
    expect(r.rows.map(x => [x.tiktok, x.youtube, x.posts])).toEqual([[100, 50, 2], [0, 0, 0], [300, 0, 1]])
    expect(r.rows.map(x => x.partial)).toEqual([false, false, true])
    expect(periods(ps, mon + 300 * 86400).unit).toBe('month')
  })
  it('says what did best in a sentence', () => {
    expect(leadText('Length: Under 20 s')).toBe('clips under 20 s')
    expect(leadText('Length: 20 to 40 s')).toBe('clips 20 to 40 s long')
    expect(leadText("Title: Viewers' clip title")).toBe("titles from viewers' clip titles")
    expect(leadText('Title: Your own')).toBe('your own titles')
    expect(leadText('Had: Chat reaction')).toBe('moments with chat reaction')
  })
  it('says how many older posts are still waiting for their views', () => {
    expect(oldWaiting(312, 'tiktok')).toMatch(/^312 older TikTok posts are waiting for their views: .*public TikTok profile/)
    expect(oldWaiting(1, 'youtube')).toMatch(/^1 older YouTube Shorts post is waiting for its views/)
  })
  it('shows everything by default, the weekly views chart and the older posts still waiting', async () => {
    const asked: string[] = []
    const items = [0, 1, 2].map(i => ({ ...base.items[0], key: `tiktok:${i}`, posted_at: 1790000000 + i * 7 * 86400, views: 100 * (i + 1) }))
    const body = { ...base, items, progress: { ...base.progress, old_waiting: { tiktok: 40 } } }
    vi.stubGlobal('fetch', vi.fn(async (path: string) => { asked.push(path); return new Response(JSON.stringify(body), { status: 200 }) }))
    render(<ToastProvider><ResultsView /></ToastProvider>)
    expect(await screen.findByTestId('results-by-period')).toBeTruthy()
    expect(asked[0]).toContain('days=0')
    expect((screen.getByTestId('results-days') as HTMLSelectElement).value).toBe('0')
    expect(screen.getByTestId('results-old-tiktok').textContent).toMatch(/^40 older TikTok posts/)
    expect(screen.getByTestId('results-by-day').textContent).toContain('Views on each post')
  })
})
