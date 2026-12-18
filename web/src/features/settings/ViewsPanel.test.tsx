import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { Performance } from '../../api/schemas'
import { useLine, ViewsPanel } from './ViewsPanel'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const view = (o: Record<string, unknown> = {}) => ({
  enabled: true, posts: 71, checked: 1790000000, paused: {},
  accounts: [{ key: 'tiktok:MS4w', platform: 'tiktok', name: '@novaclips.daily', posts: 45, first: 1790000000 },
    { key: 'youtube:UCabc', platform: 'youtube', name: 'Nova Clips Daily', posts: 26, first: 1790000000 }], ...o,
})

function server(calls: Array<[string, unknown]>, state: Record<string, unknown> = view()) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    calls.push([path, body])
    const out = path === '/api/performance/check' ? { queued: 3 }
      : path === '/api/performance/settings' ? { ...state, ...body } : state
    return new Response(JSON.stringify(out), { status: 200 })
  })
}

const show = () => render(<ToastProvider><ConfirmProvider><ViewsPanel /></ConfirmProvider></ToastProvider>)

describe('Settings › Views (5.9.0)', () => {
  it('lists the accounts, with what the setting does on hover', async () => {
    vi.stubGlobal('fetch', server([]))
    show()
    const table = await screen.findByTestId('views-accounts')
    expect(within(table).getAllByRole('row').slice(1).map(r => r.textContent)).toEqual([
      expect.stringMatching(/^@novaclips\.dailyTikTok45 posts tracked · first /),
      expect.stringMatching(/^Nova Clips DailyYouTube26 posts tracked · first /)])
    const help = screen.getAllByRole('button', { name: 'What this does' })[0]!
    expect(document.getElementById(help.getAttribute('aria-describedby')!)?.textContent).toMatch(/only while Clip Radar is open/)
    const check = screen.getByRole('button', { name: 'Check now' })
    expect(document.getElementById(check.getAttribute('aria-describedby')!)?.textContent).toMatch(/last 15 minutes are skipped/)
  })

  it('switches checking off', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show()
    const box = await screen.findByTestId('views-on') as HTMLInputElement
    await waitFor(() => expect(box.disabled).toBe(false))
    fireEvent.click(box)
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/settings', { enabled: false }]))
  })

  it('forgets one account after asking, and says your posts are not touched', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    show()
    fireEvent.click(await screen.findByRole('button', { name: 'Forget @novaclips.daily' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog.textContent).toMatch(/The numbers of its 45 posts are deleted from this PC\. Your posts on TikTok aren’t touched\./)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Forget' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/forget', { account: 'tiktok:MS4w' }]))
  })

  it('says when a site is limiting checks, and when there is nothing yet', async () => {
    vi.stubGlobal('fetch', server([], view({ accounts: [], posts: 0, paused: { tiktok: 1790086400 } })))
    show()
    expect((await screen.findByTestId('views-paused')).textContent).toMatch(/^TikTok is limiting checks; trying again /)
    expect(screen.getByText('No posts yet. When you post a clip from Exports, it shows up here.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Forget everything' })).toBeNull()
  })

  it('6.12.0: sets how much ranking uses views, each option saying what it does', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, view({ use: 'off', ranking: { status: 'off', use: 'off', posts: 52, min: 20, full: 100 } })))
    show()
    const group = await screen.findByRole('radiogroup', { name: 'Use views when ranking clips' })
    const opts = within(group).getAllByRole('radio')
    expect(opts.map(o => o.textContent)).toEqual(['Off', 'A little', 'More'])
    expect(opts[0]!.getAttribute('aria-checked')).toBe('true')
    const tip = (el: Element) => document.getElementById(el.closest('.tip')!.querySelector('[role=tooltip]')!.id)?.textContent ?? ''
    expect(tip(opts[0]!)).toMatch(/still collected and shown in Results/)
    expect(tip(opts[1]!)).toMatch(/at most 1\.5 points/)
    expect(tip(opts[2]!)).toMatch(/up to 2\.5 points/)
    const helps = screen.getAllByRole('button', { name: 'What this does' }).map(h => document.getElementById(h.getAttribute('aria-describedby')!)?.textContent ?? '')
    expect(helps.some(t => /never adds or removes moments/.test(t))).toBe(true)
    expect(screen.getByTestId('views-use-line').textContent).toBe('Ranking ignores views.')
    fireEvent.click(opts[1]!)
    await waitFor(() => expect(calls).toContainEqual(['/api/performance/settings', { use: 'little' }]))
  })
})

describe('useLine (6.12.0)', () => {
  const P = (ranking: Record<string, unknown>) => Performance.parse({ ...view(), use: 'little', ranking: { use: 'little', min: 20, full: 100, ...ranking } })
  it('says what ranking does with views now', () => {
    expect(useLine(P({ status: 'not_enough', posts: 12 }))).toBe("Not used yet: 12 of 20 posts have a week of views and the moment's signals.")
    expect(useLine(P({ status: 'failed_check', posts: 279, check: { concordance: 0.524, newest: 70 } })))
      .toBe("Paused: views didn't help predict which of your newest posts did better (52% of pairs, a coin toss is 50%). It checks again as more posts reach a week.")
    expect(useLine(P({ status: 'on', posts: 52, trust: 0.52 }))).toBe('In use at 52% of its full effect (full at 100 posts).')
    expect(useLine(Performance.parse(view()))).toBe('Ranking ignores views.')
  })
})
