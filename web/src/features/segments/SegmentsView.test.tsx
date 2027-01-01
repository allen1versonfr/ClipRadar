import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { SegmentsView } from './SegmentsView'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const seg = (id: string, name: string, start: number, end: number, on = true) => ({ id, name, start, end, cuts: [], gain_db: 0, on, lines: null })
const EDIT = { id: 'e1', name: 'Best bits', pid: 'p1', title: 'Friday stream', duration: 600, ver: 1, length: 50, open: true, exists: true,
  segments: [seg('a', 'Opening', 10, 40), seg('b', 'The fight', 100, 120), seg('c', 'Not used', 200, 210, false)], export_job: null, hear_job: null }

function server(calls: Array<[string, Record<string, unknown> | undefined]>) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    const body = path === '/api/segments' ? { edits: [EDIT] } : path.startsWith('/api/vodexport/words') ? { words: [], covered: [] }
      : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { job: 'j1', ok: true }
    return new Response(JSON.stringify(body), { status: 200 })
  })
}
const renderIt = () => render(<ToastProvider><ConfirmProvider><SegmentsView open="e1" /></ConfirmProvider></ToastProvider>)

describe('Segments (5.0.1: a video for each segment)', () => {
  it('5.45.0: moving the video by its own seek bar while paused moves "Set to"', async () => {
    vi.stubGlobal('fetch', server([]))
    renderIt()
    const v = await screen.findByTestId('segv-player') as HTMLVideoElement
    Object.defineProperty(v, 'paused', { configurable: true, get: () => true })
    fireEvent.click((await screen.findAllByTestId('segv-seg'))[0]!.querySelector('button')!)
    v.currentTime = 25
    await waitFor(() => expect(screen.getAllByText(/^Set to 0:25$/).length).toBeGreaterThan(0), { timeout: 2000 })
  })
  it('5.45.0: with the YouTube watermark on, Original says every frame is made again, not copied', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      const body = path === '/api/segments' ? { edits: [EDIT], watermark: true } : path.startsWith('/api/vodexport/words') ? { words: [], covered: [] }
        : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    await waitFor(() => expect(screen.getByTestId('segv-speed').textContent).toMatch(/watermark goes on these.*every frame is made again/))
    expect(screen.getByTestId('segv-speed').textContent).not.toMatch(/copied as it is/)
  })
  it('5.8.7: Clear list deletes every edit after asking; the videos and exports stay', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/segments' ? { edits: [EDIT, { ...EDIT, id: 'e2', name: 'More' }] }
        : path === '/api/segments/clear' ? { ok: true, removed: 2, busy: 0 }
        : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    fireEvent.click(await screen.findByTestId('segv-clear'))
    const ask = await screen.findByRole('alertdialog')
    expect(ask.textContent).toMatch(/Deletes all 2 edits and their segments. The videos and anything already exported stay/)
    fireEvent.click(screen.getByTestId('confirm-no'))
    expect(calls.some(([p]) => p === '/api/segments/clear')).toBe(false)
    fireEvent.click(screen.getByTestId('segv-clear'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls).toContainEqual(['/api/segments/clear', {}]))
    expect(await screen.findByText('Deleted 2 edits.')).toBeTruthy()
  })

  it('6.64.0: a save that failed says so, then it is tried again', async () => {
    let fails = true
    const base = server([])
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path !== '/api/segments/save') return base(path, init)
      return fails ? new Response('{"error":"disk full"}', { status: 500 }) : new Response('{"ok":true,"ver":2}', { status: 200 })
    }))
    renderIt()
    fireEvent.change(await screen.findByTestId('segv-name'), { target: { value: 'Renamed' } })
    await waitFor(() => expect(screen.getByTestId('segv-saved').textContent).toMatch(/^Not saved/), { timeout: 3000 })
    fails = false
    await waitFor(() => expect(screen.getByTestId('segv-saved').textContent).toBe('Saved'), { timeout: 8000 })
  }, 15000)

  it('exports each ticked segment as its own video by default', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', server(calls))
    renderIt()
    const btn = await screen.findByTestId('segv-export')
    expect(btn.textContent).toBe('Export 2 videos · 0:50')
    expect(btn.classList.contains('primary')).toBe(true)             // nothing to upload yet: the green one
    fireEvent.click(btn)
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/export')?.[1]).toMatchObject({ id: 'e1', mode: 'each', segment: '' }))
  })

  it('5.25.0: Merge ↓ joins a segment with the one under it, the gap between them left out; each is numbered', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', server(calls))
    renderIt()
    const rows = await screen.findAllByTestId('segv-seg')
    expect(rows.map(r => r.querySelector('.segv-num')?.textContent)).toEqual(['1', '2', '3'])
    expect(screen.getAllByTestId('segv-merge')).toHaveLength(2)                      // none on the last one
    fireEvent.click(screen.getByRole('button', { name: 'Merge Opening with the next segment' }))
    expect(screen.getAllByTestId('segv-seg')).toHaveLength(2)
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/save')?.[1]).toMatchObject({ id: 'e1',
      segments: [{ id: 'a', name: 'Opening', start: 10, end: 120, cuts: [[40, 100]] }, { id: 'c' }] }), { timeout: 3000 })
  })

  it('6.29.0: right-click a segment to split it at the playhead; the new one is picked, saved, and Ctrl+Z undoes it', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', server(calls))
    renderIt()
    const row = (await screen.findAllByTestId('segv-seg'))[0]!
    const v = await screen.findByTestId('segv-player') as HTMLVideoElement
    v.currentTime = 5                                                 // before it starts: greyed out, with why
    fireEvent.contextMenu(row)
    expect((screen.getByRole('menuitem') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByRole('menuitem').textContent).toMatch(/Move the playhead inside/)
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    expect(screen.queryByRole('menu')).toBeNull()
    v.currentTime = 25
    fireEvent.contextMenu(row)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Split at the playhead, 0:25' }))
    expect(screen.queryByRole('menu')).toBeNull()
    expect(screen.getAllByTestId('segv-seg')).toHaveLength(4)
    expect((screen.getByTestId('segv-seg-name') as HTMLInputElement).value).toBe('Opening part 2')
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/save')?.[1]).toMatchObject({ segments: [
      { id: 'a', name: 'Opening', start: 10, end: 25 }, { name: 'Opening part 2', start: 25, end: 40 }, { id: 'b' }, { id: 'c' }] }), { timeout: 3000 })
    fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true })
    expect(screen.getAllByTestId('segv-seg')).toHaveLength(3)
  })

  it('Ctrl+Z restores the previous segment arrangement and saves it', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', server(calls))
    renderIt()
    await screen.findAllByTestId('segv-seg')
    fireEvent.click(screen.getByRole('button', { name: 'Merge Opening with the next segment' }))
    expect(screen.getAllByTestId('segv-seg')).toHaveLength(2)
    fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true })
    expect(screen.getAllByTestId('segv-seg')).toHaveLength(3)
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/save')?.[1]).toMatchObject({ segments: EDIT.segments }))
  })

  it('5.41.0: merging two segments with different volumes says which volume the merged one kept', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      const body = path === '/api/segments' ? { edits: [{ ...EDIT, segments: [{ ...seg('a', 'Opening', 10, 40), gain_db: 3 }, seg('b', 'The fight', 100, 120)] }] }
        : path.startsWith('/api/vodexport/words') ? { words: [], covered: [] }
        : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    await screen.findAllByTestId('segv-seg')
    fireEvent.click(screen.getByRole('button', { name: 'Merge Opening with the next segment' }))
    expect(await screen.findByText(/Its volume is \+3 dB, the first one's; the second was 0 dB/)).toBeTruthy()
  })

  it('one segment can be exported on its own', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', server(calls))
    renderIt()
    fireEvent.click(await screen.findByTestId('segv-export-one'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/export')?.[1]).toMatchObject({ id: 'e1', segment: 'a' }))
  })

  it('or all joined into one video, as before', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', server(calls))
    renderIt()
    await screen.findByTestId('segv-export')
    fireEvent.click(screen.getByRole('radio', { name: 'All joined into one video' }))
    expect(screen.getByTestId('segv-export').textContent).toMatch(/^Export one video · 0:50/)
    fireEvent.click(screen.getByTestId('segv-export'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/export')?.[1]).toMatchObject({ mode: 'join' }))
  })

  it('5.1.3: each exported segment can go to YouTube', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    const done = { ...EDIT, export_job: { id: 'x', kind: 'segexport', status: 'done', step: '', progress: 1, log: [], warning: '',
      result: { folder: '/v/Segments/Best bits', length: 50, parts: 2, took: 3, files: [
        { name: 'Opening.mp4', length: 30, path: '/v/Segments/Best bits/Opening.mp4' },
        { name: 'The fight.mp4', length: 20, path: '/v/Segments/Best bits/The fight.mp4' }] } } }
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/segments' ? { edits: [done], youtube: {}, uploads: { youtube: true, publish: false } }
        : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ok: true, title: 'x', description: '' }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    const boxes = await screen.findAllByTestId('yt-box')
    expect(boxes).toHaveLength(2)
    expect((within(boxes[1]!).getByTestId('ytb-title') as HTMLInputElement).value).toBe('The fight')
    fireEvent.click(within(boxes[1]!).getByTestId('ytb-studio'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/youtube')?.[1]).toMatchObject({ id: 'e1', file: '/v/Segments/Best bits/The fight.mp4', auto: false }))
  })
  it('6.8.0: Upload all to YouTube sends the edit, and shows where each segment is', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    const done = { ...EDIT, export_job: { id: 'x', kind: 'segexport', status: 'done', step: '', progress: 1, log: [], warning: '',
      result: { folder: '/v/Segments/Best bits', length: 50, parts: 2, took: 3, files: [
        { name: 'Opening.mp4', length: 30, path: '/v/Segments/Best bits/Opening.mp4' },
        { name: 'The fight.mp4', length: 20, path: '/v/Segments/Best bits/The fight.mp4' },
        { name: 'Late.mp4', length: 20, path: '/v/Segments/Best bits/Late.mp4' }] } },
      upload_all: [{ path: '/v/Segments/Best bits/Opening.mp4', name: 'Opening.mp4', state: 'ready', error: '', left: '', thumbnail: "The thumbnail didn't go in." },
        { path: '/v/Segments/Best bits/The fight.mp4', name: 'The fight.mp4', state: 'failed', error: "YouTube Studio didn't take the title.", left: '' },
        { path: '/v/Segments/Best bits/Late.mp4', name: 'Late.mp4', state: 'skipped', error: '', left: '' }] }
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/segments' ? { edits: [done], youtube: {}, uploads: { youtube: true, publish: false } }
        : path === '/api/segments/youtube_all' ? { job: 'j1' }
        : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    const box = within(await screen.findByTestId('segv-upload-all'))
    const go = box.getByTestId('segv-upload-all-go')
    expect(document.getElementById(go.getAttribute('aria-describedby') ?? '')?.textContent).toMatch(/one after another.*skipped.*the rest still go up/)
    expect(box.getAllByTestId('segv-upload-row').map(r => r.textContent)).toEqual(["Opening.mp4 In YouTube Studio. The thumbnail didn't go in.",
      "The fight.mp4 Failed: YouTube Studio didn't take the title.", 'Late.mp4 Already in YouTube Studio, left as it is'])
    // 6.30.0: it's the green one now, and Export isn't
    const ex = screen.getByTestId('segv-export')
    expect(go.classList.contains('primary')).toBe(true)
    expect(ex.classList.contains('primary')).toBe(false)
    expect(ex.textContent).toMatch(/^Export 2 videos again/)
    fireEvent.click(go)
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/youtube_all')?.[1]).toEqual({ id: 'e1', items: [] }))
  })
  it('6.75.0: Add chapters puts them at the end of the description, to edit, and both uploads send them', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    const path = (n: string) => `/v/Segments/Best bits/${n}.mp4`
    const done = { ...EDIT, export_job: { id: '', kind: 'segexport', status: 'done', step: '', progress: 1, log: [], warning: '', started: 5,
      result: { folder: '/v/Segments/Best bits', files: [{ name: 'Opening.mp4', length: 900, path: path('Opening') }, { name: 'The fight.mp4', length: 20, path: path('The fight') }] } } }
    const text = '0:00 Stream starts\n2:00 Big win\n5:00 Plays Rust'
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const sent = init?.body ? JSON.parse(String(init.body)) : undefined
      calls.push([url, sent])
      const body = url === '/api/segments' ? { edits: [done], youtube: {}, uploads: { youtube: true, publish: false } }
        : url === '/api/segments/chapters' ? (sent.file === path('Opening') ? { text, why: '' } : { text: '', why: 'YouTube needs at least 3 chapters, and this segment gives 1.' })
        : url === '/api/segments/check_chapters' ? { description: sent.description, count: 3, why: '' }
        : url.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ok: true, title: 'x', description: '' }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    const [first, second] = (await screen.findAllByTestId('yt-box')).map(b => within(b))
    const desc = first!.getByTestId('ytb-desc') as HTMLTextAreaElement
    fireEvent.change(desc, { target: { value: 'From Friday' } })
    fireEvent.click(first!.getByTestId('segv-chapters'))
    await waitFor(() => expect(desc.value).toBe(`From Friday\n\n${text}`))
    expect((first!.getByTestId('segv-chapters') as HTMLButtonElement).disabled).toBe(true)
    await waitFor(() => expect(first!.getByTestId('cp-chapters').textContent).toMatch(/^3 chapters, each where its moment or activity starts/))
    fireEvent.click(second!.getByTestId('segv-chapters'))
    await waitFor(() => expect(second!.getByTestId('segv-chapters-why').textContent).toBe('No chapters. YouTube needs at least 3 chapters, and this segment gives 1.'))
    const edited = desc.value.replace('Big win', 'The win')
    fireEvent.change(desc, { target: { value: edited } })
    fireEvent.click(first!.getByTestId('ytb-studio'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/youtube')?.[1]).toMatchObject({ file: path('Opening'), description: edited }))
    fireEvent.click(screen.getByTestId('segv-upload-all-go'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/youtube_all')?.[1]).toEqual({ id: 'e1', items: [{ file: path('Opening'), title: 'Opening', description: edited }] }))
    // 6.76.1: still there after leaving the screen, for Upload all too, which never gets another edit's
    localStorage.setItem('vc_segtyped', JSON.stringify({ ...JSON.parse(localStorage.getItem('vc_segtyped')!), '/v/Segments/Other/x.mp4': { title: 'Other', description: '' } }))
    cleanup(); calls.length = 0
    renderIt()
    const back = (await screen.findAllByTestId('yt-box')).map(b => within(b))
    expect((back[0]!.getByTestId('ytb-desc') as HTMLTextAreaElement).value).toBe(edited)
    expect((back[1]!.getByTestId('ytb-title') as HTMLInputElement).value).toBe('The fight')
    fireEvent.click(screen.getByTestId('segv-upload-all-go'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/youtube_all')?.[1]).toEqual({ id: 'e1', items: [{ file: path('Opening'), title: 'Opening', description: edited }] }))
  })
  it('5.14.0: music and flagged words are two choices, sent apart', async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', server(calls))
    renderIt()
    await screen.findByTestId('segv-export')
    expect((screen.getByTestId('segv-clean-music') as HTMLInputElement).checked).toBe(true)
    expect((screen.getByTestId('segv-clean-words') as HTMLInputElement).checked).toBe(true)
    fireEvent.click(screen.getByTestId('segv-clean-words'))
    fireEvent.click(screen.getByTestId('segv-export'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/export')?.[1]).toMatchObject({ clean_music: true, clean_words: false }))
    expect(calls.find(([p]) => p === '/api/segments/export')?.[1]).not.toHaveProperty('cleanup')
  })

  it('a choice saved before 5.14.0 (both off at once) starts both off', async () => {
    localStorage.setItem('vc_segx', JSON.stringify({ cleanup: false, mode: 'each' }))
    vi.stubGlobal('fetch', server([]))
    renderIt()
    await screen.findByTestId('segv-export')
    expect((screen.getByTestId('segv-clean-music') as HTMLInputElement).checked).toBe(false)
    expect((screen.getByTestId('segv-clean-words') as HTMLInputElement).checked).toBe(false)
  })

  it("6.7.2: Add the stream's date: kept with the edit, the stream's date shown, why on hover", async () => {
    const calls: Array<[string, Record<string, unknown> | undefined]> = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/segments' ? { edits: [{ ...EDIT, date: '12\u221514\u22152026', add_date: false }] }
        : path.startsWith('/api/vodexport/words') ? { words: [], covered: [] }
        : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ver: 2, ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    const box = await screen.findByTestId('segv-add-date') as HTMLInputElement
    expect(box.checked).toBe(false)
    expect(box.disabled).toBe(false)
    expect(screen.getByTestId('segv-date').textContent).toBe('Files end with 12\u221514\u22152026, the day this stream started.')
    expect(document.getElementById(box.closest('label')!.getAttribute('aria-describedby')!)!.textContent)
      .toMatch(/day this stream started.*not today's date.*keeps it as you typed it.*\{date\}/)
    fireEvent.click(box)
    await waitFor(() => expect(calls.find(([p]) => p === '/api/segments/save')?.[1]).toMatchObject({ id: 'e1', add_date: true }), { timeout: 2000 })
  })
  it("6.7.2: a stream with no known start: the switch is off and says why", async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      const body = path === '/api/segments' ? { edits: [{ ...EDIT, date: '', add_date: true }] }
        : path.startsWith('/api/vodexport/words') ? { words: [], covered: [] }
        : path.startsWith('/api/strip/p1') ? { a: 0, b: 600, hz: 1, wave: [], events: {}, chat: [], start: 0 } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    renderIt()
    const box = await screen.findByTestId('segv-add-date') as HTMLInputElement
    expect(box.disabled).toBe(true)
    expect(box.checked).toBe(false)
    expect(screen.getByTestId('segv-date').textContent).toMatch(/doesn't know when this stream started.*Type it into the names/)
  })
})
