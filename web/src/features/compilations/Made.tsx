import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { ChapterCheck, Ok, YtHandoff, type Compilations, type MadeCompilation } from '../../api/schemas'
import { useConfirm } from '../../components/Confirm'
import { Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { fmtBytes } from '../../format'
import { getPref, setPref } from '../../prefs'
import { TikTokPanel, YouTubeBox } from '../exports/Posting'
import { fmtTime } from '../exports/renderStatus'
import { FileThumbnail } from '../thumbnail/ThumbnailPanel'
import { dayOf } from '../history/history'
import { plural } from './draft'
import { Pic } from './Pic'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const title = (m: MadeCompilation) => m.name.replace(/\.mp4$/i, '')

/** The compilations on this PC, newest first, and the one picked with its player. */
export function Made({ list, loading, first, uploads, onChanged, onDeleted, onNew, onAgain }: {
  list: MadeCompilation[]; loading: boolean; first: string; uploads: Compilations['uploads']; onChanged: () => void; onDeleted: (name: string) => void; onNew: () => void; onAgain: (moments: number[], name: string) => void
}) {
  const [name, setName] = useState(first)
  const [bad, setBad] = useState('')
  const [going, setGoing] = useState('')
  const player = useRef<HTMLVideoElement>(null)
  const toast = useToast()
  const confirm = useConfirm()
  const sel = list.find(m => m.name === name) ?? list[0]
  const send = (path: string, body: object) => api(Ok, path, body).catch(e => { toast(err(e), 'err'); return null })
  async function remove(m: MadeCompilation) {
    if (!await confirm({ title: `Delete ${title(m)}?`, ok: 'Delete', danger: true, body: `Frees ${fmtBytes(m.bytes)}. It can't be undone. The clips it was made from are kept.` })) return
    // the player lets go of the file first: Windows won't delete one that's open
    const v = player.current
    if (v) { v.pause(); v.removeAttribute('src'); v.load() }
    setGoing(m.name)
    if (await send('/api/compilation/delete', { name: m.name })) {
      toast(`Deleted ${title(m)}.`)
      onDeleted(m.name)
    } else setGoing('')
    onChanged()
  }
  if (loading) return <p className="muted pad" role="status">Loading…</p>
  if (!sel) {
    return <div className="empty-state" data-testid="cp-made-empty"><h2>Nothing made yet</h2>
      <p>The videos you make here are listed with their length and size, ready to watch or open in their folder.</p>
      <button className="btn primary" onClick={onNew}>Pick clips</button></div>
  }
  return (
    <div className="ex-split cp-split">
      <div className="ex-items cp-items"><div className="cp-pick">
        <ul className="cp-wall" aria-label="Your compilations">
          {list.map(m => (
            <li key={m.name} className={`ex-card${m === sel ? ' sel' : ''}`}>
              <button className="ex-open" aria-pressed={m === sel} onClick={() => setName(m.name)} data-testid="cp-made">
                <span className="ex-poster"><Pic src={`/api/compilation/cover/${encodeURIComponent(m.name)}?v=${Math.round(m.at)}`} />
                  {m.duration > 0 && <span className="cp-len tnum">{fmtTime(m.duration)}</span>}</span>
                <span className="t1">{title(m)}</span>
              </button>
              <span className="t2">{dayOf(m.at)}</span>
            </li>))}
        </ul>
      </div></div>
      <aside className="ex-detail cp-reel" aria-label={title(sel)}>
        <div className="cp-through">
          <h2>{title(sel)}</h2>
          <video key={sel.name + sel.at + (going === sel.name)} ref={player} src={going === sel.name ? undefined : `/api/compilation/made/${encodeURIComponent(sel.name)}`} controls playsInline preload="metadata" onError={() => setBad(sel.name)} aria-label={title(sel)} />
          {bad === sel.name && <p className="err-tx" role="alert">This can’t be played here. Show it in its folder and open it from there.</p>}
        </div>
        <p className="t2">{[sel.duration > 0 && fmtTime(sel.duration), sel.clips > 0 && plural(sel.clips, 'clip'), sel.shape && (sel.shape === 'vertical' ? 'Vertical' : 'Horizontal'), fmtBytes(sel.bytes)].filter(Boolean).join(' · ')}</p>
        <div className="row wrap">
          <button className="btn" onClick={() => void send('/api/open_folder', { folder: 'compilations', name: sel.name })}>Show in folder</button>
          {sel.moments.length > 0 && <Tip text="Puts the same clips back in New, in this order, to change them and make another. This one stays.">
            <button className="btn" onClick={() => onAgain(sel.moments, title(sel))} data-testid="cp-again">Change clips</button></Tip>}
          <button className="btn ghost" disabled={going === sel.name} onClick={() => void remove(sel)} data-testid="cp-delete">Delete</button>
        </div>
        {sel.upload && <Upload m={sel} q={sel.upload} uploads={uploads} onChanged={onChanged} now={() => player.current?.currentTime ?? 0} />}
      </aside>
    </div>
  )
}

type Site = 'tiktok' | 'youtube'

/** 6.37.0: the same upload buttons as a clip in Exports. A horizontal one starts on YouTube, a vertical one on TikTok, until you
 *  pick a tab for that shape. Both stay on the page, so what you've typed in one is there when you come back to it. */
function Upload({ m, q, uploads, onChanged, now }: { now: () => number; m: MadeCompilation; q: NonNullable<MadeCompilation['upload']>; uploads: Compilations['uploads']; onChanged: () => void }) {
  const wide = m.shape === 'horizontal'
  const key = wide ? 'cpUploadWide' : 'cpUploadTall'
  const [picked, setPicked] = useState<Record<string, Site>>({})
  const tab = picked[key] ?? getPref<Site>(key, wide ? 'youtube' : 'tiktok')
  const done = async () => onChanged()
  const toast = useToast()
  const check = useCallback((description: string) => api(ChapterCheck, '/api/compilation/chapters', { name: m.name, description }), [m.name])
  /** Chapters YouTube wouldn't take don't go up, or into what's copied. */
  async function prepare(description: string) {
    const r = await check(description)
    if (r.why) toast(`The chapters were left out. ${r.why}`)
    return r.description
  }
  return (
    <div className="cp-upload" data-testid="cp-upload">
      <div className="seg ex-tabs" role="tablist" aria-label="Where to upload it">
        {([['tiktok', 'TikTok'], ['youtube', 'YouTube']] as const).map(([v, l]) => (
          <button key={v} role="tab" id={`cp-up-${v}`} aria-controls={`cp-pane-${v}`} aria-selected={tab === v} className={tab === v ? 'on' : ''}
                  onClick={() => { setPicked(p => ({ ...p, [key]: v })); setPref(key, v) }} data-testid={`cp-up-${v}`}>{l}</button>))}
      </div>
      <div className="ex-col" role="tabpanel" id="cp-pane-tiktok" aria-labelledby="cp-up-tiktok" hidden={tab !== 'tiktok'}>
        <TikTokPanel q={q} onChanged={done} uploads={uploads} /></div>
      <div className="ex-col" role="tabpanel" id="cp-pane-youtube" aria-labelledby="cp-up-youtube" hidden={tab !== 'youtube'}>
        <YouTubeBox id={q.id} title0={q.yt_texts?.title ?? q.title} desc0={q.yt_texts?.description ?? ''} state={q.yt}
                    can={uploads?.youtube ?? true} publish={uploads?.publish ?? false} onDone={done} prepare={prepare}
                    note={text => <Chapters text={text} check={check} none={m.chapters?.why ?? ''} />}
                    send={(auto, title, description) => api(YtHandoff, '/api/yt_handoff', { item: q.id, title, description, auto })}>
          <FileThumbnail key={m.name} of={{ made: m.name }} now={now} again={m.at} auto={m.best} /></YouTubeBox></div>
    </div>
  )
}

/** 6.61.0: under the description, whether YouTube will show its chapters. Asked again a moment after you stop typing. */
function Chapters({ text, check, none }: { text: string; check: (text: string) => Promise<ChapterCheck>; none: string }) {
  const [got, setGot] = useState<ChapterCheck>()
  useEffect(() => {
    let live = true
    const t = setTimeout(() => void check(text).then(r => { if (live) setGot(r) }, () => {}), 300)
    return () => { live = false; clearTimeout(t) }
  }, [text, check])
  if (!got) return null
  if (got.why) return <p className="hint warn-tx" role="status" data-testid="cp-chapters">The chapters will be left out when you upload. {got.why}</p>
  if (got.count) return <p className="hint" role="status" data-testid="cp-chapters">{plural(got.count, 'chapter')}, each where its clip starts. You can change the names, or delete the lines for none.</p>
  return none ? <p className="hint" role="status" data-testid="cp-chapters">No chapters. {none}</p> : null
}
