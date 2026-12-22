import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { FacesAt } from '../../api/schemas'
import { Tip } from '../../components/Tip'
import type { Cams, Fix } from './cams'
import { fmt } from './model'

const PICK_TIP = "Opens the moment you're paused at. Click a person and the crop follows them from there until the picture cuts. "
  + 'Do it in two videos and Clip Radar starts with that person in this streamer\'s next ones.'

/** Layout › Follow the streamer's face › Pick someone (6.16.0): click who the crop should follow from this moment on. */
export function PickFace({ pid, at, cams, onFix }: { pid: string; at: number; cams: Cams | null; onFix: (f: Fix) => void }) {
  const [open, setOpen] = useState(false)
  const [faces, setFaces] = useState<{ t: number; list: number[][]; err?: string } | null>(null)
  const t = Math.round(at * 10) / 10
  useEffect(() => {
    if (!open) return
    let live = true
    api(FacesAt, '/api/framing/faces', { pid, t }).then(r => { if (live) setFaces({ t, list: r.faces }) })
      .catch(e => { if (live) setFaces({ t, list: [], err: e instanceof Error ? e.message : String(e) }) })
    return () => { live = false }
  }, [open, pid, t])
  const here = faces?.t === t ? faces : null
  const pick = (x: number, y: number) => { onFix({ do: 'follow', t, x, y }); setOpen(false) }
  return (
    <div className="rv-pick-face">
      <span className="row wrap">
        <Tip text={PICK_TIP} wide>
          <button className="btn sm" aria-expanded={open} data-testid="rv-pick-face" onClick={() => setOpen(v => !v)}>{open ? 'Close' : 'Pick someone…'}</button>
        </Tip>
        {!open && <span className="hint">Wrong person? Pause where it goes wrong and pick who to follow.</span>}
      </span>
      {open && <>
        <div className="rv-picker rv-people" data-testid="rv-people">
          <img src={`/api/frame/${pid}?t=${t}`} alt="A frame from the stream" draggable={false} />
          {here?.list.map(([x, y, w, h], i) => (
            <button key={i} className="rv-person" aria-label={`Follow person ${i + 1}`} onClick={() => pick(x!, y!)}
                    style={{ left: `${(x! - w! * 0.7) * 100}%`, top: `${(y! - h! * 0.75) * 100}%`, width: `${w! * 140}%`, height: `${h! * 150}%` }} />
          ))}
        </div>
        <span className="hint" role="status">{!here ? 'Looking for people…' : here.err ? here.err
          : here.list.length ? 'Click the person to follow from here.' : 'No face found at this moment. Pause somewhere their face shows.'}</span>
      </>}
      {!!cams?.follow.length && (
        <ul className="rv-picks" data-testid="rv-picks">
          {cams.follow.map(f => (
            <li key={f.t}>Following who you picked from {fmt(f.t)}
              <button className="ibtn" aria-label={`Stop following who you picked at ${fmt(f.t)}`} title="Back to automatic from here"
                      onClick={() => onFix({ do: 'unfollow', t: f.t })}>×</button></li>
          ))}
        </ul>
      )}
    </div>
  )
}
