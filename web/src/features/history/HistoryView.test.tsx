import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import { HistoryView } from './HistoryView'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); location.hash = '' })

const BUILT_IN = [
  { id: 'kept_unposted', name: 'Kept, never posted', filters: { stages: ['kept', 'rendered'] }, built_in: true, tip: 'Kept or rendered, never posted.' },
  { id: 'did_well', name: 'Did well, never posted elsewhere', filters: { special: 'did_well', sort: 'best' }, built_in: true, tip: 'Above your usual.' },
]
const FACETS = {
  ledger: 'ok', moments: 3, to_confirm: 2, status: '',
  streamers: [{ name: 'jason', moments: 2 }, { name: 'meily', moments: 1 }], games: [{ game: 'VALORANT', moments: 1 }],
  accounts: [{ key: 'tiktok:A', platform: 'tiktok', account: 'tiktok:A', name: '@clips', posts: 2 },
    { key: 'youtube:B', platform: 'youtube', account: 'youtube:B', name: 'Clips', posts: 1 }],
  labels: [{ label: 'Funny', moments: 2, auto: true }, { label: 'Wholesome', moments: 1, auto: false }],
  auto_labels: ['Funny', 'Rage', 'Unexpected', 'Awkward', 'Chat interaction', 'Gameplay'],
  coverage: { posts: 10, moment: 6, streamer_only: 2, none: 2, with_suggestions: 1 }, questions: BUILT_IN,
}
const STREAM = { title: 'Late night', platform: 'twitch', source: 'https://www.twitch.tv/videos/1', duration: 7200, started_at: 1_796_000_000, file: '', kind: 'vod' }
const row = (id: number, more: object = {}) => ({
  moment_id: id, title: `Moment ${id}`, reason: 'Laughter; chat explodes', start: 90, end: 115, peak: 100, stage: 'kept', game: '',
  streamer: 'jason', labels: [{ label: 'Funny', by: 'auto' }], best: { by: 'score', score: 81 }, versions: [], posts: [],
  stream: STREAM, when: 1_796_000_000, link: 'https://www.twitch.tv/videos/1?t=0h1m30s', ...more,
})
const POSTED = row(1, {
  title: 'He jumped', stage: 'tracked', best: { by: 'pct', pct: 91, views: 41200, post_id: 'tiktok:P1' },
  versions: [{ version_id: 'v1', platform: 'tiktok', rendered_at: 1_796_100_000, file: 'present', title: 'He jumped', length: 25 }],
  posts: [{ post_id: 'tiktok:P1', platform: 'tiktok', account: 'tiktok:A', posted_at: 1_796_200_000, url: '', gone: false, views: 41200, pct: 91 }],
})
const PAGE = { ledger: 'ok', total: 3, offset: 0, stages: { found: 0, kept: 2, rendered: 0, posted: 0, tracked: 1, skipped: 0 },
  rows: [POSTED, row(2), row(3, { labels: [], streamer: '', stream: { ...STREAM, platform: 'local', source: '', kind: 'file' }, link: '' })] }
const CONFIRM = {
  ledger: 'ok', streamers: ['jason', 'silkyclips'],
  suggestions: [{ post_id: 'tiktok:OLD2', platform: 'tiktok', caption: 'he jumped off the roof', posted_at: 1_790_000_000, views: 900,
    options: [{ level: 'moment', target: '1', title: 'He jumped', streamer: 'jason', at: 90, evidence: 'Same words: jumped, roof' }] }],
  which: { posts: 1, groups: [{ tag: 'silkyclips', n: 1, posts: [{ post_id: 'tiktok:OLD1', platform: 'tiktok', caption: 'insane #silkyclips' }] }], untagged: [] },
}
const ANALYTICS = { posts: 669, median: 46, min: 8, gap: 10, settings_need_streamer: true, splits: [
  { kind: 'streamer', title: 'Streamer', groups: [{ name: 'jason', posts: 283, median: 37, differs: 'below' }, { name: 'meily', posts: 124, median: 70, differs: 'above' }],
    few: [{ name: 'cinna', posts: 5 }] }] }

