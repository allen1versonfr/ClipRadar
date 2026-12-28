import { cleanup, render } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { type Timings, useTimings } from './motion'

// "Show animations" off in Windows, before Motion first looks (it reads the setting once)
vi.hoisted(() => {
  window.matchMedia = ((q: string) => ({ matches: q.includes('reduced-motion'), media: q, onchange: null, addEventListener() {}, removeEventListener() {},
    addListener() {}, removeListener() {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia
})
afterEach(cleanup)

it('nothing moves or fades with reduce motion on in Windows (6.43.0)', () => {
  let got: Timings | undefined
  function Probe() { got = useTimings(); return null }
  render(<Probe />)
  expect([got!.enter, got!.leave, got!.move].map(t => (t as { duration?: number }).duration)).toEqual([0, 0, 0])
})
