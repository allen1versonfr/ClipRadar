import { type DragEvent, useState } from 'react'
import type { SchedPost } from '../../api/schemas'
import { ClipPic } from '../../components/ClipPic'
import { DAYS, PLAT_SHORT, dayHeading, localOf, stateText, timeOf } from './schedule'

/** A post that can still be given another time (the server says the same: poster.move). */
export const movable = (p: SchedPost) => p.state === 'scheduled' || p.state === 'retry'

export interface Slot { platform: 'tiktok' | 'shorts'; local: string }

/** The seven days from today: each with its posts and free times, in time order. */
export function weekOf(now: number, posts: SchedPost[], free: Slot[]) {
  const from = new Date(now * 1000)
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + i, 12)
    const day = localOf(d.getTime() / 1000).slice(0, 10)
    const cells = [...posts.filter(p => p.local.startsWith(day)).map(post => ({ local: post.local, post, slot: undefined })),
      ...free.filter(f => f.local.startsWith(day)).map(slot => ({ local: slot.local, post: undefined, slot }))]
      .sort((a, b) => a.local.localeCompare(b.local))
    return { day, name: i === 0 ? 'Today' : DAYS[(d.getDay() + 6) % 7]!, date: d.getDate(), cells }
  })
}

/** Schedule as a week (6.23.0, docs/plans/fresh-look.md §5): the next seven days as columns, each clip's picture at its time.
 *  A post can be dragged to a free time, or to another day at the time it has. Move... and M do the same from the keyboard. */
export function Week({ now, posts, free, sel, nextId, onSelect, onDrop }: {
  now: number; posts: SchedPost[]; free: Slot[]; sel: string | undefined; nextId: string | undefined
  onSelect: (id: string) => void; onDrop: (p: SchedPost, local: string) => void
}) {
  const [drag, setDrag] = useState<SchedPost>()
  const [over, setOver] = useState('')
  const today = new Date(now * 1000)
  const target = (key: string, local: string, ok: boolean) => !drag || !ok ? {} : {
    onDragOver: (e: DragEvent) => { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'move'; if (over !== key) setOver(key) },
    onDrop: (e: DragEvent) => { e.preventDefault(); e.stopPropagation(); setDrag(undefined); setOver(''); if (local !== drag.local) onDrop(drag, local) },
  }
  return (
    <div className={`wk${drag ? ' dragging' : ''}`} data-testid="sched-week">
      {weekOf(now, posts, free).map((d, i) => {
        const has = d.cells.some(c => c.post)
        const there = drag ? `${d.day}T${drag.local.slice(11, 16)}` : ''
        return (
          <section key={d.day} className={`wk-day${i === 0 ? ' today' : ''}${over === d.day ? ' over' : ''}`} aria-labelledby={`wk-${d.day}`} data-testid="wk-day" data-day={d.day}
                   {...target(d.day, there, !!drag && !drag.local.startsWith(d.day))}>
            <h2 id={`wk-${d.day}`} title={dayHeading(d.day, today)[1]}>{d.name} <span>{d.date}</span></h2>
            <div {...(has ? { role: 'listbox', 'aria-labelledby': `wk-${d.day}` } : {})}>
              {d.cells.map(({ post: p, slot }) => {
                if (slot) {
                  const key = `${slot.platform}-${slot.local}`, fits = drag?.platform === slot.platform
                  return <div key={key} className={`wk-free${fits ? ' fits' : ''}${over === key ? ' over' : ''}`} aria-hidden="true" data-testid="wk-free" data-at={slot.local}
                              title="A free posting time. Drag a post here, or use Schedule all in Exports." {...target(key, slot.local, fits)}>
                    <b>{timeOf(slot.local)}</b><span>{PLAT_SHORT[slot.platform]}, free</span></div>
                }
                const st = stateText(p!, now, p!.id === nextId), plain = p!.state === 'scheduled' && p!.id !== nextId
                return (
                  <div key={p!.id} role="option" aria-selected={p!.id === sel} tabIndex={-1} data-testid="sched-row" data-id={p!.id} data-state={p!.state}
                       className={`wk-post${p!.id === sel ? ' sel' : ''}${p!.state === 'posted' ? ' done' : ''}${drag?.id === p!.id ? ' lifted' : ''}`} title={p!.title}
                       onClick={() => onSelect(p!.id)} draggable={movable(p!)}
                       onDragStart={e => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', p!.title); setDrag(p) }}
                       onDragEnd={() => { setDrag(undefined); setOver('') }}>
                    <span className="wk-pic"><ClipPic item={p!.item} rendered={p!.item_status === 'done'} thumb={p!.thumb} /></span>
                    <span className="wk-text">
                      <b>{timeOf(p!.local)}</b><span className="plat">{PLAT_SHORT[p!.platform]}</span>
                      <span className={plain ? 'sr-only' : `sched-st ${st.tone}`} data-testid="sched-state">{st.text}</span>
                      <span className="wk-title">{p!.title}</span>
                    </span>
                  </div>
                )
              })}
              {!d.cells.length && <p className="muted small">Nothing</p>}
            </div>
          </section>
        )
      })}
    </div>
  )
}
