import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import type { Status } from '../../api/schemas'
import { WatermarkPanel } from '../watermark/WatermarkPanel'
import { CampaignsPanel } from './CampaignsPanel'
import { CaptionWordsPanel } from './CaptionWordsPanel'
import { ContentCheckPanel } from './ContentCheckPanel'
import { ExportFormatPanel } from './ExportFormatPanel'
import { HashtagsPanel } from './HashtagsPanel'
import { LearningPanel } from './LearningPanel'
import { ViewsPanel } from './ViewsPanel'
import { SchedulePanel } from './SchedulePanel'
import { StoragePanel } from './StoragePanel'
import { BackupPanel } from './BackupPanel'
import { TitlesPanel } from './TitlesPanel'
import { AboutPanel, HotkeyPanel, PerformancePanel, ToolsPanel } from './SystemPanels'
import { TikTokPanel } from './TikTokPanel'
import { YouTubePanel } from './YouTubePanel'
import { ServerModePanel } from './ServerModePanel'
import { TwitchPanel } from './TwitchPanel'
import { UpdatesPanel } from './UpdatesPanel'
import { SECTIONS, GROUPS, matches, reading } from './sections'

/** Settings: every section on one page, in four groups, with a menu that follows where you are and a search
 *  across them. #settings/<section> (twitch, updates, …) opens it at that section. */
