import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConfirmProvider } from '../../components/Confirm'
import { ToastProvider } from '../../components/Toasts'
import { AlreadyPosted, type PostedState } from './AlreadyPosted'
import { ExportsView } from './ExportsView'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const WARN = 'Posted on this account on 3 Dec, 41k views'
const NOTE = 'Posted on YouTube on 2 Dec, 2.1k views'
const done = (tiktok: object, shorts: object = {}): PostedState => ({ state: 'done', data: {
  tiktok: { text: '', note_text: '', warn: 0, note: 0, this_clip: false, ...tiktok }, shorts: { text: '', note_text: '', warn: 0, note: 0, this_clip: false, ...shorts } } })

describe('Already posted (6.7.2)', () => {
  it('warns about the same account, in the warning colour, with why on hover', () => {
    render(<AlreadyPosted st={done({ text: WARN, warn: 1 })} platform="tiktok" />)
    const w = screen.getByTestId('posted-tiktok-warn')
    expect(w.textContent).toContain(WARN)
    expect(w.className).toContain('warn-tx')
    const help = within(w).getByLabelText('What this does')
    expect(document.getElementById(help.getAttribute('aria-describedby')!)!.textContent).toMatch(/never stops you posting/)
  })
  it('this very clip posted already: said plainly, not as a warning', () => {
    render(<AlreadyPosted st={done({ text: WARN, warn: 1, this_clip: true })} platform="tiktok" />)
    expect(screen.getByTestId('posted-tiktok-own').textContent).toBe(WARN)
    expect(screen.getByTestId('posted-tiktok-own').className).not.toContain('warn-tx')
    expect(screen.queryByTestId('posted-tiktok-warn')).toBeNull()
  })
  it('another account or platform is a quiet note, not a warning', () => {
    render(<AlreadyPosted st={done({ note_text: NOTE, note: 1 })} platform="tiktok" />)
    expect(screen.getByTestId('posted-tiktok-note').textContent).toBe(NOTE)
    expect(screen.getByTestId('posted-tiktok-note').className).not.toContain('warn-tx')
    expect(screen.queryByTestId('posted-tiktok-warn')).toBeNull()
  })
  it('empty: says nothing when the moment was never posted', () => {
    const { container } = render(<AlreadyPosted st={done({})} platform="tiktok" />)
    expect(container.textContent).toBe('')
  })
  it('loading: a quiet line while it looks', () => {
    render(<AlreadyPosted st={{ state: 'loading' }} platform="shorts" />)
    const l = screen.getByTestId('posted-shorts-loading')
    expect(l.textContent).toBe('Checking your past posts…')
    expect(l.getAttribute('aria-busy')).toBe('true')
  })
  it("error: says it couldn't check, without blocking anything", () => {
    render(<AlreadyPosted st={{ state: 'error', error: "Clip Radar isn't running." }} platform="tiktok" />)
    expect(screen.getByTestId('posted-tiktok-error').textContent).toBe("Couldn't check your past posts: Clip Radar isn't running.")
    expect(screen.getByTestId('posted-tiktok-error').getAttribute('role')).toBeNull()       // not an alert: nothing failed that you did
  })
})

const ITEM = { id: 'd1', status: 'done', stage: 'done', platform: 'tiktok', title: 'Chat lost it', duration: 31, name: 'Chat lost it.mp4',
  url: '/export/d1', history: [] }
