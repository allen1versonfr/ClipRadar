import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { HistoryFacets } from '../../api/schemas'
import { ToastProvider } from '../../components/Toasts'
import { getPref, setPref } from '../../prefs'
import { EMPTY } from './history'
import { span, StreamSearch } from './StreamSearch'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); localStorage.clear(); location.hash = '' })

const line = (id: number, t: number, text: string[], more: object = {}) => ({ id, t, where: 'said', text, link: '', ...more })
const STREAM = { id: 7, streamer: 'jason', title: 'Late night', started: 1_796_000_000, length: 21_600, heard: 7800, video: true, more: { said: null, chat: null },
  lines: [line(1, 100, ['he ', 'jumped', ' off']), line(2, 3, ['JUMPED', ' lol'].reduce<string[]>((a, x) => [...a, x], ['']), { where: 'chat' })] }
const PAGE = { streams: [STREAM], cursor: '', back_to: null }
const clip = (id: number, more: object = {}) => ({ id, pid: 'p1', start: 90, end: 120, title: 'He jumped', post: 'x\n\n#a', ...more })

type Reply = { status?: number; body: unknown }
function serve(h: (path: string, body?: Record<string, unknown>) => Reply | undefined = () => undefined) {
  const calls: Array<[string, Record<string, unknown> | undefined]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
    calls.push([path, body])
    const r = h(path, body) ?? (path.startsWith('/api/search/status') ? { body: { state: 'ready', streams: 63, partly: 12, rate: 10 } }
      : path.startsWith('/api/search?') ? { body: PAGE } : path === '/api/safety' || path === '/api/titles' ? { body: {} } : { body: { ok: true } })
    return new Response(JSON.stringify(r.body), { status: r.status ?? 200 })
  }))
  return calls
}
const show = (q = 'jumped', f: object = {}) => render(<ToastProvider><StreamSearch f={{ ...EMPTY, q, ...f }} set={vi.fn()} facets={HistoryFacets.parse({})} /></ToastProvider>)
const searches = (calls: Array<[string, unknown]>) => calls.map(c => c[0]).filter(p => p.startsWith('/api/search?')).map(p => Object.fromEntries(new URLSearchParams(p.split('?')[1])))

describe('Whole streams: results', () => {
  it('each stream with its streamer, date and lines in time order, the words found marked', async () => {
    serve()
    show()
    const s = await screen.findByTestId('ss-stream')
    expect(within(s).getByRole('heading').textContent).toBe('Late night')
    expect(s.textContent).toContain('jason')
    expect(within(s).getAllByTestId('ss-line').map(x => x.textContent)).toEqual(['0:03Chat: JUMPED lolMake a clip here', '1:40he jumped offMake a clip here'])
    expect([...s.querySelectorAll('mark')].map(x => x.textContent)).toEqual(['JUMPED', 'jumped'])
  })
  it('text is only ever text', async () => {
    serve(p => (p.startsWith('/api/search?') ? { body: { ...PAGE, streams: [{ ...STREAM, lines: [line(1, 9, ['<img src=x> ', '<b>hi</b>', ''])] }] } } : undefined))
    show()
    expect((await screen.findByTestId('ss-play')).textContent).toBe('<img src=x> <b>hi</b>')
    expect(document.querySelector('.ss-lines img, .ss-lines b')).toBeNull()
  })
  it('plays from 5 seconds before, and from the start when there aren’t 5', async () => {
    serve()
    show()
    const [early, late] = await screen.findAllByTestId('ss-play')
    fireEvent.click(late!)
    let v = screen.getByTestId<HTMLVideoElement>('ss-video')
    expect(v.getAttribute('src')).toBe('/api/search/video/7')
    fireEvent.loadedMetadata(v)
    expect(v.currentTime).toBe(95)
    fireEvent.click(early!)
    v = screen.getByTestId<HTMLVideoElement>('ss-video')       // one player at a time
    fireEvent.loadedMetadata(v)
    expect(v.currentTime).toBe(0)
    fireEvent.error(v)
    expect(screen.getByText(/can’t play that video file/)).toBeTruthy()
  })
  it('asks with the filters, and said or chat', async () => {
    const calls = serve()
    show('"he jumped"', { streamer: 'jason', since: '2026-12-01' })
    await screen.findByTestId('ss-stream')
    expect(searches(calls)[0]).toEqual({ q: '"he jumped"', where: 'both', streamer: 'jason', since: '2026-12-01' })
    fireEvent.click(screen.getByRole('radio', { name: 'Chat' }))
    await waitFor(() => expect(searches(calls).at(-1)).toMatchObject({ where: 'chat' }))
  })
  it('goes on by itself until something is found, then only when asked', async () => {
    const calls = serve(p => {
      if (!p.startsWith('/api/search?')) return undefined
      const c = new URLSearchParams(p.split('?')[1]).get('cursor')
      return { body: c === null ? { streams: [], cursor: '5:1', back_to: 5 } : c === '5:1' ? { ...PAGE, cursor: '4:1', back_to: 1_796_000_000 }
        : { streams: [{ ...STREAM, id: 8, title: 'Older', lines: [line(9, 1, ['', 'jumped', ''])] }], cursor: '' } }
    })
    show()
    await screen.findByTestId('ss-stream')
    expect(searches(calls)).toHaveLength(2)
    fireEvent.click(screen.getByTestId('ss-older'))
    await waitFor(() => expect(screen.getAllByTestId('ss-stream')).toHaveLength(2))
    expect(screen.queryByTestId('ss-older')).toBeNull()
  })
  it('more lines of one stream join it', async () => {
    const calls = serve(p => (!p.startsWith('/api/search?') ? undefined : p.includes('stream=7') ? { body: { lines: [line(5, 200, ['', 'jumped', ' again'])], more: null } }
      : { body: { ...PAGE, streams: [{ ...STREAM, more: { said: 1, chat: null } }] } }))
    show()
    fireEvent.click(await screen.findByTestId('ss-more-said'))
    await waitFor(() => expect(screen.getAllByTestId('ss-line')).toHaveLength(3))
    expect(searches(calls).at(-1)).toMatchObject({ stream: '7', after: '1', where: 'said' })
    expect(screen.queryByTestId('ss-more-said')).toBeNull()
  })
})

