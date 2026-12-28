import { useLayoutEffect, useRef, useState } from 'react'
import type { PerfDay, PerfPost, PerfResults } from '../../api/schemas'
import { fmtCount } from '../exports/postViews'
import { MILESTONES, SHORTS, bestViews, buildUp, dateTicks, isVideo, leadText, niceTicks, periods, postedAt, usualFor, viewsCap, whatWorked } from './results'

// Results' charts. Two series at most (TikTok, YouTube Shorts): blue and orange, checked for colour-blind separation on
// the dark surface (dataviz validate_palette, 5.16.0), and each also has its own mark shape (circle, square) and a
// legend, so platform never depends on colour alone.
// 5.20.0: drawn at the size they're shown (they were a fixed drawing stretched to the panel, so their text was huge in
// a wide window and tiny in a narrow one), on an ordinary scale instead of a log one, with more dates along the bottom
// and the usual lines named where they end.

const SERIES: Array<[string, string]> = [['tiktok', 'TikTok'], ['youtube', 'YouTube Shorts']]
type Tip = { x: number; y: number; lines: string[] } | null

/** The width a chart has on screen, in pixels (480 where nothing is laid out, as in tests). */
function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(0)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const set = () => setW(el.clientWidth)
    set()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(set)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return [ref, Math.max(260, w || 480)]
}

function Legend({ platforms, usual = true }: { platforms: string[]; usual?: boolean }) {
  if (platforms.length < 2 && !usual) return null
  return (
    <div className="rs-legend" aria-hidden="true">
      {platforms.length > 1 && SERIES.filter(([p]) => platforms.includes(p)).map(([p, l]) => <span key={p}><i className={`mk ${p}`} />{l}</span>)}
      {usual && <span><i className="mk usual" />your usual (middle)</span>}
      {usual && <span><i className="mk band" />middle half of your posts</span>}
    </div>
  )
}

function Mark({ p, x, y, r = 4.5 }: { p: string; x: number; y: number; r?: number }) {
  return p === 'youtube'
    ? <rect className={`pt ${p}`} x={x - r} y={y - r} width={r * 2} height={r * 2} rx={1.5} />
    : <circle className={`pt ${p}`} cx={x} cy={y} r={r} />
}

function Hover({ tip }: { tip: Tip }) {
  if (!tip) return null
  return (
    <div className="rs-tip" role="presentation" style={{ left: `${tip.x}%`, top: `${tip.y}%` }}>
      {tip.lines.map((l, i) => <div key={i} className={i ? '' : 't1'}>{l}</div>)}
    </div>
  )
}

