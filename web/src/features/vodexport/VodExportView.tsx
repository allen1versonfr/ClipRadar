import { type RefObject, useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { Estimate, Job, JobStarted, Ok, Picked, PreviewCopy, SegAdded, SegSaved, Segments, VodCleared, VodExport, VodOpened, VodYoutube, type MusicSpan, type VodExportVideo, type VodFlag } from '../../api/schemas'
import { CancelButton } from '../../components/CancelButton'
import { ContextMenu, type MenuAt, type MenuItem } from '../../components/ContextMenu'
import { useConfirm } from '../../components/Confirm'
import { Glyph } from '../../components/Glyph'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { usePoll } from '../../hooks/usePoll'
import { fill, plural } from '../../format'
import { getPref, renderOpts, setPref } from '../../prefs'
import { fmtTime } from '../exports/renderStatus'
import { cantSplit, splitName } from '../segments/model'
import { ACTIONS, clampInside, covered, isSongSource, musicSummary, parentOf, sentParts, songSource, spanLabel, type MusicAction, type SentPart, type Song } from './spans'
import { type Box, VodTimeline, type VodTimelineHandle, ZoomButtons } from './VodTimeline'
import { SpellHint } from '../spelling/SpellHint'
import { ThumbnailPanel } from '../thumbnail/ThumbnailPanel'
import { useCopy } from '../exports/Posting'

const loadView = () => api(VodExport, '/api/vodexport')
const err = (e: unknown) => (e instanceof Error ? e.message : String(e))

// 5.7.4: what each choice does, shown when the pointer rests on it
const WORDS: Array<[string, string, string]> = [
  ['mute', 'Mute', 'The flagged word is silent, and the sound around it plays.'],
  ['bleep', 'Bleep', 'A 1 kHz bleep plays over the flagged word, like TV.']]
const SIZES: Array<[string, string, string]> = [
  ['source', 'Original', "The video's own size. Its picture is copied as it is, without being made again: a few minutes for each hour of stream."],
  ['1080', '1080p', 'Made again at 1080p: every frame encoded, so it takes much longer than Original. A smaller file only if the video is bigger than 1080p.'],
  ['720', '720p', 'Made again at 720p: a smaller file, every frame encoded (on the graphics card when there is one).'],
  ['480', '480p', 'Made again at 480p: the smallest file, every frame encoded.']]
const QUALITY: Array<[string, string, string]> = [
  ['fast', 'Fast', 'Quickest to make: the picture is a little softer and the file a little smaller (x264 "veryfast" at CRF 22, or NVENC p3).'],
  ['balanced', 'Balanced', 'The default: close to Best, in about a third of the time (x264 "faster" at CRF 19, or NVENC p4).'],
  ['high', 'Best', 'The sharpest picture, and the slowest to make: often two to three times Balanced (x264 "slow" at CRF 18, or NVENC p7).']]
/** Export VOD's choices (Segments uses size and quality too). No captions since 5.1.2: YouTube makes its own. */
export interface Choices { words: string; size: string; quality: string; model: string; language: string }
export const DEFAULTS: Choices = { words: 'mute', size: 'source', quality: 'balanced', model: '', language: '' }
export { SIZES, QUALITY }

/** Export VOD: a whole video saved as one file, with its music and flagged words dealt with (no captions since 5.1.2:
 *  YouTube makes its own). */
export function VodExportView() {
  const toast = useToast()
  const poll = usePoll(loadView, 2000)
  const vids = poll.data?.videos ?? []
  const [pick, setPick] = useState<string>(() => getPref('vodxVideo', ''))
  const [opening, setOpening] = useState('')
  const [parts, setParts] = useState<string[] | null>(null)
  // 6.13.0: the recording you had picked, once its finished export has taken its place
  const sel = vids.find(v => v.pid === pick) ?? vids.find(v => !!pick && v.cleaned === pick) ?? vids[0]
  const choose = (pid: string) => { setPick(pid); setPref('vodxVideo', pid) }

  async function open(body: { pid?: string; path?: string }, label: string) {
    setOpening(label)
    try {
      const r = await api(VodOpened, '/api/vodexport/open', body)
      choose(r.pid)
      await poll.refresh()
    } catch (e) { toast(err(e), 'err') }
    setOpening('')
  }
  /** Clear list (5.8.7): every video off the list. Nothing is deleted; one with something running stays. */
  const confirm = useConfirm()
  async function clearList() {
    const running = vids.filter(v => busy(v)).length
    const body = [`Takes ${vids.length === 1 ? 'the video' : `all ${vids.length} videos`} off this list. Nothing is deleted:`
      + ' the files stay on this PC (under On this PC, to open again), with their music scans and flagged words.',
      running ? `${running === 1 ? 'The one' : `The ${running}`} with something running stay${running === 1 ? 's' : ''}; stop ${running === 1 ? 'it' : 'them'} first to clear ${running === 1 ? 'it' : 'them'} too.` : ''].filter(Boolean).join(' ')
    if (!await confirm({ title: 'Clear the list?', body, ok: 'Clear list' })) return
    try {
      const r = await api(VodCleared, '/api/vodexport/clear', {})
      toast(`Cleared ${plural(r.closed, 'video')}.` + (r.busy ? ` ${plural(r.busy, 'video')} with something running stayed.` : ''))
    } catch (e) { toast(err(e), 'err') }
    await poll.refresh()
  }
  async function addPart() {
    try {
      const { path } = await api(Picked, '/api/pick_file', { kind: 'video' })
      if (path) setParts(list => list?.includes(path) ? list : [...(list ?? []), path])
    } catch (e) { toast(err(e), 'err') }
  }

  async function combine() {
    if (!parts || parts.length < 2) return
    setOpening('combine')
    try {
      const { job } = await api(JobStarted, '/api/vodexport/combine', { paths: parts })
      let status = await api(Job, `/api/job/${job}`)
      while (status.status === 'running') {
        await new Promise(resolve => setTimeout(resolve, 1000))
        status = await api(Job, `/api/job/${job}`)
      }
      const result = status.result as { pid?: string } | undefined
      if (status.status !== 'done' || !result?.pid) throw new Error(status.error || 'The recording could not be combined.')
      choose(result.pid)
      setParts(null)
      await poll.refresh()
      toast('Combined recording is ready.')
    } catch (e) { toast(err(e), 'err') }
    finally { setOpening('') }
  }

  async function browse() {
    const path = (await api(Picked, '/api/pick_file', { kind: 'video' }).catch(() => undefined))?.path
    if (path) await open({ path }, 'file')
  }

  return (
    <section className="vodx" aria-labelledby="vodx-title">
      <header className="view-head">
        <h1 id="vodx-title">Export VOD</h1>
        <span className="muted">A whole video as one file, with its music and flagged words dealt with. YouTube adds captions itself.</span>
        {vids.length > 0 && (
          <Tip text="Takes every video off this list. Nothing is deleted: the files stay on this PC and can be opened again. A video exporting or being scanned stays.">
            <button className="btn ghost" data-testid="vodx-clear" onClick={() => void clearList()}>Clear list</button>
          </Tip>)}
      </header>
      {poll.error && <p className="banner err" role="alert">{poll.error}</p>}
      {!poll.data && !poll.error && <p className="muted pad">Loading…</p>}
      {poll.data && (
        <div className="vodx-split">
          <div className="vodx-side">
            {vids.length > 0 && (
              <ul className="vodx-list" aria-label="Videos ready to export">
                {vids.map(v => (
                  <li key={v.pid}>
                    <button className={`vodx-vid${v.pid === sel?.pid ? ' on' : ''}`} aria-current={v.pid === sel?.pid} data-testid="vodx-video" onClick={() => choose(v.pid)}>
                      <span className="t1">{v.title || 'Untitled video'}</span>
                      <span className="t2 tnum">{fmtTime(v.duration)}{v.export_job?.status === 'running' ? ' · exporting'
                        : v.cleaned ? ' · finished' : v.original ? ' · original, already exported' : ''}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="vodx-add">
              <button className="btn" data-testid="vodx-browse" disabled={!!opening} onClick={() => void browse()}>
                {opening === 'file' ? 'Opening…' : 'Choose a video on this PC…'}
              </button>
              {parts === null ? (
                <Tip text="Join compatible recording files in playback order using stream copy.">
                  <button className="btn" onClick={() => setParts([])}>Combine recordings…</button>
                </Tip>
              ) : (
                <div className="fld">
                  <span className="hint">Add recording parts in playback order.</span>
                  <ol>
                    {parts.map(path => <li key={path} title={path}>{path.split(/[\\/]/).pop()}{' '}
                      <button className="btn sm ghost" disabled={!!opening} onClick={() => setParts(parts.filter(p => p !== path))}>Remove</button>
                    </li>)}
                  </ol>
                  <div className="row wrap">
                    <button className="btn sm" disabled={!!opening} onClick={() => void addPart()}>Add part…</button>
                    <button className="btn sm primary" disabled={!!opening || parts.length < 2} onClick={() => void combine()}>
                      {opening === 'combine' ? 'Combining…' : 'Combine'}
                    </button>
                    <button className="btn sm ghost" disabled={!!opening} onClick={() => setParts(null)}>Close</button>
                  </div>
                </div>
              )}
              {poll.data.library.length > 0 && <>
                <h2 className="vodx-sub">On this PC</h2>
                <ul className="vodx-list" aria-label="Videos on this PC" data-testid="vodx-library">
                  {poll.data.library.map(l => (
                    <li key={l.pid}>
                      <button className="vodx-vid" disabled={!!opening} onClick={() => void open({ pid: l.pid }, l.pid)}>
                        <span className="t1">{opening === l.pid ? 'Opening…' : l.title}</span>
                        <span className="t2 tnum">{l.duration ? fmtTime(l.duration) + ' · ' : ''}{l.original ? 'Original recording, already exported' : l.where === 'file' ? 'File' : 'Downloaded by Clip Radar'}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>}
            </div>
          </div>
          {sel ? <Editor key={sel.pid} v={sel} view={poll.data} refresh={poll.refresh} />
            : <p className="empty" data-testid="vodx-empty">Pick a video on the left: one Clip Radar downloaded, or any video on this PC.
              Videos you open on <a href="#home">Home</a> show up here too.</p>}
        </div>
      )}
    </section>
  )
}

/** Something running on this video (a scan, a check, a preview, the export, an upload): Clear list leaves it. */
const busy = (v: VodExportVideo) => [v.scan_job, v.found_job, v.words_job, v.hear_job, v.preview_job, v.export_job, v.trim_job, v.youtube_job]
  .some(j => j?.status === 'running')

function Editor({ v, view, refresh }: { v: VodExportVideo; view: VodExport; refresh: () => Promise<void> }) {
  const toast = useToast()
  const base = renderOpts()
  const [c, setC] = useState<Choices>(() => ({ ...DEFAULTS, ...getPref<Partial<Choices>>('vodx', {}) }))
  const set = (patch: Partial<Choices>) => setC(cur => { const n = { ...cur, ...patch }; setPref('vodx', n); return n })
  const model = c.model || String(base.whisper_model || 'small'), language = c.language || String(base.language || '')

  const canRemove = view.voice_model
  // the music: what the scan found, as it suggests, until you change any of it; then your list, kept for this video
  // (moved edges, stretches you marked yourself). A new scan starts over from what it found, keeping the ones you marked.
  const scanAt = v.scan?.at ?? 0
  const fromScan = (): Song[] => (v.scan?.spans ?? []).map(s => ({ start: s.start, end: s.end, act: s.suggest, confidence: s.confidence, speech: s.speech, found: s.song }))
  // a list kept from before the songs were recognised: each stretch gets the song recognised for it (same edges)
  const foundAt = (s: Song) => s.found ?? v.scan?.spans.find(x => x.start === s.start && x.end === s.end)?.song
  // kept on the server with the video (so Segments uses it too, and it's there in any window), and here until it's saved
  const [songsFor, setSongsFor] = useState<{ at: number; songs: Song[] } | undefined>(
    () => v.music ?? getPref<Record<string, { at: number; songs: Song[] }>>('vodxSongs', {})[v.pid])
  const saveTimer = useRef(0)
  // 5.7.3: your list for this scan, plus what the scan found after it was made (Recognise the songs and Look for songs
  // everywhere add to the same scan): those were left out of the export, songs and all
  const listOf = (cur = songsFor): Song[] => (cur && cur.at === scanAt
    ? [...cur.songs.map(s => ({ ...s, found: foundAt(s) })), ...fromScan().filter(x => !covered(x, cur.songs))].sort((a, b) => a.start - b.start)
    : [...fromScan(), ...(cur?.songs.filter(s => s.mine) ?? [])].sort((a, b) => a.start - b.start))
  // Erase song needs the eraser model, or the song's recording (named or recognised: that needs no model)
  const canErase = (s: Song) => canRemove || !!songSource(s)
  const songs: Song[] = listOf().map(s => (s.act === 'voice' && !canErase(s) ? { ...s, act: 'mute' as const } : s))
  const acts = songs.map(s => s.act)
  const setSongs = (fn: (s: Song[]) => Song[]) => setSongsFor(cur => {
    const n = { at: scanAt, songs: fn(listOf(cur)).sort((a, b) => a.start - b.start) }
    setPref('vodxSongs', { ...getPref<Record<string, unknown>>('vodxSongs', {}), [v.pid]: n })
    clearTimeout(saveTimer.current)          // a drag changes it many times a second: saved once it settles
    saveTimer.current = window.setTimeout(() => { void api(Ok, '/api/vodexport/music', { pid: v.pid, ...n }).catch(() => {}) }, 500)
    return n
  })
  const setAct = (i: number | 'all', a: MusicAction) => setSongs(ss => ss.map((s, k) => (i === 'all' || k === i ? { ...s, act: a === 'voice' && !canErase(s) ? s.act : a } : s)))
  const setSongOf = (i: number, song: string) => setSongs(ss => ss.map((s, k) => (k === i ? { ...s, song } : s)))
  const [selSong, setSelSong] = useState(-1)
  const addSong = (a: number, b: number) => {
    const s: Song = { start: +a.toFixed(2), end: +Math.min(v.duration || b, b).toFixed(2), act: canRemove ? 'voice' : 'mute', mine: true }
    setSongs(ss => [...ss, s])
    setSelSong(songs.filter(x => x.start <= s.start).length)
  }

  // the flagged words queue: each one ticked (muted) or not, kept with the check it came from
  const flags = v.flags?.flags ?? []
  const flagsAt = v.flags?.at ?? 0
  const [ticksFor, setTicksFor] = useState<{ at: number; on: Record<string, boolean> }>({ at: flagsAt, on: {} })
  const ticks = ticksFor.at === flagsAt ? ticksFor.on : {}
  const isOn = (f: VodFlag) => ticks[f.id] ?? f.on
  const tick = (ids: string[] | 'all' | 'none', on?: boolean) => setTicksFor(cur => {
    const prev = cur.at === flagsAt ? cur.on : {}
    if (ids === 'all' || ids === 'none') return { at: flagsAt, on: Object.fromEntries(flags.map(f => [f.id, ids === 'all'])) }
    return { at: flagsAt, on: { ...prev, ...Object.fromEntries(ids.map(id => [id, !!on])) } }
  })
  const ticked = flags.filter(isOn)

  const canHear = v.has_audio && (view.whisper || v.has_yt_words)
  const exporting = v.export_job?.status === 'running'
  const trimming = v.trim_job?.status === 'running'
  // 5.1.2: no captions (YouTube makes its own), so the picture is copied whenever the size is the video's own
  const fast = v.copyable && c.size === 'source' && (!view.watermark || v.marked)

  // the player: where you are, so the exact preview starts there
  const vid = useRef<HTMLVideoElement>(null)
  const [now, setNow] = useState(0)
  const seek = useCallback((t: number) => { const el = vid.current; if (el) { el.currentTime = t; setNow(t) } }, [])

  // 5.7: after erasing, what Shazam still recognises is muted (YouTube still caught songs before)
  const [claimCheck, setClaimCheck] = useState(() => getPref('vodxClaim', true))
  const options = (): Record<string, unknown> => ({
    pid: v.pid, captions: 'off', words: c.words, size: c.size, quality: c.quality, whisper_model: model, language,
    hw_encode: base.hw_encode,
    music: songs.filter(s => s.act !== 'keep').map(s => (s.act === 'voice' && songSource(s) ? [s.start, s.end, s.act, songSource(s)] : [s.start, s.end, s.act])),
    word_spans: ticked.map(f => [Math.max(0, f.start - 0.08), f.end + 0.08]),
    claim_check: claimCheck,
  })
  async function start(path: string, body: object, what: string) {
    try {
      await api(JobStarted, path, body)
      if (what) toast(what)
    } catch (e) { toast(err(e), 'err') }
    await refresh()
  }
  const toolsLink = <a href="#settings/tools">Settings › Downloads and tools</a>
  const noSpeech = !v.has_audio ? <p className="hint">This video has no sound.</p>
    : <p className="hint">Needs the speech model (Whisper). Get it in {toolsLink}.</p>
  const nVoice = acts.filter(a => a === 'voice').length, nMute = acts.filter(a => a === 'mute').length

  const tl = useRef<VodTimelineHandle>(null)
  const splitter = useRef<Splitter | null>(null)
  const exactAt = (t: number) => void start('/api/vodexport/preview', { ...options(), at: t }, '')
  return (
    <div className="vodx-body vodx-two">
      {!v.exists && <p className="banner err vodx-wide" role="alert">This video's file was deleted, so it can't be exported.</p>}
      {v.auto && <AutoBanner a={v.auto} cleaned={!!v.cleaned} refresh={refresh} />}

      <div className="vodx-stagecol">
        <PreviewPanel v={v} vid={vid} now={now} setNow={setNow} seek={seek} songs={songs} setSongs={setSongs} addSong={addSong}
                      sel={selSong} setSel={setSelSong} tl={tl} flags={ticked}
                      onExact={() => exactAt(now)} refresh={refresh} splitter={splitter} />
      </div>
      <div className="vodx-panels">
      <FindSegments v={v} view={view} model={model} language={language} seek={seek} tl={tl}
                    start={start} toolsLink={toolsLink} refresh={refresh} splitter={splitter} playheadAt={() => vid.current?.currentTime ?? now} />


      <section className="panel set" aria-labelledby="vodx-cr" data-testid="vodx-copyright">
        <header className="row">
          <h2 id="vodx-cr" className="grow">Songs and music</h2>
          {v.scan_job?.status === 'running'
            ? <CancelButton job={v.scan_job} label="Stop" className="btn ghost sm" onAsked={refresh} testId="vodx-scan-stop" />
            : <button className="btn" data-testid="vodx-scan" disabled={!v.has_audio || !v.exists}
                      onClick={() => void start('/api/vodexport/scan', { pid: v.pid }, 'Looking for music…')}>{v.scan ? 'Scan again' : 'Scan for music'}</button>}
        </header>
        {/* 5.35.0: one line; the whole explanation is behind the "?" */}
        <p className="muted">Finds the music that gets VODs claimed or muted, so it can be erased or muted.<Help label="Songs and music"
          text="Music is the usual cause of copyright claims and muted VODs. Erase song takes the song out, its singing too, and keeps people talking and the game's sound, the way YouTube Studio's Erase song does. Mute all sound silences the whole stretch. Each song is recognised (as Shazam does) and its own recording taken out exactly, like YouTube Studio's; a song that isn't recognised is erased by the eraser model. Check what the scan found, and mark any it missed (Shift and drag on the timeline, or the button below)." /></p>
        {!view.music_model && !v.scan && <p className="hint">Needs the laughter detector (it also hears music). Get it in {toolsLink}.</p>}
        {!canRemove && <p className="hint" data-testid="vodx-no-remover">Erase song needs the song eraser
          (about {view.voice_model_mb} MB). Get it in {toolsLink}. Until then, music can only be muted.</p>}
        {v.scan_job?.status === 'running' && <JobBar job={v.scan_job} label={v.scan_job.step || "Looking for music"} />}
        {v.scan_job?.status === 'error' && <p className="banner err" role="alert">{v.scan_job.error}</p>}
        {v.scan && v.scan_job?.status !== 'running' && songs.length === 0 && <p data-testid="vodx-clean">No music found.</p>}
        {v.scan && v.scan.recognise && !v.scan.named && v.scan.spans.length > 0 && v.scan_job?.status !== 'running' && (
          <p className="row wrap" data-testid="vodx-recognise-row">
            <span className="grow">Which songs are these? Recognising them lets Erase song take each exact recording out, like YouTube Studio.</span>
            <button className="btn sm" data-testid="vodx-recognise" disabled={!v.exists}
                    onClick={() => void start('/api/vodexport/recognise', { pid: v.pid }, 'Recognising the songs…')}>Recognise the songs</button>
          </p>)}
        {v.scan && v.scan.recognise && v.scan_job?.status !== 'running' && (
          <p className="row wrap" data-testid="vodx-everywhere-row">
            <span className="grow">{v.scan.everywhere
              ? 'Looked for songs everywhere in this video.'
              : "Songs quiet under talking can be missed by the music scan, and YouTube still catches them. Look for songs everywhere listens to the whole video (a few minutes an hour)."}</span>
            <button className="btn sm" data-testid="vodx-everywhere" disabled={!v.exists}
                    onClick={() => void start('/api/vodexport/everywhere', { pid: v.pid }, 'Looking for songs everywhere…')}>
              {v.scan.everywhere ? 'Look again' : 'Look for songs everywhere'}</button>
          </p>)}
        {songs.length > 0 && v.scan_job?.status !== 'running' && <>
          <p data-testid="vodx-music-summary">{musicSummary(songs, acts)}</p>
          {v.scan?.recognise && <label className="chk">
            <input type="checkbox" checked={claimCheck} data-testid="vodx-claim"
                   onChange={e => { setClaimCheck(e.target.checked); setPref('vodxClaim', e.target.checked) }} />
            <span>Check the erased songs with Shazam<small>After erasing, every song stretch is checked again. Seconds where Shazam still knows the song are muted, and the export lists them and any part it couldn't check. YouTube has its own check, so it can still catch a song Shazam misses.</small></span></label>}
          <div className="row wrap">
            <span className="muted small">Set all to</span>
            {ACTIONS.filter(([a]) => a !== 'voice' || canRemove).map(([a, l, hint]) => (
              <Tip key={a} text={hint}><button className="btn sm ghost" onClick={() => setAct('all', a)}>{l}</button></Tip>
            ))}
          </div>
          <ul className="vodx-spans" aria-label="Music">
            {songs.map((s, i) => (
              <li key={`${s.start}-${i}`} className={`vodx-span${i === selSong ? ' on' : ''}`} data-testid="vodx-span">
                <button className="link tnum" onClick={() => { setSelSong(i); seek(s.start); tl.current?.show(s.start, s.end) }}
                        title="Show it on the timeline and play from its start">{spanLabel(s)}</button>
                <small className="muted">{s.mine ? 'Marked by you' : talk(s)}</small>
                <Seg label={`Music at ${fmtTime(s.start)}`} value={s.act} options={ACTIONS.filter(([a]) => a !== 'voice' || canErase(s))}
                     onChange={a => setAct(i, a as MusicAction)} />
                {s.found && <p className="vodx-found small" data-testid="vodx-found">
                  <Glyph id="note" /> <b>{s.found.artist ? `${s.found.artist} – ` : ''}{s.found.title}</b>{' '}
                  <span className="muted">{s.found.url ? (s.act === 'voice' ? 'recognised: its recording is taken out exactly' : 'recognised')
                    : "recognised, but its recording isn't on YouTube: the eraser model does it"}</span></p>}
                {(s.act === 'voice' || !canRemove) && s.act !== 'keep' && (
                  <details className="vodx-song-ref" open={!s.found && !!s.song}>
                    <summary className="small">{s.found ? 'Not this song?' : 'Know which song it is?'}</summary>
                    <input type="text" data-testid="vodx-song-ref" value={s.song ?? ''} placeholder="YouTube link or song file"
                           aria-invalid={!!s.song?.trim() && !isSongSource(s.song)}
                           aria-label={`Which song plays at ${fmtTime(s.start)}: a YouTube link or the path of a song file`}
                           onChange={e => setSongOf(i, e.target.value)} />
                    <small className="muted">{s.song?.trim() && !isSongSource(s.song) ? 'Paste a link (https://…) or the full path of a song file.'
                      : 'Paste its YouTube link (or the song file) and that exact recording is taken out.'}</small>
                  </details>)}
                <span className="row vodx-span-acts">
                  <button className="btn sm ghost" disabled={!v.exists || v.preview_job?.status === 'running'} data-testid="vodx-span-hear"
                          onClick={() => { setSelSong(i); exactAt(s.start) }}>Hear it</button>
                  {s.mine && <button className="btn sm ghost" aria-label={`Remove the music you marked at ${fmtTime(s.start)}`}
                                     onClick={() => { setSongs(ss => ss.filter((_, k) => k !== i)); setSelSong(-1) }}>Remove</button>}
                </span>
              </li>
            ))}
          </ul>
        </>}
        <div className="row wrap">
          <button className="btn sm" data-testid="vodx-add-song" disabled={!v.has_audio} onClick={() => addSong(now, now + 30)}>
            Mark music from {fmtTime(now)}</button>
          <span className="hint">Then drag its edges on the timeline to where the song starts and ends.</span>
        </div>
      </section>

      <section className="panel set" aria-labelledby="vodx-mute" data-testid="vodx-flags">
        <header className="row">
          <h2 id="vodx-mute" className="grow">Flagged words</h2>
          {v.words_job?.status === 'running'
            ? <CancelButton job={v.words_job} label="Stop" className="btn ghost sm" onAsked={refresh} testId="vodx-words-stop" />
            : canHear && <button className="btn" data-testid="vodx-check-words" disabled={!v.exists}
                                 onClick={() => void start('/api/vodexport/words', { pid: v.pid, whisper_model: model, language }, 'Listening for flagged words…')}>
                {v.flags ? 'Check again' : 'Check for flagged words'}</button>}
        </header>
        {!canHear && !(v.flags && v.has_audio) && noSpeech}
        {/* a check already made can be used without the speech model: only checking again needs it */}
        {(canHear || (v.flags && v.has_audio)) && <>
          {!canHear && <p className="hint" data-testid="vodx-flags-no-whisper">Checking again needs the speech model (Whisper). Get it in {toolsLink}.</p>}
          <p className="muted">Listens to the whole video and lists what the content check flags, using what counts in{' '}
            <a href="#settings/safety">Settings › Content check</a>. Ticked words are {c.words === 'bleep' ? 'bleeped' : 'silenced'} and
            hidden in the captions.</p>
          {v.words_job?.status === 'running' && <JobBar job={v.words_job} label="Listening for flagged words" />}
          {v.words_job?.status === 'error' && <p className="banner err" role="alert">{v.words_job.error}</p>}
          {v.flags?.stale && <p className="hint">What counts as a flag changed since this check. Check again to use the new rules.</p>}
          {v.flags && v.words_job?.status !== 'running' && (flags.length === 0
            ? <p data-testid="vodx-no-flags">Nothing flagged.</p>
            : <>
                <div className="row wrap">
                  <span data-testid="vodx-flag-summary">{plural(flags.length, 'flagged word')}, {ticked.length} {c.words === 'bleep' ? 'bleeped' : 'muted'}.</span>
                  <Seg label="Flagged words" value={c.words} options={WORDS} onChange={words => set({ words })} />
                  <button className="btn sm ghost" onClick={() => tick('all')}>Tick all</button>
                  <button className="btn sm ghost" onClick={() => tick('none')}>Untick all</button>
                </div>
                <ul className="vodx-flags" aria-label="Flagged words">
                  {flags.map(f => (
                    <li key={f.id} className="vodx-flag">
                      <label className="chk">
                        <input type="checkbox" checked={isOn(f)} onChange={e => tick([f.id], e.target.checked)} data-testid="vodx-flag" />
                        <span><span>{f.context || f.text}</span><small>{f.label}</small></span>
                      </label>
                      <button className="link tnum" onClick={() => seek(Math.max(0, f.start - 2))} title="Play from here in the preview">{fmtTime(f.start)}</button>
                    </li>
                  ))}
                </ul>
              </>)}
        </>}
      </section>


      <section className="panel set" aria-labelledby="vodx-vid">
        <h2 id="vodx-vid">Video</h2>
        <div className="row wrap"><span className="muted">Size<Help label="Size" text="Original copies the picture as it is, the quickest by far. Any other size makes every frame again, which takes much longer (the estimate under Export says how long)." /></span><Seg label="Size" value={c.size} options={SIZES} onChange={size => set({ size })} /></div>
        {c.size !== 'source' ? <div className="row wrap"><span className="muted">Quality<Help label="Quality" text="How hard the encoder works on each frame when the picture is made again. Only shown with a new size: Original copies the picture, so there's nothing to choose." /></span><Seg label="Quality" value={c.quality} options={QUALITY} onChange={quality => set({ quality })} /></div> : null}
        <p className="hint" data-testid="vodx-speed">{fast
          ? 'The picture is copied as it is and only the sound is made again, so this is quick: a few minutes for a long stream.'
          : !v.copyable ? "This video's picture can't be copied into an .mp4 as it is, so every frame is made again."
          : view.watermark && !v.marked && c.size === 'source' ? 'Your YouTube watermark goes on it (Settings › Watermark), so every frame is made again. That takes much longer than copying the picture.'
          : 'A new size means every frame is made again. Original skips that.'} Saved in VODs › Exported VODs
          (<a href="#settings/storage">Settings › Storage</a>), apart from your clips and the streams recorded live.
          Exporting this video again replaces its last export once the new one is finished.</p>
      </section>

      <footer className="vodx-go">
        {exporting
          ? <><JobBar job={v.export_job!} label="Exporting" /><CancelButton job={v.export_job!} onAsked={refresh} testId="vodx-export-cancel" /></>
          : <button className="btn primary" data-testid="vodx-export" disabled={!v.exists || trimming}
                    onClick={() => void start('/api/vodexport/start', options(), 'Exporting the whole video…')}>
              Export {fmtTime(v.duration)}{[nVoice ? `${plural(nVoice, 'song')} erased` : '', nMute ? `${nMute} muted` : '', ticked.length ? plural(ticked.length, 'word') + ' muted' : '']
                .filter(Boolean).map(x => ' · ' + x).join('')}
            </button>}
      </footer>
      {!exporting && v.exists && <ExportEstimate path="/api/vodexport/estimate" body={options()} />}
      {v.export_job && !exporting && <ExportResult job={v.export_job} />}
      {v.exported && !exporting && v.export_name && <TrimExport key={v.export_name} v={v} refresh={refresh} onOpen={() => vid.current?.pause()} />}
      {v.trim_job && !trimming && <ExportResult job={v.trim_job} />}
      {v.exported && !exporting && !trimming && <ThumbnailPanel key={v.pid} v={{ id: v.pid, title: v.title, exists: v.exists, thumb: v.thumb, job: v.thumb_job }} now={now} refresh={refresh} />}
      {v.exported && !exporting && !trimming && <YouTubePanel v={v} view={view} refresh={refresh} />}
      </div>
    </div>
  )
}

/** The right-click menu for found part i on the timeline: split at second t, or at the playhead (6.29.0). */
type Splitter = (i: number, t: number, playhead: number) => MenuItem[]
type Part = NonNullable<VodExportVideo['found']>['parts'][number]
/** why a part starts where it does (5.22.0), from what Suggest segments saw there */
const EDGE: Record<string, string> = {
  screen: 'the screen changes', topic: 'the topic changes', pause: 'after a long pause', game: 'the game changes',
  kind: 'looks like another of your segments', mine: 'your segment',
}

/** Suggest segments: the video split into the activities it's made of (5.22.0: each as long as it goes on, no length
 *  limits), from the picture, what's said, pauses and game changes, each named from your own segments or what the
 *  streamer does in it (5.25.0),
 *  to tick and send to Segments, where each is a video of its own. Learns from the segments you make. */
function FindSegments({ v, view, model, language, seek, tl, start, toolsLink, refresh, splitter, playheadAt }: {
  v: VodExportVideo; view: VodExport; model: string; language: string; seek: (t: number) => void
  tl: RefObject<VodTimelineHandle | null>
  start: (path: string, body: object, what: string) => Promise<void>; toolsLink: React.ReactNode; refresh: () => Promise<void>
  splitter: RefObject<Splitter | null>; playheadAt: () => number
}) {
  const toast = useToast()
  const confirm = useConfirm()
  const found = v.found, job = v.found_job, running = job?.status === 'running'
  const at = found?.at ?? 0
  const learned = view.seglearn
  // ticks and names you changed, kept with the search they were made on: a new search starts over
  const [mineFor, setMineFor] = useState<{ at: number; on: Record<number, boolean>; names: Record<number, string> }>({ at, on: {}, names: {} })
  const mine = mineFor.at === at ? mineFor : { at, on: {}, names: {} }
  const parts = (found?.parts ?? []).map((p, i): Part & { i: number } => ({ ...p, i, on: mine.on[i] ?? p.on, name: mine.names[i] ?? p.name }))
  const ticked = parts.filter(p => p.on)
  const change = (i: number, patch: { on?: boolean; name?: string }) => setMineFor({ at, on: { ...mine.on, ...(patch.on != null ? { [i]: patch.on } : {}) },
    names: { ...mine.names, ...(patch.name != null ? { [i]: patch.name } : {}) } })
  const [sending, setSending] = useState(false)
  async function send() {
    setSending(true)
    try {
      const r = await api(SegAdded, '/api/segments/add_many', { pid: v.pid, name: `${v.title || 'Stream'} segments`,
        parts: ticked.map(p => ({ start: p.start, end: p.end, name: p.name })) })
      toast(`Sent ${plural(ticked.length, 'segment')} to ${r.name}. Each exports as a video of its own.`, '',
        [{ label: 'Open Segments', fn: () => { location.hash = `#segments/${r.id}` } }])
    } catch (e) { toast(err(e), 'err') }
    setSending(false)
  }
  /** Merge with next (5.25.0): part i and the one after it as one, kept with the video. What you ticked and typed here
   *  moves with the parts: the one merged in goes, the ones after it move up one. */
  const [merging, setMerging] = useState(false)
  async function mergeNext(i: number) {
    const a = parts[i], b = parts[i + 1]
    if (!a || !b || merging) return
    setMerging(true)
    try {
      await api(Ok, '/api/vodexport/found_merge', { pid: v.pid, index: i, name: mine.names[i] ?? '' })
      // the part merged in (i + 1) goes and the ones after it move up one; part i's typed name is the merged part's now
      const shift = <T,>(m: Record<number, T>, drop: number[]) => Object.fromEntries(Object.entries(m)
        .filter(([k]) => !drop.includes(Number(k))).map(([k, x]) => [Number(k) > i + 1 ? Number(k) - 1 : Number(k), x]))
      setMineFor({ at, on: { ...shift(mine.on, [i, i + 1]), [i]: a.on || b.on }, names: shift(mine.names, [i, i + 1]) })
      toast(`Merged part ${i + 2} into part ${i + 1}.`)
      await refresh()
    } catch (e) { toast(err(e), 'err') }
    setMerging(false)
  }
  // ---- split (6.29.0): right-click a part here or on the timeline (PreviewPanel asks through splitter)
  const [menu, setMenu] = useState<MenuAt | null>(null)
  async function splitPart(i: number, t: number) {
    const a = parts[i]
    if (!a || merging || cantSplit({ ...a, cuts: [] }, t)) return
    const name2 = splitName(a.name || `Part ${i + 1}`, parts.map(x => x.name)), cut = +t.toFixed(2)
    setMerging(true)
    try {
      await api(Ok, '/api/vodexport/found_split', { pid: v.pid, index: i, at: cut, name: a.name, name2 })
      // the ones after it move down one; the new part starts out ticked like the one it came from
      const shift = <T,>(m: Record<number, T>) => Object.fromEntries(Object.entries(m).map(([k, x]) => [Number(k) > i ? Number(k) + 1 : Number(k), x]))
      setMineFor({ at, on: { ...shift(mine.on), [i]: a.on, [i + 1]: a.on }, names: shift(mine.names) })
      toast(`Split part ${i + 1} at ${fmtTime(cut)}. ${name2} is the new part. Merge ↓ on part ${i + 1} puts them back together.`)
      await refresh()
    } catch (e) { toast(err(e), 'err') }
    setMerging(false)
  }
  const playhead = (t: number, i: number) => ({ label: `Split at the playhead, ${fmtTime(t)}`, fn: () => void splitPart(i, t), off: cantSplit({ ...parts[i]!, cuts: [] }, t) })
  splitter.current = (i, here, ph) => {
    const p = parts[i]
    if (!p || running) return []
    const near = playhead(ph, i)
    return [{ label: `Split here, at ${fmtTime(here)}`, fn: () => void splitPart(i, here), off: cantSplit({ ...p, cuts: [] }, here) },
      ...(!near.off && Math.abs(ph - here) >= 0.5 ? [near] : [])]
  }
  async function forget() {
    if (!await confirm({ title: 'Forget what Suggest segments learned?', body: 'Where you start and end parts, and the names you gave them, from every segment you made. Your edits in Segments stay.', ok: 'Forget' })) return
    try { await api(Ok, '/api/seglearn/forget', {}); await refresh() } catch (e) { toast(err(e), 'err') }
  }
  const canHear = v.has_audio && (view.whisper || v.has_yt_words)
  return (
    <section className="panel set" aria-labelledby="vodx-find" data-testid="vodx-find">
      <header className="row">
        <h2 id="vodx-find" className="grow">Suggest segments</h2>
        {running
          ? <CancelButton job={job!} label="Stop" className="btn ghost sm" onAsked={refresh} testId="vodx-find-stop" />
          : <button className="btn" data-testid="vodx-find-btn" disabled={!v.exists}
                    onClick={() => void start('/api/vodexport/segfind', { pid: v.pid, whisper_model: model, language }, 'Finding the segments…')}>
              {found ? 'Suggest again' : 'Suggest segments'}</button>}
      </header>
      <p className="muted">Splits the stream into its parts: a game, a react, just chatting.<Help label="Suggest segments"
        text={`Splits the stream into what it's made of: chatting, reacting to a video, scrolling TikTok, a game. Each part lasts as long as that activity does, whether that's 3 minutes or 3 hours. It sees where the screen changes to something else, where the topic changes, long pauses and game changes. Each part is named after what the streamer does in it ("plays League of Legends", "talks about ordering lunch", "reacts to a video about…"), from the stream's Twitch category and what's said. Send the parts you want to Segments, where each is a video of its own.`} /></p>
      <p className="row wrap small" data-testid="vodx-learned">
        {learned.segments
          ? <span>Learned from {learned.segments} of your segments{learned.names.length ? `, ${plural(learned.names.length, 'name')}` : ''}.</span>
          : <span className="muted">Learns from the segments you make.</span>}
        <Help label="How Suggest segments learns" text={'Every segment a minute or longer that you make in Segments, or send there and fix (move its edges, join parts, rename it), teaches it where you start and end parts. A name you type ("plays Valorant") is given to a part that looks like it later on, on streams of the same streamer. Your own segments on this video are always kept as you made them.'
          + (learned.waiting ? ` ${plural(learned.waiting, 'segment')} made on videos it hasn't looked at yet will be learned from when you press Suggest segments on them.` : '')} />
        {learned.segments > 0 && <Tip text="Forgets where you start and end parts, and the names you gave them. Your edits in Segments stay.">
          <button className="btn sm ghost" data-testid="vodx-forget" onClick={() => void forget()}>Forget</button></Tip>}
      </p>
      {/* 5.45.0: the names it learned, not only how many */}
      {learned.names.length > 0 && (
        <details className="small" data-testid="vodx-learned-names">
          <summary>Show the {plural(learned.names.length, 'name')}</summary>
          <p className="muted">{learned.names.join(' · ')}</p>
        </details>)}
      {!canHear && <p className="hint">Without the speech model (Whisper), the picture, pauses and game changes split it, but topics don't. Get it in {toolsLink}.</p>}
      {canHear && !found && <p className="hint">The whole video is listened to first, quickly, the way Deep scan does: it only
        needs the topics, not exact captions. On a long stream that still takes a while, and the time left shows as it goes.
        What's already been heard (a Deep scan, captions, the flagged words check) is reused.</p>}
      {running && <JobBar job={job!} label="Finding the segments" />}
      {job?.status === 'error' && <p className="banner err" role="alert">{job.error}</p>}
      {found && !running && (parts.length === 0 ? <p>No parts found.</p> : <>
        <div className="row wrap">
          <span data-testid="vodx-found-summary">{plural(parts.length, 'part')}, {ticked.length} ticked.</span>
          <button className="btn sm ghost" onClick={() => setMineFor({ at, on: Object.fromEntries(parts.map(p => [p.i, true])), names: mine.names })}>Tick all</button>
          <button className="btn sm ghost" onClick={() => setMineFor({ at, on: Object.fromEntries(parts.map(p => [p.i, false])), names: mine.names })}>Untick all</button>
        </div>
        {found.heard !== 'all' && <p className="hint">{found.picture ? 'Split by the picture, pauses and game changes' : 'Split by pauses and game changes only'}: the whole video hasn't been listened to.</p>}
        <ul className="vodx-found" aria-label="Parts found">
          {parts.map(p => (
            <li key={p.i} className="vodx-part" data-testid="vodx-part" onContextMenu={e => {
              if ((e.target as Element).closest('input.input')) return                 // the name's own menu: copy, paste, spelling
              e.preventDefault()
              setMenu({ x: e.clientX, y: e.clientY, label: `Part ${p.i + 1}: split`, items: [playhead(playheadAt(), p.i)] })
            }}>
              <input type="checkbox" checked={p.on} aria-label={`Send part ${p.i + 1} to Segments`} onChange={e => change(p.i, { on: e.target.checked })} />
              <span className="segv-num tnum vodx-part-num" aria-hidden>{p.i + 1}</span>
              <span className="vodx-part-main">
                <input className="input" value={p.name} maxLength={80} spellCheck aria-label={`Name of part ${p.i + 1}`} onChange={e => change(p.i, { name: e.target.value })} />
                <span className="small muted">
                  <button className="link tnum" onClick={() => { seek(p.start); tl.current?.show(p.start, p.end) }}>{spanLabel(p)}</button>
                  {p.i > 0 && EDGE[p.edge] ? ` · starts where ${EDGE[p.edge]}` : ''}
                  {p.named && p.named !== 'mine' && p.name === p.named ? ' · named like your segments' : ''}
                  {p.why ? ` · ${p.why}` : ''}</span>
              </span>
              {p.i < parts.length - 1 && (
                <Tip text={`Joins part ${p.i + 1} and part ${p.i + 2} into one part, from where ${p.i + 1} starts to where ${p.i + 2} ends, named like part ${p.i + 1}. Use it when Suggest segments split one activity in two. To undo, press Suggest again.`}>
                  <button className="btn sm ghost vodx-merge" data-testid="vodx-merge" disabled={merging}
                          aria-label={`Merge part ${p.i + 1} with part ${p.i + 2}`} onClick={() => void mergeNext(p.i)}>Merge ↓</button>
                </Tip>)}
            </li>
          ))}
        </ul>
        <ContextMenu at={menu} onClose={() => setMenu(null)} />
        <p className="hint">Right-click a part, here or on the timeline, to split it in two.</p>
        <button className="btn primary" data-testid="vodx-found-send" disabled={!ticked.length || sending} onClick={() => void send()}>
          {sending ? 'Sending…' : `Send ${plural(ticked.length, 'part')} to Segments`}</button>
      </>)}
    </section>
  )
}

/** "people talking over most of it" */
function talk(s: Pick<MusicSpan, 'speech'> | Song): string {
  const p = s.speech ?? 0
  return p >= 0.6 ? 'People talking over most of it' : p >= 0.2 ? 'People talking over some of it' : p > 0 ? 'A little talking' : 'No talking heard'
}

/** The video with the captions drawn over it as they'll look, the music and flagged words marked on its timeline,
 *  and the exact preview: ten seconds from where you are, made the way the export will be. */
function PreviewPanel({ v, vid, now, setNow, seek, songs, setSongs, addSong, sel, setSel, tl, flags, onExact, refresh, splitter }: {
  v: VodExportVideo; vid: RefObject<HTMLVideoElement | null>; now: number; setNow: (t: number) => void; seek: (t: number) => void
  songs: Song[]; setSongs: (fn: (s: Song[]) => Song[]) => void; addSong: (a: number, b: number) => void
  sel: number; setSel: (i: number) => void; tl: RefObject<VodTimelineHandle | null>
  splitter: RefObject<Splitter | null>
  flags: VodFlag[]
  onExact: () => void; refresh: () => Promise<void>
}) {
  const [playable, setPlayable] = useState<'yes' | 'no' | 'making'>('yes')
  const [src, setSrc] = useState(`/vod/${v.pid}`)
  const pj = v.preview_job
  const exact = pj?.status === 'done' ? (pj.result as { url?: string; start?: number } | null) : null
  const [showExact, setShowExact] = useState('')
  useEffect(() => { if (exact?.url) setShowExact(exact.url) }, [exact?.url])
  // 5.14.0: the parts of this video already in Segments, drawn on the timeline with the part being picked
  const [segEdits, setSegEdits] = useState<Array<{ id: string; name: string }>>([])
  const [sent, setSent] = useState<SentPart[]>([])
  const loadEdits = useCallback(() => api(Segments, '/api/segments').then(r => {
    setSegEdits(r.edits.filter(e => e.pid === v.pid || (!!v.cleaned && e.pid === v.cleaned)).map(e => ({ id: e.id, name: e.name })))
    setSent([...sentParts(r.edits, v.pid), ...(v.cleaned ? sentParts(r.edits, v.cleaned) : [])])   // the recording's: the same times
  }).catch(() => {}), [v.pid, v.cleaned])
  useEffect(() => { void loadEdits() }, [loadEdits])

  async function makePlayable() {
    setPlayable('making')
    try {
      const r = await api(PreviewCopy, '/api/preview', { pid: v.pid })
      if (r.ready) { setSrc(`/vod/${v.pid}?preview=1`); setPlayable('yes'); return }
      const end = Date.now() + 30 * 60_000
      while (Date.now() < end) {
        await new Promise(res => setTimeout(res, 1500))
        const j = await api(Job, `/api/job/${r.job ?? ''}`)
        if (j.status === 'done') { setSrc(`/vod/${v.pid}?preview=1&t=${Date.now()}`); setPlayable('yes'); return }
        if (j.status !== 'running') break
      }
    } catch { /* falls through */ }
    setPlayable('no')
  }

  const tryingMusic = songs.findIndex(s => s.act !== 'keep' && now >= s.start && now < s.end)
  const d = Math.max(1, v.duration)
  // the part picked to send to Segments: where it starts and ends (-1 = not set yet)
  // kept for this video, so a part marked before Clip Radar closed is still there (5.0.2)
  const [mark, setMarkNow] = useState<{ a: number; b: number }>(() => getPref<Record<string, { a: number; b: number }>>('vodxMark', {})[v.pid] ?? { a: -1, b: -1 })
  const toast = useToast()
  const markHistory = useRef<Array<{ mark: { a: number; b: number }; added: SegAdded | undefined; originalVer: number | undefined }>>([])
  const undoing = useRef(false)
  const persistMark = (m: { a: number; b: number }) => {
    setMarkNow(m)
    setPref('vodxMark', { ...getPref<Record<string, unknown>>('vodxMark', {}), [v.pid]: m })
  }
  const setMark = (m: { a: number; b: number }, added?: SegAdded) => {
    if (undoing.current) return
    markHistory.current = [...markHistory.current.slice(-49), { mark, added, originalVer: added?.ver }]
    persistMark(m)
  }
  useEffect(() => {
    const undo = async (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey || event.key.toLowerCase() !== 'z') return
      if (event.target instanceof Element && event.target.closest('textarea, input:not([type]), input[type=text], input[type=search], [contenteditable=true]')) return
      if (undoing.current) return
      const previous = markHistory.current.at(-1)
      if (!previous) return
      event.preventDefault()
      if (previous.added?.segment && previous.added.ver != null) {
        undoing.current = true
        try {
          const receipt = previous.added
          const r = await api(SegSaved, '/api/segments/undo_add', receipt)
          // The previous addition to this same edit can now be undone at the new version.
          const earlier = markHistory.current.slice(0, -1).reverse().find(x => x.added?.id === receipt.id)
          if (earlier?.added && earlier.originalVer != null && previous.originalVer != null && earlier.originalVer === previous.originalVer - 1) earlier.added.ver = r.ver
          await loadEdits()
        } catch (e) {
          toast(err(e), 'err')
          return
        } finally { undoing.current = false }
      }
      markHistory.current.pop()
      persistMark(previous.mark)
    }
    window.addEventListener('keydown', undo)
    return () => window.removeEventListener('keydown', undo)
  }, [v.pid, loadEdits, toast])
  const [what, setWhat] = useState<'music' | 'part'>('music')       // what Shift+drag marks on the timeline
  // a part Suggest segments suggested that's in Segments now is drawn once, as sent
  const foundBoxes = (v.found?.parts ?? []).map((p, i): Box => ({ id: `f${i}`, start: p.start, end: p.end, lane: 1, kind: p.quiet ? 'off' : 'seg', label: `${i + 1}. ${p.name}` }))
    .filter(b => !covered(b, sent) || !!parentOf(b, sent))
  // 5.23.0: the segments on the second row; a smaller part inside one of them goes on the third row under it
  const outer = [...foundBoxes.filter(b => !parentOf(b, sent)), ...sent.filter(s => !parentOf(s, [...foundBoxes, ...sent]))]
  const nameOf = (x: { label?: string; name?: string }) => (x.label ?? x.name ?? '').replace(/^\d+\. /, '')   // without the timeline's number
  const markParent = mark.a >= 0 && mark.b > mark.a ? parentOf({ start: mark.a, end: mark.b }, outer) : undefined
  const boxes: Box[] = [
    ...songs.map((s, i): Box => ({ id: `m${i}`, start: s.start, end: s.end, lane: 0, kind: s.act, edit: true,
      label: s.act === 'voice' ? 'Erase song' : s.act === 'mute' ? 'Mute all sound' : 'Keep' })),
    ...foundBoxes,
    ...sent.map((s, i): Box => ({ id: `s${i}`, start: s.start, end: s.end, lane: parentOf(s, [...foundBoxes, ...sent]) ? 2 : 1, kind: 'sent', label: s.name })),
    ...(mark.a >= 0 && mark.b > mark.a ? [{ id: 'pick', start: mark.a, end: mark.b, lane: markParent ? 2 : 1, kind: 'pick', edit: true,
      label: markParent ? `For Segments, inside ${nameOf(markParent) || 'a segment'}` : 'For Segments' } as Box] : []),
  ]
  // Shift and drag on the third row: a smaller part inside the segment it was started in
  const create = (a: number, b: number, lane: 0 | 1 | 2) => {
    if (lane === 2) {
      const par = parentOf({ start: a, end: a }, outer)
      if (par) return setMark(clampInside(a, b, par))
      return setMark({ a, b })
    }
    return what === 'music' ? addSong(a, b) : setMark({ a, b })
  }
  const [menu, setMenu] = useState<(MenuAt & { t?: number | undefined }) | null>(null)      // right-click on the timeline
  const parentName = markParent ? nameOf(markParent) || 'a segment' : ''
  const onBox = (id: string, a: number, b: number) => {
    if (id === 'pick') return setMark({ a, b })
    const i = Number(id.slice(1))
    setSongs(ss => ss.map((s, k) => (k === i ? { ...s, start: a, end: b } : s)))
  }

  return (
    <section className="panel set" aria-labelledby="vodx-pv" data-testid="vodx-preview">
      <header className="row">
        <h2 id="vodx-pv" className="grow">Preview</h2>
        {showExact && <button className="btn sm ghost" onClick={() => setShowExact('')}>Back to the video</button>}
      </header>
      <div className="vodx-stage">
        {showExact
          ? <video key={showExact} src={showExact} controls autoPlay className="vodx-video" data-testid="vodx-exact" />
          : <>
              <video ref={vid} src={src} controls preload="metadata" className="vodx-video" data-testid="vodx-player"
                     onTimeUpdate={e => setNow(e.currentTarget.currentTime)} onSeeked={e => setNow(e.currentTarget.currentTime)}
                     onError={() => { if (playable === 'yes' && !src.includes('preview=1')) setPlayable('no') }} />
              {playable !== 'yes' && (
                <div className="vodx-cover">
                  <p>{playable === 'making' ? 'Making a version the preview can play…' : "The preview can't play this kind of video."}</p>
                  {playable === 'no' && <button className="btn" onClick={() => void makePlayable()}>Make a version it can play</button>}
                </div>
              )}
            </>}
      </div>
      <div className="vodx-strip" role="img" aria-label={`The whole video: ${plural(songs.length, 'music stretch', 'music stretches')}, ${plural(flags.length, 'muted word')}`}
           onClick={e => { const r = e.currentTarget.getBoundingClientRect(), t = (e.clientX - r.left) / r.width * d; seek(t); tl.current?.show(Math.max(0, t - 60), t + 120); setShowExact('') }}>
        {songs.map((s, i) => (
          <i key={i} className={`m ${s.act}`} title={spanLabel(s)} style={{ left: `${s.start / d * 100}%`, width: `${Math.max(0.3, (s.end - s.start) / d * 100)}%` }} />
        ))}
        {flags.map(f => <i key={f.id} className="w" style={{ left: `${f.start / d * 100}%` }} />)}
        {sent.map((s, i) => (
          <i key={`s${i}`} className="sent" title={`${s.name}, in ${s.edit}`}
             style={{ left: `${s.start / d * 100}%`, width: `${Math.max(0.3, (s.end - s.start) / d * 100)}%` }} />
        ))}
        {mark.a >= 0 && mark.b > mark.a && (
          <i className="pick" data-testid="vodx-pick" style={{ left: `${mark.a / d * 100}%`, width: `${Math.max(0.3, (mark.b - mark.a) / d * 100)}%` }} />
        )}
        <b style={{ left: `${Math.min(100, now / d * 100)}%` }} />
      </div>
      <VodTimeline ref={tl} pid={v.pid} dur={v.duration} video={() => vid.current} boxes={boxes} sel={sel >= 0 ? `m${sel}` : undefined} rows={3}
                   ticks={flags.map(f => ({ t: f.start, label: f.text }))} label={`Timeline of the video: the music on it, the segments, and smaller parts inside them on the third row${sent.length ? `, ${plural(sent.length, 'part')} already in Segments` : ''}`}
                   onSeek={t => { setNow(t); setShowExact('') }} onBox={onBox}
                   onPick={id => setSel(id.startsWith('m') ? Number(id.slice(1)) : -1)}
                   onCreate={create} mark={menu?.t} onMenu={(p, t, id) => {
                     const items = id?.startsWith('f') ? splitter.current?.(Number(id.slice(1)), t, vid.current?.currentTime ?? now) ?? []
                       : id?.startsWith('s') ? [{ label: 'Open in Segments', fn: () => { location.hash = `#segments/${sent[Number(id.slice(1))]!.id}` } }] : []
                     if (items.length) setMenu({ ...p, t: id?.startsWith('f') ? t : undefined, label: 'This segment', items })
                   }} />
      <ContextMenu at={menu} onClose={() => setMenu(null)} />
      <div className="row wrap vodx-tl-bar">
        <ZoomButtons tl={tl} />
        <span className="small muted grow">Shift and drag marks</span>
        <span className="row vodx-marks"><Seg label="What Shift and drag marks" value={what} options={[['music', 'Music'], ['part', 'A part for Segments']]} onChange={w => setWhat(w as 'music' | 'part')} />
        <Help label="The timeline's three rows" text={'Top row: the music. Second row: the segments, found by Suggest segments or already in Segments. Third row: smaller parts inside a segment, like one round of a game you play for hours. Shift and drag on the third row, under a segment, to mark one (it stays inside that segment), or press Start here and End here inside a segment. Send it to Segments and it is a video of its own; the segment around it stays as it is.'} /></span>
      </div>
      {sent.length > 0 && <p className="hint" data-testid="vodx-sent">Already in Segments: {plural(sent.length, 'part')}, outlined on the
        timeline's second row (smaller parts inside a segment on the third). <a href={`#segments/${sent[0]!.id}`}>Open Segments</a></p>}
      <SendToSegments v={v} now={now} seek={seek} mark={mark} setMark={setMark} edits={segEdits} onSent={loadEdits} inside={parentName} />
      <p className="hint">
        {tryingMusic >= 0 ? `Music here: ${songs[tryingMusic]!.act === 'voice' ? 'the song will be erased, talking and game sound kept' : 'this stretch will be silent'}. ` : ''}
        The video plays with its own sound. <b>Exact preview</b> (or <b>Hear it</b> on a song) makes
        ten seconds the way the export will, with the song erased and words muted, so you can hear the result.
      </p>
      <div className="row wrap">
        {pj?.status === 'running'
          ? <><JobBar job={pj} label="Making the exact preview" /><CancelButton job={pj} label="Stop" className="btn ghost sm" onAsked={refresh} testId="vodx-exact-stop" /></>
          : <button className="btn" data-testid="vodx-exact-btn" disabled={!v.exists} onClick={() => { setShowExact(''); onExact() }}>Exact preview from {fmtTime(now)}</button>}
      </div>
      {pj?.status === 'error' && <p className="banner err" role="alert">{pj.error}</p>}
    </section>
  )
}

/** Pick a part of the video with the player (where it starts, where it ends) and send it to an edit in Segments. */
function SendToSegments({ v, now, seek, mark, setMark, edits, onSent, inside = '' }: {
  v: VodExportVideo; now: number; seek: (t: number) => void
  mark: { a: number; b: number }; setMark: (m: { a: number; b: number }, added?: SegAdded) => void
  edits: Array<{ id: string; name: string }>; onSent: () => Promise<void>
  inside?: string                                    // 5.23.0: the segment it's a smaller part of, on the third row
}) {
  const toast = useToast()
  const [to, setTo] = useState(() => getPref('segTo', ''))
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const target = edits.some(e => e.id === to) ? to : (edits[0]?.id ?? '')
  const { a, b } = mark
  const ready = a >= 0 && b - a >= 1
  async function send() {
    setBusy(true)
    try {
      const r = await api(SegAdded, '/api/segments/add', { pid: v.pid, start: a, end: b, name: name.trim(), edit: target === 'new' ? '' : target })
      setTo(r.id); setPref('segTo', r.id)
      setMark({ a: -1, b: -1 }, r); setName('')
      await onSent()
      toast(`Sent to ${r.name}.`, '', [{ label: 'Open Segments', fn: () => { location.hash = `#segments/${r.id}` } }])
    } catch (e) { toast(err(e), 'err') }
    setBusy(false)
  }
  return (
    <div className="vodx-send" data-testid="vodx-send">
      <div className="row wrap">
        <button className="btn sm" data-testid="vodx-mark-a" onClick={() => setMark({ a: now, b: b > now ? b : -1 })}>Start here</button>
        <button className="btn sm" data-testid="vodx-mark-b" disabled={a < 0 || now <= a} onClick={() => setMark({ a, b: now })}>End here</button>
        <span className="small tnum" data-testid="vodx-mark">
          {a < 0 ? 'Play to where a part starts, then press Start here.'
            : b < 0 ? <>From <button className="link tnum" onClick={() => seek(a)}>{fmtTime(a)}</button>. Play to where it ends, then press End here.</>
            : <><button className="link tnum" onClick={() => seek(a)}>{spanLabel({ start: a, end: b })}</button>
                {inside && <span className="muted" data-testid="vodx-inside">, inside <b>{inside}</b> (third row)</span>}</>}
        </span>
        {a >= 0 && <button className="btn sm ghost" onClick={() => setMark({ a: -1, b: -1 })}>Clear</button>}
      </div>
      {ready && (
        <div className="row wrap">
          <label className="fld inline">Name
            <input className="input" value={name} maxLength={80} spellCheck placeholder="Optional" onChange={e => setName(e.target.value)} />
          </label>
          <label className="fld inline">Add to
            <select className="input" value={target || 'new'} onChange={e => { setTo(e.target.value); setPref('segTo', e.target.value) }}>
              {edits.map(e => <option key={e.id} value={e.id}>{e.name}</option>)}
              <option value="new">A new edit</option>
            </select>
          </label>
          <button className="btn primary" data-testid="vodx-send-btn" disabled={busy} onClick={() => void send()}>
            {busy ? 'Sending…' : 'Send to Segments'}</button>
        </div>
      )}
    </div>
  )
}

export function JobBar({ job, label }: { job: NonNullable<VodExportVideo['export_job']>; label: string }) {
  const pct = Math.round(job.progress * 100)
  const left = job.eta && job.eta > 5 ? ` · about ${fmtLong(job.eta)} left` : ''
  return (
    <div className="vodx-job" data-testid="vodx-job">
      <span className="small">{job.step || label} · {pct}%{left}</span>
      <span className="meter wide" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
        <i style={fill(pct / 100)} />
      </span>
      {/* 5.7.4: what the time left rests on, and what's notable about why it takes as long as it does */}
      {job.eta_note && <small className="muted" data-testid="vodx-eta-note">{job.eta_note}</small>}
      <Held items={job.held ?? []} />
      {/* 5.23.1: as Deep scan's (5.21.0), instead of a bar that just sits there */}
      {job.stalled && <span className="warn-tx small" role="status" data-testid="vodx-stalled">
        Nothing has moved for 5 minutes. Stop it and start it again: what's been heard and seen so far is kept.</span>}
    </div>
  )
}

/** "1 h 20 min", "12 min", "40 s": a long wait said the way people say it. */
export function fmtLong(sec: number): string {
  const s = Math.max(0, Math.round(sec))
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
  if (h) return m ? `${h} h ${m} min` : `${h} h`
  return s >= 60 ? `${Math.max(1, m)} min` : `${s} s`
}

function Held({ items }: { items: string[] }) {
  if (!items.length) return null
  return (
    <ul className="vodx-held small" data-testid="vodx-held" aria-label="What's taking the time">
      {items.map(h => <li key={h}>{h}</li>)}
    </ul>
  )
}

/** 5.7.4: how long the export would take with what's chosen now, asked again when the choices change. */
export function ExportEstimate({ path, body }: { path: string; body: Record<string, unknown> }) {
  const key = JSON.stringify(body)
  const [est, setEst] = useState<Estimate | null>(null)
  useEffect(() => {
    let live = true
    const t = window.setTimeout(() => {
      api(Estimate, path, JSON.parse(key)).then(e => { if (live) setEst(e) }).catch(() => { if (live) setEst(null) })
    }, 400)
    return () => { live = false; clearTimeout(t) }
  }, [path, key])
  if (!est || est.seconds == null) return null
  return (
    <div className="vodx-estimate" data-testid="vodx-estimate">
      <small className="muted">{est.note}</small>
      <Held items={est.held} />
    </div>
  )
}

/** Remove sections from the final, already cleaned export using that file's own timeline. */
function TrimExport({ v, refresh, onOpen }: { v: VodExportVideo; refresh: () => Promise<void>; onOpen: () => void }) {
  const toast = useToast()
  const player = useRef<HTMLVideoElement>(null)
  const [open, setOpen] = useState(false)
  const [duration, setDuration] = useState(v.export_duration || v.duration)
  const [a, setA] = useState('')
  const [b, setB] = useState('')
  const [cuts, setCuts] = useState<Array<[number, number]>>([])
  const [starting, setStarting] = useState(false)
  const job = v.trim_job
  const running = job?.status === 'running'
  const blocked = starting || running || v.youtube_job?.status === 'running'
  const start = Number(a), end = Number(b)
  const valid = !!a && !!b && Number.isFinite(start) && Number.isFinite(end) && start >= 0 && end <= duration + 0.001 && end - start >= 0.1
  const removed = cuts.reduce((total, [s, e]) => total + e - s, 0)
  const showTime = (t: number) => `${fmtTime(Math.floor(Math.round(t * 10) / 10))}.${Math.round(t * 10) % 10}`
  const mark = (set: (value: string) => void) => set(String(Math.round((player.current?.currentTime ?? 0) * 1000) / 1000))
  function addCut() {
    if (!valid) return
    const sorted = [...cuts, [start, end] as [number, number]].sort((x, y) => x[0] - y[0])
    const merged: Array<[number, number]> = []
    for (const [s, e] of sorted) {
      const last = merged.at(-1)
      if (last && s <= last[1]) last[1] = Math.max(last[1], e)
      else merged.push([s, e])
    }
    setCuts(merged)
    setA(''); setB('')
  }
  async function trim() {
    if (!cuts.length || blocked || duration - removed < 1) return
    setStarting(true)
    player.current?.pause()
    try {
      await api(JobStarted, '/api/vodexport/trim', { pid: v.pid, source_name: v.export_name, cuts })
      await refresh()
    } catch (e) { toast(err(e), 'err') }
    finally { setStarting(false) }
  }
  return <section className="panel set vodx-trim" aria-label="Cut exported VOD" data-testid="vodx-trim">
    <header className="row wrap">
      <h2 className="grow">Cut exported VOD</h2>
      {!running && <button className="btn" onClick={() => { if (!open) onOpen(); setOpen(!open) }}>{open ? 'Close editor' : 'Edit cuts'}</button>}
    </header>
    <p className="hint">Remove unwanted sections from the exported file. Your song muting and other audio edits stay in the new copy. <Help label="How cuts work" text="Cuts use the exported video's timeline and keep the original file. For compatible videos the intact picture groups are copied at original quality, and only the short edges of precise cuts are encoded at high quality. Videos with incompatible timing or formats may need the regular exact-cut encoder." /></p>
    {running && <><JobBar job={job!} label="Cutting video" /><CancelButton job={job!} onAsked={refresh} label="Stop" /></>}
    {open && <>
      <div className="vodx-stage">
        <video ref={player} className="vodx-video" controls preload="metadata" data-testid="vodx-trim-player"
               src={`/vod/${v.pid}?exported=1&name=${encodeURIComponent(v.export_name)}`}
               onLoadedMetadata={e => { if (Number.isFinite(e.currentTarget.duration) && e.currentTarget.duration > 0) setDuration(e.currentTarget.duration) }} />
      </div>
      <div className="row wrap">
        <button className="btn sm" disabled={blocked} onClick={() => mark(setA)}>Start here</button>
        <button className="btn sm" disabled={blocked} onClick={() => mark(setB)}>End here</button>
        <label className="fld inline vodx-trim-time">Start (seconds)<input className="input" type="number" min={0} max={duration} step="0.001" value={a} disabled={blocked} onChange={e => setA(e.target.value)} /></label>
        <label className="fld inline vodx-trim-time">End (seconds)<input className="input" type="number" min={0} max={duration} step="0.001" value={b} disabled={blocked} onChange={e => setB(e.target.value)} /></label>
        <button className="btn" disabled={blocked || !valid} onClick={addCut}>Add cut</button>
      </div>
      {!!cuts.length && <ul className="vodx-spans" aria-label="Sections to remove">
        {cuts.map(([s, e], i) => <li key={`${s}:${e}`} className="row wrap">
          <button className="link tnum grow" onClick={() => { if (player.current) player.current.currentTime = s }}>{showTime(s)} – {showTime(e)}</button>
          <button className="btn sm ghost" disabled={blocked} onClick={() => setCuts(c => c.filter((_, j) => j !== i))}>Remove cut</button>
        </li>)}
      </ul>}
      <div className="row wrap">
        <button className="btn primary" disabled={blocked || !cuts.length || duration - removed < 1} onClick={() => void trim()}>Save trimmed VOD</button>
        {!!cuts.length && <span className="muted tnum">{showTime(removed)} removed · {showTime(Math.max(0, duration - removed))} kept</span>}
      </div>
    </>}
  </section>
}

function ExportResult({ job }: { job: NonNullable<VodExportVideo['export_job']> }) {
  const toast = useToast()
  const r = (job.result ?? {}) as { name?: string; folder?: string; srt?: string; muted_words?: number; muted_music?: number; voice_music?: number; copied?: boolean; took?: number; cut_seconds?: number; encoded_seconds?: number; copied_seconds?: number }
  const show = useCallback(() => {
    api(Ok, '/api/open_folder', { folder: r.folder ?? 'vods', name: r.name ?? '' }).catch(e => toast(err(e), 'err'))
  }, [r.folder, r.name, toast])
  if (job.status === 'error') return <p className="banner err" role="alert" data-testid="vodx-error">Export failed: {job.error}</p>
  if (job.status === 'cancelled') return <p className="muted">Export cancelled.</p>
  if (job.status !== 'done') return null
  const bits = [r.cut_seconds != null ? `${fmtTime(r.cut_seconds)} cut out` : '', r.voice_music ? `music removed from ${plural(r.voice_music, 'stretch', 'stretches')}` : '',
    r.muted_music ? plural(r.muted_music, 'music stretch', 'music stretches') + ' muted' : '',
    r.muted_words ? plural(r.muted_words, 'flagged word') + ' muted' : '', r.srt ? `captions in ${r.srt}` : ''].filter(Boolean)
  const picture = r.copied ? ', with the picture copied as it is' : r.copied_seconds === 0 ? ', using the regular exact-cut encoder'
    : r.copied_seconds != null && r.encoded_seconds != null ? `, with ${fmtTime(r.copied_seconds)} of picture copied and ${r.encoded_seconds < 1 ? 'under a second' : fmtTime(r.encoded_seconds)} encoded` : ''
  return (
    <div className="panel vodx-done" data-testid="vodx-done">
      <p><b>Saved {r.name}</b>{bits.length ? ` · ${bits.join(', ')}` : ''}</p>
      {r.took != null && <p className="hint">Took {fmtTime(r.took)}{picture}.</p>}
      {job.warning && <p className="hint">{job.warning}</p>}
      <button className="btn" onClick={show}>Show in folder</button>
    </div>
  )
}

/** Export when saved (5.18.0): this saved live stream is being exported on its own, or was. */
function AutoBanner({ a, cleaned, refresh }: { a: NonNullable<VodExportVideo['auto']>; cleaned: boolean; refresh: () => Promise<void> }) {
  const waiting = a.state === 'waiting' || a.state === 'queued' || a.state === 'working'
  const dontExport = () => api(Ok, '/api/autoexport/remove', { id: a.id }).then(refresh).catch(() => {})
  if (waiting && a.exported) {
    // 5.33.0: exported, and its segments being suggested on their own (clips go first)
    return (
      <p className="banner vodx-wide row" data-testid="vodx-auto">
        <span className="grow">Exported on its own when the stream was saved. Now suggesting its segments: {a.step || 'waiting for another export to finish'}.
          {' '}Clips go first: it waits while one is rendering. The parts show under Suggest segments when it's done.</span>
        <Tip text="It won't suggest them on its own. The export is kept. If it has started, stop it with Cancel under Suggest segments, and press Suggest segments whenever you like."><button className="btn sm ghost" onClick={() => void dontExport()}>Don't suggest them</button></Tip>
      </p>)
  }
  if (waiting) {
    return (
      <p className="banner vodx-wide row" data-testid="vodx-auto">
        <span className="grow">Exporting on its own, as set when the stream was clipped live: {a.step || (a.state === 'queued' ? 'waiting for another export to finish' : 'waiting for the songs to be recognised')}.
          {' '}What it does is below, as it goes. Changes you make here don't change it.</span>
        <Tip text="It isn't exported on its own. Anything already running on it (a scan, the export) carries on: stop that below."><button className="btn sm ghost" onClick={() => void dontExport()}>Don't export it</button></Tip>
      </p>)
  }
  const what = a.state === 'done' ? (cleaned ? 'This is the finished video, exported on its own when the stream was saved. The untouched recording is under On this PC.'
    : 'Exported on its own when the stream was saved.') : a.state === 'cancelled' ? '' : "Couldn't export it on its own when the stream was saved."
  return (
    <p className={`banner vodx-wide${a.state === 'failed' ? ' err' : ''}`} data-testid="vodx-auto">{[what, a.note].filter(Boolean).join(' ')}</p>
  )
}

/** 6.8.0: chapters for the description, from this video's Segments edit: added to the description with a press (you
 *  can change them there before uploading), or why YouTube wouldn't show them. */
function Chapters({ v, desc, setDesc }: { v: VodExportVideo; desc: string; setDesc: (d: string) => void }) {
  const ch = v.chapters
  if (!ch) return null
  if (!ch.text) return <p className="hint" data-testid="vodx-yt-chapters-why">No chapters from your Segments edit “{ch.edit}”: {ch.why}</p>
  const added = desc.includes(ch.text)
  return (
    <div className="row wrap" data-testid="vodx-yt-chapters">
      <Tip start text={`Adds a chapter for each segment of your Segments edit “${ch.edit}” to the end of the description: its start in this video and its name. YouTube shows them as chapters on the video's timeline. You can change the text in the description before uploading.`}>
        <button className="btn sm" disabled={added} onClick={() => setDesc(`${desc.trimEnd()}${desc.trim() ? '\n\n' : ''}${ch.text}`)}
                data-testid="vodx-yt-chapters-add">{added ? 'Chapters added' : 'Add chapters from Segments'}</button>
      </Tip>
      <span className="muted small">{ch.text.split('\n').length} chapters from “{ch.edit}”</span>
    </div>
  )
}

/** Upload the exported file using Settings › YouTube, or open Studio and show the file for a manual upload. */
function YouTubePanel({ v, view, refresh }: { v: VodExportVideo; view: VodExport; refresh: () => Promise<void> }) {
  const toast = useToast()
  const confirm = useConfirm()
  const copy = useCopy()
  const [title, setTitle] = useState(v.yt_text?.title || v.title)
  const [desc, setDesc] = useState(v.yt_text?.description ?? '')
  const job = v.youtube_job
  const [starting, setStarting] = useState<'upload' | 'studio' | null>(null)
  const requestPending = useRef(false)
  const busy = starting !== null || job?.status === 'running'
  async function go(auto: boolean) {
    if (requestPending.current || busy) return
    requestPending.current = true
    setStarting(auto ? 'upload' : 'studio')
    try {
      // 5.41.0: Open YouTube Studio copies the title and description to paste there, as Segments and Exports do
      if (!auto) void copy(`${title.trim()}

${desc.trim()}`.trim(), 'Title and description')
      const body = { pid: v.pid, title, description: desc, auto }
      let r = await api(VodYoutube, '/api/vodexport/youtube', body)
      if (r.maybe_out) {
        if (!await confirm({ title: 'Upload it again?', ok: 'Upload again',
          body: 'The last upload stopped after Clip Radar pressed Publish, so this video may be on YouTube already. Look on your channel first.' })) return
        r = await api(VodYoutube, '/api/vodexport/youtube', { ...body, again: true })
      }
      if (r.opened) toast('YouTube Studio is opening. The title and description are copied and the video is selected in File Explorer.' + (r.thumbnail ? ` Your thumbnail, ${r.thumbnail}, is in the Pictures folder next to your projects.` : ''))
      await refresh()
    } catch (e) { toast(err(e), 'err') }
    finally { requestPending.current = false; setStarting(null) }
  }
  return (
    <section className="panel set" aria-labelledby="vodx-yt" data-testid="vodx-youtube">
      <h2 id="vodx-yt">YouTube Studio</h2>
      <label className="fld">Title <input className="input" value={title} maxLength={100} spellCheck onChange={e => setTitle(e.target.value)} data-testid="vodx-yt-title" />
        <SpellHint text={title} onFix={setTitle} /></label>
      <label className="fld">Description <textarea className="input" rows={3} value={desc} maxLength={5000} spellCheck onChange={e => setDesc(e.target.value)} />
        <SpellHint text={desc} onFix={setDesc} /></label>
      <Chapters v={v} desc={desc} setDesc={setDesc} />
      <div className="row wrap">
        <button className="btn" data-testid="vodx-yt-upload" disabled={busy || !view.browser} onClick={() => void go(true)}>
          {starting === 'upload' || job?.status === 'running' ? 'Uploading…' : 'Upload to YouTube Studio'}</button>
        <button className="btn" data-testid="vodx-yt-open" disabled={busy} onClick={() => void go(false)}>
          {starting === 'studio' ? 'Opening…' : 'Open YouTube Studio'}</button>
      </div>
      {job?.status === 'running' && <JobBar job={job} label="YouTube Studio" />}
      <p className="hint">{view.browser
        ? 'Upload sets the video language to English and uses the audience, visibility and Press Post for me choices in Settings › YouTube.'
        : 'Upload needs Microsoft Edge or Google Chrome. Open YouTube Studio shows the file to drag in.'}</p>
      {v.youtube?.state === 'ready' && !busy && <p data-testid="vodx-yt-ready">The video is in YouTube Studio. {v.youtube.language === 'en' && 'Video language is set to English. '}
        {v.youtube.left || 'Finish the details and publish it there.'}</p>}
      {v.youtube?.state === 'published' && !busy && <p role="status">Published on YouTube.</p>}
      {v.youtube?.thumbnail && !busy && <p className="banner err" role="status" data-testid="vodx-yt-thumb">{v.youtube.thumbnail}</p>}
      {job?.status === 'error' && <p className="banner err" role="alert">{job.error}</p>}
    </section>
  )
}
