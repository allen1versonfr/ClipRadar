import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { api, ApiError } from '../../api/client'
import { CancelAnswer, ChapterCheck, JobStarted, Ok, SegChapters, SegCleared, SegSaved, Segments, type SegEdit, YtHandoff } from '../../api/schemas'
import { CancelButton } from '../../components/CancelButton'
import { ContextMenu, type MenuAt } from '../../components/ContextMenu'
import { useConfirm } from '../../components/Confirm'
import { Seg } from '../../components/Seg'
import { useToast } from '../../components/Toasts'
import { usePoll } from '../../hooks/usePoll'
import { plural } from '../../format'
import { getPref, renderOpts, setPref } from '../../prefs'
import { fmtTime } from '../exports/renderStatus'
import { ChapterNote, YouTubeBox } from '../exports/Posting'
import { autoThumbnail, FileThumbnail } from '../thumbnail/ThumbnailPanel'
import { Help, Tip } from '../../components/Tip'
import { DEFAULTS, ExportEstimate, JobBar, QUALITY, SIZES, type Choices } from '../vodexport/VodExportView'
import { type Box, VodTimeline, type VodTimelineHandle, ZoomButtons } from '../vodexport/VodTimeline'
import { EmptyState } from '../../components/EmptyState'
import { addCut, cantSplit, editLen, gainToVolume, kept, mergeNext, move, pastCut, playlist, segLen, split, step, type Segment } from './model'

const loadView = () => api(Segments, '/api/segments')
const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
/** segments.MAX_SEGMENTS */
const MAX_SEGMENTS = 200
interface Draft { name: string; segments: Segment[]; ver: number; add_date: boolean }
const fromEdit = (e: SegEdit): Draft => ({ name: e.name, segments: e.segments as Segment[], ver: e.ver, add_date: e.add_date })
/** 6.7.2: what Add the stream's date does, on hover */
export const DATE_TIP = "Ends each exported video's file name with the day this stream started, written like 12∕14∕2026, not "
  + "today's date. A name with a date you typed in keeps it as you typed it. To put the date somewhere else in a name, write {date} there."

/** Segments: parts of a video sent from Export VOD, trimmed, put in order and exported as one video. */
type SegCaptions = 'off' | 'srt' | 'burn'
const SEG_CAPTIONS: Array<[string, string, string]> = [
  ['off', 'None', 'No captions. YouTube makes its own from the sound.'],
  ['srt', 'Subtitle file', 'A .srt file next to each video, with the lines heard (or as you edited them). Upload it with the video. The picture stays quick to copy.'],
  ['burn', 'On the picture', 'The lines drawn on the video, in your caption style. Every frame is made again, so it takes much longer.']]
const CAPTIONS_TIP = "Captions for each exported video, from what was heard in it (a segment's edited lines are used as you left them). "
  + 'None lets YouTube make its own; a subtitle file goes up with the video; on the picture draws them on it.'

export function SegmentsView({ open }: { open: string | undefined }) {
  const poll = usePoll(loadView, 2000)
  const edits = poll.data?.edits ?? []
  const sel = edits.find(e => e.id === open) ?? edits[0]
  const toast = useToast()
  const confirm = useConfirm()
  /** Clear list (5.8.7): every edit deleted. Videos and exported files stay; an edit exporting right now stays. */
  async function clearList() {
    const running = edits.filter(e => e.export_job?.status === 'running' || e.hear_job?.status === 'running').length
    const body = [`Deletes ${edits.length === 1 ? 'the edit' : `all ${edits.length} edits`} and ${edits.length === 1 ? 'its' : 'their'} segments.`
      + ' The videos and anything already exported stay on this PC.',
      running ? `${running === 1 ? 'The edit' : `The ${running} edits`} busy now (exporting, or being listened to) stay${running === 1 ? 's' : ''}.` : ''].filter(Boolean).join(' ')
    if (!await confirm({ title: 'Clear the list?', body, ok: 'Delete all', danger: true })) return
    try {
      const r = await api(SegCleared, '/api/segments/clear', {})
      toast(`Deleted ${plural(r.removed, 'edit')}.` + (r.busy ? ` ${plural(r.busy, 'edit')} exporting stayed.` : ''))
      if (location.hash.startsWith('#segments/')) location.hash = '#segments'
    } catch (e) { toast(err(e), 'err') }
    await poll.refresh()
  }
  return (
    <section className="segv" aria-labelledby="segv-title">
      <header className="view-head">
        <h1 id="segv-title">Segments</h1>
        <span className="muted">Parts of a stream, put together into one video, as long as you like.</span>
        {edits.length > 0 && (
          <Tip text="Deletes every edit on this list and its segments. The videos and anything already exported stay on this PC. An edit exporting right now stays.">
            <button className="btn ghost" data-testid="segv-clear" onClick={() => void clearList()}>Clear list</button>
          </Tip>)}
      </header>
      {poll.error && <p className="banner err" role="alert">{poll.error}</p>}
      {!poll.data && !poll.error && <p className="muted pad">Loading…</p>}
      {poll.data && edits.length === 0 && (
        <EmptyState title="No segments yet" testId="segv-empty" action={{ href: '#vod', label: 'Open Export VOD' }}>
          In Export VOD, play a video, press <b>Start here</b> and <b>End here</b> around a part you want, and send it here.
          Put as many parts as you like into one video.</EmptyState>
      )}
      {poll.data && sel && (
        <div className="vodx-split">
          <ul className="vodx-list" aria-label="Edits">
            {edits.map(e => (
              <li key={e.id}>
                <a href={`#segments/${e.id}`} className={`vodx-vid${e.id === sel.id ? ' on' : ''}`} aria-current={e.id === sel.id} data-testid="segv-edit">
                  <span className="t1">{e.name}</span>
                  <span className="t2 tnum">{fmtTime(e.length)} · {plural(e.segments.length, 'segment')}{e.export_job?.status === 'running' ? ' · exporting' : ''}</span>
                </a>
              </li>
            ))}
          </ul>
          <Editor key={sel.id} edit={sel} refresh={poll.refresh} yt={poll.data} />
        </div>
      )}
    </section>
  )
}