/** A bar's outline with its top corners rounded (its data end), the bottom square on the baseline. */
function barPath(x: number, y: number, w: number, h: number, r = 4) {
  const rr = Math.min(r, w / 2, h)
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`
}

const DAY = (t: number) => new Date(t * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

const dayShort = (day: string) => new Date(`${day}T00:00:00`).toLocaleDateString('en-US', { month: 'numeric', day: 'numeric' })

export function DailyActivity({ days, through, onThrough }: {
  days: PerfDay[]; through: string; onThrough: (day: string) => void
}) {
  const [ref, W] = useWidth()
  const [tip, setTip] = useState<Tip>(null)
  if (!days.length) return null
  const hasReports = days.some(d => d.reported.length)
  const H = 204, L = 44, R = 43, T = 26, B = 23
  const step = (W - L - R) / days.length
  const tickStep = Math.max(1, Math.ceil(46 / step))
  const viewTicks = niceTicks(Math.max(...days.map(d => d.views ?? 0)))
  const postTop = Math.max(1, Math.ceil(Math.max(...days.map(d => d.posts)) / 4) * 4)
  const y = (v: number, max: number) => H - B - (v / max) * (H - T - B)
  const x = (i: number) => L + (i + 0.5) * step
  const viewY = (v: number) => y(v, viewTicks.at(-1)!)
  const points = days.flatMap((d, i) => d.views == null ? [] :
    [`${days[i - 1]?.views != null ? 'L' : 'M'}${x(i)},${viewY(d.views)}`]).join(' ')
  return (
    <figure className="rs-fig rs-wide" data-testid="results-daily-activity">
      <figcaption>
        <h2>Posts and views by day</h2>
        <div className="row wrap">
          <label>Show 30 days ending <input className="input" type="date" value={through} onChange={e => onThrough(e.target.value)} /></label>
          {through && <button className="btn sm" onClick={() => onThrough('')}>Back to today</button>}
        </div>
      </figcaption>
      <div className="rs-plot" ref={ref}>
        <svg className="rs-chart" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img"
             aria-label="Daily views as a line on the left scale, and posts published as bars on the right scale."
             onMouseLeave={() => setTip(null)}>
          <text x={L} y={13}>{hasReports ? 'Views' : 'Est. views'}</text>
          <text x={W - R} y={13} textAnchor="end">Posts</text>
          {viewTicks.map(v => <g key={v}>
            <line className={v ? 'grid' : 'base'} x1={L} x2={W - R} y1={viewY(v)} y2={viewY(v)} />
            <text x={L - 6} y={viewY(v) + 4} textAnchor="end">{fmtCount(v)}</text>
          </g>)}
          {(postTop === 1 ? [0, 1] : [0, postTop / 4, postTop / 2, postTop * 0.75, postTop]).map(v =>
            <text key={v} x={W - R + 6} y={y(v, postTop) + 4}>{v}</text>)}
          {days.map((d, i) => d.posts > 0 && <rect key={d.day} className="daily-post-bar"
            x={x(i) - step * 0.34} width={step * 0.68} y={y(d.posts, postTop)} height={H - B - y(d.posts, postTop)} />)}
          <path className="line" d={points} />
          {days.map((d, i) => <g key={d.day}>
            {d.views != null && <circle className="dot" cx={x(i)} cy={viewY(d.views)} r={2.8} />}
            {i % tickStep === 0 && <text x={x(i)} y={H - 7} textAnchor="middle">{dayShort(d.day)}</text>}
            <rect className="target" x={L + i * step} y={T} width={step} height={H - T - B}
                  onMouseEnter={() => setTip({ x: 100 * x(i) / W, y: 12, lines: [
                    dayShort(d.day), `${d.posts} published`, d.views == null ? 'No view readings cover this day'
                      : `${d.sampled ? '~' : ''}${fmtCount(d.views)} views${d.reported.length ? ' · includes Studio data' : ''}${d.sampled ? ` · ${d.sampled} measured posts` : ''}`,
                  ] })} />
          </g>)}
        </svg>
        <Hover tip={tip} />
      </div>
      <p className="fine">Studio totals replace estimates for the covered account and date. Other counts are estimated from public readings. Gaps mean there is no data for the day.</p>
      <details>
        <summary>Daily numbers and coverage</summary>
        <div className="table-scroll"><table className="ex-table">
          <thead><tr><th>Date</th><th>Posts published</th><th>Views</th><th>TikTok</th><th>YouTube</th><th>Posts measured</th></tr></thead>
          <tbody>{[...days].reverse().map(d => <tr key={d.day}>
            <th scope="row">{dayShort(d.day)}</th><td>{d.posts}</td><td>{d.views?.toLocaleString() ?? 'No data'}</td>
            <td>{dailyPlatform(d, 'tiktok')}</td>
            <td>{dailyPlatform(d, 'youtube')}</td><td>{d.sampled}</td>
          </tr>)}</tbody>
        </table></div>
      </details>
    </figure>
  )
}

function dailyPlatform(day: PerfDay, platform: 'tiktok' | 'youtube') {
  const estimated = day[`${platform}_sampled`] > 0
  const studio = day.reported.includes(platform)
  if (!studio && !estimated) return 'No data'
  return `${day[platform].toLocaleString()}${studio ? (estimated ? ' (Studio + est.)' : ' (Studio)') : ''}`
}

/** Every post's views by the day it went up, on an ordinary scale. A post far above the rest (a viral one) sits on the
 *  top line with its count, so it doesn't flatten everything else. Your usual on each platform is dashed (5.26.0: in a shaded band, the middle half of your posts) and named at
 *  its end. Click a mark to open that post. */
export function ViewsByDay({ r, account, onPick }: { r: PerfResults; account: string; onPick: (key: string) => void }) {
  const [tip, setTip] = useState<Tip>(null)
  const [ref, W] = useWidth()
  const pts = r.items.filter(p => bestViews(p) != null && p.posted_at)
  if (pts.length < 2) return null
  const H = 250, L = 46, R = 92, T = 16, B = 26
  const t0 = Math.min(...pts.map(p => p.posted_at!)), t1 = Math.max(...pts.map(p => p.posted_at!))
  const span = Math.max(t1 - t0, 86400)
  const plats = SERIES.map(([p]) => p).filter(p => pts.some(q => q.platform === p))
  const usual = plats.map(p => { const u = usualFor(r, p, account); return { p, v: u?.views ?? null, lo: u?.low ?? null, hi: u?.high ?? null } })
  const cap = viewsCap(pts.map(p => bestViews(p)!), usual.map(u => u.v ?? 0))
  const ticks = niceTicks(cap.top)
  const top = ticks.at(-1)!
  const x = (t: number) => L + ((t - t0) / span) * (W - L - R)
  const y = (v: number) => T + (1 - Math.min(v, top) / top) * (H - T - B)
  const show = (p: PerfPost, cx: number, cy: number) => setTip({
    x: (cx / W) * 100, y: (cy / H) * 100,
    lines: [p.title || 'A post', `${isVideo(p) ? 'YouTube video' : SHORTS[p.platform]} · ${fmtCount(bestViews(p)!)} views${p.v7 != null ? (p.old ? ' (older post)' : ' after 7 days') : ' so far'}`,
      postedAt(p.posted_at), 'Click to see this post'],
  })
  // the usual lines' names, kept apart when the two are close
  const labels = usual.filter(u => u.v != null).map(u => ({ ...u, ly: y(u.v!) }))
  if (labels.length === 2 && Math.abs(labels[0]!.ly - labels[1]!.ly) < 14) {
    const [a, b] = labels[0]!.ly <= labels[1]!.ly ? [labels[0]!, labels[1]!] : [labels[1]!, labels[0]!]
    const mid = (a.ly + b.ly) / 2
    a.ly = mid - 7; b.ly = mid + 7
  }
  return (
    <figure className="rs-fig rs-wide" data-testid="results-by-day">
      <figcaption><h2>Views on each post</h2><Legend platforms={plats} usual={labels.length > 0} /></figcaption>
      <div className="rs-plot" ref={ref}>
        <svg className="rs-chart" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" onMouseLeave={() => setTip(null)}
             aria-label={`${pts.length} posts' views by the day they went up, from ${postedAt(t0)} to ${postedAt(t1)}.`}>
          {ticks.map(v => (
            <g key={v}><line className={v === 0 ? 'base' : 'grid'} x1={L} x2={W - R} y1={y(v)} y2={y(v)} />
              <text x={L - 8} y={y(v) + 4} textAnchor="end">{fmtCount(v)}</text></g>
          ))}
          {dateTicks(t0, t0 + span, Math.max(2, Math.floor((W - L - R) / 90))).map(t =>
            <text key={t} x={x(t)} y={H - 6} textAnchor="middle">{DAY(t)}</text>)}
          {labels.map(u => u.lo != null && u.hi != null && u.hi > u.lo && (
            <rect key={`b${u.p}`} className={`band ${u.p}`} x={L} width={W - L - R} y={y(u.hi)} height={y(u.lo) - y(u.hi)} />
          ))}
          {labels.map(u => (
            <g key={u.p}>
              <line className={`usual ${u.p}`} x1={L} x2={W - R} y1={y(u.v!)} y2={y(u.v!)} />
              <text className="ulbl" x={W - R + 6} y={u.ly + 4}>{plats.length > 1 ? (u.p === 'tiktok' ? 'TikTok' : 'YouTube') : 'Usual'} {fmtCount(u.v!)}</text>
            </g>
          ))}
          {pts.map(p => {
            const v = bestViews(p)!, over = v > top
            const cx = x(p.posted_at!), cy = y(v)
            return (
              <g key={p.key} className="hit" onMouseEnter={() => show(p, cx, cy)} onClick={() => onPick(p.key)} data-over={over || undefined}>
                <circle cx={cx} cy={cy} r={11} className="target" />
                <Mark p={p.platform} x={cx} y={cy} />
                {over && <text className="lbl" x={cx} y={cy - 9} textAnchor="middle">▲ {fmtCount(v)}</text>}
              </g>
            )
          })}
        </svg>
        <Hover tip={tip} />
      </div>
      <p className="fine">Each mark is a post, on the day it went up: its views after 7 days, or so far for a newer one.
        {cap.capped ? ' A post far above the rest sits on the top line, with its count.' : ''} Click one to see it.</p>
    </figure>
  )
}

