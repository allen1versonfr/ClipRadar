import { useState } from 'react'
import type { PerfPost, PerfResults } from '../../api/schemas'
import { fmtCount } from '../exports/postViews'
import { MILESTONES, SHORTS, bestViews, buildUp, logTicks, niceMax, postedAt, usualFor, whatWorked } from './results'

// 5.16.0: Results' charts. Two series at most (TikTok, YouTube Shorts): blue and orange, checked for colour-blind
// separation on the dark surface (dataviz validate_palette), and each also has its own mark shape (circle, square)
// and a legend, so platform never depends on colour alone.

const SERIES: Array<[string, string]> = [['tiktok', 'TikTok'], ['youtube', 'YouTube Shorts']]
type Tip = { x: number; y: number; lines: string[] } | null

function Legend({ platforms, usual = true }: { platforms: string[]; usual?: boolean }) {
  if (platforms.length < 2) return null
  return (
    <div className="rs-legend" aria-hidden="true">
      {SERIES.filter(([p]) => platforms.includes(p)).map(([p, l]) => <span key={p}><i className={`mk ${p}`} />{l}</span>)}
      {usual && <span><i className="mk usual" />your usual</span>}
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

const W = 480, H = 190, L = 40, R = 10, T = 10, B = 24

/** Every post's views by the day it went up, on a log scale (one viral post doesn't flatten the rest), with your usual
 *  on each platform dashed. Click a mark to open that post. */
export function ViewsByDay({ r, account, onPick }: { r: PerfResults; account: string; onPick: (key: string) => void }) {
  const [tip, setTip] = useState<Tip>(null)
  const pts = r.items.filter(p => bestViews(p) != null && p.posted_at)
  if (pts.length < 2) return null
  const t0 = Math.min(...pts.map(p => p.posted_at!)), t1 = Math.max(...pts.map(p => p.posted_at!))
  const span = Math.max(t1 - t0, 86400)
  const ticks = logTicks(Math.max(...pts.map(p => bestViews(p)!)))
  const top = Math.log10(ticks.at(-1)!)
  const x = (t: number) => L + ((t - t0) / span) * (W - L - R)
  const y = (v: number) => T + (1 - Math.log10(Math.max(v, 1)) / top) * (H - T - B)
  const plats = SERIES.map(([p]) => p).filter(p => pts.some(q => q.platform === p))
  const days = [t0, t0 + span / 2, t0 + span]
  const show = (p: PerfPost, cx: number, cy: number) => setTip({
    x: (cx / W) * 100, y: (cy / H) * 100,
    lines: [p.title || 'A post', `${SHORTS[p.platform]} · ${fmtCount(bestViews(p)!)} views${p.v7 != null ? (p.old ? ' (older post)' : ' at 7 days') : ' so far'}`, postedAt(p.posted_at)],
  })
  return (
    <figure className="rs-fig rs-wide" data-testid="results-by-day">
      <figcaption><h2>Views by the day they went up</h2><Legend platforms={plats} /></figcaption>
      <div className="rs-plot">
        <svg className="rs-chart" viewBox={`0 0 ${W} ${H}`} role="img" onMouseLeave={() => setTip(null)}
             aria-label={`${pts.length} posts' views by the day they went up, on a log scale, from ${postedAt(t0)} to ${postedAt(t1)}.`}>
          {ticks.map(v => (
            <g key={v}><line className={v === 1 ? 'base' : 'grid'} x1={L} x2={W - R} y1={y(v)} y2={y(v)} />
              <text x={L - 6} y={y(v) + 3} textAnchor="end">{fmtCount(v)}</text></g>
          ))}
          {days.map((t, i) => <text key={i} x={x(t)} y={H - 8} textAnchor={(['start', 'middle', 'end'] as const)[i]}>
            {new Date(t * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}</text>)}
          {plats.map(p => {
            const u = usualFor(r, p, account)
            return u?.views != null ? <line key={p} className={`usual ${p}`} x1={L} x2={W - R} y1={y(u.views)} y2={y(u.views)} /> : null
          })}
          {pts.map(p => {
            const cx = x(p.posted_at!), cy = y(bestViews(p)!)
            return (
              <g key={p.key} className="hit" onMouseEnter={() => show(p, cx, cy)} onClick={() => onPick(p.key)}>
                <circle cx={cx} cy={cy} r={11} className="target" />
                <Mark p={p.platform} x={cx} y={cy} />
              </g>
            )
          })}
        </svg>
        <Hover tip={tip} />
      </div>
      <p className="fine">Log scale: each line up is ten times the views. Posts still in their first week show their views so far.</p>
    </figure>
  )
}

/** How views build up over a post's first week: the middle of your posts at each check, per platform. */
export function BuildUp({ items }: { items: PerfPost[] }) {
  const [tip, setTip] = useState<Tip>(null)
  const series = buildUp(items)
  if (!series.some(s => s.pts.length >= 2)) return null
  const w = 300, h = 170, l = 40, r = 64, t = 12, b = 24
  const X = MILESTONES.map((_, i) => l + (i / 3) * (w - l - r))
  const top = niceMax(Math.max(10, ...series.flatMap(s => s.pts.map(p => p.views))) * 1.05)
  const y = (v: number) => t + (1 - v / top) * (h - t - b)
  const xi = (m: string) => X[MILESTONES.findIndex(([k]) => k === m)]!
  return (
    <figure className="rs-fig" data-testid="results-build-up">
      <figcaption><h2>How views build up</h2><Legend platforms={series.map(s => s.platform)} usual={false} /></figcaption>
      <div className="rs-plot">
        <svg className="rs-chart" viewBox={`0 0 ${w} ${h}`} role="img" onMouseLeave={() => setTip(null)}
             aria-label={series.map(s => `${SHORTS[s.platform]}: ${s.pts.map(p => `${fmtCount(Math.round(p.views))} after ${MILESTONES.find(([k]) => k === p.m)![1]}`).join(', ')}`).join('. ')}>
          {[0, top / 2, top].map((g, i) => (
            <g key={i}><line className={i ? 'grid' : 'base'} x1={l} x2={w - r} y1={y(g)} y2={y(g)} />
              <text x={l - 6} y={y(g) + 3} textAnchor="end">{fmtCount(Math.round(g))}</text></g>
          ))}
          {MILESTONES.map(([m, words], i) => <text key={m} x={X[i]} y={h - 8} textAnchor="middle">{words}</text>)}
          {series.map(s => {
            const last = s.pts.at(-1)!
            return (
              <g key={s.platform}>
                {s.pts.length > 1 && <polyline className={`ln ${s.platform}`} points={s.pts.map(p => `${xi(p.m)},${y(p.views)}`).join(' ')} />}
                {s.pts.map(p => (
                  <g key={p.m} className="hit" onMouseEnter={() => setTip({ x: (xi(p.m) / w) * 100, y: (y(p.views) / h) * 100,
                    lines: [SHORTS[s.platform]!, `${fmtCount(Math.round(p.views))} views after ${MILESTONES.find(([k]) => k === p.m)![1]}`, `middle of ${p.n} posts`] })}>
                    <circle cx={xi(p.m)} cy={y(p.views)} r={11} className="target" />
                    <Mark p={s.platform} x={xi(p.m)} y={y(p.views)} r={4} />
                  </g>
                ))}
                <text className="lbl" x={xi(last.m) + 8} y={y(last.views) + 3}>{fmtCount(Math.round(last.views))}</text>
              </g>
            )
          })}
        </svg>
        <Hover tip={tip} />
      </div>
    </figure>
  )
}

/** What did better: the middle "better than N%" by title, length and what the moment had. 50% is an ordinary post. */
export function WhatWorked({ items }: { items: PerfPost[] }) {
  const rows = whatWorked(items)
  if (!rows.length) return null
  const early = rows.some(r => r.early)
  return (
    <figure className="rs-fig" data-testid="results-what-worked">
      <figcaption><h2>What did better</h2></figcaption>
      <ul className="rs-bars">
        {rows.map(r => (
          <li key={r.label} title={`${r.n} posts; the middle one did better than ${r.pct}% of your posts before it`}>
            <span className="lab">{r.label}<span className="t2"> · {r.n}</span></span>
            <span className="bar" aria-hidden="true"><b style={{ width: `${Math.max(2, r.pct)}%` }} /><u /></span>
            <span className="tnum">{r.pct}%</span>
          </li>
        ))}
      </ul>
      <p className="fine">The middle post of each group, against your usual. The line is 50%, an ordinary post for you.
        {early ? ' Some are early reads (at 1 or 3 days) that firm up once their week is done.' : ''}</p>
    </figure>
  )
}
