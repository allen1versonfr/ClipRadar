import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MinScoreSelect, SCORE_STEPS, snapScore } from './ScoreSelect'

afterEach(cleanup)

describe('score lists (5.30.0)', () => {
  it('go from 50 to 90 in fives', () => {
    expect([...SCORE_STEPS]).toEqual([50, 55, 60, 65, 70, 75, 80, 85, 90])
  })

  it('show an older saved value (40, 95) as the nearest step, like the server', () => {
    expect([0, 40, 50, 62, 63, 75, 95, '60', null, undefined].map(v => snapScore(v as number))).toEqual([0, 50, 50, 60, 65, 75, 90, 60, 0, 0])
  })

  it('the lowest score list offers Any, then every step, and says what it does on hover', () => {
    const onChange = vi.fn()
    render(<MinScoreSelect label="Lowest score" value={40} onChange={onChange} />)
    const box = screen.getByRole('combobox', { name: 'Lowest score' }) as HTMLSelectElement
    expect([...box.options].map(o => o.value)).toEqual(['0', '50', '55', '60', '65', '70', '75', '80', '85', '90'])
    expect(box.value).toBe('50')
    expect(box.getAttribute('aria-describedby')).toBeTruthy()
    fireEvent.change(box, { target: { value: '85' } })
    expect(onChange).toHaveBeenCalledWith(85)
  })

  it('every score list in the app uses the shared steps (none of its own)', () => {
    const src = (p: string) => readFileSync(join(__dirname, '..', p), 'utf-8')
    for (const p of ['features/home/LiveCard.tsx', 'features/home/TargetsCard.tsx', 'features/review/LiveHead.tsx']) expect(src(p), p).toContain('<MinScoreSelect')
    expect(src('features/review/ReviewView.tsx')).toContain('SCORE_STEPS.map(n => <option')
  })
})
