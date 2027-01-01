import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import type { Draft } from './draft'
import { Maker } from './Maker'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const clip = (id: number) => ({ moment_id: id, title: `Clip ${id}`, streamer: 'nova', score: 80, when: 1_796_000_000, length: 20 })

/** A fake server with `n` clips that match, given out `limit` at a time like the real one. */
function show(n: number, start: number[], plan?: { missing_ids: number[]; rendering_ids: number[] }) {
  const all = Array.from({ length: n }, (_, i) => clip(i + 1))
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const limit = Number(new URL(path, 'http://x').searchParams.get('limit'))
    if (path.startsWith('/api/compilation/last_month')) return new Response(JSON.stringify({ month: '2026-11', name: 'Best of nova, November 2026', moments: [2, 1] }))
    const ids = init?.body ? (JSON.parse(String(init.body)) as { moments: number[] }).moments : []
    const body = path.startsWith('/api/compilation/plan')
      ? plan ? { clips: [], ...plan } : { clips: ids.map(id => ({ moment_id: id, title: `Clip ${id}`, length: 20, used: id === 2 ? ['Old one'] : [] })), missing: [], missing_ids: [],
        twice: ids.includes(1) && ids.includes(3) ? [{ moment_id: 3, title: 'Clip 3', with: 'Clip 1' }] : [] }
      : { clips: limit ? all.slice(0, limit) : all, total: n, streamers: [{ name: 'nova', clips: n }], any: n > 0, ledger: 'ok' }
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
  let now: number[] = start
  function Host() {
    const [draft, setDraft] = useState<Draft>({ moments: start, name: '', order: 'picked', shape: '' })
    now = draft.moments
    return <Maker draft={draft} setDraft={p => setDraft(d => ({ ...d, ...p(d) }))} job={undefined} running={false}
                  onStarted={() => {}} made="" onSeeMade={() => {}} onNew={() => {}} />
  }
  render(<ToastProvider><ConfirmProvider><Host /></ConfirmProvider></ToastProvider>)
  return () => now
}
const button = async () => {
  const b = await screen.findByTestId<HTMLButtonElement>('cp-all')
  await waitFor(() => expect(b.disabled).toBe(false))
  return b
}

describe('Select all', () => {
  it('adds every clip once, after the ones already in', async () => {
    const moments = show(5, [3])
    const b = await button()
    fireEvent.click(b)
    await waitFor(() => expect(moments()).toEqual([3, 1, 2, 4, 5]))
    expect(b.disabled).toBe(true)
  })

  it('adds the ones not on screen yet too, however many there are (6.34.0: no limit)', async () => {
    const moments = show(500, Array.from({ length: 20 }, (_, i) => i + 1))
    const b = await button()
    fireEvent.click(b)
    await waitFor(() => expect(moments()).toEqual(Array.from({ length: 500 }, (_, i) => i + 1)))
    fireEvent.click(b)
    expect(await screen.findByText('They’re all in the video already.')).toBeTruthy()
    expect(moments()).toHaveLength(500)
  })
})

describe('Unselect all (6.62.0)', () => {
  it('is off with nothing picked', async () => {
    show(3, [])
    await button()
    expect(screen.getByTestId<HTMLButtonElement>('cp-none').disabled).toBe(true)
  })

  it('takes out every clip, on screen or not, and Undo puts them back in their order before any added since', async () => {
    const moments = show(5, [4, 99, 2])
    await button()
    fireEvent.click(screen.getByTestId('cp-none'))
    await waitFor(() => expect(moments()).toEqual([]))
    fireEvent.click(document.querySelector('[data-testid=cp-clip][data-id="1"]')!)
    fireEvent.click(await screen.findByText('Undo'))
    await waitFor(() => expect(moments()).toEqual([4, 99, 2, 1]))
  })
})

describe('Used before, and in twice (6.61.0)', () => {
  it('says which, and the video can still be made', async () => {
    const moments = show(3, [1, 2, 3])
    const box = await screen.findByTestId('cp-again-warn')
    expect(box.textContent).toContain('“Clip 3” is the same moment as “Clip 1”.')
    expect(box.textContent).toContain('“Clip 2” was in Old one.')
    expect(screen.getByTestId<HTMLButtonElement>('cp-make').disabled).toBe(false)
    fireEvent.click(screen.getByText('Take one out'))
    await waitFor(() => expect(moments()).toEqual([1, 2]))
  })

  it('Select all says how many were in already', async () => {
    show(5, [3])
    fireEvent.click(await button())
    expect(await screen.findByText('Added 4. 1 was in the video already.')).toBeTruthy()
  })
})

describe('Best of last month (6.61.0)', () => {
  it('asks before it replaces your clips, then fills the video in and starts nothing', async () => {
    const moments = show(3, [3])
    fireEvent.click(await screen.findByTestId('cp-last-month'))
    fireEvent.click(await screen.findByText('Replace'))
    await waitFor(() => expect(moments()).toEqual([2, 1]))
    expect((await screen.findByTestId<HTMLInputElement>('cp-name')).value).toBe('Best of nova, November 2026')
    expect(screen.getByRole('radio', { name: 'Horizontal' }).getAttribute('aria-checked')).toBe('true')
    expect(vi.mocked(fetch).mock.calls.filter(c => c[0] === '/api/compilation' || String(c[0]).includes('handoff'))).toHaveLength(0)
  })
})

describe('Clips still rendering (6.74.0)', () => {
  it('said as that, not as gone, also before any clip was ever rendered', async () => {
    show(0, [1, 2], { missing_ids: [1, 2], rendering_ids: [1] })
    expect((await screen.findByTestId('cp-rendering')).textContent).toMatch(/^1 clip still rendering\. It joins/)
    expect(screen.getByText(/1 clip left out: the file isn’t on this PC any more/)).toBeTruthy()
    expect(screen.queryByText('No clips to join yet')).toBeNull()
  })
})

describe('Censoring', () => {
  it('starts as the server says, and what you pick is sent with the speech model (6.38.0)', async () => {
    show(3, [1, 2])
    const mute = await screen.findByRole('radio', { name: 'Mute' })
    expect(mute.getAttribute('aria-checked')).toBe('true')
    fireEvent.click(screen.getByRole('radio', { name: 'Bleep' }))
    fireEvent.click(screen.getByTestId('cp-make'))
    const sent = () => vi.mocked(fetch).mock.calls.filter(c => c[0] === '/api/compilation').map(c => JSON.parse(String(c[1]?.body)))
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(sent()[0]).toMatchObject({ moments: [1, 2], censor: 'bleep', whisper_model: expect.any(String) })
  })
})