function Editor({ edit, refresh, yt }: { edit: SegEdit; refresh: () => Promise<void>; yt: Segments | undefined }) {
  const toast = useToast()
  const confirm = useConfirm()

  // ---- the edit as it is here, saved a moment after each change
  const [draft, setDraft] = useState<Draft>(() => fromEdit(edit))
  const [saving, setSaving] = useState<'saved' | 'saving' | 'error'>('saved')
  const rev = useRef(0), savedRev = useRef(0)
  const latest = useRef({ draft, id: edit.id })
  latest.current = { draft, id: edit.id }
  const history = useRef<Draft[]>([])
  const change = (fn: (d: Draft) => Draft) => {
    const current = latest.current.draft
    const next = fn(current)
    history.current = [...history.current.slice(-49), current]
    rev.current++
    latest.current.draft = next
    setDraft(next)
  }
  useEffect(() => {
    const undo = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey || event.key.toLowerCase() !== 'z') return
      if (event.target instanceof Element && event.target.closest('textarea, input:not([type]), input[type=text], input[type=search], [contenteditable=true]')) return
      const previous = history.current.pop()
      if (!previous) return
      event.preventDefault()
      const next = { ...previous, ver: latest.current.draft.ver }
      rev.current++
      latest.current.draft = next
      setDraft(next)
    }
    window.addEventListener('keydown', undo)
    return () => window.removeEventListener('keydown', undo)
  }, [])
  const dirty = rev.current !== savedRev.current
  // a segment sent from Export VOD while nothing is being changed here: shown straight away
  useEffect(() => { if (!dirty && edit.ver > draft.ver) { history.current = []; setDraft(fromEdit(edit)) } }, [edit, dirty, draft.ver])
  const pendingSave = useRef<Promise<void>>(Promise.resolve())
  const save = useCallback(() => {
    pendingSave.current = pendingSave.current.then(async () => {
      if (rev.current === savedRev.current) return
      const mine = rev.current, d = latest.current.draft
      setSaving('saving')
      try {
        const r = await api(SegSaved, '/api/segments/save', { id: latest.current.id, ver: d.ver, name: d.name, segments: d.segments, add_date: d.add_date })
        savedRev.current = mine
        const next = { ...latest.current.draft, ver: r.ver }
        latest.current.draft = next
        setDraft(next)
        setSaving('saved')
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) {
          const fresh = (await loadView().catch(() => undefined))?.edits.find(x => x.id === latest.current.id)
          if (fresh) { history.current = []; savedRev.current = rev.current; setDraft(fromEdit(fresh)) }
          toast(err(e), 'err')
          setSaving('saved')
        } else setSaving('error')
      }
      void refresh()
    })
    return pendingSave.current
  }, [refresh, toast])
  useEffect(() => {
    if (!dirty) return
    const t = setTimeout(() => void save(), 600)
    return () => clearTimeout(t)
  }, [draft, dirty, save])
  // 6.64.0: a save that failed is tried again, not only at the next change
  useEffect(() => {
    if (saving !== 'error') return
    const t = setTimeout(() => void save(), 5000)
    return () => clearTimeout(t)
  }, [saving, save])
  // leaving the screen before the save went out: send it now
  const saveOnLeave = useRef(save)
  saveOnLeave.current = save
  useEffect(() => () => {
    if (rev.current !== savedRev.current) void saveOnLeave.current()
  }, [])

  const segs = draft.segments
  const setSegs = (fn: (s: Segment[]) => Segment[]) => change(d => ({ ...d, segments: fn(d.segments) }))
  const update = (id: string, patch: Partial<Segment>) => setSegs(ss => ss.map(s => (s.id === id ? { ...s, ...patch } : s)))
  const [selId, setSelId] = useState(segs[0]?.id ?? '')
  const seg = segs.find(s => s.id === selId) ?? segs[0]
  const total = editLen(segs)

  // ---- the player: one segment (cuts skipped), or the whole edit in order
  const vid = useRef<HTMLVideoElement>(null)
  const [now, setNow] = useState(0)
  const [mode, setMode] = useState<'' | 'seg' | 'edit'>('')
  const list = useMemo(() => playlist(segs), [segs])
  const at = useRef(0)
  const [src, setSrc] = useState(`/vod/${edit.pid}`)
  const [unplayable, setUnplayable] = useState(false)
  useEffect(() => { setSrc(`/vod/${edit.pid}`); setUnplayable(false) }, [edit.pid])
  const seek = useCallback((t: number) => { const el = vid.current; if (el) { el.currentTime = t; setNow(t) } }, [])
  // 5.45.0: the video's own seek bar, moved while paused, left "Set to" at 0:00 in the audit. Its events are listened
  // to (onTimeUpdate, onSeeked); as well, while paused, where it is is looked at four times a second.
  useEffect(() => {
    const id = window.setInterval(() => {
      const el = vid.current
      if (el && el.paused) setNow(n => (Math.abs(el.currentTime - n) > 0.05 ? el.currentTime : n))
    }, 250)
    return () => window.clearInterval(id)
  }, [])
  const playing = mode === 'edit' ? segs.find(s => s.id === list[at.current]?.seg) : seg
  useEffect(() => { if (vid.current) vid.current.volume = gainToVolume(playing?.gain_db ?? 0) }, [playing?.gain_db, playing?.id])
  function playSeg() {
    if (!seg) return
    setMode('seg'); seek(seg.start); void vid.current?.play()
  }
  function playEdit() {
    if (!list.length) return
    at.current = 0; setMode('edit'); seek(list[0]!.a); void vid.current?.play()
  }
  function onTime(t: number) {
    setNow(t)
    const el = vid.current
    if (!el || el.paused) return
    if (mode === 'edit') {
      const r = step(list, at.current, t)
      if (r.stop) { el.pause(); setMode(''); return }
      if (r.seek != null) { at.current = r.i; el.currentTime = r.seek }
    } else if (mode === 'seg' && seg) {
      const skip = pastCut(seg, t)
      if (skip != null) el.currentTime = skip
      else if (t >= seg.end) { el.pause(); setMode('') }
    }
  }
  function onSeeked(t: number) {
    setNow(t)
    if (mode !== 'edit') return
    // moved by hand while the edit plays: carry on from the part it landed in, or stop following the edit
    const i = list.findIndex(r => t >= r.a - 0.3 && t < r.b)
    if (i < 0) setMode(''); else at.current = i
  }

  // ---- the video isn't open after a restart: open it
  const [opening, setOpening] = useState(false)
  useEffect(() => {
    if (edit.open || !edit.exists || opening) return
    setOpening(true)
    api(Ok, '/api/segments/open', { id: edit.id }).then(refresh).catch(e => toast(err(e), 'err')).finally(() => setOpening(false))
  }, [edit.open, edit.exists, edit.id])

  // ---- reorder by dragging (and with the arrow buttons, for the keyboard)
  const [drag, setDrag] = useState(-1)
  const moveSeg = (from: number, to: number) => setSegs(ss => move(ss, from, to))

  async function remove() {
    if (!await confirm({ title: `Delete ${draft.name}?`, ok: 'Delete', danger: true,
      body: 'The edit and its segments are removed. The video itself and anything already exported stay.' })) return
    try {
      await api(Ok, '/api/segments/delete', { id: edit.id })
      location.hash = '#segments'
    } catch (e) { toast(err(e), 'err') }
    await refresh()
  }

  const d = Math.max(1, edit.duration)
  // mode: each segment a video of its own (5.0.1), or the ticked ones joined into one
  // 5.14.0: music and flagged words each on their own; a choice saved before then (cleanup) starts both the same way
  const [c, setC] = useState<Choices & { clean_music: boolean; clean_words: boolean; mode: 'each' | 'join'; captions: SegCaptions }>(() => {
    const saved = getPref<{ cleanup?: boolean; clean_music?: boolean; clean_words?: boolean }>('segx', {})
    const both = saved.cleanup !== false
    const { cleanup: _old, ...rest } = saved
    return { ...DEFAULTS, ...getPref<Partial<Choices>>('vodx', {}), mode: 'each' as const, captions: 'off' as SegCaptions, ...rest,
      clean_music: saved.clean_music ?? both, clean_words: saved.clean_words ?? both }
  })
  const set = (patch: Partial<typeof c>) => setC(cur => { const n = { ...cur, ...patch }; setPref('segx', n); return n })
  const base = renderOpts()
  const model = c.model || String(base.whisper_model || 'small'), language = c.language || String(base.language || '')

  const tl = useRef<VodTimelineHandle>(null)
  const exporting = edit.export_job?.status === 'running'
  const ticked = segs.filter(s => s.on && segLen(s) > 0)
  const exportBody = (one?: string) => ({ id: edit.id, ...c, captions: c.captions ?? 'off', segment: one ?? '', whisper_model: model, language, hw_encode: base.hw_encode })
  function startExport(one?: string) {
    void api(JobStarted, '/api/segments/export', exportBody(one))
      .then(() => toast(one ? `Exporting ${segs.find(s => s.id === one)?.name || 'the segment'}…`
        : c.mode === 'join' ? 'Exporting the edit as one video…' : `Exporting ${plural(ticked.length, 'video')}…`))
      .catch(e => toast(err(e), 'err')).finally(() => void refresh())
  }
  const boxes: Box[] = [
    ...segs.map((s, i): Box => ({ id: s.id, start: s.start, end: s.end, lane: 0, kind: s.on ? 'seg' : 'off', edit: s.id === seg?.id,
      label: `${i + 1}. ${s.name || `Segment ${i + 1}`}` })),
    ...(seg ? seg.cuts.map(([a, b], k): Box => ({ id: `cut${k}`, start: a!, end: b!, lane: 1, kind: 'cut', edit: true, label: 'Cut' })) : []),
  ]
  function onBox(id: string, a: number, b: number) {
    if (!seg) return
    if (id.startsWith('cut')) {
      const k = Number(id.slice(3))
      return update(seg.id, { cuts: seg.cuts.map((c, j) => (j === k ? [Math.max(seg.start, a), Math.min(seg.end, b)] : c)) })
    }
    update(id, { start: a, end: b })
  }
  // 5.25.0: every other segment in time order a lighter shade on the strip, so two side by side don't read as one
  const stripAlt = new Set([...segs].sort((p, q) => p.start - q.start).filter((_, i) => i % 2 === 1).map(s => s.id))
  /** Merge with next (5.25.0): segment i and the one after it become one, named like i. */
  function mergeWithNext(i: number) {
    const a = segs[i], b = segs[i + 1]
    if (!a || !b) return
    setSegs(ss => mergeNext(ss, i))
    setSelId(a.id)
    const db = (v: number) => `${v > 0 ? '+' : ''}${v} dB`
    // 5.41.0: one segment has one volume; when the two differed, say which one it kept instead of dropping the other quietly
    toast(`Merged ${b.name || `segment ${i + 2}`} into ${a.name || `segment ${i + 1}`}.`
      + (a.gain_db !== b.gain_db ? ` Its volume is ${db(a.gain_db)}, the first one's; the second was ${db(b.gain_db)}. Change it under Volume.` : ''))
  }
  // ---- split (6.29.0): right-click a segment on the timeline or in the list, or the button under the timeline
  const [menu, setMenu] = useState<(MenuAt & { t: number }) | null>(null)
  const uploadable = canUploadAll(edit.export_job, yt)
  const playhead = () => vid.current?.currentTime ?? now
  const splitOff = (s: Segment, t: number) => cantSplit(s, t) ?? (segs.length >= MAX_SEGMENTS ? `An edit holds at most ${MAX_SEGMENTS} segments.` : undefined)
  function splitAt(id: string, t: number) {
    const s = latest.current.draft.segments.find(x => x.id === id), fresh = Math.random().toString(36).slice(2, 10)
    if (!s || splitOff(s, t)) return
    setMode('')
    setSegs(ss => split(ss, id, t, fresh))
    setSelId(fresh)
    toast(`Split at ${fmtTime(t)}. ${latest.current.draft.segments.find(x => x.id === fresh)?.name} is the new segment. Ctrl+Z undoes it.`)
  }
  /** The menu for segment s: split where you right-clicked (here, on the timeline) and where the playhead is. */
  function openMenu(p: { x: number; y: number }, s: Segment, here?: number) {
    const ph = playhead(), items = []
    if (here != null) items.push({ label: `Split here, at ${fmtTime(here)}`, fn: () => splitAt(s.id, here), off: splitOff(s, here) })
    if (here == null || (!splitOff(s, ph) && Math.abs(ph - here) >= 0.5)) {
      items.push({ label: `Split at the playhead, ${fmtTime(ph)}`, fn: () => splitAt(s.id, ph), off: splitOff(s, ph) })
    }
    setSelId(s.id)
    setMenu({ ...p, t: here ?? ph, label: `${s.name || 'Segment'}: split`, items })
  }
  function addSeg(a: number, b: number) {
    const s: Segment = { id: Math.random().toString(36).slice(2, 10), name: `Segment ${segs.length + 1}`, start: a, end: b, cuts: [], gain_db: 0, on: true, lines: null }
    setSegs(ss => [...ss, s])
    setSelId(s.id)
  }
  return (
    <div className="vodx-body segv-body vodx-two">
      <header className="row wrap segv-head vodx-wide">
        <label className="fld grow">Edit name
          <input className="input segv-name" value={draft.name} maxLength={80} spellCheck data-testid="segv-name"
                 onChange={e => change(x => ({ ...x, name: e.target.value }))} />
        </label>
        <span className="small muted" role="status" data-testid="segv-saved">
          {saving === 'error' ? <span className="err-tx">Not saved. Check that Clip Radar is running.</span> : saving === 'saving' || dirty ? 'Saving…' : 'Saved'}
        </span>
        <button className="btn danger sm" onClick={() => void remove()}>Delete edit</button>
      </header>
      <div className="row wrap vodx-wide segv-date">
        <Tip text={DATE_TIP}>
          <label className="chk"><input type="checkbox" checked={draft.add_date && !!edit.date} disabled={!edit.date} data-testid="segv-add-date"
                                        onChange={e => change(x => ({ ...x, add_date: e.target.checked }))} />
            <span>Add the stream's date<small data-testid="segv-date">{edit.date
              ? <>Files end with <b className="tnum">{edit.date}</b>, the day this stream started.</>
              : "Clip Radar doesn't know when this stream started, so there's no date to add. Type it into the names instead."}</small></span></label>
        </Tip>
      </div>
      {!edit.exists && <p className="banner err vodx-wide" role="alert">This edit's video was deleted, so it can't be played or exported.</p>}

      <div className="vodx-stagecol">
      <section className="panel set" aria-labelledby="segv-pv">
        <header className="row wrap">
          <h2 id="segv-pv" className="grow">Preview</h2>
          <span className="tnum small" data-testid="segv-length">{fmtTime(total)} long</span>
        </header>
        <div className="vodx-stage">
          {edit.open && (
            <video ref={vid} src={src} controls preload="metadata" className="vodx-video" data-testid="segv-player"
                   onTimeUpdate={e => onTime(e.currentTarget.currentTime)} onSeeked={e => onSeeked(e.currentTarget.currentTime)}
                   onPause={() => { if (mode === 'seg') setMode('') }}
                   onError={() => { if (!src.includes('preview=1')) setSrc(`/vod/${edit.pid}?preview=1`); else setUnplayable(true) }} />
          )}
          {(!edit.open || unplayable) && (
            <div className="vodx-cover"><p>{unplayable
              ? <>The preview can't play this kind of video. Open it in <a href="#vod">Export VOD</a> and press Make a version it can play.</>
              : opening ? 'Opening the video…' : edit.exists ? 'Opening the video…' : 'The video was deleted.'}</p></div>
          )}
        </div>
        <div className="vodx-strip segv-strip" role="img" aria-label={`Where the segments are in ${edit.title || 'the video'}`}
             onClick={e => { const r = e.currentTarget.getBoundingClientRect(), t = (e.clientX - r.left) / r.width * d; setMode(''); seek(t); tl.current?.show(Math.max(0, t - 60), t + 120) }}>
          {segs.map((s, i) => (
            <i key={s.id} className={`sg${s.on ? '' : ' off'}${s.id === seg?.id ? ' sel' : ''}${stripAlt.has(s.id) ? ' alt' : ''}`} title={`${i + 1}. ${s.name}`}
               style={{ left: `${s.start / d * 100}%`, width: `${Math.max(0.3, (s.end - s.start) / d * 100)}%` }} />
          ))}
          <b style={{ left: `${Math.min(100, now / d * 100)}%` }} />
        </div>
        {edit.open && <VodTimeline ref={tl} pid={edit.pid} dur={edit.duration} video={() => vid.current} boxes={boxes} sel={seg?.id}
                                   label="Timeline of the video: the segments on it, and the stretches cut out of the one picked"
                                   onSeek={t => { setNow(t); if (mode === 'seg') setMode('') }} onBox={onBox}
                                   onPick={id => { if (!id.startsWith('cut')) setSelId(id) }} onCreate={addSeg}
                                   mark={menu?.t} onMenu={(p, t, id) => {
                                     // on a cut (or under a segment): the segment it's in
                                     const s = segs.find(x => x.id === id) ?? (seg && t > seg.start && t < seg.end ? seg : undefined)
                                     if (s) openMenu(p, s, t)
                                   }} />}
        <ContextMenu at={menu} onClose={() => setMenu(null)} />
        <div className="row wrap vodx-tl-bar">
          <ZoomButtons tl={tl} />
          {seg && <button className="btn sm ghost" onClick={() => tl.current?.show(seg.start, seg.end)}>Show {seg.name || 'this segment'}</button>}
          {seg && <Tip text={splitOff(seg, now) ?? `Makes two segments out of ${seg.name || 'this one'}: one up to the playhead, one from there on. Nothing is lost, and Ctrl+Z undoes it.`}>
            <button className="btn sm ghost" data-testid="segv-split" aria-disabled={!!splitOff(seg, now)} onClick={() => splitAt(seg.id, playhead())}>Split at {fmtTime(now)}</button></Tip>}
          <span className="small muted">Drag a segment's edges to trim it. Right-click it to split it in two. Shift and drag to add a segment.</span>
        </div>
        <div className="row wrap">
          <button className="btn primary" data-testid="segv-play-edit" disabled={!list.length || !edit.open} onClick={playEdit}>
            {mode === 'edit' ? 'Playing the edit' : 'Play the edit'}</button>
          {seg && <button className="btn" disabled={!edit.open} onClick={playSeg}>Play {seg.name || 'this segment'}</button>}
          <span className="small muted tnum">{fmtTime(now)}</span>
        </div>
        <p className="hint">Play the edit plays the ticked segments in order, cuts skipped, the way the export will be.
          Turning a segment down is heard here; turning it up is only heard in the export.</p>
      </section>
      </div>
      <div className="vodx-panels">

      <section className="panel set" aria-labelledby="segv-list">
        <header className="row wrap">
          <h2 id="segv-list" className="grow">Segments</h2>
          <span className="small muted">{segs.filter(s => s.on).length} of {segs.length} ticked for the export</span>
        </header>
        {segs.length === 0
          ? <p className="muted" data-testid="segv-no-segs">No segments left. Send parts from <a href="#vod">Export VOD</a>.</p>
          : <ol className="segv-segs" aria-label="Segments, in the order they play">
              {segs.map((s, i) => (
                <li key={s.id} className={`segv-seg${s.id === seg?.id ? ' on' : ''}${drag === i ? ' dragging' : ''}`} data-testid="segv-seg"
                    onContextMenu={e => { e.preventDefault(); openMenu({ x: e.clientX, y: e.clientY }, s) }}
                    draggable onDragStart={() => setDrag(i)} onDragEnd={() => setDrag(-1)}
                    onDragOver={e => e.preventDefault()} onDrop={() => { if (drag >= 0) moveSeg(drag, i); setDrag(-1) }}>
                  <input type="checkbox" checked={s.on} aria-label={`Use ${s.name} in the export`} onChange={e => update(s.id, { on: e.target.checked })} />
                  <span className="segv-num tnum" aria-hidden>{i + 1}</span>
                  <button className="segv-pick" aria-current={s.id === seg?.id} onClick={() => { setSelId(s.id); setMode(''); seek(s.start); tl.current?.show(s.start, s.end) }}>
                    <span className="t1">{s.name || `Segment ${i + 1}`}</span>
                    <span className="t2 tnum">{fmtTime(s.start)} to {fmtTime(s.end)} · {fmtTime(segLen(s))}{s.cuts.length ? ` · ${plural(s.cuts.length, 'cut')}` : ''}</span>
                  </button>
                  <span className="segv-acts">
                    <button className="ibtn" aria-label={`Move ${s.name} up`} disabled={i === 0} onClick={() => moveSeg(i, i - 1)}>↑</button>
                    <button className="ibtn" aria-label={`Move ${s.name} down`} disabled={i === segs.length - 1} onClick={() => moveSeg(i, i + 1)}>↓</button>
                    {i < segs.length - 1 && (
                      <Tip text={`Joins this segment and the one under it (${segs[i + 1]!.name || `segment ${i + 2}`}) into one, named ${s.name || `segment ${i + 1}`}. It runs from the earlier start to the later end. Anything between them that wasn't in either is cut out, so it plays the same as before. Cut stretches stay cut.`}>
                        <button className="btn sm ghost segv-merge" data-testid="segv-merge" aria-label={`Merge ${s.name || `segment ${i + 1}`} with the next segment`}
                                onClick={() => mergeWithNext(i)}>Merge ↓</button>
                      </Tip>)}
                    <button className="ibtn" aria-label={`Remove ${s.name}`} onClick={() => setSegs(ss => ss.filter(x => x.id !== s.id))}>×</button>
                  </span>
                </li>
              ))}
            </ol>}
        <p className="hint">Drag a segment, or use the arrows, to change the order. <b>Merge ↓</b> joins a segment with the one under it;
          right-click one to split it at the playhead.
          Unticked segments stay here but aren't exported.</p>
      </section>

      {seg && <SegmentPanel key={seg.id} seg={seg} now={now} seek={seek} update={p => update(seg.id, p)} edit={edit}
                            exporting={exporting} canExport={edit.exists && !dirty} onExport={() => startExport(seg.id)} />}

      <section className="panel set" aria-labelledby="segv-ex">
        <h2 id="segv-ex">Export</h2>
        <Seg label="How the segments are exported" value={c.mode} options={[['each', 'A video for each segment', 'Each ticked segment is saved as a video of its own, in a folder named after the edit, inside the stream’s own folder in Segment exports.'],
                   ['join', 'All joined into one video', 'The ticked segments one after another, in the order they are in, as one video, saved in the stream’s own folder in Segment exports.']]}
             onChange={mode => set({ mode: mode as 'each' | 'join' })} />
        <p className="hint" data-testid="segv-mode-hint">{c.mode === 'each'
          ? <>Each ticked segment is saved as its own video, named after the segment, in a folder named after this edit (inside a folder for this stream). To export
            just one, use <b>Export this segment</b> on it.</>
          : 'The ticked segments are played one after another in one video, in the order shown.'}</p>
        <div className="row wrap"><span className="muted">Size<Help label="Size" text="Original copies each segment's picture as it is, the quickest by far (a segment then starts on the keyframe just before where you set it). Any other size makes every frame again." /></span><Seg label="Size" value={c.size} options={SIZES} onChange={size => set({ size })} /></div>
        <div className="row wrap"><span className="muted">Quality<Help label="Quality" text="How hard the encoder works on each frame when the picture is made again (any size but Original)." /></span><Seg label="Quality" value={c.quality} options={QUALITY} onChange={quality => set({ quality })} /></div>
        {/* 5.45.0: captions were always off on segment exports, though the lines heard for each segment can be edited */}
        <div className="row wrap"><span className="muted">Captions<Help label="Captions" text={CAPTIONS_TIP} /></span>
          <Seg label="Captions" value={c.captions ?? 'off'} options={SEG_CAPTIONS} onChange={v => set({ captions: v as SegCaptions })} /></div>
        <p className="hint" data-testid="segv-speed">{c.size === 'source' && c.captions === 'burn'
          ? 'Captions drawn on the picture mean every frame is made again, even at Original. A subtitle file keeps it quick.'
          : c.size === 'source' && yt?.watermark
          ? 'Your YouTube watermark goes on these (Settings › Watermark), so every frame is made again, even at Original. That takes much longer than copying the picture.'
          : c.size === 'source'
          ? 'Quick: the picture is copied as it is and only the sound is made again. Each segment starts on the nearest keyframe up to 2.5 seconds before where you set it.'
          : 'A new size means every frame is made again. Original makes the export many times quicker.'}</p>
        <label className="chk"><input type="checkbox" checked={c.clean_music} data-testid="segv-clean-music" onChange={e => set({ clean_music: e.target.checked })} />
          <span>Deal with music<small>Music the copyright scan found is erased or muted, as set on Export VOD. Scan the video in Export VOD first.</small></span></label>
        <label className="chk"><input type="checkbox" checked={c.clean_words} data-testid="segv-clean-words" onChange={e => set({ clean_words: e.target.checked })} />
          <span>Mute flagged words<small>Words in the categories <a href="#settings/safety">Settings › Content check</a> mutes, as ticked on
            Export VOD.</small></span></label>
        <footer className="vodx-go">
          {exporting
            ? <><JobBar job={edit.export_job!} label="Exporting" />
                <CancelButton job={edit.export_job!} onAsked={refresh} testId="segv-export-cancel" /></>
            // 6.30.0: once there's a set to upload, Upload all is the green one and this steps back
            : <button className={uploadable ? 'btn' : 'btn primary'} data-testid="segv-export" disabled={!edit.exists || total < 1 || dirty}
                      onClick={() => startExport()}>
                {c.mode === 'each' ? `Export ${plural(ticked.length, 'video')}${uploadable ? ' again' : ''} · ${fmtTime(total)}`
                  : `Export one video · ${fmtTime(total)}${segs.some(s => s.on) ? ` · ${plural(list.length, 'part')}` : ''}`}</button>}
        </footer>
        {!exporting && edit.exists && !dirty && total >= 1 && <ExportEstimate path="/api/segments/estimate" body={exportBody()} />}
        <ExportDone key={`${edit.id} ${edit.export_job?.started}`} job={edit.export_job} edit={edit} yt={yt} refresh={refresh} />
      </section>
      </div>
    </div>
  )
}

