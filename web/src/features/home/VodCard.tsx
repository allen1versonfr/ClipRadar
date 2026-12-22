import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { JobStarted, Ok, Picked, Ref, type Status } from '../../api/schemas'
import { ClipLengthRange, lengthRange, presetLengthRange } from '../../components/ClipLengthRange'
import { CancelButton } from '../../components/CancelButton'
import { Help, RANK_BY_TIP, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { go, reviewUrl } from '../../handoff'
import { useJob } from '../../hooks/useJob'
import { getPref, renderOpts, setPref } from '../../prefs'
import { fmtLeft } from '../exports/renderStatus'
import { fill } from '../../format'

const COUNTS = ['0', '5', '10', '15', '20', '25', '30', '35', '40', '45', '50', '55', '60', '70', '80', '90', '100']
/** 5.45.0: changing it here didn't change a stream already open in Results, and nothing said so. */
export const STREAM_TYPE_TIP = 'What kind of stream the next Find clips looks at: it sets what counts as a moment and how long clips are. '
  + 'A stream already open in Results keeps its own. Change that one in Results › Detection settings.'
export const PRESETS: Array<[string, string]> = [['any', 'Any stream'], ['gaming', 'Gaming'], ['irl', 'IRL / Just Chatting'],
  ['reactions', 'Reactions'], ['interviews', 'Interviews'], ['podcasts', 'Podcasts']]
// a stream type moves "Rank by" to where that kind of stream's moments show best (as in the original page)
const PRESET_CHAT: Record<string, number> = { any: 60, gaming: 55, irl: 65, reactions: 50, interviews: 50, podcasts: 45 }
// "The video is": short choices, so the closed select never cuts one off, and what each does underneath
// 5.35.0: behind a "?" next to the setting (it was a line under it that changed with the choice)
const WHOLE_HELP = 'Automatic: an X video under 3 minutes is taken as a clip; anything else is searched for clips. ' +
  'A stream or long video: find the clips in it. Already a clip: just add captions and crop it.'

/** A setting kept under its vc_ key, so it's there next time. */
function usePref<T>(key: string, fallback: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => getPref(key, fallback))
  return [v, (nv: T) => { setV(nv); setPref(key, nv) }]
}

const optNum = (s: string) => (s === '' ? undefined : Number(s))

const DEEP_HELP = 'Also transcribes the whole stream to find quiet funny lines that chat and volume miss. Takes longer '
  + '(Moments shows how long, and the time left); you can start reviewing right away.'

const SCREEN_CHAT_HELP = "A reposted VOD has no chat to read, but the streamer's chat box is often still in the picture. Clip Radar finds it, "
  + "follows it when it's moved or resized, and ranks moments higher where it suddenly speeds up. It measures speed, not words. "
  + 'It looks at a picture every few seconds, while the sound is listened to, so it adds little time.'

