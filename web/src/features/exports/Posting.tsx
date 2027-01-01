import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api, ApiError } from '../../api/client'
import { ChapterCheck, Job, JobStarted, Ok, type QueueItem, Studio, YouTubeSettings, YtHandoff } from '../../api/schemas'
import { CancelButton } from '../../components/CancelButton'
import { useToast } from '../../components/Toasts'
import { plural } from '../../format'
import { SpellHint } from '../spelling/SpellHint'
import { handoffStatus, tookText } from './postStatus'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Copy text, saying so; where the clipboard is refused, the text is shown to copy by hand. */
export function useCopy() {
  const toast = useToast()
  // no clipboard at all (a page not allowed it): the text is shown to copy by hand, and whatever comes next still runs
  return (text: string, what = 'Caption') => (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject(new Error('no clipboard')))
    .then(() => toast(`${what} copied.`), () => toast(text))
}

// 6.63.0: what's typed for a clip is kept with it as you type: before, only Upload sent it, so Schedule, Schedule all
// and Post selected posted the old words
const typed = new Map<string, Record<string, string>>()
let typing: ReturnType<typeof setTimeout> | undefined
let sending: Promise<unknown> = Promise.resolve()

/** Send what's typed and not kept yet. Awaited before anything is scheduled or posted. */
export function keepTyped(): Promise<unknown> {
  clearTimeout(typing)
  sending = sending.catch(() => {}).then(async () => {
    for (const [item, text] of [...typed]) {
      try { await api(Ok, '/api/post_text', { item, ...text }) }
      // a clip that's gone from the list has nothing to keep it with; anything else is said, and tried again
      catch (e) { if (!(e instanceof ApiError && e.status >= 400 && e.status < 500)) throw e }
      if (typed.get(item) === text) typed.delete(item)      // not when more was typed meanwhile
    }
  })
  return sending
}
export function typedFor(item: string, text: Record<string, string>, then: () => Promise<void> | void) {
  typed.set(item, { ...typed.get(item), ...text })
  clearTimeout(typing)
  // a failure here is tried again with the next letter, and shown when you schedule or post
  typing = setTimeout(() => { void keepTyped().then(then).catch(() => {}) }, 400)
}

// uploads running, per clip: the step they're on (kept while you look at another clip)
const uploading: Record<string, string> = {}
/** 5.24.0: the job of each upload going on ('tt:' or 'yt:' and the clip), for its Cancel */
const uploadJob: Record<string, string> = {}
// what the last answer said, for a panel shown before its own answer comes
let lastStudio: Studio = { available: false, press_post: false }

/** TikTok: Open TikTok Studio (the caption copied, the file shown, the upload page opened), or Upload to TikTok
 *  (Clip Radar's own browser window puts the video in and types the caption; Press Post for me presses Post). */
