import { describe, expect, it } from 'vitest'
import { LiveView } from '../../api/schemas'
import { behindText, liveStatus, readyIn, vodNote } from './live'

const view = (extra: Record<string, unknown>) => LiveView.parse({ id: 's1', ...extra })

describe('live session header', () => {
  it('5.45.0: says nothing about chat once the session is stopped or over', () => {
    for (const status of ['stopped', 'ended', 'error'])
      expect(liveStatus(view({ status, chat_state: 'offline' })).some(b => /Chat/.test(b.text))).toBe(false)
  })
  it('says how chat is doing', () => {
    expect(liveStatus(view({ chat_state: 'offline' }))[0]).toMatchObject({ tone: 'warn', text: expect.stringContaining('Chat not connected') })
    expect(liveStatus(view({ chat_state: 'ok', chat_delay: 4.4, delay_auto: true, delay_sure: true }))[0]!.text).toBe('Chat delay 4 s (worked out)')
  })
  it('shows the last two moments forming, how soon clips are ready, and what was passed on', () => {
    const bits = liveStatus(view({ forming: [{ at: 10, quality: 40 }, { at: 70, quality: 55 }, { at: 130, quality: 61 }],
      latency: { ingest: 2, detect: 1, context: 6, cut: 2.4, total: 76.6 }, skipped: { confidence: 2, repeat: 1 } })).map(b => b.text)
    expect(bits).toEqual(['Moment forming at 1:10 · score 55', 'Moment forming at 2:10 · score 61',
      'In the list about 11 s after it happens, its video about 77 s after', 'Passed on 3'])
  })
  it('5.45.0: without rendering, only when it is in the list', () => {
    expect(liveStatus(view({ latency: { ingest: 2, detect: 1, context: 6, cut: 2 } })).map(b => b.text))
      .toContain('In the list about 11 s after it happens')
  })
  it('counts down to a forming moment reaching the list, by the server clock (5.39.0)', () => {
    const v = view({ now: 1000, forming: [{ at: 70, quality: 55, ready_at: 1023 }] })
    expect(liveStatus(v)[0]!.text).toBe('Moment forming at 1:10 · score 55 · in the list in 23 s')
    expect(liveStatus(v, 1010)[0]!.text).toBe('Moment forming at 1:10 · score 55 · in the list in 13 s')
    expect(liveStatus(v, 1030)[0]!.text).toBe('Moment forming at 1:10 · score 55 · in the list any second')
    expect(readyIn(1100, 1000)).toBe('in the list in 1:40')
  })
  it('makes up no countdown before there is timing to go by', () => {
    expect(liveStatus(view({ now: 1000, forming: [{ at: 70, quality: 55 }] }))[0]!.text).toBe('Moment forming at 1:10 · score 55')
    expect(readyIn(1023, 0)).toBe('')
  })
  it('says how far behind the stream clipping is, or a dash while it cannot tell', () => {
    expect(behindText(view({ behind: 7.6 }))).toBe('8 s')
    expect(behindText(view({ behind: 95 }))).toBe('1:35')
    expect(behindText(view({}))).toBe('–')
  })
  it('says the full stream is being saved, and where it went', () => {
    expect(vodNote(view({ status: 'recording', vod: { state: 'keeping' } }))!.text).toContain('Saving the full stream')
    expect(vodNote(view({ status: 'ended', vod: { state: 'keeping' } }))).toBeNull()
    expect(vodNote(view({ status: 'ended', vod: { state: 'saving' } }))!.text).toBe('Joining the full stream into one video.')
    expect(vodNote(view({ status: 'ended', vod: { state: 'saved', path: 'D:/Clips/x_stream/vod.mp4', title: 'x stream' } })))
      .toEqual({ text: 'Full stream saved: vod.mp4', title: 'D:/Clips/x_stream/vod.mp4', href: '#vod' })
    expect(vodNote(view({ status: 'ended', vod: { state: 'saved', path: 'D:\\Recorded streams\\kyedae stream.mp4' } }))!.text)
      .toBe('Full stream saved: kyedae stream.mp4')
  })
  it('warns when the disk filled up, saving failed or it was never on', () => {
    expect(vodNote(view({ status: 'recording', vod: { state: 'stopped', upto: 3725 } })))
      .toMatchObject({ tone: 'warn', text: 'Disk nearly full: the full stream stopped saving at 1:02:05. Moments are still clipped.' })
    expect(vodNote(view({ status: 'ended', vod: { state: 'failed', note: "Couldn't save the full stream" } }))).toMatchObject({ tone: 'err' })
    expect(vodNote(view({ status: 'recording', vod: { state: 'off', note: 'Not saving the full stream: low disk.' } }))).toMatchObject({ tone: 'warn' })
    expect(vodNote(view({ status: 'recording' }))).toBeNull()
  })
})
