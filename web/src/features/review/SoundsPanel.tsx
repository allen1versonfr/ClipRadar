import type { Clip, Cue, Sounds } from '../../api/schemas'
import { Glyph } from '../../components/Glyph'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import type { RenderOpts } from '../../prefs'
import { fmtT } from './captions'
import { withCue } from './sounds'
import { Range } from './StylePanels'

const MODES: Array<[string, string, string]> = [
  ['off', 'Off', 'No sound effects on your clips.'],
  ['auto', 'By itself', 'Clip Radar looks for moments that suit a sound ("wait, what?", a scream, everyone laughing at a line) and adds one. You can change, move or remove any of them.'],
  ['manual', 'By hand', 'Only the sounds you add yourself, clip by clip.']]
const AMOUNTS: Array<[string, string, string]> = [
  ['few', 'Just one', 'At most one sound, on the moment it fits best.'],
  ['normal', 'A few', 'Up to three in a clip, at least 7 seconds apart.'],
  ['lots', 'Lots', 'Up to six in a clip, and less picky about where.']]

/** Moments › Sounds (6.28.0): sound effects on your clips, found by Clip Radar or placed by hand. */
export function SoundsPanel({ clip, opts, set, cues, own, sounds, now, onCues, onTry, onSeek, onFolder, playhead }: {
  clip: Clip; opts: RenderOpts; set: (p: Partial<RenderOpts>, persist?: boolean) => void
  cues: Cue[] | null; own: boolean; sounds: Sounds['sounds']; now: number
  /** the clip's own list (null: back to the ones Clip Radar finds) */
  onCues: (cues: Cue[] | null, label: string) => void
  onTry: (key: string) => void; onSeek: (t: number) => void; onFolder: () => void; playhead: () => number
}) {
  const kept = clip.state === 'kept', mode = String(opts.sfx), auto = mode === 'auto'
  const mine = sounds.filter(s => s.mine), built = sounds.filter(s => !s.mine)
  const spot = () => Math.min(Math.max(playhead(), clip.start), clip.end - 0.1)
  const put = (i: number | null, cue: Cue | null, label: string) => onCues(withCue(cues ?? [], i, cue), label)
  const options = (at?: string) => <>
    {at && !sounds.some(s => s.key === at) && <option value={at}>{at.replace(/^my:/, '')} (missing)</option>}
    <optgroup label="Clip Radar's sounds">{built.map(s => <option key={s.key} value={s.key}>{s.label}</option>)}</optgroup>
    {mine.length > 0 && <optgroup label="Your sounds">{mine.map(s => <option key={s.key} value={s.key}>{s.label}</option>)}</optgroup>}
  </>
  return (
    <div className="rv-pane" data-testid="rv-sounds">
      <div className="fld">Sound effects<Seg label="Sound effects" value={mode} options={MODES} onChange={v => set({ sfx: v })} /></div>
      {mode === 'off' ? <p className="muted small">A boom, a record scratch or an air horn on the big moments. Off for every clip right now.</p> : <>
        {auto && <div className="fld">How many<Seg label="How many sounds" value={String(opts.sfx_amount)} options={AMOUNTS} onChange={v => set({ sfx_amount: v })} /></div>}
        <Range label="Volume" title="How loud the sound effects are next to the stream" value={Number(opts.sfx_volume ?? 100)} min={10} max={200} step={10}
               out={`${Number(opts.sfx_volume ?? 100)}%`} onChange={v => set({ sfx_volume: v })} />
        <h3 className="sub">On this clip</h3>
        {cues === null ? <p className="muted small">Looking for good moments…</p>
          : !cues.length ? <p className="muted small" data-testid="sfx-none">{auto && !own ? (clip.listened ? 'Nothing in this clip calls for a sound. You can still add one.' : 'Nothing yet. The clip is still being listened to.') : 'No sounds on this clip yet.'}</p>
          : <ol className="rv-caplines rv-cues">
            {cues.map((c, i) => (
              <li key={`${i}-${c.t}`} className={now >= c.t && now < c.t + 0.8 ? 'on' : ''} data-testid="sfx-cue">
                <button className="link tnum" onClick={() => onSeek(Math.max(clip.start, c.t - 1.5))} title="Go to just before it" aria-label={`Go to the sound at ${fmtT(c.t - clip.start)}`}>{fmtT(c.t - clip.start)}</button>
                <select className="input" disabled={kept} aria-label={`Sound at ${fmtT(c.t - clip.start)}`} value={c.s}
                        onChange={e => { put(i, { ...c, s: e.target.value }, 'sound change'); onTry(e.target.value) }}>{options(c.s)}</select>
                <span className="rv-capbtns">
                  <button className="ibtn" title="Hear it" onClick={() => onTry(c.s)} aria-label={`Hear the sound at ${fmtT(c.t - clip.start)}`}><Glyph id="play" /></button>
                  {!kept && <button className="btn sm ghost" title="Move it to where the playhead is" onClick={() => put(i, { ...c, t: spot() }, 'sound moved')}
                                    aria-label={`Move the sound at ${fmtT(c.t - clip.start)} to the playhead`}>Move here</button>}
                  {!kept && <button className="ibtn" aria-label={`Remove the sound at ${fmtT(c.t - clip.start)}`} onClick={() => put(i, null, 'sound removed')}>×</button>}
                </span>
              </li>
            ))}
          </ol>}
        <div className="row wrap">
          <select className="input" value="" disabled={kept || cues === null} aria-label="Add a sound at the playhead" data-testid="sfx-add"
                  onChange={e => { if (!e.target.value) return; put(null, { t: spot(), s: e.target.value }, 'sound added'); onTry(e.target.value) }}>
            <option value="">+ Add a sound at the playhead</option>{options()}
          </select>
          {auto && own && !kept && <Tip text="You changed this clip's sounds, so Clip Radar leaves them as they are. This puts back the ones it found.">
            <button className="btn sm ghost" onClick={() => onCues(null, 'sounds back to automatic')} data-testid="sfx-auto">Back to automatic</button></Tip>}
        </div>
        <div className="row wrap">
          <button className="btn sm" onClick={onFolder}>Add your own sounds</button>
          <Help label="Your own sounds" text="Opens a folder. Put MP3 or WAV files in it and they show up in the list here, up to 20 seconds of each. Only use sounds you're allowed to post. Clip Radar never picks yours by itself, because it can't tell what's in them." />
        </div>
      </>}
    </div>
  )
}
