import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PerfResults } from '../../api/schemas'
import { ToastProvider } from '../../components/Toasts'
import { ResultsView, Thumb } from './ResultsView'
import { monthYear, studioResult } from './results'

beforeEach(() => localStorage.setItem('vc_resultsViewSpan', '"0"'))      // the sample posts are older than a month
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  history.replaceState(null, '', '#')
})

const MAR_2024 = Date.UTC(2024, 2, 15) / 1000
const PROG = { week: 0, collecting: 0, min: 20, full: 100, eta: null, per_week: 0 }

describe('5.24.0: Find links in Studio says how far back it read, and when it stopped early', () => {
  it('a whole read: how many, and back to when', () => {
    expect(studioResult({ linked: 2, offered: 0, added: 898, read: 900, oldest: MAR_2024, complete: true }, 'TikTok Studio'))
      .toBe('Read 900 posts, back to Mar 2024: 2 links found, 898 older posts added.')
    expect(monthYear(MAR_2024)).toBe('Mar 2024')
  })
  it('a read stopped early says so, and why, instead of looking complete', () => {
    const r = { linked: 0, offered: 0, added: 3000, read: 3000, oldest: MAR_2024, complete: false, most: 3000, minutes: 20 }
    expect(studioResult({ ...r, stopped: 'cap' }, 'TikTok Studio')).toMatch(/stopped before the end of the list: it reads at most 3000 posts\. Posts from before Mar 2024 weren't read\.$/)
    expect(studioResult({ ...r, stopped: 'time' }, 'TikTok Studio')).toMatch(/it ran out of time \(20 minutes\)/)
    expect(studioResult({ ...r, stopped: 'stuck' }, 'YouTube Studio')).toMatch(/YouTube Studio's list stopped loading more\. .*try again later\.$/)
  })
  it('Results shows a short read in the warning colour', async () => {
    const body = PerfResults.parse({ enabled: true, posts: 0, accounts: [], progress: PROG, items: [{ key: 'tiktok:1', platform: 'tiktok', title: 'A post' }],
      studio: { tiktok: { running: false, result: { linked: 0, offered: 0, added: 30, read: 30, oldest: MAR_2024, complete: false, stopped: 'time', minutes: 20 } } } })
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status: 200 })))
    render(<ToastProvider><ResultsView /></ToastProvider>)
    const said = await screen.findByTestId('results-studio-said-tiktok')
    expect(said.textContent).toMatch(/Read 30 posts, back to Mar 2024.*ran out of time/)
    expect(said.className).toContain('warn-tx')
  })
})

describe('5.24.0: a post without a cover shows a placeholder, not a black box', () => {
  it('a cover shows as an image', () => {
    const { container } = render(<Thumb src="/files/_views/7714741545034861855.jpg" />)
    expect(container.querySelector('img')?.getAttribute('src')).toBe('/files/_views/7714741545034861855.jpg')
    expect(screen.queryByTestId('no-cover')).toBeNull()
  })
  it('none: a placeholder, named for a screen reader', () => {
    render(<Thumb src="" />)
    expect(screen.getByRole('img', { name: 'No cover image' }).className).toContain('no-cover')
  })
  it('one that fails to load: the placeholder too', () => {
    const { container } = render(<Thumb src="/files/_views/gone.jpg" />)
    fireEvent.error(container.querySelector('img')!)
    expect(screen.getByTestId('no-cover')).toBeTruthy()
  })
  it('in the list and the selected post, older posts without one show the placeholder', async () => {
    const body = PerfResults.parse({ enabled: true, posts: 2, accounts: [], progress: PROG, items: [
      { key: 'tiktok:1', platform: 'tiktok', title: 'Has one', thumb: '/files/_views/1.jpg', posted_at: 1790000000 },
      { key: 'tiktok:2', platform: 'tiktok', title: 'Old one', thumb: '', old: true, posted_at: 1700000000 }] })
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status: 200 })))
    render(<ToastProvider><ResultsView /></ToastProvider>)
    const rows = await screen.findAllByTestId('results-row')
    expect(within(rows[0]!).queryByTestId('no-cover')).toBeNull()
    expect(within(rows[1]!).getByTestId('no-cover')).toBeTruthy()
    fireEvent.click(rows[1]!)
    expect(within(await screen.findByTestId('results-detail')).getByText('No cover image')).toBeTruthy()
  })
})
