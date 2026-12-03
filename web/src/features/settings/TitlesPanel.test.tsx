import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { TitlesPanel } from './TitlesPanel'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

function serve(learned: object) {
  const calls: Array<[string, unknown]> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    return new Response(JSON.stringify({ pick: 'a', hashtags: true, chat_titles: true, learned }), { status: 200 })
  }))
  render(<ConfirmProvider><ToastProvider><TitlesPanel onHashtags={() => {}} /></ToastProvider></ConfirmProvider>)
  return calls
}

describe('5.23.0: titles and captions learn from how you change them', () => {
  it('says how many more clips it needs before it changes anything', async () => {
    serve({ enabled: true, edits: 2, need: 3, learned: [] })
    expect((await screen.findByTestId('titles-learned')).textContent).toContain('2 so far, 3 more before it changes anything')
    expect(document.querySelector('[data-help="How titles and captions learn"]')).toBeTruthy()
  })
  it('says what it learned, in words, can be turned off, and forgets after asking', async () => {
    const calls = serve({ enabled: true, edits: 12, need: 0, learned: ['Titles are written in capitals, ending in 💀, as you write them.'] })
    const box = await screen.findByTestId('titles-learned')
    expect(box.textContent).toContain('Learned from 12 of your clips.')
    expect(box.textContent).toContain('in capitals, ending in 💀')
    fireEvent.click(screen.getByTestId('titles-forget'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls).toContainEqual(['/api/titles', { forget: true }]))
    fireEvent.click(screen.getByTestId('titles-learn'))
    await waitFor(() => expect(calls).toContainEqual(['/api/titles', { learn: false }]))
  })
})
