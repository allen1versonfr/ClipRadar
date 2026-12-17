import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { StreamersView } from './StreamersView'
import { sortRows } from './streamers'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); location.hash = '' })

const row = (name: string, more: object = {}) => ({ name, display: '', status: '', status_word: 'Not contacted', moments: 4, kept: 2,
  streams: 1, posts: 0, long_posts: 0, median_pct: null, pct_n: 0, median_views: null, agreement: 'none', target: false, ...more })
const ROWS = [
  row('jason', { posts: 12, median_pct: 61, pct_n: 9, median_views: 6000, status: 'approved', status_word: 'Approved', agreement: 'current', target: true, streams: 7 }),
  row('mira', { posts: 3, median_pct: 80, pct_n: 3, median_views: 1500, status: 'declined', status_word: 'Declined', agreement: 'ended' }),
  row('kai', { posts: 5, median_pct: null, status: 'contacted', status_word: 'Contacted' }),
  row('oneoff'),
]

const PAGE = {
  name: 'jason', display: 'Jason', status: 'approved', status_word: 'Approved', notes: 'Emailed', collaborators: 'mira', others: '',
  channels: [{ platform: 'twitch', channel: 'jason', source: 'https://www.twitch.tv/jason', target: true, on: true }],
  games: [{ game: 'Elden Ring', moments: 40, streams: 5 }, { game: 'Just Chatting', moments: 12, streams: 2 }],
  moments: { found: 52, kept: 20, streams: 7, posted: 11 }, first: 1_790_000_000, last: 1_795_000_000,
  stats: { posts: 12, made_here: 9, matched: 3, median_pct: 61, pct_n: 9, median_views: 6000, views_n: 12,
    long: { posts: 1, median_views: 900 }, takedowns: { removed: 1, restricted: 0 } },
  learned: { status: 'on', status_text: 'Learning from 40 picks', facts: { decisions: 40, kept: 20, skipped: 20, posted: 5, added: 0, reasons: [], trim: null },
    compare: [], learned: [{ label: 'Chat reaction', direction: 'up', strength: 'clearly' }], rules: [], method: '' },
  log: [{ id: 2, note: 'He replied', at: 1_796_000_000 }, { id: 1, note: 'Sent a DM', at: 1_795_500_000 }],
  agreements: [{ id: 7, platforms: ['tiktok'], accounts: [], monetisation: true, compilations: false, credit: 'Clip of @jason',
    start: '2026-12-01', end: '', revoked: '', note: '', in_force: true, state: 'In force' }],
  agreement: 'current', twitch: 'jason', vod_views: null,
  accounts: [{ key: 'tiktok:A', name: '@me', platform: 'tiktok' }, { key: 'youtube:B', name: 'Me', platform: 'youtube' }],
  statuses: [['', 'Not contacted'], ['contacted', 'Contacted'], ['replied', 'Replied'], ['approved', 'Approved'], ['declined', 'Declined']]
    .map(([value, label]) => ({ value, label })),
}

type Handler = (path: string, body?: Record<string, unknown>) => { status?: number; body: unknown } | Promise<{ status?: number; body: unknown }>
function serve(h: Handler) {
  const calls: Array<[string, Record<string, unknown> | undefined]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
    calls.push([path, body])
    const r = await h(path, body)
    return new Response(JSON.stringify(r.body), { status: r.status ?? 200 })
  }))
  return calls
}
const show = (name?: string) => render(<ConfirmProvider><ToastProvider><StreamersView name={name} /></ToastProvider></ConfirmProvider>)

