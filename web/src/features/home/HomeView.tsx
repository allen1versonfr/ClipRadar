import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client'
import { JobStarted, Ok, Overview, type QueueSummary, Recent, type Status } from '../../api/schemas'
import { Seg } from '../../components/Seg'
import { useToast } from '../../components/Toasts'
import { useJob } from '../../hooks/useJob'
import { usePoll } from '../../hooks/usePoll'
import { getPref, setPref } from '../../prefs'
import { Counts } from './Counts'
import { linkKind, type Mode } from './link'
import { useLive } from './LiveCard'
import { RunningNow } from './RunningNow'
import { Streams } from './Streams'
import { TargetsCard } from './TargetsCard'
import { useVod } from './VodCard'
import { ObsFolder } from './ObsFolder'

const MODES: Array<[Mode, string, string]> = [
  ['vod', 'Finished video', 'A past stream, a YouTube or X video, or a file on your PC. Clip Radar goes through all of it and suggests clips.'],
  ['live', 'Live right now', "A Twitch or YouTube stream that's on air. Clips turn up while it goes on, and you can clip more than one stream at once. "
    + 'To clip a streamer every time they go live, add them under Watching for.']]

/** 6.21.0: one box for any link (docs/plans/fresh-look.md §3). The switch follows the link, and can be flipped by hand. */
export function HomeView({ status, refreshStatus, queue }: { status: Status | undefined; refreshStatus: () => Promise<void>; queue?: QueueSummary | undefined }) {
  const [mode, setModeState] = useState<Mode>(() => getPref<Mode>('homeMode', 'vod'))
  const [link, setLinkState] = useState(() => getPref(getPref<Mode>('homeMode', 'vod') === 'vod' ? 'src' : getPref('liveReplay', false) ? 'liveReplaySrc' : 'liveSrc', ''))
  const [open, setOpen] = useState(false)
  const setMode = (m: Mode) => { setModeState(m); setPref('homeMode', m) }
  const live = useLive(status)
  const vod = useVod(status, path => setLink(path))
  const way = mode === 'live' ? live : vod
  const replaying = mode === 'live' && live.replay

  function setLink(v: string) {
    setLinkState(v)
    const kind = linkKind(v)
    // only when the link becomes another kind: a switch you flipped by hand stays while you fix a typo
    if (!kind || kind === linkKind(link)) return
    if (kind === 'live') { live.setReplay(false); setMode('live') }
    else if (!replaying) setMode('vod')          // a replay reads a finished video on purpose
  }

  const recent = usePoll(useCallback(() => api(Recent, '/api/recent'), []), 30_000)
  const counts = usePoll(useCallback(() => api(Overview, '/api/overview'), []), 15_000)
  const toast = useToast()
  const again = (src: string) => { setLinkState(src); setMode('vod'); void vod.start(src) }
  async function removeRecent(src: string) {
    try { await api(Ok, '/api/recent/remove', { source: src }) } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    await recent.refresh()
  }
  const go = () => void way.start(link)
  return (
    <section className="home" aria-labelledby="home-h">
      <ToolsBanner status={status} refreshStatus={refreshStatus} />
      <section className="hero" aria-labelledby="home-h">
        <h1 id="home-h">Drop a stream in</h1>
        <div className="hero-box">
          <input className="input" data-testid="source-input" aria-label="Video link or file" spellCheck={false} autoComplete="off"
                 placeholder={replaying ? "A video file, or a past broadcast you've opened before"
                   : mode === 'live' ? 'twitch.tv/name, or a YouTube live link' : 'Twitch, YouTube or X link, or a video file'}
                 value={link} onChange={e => setLink(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') go() }} />
          <button className="btn" onClick={vod.browse}>Browse…</button>
          <button className="btn primary" data-testid="find-clips" disabled={way.busy} onClick={go}>{way.label}</button>
        </div>
        <div className="hero-set">
          <Seg label="What the link is" value={mode} options={MODES} onChange={m => setMode(m as Mode)} />
          <span className="hero-sum" data-testid="home-summary">{way.summary}</span>
          <button className="btn sm" aria-expanded={open} aria-controls="home-settings" onClick={() => setOpen(!open)} data-testid="home-change">{open ? 'Done' : 'Change'}</button>
        </div>
        {open && <div className="panel source hero-panel" id="home-settings" role="group" data-testid="home-settings"
                      aria-label={mode === 'live' ? 'Live clipping settings' : 'Finished video settings'}>{way.settings}</div>}
        {mode === 'vod' && !status?.remote && <ObsFolder />}
        {vod.below}
        {mode === 'live' && live.below}
      </section>
      <Counts recent={recent.data} counts={counts.data} queue={queue} onOpen={again} />
      <RunningNow />
      <div className="home-cols">
        <Streams list={recent.data} error={recent.error} onOpen={again} onRemove={src => void removeRecent(src)} />
        <TargetsCard />
      </div>
    </section>
  )
}

/** FFmpeg, yt-dlp or TwitchDownloader missing: offer to download them (or say what to install). */
function ToolsBanner({ status, refreshStatus }: { status: Status | undefined; refreshStatus: () => Promise<void> }) {
  const toast = useToast()
  const [jobId, setJobId] = useState<string>()
  const { job, running } = useJob(jobId)
  useEffect(() => { if (job?.status === 'done') void refreshStatus() }, [job?.status, refreshStatus])
  if (!status) return null
  const missing: Array<[string, string]> = []
  if (!status.ffmpeg) missing.push(['ffmpeg', 'FFmpeg'])
  if (!status.ytdlp) missing.push(['ytdlp', 'yt-dlp'])
  if (!status.twitchdownloader) missing.push(['twitchdownloader', 'TwitchDownloader'])
  if (!missing.length) return null
  if (!status.can_download_tools && status.ffmpeg) return null

  async function download() {
    try {
      const r = await api(JobStarted, '/api/setup_tools', { want: missing.map(m => m[0]) })
      setJobId(r.job)
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
  }
  const names = missing.map(m => m[1]).join(', ')
  return (
    <div className="notice" role="status" data-testid="tools-banner">
      {status.can_download_tools ? <>
        <div><b>{names} {missing.length === 1 ? 'is' : 'are'} missing.</b> Clip Radar needs {missing.length === 1 ? 'it' : 'them'} to
          download and cut video (about {status.ffmpeg ? 40 : 130} MB).
          {running && job && <> Downloading… {Math.round(job.progress * 100)}%</>}
          {job?.status === 'error' && <span className="err-tx"> {job.error}</span>}</div>
        <button className="btn primary" disabled={running} onClick={() => void download()}>Download</button>
      </> : <div><b>FFmpeg is missing.</b> Install FFmpeg and add it to your PATH, then restart Clip Radar.</div>}
    </div>
  )
}