/** One segment: its name, where it starts and ends, the stretches cut out and its volume. */
function SegmentPanel({ seg, now, seek, update, edit, exporting, canExport, onExport }: {
  seg: Segment; now: number; seek: (t: number) => void; update: (p: Partial<Segment>) => void; edit: SegEdit
  exporting: boolean; canExport: boolean; onExport: () => void
}) {
  const [cutFrom, setCutFrom] = useState(-1)
  const inside = now >= seg.start && now <= seg.end
  const setStart = (t: number) => update({ start: Math.max(0, Math.min(t, seg.end - 1)) })
  const setEnd = (t: number) => update({ end: Math.min(edit.duration || Infinity, Math.max(t, seg.start + 1)) })
  return (
    <section className="panel set" aria-labelledby="segv-one" data-testid="segv-detail">
      <header className="row wrap">
        <h2 id="segv-one" className="grow">{seg.name || 'Segment'}</h2>
        <button className="btn" data-testid="segv-export-one" disabled={!canExport || exporting || segLen(seg) < 0.5} onClick={onExport}>
          Export this segment · {fmtTime(segLen(seg))}</button>
      </header>
      <label className="fld">Name <input className="input" value={seg.name} maxLength={80} spellCheck onChange={e => update({ name: e.target.value })} data-testid="segv-seg-name" /></label>

      <div className="segv-ends">
        <Trim label="Starts" at={seg.start} set={setStart} now={now} seek={seek} />
        <Trim label="Ends" at={seg.end} set={setEnd} now={now} seek={seek} />
      </div>

      <div className="set">
        <h3 className="segv-h3">Cut out</h3>
        <div className="row wrap">
          {cutFrom < 0
            ? <button className="btn sm" disabled={!inside} onClick={() => setCutFrom(now)} data-testid="segv-cut-a">Cut from here</button>
            : <>
                {/* 5.45.0: going back before "Cut from" cuts that stretch too; the button used to stay greyed out, unexplained */}
                <button className="btn sm primary" disabled={Math.abs(now - cutFrom) < 0.1} data-testid="segv-cut-b"
                        onClick={() => { update(addCut(seg, cutFrom, now)); setCutFrom(-1) }}>Cut to here</button>
                <span className="small tnum">{Math.abs(now - cutFrom) < 0.1 ? `From ${fmtTime(cutFrom)}: play on or go back to choose where the cut ends`
                  : `From ${fmtTime(Math.min(cutFrom, now))} to ${fmtTime(Math.max(cutFrom, now))} (${fmtTime(Math.abs(now - cutFrom))})`}</span>
                <button className="btn sm ghost" onClick={() => setCutFrom(-1)}>Never mind</button>
              </>}
        </div>
        {!inside && cutFrom < 0 && <p className="hint">Play inside this segment to cut a stretch out of it.</p>}
        {seg.cuts.length > 0 && (
          <ul className="segv-cuts" aria-label="Stretches cut out">
            {seg.cuts.map(([a, b], i) => (
              <li key={i}>
                <button className="link tnum" onClick={() => seek(Math.max(seg.start, a! - 2))}>{fmtTime(a!)} to {fmtTime(b!)} ({fmtTime(b! - a!)})</button>
                <button className="btn sm ghost" onClick={() => update({ cuts: seg.cuts.filter((_, k) => k !== i) })}>Put back</button>
              </li>
            ))}
          </ul>
        )}
        <p className="hint tnum">Plays for {fmtTime(segLen(seg))}{kept(seg).length > 1 ? ` in ${kept(seg).length} parts` : ''}.</p>
      </div>

      <label className="fld">Volume <span className="range-row">
        <input type="range" min={-12} max={12} step={1} value={seg.gain_db} aria-label="Volume of this segment" data-testid="segv-gain"
               onChange={e => update({ gain_db: Number(e.target.value) })} />
        <span className="tnum">{seg.gain_db > 0 ? '+' : ''}{seg.gain_db} dB</span></span></label>

    </section>
  )
}

