import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import { YouTubePanel } from './YouTubePanel'

// 6.66.0: YouTube's day's upload limit is remembered for 24 hours; Settings › YouTube says until when, and lets it go
const SETTINGS = { visibility: 'public', kids: false, title: '{title}', description: '', tags: '', publish: true, tokens: ['title'] }

function server(limitUntil: number) {
  const posted: unknown[] = []
  let until = limitUntil
  vi.stubGlobal('fetch', vi.fn(async (_path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
    if (body) posted.push(body)
    if (body?.clear_limit) until = 0
    return new Response(JSON.stringify({ ...SETTINGS, limit_until: until }), { status: 200 })
  }))
  return posted
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('YouTubePanel, the day\'s upload limit', () => {
  it('says nothing when uploads can go now', async () => {
    server(0)
    render(<ToastProvider><YouTubePanel /></ToastProvider>)
    await screen.findByTestId('set-yt-publish')
    expect(screen.queryByTestId('set-yt-limit')).toBeNull()
  })

  it('says until when uploads wait, and Upload again now lets them go', async () => {
    const posted = server(Date.now() / 1000 + 20 * 3600)
    render(<ToastProvider><YouTubePanel /></ToastProvider>)
    expect((await screen.findByTestId('set-yt-limit')).textContent).toContain('upload limit for today')
    fireEvent.click(screen.getByTestId('set-yt-limit-clear'))
    await waitFor(() => expect(posted).toContainEqual({ clear_limit: true }))
    await waitFor(() => expect(screen.queryByTestId('set-yt-limit')).toBeNull())
  })
})
