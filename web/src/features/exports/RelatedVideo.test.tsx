import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { QueueItem } from '../../api/schemas'
import { keepTyped } from './Posting'
import { RelatedVideo } from './RelatedVideo'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const OPTIONS = [{ id: 'segmentCCCC', title: 'Plays League', kind: 'segment' }, { id: 'fullvodAAAA', title: 'Friday stream', kind: 'vod' }]
const item = (yt?: object) => QueueItem.parse({ id: 'd1', status: 'done', title: 'Chat lost it', yt })
function serve(view: object, status = 200) {
  const posts: unknown[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') { posts.push(JSON.parse(String(init.body))); return new Response('{"ok":true}') }
    expect(String(url)).toContain('/api/related?item=d1')
    return new Response(JSON.stringify(view), { status })
  }))
  return posts
}
const show = (yt?: object) => render(<RelatedVideo q={item(yt)} onChanged={async () => {}} />)
const box = () => screen.getByLabelText<HTMLSelectElement>('Related video')

describe('Related video (6.69.0)', () => {
  it('has the match filled in, and keeps another pick or None', async () => {
    const posts = serve({ short: true, match: 'segmentCCCC', related: 'segmentCCCC', options: OPTIONS })
    show()
    await waitFor(() => expect(box().value).toBe('segmentCCCC'))
    expect(box().selectedOptions[0]!.textContent).toBe('Segment: Plays League (match)')
    fireEvent.change(box(), { target: { value: 'fullvodAAAA' } })
    await keepTyped()
    fireEvent.change(box(), { target: { value: '' } })
    await keepTyped()
    expect(box().value).toBe('')
    expect(posts).toEqual([{ item: 'd1', related: 'fullvodAAAA' }, { item: 'd1', related: '' }])
  })
  it('says so when no long video is up, and explains itself on hover', async () => {
    serve({ short: true, match: '', related: '', options: [] })
    show()
    await screen.findByText(/haven’t uploaded a long video/)
    expect(document.getElementById(screen.getByLabelText('What this does').getAttribute('aria-describedby')!)!.textContent).toMatch(/advanced features/)
  })
  it('can’t be changed once the Short is up, and says what YouTube didn’t take', async () => {
    serve({ short: true, match: '', related: '', options: OPTIONS })
    show({ auto: 'published', related_note: 'YouTube Studio didn’t show Related video' })
    await screen.findByText('Full VOD: Friday stream')
    expect(box().disabled).toBe(true)
    expect(screen.getByTestId('related-note').textContent).toMatch(/didn’t show/)
  })
  it('isn’t there for a clip that isn’t a Short; a failed look-up is said', async () => {
    serve({ short: false, match: '', related: '', options: [] })
    const { container } = show()
    await waitFor(() => expect(container.textContent).toBe(''))
    cleanup()
    serve({ error: 'Gone.' }, 404)
    show()
    expect((await screen.findByRole('alert')).textContent).toContain('Couldn’t look up')
  })
})