function Trim({ label, at, set, now, seek }: { label: string; at: number; set: (t: number) => void; now: number; seek: (t: number) => void }) {
  return (
    <div className="segv-trim">
      <span className="muted small">{label}</span>
      <button className="link tnum" onClick={() => seek(at)}>{fmtTime(at)}</button>
      <span className="row">
        <button className="btn sm ghost" aria-label={`${label} a second earlier`} onClick={() => set(at - 1)}>−1s</button>
        <button className="btn sm ghost" aria-label={`${label} a second later`} onClick={() => set(at + 1)}>+1s</button>
        <button className="btn sm" onClick={() => set(now)}>Set to {fmtTime(now)}</button>
      </span>
    </div>
  )
}

const UPLOAD_WORD: Record<SegEdit['upload_all'][number]['state'], string> = {
  waiting: 'Waiting', uploading: 'Uploading…', ready: 'In YouTube Studio', published: 'Published on YouTube',
  failed: 'Failed', skipped: 'Already in YouTube Studio, left as it is',
}

/** 6.8.0: Upload all to YouTube: each exported segment of the edit, in order, all on one YouTube Studio page (6.31.0), and
 *  where each one is. A failed one doesn't stop the rest; one already in YouTube Studio is skipped. */
function UploadAll({ edit, refresh, files, typed }: { edit: SegEdit; refresh: () => Promise<void>; files: string[]; typed: Record<string, Typed> }) {
  const making = useMaking(edit.id)
  const toast = useToast()
  const [starting, setStarting] = useState(false)
  const job = edit.upload_job
  const running = starting || job?.status === 'running'
  async function go() {
    if (running) return
    setStarting(true)
    try { await api(JobStarted, '/api/segments/youtube_all', { id: edit.id, items: Object.entries(typed).map(([file, t]) => ({ file, ...t })) }); await refresh() }
    catch (e) { toast(err(e), 'err') }
    finally { setStarting(false) }
  }
  const rows = edit.upload_all
  return (
    <div className="segv-upall" data-testid="segv-upload-all">
      <div className="row wrap">
        <Tip start text="Uploads every exported segment of this edit to YouTube, one after another on one page, in Clip Radar's own browser window with the choices in Settings › YouTube, and publishes each one while Press Post for me is on. Each goes up with the title and description in its own box below. A segment already in YouTube Studio is skipped. If one fails, the rest still go up.">
          <button className="btn primary segv-upall-go" disabled={running || !!making} onClick={() => void go()} data-testid="segv-upload-all-go">
            {running ? 'Uploading all…' : 'Upload all to YouTube'}</button>
        </Tip>
        {job?.status === 'running' && <CancelButton job={job} label="Stop" onAsked={refresh} testId="segv-upload-all-stop" />}
        {!running && (making
          ? <button className="btn" disabled={making.stop} onClick={() => stopMaking(edit.id)} data-testid="segv-thumbs-stop">{making.stop ? 'Stopping…' : 'Stop'}</button>
          : <Tip text="Makes a thumbnail for every segment that has none yet, from its best frame, and Upload all puts each one on its video. Change any of them in its own box below. The first time, it gets the part that cuts the streamer out (13 MB).">
              <button className="btn" onClick={() => void makeAll(edit.id, files, toast)} data-testid="segv-thumbs-all">Make all thumbnails</button></Tip>)}
      </div>
      {making && <p className="muted" role="status" data-testid="segv-thumbs-step">Making thumbnail {Math.min(making.done + 1, files.length)} of {files.length}. Upload all waits for them.</p>}
      {job?.status === 'running' && job.step && <p className="muted" aria-live="polite" data-testid="segv-upload-all-step">{job.step}</p>}
      {rows.length > 0 && (
        <ul className="segv-files" aria-label="Upload all to YouTube">
          {rows.map(r => (
            <li key={r.path} data-testid="segv-upload-row" data-state={r.state}>{r.name}{' '}
              <span className={r.state === 'failed' ? 'err-tx' : r.state === 'uploading' ? '' : 'muted'}>
                {UPLOAD_WORD[r.state]}{r.state === 'published' && r.took ? ` (${Math.max(1, Math.round(r.took))} s, not counting the upload itself)` : ''}{r.state === 'failed' && r.error ? `: ${r.error}` : ''}{r.state === 'ready' && r.left ? `. ${r.left}` : ''}{r.thumbnail ? `. ${r.thumbnail}` : ''}
              </span></li>
          ))}
        </ul>
      )}
    </div>
  )
}

