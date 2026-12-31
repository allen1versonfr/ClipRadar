import { useEffect, useState } from 'react'
import { z } from 'zod'
import { api } from '../../api/client'
import { ErrorLog, ExportPerf, Gpu, Hotkey, JobStarted, Ok, Perf, Storage, type Status } from '../../api/schemas'
import { useConfirm } from '../../components/Confirm'
import { Seg } from '../../components/Seg'
import { Help } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { fill, fmtBytes } from '../../format'
import { useJob } from '../../hooks/useJob'
import { usePoll } from '../../hooks/usePoll'
import { getPref, setPref } from '../../prefs'

const errText = (e: unknown) => e instanceof Error ? e.message : String(e)
const PARALLEL_OPTIONS = ['1', '2', '3', '4', '5'].map(n => [n, n])
/** Downloads at once can also be 0: no limit (the default). */
const DOWNLOADS = [['0', 'No limit'], ...PARALLEL_OPTIONS]

/** Settings › Performance: how much runs at once (part of the export settings on the server). */
export function PerformancePanel() {
  const toast = useToast()
  const ex = usePoll(() => api(ExportPerf, '/api/export'), 60_000)
  const pc = usePoll(() => api(Perf, '/api/perf'), 15_000)
  // a choice shows at once, and the server's answer takes over once it's saved
  const [pending, setPending] = useState<Partial<ExportPerf['prefs']>>({})
  const pr = ex.data && { ...ex.data.prefs, ...pending }
  async function save(patch: Partial<ExportPerf['prefs']>) {
    setPending(p => ({ ...p, ...patch }))
    try {
      await api(ExportPerf, '/api/export', patch)
    } catch (e) {
      toast(errText(e), 'err')
    }
    await ex.refresh()
    setPending({})
  }
  const p = pc.data
  const speeds = Object.entries(p?.speeds ?? {}).map(([k, v]) => `${k.replace('libx264', 'CPU (x264)')} ${v}× real time`).join(', ')
  const about = {
    renders: 'How many clips are made at the same time. More finish a queue sooner on a PC with many cores or a graphics card encoder, and use more memory.',
    downloads: 'How many VODs download at once. More only helps when your connection is faster than one download fills.',
    lives: 'How many live streams can be clipped at the same time (Targets included). Each records and listens all the time.',
  }
  const select = (label: string, key: 'renders' | 'downloads' | 'lives') => (
    <label><span className="th-help">{label}<Help label={label} text={about[key]} /></span>
      <select className="input" aria-label={label} value={String(pr?.[key] ?? 1)} disabled={!pr} onChange={e => void save({ [key]: Number(e.target.value) })}>
        {(key === 'downloads' ? DOWNLOADS : PARALLEL_OPTIONS).map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
    </label>
  )
  return (
    <section className="panel set" aria-labelledby="set-perf" data-testid="set-perf">
      <header><h2 id="set-perf">Performance</h2></header>
      <div className="form-grid">
        {select('Clips rendering at once', 'renders')}
        {select('Downloads at once', 'downloads')}
        {select('Live streams at once', 'lives')}
      </div>
      <div className="fld render-priority">While rendering
        <Seg label="While rendering" value={pr?.priority ?? 'responsive'} onChange={v => void save({ priority: v === 'gaming' ? 'gaming' : v === 'fast' ? 'fast' : 'responsive' })}
             options={[['responsive', 'Keep the PC responsive', "Work runs below normal priority, so your other programs go first. While a full-screen game is in front, new renders, full exports, titles, Deep scan, compilations and song erasing wait until a minute after you leave it."],
                       ['fast', 'Finish faster', "Everything runs at normal priority, and nothing waits for a game. It's done sooner, but games and other programs can stutter."],
                       ['gaming', 'Gaming mode', "New renders, full exports, titles, Deep scan, compilations and song erasing wait until you pick another option. Use it for a game Clip Radar doesn't notice, like one in a window."]]} />
        <small className="muted" data-testid="perf-exports">{pr?.priority === 'fast'
          ? 'Export VOD and Segments use every core.'
          : 'While work waits, live streams are still recorded and their moments found, and what\'s already rendering finishes. A Segments export waits before its next stretch.'}</small>
        {pr && pr.priority !== 'fast' && (
          <div className="row">
            <label className="chk"><input type="checkbox" checked={pr.game_titles} onChange={e => void save({ game_titles: e.target.checked })} /><span>Make titles while I play</span></label>
            <Help label="Make titles while I play" text="Titles are made during the game, not after it. The game can freeze for moments at a time while each one is made, usually a few seconds. Everything else still waits." />
          </div>
        )}
      </div>
      {p && (
        <p className="fine" data-testid="perf-info">
          This PC: {p.cpus} processor threads{p.mem_total ? ` · memory ${fmtBytes(p.mem_free)} free of ${fmtBytes(p.mem_total)}` : ''}
          {p.waiting_for_memory ? ' (extra renders wait until more is free)' : ''} · video encoder: {p.encoder}
          {speeds ? ` · renders so far: ${speeds}` : ' · render speed is measured as clips render, for the time estimates'}
        </p>
      )}
      <GpuSupport />
    </section>
  )
}

const ON = { gpu: 'graphics card', cpu: 'CPU' }
const TASKS = [['titles', 'Titles'], ['scan', 'Deep scan'], ['captions', 'Captions']] as const

/** Settings › Performance › Graphics card: what runs on it, the GPU support download for Whisper (4.36), and which
 *  side each Whisper task runs on (4.37). */
export function GpuSupport() {
  const toast = useToast()
  const ask = useConfirm()
  const g = usePoll(() => api(Gpu, '/api/gpu'), 30_000)
  const refreshGpu = g.refresh
  const [jobId, setJobId] = useState<string>()
  const dl = useJob(jobId)
  useEffect(() => {
    if (!jobId || !dl.job || dl.job.status === 'running') return
    if (dl.job.status === 'done') toast('GPU support is installed: Whisper runs on the graphics card.')
    else if (dl.job.error) toast(dl.job.error, 'err')
    setJobId(undefined)
    void refreshGpu()
  }, [jobId, dl.job, refreshGpu, toast])
  const d = g.data
  if (!d) return null
  async function install() {
    if (!await ask({ title: 'Download GPU support?', ok: 'Download', body: d!.nvidia
      ? `NVIDIA's CUDA libraries for Whisper, about ${(d!.download_mb / 1000).toFixed(1)} GB, once. Titles, captions and Deep scan then run on your ${d!.nvidia}, several times faster.`
      : `Whisper for your ${d!.card}, about ${(d!.download_mb / 1000).toFixed(1)} GB, once. Titles and Deep scan then run on the card and use far less CPU. Captions stay on the CPU, where their words and timing are more exact. A bigger Whisper model downloads the first time it's used.` })) return
    try {
      setJobId((await api(JobStarted, '/api/gpu/install', {})).job)
    } catch (e) {
      toast(errText(e), 'err')
    }
  }
  async function remove() {
    if (!await ask({ title: 'Remove GPU support?', ok: 'Remove', danger: true, body: 'Whisper goes back to the CPU. You can download it again any time.' })) return
    try {
      await api(Gpu, '/api/gpu/remove', {})
    } catch (e) {
      toast(errText(e), 'err')
    }
    await g.refresh()
  }
  async function setMode(mode: string) {
    try {
      await api(Gpu, '/api/gpu/mode', { mode })
    } catch (e) {
      toast(errText(e), 'err')
    }
    await g.refresh()
  }
  const name = d.card || d.nvidia
  const whisper = d.whisper_gpu ? `on the ${d.nvidia}` : d.vulkan ? 'on the card or the CPU, by task' : 'on the CPU'
  return (
    <div className="fld" data-testid="gpu">Graphics card
      <p className="fine" data-testid="gpu-state">
        {name ? `${name}${d.vram_mb ? `, ${Math.round(d.vram_mb / 1024)} GB` : ''}` : 'No graphics card found'} · video {d.encoder && d.encoder !== 'CPU' ? `encoded on the GPU (${d.encoder})` : d.encoder === 'CPU' ? 'encoded on the CPU (no GPU encoder found)' : 'encoder checked at the first render'}
        {d.hw_decode ? ', decoded on the GPU when it can' : ', decoded on the CPU'} · Whisper {whisper}
        {' · '}<span data-testid="gpu-eraser">song eraser {d.song_eraser.where === 'gpu' ? 'on the graphics card' : d.song_eraser.where === 'cpu' ? 'on the processor'
          : d.song_eraser.can_gpu ? 'tried on the graphics card the first time it runs' : 'on the processor'}{d.song_eraser.why ? ` (${d.song_eraser.why})` : ''}</span>
      </p>
      {(d.vulkan || d.song_eraser.can_gpu) && (
        <>
          <div className="fld">{d.vulkan ? 'Whisper and the song eraser run on' : 'The song eraser runs on'}
            <Seg label="Whisper runs on" value={d.mode} onChange={v => void setMode(v)}
                 options={[['auto', 'Automatic', 'The graphics card where it helps, the processor where words have to be right or a game has the card busy. The song eraser is about 10 times quicker on the card, and goes back to it after a failure.'],
                           ['gpu', 'Graphics card', 'Everything on the graphics card: quickest, caption timing a little looser.'],
                           ['cpu', 'CPU', 'Everything on the processor: slower, leaves the graphics card to games.']]} />
          </div>
          <p className="fine" data-testid="gpu-routes">
            {d.mode === 'auto' && (d.vulkan ? 'Automatic puts titles and Deep scan on the card, keeps captions on the CPU, and moves titles to the CPU while the card is busy.' : '')}
            {d.mode === 'auto' && d.song_eraser.can_gpu && ' The song eraser goes on the card when it was quicker there, and not while a game has the card busy (it shares the card with Clip Radar\'s own Whisper). If it fails on the card, the card is tried again on a later export.'}
            {d.mode === 'gpu' && 'Everything goes on the card. Caption timing is looser there.'}
            {d.mode === 'cpu' && 'Everything stays on the CPU.'}
            {' '}Right now: CPU {Math.round(d.cpu_load)}%, card {Math.round(d.gpu_load)}%.
            {TASKS.map(([k, label]) => { const r = d.routes[k]; return r ? ` ${label}: ${ON[r.on]}, ${r.why}.` : '' }).join('')}
          </p>
        </>
      )}
      {d.song_eraser.slow && (
        <p className="fine" data-testid="gpu-eraser-slow">{d.song_eraser.slow}</p>
      )}
      {d.vulkan_off && (
        <p className="fine" data-testid="gpu-off">Whisper on the graphics card kept failing or ran slower than the sound, so the CPU has it for now. The card gets another try within 10 minutes.</p>
      )}
      {(d.can_download || (d.nvidia && !d.whisper_gpu)) && (
        <p className="row">
          <button className="btn primary" type="button" disabled={!!jobId} onClick={() => void install()} data-testid="gpu-install">
            {jobId ? `Downloading… ${Math.round((dl.job?.progress ?? 0) * 100)}%` : 'Download GPU support for Whisper'}
          </button>
          <span className="fine">
            About {(d.download_mb / 1000).toFixed(1)} GB, once. {d.nvidia
              ? `Whisper on your ${d.nvidia} makes titles, captions and Deep scan several times faster.`
              : `Whisper on your ${name} runs titles and Deep scan with far less CPU.`}
          </span>
        </p>
      )}
      {d.pack && <p className="row"><button className="btn" type="button" onClick={() => void remove()} data-testid="gpu-remove">Remove GPU support</button></p>}
    </div>
  )
}

/** Settings › Live clipping: the clip hotkey. */
export function HotkeyPanel({ status, refreshStatus }: { status: Status | undefined; refreshStatus: () => Promise<void> }) {
  const toast = useToast()
  const h = status?.hotkey
  const [enabledNow, setEnabledNow] = useState<boolean>()
  async function toggle(enabled: boolean) {
    setEnabledNow(enabled)
    try {
      await api(Hotkey, '/api/hotkey', { enabled })
    } catch (e) {
      toast(errText(e), 'err')
    }
    await refreshStatus()
    setEnabledNow(undefined)
  }
  const state = !h ? '' : !h.supported ? 'Only available in the Windows app.' : h.error ? h.error
    : h.registered ? 'Ready. Press it while live clipping is running.' : 'Off'
  return (
    <section className="panel set" aria-labelledby="set-live" data-testid="set-live">
      <header><h2 id="set-live">Live clipping</h2></header>
      <label className="chk">
        <input type="checkbox" checked={enabledNow ?? h?.enabled ?? true} disabled={!h?.supported} onChange={e => void toggle(e.target.checked)} />
        <span>Clip hotkey <kbd className="kbd">{h?.keys ?? 'Ctrl+Alt+C'}</kbd><small data-testid="hk-state">{state}</small></span>
      </label>
      <p className="fine">Works from any window while live clipping is running, so you can keep watching the stream or playing. You'll hear a short sound when the clip is taken.</p>
    </section>
  )
}

const TOOLS: Array<[name: string, key: 'ffmpeg' | 'ytdlp' | 'twitchdownloader' | 'whisper' | 'laughter' | 'music_remover' | 'song_eraser', what: string, get: string]> = [
  ['FFmpeg', 'ffmpeg', 'Cuts and renders video', 'ffmpeg'],
  ['yt-dlp', 'ytdlp', 'Downloads Twitch VODs and live streams', 'ytdlp'],
  ['TwitchDownloader', 'twitchdownloader', 'Gets chat replay for VODs', 'twitchdownloader'],
  ['Whisper', 'whisper', 'Captions, titles and Deep scan', ''],
  ['Laughter detector', 'laughter', 'Hears laughter, screams and cheering', 'laughter'],
  ['Song eraser', 'song_eraser', 'Export VOD and Segments: Erase song takes a song out, singing and all, and keeps talking and game sound (TIGER, about 7 MB)', 'song_eraser'],
  ['Music remover (older)', 'music_remover', 'Keeps only voices, so a song\'s singing stays. Used to mute only the voice when a word is censored, and for Erase song without the song eraser (UVR-MDX-NET-Voc_FT, about 64 MB)', 'music_remover'],
]

/** Settings › Downloads and tools: download quality, browser cookies, and the tools Clip Radar uses. */
export function ToolsPanel({ status, refreshStatus }: { status: Status | undefined; refreshStatus: () => Promise<void> }) {
  const toast = useToast()
  const [maxh, setMaxh] = useState(() => getPref('maxh', '1080'))
  const [cookies, setCookies] = useState(() => getPref('cookies', ''))
  const [jobId, setJobId] = useState<string>()
  const setup = useJob(jobId)
  const canGet = !!status?.can_download_tools && !jobId

  useEffect(() => {
    if (!jobId || !setup.job || setup.job.status === 'running') return
    if (setup.job.status === 'done') toast('Tools are ready.')
    else if (setup.job.error) toast(setup.job.error, 'err')
    setJobId(undefined)
    void refreshStatus()
  }, [jobId, setup.job, refreshStatus, toast])

  async function get(want: string[]) {
    try {
      setJobId((await api(JobStarted, '/api/setup_tools', { want })).job)
      toast('Downloading tools…')
    } catch (e) {
      toast(errText(e), 'err')
    }
  }
  return (
    <section className="panel set" aria-labelledby="set-tools" data-testid="set-tools">
      <header><h2 id="set-tools">Downloads and tools</h2></header>
      <div className="form-grid two">
        <label>Download quality
          <select className="input" value={maxh} onChange={e => { setMaxh(e.target.value); setPref('maxh', e.target.value) }}>
            <option value="720">720p (faster)</option><option value="1080">1080p</option><option value="1440">1440p</option>
            <option value="0">Best available</option>
          </select>
        </label>
        <label>Use cookies from
          <select className="input" value={cookies} onChange={e => { setCookies(e.target.value); setPref('cookies', e.target.value) }}>
            <option value="">No browser</option><option value="firefox">Firefox</option><option value="chrome">Chrome</option>
            <option value="edge">Edge</option><option value="brave">Brave</option><option value="opera">Opera</option>
          </select>
          <span className="hint">Older way to reach subscriber-only VODs. Twitch sign-in above is easier and is used first.</span>
        </label>
      </div>
      <div className="table-scroll"><table className="table compact static" data-testid="tool-table">
        <tbody>
          {TOOLS.map(([name, key, what, k]) => {
            const ok = !!status?.[key]
            return (
              <tr key={key}>
                <td><span className="row"><span className={`src-dot ${ok ? 'on' : 'warn'}`} aria-hidden="true" />{name}</span></td>
                <td className="muted">{!status ? '' : ok ? what : 'Not installed'}</td>
                <td className="r">{!ok && k && status?.can_download_tools &&
                  <button className="btn sm" disabled={!canGet} onClick={() => void get([k])}>Download</button>}</td>
              </tr>
            )
          })}
        </tbody>
      </table></div>
      {setup.job && setup.job.status === 'running' && (
        <div className="job" aria-live="polite">
          <span className="small">{setup.job.step || 'Downloading tools'} {Math.round(setup.job.progress * 100)}%</span>
          <div className="meter wide"><i style={fill(setup.job.progress)} /></div>
        </div>
      )}
      <div className="row">
        <button className="btn" disabled={!canGet} onClick={() => void get(['ytdlp'])}>Update downloader</button>
        <span className="muted small">Use this if Twitch downloads start failing.</span>
      </div>
    </section>
  )
}

/** Settings › About, with Uninstall when Clip Radar was installed with Setup. */
export function AboutPanel() {
  const toast = useToast()
  const confirm = useConfirm()
  const storage = usePoll(() => api(Storage, '/api/storage'), 10 * 60_000)
  const [gone, setGone] = useState(false)
  async function uninstall() {
    if (!await confirm({ title: 'Uninstall Clip Radar?', ok: 'Uninstall', danger: true,
      body: 'Clip Radar will close and the Windows uninstaller will open. It asks whether to keep your history (kept unless you say), and asks before deleting your VODs and clips.' })) return
    try {
      await api(Ok, '/api/uninstall', {})
      setGone(true)
    } catch (e) {
      toast(errText(e), 'err')
    }
  }
  return (
    <section className="panel set" aria-labelledby="set-about" data-testid="set-about">
      <header><h2 id="set-about">About</h2></header>
      <div className="row">
        <span className="grow">Made for streamers. Not affiliated with Twitch or TikTok.</span>
        {storage.data?.uninstaller && !gone && <button className="btn danger" onClick={() => void uninstall()}>Uninstall…</button>}
      </div>
      {gone && <p className="notice" role="status">Uninstalling Clip Radar. Follow the uninstaller window.</p>}
      <ErrorLogBlock />
      <DiagnosticsBlock />
    </section>
  )
}

/** Every failure Clip Radar has recorded (errors.jsonl), to attach to a bug report or look into later. */
function ErrorLogBlock() {
  const toast = useToast()
  const log = usePoll(() => api(ErrorLog, '/api/errors'), 60_000)
  const items = log.data?.items ?? []
  async function copy() {
    try {
      await navigator.clipboard.writeText(items.map(e => JSON.stringify(e)).join('\n'))
      toast(`Copied ${items.length} error${items.length === 1 ? '' : 's'}`)
    } catch {
      toast("Couldn't copy. Open the logs folder and attach errors.jsonl instead.", 'err')
    }
  }
  async function open() {
    try { await api(Ok, '/api/open_folder', { folder: 'logs' }) } catch (e) { toast(errText(e), 'err') }
  }
  return (
    <div className="fld" data-testid="error-log">Error log
      <p className="fine">
        Clip Radar writes down every failure (downloads, renders, live clipping, the app itself) with what it was
        doing, so problems can be fixed later. {log.data && (items.length
          ? `${items.length === 50 ? 'The last 50' : items.length} recorded${log.data.session ? `, ${log.data.session} since Clip Radar started` : ''}.`
          : 'Nothing has gone wrong so far.')}
        {log.data?.path && <> File: <code className="errpath">{log.data.path}</code> (with clipradar.log, everything the app prints).</>}
      </p>
      {items.length > 0 && (
        <ul className="errlist" data-testid="error-list">
          {items.slice(0, 5).map((e, i) => <li key={i}><span className="muted">{e.at} · {e.where}</span> {e.message}</li>)}
        </ul>
      )}
      <div className="row wrap">
        <button className="btn sm" onClick={() => void open()}>Open logs folder</button>
        {items.length > 0 && <button className="btn sm" data-testid="copy-errors" onClick={() => void copy()}>Copy recent errors</button>}
      </div>
    </div>
  )
}

const DiagnosticSettings = z.object({ limit_mb: z.number(), dropped: z.number(), write_failures: z.number() })
const DiagnosticExport = z.object({ path: z.string() })

function DiagnosticsBlock() {
  const toast = useToast()
  const [settings, setSettings] = useState<z.infer<typeof DiagnosticSettings>>()
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let active = true
    void api(DiagnosticSettings, '/api/diagnostics', {}).then(v => { if (active) setSettings(v) }).catch(() => {})
    return () => { active = false }
  }, [])
  async function save(limit_mb: number) {
    try { setSettings(await api(DiagnosticSettings, '/api/diagnostics', { limit_mb })) }
    catch (e) { toast(errText(e), 'err') }
  }
  async function make() {
    setBusy(true)
    try {
      const r = await api(DiagnosticExport, '/api/diagnostics/export', {})
      toast(`Saved ${r.path.split(/[\\/]/).pop()}. It's in the diagnostics folder inside Logs.`)
    } catch (e) { toast(errText(e), 'err') }
    finally { setBusy(false) }
  }
  return (
    <div className="fld" data-testid="ai-diagnostics">AI diagnostics
      <p className="fine">Clip Radar keeps a local activity timeline, resource readings, errors and suspicious behavior
        even when you don't see an error. Export a ZIP for Claude or Codex to investigate.
        Authentication data and URLs are redacted where possible; review the ZIP before sharing it. No automatic uploads.</p>
      <label className="fld inline">Diagnostic journal size
        <select aria-label="Diagnostic journal size" aria-describedby="diagnostics-size-hint" className="input" value={settings?.limit_mb ?? 64}
          disabled={!settings || busy} onChange={e => void save(Number(e.target.value))}>
          {[16, 64, 128].map(n => <option key={n} value={n}>{n} MB</option>)}
        </select>
      </label>
      <p id="diagnostics-size-hint" className="fine">Limits activity and performance journals only. Older segments are compressed and replaced; error logs and exported ZIPs are separate.</p>
      {settings && (settings.dropped > 0 || settings.write_failures > 0) && <p className="fine">Diagnostic recorder: {settings.dropped} dropped events, {settings.write_failures} write failures this session.</p>}
      <div className="row wrap">
        <button className="btn" disabled={!settings || busy} onClick={() => void make()}>{busy ? 'Exporting…' : 'Export AI Diagnostics'}</button>
        {!settings && <span className="fine">Available on the PC running Clip Radar.</span>}
      </div>
    </div>
  )
}
