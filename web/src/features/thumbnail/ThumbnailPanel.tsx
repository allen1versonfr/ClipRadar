import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { api } from '../../api/client'
import { FileThumb, JobStarted, ThumbFrame, VodThumb } from '../../api/schemas'
import { CancelButton } from '../../components/CancelButton'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { fmtTime } from '../exports/renderStatus'
import { usePoll } from '../../hooks/usePoll'
import { fontCss } from '../watermark/geometry'
import { aim, COLORS, draw, FONT_CHOICES, lookOf, preset, toJpg, MOST_LABELS, W, type Design, type Label, type Look, type Mate } from './draw'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const url = (pid: string, id: string, person = false) => `/api/thumbnail/frame?video=${encodeURIComponent(pid)}&id=${encodeURIComponent(id)}${person ? '&person=1' : ''}`
const LOOKS: Array<[Look, string, string]> = [
  ['cut', 'Cut out', 'The streamer cut out of the picture, with a white edge and a glow in the colour you pick, over the blurred stream.'],
  ['box', 'In a box', 'The face big in a box with a white edge, over the stream.'],
  ['full', 'Whole picture', 'The frame itself fills the thumbnail. Best when the camera is the whole stream.'],
  ['call', 'Call', 'Like a Discord video call: one or two faces in their own tiles with names, and your words in a speech bubble.'],
  ['split', 'Side by side', 'Two faces, half the picture each, with your words as a shout on top.'],
  ['react', 'Reaction', 'The streamer’s face huge on one side, over what they’re watching.']]

const LABELS: Array<[string, string]> = [
  ['FULL STREAM', 'Puts it along the bottom, to say this is the whole stream.'],
  ['FULL VOD', 'Puts it along the bottom, to say this is the whole recording.'],
  ['DAY 1', 'Puts it along the bottom, for a series. You can change the number after.']]

/** The other moment the second person in a Call comes from, if it's not this frame. */
const mateFrame = (d: Design, all: ThumbFrame[]) => ['call', 'split', 'react'].includes(d.look) && d.other && d.other !== 'same' && d.other !== d.frame
  ? all.find(f => f.id === d.other && (f.face || d.look === 'react')) : undefined

/** A frame, the streamer cut out of it (null without one) and a Call's second person, loaded with the lettering. */
async function load(pid: string, f: ThumbFrame, font: string, other?: ThumbFrame) {
  const one = async (src: string) => { const i = new Image(); i.src = src; await i.decode(); return i }
  const [img, cut, second] = await Promise.all([one(url(pid, f.id)), f.person ? one(url(pid, f.id, true)).catch(() => null) : null,
    other ? one(url(pid, other.id)).catch(() => null) : null,
    document.fonts?.load(fontCss(font, 40)).catch(() => [])])
  const mate: Mate | null = other && second ? { img: second, face: other.face, cam: other.cam } : null
  return { img: img!, cut, mate }
}

function Picture({ pid, frame, design, width, label, all = [], ...rest }: { pid: string; frame: ThumbFrame; design: Design; width: number; label: string; all?: ThumbFrame[] } & Record<string, unknown>) {
  const c = useRef<HTMLCanvasElement>(null)
  const [got, setGot] = useState<{ key: string; img: HTMLImageElement; cut: HTMLImageElement | null; mate: Mate | null }>()
  const other = mateFrame(design, all)
  const key = `${frame.id} ${design.font} ${other?.id ?? ''}`
  // drawn again only when something on it changed: the screen itself is drawn several times a second while the video plays
  const what = JSON.stringify([frame, design, other ?? null])
  useEffect(() => {
    const [f, d, o] = JSON.parse(what) as [ThumbFrame, Design, ThumbFrame | null]
    if (got?.key === key) { if (c.current) draw(c.current, got.img, f, d, got.cut, got.mate); return }
    let live = true
    // the one before stays up while the next loads: no flash of an empty picture
    load(pid, f, d.font, o ?? undefined).then(r => { if (live) setGot({ key, ...r }) }, () => {})
    return () => { live = false }
  }, [pid, key, what, got])
  return <canvas ref={c} width={width} height={Math.round(width * 9 / 16)} role="img" aria-label={label} data-ready={got?.key === key || undefined} {...rest} />
}