export function TikTokPanel({ q, onChanged, children, uploads, beforeUpload , quiet}: {
  /** Schedule is the panel's main button, so Upload is a plain one (6.23.0) */
  quiet?: boolean | undefined
  q: QueueItem; onChanged: () => Promise<void>; children?: ReactNode
  /** 5.11.0: asked first (a clip scheduled for TikTok: upload it now and take it off the schedule?) */
  beforeUpload?: () => Promise<boolean>
  /** 5.1: whether Clip Radar can upload for you, from the list's own answer: the buttons are right from the first
   *  frame (before, Upload to TikTok appeared a moment later and Open TikTok Studio got pressed in its place) */
  uploads?: { tiktok: boolean; press_post: boolean } | undefined
}) {
  const toast = useToast()
  const copy = useCopy()
  const [caption, setCaption] = useState(q.post || q.title)
  const [studio, setStudio] = useState<Studio>(() => uploads ? { available: uploads.tiktok, press_post: uploads.press_post } : lastStudio)
  const [saving, setSaving] = useState(false)
  const [step, setStep] = useState(uploading[q.id])
  const [error, setError] = useState('')
  const shown = useRef(q.id)               // the clip on screen: an upload's steps only show on its own clip
  // The initial value already comes from useState. Reset only on a clip switch, before the first edit.
  useLayoutEffect(() => {
    if (shown.current === q.id) return
    shown.current = q.id
    setCaption(q.post || q.title); setError(''); setStep(uploading[q.id])
  }, [q.id])
  const edited = useRef(false)
  useEffect(() => {
    api(Studio, '/api/studio').then(s => {
      if (!edited.current) { lastStudio = s; setStudio(s) }
    }).catch(() => {})
  }, [])
  const status = handoffStatus(q, step)
  const write = (text: string) => { setCaption(text); typedFor(q.id, { caption: text }, onChanged) }

  async function openStudio() {
    setError('')
    const text = caption.trim()
    if (text) void copy(text)
    try {
      await api(Ok, '/api/handoff', { item: q.id, caption: text })
      toast('TikTok Studio is opening. The caption is copied and the video is selected in File Explorer.')
      await onChanged()
    } catch (e) { setError(err(e)) }
  }
  async function upload() {
    const id = q.id
    if (uploading[id]) return
    if (beforeUpload && !await beforeUpload()) return
    if (uploading[id]) return  // another click could finish confirmation first
    setError('')
    const text = caption.trim()
    if (text) void navigator.clipboard?.writeText(text).catch(() => {})     // in case a step has to be finished by hand
    // 4.40: the step shows (and the button is off) on the click, not once the server answers: a second click
    // in between started a second upload of the same clip
    const set = (s?: string) => {
      if (s) uploading[id] = s; else { delete uploading[id]; delete uploadJob['tt:' + id] }
      if (shown.current === id) setStep(s)
    }
    set('Opening TikTok Studio')
    let job: string
    try { job = (await api(JobStarted, '/api/handoff', { item: id, caption: text, auto: true })).job }
    catch (e) { set(undefined); if (shown.current === id) setError(err(e)); return }
    uploadJob['tt:' + id] = job
    let j
    // 4.45: one status check that failed (the app busy for a moment) ended this loop while the upload went on: the
    // button came back on and the panel said Clip Radar had been closed. Only 40 failures in a row (10 s) give up.
    for (let misses = 0; ;) {
      try {
        j = await api(Job, `/api/job/${job}`)
        misses = 0
      } catch (e) {
        if (++misses >= 40) { toast(err(e), 'err'); break }
        await new Promise(r => setTimeout(r, 250))
        continue
      }
      if (j.status !== 'running') break
      set(j.step || 'Working in TikTok Studio')
      await new Promise(r => setTimeout(r, 250))        // 4.40: 700 ms made every step, and the end, show late
    }
    set(undefined)
    await onChanged()
    const r = j?.result as { posted?: boolean; pressed?: boolean } | undefined
    if (j?.status === 'done') toast(r?.posted ? 'Posted on TikTok.' : r?.pressed ? 'Clip Radar pressed Post. Check the TikTok window.'
      : 'The video and caption are in TikTok Studio. Press Post there.')
    else if (j?.status === 'cancelled') toast('Upload cancelled.')
    else if (j?.error) toast(j.error, 'err')
  }
  async function press(on: boolean) {
    edited.current = true
    setSaving(true)
    setStudio(s => ({ ...s, press_post: on }))            // shown at once; the server's answer follows
    try { const s = await api(Studio, '/api/studio', { press_post: on }); lastStudio = s; setStudio(s) }
    catch (e) { setStudio(studio); toast(err(e), 'err') }
    finally { setSaving(false) }
  }
  const actions = (
    <section className="post-panel tt-top" aria-labelledby={`tt-${q.id}`} data-testid="tt-panel">
      <h3 id={`tt-${q.id}`} className="sr-only">TikTok</h3>
      <div className="row wrap">
        {studio.available && <button className={`btn${quiet ? '' : ' primary'}`} disabled={!!step || saving} onClick={() => void upload()} data-testid="tt-auto">Upload to TikTok</button>}
        <button className={`btn${studio.available ? '' : ' primary'}`} onClick={() => void openStudio()} disabled={!!step} data-testid="tt-studio"
                title="Copies the caption, selects the video in File Explorer and opens TikTok Studio's upload page in your browser">Open TikTok Studio</button>
        <button className="btn ghost" onClick={() => void copy(caption)}>Copy caption</button>
      </div>
      {error && <p className="err-tx" role="alert">{error}</p>}
      {status && (
        <div className="post-status" aria-live="polite" data-testid="tt-status">
          {step ? <span className="row"><span className="meter busy" role="progressbar" aria-label={step}><i /></span>{step}
              {uploadJob['tt:' + q.id] && <CancelButton job={{ id: uploadJob['tt:' + q.id]! }} className="btn sm ghost" testId="tt-cancel" />}</span>
            : <span className={status.tone === 'err' ? 'err-tx' : ''}>{status.text}</span>}
          {status.more && <span className="muted">{status.more}</span>}
        </div>
      )}
      {studio.available && <>
        <label className="fld inline"><input type="checkbox" disabled={saving} checked={studio.press_post} onChange={e => void press(e.target.checked)} data-testid="tt-press" />Press Post for me</label>
        <span className="hint" data-testid="tt-press-hint">{studio.press_post
          ? "On: once the video is in, Clip Radar presses Post. It posts straight to your account, so check the caption first. TikTok's terms don't allow automated posting, so heavy use could get an account flagged."
          : 'Off: you check the post in TikTok Studio and press Post yourself.'}</span>
      </>}
    </section>
  )
  const captionBox = (
    <section className="post-panel" aria-label="TikTok caption">
      <label className="fld">Caption for TikTok
        <textarea className="input" rows={4} maxLength={2200} value={caption} spellCheck onChange={e => write(e.target.value)} data-testid="tt-caption" />
        <SpellHint text={caption} onFix={write} />
        <span className="hint tnum">{caption.length} / 2200 · {studio.available
          ? "Upload to TikTok opens TikTok Studio in Clip Radar's own browser window, puts the video in and types this caption."
          : 'Open TikTok Studio copies this caption, selects the video in File Explorer and opens the upload page.'}</span>
      </label>
    </section>
  )
  // the buttons first, above the clip; the caption they use at the bottom
  return <>{actions}{children}{captionBox}</>
}

