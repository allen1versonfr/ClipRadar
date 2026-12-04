import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { ToastProvider } from '../../components/Toasts'
import { readFileSync } from 'node:fs'
import { ExportsView } from './ExportsView'

// A file of its own: the spelling list is fetched once per module, so this one gets the list below.
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('5.8.5: spelling in Exports', () => {
  it('every YouTube title and description is spellchecked, and suggests the fixes as you type', async () => {
    const two = [
      { id: 'y1', status: 'done', stage: 'done', title: 'Big moment', duration: 12, name: 'Big moment (YouTube).mp4', url: '/export/y1', history: [],
        platform: 'youtube', yt_texts: { title: 'Big moment', description: '' } },
    ]
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      const body = path === '/api/queue' ? { items: two, eta: null, workers: 1, uploads: { tiktok: true, youtube: true, press_post: false, publish: false } }
        : path === '/api/spelling' ? { fixes: { dont: "don't", teh: 'the' } }
        : path === '/api/spelling/check' ? { fixes: {} } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ExportsView /></ToastProvider>)
    const title = await screen.findByTestId('yt-title') as HTMLInputElement
    const desc = screen.getByTestId('yt-desc') as HTMLTextAreaElement
    expect(title.getAttribute('spellcheck')).toBe('true')
    expect(desc.getAttribute('spellcheck')).toBe('true')
    fireEvent.change(title, { target: { value: 'dont miss teh end' } })
    // the spelling list comes from the server a moment after the screen opens: on a busy CI runner more than the 1 s
    // findBy waits by default (render (media), 5.33.0)
    const hint = await within(title.closest('label')!).findByTestId('spell-hint', {}, { timeout: 5000 })
    expect(hint.textContent).toContain("dont → don't")
    fireEvent.click(within(hint).getByRole('button', { name: 'Fix spelling' }))
    expect(title.value).toBe("don't miss the end")
    expect(within(title.closest('label')!).queryByTestId('spell-hint')).toBeNull()
  // 5.36.0: the test's own limit has to be longer than the 5 s it waits for the hint above: it was the same 5 s, so a
  // slow runner that took 5 s to show the hint failed the whole test (render (media), on a change that didn't touch it)
  }, 15000)
})

describe('5.8.5: the selected clip stays in view', () => {
  it('the preview beside the list is sticky, and scrolls on its own when taller than the window', () => {
    const css = readFileSync('src/styles/app.css', 'utf8')   // vitest runs from web/
    const rule = css.match(/\.ex-detail \{[^}]*\}/)?.[0] ?? ''
    expect(rule).toContain('position: sticky')
    expect(rule).toContain('top: 0')
    expect(rule).toContain('overflow-y: auto')
    expect(rule).toContain('max-height')
    // a capped flex column shrinks the preview (overflow: hidden) to nothing unless its children keep their size
    expect(css).toMatch(/\.ex-detail > \* \{ flex-shrink: 0; \}/)
  })
})
