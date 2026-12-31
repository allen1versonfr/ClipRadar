import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ExportsView } from './ExportsView'

// these are about the list; the picture views have their own tests
beforeEach(() => localStorage.setItem('vc_exportsView', '"list"'))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

const items = [
  { id: 'd1', status: 'done', stage: 'done', title: 'Chat lost it', duration: 31, name: 'Chat lost it.mp4', url: '/export/d1',
    history: [{ n: 1, started: 1, ended: 2, outcome: 'done', encoder: 'libx264' }],
    auto_log: [{ t: 1762390005, event: 'render_done', step: 'discord', outcome: 'held', why: 'Held for review: Hate slur (xx)', ms: 1 },
      { t: 1762390004, event: 'render_done', step: 'ready_sound', outcome: 'ran', ms: 0 },
      { t: 1762390000, event: 'clip_titled', step: 'hands_free_render', outcome: 'ran', ms: 2 }] },
  { id: 'e1', status: 'error', stage: 'error', title: 'Crop at the edge', duration: 12, error_kind: 'layout', retryable: false,
    error: "The clip's layout couldn't be built from this video.", detail: '[Parsed_crop_0] Failed to configure input pad',
    history: [{ n: 1, started: 1, ended: 2, outcome: 'error', kind: 'layout', stage: 'rendering', encoder: 'libx264', exit: 234 }] },
  { id: 'r1', status: 'rendering', stage: 'preparing', step: 'Getting captions ready', progress: 0, title: 'Big play',
    duration: 20, stage_at: Date.now() / 1000 - 5 },
]

function server(calls: Array<[string, unknown]>) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    const body = path === '/api/queue' ? { items, eta: 40, workers: 1 } : { ok: true, retried: 1 }
    return new Response(JSON.stringify(body), { status: 200 })
  })
}

