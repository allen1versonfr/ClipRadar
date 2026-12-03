import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import { CancelAnswer } from '../api/schemas'
import { Tip } from './Tip'
import { useToast } from './Toasts'

/** How long the button trusts its own press over a look at the job that says it isn't stopping (an answer to an
 *  earlier look can arrive after Cancel was pressed). */
export const TRUST_PRESS_MS = 3000

export const CANCELLING_TIP = "Stopping what it's doing now. One step that can't be interrupted part-way (a block through " +
  "the song eraser, say) is left to finish on its own, and what it makes is thrown away."

/** Cancel (or Stop) for a job that's running (5.24.0). It says "Cancelling…" the moment it's pressed, and keeps saying
 *  it until the job ends (the screen then stops showing it). Before, the button looked the same after a press until
 *  the job had stopped, so a step that took a minute to stop looked like Cancel did nothing. Every job's Cancel and
 *  Stop on every screen is this button, sent to that job's own id.
 *
 *  job.cancelling is the server's word (the job's public fields, 5.24.0); the press is trusted until the server's
 *  answer, and for TRUST_PRESS_MS after it, so a look at the job from before the press doesn't flip it back. If the
 *  request fails, or the job isn't there any more (Clip Radar restarted), the button comes back. */
export function CancelButton({ job, label = 'Cancel', className = 'btn ghost', onAsked, testId = 'job-cancel' }: {
  job: { id: string; status?: string | undefined; cancelling?: boolean | null | undefined }
  label?: 'Cancel' | 'Stop'
  className?: string
  /** after the server has answered: refresh the screen */
  onAsked?: () => unknown
  testId?: string
}) {
  const toast = useToast()
  const [asked, setAsked] = useState('')          // the job Cancel was pressed for
  const answered = useRef(0)                      // when the server answered that press
  const mine = asked === job.id
  // the server says it isn't stopping, well after it answered: it stopped (or never heard): the button comes back
  useEffect(() => {
    if (mine && job.cancelling === false && answered.current && Date.now() - answered.current > TRUST_PRESS_MS) setAsked('')
  }, [mine, job.cancelling])
  const cancelling = mine || !!job.cancelling
  async function press() {
    setAsked(job.id)
    answered.current = 0
    try {
      const r = await api(CancelAnswer, '/api/cancel', { job: job.id })
      answered.current = Date.now()
      if (!r.job) setAsked('')
    } catch (e) {
      setAsked('')
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
    await onAsked?.()
  }
  if (cancelling) {
    return (
      <Tip text={CANCELLING_TIP} wide>
        <button className={className} disabled aria-busy="true" data-testid={`${testId}-busy`}>
          {label === 'Stop' ? 'Stopping…' : 'Cancelling…'}
        </button>
      </Tip>
    )
  }
  return <button className={className} data-testid={testId} onClick={() => void press()}>{label}</button>
}
