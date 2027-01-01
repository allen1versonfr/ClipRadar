import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { Compilations } from '../../api/schemas'
import { useToast } from '../../components/Toasts'
import { useJob } from '../../hooks/useJob'
import { useLoad } from '../history/useLoad'
import { useDraft } from './draft'
import { Made } from './Made'
import { Maker } from './Maker'
import { Due, RemindMe } from './Reminder'

type Tab = 'new' | 'made'
const TABS: Tab[] = ['new', 'made']

/** 6.24.0: Compilations. Rendered clips joined into one longer video: pick them, put them in order, watch it through, make
 *  it; and the ones you've made (compilation.py). Until then this was a bar in History. */
export function CompilationsView() {
  const s = useLoad(() => api(Compilations, '/api/compilation'), 'compilations')
  const [tab, setTab] = useState<Tab>('new')
  const [draft, setDraft] = useDraft()
  const [jobId, setJobId] = useState<string>()
  const [made, setMade] = useState('')
  const toast = useToast()
  // one that was being made when you left the screen is found again
  useEffect(() => { if (s.data?.job) setJobId(s.data.job) }, [s.data?.job])
  const { job, running } = useJob(jobId)
  const { reload } = s
  const told = useRef('')
  const ended = useCallback(() => { setJobId(undefined); reload() }, [reload])
  useEffect(() => {
    if (!job || job.status === 'running' || told.current === job.id) return
    told.current = job.id
    if (job.status === 'done') setMade((job.result as { name?: string } | null)?.name ?? '')
    if (job.status === 'error') toast(job.error || 'The compilation couldn’t be made.', 'err')
    ended()
  }, [job, toast, ended])

  const list = s.data?.made ?? []
  return (
    <section className="exports compile" aria-labelledby="cp-title">
      <header className="view-head">
        <h1 id="cp-title">Compilations</h1>
        <div className="seg" role="tablist" aria-label="Compilations" onKeyDown={e => {
          if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
          const next = TABS[(TABS.indexOf(tab) + 1) % 2]!
          setTab(next)
          document.getElementById(`cp-tab-${next}`)?.focus()
        }}>
          {TABS.map(t => <button key={t} role="tab" id={`cp-tab-${t}`} aria-selected={tab === t} aria-controls="cp-panel" tabIndex={tab === t ? 0 : -1}
            className={tab === t ? 'on' : ''} onClick={() => setTab(t)} data-testid={`cp-tab-${t}`}>
            {t === 'new' ? 'New' : <>Made{list.length > 0 && <span className="t2 tnum"> {list.length}</span>}</>}</button>)}
        </div>
        {s.data && <RemindMe r={s.data.reminder} onChanged={reload} />}
      </header>
      {!!s.data?.reminder.due && !running && <Due r={s.data.reminder} draft={draft} setDraft={setDraft} onPick={() => { setMade(''); setTab('new') }} onChanged={reload} />}
      {s.state === 'error' && <p className="banner err" role="alert">{s.error} <button className="btn sm" onClick={reload}>Try again</button></p>}
      <div id="cp-panel" role="tabpanel" aria-labelledby={`cp-tab-${tab}`} className="cp-panel">
        {tab === 'new'
          ? <Maker draft={draft} setDraft={setDraft} job={running ? job : undefined} running={running}
                   onStarted={id => { setMade(''); setJobId(id) }} made={made} onSeeMade={() => setTab('made')}
                   onNew={() => { setMade(''); setDraft(() => ({ moments: [], name: '', best: false })) }} />
          : <Made list={list} loading={!s.data && s.state === 'loading'} first={made} uploads={s.data?.uploads} onChanged={reload} onDeleted={n => { if (n === made) setMade('') }} onNew={() => setTab('new')}
                  onAgain={(moments, name) => { setMade(''); setDraft(() => ({ moments, name, order: 'picked', best: false })); setTab('new') }} />}
      </div>
    </section>
  )
}
