import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { ConfirmProvider, useConfirm } from './components/Confirm'
import { ToastProvider, useToast } from './components/Toasts'
import { type Timings, useTimings } from './motion'

afterEach(cleanup)

describe('motion (6.42.0)', () => {
  it('moves at the design\'s pace (reduce motion on: motion-reduced.test.tsx)', () => {
    let got: Timings | undefined
    function Probe() { got = useTimings(); return null }
    render(<Probe />)
    expect(got!.enter).toMatchObject({ duration: 0.15 })
    expect(got!.leave).toMatchObject({ duration: 0.12 })
    expect(got!.move).toMatchObject({ duration: 0.18 })
    for (const t of [got!.enter, got!.leave, got!.move]) expect((t as { duration?: number }).duration).toBeLessThanOrEqual(0.18)   // DESIGN.md: 120-180 ms
  })

  it('an answered "Are you sure?" gives the focus back at once, and a second click while it fades does nothing', async () => {
    const answers: boolean[] = []
    function Asker() {
      const confirm = useConfirm()
      return <button onClick={() => void confirm({ title: 'Remove it?', body: 'Gone for good.' }).then(v => answers.push(v))}>Ask</button>
    }
    render(<ConfirmProvider><Asker /></ConfirmProvider>)
    const ask = screen.getByRole('button', { name: 'Ask' })
    ask.focus()
    fireEvent.click(ask)
    const yes = await screen.findByTestId('confirm-yes')
    expect(document.activeElement).toBe(yes)
    fireEvent.click(yes)
    expect(document.activeElement).toBe(ask)
    if (screen.queryByTestId('confirm-no')) fireEvent.click(screen.getByTestId('confirm-no'))     // still fading: ignored
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
    expect(answers).toEqual([true])
  })

  it('toasts still come and go, three at most', async () => {
    let show: ReturnType<typeof useToast> = () => {}
    function Shower() { show = useToast(); return null }
    render(<ToastProvider><Shower /></ToastProvider>)
    act(() => { for (const m of ['one', 'two', 'three', 'four']) show(m) })
    await waitFor(() => expect(screen.getByTestId('toasts').textContent).toBe('twothreefour'))
  })
})
