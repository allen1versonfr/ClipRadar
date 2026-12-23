import { describe, expect, it } from 'vitest'
import { Clip } from '../../api/schemas'
import { renderOpts } from '../../prefs'
import { editLine } from './captions'
import { captionAt, chunksFor } from './draw'
import { push, snapOf } from './edit'
import { keepBody, snapshot } from './model'
import { passed, withCue } from './sounds'
import { peopleIn, setLineWho, swapMain, tagWords } from './speakers'

const w = (start: number, word: string) => ({ start, end: start + 0.3, word })
const clip = Clip.parse({ id: 1, pid: 'p', start: 10, end: 30, listened: true, words: [w(10, 'you'), w(10.3, 'did'), w(10.6, 'not'), w(10.9, 'see')] })
const on = { ...renderOpts(), speakers: true, caption_color: '#ffe600' }

describe('6.28.0: sound effects', () => {
  it('are added, changed and removed in order', () => {
    const a = withCue(withCue([], null, { t: 9, s: 'boom' }), null, { t: 2.004, s: 'ding' })
    expect(a).toEqual([{ t: 2, s: 'ding' }, { t: 9, s: 'boom' }])
    expect(withCue(a, 1, { t: 1, s: 'pop' })).toEqual([{ t: 1, s: 'pop' }, { t: 2, s: 'ding' }])
    expect(withCue(a, 0, null)).toEqual([{ t: 9, s: 'boom' }])
  })
  it('play once as the video passes them, not on a jump', () => {
    const c = [{ t: 5, s: 'boom' }]
    expect(passed(c, 4.98, 5.0)).toHaveLength(1)
    expect(passed(c, 5.0, 5.02)).toHaveLength(0)
    expect(passed(c, 1, 8)).toHaveLength(0)
    expect(passed(c, 8, 4)).toHaveLength(0)
  })
  it('are saved, sent with Keep, and can be undone', () => {
    const own = { ...clip, sfx: [{ t: 12, s: 'boom' }] }
    expect(snapshot(own).sfx).toEqual(own.sfx)
    expect(snapshot(clip).sfx).toBeNull()
    expect(snapshot({ ...clip, sfx: [] }).sfx).toEqual([])            // all taken off isn't the same as never touched
    expect((keepBody(own, '', on).clip as { sfx: unknown }).sfx).toEqual(own.sfx)
    expect(push({ undo: [], redo: [] }, 'k', 'sound added', snapOf(clip), snapOf(own)).undo).toHaveLength(1)
  })
})

describe('6.28.0: a colour for each person', () => {
  const said = { ...clip, words: tagWords(clip.words, [[10, 10.6, 0], [10.6, 11.2, 1]]) }
  it('two people are never in one caption, and the second is in their colour', () => {
    expect(chunksFor(said, on).map(r => r.words.length)).toEqual([2, 2])
    expect(captionAt(said, 10.1, on, {})!.theirs).toBeUndefined()
    expect(captionAt(said, 10.7, on, {})!.theirs).toBe('#4fd1ff')
    expect(peopleIn(said)).toEqual([0, 1])
  })
  it('switched off: the captions are as they were', () => {
    const off = { ...on, speakers: false }
    expect(chunksFor(said, off).map(r => r.words.length)).toEqual(chunksFor(clip, off).map(r => r.words.length))
    expect(captionAt(said, 10.7, off, {})!.theirs).toBeUndefined()
  })
  it('a line you give someone stays theirs; the ones worked out are never saved as yours', () => {
    const mine = { ...said, ...setLineWho(said, 0, 2, on)! }
    expect(tagWords(mine.words, [[10, 12, 1]]).map(x => x.sp)).toEqual([2, 2, 1, 1])
    expect((snapshot(mine) as { words_edit: Array<{ sp?: number }> }).words_edit.map(x => x.sp)).toEqual([2, 2, undefined, undefined])
    expect((keepBody(mine, '', on).clip as { words: Array<{ sp?: number; auto?: boolean }> }).words.map(x => [x.sp, x.auto])).toEqual([[2, undefined], [2, undefined], [undefined, undefined], [undefined, undefined]])
    const more = { ...mine, ...editLine(mine, 0, 'you really did', on)! }
    expect(tagWords(more.words, [[10, 12, 1]]).map(x => x.sp)).toEqual([2, 2, 2, 1, 1])
    expect(swapMain(mine.words, 2).map(x => x.sp)).toEqual([0, 0, 1, 1])
  })
})
