import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { VodExportVideo } from '../../api/schemas'
import { ToastProvider } from '../../components/Toasts'
import { ThumbnailPanel } from './ThumbnailPanel'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })
const video = (thumb: object, more: object = {}) => VodExportVideo.parse({ pid: 'p1', title: 'Friday', duration: 100, exists: true, has_audio: true, copyable: true, thumb, ...more })
const F = (id: string, round = 1) => ({ id, t: Number(id), title: 'Boss', words: `clip *${id}*`, face: [0, 0.8, 0.1, 0.95], cam: [0, 0.7, 0.2, 0.3], round })
function show(v: VodExportVideo) {
  const calls: Array<[string, unknown]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, JSON.parse(String(init?.body))])
    return new Response(JSON.stringify(path.endsWith('thumb_frame') ? F('77', 0) : { job: 'j', round: 1, frames: [] }), { status: 200 })
  }))
  render(<ToastProvider><ThumbnailPanel v={v} now={77} refresh={async () => {}} /></ToastProvider>)
  return calls
}

describe('Make a thumbnail', () => {
  it('starts empty: nothing is looked for until you ask', async () => {
    const calls = show(video({ round: 0, frames: [] }))
    expect(calls).toEqual([])
    expect(screen.queryByTestId('thumb-editor')).toBeNull()
    fireEvent.click(screen.getByTestId('thumb-find'))
    await waitFor(() => expect(calls).toEqual([['/api/vodexport/thumb_find', { pid: 'p1' }]]))
  })
  it('shows the newest six and your own moment; older frames stay in Frame', async () => {
    const calls = show(video({ round: 2, frames: [F('1'), F('2', 2), F('3', 2), F('9', 0)] }))
    fireEvent.click(screen.getByTestId('thumb-open'))
    expect(screen.getAllByTestId('thumb-pick')).toHaveLength(3)
    expect(screen.getAllByTestId('thumb-frame')).toHaveLength(4)
    fireEvent.change(screen.getByTestId('thumb-words'), { target: { value: 'mine' } })
    fireEvent.click(screen.getAllByTestId('thumb-pick')[1]!)
    expect((screen.getByTestId('thumb-words') as HTMLInputElement).value).toBe('clip *3*')
    fireEvent.click(screen.getAllByTestId('thumb-pick')[0]!)
    expect((screen.getByTestId('thumb-words') as HTMLInputElement).value).toBe('mine')
    fireEvent.keyDown(screen.getByTestId('thumb-editor'), { key: 'Escape' })
    expect(screen.queryByTestId('thumb-editor')).toBeNull()
    fireEvent.click(screen.getByTestId('thumb-grab'))
    await waitFor(() => expect(calls).toEqual([['/api/vodexport/thumb_frame', { pid: 'p1', t: 77 }]]))
  })
  it('says which picture the upload takes, and takes it off', async () => {
    const calls = show(video({ round: 1, frames: [F('1')], file: 'Friday thumbnail.jpg' }))
    expect(screen.getByTestId('thumb-using').textContent).toContain('Friday thumbnail.jpg')
    fireEvent.click(screen.getByTestId('thumb-forget'))
    await waitFor(() => expect(calls).toEqual([['/api/vodexport/thumb_forget', { pid: 'p1' }]]))
  })
  it('offers Cut out only on a frame that has one, and says so', () => {
    show(video({ round: 1, frames: [{ ...F('1'), person: { box: [0, 0.7, 0.2, 0.3], left: false, right: false } }, F('2')] }))
    fireEvent.click(screen.getByTestId('thumb-open'))
    expect(screen.getByRole('radio', { name: 'Cut out' }).getAttribute('aria-checked')).toBe('true')
    fireEvent.click(screen.getAllByTestId('thumb-pick')[1]!)
    expect(screen.queryByRole('radio', { name: 'Cut out' })).toBeNull()
    expect(screen.getByRole('radio', { name: 'In a box' }).getAttribute('aria-checked')).toBe('true')
    expect(screen.getByTestId('thumb-nocut')).toBeTruthy()
  })
  it('shows how the search is going, with Cancel', () => {
    show(video({ round: 0, frames: [] }, { thumb_job: { id: 'j', kind: 'thumbnail', status: 'running', step: 'Looking for the best frames', progress: 0.4, log: [] } }))
    expect(screen.getByTestId('thumb-finding').textContent).toContain('Looking for the best frames')
    expect(screen.queryByTestId('thumb-find')).toBeNull()
  })
})
