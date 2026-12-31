import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { Update } from '../../api/schemas'
import { SettingsView } from './SettingsView'
import { goBackAsk, updateLine } from './UpdatesPanel'

const STATUS = { version: '4.16.0', api: 1, ui: 'web', ffmpeg: true, ytdlp: false, whisper: true, laughter: true,
  twitchdownloader: true, can_download_tools: true, live: '',
  hotkey: { supported: true, enabled: true, registered: true, keys: 'Ctrl+Alt+C', error: '' } }
const UPDATE = { current: '4.16.0', state: 'idle', available: true, latest: '4.17.0', notes: 'Faster renders.',
  page: 'https://example.test/r', progress: 0, error: '', checked: 1, can_install: true, token: false, token_hint: '', auto: true }

const VERSIONS = { current: '4.16.0', can_install: true, can_go_back: true, portable: false, error: '', versions: [
  { version: '4.17.0', newer: true, installable: true, notes: 'Faster renders.' },
  { version: '4.16.0', current: true },
  { version: '4.15.0', can_go_back: true, history: 'Version 4.15.0 can show your History but won\'t add to it.' },
  { version: '4.14.0' },
  { version: '1.0.0', archive: true },
] }
let update: Record<string, unknown>

type Call = [string, Record<string, unknown> | undefined]
let calls: Call[]
let twitch: Record<string, unknown>

function fakeServer() {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
    calls.push([path, body])
    const answer = (() => {
      if (path === '/api/export') return { prefs: { renders: 1, downloads: 1, lives: 2, priority: 'responsive', ...body } }
      if (path === '/api/perf') return { cpus: 8, mem_free: 4e9, mem_total: 16e9, waiting_for_memory: false, encoder: 'h264_nvenc', speeds: { h264_nvenc: 3.1 } }
      if (path === '/api/twitch') return twitch
      if (path === '/api/twitch/token') return { signed_in: true, login: 'viewer', turbo: true, error: '', window_login: false }
      if (path.startsWith('/api/update/versions')) return VERSIONS
      if (path.startsWith('/api/update')) return update
      if (path === '/api/storage') return { uninstaller: true }
      if (path === '/api/diagnostics') return { limit_mb: 64, dropped: 0, write_failures: 0, ...body }
      if (path === '/api/diagnostics/export') return { path: 'C:/logs/diagnostics/ClipRadar-diagnostics.zip' }
      if (path === '/api/setup_tools') return { job: 'tools1' }
      if (path === '/api/job/tools1') return { id: 'tools1', kind: 'setup', status: 'done', progress: 1, log: [] }
      if (path === '/api/hotkey') return { ...STATUS.hotkey, ...body }
      return { ok: true }
    })()
    return new Response(JSON.stringify(answer), { status: 200 })
  })
}

