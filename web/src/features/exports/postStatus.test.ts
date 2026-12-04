import { describe, expect, it } from 'vitest'
import { QueueItem } from '../../api/schemas'
import { discordStatus, handoffCell, handoffStatus, postedCells, submission, ytCell } from './postStatus'

const item = (extra: Record<string, unknown>) => QueueItem.parse({ id: 'q1', status: 'done', title: 'Big play', name: 'Big play.mp4', ...extra })

describe('posting', () => {
  it('sends you to your own browser when the TikTok window never opened', () => {
    const s = handoffStatus(item({ handoff: { at: 1, auto: 'failed', step: 'browser', error: "It wouldn't open." } }), undefined)!
    expect(s.more).toContain('finish in TikTok Studio, opening in your browser now')
    expect(handoffStatus(item({ handoff: { at: 1, auto: 'failed', step: 'caption' } }), undefined)!.more).toContain('finish there')
  })

  it("only says Posted when TikTok confirmed it", () => {
    expect(handoffCell(item({})).text).toBe('Not yet')
    expect(handoffCell(item({ handoff: { at: 1 } })).text).toBe('Opened in Studio')
    expect(handoffCell(item({ handoff: { at: 1, auto: 'ready' } })).text).toBe('In Studio, press Post')
    expect(handoffCell(item({ handoff: { at: 1, auto: 'pressed' } })).text).toBe('Post pressed')
    expect(handoffCell(item({ handoff: { at: 1, auto: 'posted' } }))).toMatchObject({ text: 'Posted', tone: 'ok' })
    expect(handoffCell(item({ handoff: { at: 1, auto: 'failed', error: 'No file box' } }))).toMatchObject({ text: 'Upload stopped', tone: 'err', title: 'No file box' })
  })
  it('says where an upload stopped, and how to finish it', () => {
    const s = handoffStatus(item({ handoff: { at: 1, auto: 'failed', step: 'sign-in', error: 'Timed out.' } }), undefined)!
    expect(s.text).toBe('The upload stopped while waiting for you to sign in.')
    expect(s.more).toContain('selected in File Explorer')
    expect(handoffStatus(item({}), 'typing the caption')!.text).toBe('typing the caption')
    expect(handoffStatus(item({}), undefined)).toBeNull()
  })
  it('an upload stopped part way, or lost after Post was pressed, says so (4.45)', () => {
    const stopped = handoffStatus(item({ handoff: { at: 1, auto: 'failed', step: 'stopped', error: 'x' } }), undefined)!
    expect(stopped.text).toBe('The upload was stopped before it finished.')
    const post = handoffStatus(item({ handoff: { at: 1, auto: 'failed', step: 'post', error: 'It may have been posted.' } }), undefined)!
    expect(post.text).toBe('The upload stopped after Clip Radar pressed Post.')
    expect(post.more).toBe('It may have been posted.')
    expect(post.more).not.toContain('drag it in')
  })
  it("the campaign's Discord: sent with what, or why not", () => {
    expect(discordStatus(item({ discord: { at: 1, attached: true } }))!.text).toMatch(/^Sent to Discord .+ with the video\.$/)
    expect(discordStatus(item({ discord: { at: 1, error: 'The webhook was refused.' } }))).toMatchObject({ tone: 'err', text: 'The webhook was refused.' })
  })
  it('a submission is the title, where it was posted (or the file), and the caption', () => {
    expect(submission(item({ post: 'so good #fyp' }), ' https://tiktok.com/@me/video/1 ')).toBe('Big play\nhttps://tiktok.com/@me/video/1\nso good #fyp')
    expect(submission(item({}), '')).toBe('Big play\nBig play.mp4')
  })
})

describe('handed to TikTok\u2019s own schedule (5.13.0)', () => {
  it('says so in the list and the panel', () => {
    const q = { handoff: { at: 1790000000, auto: 'scheduled', for: '2026-12-02T18:30' } } as unknown as QueueItem
    expect(handoffCell(q)).toEqual({ text: 'In TikTok\u2019s schedule', tone: 'ok', title: 'Scheduled in TikTok Studio for 2026-12-02 18:30' })
    expect(handoffStatus(q, undefined)!.text).toContain('your PC can be off')
  })
})

describe('the Posted column says the platform (5.14.0)', () => {
  it('a TikTok clip: its TikTok line, and a YouTube line once sent there as a Short', () => {
    expect(postedCells(item({}))).toEqual([])
    expect(postedCells(item({ handoff: { at: 1, auto: 'posted' } })).map(c => [c.platform, c.text])).toEqual([['tiktok', 'Posted']])
    expect(postedCells(item({ handoff: { at: 1, auto: 'posted' }, yt: { at: 2, auto: 'published' } })).map(c => [c.platform, c.text, c.title]))
      .toEqual([['tiktok', 'Posted', expect.any(String)], ['youtube', 'Posted', 'Published on YouTube as a Short']])
  })
  it("a clip's YouTube edit only ever has a YouTube line", () => {
    expect(postedCells(item({ platform: 'youtube', yt: { at: 2, auto: 'working' } })).map(c => [c.platform, c.text])).toEqual([['youtube', 'Uploading…']])
    expect(postedCells(item({ platform: 'youtube', handoff: { at: 1, auto: 'posted' } }))).toEqual([])
  })
  it('says each YouTube state', () => {
    const y = (yt: Record<string, unknown>) => ytCell(item({ yt: { at: 1, ...yt } }))
    expect(y({ auto: 'scheduled' })?.text).toBe('In YouTube’s schedule')
    expect(y({ auto: 'ready' })?.text).toBe('In Studio, press Publish')
    expect(y({ auto: 'failed', error: 'Lost the window' })).toMatchObject({ text: 'Upload stopped', tone: 'err', title: 'Lost the window' })
    expect(y({})?.text).toBe('Opened in Studio')
    expect(ytCell(item({}))).toBeNull()
  })
})

describe('a line waiting on you is coloured apart (5.34.0)', () => {
  it('press Post or Publish in Studio is todo; posted, uploading and opened are not', () => {
    expect(handoffCell(item({ handoff: { at: 1, auto: 'ready' } })).tone).toBe('todo')
    expect(ytCell(item({ yt: { at: 1, auto: 'ready' } }))?.tone).toBe('todo')
    expect(handoffCell(item({ handoff: { at: 1, auto: 'posted' } })).tone).toBe('ok')
    expect(ytCell(item({ yt: { at: 1, auto: 'working' } }))?.tone).toBe('')
    expect(handoffCell(item({ handoff: { at: 1 } })).tone).toBe('')
  })
  it('the Posted column passes it on', () => {
    expect(postedCells(item({ yt: { at: 1, auto: 'ready' } })).map(c => c.tone)).toEqual(['todo'])
  })
})
