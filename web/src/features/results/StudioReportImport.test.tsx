import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import { fileSaid } from './results'
import { StudioReportImport } from './StudioReportImport'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const ACCOUNTS = [{ key: 'tiktok:A', name: '@me', platform: 'tiktok' }] as Parameters<typeof StudioReportImport>[0]['accounts']
const zip = (name: string, size = 2000) => new File([new Uint8Array(size)], name, { type: 'application/zip' })
const FOUR = ['Overview_2025-12-16_1.zip', 'Content_me.zip', 'Viewers_me.zip', 'Followers_me.zip'].map(n => zip(n))
const file = (name: string, more: object = {}) => ({ name, found: [], days: 0, account_days: 0, posts: 0, audience: [], skipped: [], error: '', same_as: '', ...more })
const RESULT = { found: ['overview', 'content', 'viewers', 'followers', 'gender', 'territories', 'activity'], skipped: [], days: 365,
  account_days: 365, first: '2025-12-16', through: '2026-12-15', posts: 15, matched: 12, added: 2, other: 1, exported: '2026-12-16', last: '2026-12-16',
  files: [file('Overview_2025-12-16_1.zip', { found: ['overview'], days: 365 }), file('Content_me.zip', { found: ['content'], posts: 15 }),
    file('Viewers_me.zip', { found: ['viewers'], account_days: 365 }), file('Followers_me.zip', { found: ['followers', 'gender', 'territories', 'activity'], account_days: 365 })] }

function show(onImported = vi.fn()) {
  render(<ToastProvider><StudioReportImport accounts={ACCOUNTS} onImported={onImported} /></ToastProvider>)
  fireEvent.click(screen.getByText('Import a Studio report'))
  fireEvent.change(screen.getByLabelText(/Report account/), { target: { value: 'tiktok:A' } })
  return onImported
}

describe('Import a Studio report: several files at once (6.9.0)', () => {
  it('each file in words: what it added, why it was refused, or that it was the same file', () => {
    expect(fileSaid(file('o.zip', { found: ['overview'], days: 365 }))).toBe('Overview: 365 days')
    expect(fileSaid(file('c.zip', { found: ['content'], posts: 1 }))).toBe('Content: 1 post')
    expect(fileSaid(file('f.zip', { found: ['followers', 'gender', 'territories', 'activity'], account_days: 365 })))
      .toBe('Followers, Follower gender, Top territories and Follower activity: 365 days')
    expect(fileSaid(file('notes.txt', { error: "Clip Radar doesn't recognise this file." }))).toBe("notes.txt: Clip Radar doesn't recognise this file.")
    expect(fileSaid(file('b.zip', { same_as: 'a.zip' }))).toBe('b.zip: the same file as a.zip, read once')
  })
  it('the four TikTok zips go in one request, and the result lists each', async () => {
    let sent: { account: string; files: Array<{ name: string; content: string }> } | undefined
    vi.stubGlobal('fetch', vi.fn(async (_p: string, init?: RequestInit) => {
      sent = JSON.parse(String(init?.body))
      return new Response(JSON.stringify(RESULT), { status: 200 })
    }))
    const onImported = show()
    fireEvent.change(screen.getByTestId('report-files'), { target: { files: FOUR } })
    expect(within(screen.getByTestId('report-chosen')).getAllByRole('listitem').map(li => li.textContent))
      .toEqual(['Overview_2025-12-16_1.zip 2 KB', 'Content_me.zip 2 KB', 'Viewers_me.zip 2 KB', 'Followers_me.zip 2 KB'])
    fireEvent.click(screen.getByRole('button', { name: 'Import 4 reports' }))
    const doneList = await screen.findByTestId('report-done')
    expect(sent?.account).toBe('tiktok:A')
    expect(sent?.files.map(f => f.name)).toEqual(FOUR.map(f => f.name))
    expect(sent?.files.every(f => f.content.length > 0)).toBe(true)
    expect(within(doneList).getAllByRole('listitem').map(li => li.textContent)).toEqual(['Overview: 365 days', 'Content: 15 posts',
      'Viewers: 365 days', 'Followers, Follower gender, Top territories and Follower activity: 365 days'])
    expect(onImported).toHaveBeenCalledWith('tiktok:A', 'tiktok', '2026-12-16')
    expect(screen.queryByTestId('report-chosen')).toBeNull()
  })
  it('a refused file is listed in the warning colour, and the others still count', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ ...RESULT, files: [RESULT.files[0],
      file('notes.txt', { error: "Clip Radar doesn't recognise this file." })] }), { status: 200 })))
    show()
    fireEvent.change(screen.getByTestId('report-files'), { target: { files: [FOUR[0]!, zip('notes.txt')] } })
    fireEvent.click(screen.getByRole('button', { name: 'Import 2 reports' }))
    const items = within(await screen.findByTestId('report-done')).getAllByRole('listitem')
    expect(items[1]!.className).toBe('warn-tx')
    expect(items[0]!.className).toBe('')
  })
  it('loading: the button says so and the list is busy; error: the server\'s reason, files kept to try again', async () => {
    let answer: (r: Response) => void = () => {}
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(r => { answer = r })))
    show()
    fireEvent.change(screen.getByTestId('report-files'), { target: { files: FOUR } })
    fireEvent.click(screen.getByRole('button', { name: 'Import 4 reports' }))
    expect(await screen.findByRole('button', { name: 'Importing…' })).toBeTruthy()
    await waitFor(() => expect(screen.getByTestId('report-chosen').getAttribute('aria-busy')).toBe('true'))
    answer(new Response(JSON.stringify({ error: 'None of the files could be read: notes.txt: not a report.' }), { status: 400 }))
    expect((await screen.findByRole('alert')).textContent).toBe('None of the files could be read: notes.txt: not a report.')
    expect(within(screen.getByTestId('report-chosen')).getAllByRole('listitem').length).toBe(4)
  })
  it('too many or too big: said before anything is sent', async () => {
    const f = vi.fn()
    vi.stubGlobal('fetch', f)
    show()
    fireEvent.change(screen.getByTestId('report-files'), { target: { files: Array.from({ length: 11 }, (_, i) => zip(`r${i}.zip`)) } })
    expect(screen.getByRole('alert').textContent).toBe('Clip Radar reads up to 10 files at once.')
    expect(within(screen.getByTestId('report-chosen')).getAllByRole('listitem').length).toBe(10)
    fireEvent.change(screen.getByTestId('report-files'), { target: { files: [zip('big.zip', 3 * 1024 * 1024)] } })
    fireEvent.click(screen.getByRole('button', { name: 'Import report' }))
    expect((await screen.findByRole('alert')).textContent).toBe('big.zip is over 2 MB. Choose Studio reports of 2 MB or smaller.')
    expect(f).not.toHaveBeenCalled()
  })
  it('files can be dropped on the form', () => {
    vi.stubGlobal('fetch', vi.fn())
    show()
    const form = screen.getByTestId('report-form')
    fireEvent.dragOver(form, { dataTransfer: { files: FOUR } })
    expect(form.className).toContain('over')
    fireEvent.drop(form, { dataTransfer: { files: FOUR } })
    expect(form.className).not.toContain('over')
    expect(within(screen.getByTestId('report-chosen')).getAllByRole('listitem').length).toBe(4)
  })
})
