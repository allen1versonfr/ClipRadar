import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { BackupPanel } from './BackupPanel'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

function server(calls: Array<[string, unknown]>) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    const out = path === '/api/backup/make' ? { ok: true, path: 'C:\\Users\\me\\Downloads\\Clip Radar settings 12-10-2026.json' }
      : { ok: true, files: ['export.json', 'targets.json'], prefs: { vc_liveMinQ: '75' }, undo: 'x' }
    return new Response(JSON.stringify(out), { status: 200 })
  })
}

describe('Backup (5.46.0)', () => {
  it("backs up the server's settings and the screens' own choices", async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    localStorage.setItem('vc_liveFreq', JSON.stringify('more'))
    localStorage.setItem('unrelated', '1')
    render(<ConfirmProvider><ToastProvider><BackupPanel /></ToastProvider></ConfirmProvider>)
    fireEvent.click(screen.getByTestId('backup-learned'))
    fireEvent.click(screen.getByTestId('backup-make'))
    await waitFor(() => expect(calls.find(c => c[0] === '/api/backup/make')?.[1]).toEqual({ prefs: { vc_liveFreq: 'more' }, learned: false }))
    expect(await screen.findByText(/Saved Clip Radar settings 12-10-2026\.json/)).toBeTruthy()
  })

  it('restores after asking, puts the choices back in the window and reloads', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    const reload = vi.fn()
    render(<ConfirmProvider><ToastProvider><BackupPanel reload={reload} /></ToastProvider></ConfirmProvider>)
    fireEvent.click(screen.getByTestId('backup-restore'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(localStorage.getItem('vc_liveMinQ')).toBe('"75"'))
    expect(await screen.findByText(/Restored 2 settings files/)).toBeTruthy()
    await waitFor(() => expect(reload).toHaveBeenCalled(), { timeout: 3000 })
  })
})