describe('Exports', () => {
  it('posts only eligible ticked clips to Shorts', async () => {
    const sent: unknown[] = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/queue/post-selected') sent.push(JSON.parse(String(init?.body)))
      const body = path === '/api/queue' ? { items, eta: null }
        : path === '/api/queue/post-selected' ? { job: 'bulk1' }
        : path === '/api/job/bulk1' ? { id: 'bulk1', kind: 'post-selected', status: 'done', result: { posted: 1 } }
        : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ConfirmProvider><ToastProvider><ExportsView /></ToastProvider></ConfirmProvider>)
    fireEvent.click(await screen.findByTestId('ex-tick-all'))
    fireEvent.click(screen.getByRole('button', { name: 'Post selected to Shorts' }))
    expect(sent).toEqual([])
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(sent).toEqual([{ platform: 'shorts', items: ['d1'] }]))
  })

  it('6.63.0: a caption typed in the panel is kept before the clip is posted', async () => {
    const calls: Array<[string, unknown]> = []
    const done = { id: 'c1', status: 'done', stage: 'done', title: 'Clutch', duration: 20, post: 'old', history: [] }
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/queue' ? { items: [done], eta: null }
        : path === '/api/queue/post-selected' ? { job: 'bulk1' }
        : path === '/api/job/bulk1' ? { id: 'bulk1', kind: 'post-selected', status: 'done', result: { posted: 1 } }
        : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ConfirmProvider><ToastProvider><ExportsView /></ToastProvider></ConfirmProvider>)
    fireEvent.change(await screen.findByTestId('tt-caption'), { target: { value: 'new words' } })
    fireEvent.click(screen.getByTestId('ex-tick-all'))
    fireEvent.click(screen.getByRole('button', { name: 'Post selected to TikTok' }))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls.some(c => c[0] === '/api/queue/post-selected')).toBe(true))
    const paths = calls.map(c => c[0])
    expect(calls).toContainEqual(['/api/post_text', { item: 'c1', caption: 'new words' }])
    expect(paths.indexOf('/api/post_text')).toBeLessThan(paths.indexOf('/api/queue/post-selected'))
  })

  it('lists renders newest first, with honest status for each stage', async () => {
    vi.stubGlobal('fetch', server([]))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    const rows = await screen.findAllByTestId('export-row')
    expect(rows.map(r => r.dataset.id)).toEqual(['r1', 'e1', 'd1'])
    expect(screen.getByTestId('exports-summary').textContent).toBe('1 ready, 1 rendering (about 40 s left), 1 failed')
    const preparing = within(rows[0]!).getByTestId('export-status').textContent ?? ''
    expect(preparing).toMatch(/^Getting captions ready · 0:0\d$/)          // elapsed time, no percentage
    expect(preparing).not.toMatch(/%/)
    expect(within(rows[0]!).getByRole('progressbar').getAttribute('aria-valuenow')).toBeNull()
    expect(within(rows[1]!).getByTestId('export-status').textContent).toBe('Failed')
    expect(within(rows[2]!).getByTestId('export-status').textContent).toBe('Ready')
  })

  it("says what Clip Radar did with a clip on its own, and nothing when it did nothing", async () => {
    vi.stubGlobal('fetch', server([]))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    fireEvent.click((await screen.findAllByTestId('export-row'))[2]!)
    const box = within(screen.getByTestId('export-detail')).getByTestId('what-happened')
    expect(within(box).getByRole('heading', { name: 'What happened' })).toBeTruthy()
    const lines = within(box).getAllByRole('listitem')
    expect(lines.map(l => l.textContent!.slice((l.querySelector('.muted')?.textContent?.length ?? 0) + 1))).toEqual(['Queued to render on its own',
      'Not sent to Discord on its own: Held for review: Hate slur (xx)'])
    expect(lines[1]!.className).toBe('warn')
    fireEvent.click(screen.getAllByTestId('export-row')[1]!)
    expect(within(screen.getByTestId('export-detail')).queryByTestId('what-happened')).toBeNull()
  })

  it('explains a failure with every attempt, and retries it', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    fireEvent.click((await screen.findAllByTestId('export-row'))[1]!)
    const detail = screen.getByTestId('export-detail')
    expect(within(detail).getByTestId('export-error').textContent).toMatch(/layout couldn't be built/)
    expect(detail.textContent).toMatch(/Retrying won't help until that's fixed/)
    fireEvent.click(within(detail).getByRole('button', { name: 'Details' }))
    expect(screen.getByTestId('export-details').textContent).toContain('Attempt 1: error (layout), during rendering, libx264, exit 234')
    fireEvent.click(within(detail).getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/queue/retry', { id: 'e1' }]))
    expect(await screen.findByText('Rendering again…')).toBeTruthy()
  })

  it('6.26.0: Select all unposted ticks the finished clips not posted, scheduled or on their way, and nothing else', async () => {
    const at = 1762390000
    const more = [...items, { ...items[0], id: 'p1', title: 'Up already', handoff: { at, auto: 'posted' } },
      { ...items[0], id: 'w1', title: 'Going up', handoff: { at, auto: 'pressed' } },
      { ...items[0], id: 's1', title: 'Later', sched: { tiktok: { id: 't1', state: 'scheduled', local: '2026-12-25T18:00' } } },
      { ...items[0], id: 'd2', title: 'Stopped upload', handoff: { at, auto: 'failed' } }]
    vi.stubGlobal('fetch', vi.fn(async (path: string) => new Response(JSON.stringify(path === '/api/queue' ? { items: more, eta: null } : { ok: true }), { status: 200 })))
    for (const view of ['list', 'wall']) {
      localStorage.setItem('vc_exportsView', JSON.stringify(view))
      render(<ConfirmProvider><ToastProvider><ExportsView /></ToastProvider></ConfirmProvider>)
      const pick = await screen.findByTestId('select-unposted')
      expect(pick.textContent).toBe('Select all unposted (2)')
      fireEvent.click(pick)
      const ticked = screen.getAllByTestId('export-row').filter(r => within(r).getByRole<HTMLInputElement>('checkbox').checked)
      expect(ticked.map(r => r.dataset.id).sort()).toEqual(['d1', 'd2'])
      expect(screen.getByTestId('ex-bulk').textContent).toContain('2 ticked')
      expect((pick as HTMLButtonElement).disabled).toBe(true)
      cleanup()
    }
  })

  it('5.46.0: ticked clips are rendered again or removed together, after asking', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ConfirmProvider><ToastProvider><ExportsView /></ToastProvider></ConfirmProvider>)
    expect(screen.queryByTestId('ex-bulk')).toBeNull()
    fireEvent.click(await screen.findByTestId('ex-tick-all'))
    expect(screen.getByTestId('ex-bulk').textContent).toContain('3 ticked')
    fireEvent.click(screen.getByTestId('ex-bulk-retry'))
    await waitFor(() => expect(calls.filter(c => c[0] === '/api/queue/retry')).toEqual([['/api/queue/retry', { id: 'e1' }]]))
    await waitFor(() => expect(screen.queryByTestId('ex-bulk')).toBeNull())
    const ticks = screen.getAllByTestId('export-tick')
    fireEvent.click(ticks[0]!)
    fireEvent.click(ticks[2]!)
    fireEvent.click(screen.getByTestId('ex-bulk-remove'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls.filter(c => c[0] === '/api/queue/remove').map(c => (c[1] as { id: string }).id).sort()).toEqual(['d1', 'r1']))
  })

  it('retries every failed clip at once, and cancels from the list', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('retry-all'))
    await waitFor(() => expect(calls).toContainEqual(['/api/queue/retry', { id: 'all' }]))
    const rows = screen.getAllByTestId('export-row')
    fireEvent.click(within(rows[0]!).getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/queue/remove', { id: 'r1' }]))
  })

  it("says so when Clip Radar can't be reached", async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    expect((await screen.findByRole('alert')).textContent).toMatch(/Lost connection to Clip Radar/)
  })
  it('a rendered clip: open TikTok Studio with your caption; 6.0.0: no campaign notice or Submit panel', async () => {
    const calls: Array<[string, any]> = []
    const done = { id: 'c1', status: 'done', stage: 'done', title: 'Clutch', duration: 20, name: 'Clutch.mp4', url: '/export/c1', post: 'old caption',
      link: 'https://twitch.tv/videos/1?t=0h1m0s', campaign: { id: 'k1', name: 'Big Server' }, history: [] }  // an old item keeps its field
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined
      calls.push([path, body])
      const answer = path === '/api/queue' ? { items: [done], eta: null, workers: 1 }
        : path === '/api/studio' ? { available: false, press_post: false } : { ok: true }
      return new Response(JSON.stringify(answer), { status: 200 })
    }))
    Object.assign(navigator, { clipboard: { writeText: vi.fn(async () => {}) } })
    render(<ToastProvider><ExportsView /></ToastProvider>)
    fireEvent.change(await screen.findByTestId('tt-caption'), { target: { value: 'new caption #fyp' } })
    fireEvent.click(screen.getByTestId('tt-studio'))
    await waitFor(() => expect(calls).toContainEqual(['/api/handoff', { item: 'c1', caption: 'new caption #fyp' }]))
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith('new caption #fyp')
    expect(screen.queryByTestId('tt-auto')).toBeNull()                 // no browser to drive: the manual way only
    expect(screen.queryByTestId('ex-campaign')).toBeNull()
    expect(screen.queryByTestId('submit-panel')).toBeNull()
    expect(calls.some(c => c[0].includes('campaign') || c[0].includes('discord'))).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Copy source link' }))
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith('https://twitch.tv/videos/1?t=0h1m0s')
  })
  it('a dropdown keeps each source\'s clips apart when clipping several videos', async () => {
    const calls: Array<[string, unknown]> = []
    const mixed = [
      { id: 'a1', pid: 'p1', source_title: 'Monday stream', status: 'done', title: 'A one', duration: 10, history: [] },
      { id: 'b1', pid: 'p2', source_title: 'Tuesday stream', status: 'error', title: 'B one', duration: 10, error: 'x', history: [] },
      { id: 'a2', pid: 'p1', source_title: 'Monday stream', status: 'error', title: 'A two', duration: 10, error: 'x', history: [] },
    ]
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/queue' ? { items: mixed, eta: null, workers: 1 } : { ok: true, retried: 1 }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    localStorage.clear()
    render(<ToastProvider><ExportsView /></ToastProvider>)
    const pick = await screen.findByTestId('exports-source') as HTMLSelectElement
    expect([...pick.options].map(o => o.textContent)).toEqual(['All sources (3)', 'Monday stream (2)', 'Tuesday stream (1)'])
    expect(screen.getAllByTestId('export-row')).toHaveLength(3)
    fireEvent.change(pick, { target: { value: 'p1' } })
    expect(screen.getAllByTestId('export-row').map(r => r.dataset.id)).toEqual(['a2', 'a1'])
    fireEvent.click(screen.getByTestId('retry-all'))
    await waitFor(() => expect(calls).toContainEqual(['/api/queue/retry', { id: 'all', pid: 'p1' }]))
  })
  it('clears the queue after asking: waiting renders cancelled, the files kept', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/queue' ? { items: [...items, { id: 'q1', status: 'queued', title: 'Next', duration: 5, history: [] }], eta: null, workers: 1 }
        : path === '/api/queue/clear' ? { ok: true, removed: 3, rendering: 1 } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ConfirmProvider><ExportsView /></ConfirmProvider></ToastProvider>)
    fireEvent.click(await screen.findByTestId('clear-queue'))
    const ask = await screen.findByRole('alertdialog')
    expect(ask.textContent).toMatch(/all 4 clips off the list. Rendered files stay/)
    expect(ask.textContent).toMatch(/1 waiting to render is cancelled/)
    expect(ask.textContent).toMatch(/The clip rendering now finishes/)
    fireEvent.click(screen.getByTestId('confirm-no'))
    expect(calls.some(c => c[0] === '/api/queue/clear')).toBe(false)              // Cancel: nothing cleared
    fireEvent.click(screen.getByTestId('clear-queue'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls).toContainEqual(['/api/queue/clear', {}]))
    expect(await screen.findByText('Cleared 3 clips.')).toBeTruthy()
  })

  it('5.1: Upload to TikTok is there from the first frame (no "Open TikTok Studio" in its place while it loads)', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      if (path === '/api/studio') await new Promise(r => setTimeout(r, 400))
      const body = path === '/api/queue' ? { items: [items[0]], eta: null, workers: 1, uploads: { tiktok: true, youtube: true, press_post: false, publish: false } }
        : path === '/api/studio' ? { available: true, press_post: false } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    const panel = await screen.findByTestId('tt-panel')
    expect(within(panel).getByTestId('tt-auto').textContent).toBe('Upload to TikTok')     // before /api/studio has answered
    expect(within(panel).getAllByRole('button')[0]!.textContent).toBe('Upload to TikTok')
  })

  it('5.1: TikTok and YouTube exports apart, each with its own panel', async () => {
    const calls: Array<[string, unknown]> = []
    const two = [
      { id: 't1', status: 'done', stage: 'done', title: 'Big moment', duration: 12, name: 'Big moment.mp4', url: '/export/t1', history: [], platform: 'tiktok' },
      { id: 'y1', status: 'done', stage: 'done', title: 'Big moment', duration: 12, name: 'Big moment (YouTube).mp4', url: '/export/y1', history: [],
        platform: 'youtube', yt_texts: { title: 'Big moment', description: 'From Jason\'s stream' } },
    ]
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/queue' ? { items: two, eta: null, workers: 1, uploads: { tiktok: true, youtube: true, press_post: false, publish: false } }
        : path === '/api/yt_handoff' ? { title: 'x', description: 'y', job: 'j9' } : path === '/api/job/j9' ? { id: 'j9', kind: 'youtube', status: 'done', result: {} } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    const pick = await screen.findByTestId('exports-platform') as HTMLSelectElement
    expect([...pick.options].map(o => o.textContent)).toEqual(['TikTok and YouTube (2)', 'TikTok (1)', 'YouTube (1)'])
    fireEvent.change(pick, { target: { value: 'youtube' } })
    const rows = screen.getAllByTestId('export-row')
    expect(rows.map(r => r.dataset.id)).toEqual(['y1'])
    expect(within(rows[0]!).getByTestId('export-platform').textContent).toBe('YouTube')
    expect(screen.queryByTestId('tt-panel')).toBeNull()
    // 5.33.0: a YouTube edit: the preview and the YouTube column, no TikTok column
    expect(within(screen.getByTestId('ex-col-youtube')).getByTestId('yt-panel')).toBeTruthy()
    expect(screen.queryByTestId('ex-col-tiktok')).toBeNull()
    expect(screen.getByTestId('ex-col-preview')).toBeTruthy()
    expect((screen.getByTestId('yt-desc') as HTMLTextAreaElement).value).toBe("From Jason's stream")
    fireEvent.change(screen.getByTestId('yt-title'), { target: { value: 'My title' } })
    fireEvent.click(screen.getByTestId('yt-auto'))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/yt_handoff')?.[1]).toMatchObject({ item: 'y1', title: 'My title', auto: true }))
    fireEvent.change(pick, { target: { value: 'tiktok' } })
    expect(screen.getAllByTestId('export-row').map(r => r.dataset.id)).toEqual(['t1'])
    expect(screen.getByTestId('tt-panel')).toBeTruthy()
  })

  it('5.1.3: a TikTok clip has Upload to YouTube too (as a Short)', async () => {
    const calls: Array<[string, unknown]> = []
    const one = [{ id: 't1', status: 'done', stage: 'done', title: 'Big moment', duration: 12, name: 'Big moment.mp4', url: '/export/t1', history: [],
      platform: 'tiktok', yt_texts: { title: 'Big moment', description: 'From the stream' } }]
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/queue' ? { items: one, eta: null, workers: 1, uploads: { tiktok: true, youtube: true, press_post: false, publish: false } }
        : path === '/api/yt_handoff' ? { job: 'j7' } : path === '/api/job/j7' ? { id: 'j7', kind: 'youtube', status: 'done', result: { published: false } } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    expect(await screen.findByTestId('tt-panel')).toBeTruthy()
    // 5.33.0: TikTok and YouTube each in a column of their own, with the one preview in its own column
    const preview = screen.getByTestId('ex-col-preview')
    expect(within(preview).getByTestId('ex-video')).toBeTruthy()
    expect(within(screen.getByTestId('ex-col-tiktok')).getByTestId('tt-panel')).toBeTruthy()
    expect(within(screen.getByTestId('ex-col-tiktok')).getByTestId('tt-caption')).toBeTruthy()
    expect(within(screen.getByTestId('ex-col-tiktok')).queryByTestId('yt-box')).toBeNull()
    expect(within(screen.getByTestId('ex-col-youtube')).getByTestId('yt-box')).toBeTruthy()
    expect(screen.getAllByTestId('ex-video')).toHaveLength(1)
    const box = screen.getByTestId('yt-box')
    expect((within(box).getByTestId('ytb-desc') as HTMLTextAreaElement).value).toBe('From the stream')
    fireEvent.click(within(box).getByTestId('ytb-auto'))
    await waitFor(() => expect((within(box).getByTestId('ytb-auto') as HTMLButtonElement).disabled).toBe(false))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/yt_handoff')?.[1]).toMatchObject({ item: 't1', title: 'Big moment', auto: true }))
  })

  it('5.8.2: the Short has Press Post for me beside Upload to YouTube, kept in Settings › YouTube', async () => {
    const calls: Array<[string, unknown]> = []
    const one = [{ id: 't1', status: 'done', stage: 'done', title: 'Big moment', duration: 12, name: 'Big moment.mp4', url: '/export/t1', history: [],
      platform: 'tiktok', yt_texts: { title: 'Big moment', description: '' } }]
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      const sent = init?.body ? JSON.parse(String(init.body)) : undefined
      calls.push([path, sent])
      const body = path === '/api/queue' ? { items: one, eta: null, workers: 1, uploads: { tiktok: true, youtube: true, press_post: false, publish: false } }
        : path === '/api/youtube' ? { visibility: 'private', kids: false, title: '{title}', description: '', tags: '', publish: !!sent?.publish, tokens: [] }
        : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    const box = await screen.findByTestId('yt-box')
    const press = within(box).getByTestId('ytb-press') as HTMLInputElement
    expect(press.checked).toBe(false)
    expect(within(box).getByTestId('ytb-press-hint').textContent).toContain('you press Publish')
    fireEvent.click(press)
    expect((within(box).getByTestId('ytb-auto') as HTMLButtonElement).disabled).toBe(true)
    await waitFor(() => expect((within(box).getByTestId('ytb-auto') as HTMLButtonElement).disabled).toBe(false))
    await waitFor(() => expect(calls.find(([p]) => p === '/api/youtube')?.[1]).toEqual({ publish: true }))
    await waitFor(() => expect(within(box).getByTestId('ytb-press-hint').textContent).toContain('nothing left for you to do'))
    expect(within(box).getByTestId('ytb-press-hint').textContent).toContain('Who can see it')
  })

  it('5.24.0: an upload to TikTok can be cancelled while it goes, and says so', async () => {
    const calls: Array<[string, unknown]> = []
    let job = { id: 'up1', kind: 'studio', status: 'running', step: 'Uploading the video to TikTok', progress: 0, log: [] as string[] }
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined
      calls.push([path, body])
      if (path === '/api/cancel') job = { ...job, status: 'cancelled', step: 'Cancelled' }
      const answer = path === '/api/queue' ? { items: [items[0]], eta: null, workers: 1, uploads: { tiktok: true, youtube: true, press_post: false, publish: false } }
        : path === '/api/studio' ? { available: true, press_post: false }
        : path === '/api/handoff' ? { job: 'up1' }
        : path === '/api/job/up1' ? job
        : path === '/api/cancel' ? { ok: true, job: { ...job, status: 'running', cancelling: true } } : { ok: true }
      return new Response(JSON.stringify(answer), { status: 200 })
    }))
    Object.assign(navigator, { clipboard: { writeText: vi.fn(async () => {}) } })
    render(<ToastProvider><ExportsView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('tt-auto'))
    fireEvent.click(await screen.findByTestId('tt-cancel'))
    await waitFor(() => expect(calls).toContainEqual(['/api/cancel', { job: 'up1' }]))
    expect(await screen.findByText('Upload cancelled.')).toBeTruthy()
    await waitFor(() => expect(screen.queryByTestId('tt-cancel')).toBeNull())
    expect((screen.getByTestId('tt-auto') as HTMLButtonElement).disabled).toBe(false)
  })
})
