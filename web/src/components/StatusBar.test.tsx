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
