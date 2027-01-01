import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { api } from '../../api/client'
import { type CamSeg, ExportFormat, FramingSuggest } from '../../api/schemas'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { RENDER_DEFAULTS, type RenderOpts } from '../../prefs'
import { FONTS, fontCss } from '../watermark/geometry'
import { boxesAt, type Cams, camsAt, type Fix, followsCams, holds, moveFix, removeFix } from './cams'
import { camRects, layoutOf, MAX_CAMS, MAX_TEXT_SIZE } from './draw'
import { LOOKS } from './look'
import { LookPicker } from './LookPicker'
import { PickFace } from './PickFace'

// Review's Text and Layout tabs (the original page's #pane-text and #pane-layout): your render style,
// shared with the current page through vc_opts; the preview shows every change at once.

type SetOpts = (patch: Partial<RenderOpts>, persist?: boolean) => void
type Preset = { name: string; opts: Record<string, unknown> }

/** The layouts, each with what it does to the picture (render.py's filter for it). */
export const LAYOUTS: Array<[string, string, string]> = [
  ['split', 'Cam + game', 'Your facecam on top, the game under it. Clip Radar finds the camera; you can fix its box under Facecam.'],
  ['full', 'Whole frame', 'The picture cropped to fill the frame, kept on your face when one is found. Zoom and Focus pick the part.'],
  ['cam', 'Cam only', 'Just the facecam, filling the frame. Two or three facecams go one above the other.'],
  ['blur', 'Blur fit', 'The whole picture, never cropped, on a blurred copy of itself that fills the rest of the frame.'],
  ['square_cam', 'Square blur cam only', 'Center your facecam in a square over a blurred copy of the camera. Multiple cameras stack inside the square.'],
  ['square', 'Square blur', 'A square of the picture (Zoom and Focus pick which part) in the middle, on a blurred copy of it.']]

export const SWATCHES = ['#ffe600', '#ffd21f', '#ffb800', '#fff27a', '#ffffff', '#4fd1ff', '#5ee6a8', '#ff6b8b']
export const CAP_TEMPLATES: Preset[] = [
  { name: 'Signature yellow', opts: { caption_style: 'pop', caption_color: '#ffe600', caption_font: 'montserrat', uppercase: true, caption_motion: 'word', words_per_line: 3, caption_emph: false, cap_outline: 120 } },
  { name: 'Karaoke', opts: { caption_style: 'karaoke', caption_color: '#ffd21f', caption_font: 'poppins', uppercase: true, caption_motion: 'none', words_per_line: 4, caption_emph: false } },
  { name: 'Boxed', opts: { caption_style: 'box', caption_color: '#ffe600', caption_font: 'inter', uppercase: true, caption_motion: 'pop', words_per_line: 3, caption_emph: false } },
  { name: 'Bold bounce', opts: { caption_style: 'pop', caption_color: '#ffb800', caption_font: 'luckiest', uppercase: true, caption_motion: 'bounce', words_per_line: 2, caption_emph: true } },
  { name: 'Clean subtitles', opts: { caption_style: 'clean', caption_color: '#ffffff', caption_font: 'inter', uppercase: false, caption_motion: 'fade', words_per_line: 6, caption_emph: false } },
  { name: 'Word by word', opts: { caption_style: 'pop', caption_color: '#ffe600', caption_font: 'anton', uppercase: true, caption_motion: 'reveal', words_per_line: 4, caption_emph: false } },
]
/** The download the first time the voices are told apart (speakers.MODEL_MB). */
const VOICE_MB = 28
/** What a saved caption style keeps, and a saved framing. */
export const CAP_KEYS = ['captions', 'caption_pos', 'caption_color', 'caption_size', 'words_per_line', 'uppercase', 'caption_style', 'caption_font',
  'caption_anim', 'caption_motion', 'caption_speed', 'caption_emph', 'caption_filler', 'caption_punct', 'caption_spacing', 'caption_offset',
  'cap_x', 'cap_y', 'cap_outline', 'cap_shadow', 'title_style', 'title_font', 'title_size', 'title_color', 'title_outline', 'title_x', 'title_y', 'title_fit', 'caption_fit',
  'speakers', 'speaker_colors'] as const
export const FRAME_KEYS = ['layout', 'cam', 'cams', 'cam_height', 'game_zoom', 'game_x', 'track', 'track_target', 'focus_y', 'aspect', 'punch', 'cam_track'] as const
const pick = (o: RenderOpts, keys: readonly string[]) => Object.fromEntries(keys.map(k => [k, o[k]]))
/** Reset to default: how captions and titles look out of the box; positions stay. */
export const styleDefaults = () => Object.fromEntries(CAP_KEYS.filter(k => !['cap_x', 'cap_y', 'title_x', 'title_y'].includes(k))
  .map(k => [k, RENDER_DEFAULTS[k as keyof typeof RENDER_DEFAULTS]])) as Partial<RenderOpts>

