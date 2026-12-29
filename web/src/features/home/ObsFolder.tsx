import { useState } from 'react'
import { z } from 'zod'
import { api } from '../../api/client'
import { Picked } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { usePoll } from '../../hooks/usePoll'

const Obs = z.object({ folder: z.string(), running: z.boolean(), waiting: z.number(), note: z.string() })
const help = 'Choose a local OBS folder. Clip Radar checks for new videos while it’s open and waits for recording to stop. '
  + 'It reads the originals in place and leaves clips in Review for you to decide what to post.'

export function ObsFolder() {
  const { data, refresh, error } = usePoll(() => api(Obs, '/api/obs'), 10_000)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [picked, setPicked] = useState('')
  async function change(browse: boolean) {
    setBusy(true)
    setProblem('')
    try {
      if (browse) {
        setPicked((await api(Picked, '/api/pick_file', { kind: 'folder' })).path)
      } else {
        await api(Obs, '/api/obs', { folder: picked })
        setPicked('')
        await refresh()
      }
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  if (!data && !error) return null
  const folder = data?.folder
  return <div className="obs-folder small">
    <div className="row wrap">
      <b>OBS recordings</b>
      <Help label="OBS recordings" text={help} />
      {folder && <span className="grow ellipsis" title={folder}>{folder}</span>}
      {!folder && !picked && <span className="muted">Off</span>}
      {picked ? <>
        <button className="btn sm primary" disabled={busy} onClick={() => void change(false)}>Watch folder</button>
        <button className="btn sm" disabled={busy} onClick={() => { setPicked(''); setProblem('') }}>Cancel</button>
      </> : folder
        ? <button className="btn sm" disabled={busy} onClick={() => void change(false)}>Stop watching</button>
        : <button className="btn sm" disabled={busy} onClick={() => void change(true)}>Choose folder…</button>}
    </div>
    {picked && <p>Find clips in new videos in <b>{picked}</b> while Clip Radar is open. Existing files stay out. Review before posting.</p>}
    {folder && <p className="muted" role="status">{data.running ? 'Finding clips…' : data.waiting
      ? 'Waiting for recordings to finish…' : data.note || 'Watching for new recordings. Review before posting.'}</p>}
    {(problem || error) && <p className="err-tx" role="alert">{problem || error}</p>}
  </div>
}