/** What a thumbnail is made for: an open VOD, or an exported segment's or a compilation's file. */
export type ThumbFor = Pick<FileThumb, 'id' | 'title' | 'exists' | 'thumb' | 'job'>

const fileUrl = (of: ThumbFile) => '/api/thumbnail?' + new URLSearchParams(of).toString()
/** a segment's file, or a compilation's name */
export type ThumbFile = { file: string } | { made: string }

/** 6.40.0: the first of six for a video that has none yet, made and put on it without the editor. True when it has one now. */
export async function autoThumbnail(of: ThumbFile, stopped: () => boolean, onJob: (id: string) => void): Promise<boolean> {
  const get = () => api(FileThumb, fileUrl(of))
  let v = await get()
  if (v.thumb?.file) return true
  if (v.short || stopped()) return false
  let f = v.thumb?.frames.find(x => x.round > 0)
  if (!f) {
    const { job } = await api(JobStarted, '/api/thumbnail/find', { video: v.id })
    onJob(job)
    do { await new Promise(r => setTimeout(r, 400)); v = await get() } while (v.job?.status === 'running')
    if (v.job?.status === 'error') throw new Error(v.job.error ?? '')
    f = v.thumb?.frames.find(x => x.round > 0)
  }
  if (!f || stopped()) return false
  const d = preset(f, 0), { img, cut, mate } = await load(v.id, f, d.font)
  await api(VodThumb, '/api/thumbnail/save', { video: v.id, image: toJpg(img, f, d, cut, mate), design: d })
  return true
}

/** The panel for an exported segment or a compilation, in its YouTube box (6.40.0). again: asked for again when this changes. auto
 *  (6.61.0): one with none yet gets the first of six by itself. Don't use takes it off for good: its frames are still there. */
export function FileThumbnail({ of, now, again, auto }: { of: ThumbFile; now?: () => number; again?: unknown; auto?: boolean }) {
  const [busy, setBusy] = useState(false)
  const { data, refresh } = usePoll(useCallback(() => api(FileThumb, fileUrl(of)), [fileUrl(of)]), 700, busy)
  const running = data?.job?.status === 'running'
  useEffect(() => { void refresh() }, [again, refresh])
  useEffect(() => { setBusy(running) }, [running])
  const wants = !!auto && !!data && !data.short && data.exists && !data.job && !data.thumb?.file && !data.thumb?.frames.length
  const started = useRef(false), gone = useRef(false)
  useEffect(() => { gone.current = false; return () => { gone.current = true } }, [])
  useEffect(() => {
    if (!wants || started.current) return
    started.current = true
    // it says so in the panel when it can't, and the button to make them is still there
    void autoThumbnail(of, () => gone.current, () => void refresh()).catch(() => {}).then(() => { if (!gone.current) void refresh() })
  }, [wants, of, refresh])
  if (!data) return null
  if (data.short) return <p className="hint" data-testid="thumb-short">This goes up as a Short, and YouTube doesn't take a thumbnail for those.</p>
  return <ThumbnailPanel v={data} now={now} refresh={refresh} inBox />
}

/** Make a thumbnail (6.39.0): six made from the video's best frames, one picked and changed in the editor, and used by the
 *  upload. now: where the player is, for Use the moment on screen. inBox: in a YouTube box, not a panel of its own. */
