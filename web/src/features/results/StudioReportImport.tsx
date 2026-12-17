import { useRef, useState, type DragEvent } from 'react'
import { api } from '../../api/client'
import { StudioReportsImported, type PerfResults, type StudioReportFile } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { SITE, fileSaid, reportImported } from './results'

const MAX_BYTES = 2 * 1024 * 1024
const MAX_FILES = 10

function encode(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('Clip Radar could not read the selected file.'))
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
    reader.readAsDataURL(file)
  })
}

const kb = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`)

/** Results › Import a Studio report. 6.9.0: several files at once (TikTok's Overview, Content, Viewers and Followers
 *  zips together), picked or dropped. Each is read on its own and they're saved together; the result lists each file
 *  with what it added or why it was refused. */
export function StudioReportImport({ accounts, onImported }: {
  accounts: PerfResults['accounts']
  onImported: (account: string, platform: string, last: string) => void
}) {
  const [account, setAccount] = useState('')
  const [end, setEnd] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState<StudioReportFile[]>([])
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const pending = useRef(false)
  const toast = useToast()
  const selected = accounts.find(a => a.key === account)

  function choose(list: FileList | File[] | null) {
    const picked = Array.from(list ?? [])
    setDone([])
    setError(picked.length > MAX_FILES ? `Clip Radar reads up to ${MAX_FILES} files at once.` : '')
    setFiles(picked.slice(0, MAX_FILES))
  }
  function drop(e: DragEvent) {
    e.preventDefault()
    setOver(false)
    if (!busy) choose(e.dataTransfer.files)
  }
  async function submit() {
    if (!selected || pending.current) return
    if (!files.length) { setError('Choose one or more Studio reports.'); return }
    const big = files.find(f => f.size > MAX_BYTES)
    if (big) { setError(`${big.name} is over 2 MB. Choose Studio reports of 2 MB or smaller.`); return }
    pending.current = true
    setBusy(true)
    setError('')
    setDone([])
    try {
      const sent = await Promise.all(files.map(async f => ({ name: f.name, content: await encode(f) })))
      const result = await api(StudioReportsImported, '/api/performance/studio-report', { account, end_date: end, files: sent })
      if (input.current) input.current.value = ''
      setFiles([])
      setDone(result.files)
      toast(reportImported(result))
      onImported(account, selected.platform, result.last)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  return (
    <details className="rs-studio">
      <summary>Import a Studio report</summary>
      {!accounts.length ? <p className="hint">Use Find links in Studio to add the report’s account first.</p> : (
        <form onSubmit={e => { e.preventDefault(); void submit() }} onDragOver={e => { e.preventDefault(); setOver(true) }}
              onDragLeave={() => setOver(false)} onDrop={drop} className={over ? 'rs-drop over' : 'rs-drop'} data-testid="report-form">
          <p className="hint">Choose the account that exported the files. From TikTok Studio, any report it lets you download: Overview, Content, Viewers or Followers, as the zips TikTok gives you. Pick or drop them all at once. From YouTube Studio, Advanced Mode with daily account views; its totals include the video formats in the export. Studio dates follow the report’s time zone.</p>
          <div className="row wrap">
            <label className="fld">
              <span className="th-help">Report account<Help label="Report account" text="One account's reports at a time: Clip Radar can't tell from a file which account exported it, so every file you add is saved to the account you pick here." /></span>
              <select className="input" value={account} onChange={e => setAccount(e.target.value)} required disabled={busy}>
                <option value="">Choose an account</option>
                {accounts.map(a => <option key={a.key} value={a.key}>{a.name} ({SITE[a.platform]})</option>)}
              </select>
            </label>
            <label className="fld">Report files
              <input className="input" type="file" multiple accept=".zip,.xlsx,.csv,.tsv" ref={input} disabled={busy}
                     onChange={e => choose(e.target.files)} data-testid="report-files" />
            </label>
            {selected?.platform === 'tiktok' && <label className="fld">
              <span className="th-help">Last date in the report<Help label="Last date in the report" text="TikTok leaves the year out of its dates. In TikTok's zip, Clip Radar takes the year from the day the file was downloaded, so leave this empty. For a file taken out of the zip, enter the last date it shows (for a Content report, the date in its Time column)." /></span>
              <input className="input" type="date" value={end} onChange={e => setEnd(e.target.value)} disabled={busy} />
            </label>}
            <button className="btn" type="submit" disabled={busy || !selected || !files.length}>
              {busy ? 'Importing…' : files.length > 1 ? `Import ${files.length} reports` : 'Import report'}</button>
          </div>
          {files.length > 0 && (
            <ul className="rs-files" aria-label="Files to import" data-testid="report-chosen" aria-busy={busy || undefined}>
              {files.map(f => <li key={`${f.name}:${f.size}`}>{f.name} <span className="t2">{kb(f.size)}</span></li>)}
            </ul>
          )}
          {done.length > 0 && (
            <ul className="rs-files" aria-label="What each file added" data-testid="report-done" role="status">
              {done.map((f, i) => <li key={`${f.name}:${i}`} className={f.error ? 'warn-tx' : ''}>{fileSaid(f)}</li>)}
            </ul>
          )}
          {error && <p className="banner err" role="alert">{error}</p>}
        </form>
      )}
    </details>
  )
}
