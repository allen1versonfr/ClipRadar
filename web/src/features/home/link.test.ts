import { describe, expect, it } from 'vitest'
import { linkKind } from './link'

describe('linkKind (Home, 6.21.0)', () => {
  it.each([
    ['https://www.twitch.tv/nova', 'live'], ['twitch.tv/nova', 'live'], ['https://m.twitch.tv/nova/?x=1', 'live'],
    ['https://www.youtube.com/@nova/live', 'live'],
    ['https://www.twitch.tv/videos/42', 'vod'], ['https://www.twitch.tv/nova/clip/Abc', 'vod'], ['https://clips.twitch.tv/Abc', 'vod'],
    ['https://www.youtube.com/watch?v=abc', 'vod'], ['https://www.youtube.com/live/abc', 'vod'], ['https://youtu.be/abc', 'vod'],
    ['https://x.com/a/status/1', 'vod'], ['D:\\Videos\\stream.mp4', 'vod'], ['"D:\\Videos\\stream.mp4"', 'vod'], ['/home/a/b.mp4', 'vod'],
    ['', ''], ['twit', ''], ['https://www.twitch.tv/', ''],
  ])('%s is %s', (link, kind) => expect(linkKind(link)).toBe(kind))
})
