import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { StreamersView } from './StreamersView'
import { sortRows } from './streamers'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); location.hash = '' })

const row = (name: string, more: object = {}) => ({ name, display: '', status: '', status_word: 'Not contacted', moments: 4, kept: 2,
  streams: 1, posts: 0, long_posts: 0, median_pct: null, pct_n: 0, median_views: null, target: false, merged: [] as string[], ...more })
const ROWS = [
  row('jason', { posts: 12, median_pct: 61, pct_n: 9, median_views: 6000, status: 'approved', status_word: 'Approved', target: true, streams: 7 }),
  row('mira', { posts: 3, median_pct: 80, pct_n: 3, median_views: 1500, status: 'declined', status_word: 'Declined' }),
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
  twitch: 'jason', vod_views: null,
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
  it('every streamer, most posts first, with status, median views and against your usual', async () => {
    serve(() => ({ body: { rows: ROWS, ledger: 'ok' } }))
    show()
    const rows = await screen.findAllByTestId('streamers-row')
    expect(rows.map(r => r.dataset.name)).toEqual(['jason', 'kai', 'mira', 'oneoff'])
    const j = rows[0]!
    expect(within(j).getByRole('link', { name: 'jason' }).getAttribute('href')).toBe('#streamers/jason')
    expect(j.textContent).toContain('Approved')
    expect(j.textContent).toContain('6k')
    expect(j.textContent).toContain('Better than 61%')
    expect(within(rows[1]!).getByText('Not enough posts yet')).toBeTruthy()
    expect(j.querySelectorAll('td').length).toBe(6)               // a tick to merge; no agreement column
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
      log: [], learned: null, games: [], channels: [] } }))
    show('jason')
    expect((await screen.findByTestId('streamer-pct')).textContent).toContain('No posts yet')
    expect(screen.queryByTestId('streamer-takedowns')).toBeNull()
    expect(screen.queryByTestId('streamer-vod')).toBeNull()
    expect(screen.queryByTestId('streamer-agreements')).toBeNull()
    expect(screen.getByTestId('streamer-log').textContent).toContain('Nothing logged yet')
  })
  it('long: a long log all shows', async () => {
    const log = Array.from({ length: 200 }, (_, i) => ({ id: i + 1, note: `Note ${i}`, at: 1_790_000_000 + i * 86400 }))
    pageServer(() => ({ body: { ...PAGE, log } }))
    show('jason')
    expect(within(await screen.findByTestId('streamer-log-list')).getAllByRole('listitem').length).toBe(200)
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

describe('Merging duplicate streamers (6.11.0)', () => {
  const SAME = [{ names: ['jason', 'jasonvod'], keep: 'jason', why: 'name', display: ['jason', '@jasonvod'] }]
  const LIST = [...ROWS, row('jasonvod', { display: '@jasonvod', posts: 2, status: 'declined', status_word: 'Declined' })]
  const merged = { ...PAGE, merged: [{ name: 'jasonvod', display: '@jasonvod', at: 1_796_000_000, into: 'jason', status: 'declined',
    status_word: 'Declined', notes: 'the vod channel', collaborators: '', others: '' }],
    log: [{ id: 3, note: 'their vod channel replied', at: 1_796_100_000, from: 'jasonvod' }, ...PAGE.log] }

  it('Possibly the same streamer: listed with Merge and Not the same; Not the same is sent and the list asked again', async () => {
    let same = SAME
    const calls = serve(p => (p === '/api/streamers/not-same' ? (same = [], { body: { rows: LIST, same: [], ledger: 'ok' } })
      : { body: { rows: LIST, same, ledger: 'ok' } }))
    show()
    const panel = await screen.findByTestId('streamers-same')
    expect(within(panel).getByRole('heading').textContent).toContain('Possibly the same streamer')
    const g = within(panel).getByTestId('streamers-same-group')
    expect(g.textContent).toContain('jason, @jasonvod')
    expect(g.textContent).toContain('same name')
    fireEvent.click(within(g).getByRole('button', { name: 'jason, @jasonvod are not the same' }))
    await waitFor(() => expect(screen.queryByTestId('streamers-same')).toBeNull())
    expect(calls.find(c => c[0] === '/api/streamers/not-same')?.[1]).toEqual({ names: ['jason', 'jasonvod'] })
    expect(await screen.findByText(/won't be suggested again/)).toBeTruthy()
  })

  it('a suggestion opens the dialog with its names, the suggested one to keep, and what stays', async () => {
    const calls = serve(p => (p === '/api/streamers/merge' ? { body: merged } : { body: { rows: LIST, same: SAME, ledger: 'ok' } }))
    show()
    fireEvent.click(await screen.findByTestId('streamers-same-merge'))
    const d = screen.getByRole('dialog', { name: 'Merge streamers' })
    const keep = within(d).getByRole('group', { name: 'Name to keep' })
    expect(within(keep).getAllByRole('radio').map(r => (r as HTMLInputElement).value)).toEqual(['jason', 'jasonvod'])
    expect((within(keep).getByRole('radio', { name: /^jason/ }) as HTMLInputElement).checked).toBe(true)
    expect(d.textContent).toContain("jason's status (Approved) stays")
    expect(d.textContent).toContain("@jasonvod's status and notes are kept with it")
    expect(d.textContent).toContain('Nothing is deleted')
    fireEvent.click(within(d).getByTestId('merge-ok'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(calls.find(c => c[0] === '/api/streamers/merge')?.[1]).toEqual({ names: ['jason', 'jasonvod'], keep: 'jason' })
    expect(await screen.findByText('Merged into Jason.')).toBeTruthy()
  })

  it('tick two or more to merge; the name to keep can be changed; a refusal shows in the dialog', async () => {
    const calls = serve(p => (p === '/api/streamers/merge' ? { status: 400, body: { error: 'Pick at least two different streamers to merge.' } }
      : { body: { rows: LIST, same: [], ledger: 'ok' } }))
    show()
    await screen.findAllByTestId('streamers-row')
    const merge = screen.getByTestId('streamers-merge') as HTMLButtonElement
    expect(merge.disabled).toBe(true)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Tick mira to merge' }))
    expect(merge.disabled).toBe(true)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Tick kai to merge' }))
    expect(merge.disabled).toBe(false)
    expect(merge.textContent).toBe('Merge 2')
    expect(location.hash).toBe('')                    // ticking a row doesn't open its page
    fireEvent.click(merge)
    const d = screen.getByRole('dialog')
    fireEvent.click(within(d).getByRole('radio', { name: /^kai/ }))
    expect(within(d).getByTestId('merge-ok').textContent).toBe('Merge into kai')
    fireEvent.click(within(d).getByTestId('merge-ok'))
    expect((await within(d).findByTestId('merge-why')).textContent).toContain('two different')
    expect(calls.find(c => c[0] === '/api/streamers/merge')?.[1]).toEqual({ names: ['mira', 'kai'], keep: 'kai' })
  })

  it('keyboard: the dialog takes the focus, keeps it, and Escape closes it, back where it was', async () => {
    serve(() => ({ body: { rows: LIST, same: SAME, ledger: 'ok' } }))
    show()
    const open = await screen.findByTestId('streamers-same-merge')
    open.focus()
    fireEvent.click(open)
    const d = screen.getByRole('dialog')
    expect(d.contains(document.activeElement)).toBe(true)
    expect((document.activeElement as HTMLInputElement).value).toBe('jason')
    for (let i = 0; i < 5; i++) {
      fireEvent.keyDown(document.activeElement!, { key: 'Tab' })
      expect(d.contains(document.activeElement)).toBe(true)
    }
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(open)
  })

  it('a row says what was merged into it', async () => {
    serve(() => ({ body: { rows: [row('jason', { merged: ['@jasonvod', 'jasonclips'] })], same: [], ledger: 'ok' } }))
    show()
    expect((await screen.findByTestId('streamers-row')).textContent).toContain('also @jasonvod, jasonclips')
  })

  it('a page: Merged in, with what was filled in for it, and Split; the log says where an entry came from', async () => {
    const calls = serve(p => (p === '/api/streamers/split' ? { body: PAGE } : p.startsWith('/api/streamers/page') ? { body: merged }
      : { body: { avg: null, n: 0, at: null, error: '', twitch: 'jason' } }))
    show('jason')
    const m = await screen.findByTestId('streamer-merged')
    expect(m.textContent).toContain('@jasonvod')
    expect(m.textContent).toContain('Status: Declined')
    expect(m.textContent).toContain('Notes: the vod channel')
    expect(screen.getByTestId('streamer-log-list').textContent).toContain('their vod channel replied · from jasonvod')
    fireEvent.click(within(m).getByRole('button', { name: 'Split @jasonvod from Jason' }))
    await waitFor(() => expect(screen.queryByTestId('streamer-merged')).toBeNull())
    expect(calls.find(c => c[0] === '/api/streamers/split')?.[1]).toEqual({ name: 'jasonvod' })
    expect(await screen.findByText('@jasonvod is counted on its own again.')).toBeTruthy()
  })

  it('a page: Merge with… picks the other streamer from the list, then merges', async () => {
    const calls = serve(p => (p === '/api/streamers' ? { body: { rows: LIST, same: [], ledger: 'ok' } }
      : p === '/api/streamers/merge' ? { body: merged } : p.startsWith('/api/streamers/page') ? { body: PAGE }
        : { body: { avg: null, n: 0, at: null, error: '', twitch: 'jason' } }))
    show('jason')
    fireEvent.click(await screen.findByTestId('streamer-merge'))
    const d = await screen.findByRole('dialog', { name: 'Merge jason with another streamer' })
    expect((within(d).getByTestId('merge-ok') as HTMLButtonElement).disabled).toBe(true)
    const pick = within(d).getByRole('combobox', { name: 'Merge with' })
    expect(within(pick).queryByRole('option', { name: /^jason \(/ })).toBeNull()      // not itself
    fireEvent.change(pick, { target: { value: 'jasonvod' } })
    fireEvent.click(within(d).getByTestId('merge-ok'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(calls.find(c => c[0] === '/api/streamers/merge')?.[1]).toEqual({ names: ['jason', 'jasonvod'], keep: 'jason' })
    expect(await screen.findByTestId('streamer-merged')).toBeTruthy()
  })

  it("a merged name's address becomes the kept streamer's", async () => {
    serve(p => (p.startsWith('/api/streamers/page') ? { body: merged } : { body: { avg: null, n: 0, at: null, error: '', twitch: 'jason' } }))
    show('jasonvod')
    await screen.findByTestId('streamer-merged')
    await waitFor(() => expect(location.hash).toBe('#streamers/jason'))
  })
})
