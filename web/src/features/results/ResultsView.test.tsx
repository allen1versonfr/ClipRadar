import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ResultsView } from './ResultsView'

// the sample posts are from September: all time, so the list has them
beforeEach(() => localStorage.setItem('vc_resultsViewSpan', '"0"'))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  history.replaceState(null, '', '#')
})

const snaps = [{ m: '1h', age_h: 1, views: 9100, likes: 610, comments: 22 }, { m: '1d', age_h: 24, views: 41000, likes: 3200, comments: 118 },
  { m: '3d', age_h: 72, views: 72000, likes: 5900, comments: 201 }, { m: '7d', age_h: 168, views: 84200, likes: 6800, comments: 236 }]
const posts = [
  { key: 'tiktok:1', platform: 'tiktok', title: 'He really thought that would work', streamer: 'nova_plays', url: 'https://www.tiktok.com/@n/video/1',
    state: 'done', views: 84200, milestone: '7d', age_h: 168, pct: 91, v7: 84200, snaps, posted_at: 1790000000,
    account: 'tiktok:A', title_kind: 'A line said on stream', length: 27, signals: ['Chat reaction', 'Laughter'], score: 84 },
  { key: 'youtube:2', platform: 'youtube', title: 'Chat called it', streamer: 'jessjams', state: 'gone', views: 2200, milestone: '3d',
    snaps: [], posted_at: 1789900000, account: 'youtube:B' },
]
const needed = [{ item: 'q1', platform: 'tiktok', title: 'When the lag hits', streamer: 'rhinogg', at: 1790000000, why: 'by_hand', tries: 2,
  candidates: [{ video_id: '7714999', caption: 'When the lag hits 😭 #rhinogg', at: 1790001000, length: 33, sim: 1, sure: true },
    { video_id: '7714998', caption: 'bro forgot the plan', at: 1790005000, length: 21, sim: 0.4, sure: false }] }]
const base = {
  enabled: true, posts: 2, checked: null, paused: {},
  accounts: [{ key: 'tiktok:A', platform: 'tiktok', name: '@nova', posts: 1 }, { key: 'youtube:B', platform: 'youtube', name: 'Nova', posts: 1 }],
  items: posts, needed: [] as unknown[], usual: [{ key: 'tiktok:A', platform: 'tiktok', views: 18000, n: 60 }],
  progress: { week: 52, collecting: 3, min: 20, full: 100, eta: null, per_week: 4 },
}

function server(calls: Array<[string, unknown]>, body: Record<string, unknown> = base) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    const out = path.startsWith('/api/performance/results') ? body
      : path === '/api/performance/link' ? { ok: true, item: { id: 'q1', status: 'done' } } : { ok: true }
    return new Response(JSON.stringify(out), { status: 200 })
  })
}
const show = (select?: string) => render(<ConfirmProvider><ToastProvider><ResultsView select={select} /></ToastProvider></ConfirmProvider>)

