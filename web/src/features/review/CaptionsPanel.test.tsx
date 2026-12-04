import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Clip } from '../../api/schemas'
import { RENDER_DEFAULTS, type RenderOpts } from '../../prefs'
import { CaptionsPanel } from './CaptionsPanel'

afterEach(cleanup)

const words = [{ start: 11, end: 11.4, word: 'oh' }, { start: 11.4, end: 11.9, word: 'shit' }]
const flag = (o: object) => ({ fp: 'f1', source: 'speech', cat: 'profanity', label: 'Swearing', text: 's***', start: 1.4, end: 1.9, ...o })
const clip = (f: object, state = 'todo') => Clip.parse({ id: 1, pid: 'p', start: 10, end: 20, words, state, listened: true,
  safety: { flags: [flag(f)], open: 1, status: 'needs_review' } })
const opts = { ...RENDER_DEFAULTS, captions: true } as RenderOpts
const show = (c: Clip, onFix = vi.fn(), onUndoFix = vi.fn()) => {
  render(<CaptionsPanel clip={c} opts={opts} whisper now={0} onEdit={() => {}} onAdd={() => {}} onReset={() => {}} onSeek={() => {}}
                        onFix={onFix} onUndoFix={onUndoFix} />)
  return { onFix, onUndoFix }
}

describe('Review › Captions: a flagged word can be muted from its line (5.31.0)', () => {
  it('offers Mute and Bleep on the flagged line, each explained on hover', () => {
    const { onFix } = show(clip({ status: 'open', fixes: ['mute', 'bleep', 'cut_end'] }))
    const mute = screen.getByTestId('cap-mute')
    expect(mute.getAttribute('title')).toMatch(/undo/)
    fireEvent.click(mute)
    expect(onFix).toHaveBeenCalledWith('f1', 'mute')
    fireEvent.click(screen.getByTestId('cap-bleep'))
    expect(onFix).toHaveBeenCalledWith('f1', 'bleep')
  })
  it('a flag left as it is can still be muted', () => {
    show(clip({ status: 'accepted', fixes: ['mute', 'bleep'] }))
    expect(screen.getByTestId('cap-mute')).toBeTruthy()
  })
  it('a muted word says so and can be undone', () => {
    const { onUndoFix } = show(clip({ status: 'corrected', fixed: 'mute', fix_id: 'x9', fixes: [] }))
    expect(screen.queryByTestId('cap-mute')).toBeNull()
    fireEvent.click(screen.getByTestId('cap-unmute'))
    expect(onUndoFix).toHaveBeenCalledWith('x9')
  })
  it('nothing to change on a clip already in the render queue', () => {
    show(clip({ status: 'open', fixes: ['mute', 'bleep'] }, 'kept'))
    expect(screen.queryByTestId('cap-mute')).toBeNull()
  })
})
