import { useEffect, useState } from 'react'
import type { Clip } from '../../api/schemas'
import type { RenderOpts } from '../../prefs'
import { fmtT } from './captions'
import { chunksFor, personColour } from './draw'
import { MAX_PEOPLE, peopleIn } from './speakers'
import { SpellHint } from '../spelling/SpellHint'

/** Review › Captions: each line of the clip's captions, to fix what Whisper heard. Click a line's time to
 *  jump there; type to fix it, then Enter (Escape puts it back); × deletes it. */
export function CaptionsPanel({ clip, opts, whisper, now, onEdit, onAdd, onReset, onSeek, onFix, onUndoFix, note, onWho, onMain }: {
  clip: Clip; opts: RenderOpts; whisper: boolean; now: number
  onEdit: (i: number, text: string) => void; onAdd: () => void; onReset: () => void; onSeek: (t: number) => void
  /** 5.31.0: mute or bleep a flagged word right from its caption line (it was only highlighted here) */
  onFix?: (fp: string, kind: string) => void; onUndoFix?: (fixId: string) => void
  /** 6.28.0, A colour for each person: how far telling them apart is, who says a line, and who the main person is */
  note?: string; onWho?: (i: number, who: number) => void; onMain?: (who: number) => void
}) {
  const kept = clip.state === 'kept'
  const rows = chunksFor(clip, opts)
  const flags = (clip.safety?.flags ?? []) as Array<{ source?: string; start?: number; end?: number; label?: string; fp?: string
    status?: string; fixes?: string[]; fixed?: string | null; fix_id?: string | null }>
  // a line with more than one flag offers the one still to deal with first
  const flagFor = (r: { start: number; end: number }) => {
    const here = flags.filter(f => f.source === 'speech' && (f.start ?? 0) + clip.start < r.end && (f.end ?? 0) + clip.start > r.start)
    return here.find(f => f.status !== 'corrected') ?? here[0]
  }
  const people = opts.speakers ? peopleIn(clip) : [], choices = Math.min(MAX_PEOPLE, Math.max(1, ...people) + 2)
  const colour = (p: number) => personColour(opts, p) ?? (opts.caption_style === 'glow' ? String(opts.caption_color) : '#ffffff')
  const nameOf = (p: number) => (p ? `Person ${p + 1}` : 'Main person')
  const active = rows.findIndex(r => now >= r.start && now < r.end)
  const empty = !opts.captions ? 'Captions are turned off. Turn them on in the Text tab.'
    : rows.length ? '' : !clip.listened && whisper ? 'Listening to this clip… its captions will show up here in a moment.'
    : whisper ? 'No speech found in this clip. Use Add caption to write your own.'
    : "Captions need Whisper, which isn't available in this install. You can still add captions by hand."
  return (
    <div className="rv-pane" data-testid="rv-captions">
      <span className="hint">Click a time to jump to it. Type to fix a word, then press Enter.</span>
      {!!opts.speakers && !!opts.captions && (note || people.length > 0) && (
        <div className="row wrap rv-people" data-testid="rv-people">
          {note ? <span className="muted small" role="status">{note}</span> : people.map(p => (
            <span key={p} className="rv-person small"><i className="rv-who" style={{ background: colour(p) }} />{nameOf(p)}
              {p > 0 && !kept && onMain && <button className="link" onClick={() => onMain(p)}
                title="Swap: this person gets your normal caption style, in every clip of this stream">This is the streamer</button>}</span>
          ))}
        </div>
      )}
      {empty ? <p className="muted small">{empty}</p> : (
        <ol className="rv-caplines">
          {rows.map((r, i) => {
            const f = flagFor(r), text = r.words.map(w => w.word).join(' ')
            return (
              <li key={`${r.start}-${text}`} className={`${i === active ? 'on' : ''}${r.words.some(w => (w as { edited?: boolean }).edited) ? ' edited' : ''}${f ? ' flag' : ''}`}
                  title={f ? `Content check: ${f.label}` : undefined}>
                <button className="link tnum" onClick={() => onSeek(r.start + 0.01)} aria-label={`Jump to ${fmtT(r.start - clip.start)}`}>{fmtT(r.start - clip.start)}</button>
                <Line text={text} disabled={kept} label={`Caption at ${fmtT(r.start - clip.start)}`} onFocus={() => onSeek(r.start + 0.01)}
                      onCommit={v => { if (v.trim() !== text) onEdit(i, v) }} />
                <span className="rv-capbtns">
                {!!opts.speakers && onWho && (() => {
                  const p = (r.words[0] as { sp?: number }).sp ?? 0
                  return <button className="ibtn" disabled={kept} data-testid="cap-who" title={`${nameOf(p)} says this. Click for the next person.`}
                                 aria-label={`${nameOf(p)} says the caption at ${fmtT(r.start - clip.start)}: change`} onClick={() => onWho(i, (p + 1) % choices)}>
                    <i className="rv-who" style={{ background: colour(p) }} /></button>
                })()}
                {!kept && f?.fp && onFix && f.status !== 'corrected' && (f.fixes ?? []).includes('mute') && <>
                  <button className="btn sm" data-testid="cap-mute" title="Silence the flagged word in this line when the clip renders. You can undo it."
                          onClick={() => onFix(f.fp!, 'mute')}>Mute</button>
                  <button className="btn sm" data-testid="cap-bleep" title="Bleep the flagged word in this line when the clip renders. You can undo it."
                          onClick={() => onFix(f.fp!, 'bleep')}>Bleep</button>
                </>}
                {!kept && f?.status === 'corrected' && f.fix_id && onUndoFix && (f.fixed === 'mute' || f.fixed === 'bleep') &&
                  <button className="btn sm ghost" data-testid="cap-unmute" title={`This word is ${f.fixed === 'bleep' ? 'bleeped' : 'muted'}. Click to put the sound back.`}
                          onClick={() => onUndoFix(f.fix_id!)}>{f.fixed === 'bleep' ? 'Bleeped' : 'Muted'} · Undo</button>}
                {!kept && <button className="ibtn" aria-label={`Delete the caption at ${fmtT(r.start - clip.start)}`} onClick={() => onEdit(i, '')}>×</button>}
                </span>
              </li>
            )
          })}
        </ol>
      )}
      <div className="row wrap">
        <button className="btn sm" disabled={kept || !opts.captions} onClick={onAdd}>+ Add caption at playhead</button>
        <span className="grow" />
        {clip.wordsEdited && !kept && <button className="btn sm ghost" onClick={onReset}>Undo all edits</button>}
      </div>
    </div>
  )
}

function Line({ text, disabled, label, onFocus, onCommit }: { text: string; disabled: boolean; label: string; onFocus: () => void; onCommit: (v: string) => void }) {
  const [v, setV] = useState(text)
  useEffect(() => setV(text), [text])
  // 5.16.0: a line with a typo shows its fix right under it (Whisper rarely misspells, but a line you typed can)
  return (
    <span className="rv-capline">
      <input className="input" value={v} disabled={disabled} spellCheck aria-label={label} onFocus={onFocus}
             onChange={e => setV(e.target.value)} onBlur={() => onCommit(v)}
             onKeyDown={e => {
               if (e.key === 'Enter') { e.preventDefault(); e.currentTarget.blur() }
               else if (e.key === 'Escape') { setV(text); requestAnimationFrame(() => (e.target as HTMLInputElement).blur()) }
             }} />
      <SpellHint text={v} disabled={disabled} onFix={t => { setV(t); onCommit(t) }} />
    </span>
  )
}