export function Range({ label, value, min, max, step = 1, out, onChange, title }: {
  label: string; value: number; min: number; max: number; step?: number; out: string; onChange: (v: number) => void; title?: string
}) {
  return (
    <label className="rv-range" title={title}>
      <span>{label}</span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={e => onChange(Number(e.target.value))} />
      <output className="tnum">{out}</output>
    </label>
  )
}
function Check({ label, checked, onChange, title }: { label: string; checked: boolean; onChange: (v: boolean) => void; title?: string }) {
  return <label className="chk" title={title}><input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} /><span>{label}</span></label>
}
function Fonts({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <div className="rv-fonts" role="radiogroup" aria-label={label}>
      {Object.entries(FONTS).map(([k, f]) => (
        <button key={k} role="radio" aria-checked={value === k} className={value === k ? 'on' : ''} title={f.label}
                style={{ font: fontCss(k, ({ montserrat: 9.5, luckiest: 11, poppins: 12, classic: 11.5 } as Record<string, number>)[k] ?? 13 * f.scale) }}
                onClick={() => onChange(k)}>{f.label}</button>
      ))}
    </div>
  )
}
/** A name typed in a row instead of a browser prompt. */
function NameRow({ label, onSave, onCancel }: { label: string; onSave: (name: string) => void; onCancel: () => void }) {
  const [v, setV] = useState('')
  return (
    <form className="row wrap" onSubmit={e => { e.preventDefault(); if (v.trim()) onSave(v.trim()) }}>
      <input className="input grow" aria-label={label} placeholder={label} autoFocus spellCheck value={v} onChange={e => setV(e.target.value)}
             onKeyDown={e => { if (e.key === 'Escape') onCancel() }} />
      <button className="btn sm" type="submit" disabled={!v.trim()}>Save</button>
      <button className="btn sm ghost" type="button" onClick={onCancel}>Cancel</button>
    </form>
  )
}
function Presets({ list, onUse, onDelete }: { list: Preset[]; onUse: (p: Preset) => void; onDelete?: (i: number) => void }) {
  if (!list.length) return <span className="muted small">None yet.</span>
  return (
    <div className="rv-presets">
      {list.map((p, i) => (
        <span key={p.name} className="rv-preset">
          <button className="btn sm" onClick={() => onUse(p)} title="Use this">{p.name}</button>
          {onDelete && <button className="ibtn" aria-label={`Delete ${p.name}`} onClick={() => onDelete(i)}>×</button>}
        </span>
      ))}
    </div>
  )
}
const Sec = ({ title, children }: { title: string; children: ReactNode }) => <section className="rv-sec"><h3 className="sub">{title}</h3>{children}</section>

const TITLE_STYLES: Array<[string, string]> = [['box', 'White box'], ['dark', 'Dark box'], ['accent', 'Color box'], ['outline', 'Outline'], ['yellow', 'Yellow on black']]
const CAP_STYLES: Array<[string, string]> = [['pop', 'Pop'], ['box', 'Highlight'], ['karaoke', 'Karaoke'], ['glow', 'Glow'], ['clean', 'Clean']]
const pct = (v: unknown) => `${Number(v)}%`
// the Outline title's text colours: white, the yellow most clip channels use, and a few more
const TITLE_COLORS = ['#ffffff', '#ffe600', '#2fe36f', '#00d1ff', '#ff4fa3', '#ff5a36']

