import { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api/client'
import { Ok, QueueSummary, Status } from './api/schemas'
import { useConfirm } from './components/Confirm'
import { getPref, setPref } from './prefs'
import { NavIcon } from './components/NavIcon'
import { StatusBar } from './components/StatusBar'
import { useReviewTodo } from './shell'
import { usePoll } from './hooks/usePoll'
import { HomeView } from './features/home/HomeView'
import { useScheduleEvents } from './features/schedule/events'
import { ReviewView } from './features/review/ReviewView'
import { useLiveAlerts } from './features/home/useLiveAlerts'

// 6.44.0: Home and Moments come with the app; every other screen is its own file, loaded the first time it's opened
// (then kept), so the window has less to read before it shows anything. Before, the whole interface was one 1.2 MB
// file. Each screen still opens at once from the second time on.
const CompilationsView = lazy(() => import('./features/compilations/CompilationsView').then(m => ({ default: m.CompilationsView })))
const ExportsView = lazy(() => import('./features/exports/ExportsView').then(m => ({ default: m.ExportsView })))
const HistoryView = lazy(() => import('./features/history/HistoryView').then(m => ({ default: m.HistoryView })))
const ResultsView = lazy(() => import('./features/results/ResultsView').then(m => ({ default: m.ResultsView })))
const ScheduleView = lazy(() => import('./features/schedule/ScheduleView').then(m => ({ default: m.ScheduleView })))
const SettingsView = lazy(() => import('./features/settings/SettingsView').then(m => ({ default: m.SettingsView })))
const SegmentsView = lazy(() => import('./features/segments/SegmentsView').then(m => ({ default: m.SegmentsView })))
const StreamersView = lazy(() => import('./features/streamers/StreamersView').then(m => ({ default: m.StreamersView })))
const VodExportView = lazy(() => import('./features/vodexport/VodExportView').then(m => ({ default: m.VodExportView })))

// The screens switch by #hash, so the app works the same at /next/ (while the original page stays
// at /) and at / (CLIPRADAR_UI=web), and a reload keeps the screen.
const VIEWS = [
  { id: 'home', label: 'Home' },
  { id: 'review', label: 'Moments' },   // called Review before 5.0; #review stays its address
  { id: 'exports', label: 'Exports' },
  { id: 'schedule', label: 'Schedule' }, // 5.11.0: scheduled posts (docs/plans/scheduled-posting.md)
  { id: 'results', label: 'Results' },   // 5.10.0: how posted clips did (docs/plans/learning-from-views.md)
  { id: 'streamers', label: 'Streamers' }, // 6.9.0: a page per streamer (docs/plans/clip-intelligence-primary.md, Phase 4)
  { id: 'history', label: 'History' },     // 6.11.0: every moment ever found, its versions and posts (same plan, Phase 5)
  { id: 'compilations', label: 'Compilations' }, // 6.24.0: rendered clips joined into one video (was in History)
  { id: 'vod', label: 'Export VOD' },
  { id: 'segments', label: 'Segments' },
  { id: 'settings', label: 'Settings' },
] as const
/** The menu in three groups, a gap before the second and third: make clips, post and look back, long videos and settings. */
const GROUP_STARTS = new Set<string>(['schedule', 'compilations'])
type ViewId = (typeof VIEWS)[number]['id']

/** #review/<project id> is Review on that video (/<clip> opens it on that clip), #review/live/<session id> on a live session */
function routeFromHash(): { view: ViewId; pid: string | undefined; live: boolean; clip: number | undefined } {
  const parts = location.hash.replace(/^#\/?/, '').split('/')
  const live = parts[1] === 'live', pid = live ? parts[2] : parts[1]
  const id = parts[0] === 'moments' ? 'review' : parts[0]          // #moments is the same screen
  // #results/<post key>: a post's key is platform:id (tiktok:7714…)
  const ok = id === 'results' ? /^[\w:.-]+$/ : id === 'streamers' ? /^[\w.-]+$/ : /^\w+$/   // #schedule/<post id> is p_ and hex: \w
  const p = pid && id === 'streamers' ? safeDecode(pid) : pid                          // #streamers/<name>
  return { view: VIEWS.find(v => v.id === id)?.id ?? 'home', pid: p && ok.test(p) ? p : undefined, live, clip: id === 'review' && !live && /^\d+$/.test(parts[2] ?? '') ? Number(parts[2]) : undefined }
}

function safeDecode(s: string): string {
  try { return decodeURIComponent(s) } catch { return '' }
}

const loadStatus = () => api(Status, '/api/status')
const loadQueue = () => api(QueueSummary, '/api/queue/summary')

/** 5.0.2: Clip Radar opens on the screen you were on when it closed (not a live session: those end with the app). */
function restoreScreen(): void {
  const last = getPref<string>('lastHash', '')
  if ((!location.hash || location.hash === '#') && last && !last.includes('/live/')) history.replaceState(null, '', last)
}

export function App() {
  const [route, setRoute] = useState(() => { restoreScreen(); return routeFromHash() })
  const view = route.view
  const status = usePoll(loadStatus, 5000)
  const queue = usePoll(loadQueue, 3000)
  const todo = useReviewTodo()
  useLiveAlerts(status.data?.live_alerts)
  useScheduleEvents(!!status.data && (status.data.next_post != null || status.data.needs_you > 0 || !!status.data.posting))
  const confirm = useConfirm()
  const [stopped, setStopped] = useState(false)
  // the video last open in Moments, kept for next time (5.0.2): the server opens it again where you left off
  const [lastReview, setLastReview] = useState<{ pid: string; live: boolean; clip?: number | undefined } | undefined>(() => {
    const r = getPref<{ pid: string; live: boolean } | null>('lastReview', null)
    return r && !r.live ? r : undefined
  })
  useEffect(() => {
    if (route.view === 'review' && route.pid) { setLastReview({ pid: route.pid, live: route.live, clip: route.clip }); setPref('lastReview', { pid: route.pid, live: route.live }) }
    setPref('lastHash', location.hash)
  }, [route])
  const busy = useRef(false)
  busy.current = !!status.data?.running
  const statusRef = useRef(status.data)
  statusRef.current = status.data

  /** Quit: asks first when something is running (it stops). The desktop window calls window.askQuit when
   *  it's closed while busy, and stays open until this answers. */
  const quit = useCallback(async (ask: boolean) => {
    // 5.11.0: posts scheduled: they can't go out while Clip Radar is closed
    const nx = statusRef.current?.next_post
    const posts = nx != null ? ` Posts are scheduled (the next at ${new Date(nx * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}): Clip Radar has to be open to post them. If you quit, missed ones move to free times when you open it again.` : ''
    if ((ask || posts) && !await confirm({ title: 'Quit Clip Radar?', ok: 'Quit', danger: true,
      body: ask ? `Something is still running (a download, render or live recording). It will be stopped. Renders that didn't finish start again next time you open Clip Radar.${posts}` : posts.trim() })) return
    await api(Ok, '/api/quit', {}).catch(() => {})
    setStopped(true)
  }, [confirm])
  // live clipping running when the window opens (or the page reloads) on nothing in particular: show it
  const opened = useRef(false)
  useEffect(() => {
    if (opened.current || !status.data) return
    opened.current = true
    if (status.data.live && (!location.hash || location.hash === '#' || location.hash === '#home')) location.hash = `#review/live/${status.data.live}`
  }, [status.data])
  useEffect(() => {
    const w = window as unknown as { askQuit?: () => Promise<void> }
    w.askQuit = () => quit(true)
    return () => { delete w.askQuit }
  }, [quit])

  useEffect(() => {
    const onHash = () => setRoute(routeFromHash())
    addEventListener('hashchange', onHash)
    return () => removeEventListener('hashchange', onHash)
  }, [])
  useEffect(() => {
    // browser mode quits after 20 idle minutes without this, so it runs even while hidden
    const t = setInterval(() => { fetch('/api/ping').catch(() => {}) }, 60_000)
    return () => clearInterval(t)
  }, [])

  const current = VIEWS.find(v => v.id === view) ?? VIEWS[0]
  // the video open in Review stays open (hidden) while you're on another screen: where you were, the tab,
  // the filter and undo come back with it, and Review in the menu goes back to it
  const reviewing = view === 'review' && route.pid ? { pid: route.pid, live: route.live, clip: route.clip } : lastReview
  const reviewHref = lastReview ? `#review/${lastReview.live ? 'live/' : ''}${lastReview.pid}${lastReview.clip === undefined ? '' : `/${lastReview.clip}`}` : '#review'
  if (stopped) return <div className="stopped" role="status">Clip Radar has stopped. You can close this window.</div>
  const rendering = queue.data?.active ?? 0, held = queue.data?.held ?? 0
  const linksNeeded = queue.data?.links_needed ?? 0
  const needsYou = status.data?.needs_you ?? 0                    // 5.11.0: scheduled posts that need you
  const badge = (id: ViewId) => (id === 'review' ? todo : id === 'exports' ? rendering : id === 'results' ? linksNeeded : id === 'schedule' ? needsYou : 0)
  return (
    <div className="app">
      {/* 5.35.0: no top bar: the logo heads the menu and Quit sits at its foot */}
      <nav className="rail" aria-label="Screens">
        <img className="brand" src="/ui/icon.svg" alt="Clip Radar" width="44" height="44" />
        {VIEWS.map(v => (
          <a key={v.id} href={v.id === 'review' ? reviewHref : `#${v.id}`} data-testid={`nav-${v.id}`} aria-current={v.id === view ? 'page' : undefined}
             className={[v.id === view && 'on', GROUP_STARTS.has(v.id) && 'gap'].filter(Boolean).join(' ')}>
            <NavIcon id={v.id} />
            <span>{v.label}</span>
            {badge(v.id) > 0 && <b className={`badge${v.id === 'schedule' ? ' err' : ''}`} data-testid={`badge-${v.id}`}
              aria-label={v.id === 'review' ? `${badge(v.id)} moments to go through` : v.id === 'results' ? `${badge(v.id)} links needed`
                : v.id === 'schedule' ? `${badge(v.id)} post${badge(v.id) === 1 ? ' needs' : 's need'} you`
                : [rendering > held && `${rendering - held} rendering`, held && `${held} waiting`].filter(Boolean).join(', ')}>{badge(v.id)}</b>}
          </a>
        ))}
        {/* from another device (server mode) Quit would stop Clip Radar on the PC: it's only offered there */}
        {!status.data?.remote && <div className="rail-foot">
          <button className="btn ghost sm" onClick={() => void quit(busy.current)} data-testid="quit">Quit</button></div>}
      </nav>
      <main className="main">
        <Suspense fallback={<div className="screen-loading" role="status" aria-label="Opening" />}>
        {current.id === 'home' ? <HomeView status={status.data} refreshStatus={status.refresh} queue={queue.data} />
          : current.id === 'review' && !route.pid ? <ReviewView pid={undefined} />
          : current.id === 'exports' ? <ExportsView />
          : current.id === 'schedule' ? <ScheduleView select={route.pid} />
          : current.id === 'results' ? <ResultsView select={route.pid} />
          : current.id === 'streamers' ? <StreamersView name={route.pid} />
          : current.id === 'history' ? <HistoryView />
          : current.id === 'compilations' ? <CompilationsView />
          : current.id === 'vod' ? <VodExportView />
          : current.id === 'segments' ? <SegmentsView open={route.pid} />
          : current.id === 'settings' ? <SettingsView status={status.data} refreshStatus={status.refresh} section={route.pid} /> : null}
        </Suspense>
        {reviewing && (
          <div className="keep-alive" hidden={current.id !== 'review'}>
            <ReviewView pid={reviewing.pid} live={reviewing.live} clip={reviewing.clip} active={current.id === 'review'} whisper={status.data?.whisper !== false} />
          </div>
        )}
      </main>
      <StatusBar status={status.data} error={status.error} queue={queue.data} />
    </div>
  )
}