// YouTube uploads running, per clip: the step they're on
const ytUploading: Record<string, string> = {}

/** 5.8.2: Press Post for me for YouTube, beside Upload to YouTube the way TikTok's is beside Upload to TikTok. Kept in
 *  Settings › YouTube (`publish`). On, Clip Radar chooses Public and not made for kids and presses Publish, and only
 *  once YouTube shows both chosen; off, it fills the dialog in and you press Publish. 6.31.0: on unless you turn it off,
 *  with who can see it as Settings › YouTube says. */
function YtPressPost({ publish, id, saving, setSaving }: {
  publish: boolean; id: string; saving: boolean; setSaving: (v: boolean) => void
}) {
  const toast = useToast()
  const [on, setOn] = useState(publish)
  useEffect(() => setOn(publish), [publish])
  async function change(v: boolean) {
    setSaving(true)
    setOn(v)                                               // shown at once; the server's answer follows
    try { setOn((await api(YouTubeSettings, '/api/youtube', { publish: v })).publish) }
    catch (e) { setOn(!v); toast(err(e), 'err') }
    finally { setSaving(false) }
  }
  return <>
    <label className="fld inline"><input type="checkbox" disabled={saving} checked={on} onChange={e => void change(e.target.checked)} data-testid={`${id}-press`} />Press Post for me</label>
    <span className="hint" data-testid={`${id}-press-hint`}>{on
      ? 'On: Clip Radar fills everything in and presses Publish, so there’s nothing left for you to do. If YouTube says it’s still checking the video, Clip Radar presses Publish anyway (YouTube can still limit it later if its check finds something). It goes straight to your channel, so check the title first. '
      : 'Off: Clip Radar fills it in and you press Publish in YouTube Studio. '}Who can see it and the tags are in{' '}
      <a href="#settings/youtube">Settings › YouTube</a>.</span>
  </>
}

/** YouTube (5.1), for a clip's YouTube edit: Open YouTube Studio (the pass-through: title and description copied, the
 *  file shown, YouTube's upload page opened), or Upload to YouTube (Clip Radar's own browser window puts it in and fills
 *  in Settings › YouTube's choices; Publish is pressed only when Press Post for me is on). */