export function ThumbnailPanel({ v, now, refresh, inBox }: { v: ThumbFor; now?: number | (() => number) | undefined; refresh: () => Promise<void>; inBox?: boolean }) {
  const toast = useToast()
  const id = useId()
  const t = v.thumb
  const all = t?.frames ?? []
  const choices = [...all.filter(f => f.round === t?.round && f.round > 0), ...all.filter(f => !f.round)]
  const [pick, setPick] = useState('')
  // each choice keeps its own changes; the saved one starts as it was saved
  const [edits, setEdits] = useState<Record<string, Design>>({})
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState(false)
  // the people are the same on every choice, so their names are typed once
  const [names, setNames] = useState<Pick<Design, 'name' | 'name2'>>({})
  const job = v.job
  const button = inBox ? 'Upload to YouTube' : 'Upload to YouTube Studio'
  const H = inBox ? 'h4' : 'h2'
  const finding = job?.status === 'running'
  const saved = t?.design as Design | null | undefined
  const designOf = (f: ThumbFrame, n: number): Design => ({ ...(saved ? { name: saved.name, name2: saved.name2 } : {}),
    ...(edits[f.id] ?? (saved?.frame === f.id ? { ...preset(f, n), ...saved } : preset(f, n))), ...names })
  const n = Math.max(0, choices.findIndex(f => f.id === (pick || saved?.frame)))
  const sel = choices[n]
  const d = sel && designOf(sel, n)
  const usedFrame = t?.file && saved ? all.find(f => f.id === saved.frame) : undefined

  async function run(what: string, fn: () => Promise<void>) {
    if (busy) return
    setBusy(what)
    try { await fn(); await refresh() } catch (e) { toast(err(e), 'err') } finally { setBusy('') }
  }
  const find = () => run('find', async () => { setOpen(true); await api(JobStarted, '/api/thumbnail/find', { video: v.id }); setPick('') })
  const grab = () => run('grab', async () => { const f = await api(ThumbFrame, '/api/thumbnail/grab', { video: v.id, t: typeof now === 'function' ? now() : now }); setPick(f.id); setOpen(true) })
  const use = (frame: ThumbFrame, x: Design) => run('use', async () => {
    const { img, cut, mate } = await load(v.id, frame, x.font, mateFrame(x, all))
    const r = await api(VodThumb, '/api/thumbnail/save', { video: v.id, image: toJpg(img, frame, x, cut, mate), design: x })
    toast(`Thumbnail saved as ${r.file}. ${button} puts it on the video.`)
    setOpen(false)
  })
  const drop = () => run('drop', async () => { await api(VodThumb, '/api/thumbnail/forget', { video: v.id }) })

  const progress = finding && <div className="row wrap" role="status" data-testid="thumb-finding"><progress className="grow" max={1} value={job.progress} aria-label="Finding frames" />
    <span className="small muted">{job.step || 'Looking for the best frames'}</span><CancelButton job={job} onAsked={refresh} testId="thumb-cancel" /></div>
  const problem = job?.status === 'error' && <p className="banner err" role="alert">{job.error}</p>
  return (
    <section className={inBox ? 'thumb-in' : 'panel set'} aria-labelledby={`${id}h`} data-testid="thumb-panel">
      <H id={`${id}h`}>Thumbnail</H>
      {t?.file && <div className="row thumb-used" data-testid="thumb-using">
        {usedFrame && saved && <Picture pid={v.id} all={all} frame={usedFrame} design={{ ...preset(usedFrame, 0), ...saved }} width={384} label="The thumbnail in use" />}
        <span className="grow small">{button} puts <b>{t.file}</b> on the video.</span>
        <Tip text="The upload goes without a thumbnail, and YouTube picks one. The picture stays in the Pictures folder next to your projects."><button className="btn sm ghost" data-testid="thumb-forget" disabled={!!busy} onClick={() => void drop()}>Don't use it</button></Tip></div>}
      {!choices.length && !finding && <p className="hint">Makes 6 thumbnails from the best moments in this video. Pick one, change what you like, and it goes on the video when you upload it.
        The first time, it also gets the part that cuts the streamer out (13 MB).</p>}
      {!open && progress}{!open && problem}
      <div className="row wrap">
        {choices.length > 0 || finding ? <button className="btn" data-testid="thumb-open" onClick={() => setOpen(true)}>{t?.file ? 'Change thumbnail' : 'Pick a thumbnail'}</button>
          : <button className="btn" data-testid="thumb-find" disabled={!!busy || !v.exists} onClick={() => void find()}>Make 6 thumbnails</button>}
        {!finding && now !== undefined && <Tip text="Makes a thumbnail from the moment the video player is stopped at."><button className="btn ghost" data-testid="thumb-grab" disabled={!!busy || !v.exists} onClick={() => void grab()}>
          {busy === 'grab' ? 'Getting it…' : typeof now === 'number' ? `Use the moment on screen (${fmtTime(now)})` : 'Use the moment on screen'}</button></Tip>}
      </div>
      {open && createPortal(<Editor v={v} all={all} choices={choices} n={n} d={d} designOf={designOf} note={t?.note ?? ''} busy={busy} finding={finding}
                       inUse={!!t?.file && !!d && JSON.stringify(saved) === JSON.stringify(d)} progress={progress} problem={problem} onPick={setPick}
                       set={x => {
                         if ('name' in x || 'name2' in x) setNames(o => ({ ...o, ...x }))
                         else if (sel && d) setEdits(e => ({ ...e, [sel.id]: { ...d, ...x } }))
                       }} onUse={use} onMore={() => void find()} onClose={() => setOpen(false)} />, document.body)}
    </section>
  )
}

interface EditorProps {
  v: ThumbFor; all: ThumbFrame[]; choices: ThumbFrame[]; n: number; d: Design | undefined; designOf: (f: ThumbFrame, n: number) => Design
  note: string; busy: string; finding: boolean; inUse: boolean; progress: ReactNode; problem: ReactNode
  onPick: (id: string) => void; set: (x: Partial<Design>) => void; onUse: (f: ThumbFrame, d: Design) => Promise<void>; onMore: () => void; onClose: () => void
}

/** The editor: the picked one big, the six under it, and what can be changed on the right. */
function Editor({ v, all, choices, n, d, designOf, note, busy, finding, inUse, progress, problem, onPick, set, onUse, onMore, onClose }: EditorProps) {
  const id = useId()
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    box.current?.focus()
    return () => before?.focus()
  }, [])
  // the button you pressed can be greyed out (Make 6 more), which leaves the focus nowhere: Escape and Tab still work
  useEffect(() => { if (!box.current?.contains(document.activeElement)) box.current?.focus() }, [busy, finding])
  const frame = d && (all.find(f => f.id === d.frame) ?? choices[n])
  const look = d && frame ? lookOf(frame, d.look) : 'full'
  // who else can be in the call: the other person in this frame, or a face from another moment of the same stream
  const others = frame && !v.thumb?.mixed ? all.filter(f => f.id !== frame.id && f.face) : []
  const behind = frame && !v.thumb?.mixed ? all.filter(f => f.id !== frame.id) : []
  const two = (look === 'call' || look === 'split') && !!d && (d.other === 'same' ? !!frame?.face2 : !!d.other && !!mateFrame(d, all))
  const held = useRef(false)
  // what a drag or the arrow keys move: the arrow, or one of the name labels
  const [moving, setMoving] = useState<number | 'arrow'>('arrow')
  const marks = d?.labels ?? []
  const movable = !!d && (!!d.arrow || marks.length > 0)
  const spot = (which: number | 'arrow') => which === 'arrow' ? d?.arrow : marks[which]
  function move(which: number | 'arrow', x: number, y: number) {
    const at = aim(x, y)
    if (which === 'arrow') set({ arrow: at })
    else set({ labels: marks.map((l, i) => i === which ? { ...l, ...at } : l) })
  }
  const mark = (i: number, x: Partial<Label>) => set({ labels: marks.map((l, j) => j === i ? { ...l, ...x } : l) })
  /** the nearest thing to the pointer is what's dragged */
  function grabAt(e: PointerEvent<HTMLCanvasElement>) {
    const r = e.currentTarget.getBoundingClientRect()
    const x = (e.clientX - r.left) / (r.width || W) * W, y = (e.clientY - r.top) / (r.width || W) * W
    const all: Array<number | 'arrow'> = [...(d?.arrow ? ['arrow' as const] : []), ...marks.map((_, i) => i)]
    const far = (w: number | 'arrow') => Math.hypot(spot(w)!.x - x, spot(w)!.y - y)
    return all.sort((a, b) => far(a) - far(b))[0]!
  }
  function point(e: PointerEvent<HTMLCanvasElement>, which: number | 'arrow') {
    const r = e.currentTarget.getBoundingClientRect()
    if (spot(which) && r.width) move(which, (e.clientX - r.left) / r.width * W, (e.clientY - r.top) / r.width * W)
  }
  function nudge(e: KeyboardEvent) {
    const by = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[e.key]
    const which = spot(moving) ? moving : d?.arrow ? 'arrow' : 0
    const at = spot(which)
    if (!at || !by) return
    e.preventDefault()
    move(which, at.x + by[0]!, at.y + by[1]!)
  }
  function onKey(e: KeyboardEvent) {
    e.stopPropagation()
    if (e.key === 'Escape') { e.preventDefault(); onClose() }
    else if (e.key === 'Tab') {                         // keep the focus in the editor
      const f = [...(box.current?.querySelectorAll<HTMLElement>('button:not(:disabled),input,[tabindex="0"]') ?? [])]
      const i = f.indexOf(document.activeElement as HTMLElement)
      if (e.shiftKey ? i <= 0 : i === f.length - 1) { e.preventDefault(); f[e.shiftKey ? f.length - 1 : 0]?.focus() }
    }
  }
  return (
    <div className="modal-back" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal thumb-ed" role="dialog" aria-modal="true" aria-labelledby={`${id}h`} ref={box} tabIndex={-1} onKeyDown={onKey} data-testid="thumb-editor">
        <div className="row"><h2 id={`${id}h`}>Thumbnail</h2><span className="grow muted small thumb-of">{v.title}</span>
          <button className="btn sm ghost" data-testid="thumb-close" onClick={onClose}>Close</button></div>
        {progress}{problem}
        {note && !finding && <p className="banner" role="status" data-testid="thumb-note">{note}</p>}
        {d && frame && <div className="thumb-two">
          <div className="thumb-left">
            <Picture pid={v.id} all={all} frame={frame} design={d} width={W} label={`Thumbnail: ${d.words.replaceAll('*', '')}`} data-testid="thumb-big" className={`thumb-big${movable ? ' aim' : ''}`}
                     tabIndex={movable ? 0 : undefined} onKeyDown={nudge}
                     onPointerDown={(e: PointerEvent<HTMLCanvasElement>) => { if (movable) { const which = grabAt(e); setMoving(which); held.current = true; e.currentTarget.setPointerCapture?.(e.pointerId); point(e, which) } }}
                     onPointerMove={(e: PointerEvent<HTMLCanvasElement>) => { if (held.current) point(e, moving) }}
                     onPointerUp={() => { held.current = false }} onPointerCancel={() => { held.current = false }} />
            <h3>Pick one <span className="muted small">made from the best moments in this video</span></h3>
            <div className="thumb-row" role="group" aria-label="Thumbnails to pick from">
              {choices.map((f, i) => {
                const x = designOf(f, i), fr = all.find(a => a.id === x.frame) ?? f
                return <button key={f.id} className={`thumb-pick${i === n ? ' on' : ''}`} aria-pressed={i === n} data-testid="thumb-pick" onClick={() => onPick(f.id)}>
                  <Picture pid={v.id} all={all} frame={fr} design={x} width={512} label={x.words.replaceAll('*', '') || `Thumbnail ${i + 1}`} />
                  <span className="small muted">{f.round ? f.title || (f.face ? 'Clear face' : 'Scene') : 'Your moment'}, {fmtTime(f.t)}</span></button>
              })}
            </div>
          </div>
          <div className="thumb-ctl">
            <label className="fld">Words <input className="input" value={d.words} maxLength={60} spellCheck data-testid="thumb-words" onChange={e => set({ words: e.target.value })} />
              <span className="muted small">Put *stars* around a word to colour it.</span></label>
            <label className="fld">Bottom words <input className="input" value={d.words2 ?? ''} maxLength={24} spellCheck data-testid="thumb-words2" placeholder={look === 'call' ? 'Not used in a call' : 'FULL STREAM, DAY 1, LOL!'} disabled={look === 'call'} onChange={e => set({ words2: e.target.value })} /></label>
            {look !== 'call' && <div className="row wrap" role="group" aria-label="Ready-made bottom words">{LABELS.map(([t, why]) =>
              <Tip key={t} text={why}><button className="btn sm" onClick={() => set({ words2: t })}>{t}</button></Tip>)}</div>}
            <div className="fld">Lettering <Seg label="Lettering" value={d.font} options={FONT_CHOICES} onChange={font => set({ font })} /></div>
            <div className="fld">Colour <div className="row thumb-colors" role="radiogroup" aria-label="Colour">{COLORS.map(([c, name]) =>
              <button key={c} role="radio" aria-checked={d.color === c} aria-label={name} title={name} className={d.color === c ? 'on' : ''} style={{ background: c }} onClick={() => set({ color: c })} />)}</div></div>
            <div className="fld">{two ? 'Who says it' : 'Words go'} <Seg label={two ? 'Who says it' : 'Words go'} value={d.side} options={[['left', 'Left'], ['right', 'Right']]} onChange={s => set({ side: s as Design['side'] })} /></div>
            {frame.face && <>
              <div className="fld">Streamer <Seg label="Streamer" value={look} options={frame.person ? LOOKS : LOOKS.filter(([k]) => k !== 'cut' && k !== 'react')} onChange={x => set({ look: x as Look, size: x === 'full' ? 120 : 100, ...(x === 'call' || x === 'split' ? { font: 'montserrat', color: COLORS[0]![0] } : {}),
                  // the other frame means someone else in one look and the picture behind in another
                  ...(x === 'react' ? { other: '' } : look === 'react' ? { other: frame.face2 ? 'same' : '' } : {}) })} />
                {!frame.person && !note && <span className="muted small" data-testid="thumb-nocut">Cutting them out didn't come out well on this frame. Try another one under Frame.</span>}</div>
              <label className="fld">Face size <input type="range" min={look === 'full' ? 100 : 60} max={look === 'full' ? 250 : 180} step={5} value={d.size} data-testid="thumb-size" onChange={e => set({ size: Number(e.target.value) })} /></label></>}
            {look === 'react' && behind.length > 0 && <div className="fld"><span>Behind<Help label="Behind" text="What fills the picture behind the face: this moment without the facecam, or another moment of this video." /></span>
              <div className="thumb-frames" role="radiogroup" aria-label="Behind">
                <button role="radio" aria-checked={!d.other} className={d.other ? '' : 'on'} data-testid="thumb-alone" onClick={() => set({ other: '' })}>This one</button>
                {behind.map(f => <button key={f.id} role="radio" aria-checked={d.other === f.id} className={d.other === f.id ? 'on' : ''} aria-label={`Behind: ${fmtTime(f.t)}`} title={fmtTime(f.t)} data-testid="thumb-behind" onClick={() => set({ other: f.id })}>
                  <img src={url(v.id, f.id)} alt="" loading="lazy" /></button>)}</div></div>}
            {(look === 'call' || look === 'split') && <>
              {(frame.face2 || others.length > 0) && <div className="fld"><span>Second person<Help label="Second person" text="Who is in the other half of the call: someone on screen in this frame, or the face from another moment of this video. One person gives one big tile." /></span>
                <div className="thumb-frames" role="radiogroup" aria-label="Second person">
                  <button role="radio" aria-checked={!two} className={two ? '' : 'on'} data-testid="thumb-alone" onClick={() => set({ other: '' })}>Nobody</button>
                  {frame.face2 && <button role="radio" aria-checked={d.other === 'same'} className={d.other === 'same' ? 'on' : ''} data-testid="thumb-same" onClick={() => set({ other: 'same' })}>In this frame</button>}
                  {others.map(f => <button key={f.id} role="radio" aria-checked={d.other === f.id} className={d.other === f.id ? 'on' : ''} aria-label={`Face at ${fmtTime(f.t)}`} title={fmtTime(f.t)} data-testid="thumb-mate" onClick={() => set({ other: f.id })}>
                    <img src={url(v.id, f.id)} alt="" loading="lazy" /></button>)}</div></div>}
              {look === 'call' && <label className="fld">{two ? 'Name on the left' : 'Name'} <input className="input" value={d.name ?? ''} maxLength={24} spellCheck={false} data-testid="thumb-name" onChange={e => set({ name: e.target.value })} /></label>}
              {look === 'call' && two && <label className="fld">Name on the right <input className="input" value={d.name2 ?? ''} maxLength={24} spellCheck={false} data-testid="thumb-name2" onChange={e => set({ name2: e.target.value })} /></label>}
            </>}
            <div className="fld"><span>Name labels<Help label="Name labels" text="A name in a dark box you can drag anywhere on the big picture, to say who's who. The arrow keys move the last one you touched." /></span>
              {marks.map((l, i) => <div className="row" key={i}><input className="input grow" value={l.text} maxLength={24} spellCheck={false} aria-label={`Label ${i + 1}`} data-testid="thumb-label" onFocus={() => setMoving(i)} onChange={e => mark(i, { text: e.target.value })} />
                <button className="btn sm ghost" aria-label={`Remove label ${i + 1}`} onClick={() => { set({ labels: marks.filter((_, j) => j !== i) }); setMoving('arrow') }}>Remove</button></div>)}
              {marks.length < MOST_LABELS && <Tip start text="Adds a name you can drag to the person it belongs to."><button className="btn sm" data-testid="thumb-label-add" onClick={() => { set({ labels: [...marks, { text: 'Name', x: 320 + marks.length * 320, y: 230 }] }); setMoving(marks.length) }}>Add a label</button></Tip>}</div>
            <div className="fld">Extras
              <Tip start text="A red arrow and circle. Drag it on the big picture to what it should point at."><label className="chk"><input type="checkbox" checked={!!d.arrow} data-testid="thumb-arrow" onChange={e => set({ arrow: e.target.checked ? { x: 640, y: 92 } : null })} /><span>Arrow and circle</span></label></Tip>
              {look !== 'call' && look !== 'split' && <Tip start text="Makes the picture behind the words darker, so they're easier to read."><label className="chk"><input type="checkbox" checked={d.dark} data-testid="thumb-dark" onChange={e => set({ dark: e.target.checked })} /><span>Darken the background</span></label></Tip>}</div>
            {all.length > 1 && <div className="fld"><span>Frame<Help label="Frame" text="The moment from the video this thumbnail is made on. Your words and choices stay." /></span>
              <div className="thumb-frames" role="radiogroup" aria-label="Frame">{all.map(f =>
                <button key={f.id} role="radio" aria-checked={f.id === frame.id} className={f.id === frame.id ? 'on' : ''} aria-label={`Frame at ${fmtTime(f.t)}`} title={fmtTime(f.t)} data-testid="thumb-frame" onClick={() => set({ frame: f.id })}>
                  <img src={url(v.id, f.id)} alt="" loading="lazy" /></button>)}</div></div>}
            <button className="btn primary" data-testid="thumb-use" disabled={!!busy || inUse} onClick={() => void onUse(frame, d)}>{busy === 'use' ? 'Saving…' : inUse ? 'In use' : 'Use this thumbnail'}</button>
            <button className="btn" data-testid="thumb-more" disabled={!!busy || finding || !v.exists} onClick={onMore}>{finding ? 'Making 6 more…' : 'Make 6 more'}</button>
            <span className="muted small">It's added when the video goes to YouTube.</span>
          </div>
        </div>}
      </div>
    </div>
  )
}