export function SettingsView({ status, refreshStatus, section }: { status: Status | undefined; refreshStatus: () => Promise<void>; section?: string | undefined }) {
  const [tagsKey, setTagsKey] = useState(0)
  const [wmKey, setWmKey] = useState(0)          // Campaigns changed: the active campaign's watermark may be the one shown
  const [cpKey, setCpKey] = useState(0)          // Watermark changed or imported a campaign
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(section ?? SECTIONS[0]!.id)
  const [text, setText] = useState<Record<string, string>>({})     // what each section says, for the search
  const wraps = useRef(new Map<string, HTMLElement>())

  const panels: Record<string, ReactNode> = {
    export: <ExportFormatPanel />,
    watermark: <WatermarkPanel reloadKey={wmKey} onCampaigns={() => setCpKey(k => k + 1)} />,
    titles: <TitlesPanel onHashtags={() => setTagsKey(k => k + 1)} />,
    words: <CaptionWordsPanel />,
    tags: <HashtagsPanel reloadKey={tagsKey} />,
    safety: <ContentCheckPanel />,
    tiktok: <TikTokPanel />,
    youtube: <YouTubePanel />,
    schedule: <SchedulePanel />,
    views: <ViewsPanel />,
    campaigns: <CampaignsPanel reloadKey={cpKey} onChange={() => setWmKey(k => k + 1)} />,
    learn: <LearningPanel />,
    twitch: <TwitchPanel />,
    live: <HotkeyPanel status={status} refreshStatus={refreshStatus} />,
    perf: <PerformancePanel />,
    tools: <ToolsPanel status={status} refreshStatus={refreshStatus} />,
    storage: <StoragePanel refreshStatus={refreshStatus} />,
    backup: <BackupPanel />,
    server: <ServerModePanel />,
    updates: <UpdatesPanel version={status?.version} />,
    about: <AboutPanel />,
  }

  const root = useRef<HTMLElement>(null)
  const nav = useRef<HTMLElement>(null)
  // 5.26.1: a section picked in the menu stays marked until you scroll yourself. Near the bottom the page can't
  // scroll it up to the top, and the section above it was marked instead (Server mode clicked, Storage marked)
  const picked = useRef<string | null>(null)
  const go = (id: string) => {
    picked.current = id
    wraps.current.get(id)?.scrollIntoView({ block: 'start' })
    setActive(id)
  }
  useEffect(() => { if (section) go(section) }, [section])

  // the menu follows the section you're reading (5.26.1: by where each section is on screen, so the last ones get
  // marked too when you scroll to the end)
  useEffect(() => {
    const el = root.current
    if (!el) return
    let box: HTMLElement | null = el.parentElement
    while (box && !/(auto|scroll)/.test(getComputedStyle(box).overflowY)) box = box.parentElement
    const scroller: HTMLElement | Window = box ?? window
    let frame = 0
    const follow = () => {
      frame = 0
      if (picked.current) return
      const top = box ? box.getBoundingClientRect().top : 0
      const bottom = box ? box.getBoundingClientRect().bottom : innerHeight
      const atBottom = box ? box.scrollTop + box.clientHeight >= box.scrollHeight - 2
                           : scrollY + innerHeight >= document.documentElement.scrollHeight - 2
      const tops = SECTIONS.map(s => [s.id, wraps.current.get(s.id)] as const)
        .filter(([, w]) => w && !w.hidden && !w.parentElement?.hidden)
        .map(([id, w]) => [id, w!.getBoundingClientRect().top] as [string, number])
      const now = reading(tops, top, bottom, atBottom)
      if (now) setActive(now)
    }
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(follow) }
    // your own scrolling (the wheel, a finger, the keyboard, the scrollbar) lets the menu follow again
    const mine = () => { picked.current = null }
    // and so does any click or key: you're using a setting, and one that grows mustn't pull the page back (5.26.1).
    // A click in the menu picks again, after this (the click comes after the press)
    scroller.addEventListener('scroll', onScroll, { passive: true })
    el.addEventListener('wheel', mine, { passive: true })
    el.addEventListener('touchmove', mine, { passive: true })
    el.addEventListener('keydown', mine)
    scroller.addEventListener('pointerdown', mine)
    // 5.26.1: a section opened by link (#settings/about) or the menu stays in place while the sections above it load
    // and grow; it was scrolled to while they were still short, and they pushed it down off the screen
    const ro = typeof ResizeObserver === 'undefined' ? null
      : new ResizeObserver(() => { if (picked.current) wraps.current.get(picked.current)?.scrollIntoView({ block: 'start' }) })
    ro?.observe(el)
    // not measured as it opens: the sections are still loading then, short, and the mark flashed on Titles
    return () => {
      if (frame) cancelAnimationFrame(frame)
      ro?.disconnect()
      scroller.removeEventListener('scroll', onScroll)
      el.removeEventListener('wheel', mine)
      el.removeEventListener('touchmove', mine)
      el.removeEventListener('keydown', mine)
      scroller.removeEventListener('pointerdown', mine)
    }
  }, [])

  // 5.26.1: the menu scrolls by itself when it's taller than the window; the marked section is kept in it, so reading
  // Storage or About doesn't leave the mark out of sight below the menu's edge
  useEffect(() => {
    const n = nav.current, a = n?.querySelector<HTMLElement>('a.on')
    if (!n || !a || n.scrollHeight <= n.clientHeight) return
    const at = a.getBoundingClientRect(), box = n.getBoundingClientRect()
    if (at.bottom > box.bottom - 8) n.scrollTop += at.bottom - box.bottom + 8
    else if (at.top < box.top + 8) n.scrollTop -= box.top + 8 - at.top
  }, [active])

  // searching reads each section's own words too, so "opacity" finds Watermark
  useEffect(() => {
    if (!query) return
    setText(Object.fromEntries([...wraps.current].map(([id, el]) => [id, el.textContent ?? ''])))
  }, [query])
  const shown = useMemo(() => new Set(SECTIONS.filter(s => matches(s, query, text[s.id] ?? '')).map(s => s.id)), [query, text])

  return (
    <section ref={root} className="settings" data-testid="settings" aria-labelledby="settings-title">
      <nav ref={nav} className="set-nav" aria-label="Settings sections">
        <h1 id="settings-title">Settings</h1>
        <input className="input" type="search" placeholder="Search settings" aria-label="Search settings" value={query}
               onChange={e => setQuery(e.target.value)} data-testid="set-search" />
        {GROUPS.map(g => {
          const items = SECTIONS.filter(s => s.group === g && shown.has(s.id))
          return items.length > 0 && (
            <div key={g} className="set-nav-group">
              <span className="set-nav-label">{g}</span>
              {items.map(s => (
                <a key={s.id} href={`#settings/${s.id}`} aria-current={active === s.id ? 'true' : undefined} className={active === s.id ? 'on' : ''}
                   onClick={e => { e.preventDefault(); history.replaceState(null, '', `#settings/${s.id}`); go(s.id) }}>{s.title}</a>
              ))}
            </div>
          )
        })}
      </nav>
      <div className="set-body">
        {query && !shown.size && <p className="empty" data-testid="set-no-match">No settings match “{query}”.</p>}
        {GROUPS.map(g => {
          const items = SECTIONS.filter(s => s.group === g)
          const any = items.some(s => shown.has(s.id))
          return (
            <div key={g} className="set-group" role="group" aria-label={g} hidden={!any}>
              <p className="set-group-label" aria-hidden="true">{g}</p>
              {items.map(s => (
                <div key={s.id} className="set-section" data-section={s.id} hidden={!shown.has(s.id)}
                     ref={el => { if (el) wraps.current.set(s.id, el); else wraps.current.delete(s.id) }}>
                  {panels[s.id]}
                </div>
              ))}
            </div>
          )
        })}
      </div>
    </section>
  )
}