export function YouTubePanel({ q, onChanged, children, uploads , quiet}: {
  /** Schedule is the panel's main button, so Upload is a plain one (6.23.0) */
  quiet?: boolean | undefined
  q: QueueItem; onChanged: () => Promise<void>; children?: ReactNode
  uploads?: { youtube: boolean; publish: boolean } | undefined
}) {
  const toast = useToast()
  const copy = useCopy()
  const [title, setTitle] = useState(q.yt_texts?.title ?? q.title)
  const [desc, setDesc] = useState(q.yt_texts?.description ?? '')
  const [saving, setSaving] = useState(false)
  const [step, setStep] = useState(ytUploading[q.id])
  const [error, setError] = useState('')
  const shown = useRef(q.id)
  useLayoutEffect(() => {
    if (shown.current === q.id) return
    shown.current = q.id
    setTitle(q.yt_texts?.title ?? q.title); setDesc(q.yt_texts?.description ?? ''); setError(''); setStep(ytUploading[q.id])
  }, [q.id])
  const can = uploads?.youtube ?? true
  const yt = q.yt
  const write = (t: string, d: string) => { setTitle(t); setDesc(d); typedFor(q.id, { title: t, description: d }, onChanged) }
  const status = step ? '' : !yt ? '' : yt.auto === 'published' ? `Published on YouTube.${tookText(yt.took)}`
    : yt.auto === 'scheduled' ? 'Scheduled in YouTube Studio: YouTube publishes it at its time.'
    : yt.auto === 'ready' ? (yt.left || 'The video is in YouTube Studio. Finish it there.')
    : yt.auto === 'failed' ? (yt.error || "The upload didn't finish.")
    : yt.auto === 'working' ? 'Uploading…' : 'YouTube Studio was opened. Upload the video there.'

  async function openStudio() {
    setError('')
    void copy(`${title.trim()}\n\n${desc.trim()}`.trim(), 'Title and description')
    try {
      await api(YtHandoff, '/api/yt_handoff', { item: q.id, title: title.trim(), description: desc })
      toast('YouTube Studio is opening. The title and description are copied and the video is selected in File Explorer.')
      await onChanged()
    } catch (e) { setError(err(e)) }
  }
  async function upload() {
    const id = q.id
    if (ytUploading[id]) return
    setError('')
    const set = (s?: string) => {
      if (s) ytUploading[id] = s; else { delete ytUploading[id]; delete uploadJob['yt:' + id] }
      if (shown.current === id) setStep(s)
    }
    set('Opening YouTube Studio')
    let job: string
    try { job = (await api(YtHandoff, '/api/yt_handoff', { item: id, title: title.trim(), description: desc, auto: true })).job ?? '' }
    catch (e) { set(undefined); if (shown.current === id) setError(err(e)); return }
    if (job) uploadJob['yt:' + id] = job
    let j
    for (let misses = 0; ;) {
      try { j = await api(Job, `/api/job/${job}`); misses = 0 } catch (e) {
        if (++misses >= 40) { toast(err(e), 'err'); break }
        await new Promise(r => setTimeout(r, 250)); continue
      }
      if (j.status !== 'running') break
      set(j.step || 'Working in YouTube Studio')
      await new Promise(r => setTimeout(r, 250))
    }
    set(undefined)
    await onChanged()
    const r = j?.result as { published?: boolean; left?: string } | undefined
    if (j?.status === 'done') toast(r?.published ? 'Published on YouTube.' : r?.left || 'The video is in YouTube Studio. Finish it there.')
    else if (j?.status === 'cancelled') toast('Upload cancelled.')
    else if (j?.error) toast(j.error, 'err')
  }
  const actions = (
    <section className="post-panel tt-top" aria-label="YouTube" data-testid="yt-panel">
      <div className="row wrap">
        {can && <button className={`btn${quiet ? '' : ' primary'}`} disabled={!!step || saving} onClick={() => void upload()} data-testid="yt-auto">Upload to YouTube</button>}
        <button className={`btn${can ? '' : ' primary'}`} onClick={() => void openStudio()} disabled={!!step} data-testid="yt-studio"
                title="Copies the title and description, selects the video in File Explorer and opens YouTube's upload page in your browser">Open YouTube Studio</button>
        <button className="btn ghost" onClick={() => void copy(title, 'Title')}>Copy title</button>
      </div>
      {error && <p className="err-tx" role="alert">{error}</p>}
      {(step || status) && (
        <div className="post-status" aria-live="polite" data-testid="yt-status">
          {step ? <span className="row"><span className="meter busy" role="progressbar" aria-label={step}><i /></span>{step}
              {uploadJob['yt:' + q.id] && <CancelButton job={{ id: uploadJob['yt:' + q.id]! }} className="btn sm ghost" testId="yt-cancel" />}</span>
            : <span className={yt?.auto === 'failed' ? 'err-tx' : ''}>{status}</span>}
        </div>
      )}
      {can && <YtPressPost saving={saving} setSaving={setSaving} publish={uploads?.publish ?? false} id="yt" />}
    </section>
  )
  const fields = (
    <section className="post-panel" aria-label="YouTube title and description">
      <label className="fld">Title for YouTube
        <input className="input" maxLength={100} value={title} spellCheck onChange={e => write(e.target.value, desc)} data-testid="yt-title" />
        <span className="hint tnum">{title.length} / 100</span>
        <SpellHint text={title} onFix={t => write(t, desc)} />
      </label>
      <label className="fld">Description
        <textarea className="input" rows={4} maxLength={5000} value={desc} spellCheck onChange={e => write(title, e.target.value)} data-testid="yt-desc" />
        <SpellHint text={desc} onFix={d => write(title, d)} />
      </label>
    </section>
  )
  return <>{actions}{children}{fields}</>
}

