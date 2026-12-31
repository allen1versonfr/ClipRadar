import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { VodExportView } from './VodExportView'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

const VIDEO = {
  pid: 'p1', title: 'Friday stream', duration: 7200, exists: true, has_audio: true, copyable: true,
  scan: { spans: [{ start: 60, end: 240, confidence: 0.9, speech: 0.7, suggest: 'voice' }, { start: 3600, end: 3660, confidence: 0.6, speech: 0, suggest: 'mute' }], at: 1, how: 'heard now' },
  flags: { at: 5, stale: false, flags: [
    { id: 'a', start: 100, end: 100.4, text: 'f*****', label: 'Swearing', cat: 'profanity', context: 'oh f***** no', on: true },
    { id: 'b', start: 900, end: 900.5, text: 's***', label: 'Swearing', cat: 'profanity', context: 'that s*** was', on: false },
  ] },
  scan_job: null, words_job: null, hear_job: null, preview_job: null, export_job: null, exported: false,
}
const VIEW = {
  music_model: true, voice_model: true, whisper: true, browser: true, censor: 'mute', censor_categories: ['Swearing'],
  videos: [VIDEO], library: [{ pid: 'old1', title: 'Last week', duration: 3600, where: 'downloaded' }],
}

function server(calls: Array<[string, unknown]>, view: object = VIEW) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
    const body = path === '/api/vodexport' ? view : path.startsWith('/api/vodexport/words') ? { words: [], covered: [] }
      : path === '/api/vodexport/open' ? { pid: 'old1' } : path === '/api/pick_file' ? { path: 'D:\\streams\\big.mkv' } : { job: 'j1' }
    return new Response(JSON.stringify(body), { status: 200 })
  })
}
const sent = (calls: Array<[string, unknown]>, p: string) => calls.find(([q]) => q === p)?.[1] as Record<string, unknown> | undefined