type Reply = { status?: number; body: unknown }
type Handler = (path: string, body?: Record<string, unknown>) => Reply | Promise<Reply> | undefined
/** A fake server: `h` answers first; anything it leaves goes to the normal answers above. */
function serve(h: Handler = () => undefined) {
  const calls: Array<[string, Record<string, unknown> | undefined]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
    calls.push([path, body])
    const r = (await h(path, body)) ?? (
      path.startsWith('/api/history/facets') ? { body: FACETS }
        : path.startsWith('/api/history/confirm') ? { body: CONFIRM }
          : path.startsWith('/api/history/analytics') ? { body: ANALYTICS }
            : path.startsWith('/api/history/label') ? { body: { labels: body?.on
              ? [{ label: 'Funny', by: 'auto' }, { label: String(body.label), by: 'you' }] : [{ label: 'Wholesome', by: 'you' }] } }
              : path.startsWith('/api/history/question') ? { body: { questions: BUILT_IN } }
                : /^\/api\/history\//.test(path) ? { body: { ok: true } }
                  : path.startsWith('/api/history') ? { body: PAGE }
                    : { status: 404, body: { error: 'nope' } })
    return new Response(JSON.stringify(r.body), { status: r.status ?? 200 })
  }))
  return calls
}
const show = () => render(<ToastProvider><HistoryView /></ToastProvider>)
const listCalls = (calls: Array<[string, unknown]>) => calls.map(c => c[0]).filter(p => /^\/api\/history(\?|$)/.test(p))

describe('History: its states', () => {
  it('loading: a quiet line, marked busy', () => {
    serve(() => new Promise(() => {}))
    show()
    expect(screen.getByTestId('history-loading').textContent).toBe('Loading…')
    expect(screen.getByRole('region', { name: 'History' }).getAttribute('aria-busy')).toBe('true')
  })
  it('error: says what went wrong', async () => {
    serve(p => (p.startsWith('/api/history/facets') ? { status: 500, body: { error: 'The history file is locked' } } : undefined))
    show()
    const e = await screen.findByTestId('history-error')
    expect(e.textContent).toBe('The history file is locked')
    expect(e.getAttribute('role')).toBe('alert')
  })
  it('empty: says what the screen is for and where to start', async () => {
    serve(p => (p.startsWith('/api/history/facets') ? { body: { ...FACETS, moments: 0, coverage: {} } } : undefined))
    show()
    const e = await screen.findByTestId('history-empty')
    expect(within(e).getByRole('heading').textContent).toBe('No moments yet')
    expect(within(e).getByRole('link').getAttribute('href')).toBe('#home')
    expect(screen.queryByTestId('history-rows')).toBeNull()
  })
  it('history off: says so, with no search box', async () => {
    serve(p => (p.startsWith('/api/history/facets') ? { body: { ...FACETS, ledger: 'off' } } : undefined))
    show()
    expect((await screen.findByTestId('history-off')).textContent).toMatch(/switched off/)
    expect(screen.queryByTestId('history-search')).toBeNull()
  })
  it('the list failing: says so, and Try again asks again', async () => {
    let fail = true
    const calls = serve(p => (/^\/api\/history(\?|$)/.test(p) && fail ? { status: 500, body: { error: 'Something went wrong: disk full' } } : undefined))
    show()
    // the list is asked for once the filters' facets are in: two answers in a row, slow on a shared CI runner
    const e = await screen.findByTestId('history-list-error', undefined, { timeout: 5000 })
    expect(e.textContent).toContain('disk full')
    fail = false
    fireEvent.click(within(e).getByRole('button', { name: 'Try again' }))
    expect(await screen.findAllByTestId('history-row', undefined, { timeout: 5000 })).toHaveLength(3)
    expect(listCalls(calls)).toHaveLength(2)
  })
  it('nothing matches: says so and how to see more', async () => {
    serve(p => (/^\/api\/history\?/.test(p) ? { body: { ...PAGE, total: 0, rows: [] } } : undefined))
    show()
    await screen.findAllByTestId('history-row')
    fireEvent.change(screen.getByTestId('history-search'), { target: { value: 'zebra' } })
    expect((await screen.findByTestId('history-nomatch')).textContent).toBe('No moment matches “zebra”. Clear a filter to see more.')
  })
})

