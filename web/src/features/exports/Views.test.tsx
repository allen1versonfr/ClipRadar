import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ExportsView } from './ExportsView'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

const base = { status: 'done', stage: 'done', duration: 27, url: '/export/x', history: [], platform: 'tiktok' }
const items = [
  { ...base, id: 'p1', title: 'He really thought that would work', handoff: { at: 1790000000, auto: 'posted' },
    yt: { at: 1790000100, auto: 'published' },
    views: [
      { platform: 'tiktok', link: 'found', how: 'studio', url: 'https://www.tiktok.com/@nova/video/7714000000000000001',
        state: 'done', views: 84200, likes: 6800, comments: 236, milestone: '7d', age_h: 168.2 },
      { platform: 'youtube', link: 'found', how: 'youtube_dialog', url: 'https://youtube.com/shorts/BGQWPY4IigY',
        state: 'collecting', views: 31000, likes: 1100, comments: 48, milestone: '3d', age_h: 72.4 }] },
  { ...base, id: 'p2', title: 'When the lag hits', handoff: { at: 1790000000 },
    views: [{ platform: 'tiktok', link: 'needed', how: 'by_hand' }] },
  { ...base, id: 'p3', title: 'Not posted yet' },
]

function server(calls: Array<[string, unknown]>, answer?: (path: string, body: unknown) => Response | undefined) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    calls.push([path, body])
    const custom = answer?.(path, body)
    if (custom) return custom
    const out = path === '/api/queue' ? { items, eta: 0, workers: 1 }
      : /performance\/(link|dismiss)$/.test(path) ? { ok: true, item: items.find(i => i.id === body?.item) ?? items[0] }
      : { ok: true }
    return new Response(JSON.stringify(out), { status: 200 })
  })
}

const show = () => render(<ToastProvider><ConfirmProvider><ExportsView /></ConfirmProvider></ToastProvider>)
const row = async (id: string) => (await screen.findAllByTestId('export-row')).find(r => r.dataset.id === id)!

describe('Exports › Views (5.9.0)', () => {
  it("shows each posted clip's views, and that a link is needed, in the list", async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    const cell = within(await row('p1')).getByTestId('export-views')
    expect(cell.textContent).toBe('84.2k7 days')
    expect(cell.getAttribute('title')).toBe('TikTok: 84,200 views · YouTube: 31,000 views')
    expect(within(await row('p1')).getByText('Shorts ✓')).toBeTruthy()
    expect(within(await row('p2')).getByTestId('export-views').textContent).toBe('Link needed')
    expect(within(await row('p3')).queryByTestId('export-views')).toBeNull()
    // the column's explanation comes up on hover (DESIGN.md: settings and columns that aren't obvious explain themselves)
    expect(screen.getByRole('button', { name: 'What this does' }).closest('th')?.textContent).toMatch(/^Views/)
    expect(screen.getAllByRole('tooltip').some(t => /1 hour, 1 day, 3 days and 7 days/.test(t.textContent ?? ''))).toBe(true)
  })

  it("shows How it's doing per platform, with where each link came from", async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    fireEvent.click(await row('p1'))
    const box = within(screen.getByTestId('export-detail')).getByTestId('how-doing')
    expect(within(box).getByTestId('hd-tiktok').textContent).toContain('84.2k')
    expect(within(box).getByTestId('hd-tiktok').textContent).toContain('6.8k')
    expect(within(box).getByTestId('hd-youtube').textContent).toContain('3 days so far')
    const links = screen.getByTestId('post-links')
    expect((within(links).getByLabelText('TikTok') as HTMLInputElement).value).toBe('https://www.tiktok.com/@nova/video/7714000000000000001')
    expect(within(links).getByText('Found by Clip Radar after TikTok said it was posted.')).toBeTruthy()
    expect(within(links).getByText('Read from YouTube Studio while uploading.')).toBeTruthy()
  })

  it('saves a pasted link, and says why one is refused', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, (path, body) => (path === '/api/performance/link' && (body as { platform: string }).platform === 'youtube'
      ? new Response(JSON.stringify({ error: "That's a TikTok link; this box is for YouTube." }), { status: 400 }) : undefined)))
    show()
    fireEvent.click(await row('p2'))
    const links = screen.getByTestId('post-links')
    expect(within(links).queryByTestId('how-doing')).toBeNull()
    fireEvent.change(within(links).getByLabelText('TikTok'), { target: { value: 'https://www.tiktok.com/@nova/video/7714000000000000002' } })
    await waitFor(() => expect(calls.some(([p]) => p === '/api/performance/link')).toBe(true), { timeout: 2000 })
    expect(calls.find(([p]) => p === '/api/performance/link')![1]).toEqual(
      { item: 'p2', platform: 'tiktok', url: 'https://www.tiktok.com/@nova/video/7714000000000000002' })
    fireEvent.change(within(links).getByLabelText('YouTube Shorts'), { target: { value: 'https://www.tiktok.com/@nova/video/1' } })
    expect(await within(links).findByRole('alert', {}, { timeout: 2000 })).toHaveProperty('textContent', "That's a TikTok link; this box is for YouTube.")
  })

  it("offers I didn't post it while a link is needed, with what it does on hover", async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show()
    fireEvent.click(await row('p2'))
    const btn = screen.getByTestId('not-posted-tiktok')
    expect(document.getElementById(btn.getAttribute('aria-describedby')!)?.textContent).toMatch(/kept rather than posted/)
    fireEvent.click(btn)
    await waitFor(() => expect(calls.some(([p, b]) => p === '/api/performance/dismiss'
      && JSON.stringify(b) === JSON.stringify({ item: 'p2', platform: 'tiktok' }))).toBe(true))
  })
})
