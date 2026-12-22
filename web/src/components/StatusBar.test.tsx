import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { StatusBar } from './StatusBar'

const BASE = { current: '4.16.0', state: 'idle', available: true, latest: '4.17.0', progress: 0, error: '', checked: 1, auto: true }

function serve(update: object) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(update), { status: 200 })))
  render(<StatusBar status={undefined} error={undefined} queue={undefined} />)
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('StatusBar while work is held for a game', () => {
  const bar = (queue: object) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ ...BASE, available: false }), { status: 200 })))
    render(<StatusBar status={undefined} error={undefined} queue={{ active: 0, held: 0, why: '', titles: 0, links_needed: 0, ...queue }} />)
    return screen.queryAllByRole('link').map(a => [a.textContent, a.getAttribute('href')])
  }
  it('says what waits for the game', () => {
    expect(bar({ active: 4, held: 3, why: 'game', titles: 1 })).toEqual([['Rendering 1 clip', '#exports'],
      ['3 clips and 1 title waiting for the game to close', '#exports']])
  })
  it('says so with only titles waiting', () => {
    expect(bar({ why: 'game', titles: 2 })).toEqual([['2 titles waiting for the game to close', '#exports']])
  })
  it('leads to the setting when Gaming mode holds them', () => {
    expect(bar({ active: 1, held: 1, why: 'gaming' })).toEqual([['1 clip waiting for Gaming mode to be turned off', '#settings/perf']])
  })
  it('says nothing when nothing waits', () => {
    expect(bar({ why: 'game' })).toEqual([])
    expect(screen.getByTestId('status-bar').className).toContain('empty')       // 6.21.0: no height with nothing to say
  })
})

describe('StatusBar update link (6.10.0, going back)', () => {
  it('offers a newer version', async () => {
    serve(BASE)
    await waitFor(() => expect(screen.getByTestId('sb-update').textContent).toBe('Update to 4.17.0'))
  })
  it('says it is going back while it does, not "Update to"', async () => {
    serve({ ...BASE, latest: '4.15.0', rollback: true, state: 'preparing' })
    await waitFor(() => expect(screen.getByTestId('sb-update').textContent).toBe('Going back to 4.15.0…'))
  })
  it('offers nothing after going back failed', async () => {
    serve({ ...BASE, latest: '4.15.0', rollback: true, state: 'error', error: 'No internet.' })
    await new Promise(r => setTimeout(r, 50))
    expect(screen.queryByTestId('sb-update')).toBeNull()
  })
})