// 6.40.0: Make all thumbnails, by edit: it goes on while you're on another screen, and is shown again when you're back
type Making = { done: number; stop: boolean; job: string }
const makings = new Map<string, Making>()
const watching = new Set<() => void>()
function setMaking(id: string, m: Making | null) { if (m) makings.set(id, m); else makings.delete(id); watching.forEach(f => f()) }
const useMaking = (id: string) => useSyncExternalStore(f => { watching.add(f); return () => { watching.delete(f) } }, () => makings.get(id))
function stopMaking(id: string) {
  const m = makings.get(id)
  if (!m) return
  setMaking(id, { ...m, stop: true })
  if (m.job) void api(CancelAnswer, '/api/cancel', { job: m.job }).catch(() => {})
}
async function makeAll(id: string, files: string[], toast: ReturnType<typeof useToast>) {
  if (makings.has(id)) return
  let made = 0, failed = 0, why = ''
  setMaking(id, { done: 0, stop: false, job: '' })
  const stopped = () => !!makings.get(id)?.stop
  for (const [n, file] of files.entries()) {
    if (stopped()) break
    setMaking(id, { done: n, stop: false, job: '' })
    try { if (await autoThumbnail({ file }, stopped, job => { const m = makings.get(id); if (m) setMaking(id, { ...m, job }) })) made++ }
    catch (e) { failed++; why = err(e) }
  }
  const s = stopped()
  setMaking(id, null)
  if (failed) toast(`${plural(failed, 'thumbnail')} couldn't be made: ${why}`, 'err')
  else if (made) toast(`${s ? 'Stopped. ' : ''}${made} of ${plural(files.length, 'segment')} ${made === 1 ? 'has' : 'have'} a thumbnail. Change any of them in its box.`)
  else if (!s) toast("These go up as Shorts, and YouTube doesn't take a thumbnail for those.")
}

