import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { api } from '../../api/client'
import { Ok, TitleEmotes } from '../../api/schemas'

// 7TV's own small pictures: sixty of the big ones through Clip Radar would hold up the search, the pick and the video
const pictureOf = (id: string, animated: boolean) => `https://cdn.7tv.app/emote/${encodeURIComponent(id)}/2x${animated ? '_static' : ''}.webp`

/** Moments › 7TV (6.26.0): pick an emote to put in the title. The streamer's own emotes come first, then 7TV's most used. */
export function EmotePicker({ pid, onPick, onClose }: { pid: string; onPick: (name: string) => void; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  const [q, setQ] = useState('')
  const [found, setFound] = useState<TitleEmotes>()
  const [foundFor, setFoundFor] = useState('')
  const [picking, setPicking] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    box.current?.querySelector('input')?.focus()
    return () => before?.focus()
  }, [])
  useEffect(() => {
    let on = true
    const t = setTimeout(() => {
      api(TitleEmotes, `/api/title-emotes?q=${encodeURIComponent(q.trim())}&pid=${encodeURIComponent(pid)}`)
        .then(r => { if (on) { setFound(r); setFoundFor(q.trim()); setError(r.error) } })
        .catch((e: unknown) => { if (on) setError(e instanceof Error ? e.message : String(e)) })
    }, q ? 140 : 0)
    return () => { on = false; clearTimeout(t) }
  }, [q, pid])
  async function choose(name: string, id: string) {
    if (picking) return                                 // a second click isn't a second emote
    setPicking(true)
    try { await api(Ok, '/api/title-emotes/pick', { name, id }) } catch (e) { setPicking(false); setError(e instanceof Error ? e.message : String(e)); return }
    onPick(name)
  }
  function onKey(e: KeyboardEvent) {
    e.stopPropagation()                                 // Moments' own keys (X skips, Enter keeps) aren't for this
    if (e.key === 'Escape') { e.preventDefault(); onClose() }
    else if (e.key === 'Tab') {                         // keep the focus in the dialog
      const f = [...(box.current?.querySelectorAll<HTMLElement>('button,input') ?? [])]
      const i = f.indexOf(document.activeElement as HTMLElement)
      e.preventDefault()
      f[(i + (e.shiftKey ? f.length - 1 : 1)) % f.length]?.focus()
    }
  }
  const waiting = !error && (!found || foundFor !== q.trim())
  const groups = [['channel', "This streamer's"], ['7tv', 'Most used on 7TV']] as const
  return (
    <div className="modal-back" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal emotes" role="dialog" aria-modal="true" aria-labelledby="emotes-title" ref={box} onKeyDown={onKey} data-testid="rv-emotes">
        <h2 id="emotes-title">7TV emotes</h2>
        <p className="muted small">Pick one to put it in the title, or type its name between colons, like :KEKW:. Animated ones show as a still
          picture. In the post caption it's written as its name.</p>
        <input className="input" type="search" placeholder="Search 7TV" aria-label="Search 7TV" value={q} maxLength={40} onChange={e => setQ(e.target.value)} />
        <div className={`emotes-list${waiting && found ? ' old' : ''}`} aria-busy={waiting}>
          {error && <p className="notice err" role="alert">{error}</p>}
          {!found && !error && <p className="muted" role="status">Loading…</p>}
          {found && !found.items.length && !waiting && !error && <p className="muted" role="status">No emote matches “{foundFor}”.</p>}
          {groups.map(([from, head]) => {
            const mine = found?.items.filter(e => e.from === from) ?? []
            return mine.length > 0 && (
              <section key={from} aria-label={head}>
                <h3 className="sub">{head}</h3>
                <ul>{mine.map(e => (
                  <li key={e.id}><button type="button" title={e.name} disabled={waiting || picking} onClick={() => void choose(e.name, e.id)} data-testid="rv-emote">
                    <img src={pictureOf(e.id, e.animated)} alt="" loading="lazy" decoding="async" /><span>{e.name}</span></button></li>))}</ul>
              </section>)
          })}
        </div>
        <div className="row modal-actions"><button type="button" className="btn" onClick={onClose}>Close</button></div>
      </div>
    </div>
  )
}
