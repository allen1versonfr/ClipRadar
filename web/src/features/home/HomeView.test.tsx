import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import * as handoff from '../../handoff'
import { HomeView } from './HomeView'
import { sourceDetail } from './RunningNow'

const STATUS = { version: '4.15.0', api: 1, ui: 'web', ffmpeg: true, ytdlp: true, whisper: true, laughter: true,
  twitchdownloader: true, can_download_tools: true, live: '' }

type Call = [string, Record<string, unknown> | undefined]
let calls: Call[]
let jobAnswers: Array<Record<string, unknown>>
let sources: unknown[]

function fakeServer() {
  return vi.fn(async (path: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined
    calls.push([path, body])
    const answer = (() => {
      if (path === '/api/obs') return { folder: '', note: '', running: false, waiting: 0 }
      if (path === '/api/analyze') return { job: 'j1' }
      if (path === '/api/job/j1') return jobAnswers.length > 1 ? jobAnswers.shift() : jobAnswers[0]
      if (path === '/api/sources') return { items: sources, limits: { downloads: 2, lives: 2 } }
      if (path === '/api/recent') return [{ title: 'Big stream', source: 'https://www.twitch.tv/videos/42', updated: 1, duration: 3600, thumb: '/api/recent/thumb/p1?a.jpg', signal: { v: [5, 90, 20, 10], clips: [1] }, review: { kept: 2, skipped: 1, todo: 5 } }]
      if (path === '/api/overview') return { ready: 5, scheduled: 8, posted: 11 }
      if (path === '/api/twitch') return { signed_in: false, login: '' }
      return { ok: true }
    })()
    return new Response(JSON.stringify(answer), { status: 200 })
  })
}