describe('Whole streams: making clips', () => {
  const job = (result: unknown) => (p: string) => (p === '/api/search/clips' ? { body: { job: 'j1' } }
    : p === '/api/job/j1' ? { body: { id: 'j1', kind: 'searchclips', status: 'done', result } } : undefined)
  it('Make a clip here opens it in Moments, on that clip', async () => {
    const calls = serve(job({ clips: [{ pid: 'p1', moment_id: 3, clip: clip(12) }], failed: [] }))
    show()
    fireEvent.click((await screen.findAllByTestId('ss-make'))[1]!)
    await waitFor(() => expect(location.hash).toBe('#review/p1/12'))
    expect(calls.find(c => c[0] === '/api/search/clips')![1]).toMatchObject({ items: [{ stream: 7, t: 100, where: 'said' }], hear: false })
  })
  it('the lines you pick are kept as in Moments and join the compilation; a flagged one waits for you', async () => {
    const flagged = clip(13, { safety: { status: 'needs_review', flags: [] } })
    const calls = serve(job({ clips: [{ pid: 'p1', moment_id: 3, clip: clip(12) }, { pid: 'p1', moment_id: 4, clip: flagged }], failed: ['Gone one: its video isn’t on this PC any more.'] }))
    setPref('compilationDraft', { moments: [1, 3] })
    show()
    for (const b of await screen.findAllByRole('checkbox')) fireEvent.click(b)
    expect(screen.getByTestId('ss-bar').textContent).toContain('2 lines picked')
    fireEvent.click(screen.getByTestId('ss-compile'))
    await waitFor(() => expect(location.hash).toBe('#compilations'))
    expect(calls.find(c => c[0] === '/api/search/clips')![1]).toMatchObject({ hear: true })
    expect(calls.filter(c => c[0] === '/api/queue/add').map(c => (c[1]!.clip as { id: number }).id)).toEqual([12])
    expect(calls.filter(c => c[0] === '/api/feedback').map(c => c[1])).toEqual([{ pid: 'p1', clip: 12, action: 'keep' }])
    expect(getPref<{ moments: number[] }>('compilationDraft', { moments: [] }).moments).toEqual([1, 3])
    expect(screen.getByText(/1 clip left in Moments/)).toBeTruthy()
    expect(screen.getByText(/Gone one/)).toBeTruthy()
  })
  it('a job started before you left the screen is finished when you come back', async () => {
    setPref('streamSearchMake', { id: 'j1', what: 'clip' })
    serve(job({ clips: [{ pid: 'p1', moment_id: 3, clip: clip(12) }], failed: [] }))
    show('')
    await waitFor(() => expect(location.hash).toBe('#review/p1/12'))
    expect(getPref('streamSearchMake', 'x')).toBeNull()
  })
  it('one that failed says why, and the buttons come back', async () => {
    serve(p => (p === '/api/search/clips' ? { body: { job: 'j1' } } : p === '/api/job/j1' ? { body: { id: 'j1', kind: 'x', status: 'error', error: 'The file is damaged' } } : undefined))
    show()
    fireEvent.click((await screen.findAllByTestId('ss-make'))[0]!)
    expect(await screen.findByText('The file is damaged')).toBeTruthy()
    expect(screen.getAllByTestId<HTMLButtonElement>('ss-make')[0]!.disabled).toBe(false)
  })
})

