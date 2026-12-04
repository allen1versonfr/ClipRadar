import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { fill } from '../format'
import { SrcStrip } from './SrcStrip'

describe('where in the video a clip came from (5.35.0)', () => {
  it('puts the tick at its place in the video, and says it in words', () => {
    render(<SrcStrip at={1800} len={7200} />)
    const strip = screen.getByTestId('src-strip')
    expect(strip.getAttribute('aria-label')).toBe('At 30:00 of 2:00:00')
    expect((strip.firstChild as HTMLElement).style.left).toBe('25%')
  })
  it('shows nothing when the length is unknown, instead of a guess', () => {
    const { container } = render(<><SrcStrip at={30} len={undefined} /><SrcStrip at={undefined} len={600} /><SrcStrip at={30} len={0} /></>)
    expect(container.querySelector('[data-testid=src-strip]')).toBeNull()
  })
  it('a clip past the end stays on the strip', () => {
    const { container } = render(<SrcStrip at={900} len={600} />)
    expect((container.querySelector('[data-testid=src-strip] i') as HTMLElement).style.left).toBe('100%')
  })
})

describe('a progress bar stretches instead of resizing (5.35.0)', () => {
  it('turns 0..1 into a stretch, kept within the bar', () => {
    expect(fill(0.5)).toEqual({ transform: 'scaleX(0.5)' })
    expect(fill(1.7)).toEqual({ transform: 'scaleX(1)' })
    expect(fill(-1)).toEqual({ transform: 'scaleX(0)' })
    expect(fill(Number.NaN)).toEqual({ transform: 'scaleX(0)' })
  })
})
