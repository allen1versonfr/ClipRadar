import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { StatusBar } from '../../components/StatusBar'
import { ToastProvider } from '../../components/Toasts'
import type { Status } from '../../api/schemas'
import { CompilationsView } from './CompilationsView'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const OFF = { every: '', day: 0, next: 0, due: 0, last: 0, moments: [] as number[] }
const DUE = { every: 'month', day: 1, next: 1_801_000_000, due: 1_798_700_000, last: 1_796_000_000, moments: [1, 2, 3] }

/** A fake server with the reminder as `first`, which what's sent changes as the real one does. */
function open(first: typeof OFF) {
  let now = first
  const sent: object[] = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const b = init?.body ? JSON.parse(String(init.body)) as { every?: string; day?: number; skip?: boolean; moments?: number[] } : {}
    if (path === '/api/compilation/reminder') {
      sent.push(b)
      now = b.skip ? { ...now, due: 0, moments: [] } : { ...OFF, every: b.every!, day: b.day!, next: 1_801_000_000 }
    }
    const body = path === '/api/compilation' ? { made: [], job: '', reminder: now } : path === '/api/compilation/reminder' ? now
      : path === '/api/compilation/plan' ? { clips: b.moments!.map(id => ({ moment_id: id, title: `Clip ${id}`, length: 20 })) }
      : { clips: [], total: 0, any: true, ledger: 'ok' }
    return new Response(JSON.stringify(body), { status: 200 })
  }))
  render(<ToastProvider><ConfirmProvider><CompilationsView /></ConfirmProvider></ToastProvider>)
  return sent
}
const draft = () => (JSON.parse(localStorage.getItem('vc_compilationDraft') ?? '{"moments":[]}') as { moments: number[] }).moments

describe('Compilation reminder (6.77.0)', () => {
  it('picks how often and the day, and says when the next one is', async () => {
    const sent = open(OFF)
    fireEvent.change(await screen.findByTestId('cp-every'), { target: { value: 'week' } })
    fireEvent.change(await screen.findByTestId('cp-day'), { target: { value: '4' } })
    await waitFor(() => expect(sent).toEqual([{ every: 'week', day: 0 }, { every: 'week', day: 4 }]))
    expect((await screen.findByTestId('cp-next')).textContent).toMatch(/^Next: ./)
    expect(screen.queryByTestId('cp-due')).toBeNull()
  })

  it('when due, the new clips are picked already, once: taken out, they stay out until you ask', async () => {
    open(DUE)
    await waitFor(() => expect(screen.getByTestId('cp-due').textContent).toContain('Your monthly compilation is due. 3 clips since your last one, picked and ready to check.'))
    expect(draft()).toEqual([1, 2, 3])
    fireEvent.click(screen.getByTestId('cp-none'))
    expect(screen.getByTestId('cp-due').textContent).toContain('none of them picked')
    cleanup()
    open(DUE)
    fireEvent.click(await screen.findByText('Pick all 3'))
    expect(draft()).toEqual([1, 2, 3])
  })

  it('leaves a video you started alone, and can add to it', async () => {
    localStorage.setItem('vc_compilationDraft', JSON.stringify({ moments: [9, 2], name: 'Mine', order: 'picked', shape: '' }))
    open(DUE)
    await waitFor(() => expect(screen.getByTestId('cp-due').textContent).toContain('1 of them picked'))
    expect(draft()).toEqual([9, 2])
    fireEvent.click(screen.getByTestId('cp-due-pick'))
    expect(draft()).toEqual([9, 2, 1, 3])
  })

  it('Not this time hides it and keeps your clips', async () => {
    const sent = open(DUE)
    fireEvent.click(await screen.findByTestId('cp-due-skip'))
    await waitFor(() => expect(screen.queryByTestId('cp-due')).toBeNull())
    expect(sent).toEqual([{ skip: true }])
    expect(draft()).toEqual([1, 2, 3])
  })

  it('with no new clips, says that', async () => {
    open({ ...DUE, moments: [] })
    expect((await screen.findByTestId('cp-due')).textContent).toContain('No new clips since your last one.')
    expect(screen.queryByTestId('cp-due-pick')).toBeNull()
  })

  it('the bar at the bottom says it on every screen, and leads there', () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 200 })))
    render(<StatusBar status={{ compilation_due: 'week' } as Status} error={undefined} queue={undefined} />)
    expect(screen.getByRole('link', { name: 'Your weekly compilation is due' }).getAttribute('href')).toBe('#compilations')
  })
})
