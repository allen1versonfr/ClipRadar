import { useState } from 'react'
import { z } from 'zod'
import { api } from '../../api/client'
import { useConfirm } from '../../components/Confirm'
import { useToast } from '../../components/Toasts'
import { Help } from '../../components/Tip'

const Made = z.looseObject({ path: z.string() })
const Restored = z.looseObject({ ok: z.boolean(), cancelled: z.boolean().optional(), files: z.array(z.string()).default([]),
  prefs: z.record(z.string(), z.unknown()).default({}), undo: z.string().default('') })

/** The screens' own choices (Live card, Results ranges…), kept by the window under vc_ keys. */
function windowPrefs(): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i)
    if (k?.startsWith('vc_')) {
      try { out[k] = JSON.parse(localStorage.getItem(k) ?? 'null') } catch { out[k] = localStorage.getItem(k) }
    }
  }
  return out
}

/** 5.46.0: Settings › Backup: every setting in one file, to keep or to move to another PC, and back again. */
export function BackupPanel({ reload = () => location.reload() }: { reload?: () => void }) {
  const toast = useToast()
  const confirm = useConfirm()
  const [learned, setLearned] = useState(true)
  const [busy, setBusy] = useState(false)

  async function make() {
    setBusy(true)
    try {
      const r = await api(Made, '/api/backup/make', { prefs: windowPrefs(), learned })
      toast(`Saved ${r.path.split(/[\\/]/).pop() ?? 'the backup'}. It's shown in File Explorer.`)
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    setBusy(false)
  }

  async function restore() {
    if (!await confirm({ title: 'Restore settings from a backup?', ok: 'Choose the file',
      body: "Your settings now are replaced by the backup's. They're saved first, in the backups folder in Clip Radar's data folder, so you can go back to them the same way." })) return
    setBusy(true)
    try {
      const r = await api(Restored, '/api/backup/restore', {})
      if (!r.cancelled) {
        for (const [k, v] of Object.entries(r.prefs)) localStorage.setItem(k, JSON.stringify(v))
        toast(`Restored ${r.files.length} settings file${r.files.length === 1 ? '' : 's'}. Opening them now…`)
        setTimeout(reload, 1200)
      }
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    setBusy(false)
  }

  return (
    <section className="panel set" aria-labelledby="set-backup" data-testid="set-backup">
      <header><h2 id="set-backup">Backup</h2></header>
      <p className="muted">Every setting in one file, to keep or to move to another PC.<Help label="What a backup holds" text="Export format, watermarks, titles and hashtags, the content check, Targets and how you're told they're live, posting defaults, and the choices on each screen. Not in it: sign-ins (Twitch, TikTok, YouTube), the phone link, this PC's folders and render speeds, and your clips, queue and posts." /></p>
      <label className="chk"><input type="checkbox" checked={learned} onChange={e => setLearned(e.target.checked)} data-testid="backup-learned" />
        <span>Include what Clip Radar learned from you<small>Which clips you keep, your segments and your titles. Makes the file bigger.</small></span></label>
      <div className="row wrap">
        <button className="btn" disabled={busy} onClick={() => void make()} data-testid="backup-make">Back up settings</button>
        <button className="btn ghost" disabled={busy} onClick={() => void restore()} data-testid="backup-restore">Restore from a file…</button>
      </div>
    </section>
  )
}