/** 6.61.0: under the description, whether YouTube will show its chapters. Asked again a moment after you stop typing. */
export function ChapterNote({ text, check, none = '', where }: {
  text: string; check: (text: string) => Promise<ChapterCheck>; none?: string; where: string
}) {
  const [got, setGot] = useState<ChapterCheck>()
  useEffect(() => {
    let live = true
    const t = setTimeout(() => void check(text).then(r => { if (live) setGot(r) }, () => {}), 300)
    return () => { live = false; clearTimeout(t) }
  }, [text, check])
  if (!got) return null
  if (got.why) return <p className="hint warn-tx" role="status" data-testid="cp-chapters">The chapters will be left out when you upload. {got.why}</p>
  if (got.count) return <p className="hint" role="status" data-testid="cp-chapters">{plural(got.count, 'chapter')}, each where {where}. You can change the names, or delete the lines for none.</p>
  return none ? <p className="hint" role="status" data-testid="cp-chapters">No chapters. {none}</p> : null
}

/** 5.1.3: a video to YouTube from anywhere, the way YouTubePanel sends a clip's YouTube edit: Upload to YouTube (Clip
 *  Radar's own browser window, with Settings › YouTube's choices) or Open YouTube Studio (title and description copied,
 *  the file shown, the upload page opened). `send` asks the server; it returns a job to follow for an upload. Used for a
 *  TikTok clip in Exports (it goes up as a Short) and for each exported segment. */