describe('Results (5.10.0)', () => {
  it('searches posted clips and missing links without changing the report or asking the server', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...base, needed }))
    show()
    await screen.findByTestId('results-table')
    const before = calls.length
    const search = screen.getByRole('searchbox', { name: 'Search your posts' })
    fireEvent.change(search, { target: { value: ' JESSJAMS ' } })
    await waitFor(() => expect(screen.getAllByTestId('results-row').map(row => row.dataset.key)).toEqual(['youtube:2']))
    fireEvent.change(search, { target: { value: 'when the lag' } })
    await waitFor(() => expect(screen.getAllByTestId('results-row').map(row => row.dataset.key)).toEqual(['need:q1:tiktok']))
    fireEvent.change(search, { target: { value: 'nothing matches' } })
    expect(await screen.findByText('No posts match your search.')).toBeTruthy()
    expect(screen.getByTestId('results-view-tiles')).toBeTruthy()
    expect(calls).toHaveLength(before)
  })

  it('5.46.0: ticked posts stop being tracked together, after asking', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show()
    const ticks = await screen.findAllByTestId('results-tick')
    expect(screen.queryByTestId('results-bulk')).toBeNull()
    ticks.forEach(t => fireEvent.click(t))
    expect(screen.getByTestId('results-bulk').textContent).toContain('2 ticked')
    fireEvent.click(screen.getByTestId('results-bulk-stop'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls.filter(c => c[0] === '/api/performance/stop').map(c => (c[1] as { key: string }).key).sort())
      .toEqual(['tiktok:1', 'youtube:2']))
    await waitFor(() => expect(screen.queryByTestId('results-bulk')).toBeNull())
  })

  it('5.40.0: says when a site has paused view checks, and until when', async () => {
    const until = Date.now() / 1000 + 2 * 3600
    vi.stubGlobal('fetch', server([], { ...base, paused: { tiktok: until } }))
    show()
    const note = await screen.findByTestId('results-paused')
    expect(note.getAttribute('role')).toBe('status')
    expect(note.textContent).toMatch(/^TikTok turned away too many view checks, so its numbers are paused until .+\. Clip Radar picks them up again on its own\.$/)
  })
  it('5.40.0: no pause, no notice', async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    await screen.findAllByTestId('results-row')
    expect(screen.queryByTestId('results-paused')).toBeNull()
  })
  it('lists each post against your usual, with the first-week chart and its numbers as a table', async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    const rows = await screen.findAllByTestId('results-row')
    expect(rows.map(r => r.dataset.key)).toEqual(['tiktok:1', 'youtube:2'])
    expect(within(rows[0]!).getByText('Better than 91%')).toBeTruthy()
    expect(within(rows[1]!).getByText('Post gone')).toBeTruthy()
    expect(within(rows[1]!).getByText('at 3 days')).toBeTruthy()
    const detail = screen.getByTestId('results-detail')
    expect(within(detail).getByTestId('results-chart').getAttribute('aria-label'))
      .toBe('Views in the first week: 9.1k after 1 hour, 41k after 1 day, 72k after 3 days, 84.2k after 7 days. Your usual at 7 days is 18k.')
    expect(within(detail).getByTestId('results-numbers').textContent).toContain('7 days84.2k6.8k236')
    expect(within(detail).getByText('Chat reaction, Laughter')).toBeTruthy()
    expect(screen.getByText('18k')).toBeTruthy()                              // Your usual on TikTok
  })

  it('5.31.0: counts the posts that went up today, and heads each day in the list with its count', async () => {
    const now = Math.floor(Date.now() / 1000)
    const items = [{ ...posts[0]!, key: 'tiktok:a', posted_at: now - 60 }, { ...posts[0]!, key: 'tiktok:b', posted_at: now - 120 },
      { ...posts[1]!, key: 'youtube:c', posted_at: now - 3 * 86400 }]
    vi.stubGlobal('fetch', server([], { ...base, items }))
    show()
    await screen.findAllByTestId('results-row')
    fireEvent.click(screen.getByRole('radio', { name: 'Newest first' }))
    const tile = screen.getByText('Posted today').closest('.rs-tile') as HTMLElement
    expect(within(tile).getByText('2')).toBeTruthy()
    expect(within(tile).getByRole('tooltip').textContent).toContain('counts as 2')       // explained on hover
    const days = screen.getAllByTestId('results-day').map(d => d.textContent)
    expect(days).toHaveLength(2)
    expect(days[0]).toBe('Today · 2 posts')
    expect(days[1]).toMatch(/· 1 post$/)
  })

  it('5.32.0: Total views and Views a day on average, for 1 wk, 2 wks, 3 wks, 1 month or all time, kept for next time', async () => {
    const now = Math.floor(Date.now() / 1000)
    const items = [{ ...posts[0]!, key: 'tiktok:a', views: 7000, posted_at: now - 3600 },
      { ...posts[1]!, key: 'youtube:c', views: 2100, posted_at: now - 10 * 86400 },
      { ...posts[0]!, key: 'tiktok:d', views: 90000, posted_at: now - 60 * 86400 }]
    localStorage.removeItem('vc_resultsViewSpan')
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...base, items }))
    show()
    await screen.findAllByTestId('results-row')
    const tiles = screen.getByTestId('results-view-tiles')
    const tile = (k: string) => within(tiles).getByText(k).closest('.rs-tile') as HTMLElement
    const value = (k: string) => tile(k).querySelector('.v')!.textContent
    const total = () => screen.getByTestId('results-total')
    expect(total().querySelector('.v')!.textContent).toBe('9.1k')                              // 1 month by default: 7,000 + 2,100
    expect(total().textContent).toContain('views from 2 posts')
    expect(total().textContent).toContain('7k TikTok · 2.1k YouTube Shorts')
    expect(value('Views a day on average')).toBe('303')                               // 9,100 over 30 days
    const pickr = within(screen.getByTestId('results-view-span'))
    const asked = calls.length
    fireEvent.click(pickr.getByRole('radio', { name: '1 wk' }))
    expect(total().querySelector('.v')!.textContent).toBe('7k')
    expect(screen.getAllByTestId('results-row')).toHaveLength(1)                     // the list is the same posts (6.25.0)
    expect(value('Views a day on average')).toBe('1k')                                // 7,000 over 7 days
    expect(tile('Views a day on average').textContent).toContain('over 7 days')
    fireEvent.click(pickr.getByRole('radio', { name: 'All time' }))
    expect(total().querySelector('.v')!.textContent).toBe('99.1k')
    expect(tile('Views a day on average').textContent).toContain('over 60 days, since your first post')
    expect(calls.length).toBe(asked)                                       // worked out here, the server isn't asked again
    expect(pickr.getAllByRole('radio').map(b => b.textContent)).toEqual(['1 wk', '2 wks', '3 wks', '1 month', '3 months', '1 year', 'All time'])
    const tips = (b: HTMLElement) => document.getElementById(b.getAttribute('aria-describedby')!)?.textContent ?? ''
    expect(tips(pickr.getByRole('radio', { name: '2 wks' }))).toMatch(/last 2 weeks/)                     // explained on hover
    expect(within(total()).getAllByRole('tooltip')[0]!.textContent).toMatch(/keeps getting views/)
    expect(within(tile('Views a day on average')).getByRole('tooltip').textContent).toMatch(/divided by the number of days/)
    cleanup()
    show()
    await screen.findAllByTestId('results-row')
    expect(within(screen.getByTestId('results-view-span')).getByRole('radio', { name: 'All time' }).getAttribute('aria-checked')).toBe('true')
  })

  it('6.25.0: best first with a place and a bar, newest first by day, both kept; ten at a time', async () => {
    const now = Math.floor(Date.now() / 1000)
    const items = Array.from({ length: 14 }, (_, i) => ({ ...posts[0]!, key: `tiktok:n${i}`, title: `Post ${i}`, views: (i + 1) * 100, posted_at: now - (i + 1) * 3600 }))
    vi.stubGlobal('fetch', server([], { ...base, items, needed }))
    show()
    const keys = () => screen.getAllByTestId('results-row').map(r => r.dataset.key)
    await screen.findAllByTestId('results-row')
    expect(keys()).toEqual(['need:q1:tiktok', ...Array.from({ length: 10 }, (_, i) => `tiktok:n${13 - i}`)])
    const rows = screen.getAllByTestId('results-row')
    expect(rows[1]!.querySelector('.n')!.textContent).toBe('1')
    expect((rows[1]!.querySelector('.rs-share i') as HTMLElement).style.transform).toBe('scaleX(1)')
    expect((rows[8]!.querySelector('.rs-share i') as HTMLElement).style.transform).toBe('scaleX(0.5)')
    expect(within(screen.getByTestId('results-detail')).getByText('Post 13')).toBeTruthy()       // the panel starts on the best one
    expect(screen.getByTestId('results-shown').textContent).toBe('10 of 14 clips')
    fireEvent.click(screen.getByTestId('results-more'))
    expect(keys()).toHaveLength(15)
    expect(screen.queryByTestId('results-more')).toBeNull()
    // a search keeps each post's place
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search your posts' }), { target: { value: 'post 0' } })
    await waitFor(() => expect(keys()).toEqual(['tiktok:n0']))
    expect(screen.getByTestId('results-row').querySelector('.n')!.textContent).toBe('14')
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search your posts' }), { target: { value: '' } })
    fireEvent.click(screen.getByRole('radio', { name: 'Newest first' }))
    await waitFor(() => expect(keys()[1]).toBe('tiktok:n0'))
    expect(localStorage.getItem('vc_resultsOrder')).toBe('"new"')
    // the row's name is a button, so it can be picked from the keyboard
    fireEvent.click(screen.getByRole('button', { name: 'Post 3' }))
    expect(location.hash).toBe('#results/tiktok:n3')
    expect(screen.getByRole('button', { name: 'Post 3' }).getAttribute('aria-current')).toBe('true')
  })

  it('6.25.0: no posts in the time picked: says so, with one press to see them all', async () => {
    localStorage.removeItem('vc_resultsViewSpan')
    vi.stubGlobal('fetch', server([]))
    show()
    const said = await screen.findByTestId('results-none-in-span')
    expect(said.textContent).toContain('No posts went up in the last month.')
    fireEvent.click(within(said).getByRole('button', { name: 'Show all time' }))
    expect(screen.getAllByTestId('results-row')).toHaveLength(2)
  })

  it('shows the same sampled daily views in the tile and the combined chart', async () => {
    const recorded = { day: '2026-12-12', posts: 4, views: 1000, sampled: 1,
      tiktok: 1000, youtube: 0, tiktok_sampled: 1, youtube_sampled: 0 }
    vi.stubGlobal('fetch', server([], { ...base, daily: [recorded] }))
    show()
    await screen.findAllByTestId('results-row')
    const tile = within(screen.getByTestId('results-view-tiles')).getByText('Estimated views today').closest('.rs-tile') as HTMLElement
    expect(tile.querySelector('.v')!.textContent).toBe('1k')
    expect(tile.textContent).toContain('From 1 measured post')
    expect(within(tile).getByRole('tooltip').textContent).toContain('since midnight')
    const chart = screen.getByTestId('results-daily-activity')
    expect(within(chart).getByRole('img').getAttribute('aria-label')).toContain('posts published as bars')
    expect(chart.querySelector('tbody tr')!.textContent).toContain('12/1241,0001,000No data1')
  })

  it("6.12.0: says how much ranking uses views, what's working and when posts did best; not below 20 posts", async () => {
    const learned = { ...base,
      ranking: { status: 'failed_check', use: 'little', posts: 279, min: 20, full: 100, check: { concordance: 0.52, newest: 70 } },
      insights: { status: 'ok', posts: 71, footer: 'These are patterns in your own posts, not proof.', items: [{ kind: 'streamer', key: 'nova',
        text: "nova_plays's clips did worse than your other clips.", detail: 'Usually better than 42% of your posts, against 65% for the rest · 188 and 193 posts',
        sure: 'clear', a: { pct: 42, n: 188 }, b: { pct: 65, n: 193 } }] },
      best_times: { tiktok: { basis: 'yours', n: 111, windows: [{ start: 22, end: 1, pct: 70, n: 111, sure: 'clear' }],
        hours: Array.from({ length: 24 }, (_, h) => ({ hour: h, n: 4, pct: 50 })) } } }
    vi.stubGlobal('fetch', server([], learned))
    show()
    await screen.findAllByTestId('results-row')
    const tile = screen.getByText('Ranking uses views').closest('.rs-tile')!
    expect(tile.textContent).toContain('Paused')
    expect(tile.textContent).toContain('it didn’t pass the check on your posts')
    expect(screen.getByTestId('insight').textContent).toContain("nova_plays's clips did worse than your other clips.")
    expect(screen.getByTestId('best-times').textContent).toContain('between 22:00 and 01:00')
    cleanup()
    vi.stubGlobal('fetch', server([], { ...learned, progress: { ...base.progress, week: 12 } }))
    show()
    await screen.findByTestId('results-not-enough')
    expect(screen.queryByTestId('results-whats-working')).toBeNull()
    expect(screen.queryByTestId('results-best-times')).toBeNull()
    expect(screen.getByTestId('results-not-enough').textContent).not.toMatch(/later versions/)
  })

  it('explains the settings and controls that need it, on hover', async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    await screen.findAllByTestId('results-row')
    const tips = (b: HTMLElement) => document.getElementById(b.getAttribute('aria-describedby')!)?.textContent ?? ''
    expect(tips(screen.getByTestId('results-check'))).toMatch(/last 15 minutes are skipped/)
    expect(tips(screen.getByTestId('results-stop'))).toMatch(/leaves it out of what it learns/)
    const helps = screen.getAllByRole('button', { name: 'What this does' }).map(tips)
    expect(helps.some(t => /50% is an ordinary post for you/.test(t))).toBe(true)
    expect(helps.some(t => /not with other accounts/.test(t))).toBe(true)
  })

  it('shows your usual as a range, with buttons for which posts count (5.26.0)', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...base, span: 30,
      usual: [{ key: 'tiktok:A', platform: 'tiktok', views: 18000, low: 9000, high: 40000, n: 23 },
        { key: 'youtube:B', platform: 'youtube', views: null, n: 2, need: 5, total: 30 }] }))
    show()
    const rows = await screen.findAllByTestId('results-row')
    expect(calls[0]![0]).toMatch(/&span=30$/)                                    // a month unless picked
    expect(screen.getByText('9k – 40k')).toBeTruthy()
    expect(screen.getByText('views at 7 days · middle 18k · from 23 posts in the last month')).toBeTruthy()
    expect(screen.getByText('only 2 posts reached 7 days old in the last month: pick a longer range')).toBeTruthy()
    expect(screen.getByText('Too few posts')).toBeTruthy()
    expect(within(rows[0]!).getByText(/Above usual/)).toBeTruthy()               // better than 91%: past the middle half
    expect(screen.getByTestId('results-band')).toBeTruthy()                      // the range, shaded on the post's chart
    const spans = within(screen.getByTestId('results-span')).getAllByRole('radio')
    expect(spans.map(b => b.textContent)).toEqual(['1 wk', '2 wks', '3 wks', '1 month', 'All time'])
    expect(spans[3]!.getAttribute('aria-checked')).toBe('true')
    const tips = (b: HTMLElement) => document.getElementById(b.getAttribute('aria-describedby')!)?.textContent ?? ''
    expect(tips(spans[0]!)).toMatch(/last week/)
    expect(tips(spans[4]!)).toMatch(/Every post you have/)
    fireEvent.click(spans[0]!)
    await waitFor(() => expect(calls.at(-1)![0]).toMatch(/&span=7$/))
    expect(localStorage.getItem('vc_resultsSpan')).toBe('"7"')
  })

  it('6.73.0: a post in its first week says where its views are heading, the guess at each check, and how good guesses have been', async () => {
    const young = { key: 'tiktok:3', platform: 'tiktok', title: 'Fresh one', streamer: 'nova_plays', state: 'collecting', views: 4200,
      milestone: '6h', age_h: 6.2, posted_at: 1790100000, account: 'tiktok:A',
      snaps: [{ m: '1h', age_h: 1.1, views: 900 }, { m: '3h', age_h: 3.2, views: 2600 }, { m: '6h', age_h: 6.2, views: 4200 }],
      estimate: { at: '6h', hours: 6, low: 9100, mid: 12000, high: 18400, n: 240, early: false, final: null, landed: null,
        steps: [{ at: '1h', low: 4000, mid: 11000, high: 40000 }, { at: '3h', low: 7000, mid: 12000, high: 26000 },
          { at: '6h', low: 9100, mid: 12000, high: 18400 }] } }
    const estimates = [{ platform: 'tiktok', at: '6h', words: '6 hours', guesses: 30, landed: 24, off: 0.22, n: 240 }]
    vi.stubGlobal('fetch', server([], { ...base, items: [young, ...posts], estimates }))
    show('tiktok:3')
    const box = await screen.findByTestId('results-estimate')
    expect(within(box).getByText('9.1k to 18.4k at 7 days')).toBeTruthy()
    expect(within(box).getByText('Most likely about 12k. Guessed at 6 hours; the range narrows at 12 hours.')).toBeTruthy()
    expect(within(box).getByRole('list', { name: 'The guess at each check' }).textContent).toBe('1h4k to 40k3h7k to 26k6h9.1k to 18.4k')
    expect(within(box).getByTestId('results-estimate-score').textContent).toContain('24 of its last 30 guesses landed')
    const row = screen.getAllByTestId('results-row').find(r => r.dataset.key === 'tiktok:3')!
    expect(within(row).getByTestId('results-heading').textContent).toBe('heading for 9.1k to 18.4k')
    expect(within(screen.getByTestId('results-numbers')).getByText('6 hours')).toBeTruthy()      // its 3 and 6 hour readings
    expect(within(screen.getByTestId('results-numbers')).queryByText('12 hours')).toBeNull()      // not read yet: no row
  })

  it('opens the post a link points at (#results/<key>), and remembers the one you pick', async () => {
    vi.stubGlobal('fetch', server([]))
    show('youtube:2')
    expect(await screen.findByText(/This post is gone or private now/)).toBeTruthy()
    fireEvent.click(screen.getAllByTestId('results-row')[0]!)
    expect(location.hash).toBe('#results/tiktok:1')
  })

  it('asks which post a clip is, links the one you pick, or takes a pasted link', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...base, needed }))
    show()
    expect((await screen.findByTestId('results-needed')).textContent).toMatch(/^1 posted clip has no link/)
    // 5.29.1: it doesn't open on the link that's needed by itself; Show opens it
    expect(screen.queryByTestId('results-need')).toBeNull()
    fireEvent.click(within(screen.getByTestId('results-needed')).getByRole('button', { name: 'Show' }))
    const panel = screen.getByTestId('results-need')
    expect(within(panel).getByText(/These posts on @nova went up around then:/)).toBeTruthy()
    const btns = within(within(panel).getByTestId('results-candidates')).getAllByRole('button', { name: 'This one' })
    expect(btns[0]!.className).toContain('primary')
    fireEvent.click(btns[0]!)
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/link', { item: 'q1', platform: 'tiktok', video_id: '7714999' }]))
    fireEvent.change(within(panel).getByTestId('results-paste'), { target: { value: 'https://www.tiktok.com/@n/video/7714000' } })
    fireEvent.click(within(panel).getByRole('button', { name: 'Save link' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/link', { item: 'q1', platform: 'tiktok', url: 'https://www.tiktok.com/@n/video/7714000' }]))
  })

  it('shows progress toward 20 posts while there are fewer', async () => {
    vi.stubGlobal('fetch', server([], { ...base, progress: { week: 9, collecting: 5, min: 20, full: 100, eta: null, per_week: 1 } }))
    show()
    const box = await screen.findByTestId('results-not-enough')
    expect(within(box).getByRole('progressbar').getAttribute('aria-valuenow')).toBe('9')
    expect(box.textContent).toContain('9 of 20 posts have a full week of views')
    expect(box.textContent).toContain('5 more are still in their first week')
  })

  it('says when it is switched off, with one button to turn it on', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...base, enabled: false }))
    show()
    const off = await screen.findByTestId('results-off')
    fireEvent.click(within(off).getByRole('button', { name: 'Turn it on' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/settings', { enabled: true }]))
  })

  it('says what to do when nothing has been posted', async () => {
    vi.stubGlobal('fetch', server([], { ...base, items: [], accounts: [] }))
    show()
    expect((await screen.findByTestId('results-empty')).textContent).toMatch(/^No posted clips yet/)
    expect(screen.getByRole('link', { name: 'Go to Exports' }).getAttribute('href')).toBe('#exports')
  })

  it('asks the server again when you change the platform or the period', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show()
    await screen.findAllByTestId('results-row')
    fireEvent.click(screen.getByRole('radio', { name: 'YouTube Shorts' }))
    await waitFor(() => expect(calls.some(([p]) => p.includes('platform=youtube'))).toBe(true))
    fireEvent.change(screen.getByTestId('results-days'), { target: { value: '30' } })
    await waitFor(() => expect(calls.some(([p]) => p.includes('patterns=30'))).toBe(true))
  })
  it('5.14.0: a clip posted on TikTok and YouTube is one row with both counts, and the panel switches between them', async () => {
    const both = [{ ...posts[0]!, item: 'c1' },
      { key: 'youtube:3', platform: 'youtube', item: 'c1', title: 'He really thought that would work', streamer: 'nova_plays',
        state: 'collecting', views: 31000, milestone: '3d', age_h: 72, snaps: [], posted_at: 1790000100, account: 'youtube:B' }, posts[1]!]
    vi.stubGlobal('fetch', server([], { ...base, items: both }))
    show()
    await waitFor(() => expect(screen.getAllByTestId('results-row')).toHaveLength(2))
    const row = screen.getAllByTestId('results-row')[0]!
    expect(within(row).getAllByTestId('results-views').map(v => [v.dataset.platform, v.textContent]))
      .toEqual([['tiktok', 'TikTok84.2k7-day'], ['youtube', 'YouTube31kso far · 3 days']])
    // the row's own platform chips, and Against your usual for each
    expect(within(row).getAllByText(/Better than 91%|Collecting/).length).toBe(2)
    const panel = screen.getByTestId('results-detail')
    const pickYt = within(panel).getByRole('radio', { name: /YouTube/ })
    fireEvent.click(pickYt)
    await waitFor(() => expect(location.hash).toBe('#results/youtube:3'))
    // a clip posted on one platform only: one count, no chip in front of it
    expect(within(screen.getAllByTestId('results-row')[1]!).getByTestId('results-views').textContent).toBe('2.2kat 3 days')
  })

  it('asks whether a gone post was taken down, and sends the answer with the reason (5.28.0)', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show('youtube:2')
    const box = await screen.findByTestId('results-takedown')
    expect(box.textContent).toContain('Was it taken down by YouTube?')
    expect(within(box).getByRole('radio', { name: 'I deleted it' })).toBeTruthy()      // only offered on a gone post
    fireEvent.click(within(box).getByRole('radio', { name: 'Taken down' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/takedown', { key: 'youtube:2', verdict: 'removed', why: '' }]))
  })

  it('shows a post Studio said was taken down, with the reason to pick (5.28.0)', async () => {
    const calls: Array<[string, unknown]> = []
    const items = [posts[0], { ...posts[1], takedown: { verdict: 'removed', why: '', how: 'studio' } }]
    vi.stubGlobal('fetch', server(calls, { ...base, items }))
    show('youtube:2')
    const rows = await screen.findAllByTestId('results-row')
    expect(within(rows[1]!).getByText('Taken down')).toBeTruthy()
    expect(screen.getByTestId('results-takedown').textContent).toContain("YouTube Studio's list says so")
    fireEvent.change(screen.getByTestId('results-takedown-why'), { target: { value: 'drugs' } })
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/takedown', { key: 'youtube:2', verdict: 'removed', why: 'drugs' }]))
  })
})
