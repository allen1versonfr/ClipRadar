import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ReviewView } from './ReviewView'

type Call = [string, Record<string, any> | undefined]
let calls: Call[]
let queue: Array<Record<string, unknown>>
const CLIPS = [1, 2, 3].map(id => ({ id, pid: 'p1', start: id * 20, end: id * 20 + 15, title: `Clip ${id}`, quality: 90 - id * 20,
  ...(id === 1 ? { reason: 'Laughter; chat spike', parts: { chat: 3, laugh: 1 } } : {}),
  vod: '/vod/p1', thumb: '/thumb.jpg', listened: true, titles: [`Clip ${id}`, `Other ${id}`], ...(id === 2 ? { live_moment: 4 } : {}) }))

beforeEach(() => {
  calls = []
  queue = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, any> : undefined
    calls.push([path, body])
    let answer: unknown = { ok: true }
    if (path === '/api/project/p1') answer = { pid: 'p1', title: 'My stream', duration: 600, vod: '/vod/p1', clips: CLIPS }
    if (path === '/api/queue') answer = { items: queue, eta: null }
    if (path === '/api/queue/add') { queue.push({ id: 'q' + queue.length, status: 'queued', pid: body!.pid, clip_id: body!.clip.id }); answer = queue.at(-1) }
    if (path === '/api/safety') answer = { enabled: true, export_flagged: 'ask' }
    if (path === '/api/titles') answer = { pick: 'a', hashtags: true }
    if (/^\/api\/autopilot\//.test(path)) answer = []
    return new Response(JSON.stringify(answer), { status: 200 })
  }))
  HTMLMediaElement.prototype.play = vi.fn(async () => {})
  HTMLMediaElement.prototype.pause = vi.fn()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

const renderReview = () => render(<ToastProvider><ConfirmProvider><ReviewView pid="p1" /></ConfirmProvider></ToastProvider>)
const posted = (path: string) => calls.filter(([p, b]) => p === path && b).map(([, b]) => b!)

