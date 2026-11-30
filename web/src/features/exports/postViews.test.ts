import { describe, expect, it } from 'vitest'
import { QueueItem } from '../../api/schemas'
import { age, fmtCount, linkHint, linkPlatforms, mainPost, viewsCell, viewsNote } from './postViews'

const item = (views: unknown[], platform = 'tiktok') => QueueItem.parse({ id: 'q', status: 'done', platform, views })
const post = (o: Record<string, unknown>) => ({ platform: 'tiktok', link: 'found', url: 'https://www.tiktok.com/@a/video/1', ...o })

describe('Exports › Views', () => {
  it('writes counts the way the sites do', () => {
    expect([fmtCount(0), fmtCount(999), fmtCount(9100), fmtCount(84_200), fmtCount(160_500), fmtCount(999_999),
      fmtCount(6_567_424), fmtCount(null)]).toEqual(['0', '999', '9.1k', '84.2k', '161k', '1M', '6.6M', ''])
  })

  it('says how old a reading is in hours, then days', () => {
    expect([age(1.03), age(5.4), age(23.6), age(26), age(169)]).toEqual(['1 hour', '5 hours', '24 hours', '1 day', '7 days'])
  })

  it('says why there is no number yet', () => {
    expect(viewsNote(post({ link: 'needed' }) as never)).toEqual({ text: 'Link needed', tone: 'warn' })
    expect(viewsNote(post({ state: 'waiting', views: null, next: 1790003600 }) as never).text).toMatch(/^First check at /)
    expect(viewsNote(post({ state: 'public_wait' }) as never).text).toBe('Not public yet')
    expect(viewsNote(post({ state: 'unreadable', views: 40 }) as never)).toEqual({ text: "Couldn't read", tone: 'warn' })
    expect(viewsNote(post({ state: 'gone', views: 2200 }) as never).text).toBe('Post gone')
    expect(viewsNote(post({ state: 'collecting', views: 22400, age_h: 50, milestone: '1d' }) as never).text).toBe('2 days so far')
    expect(viewsNote(post({ state: 'done', views: 84200, age_h: 168.1, milestone: '7d' }) as never).text).toBe('7 days')
  })

  it("shows the clip's own platform first, and both in the hover", () => {
    const q = item([post({ platform: 'youtube', views: 31000, state: 'collecting', milestone: '3d', age_h: 72 }),
      post({ views: 84200, state: 'done', milestone: '7d', age_h: 168 })])
    expect(mainPost(q)?.platform).toBe('tiktok')
    expect(viewsCell(q)).toEqual({ views: '84.2k', note: '7 days', tone: '', title: 'TikTok: 84,200 views · YouTube: 31,000 views' })
  })

  it('shows nothing for a clip that was never posted, or that you said you did not post', () => {
    expect(viewsCell(item([]))).toBeNull()
    expect(viewsCell(item([post({ link: 'dismissed' })]))).toBeNull()
  })

  it('says where a link came from', () => {
    expect(linkHint(post({ how: 'studio' }) as never, 'tiktok')).toBe('Found by Clip Radar after TikTok said it was posted.')
    expect(linkHint(post({ how: 'youtube_dialog' }) as never, 'youtube')).toBe('Read from YouTube Studio while uploading.')
    expect(linkHint(post({ how: 'pasted' }) as never, 'tiktok')).toBe('Pasted by you.')
    expect(linkHint(undefined, 'tiktok')).toMatch(/Share › Copy link/)
  })

  it('offers a Shorts box for a TikTok clip, and only YouTube for a YouTube edit', () => {
    expect(linkPlatforms(item([])).map(p => p.label)).toEqual(['TikTok', 'YouTube Shorts'])
    expect(linkPlatforms(item([], 'youtube')).map(p => p.label)).toEqual(['YouTube'])
  })
})
