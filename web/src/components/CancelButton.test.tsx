import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CancelButton, TRUST_PRESS_MS } from './CancelButton'
import { DeepBox } from '../features/review/StreamTools'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers() })

type Call = { path: string; body: unknown }
function server(answer: (body: { job: string }) => { status: number; json: unknown } | Promise<{ status: number; json: unknown }>) {
  const calls: Call[] = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body ?? '{}'))
    calls.push({ path, body })
    const r = await answer(body)
    return new Response(JSON.stringify(r.json), { status: r.status })
  }))
  return calls
}
const running = (id = 'j1', cancelling?: boolean) => ({ id, status: 'running', ...(cancelling === undefined ? {} : { cancelling }) })
const flush = () => act(async () => { await new Promise(r => setTimeout(r, 0)) })

describe('Cancel on a running job (5.24.0)', () => {
  it('says Cancelling… the moment it is pressed, before the server answers, and sends that job its own id', async () => {
    let answer: (v: { status: number; json: unknown }) => void = () => {}
    const calls = server(() => new Promise(r => { answer = r }))
    render(<CancelButton job={running('export-7')} />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    const busy = screen.getByTestId('job-cancel-busy')
    expect(busy.textContent).toBe('Cancelling…')
    expect((busy as HTMLButtonElement).disabled).toBe(true)
    expect(calls).toEqual([{ path: '/api/cancel', body: { job: 'export-7' } }])
    answer({ status: 200, json: { ok: true, job: { id: 'export-7', kind: 'vodexport', status: 'running', cancelling: true } } })
    await flush()
    expect(screen.getByTestId('job-cancel-busy').textContent).toBe('Cancelling…')
  })

  it('Stop says Stopping…, and tells you what happens to a step that can\'t stop at once', async () => {
    server(() => ({ status: 200, json: { ok: true, job: { id: 'j1', kind: 'segfind', status: 'running', cancelling: true } } }))
    render(<CancelButton job={running()} label="Stop" />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    await flush()
    const busy = screen.getByTestId('job-cancel-busy')
    expect(busy.textContent).toBe('Stopping…')
    expect(busy.getAttribute('aria-describedby')).toBeTruthy()
    expect(document.getElementById(busy.getAttribute('aria-describedby')!)?.textContent).toMatch(/thrown away/)
  })

  it('stays Cancelling… while the job is still stopping, even when a look from before the press arrives', async () => {
    server(() => ({ status: 200, json: { ok: true, job: { id: 'j1', kind: 'x', status: 'running', cancelling: true } } }))
    const { rerender } = render(<CancelButton job={running('j1', false)} />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    await flush()
    rerender(<CancelButton job={running('j1', false)} />)      // an answer to a look made before Cancel was pressed
    expect(screen.getByTestId('job-cancel-busy')).toBeTruthy()
    rerender(<CancelButton job={running('j1', true)} />)
    expect(screen.getByTestId('job-cancel-busy')).toBeTruthy()
  })

  it('shows Cancelling… from the job itself (pressed on another screen, or before the page was opened)', () => {
    render(<CancelButton job={running('j1', true)} />)
    expect(screen.getByTestId('job-cancel-busy').textContent).toBe('Cancelling…')
  })

  it("doesn't get stuck: the button comes back when the request fails, the job is gone, or the job says it isn't stopping", async () => {
    server(() => ({ status: 500, json: { error: 'Lost it' } }))
    render(<CancelButton job={running()} />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    await flush()
    expect(screen.getByTestId('job-cancel').textContent).toBe('Cancel')
    cleanup()

    server(() => ({ status: 200, json: { ok: false, job: null } }))         // Clip Radar restarted: no such job
    render(<CancelButton job={running()} />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    await flush()
    expect(screen.getByTestId('job-cancel').textContent).toBe('Cancel')
    cleanup()

    const now = vi.spyOn(Date, 'now')
    now.mockReturnValue(1_000_000)
    server(() => ({ status: 200, json: { ok: true, job: { id: 'j1', kind: 'x', status: 'running', cancelling: true } } }))
    const { rerender } = render(<CancelButton job={running('j1')} />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    await flush()
    expect(screen.getByTestId('job-cancel-busy')).toBeTruthy()
    now.mockReturnValue(1_000_000 + TRUST_PRESS_MS + 1)
    rerender(<CancelButton job={running('j1', false)} />)                     // well after: the server says it isn't
    expect(screen.getByTestId('job-cancel').textContent).toBe('Cancel')
    now.mockRestore()
  })

  it('a new job in the same place gets a fresh Cancel', async () => {
    server(() => ({ status: 200, json: { ok: true, job: { id: 'a', kind: 'x', status: 'running', cancelling: true } } }))
    const { rerender } = render(<CancelButton job={running('a')} />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    await flush()
    rerender(<CancelButton job={running('b')} />)
    expect(screen.getByTestId('job-cancel').textContent).toBe('Cancel')
  })

  it('refreshes the screen once the server has answered', async () => {
    server(() => ({ status: 200, json: { ok: true, job: { id: 'j1', kind: 'x', status: 'running', cancelling: true } } }))
    const onAsked = vi.fn()
    render(<CancelButton job={running()} onAsked={onAsked} />)
    fireEvent.click(screen.getByTestId('job-cancel'))
    await flush()
    expect(onAsked).toHaveBeenCalledTimes(1)
  })
})

describe('Deep scan Stop (5.24.0)', () => {
  const deep = (cancelling: boolean) => ({ state: 'running', progress: 0.4, step: 'Listening', error: '', gems: 0, can: true,
    stalled: false, cancelling })
  it('says Stopping… while the scan finishes stopping, and offers Stop otherwise', () => {
    const onStop = vi.fn()
    const { rerender } = render(<DeepBox deep={deep(false)} gems={0} onStart={() => {}} onStop={onStop} />)
    fireEvent.click(screen.getByTestId('rv-deep-stop'))
    expect(onStop).toHaveBeenCalled()
    rerender(<DeepBox deep={deep(true)} gems={0} onStart={() => {}} onStop={onStop} />)
    const b = screen.getByTestId('rv-deep-stopping') as HTMLButtonElement
    expect(b.textContent).toBe('Stopping…')
    expect(b.disabled).toBe(true)
  })
})