export function YouTubeBox({ id, title0, desc0, state, can, publish, send, onDone, label = 'YouTube' , quiet, children, note, prepare, onType }: {
  /** 6.63.0: the title and description as you type them, for a clip that can be scheduled */
  onType?: (title: string, description: string) => void
  /** 6.61.0: something said about the description, under it. 6.75.0: it can change it too (Add chapters) */
  note?: (description: string, setDescription: (d: string) => void) => ReactNode
  /** the description as it can go up, asked for right before it does */
  prepare?: (description: string) => Promise<string>
  /** 6.40.0: its thumbnail, over the buttons */
  children?: ReactNode
  /** Schedule is the panel's main button, so Upload is a plain one (6.23.0) */
  quiet?: boolean | undefined
  id: string; title0: string; desc0: string
  state?: { auto?: string | undefined; error?: string | undefined; left?: string | undefined; url?: string | undefined; took?: number | undefined; thumbnail?: string | undefined } | null | undefined
  can: boolean; publish: boolean
  send: (auto: boolean, title: string, description: string) => Promise<{ job?: string | undefined; thumbnail?: string | undefined }>
  onDone: () => Promise<void> | void; label?: string
}) {
  const toast = useToast()
  const copy = useCopy()
  const [title, setTitle] = useState(title0)
  const [desc, setDesc] = useState(desc0)
  const [saving, setSaving] = useState(false)
  const [step, setStep] = useState(ytUploading[id])
  const [error, setError] = useState('')
  const shown = useRef(id)
  useLayoutEffect(() => {
    if (shown.current === id) return
    shown.current = id
    setTitle(title0); setDesc(desc0); setError(''); setStep(ytUploading[id])
  }, [id])
  const write = (t: string, d: string) => { setTitle(t); setDesc(d); onType?.(t, d) }
  const status = step ? '' : !state ? '' : state.auto === 'published' ? `Published on YouTube.${tookText(state.took)}`
    : state.auto === 'scheduled' ? 'Scheduled in YouTube Studio: YouTube publishes it at its time.'
    : state.auto === 'ready' ? (state.left || 'The video is in YouTube Studio. Finish it there.')
    : state.auto === 'failed' ? (state.error || "The upload didn't finish.")
    : state.auto === 'working' ? 'Uploading…' : 'YouTube Studio was opened. Upload the video there.'
  async function ready() {
    const d = prepare ? await prepare(desc) : desc
    if (d !== desc && shown.current === id) setDesc(d)
    return d
  }
  async function open() {
    setError('')
    try {
      const d = await ready()
      void copy(`${title.trim()}\n\n${d.trim()}`.trim(), 'Title and description')
      const r = await send(false, title.trim(), d)
      toast('YouTube Studio is opening. The title and description are copied and the video is selected in File Explorer.' + (r.thumbnail ? ` Your thumbnail, ${r.thumbnail}, is in the Pictures folder next to your projects.` : ''))
    }
    catch (e) { setError(err(e)) }
    await onDone()
  }
  async function upload() {
    if (ytUploading[id]) return
    setError('')
    const set = (s?: string) => {
      if (s) ytUploading[id] = s; else { delete ytUploading[id]; delete uploadJob['yt:' + id] }
      if (shown.current === id) setStep(s)
    }
    set('Opening YouTube Studio')
    let job = ''
    try { job = (await send(true, title.trim(), await ready())).job ?? '' } catch (e) { set(undefined); if (shown.current === id) setError(err(e)); return }
    if (job) uploadJob['yt:' + id] = job
    let j
    for (let misses = 0; job;) {
      try { j = await api(Job, `/api/job/${job}`); misses = 0 } catch (e) {
        if (++misses >= 40) { toast(err(e), 'err'); break }
        await new Promise(r => setTimeout(r, 250)); continue
      }
      if (j.status !== 'running') break
      set(j.step || 'Working in YouTube Studio')
      await new Promise(r => setTimeout(r, 250))
    }
    set(undefined)
    await onDone()
    const r = j?.result as { published?: boolean; left?: string } | undefined
    if (j?.status === 'done') toast(r?.published ? 'Published on YouTube.' : r?.left || 'The video is in YouTube Studio. Finish it there.')
    else if (j?.status === 'cancelled') toast('Upload cancelled.')
    else if (j?.error) toast(j.error, 'err')
  }
  return (
    <section className="post-panel yt-box" aria-label={label} data-testid="yt-box">
      <h3 className="yt-box-h">{label}</h3>
      <label className="fld">Title<input className="input" maxLength={100} value={title} spellCheck onChange={e => write(e.target.value, desc)} data-testid="ytb-title" />
        <SpellHint text={title} onFix={t => write(t, desc)} /></label>
      <label className="fld">Description<textarea className="input" rows={note ? 8 : 3} maxLength={5000} value={desc} spellCheck onChange={e => write(title, e.target.value)} data-testid="ytb-desc" />
        <SpellHint text={desc} onFix={d => write(title, d)} /></label>
      {note?.(desc, d => write(title, d))}
      {children}
      <div className="row wrap">
        {can && <button className={`btn${quiet ? '' : ' primary'}`} disabled={!!step || saving} onClick={() => void upload()} data-testid="ytb-auto">Upload to YouTube</button>}
        <button className={`btn${can ? '' : ' primary'}`} onClick={() => void open()} disabled={!!step} data-testid="ytb-studio">Open YouTube Studio</button>
      </div>
      {error && <p className="err-tx" role="alert">{error}</p>}
      {(step || status) && (
        <div className="post-status" aria-live="polite" data-testid="ytb-status">
          {step ? <span className="row"><span className="meter busy" role="progressbar" aria-label={step}><i /></span>{step}
              {uploadJob['yt:' + id] && <CancelButton job={{ id: uploadJob['yt:' + id]! }} className="btn sm ghost" testId="ytb-cancel" />}</span>
            : <span className={state?.auto === 'failed' ? 'err-tx' : ''}>{status}</span>}
        </div>
      )}
      {!step && state?.thumbnail && <p className="err-tx" role="status" data-testid="ytb-thumb-left">{state.thumbnail}</p>}
      {can && <YtPressPost saving={saving} setSaving={setSaving} publish={publish} id="ytb" />}
    </section>
  )
}