/** 5.20.0: the views your posts got, by the week (or month) they went up, TikTok and YouTube Shorts stacked. */
export function ViewsByPeriod({ items }: { items: PerfPost[] }) {
  const [tip, setTip] = useState<Tip>(null)
  const [ref, W] = useWidth()
  const per = periods(items)
  if (per.rows.length < 2) return null
  const H = 220, L = 46, R = 10, T = 12, B = 26
  const ticks = niceTicks(Math.max(...per.rows.map(r => r.tiktok + r.youtube)))
  const top = ticks.at(-1)!
  const y = (v: number) => T + (1 - v / top) * (H - T - B)
  const slot = (W - L - R) / per.rows.length
  const bw = Math.max(3, Math.min(36, slot - 2))
  const every = Math.max(1, Math.ceil(per.rows.length / Math.max(2, Math.floor((W - L - R) / 70))))
  const plats = SERIES.map(([p]) => p).filter(p => per.rows.some(r => (r as unknown as Record<string, number>)[p]! > 0))
  const word = per.unit === 'week' ? 'Week of' : ''
  return (
    <figure className="rs-fig rs-wide" data-testid="results-by-period">
      <figcaption><h2>Views each {per.unit}</h2><Legend platforms={plats} usual={false} /></figcaption>
      <div className="rs-plot" ref={ref}>
        <svg className="rs-chart" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" onMouseLeave={() => setTip(null)}
             aria-label={`Views on the posts that went up each ${per.unit}: ${per.rows.map(r => `${r.label} ${fmtCount(r.tiktok + r.youtube)}`).join(', ')}.`}>
          {ticks.map(v => (
            <g key={v}><line className={v === 0 ? 'base' : 'grid'} x1={L} x2={W - R} y1={y(v)} y2={y(v)} />
              <text x={L - 8} y={y(v) + 4} textAnchor="end">{fmtCount(v)}</text></g>
          ))}
          {per.rows.map((r, i) => {
            const bx = L + i * slot + (slot - bw) / 2
            const tt = r.tiktok, yt = r.youtube
            const yTT = y(tt), yAll = y(tt + yt)
            const gap = tt > 0 && yt > 0 ? 2 : 0
            return (
              <g key={r.start} className="hit" data-testid="results-period-bar"
                 onMouseEnter={() => setTip({ x: ((bx + bw / 2) / W) * 100, y: (yAll / H) * 100, lines: [
                   `${word ? `${word} ` : ''}${r.label}${r.partial ? ' (so far)' : ''}`,
                   `${fmtCount(tt + yt)} views on ${r.posts} ${r.posts === 1 ? 'post' : 'posts'}`,
                   ...(plats.length > 1 ? [`TikTok ${fmtCount(tt)} · YouTube ${fmtCount(yt)}`] : [])] })}>
                <rect className="target" x={L + i * slot} y={T} width={slot} height={H - T - B} />
                {tt > 0 && <path className="bar tiktok" d={barPath(bx, yTT, bw, y(0) - yTT, yt > 0 ? 0 : 4)} />}
                {yt > 0 && <path className="bar youtube" d={barPath(bx, yAll, bw, Math.max(0, yTT - yAll - gap), 4)} />}
                {i % every === 0 && <text x={bx + bw / 2} y={H - 6} textAnchor="middle">{r.label}</text>}
              </g>
            )
          })}
        </svg>
        <Hover tip={tip} />
      </div>
      <p className="fine">All the views of the posts that went up each {per.unit}{per.rows.at(-1)?.partial ? `; this ${per.unit} is still going` : ''}. Point at a bar for its numbers.</p>
    </figure>
  )
}

