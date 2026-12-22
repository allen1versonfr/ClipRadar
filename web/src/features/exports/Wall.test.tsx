import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { ExportsView } from './ExportsView'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const P = (id: string, o: Record<string, unknown> = {}) => ({ id, status: 'done', stage: 'done', title: `Clip ${id}`, duration: 31, name: `${id}.mp4`,
  url: `/export/${id}`, thumb: `/t/${id}.jpg`, platform: 'tiktok', history: [], ...o })
const post = (o: Record<string, unknown>) => ({ id: 'p', item: 's', platform: 'tiktok', local: '2026-11-30T18:30', at: 1, state: 'scheduled', by: 'you', tries: [], title: '', thumb: '', ...o })
const items = [P('old'), P('new'), P('out', { handoff: { auto: 'posted' } }), P('s', { sched: { tiktok: post({}) } }),
  P('bad', { status: 'error', stage: 'error', error: 'No layout', url: '' }), P('wait', { status: 'queued', stage: 'queued', step: 'Waiting', url: '' }),
  P('go', { status: 'rendering', stage: 'rendering', step: 'Rendering', progress: .68, eta: 40, url: '' })]

function show(extra: Record<string, unknown> = {}, list: unknown[] = items) {
  const calls: Array<[string, unknown]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    return new Response(JSON.stringify(path === '/api/queue' ? { items: list, eta: 40, workers: 1, ...extra } : { ok: true, retried: 1 }), { status: 200 })
  }))
  render(<ConfirmProvider><ToastProvider><ExportsView /></ToastProvider></ConfirmProvider>)
  return calls
}
const ids = (group: string) => within(screen.getByTestId(`ex-group-${group}`)).getAllByTestId('export-row').map(r => r.dataset.id)
const card = (id: string) => screen.getAllByTestId('export-row').find(r => r.dataset.id === id)!

describe('Exports as a wall (6.23.0)', () => {
  it('groups clips by what happens to them next, failed ones with the ones being made', async () => {
    show()
    await screen.findByTestId('exports-wall')
    expect(ids('making')).toEqual(['go', 'wait', 'bad'])
    expect(ids('ready')).toEqual(['new', 'old'])
    expect(ids('scheduled')).toEqual(['s'])
    expect(ids('posted')).toEqual(['out'])
    expect(screen.getByRole('heading', { name: 'Being made 2, 1 failed' })).toBeTruthy()
    expect(within(card('new')).getByRole('button').getAttribute('aria-pressed')).toBe('true')     // the newest ready one opens
  })

  it('fills a poster from the bottom as far as the render has got', async () => {
    show()
    await screen.findByTestId('exports-wall')
    const fill = card('go').querySelector<HTMLElement>('.ex-fill')!
    expect(fill.style.clipPath).toMatch(/^inset\((32|31\.9+\d*|32\.0+\d*)% 0(px)? 0(px)? 0(px)?\)$/)
    expect(card('go').textContent).toContain('68%')
    expect(card('wait').querySelector('.ex-fill')).toBeNull()
  })

  it('says when a clip waits for a game, or for Gaming mode', async () => {
    show({ why: 'game' })
    await screen.findByTestId('exports-wall')
    expect(within(card('wait')).getByTestId('export-status').textContent).toBe('Waiting for the game to close')
    cleanup()
    show({ why: 'gaming' })
    await screen.findByTestId('exports-wall')
    expect(within(card('wait')).getByTestId('export-status').textContent).toBe('Waiting for Gaming mode to be turned off')
  })

  it('Try again renders a failed clip again; ticking works from the poster', async () => {
    const calls = show()
    await screen.findByTestId('exports-wall')
    fireEvent.click(within(card('bad')).getByTestId('export-retry'))
    await waitFor(() => expect(calls).toContainEqual(['/api/queue/retry', { id: 'bad' }]))
    fireEvent.click(within(card('old')).getByTestId('export-tick'))
    expect(screen.getByTestId('ex-bulk').textContent).toContain('1 ticked')
    expect(within(card('new')).getByRole('button').getAttribute('aria-pressed')).toBe('true')      // ticking doesn't open it
  })

  it('shows the clip itself, then its moment in the stream when that picture is gone', async () => {
    show({}, [P('old', { stage_at: 12 })])
    await screen.findByTestId('exports-wall')
    const img = () => card('old').querySelector('img')!
    expect(img().getAttribute('src')).toBe('/api/queue/thumb/old?v=12')
    fireEvent.error(img())
    expect(img().getAttribute('src')).toBe('/t/old.jpg')
    fireEvent.error(img())
    expect(img()).toBeNull()
  })

  it('remembers the list', async () => {
    show()
    fireEvent.click(await screen.findByRole('radio', { name: 'List' }))
    expect(screen.getByTestId('exports-table')).toBeTruthy()
    cleanup()
    show()
    expect(await screen.findByTestId('exports-table')).toBeTruthy()
  })

  it('keeps what you typed for TikTok while you look at YouTube Shorts', async () => {
    show()
    fireEvent.change(await screen.findByTestId('tt-caption'), { target: { value: 'mine' } })
    fireEvent.click(screen.getByTestId('ex-tab-youtube'))
    expect(screen.getByTestId('ex-col-tiktok').hidden).toBe(true)
    expect(screen.getByTestId('ex-col-youtube').hidden).toBe(false)
    fireEvent.click(screen.getByTestId('ex-tab-tiktok'))
    expect((screen.getByTestId('tt-caption') as HTMLTextAreaElement).value).toBe('mine')
  })
})