const SCHED = { rules: { agreed: 1, paused: false, keep_awake: true, missed: 'respread', discord: '',
  platforms: { tiktok: { on: true, times: ['18:30'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 3, gap_min: 120 },
               shorts: { on: true, times: ['19:00'], days: [0, 1, 2, 3, 4, 5, 6], per_day: 2, gap_min: 60 } } },
  posts: [], now: Date.now() / 1000, free: { tiktok: [Date.now() / 1000 + 3600], shorts: [Date.now() / 1000 + 7200] }, missed: null,
  needs_you: 0, paused: false, available: true, events: [], labels: {}, autostart: { can: false, on: false } }

function server(posted: (path: string) => Response) {
  return vi.fn(async (path: string) => {
    if (path.startsWith('/api/posted-before')) return posted(path)
    const body = path === '/api/queue' ? { items: [ITEM], eta: null } : path.startsWith('/api/schedule') ? SCHED
      : path === '/api/studio' ? { available: true, press_post: false } : { ok: true }
    return new Response(JSON.stringify(body), { status: 200 })
  })
}
const show = () => render(<ConfirmProvider><ToastProvider><ExportsView /></ToastProvider></ConfirmProvider>)

describe('Exports: already posted (6.7.2)', () => {
  it('asks for the selected clip and shows the warning above TikTok, the note above Shorts, and in Schedule', async () => {
    const asked: string[] = []
    vi.stubGlobal('fetch', server(path => {
      asked.push(path)
      return new Response(JSON.stringify({ tiktok: { text: WARN, note_text: '', warn: 1, note: 0 },
                                           shorts: { text: '', note_text: 'Posted on TikTok on 3 Dec, 41k views', warn: 0, note: 1 } }), { status: 200 })
    }))
    show()
    fireEvent.click(await screen.findByTestId('export-row'))
    const tt = await screen.findByTestId('posted-tiktok-warn')
    expect(tt.textContent).toContain(WARN)
    expect(within(screen.getByTestId('ex-col-tiktok')).getByTestId('posted-tiktok-warn')).toBe(tt)
    expect(within(screen.getByTestId('ex-col-youtube')).getByTestId('posted-shorts-note').textContent).toBe('Posted on TikTok on 3 Dec, 41k views')
    expect(asked[0]).toBe('/api/posted-before?item=d1')
    // TikTok is picked in Schedule: warned there too, and the button says it schedules anyway (never blocked)
    await waitFor(() => expect(screen.getByTestId('sched-posted').textContent).toBe(`TikTok: ${WARN}`))
    expect(screen.getByTestId('sched-add').textContent).toBe('Schedule anyway')
    expect((screen.getByTestId('sched-add') as HTMLButtonElement).disabled).toBe(false)
  })
  it('a clip never posted: no warning, and Schedule as usual', async () => {
    vi.stubGlobal('fetch', server(() => new Response(JSON.stringify({ tiktok: { text: '', note_text: '' }, shorts: { text: '', note_text: '' } }), { status: 200 })))
    show()
    fireEvent.click(await screen.findByTestId('export-row'))
    await waitFor(() => expect(screen.queryByTestId('posted-tiktok-loading')).toBeNull())
    expect(screen.queryByTestId('posted-tiktok')).toBeNull()
    await waitFor(() => expect(screen.getByTestId('sched-add').textContent).toBe('Schedule'))
  })
  it("the check failing says so quietly, and the post buttons stay", async () => {
    vi.stubGlobal('fetch', server(() => new Response(JSON.stringify({ error: "That clip isn't in Exports any more." }), { status: 404 })))
    show()
    fireEvent.click(await screen.findByTestId('export-row'))
    expect((await screen.findByTestId('posted-tiktok-error')).textContent).toContain("That clip isn't in Exports any more.")
    expect(screen.getByTestId('tt-auto')).toBeTruthy()
  })
})

describe("The streamer's permission (6.9.0)", () => {
  const perm = (level: string, text: string, more: object = {}) => done({ permission: { level, text, credit: '', streamer: 'jason', ...more } })
  it('declined or no agreement covering it: a warning, in the warning colour, linking to their page, with why on hover', () => {
    render(<AlreadyPosted st={perm('warn', 'You marked jason as declined.')} platform="tiktok" />)
    const w = screen.getByTestId('perm-tiktok-warn')
    expect(w.textContent).toContain('You marked jason as declined.')
    expect(w.className).toContain('warn-tx')
    expect(within(w).getByRole('link', { name: 'Streamer page' }).getAttribute('href')).toBe('#streamers/jason')
    const help = within(w).getByLabelText('What this does')
    expect(document.getElementById(help.getAttribute('aria-describedby')!)!.textContent).toMatch(/holds it under Needs you/)
  })
  it('no agreement on file: a quiet note', () => {
    render(<AlreadyPosted st={done({}, { permission: { level: 'note', text: 'No agreement with jason on file.', credit: '', streamer: 'jason' } })} platform="shorts" />)
    expect(screen.getByTestId('perm-shorts-note').className).not.toContain('warn-tx')
    expect(screen.queryByTestId('perm-shorts-warn')).toBeNull()
  })
  it('an agreement in force: the credit text the caption gets, and nothing when there is none', () => {
    render(<AlreadyPosted st={perm('ok', '', { credit: 'Clip of @jason' })} platform="tiktok" />)
    expect(screen.getByTestId('perm-tiktok-credit').textContent).toBe("Added to the caption when it's posted: Clip of @jason")
    cleanup()
    const { container } = render(<AlreadyPosted st={perm('ok', '')} platform="tiktok" />)
    expect(container.textContent).toBe('')
  })
  it('shown with the already-posted warning too', () => {
    render(<AlreadyPosted st={done({ text: WARN, warn: 1, permission: { level: 'warn', text: 'You marked jason as declined.', credit: '', streamer: 'jason' } })} platform="tiktok" />)
    expect(screen.getByTestId('posted-tiktok-warn')).toBeTruthy()
    expect(screen.getByTestId('perm-tiktok-warn')).toBeTruthy()
  })
  it('in the Exports schedule box: the warning above the button, which says Schedule anyway', async () => {
    vi.stubGlobal('fetch', server(() => new Response(JSON.stringify({ tiktok: { text: '', note_text: '',
      permission: { level: 'warn', text: 'You marked jason as declined.', credit: '', streamer: 'jason' } }, shorts: { text: '', note_text: '' } }), { status: 200 })))
    show()
    fireEvent.click(await screen.findByTestId('export-row'))
    await waitFor(() => expect(screen.getByTestId('sched-perm').textContent).toBe('TikTok: You marked jason as declined.'))
    expect(screen.getByTestId('sched-add').textContent).toBe('Schedule anyway')
  })
})
