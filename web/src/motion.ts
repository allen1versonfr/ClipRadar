import { type Transition, useReducedMotion } from 'motion/react'

/** How things move (6.42.0, DESIGN.md › Dials, MOTION 2). Fluent 2's curves (@fluentui/tokens), with its times held to the
 *  120-180 ms the design allows: what arrives slows into place, what leaves speeds away, what moves eases at both ends.
 *  Only ever in answer to something: a click, a key, a clip moving on. Nothing here runs on its own. */
type Bezier = [number, number, number, number]
const DECELERATE: Bezier = [0, 0, 0, 1]             // curveDecelerateMid
const ACCELERATE: Bezier = [1, 0, 1, 1]             // curveAccelerateMid
const EASY_EASE: Bezier = [0.33, 0, 0.67, 1]        // curveEasyEase

export interface Timings { enter: Transition; leave: Transition; move: Transition }

const TIMINGS: Timings = {
  enter: { duration: 0.15, ease: DECELERATE },
  leave: { duration: 0.12, ease: ACCELERATE },
  move: { duration: 0.18, ease: EASY_EASE },
}
const INSTANT: Timings = { enter: { duration: 0 }, leave: { duration: 0 }, move: { duration: 0 } }

/** The timings, or none at all while "Show animations" is off in Windows (reduce motion): then things just appear and go. */
export function useTimings(): Timings {
  return useReducedMotion() ? INSTANT : TIMINGS
}