describe('History: while Clip Radar is still reading folders', () => {
  it('says so, and the moments it adds show up without leaving the screen', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      let moments = 3
      const calls = serve(p => (p.startsWith('/api/history/facets')
        ? { body: { ...FACETS, moments, status: moments < 4 ? 'Reading your project folders: 3 of 9. More moments will show up.' : '' } }
        : undefined))
      show()
      expect((await screen.findByTestId('history-status')).textContent).toContain('More moments will show up')
      await screen.findAllByTestId('history-row')
      const lists = listCalls(calls).length
      moments = 4
      await act(async () => { await vi.advanceTimersByTimeAsync(4100) })
      await waitFor(() => expect(screen.queryByTestId('history-status')).toBeNull())
      expect(listCalls(calls).length).toBe(lists + 1)
      const asked = calls.filter(c => c[0] === '/api/history/facets').length
      await act(async () => { await vi.advanceTimersByTimeAsync(9000) })
      expect(calls.filter(c => c[0] === '/api/history/facets').length).toBe(asked)      // done: no more asking
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('History: moments', () => {
  it('each row: title, streamer link, where, labels, stage and its best number', async () => {
    serve()
    show()
    const rows = await screen.findAllByTestId('history-row')
    const r = rows[0]!
    expect(within(r).getByRole('button', { name: 'He jumped' })).toBeTruthy()
    expect(within(r).getByRole('link', { name: 'jason' }).getAttribute('href')).toBe('#streamers/jason')
    expect(r.textContent).toContain('at 1:30')
    expect(r.textContent).toContain('1 version · 1 post')
    expect(within(r).getByTestId('history-stage').textContent).toBe('Tracked')
    expect(r.textContent).toContain('Better than 91%')
    expect(r.textContent).toContain('41.2k views')
    expect(rows[1]!.textContent).toContain('Score 81')
    expect(rows[1]!.textContent).toContain('Not posted')
    expect(screen.getByTestId('history-count').textContent).toBe('3 moments')
    expect(screen.getByTestId('history-stage-kept').textContent).toBe('Kept 2')
  })
  it('a row opens its family: versions, posts (to Results), the source at that second', async () => {
    serve()
    show()
    const r = (await screen.findAllByTestId('history-row'))[0]!
    const open = within(r).getByTestId('history-open')
    expect(open.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(open)
    expect(open.getAttribute('aria-expanded')).toBe('true')
    const fam = within(r).getByTestId('history-family')
    expect(open.getAttribute('aria-controls')).toBe(fam.id)
    expect(within(fam).getByRole('region', { name: 'Versions' }).textContent).toContain('25 s')
    const post = within(fam).getByRole('link', { name: 'TikTok @clips' })
    expect(post.getAttribute('href')).toBe('#results/tiktok:P1')
    expect(fam.textContent).toContain('better than 91%')
    const src = within(fam).getByTestId('history-source')
    expect(src.textContent).toBe('Open at 1:30 on Twitch')
    expect(src.getAttribute('href')).toBe('https://www.twitch.tv/videos/1?t=0h1m30s')
    fireEvent.click(open)
    expect(within(r).queryByTestId('history-family')).toBeNull()
  })
  it('a video on this PC says there is no link instead of a dead button', async () => {
    serve()
    show()
    const r = (await screen.findAllByTestId('history-row'))[2]!
    fireEvent.click(within(r).getByTestId('history-open'))
    expect(within(r).queryByTestId('history-source')).toBeNull()
    expect(r.textContent).toContain('From a video on this PC: no link to open.')
  })
  it('labels: add your own, take one off (it stays off)', async () => {
    const calls = serve()
    show()
    const r = (await screen.findAllByTestId('history-row'))[0]!
    fireEvent.click(within(r).getByTestId('history-open'))
    const input = within(r).getByTestId('history-label-input')
    fireEvent.change(input, { target: { value: '  Wholesome ' } })
    fireEvent.submit(input.closest('form')!)
    await waitFor(() => expect(within(r).getByRole('group', { name: 'Labels' }).textContent).toContain('Wholesome'))
    expect(calls.find(c => c[0] === '/api/history/label')![1]).toEqual({ moment_id: 1, label: 'Wholesome', on: true })
    const off = within(r).getByRole('button', { name: 'Take off Funny' })
    expect(off.getAttribute('title')).toBe('Take this label off. It stays off.')
    fireEvent.click(off)
    await waitFor(() => expect(calls.filter(c => c[0] === '/api/history/label')).toHaveLength(2))
    expect(calls.filter(c => c[0] === '/api/history/label')[1]![1]).toEqual({ moment_id: 1, label: 'Funny', on: false })
    await waitFor(() => expect(within(r).queryByRole('button', { name: 'Take off Funny' })).toBeNull())
  })
  it('filters go to the server and are kept for next time; Clear filters empties them', async () => {
    const calls = serve()
    show()
    await screen.findAllByTestId('history-row')
    fireEvent.change(screen.getByTestId('history-streamer'), { target: { value: 'jason' } })
    fireEvent.click(screen.getByTestId('history-stage-kept'))
    await waitFor(() => expect(listCalls(calls).at(-1)).toBe('/api/history?stages=kept&streamer=jason'))
    expect(screen.getByTestId('history-stage-kept').getAttribute('aria-pressed')).toBe('true')
    expect(JSON.parse(localStorage.getItem('vc_historyFilters') ?? '{}')).toMatchObject({ streamer: 'jason', stages: ['kept'] })
    fireEvent.click(screen.getByTestId('history-clear'))
    await waitFor(() => expect(listCalls(calls).at(-1)).toBe('/api/history'))
  })
  it('search waits for typing to pause, then asks once', async () => {
    const calls = serve()
    show()
    await screen.findAllByTestId('history-row')
    const box = screen.getByTestId('history-search')
    for (const v of ['d', 'dr', 'dra', 'drag']) fireEvent.change(box, { target: { value: v } })
    await waitFor(() => expect(listCalls(calls).at(-1)).toBe('/api/history?q=drag'))
    expect(listCalls(calls).filter(p => p.includes('q='))).toEqual(['/api/history?q=drag'])
  })
  it('only one account: no account filter', async () => {
    serve(p => (p.startsWith('/api/history/facets') ? { body: { ...FACETS, accounts: FACETS.accounts.slice(0, 1) } } : undefined))
    show()
    await screen.findAllByTestId('history-row')
    expect(screen.queryByTestId('history-account')).toBeNull()
    expect(screen.getByTestId('history-streamer')).toBeTruthy()
  })
})

describe('History: 5,000 moments', () => {
  const many = (offset: number, limit: number) => Array.from({ length: Math.max(0, Math.min(limit, 5000 - offset)) }, (_, i) => row(offset + i + 1))
  it('shows the first 100, then 100 more at a time, with how many of how many', async () => {
    const calls = serve(p => {
      if (!/^\/api\/history(\?|$)/.test(p)) return undefined
      const q = new URLSearchParams(p.split('?')[1] ?? '')
      const off = Number(q.get('offset') ?? 0), lim = Number(q.get('limit') ?? 100)
      return { body: { ...PAGE, total: 5000, offset: off, stages: { ...PAGE.stages, kept: 5000 }, rows: many(off, lim) } }
    })
    show()
    expect(await screen.findAllByTestId('history-row')).toHaveLength(100)
    expect(screen.getByTestId('history-count').textContent).toBe('5,000 moments')
    const more = screen.getByTestId('history-more')
    expect(more.textContent).toBe('Show 100 more')
    expect(more.parentElement!.textContent).toContain('100 of 5,000')
    fireEvent.click(more)
    await waitFor(() => expect(screen.getAllByTestId('history-row')).toHaveLength(200))
    expect(listCalls(calls).at(-1)).toBe('/api/history?offset=100&limit=100')
    fireEvent.click(screen.getByTestId('history-more'))
    await waitFor(() => expect(screen.getAllByTestId('history-row')).toHaveLength(300))
    expect(screen.getByTestId('history-more').parentElement!.textContent).toContain('300 of 5,000')
    // no moment twice, in order
    const ids = screen.getAllByTestId('history-row').map(r => Number(r.dataset.moment))
    expect(ids).toEqual(Array.from({ length: 300 }, (_, i) => i + 1))
  })
  it('a page that fails to load says so next to Show more, and the rows stay', async () => {
    serve(p => {
      if (!/^\/api\/history(\?|$)/.test(p)) return undefined
      if (p.includes('offset=')) return { status: 500, body: { error: 'Something went wrong: timed out' } }
      return { body: { ...PAGE, total: 5000, rows: many(0, 100) } }
    })
    show()
    await screen.findAllByTestId('history-row')
    fireEvent.click(screen.getByTestId('history-more'))
    expect((await screen.findByRole('alert')).textContent).toContain('timed out')
    expect(screen.getAllByTestId('history-row')).toHaveLength(100)
    expect((screen.getByTestId('history-more') as HTMLButtonElement).disabled).toBe(false)
  })
})

describe('History: saved questions', () => {
  it('the built-in ones apply their filters, and a second press clears them', async () => {
    const calls = serve()
    show()
    await screen.findAllByTestId('history-row')
    const [kept] = screen.getAllByTestId('history-question')
    expect(kept!.textContent).toBe('Kept, never posted')
    fireEvent.click(kept!)
    await waitFor(() => expect(listCalls(calls).at(-1)).toBe('/api/history?stages=kept%2Crendered'))
    expect(kept!.getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(kept!)
    await waitFor(() => expect(listCalls(calls).at(-1)).toBe('/api/history'))
  })
  it('saves the filters under a name; Escape puts the form away', async () => {
    const calls = serve()
    show()
    await screen.findAllByTestId('history-row')
    fireEvent.change(screen.getByTestId('history-game'), { target: { value: 'VALORANT' } })
    fireEvent.click(await screen.findByTestId('history-question-new'))
    const name = screen.getByTestId('history-question-name')
    expect(document.activeElement).toBe(name)
    fireEvent.keyDown(name, { key: 'Escape' })
    expect(screen.queryByTestId('history-question-name')).toBeNull()
    fireEvent.click(screen.getByTestId('history-question-new'))
    fireEvent.change(screen.getByTestId('history-question-name'), { target: { value: 'Valorant wins' } })
    fireEvent.click(screen.getByTestId('history-question-save'))
    await waitFor(() => expect(calls.some(c => c[0] === '/api/history/question')).toBe(true))
    const sent = calls.find(c => c[0] === '/api/history/question')![1]!
    expect(sent.name).toBe('Valorant wins')
    expect((sent.filters as Record<string, unknown>).game).toBe('VALORANT')
  })
})

describe('History: keyboard', () => {
  it('the tabs: arrow keys move between them, with only the selected one in the Tab order', async () => {
    serve()
    show()
    await screen.findAllByTestId('history-row')
    const moments = screen.getByRole('tab', { name: /Moments/ }), confirm = screen.getByRole('tab', { name: /To confirm/ })
    expect(moments.getAttribute('aria-selected')).toBe('true')
    expect(moments.tabIndex).toBe(0)
    expect(confirm.tabIndex).toBe(-1)
    expect(confirm.textContent).toBe('To confirm 2')
    moments.focus()
    fireEvent.keyDown(moments, { key: 'ArrowLeft' })          // round to the last one
    expect(confirm.getAttribute('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(confirm)
    expect(confirm.tabIndex).toBe(0)
    expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe(confirm.id)
    fireEvent.keyDown(confirm, { key: 'ArrowRight' })
    expect(document.activeElement).toBe(moments)
    expect(moments.getAttribute('aria-selected')).toBe('true')
  })
  it('every control is a real button, link, field or select: nothing clickable that the keyboard can’t reach', async () => {
    serve()
    show()
    const r = (await screen.findAllByTestId('history-row'))[0]!
    fireEvent.click(within(r).getByTestId('history-open'))
    fireEvent.click(screen.getByTestId('history-analytics-toggle'))
    await screen.findByTestId('history-analytics')
    const view = screen.getByRole('region', { name: 'History' })
    for (const el of view.querySelectorAll<HTMLElement>('[onclick], [data-testid]')) {
      if (el.tagName === 'DIV' || el.tagName === 'SPAN' || el.tagName === 'LI' || el.tagName === 'P' || el.tagName === 'UL' || el.tagName === 'SECTION' || el.tagName === 'TABLE') continue
      expect(['BUTTON', 'A', 'INPUT', 'SELECT', 'TEXTAREA'], `${el.tagName} ${el.dataset.testid}`).toContain(el.tagName)
    }
    // every field has a name a screen reader says
    for (const el of view.querySelectorAll<HTMLElement>('input, select')) {
      const named = el.getAttribute('aria-label') || el.closest('label')?.textContent?.trim()
      expect(named, el.outerHTML).toBeTruthy()
    }
    // icon-only buttons say what they do
    for (const b of view.querySelectorAll<HTMLButtonElement>('button')) {
      expect((b.getAttribute('aria-label') || b.textContent || '').trim(), b.outerHTML).not.toBe('')
    }
  })
})

describe('History: how they did (§7)', () => {
  it('opens on asking, with the middle post, groups of 8 or more, and the few listed apart', async () => {
    const calls = serve()
    show()
    await screen.findAllByTestId('history-row')
    expect(calls.some(c => c[0].startsWith('/api/history/analytics'))).toBe(false)
    fireEvent.click(screen.getByTestId('history-analytics-toggle'))
    const a = await screen.findByTestId('history-analytics')
    expect(a.textContent).toContain('Better than 46% is the middle of 669 posts of these moments')
    const sp = within(a).getByTestId('history-split')
    expect(sp.textContent).toContain('jason · below your usual')
    expect(sp.textContent).toContain('meily · above your usual')
    expect(within(a).getByTestId('history-few').textContent).toBe('Not enough posts yet (under 8): cinna (5)')
    expect(within(a).getByTestId('history-settings-need').textContent).toContain('Pick one streamer')
    expect(screen.getByTestId('history-analytics-toggle').getAttribute('aria-expanded')).toBe('true')
  })
  it('6.14.0: why you skipped, and how much was kept of what each version found; a row says both', async () => {
    const picks = { reasons: [{ label: 'Needs context', n: 7 }], unsaid: 12, min: 20,
      versions: [{ name: '6.14.0', decided: 40, kept: 55 }], few: [{ name: '6.15.0', decided: 3 }] }
    serve(p => (p.startsWith('/api/history/analytics') ? { body: { posts: 0, splits: [], picks } }
      : p === '/api/history' ? { body: { ...PAGE, rows: [row(2, { skip_why: 'Needs context', found_by: '6.14.0' })] } } : undefined))
    show()
    fireEvent.click(await screen.findByTestId('history-open'))
    expect(screen.getByTestId('history-picked').textContent).toBe('You skipped it: needs context · Found by Clip Radar 6.14.0')
    fireEvent.click(screen.getByTestId('history-analytics-toggle'))
    const t = (await screen.findByTestId('history-picks')).textContent
    expect(t).toContain('Needs context7')
    expect(t).toContain('12 more skipped without a reason.')
    expect(t).toContain('6.14.055%40')
    expect(t).toContain('Not enough picks yet (under 20): 6.15.0 (3)')
  })
  it('no numbers yet: says so; an error: says what went wrong', async () => {
    let reply: Reply = { body: { posts: 0, splits: [] } }
    serve(p => (p.startsWith('/api/history/analytics') ? reply : undefined))
    show()
    await screen.findAllByTestId('history-row')
    fireEvent.click(screen.getByTestId('history-analytics-toggle'))
    expect((await screen.findByTestId('history-analytics-none')).textContent).toMatch(/None of these moments/)
    // a later answer failing (other filters): the error shows, not the older answer
    reply = { status: 500, body: { error: 'Something went wrong: locked' } }
    fireEvent.change(screen.getByTestId('history-streamer'), { target: { value: 'meily' } })
    expect((await screen.findByTestId('history-analytics-error')).textContent).toContain('locked')
  })
})

describe('History: To confirm (§6)', () => {
  const openConfirm = async () => {
    await screen.findAllByTestId('history-row')
    fireEvent.click(screen.getByTestId('history-tab-confirm'))
  }
  it('shows the coverage line, suggestions to answer and posts to give a streamer', async () => {
    serve()
    show()
    await openConfirm()
    expect((await screen.findByTestId('history-coverage')).textContent).toBe('10 posts: 6 linked to a moment, 2 to a streamer only, 2 not yet')
    const s = await screen.findByTestId('confirm-suggestion')
    expect(s.textContent).toContain('he jumped off the roof')
    expect(s.textContent).toContain('He jumped')
    expect(s.textContent).toContain('Same words: jumped, roof')
    const g = screen.getByTestId('which-group')
    expect(g.textContent).toContain('#silkyclips')
    expect((within(g).getByTestId('which-name') as HTMLInputElement).value).toBe('silkyclips')
  })
  it('Yes links it, No rejects it, and both ask again so the list moves on', async () => {
    const calls = serve()
    show()
    await openConfirm()
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls.some(c => c[0] === '/api/history/match')).toBe(true))
    expect(calls.find(c => c[0] === '/api/history/match')![1]).toEqual({ post_id: 'tiktok:OLD2', level: 'moment', target: '1', state: 'confirmed' })
    await waitFor(() => expect(calls.filter(c => c[0] === '/api/history/confirm').length).toBe(2))
    fireEvent.click(screen.getByTestId('confirm-no'))
    await waitFor(() => expect(calls.filter(c => c[0] === '/api/history/match')).toHaveLength(2))
    expect(calls.filter(c => c[0] === '/api/history/match')[1]![1]).toMatchObject({ state: 'rejected' })
  })
  it('a hashtag group gets its streamer at once', async () => {
    const calls = serve()
    show()
    await openConfirm()
    const g = await screen.findByTestId('which-group')
    fireEvent.click(within(g).getByTestId('which-assign'))
    await waitFor(() => expect(calls.some(c => c[0] === '/api/history/assign')).toBe(true))
    expect(calls.find(c => c[0] === '/api/history/assign')![1]).toEqual({ post_ids: ['tiktok:OLD1'], streamer: 'silkyclips' })
  })
  it('nothing to confirm: says so; loading and an error say so too', async () => {
    let reply: Reply | Promise<Reply> = new Promise(() => {})
    serve(p => (p.startsWith('/api/history/confirm') ? reply : undefined))
    const v = show()
    await openConfirm()
    expect(screen.getByTestId('confirm-loading').getAttribute('aria-busy')).toBe('true')
    v.unmount()
    reply = { body: { ...CONFIRM, suggestions: [], which: { posts: 0, groups: [], untagged: [] } } }
    show()
    await openConfirm()
    expect(within(await screen.findByTestId('confirm-empty')).getByRole('heading').textContent).toBe('Nothing to confirm')
    cleanup()
    reply = { status: 500, body: { error: 'Something went wrong: busy' } }
    show()
    await openConfirm()
    expect((await screen.findByTestId('confirm-error')).textContent).toContain('busy')
  })
})

/** WCAG 2.x contrast of the History screen's text, from the colour tokens (a real browser checks it too:
 *  tests/test_web_a11y.py runs axe-core on History). Any colour the History styles give text must be one checked here. */
describe('History: contrast', () => {
  const css = (f: string) => readFileSync(resolve(__dirname, '../../styles', f), 'utf8')
  const tokens = Object.fromEntries([...css('tokens.css').matchAll(/--([a-z0-9-]+):\s*(#[0-9a-f]{6})/gi)].map(m => [m[1]!, m[2]!]))
  const lum = (hex: string) => {
    const c = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(v => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    return 0.2126 * c[0]! + 0.7152 * c[1]! + 0.0722 * c[2]!
  }
  const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x! + 0.05) / (y! + 0.05) }
  const TEXT: Record<string, string> = { tx0: tokens.tx0!, tx1: tokens.tx1!, tx2: tokens.tx2!, ok: tokens.accent! }
  const SURFACES = ['bg0', 'bg1', 'bg2', 'bg3']

  it('every text colour History uses is 4.5:1 or more on every surface it can sit on', () => {
    for (const [name, fg] of Object.entries(TEXT)) {
      for (const s of SURFACES) expect(ratio(fg, tokens[s]!), `${name} on ${s}`).toBeGreaterThanOrEqual(4.5)
    }
  })
  it('the History styles give text no other colour', () => {
    const block = css('app.css').split('6.11.0 (Phase 5): History')[1] ?? ''
    expect(block.length).toBeGreaterThan(100)
    const used = [...block.matchAll(/(?<![-\w])color:\s*([^;}]+)/g)].map(m => m[1]!.trim())
    for (const u of used) {
      if (u === 'inherit') continue
      const v = /^var\(--([a-z0-9-]+)\)$/.exec(u)?.[1]
      expect(v && v in TEXT, `color: ${u}`).toBe(true)
    }
  })
})

// a stray timer from the search box mustn't run into the next test
afterEach(async () => { await act(async () => { await new Promise(r => setTimeout(r, 0)) }) })

describe('History: running jokes and compilations (6.15.0)', () => {
  const answers: Handler = p => p.startsWith('/api/history/running') ? { body: { streams: 9, phrases: [{ phrase: 'barrel monster', streams: 3, moments: 3, first: 1_790_000_000, last: 1_796_000_000 }] } }
    : p.startsWith('/api/history/callbacks') ? { body: { links: [{ phrase: 'barrel monster', count: 1, moments: [{ moment_id: 9, title: 'The kitchen', when: 1_790_000_000, start: 500, link: 'https://www.twitch.tv/videos/9?t=0h8m20s' }] }] } }
      : undefined
  it('running jokes need a streamer; a click searches the phrase in quotes', async () => {
    const calls = serve(answers)
    show()
    const btn = await screen.findByTestId('history-jokes-toggle', undefined, { timeout: 5000 })
    expect((btn as HTMLButtonElement).disabled).toBe(true)
    fireEvent.change(screen.getByTestId('history-streamer'), { target: { value: 'jason' } })
    fireEvent.click(screen.getByTestId('history-jokes-toggle'))
    const joke = await screen.findByTestId('history-joke')
    expect(joke.textContent).toContain('3 streams')
    fireEvent.click(joke)
    await waitFor(() => expect(listCalls(calls).at(-1)).toContain(new URLSearchParams({ q: '"barrel monster"' }).toString()))
  })
  it('what it missed: the share it suggested, and links to the rest', async () => {
    const calls = serve(p => p.startsWith('/api/history/missed') ? { body: { streams: 2, clipped: 40, found: 28, added: 1, missed: [
      { start: 500, end: 530, title: 'big miss', views: 900, clips: 1, added: false, streamer: 'jason', when: 1_790_000_000, why: 'below', link: 'https://www.twitch.tv/videos/9?t=0h8m20s' },
      { start: 10, end: 30, title: '', views: 0, clips: 0, added: true, streamer: 'jason', why: 'one from a newer version', link: '' }] } } : undefined)
    show()
    fireEvent.click(await screen.findByTestId('history-missed-toggle', undefined, { timeout: 5000 }))
    expect((await screen.findByTestId('history-missed-share')).textContent).toBe('Suggested 28 of 40 moments viewers clipped, on 2 streams')
    const rows = screen.getAllByTestId('history-missed-row')
    expect(rows[0]!.textContent).toMatch(/1 clip, 900 views · scored too low$/)
    expect(within(rows[0]!).getByRole('link').getAttribute('href')).toContain('t=0h8m20s')
    expect(rows[1]!.textContent).toMatch(/you added it$/)
    fireEvent.change(screen.getByTestId('history-streamer'), { target: { value: 'jason' } })
    await waitFor(() => expect(calls.some(c => JSON.stringify(c).includes('/api/history/missed?streamer=jason'))).toBe(true))
  })
  it('an open row says what it connects to, with a link', async () => {
    serve(answers)
    show()
    fireEvent.click((await screen.findAllByTestId('history-open', undefined, { timeout: 5000 }))[0]!)
    const c = await screen.findByTestId('history-connects')
    expect(c.textContent).toContain('“barrel monster” was also said in another moment')
    expect(within(c).getByRole('link').getAttribute('href')).toBe('https://www.twitch.tv/videos/9?t=0h8m20s')
  })
  it('6.24.0: ticked clips go in the video on Compilations, and stay when the filters change', async () => {
    const page = { ...PAGE, rows: [POSTED, row(2, { versions: POSTED.versions }), PAGE.rows[2]] }
    serve((p, b) => (/^\/api\/history(\?|$)/.test(p) ? { body: page } : answers(p, b)))
    show()
    await screen.findAllByTestId('history-row', undefined, { timeout: 5000 })
    fireEvent.click(screen.getByTestId('history-compile'))
    const ticks = screen.getAllByTestId<HTMLInputElement>('history-pick')
    expect(ticks.map(t => t.disabled)).toEqual([false, false, true])        // the last was never rendered
    fireEvent.click(ticks[1]!)
    fireEvent.click(ticks[0]!)
    expect(screen.getByTestId('history-picking').textContent).toContain('2 clips in your compilation')
    expect(JSON.parse(localStorage.getItem('vc_compilationDraft')!).moments).toEqual([2, 1])
    expect(screen.getByTestId('history-to-compilations').getAttribute('href')).toBe('#compilations')
  })
})

describe('History: Whole streams (6.74.0)', () => {
  it('a tab of its own, in reach of the arrow keys, that searches what’s in the box', async () => {
    const calls = serve(p => (p.startsWith('/api/search/status') ? { body: { streams: 2 } } : p.startsWith('/api/search') ? { body: { streams: [] } } : undefined))
    show()
    fireEvent.keyDown(await screen.findByTestId('history-tab-moments'), { key: 'ArrowRight' })
    expect(screen.getByTestId('history-tab-streams').getAttribute('aria-selected')).toBe('true')
    fireEvent.change(screen.getByTestId('history-search'), { target: { value: 'roof' } })
    await waitFor(() => expect(calls.some(c => c[0].startsWith('/api/search?q=roof'))).toBe(true))
    fireEvent.keyDown(screen.getByTestId('history-tab-streams'), { key: 'ArrowRight' })
    expect(screen.getByTestId('history-tab-confirm').getAttribute('aria-selected')).toBe('true')
    fireEvent.keyDown(screen.getByTestId('history-tab-confirm'), { key: 'ArrowLeft' })
    fireEvent.keyDown(screen.getByTestId('history-tab-streams'), { key: 'ArrowLeft' })
    expect(screen.getByTestId('history-tab-moments').getAttribute('aria-selected')).toBe('true')
  })
})
