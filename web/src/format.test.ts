import { describe, expect, it } from 'vitest'
import { sourceWord } from './format'

describe('where a video came from, in one word (Home › Recent, 5.38.0)', () => {
  it('names the site', () => {
    expect(sourceWord('https://www.twitch.tv/videos/2948302565')).toBe('Twitch')
    expect(sourceWord('twitch.tv/videos/1')).toBe('Twitch')
    expect(sourceWord('https://www.youtube.com/watch?v=abc')).toBe('YouTube')
    expect(sourceWord('https://youtu.be/abc')).toBe('YouTube')
    expect(sourceWord('https://x.com/someone/status/1')).toBe('X')
    expect(sourceWord('https://kick.com/video/1')).toBe('Kick')
    expect(sourceWord('https://example.org/clip.mp4')).toBe('Link')
  })

  it('a video on this PC is a File, whatever its name', () => {
    expect(sourceWord('D:\\Exported VODs\\meily stream 12-01-2026.mp4')).toBe('File')
    expect(sourceWord('C:/Users/me/twitch.tv stream.mp4')).toBe('File')
    expect(sourceWord('/home/me/videos/vod.mkv')).toBe('File')
  })
})