describe('Export VOD', () => {
  it('5.8.7: Clear list takes every video off the list after asking, and says what stayed', async () => {
    const calls: Array<[string, unknown]> = []
    const two = { ...VIEW, videos: [VIDEO, { ...VIDEO, pid: 'p2', title: 'Saturday', export_job: { id: 'x', kind: 'vodexport', status: 'running', step: '', progress: 0.3, log: [] } }] }
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init?.body ? JSON.parse(String(init.body)) : undefined])
      const body = path === '/api/vodexport' ? two : path === '/api/vodexport/clear' ? { ok: true, closed: 1, busy: 1 }
        : path.startsWith('/api/vodexport/words') ? { words: [], covered: [] } : { job: 'j1' }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    render(<ToastProvider><ConfirmProvider><VodExportView /></ConfirmProvider></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-clear'))
    const ask = await screen.findByRole('alertdialog')
    expect(ask.textContent).toMatch(/all 2 videos off this list. Nothing is deleted/)
    expect(ask.textContent).toMatch(/The one with something running stays/)
    fireEvent.click(screen.getByTestId('confirm-no'))
    expect(calls.some(([p]) => p === '/api/vodexport/clear')).toBe(false)
    fireEvent.click(screen.getByTestId('vodx-clear'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(calls).toContainEqual(['/api/vodexport/clear', {}]))
    expect(await screen.findByText('Cleared 1 video. 1 video with something running stayed.')).toBeTruthy()
  })

  it('5.18.0: a saved live stream being exported on its own says what it is doing, and can be left unexported', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, auto: { id: 'a1', state: 'working', step: 'Looking for songs everywhere', note: '', out: '' } }] }))
    render(<ToastProvider><ConfirmProvider><VodExportView /></ConfirmProvider></ToastProvider>)
    const b = await screen.findByTestId('vodx-auto')
    expect(b.textContent).toMatch(/Exporting on its own.*Looking for songs everywhere/)
    fireEvent.click(within(b).getByRole('button', { name: "Don't export it" }))
    await waitFor(() => expect(calls).toContainEqual(['/api/autoexport/remove', { id: 'a1' }]))
  })

  it('6.13.0: the finished video takes its recording\'s place: picked if the recording was, and each labelled', async () => {
    const pref = await import('../../prefs')
    pref.setPref('vodxVideo', 'rec')
    vi.stubGlobal('fetch', server([], { ...VIEW, videos: [{ ...VIDEO, original: true }, { ...VIDEO, pid: 'fin', title: 'Saturday', cleaned: 'rec',
      auto: { id: 'a1', state: 'done', step: '', note: '2 segments suggested.', out: 'x.mp4' } }],
    library: [{ pid: 'rec', title: 'Saturday', duration: 3600, where: 'file', original: true }] }))
    render(<ToastProvider><ConfirmProvider><VodExportView /></ConfirmProvider></ToastProvider>)
    const rows = await screen.findAllByTestId('vodx-video')
    expect(rows[0]!.textContent).toContain('original, already exported')
    expect(rows[1]!.textContent).toContain('finished')
    expect(rows[1]!.getAttribute('aria-current')).toBe('true')
    expect(screen.getByTestId('vodx-auto').textContent).toMatch(/This is the finished video.*untouched recording is under On this PC. 2 segments suggested/)
    expect(screen.getByTestId('vodx-library').textContent).toContain('Original recording, already exported')
  })

  it('5.18.0: one exported on its own says so, and a failed one says why', async () => {
    vi.stubGlobal('fetch', server([], { ...VIEW, videos: [{ ...VIDEO, auto: { id: 'a1', state: 'failed', step: '', note: 'The export failed: No space left', out: '' } }] }))
    render(<ToastProvider><ConfirmProvider><VodExportView /></ConfirmProvider></ToastProvider>)
    const b = await screen.findByTestId('vodx-auto')
    expect(b.textContent).toBe("Couldn't export it on its own when the stream was saved. The export failed: No space left")
    expect(within(b).queryByRole('button')).toBeNull()
  })

  it('5.8.7: with nothing open there is nothing to clear', async () => {
    vi.stubGlobal('fetch', server([], { ...VIEW, videos: [] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    await screen.findByTestId('vodx-empty')
    expect(screen.queryByTestId('vodx-clear')).toBeNull()
  })

  it('with nothing open, offers the videos on this PC and a file picker', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-empty')).textContent).toMatch(/any video on this PC/)
    fireEvent.click(within(screen.getByTestId('vodx-library')).getByRole('button', { name: /Last week/ }))
    await waitFor(() => expect(sent(calls, '/api/vodexport/open')).toEqual({ pid: 'old1' }))
    fireEvent.click(screen.getByTestId('vodx-browse'))
    await waitFor(() => expect(calls.filter(([p]) => p === '/api/vodexport/open').at(-1)?.[1]).toEqual({ path: 'D:\\streams\\big.mkv' }))
  })

  it('each music stretch starts as suggested, can be changed, and is sent with what to do', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-music-summary')).textContent).toBe('2 music stretches, 4:00 in all. 1 erased, 1 muted.')
    fireEvent.click(within(screen.getByRole('radiogroup', { name: 'Music at 1:00:00' })).getByRole('radio', { name: 'Keep' }))
    expect(screen.getByTestId('vodx-music-summary').textContent).toBe('2 music stretches, 4:00 in all. 1 erased, 1 kept.')
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect(sent(calls, '/api/vodexport/start')).toMatchObject({ pid: 'p1', music: [[60, 240, 'voice']] })
  })

  it('without the music remover, music can only be muted', async () => {
    vi.stubGlobal('fetch', server([], { ...VIEW, voice_model: false }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-music-summary')).textContent).toMatch(/All muted/)
    expect(screen.getByTestId('vodx-no-remover')).toBeTruthy()
    expect(screen.queryByRole('radio', { name: 'Erase song' })).toBeNull()
  })

  it('a recognised song is shown and its recording sent with its stretch, without being asked', async () => {
    const calls: Array<[string, unknown]> = []
    const scan = { ...VIDEO.scan, named: 9, recognise: true, spans: [
      { ...VIDEO.scan.spans[0], song: { title: 'Midnight City', artist: 'M83', url: 'https://www.youtube.com/watch?v=topic1' } },
      VIDEO.scan.spans[1]] }
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, scan }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-found')).textContent).toMatch(/M83 – Midnight City.*taken out exactly/)
    expect(screen.queryByTestId('vodx-recognise')).toBeNull()        // already recognised
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect((sent(calls, '/api/vodexport/start')!.music as unknown[])[0]).toEqual([60, 240, 'voice', 'https://www.youtube.com/watch?v=topic1'])
  })

  it('a song named by hand wins over the one recognised', async () => {
    const calls: Array<[string, unknown]> = []
    const scan = { ...VIDEO.scan, named: 9, recognise: true, spans: [
      { ...VIDEO.scan.spans[0], song: { title: 'Wrong', artist: 'Someone', url: 'https://www.youtube.com/watch?v=wrong' } }, VIDEO.scan.spans[1]] }
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, scan }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.change(await screen.findByTestId('vodx-song-ref'), { target: { value: 'https://youtu.be/right' } })
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect((sent(calls, '/api/vodexport/start')!.music as unknown[])[0]).toEqual([60, 240, 'voice', 'https://youtu.be/right'])
  })

  it('Look for songs everywhere, and the export checks YouTube won\'t still hear them (on unless turned off)', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, scan: { ...VIDEO.scan, named: 9, recognise: true } }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-everywhere'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/everywhere')).toMatchObject({ pid: 'p1' }))
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect(sent(calls, '/api/vodexport/start')!.claim_check).toBe(true)
    fireEvent.click(screen.getByTestId('vodx-claim'))
    expect(localStorage.getItem('vc_vodxClaim')).toBe('false')
  })

  it('a scan from before recognition offers to recognise the songs', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, scan: { ...VIDEO.scan, named: 0, recognise: true } }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-recognise'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/recognise')).toMatchObject({ pid: 'p1' }))
  })

  it('naming the song (a YouTube link) sends it with its stretch and keeps it with the video', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    await screen.findByTestId('vodx-music-summary')
    const fields = screen.getAllByTestId('vodx-song-ref') as HTMLInputElement[]
    expect(fields).toHaveLength(1)                     // only on the stretch set to Erase song
    fireEvent.change(fields[0]!, { target: { value: 'not a link' } })
    expect(fields[0]!.getAttribute('aria-invalid')).toBe('true')
    fireEvent.change(fields[0]!, { target: { value: 'https://www.youtube.com/watch?v=abc123' } })
    expect(fields[0]!.getAttribute('aria-invalid')).toBe('false')
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect((sent(calls, '/api/vodexport/start')!.music as unknown[])[0]).toEqual([60, 240, 'voice', 'https://www.youtube.com/watch?v=abc123'])
    // saved with the video (a save timer from the test before can land here too: any save with the song counts)
    const named = () => calls.some(([q, b]) => q === '/api/vodexport/music'
      && ((b as { songs: Array<{ song?: string }> }).songs).some(x => x.song === 'https://www.youtube.com/watch?v=abc123'))
    await waitFor(() => expect(named()).toBe(true), { timeout: 2000 })
  })

  it('without the song eraser, a stretch can still be erased once its song is named', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, voice_model: false }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    await screen.findByTestId('vodx-music-summary')
    const group = () => screen.getByRole('radiogroup', { name: 'Music at 1:00' })
    expect(within(group()).queryByRole('radio', { name: 'Erase song' })).toBeNull()
    fireEvent.change(screen.getAllByTestId('vodx-song-ref')[0]!, { target: { value: 'C:\\Music\\song.mp3' } })
    fireEvent.click(within(group()).getByRole('radio', { name: 'Erase song' }))
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect((sent(calls, '/api/vodexport/start')!.music as unknown[])[0]).toEqual([60, 240, 'voice', 'C:\\Music\\song.mp3'])
  })

  it('the flagged words queue: ticked ones are muted, untick or tick any', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-flag-summary')).textContent).toBe('2 flagged words, 1 muted.')
    const boxes = screen.getAllByTestId('vodx-flag') as HTMLInputElement[]
    expect(boxes.map(b => b.checked)).toEqual([true, false])
    fireEvent.click(boxes[1]!)
    expect(screen.getByTestId('vodx-flag-summary').textContent).toBe('2 flagged words, 2 muted.')
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    const ws = sent(calls, '/api/vodexport/start')!.word_spans as number[][]
    expect(ws.map(x => Math.round(x[0]!))).toEqual([100, 900])
  })

  it('checks for flagged words', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, flags: null }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-check-words'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/words')).toMatchObject({ pid: 'p1' }))
  })

  it('5.1.2: no captions (YouTube makes its own): none offered, none sent, and the picture is copied', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    await screen.findByTestId('vodx-copyright')
    expect(screen.queryByTestId('vodx-captions')).toBeNull()
    expect(screen.queryByTestId('vodx-caption')).toBeNull()
    expect(screen.getByTestId('vodx-speed').textContent).toMatch(/copied as it is/)
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toMatchObject({ captions: 'off' }))
    expect(sent(calls, '/api/vodexport/start')).not.toHaveProperty('style')
  })

  it('the exact preview starts from where the player is', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button', { name: '1:00 to 4:00 (3:00)' }))
    fireEvent.click(screen.getByTestId('vodx-exact-btn'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/preview')).toMatchObject({ pid: 'p1', at: 60, music: [[60, 240, 'voice'], [3600, 3660, 'mute']] }))
  })

  it('without the speech model, the flagged words check says what it needs, and the export still goes', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, whisper: false, videos: [{ ...VIDEO, flags: null }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findAllByText(/Needs the speech model/)).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toMatchObject({ captions: 'off', word_spans: [] }))
  })

  it('a flagged words check already made can be used without the speech model', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, whisper: false }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-flag-summary')).textContent).toBe('2 flagged words, 1 muted.')
    expect(screen.getByTestId('vodx-flags-no-whisper')).toBeTruthy()
    expect(screen.queryByTestId('vodx-check-words')).toBeNull()
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect((sent(calls, '/api/vodexport/start')!.word_spans as number[][]).length).toBe(1)
  })

  it('after an export, uploads to YouTube Studio or opens it', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, exported: true }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-yt-upload'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/youtube')).toMatchObject({ pid: 'p1', title: 'Friday stream', auto: true }))
    await waitFor(() => expect((screen.getByTestId('vodx-yt-open') as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(screen.getByTestId('vodx-yt-open'))
    await waitFor(() => expect(calls.filter(([p]) => p === '/api/vodexport/youtube').at(-1)?.[1]).toMatchObject({ auto: false }))
  })

  it('6.63.0: an upload that may be out already is asked about before it goes up again', async () => {
    const calls: Array<[string, unknown]> = []
    const base = server(calls, { ...VIEW, videos: [{ ...VIDEO, exported: true }] })
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      const r = await base(path, init)
      return path === '/api/vodexport/youtube' && !String(init?.body).includes('"again":true') ? new Response('{"maybe_out":true}', { status: 200 }) : r
    }))
    render(<ConfirmProvider><ToastProvider><VodExportView /></ToastProvider></ConfirmProvider>)
    fireEvent.click(await screen.findByTestId('vodx-yt-upload'))
    const yes = await screen.findByTestId('confirm-yes')
    expect(calls.filter(([p]) => p === '/api/vodexport/youtube')).toHaveLength(1)
    fireEvent.click(yes)
    await waitFor(() => expect(sent(calls, '/api/vodexport/youtube')).toBeDefined())
    await waitFor(() => expect(calls.filter(([p]) => p === '/api/vodexport/youtube').at(-1)?.[1]).toMatchObject({ again: true, auto: true }))
  })

  it('keeps both Studio buttons disabled while an upload request is starting', async () => {
    const calls: Array<[string, unknown]> = []
    const responses = server(calls, { ...VIEW, videos: [{ ...VIDEO, exported: true }] })
    let finish: () => void = () => {}
    const pending = new Promise<void>(resolve => { finish = resolve })
    vi.stubGlobal('fetch', async (path: string, init?: RequestInit) => {
      if (path === '/api/vodexport/youtube') await pending
      return responses(path, init)
    })
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const upload = await screen.findByTestId('vodx-yt-upload') as HTMLButtonElement
    const open = screen.getByTestId('vodx-yt-open') as HTMLButtonElement
    fireEvent.click(upload)
    expect(upload.textContent).toBe('Uploading…')
    expect(upload.disabled && open.disabled).toBe(true)
    fireEvent.click(upload)
    fireEvent.click(open)
    finish()
    await waitFor(() => expect(open.disabled).toBe(false))
    expect(calls.filter(([path]) => path === '/api/vodexport/youtube')).toHaveLength(1)
  })

  it('5.41.0: starts with Settings › YouTube\'s title and description, and Open YouTube Studio copies them', async () => {
    const calls: Array<[string, unknown]> = []
    Object.assign(navigator, { clipboard: { writeText: vi.fn(async () => {}) } })
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, exported: true,
      yt_text: { title: 'Friday stream', description: "From bob's stream: https://twitch.tv/videos/1" } }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-yt-open'))
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("Friday stream\n\nFrom bob's stream: https://twitch.tv/videos/1"))
    await waitFor(() => expect(sent(calls, '/api/vodexport/youtube')).toMatchObject({ description: "From bob's stream: https://twitch.tv/videos/1", auto: false }))
  })

  it('6.8.0: chapters from the Segments edit go into the description with a press, or it says why there are none', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, exported: true,
      yt_text: { title: 'Friday stream', description: 'From bob' },
      chapters: { edit: 'Highlights', text: '0:00 Intro\n42:10 Plays League\n1:06:40 Late night', why: '' } }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const add = await screen.findByTestId('vodx-yt-chapters-add')
    expect(screen.getByTestId('vodx-yt-chapters').textContent).toContain('3 chapters from “Highlights”')
    fireEvent.click(add)
    expect((screen.getByLabelText(/^Description/) as HTMLTextAreaElement).value).toBe('From bob\n\n0:00 Intro\n42:10 Plays League\n1:06:40 Late night')
    expect((add as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByTestId('vodx-yt-open'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/youtube')).toMatchObject({ description: 'From bob\n\n0:00 Intro\n42:10 Plays League\n1:06:40 Late night' }))
    cleanup()
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, exported: true,
      chapters: { edit: 'Highlights', text: '', why: 'YouTube needs at least 3 chapters, and this edit gives 2.' } }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-yt-chapters-why')).textContent).toBe('No chapters from your Segments edit “Highlights”: YouTube needs at least 3 chapters, and this edit gives 2.')
  })

  it('5.7.4: before it starts, how long the export would take and what\'s holding it back; while it runs, the time left and why', async () => {
    const calls: Array<[string, unknown]> = []
    const est = { seconds: 5400, note: 'About 1 h 30 min, from typical speeds.', held: ['The picture is made again at 720p (1 h 20 min).'] }
    vi.stubGlobal('fetch', vi.fn(async (p: string, init?: RequestInit) => {
      calls.push([p, init?.body ? JSON.parse(String(init.body)) : undefined])
      return new Response(JSON.stringify(p === '/api/vodexport' ? VIEW : p === '/api/vodexport/estimate' ? est : { words: [], covered: [] }), { status: 200 })
    }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const box = await screen.findByTestId('vodx-estimate', {}, { timeout: 3000 })
    expect(box.textContent).toMatch(/About 1 h 30 min/)
    expect(within(box).getByTestId('vodx-held').textContent).toMatch(/made again at 720p/)
    // asked with the same choices the export would be started with
    expect(sent(calls, '/api/vodexport/estimate')).toMatchObject({ pid: 'p1', captions: 'off' })
    cleanup()
    const job = { id: 'j', kind: 'vodexport', status: 'running', step: 'Erasing songs', progress: 0.25, eta: 4000, log: [],
      eta_note: 'Time left from this PC\'s own speed on earlier exports, then from how fast each step is going.',
      held: ['The song eraser is going slower than this PC usually does.'], warning: '' }
    vi.stubGlobal('fetch', vi.fn(async (p: string) => new Response(JSON.stringify(p === '/api/vodexport'
      ? { ...VIEW, videos: [{ ...VIDEO, export_job: job }] } : { words: [], covered: [] }), { status: 200 })))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const bars = await screen.findAllByTestId('vodx-job')
    const bar = bars.find(b => b.textContent?.includes('Erasing songs'))!
    expect(bar.textContent).toMatch(/about 1 h 6 min left/)
    expect(within(bar).getByTestId('vodx-eta-note').textContent).toMatch(/own speed on earlier exports/)
    expect(within(bar).getByTestId('vodx-held').textContent).toMatch(/slower than this PC usually does/)
  })

  it('a new scan starts the choices over', async () => {
    let view: object = VIEW
    vi.stubGlobal('fetch', vi.fn(async (p: string) => new Response(JSON.stringify(p === '/api/vodexport' ? view : { words: [], covered: [] }), { status: 200 })))
    const { rerender } = render(<ToastProvider><VodExportView /></ToastProvider>)
    await screen.findByTestId('vodx-music-summary')
    fireEvent.click(within(screen.getByRole('radiogroup', { name: 'Music at 1:00' })).getByRole('radio', { name: 'Keep' }))
    expect(screen.getByTestId('vodx-music-summary').textContent).toMatch(/1 muted, 1 kept/)
    view = { ...VIEW, videos: [{ ...VIDEO, scan: { ...VIDEO.scan, at: 2 } }] }
    fireEvent(document, new Event('visibilitychange'))
    rerender(<ToastProvider><VodExportView /></ToastProvider>)
    await waitFor(() => expect(screen.getByTestId('vodx-music-summary').textContent).toMatch(/1 erased, 1 muted/), { timeout: 4000 })
  })

  it('5.7.3: songs found after you changed the list (the same scan gains them) are still in the export', async () => {
    const calls: Array<[string, unknown]> = []
    let view: object = VIEW
    vi.stubGlobal('fetch', vi.fn(async (p: string, init?: RequestInit) => {
      calls.push([p, init?.body ? JSON.parse(String(init.body)) : undefined])
      return new Response(JSON.stringify(p === '/api/vodexport' ? view : p.startsWith('/api/vodexport/words') ? { words: [], covered: [] } : { job: 'j1' }), { status: 200 })
    }))
    const { rerender } = render(<ToastProvider><VodExportView /></ToastProvider>)
    await screen.findByTestId('vodx-music-summary')
    // your list: the stretch at 1:00 kept
    fireEvent.click(within(screen.getByRole('radiogroup', { name: 'Music at 1:00' })).getByRole('radio', { name: 'Keep' }))
    // then Look for songs everywhere finds a song at 50:00 and the song at 1:00 again at 1:30:00, in the same scan
    const more = [...VIDEO.scan.spans, { start: 3000, end: 3180, confidence: 1, speech: 0, suggest: 'voice', song: { title: 'S', artist: 'A', url: 'https://youtu.be/s' } },
      { start: 5400, end: 5500, confidence: 1, speech: 0, suggest: 'voice' }]
    view = { ...VIEW, videos: [{ ...VIDEO, scan: { ...VIDEO.scan, spans: more } }] }
    fireEvent(document, new Event('visibilitychange'))
    rerender(<ToastProvider><VodExportView /></ToastProvider>)
    await waitFor(() => expect(screen.getAllByTestId('vodx-span')).toHaveLength(4), { timeout: 4000 })
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    // what you set is kept (1:00 left alone), and both new ones are erased
    expect(sent(calls, '/api/vodexport/start')!.music).toEqual([[3000, 3180, 'voice', 'https://youtu.be/s'], [3600, 3660, 'mute'], [5400, 5500, 'voice']])
  })

  it('music the scan missed can be marked, is erased in the export, and stays through a new scan', async () => {
    const calls: Array<[string, unknown]> = []
    let view: object = VIEW
    vi.stubGlobal('fetch', vi.fn(async (p: string, init?: RequestInit) => {
      calls.push([p, init?.body ? JSON.parse(String(init.body)) : undefined])
      return new Response(JSON.stringify(p === '/api/vodexport' ? view : p.startsWith('/api/vodexport/words') ? { words: [], covered: [] } : { job: 'j1' }), { status: 200 })
    }))
    const { rerender } = render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-add-song'))
    expect(screen.getByTestId('vodx-music-summary').textContent).toBe('3 music stretches, 4:30 in all. 2 erased, 1 muted.')
    expect(screen.getAllByTestId('vodx-span')[0]!.textContent).toMatch(/Marked by you/)
    fireEvent.click(screen.getByTestId('vodx-export'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/start')).toBeDefined())
    expect(sent(calls, '/api/vodexport/start')!.music).toEqual([[0, 30, 'voice'], [60, 240, 'voice'], [3600, 3660, 'mute']])
    // kept on the server with the video, so Segments uses it too
    await waitFor(() => expect(sent(calls, '/api/vodexport/music')).toMatchObject({ pid: 'p1', at: 1 }), { timeout: 2000 })
    const saved = () => calls.filter(([p]) => p === '/api/vodexport/music').at(-1)?.[1] as { songs: Array<{ mine?: boolean }> } | undefined
    await waitFor(() => expect(saved()?.songs.filter(s => s.mine)).toHaveLength(1), { timeout: 2000 })
    view = { ...VIEW, videos: [{ ...VIDEO, scan: { ...VIDEO.scan, at: 2 } }] }
    fireEvent(document, new Event('visibilitychange'))
    rerender(<ToastProvider><VodExportView /></ToastProvider>)
    await waitFor(() => expect(screen.getAllByTestId('vodx-span')).toHaveLength(3), { timeout: 4000 })
    fireEvent.click(within(screen.getAllByTestId('vodx-span')[0]!).getByRole('button', { name: /Remove the music you marked/ }))
    expect(screen.getAllByTestId('vodx-span')).toHaveLength(2)
  })

  it('Hear it makes the exact preview from where that music starts', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click((await screen.findAllByTestId('vodx-span-hear'))[1]!)
    await waitFor(() => expect(sent(calls, '/api/vodexport/preview')).toMatchObject({ at: 3600, music: [[60, 240, 'voice'], [3600, 3660, 'mute']] }))
  })

  it('Suggest segments: the parts found are listed, ticked as found, renamed and sent to Segments together', async () => {
    const calls: Array<[string, unknown]> = []
    const found = { at: 3, heard: 'all', parts: [
      { start: 0, end: 870, name: 'friends · sister', on: true, why: 'Talking' },
      { start: 870, end: 1560, name: 'nyc · trip', on: true, why: 'Talking' },
      { start: 1560, end: 1650, name: 'Part 3', on: false, quiet: true, why: 'Mostly quiet (a break?)' }] }
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, found }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-found-summary')).textContent).toBe('3 parts, 2 ticked.')
    fireEvent.change(screen.getByRole('textbox', { name: 'Name of part 2' }), { target: { value: 'talks abt the nyc trip' } })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Send part 1 to Segments' }))
    fireEvent.click(screen.getByTestId('vodx-found-send'))
    await waitFor(() => expect(sent(calls, '/api/segments/add_many')).toMatchObject({ pid: 'p1', name: 'Friday stream segments',
      parts: [{ start: 870, end: 1560, name: 'talks abt the nyc trip' }] }))
  })

  it('5.25.0: Merge ↓ joins a found part with the next, keeping the name you typed; the parts are numbered', async () => {
    const calls: Array<[string, unknown]> = []
    const found = { at: 3, heard: 'all', parts: [
      { start: 0, end: 870, name: 'Pokimane talks about ordering lunch', on: true },
      { start: 870, end: 1560, name: 'Pokimane plays League of Legends', on: false },
      { start: 1560, end: 3000, name: 'Pokimane plays League of Legends: baron', on: true }] }
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, found }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const rows = await screen.findAllByTestId('vodx-part')
    expect(rows.map(r => r.querySelector('.vodx-part-num')?.textContent)).toEqual(['1', '2', '3'])
    expect(screen.getAllByTestId('vodx-merge')).toHaveLength(2)                      // the last part has none after it
    fireEvent.change(screen.getByRole('textbox', { name: 'Name of part 2' }), { target: { value: 'League' } })
    fireEvent.click(screen.getByRole('button', { name: 'Merge part 2 with part 3' }))
    await waitFor(() => expect(sent(calls, '/api/vodexport/found_merge')).toEqual({ pid: 'p1', index: 1, name: 'League' }))
  })

  it('6.29.0: right-click a found part to split it at the playhead', async () => {
    const calls: Array<[string, unknown]> = []
    const found = { at: 3, heard: 'all', parts: [{ start: 0, end: 870, name: 'Lunch', on: true }, { start: 870, end: 1560, name: 'League', on: true }] }
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, found }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const rows = await screen.findAllByTestId('vodx-part')
    ;(screen.getByTestId('vodx-player') as HTMLVideoElement).currentTime = 1000
    fireEvent.contextMenu(screen.getByRole('textbox', { name: 'Name of part 2' }))       // a name keeps its own menu
    expect(screen.queryByRole('menu')).toBeNull()
    fireEvent.change(screen.getByRole('textbox', { name: 'Name of part 2' }), { target: { value: 'LoL' } })
    fireEvent.contextMenu(rows[1]!)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Split at the playhead, 16:40' }))
    await waitFor(() => expect(sent(calls, '/api/vodexport/found_split')).toEqual({ pid: 'p1', index: 1, at: 1000, name: 'LoL', name2: 'LoL part 2' }))
  })

  it('Suggest segments has no length to choose: each part is as long as the activity (5.22.0)', async () => {
    const calls: Array<[string, unknown]> = []
    vi.stubGlobal('fetch', server(calls))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const panel = await screen.findByTestId('vodx-find')
    expect(within(panel).queryByRole('radio')).toBeNull()
    fireEvent.click(screen.getByTestId('vodx-find-btn'))
    await waitFor(() => expect(sent(calls, '/api/vodexport/segfind')).toMatchObject({ pid: 'p1' }))
    expect(sent(calls, '/api/vodexport/segfind')).not.toHaveProperty('length')
  })

  it('5.23.1: Suggest segments says where it is in the stream, the time left, what it waits for, and when it has stalled', async () => {
    const job = (over: object) => ({ ...VIEW, videos: [{ ...VIDEO, found_job: { id: 'f1', kind: 'segfind', status: 'running', log: [],
      step: 'Listening for the topics (1:20:00 of 6:00:00)', progress: 0.33, eta: 1500,
      eta_note: "Whisper 'base' on the processor, hearing quickly: Suggest segments only needs the topics. Time left from how fast it's going.",
      ...over } }] })
    vi.stubGlobal('fetch', server([], job({})))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    const bar = within(await screen.findByTestId('vodx-find')).getByTestId('vodx-job')
    expect(bar.textContent).toContain('Listening for the topics (1:20:00 of 6:00:00) · 33% · about 25 min left')
    expect(within(bar).getByTestId('vodx-eta-note').textContent).toMatch(/hearing quickly: Suggest segments only needs the topics/)
    expect(within(bar).getByRole('progressbar').getAttribute('aria-valuenow')).toBe('33')
    expect(screen.queryByTestId('vodx-stalled')).toBeNull()
    cleanup()
    vi.stubGlobal('fetch', server([], job({ step: 'Waiting for the Deep scan to finish hearing 1:20:00 to 1:25:00…' })))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-job')).textContent).toContain('Waiting for the Deep scan to finish hearing 1:20:00 to 1:25:00…')
    cleanup()
    vi.stubGlobal('fetch', server([], job({ stalled: true })))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-stalled')).textContent).toMatch(/Nothing has moved for 5 minutes. Stop it and start it again/)
  })

  it('Suggest segments says why each part starts where it does, which took your names, and what it learned', async () => {
    const calls: Array<[string, unknown]> = []
    const found = { at: 3, heard: 'all', picture: true, parts: [
      { start: 0, end: 240, name: 'Just chatting', on: true, edge: 'start', named: 'Just chatting' },
      { start: 240, end: 10_800, name: 'Plays Valorant', on: true, edge: 'screen', named: 'Plays Valorant' },
      { start: 10_800, end: 11_400, name: 'pasta · chef', on: true, edge: 'topic' }] }
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, found }],
      seglearn: { enabled: true, segments: 12, waiting: 0, names: ['Just chatting', 'Plays Valorant'] } }))
    render(<ConfirmProvider><ToastProvider><VodExportView /></ToastProvider></ConfirmProvider>)
    const [, game, talked] = (await screen.findAllByTestId('vodx-part')).map(r => r.textContent ?? '')
    expect(game).toContain('(2:56:00)')
    expect(game).toContain('starts where the screen changes')
    expect(game).toContain('named like your segments')
    expect(talked).toContain('starts where the topic changes')
    expect(talked).not.toContain('named like')
    expect(screen.getByTestId('vodx-learned').textContent).toContain('Learned from 12 of your segments, 2 names.')
    expect(screen.getByTestId('vodx-learned-names').textContent).toContain('Just chatting · Plays Valorant')   // 5.45.0: the names too
    fireEvent.click(screen.getByTestId('vodx-forget'))
    fireEvent.click(await screen.findByTestId('confirm-yes'))
    await waitFor(() => expect(sent(calls, '/api/seglearn/forget')).toEqual({}))
  })

  it('5.23.0: a third row on the timeline; a part marked inside a segment is a smaller part of it, sent on its own', async () => {
    const calls: Array<[string, unknown]> = []
    const found = { at: 3, heard: 'all', picture: true, parts: [
      { start: 0, end: 600, name: 'Just chatting', on: true, edge: 'start' },
      { start: 600, end: 4200, name: 'Plays Valorant', on: true, edge: 'screen' }] }
    localStorage.setItem('vc_vodxMark', JSON.stringify({ p1: { a: 1200, b: 1290 } }))
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [{ ...VIDEO, found }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    expect((await screen.findByTestId('vodx-timeline')).dataset.rows).toBe('3')
    expect(screen.getByTestId('vodx-inside').textContent).toContain('Plays Valorant')
    expect(document.querySelector('[data-help="The timeline\'s three rows"]')).toBeTruthy()
    fireEvent.click(screen.getByTestId('vodx-send-btn'))
    await waitFor(() => expect(sent(calls, '/api/segments/add')).toMatchObject({ pid: 'p1', start: 1200, end: 1290 }))
  })

  it('Ctrl+Z after sending a segment undoes its addition and restores the marked range', async () => {
    const calls: Array<[string, unknown]> = []
    localStorage.setItem('vc_vodxMark', JSON.stringify({ p1: { a: 100, b: 120 } }))
    const receipt = { id: 'edit1', name: 'Friday stream edit', segment: 's1', ver: 1, created: true }
    const fallback = server(calls)
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/segments/add' || path === '/api/segments/undo_add') {
        calls.push([path, JSON.parse(String(init?.body))])
        return new Response(JSON.stringify(path.endsWith('/add') ? receipt : { ok: true, ver: 2 }), { status: 200 })
      }
      return fallback(path, init)
    }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByTestId('vodx-send-btn'))
    await screen.findByText('Sent to Friday stream edit.')
    fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true })
    await waitFor(() => expect(sent(calls, '/api/segments/undo_add')).toEqual(receipt))
    expect(await screen.findByTestId('vodx-send-btn')).toBeTruthy()
  })

  it('cuts chunks from the already exported VOD with its own timeline', async () => {
    const calls: Array<[string, unknown]> = []
    const v = { ...VIDEO, exported: true, export_name: 'Cleaned VOD.mp4', export_duration: 120 }
    vi.stubGlobal('fetch', server(calls, { ...VIEW, videos: [v] }))
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
    render(<ToastProvider><VodExportView /></ToastProvider>)
    fireEvent.click(await screen.findByRole('button', { name: 'Edit cuts' }))
    const panel = screen.getByTestId('vodx-trim')
    expect(within(panel).getByTestId('vodx-trim-player').getAttribute('src')).toBe('/vod/p1?exported=1&name=Cleaned%20VOD.mp4')
    const a = within(panel).getByLabelText('Start (seconds)'), b = within(panel).getByLabelText('End (seconds)')
    fireEvent.change(a, { target: { value: '10' } }); fireEvent.change(b, { target: { value: '20' } })
    fireEvent.click(within(panel).getByRole('button', { name: 'Add cut' }))
    fireEvent.change(a, { target: { value: '18' } }); fireEvent.change(b, { target: { value: '25' } })
    fireEvent.click(within(panel).getByRole('button', { name: 'Add cut' }))
    expect(within(panel).getAllByRole('button', { name: 'Remove cut' })).toHaveLength(1)
    fireEvent.click(within(panel).getByRole('button', { name: 'Save trimmed VOD' }))
    await waitFor(() => expect(sent(calls, '/api/vodexport/trim')).toEqual({ pid: 'p1', source_name: 'Cleaned VOD.mp4', cuts: [[10, 25]] }))
    pause.mockRestore()
  })

  it('5.23.0: a part that is a segment of its own is not inside anything', async () => {
    const found = { at: 3, heard: 'all', parts: [{ start: 600, end: 4200, name: 'Plays Valorant', on: true, edge: 'screen' }] }
    localStorage.setItem('vc_vodxMark', JSON.stringify({ p1: { a: 100, b: 700 } }))
    vi.stubGlobal('fetch', server([], { ...VIEW, videos: [{ ...VIDEO, found }] }))
    render(<ToastProvider><VodExportView /></ToastProvider>)
    await screen.findByTestId('vodx-send-btn')
    expect(screen.queryByTestId('vodx-inside')).toBeNull()
  })
})