describe('Review', () => {
  it('shows the saved ranking evidence only for the selected clip', async () => {
    renderReview()
    const rows = await screen.findAllByTestId('rv-row')
    expect((await screen.findByText('Why this clip?')).parentElement?.textContent).toContain('Chat activity jumped · Laughter')
    fireEvent.click(rows[1]!)
    await waitFor(() => expect(screen.queryByText('Why this clip?')).toBeNull())
  })

  it('a saved live stream marks the clips found while it was live, and says where they came from on hover', async () => {
    renderReview()
    await screen.findAllByTestId('rv-row')
    const tags = screen.getAllByTestId('rv-live')
    expect(tags).toHaveLength(1)
    expect(tags[0]!.closest('[data-testid="rv-row"]')!.textContent).toContain('Clip 2')
    expect(tags[0]!.getAttribute('title')).toMatch(/^Live moment 4: found while the stream was live/)
  })

  it('6.11.0: a clip already posted says "Posted before", with when and how it did, from History', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/history/posted-in?pid=p1') {
        calls.push([path, undefined])
        return new Response(JSON.stringify({ 'hype:1': { text: 'Posted on 4 Dec, 41.2k views (TikTok)', how: 'same', post_id: 'tiktok:P1' } }))
      }
      return base(path, init)
    }))
    renderReview()
    const rows = await screen.findAllByTestId('rv-row')
    const tag = await within(rows[0]!).findByTestId('rv-posted')
    expect(tag.textContent).toBe('Posted before')
    expect(tag.getAttribute('title')).toBe('Posted on 4 Dec, 41.2k views (TikTok)')
    expect(within(rows[1]!).queryByTestId('rv-posted')).toBeNull()
    const said = await screen.findByTestId('rv-posted-text')
    expect(said.textContent).toContain('Posted on 4 Dec, 41.2k views (TikTok)')
    expect(said.querySelector('[data-help="Posted before"]')).toBeTruthy()
  })

  it('6.53.0: one content recheck at a time, so edits in a row are saved while it runs', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    const done: Array<() => void> = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      const r = await base(path, init)
      if (path === '/api/check') await new Promise<void>(ok => done.push(ok))
      return r
    }))
    renderReview()
    await screen.findAllByTestId('rv-row')
    const title = await screen.findByTestId('rv-title-input')
    fireEvent.change(title, { target: { value: 'One' } })
    await waitFor(() => expect(done).toHaveLength(1), { timeout: 5000 })
    for (const t of ['Two', 'Three']) {
      fireEvent.change(title, { target: { value: t } })
      await act(async () => { await new Promise(ok => setTimeout(ok, 600)) })
    }
    expect(posted('/api/check').map(b => b.title)).toEqual(['One'])
    await waitFor(() => expect(posted('/api/clip_state').at(-1)?.title).toBe('Three'))
    await act(async () => done[0]!())
    await waitFor(() => expect(posted('/api/check').map(b => b.title)).toEqual(['One', 'Three']))
    await waitFor(() => expect(done).toHaveLength(2))
    await act(async () => done[1]!())
    expect(posted('/api/check')).toHaveLength(2)
  })

  it('6.15.0: a clip with a running joke says where it was said before', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => path === '/api/history/callbacks?pid=p1'
      ? new Response(JSON.stringify({ 'hype:1': [{ phrase: 'barrel monster', count: 1, moments: [{ moment_id: 9, title: 'x', when: 1_790_000_000, start: 5, link: 'https://www.twitch.tv/videos/9?t=0h0m5s' }] }] }))
      : base(path, init)))
    renderReview()
    const said = await screen.findByTestId('rv-callback')
    expect(said.textContent).toContain('Callback: “barrel monster”, also said on ')
    expect(said.querySelector('a')!.getAttribute('href')).toBe('https://www.twitch.tv/videos/9?t=0h0m5s')
    expect(said.querySelector('[data-help="Callback"]')).toBeTruthy()
  })

  it('6.11.0: History not answering leaves Review as it was', async () => {
    renderReview()
    await screen.findAllByTestId('rv-row')
    await waitFor(() => expect(calls.some(([p]) => p.startsWith('/api/history/posted-in'))).toBe(true))
    expect(screen.queryByTestId('rv-posted')).toBeNull()
  })

  it('keeps a clip with its title and moves on; X skips the next and asks why', async () => {
    renderReview()
    const rows = await screen.findAllByTestId('rv-row')
    expect(rows).toHaveLength(3)
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(1))
    expect(posted('/api/queue/add')[0]!.clip).toMatchObject({ id: 1, title: 'Clip 1', start: 20, end: 35 })
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 2'))
    expect(posted('/api/clip_state')).toContainEqual(expect.objectContaining({ id: 1, state: 'kept' }))
    fireEvent.keyDown(window, { key: 'x' })
    await waitFor(() => expect(posted('/api/clip_state')).toContainEqual(expect.objectContaining({ id: 2, state: 'skipped' })))
    fireEvent.click(within(screen.getByTestId('rv-why')).getByRole('button', { name: 'Needs context' }))
    expect(posted('/api/feedback')).toContainEqual({ pid: 'p1', clip: 2, action: 'reason', reason: 'context' })
    expect(screen.queryByTestId('rv-why')).toBeNull()
  })

  it('6.22.0: Skip and Keep sit either side of the video, the player in the bar along the bottom, and the rest behind ⋯', async () => {
    renderReview()
    await screen.findAllByTestId('rv-row')
    const stage = document.querySelector('.rv-stage')!, dock = document.querySelector('.rv-editor')!
    expect(stage.contains(screen.getByTestId('rv-skip')) && stage.contains(screen.getByTestId('rv-keep'))).toBe(true)
    expect(document.querySelector('.rv-phone')!.contains(screen.getByTestId('rv-keep'))).toBe(false)   // never pressed by dragging on the picture
    await waitFor(() => expect(dock.contains(screen.getByTestId('mute-btn'))).toBe(true))
    expect(screen.getAllByTestId('mute-btn')).toHaveLength(1)
    const more = screen.getByTestId('rv-more')
    expect(screen.getByTestId('rv-detect-open').closest('[hidden]')).not.toBeNull()
    fireEvent.click(more)
    expect(more.getAttribute('aria-expanded')).toBe('true')
    expect(screen.getByTestId('rv-detect-open').closest('[hidden]')).toBeNull()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(more.getAttribute('aria-expanded')).toBe('false')
  })

  it('6.22.0: Look is picked from pictures of the clip, each in its own colours', async () => {
    renderReview()
    await screen.findAllByTestId('rv-row')
    fireEvent.click(screen.getByRole('tab', { name: 'Layout' }))
    const looks = within(screen.getByRole('radiogroup', { name: 'Look' })).getAllByRole('radio')
    expect(looks.map(b => b.textContent)).toEqual(['Off', 'Brighter', 'Vivid', 'Punchy', 'Soft', 'No colour'])
    expect(looks[0]!.getAttribute('aria-checked')).toBe('true')
    fireEvent.click(looks[5]!)
    expect(looks[5]!.getAttribute('aria-checked')).toBe('true')
    expect(looks[5]!.querySelector('img')!.style.filter).toContain('saturate(0')
  })

  it('a kept clip taken off Exports stays kept, and can be rendered again (5.29.1)', async () => {
    renderReview()
    await screen.findAllByTestId('rv-row')
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(1))
    queue.length = 0                                  // Exports › Clear queue
    fireEvent.click(screen.getByRole('tab', { name: /^All/ }))
    fireEvent.click(screen.getAllByTestId('rv-row').find(r => r.textContent!.includes('Clip 1'))!)
    await waitFor(() => expect(screen.getByTestId('rv-keep').textContent).toBe('Render again'), { timeout: 4000 })
    expect(posted('/api/clip_state').filter(b => b.id === 1).map(b => b.state)).not.toContain('todo')
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(2))
  })

  it('with YouTube too on, the YouTube edit is worked on the same way: its own cut, title and description', async () => {
    localStorage.setItem('vc_ytToo', 'true')
    renderReview()
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1'))
    fireEvent.click(screen.getByTestId('rv-edition-youtube'))
    expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1')     // follows the TikTok title until changed
    fireEvent.change(screen.getByTestId('rv-title-input'), { target: { value: 'For YouTube' } })
    fireEvent.change(screen.getByTestId('rv-yt-desc'), { target: { value: 'Long description' } })
    fireEvent.click(screen.getByRole('button', { name: /^End: 1 second later/ }))
    expect(screen.getByTestId('rv-end').textContent).toMatch(/0:36/)
    // the TikTok edit is as it was
    fireEvent.click(screen.getByTestId('rv-edition-tiktok'))
    expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1')
    expect(screen.getByTestId('rv-end').textContent).toMatch(/0:35/)
    await waitFor(() => expect(posted('/api/clip_state').some(b => b.id === 1 && b.yt?.userTitle && b.yt.title === 'For YouTube'
      && b.yt.userTrim && b.yt.end === 36 && b.end === 35)).toBe(true), { timeout: 2000 })
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(1))
    const sent = posted('/api/queue/add')[0]!
    expect(sent.clip).toMatchObject({ title: 'Clip 1', start: 20, end: 35 })
    expect(sent.youtube.clip).toMatchObject({ title: 'For YouTube', start: 20, end: 36 })
    expect(sent.youtube.text).toEqual({ title: 'For YouTube', description: 'Long description' })
    expect(sent.youtube.opts.aspect).toBe('16:9')
  })

  it('No captions and No watermark: pressed for the clip on screen, saved with it and sent when it renders', async () => {
    renderReview()
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1'))
    fireEvent.click(screen.getByTestId('rv-no-captions'))
    fireEvent.click(screen.getByTestId('rv-no-watermark'))
    expect(screen.getByTestId('rv-no-captions').getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByTestId('rv-no-watermark').getAttribute('aria-pressed')).toBe('true')
    await waitFor(() => expect(posted('/api/clip_state').some(b => b.id === 1 && b.noCaptions && b.noWatermark)).toBe(true), { timeout: 2000 })
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(1))
    expect(posted('/api/queue/add')[0]!.clip).toMatchObject({ no_captions: true, no_watermark: true })
    // the next clip has both
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 2'))
    expect(screen.getByTestId('rv-no-captions').getAttribute('aria-pressed')).toBe('false')
  })

  it('Open with the payoff: beside Clip volume, off until pressed, kept with the clip, and never on the YouTube edit', async () => {
    localStorage.setItem('vc_ytToo', 'true')
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      const r = await base(path, init)
      return path === '/api/payoff' ? new Response(JSON.stringify({ teaser: { a: 28, b: 30, end: 33.5 }, why: '' })) : r
    }))
    renderReview()
    const box = await screen.findByTestId('rv-payoff') as HTMLInputElement
    expect(box.checked).toBe(false)
    expect(screen.getByTestId('rv-gain').closest('.rv-vol-row')!.contains(box)).toBe(true)
    expect(posted('/api/payoff')).toHaveLength(0)
    fireEvent.click(box)
    expect(box.checked).toBe(true)
    expect((await screen.findByTestId('rv-payoff-said')).textContent).toBe('Opens with 0:28.00 to 0:30.00. Ends 1.5 s sooner to fit.')
    await waitFor(() => expect(posted('/api/clip_state').some(b => b.id === 1 && b.payoff === true)).toBe(true), { timeout: 2000 })
    fireEvent.click(screen.getByTestId('rv-edition-youtube'))
    expect(screen.queryByTestId('rv-payoff')).toBeNull()
    fireEvent.click(screen.getByTestId('rv-edition-tiktok'))
    expect((screen.getByTestId('rv-payoff') as HTMLInputElement).checked).toBe(true)
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(1))
    expect(posted('/api/queue/add')[0]!.clip.payoff).toBe(true)
    expect(posted('/api/queue/add')[0]!.youtube.clip.payoff).toBeUndefined()
    // the next clip has its own, off
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 2'))
    expect((screen.getByTestId('rv-payoff') as HTMLInputElement).checked).toBe(false)
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(2))
    expect(posted('/api/queue/add')[1]!.clip.payoff).toBeUndefined()
  })

  it('5.19.0: Remove watermark sits under the TikTok edit and YouTube edit switch, one for each edit', async () => {
    localStorage.setItem('vc_ytToo', 'true')
    renderReview()
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1'))
    const edition = screen.getByTestId('rv-edition')
    const btn = screen.getByTestId('rv-no-watermark')
    expect(btn.textContent).toBe('Remove watermark')
    expect(edition.compareDocumentPosition(btn) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()      // under it
    expect(screen.getByTestId('rv-editor').contains(btn)).toBe(false)                                 // not in the editor bar any more
    fireEvent.click(screen.getByTestId('rv-edition-youtube'))
    fireEvent.click(screen.getByTestId('rv-no-watermark'))
    expect(screen.getByTestId('rv-no-watermark').textContent).toBe('Put watermark back')
    expect(screen.getByTestId('rv-wm-removed').textContent).toBe('No watermark on the YouTube edit.')
    fireEvent.click(screen.getByTestId('rv-edition-tiktok'))
    expect(screen.getByTestId('rv-no-watermark').textContent).toBe('Remove watermark')               // the TikTok edit keeps it
    await waitFor(() => expect(posted('/api/clip_state').some(b => b.id === 1 && b.yt?.noWatermark === true && !b.noWatermark)).toBe(true), { timeout: 2000 })
  })

  it('5.19.0: the YouTube edit has no captions or title: none drawn, none to set, none sent', async () => {
    localStorage.setItem('vc_ytToo', 'true')
    renderReview()
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1'))
    fireEvent.click(screen.getByTestId('rv-edition-youtube'))
    expect(screen.queryByTestId('rv-no-captions')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: 'Captions' }))
    expect(screen.getByTestId('rv-yt-no-text').textContent).toMatch(/no captions or title/)
    fireEvent.click(screen.getByRole('tab', { name: 'Text' }))
    expect(screen.getByTestId('rv-yt-no-text')).toBeTruthy()
    fireEvent.click(screen.getByTestId('rv-keep'))
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(1))
    const sent = posted('/api/queue/add')[0]!
    expect(sent.youtube.opts.captions).toBe(false)
    expect(sent.opts.captions).not.toBe(false)                    // the TikTok edit keeps its captions
    expect(sent.youtube.clip.title).toBe('Clip 1')                 // still the video's title on YouTube
  })

  it('without YouTube too there is only the one edit', async () => {
    renderReview()
    await screen.findAllByTestId('rv-row')
    expect(screen.queryByTestId('rv-edition')).toBeNull()
  })

  it('an edit saved after a pause never undoes a keep made in the meantime', async () => {
    renderReview()
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1'))
    fireEvent.change(screen.getByTestId('rv-title-input'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByTestId('rv-keep'))                 // within the pause
    await waitFor(() => expect(posted('/api/queue/add')).toHaveLength(1))
    await new Promise(r => setTimeout(r, 800))
    const last = posted('/api/clip_state').filter(b => b.id === 1).at(-1)
    expect(last).toMatchObject({ state: 'kept', title: 'Mine' })
  })

  it("the server's older cut, arriving while Restore isn't saved yet, doesn't undo it", async () => {
    let release: (v: unknown) => void = () => {}, asked: (v: unknown) => void = () => {}
    const gate = new Promise(r => { release = r }), polled = new Promise(r => { asked = r })
    const trimmed = { ...CLIPS[0]!, start: 22, end: 30, orig: [20, 35], userTrim: true }
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/project/p1') return new Response(JSON.stringify({ pid: 'p1', title: 'S', duration: 600, vod: '/vod/p1', clips: [trimmed, CLIPS[1]] }))
      if (path === '/api/clips/p1') {
        asked(null)
        await gate                                      // the answer that left before Restore was saved
        return new Response(JSON.stringify({ clips: [trimmed, CLIPS[1]], listening: true }))
      }
      return base(path, init)
    }))
    renderReview()
    const restore = await screen.findByRole('button', { name: 'Restore original cut' })
    await polled                                        // a request for the clips is on its way
    fireEvent.click(restore)
    release(null)
    await new Promise(r => setTimeout(r, 900))
    expect(posted('/api/clip_state').filter(b => b.id === 1).at(-1)).toMatchObject({ start: 20, end: 35, userTrim: false })
  })

  it('T gives another suggested title, saved as yours', async () => {
    renderReview()
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1'))     // selected
    await act(async () => { await new Promise(r => setTimeout(r)) })                 // the keys' listener follows that render
    fireEvent.keyDown(window, { key: 't' })
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Other 1'))
  })

  it('re-ranking with other detection settings keeps what you did to clips still suggested', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/repick') {
        const body = JSON.parse(String(init!.body)) as Record<string, any>
        calls.push([path, body])
        if (body.dry_run) return new Response(JSON.stringify({ count: 2, same: 1, added: 1, dropped: 2, top: [{ start: 20, end: 35, quality: 70, reason: 'Chat went off' }] }))
        return new Response(JSON.stringify({ pid: 'p1', title: 'My stream', duration: 600, vod: '/vod/p1', detect_text: 'Gaming',
          clips: [{ ...CLIPS[0]!, title: 'Server title' }, { id: 4, pid: 'p1', start: 300, end: 320, title: 'New one', vod: '/vod/p1' }] }))
      }
      return base(path, init)
    }))
    renderReview()
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Clip 1'))
    fireEvent.change(screen.getByTestId('rv-title-input'), { target: { value: 'Mine' } })
    fireEvent.click(screen.getByTestId('rv-detect-open'))
    fireEvent.click(await screen.findByTestId('rv-det-try'))
    expect((await screen.findByTestId('rv-det-cmp')).textContent).toContain('2 clips. 1 the same as now, 1 new, 2 dropped')
    fireEvent.click(screen.getByTestId('rv-det-apply'))
    await waitFor(() => expect(screen.getAllByTestId('rv-row')).toHaveLength(2))
    expect(posted('/api/repick').at(-1)).toMatchObject({ pid: 'p1', detect: { preset: 'any' } })
    expect(posted('/api/repick').at(-1)!.dry_run).toBeUndefined()
    expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Mine')
    expect(screen.queryByTestId('rv-detect')).toBeNull()
  })

  it('a moment of the stream outside the clips previews, and becomes a clip', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/add_clip') {
        const body = JSON.parse(String(init!.body)) as Record<string, any>
        calls.push([path, body])
        return new Response(JSON.stringify({ id: 9, pid: 'p1', start: body.t - 10, end: body.t + 10, title: '', vod: '/vod/p1', manual: true }))
      }
      return base(path, init)
    }))
    renderReview()
    await screen.findAllByTestId('rv-row')
    fireEvent.click(screen.getByTestId('rv-heat'), { clientX: 0.5 })      // the canvas has no size here: 0.5 px is 300 s
    expect((await screen.findByTestId('rv-free')).textContent).toContain('Previewing 5:00 of the stream.')
    fireEvent.click(screen.getByTestId('rv-add-here'))
    await waitFor(() => expect(screen.getAllByTestId('rv-row')).toHaveLength(4))
    expect(posted('/api/add_clip')[0]).toMatchObject({ pid: 'p1', length: 0 })
    expect(screen.queryByTestId('rv-free')).toBeNull()
    expect(screen.getAllByTestId('rv-row').at(-1)!.getAttribute('aria-current')).toBe('true')
    expect(posted('/api/listen').at(-1)).toMatchObject({ order: [9] })
  })

  it("title B with the streamer's name: set the name, then pick it", async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    const ab = { ...CLIPS[0]!, title_a: 'He missed', title_b: 'Streamer missed', title_b_named: false }
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/project/p1') return new Response(JSON.stringify({ pid: 'p1', title: 'S', duration: 600, vod: '/vod/p1', clips: [ab] }))
      if (path === '/api/streamer') {
        calls.push([path, JSON.parse(String(init!.body))])
        return new Response(JSON.stringify({ name: 'Jason', clips: [{ id: 1, title: 'Clip 1', title_a: 'He missed', title_b: 'Jason missed', title_b_named: true }] }))
      }
      return base(path, init)
    }))
    renderReview()
    fireEvent.click(await screen.findByTestId('rv-streamer'))
    fireEvent.change(screen.getByTestId('rv-streamer-input'), { target: { value: ' Jason ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect((screen.getByTestId('rv-streamer')).textContent).toContain('Streamer: Jason · change'))
    expect(posted('/api/streamer')[0]).toEqual({ pid: 'p1', name: 'Jason' })
    fireEvent.click(within(screen.getByTestId('rv-title-opts')).getByRole('button', { name: /Jason missed/ }))
    expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Jason missed')
    await waitFor(() => expect(posted('/api/clip_state').at(-1)).toMatchObject({ id: 1, title: 'Jason missed', userTitle: true }))
  })

  it('Exact preview renders a few seconds like the export and shows them until closed', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    let polls = 0
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/preview_render') { calls.push([path, JSON.parse(String(init!.body))]); return new Response(JSON.stringify({ job: 'j1' })) }
      if (path === '/api/job/j1') return new Response(JSON.stringify(++polls < 2
        ? { id: 'j1', kind: 'preview', status: 'running', step: 'Rendering', progress: 0.5 }
        : { id: 'j1', kind: 'preview', status: 'done', result: { url: '/files/p1/preview/a.mp4', start: 20, end: 26 } }))
      return base(path, init)
    }))
    renderReview()
    fireEvent.click(await screen.findByTestId('rv-exact-btn'))
    await waitFor(() => expect(screen.getByTestId('rv-exact').getAttribute('src')).toBe('/files/p1/preview/a.mp4'), { timeout: 3000 })
    expect(posted('/api/preview_render')[0]).toMatchObject({ pid: 'p1', clip: { id: 1, start: 20, end: 35, title: 'Clip 1' } })
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByTestId('rv-exact')).toBeNull())
  })

  it('a live session: new moments arrive, Clip last 30s and Stop; 6.0.0: no Hands-free switch', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    const moment = (id: number, pid: string, abs: number) => ({ id, pid, start: 5, end: 20, abs_start: abs, title: `Moment ${id}`, vod: `/vod/${pid}`, listened: true })
    let clips = [moment(1, 'm1', 60)]
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) as Record<string, any> : undefined
      if (path.startsWith('/api/live/s1')) {
        calls.push([path, body])
        if (path.endsWith('/clip') || path.endsWith('/stop')) return new Response(JSON.stringify({ ok: true }))
        return new Response(JSON.stringify({ id: 's1', channel: 'somechannel', status: 'recording', recorded: 300, curve: [1, 2, 3],
          chat_connected: true, chat_per_min: 42, chat_state: 'ok', clips,
          songs: { on: true, named: 3, pending: 1 } }))
      }
      return base(path, init)
    }))
    render(<ToastProvider><ConfirmProvider><ReviewView pid="s1" live /></ConfirmProvider></ToastProvider>)
    expect(await screen.findByRole('heading', { name: 'somechannel' })).toBeTruthy()
    expect(screen.getByTestId('rv-live-state').textContent).toBe('Live')
    // Recognise songs while recording (5.8): the songs named so far, and what's still being recognised on hover
    const songs = screen.getByTestId('rv-live-songs')
    expect(songs.textContent).toBe('Songs 3')
    expect(songs.getAttribute('title')).toBe('1 music stretch still being recognised')
    await waitFor(() => expect((screen.getByTestId('rv-title-input') as HTMLInputElement).value).toBe('Moment 1'))
    clips = [...clips, moment(1, 'm2', 200)]
    await waitFor(() => expect(screen.getAllByTestId('rv-row')).toHaveLength(2), { timeout: 3000 })
    expect(within(screen.getByTestId('toasts')).getByText('New moment: Moment 1')).toBeTruthy()
    fireEvent.click(screen.getByTestId('rv-live-clip'))
    await waitFor(() => expect(posted('/api/live/s1/clip')).toEqual([{ seconds: 30 }]))
    expect(screen.queryByTestId('rv-live-auto')).toBeNull()
    expect(screen.getByTestId('rv-live').textContent).not.toMatch(/hands-free/i)
    fireEvent.click(screen.getByTestId('rv-live-stop'))
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Stop' }))
    await waitFor(() => expect(posted('/api/live/s1/stop')).toEqual([{}]))
    expect(screen.queryByTestId('rv-detect-open')).toBeNull()
  })

  it('a live moment says what Clip Radar did with it (an old record too); a clip that is not live asks nothing', async () => {
    const base = fetch as unknown as (p: string, i?: RequestInit) => Promise<Response>
    const asked: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (/^\/api\/autopilot\//.test(path)) {
        asked.push(path)
        return new Response(JSON.stringify([
          { t: 1762390001, event: 'clip_titled', step: 'hands_free_render', outcome: 'held', why: 'Held for review: Your blocked word (pineapple)', ms: 2 },
          { t: 1762390000, event: 'moment_found', step: 'title_moment', outcome: 'ran', ms: 0 },
          { t: 1762390001, event: 'clip_titled', step: 'latency_title', outcome: 'ran', ms: 0 }]))
      }
      if (path.startsWith('/api/live/s1')) {
        return new Response(JSON.stringify({ id: 's1', channel: 'somechannel', status: 'recording', recorded: 300, curve: [1, 2, 3],
          chat_connected: true, chat_state: 'ok', clips: [{ id: 1, pid: 'm1', start: 5, end: 20, abs_start: 60, title: 'Moment 1',
            vod: '/vod/m1', listened: true, held: 'Held for review: Your blocked word (pineapple)' }] }))
      }
      return base(path, init)
    }))
    render(<ToastProvider><ConfirmProvider><ReviewView pid="s1" live /></ConfirmProvider></ToastProvider>)
    const box = await screen.findByTestId('what-happened')
    expect(asked[0]).toBe('/api/autopilot/m1/1')
    expect(within(box).getAllByRole('listitem').map(l => l.textContent!.slice((l.querySelector('.muted')?.textContent?.length ?? 0) + 1))).toEqual([
      'Sent to be captioned and titled', 'Not rendered on its own: Held for review: Your blocked word (pineapple)'])
    cleanup()
    asked.length = 0
    renderReview()
    await screen.findAllByTestId('rv-row')
    expect(screen.queryByTestId('what-happened')).toBeNull()
    expect(asked).toEqual([])
  })

  it('a video that is not open any more says how to get it back', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: 'This session expired. Press Find clips again.' }), { status: 404 })))
    renderReview()
    // 5.35.0: an ended session is said calmly, with the button to open it again (not a red error)
    expect((await screen.findByTestId('rv-ended')).textContent).toContain('This session has ended')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('link', { name: 'Open it from Your streams' }).getAttribute('href')).toBe('#home')
  })

  it('anything else that went wrong opening a video is still an error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: 'The video file is missing.' }), { status: 500 })))
    renderReview()
    expect((await screen.findByRole('alert')).textContent).toContain('The video file is missing')
    expect(screen.getByRole('link', { name: 'Home › Your streams' })).toBeTruthy()
  })
})

