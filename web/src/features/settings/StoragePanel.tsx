import { useState } from 'react'
import { api } from '../../api/client'
import { Cleanup, Cleared, Deleted, Locations, Ok, Picked, StorageUse, StoredVideos, type StoredVideo } from '../../api/schemas'
import { useConfirm } from '../../components/Confirm'
import { useToast } from '../../components/Toasts'
import { fmtBytes, plural } from '../../format'
import { usePoll } from '../../hooks/usePoll'
import { Help } from '../../components/Tip'

const errText = (e: unknown) => e instanceof Error ? e.message : String(e)
const DAYS: Array<[number, string]> = [[1, '1 day'], [3, '3 days'], [7, '7 days'], [14, '14 days'], [30, '30 days']]

/** Said before deleting: which videos are still open, and where. Clip Radar closes its own; another program has to. */
const openNote = (files: StoredVideo[]) => {
  const others = files.filter(f => f.open.some(x => x !== 'Clip Radar'))
  const who = [...new Set(others.flatMap(f => f.open))].filter(x => x !== 'Clip Radar').join(' and ')
  const one = files.length === 1
  return (files.some(f => f.open.includes('Clip Radar')) ? ` ${one ? "It's" : 'Some are'} open in Clip Radar now, and will close there.` : '')
    + (others.length ? ` ${one ? "It's" : plural(others.length, 'video is', 'videos are')} still open in ${who}: close ${others.length === 1 ? 'it' : 'them'} there first, or ${others.length === 1 ? "it won't" : "they won't"} be deleted.` : '')
}

/** What the last automatic cleanup did, in a sentence (empty before the first run). */
export function lastCleanup(l: Cleanup['last']): string {
  if (!l.at) return ''
  const bits = [`Last run ${new Date(l.at * 1000).toLocaleString('en-US')}: freed ${fmtBytes(l.freed)}`]
  if (l.removed.length) bits.push(`removed ${l.removed.length === 1 ? 'the VOD of' : 'the VODs of'} ${l.removed.join(', ')}`)
  if (l.failed.length) bits.push(`couldn't remove ${l.failed.slice(0, 3).join(', ')}${l.failed.length > 3 ? '…' : ''}`)
  return bits.join('; ')
}

