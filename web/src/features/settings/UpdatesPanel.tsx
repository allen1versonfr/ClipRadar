import { useState } from 'react'
import { api } from '../../api/client'
import { Update, Versions } from '../../api/schemas'
import { useConfirm, type Ask } from '../../components/Confirm'
import { Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { fill, ago } from '../../format'
import { usePoll } from '../../hooks/usePoll'
import { openUrl } from './openUrl'

const loadUpdate = () => api(Update, '/api/update')
const BUSY = ['checking', 'downloading', 'preparing', 'installing']

/** What the updater is doing, in a sentence, and how it should look. */
export function updateLine(u: Update, now?: number): { text: string; cls: '' | 'ok' | 'new' | 'err' } {
  if (u.state === 'checking') return { text: 'Checking for updates…', cls: '' }
  if (u.state === 'downloading') return { text: `Downloading version ${u.latest}… ${Math.round(u.progress * 100)}%`, cls: 'new' }
  if (u.state === 'preparing') return u.rollback
    ? { text: `Copying your data, then going back to version ${u.latest}…`, cls: 'new' }
    : { text: `Getting ready to install version ${u.latest}…`, cls: 'new' }
  if (u.state === 'installing') return u.rollback && u.portable
    ? { text: `Version ${u.latest} opens once this copy closes.`, cls: 'new' }
    : { text: `Installing version ${u.latest}. Clip Radar will close and reopen.`, cls: 'new' }
  if (u.state === 'error') return { text: u.error, cls: 'err' }
  if (u.available && u.rollback) return { text: `Ready to go back to version ${u.latest}.`, cls: '' }
  if (u.available) return { text: `Version ${u.latest} is available${u.state === 'ready' ? ' and downloaded' : ''}.`, cls: 'new' }
  if (u.checked) return { text: `You're up to date. Checked ${ago(u.checked, now)}.`, cls: 'ok' }
  return { text: 'Not checked yet.', cls: '' }
}

/** The "are you sure" for going back to an older version (6.10.0): what happens, in order, and how to come back. */
export function goBackAsk(u: Update, ver: string, history: string): Ask {
  const from = u.current
  const steps = u.portable
    ? `Clip Radar copies your settings, lists and History to ${u.backups}, downloads the portable copy of ${ver}, checks it and unpacks it to ${u.beside}\\ClipRadar ${ver}. Then this copy closes and that one opens. This copy stays in ${u.app_dir}: open its ClipRadar.exe to come back to ${from}.`
    : `Clip Radar copies your settings, lists and History to ${u.backups}, downloads version ${ver} and checks it, then closes, installs it in place of ${from} and opens again. Your clips and projects stay where they are.`
  const stay = u.portable ? ''
    : `Automatic update checks turn off so it stays on ${ver}. To come back, open Settings › Updates and press Check for updates, then Update now.`
  return {
    title: `Go back to Clip Radar ${ver}?`, ok: `Go back to ${ver}`,
    body: [steps, history, stay].filter(Boolean).join('\n\n'),
  }
}

export function UpdatesPanel({ version }: { version: string | undefined }) {
  const toast = useToast()
  const confirm = useConfirm()
  const [ms, setMs] = useState(60_000)
  const poll = usePoll(loadUpdate, ms)
  const u = poll.data
  const busy = !!u && BUSY.includes(u.state)
  // as the original page: quickly while it checks, downloads or installs; every few seconds until the
  // first automatic check has run; otherwise once a minute
  const want = busy ? 700 : u && !u.checked && u.auto ? 4000 : 60_000
  if (want !== ms) setMs(want)
  const [token, setToken] = useState('')
  const [autoNow, setAutoNow] = useState<boolean>()     // shown at once, until the server has it

  async function act(path: string, body: unknown, done?: (u: Update) => void) {
    try {
      const r = await api(Update, path, body)
      done?.(r)
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
    await poll.refresh()
  }
  async function install(ver?: string) {
    if (!u) return
    if (!ver && u.rollback) return goBack(u.latest, u.history)    // trying again after going back failed
    if (!u.can_install) return void openUrl(u.page, toast)
    const ok = await confirm({
      title: `${ver ? 'Install' : 'Update to'} Clip Radar ${ver ?? u.latest}?`, ok: ver ? 'Install' : 'Update now',
      body: `Clip Radar will download ${ver ? 'this version' : 'the update'}, close, install it and open again. Your clips, projects and settings are kept. Active Twitch and YouTube recordings resume when the same broadcast is still live.`,
    })
    if (ok) await act('/api/update/install', ver ? { version: ver } : {})
  }
  async function goBack(ver: string, history: string) {
    if (!u) return
    if (await confirm(goBackAsk(u, ver, history))) await act('/api/update/install', { version: ver })
  }
  async function resume() {
    await act('/api/update/settings', { auto: true })
    await act('/api/update/check', {})
  }
  async function saveToken(t: string) {
    await act('/api/update/token', { token: t }, r => {
      setToken('')
      if (t) toast(r.error ? r.error : 'Token saved. Update checks can see the private repository now.', r.error ? 'err' : '')
      else toast('Token removed.')
    })
  }

  const line = u ? updateLine(u) : { text: poll.error || 'Not checked yet.', cls: poll.error ? 'err' as const : '' as const }
  return (
    <section className="panel set" aria-labelledby="set-updates" data-testid="set-updates">
      <header><h2 id="set-updates">Updates</h2></header>
      <div className="row upd-row">
        <div className="grow">
          <div className="upd-title">Clip Radar <span className="tnum">{version ?? u?.current}</span></div>
          <div className={`upd-state ${line.cls}`} data-testid="upd-state" aria-live="polite">{line.text}</div>
        </div>
        <button className="btn" disabled={!u || busy} onClick={() => void act('/api/update/check', {})}>Check for updates</button>
        {u?.available && (
          <button className={`btn ${u.rollback ? '' : 'primary'}`} disabled={busy} onClick={() => void install()}>
            {u.state === 'downloading' ? 'Downloading…' : u.state === 'preparing' || u.state === 'installing' ? (u.rollback ? 'Going back…' : 'Installing…')
              : u.rollback ? `Go back to ${u.latest}` : !u.can_install ? 'Download from GitHub' : 'Update now'}
          </button>
        )}
      </div>
      {u?.held && (
        <div className="row upd-held" data-testid="upd-held">
          <p className="fine grow">
            You went back to {u.held.version}{u.held.from && ` from ${u.held.from}`}, so automatic update checks are off.
            {u.held.backup && <> Your data from before is in <span className="path">{u.held.backup}</span>.</>}
          </p>
          <Tip text="Turns automatic update checks back on and checks now. Then Update now brings you to the latest version.">
            <button className="btn sm" disabled={busy} onClick={() => void resume()}>Resume updates</button>
          </Tip>
        </div>
      )}
      {u?.state === 'downloading' && <div className="meter wide" role="progressbar" aria-label="Downloading the update"
        aria-valuenow={Math.round(u.progress * 100)} aria-valuemin={0} aria-valuemax={100}><i style={fill(u.progress)} /></div>}
      {u?.available && !u.rollback && u.notes && (
        <div className="upd-notes">
          <div className="row"><b className="grow">What's new in {u.latest}</b><button className="link" onClick={() => void openUrl(u.page, toast)}>Release notes on GitHub</button></div>
          <div className="upd-notes-body">{u.notes}</div>
        </div>
      )}
      <AllVersions onInstall={v => void install(v)} onBack={(v, h) => void goBack(v, h)} busy={busy} />
      <label className="chk">
        <input type="checkbox" checked={autoNow ?? u?.auto ?? true} disabled={!u} onChange={e => {
          const auto = e.target.checked
          setAutoNow(auto)
          void act('/api/update/settings', { auto }).finally(() => setAutoNow(undefined))
        }} />
        <span>Check for updates automatically</span>
      </label>
      <details className="adv" open={u?.token || /private/i.test(u?.error ?? '') || undefined}>
        <summary>Private repository {u?.token && <span className="muted">· token {u.token_hint} saved</span>}</summary>
        <p className="fine">If Clip Radar's GitHub repository is private, updates need a read-only access token. On GitHub: Settings › Developer settings › Fine-grained tokens › Generate. Pick only the ClipRadar repository and give it <b>Contents: Read-only</b>. It's stored encrypted for your Windows account.</p>
        <div className="row">
          <input className="input grow" type="password" placeholder="github_pat_…" autoComplete="off" spellCheck={false} aria-label="GitHub access token"
                 value={token} onChange={e => setToken(e.target.value)} />
          <button className="btn" disabled={!token.trim()} onClick={() => void saveToken(token.trim())}>Save</button>
          {u?.token && <button className="btn" onClick={() => void saveToken('')}>Remove</button>}
        </div>
      </details>
    </section>
  )
}

/** Every release, newest first: newer ones can be installed, older ones are an archive. Loaded when opened. */
function AllVersions({ onInstall, onBack, busy }: { onInstall: (v: string) => void; onBack: (v: string, history: string) => void; busy: boolean }) {
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const v = usePoll(() => api(Versions, '/api/update/versions'), 10 * 60_000, open)
  return (
    <details className="adv" onToggle={e => setOpen(e.currentTarget.open)}>
      <summary>All versions</summary>
      <p className="fine">Every version of Clip Radar (and VodClipper before it). You can install a newer version, or go back to an older one if an update broke something.</p>
      {!v.data ? <p className="muted small">{v.error || 'Loading…'}</p>
        : !v.data.versions.length ? <p className="muted small">{v.data.error || 'No versions found.'}</p>
        : (
          <ul className="ver-list" data-testid="ver-list">
            {v.data.versions.map(x => (
              <li key={x.version} className={x.current ? 'cur' : ''}>
                <details>
                  <summary>
                    <b className="tnum">{x.version}</b>
                    {x.current ? <span className="ver-tag cur">Installed</span> : x.archive ? <span className="ver-tag">Archive</span> : x.newer ? <span className="ver-tag new">Newer</span> : null}
                    <span className="muted small">{x.published ? new Date(x.published).toLocaleDateString('en-US') : ''}</span>
                    <span className="grow" />
                    {x.installable ? <button className="btn sm" disabled={busy} onClick={e => { e.preventDefault(); onInstall(x.version) }}>Install</button>
                      : x.newer && !v.data?.can_install ? <button className="btn sm ghost" onClick={e => { e.preventDefault(); void openUrl(x.page, toast) }}>Download</button>
                      : x.can_go_back ? (
                        <Tip text="Installs this older version in place of yours, for when an update broke something. Your data is copied first, and you can update again any time.">
                          <button className="btn sm ghost" disabled={busy} onClick={e => { e.preventDefault(); onBack(x.version, x.history) }}>Go back</button>
                        </Tip>)
                      : !x.current && !x.newer && !x.archive && v.data?.can_go_back ? (
                        <Tip text={`This release on GitHub has no ${v.data.portable ? 'portable copy' : 'installer'} Clip Radar can use, so it can't go back to it from here.`}>
                          <span className="muted small" tabIndex={0}>Can't go back</span>
                        </Tip>) : null}
                  </summary>
                  <div className="ver-notes">{x.notes || 'No notes.'}</div>
                  <button className="link" onClick={() => void openUrl(x.page, toast)}>On GitHub</button>
                </details>
              </li>
            ))}
          </ul>
        )}
    </details>
  )
}