describe('Moments with no video open (5.42.0)', () => {
  it('says Live only for a stream still going, and Stopped for one that ended', async () => {
    const live = (id: string, status: string, moments: number) =>
      ({ type: 'live', id, status, title: `${id} (live)`, source: `https://www.twitch.tv/${id}`, moments })
    vi.stubGlobal('fetch', vi.fn(async (path: string) => new Response(JSON.stringify(path === '/api/sources'
      ? { items: [live('kyedae', 'recording', 4), live('summit1g', 'stopped', 2)], limits: { downloads: 2, lives: 3 } }
      : { ok: true }), { status: 200 })))
    render(<ToastProvider><ConfirmProvider><ReviewView pid={undefined} /></ConfirmProvider></ToastProvider>)
    const rows = await screen.findAllByRole('link')
    expect(rows.map(r => r.textContent)).toEqual(['kyedae (live)Live · 4 moments so far', 'summit1g (live)Stopped · 2 moments'])
  })

  it('keeps the keys behind a "?" under a clip', async () => {
    renderReview()
    const help = await screen.findByText('Keyboard shortcuts')
    expect(help.querySelector('[data-help="Keyboard shortcuts"]')).toBeTruthy()
    expect(screen.getByText(/Enter keep · X skip/).getAttribute('role')).toBe('tooltip')   // only in the hover bubble
  })
})