/** Settings › Storage: the folders, the space VODs and clips use, and automatic cleanup. */
export function StoragePanel({ refreshStatus }: { refreshStatus: () => Promise<void> }) {
  const toast = useToast()
  const confirm = useConfirm()
  const locs = usePoll(() => api(Locations, '/api/locations'), 30_000)
  const use = usePoll(() => api(StorageUse, '/api/storage'), 30_000)
  const clean = usePoll(() => api(Cleanup, '/api/cleanup'), 60_000)
  const [busy, setBusy] = useState('')

  // 6.56.0: the videos of a folder, listed when asked for
  const [files, setFiles] = useState<Partial<Record<'recorded' | 'exported', StoredVideo[]>>>({})
  const loadFiles = async (k: 'recorded' | 'exported') => (await api(StoredVideos, `/api/storage/files?what=${k}`)).files
  async function toggleFiles(k: 'recorded' | 'exported') {
    if (files[k]) return setFiles(f => ({ ...f, [k]: undefined }))
    try {
      const got = await loadFiles(k)
      setFiles(f => ({ ...f, [k]: got }))
    } catch (e) {
      toast(errText(e), 'err')
    }
  }
  async function removeOne(k: 'recorded' | 'exported', file: string) {
    setBusy('one')
    try {
      const now = await loadFiles(k)          // asked again: it may have been opened, or deleted, since the list was made
      setFiles(f => ({ ...f, [k]: now }))
      const v = now.find(x => x.file === file)
      if (!v) toast("That video isn't there any more.", 'err')
      else if (await confirm({ title: k === 'recorded' ? 'Delete this recorded stream?' : 'Delete this exported VOD?', ok: 'Delete video', danger: true,
        body: `${file} (${fmtBytes(v.bytes)}) is deleted, and it can't be undone. `
          + (k === 'recorded' ? 'Rendered clips, Segments exports and its exported VOD are kept, but no more clips can be made from this file.'
            : 'The stream it was made from is kept if you still have it.') + openNote([v]) })) {
        const r = await api(Deleted, '/api/delete', { what: k, file })
        toast(r.deleted ? `Deleted 1 video and freed ${fmtBytes(r.freed)}.` : "It's in use, so it wasn't deleted. Close any player showing it and try again.", r.deleted ? '' : 'err')
        const left = await loadFiles(k)
        setFiles(f => ({ ...f, [k]: left }))
      }
    } catch (e) {
      toast(errText(e), 'err')
    }
    setBusy('')
    await Promise.all([use.refresh(), locs.refresh()])
  }

  async function setFolder(key: string, value: string) {
    try {
      const r = await api(Locations, '/api/locations', { [key]: value })
      const err = r.errors[key]
      if (err) toast(err, 'err')
      else toast(value ? 'Folder changed. New work goes there.' : 'Back to the default folder.')
    } catch (e) {
      toast(errText(e), 'err')
    }
    await Promise.all([locs.refresh(), use.refresh(), refreshStatus()])
  }
  async function change(key: string) {
    let path = ''
    try {
      path = (await api(Picked, '/api/pick_file', { kind: 'folder' })).path
    } catch {
      return
    }
    if (path) await setFolder(key, path)
  }
  async function openFolder(key: string) {
    try {
      await api(Ok, '/api/open_folder', { folder: key })
    } catch (e) {
      toast(errText(e), 'err')
    }
  }
  async function clearTemp() {
    try {
      const r = await api(Cleared, '/api/storage/clear_cache', {})
      toast(`Cleared ${fmtBytes(r.freed)} of temporary files.${r.kept ? ` ${fmtBytes(r.kept)} of recorded streams that aren't saved as a video yet stayed, in ${r.locations.find(l => l.key === 'temp')?.path ?? 'the temporary files folder'}.` : ''}`)
    } catch (e) {
      toast(errText(e), 'err')
    }
    await locs.refresh()
  }
  async function remove(what: 'vods' | 'clips' | 'recorded' | 'exported' | 'compilations' | 'backups' | 'segments') {
    const u = use.data
    if (!u) return
    const open = what === 'recorded' || what === 'exported' ? openNote(await loadFiles(what).catch(() => [])) : ''
    const ok = what === 'segments'
      ? await confirm({ title: 'Clear exported segments?', ok: 'Clear segments', danger: true,
          body: `Frees ${fmtBytes(u.segments.bytes)} in ${u.segments.path}. Segment edits and source videos are kept. You can export them again.` })
      : what === 'compilations'
      ? await confirm({ title: `Delete ${plural(u.compilations.count, 'compilation')}?`, ok: 'Delete compilations', danger: true,
          body: `Frees ${fmtBytes(u.compilations.bytes)}. Everything in ${u.compilations.path} is deleted, and it can't be undone. The clips they were made from are kept.` })
      : what === 'backups'
      ? await confirm({ title: `Delete ${plural(u.backups.count, 'horizontal backup')}?`, ok: 'Delete backups', danger: true,
          body: `Frees ${fmtBytes(u.backups.bytes)}. Everything in ${u.backups.path} is deleted, and it can't be undone. Your clips are kept, but in a horizontal compilation those whose stream is gone get a blurred background.` })
      : what === 'recorded' || what === 'exported'
      ? await confirm({ title: `Delete ${plural(u[what].count, what === 'recorded' ? 'recorded stream' : 'exported VOD')}?`,
          ok: what === 'recorded' ? 'Delete recordings' : 'Delete exported VODs', danger: true,
          body: `Frees ${fmtBytes(u[what].bytes)}. Everything in ${u[what].path} is deleted, and it can't be undone. `
            + (what === 'recorded' ? 'Clips made from them and their Segments exports are kept.' : 'The streams they were made from are kept, and you can export them again.') + open })
      : what === 'vods'
      ? await confirm({ title: `Delete ${plural(u.vods.count, 'downloaded stream')}?`, ok: 'Delete VODs', danger: true,
          body: `Frees ${fmtBytes(u.vods.bytes)}. Rendered clips and chat logs are kept, and so are any videos of your own that you opened with Browse. You can download a VOD again from its link.` })
      : await confirm({ title: u.clips.count === 1 ? 'Delete your clip?' : `Delete all ${u.clips.count} clips?`, ok: 'Delete clips', danger: true,
          body: `Frees ${fmtBytes(u.clips.bytes)}. Every rendered clip in ${u.workroot} is deleted. This can't be undone. Downloaded VODs and horizontal backups are kept.` })
    if (!ok) return
    setBusy(what)
    try {
      const r = await api(Deleted, '/api/delete', { what })
      const word = what === 'vods' || what === 'recorded' ? 'stream' : what === 'exported' || what === 'compilations' || what === 'backups' || what === 'segments' ? 'video' : 'clip'
      toast(r.failed.length
        ? `Deleted ${plural(r.deleted, word)}. ${r.failed.length} file(s) were in use; close any player showing them and try again.`
        : `Deleted ${plural(r.deleted, word)} and freed ${fmtBytes(r.freed)}.`, r.failed.length ? 'err' : '')
    } catch (e) {
      toast(errText(e), 'err')
    }
    setBusy('')
    setFiles({})
    await Promise.all([use.refresh(), locs.refresh()])
  }
  // a choice shows at once, and the server's answer takes over once it's saved
  const [pending, setPending] = useState<Partial<Cleanup['config']>>({})
  async function saveCleanup(patch: Partial<Cleanup['config']>, run = false) {
    if (!clean.data) return
    setPending(p => ({ ...p, ...patch }))
    try {
      await api(Cleanup, '/api/cleanup', { config: { ...clean.data.config, ...pending, ...patch }, run })
      if (run) await use.refresh()
    } catch (e) {
      toast(errText(e), 'err')
    }
    await clean.refresh()
    setPending({})
  }
  async function autoVods(on: boolean) {
    if (on && !await confirm({ title: 'Delete finished VODs automatically?', ok: 'Turn on',
      body: "A downloaded VOD is deleted once every clip is kept or skipped, every kept clip has rendered, nothing failed, and you haven't opened it for the time you choose. Rendered clips are never deleted." })) return
    await saveCleanup({ vods: on }, on)
  }

  const L = locs.data?.locations ?? []
  const problems = L.filter(x => x.problem).map(x => `${x.label}: ${x.problem}`)
  const u = use.data
  const c = clean.data && { ...clean.data.config, ...pending }
  const last = clean.data ? lastCleanup(clean.data.last) : ''
  return (
    <section className="panel set" aria-labelledby="set-storage" data-testid="set-storage">
      <header><h2 id="set-storage">Storage</h2></header>
      {problems.length > 0 && <p className="notice" role="alert">{problems.join(' ')}</p>}
      <ul className="loc-list" data-testid="loc-list">
        {L.map(x => (
          <li key={x.key} className={x.ok ? '' : 'bad'}>
            <div className="loc-main">
              <b>{x.label}</b>
              <code title={x.path || x.where}>{x.where || x.path}</code>
              <small className={x.low ? 'warn-tx' : 'muted'}>
                {x.free != null ? `${fmtBytes(x.free)} free${x.low ? ' (running low)' : ''}` : ''}{x.bytes != null ? ` · using ${fmtBytes(x.bytes)}` : ''}
              </small>
            </div>
            <span className="row wrap loc-acts">
              {x.path && <button className="btn sm ghost" onClick={() => void openFolder(x.key)} aria-label={`Open the ${x.label} folder`}>Open</button>}
              <button className="btn sm" onClick={() => void change(x.key)} aria-label={`Change the ${x.label} folder`}>Change…</button>
              {x.set && <button className="link" onClick={() => void setFolder(x.key, '')} aria-label={`Use the default ${x.label} folder`}>Default</button>}
              {x.key === 'temp' && <button className="btn sm ghost" onClick={() => void clearTemp()}
                title="Previews, framing data and finished live buffers. Never your videos, projects or clips.">Clear</button>}
            </span>
          </li>
        ))}
      </ul>
      <p className="fine">New work goes to a folder you change; nothing already there is moved, and Clip Radar still finds older projects.</p>
      <div className="store-rows">
        <div className="store-row">
          <div><span>Downloaded VODs and live recordings</span>
            <span className="tnum muted" data-testid="vod-use">{!u ? '' : u.vods.bytes ? `${plural(u.vods.count, 'stream')}, ${fmtBytes(u.vods.bytes)}` : 'None'}</span></div>
          <button className="btn danger" disabled={!u?.vods.bytes || !!busy} onClick={() => void remove('vods')}>{busy === 'vods' ? 'Deleting…' : 'Delete VODs'}</button>
        </div>
        {(['recorded', 'exported', 'compilations', 'backups'] as const).map(k => (
          <div className="store-row" key={k}>
            <div><span>{k === 'recorded' ? 'Recorded streams (VODs › Recorded streams)' : k === 'compilations' ? 'Compilations (VODs › Compilations)' : k === 'backups' ? 'Horizontal backups (VODs › Horizontal backups)' : 'Exported VODs (VODs › Exported VODs)'}</span>
              <span className="tnum muted" data-testid={`${k}-use`}>{!u ? '' : u[k].bytes ? `${plural(u[k].count, 'video')}, ${fmtBytes(u[k].bytes)}` : 'None'}</span></div>
            <span className="row wrap">
              {(k === 'recorded' || k === 'exported') && !!u?.[k].count && (
                <button className="btn" aria-expanded={!!files[k]} data-testid={`${k}-show`} onClick={() => void toggleFiles(k)}>{files[k] ? 'Hide videos' : 'Show videos'}</button>)}
              <button className="btn danger" disabled={!u?.[k].bytes || !!busy} data-testid={`${k}-delete`} onClick={() => void remove(k)}>
                {busy === k ? 'Deleting…' : 'Delete all'}</button>
            </span>
            {(k === 'recorded' || k === 'exported') && files[k] && (
              <ul className="loc-list store-files" data-testid={`${k}-files`}>
                {files[k].map(v => (
                  <li key={v.file}>
                    <div className="loc-main"><code title={v.file}>{v.file}</code>
                      <small className="muted tnum">{fmtBytes(v.bytes)}{v.open.length ? ` · open in ${v.open.join(', ')}` : ''}</small></div>
                    <button className="btn sm" disabled={!!busy} aria-label={`Delete ${v.file}`} onClick={() => void removeOne(k, v.file)}>Delete</button>
                  </li>))}
              </ul>)}
          </div>))}
        <div className="store-row">
          <div><span>Exported segments</span>
            <span className="tnum muted" data-testid="segments-use">{!u ? '' : u.segments.bytes ? `${plural(u.segments.count, 'video')}, ${fmtBytes(u.segments.bytes)}` : 'None'}</span></div>
          <button className="btn danger" disabled={!u?.segments.bytes || !!busy} onClick={() => void remove('segments')}>{busy === 'segments' ? 'Deleting…' : 'Clear segments'}</button>
        </div>
        <div className="store-row">
          <div><span>Rendered clips</span>
            <span className="tnum muted" data-testid="clip-use">{!u ? '' : u.clips.count ? `${plural(u.clips.count, 'clip')}, ${fmtBytes(u.clips.bytes)}` : 'None'}</span></div>
          <button className="btn danger" disabled={!u?.clips.count || !!busy} onClick={() => void remove('clips')}>{busy === 'clips' ? 'Deleting…' : 'Delete all clips'}</button>
        </div>
      </div>
      <div className="clean-auto">
        <h3>Clean up automatically</h3>
        <label className="chk" title="Previews, framing data and finished live buffers nobody has used for 3 days, and downloads that stopped over a day ago">
          <input type="checkbox" checked={c?.temp ?? true} disabled={!c} onChange={e => void saveCleanup({ temp: e.target.checked })} />
          <span>Old temporary files</span>
        </label>
        <label className="chk">
          <input type="checkbox" checked={c?.vods ?? false} disabled={!c} onChange={e => void autoVods(e.target.checked)} />
          <span>Delete a VOD when you're finished with it</span>
        </label>
        {c?.vods && (
          <label className="fld inline">Not opened for
            <select className="input" value={String(c.vod_days)} onChange={e => void saveCleanup({ vod_days: Number(e.target.value) })}>
              {DAYS.map(([d, l]) => <option key={d} value={d}>{l}</option>)}
            </select>
          </label>
        )}
        <p className="fine">Only the downloaded video goes; your rendered clips and your review always stay.{' '}
          <Help label="What finished means" text="Every suggested clip kept or skipped, every kept clip rendered, and no render waiting or failed (a retry needs the video)." /></p>
        {last && <p className="fine" data-testid="clean-last">{last}</p>}
      </div>
    </section>
  )
}
