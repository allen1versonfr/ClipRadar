import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { OldShorts } from './OldShorts'

vi.mock('../../components/Confirm', () => ({ useConfirm: () => async () => true }))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const short = (id: string, match = '', state = '') => ({ id, title: `T ${id}`, url: `https://youtube.com/shorts/${id}`, posted_at: 1, views: 5, match, known: !!match, state })
const VIEW = { shorts: [short('a', 'v1'), short('b', 'v1'), short('c'), short('d', 'v1', 'had')],
  options: [{ id: 'v1', title: 'Friday', kind: 'vod' }, { id: 's1', title: 'League', kind: 'segment' }], job: { running: false } }
function serve(view: object, status = 200) {
  const posts: unknown[] = []
  const now = { view }
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') { posts.push(JSON.parse(String(init.body))); return new Response('{"ok":true}') }
    return new Response(JSON.stringify(now.view), { status })
  }))
  return { posts, now }
}
const look = () => { render(<OldShorts />); fireEvent.click(screen.getByText('Look for matches')) }

describe('Related video on older Shorts (6.71.0)', () => {
  it('asks for nothing until you look, then sets only what’s shown as picked', async () => {
    const { posts } = serve(VIEW)
    render(<OldShorts />)
    expect(fetch).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('Look for matches'))
    await screen.findByText('Set Related video on 2 Shorts')
    expect(screen.getByText('Already had one, left as it was')).toBeTruthy()
    expect(screen.queryByText('T c')).toBeNull()
    fireEvent.change(screen.getByLabelText('Related video for T a'), { target: { value: '' } })
    fireEvent.click(screen.getByText('Show 1 Short without a match'))
    fireEvent.change(screen.getByLabelText('Related video for T c'), { target: { value: 's1' } })
    fireEvent.click(screen.getByText('Set Related video on 2 Shorts'))
    await waitFor(() => expect(posts).toEqual([{ picks: { b: 'v1', c: 's1' } }]))
  })
  it('shows how far a run is, and stops it', async () => {
    const { posts } = serve({ ...VIEW, job: { running: true, at: 3, total: 53, step: 'Waiting for the live recording to end' } })
    look()
    await screen.findByText('3 of 53 done. Waiting for the live recording to end')
    expect(screen.queryByText(/^Set Related video on/)).toBeNull()
    fireEvent.click(screen.getByText('Stop'))
    await waitFor(() => expect(posts).toEqual([{ stop: true }]))
  })
  it('says what stopped a run, that there are no Shorts, and that looking failed', async () => {
    serve({ shorts: [], options: [], job: { running: false, error: 'Stopped: 3 Shorts in a row' } })
    look()
    await screen.findByText(/No uploaded Shorts yet/)
    expect(screen.getByText(/Stopped: 3/)).toBeTruthy()
    cleanup()
    serve({ error: 'Gone.' }, 500)
    look()
    expect((await screen.findByRole('alert')).textContent).toContain('Gone')
  })
})