export function TextPanel({ opts, set, capPresets, whisper, guides, onGuides, onRelisten, onSavePresets }: {
  opts: RenderOpts; set: SetOpts; capPresets: Preset[]; whisper: boolean; guides: boolean; onGuides: (v: boolean) => void
  onRelisten: () => void; onSavePresets: (list: Preset[]) => Promise<void>
}) {
  const toast = useToast()
  const [naming, setNaming] = useState(false)
  const motion = String(opts.caption_motion || (opts.caption_anim ? 'pop' : 'none'))
  const off = Number(opts.caption_offset) || 0
  const colours = RENDER_DEFAULTS.speaker_colors.map((c, i) => String((opts.speaker_colors as string[] | undefined)?.[i] ?? c))
  return (
    <div className="rv-pane" data-testid="rv-text">
      <Sec title="Title">
        <span className="hint">Drag it on the preview to move it.</span>
        <Seg label="Title style" value={String(opts.title_style)} options={TITLE_STYLES} onChange={v => set({ title_style: v })} />
        <Fonts label="Title font" value={String(opts.title_font)} onChange={v => set({ title_font: v })} />
        <Range label="Size" value={Number(opts.title_size)} min={60} max={MAX_TEXT_SIZE.title} step={5} out={pct(opts.title_size)} onChange={v => set({ title_size: v })} />
        <Check label="Auto size: a short title bigger, a long one smaller" checked={opts.title_fit !== false} onChange={v => set({ title_fit: v })} />
        {opts.title_style === 'outline' && (
          <div className="rv-swatches" role="radiogroup" aria-label="Title text colour" data-testid="title-colors">
            {TITLE_COLORS.map(c => (
              <button key={c} role="radio" aria-checked={String(opts.title_color).toLowerCase() === c} aria-label={`Title text colour ${c}`}
                      className={String(opts.title_color).toLowerCase() === c ? 'on' : ''} style={{ background: c }} onClick={() => set({ title_color: c })} />
            ))}
            <input type="color" aria-label="Custom title text colour" value={String(opts.title_color || '#ffffff')} onChange={e => set({ title_color: e.target.value })} />
          </div>
        )}
        {(opts.title_style === 'outline' || opts.title_style === 'yellow') && (
          <Range label="Border" value={Number(opts.title_outline ?? 100)} min={0} max={300} step={10} out={pct(opts.title_outline ?? 100)}
                 onChange={v => set({ title_outline: v })} />
        )}
      </Sec>
      <Sec title="Captions">
        <Check label="Captions on the video" checked={!!opts.captions} onChange={v => set({ captions: v })} />
        {!whisper && <span className="hint">Captions need Whisper, which isn't available in this install.</span>}
        {opts.captions && <>
          <Seg label="Caption style" value={String(opts.caption_style)} options={CAP_STYLES} onChange={v => set({ caption_style: v })} />
          <Fonts label="Caption font" value={String(opts.caption_font)} onChange={v => set({ caption_font: v })} />
          <div className="rv-swatches" role="radiogroup" aria-label="Highlight colour">
            {SWATCHES.map(c => (
              <button key={c} role="radio" aria-checked={String(opts.caption_color).toLowerCase() === c} aria-label={`Highlight colour ${c}`}
                      className={String(opts.caption_color).toLowerCase() === c ? 'on' : ''} style={{ background: c }} onClick={() => set({ caption_color: c })} />
            ))}
            <input type="color" aria-label="Custom highlight colour" value={String(opts.caption_color)} onChange={e => set({ caption_color: e.target.value })} />
          </div>
          <div className="row"><label className="chk inline"><input type="checkbox" checked={!!opts.speakers} data-testid="cap-speakers" onChange={e => set({ speakers: e.target.checked })} />
            <span>A colour for each person</span></label>
            <Help label="A colour for each person" text={`Clip Radar tells the voices in a clip apart and gives each person their own caption colour. The person heard most keeps your normal style. The first time, it downloads a ${VOICE_MB} MB voice model. If it gets someone wrong, fix it in the Captions tab. People talking over each other, or very short lines, can be mixed up.`} /></div>
          {!!opts.speakers && <div className="rv-swatches" data-testid="cap-speaker-colors">
            {colours.map((c, i) => (
              <label key={i} className="fld inline">Person {i + 2}
                <input type="color" value={c} onChange={e => set({ speaker_colors: colours.map((x, j) => (j === i ? e.target.value : x)) })} /></label>
            ))}
          </div>}
          <Range label="Text size" value={Number(opts.caption_size)} min={50} max={MAX_TEXT_SIZE.caption} step={5} out={pct(opts.caption_size)} onChange={v => set({ caption_size: v })} />
          <Check label="Auto size: one size through the clip, smaller only when words don't fit" checked={opts.caption_fit !== false} onChange={v => set({ caption_fit: v })} />
          <Range label="Words at once" value={Number(opts.words_per_line)} min={1} max={6} out={String(opts.words_per_line)} onChange={v => set({ words_per_line: v })} />
          <Range label="Outline" value={Number(opts.cap_outline ?? 100)} min={0} max={250} step={10} out={pct(opts.cap_outline ?? 100)} onChange={v => set({ cap_outline: v })} />
          <Range label="Shadow" value={Number(opts.cap_shadow ?? 100)} min={0} max={250} step={10} out={pct(opts.cap_shadow ?? 100)} onChange={v => set({ cap_shadow: v })} />
          <div className="fld">Templates
            <Presets list={CAP_TEMPLATES} onUse={p => { set({ ...p.opts, caption_anim: p.opts.caption_motion !== 'none' }); toast(`Using "${p.name}".`) }} />
          </div>
          <div className="fld">Saved styles
            <Presets list={capPresets} onUse={p => { set(p.opts); toast(`Using "${p.name}".`) }}
                     onDelete={i => void onSavePresets(capPresets.filter((_, j) => j !== i))} />
            {naming ? <NameRow label="Name this caption and title style" onCancel={() => setNaming(false)} onSave={async name => {
              await onSavePresets(capPresets.filter(p => p.name !== name).concat([{ name, opts: pick(opts, CAP_KEYS) }]))
              setNaming(false); toast(`Saved "${name}".`)
            }} /> : (
              <span className="row wrap">
                <button className="btn sm" onClick={() => setNaming(true)}>Save this style…</button>
                <button className="btn sm ghost" title="Captions and title back to how they look out of the box"
                        onClick={() => { set(styleDefaults()); toast('Caption and title style reset.') }}>Reset to default</button>
              </span>
            )}
          </div>
          <label className="fld inline">Position
            <select className="input" value={String(opts.caption_pos)} onChange={e => set({ caption_pos: e.target.value })}>
              <option value="auto">Automatic</option><option value="top">Top</option><option value="middle">Middle</option>
              <option value="bottom">Bottom</option><option value="custom">Where you dragged it</option>
            </select>
          </label>
          <label className="fld inline">Animation
            <select className="input" value={motion} onChange={e => set({ caption_motion: e.target.value, caption_anim: e.target.value !== 'none' })}>
              <option value="pop">Pop in (each line)</option><option value="word">Word pop (each word)</option><option value="bounce">Bounce</option>
              <option value="fade">Fade in</option><option value="slide">Slide up</option><option value="reveal">Word by word</option><option value="none">None</option>
            </select>
          </label>
          {motion !== 'none' && <Range label="Speed" value={Number(opts.caption_speed) || 100} min={50} max={200} step={10} out={pct(Number(opts.caption_speed) || 100)} onChange={v => set({ caption_speed: v })} />}
          <Range label="Line spacing" title="Space between the two lines of a long caption" value={Number(opts.caption_spacing) || 100} min={100} max={200} step={10}
                 out={pct(Number(opts.caption_spacing) || 100)} onChange={v => set({ caption_spacing: v })} />
          <Range label="Timing" title="Captions a little early or late compared with the voice? Minus is earlier, plus is later" value={off} min={-1000} max={1000} step={50}
                 out={`${off > 0 ? '+' : ''}${(off / 1000).toFixed(2)} s`} onChange={v => set({ caption_offset: v })} />
          <Check label="Highlight strong words" title='Words like "no way", "insane" and shouted words stay in the highlight colour' checked={!!opts.caption_emph} onChange={v => set({ caption_emph: v })} />
          <Check label='Keep "um" and "uh"' checked={opts.caption_filler !== false} onChange={v => set({ caption_filler: v })} />
          <Check label="Keep punctuation" checked={opts.caption_punct !== false} onChange={v => set({ caption_punct: v })} />
          <Check label="Capital letters" checked={!!opts.uppercase} onChange={v => set({ uppercase: v })} />
          <label className="fld inline">Accuracy
            <select className="input" value={String(opts.whisper_model)} onChange={e => { set({ whisper_model: e.target.value }); onRelisten() }}>
              <option value="base">Fast</option><option value="small">Balanced</option><option value="medium">Accurate (slow)</option><option value="large-v3">Best (GPU)</option>
            </select>
          </label>
          <label className="fld inline">Language
            <select className="input" value={String(opts.language)} onChange={e => { set({ language: e.target.value }); onRelisten() }}>
              {[['', 'Automatic'], ['en', 'English'], ['es', 'Spanish'], ['pt', 'Portuguese'], ['fr', 'French'], ['de', 'German'], ['it', 'Italian'],
                ['ar', 'Arabic'], ['tr', 'Turkish'], ['ru', 'Russian'], ['pl', 'Polish'], ['ja', 'Japanese'], ['ko', 'Korean']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
        </>}
      </Sec>
      <div className="row wrap">
        <button className="btn sm" onClick={() => { set({ title_x: RENDER_DEFAULTS.title_x, title_y: RENDER_DEFAULTS.title_y, cap_x: 0.5, cap_y: 0.7, caption_pos: 'auto' }); toast('Title and captions are back in their usual places.') }}>Reset positions</button>
        <Check label="Show what TikTok covers" checked={guides} onChange={onGuides} />
      </div>
      <p className="hint">Style changes apply to clips you keep from now on.</p>
    </div>
  )
}

/** /api/framing/<project>'s query: the layout you're on, so Auto-frame fills it in (auto: run by itself on opening a video). */
export function framingQuery(o: RenderOpts, auto = false): string {
  return new URLSearchParams({ layout: String(o.layout || 'split'), cam: (Array.isArray(o.cam) ? o.cam : []).join(','),
    layout_auto: o.layout_auto ? '1' : '', aspect: String(o.aspect || '9:16'), auto: auto ? '1' : '' }).toString()
}

/** What was found, under the picture: Layout › Facecam › Follow by itself. */
export function camsNote(cams: Cams | null, busy: boolean): string {
  if (!cams) return busy ? 'Finding the facecam in this clip…' : "Couldn't look for the facecam, so the box you drew is used."
  if (!cams.available) return "Face finding isn't available in this copy, so the box you drew is used."
  return `${cams.reason}.`
}

const CAM_TRACK: Array<[string, string, string]> = [
  ['auto', 'Follow by itself', "Finds the camera in each clip and keeps the box on it when it's moved, made bigger, or someone joins, and on a person who walks about. "
    + 'Fix a box by dragging: Clip Radar remembers how you cut it for this streamer. Where no face is found, the box you drew is used.'],
  ['off', 'Fixed', 'The box stays exactly where it is, in every clip. It starts from the one found in this clip, and you can draw your own.']]

export function LayoutPanel({ opts, set, pid, clip = '', thumb = '', frameUrl, frameAt, framePresets, trackNote, onSavePresets, wideOnly = false, cams = null, near = null, camsBusy = false, onFix }: {
  opts: RenderOpts; set: SetOpts; pid: string; clip?: string; frameAt: number; frameUrl?: string | undefined
  /** a picture of the clip, for the Look choices */
  thumb?: string; framePresets: Preset[]; trackNote: string
  onSavePresets: (list: Preset[]) => Promise<void>
  /** what Clip Radar found over this clip (cams.ts), whether it's still looking, and sending it a correction */
  cams?: Cams | null; camsBusy?: boolean
  /** until they're found: where the nearest clip had them (cams.ts) */
  near?: CamSeg[] | null
  onFix?: (f: Fix, show?: (segs: CamSeg[]) => CamSeg[]) => void
  /** the YouTube edit (5.4): always 16:9, so the shape isn't offered */
  wideOnly?: boolean
}) {
  const toast = useToast()
  const [naming, setNaming] = useState(false)
  const [autoNote, setAutoNote] = useState('')
  const [autoBusy, setAutoBusy] = useState(false)
  const lay = layoutOf(opts), beside = lay === 'cam' && opts.aspect === '16:9'
  // Follow by itself: the boxes found at the frame shown; the drawn ones when there are none (or it's Fixed)
  const shownAt = Math.round(frameAt * 10) / 10, auto = followsCams(opts)
  const seg = auto && onFix ? camsAt(cams?.segs ?? near, shownAt) : null
  const looking = auto && !!onFix && camsBusy && !cams && !seg       // no box yet, rather than one from another video (6.70.1)
  const [draft, setDraft] = useState<number[] | null>(null)          // a found box being dragged
  const rects = seg ? boxesAt(seg, shownAt) : looking ? (draft ? [draft] : []) : camRects(opts)
  // which facecam the box you drag is for (Cam 1 is `cam`, the others are `cams`)
  const [camAt, setCamAt] = useState(0)
  const ci = Math.max(0, Math.min(camAt, rects.length - 1)), cam = draft ?? rects[ci] ?? camRects(opts)[0]!
  /** The boxes with this stretch of the clip changed, shown until the clip has been worked out again. */
  const patched = (change: (s: CamSeg) => CamSeg) => (segs: CamSeg[]) => segs.map(s => (s === seg ? change(s) : s))
  const setCam = (box: number[], save = true) => seg || looking ? setDraft(box) : ci === 0 ? set({ cam: box }, save)
    : set({ cams: rects.slice(1).map((r, i) => (i === ci - 1 ? box : r)) }, save)
  // A box drawn while the clip is looked at is your correction of what's found, once it is (6.70.1).
  const early = useRef<{ clip: string; box: number[] } | null>(null)
  useEffect(() => {
    const e = early.current
    if (!e || (looking && e.clip === clip)) return
    early.current = null
    setDraft(null)
    if (!seg || e.clip !== clip) return
    const i = Math.max(0, seg.faces.findIndex(f => holds(e.box, f))), f = moveFix(seg, i, e.box)
    if (f) onFix!(f, patched(s => ({ ...s, rects: s.rects.map((r, j) => (j === i ? e.box : r)), moves: s.moves?.map((m, j) => (j === i ? [] : m)) })))
  }, [looking, clip])
  function addCam() {
    // a new box in a corner the others don't use, to drag onto the next camera
    const spots = [[0.75, 0, 0.25, 0.25], [0, 0.75, 0.25, 0.25], [0.75, 0.75, 0.25, 0.25], [0, 0, 0.25, 0.25]]
    const free = spots.find(s => !rects.some(r => Math.abs(r[0]! - s[0]!) < 0.1 && Math.abs(r[1]! - s[1]!) < 0.1)) ?? spots[0]!
    if (seg) {
      onFix!({ do: 'add', box: free }, patched(s => ({ ...s, rects: [...s.rects, free], moves: s.moves && [...s.moves, []], faces: [...s.faces, null], src: [...s.src, 'new'] })))
      setCamAt(rects.length)
      return
    }
    set({ cams: [...rects.slice(1), free], layout_auto: false })
    setCamAt(rects.length)
  }
  function removeCam() {
    if (seg) {
      const f = removeFix(seg, ci), but = <T,>(l: T[]) => l.filter((_, i) => i !== ci)
      if (f) onFix!(f, patched(s => ({ ...s, rects: but(s.rects), moves: s.moves && but(s.moves), faces: but(s.faces), src: but(s.src) })))
      setCamAt(Math.max(0, ci - 1))
      return
    }
    const left = rects.filter((_, i) => i !== ci)
    set({ cam: left[0]!, cams: left.slice(1), layout_auto: false })
    setCamAt(Math.max(0, ci - 1))
  }
  // The parent captures in a layout effect. Don't launch FFmpeg from the
  // first render while the player is handing us an already decoded frame.
  const fallback = `/api/frame/${pid}?t=${shownAt}`
  const [serverFrame, setServerFrame] = useState('')
  useEffect(() => {
    if (frameUrl !== '') return
    const timer = setTimeout(() => setServerFrame(fallback), 150)
    return () => clearTimeout(timer)
  }, [frameUrl, fallback])
  const image = frameUrl || (frameUrl === undefined || serverFrame === fallback ? fallback : '')
  const picker = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; y: number; prev: number[] }>(undefined)
  const rel = (e: PointerEvent) => {
    const r = picker.current!.getBoundingClientRect()
    return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))] as const
  }
  async function autoFrame() {
    setAutoBusy(true); setAutoNote('Looking for faces…')
    try {
      // framed for the layout you're on; picks the layout too when you haven't (framing.fit decides)
      const r = await api(FramingSuggest, `/api/framing/${pid}?${framingQuery(opts)}`)
      if (Object.keys(r.set).length) set(r.set as Partial<RenderOpts>)
      setAutoNote(r.note ?? (r.reason || 'Nothing to suggest.'))
    } catch (e) { setAutoNote(e instanceof Error ? e.message : String(e)) }
    finally { setAutoBusy(false) }
  }
  const following = lay === 'full' && opts.track !== 'off'
  return (
    <div className="rv-pane" data-testid="rv-layout">
      {wideOnly ? <p className="hint" data-testid="rv-yt-shape">The YouTube edit is 16:9. Its layout here is its own: the TikTok edit keeps yours.</p>
        : <div className="fld">Shape
        <Seg label="Shape" value={String(opts.aspect || '9:16')} onChange={v => set({ aspect: v })}
             options={[['9:16', 'Vertical 9:16'], ['1:1', 'Square 1:1'], ['16:9', 'Wide 16:9']]} />
        {opts.aspect === '16:9' && opts.layout === 'split' && <span className="hint">Cam + game needs a tall frame, so a wide clip uses the whole frame.</span>}
      </div>}
      {wideOnly && opts.layout === 'split' && <span className="hint">Cam + game needs a tall frame, so a wide clip uses the whole frame.</span>}
      <div className="fld">Layout
        <Seg label="Layout" value={String(opts.layout)} onChange={v => set({ layout: v, layout_auto: false })}
             options={LAYOUTS} />
        <span className="row wrap">
          <Tip text={"Looks through the video for the facecam and fits the box to it, for the layout you're on. Picks the layout too, if you haven't. "
            + 'To size the box yourself, drag a new one below.'} wide>
            <button className="btn sm" disabled={autoBusy} onClick={() => void autoFrame()}>Auto-frame</button>
          </Tip>
          <span className="hint">{autoNote}</span>
        </span>
      </div>
      {lay === 'full' && (
        <div className="fld">
          <Check label="Follow the streamer's face" checked={opts.track !== 'off'} onChange={v => set({ track: v ? 'auto' : 'off' })} />
          <label className="fld inline">Who to follow
            <select className="input" disabled={opts.track === 'off'} value={String(opts.track_target || 'auto')} onChange={e => set({ track_target: e.target.value })}>
              <option value="auto">Automatic</option><option value="largest">Biggest face</option><option value="left">Left-most person</option>
              <option value="right">Right-most person</option><option value="point">Nearest to the focus point</option>
            </select>
          </label>
          {opts.track !== 'off' && onFix && <PickFace pid={pid} at={frameAt} cams={cams} onFix={f => onFix(f)} />}
          <span className="hint" data-testid="rv-track-note">{trackNote || 'Smooth, and it holds still while the face is hidden. If no face is found, the crop stays at the focus point.'}</span>
        </div>
      )}
      {(lay === 'split' || lay === 'cam' || lay === 'square_cam') && (
        <div className="fld">Facecam
          {onFix && <Seg label="Facecam box" value={auto ? 'auto' : 'off'} options={CAM_TRACK} onChange={v => {
            setDraft(null)
            // Fixed keeps the boxes on screen, not one drawn on another video (6.70.2)
            set({ cam_track: v, ...(v === 'off' && seg && rects.length ? { cam: rects[0]!, cams: rects.slice(1), layout_auto: false } : {}) })
          }} />}
          <div ref={picker} className="rv-picker" data-testid="rv-picker"
               onPointerDown={e => { if (!image) return; const [x, y] = rel(e); drag.current = { x, y, prev: cam.slice() }; picker.current!.setPointerCapture?.(e.pointerId) }}
               onPointerMove={e => {
                 const d = drag.current
                 if (!d) return
                 const [x, y] = rel(e)
                 setCam([Math.min(d.x, x), Math.min(d.y, y), Math.abs(x - d.x), Math.abs(y - d.y)], false)
               }}
               onPointerUp={() => {
                 const d = drag.current
                 drag.current = undefined
                 if (!d) return
                 const small = cam[2]! < 0.03 || cam[3]! < 0.03
                 if (seg) {
                   const f = !small && draft ? moveFix(seg, ci, draft) : null
                   if (f) onFix!(f, patched(s => ({ ...s, rects: s.rects.map((r, i) => (i === ci ? draft! : r)), moves: s.moves?.map((m, i) => (i === ci ? [] : m)) })))
                   setDraft(null)
                 } else if (looking) {
                   early.current = small ? null : { clip, box: cam }
                   if (small) setDraft(null)
                   else set({ cam, layout_auto: false })          // and used if nothing's found
                 } else if (small) setCam(d.prev)
                 else {
                   set({ layout_auto: false })          // you drew the camera box: kept for the next video too
                   onFix?.({ do: 'learn', t: shownAt, box: cam })
                 }
               }}>
            {image ? <img src={image} alt="A frame from the stream" draggable={false} />
              : <div style={{ aspectRatio: '16 / 9' }} role="status">Loading frame…</div>}
            {rects.map((b, i) => [i === ci ? cam : b, i] as const).map(([r, i]) => (
              <div key={i} className={`rv-cambox${i === ci ? '' : ' other'}`} data-testid="rv-cambox"
                   style={{ left: `${r[0]! * 100}%`, top: `${r[1]! * 100}%`, width: `${r[2]! * 100}%`, height: `${r[3]! * 100}%` }}>
                {rects.length > 1 && <span>{i + 1}</span>}
              </div>
            ))}
          </div>
          <span className="row wrap" data-testid="rv-cams">
            {rects.length > 1 && rects.map((_, i) => (
              <button key={i} className={`btn sm${i === ci ? ' on' : ''}`} aria-pressed={i === ci} onClick={() => setCamAt(i)}>Cam {i + 1}</button>
            ))}
            {!looking && rects.length < MAX_CAMS && (
              <Tip text="One more box, for someone on another camera (up to 4). Drag it onto their camera. On Cam only, the cameras fill the whole frame together." wide>
                <button className="btn sm" data-testid="rv-add-cam" onClick={addCam}>Add a facecam</button>
              </Tip>
            )}
            {rects.length > 1 && <button className="btn sm ghost" data-testid="rv-remove-cam" onClick={removeCam}>Remove cam {ci + 1}</button>}
            {auto && !!cams?.fixed && onFix && (
              <Tip text="Drops the boxes you fixed, added or removed in this video, and what Clip Radar learned from them." wide>
                <button className="btn sm ghost" data-testid="rv-cams-reset" onClick={() => { setCamAt(0); onFix({ do: 'reset', what: 'boxes' }) }}>Back to automatic</button>
              </Tip>
            )}
          </span>
          {auto && onFix && <span className="hint" role="status" data-testid="rv-cams-note">{camsNote(cams, camsBusy)}</span>}
          {!looking && <span className="hint">{rects.length > 1
            ? `${seg ? 'To fix a box, drag a new one' : 'Drag a box'} around camera ${ci + 1}. ${lay === 'split' ? 'The cameras sit side by side above the game.' : beside ? 'The cameras sit side by side.' : 'The cameras are stacked, one above the other.'}`
            : seg ? 'Not right? Drag a new box around the camera. It holds for every clip where the camera is there.'
              : 'Drag a box around your camera. Two people on camera? Add a facecam for each.'}</span>}
          {lay === 'split' && <Range label="Camera height" value={Math.round(Number(opts.cam_height) * 100)} min={20} max={50}
                                     out={`${Math.round(Number(opts.cam_height) * 100)}%`} onChange={v => set({ cam_height: v / 100 })} />}
        </div>
      )}
      {lay !== 'square_cam' && <>
        <Range label={following ? 'Focus (when no face)' : 'Focus'} value={Math.round(Number(opts.game_x) * 100)} min={0} max={100}
               out={Number(opts.game_x) < 0.45 ? 'Left' : Number(opts.game_x) > 0.55 ? 'Right' : 'Center'} onChange={v => set({ game_x: v / 100 })} />
        {following && opts.track_target === 'point' && (
          <Range label="Focus height" value={Math.round(Number(opts.focus_y ?? 0.4) * 100)} min={0} max={100}
                 out={Number(opts.focus_y) < 0.35 ? 'High' : Number(opts.focus_y) > 0.6 ? 'Low' : 'Middle'} onChange={v => set({ focus_y: v / 100 })} />
        )}
        <Range label="Zoom" value={Math.round(Number(opts.game_zoom) * 100)} min={100} max={200} step={5} out={`${+Number(opts.game_zoom).toFixed(2)}×`}
               onChange={v => set({ game_zoom: v / 100 })} />
      </>}
      <div className="fld">Punch-in
        <Seg label="Punch-in" value={String(opts.punch || 'off')} onChange={v => set({ punch: v })}
             options={[['off', 'Off'], ['subtle', 'Subtle'], ['strong', 'Strong']]} />
        <span className="hint" data-testid="rv-punch-note">
          {lay === 'split' ? 'Pushes in on the facecam' : 'Pushes in on the picture'} on the clip's biggest moments (up to 4), then eases back out. Shows in the preview as it plays, and in the export.
        </span>
      </div>
      <div className="fld" data-testid="rv-look">Look
        <LookPicker value={LOOKS[String(opts.look)] ? String(opts.look) : 'none'} thumb={thumb} onChange={v => set({ look: v })} />
        {!!LOOKS[String(opts.look)] && <Range label="Strength" value={Number(opts.look_amount ?? 100)} min={10} max={100} step={5}
                                              out={pct(opts.look_amount ?? 100)} onChange={v => set({ look_amount: v })} />}
        <span className="hint">Changes the picture's colours, never the title, captions or watermark.</span>
      </div>
      <div className="fld">Saved framings
        <Presets list={framePresets} onUse={p => { set(p.opts); toast(`Using "${p.name}".`) }}
                 onDelete={i => void onSavePresets(framePresets.filter((_, j) => j !== i))} />
        {naming ? <NameRow label="Name this framing" onCancel={() => setNaming(false)} onSave={async name => {
          await onSavePresets(framePresets.filter(p => p.name !== name).concat([{ name, opts: pick(opts, FRAME_KEYS) }]))
          setNaming(false); toast(`Saved "${name}".`)
        }} /> : <span><button className="btn sm" onClick={() => setNaming(true)}>Save this framing…</button></span>}
      </div>
      <Check label="Use the GPU to encode" checked={!!opts.hw_encode} onChange={v => set({ hw_encode: v })} />
      <p className="hint">Changes show in the preview right away and apply to clips you keep from now on.</p>
    </div>
  )
}

export const savePresets = (key: 'cap_presets' | 'frame_presets') => (list: Preset[]) => api(ExportFormat, '/api/export', { [key]: list }).then(() => {})