export function VodCard({ status, source, onSource, start = 0 }: { status: Status | undefined; source: string; onSource: (s: string) => void; start?: number }) {
  const toast = useToast()
  const [count, setCount] = usePref('count2', '0')
  const [length, setLength] = usePref('length2', '0')
  const [cw, setCw] = usePref<number | string>('cw', 60)
  const [preset, setPreset] = usePref('preset', 'any')
  const [sens, setSens] = usePref('sens', 'normal')
  const [deep, setDeep] = usePref('deep', false)
  const [events, setEvents] = usePref('events', true)
  const [screenChat, setScreenChat] = usePref('screenChat', true)
  const [deepModel, setDeepModel] = usePref('deepModel', 'auto')
  const [useEmotes, setUseEmotes] = usePref('useEmotes', true)
  const [delay, setDelay] = usePref('delay2', '')
  const [minLen, setMinLen] = usePref('minLen', '')
  // already a clip (an X post cut from a stream): the whole video, just captioned and cropped
  const [whole, setWhole] = usePref('whole', 'auto')
  const [maxLen, setMaxLen] = usePref('maxLen', '')
  const [chatFile, setChatFile] = useState('')
  const [jobId, setJobId] = useState<string>()
  const [startError, setStartError] = useState('')
  const [starting, setStarting] = useState(false)
  const { job, running } = useJob(jobId)
  const noWhisper = status?.whisper === false
  const noLaughter = status?.laughter === false

  useEffect(() => {
    if (!job || job.id !== jobId) return
    if (job.status === 'done') {
      const p = Ref.safeParse(job.result)
      if (p.success && p.data.pid) go(reviewUrl(p.data.pid))
      else toast('The video is ready. Open it from Recent.')
    }
  }, [job, jobId, toast])

  // the parent asks for a start (a Recent row was picked): find clips in what's now in the box
  useEffect(() => {
    if (start > 0) void findClips()
  }, [start])

  async function browse(kind: 'video' | 'chat') {
    try {
      const r = await api(Picked, '/api/pick_file', { kind })
      if (r.path) kind === 'video' ? onSource(r.path) : setChatFile(r.path)
    } catch { /* the picker was closed */ }
  }

  async function findClips() {
    const src = source.trim().replace(/^"(.*)"$/, '$1')
    if (!src) return
    if (status?.ffmpeg === false) { toast('Download the missing tools first.', 'err'); return }
    setPref('src', src)
    setStartError('')
    setStarting(true)
    try {
      const r = await api(JobStarted, '/api/analyze', {
        source: src, chat_file: chatFile, count: Number(count), length: Number(length), chat_weight: Number(cw),
        detect: { preset, sensitivity: sens, min_len: optNum(minLen), max_len: optNum(maxLen), chat_delay: delay === '' ? 'auto' : Number(delay) },
        emotes: useEmotes, max_height: Number(getPref('maxh', '1080')), cookies: getPref('cookies', ''), events: events && !noLaughter,
        screen_chat: screenChat, deep_scan: deep && !noWhisper, deep_model: deepModel, language: renderOpts().language,
        whole: whole === 'yes' ? true : whole === 'no' ? false : 'auto',
      })
      setJobId(r.job)
    } catch (e) {
      setStartError(e instanceof Error ? e.message : String(e))
    }
    setStarting(false)
  }

  const err = startError || (job?.status === 'error' ? job.error ?? 'Something went wrong.' : '')
  const [lo, hi] = lengthRange(Number(length), { min_len: optNum(minLen), max_len: optNum(maxLen) }, presetLengthRange(preset))
  const setSummary = [PRESETS.find(p => p[0] === preset)?.[1], count === '0' ? 'automatic number of clips' : `${count} clips`, `${lo} to ${hi} s long`,
    deep && !noWhisper && 'deep scan'].filter(Boolean).join(' · ')
  return (
    <section className="panel source hero" aria-labelledby="vod-h">
      <header>
        <h2 id="vod-h">Clip a stream or video</h2>
        <p className="muted">Paste a link from Twitch, YouTube or X, or pick a file on your PC. Clip Radar finds the best moments.</p>
      </header>
      <div className="row">
        <input className="input grow" data-testid="source-input" aria-label="Video link or file" spellCheck={false} autoComplete="off"
               placeholder="Twitch, YouTube or X link, or a video file" value={source}
               onChange={e => onSource(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') void findClips() }} />
        <button className="btn" onClick={() => browse('video')}>Browse…</button>
        <button className="btn primary" data-testid="find-clips" disabled={starting} onClick={() => void findClips()}>{whole === 'yes' ? 'Open the clip' : 'Find clips'}</button>
      </div>
      <details className="adv home-set">
        <summary>Settings <span className="muted">{setSummary}</span></summary>
      <div className="form-grid">
        <label className="span2"><span className="th-help">The video is<Help label="The video is" text={WHOLE_HELP} /></span>
          <select className="input" data-testid="whole" value={whole} onChange={e => setWhole(e.target.value)}>
            <option value="auto">Automatic</option>
            <option value="no">A stream or long video</option>
            <option value="yes">Already a clip</option>
          </select>
        </label>
        <label>Clips to suggest
          <select className="input" value={count} disabled={whole === 'yes'} onChange={e => setCount(e.target.value)}>
            {COUNTS.map(c => <option key={c} value={c}>{c === '0' ? 'Automatic' : c}</option>)}
          </select>
        </label>
        <ClipLengthRange disabled={whole === 'yes'}
                         value={lengthRange(Number(length), { min_len: optNum(minLen), max_len: optNum(maxLen) }, presetLengthRange(preset))}
                         onChange={([min, max]) => { setLength('0'); setMinLen(String(min)); setMaxLen(String(max)) }} />
        <label>Rank by
          <span className="range-row"><span className="tiny">Audio</span>
            <Tip text={RANK_BY_TIP}><input type="range" min={0} max={100} step={5} value={cw} aria-label="Chat versus audio" onChange={e => setCw(Number(e.target.value))} /></Tip>
            <span className="tiny">Chat</span></span>
        </label>
        <label>Stream type <Help text={STREAM_TYPE_TIP} label="Stream type" />
          <select className="input" value={preset} onChange={e => { setPreset(e.target.value); setCw(PRESET_CHAT[e.target.value] ?? 60) }}>
            {PRESETS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label>How many moments
          <select className="input" value={sens} onChange={e => setSens(e.target.value)}>
            <option value="fewer">Fewer, stronger</option><option value="normal">Normal</option><option value="more">More</option>
          </select>
        </label>
      </div>
      <label className="chk">
        <input type="checkbox" checked={deep && !noWhisper} disabled={noWhisper} onChange={e => setDeep(e.target.checked)} />
        {/* 5.38.0: the long note behind the ? so Find clips stays in sight */}
        <span><span className="chk-head">Deep scan{!noWhisper && <Help label="Deep scan" text={DEEP_HELP} />}</span><small>{noWhisper ? "Needs Whisper, which isn't available in this install."
          : 'Also finds quiet funny lines.'}</small></span>
      </label>
      <details className="adv">
        <summary>Advanced</summary>
        <div className="form-grid">
          <label className="span2">Chat log file
            <span className="row"><input className="input grow" placeholder="Optional, for local videos" spellCheck={false} value={chatFile}
                                         onChange={e => setChatFile(e.target.value)} />
              <button className="btn" onClick={() => browse('chat')}>Browse…</button></span>
          </label>
          <label>Chat delay (sec)<input className="input" type="number" min={0} max={30} placeholder="Auto" value={delay} onChange={e => setDelay(e.target.value)} /></label>
          <label>Deep scan accuracy
            <select className="input" value={deepModel} onChange={e => setDeepModel(e.target.value)}>
              <option value="auto">Automatic</option><option value="base">Fast</option><option value="small">Balanced</option>
              <option value="large-v3">Best (needs a GPU, 3 GB download)</option>
            </select>
          </label>
          <label className="chk span2"><input type="checkbox" checked={useEmotes} onChange={e => setUseEmotes(e.target.checked)} />
            <span>Recognise 7TV, BetterTTV and FrankerFaceZ emotes<small>Downloads the channel's emote names (cached for a day).</small></span></label>
          <label className="chk span2"><input type="checkbox" checked={events && !noLaughter} disabled={noLaughter} onChange={e => setEvents(e.target.checked)} />
            <span>Listen for laughter, screams and cheering<small>{noLaughter ? "The laughter detector isn't installed in this copy." : 'Adds about a minute per hour of video.'}</small></span></label>
          <label className="chk span2"><input type="checkbox" data-testid="screen-chat" checked={screenChat} onChange={e => setScreenChat(e.target.checked)} />
            <span><span className="chk-head">Use the chat in the picture<Help label="Use the chat in the picture" text={SCREEN_CHAT_HELP} /></span>
              <small>For videos without chat, like VODs reposted to YouTube.</small></span></label>
        </div>
      </details>
      </details>
      {jobId && (running || job?.status === 'done') && (
        <div className="job" data-testid="vod-job" role="status">
          <div className="job-top">
            <span>{job?.step || 'Starting'}</span>
            <span className="tnum muted">{job ? `${Math.round(job.progress * 100)}%${job.eta != null ? ' · ' + fmtLeft(job.eta) : ''}` : ''}</span>
            {running && job && <CancelButton job={job} className="link" testId="vod-cancel" />}
          </div>
          <span className="meter wide" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((job?.progress ?? 0) * 100)}>
            <i style={fill(job?.progress ?? 0)} />
          </span>
          {job && job.log.length > 0 && <pre className="job-log">{job.log.slice(-4).join('\n')}</pre>}
        </div>
      )}
      {err && <p className="err-tx" role="alert" data-testid="vod-error">{err}</p>}
    </section>
  )
}