/** How views build up over a post's first week: the middle of your posts at each check, per platform. */
export function BuildUp({ items }: { items: PerfPost[] }) {
  const [tip, setTip] = useState<Tip>(null)
  const [ref, w] = useWidth()
  const series = buildUp(items)
  if (!series.some(s => s.pts.length >= 2)) return null
  const h = 220, l = 46, r = 110, t = 14, b = 26
  const X = MILESTONES.map((_, i) => l + (i / 3) * (w - l - r))
  const ticks = niceTicks(Math.max(10, ...series.flatMap(s => s.pts.map(p => p.views))))
  const top = ticks.at(-1)!
  const y = (v: number) => t + (1 - v / top) * (h - t - b)
  const xi = (m: string) => X[MILESTONES.findIndex(([k]) => k === m)]!
  const ends = series.map(s => ({ p: s.platform, ly: y(s.pts.at(-1)!.views) }))
  if (ends.length === 2 && Math.abs(ends[0]!.ly - ends[1]!.ly) < 16) {
    const [a, c] = ends[0]!.ly <= ends[1]!.ly ? [ends[0]!, ends[1]!] : [ends[1]!, ends[0]!]
    const mid = (a.ly + c.ly) / 2
    a.ly = mid - 8; c.ly = mid + 8
  }
  return (
    <figure className="rs-fig" data-testid="results-build-up">
      <figcaption><h2>How views build up</h2><Legend platforms={series.map(s => s.platform)} usual={false} /></figcaption>
      <div className="rs-plot" ref={ref}>
        <svg className="rs-chart" width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" onMouseLeave={() => setTip(null)}
             aria-label={series.map(s => `${SHORTS[s.platform]}: ${s.pts.map(p => `${fmtCount(Math.round(p.views))} after ${MILESTONES.find(([k]) => k === p.m)![1]}`).join(', ')}`).join('. ')}>
          {ticks.map(g => (
            <g key={g}><line className={g ? 'grid' : 'base'} x1={l} x2={w - r} y1={y(g)} y2={y(g)} />
              <text x={l - 8} y={y(g) + 4} textAnchor="end">{fmtCount(g)}</text></g>
          ))}
          {MILESTONES.map(([m, words], i) => <text key={m} x={X[i]} y={h - 6} textAnchor="middle">{words}</text>)}
          {series.map(s => {
            const last = s.pts.at(-1)!
            const ly = ends.find(e => e.p === s.platform)!.ly
            return (
              <g key={s.platform}>
                {s.pts.length > 1 && <polyline className={`ln ${s.platform}`} points={s.pts.map(p => `${xi(p.m)},${y(p.views)}`).join(' ')} />}
                {s.pts.map(p => (
                  <g key={p.m} className="hit" onMouseEnter={() => setTip({ x: (xi(p.m) / w) * 100, y: (y(p.views) / h) * 100,
                    lines: [SHORTS[s.platform]!, `${fmtCount(Math.round(p.views))} views after ${MILESTONES.find(([k]) => k === p.m)![1]}`, `the middle of ${p.n} posts`] })}>
                    <circle cx={xi(p.m)} cy={y(p.views)} r={11} className="target" />
                    <Mark p={s.platform} x={xi(p.m)} y={y(p.views)} r={4} />
                  </g>
                ))}
                <text className="lbl" x={xi(last.m) + 10} y={ly + 4}>{series.length > 1 ? `${s.platform === 'tiktok' ? 'TikTok' : 'YouTube'} ` : ''}{fmtCount(Math.round(last.views))}</text>
              </g>
            )
          })}
        </svg>
        <Hover tip={tip} />
      </div>
      <p className="fine">A typical post's views after 1 hour, 1 day, 3 days and a week (the middle of your posts at each).</p>
    </figure>
  )
}