beforeEach(() => {
  calls = []
  sources = []
  jobAnswers = [{ id: 'j1', kind: 'analyze', status: 'running', step: 'Downloading', progress: 0.4, eta: 30, log: ['Downloading'] },
    { id: 'j1', kind: 'analyze', status: 'done', step: 'Done', progress: 1, log: [], result: { pid: 'p42', title: 'Big stream' } }]
  localStorage.clear()
  vi.stubGlobal('fetch', fakeServer())
  vi.spyOn(handoff, 'go').mockImplementation(() => {})
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const renderHome = (status: object = STATUS, queue?: object) =>
  render(<ToastProvider><HomeView status={status as never} refreshStatus={async () => {}} queue={queue as never} /></ToastProvider>)
/** Change: the settings of the way that's picked */
const openSettings = () => { fireEvent.click(screen.getByTestId('home-change')); return screen.getByTestId('home-settings') }
const goLive = () => fireEvent.click(screen.getByRole('radio', { name: 'Live right now' }))

describe('Home', () => {
  it("sends Find clips exactly as the original page does, with your saved choices", async () => {
    localStorage.setItem('vc_count2', JSON.stringify('20'))
    localStorage.setItem('vc_preset', JSON.stringify('gaming'))
    localStorage.setItem('vc_cw', JSON.stringify('55'))
    localStorage.setItem('vc_maxh', JSON.stringify('720'))
    localStorage.setItem('vc_opts', JSON.stringify({ language: 'en' }))
    renderHome()
    fireEvent.change(screen.getByTestId('source-input'), { target: { value: ' "https://www.twitch.tv/videos/1" ' } })
    fireEvent.click(screen.getByTestId('find-clips'))
    await waitFor(() => expect(calls.some(c => c[0] === '/api/analyze')).toBe(true))
    const body = calls.find(c => c[0] === '/api/analyze')![1]
    expect(body).toEqual({
      screen_chat: true, source: 'https://www.twitch.tv/videos/1', chat_file: '', count: 20, length: 0, chat_weight: 55,
      detect: { preset: 'gaming', sensitivity: 'normal', chat_delay: 'auto' }, emotes: true, max_height: 720, cookies: '',
      events: true, deep_scan: false, deep_model: 'auto', language: 'en', whole: 'auto',
    })
    expect(localStorage.getItem('vc_src')).toBe('"https://www.twitch.tv/videos/1"')
  })

  it("an X clip that's already cut: opens it whole, nothing to find", async () => {
    renderHome()
    openSettings()
    fireEvent.change(screen.getByTestId('whole'), { target: { value: 'yes' } })
    fireEvent.change(screen.getByTestId('source-input'), { target: { value: 'https://x.com/someone/status/123' } })
    expect(screen.getByTestId('find-clips').textContent).toBe('Open the clip')
    fireEvent.click(screen.getByTestId('find-clips'))
    await waitFor(() => expect(calls.some(c => c[0] === '/api/analyze')).toBe(true))
    expect(calls.find(c => c[0] === '/api/analyze')![1]).toMatchObject({ source: 'https://x.com/someone/status/123', whole: true })
    expect(localStorage.getItem('vc_whole')).toBe('"yes"')
  })

  it('shows progress, then opens the finished video in Review', async () => {
    renderHome()
    fireEvent.change(screen.getByTestId('source-input'), { target: { value: 'D:\\Videos\\stream.mp4' } })
    fireEvent.click(screen.getByTestId('find-clips'))
    await waitFor(() => expect(screen.getByTestId('vod-job').textContent).toMatch(/Downloading.*40%/))
    await waitFor(() => expect(handoff.go).toHaveBeenCalledWith('#review/p42'), { timeout: 3000 })
  })

  it("says why when the video can't be opened", async () => {
    jobAnswers = [{ id: 'j1', kind: 'analyze', status: 'error', step: '', progress: 0, log: [], error: "That video is private." }]
    renderHome()
    fireEvent.change(screen.getByTestId('source-input'), { target: { value: 'https://youtu.be/x' } })
    fireEvent.click(screen.getByTestId('find-clips'))
    expect((await screen.findByTestId('vod-error')).textContent).toBe('That video is private.')
    expect(handoff.go).not.toHaveBeenCalled()
  })

  it('one of your streams opens again with one click', async () => {
    renderHome()
    // 5.38.0: its source in one word, the link on hover, so the name has the room
    const row = await screen.findByTestId('recent-row')
    expect(within(row).getByTitle('https://www.twitch.tv/videos/42').textContent).toMatch(/^Twitch, /)
    expect(row.textContent).toContain('5 to go through, 2 kept')
    expect(within(row).getByRole('img', { name: /Clips found in 1 place\./ })).toBeTruthy()        // 6.21.0: its signal
    fireEvent.click(within(row).getByRole('button', { name: 'Carry on with Big stream' }))
    await waitFor(() => expect(calls.find(c => c[0] === '/api/analyze')?.[1]?.source).toBe('https://www.twitch.tv/videos/42'))
  })

  it('5.45.0: a Recent row can be taken off the list without opening it', async () => {
    renderHome()
    fireEvent.click(await screen.findByRole('button', { name: 'Remove Big stream from Your streams' }))
    await waitFor(() => expect(calls.find(c => c[0] === '/api/recent/remove')?.[1]).toEqual({ source: 'https://www.twitch.tv/videos/42' }))
    expect(calls.some(c => c[0] === '/api/analyze')).toBe(false)
  })

  it('a stream type moves Rank by, as in the original page', () => {
    renderHome()
    const vod = openSettings()
    fireEvent.change(within(vod).getByDisplayValue('Any stream'), { target: { value: 'podcasts' } })
    expect(localStorage.getItem('vc_cw')).toBe('45')
  })

  it("Live stream's How many clips has a row of its own, so Lots doesn't run into Stream type (5.36.0)", () => {
    renderHome()
    goLive()
    const live = openSettings()
    const seg = within(live).getByRole('radiogroup', { name: 'How many clips' })
    expect(seg.closest('.fld')!.classList.contains('span2')).toBe(true)
    expect(within(seg).getAllByRole('radio').map(b => b.textContent)).toEqual(['Fewer', 'Normal', 'More', 'Lots'])
  })

  it('Rank by explains on hover that a small chat counts for less (5.29.0)', () => {
    renderHome()
    const vod = openSettings()
    const slider = within(vod).getByLabelText('Chat versus audio')
    expect(document.getElementById(slider.getAttribute('aria-describedby')!)?.textContent)
      .toMatch(/few messages a minute.*up to half/)
  })

  it('Running now lists sources and acts on them', async () => {
    sources = [
      { type: 'vod', id: 'j9', status: 'running', title: 'Opening', source: 'x', label: 'Twitch VOD', step: 'Downloading', progress: 0.5, eta: 90 },
      { type: 'vod', id: 'j8', status: 'done', title: 'Ready one', source: 'y', label: 'File', pid: 'p8' },
      { type: 'live', id: 's1', status: 'recording', title: 'Live one', source: 'z', label: 'Twitch livestream', recorded: 75, moments: 1, chat_state: 'ok' },
    ]
    renderHome()
    const rows = await screen.findAllByTestId('source-row')
    expect(rows).toHaveLength(3)
    // 5.29.1: what's running first; the ready one is under Finished and stopped
    expect(rows.map(r => r.textContent!.includes('Ready one'))).toEqual([false, false, true])
    expect(rows[2]!.closest('[data-testid="source-done"]')).not.toBeNull()
    fireEvent.click(within(rows[0]!).getByRole('button', { name: 'Pause' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/sources/pause', { job: 'j9' }]))
    fireEvent.click(within(rows[2]!).getByRole('button', { name: 'Open' }))
    expect(handoff.go).toHaveBeenCalledWith('#review/p8')
    fireEvent.click(within(rows[1]!).getByRole('button', { name: 'Stop' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/live/s1/stop', {}]))
  })

  it("Running now isn't clogged: finished, failed, paused and ended ones are apart, hidden ones gone, and Clear all clears (5.29.1)", async () => {
    sources = [
      { type: 'vod', id: 'j1', status: 'error', title: 'Broke', source: 'a', label: 'Twitch VOD', error: 'No space' },
      { type: 'vod', id: 'j2', status: 'paused', title: 'Paused one', source: 'b', label: 'Twitch VOD' },
      { type: 'vod', id: 'j3', status: 'done', title: 'Hidden one', source: 'c', label: 'File', pid: 'p3', hidden: true },
      { type: 'live', id: 's9', status: 'ended', title: 'Over', source: 'd', label: 'Twitch livestream', recorded: 75, moments: 1, chat_state: 'ok' },
    ]
    renderHome()
    await screen.findByTestId('running-none')
    const done = screen.getByTestId('source-done')
    expect(done.querySelector('summary')!.textContent).toBe('Finished and stopped (3)')
    expect(screen.queryByText('Hidden one')).toBeNull()
    fireEvent.click(within(done).getByTestId('source-clear'))
    await waitFor(() => expect(calls).toContainEqual(['/api/sources/forget', { all: true }]))
  })

  it('a live stream whose full stream is being saved says so, and one that isn\'t doesn\'t', async () => {
    sources = [
      { type: 'live', id: 's1', status: 'recording', title: 'Saving one', source: 'z', label: 'Twitch livestream', recorded: 75, moments: 1, chat_state: 'ok', vod: 'keeping' },
      { type: 'live', id: 's2', status: 'recording', title: 'Not saving', source: 'w', label: 'Twitch livestream', recorded: 75, moments: 1, chat_state: 'ok', vod: 'off' },
    ]
    renderHome()
    const rows = await screen.findAllByTestId('source-row')
    expect(within(rows[0]!).getByTestId('rec-badge').textContent).toBe('REC · Saving the full stream')
    expect(within(rows[1]!).queryByTestId('rec-badge')).toBeNull()
  })

  it('5.46.0: Replay reads a saved video as if live, at the speed chosen, with the same settings', async () => {
    renderHome()
    goLive()
    const live = openSettings()
    fireEvent.click(within(live).getByTestId('live-replay'))
    expect(within(live).queryByTestId('live-auto-on')).toBeNull()          // nothing comes after a saved video
    fireEvent.change(within(live).getByTestId('live-replay-speed'), { target: { value: '8' } })
    fireEvent.change(screen.getByTestId('source-input'), { target: { value: '"C:\Videos\old.mp4"' } })
    fireEvent.click(screen.getByRole('button', { name: 'Start replay' }))        // a finished video, and still a replay
    await waitFor(() => expect(calls.some(c => c[0] === '/api/live/start')).toBe(true))
    const body = calls.find(c => c[0] === '/api/live/start')![1]!
    expect(body.source).toBe('C:\Videos\old.mp4')
    expect(body.replay).toBe(8)
    expect(body.frequency).toBe('normal')
  })

  it("Live stream doesn't wait for an offline channel (Targets does), and can export the saved stream when it ends", async () => {
    renderHome()
    expect(screen.queryByText('Wait for the stream to start')).toBeNull()
    goLive()
    const live = openSettings()
    expect(within(live).queryByTestId('live-auto-set')).toBeNull()
    fireEvent.click(within(live).getByTestId('live-auto-on'))
    const set = within(live).getByTestId('live-auto-set')
    fireEvent.click(within(set).getByRole('radio', { name: 'Mute all music' }))
    fireEvent.click(within(set).getByRole('radio', { name: '720p' }))
    fireEvent.change(screen.getByTestId('source-input'), { target: { value: 'twitch.tv/kai' } })
    fireEvent.click(screen.getByRole('button', { name: 'Start live clipping' }))
    await waitFor(() => expect(calls.some(c => c[0] === '/api/live/start')).toBe(true))
    const body = calls.find(c => c[0] === '/api/live/start')![1]!
    expect(body.wait_for_live).toBe(false)
    expect(body.auto_export).toEqual({ on: true, music: 'mute', everywhere: true, claim_check: true, words: 'off', size: '720', quality: 'balanced', youtube: false, segments: false })
    expect(JSON.parse(localStorage.getItem('vc_liveAutoExport')!)).toMatchObject({ on: true, music: 'mute' })   // kept for next time
  })

  it("exporting when saved is off without saving the whole stream", () => {
    localStorage.setItem('vc_liveSaveVod', JSON.stringify(false))
    localStorage.setItem('vc_liveAutoExport', JSON.stringify({ on: true }))
    renderHome()
    goLive()
    openSettings()
    const on = screen.getByTestId('live-auto-on') as HTMLInputElement
    expect(on.disabled).toBe(true)
    expect(on.checked).toBe(false)
    expect(screen.queryByTestId('live-auto-set')).toBeNull()
  })

  it('describes each source in one line', () => {
    const base = { title: '', source: '', label: '', step: '', progress: 0, pid: '', error: '', recorded: 0, moments: 0, chat_state: '', todo: 0, duration: 0, vod: 'off' }
    expect(sourceDetail({ ...base, type: 'vod', id: 'a', status: 'running', step: 'Reading chat', progress: 0.25, eta: 40 }))
      .toBe('Reading chat · 25% · about 40 s left')
    expect(sourceDetail({ ...base, type: 'live', id: 'b', status: 'recording', recorded: 75, moments: 2, chat_state: 'quiet' }))
      .toBe('Recording 1:15 · 2 moments · no chat')
    expect(sourceDetail({ ...base, type: 'vod', id: 'c', status: 'error', error: 'Private video' })).toBe('Private video')
  })

  it('offers to download missing tools', async () => {
    renderHome({ ...STATUS, ffmpeg: false })
    const banner = await screen.findByTestId('tools-banner')
    expect(banner.textContent).toMatch(/FFmpeg is missing/)
    fireEvent.click(within(banner).getByRole('button', { name: 'Download' }))
    await waitFor(() => expect(calls).toContainEqual(['/api/setup_tools', { want: ['ffmpeg'] }]))
  })

  it('6.21.0: the switch follows the link, and stays where you put it while you edit the same kind of link', () => {
    renderHome()
    const box = screen.getByTestId('source-input'), type = (value: string) => fireEvent.change(box, { target: { value } })
    const live = () => screen.getByRole('radio', { name: 'Live right now' }).getAttribute('aria-checked') === 'true'
    type('twitch.tv/nova')
    expect(live()).toBe(true)
    expect(screen.getByTestId('find-clips').textContent).toBe('Start live clipping')
    type('https://www.twitch.tv/videos/42')
    expect(live()).toBe(false)
    type('https://www.youtube.com/live/abc')
    goLive()                                            // a YouTube link can be either: yours to say
    type('https://www.youtube.com/live/abcd')
    expect(live()).toBe(true)
  })

  it('6.21.0: a channel link turns Replay off, so the button never offers to replay a channel', () => {
    localStorage.setItem('vc_liveReplay', 'true')
    renderHome()
    fireEvent.change(screen.getByTestId('source-input'), { target: { value: 'twitch.tv/nova' } })
    expect(screen.getByTestId('find-clips').textContent).toBe('Start live clipping')
  })

  it('6.21.0: the settings are one line, and follow what you change', () => {
    renderHome()
    expect(screen.queryByTestId('home-settings')).toBeNull()
    expect(screen.getByTestId('home-summary').textContent).toBe('Any stream · automatic number of clips · 15 to 120 s long')
    fireEvent.change(within(openSettings()).getByDisplayValue('Any stream'), { target: { value: 'podcasts' } })
    expect(screen.getByTestId('home-summary').textContent).toBe('Podcasts · automatic number of clips · 30 to 150 s long')
  })

  it('6.21.0: counts lead to their screens, and clips held for a game are said apart', async () => {
    renderHome(STATUS, { active: 5, held: 3, why: 'game', titles: 0, links_needed: 0 })
    const rendering = await screen.findByTestId('count-rendering')
    expect(rendering.textContent).toBe('2rendering3 waiting')
    expect(['rendering', 'ready', 'scheduled', 'posted'].map(k => screen.getByTestId(`count-${k}`).getAttribute('href'))).toEqual(['#exports', '#exports', '#schedule', '#results'])
    expect(screen.getByTestId('count-todo').textContent).toBe('5to go through')
    fireEvent.click(screen.getByTestId('count-todo'))
    await waitFor(() => expect(calls.find(c => c[0] === '/api/analyze')?.[1]?.source).toBe('https://www.twitch.tv/videos/42'))
  })

  it('6.21.0: nothing yet: no row of zeros, and the list says what to do', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => new Response(JSON.stringify(path === '/api/recent' ? []
      : path === '/api/overview' ? { ready: 0, scheduled: 0, posted: 0 } : path === '/api/sources' ? { items: [] } : {}), { status: 200 })))
    renderHome()
    expect((await screen.findByTestId('streams-empty')).textContent).toMatch(/Paste a link above/)
    expect(screen.queryByTestId('count-todo')).toBeNull()
  })

  it("6.21.0: says so when your streams can't be listed", async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/recent' ? new Response(JSON.stringify({ error: 'It broke.' }), { status: 500 }) : new Response('{}', { status: 200 })))
    renderHome()
    expect(await screen.findByText("Couldn't list your streams: It broke.")).toBeTruthy()
  })
})