describe('Streamers list (6.9.0)', () => {
  it('loading: a quiet line, marked busy', () => {
    serve(() => new Promise(() => {}))
    show()
    expect(screen.getByTestId('streamers-loading').textContent).toBe('Loading…')
    expect(screen.getByRole('region', { name: 'Streamers' }).getAttribute('aria-busy')).toBe('true')
  })
  it('error: says what went wrong', async () => {
    serve(() => ({ status: 500, body: { error: 'Something went wrong: disk full' } }))
    show()
    expect((await screen.findByTestId('streamers-error')).textContent).toBe('Something went wrong: disk full')
  })
  it('empty: says what the screen is for and where to start', async () => {
    serve(() => ({ body: { rows: [], ledger: 'ok' } }))
    show()
    const e = await screen.findByTestId('streamers-empty')
    expect(within(e).getByRole('heading').textContent).toBe('No streamers yet')
    expect(within(e).getByRole('link').getAttribute('href')).toBe('#home')
  })
  it('history off: says so instead of an empty list', async () => {
    serve(() => ({ body: { rows: [], ledger: 'off' } }))
    show()
    expect((await screen.findByTestId('streamers-off')).textContent).toMatch(/switched off/)
  })
  it('every streamer, most posts first, with status, median views, against your usual and agreement', async () => {
    serve(() => ({ body: { rows: ROWS, ledger: 'ok' } }))
    show()
    const rows = await screen.findAllByTestId('streamers-row')
    expect(rows.map(r => r.dataset.name)).toEqual(['jason', 'kai', 'mira', 'oneoff'])
    const j = rows[0]!
    expect(within(j).getByRole('link', { name: 'jason' }).getAttribute('href')).toBe('#streamers/jason')
    expect(j.textContent).toContain('Approved')
    expect(j.textContent).toContain('6k')
    expect(j.textContent).toContain('Better than 61%')
    expect(j.textContent).toContain('In force')
    expect(within(rows[1]!).getByText('Not enough posts yet')).toBeTruthy()
    expect(within(rows[2]!).getByText('Ended').className).toBe('st-wide warn-tx')
  })
  it('sorts by status and by median pct, and remembers the choice', async () => {
    serve(() => ({ body: { rows: ROWS, ledger: 'ok' } }))
    show()
    await screen.findAllByTestId('streamers-row')
    fireEvent.click(screen.getByRole('radio', { name: 'Status' }))
    expect(screen.getAllByTestId('streamers-row').map(r => r.dataset.name)).toEqual(['jason', 'kai', 'mira', 'oneoff'])
    fireEvent.click(screen.getByRole('radio', { name: 'Against your usual' }))
    expect(screen.getAllByTestId('streamers-row').map(r => r.dataset.name)).toEqual(['mira', 'jason', 'kai', 'oneoff'])
    expect(JSON.parse(localStorage.getItem('vc_streamersSort') ?? '""')).toBe('pct')
  })
  it('status order: approved, replied, contacted, declined, then not contacted', () => {
    const r = sortRows([row('a'), row('b', { status: 'declined' }), row('c', { status: 'replied' }), row('d', { status: 'approved' }),
      row('e', { status: 'contacted' })], 'status')
    expect(r.map(x => x.name)).toEqual(['d', 'c', 'e', 'b', 'a'])
  })
  it('finds a streamer by name, and says when none matches', async () => {
    serve(() => ({ body: { rows: ROWS, ledger: 'ok' } }))
    show()
    await screen.findAllByTestId('streamers-row')
    fireEvent.change(screen.getByTestId('streamers-find'), { target: { value: 'MI' } })
    expect(screen.getAllByTestId('streamers-row').map(r => r.dataset.name)).toEqual(['mira'])
    fireEvent.change(screen.getByTestId('streamers-find'), { target: { value: 'zzz' } })
    expect(screen.getByTestId('streamers-nomatch').textContent).toBe('No streamer matches “zzz”.')
  })
  it('long: 600 streamers render, sorted', async () => {
    const many = Array.from({ length: 600 }, (_, i) => row(`s${String(i).padStart(3, '0')}`, { posts: i % 50, median_pct: i % 100 }))
    serve(() => ({ body: { rows: many, ledger: 'ok' } }))
    show()
    const rows = await screen.findAllByTestId('streamers-row')
    expect(rows.length).toBe(600)
    expect(rows[0]!.textContent).toContain('49')
  })
  it('keyboard: each streamer is a link in the tab order, and the sort is a radio group of buttons', async () => {
    serve(() => ({ body: { rows: ROWS, ledger: 'ok' } }))
    show()
    await screen.findAllByTestId('streamers-row')
    const link = screen.getByRole('link', { name: 'mira' })
    link.focus()
    expect(document.activeElement).toBe(link)
    expect(link.tabIndex).toBe(0)
    const status = screen.getByRole('radio', { name: 'Status' })
    expect(status.tagName).toBe('BUTTON')                 // Enter and Space press it
    status.focus()
    fireEvent.click(status)
    expect(status.getAttribute('aria-checked')).toBe('true')
  })
  it('a row opens the streamer page', async () => {
    serve(() => ({ body: { rows: ROWS, ledger: 'ok' } }))
    show()
    const rows = await screen.findAllByTestId('streamers-row')
    fireEvent.click(rows[2]!.querySelector('td:nth-child(3)')!)
    expect(location.hash).toBe('#streamers/mira')
  })
})

