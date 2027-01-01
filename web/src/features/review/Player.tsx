import { forwardRef, type ReactNode, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api } from '../../api/client'
import { Job, PreviewCopy } from '../../api/schemas'
import { Glyph } from '../../components/Glyph'
import { reportError } from '../../errors'
import { getPref, setPref } from '../../prefs'
import { fmt } from './model'

export interface PlayerHandle {
  toggle: () => void; seekBy: (s: number) => void; toggleMute: () => void
  /** the video element itself, for the timeline */
  video: () => HTMLVideoElement | null
  /** whether you muted the preview (a fix being played mutes it for a moment on top of that) */
  userMuted: () => boolean
  /** the preview volume you chose, 0 to 1 */
  level: () => number
}

// which videos needed the smaller copy (the window can't play HEVC or AV1): 'making', 'ready' or 'failed',
// and how far each copy being made has got. Kept per video, not per player: one player shows clips from
// several videos (each live moment is its own), so what one video needed mustn't carry over to the next,
// and a copy finished while you were on another clip still reaches the player showing that video.
const copies: Record<string, string> = {}
const making: Record<string, number> = {}
const listeners = new Set<() => void>()
const changed = () => listeners.forEach(f => f())
const reloads: Record<string, number> = {}            // decode errors recovered by loading the video again
const reported = new Set<string>()                    // videos whose media error already went to the error log

/** The clip's stretch of the video, looping, with the preview volume the original page uses (vc_volume,
 *  vc_muted). A video the window can't play switches to Clip Radar's 480p copy (/api/preview). */
