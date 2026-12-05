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
