import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import { ContentCheckPanel } from './ContentCheckPanel'

const BASE = {
  enabled: true, categories: { slurs: true, profanity: true, gambling: false },
  category_info: [{ key: 'slurs', label: 'Hate slur', severity: 3 }, { key: 'profanity', label: 'Swearing', severity: 1 },
    { key: 'gambling', label: 'Gambling', severity: 1 }],
  censor: 'off', censor_categories: ['slurs'], hold: true, custom: ['Alex'], auto: true, notify: 'now',
  sensitivity: 'all', export_flagged: 'ask', remember_dismissed: true, auto_recheck: true,
}
type Call = [string, Record<string, unknown> | undefined]
let calls: Call[]
let cfg: Record<string, unknown>

beforeEach(() => {
  calls = []
  cfg = structuredClone(BASE)
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
    calls.push([path, body])
    if (body) {
      Object.assign(cfg, body)
      if (typeof body.custom === 'string') cfg.custom = body.custom.split(',').map(x => x.trim()).filter(Boolean)
    }
    return new Response(JSON.stringify(cfg), { status: 200 })
  }))
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const renderPanel = () => render(<ToastProvider><ContentCheckPanel /></ToastProvider>)
const posted = () => calls.filter(([, b]) => b !== undefined).map(([, b]) => b)

