import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import { TargetsCard } from './TargetsCard'

type Call = [string, Record<string, any> | undefined]
let calls: Call[]
let list: Array<Record<string, unknown>>
const SET = { mode: 'hands', frequency: 'normal', preset: 'any', min_quality: 0, length: 0, save_vod: true }

beforeEach(() => {
  calls = []
  list = [
    { id: 't1', platform: 'twitch', channel: 'shroud', name: 'shroud', source: 'https://www.twitch.tv/shroud', on: true, settings: SET,
      live: true, session: 'lv9', note: 'Live: clipping since 20:14.', vod: 'keeping', recording: true },
    { id: 't2', platform: 'youtube', channel: '@chan', name: 'chan', source: 'https://www.youtube.com/@chan/live', on: false,
      settings: { ...SET, save_vod: false }, live: null, session: '', note: 'Off' },
  ]
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, any> : undefined
    calls.push([path, body])
    if (path === '/api/targets/add') {
      if (body!.source === 'nope!') return new Response(JSON.stringify({ error: 'Type a Twitch channel (a name or twitch.tv/name) or a YouTube channel link.' }), { status: 400 })
      list.push({ id: 't3', platform: 'twitch', channel: 'pokimane', name: 'pokimane', source: 'https://www.twitch.tv/pokimane', on: true,
        settings: body!.settings, live: false, session: '', note: 'Offline' })
    }
    return new Response(JSON.stringify({ targets: list, watching: true }), { status: 200 })
  }))
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const show = () => render(<ToastProvider><TargetsCard /></ToastProvider>)
const sent = (p: string) => calls.filter(([q, b]) => q === p && b).map(([, b]) => b!)