type Exported = { name: string; length: number; path?: string | undefined }
/** The videos the last finished export made. */
function exportedFiles(job: SegEdit['export_job']): Exported[] {
  if (job?.status !== 'done') return []
  const r = (job.result ?? {}) as { name?: string; length?: number; path?: string; files?: Exported[] }
  return r.files ?? [{ name: r.name ?? '', length: r.length ?? 0, path: r.path }]
}
/** Upload all to YouTube is offered: more than one exported video, and YouTube uploads are on. */
const canUploadAll = (job: SegEdit['export_job'], yt: Segments | undefined) =>
  exportedFiles(job).filter(f => f.path).length > 1 && (yt?.uploads?.youtube ?? true)

type Typed = { title: string; description: string }
// 6.76.1: what's typed in each exported segment's YouTube box, by file, newest last. Kept on this PC, as the export itself
// is: it was lost on leaving the screen
const TYPED_MOST = 100
const typedTexts = () => getPref<Record<string, Typed>>('segtyped', {})
function keepText(file: string, t: Typed) {
  const { [file]: _old, ...rest } = typedTexts()
  const all = Object.fromEntries([...Object.entries(rest), [file, t] as const].slice(-TYPED_MOST))
  setPref('segtyped', all)
  return all
}

/** 6.75.0: chapters for an exported segment, put at the end of its description with a press, and whether YouTube will show
 *  the ones in it. */
