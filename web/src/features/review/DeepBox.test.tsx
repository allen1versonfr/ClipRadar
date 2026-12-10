import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DeepStatus } from '../../api/schemas'
import { DeepBox, fmtLeft } from './StreamTools'

afterEach(cleanup)

const st = (o: Record<string, unknown>) => DeepStatus.parse({ can: true, ...o })

describe('5.21.0: Deep scan says how long', () => {
  it('time in words, the way the server says it', () => {
    expect([fmtLeft(20), fmtLeft(25 * 60), fmtLeft(60 * 60), fmtLeft(70 * 60)])
      .toEqual(['under a minute', 'about 25 min', 'about 1 h', 'about 1 h 10 min'])
  })
  it('5.45.0: 50 s is about a minute, not under one', () => {
    expect([fmtLeft(44), fmtLeft(50), fmtLeft(89)]).toEqual(['under a minute', 'about 1 min', 'about 1 min'])
  })
  it('before it starts: how long it would take on this PC, explained on the button', () => {
    const go = vi.fn()
    render(<DeepBox deep={st({ state: 'none', estimate: 25 * 60 })} gems={0} onStart={go} onStop={() => {}} />)
    expect(screen.getByTestId('rv-deep-estimate').textContent).toBe('about 25 min')
    const btn = screen.getByRole('button', { name: 'Deep scan' })
    expect(document.getElementById(btn.getAttribute('aria-describedby')!)?.textContent).toMatch(/About 25 min on this PC.*carries on from there/)
    fireEvent.click(btn)
    expect(go).toHaveBeenCalled()
  })
  it('no estimate yet: just the button', () => {
    render(<DeepBox deep={st({ state: 'none' })} gems={0} onStart={() => {}} onStop={() => {}} />)
    expect(screen.queryByTestId('rv-deep-estimate')).toBeNull()
  })
  it('while it runs: its step with the time left, and Stop', () => {
    const stop = vi.fn()
    render(<DeepBox deep={st({ state: 'running', progress: 0.34, step: 'Deep scan 34% · about 12 min left', eta: 720 })} gems={0}
                    onStart={() => {}} onStop={stop} />)
    expect(screen.getByTestId('rv-deep-step').textContent).toBe('Deep scan 34% · about 12 min left')
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('34')
    expect(screen.queryByTestId('rv-deep-stalled')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(stop).toHaveBeenCalled()
  })
  it("says so when it hasn't moved for 5 minutes, and what to do", () => {
    render(<DeepBox deep={st({ state: 'running', progress: 0.5, step: 'Deep scan 50%', stalled: true })} gems={0} onStart={() => {}} onStop={() => {}} />)
    expect(screen.getByTestId('rv-deep-stalled').textContent).toMatch(/Nothing has moved for 5 minutes.*carries on from where it got to/)
  })
  it('an error: Retry, with the error on the button', () => {
    render(<DeepBox deep={st({ state: 'error', error: "Couldn't read the video's sound from 4:17:00.", estimate: 600 })} gems={0}
                    onStart={() => {}} onStop={() => {}} />)
    const btn = screen.getByRole('button', { name: 'Retry deep scan' })
    expect(document.getElementById(btn.getAttribute('aria-describedby')!)?.textContent).toMatch(/4:17:00/)
    expect(screen.queryByTestId('rv-deep-estimate')).toBeNull()
  })
})