/** What did better: the middle "better than N%" by title, length and what the moment had, drawn either side of an
 *  ordinary post (50%): to the right did better than usual, to the left worse. */
export function WhatWorked({ items }: { items: PerfPost[] }) {
  const rows = whatWorked(items)
  if (!rows.length) {
    const summaries = MILESTONES.flatMap(([milestone, label]) => {
      const byPlatform = new Map<string, number[]>()
      for (const post of items) {
        const views = post.snaps.find(s => s.m === milestone)?.views
        if (views == null) continue
        const name = isVideo(post) ? 'YouTube videos' : (SHORTS[post.platform] ?? post.platform)
        const group = byPlatform.get(name) ?? []
        group.push(views)
        byPlatform.set(name, group)
      }
      return [...byPlatform].map(([name, counts]) => {
        counts.sort((a, b) => a - b)
        const mid = Math.floor(counts.length / 2)
        const median = counts.length % 2 ? counts[mid]! : Math.round((counts[mid - 1]! + counts[mid]!) / 2)
        return { name, label, n: counts.length, median, top: counts.at(-1)! }
      })
    })
    return (
      <figure className="rs-fig" data-testid="results-milestone-summary">
        <figcaption><h2>Views by time since posting</h2></figcaption>
        {summaries.length ? <table className="ex-table">
          <thead><tr><th>Platform</th><th>Post age</th><th>Posts measured</th><th>Median views</th><th>Highest views</th></tr></thead>
          <tbody>{summaries.map(row => <tr key={`${row.name}-${row.label}`}>
            <td>{row.name}</td><td>{row.label}</td><td>{row.n}</td><td>{fmtCount(row.median)}</td><td>{fmtCount(row.top)}</td>
          </tr>)}</tbody>
        </table> : <p className="fine">Results will show comparable view counts once the first readings arrive.</p>}
      </figure>
    )
  }
  const early = rows.some(r => r.early)
  const sorted = [...rows].sort((a, b) => b.pct - a.pct)
  // the bars are scaled so the furthest from usual reaches the end (they were drawn out of ±50 points, so short)
  const reach = Math.max(10, Math.ceil(Math.max(...rows.map(r => Math.abs(r.pct - 50))) / 10) * 10)
  const best = sorted[0]!
  return (
    <figure className="rs-fig" data-testid="results-what-worked">
      <figcaption><h2>What did better</h2></figcaption>
      {best.pct > 55 && <p className="rs-lead" data-testid="results-best">Best so far: <b>{leadText(best.label)}</b>. The middle one of those beat {best.pct}% of your posts.</p>}
      <div className="rs-div-head" aria-hidden="true"><span /><span className="ends"><span>← Worse than usual</span><span>Better →</span></span><span /></div>
      <ul className="rs-bars">
        {sorted.map(r => {
          const d = r.pct - 50
          return (
            <li key={r.label} title={`${r.n} posts; the middle one did better than ${r.pct}% of your posts before it`}>
              <span className="lab">{r.label}<span className="t2"> · {r.n} posts</span></span>
              <span className="bar div" aria-hidden="true">
                <b className={d >= 0 ? 'up' : 'down'} style={d >= 0 ? { left: '50%', width: `${Math.max(0.5, (d / reach) * 50)}%` } : { right: '50%', width: `${Math.max(0.5, (-d / reach) * 50)}%` }} /><u /></span>
              <span className="tnum">{r.pct}%</span>
            </li>
          )
        })}
      </ul>
      <p className="fine">The middle post of each group: the % of your posts it beat. 50% is an ordinary post for you.
        {early ? ' Some are early reads (at 1 hour, 1 day, or 3 days) that firm up once their week is done.' : ''}</p>
    </figure>
  )
}
