import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FileThumb } from '../../api/schemas'
import { ToastProvider } from '../../components/Toasts'
import { ThumbnailPanel } from './ThumbnailPanel'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })
const video = (thumb: object, more: object = {}) => FileThumb.parse({ id: 'p1', title: 'Friday', exists: true, thumb, job: null, ...more })
const F = (id: string, round = 1) => ({ id, t: Number(id), title: 'Boss', words: `clip *${id}*`, face: [0, 0.8, 0.1, 0.95], cam: [0, 0.7, 0.2, 0.3], round })
function show(v: FileThumb) {
  const calls: Array<[string, unknown]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, JSON.parse(String(init?.body))])
    return new Response(JSON.stringify(path.endsWith('grab') ? F('77', 0) : { job: 'j', round: 1, frames: [] }), { status: 200 })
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
    await waitFor(() => expect(calls).toEqual([['/api/thumbnail/find', { video: 'p1' }]]))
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
    await waitFor(() => expect(calls).toEqual([['/api/thumbnail/grab', { video: 'p1', t: 77 }]]))
  })
  it('says which picture the upload takes, and takes it off', async () => {
    const calls = show(video({ round: 1, frames: [F('1')], file: 'Friday thumbnail.jpg' }))
    expect(screen.getByTestId('thumb-using').textContent).toContain('Friday thumbnail.jpg')
    fireEvent.click(screen.getByTestId('thumb-forget'))
    await waitFor(() => expect(calls).toEqual([['/api/thumbnail/forget', { video: 'p1' }]]))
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
  it('makes a call with one person or two, and keeps the names on every choice', () => {
    show(video({ round: 1, frames: [{ ...F('1'), face2: [0.6, 0.2, 0.8, 0.5] }, F('2')] }))
    fireEvent.click(screen.getByTestId('thumb-open'))
    fireEvent.click(screen.getByRole('radio', { name: 'Call' }))
    expect(screen.getByTestId('thumb-same').getAttribute('aria-checked')).toBe('true')
    fireEvent.change(screen.getByTestId('thumb-name'), { target: { value: 'Ann' } })
    fireEvent.change(screen.getByTestId('thumb-name2'), { target: { value: 'Bo' } })
    fireEvent.click(screen.getByTestId('thumb-alone'))
    expect(screen.queryByTestId('thumb-name2')).toBeNull()
    fireEvent.click(screen.getByTestId('thumb-mate'))
    expect((screen.getByTestId('thumb-name2') as HTMLInputElement).value).toBe('Bo')
    fireEvent.click(screen.getAllByTestId('thumb-pick')[1]!)
    fireEvent.click(screen.getByRole('radio', { name: 'Call' }))
    expect((screen.getByTestId('thumb-name') as HTMLInputElement).value).toBe('Ann')
  })
  it("never puts another stream's face in a compilation's call", () => {
    show(video({ round: 1, frames: [F('1'), F('2')], mixed: true }))
    fireEvent.click(screen.getByTestId('thumb-open'))
    fireEvent.click(screen.getByRole('radio', { name: 'Call' }))
    expect(screen.queryByTestId('thumb-mate')).toBeNull()
  })
  it('offers side by side and reaction, a shout along the bottom and name labels', () => {
    show(video({ round: 1, frames: [{ ...F('1'), person: { box: [0, 0.7, 0.2, 0.3], left: false, right: false } }, F('2')] }))
    fireEvent.click(screen.getByTestId('thumb-open'))
    fireEvent.click(screen.getByRole('radio', { name: 'Side by side' }))
    fireEvent.click(screen.getByTestId('thumb-mate'))
    fireEvent.click(screen.getByRole('radio', { name: 'Reaction' }))
    expect(screen.getByTestId('thumb-alone').getAttribute('aria-checked')).toBe('true')
    fireEvent.click(screen.getByTestId('thumb-behind'))
    fireEvent.change(screen.getByTestId('thumb-words2'), { target: { value: 'lol' } })
    fireEvent.click(screen.getByRole('button', { name: 'DAY 1' }))
    expect((screen.getByTestId('thumb-words2') as HTMLInputElement).value).toBe('DAY 1')
    for (let i = 0; i < 3; i++) fireEvent.click(screen.getByTestId('thumb-label-add'))
    expect(screen.getAllByTestId('thumb-label')).toHaveLength(3)
    expect(screen.queryByTestId('thumb-label-add')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Remove label 1' }))
    expect(screen.getAllByTestId('thumb-label')).toHaveLength(2)
  })
  it('shows how the search is going, with Cancel', () => {
    show(video({ round: 0, frames: [] }, { job: { id: 'j', kind: 'thumbnail', status: 'running', step: 'Looking for the best frames', progress: 0.4, log: [] } }))
    expect(screen.getByTestId('thumb-finding').textContent).toContain('Looking for the best frames')
    expect(screen.queryByTestId('thumb-find')).toBeNull()
  })
})