function SegmentChapters({ edit, file, desc, setDesc, check }: {
  edit: string; file: string; desc: string; setDesc: (d: string) => void; check: (description: string) => Promise<ChapterCheck>
}) {
  const [busy, setBusy] = useState(false)
  const [why, setWhy] = useState('')
  const has = times(desc) > 1
  const latest = useRef({ desc, setDesc })          // opening the video can take a moment: what you type meanwhile stays
  useEffect(() => { latest.current = { desc, setDesc } })
  async function add() {
    setBusy(true); setWhy('')
    try {
      const r = await api(SegChapters, '/api/segments/chapters', { id: edit, file })
      const now = latest.current, whole = `${now.desc.trimEnd()}${now.desc.trim() ? '\n\n' : ''}${r.text}`
      if (!r.text) setWhy(`No chapters. ${r.why}`)
      else if (whole.length > 5000) setWhy('The chapters don’t fit: YouTube takes 5,000 characters in a description.')
      else now.setDesc(whole)
    } catch (e) { setWhy(err(e)) }
    finally { setBusy(false) }
  }
  return (
    <>
      <div className="row wrap">
        <Tip start text="Puts chapters at the end of the description, for YouTube to show on the video's timeline: the moments you kept, where the activity or game changes, then the best moments found. At most 12, a minute or more apart, timed without the stretches you cut out. You can change them in the description before uploading.">
          <button className="btn sm" disabled={busy || has} onClick={() => void add()} data-testid="segv-chapters">{has ? 'Chapters added' : busy ? 'Adding…' : 'Add chapters'}</button>
        </Tip>
      </div>
      {why && !has && <p className="hint" role="status" data-testid="segv-chapters-why">{why}</p>}
      {times(desc) > 0 && <ChapterNote text={desc} check={check} where="its moment or activity starts" />}
    </>
  )
}
/** How many lines of a description start with a time, as chapters do (ytclips._CHAPTER). */
const times = (text: string) => text.match(/^[ \t]*(?:\d{1,2}:)?\d{1,2}:\d\d(?!\d)/gm)?.length ?? 0

