import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LiveView } from '../../api/schemas'
import { LiveHead } from './LiveHead'

const noop = () => {}

describe('live header delay counters (5.39.0)', () => {
  afterEach(() => { cleanup(); vi.useRealTimers() })
  it('ticks a forming moment down between polls and shows how far behind live clipping is', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date(1_000_000))                    // the browser's clock: 1000 s
    const L = LiveView.parse({ id: 's', status: 'recording', now: 5000, behind: 9.4,
      forming: [{ at: 70, quality: 66, ready_at: 5020 }] })   // the server's clock is 4000 s ahead: it counts anyway
    render(<LiveHead live={L} moments={0} onSettings={noop} onClip={noop} onStop={noop} />)
    expect(screen.getByTestId('rv-live-behind').textContent).toBe('Behind live 9 s')
    expect(screen.getByText(/Moment forming at 1:10/).textContent).toContain('in the list in 20 s')
    act(() => { vi.advanceTimersByTime(5000) })
    expect(screen.getByText(/Moment forming at 1:10/).textContent).toContain('in the list in 15 s')
    act(() => { vi.advanceTimersByTime(30000) })
    expect(screen.getByText(/Moment forming at 1:10/).textContent).toContain('in the list any second')
  })
  it('shows a dash before it can tell, and nothing once the stream has ended', () => {
    const { rerender } = render(<LiveHead live={LiveView.parse({ id: 's', status: 'recording' })} moments={0}
                                          onSettings={noop} onClip={noop} onStop={noop} />)
    expect(screen.getByTestId('rv-live-behind').textContent).toBe('Behind live –')
    rerender(<LiveHead live={LiveView.parse({ id: 's', status: 'ended', behind: 4 })} moments={0}
                       onSettings={noop} onClip={noop} onStop={noop} />)
    expect(screen.queryByTestId('rv-live-behind')).toBeNull()
  })
})

describe('a stopped stream (5.42.0)', () => {
  afterEach(cleanup)
  it('keeps what it found and drops the controls for clipping it', () => {
    const { rerender } = render(<LiveHead live={LiveView.parse({ id: 's', status: 'recording', chat_state: 'offline' })} moments={3}
                                          onSettings={noop} onClip={noop} onStop={noop} />)
    expect(screen.getByTestId('rv-live-clip')).toBeTruthy()
    expect(screen.getByTestId('rv-live-stop')).toBeTruthy()
    expect(screen.getByText(/Chat not connected/)).toBeTruthy()
    rerender(<LiveHead live={LiveView.parse({ id: 's', status: 'stopped', chat_state: 'offline' })} moments={3}
                       onSettings={noop} onClip={noop} onStop={noop} />)
    expect(screen.queryByTestId('rv-live-clip')).toBeNull()
    expect(screen.queryByTestId('rv-live-auto')).toBeNull()
    expect(screen.queryByText(/Chat not connected/)).toBeNull()
    expect(screen.getByText('3 moments stay here to review.')).toBeTruthy()
  })
})