beforeEach(() => {
  calls = []
  update = UPDATE
  twitch = { signed_in: false, login: '', turbo: null, error: '', window_login: false }
  localStorage.clear()
  vi.stubGlobal('fetch', fakeServer())
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const renderSettings = (refreshStatus = async () => {}) => render(
  <ToastProvider><ConfirmProvider><SettingsView status={STATUS as never} refreshStatus={refreshStatus} /></ConfirmProvider></ToastProvider>)
const posted = (path: string) => calls.filter(([p, b]) => p === path && b !== undefined).map(([, b]) => b)
const panel = (id: string) => within(screen.getByTestId(id))

describe('Settings', () => {
  it('Make titles while I play is off until you turn it on', async () => {
    renderSettings()
    const box = await screen.findByRole('checkbox', { name: 'Make titles while I play' })
    expect((box as HTMLInputElement).checked).toBe(false)
    fireEvent.click(box)
    await waitFor(() => expect(posted('/api/export')).toContainEqual({ game_titles: true }))
  })

  it('has every section, so nothing sends you to the current UI', async () => {
    renderSettings()
    const names = (await screen.findAllByRole('heading', { level: 2 })).map(h => h.textContent)
    for (const n of ['Export format', 'Watermark', 'Caption words', 'Hashtags', 'Content check', 'Storage', 'Updates'])
      expect(names).toContain(n)
    expect(screen.queryByText(/More settings are in the current UI/)).toBeNull()
  })

  it('sets the diagnostic limit and exports an AI-ready ZIP', async () => {
    renderSettings()
    const block = panel('ai-diagnostics')
    const select = block.getByRole('combobox', { name: 'Diagnostic journal size' }) as HTMLSelectElement
    await waitFor(() => expect(select.disabled).toBe(false))
    fireEvent.change(select, { target: { value: '16' } })
    await waitFor(() => expect(select.value).toBe('16'))
    expect(posted('/api/diagnostics')).toContainEqual({ limit_mb: 16 })
    fireEvent.click(block.getByRole('button', { name: 'Export AI Diagnostics' }))
    await waitFor(() => expect(posted('/api/diagnostics/export')).toEqual([{}]))
    await waitFor(() => expect(screen.getByText(/Saved ClipRadar-diagnostics.zip/)).toBeTruthy())
  })

  it('saves how much runs at once, and shows what this PC has', async () => {
    renderSettings()
    const perf = panel('set-perf')
    const renders = await perf.findByLabelText('Clips rendering at once')
    await waitFor(() => expect((renders as HTMLSelectElement).disabled).toBe(false))
    for (const select of [renders, perf.getByLabelText('Downloads at once'), perf.getByLabelText('Live streams at once')]) {
      expect(within(select).getByRole('option', { name: '5' })).toBeTruthy()
    }
    fireEvent.change(renders, { target: { value: '5' } })
    fireEvent.click(perf.getByRole('radio', { name: 'Finish faster' }))
    await waitFor(() => expect(posted('/api/export')).toEqual([{ renders: 5 }, { priority: 'fast' }]))
    expect((await perf.findByTestId('perf-info')).textContent).toContain('8 processor threads · memory 4.0 GB free of 16.0 GB')
    expect(perf.getByTestId('perf-info').textContent).toContain('h264_nvenc 3.1× real time')
  })

  it('saves Gaming mode from Performance', async () => {
    renderSettings()
    const perf = panel('set-perf')
    const gaming = await perf.findByRole('radio', { name: 'Gaming mode' })
    fireEvent.click(gaming)
    await waitFor(() => expect(posted('/api/export')).toEqual([{ priority: 'gaming' }]))
  })

  it('asks before updating, and does nothing on Cancel', async () => {
    renderSettings()
    const upd = panel('set-updates')
    await waitFor(() => expect(upd.getByTestId('upd-state').textContent).toBe('Version 4.17.0 is available.'))
    fireEvent.click(upd.getByRole('button', { name: 'Update now' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Update to Clip Radar 4.17.0?' })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(posted('/api/update/install')).toEqual([])
    fireEvent.click(upd.getByRole('button', { name: 'Update now' }))
    fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Update now' }))
    await waitFor(() => expect(posted('/api/update/install')).toEqual([{}]))
  })

  it('goes back to an older version after saying what happens, and Cancel does nothing', async () => {
    renderSettings()
    const upd = panel('set-updates')
    await upd.findByTestId('upd-state')
    fireEvent.click(upd.getByText('All versions'))
    const list = await upd.findByTestId('ver-list')
    const row = within(list).getByText('4.15.0').closest('li') as HTMLElement
    const back = within(row).getByRole('button', { name: 'Go back' })
    expect(back.getAttribute('aria-describedby')).toBeTruthy()           // the hover explanation is read out with it
    expect(within(list).getByText('4.14.0').closest('li')?.textContent).toContain("Can't go back")
    expect(within(list).getByText('4.17.0').closest('li')?.querySelector('button')?.textContent).toBe('Install')
    expect(within(list).getByText('1.0.0').closest('li')?.textContent).not.toContain('Go back')
    fireEvent.click(back)
    const dialog = await screen.findByRole('alertdialog', { name: 'Go back to Clip Radar 4.15.0?' })
    expect(dialog.textContent).toContain("won't add to it")
    expect(dialog.textContent).toContain('Automatic update checks turn off')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(posted('/api/update/install')).toEqual([])
    fireEvent.click(back)
    fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Go back to 4.15.0' }))
    await waitFor(() => expect(posted('/api/update/install')).toEqual([{ version: '4.15.0' }]))
  })

  it('shows when it went back, and Resume updates turns checks on and checks', async () => {
    update = { ...UPDATE, available: false, auto: false, held: { version: '4.16.0', from: '4.17.0', backup: 'C:\\data\\rollback-backups\\x' } }
    renderSettings()
    const held = await panel('set-updates').findByTestId('upd-held')
    expect(held.textContent).toContain('You went back to 4.16.0 from 4.17.0, so automatic update checks are off.')
    expect(held.textContent).toContain('rollback-backups')
    fireEvent.click(within(held).getByRole('button', { name: 'Resume updates' }))
    await waitFor(() => expect(posted('/api/update/settings')).toEqual([{ auto: true }]))
    await waitFor(() => expect(posted('/api/update/check')).toEqual([{}]))
  })

  it('tries going back again from the main button after it failed, with the same question', async () => {
    update = { ...UPDATE, latest: '4.15.0', rollback: true, state: 'error', error: "Couldn't download version 4.15.0." }
    renderSettings()
    const upd = panel('set-updates')
    fireEvent.click(await upd.findByRole('button', { name: 'Go back to 4.15.0' }))
    expect(await screen.findByRole('alertdialog', { name: 'Go back to Clip Radar 4.15.0?' })).toBeTruthy()
    expect(upd.queryByText("What's new in 4.15.0")).toBeNull()
  })

  it('signs in to Twitch with a pasted token when there is no app window', async () => {
    renderSettings()
    const tw = panel('set-twitch')
    expect((await tw.findByRole('button', { name: 'Sign in with Twitch' }) as HTMLButtonElement).disabled).toBe(true)
    twitch = { signed_in: true, login: 'viewer', turbo: true, error: '', window_login: false }
    fireEvent.change(tw.getByLabelText('Twitch sign-in token'), { target: { value: ' abc123 ' } })
    fireEvent.click(tw.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(posted('/api/twitch/token')).toEqual([{ token: 'abc123' }]))
    await waitFor(() => expect(tw.getByTestId('tw-state').textContent).toBe('viewer · Turbo'))
    expect(tw.getByRole('button', { name: 'Sign out' })).toBeTruthy()
  })

  it('downloads a missing tool and refreshes what is installed', async () => {
    const refresh = vi.fn(async () => {})
    renderSettings(refresh)
    const tools = panel('set-tools')
    const row = tools.getByText('yt-dlp').closest('tr') as HTMLElement
    expect(row.textContent).toContain('Not installed')
    fireEvent.click(within(row).getByRole('button', { name: 'Download' }))
    await waitFor(() => expect(posted('/api/setup_tools')).toEqual([{ want: ['ytdlp'] }]))
    await waitFor(() => expect(refresh).toHaveBeenCalled())
  })

  it('keeps download quality with the current UI settings', () => {
    renderSettings()
    fireEvent.change(panel('set-tools').getByLabelText('Download quality'), { target: { value: '720' } })
    expect(localStorage.getItem('vc_maxh')).toBe('"720"')
  })

  it('turns the clip hotkey off', async () => {
    const refresh = vi.fn(async () => {})
    renderSettings(refresh)
    expect(panel('set-live').getByTestId('hk-state').textContent).toBe('Ready. Press it while live clipping is running.')
    fireEvent.click(panel('set-live').getByRole('checkbox'))
    await waitFor(() => expect(posted('/api/hotkey')).toEqual([{ enabled: false }]))
    await waitFor(() => expect(refresh).toHaveBeenCalled())
  })

  it('puts the focus on Cancel for a destructive action, and Escape cancels it', async () => {
    renderSettings()
    fireEvent.click(await panel('set-about').findByRole('button', { name: 'Uninstall…' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Uninstall Clip Radar?' })
    expect(document.activeElement?.textContent).toBe('Cancel')
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(posted('/api/uninstall')).toEqual([])
  })
})

describe('updateLine', () => {
  const u = (over: object) => Update.parse({ ...UPDATE, available: false, ...over })
  it('says what the updater is doing', () => {
    expect(updateLine(u({ state: 'downloading', available: true, progress: 0.42 })).text).toBe('Downloading version 4.17.0… 42%')
    expect(updateLine(u({ checked: 1000 }), 1000 + 7200)).toEqual({ text: "You're up to date. Checked 2 h ago.", cls: 'ok' })
    expect(updateLine(u({ checked: 0 })).text).toBe('Not checked yet.')
    expect(updateLine(u({ state: 'error', error: 'No internet.' }))).toEqual({ text: 'No internet.', cls: 'err' })
    expect(updateLine(u({ state: 'nonsense' })).text).toContain('up to date')
    expect(updateLine(u({ available: true, rollback: true, latest: '4.15.0' })).text).toBe('Ready to go back to version 4.15.0.')
    expect(updateLine(u({ state: 'preparing', available: true, rollback: true, latest: '4.15.0' })).text).toBe('Copying your data, then going back to version 4.15.0…')
    expect(updateLine(u({ state: 'preparing', available: true })).text).toBe('Getting ready to install version 4.17.0…')
    expect(updateLine(u({ state: 'installing', rollback: true, portable: true, latest: '4.15.0' })).text).toBe('Version 4.15.0 opens once this copy closes.')
  })
  it('says where a portable copy goes back to, and how to come back', () => {
    const a = goBackAsk(u({ portable: true, backups: 'D:\\data\\rollback-backups', beside: 'D:\\Apps', app_dir: 'D:\\Apps\\ClipRadar' }), '4.15.0', '')
    expect(a.body).toContain('unpacks it to D:\\Apps\\ClipRadar 4.15.0')
    expect(a.body).toContain('open its ClipRadar.exe to come back to 4.16.0')
    expect(a.body).not.toContain('—')
    expect(goBackAsk(u({}), '4.15.0', '').body).toContain('installs it in place of 4.16.0')
  })
  it('groups the sections, finds them by search (their own words too), and says when nothing matches', async () => {
    vi.stubGlobal('fetch', fakeServer())
    renderSettings()
    const nav = within(await screen.findByRole('navigation', { name: 'Settings sections' }))
    for (const g of ['Clips', 'Posting', 'Finding clips', 'App']) expect(nav.getByText(g)).toBeTruthy()
    expect(nav.getByRole('link', { name: 'TikTok' }).getAttribute('href')).toBe('#settings/tiktok')
    fireEvent.change(screen.getByTestId('set-search'), { target: { value: 'turbo' } })
    await waitFor(() => expect(nav.queryByRole('link', { name: 'Watermark' })).toBeNull())
    expect(nav.getByRole('link', { name: 'Twitch sign-in' })).toBeTruthy()
    expect((screen.getByTestId('set-twitch').closest('.set-section') as HTMLElement).hidden).toBe(false)
    expect((screen.getByTestId('set-export').closest('.set-section') as HTMLElement).hidden).toBe(true)
    fireEvent.change(screen.getByTestId('set-search'), { target: { value: 'zzzz nothing' } })
    expect((await screen.findByTestId('set-no-match')).textContent).toContain('No settings match')
    fireEvent.change(screen.getByTestId('set-search'), { target: { value: '' } })
    await waitFor(() => expect(nav.getByRole('link', { name: 'Watermark' })).toBeTruthy())
  })
  it('TikTok: Press Post for me is set here too', async () => {
    const base = fakeServer()
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/studio') {
        const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
        calls.push([path, body])
        return new Response(JSON.stringify({ available: true, press_post: !!body?.press_post }))
      }
      return base(path, init)
    }))
    renderSettings()
    fireEvent.click(await screen.findByTestId('set-press-post'))
    await waitFor(() => expect(posted('/api/studio')).toEqual([{ press_post: true }]))
    expect(panel('set-tiktok').getByText(/posts straight to your account/)).toBeTruthy()
  })
})