export const Player = forwardRef<PlayerHandle, { src: string; pid: string; clipKey: string; start: number; end: number; autoPlay?: boolean
    /** drawn instead of the plain video (the clip preview), which then only plays the sound and frames */
    children?: ReactNode
    /** where the controls go instead of under the video (Moments' bottom bar, 6.22.0); null until that's on the page */
    dock?: HTMLElement | null
    /** Open with the payoff: this stretch plays before the clip, each time round */
    opens?: { a: number; b: number } | null }>(
  function Player({ src, pid, clipKey, start, end, autoPlay = true, children, dock, opens }, ref) {
    const v = useRef<HTMLVideoElement>(null)
    const [t, setT] = useState(start)
    const [paused, setPaused] = useState(true)
    const [vol, setVol] = useState(() => Math.min(1, Math.max(0, Number(getPref('volume', 1)) || 0)))
    const [muted, setMuted] = useState(() => !!getPref('muted', false))
    const [, redraw] = useState(0)
    useEffect(() => {
      const f = () => redraw(n => n + 1)
      listeners.add(f)
      return () => { listeners.delete(f) }
    }, [])
    const copy = copies[src] ?? ''
    const progress = copy === 'making' ? making[src] ?? 0 : undefined
    const range = useRef({ start, end })
    range.current = { start, end }
    const opensRef = useRef(opens)
    opensRef.current = opens
    const opening = useRef<number | null>(null)             // where the payoff being played first began; null: in the clip itself
    /** Back to the beginning: the payoff first when the clip opens with it, else the clip's start. */
    const restart = (el: HTMLVideoElement) => {
      opening.current = opensRef.current?.a ?? null
      el.currentTime = opening.current ?? range.current.start
    }
    const url = copy === 'ready' || copy === 'unplayable' ? `${src}?preview=1` : src

    useImperativeHandle(ref, () => ({
      toggle: () => { const el = v.current; if (el) void (el.paused ? el.play().catch(() => {}) : el.pause()) },
      seekBy: s => { const el = v.current; if (el) el.currentTime = Math.max(start, Math.min(end, el.currentTime + s)) },
      toggleMute: () => setMuted(m => !m),
      video: () => v.current,
      userMuted: () => muted,
      level: () => vol,
    }), [start, end, muted, vol])

    // the mouse wheel over the volume turns it up or down 5% (a non-passive listener, so the page doesn't scroll)
    const volBox = useRef<HTMLSpanElement>(null)
    const levelRef = useRef(muted ? 0 : vol)
    levelRef.current = muted ? 0 : vol
    useEffect(() => {
      const el = volBox.current
      if (!el) return
      const wheel = (e: WheelEvent) => {
        e.preventDefault()
        const n = Math.round(Math.min(1, Math.max(0, levelRef.current + (e.deltaY < 0 ? 0.05 : -0.05))) * 100) / 100
        setVol(n); setMuted(false)
      }
      el.addEventListener('wheel', wheel, { passive: false })
      return () => el.removeEventListener('wheel', wheel)
    }, [dock])

    useEffect(() => {                         // a new clip (not a trim of this one): start at its beginning
      const el = v.current
      if (!el) return
      const go = () => {
        try { restart(el) } catch { /* not loaded yet: loadedmetadata does it */ }
        if (autoPlay) void el.play().catch(() => {})
      }
      if (el.readyState >= 1) go()
      else el.addEventListener('loadedmetadata', go, { once: true })
      return () => el.removeEventListener('loadedmetadata', go)
    }, [clipKey, url, autoPlay])
    useEffect(() => {                         // turned on (or found) while it plays: shown at once; then watched closely, so
      const el = v.current                    // it's left on the word it ends on (timeupdate comes only 4 times a second)
      if (!el) return
      if (!opens) { opening.current = null; return }
      if (!el.paused) restart(el)
      const t = setInterval(() => {
        if (opening.current == null || el.paused || el.currentTime < opens.b) return
        opening.current = null
        el.currentTime = range.current.start
      }, 40)
      return () => clearInterval(t)
    }, [opens?.a, opens?.b, clipKey])
    useEffect(() => {
      const el = v.current
      if (!el) return
      el.volume = vol
      el.muted = muted
      setPref('volume', vol)
      setPref('muted', muted)
    }, [vol, muted])

    async function makeCopy() {
      const key = src                       // the video this copy is for, even if the clip changes meanwhile
      if (copies[key]) return
      copies[key] = 'making'
      making[key] = 0
      changed()
      try {
        const r = await api(PreviewCopy, '/api/preview', { pid })
        if (!r.ready && r.job) {
          for (;;) {
            const j = await api(Job, `/api/job/${r.job}`)
            making[key] = j.progress
            changed()
            if (j.status === 'done') break
            if (j.status !== 'running') throw new Error(j.error || 'The preview copy stopped.')
            await new Promise(res => setTimeout(res, 700))
          }
        }
        copies[key] = 'ready'
      } catch {
        copies[key] = 'failed'
        reportError('Review preview copy failed', key)
      }
      delete making[key]
      changed()
    }
    function onTime() {
      const el = v.current
      if (!el) return
      const { start: a, end: b } = range.current
      if (!el.paused && (el.currentTime >= b - 0.04 || el.currentTime < a - 1)) restart(el)     // playing: loop the clip
      setT(el.currentTime)
    }
    // A video that played and then stops decoding hasn't become unplayable: the window's decoder lost its
    // GPU for a moment (Whisper loading onto the graphics card to write titles can do that). Loading it
    // again where it was is enough; making the smaller copy of a long VOD instead took minutes, with the
    // clip blank meanwhile. Twice at most per video; after that, or for a video that never played, the copy.
    const played = useRef('')
    const recovery = useRef<{ url: string; clipKey: string; at: number; playing: boolean } | null>(null)
    const recoveryLogged = useRef('')
    function onLoaded() {
      const el = v.current
      if (el?.videoWidth) {
        played.current = url
        const pending = recovery.current
        recovery.current = null
        if (pending?.url === url && pending.clipKey === clipKey) {
          try { el.currentTime = Math.min(end, Math.max(start, pending.at)) } catch { /* keep the current time */ }
          if (pending.playing) void el.play().catch(() => {})
          reportError('Review video reloaded', `${url} | attempt: ${reloads[url] ?? 0} | at ${el.currentTime.toFixed(1)} s`)
        } else if (copy === 'ready' && recoveryLogged.current !== url) {
          recoveryLogged.current = url
          reportError('Review preview copy loaded', url)
        }
      }
      if (el && !el.videoWidth && copy !== 'ready') void makeCopy()           // sound but no picture
    }
    // a clip cut past the end of its file (a live moment's analysis can be ~1 s longer than its MP4) reached
    // the end instead of its loop point and stopped: loop from there too
    function onEnded() {
      const el = v.current
      if (!el) return
      restart(el)
      void el.play().catch(() => {})
    }
    function onError() {
      const el = v.current
      // into errors.jsonl, once per video: a clip that goes blank leaves its error code next to what titles,
      // captions or renders were doing at that moment (issue 42)
      if (el?.error && !reported.has(url)) {
        reported.add(url)
        reportError(`Review video error ${el.error.code}`, `${el.error.message || ''} | ${url} | played: ${played.current === url}`
          + ` | reloads: ${reloads[url] ?? 0} | copy: ${copy || 'none'} | at ${el.currentTime.toFixed(1)} s`)
      }
      if (el && el.error?.code === 3 /* MEDIA_ERR_DECODE */ && played.current === url && (reloads[url] ?? 0) < 2) {
        reloads[url] = (reloads[url] ?? 0) + 1
        recovery.current = { url, clipKey, at: el.currentTime, playing: !el.paused || autoPlay }
        el.load()
        return
      }
      recovery.current = null
      if (copy !== 'ready') void makeCopy()
      else {
        copies[src] = 'unplayable'
        changed()
        reportError('Review preview copy could not play', url)
      }
    }
    const len = Math.max(0.1, end - start)
    const level = muted ? 0 : vol
    const docked = dock !== undefined
    const controls = (
        <div className="rv-controls">
          <button className="btn sm" aria-label={paused ? 'Play' : 'Pause'} onClick={() => { const el = v.current; if (el) void (el.paused ? el.play().catch(() => {}) : el.pause()) }}>
            <Glyph id={paused ? 'play' : 'pause'} />
          </button>
          {/* the timeline beside it does this in the bottom bar */}
          {!docked && <input type="range" className="grow" aria-label="Position in the clip" min={0} max={len} step={0.05}
                 value={Math.min(len, Math.max(0, t - start))}
                 aria-valuetext={`${fmt(t - start)} of ${fmt(len)}`}
                 onChange={e => { const el = v.current; if (el) el.currentTime = start + Number(e.target.value) }} />}
          <span className="tnum muted small">{fmt(t - start)} / {fmt(len)}</span>
          <span className="rv-volbox" data-testid="vol-box" ref={volBox}>
            <button className="btn sm ghost" aria-label={level === 0 ? 'Unmute' : 'Mute'} title={`${level === 0 ? 'Unmute' : 'Mute'} (M)`} data-testid="mute-btn"
                    data-level={level === 0 ? 'off' : vol < 0.5 ? 'low' : 'high'} onClick={() => {
              if (muted || vol === 0) { setMuted(false); if (vol === 0) setVol(0.5) } else setMuted(true)
            }}>{level === 0 ? 'Unmute' : 'Mute'}</button>
            <input type="range" className="rv-vol" aria-label="Preview volume" min={0} max={100} step={1} data-testid="vol-slider"
                   title="Preview volume (only the preview: clips render at their own level)"
                   value={Math.round(level * 100)} aria-valuetext={muted ? `Muted (${Math.round(vol * 100)}%)` : `${Math.round(vol * 100)}%`}
                   onChange={e => { const n = Number(e.target.value) / 100; setVol(n); setMuted(n === 0 ? muted : false) }} />
          </span>
        </div>
    )
    return (
      <div className="rv-player">
        <div className={children ? 'rv-stage' : 'rv-video'}>
          {children}
          <video ref={v} src={url} playsInline preload="auto" data-testid="rv-video" style={children ? { display: 'none' } : undefined}
                 onTimeUpdate={onTime} onPlay={() => setPaused(false)} onPause={() => setPaused(true)}
                 onSeeking={() => { const at = opening.current; if (at != null && Math.abs((v.current?.currentTime ?? at) - at) > 0.2) opening.current = null }}
                 onLoadedData={onLoaded} onError={onError} onEnded={onEnded}
                 onClick={() => { const el = v.current; if (el) void (el.paused ? el.play().catch(() => {}) : el.pause()) }} />
          {progress !== undefined && <p className="rv-making">This video needs a copy the window can play. Making it… {Math.round(progress * 100)}%</p>}
          {(copy === 'failed' || copy === 'unplayable') && <p className="rv-making">This video can't be previewed here. Renders still use the original.</p>}
        </div>
        {!docked ? controls : dock && createPortal(controls, dock)}
      </div>
    )
  })