describe('Targets', () => {
  it('lists each streamer with what is going on, and a live one opens its session', async () => {
    show()
    const rows = await screen.findAllByTestId('target')
    expect(rows).toHaveLength(2)
    expect(within(rows[0]!).getByTestId('target-note').textContent).toBe('Live: clipping since 20:14.')
    expect(within(rows[0]!).getByRole('link', { name: 'Open' }).getAttribute('href')).toBe('#review/live/lv9')
    expect(within(rows[0]!).getByTestId('rec-badge').textContent).toBe('REC · full stream')     // its full stream is being saved
    expect(within(rows[1]!).queryByRole('link', { name: 'Open' })).toBeNull()
    expect(within(rows[1]!).queryByTestId('rec-badge')).toBeNull()
    fireEvent.click(within(rows[1]!).getByTestId('target-edit'))
    expect((within(rows[1]!).getByTestId('target-on') as HTMLInputElement).checked).toBe(false)
  })

  it('5.38.0: one waiting for its streamer is dim and just says Offline; a live one and a switched-off one are not', async () => {
    list.push({ id: 't3', platform: 'twitch', channel: 'meily', name: 'meily', source: 'https://www.twitch.tv/meily', on: true,
      settings: SET, live: false, session: '', note: 'Offline' })
    show()
    const rows = await screen.findAllByTestId('target')
    expect(rows[2]!.className).toContain('idle')
    expect(within(rows[2]!).getByTestId('target-note').textContent).toBe('Offline')
    expect(rows[0]!.className).not.toContain('idle')         // live
    expect(rows[1]!.className).toContain('off')              // switched off: its own look
    expect(rows[1]!.className).not.toContain('idle')
  })

  it('adds a streamer with the Live stream settings and your render style', async () => {
    localStorage.setItem('vc_liveFreq', JSON.stringify('lots'))
    localStorage.setItem('vc_liveSaveVod', JSON.stringify(false))
    localStorage.setItem('vc_livePrepSongs', JSON.stringify(false))
    show()
    await screen.findAllByTestId('target')
    fireEvent.click(screen.getByTestId('target-new'))
    fireEvent.change(screen.getByTestId('target-input'), { target: { value: 'twitch.tv/pokimane' } })
    fireEvent.click(screen.getByTestId('target-add'))
    await waitFor(() => expect(sent('/api/targets/add')).toHaveLength(1))
    const b = sent('/api/targets/add')[0]!
    expect(b.source).toBe('twitch.tv/pokimane')
    expect(b.settings).toMatchObject({ frequency: 'lots', save_vod: false, prep_songs: false, auto_export: { on: false, music: 'erase' } })
    expect(b.settings).not.toHaveProperty('mode')                // 6.0.0: hands-free is gone, every target is review
    expect(b.params.opts).toBeDefined()
    expect(await screen.findAllByTestId('target')).toHaveLength(3)
  })

  it("a channel it can't watch says what to type", async () => {
    show()
    await screen.findAllByTestId('target')
    fireEvent.click(screen.getByTestId('target-new'))
    fireEvent.change(screen.getByTestId('target-input'), { target: { value: 'nope!' } })
    fireEvent.click(screen.getByTestId('target-add'))
    expect((await screen.findByRole('alert')).textContent).toMatch(/Twitch channel/)
  })

  it('switches one off and changes its settings, saving the whole stream included', async () => {
    show()
    const rows = await screen.findAllByTestId('target')
    fireEvent.click(within(rows[0]!).getByTestId('target-edit'))
    fireEvent.click(within(rows[0]!).getByTestId('target-on'))
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', on: false }))
    const form = await screen.findByTestId('target-settings')
    expect(within(form).queryByRole('radio', { name: 'Review each clip' })).toBeNull()   // 6.0.0: no mode to pick
    expect(form.textContent).not.toMatch(/hands-free/i)
    // Recognise songs while recording (5.8): its own setting, explained under it
    const songs = within(form).getByTestId('target-songs') as HTMLInputElement
    expect(songs.checked).toBe(true)
    expect(songs.closest('label')?.textContent).toMatch(/Shazam/)
    fireEvent.click(songs)
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', settings: { prep_songs: false } }))
    fireEvent.click(within(form).getByTestId('target-vod'))
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', settings: { save_vod: false } }))
  })

  it("songs can't be recognised while recording without saving the whole stream", async () => {
    show()
    const rows = await screen.findAllByTestId('target')
    fireEvent.click(within(rows[1]!).getByTestId('target-edit'))
    const songs = within(await screen.findByTestId('target-settings')).getByTestId('target-songs') as HTMLInputElement
    expect(songs.disabled).toBe(true)
    expect(songs.checked).toBe(false)
    expect(songs.closest('label')?.textContent).toMatch(/Needs Save the whole stream/)
  })

  it('a target can export each stream once it is saved, with its own choices (5.18.0)', async () => {
    show()
    const rows = await screen.findAllByTestId('target')
    fireEvent.click(within(rows[0]!).getByTestId('target-edit'))
    const form = await screen.findByTestId('target-settings')
    const on = within(form).getByTestId('target-auto-on') as HTMLInputElement
    expect(on.checked).toBe(false)
    expect(within(form).queryByTestId('target-auto-set')).toBeNull()
    expect(on.closest('label')?.textContent).toMatch(/exported on its own/)
    list[0] = { ...list[0], settings: { ...SET, auto_export: { on: true } } }     // what the server answers with
    fireEvent.click(on)
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', settings: { auto_export: { on: true } } }))
    const set = await within(form).findByTestId('target-auto-set')
    fireEvent.click(within(set).getByRole('radio', { name: 'Mute all music' }))
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', settings: { auto_export: { music: 'mute' } } }))
    fireEvent.click(within(set).getByRole('radio', { name: 'Bleep' }))
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', settings: { auto_export: { words: 'bleep' } } }))
    fireEvent.click(within(set).getByTestId('target-auto-yt'))
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', settings: { auto_export: { youtube: true } } }))
    // 5.33.0: then suggest segments, after the export, with what it does and costs on hover
    const seg = within(set).getByTestId('target-auto-segments') as HTMLInputElement
    expect(seg.checked).toBe(false)
    expect(seg.closest('label')?.textContent).toMatch(/Then suggest segments.*Clips go first/)
    expect(document.getElementById(seg.closest('label')!.getAttribute('aria-describedby') ?? '')?.textContent ?? seg.closest('[aria-describedby]')?.getAttribute('aria-describedby')).toBeTruthy()
    fireEvent.click(seg)
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual({ id: 't1', settings: { auto_export: { segments: true } } }))
  })

  it("exporting when saved needs the whole stream saved", async () => {
    show()
    const rows = await screen.findAllByTestId('target')
    fireEvent.click(within(rows[1]!).getByTestId('target-edit'))
    const on = within(await screen.findByTestId('target-settings')).getByTestId('target-auto-on') as HTMLInputElement
    expect(on.disabled).toBe(true)
    expect(on.closest('label')?.textContent).toMatch(/Needs Save the whole stream/)
  })

  it('opening Home brings every target up to date with your render style', async () => {
    show()
    await waitFor(() => expect(sent('/api/targets/update').some(b => b.id === '*' && b.params?.opts)).toBe(true))
  })

  it('5.23.0: alerts when a target goes live: how, a Discord webhook, a test, and each target can be left out', async () => {
    show()
    const box = await screen.findByTestId('target-alerts')
    expect(box.textContent).toContain('Windows notification, in Clip Radar')
    fireEvent.click(within(box).getByTestId('alert-desktop'))
    await waitFor(() => expect(sent('/api/targets/alerts')).toContainEqual({ desktop: false }))
    fireEvent.change(within(box).getByTestId('alert-discord'), { target: { value: 'https://discord.com/api/webhooks/1/x' } })
    fireEvent.blur(within(box).getByTestId('alert-discord'))
    await waitFor(() => expect(sent('/api/targets/alerts')).toContainEqual({ discord: 'https://discord.com/api/webhooks/1/x' }))
    fireEvent.click(within(box).getByTestId('alert-test'))
    await waitFor(() => expect(sent('/api/targets/alerts')).toContainEqual({ test: true }))
    expect(box.querySelectorAll('[data-help]').length).toBe(4)                 // each choice says what it does
    fireEvent.click(screen.getAllByTestId('target-edit')[0]!)
    const alertOn = await screen.findByTestId('target-alert') as HTMLInputElement
    expect(alertOn.checked).toBe(true)
    fireEvent.click(alertOn)
    await waitFor(() => expect(sent('/api/targets/update')).toContainEqual(expect.objectContaining({ id: 't1', settings: { alert: false } })))
  })
})