/** One exported segment's YouTube box. */
function SegmentYouTube({ edit, file, yt, refresh, several, making, started, typed, onType }: {
  edit: SegEdit; file: Exported & { path: string }; yt: Segments | undefined; refresh: () => Promise<void>; several: boolean
  making: Making | undefined; started: unknown; typed: Typed | undefined; onType: (t: Typed) => void
}) {
  const toast = useToast()
  const check = useCallback((description: string) => api(ChapterCheck, '/api/segments/check_chapters', { id: edit.id, file: file.path, description }), [edit.id, file.path])
  /** Chapters YouTube wouldn't take don't go up, or into what's copied. */
  async function prepare(description: string) {
    if (!times(description)) return description
    const r = await check(description)
    if (r.why) toast(`The chapters were left out. ${r.why}`)
    return r.description
  }
  return (
    <YouTubeBox id={file.path} quiet={canUploadAll(edit.export_job, yt)} label={several ? `YouTube: ${file.name}` : 'YouTube'}
                title0={typed?.title ?? file.name.replace(/\.[^.]+$/, '').replace(/ \(\d+\)$/, '')} desc0={typed?.description ?? ''} state={yt?.youtube[file.path]}
                can={yt?.uploads?.youtube ?? true} publish={yt?.uploads?.publish ?? false} onDone={refresh}
                onType={(title, description) => onType({ title, description })} prepare={prepare}
                note={(desc, setDesc) => <SegmentChapters edit={edit.id} file={file.path} desc={desc} setDesc={setDesc} check={check} />}
                send={(auto, title, description) => api(YtHandoff, '/api/segments/youtube', { id: edit.id, file: file.path, title, description, auto })}>
      <FileThumbnail of={{ file: file.path }} again={`${making?.done} ${started}`} /></YouTubeBox>
  )
}

function ExportDone({ job, edit, yt, refresh }: {
  job: SegEdit['export_job']; edit: SegEdit; yt: Segments | undefined; refresh: () => Promise<void>
}) {
  const toast = useToast()
  const making = useMaking(edit.id)
  const [typed, setTyped] = useState(typedTexts)
  if (!job || job.status === 'running') return null
  if (job.status === 'error') return <p className="banner err" role="alert" data-testid="segv-error">Export failed: {job.error}</p>
  if (job.status === 'cancelled') return <p className="muted">Export cancelled.</p>
  if (job.status !== 'done') return null
  const r = (job.result ?? {}) as { name?: string; folder?: string; srt?: string; length?: number; parts?: number; took?: number }
  const files = exportedFiles(job)
  return (
    <div className="vodx-done" data-testid="segv-done">
      {files.length === 1
        ? <p><b>Saved {files[0]!.name}</b> · {fmtTime(files[0]!.length)}</p>
        : <>
            <p><b>Saved {files.length} videos</b> · {fmtTime(r.length ?? 0)} in all</p>
            {/* 6.8.0: every exported segment to YouTube, one after another. 6.30.0: first, before the list of files */}
            {canUploadAll(job, yt) && <UploadAll edit={edit} refresh={refresh} files={files.flatMap(f => f.path ? [f.path] : [])}
                                                  typed={Object.fromEntries(files.flatMap(f => f.path && typed[f.path] ? [[f.path, typed[f.path]!]] : []))} />}
            <ul className="segv-files">{files.map(f => <li key={f.name}>{f.name} <span className="muted tnum">{fmtTime(f.length)}</span></li>)}</ul>
          </>}
      {r.took != null && <p className="hint">Made from {plural(r.parts ?? 0, 'part')} in {fmtTime(r.took)}.</p>}
      {job.warning && <p className="hint">{job.warning}</p>}
      <button className="btn" onClick={() => void api(Ok, '/api/open_folder', { folder: r.folder ?? 'segments', name: files.length === 1 ? files[0]!.name : '' }).catch(e => toast(err(e), 'err'))}>Show in folder</button>
      {/* 5.1.3: each exported segment to YouTube */}
      {files.flatMap(f => f.path ? [{ ...f, path: f.path }] : []).map(f => (
        <SegmentYouTube key={f.path} edit={edit} file={f} yt={yt} refresh={refresh} several={files.length > 1} making={making} started={job.started}
                        typed={typed[f.path]} onType={t => setTyped(keepText(f.path, t))} />
      ))}
    </div>
  )
}
