import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { CompilationPlan, JobStarted, Ok } from '../../api/schemas'
import { CancelButton } from '../../components/CancelButton'
import { Seg } from '../../components/Seg'
import { useToast } from '../../components/Toasts'
import { useJob } from '../../hooks/useJob'
import { useLoad } from './useLoad'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const ORDERS: Array<[string, string, string]> = [
  ['oldest', 'Oldest first', 'In the order they happened: good for a running joke or a story.'],
  ['newest', 'Newest first', 'The latest stream first.'],
  ['best', 'Best first', 'By Clip Radar’s score out of 100, the highest first.'],
]
const SHAPES: Array<[string, string, string]> = [
  ['', 'Auto', 'The shape most of the clips have.'],
  ['vertical', 'Vertical', '1080 × 1920, for TikTok and Shorts. Horizontal clips get bars above and below.'],
  ['horizontal', 'Horizontal', '1920 × 1080, for a YouTube video. Vertical clips get bars at the sides.'],
]

/** 6.15.0: the bar at the top of History while you pick clips for a compilation, and its progress (compilation.py). */
export function CompilationBar({ picked, onClear, onClose }: { picked: number[]; onClear: () => void; onClose: () => void }) {
  const [name, setName] = useState('')
  const [order, setOrder] = useState('oldest')
  const [shape, setShape] = useState('')
  const [jobId, setJobId] = useState<string>()
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const { job, running } = useJob(jobId)
  const key = picked.join(',')
  const plan = useLoad(() => api(CompilationPlan, '/api/compilation/plan', { moments: picked, order }), `${key}|${order}`, picked.length > 0)
  const ready = picked.length ? plan.data?.clips.length ?? 0 : 0
  const missing = picked.length ? plan.data?.missing ?? [] : []
  const made = job?.status === 'done' ? job.result as { name?: string; folder?: string; clips?: number } | null : null
  useEffect(() => { if (job?.status === 'error') toast(job.error || 'The compilation couldn’t be made.', 'err') }, [job?.status, job?.error, toast])
  async function make() {
    setBusy(true)
    try {
      setJobId((await api(JobStarted, '/api/compilation', { moments: picked, name, order, shape })).job)
    } catch (e) {
      toast(err(e), 'err')
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="hs-analytics" aria-label="Make a compilation" data-testid="compilation-bar">
      <p className="hs-lead">Tick the clips you want, then join them into one video. You can search and filter in between: your ticks stay.</p>
      <div className="row wrap">
        <input className="input" value={name} onChange={e => setName(e.target.value)} maxLength={80} placeholder="Best of December"
               aria-label="Compilation name" data-testid="compilation-name" />
        <Seg label="Order" value={order} options={ORDERS} onChange={setOrder} />
        <Seg label="Shape" value={shape} options={SHAPES} onChange={setShape} />
      </div>
      <div className="row wrap">
        <span role="status" data-testid="compilation-count">{ready} clip{ready === 1 ? '' : 's'} picked
          {!!missing.length && <span className="err-tx"> · {missing.length} left out: the rendered file isn’t on this PC any more</span>}</span>
        <button className="btn primary" disabled={busy || running || ready < 2 || plan.state === 'loading'} onClick={() => void make()} data-testid="compilation-make">Make compilation</button>
        {!!picked.length && <button className="btn sm ghost" onClick={onClear}>Untick all</button>}
        <button className="btn sm ghost" onClick={onClose} disabled={running}>Close</button>
      </div>
      {plan.state === 'error' && <p className="err-tx" role="alert">{plan.error}</p>}
      {running && <div className="row wrap" role="status" data-testid="compilation-progress">
        <span>{job?.step ?? 'Starting'} · {Math.round((job?.progress ?? 0) * 100)}%</span>
        <span className="meter" role="progressbar" aria-label="Making the compilation" aria-valuemin={0} aria-valuemax={100}
              aria-valuenow={Math.round((job?.progress ?? 0) * 100)}><i style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }} /></span>
        {job && <CancelButton job={job} className="btn sm" />}</div>}
      {made && <div className="row wrap" role="status" data-testid="compilation-done">
        <span>Saved {made.name}, {made.clips} clips.</span>
        <button className="btn sm" onClick={() => void api(Ok, '/api/open_folder', { folder: 'compilations', name: made.name ?? '' }).catch(e => toast(err(e), 'err'))}>Show in folder</button></div>}
    </section>
  )
}
