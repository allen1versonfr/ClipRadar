import { useRef, useState } from 'react'
import { api } from '../../api/client'
import { StudioReportImported, type PerfResults } from '../../api/schemas'
import { useToast } from '../../components/Toasts'
import { SITE } from './results'

function encode(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('Clip Radar could not read the selected file.'))
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
    reader.readAsDataURL(file)
  })
}

export function StudioReportImport({ accounts, onImported }: {
  accounts: PerfResults['accounts']
  onImported: (account: string, platform: string, last: string) => void
}) {
  const [account, setAccount] = useState('')
  const [end, setEnd] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const pending = useRef(false)
  const toast = useToast()
  const selected = accounts.find(a => a.key === account)
  async function submit() {
    if (!selected || pending.current) return
    const file = input.current?.files?.[0]
    if (!file || file.size > 2 * 1024 * 1024) {
      setError('Choose a Studio report of 2 MB or smaller.')
      return
    }
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const result = await api(StudioReportImported, '/api/performance/studio-report', {
        account, name: file.name, end_date: end, content: await encode(file),
      })
      if (input.current) input.current.value = ''
      toast(`Imported ${result.days} ${result.days === 1 ? 'day' : 'days'} of Studio views.`)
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
        <form onSubmit={e => { e.preventDefault(); void submit() }}>
          <p className="hint">Choose the account that exported the file. Use TikTok Analytics Overview or YouTube Studio Advanced Mode with daily account views. YouTube totals include the video formats in the export. Studio dates follow the report’s time zone.</p>
          <div className="row wrap">
            <label className="fld">Report account
              <select className="input" value={account} onChange={e => setAccount(e.target.value)} required disabled={busy}>
                <option value="">Choose an account</option>
                {accounts.map(a => <option key={a.key} value={a.key}>{a.name} ({SITE[a.platform]})</option>)}
              </select>
            </label>
            <label className="fld">Report file
              <input className="input" type="file" accept=".zip,.xlsx,.csv,.tsv" ref={input} required disabled={busy} />
            </label>
            {selected?.platform === 'tiktok' && <label className="fld">Last report date, if the file omits the year
              <input className="input" type="date" value={end} onChange={e => setEnd(e.target.value)} disabled={busy} />
            </label>}
            <button className="btn" type="submit" disabled={busy || !selected}>{busy ? 'Importing…' : 'Import report'}</button>
          </div>
          {error && <p className="banner err" role="alert">{error}</p>}
        </form>
      )}
    </details>
  )
}