describe('Whole streams: partly heard, gone, and its states', () => {
  it('says how much was heard, and Hear the rest starts it and can be stopped', async () => {
    const calls = serve(p => (p === '/api/search/hear' ? { body: { job: 'o1' } } : p === '/api/job/o1' ? { body: { id: 'o1', kind: 'x', status: 'done', result: { pid: 'p1', job: 'deep' } } }
      : p === '/api/job/deep' ? { body: { id: 'deep', kind: 'deepscan', status: 'running', step: 'Deep scan: 40%' } } : undefined))
    show()
    const b = await screen.findByTestId('ss-hear')
    expect(screen.getByText('Heard 2 h 10 min of 6 h')).toBeTruthy()
    await waitFor(() => expect(document.getElementById(b.getAttribute('aria-describedby')!)!.textContent).toContain('about 23 min on this PC'))
    fireEvent.click(b)
    await waitFor(() => expect(screen.getByTestId('ss-hearing').textContent).toContain('Hearing the rest of Late night: Deep scan: 40%'), { timeout: 5000 })
    fireEvent.click(screen.getByTestId('ss-hear-stop'))
    await waitFor(() => expect(calls.find(c => c[0] === '/api/cancel')?.[1]).toEqual({ job: 'deep' }))
  })
  it('all of it heard: nothing to offer', async () => {
    serve(p => (p.startsWith('/api/search?') ? { body: { ...PAGE, streams: [{ ...STREAM, heard: 21_590 }] } } : undefined))
    show()
    await screen.findByTestId('ss-stream')
    expect(screen.queryByTestId('ss-hear')).toBeNull()
  })
  it('the video gone: the line and its link stay, nothing that needs the video can be pressed', async () => {
    serve(p => (p.startsWith('/api/search?') ? { body: { ...PAGE, streams: [{ ...STREAM, video: false, lines: [line(1, 100, ['', 'jumped', ''], { link: 'https://www.twitch.tv/videos/1?t=0h1m40s' })] }] } } : undefined))
    show()
    expect((await screen.findByTestId('ss-gone')).textContent).toBe('Video not on this PC any more')
    expect(screen.queryByTestId('ss-play')).toBeNull()
    expect(screen.queryByTestId('ss-make')).toBeNull()
    expect(screen.getByRole<HTMLInputElement>('checkbox').disabled).toBe(true)
    expect(screen.getByTestId<HTMLButtonElement>('ss-hear').disabled).toBe(true)
    expect(screen.getByRole('link').getAttribute('href')).toBe('https://www.twitch.tv/videos/1?t=0h1m40s')
  })
  it('nothing typed: what it’s for, how much can be searched, and nothing is asked', async () => {
    const calls = serve()
    show('')
    await waitFor(() => expect(screen.getByTestId('ss-start').textContent).toContain('63 streams can be searched; 12 only partly heard so far.'))
    expect(searches(calls)).toHaveLength(0)
  })
  it('nothing found, an error with Try again, and still reading', async () => {
    let bad = true
    serve(p => (p.startsWith('/api/search?') ? (bad ? { status: 503, body: { error: 'The search is busy.' } } : { body: { streams: [], cursor: '' } })
      : p.startsWith('/api/search/status') ? { body: { state: 'filling', done: 12, total: 63 } } : undefined))
    show('"off the roof"')
    const e = await screen.findByTestId('ss-error')
    expect(e.textContent).toContain('The search is busy.')
    expect((await screen.findByTestId('ss-filling')).textContent).toBe('Reading your saved streams: 12 of 63. More will show up.')
    bad = false
    await act(async () => { fireEvent.click(within(e).getByRole('button', { name: 'Try again' })) })
    expect((await screen.findByTestId('ss-none')).textContent).toContain('Nobody said “off the roof” or wrote it in chat')
  })
  it('lengths in words', () => {
    expect([7800, 21_600, 2700, 20].map(span)).toEqual(['2 h 10 min', '6 h', '45 min', '1 min'])
  })
})