describe('A streamer page (6.9.0)', () => {
  const pageServer = (more: Handler = () => ({ body: PAGE })) => serve((path, body) => {
    if (path.startsWith('/api/streamers/vod-views')) return { body: { avg: 5400, n: 20, at: 1_796_000_000, asked: 1_796_000_000, error: '', twitch: 'jason' } }
    return more(path, body)
  })
  it('loading, then the focal number: your posts of them against your usual', async () => {
    pageServer()
    show('jason')
    expect(screen.getByTestId('streamer-loading')).toBeTruthy()
    const pct = await screen.findByTestId('streamer-pct')
    expect(pct.textContent).toContain('Better than 61%')
    expect(pct.className).toContain('big')
    expect(screen.getByTestId('streamer-views').textContent).toContain('6k')
    expect(screen.getByTestId('streamer-posts').textContent).toContain('9 from clips made here, 3 matched by caption, and 1 long video')
    expect(screen.getByTestId('streamer-moments').textContent).toContain('20 kept, 11 posted, from 7 streams')
    expect(screen.getByTestId('streamer-takedowns').textContent).toContain('1 removed')
    expect(screen.getByTestId('streamer-knows').textContent).toContain('Elden Ring')
    expect(screen.getByTestId('streamer-learned').textContent).toContain('Chat reaction moves clips up clearly')
    await waitFor(() => expect(screen.getByTestId('streamer-vod').textContent).toContain('5.4k'))
    expect(screen.getByTestId('streamer-vod').textContent).toContain('average of 20 broadcasts')
  })
  it('Twitch is asked quietly while the page is shown', async () => {
    let answer: (v: unknown) => void = () => {}
    serve(path => path.startsWith('/api/streamers/vod-views')
      ? new Promise(r => { answer = v => r({ body: v }) }) : { body: PAGE })
    show('jason')
    await waitFor(() => expect(screen.getByTestId('streamer-vod').textContent).toContain('Reading Twitch…'))
    expect(screen.getByTestId('streamer-vod').getAttribute('aria-busy')).toBe('true')
    expect(screen.getByTestId('streamer-vod').className).not.toContain('err')
    await act(async () => { answer({ avg: null, n: 0, at: 1_796_000_000, error: 'Twitch lists no past broadcasts for this channel.', twitch: 'jason' }) })
    expect(screen.getByTestId('streamer-vod').textContent).toContain('NoneTwitch lists no past broadcasts for this channel. Read')
  })
  it("error: says what went wrong; a name Clip Radar doesn't know says how a page starts", async () => {
    serve(() => ({ status: 409, body: { error: "Clip Radar's history isn't available right now." } }))
    show('jason')
    expect((await screen.findByTestId('streamer-error')).textContent).toBe("Clip Radar's history isn't available right now.")
    cleanup()
    serve(() => ({ status: 404, body: { error: "Clip Radar doesn't know a streamer by that name." } }))
    show('nobody')
    expect((await screen.findByTestId('streamer-missing')).textContent).toMatch(/starts once it finds moments/)
  })
  it('empty: a streamer with nothing posted says so, not 0%', async () => {
    pageServer(() => ({ body: { ...PAGE, twitch: '', stats: { ...PAGE.stats, posts: 0, made_here: 0, matched: 0, median_pct: null, pct_n: 0,
      median_views: null, views_n: 0, long: { posts: 0, median_views: null }, takedowns: { removed: 0, restricted: 0 } },
      agreements: [], log: [], learned: null, games: [], channels: [] } }))
    show('jason')
    expect((await screen.findByTestId('streamer-pct')).textContent).toContain('No posts yet')
    expect(screen.queryByTestId('streamer-takedowns')).toBeNull()
    expect(screen.queryByTestId('streamer-vod')).toBeNull()
    expect(screen.getByTestId('streamer-agreements').textContent).toContain('None on file')
    expect(screen.getByTestId('streamer-log').textContent).toContain('Nothing logged yet')
  })
  it('long: a long log and many agreements all show', async () => {
    const log = Array.from({ length: 200 }, (_, i) => ({ id: i + 1, note: `Note ${i}`, at: 1_790_000_000 + i * 86400 }))
    const agreements = Array.from({ length: 30 }, (_, i) => ({ ...PAGE.agreements[0]!, id: i + 1 }))
    pageServer(() => ({ body: { ...PAGE, log, agreements } }))
    show('jason')
    expect(within(await screen.findByTestId('streamer-log-list')).getAllByRole('listitem').length).toBe(200)
    expect(screen.getAllByTestId('agreement').length).toBe(30)
  })
  it('the status is saved as soon as it is picked', async () => {
    const calls = pageServer((path, body) => ({ body: path === '/api/streamers/update' ? { ...PAGE, status: String(body?.status) } : PAGE }))
    show('jason')
    fireEvent.change(await screen.findByTestId('streamer-status'), { target: { value: 'declined' } })
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/streamers/update' && b?.status === 'declined' && b?.name === 'jason')).toBe(true))
  })
  it('notes save only when changed; the log takes a dated entry', async () => {
    const calls = pageServer()
    show('jason')
    const save = await screen.findByTestId('streamer-notes-save') as HTMLButtonElement
    expect(save.disabled).toBe(true)
    fireEvent.change(screen.getByTestId('streamer-notes-text'), { target: { value: 'Emailed, then a DM' } })
    expect(save.disabled).toBe(false)
    fireEvent.click(save)
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/streamers/update' && b?.notes === 'Emailed, then a DM')).toBe(true))
    fireEvent.change(screen.getByTestId('streamer-log-text'), { target: { value: 'Called' } })
    fireEvent.click(screen.getByTestId('streamer-log-add'))
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/streamers/log' && b?.note === 'Called' && /^\d{4}-\d\d-\d\d$/.test(String(b?.day)))).toBe(true))
  })
  it('adds an agreement: platforms, the accounts of those platforms, credit text and dates, each explained on hover', async () => {
    const calls = pageServer()
    show('jason')
    fireEvent.click(await screen.findByTestId('agreement-add'))
    const form = screen.getByTestId('agreement-form')
    expect(within(form).getByText('@me')).toBeTruthy()
    fireEvent.click(within(form).getByTestId('agreement-youtube'))      // YouTube off: its account goes from the list
    expect(within(form).queryByText('Me')).toBeNull()
    fireEvent.change(within(form).getByTestId('agreement-credit'), { target: { value: 'via @jason' } })
    for (const label of ['Platforms it allows', 'Accounts it covers', 'They allow', 'Credit text', 'Ends']) {
      expect(form.querySelector(`[data-help="${label}"]`)).toBeTruthy()
    }
    fireEvent.click(within(form).getByTestId('agreement-save'))
    await waitFor(() => {
      const sent = calls.find(([p]) => p === '/api/streamers/agreement')?.[1]
      expect(sent?.agreement).toMatchObject({ platforms: ['tiktok'], accounts: [], credit: 'via @jason' })
    })
  })
  it('an agreement says its state; one no longer in force is coloured, as it makes Exports warn', async () => {
    pageServer(() => ({ body: { ...PAGE, agreement: 'ended', agreements: [{ ...PAGE.agreements[0]!, in_force: false, state: 'Ended on 31 Jan' }] } }))
    show('jason')
    const st = await screen.findByTestId('agreement-state')
    expect(st.textContent).toBe('Ended on 31 Jan')
    expect(st.className).toBe('warn-tx')
    expect(screen.getByTestId('agreement').textContent).toContain('TikTok · all your accounts')
  })
  it('Forget asks first, naming what goes; with their history, back to the list', async () => {
    const calls = pageServer((path) => ({ body: path === '/api/streamers/forget' ? { moments: 52, posts: 13 } : PAGE }))
    location.hash = '#streamers/jason'
    show('jason')
    fireEvent.click(within(await screen.findByTestId('streamer-forget')).getByText('Forget this streamer'))
    fireEvent.click(screen.getByTestId('streamer-forget-history'))
    fireEvent.click(screen.getByTestId('streamer-forget-go'))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog.textContent).toContain('52 moments and 13 posts')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Forget' }))
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/streamers/forget' && b?.history === true)).toBe(true))
    await waitFor(() => expect(location.hash).toBe('#streamers'))
  })
  it('keyboard: the status, notes, log and Forget are all reachable controls with labels', async () => {
    pageServer()
    show('jason')
    await screen.findByTestId('streamer-pct')
    expect(screen.getByLabelText(/Status/).tagName).toBe('SELECT')
    expect(screen.getByLabelText('Notes').tagName).toBe('TEXTAREA')
    expect(screen.getByLabelText('What happened').tagName).toBe('INPUT')
    expect(screen.getByRole('button', { name: 'Remove the entry of ' + new Date(1_796_000_000 * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) })).toBeTruthy()
    expect(screen.getByTestId('streamer-back').getAttribute('href')).toBe('#streamers')
  })
})
