import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { Clip } from '../../api/schemas'
import { ContentCheck } from './ContentCheck'

afterEach(cleanup)

const flag = (o: object) => ({ fp: 'f1', source: 'title', cat: 'profanity', label: 'Swearing', text: 'F***', severity: 2,
  status: 'open', fixes: ['mask_title'], ...o })
const clip = (f: object) => Clip.parse({ id: 1, pid: 'p', start: 10, end: 30, listened: true,
  safety: { level: 'medium', flags: [flag(f)], open: 1, status: 'needs_review' } })
const show = (c: Clip) => render(<ContentCheck clip={c} safety={{ enabled: true, auto: true, notify: 'now' }} flaggedTab={false}
  proposal={null} onAct={() => {}} onPropose={() => {}} onPreview={() => {}} onCancel={() => {}} onApply={() => {}}
  onSeek={() => {}} onEdit={() => {}} onRemove={() => {}} />)

describe('content check flags (5.37.0)', () => {
  it('says what TikTok and YouTube would do, with why on hover or focus', () => {
    show(clip({ platforms: { youtube: 'no_ads', note: 'stronger swearing in the title' } }))
    const line = screen.getByTestId('cc-platforms')
    expect(line.textContent).toBe('YouTube: no ads (stronger swearing in the title)')
    fireEvent.focus(line)
    expect(line.getAttribute('aria-describedby')).toBeTruthy()
  })

  it('shows nothing extra when neither platform names it, or the clip was checked before 5.37.0', () => {
    show(clip({ platforms: {} }))
    expect(screen.queryByTestId('cc-platforms')).toBeNull()
    cleanup()
    show(clip({}))
    expect(screen.queryByTestId('cc-platforms')).toBeNull()
  })
})

describe('one state at a time', () => {
  const edited = (o: object) => Clip.parse({ id: 1, pid: 'p', start: 10, end: 30, listened: true, check: { excluded: false, fixes: [], stale: true }, ...o })

  it('a clip edited before its check is only Not checked', () => {
    show(edited({}))
    expect(screen.getByTestId('cc-status').textContent).toBe('Not checked')
    expect(screen.queryByText('The clip changed since it was checked.')).toBeNull()
    expect(screen.getAllByRole('button', { name: /^Check/ })).toHaveLength(1)
  })

  it('a clip edited after its check still says so', () => {
    show(edited({ safety: { level: 'none', flags: [], open: 0, status: 'clean' } }))
    expect(screen.getByTestId('cc-status').textContent).toBe('Nothing flagged · changed since')
    expect(screen.getByRole('button', { name: 'Check again' })).toBeTruthy()
  })
})

describe('Mute all and Bleep all (5.42.0)', () => {
  const spoken = (fp: string, start: number) => ({ fp, source: 'speech', cat: 'profanity', label: 'Swearing', text: 's***',
    severity: 1, status: 'open', fixes: ['mute', 'bleep', 'cut_end'], start })
  const withFlags = (...flags: object[]) => Clip.parse({ id: 1, pid: 'p', start: 10, end: 30, listened: true,
    safety: { level: 'low', flags, open: flags.length, status: 'needs_review' } })

  it("isn't offered for one flag, whose own Mute it and Bleep it do the same", () => {
    show(withFlags(spoken('a', 7)))
    expect(screen.queryByTestId('cc-mute-all')).toBeNull()
    expect(screen.queryByTestId('cc-bleep-all')).toBeNull()
    expect(screen.getAllByRole('button', { name: 'Mute it' })).toHaveLength(1)
  })

  it('says how many it fixes when there are two or more', () => {
    show(withFlags(spoken('a', 7), spoken('b', 12)))
    expect(screen.getByTestId('cc-mute-all').textContent).toBe('Mute all 2')
    expect(screen.getByTestId('cc-bleep-all').textContent).toBe('Bleep all 2')
  })
})