describe('Content check', () => {
  it('lists each category with its severity, what is checked and censored', async () => {
    renderPanel()
    const table = await screen.findByTestId('sf-table')
    expect(table.textContent).toContain('Hate slur · Serious')
    expect((within(table).getByLabelText('Check Hate slur') as HTMLInputElement).checked).toBe(true)
    expect((within(table).getByLabelText('Censor Hate slur') as HTMLInputElement).checked).toBe(true)
    expect((within(table).getByLabelText('Censor Gambling') as HTMLInputElement).disabled).toBe(true)   // not checked, so nothing to censor
  })

  it('Mute can keep the game sound, once the voice splitter is installed', async () => {
    cfg = { ...cfg, censor: 'mute', mute_voice: true, voice_available: false }
    renderPanel()
    expect((await screen.findByLabelText<HTMLInputElement>('Keep the game sound under muted words')).disabled).toBe(true)
    cleanup()
    cfg.voice_available = true
    renderPanel()
    const box = await screen.findByLabelText<HTMLInputElement>('Keep the game sound under muted words')
    expect(box.checked).toBe(true)
    fireEvent.click(box)
    await waitFor(() => expect(posted()).toContainEqual({ mute_voice: false }))
  })

  it('saves a category, censoring, and the choices, as the current UI does', async () => {
    renderPanel()
    fireEvent.click(await screen.findByLabelText('Check Gambling'))
    await waitFor(() => expect(posted()).toContainEqual({ categories: { slurs: true, profanity: true, gambling: true } }))
    fireEvent.click(screen.getByLabelText('Censor Swearing'))
    await waitFor(() => expect(posted()).toContainEqual({ censor_categories: ['slurs', 'profanity'] }))
    fireEvent.click(screen.getByRole('radio', { name: 'Bleep it' }))
    await waitFor(() => expect(posted()).toContainEqual({ censor: 'bleep' }))
    expect(await screen.findByText('Flagged words are hidden in captions and bleeped in the audio.')).toBeTruthy()
    fireEvent.click(screen.getByRole('radio', { name: 'Not until reviewed' }))
    await waitFor(() => expect(posted()).toContainEqual({ export_flagged: 'block' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Remember flags I dismiss' }))
    await waitFor(() => expect(posted()).toContainEqual({ remember_dismissed: false }))
  })

  it('saves your own words when you leave the box, not on every key', async () => {
    renderPanel()
    const box = await screen.findByPlaceholderText(/Your real name/)
    expect((box as HTMLTextAreaElement).value).toBe('Alex')
    fireEvent.change(box, { target: { value: 'Alex, Springfield' } })
    expect(posted()).toEqual([])
    fireEvent.blur(box)
    await waitFor(() => expect(posted()).toEqual([{ custom: 'Alex, Springfield' }]))
    await waitFor(() => expect((box as HTMLTextAreaElement).value).toBe('Alex, Springfield'))
  })

  it('turned off, only the switch and the note are left', async () => {
    renderPanel()
    await screen.findByTestId('sf-table')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Check clips' }))
    await waitFor(() => expect(posted()).toEqual([{ enabled: false }]))
    expect(screen.queryByTestId('sf-table')).toBeNull()
    expect(screen.getByText(/safety net, not a guarantee/)).toBeTruthy()
  })

  it('explains each kind of flag on hover and lists what it learned from taken-down posts, with Forget (5.28.0)', async () => {
    cfg.category_info = [{ key: 'gambling', label: 'Gambling', severity: 1, hint: 'Casinos, betting sites.', learned: 2 }]
    cfg.taught = { removed: 2, kept: 6, ready_words: true, words: [{ term: 'shadyskins', posts: 2, kept: 0 }],
      bumps: [{ key: 'gambling', label: 'Gambling', posts: 2 }] }
    cfg.learn_takedowns = true
    cfg.unlearn = []
    renderPanel()
    const table = await screen.findByTestId('sf-table')
    expect(within(table).getByText('Gambling').closest('[aria-describedby]')).toBeTruthy()
    expect(screen.getByTestId('sf-learned-gambling')).toBeTruthy()
    const taught = screen.getByTestId('sf-taught')
    expect(taught.textContent).toContain('2 posts taken down or held back, 6 posts that stayed up')
    expect(taught.textContent).toContain('Counts more serious now: Gambling (2 posts)')
    fireEvent.click(within(taught).getByRole('button', { name: 'Forget shadyskins' }))
    await waitFor(() => expect(posted()).toContainEqual({ unlearn: ['shadyskins'] }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Learn from posts that were taken down' }))
    await waitFor(() => expect(posted()).toContainEqual({ learn_takedowns: false }))
  })

  it("reads the text on screen where Windows can, and says why not where it can't (5.28.0)", async () => {
    cfg.screen = true
    cfg.screen_available = true
    renderPanel()
    const box = await screen.findByRole('checkbox', { name: 'Read the text on screen' }) as HTMLInputElement
    expect(box.checked).toBe(true)
    expect(box.closest('[aria-describedby]')).toBeTruthy()          // its explanation on hover
    fireEvent.click(box)
    await waitFor(() => expect(posted()).toContainEqual({ screen: false }))
  })

  it("can't be switched on without Windows' text reader (5.28.0)", async () => {
    cfg.screen = true
    cfg.screen_available = false
    renderPanel()
    const box = await screen.findByRole('checkbox', { name: 'Read the text on screen' }) as HTMLInputElement
    expect(box.checked).toBe(false)
    expect(box.disabled).toBe(true)
  })

  it('looks at the picture once switched on, and shows its download (6.32.0)', async () => {
    cfg.picture = false
    cfg.picture_state = { ready: false, downloading: false, part: 0, error: '', mb: 209 }
    renderPanel()
    const box = await screen.findByRole('checkbox', { name: 'Look at the picture' }) as HTMLInputElement
    expect(box.checked).toBe(false)
    expect(box.closest('[aria-describedby]')).toBeTruthy()          // its explanation on hover
    expect(screen.queryByTestId('sf-picture-dl')).toBeNull()
    cfg.picture_state = { ready: false, downloading: true, part: 0.42, error: '', mb: 209 }
    fireEvent.click(box)
    await waitFor(() => expect(posted()).toContainEqual({ picture: true }))
    expect((await screen.findByRole('progressbar')).getAttribute('aria-valuenow')).toBe('42')
    cfg.picture_state = { ready: true, downloading: false, part: 1, error: '', mb: 209 }
    await waitFor(() => expect(screen.queryByTestId('sf-picture-dl')).toBeNull(), { timeout: 3000 })
  })

  it('a download that failed says why and can be tried again (6.32.0)', async () => {
    cfg.picture = true
    cfg.picture_state = { ready: false, downloading: false, part: 0, error: 'no internet', mb: 209 }
    renderPanel()
    expect((await screen.findByTestId('sf-picture-dl')).textContent).toContain('no internet')
    fireEvent.click(screen.getByRole('button', { name: 'Try the download again' }))
    await waitFor(() => expect(posted()).toContainEqual({ picture: true }))
  })
})
