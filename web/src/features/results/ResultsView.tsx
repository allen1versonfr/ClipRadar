import { useDeferredValue, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api } from '../../api/client'
import { Ok, PerfChecked, PerfResults, Performance, type PerfEstimateScore, type PerfNeeded, type PerfPost, type StudioFigures } from '../../api/schemas'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import { useConfirm } from '../../components/Confirm'
import { useToast } from '../../components/Toasts'
import { usePoll } from '../../hooks/usePoll'
import { getPref, setPref } from '../../prefs'
import { fmtCount } from '../exports/postViews'
import { openUrl } from '../settings/openUrl'
import { BuildUp, DailyActivity, ViewsByDay, ViewsByPeriod, WhatWorked } from './Charts'
import { OldShorts } from './OldShorts'
import { StudioReportImport } from './StudioReportImport'
import { BestTimesPanel, WhatsWorking, rankingTile, rankingTip } from './Learned'
import { estimateLines, headingFor, range, READINGS, scoreLine, bestFirst, beforeLine, groupViews, inSpan, isVideo, MILESTONES, SHORTS, SITE, SPANS, TAKEDOWN_WHY, against, takedownLine, atWords, bandWord, basis, chartLabel, dayLabel, dayOf, daysLine, etaText, groupPosts, niceMax, usualLabelAt, pausedLine, postedAt, postsPerDay, searchNote, shortDay, spanBefore, spanWords, studioResult, tooShort, summary, usualFor, usualLine, usualRange, videosResult, viewTotals, VIEW_SPANS, whyExtra, whyNeeded, type PostGroup } from './results'
import { fill } from '../../format'

type UsualRow = PerfResults['usual'][number]
const err = (e: unknown) => (e instanceof Error ? e.message : String(e))
const PLATFORMS: Array<[string, string]> = [['', 'Both'], ['tiktok', 'TikTok'], ['youtube', 'YouTube Shorts']]
const PERIODS: Array<[string, string]> = [['30', 'Last 30 days'], ['90', 'Last 90 days'], ['365', 'Last year'], ['0', 'Everything']]
const needKey = (n: PerfNeeded) => `need:${n.item}:${n.platform}`
const STUDIO: Record<string, string> = { tiktok: 'TikTok Studio', youtube: 'YouTube Studio' }

/** Results (5.10.0, docs/plans/learning-from-views.md phase 2): how your posted clips did on TikTok and YouTube
 *  Shorts, each against your own usual, and the posts whose link Clip Radar still needs. */
export function ResultsView({ select }: { select?: string | undefined }) {
  const toast = useToast()
  const confirm = useConfirm()
  const [platform, setPlatform] = useState(() => getPref<string>('resultsPlatform', ''))
  const [account, setAccount] = useState('')
  // 5.20.0: everything by default (it was the last 90 days, which left your older posts from Studio out of sight).
  // 6.25.0: for the charts and What's working only; the number at the top and the list have their own (viewSpan)
  const [days, setDays] = useState(() => getPref<string>('resultsDays', '0'))
  // 5.26.0: which of your posts your usual is from (a month unless picked)
  const [span, setSpan] = useState(() => getPref<string>('resultsSpan', '30'))
  // 5.32.0: which posts Total views and Views a day on average add up (worked out here: it doesn't ask the server again)
  const [viewSpan, setViewSpan] = useState(() => getPref<string>('resultsViewSpan', '30'))
  const [through, setThrough] = useState('')
  const [order, setOrder] = useState(() => getPref<string>('resultsOrder', 'best'))
  const q = `platform=${platform}&account=${encodeURIComponent(account)}&days=0&patterns=${days}&span=${span}${through ? `&through=${through}` : ''}`
  const poll = usePoll(() => api(PerfResults, `/api/performance/results?${q}`), 30_000)
  const [sel, setSel] = useState<string | undefined>(select)
  useEffect(() => { void poll.refresh() }, [q])            // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (select) setSel(select) }, [select])
  const r = poll.data
  // 6.6.6: the filters stay as you set them. Switching to the report's account, platform and last day hid every other
  // account's posts (all of YouTube after a TikTok report), which looked like the import had deleted them.
  function reportImported() {
    void poll.refresh()
  }
  const groups = useMemo(() => groupPosts(r?.items ?? []), [r?.items])
  const setSpanTo = (v: string) => { setViewSpan(v); setPref('resultsViewSpan', v) }
  // 5.16.0: while Find links in Studio is going, its step and result are shown as they come
  const finding = Object.values(r?.studio ?? {}).some(x => x.running)
  useEffect(() => {
    if (!finding) return
    const t = setInterval(() => void poll.refresh(), 2000)
    return () => clearInterval(t)
  }, [finding])                                            // eslint-disable-line react-hooks/exhaustive-deps
  async function findInStudio(platform: string, videos = false) {
    try {
      await api(Ok, '/api/performance/studio', videos ? { platform, videos } : { platform })
    } catch (e) {
      toast(err(e), 'err')
    }
    await poll.refresh()
  }

  // 5.46.0: tick several posts to stop tracking them together
  const [ticked, setTicked] = useState<Set<string>>(() => new Set())
  const tick = (keys: string[], on: boolean) => setTicked(cur => { const n = new Set(cur); keys.forEach(k => on ? n.add(k) : n.delete(k)); return n })
  async function stopTicked() {
    const keys = [...ticked]
    if (!await confirm({ title: `Stop tracking ${keys.length} post${keys.length === 1 ? '' : 's'}?`, ok: 'Stop tracking',
      body: 'Clip Radar stops checking them and leaves them out of what it learns. Their numbers so far stay until you forget the account.' })) return
    for (const key of keys) {
      try { await api(Ok, '/api/performance/stop', { key }) } catch (e) { toast(err(e), 'err') }
    }
    toast(`Stopped tracking ${keys.length} post${keys.length === 1 ? '' : 's'}.`)
    setTicked(new Set())
    await poll.refresh()
  }

  function pick(key: string) {
    setSel(key)
    if (!key.startsWith('need:')) history.replaceState(null, '', `#results/${key}`)
  }
  async function act(path: string, body: unknown, done?: string) {
    try {
      await api(path === '/api/performance/check' ? PerfChecked : path === '/api/performance/settings' ? Performance : Ok, path, body)
      if (done) toast(done)
    } catch (e) {
      toast(err(e), 'err')
    }
    await poll.refresh()
  }

  const head = (
    <header className="view-head">
      <h1 id="res-title">Results</h1>
      {r && <span className="muted" data-testid="results-summary">{summary(r)}</span>}
      {r && r.accounts.length > 1 && (
        <label className="ex-source">Account
          <select className="input" value={account} onChange={e => setAccount(e.target.value)} data-testid="results-account">
            <option value="">All accounts</option>
            {r.accounts.map(a => <option key={a.key} value={a.key}>{a.name} ({SITE[a.platform] ?? a.platform})</option>)}
          </select>
        </label>
      )}
      <Seg label="Platform" value={platform} options={PLATFORMS} onChange={v => { setPlatform(v); setPref('resultsPlatform', v) }} />
      <span className="grow" />
      {r?.enabled && (
        <Tip text="Reads the numbers for posts that are due a check now, instead of waiting. Posts checked in the last 15 minutes are skipped, so it can't flood TikTok or YouTube with requests.">
          <button className="btn ghost" onClick={() => void act('/api/performance/check', {}, 'Checking now.')} data-testid="results-check">Check now</button>
        </Tip>
      )}
    </header>
  )

  if (poll.error && !r) return <section className="results" aria-labelledby="res-title">{head}<p className="banner err" role="alert">{poll.error}</p></section>
  if (!r) return <section className="results" aria-labelledby="res-title">{head}<p className="muted pad">Loading…</p></section>
  if (!r.enabled) {
    return (
      <section className="results" aria-labelledby="res-title">{head}
        <div className="empty rs-empty" data-testid="results-off">
          <p>Clip Radar isn't checking your posts' views.</p>
          <button className="btn primary" onClick={() => void act('/api/performance/settings', { enabled: true })}>Turn it on</button>
          <p className="hint">Numbers collected before are kept. Change it in Settings › Views.</p>
        </div>
      </section>
    )
  }
  if (!r.items.length && !r.needed.length && !r.daily.some(d => d.posts || d.views != null)) {
    return (
      <section className="results" aria-labelledby="res-title">{head}
        <div className="empty rs-empty" data-testid="results-empty">
          <p>No posted clips yet. When you post a clip from Exports (Upload to TikTok, Upload to YouTube, or Open TikTok
            Studio), its views show up here.</p>
          <a className="btn" href="#exports">Go to Exports</a>
          <p className="hint">Posted before? Clip Radar can read your posts from TikTok Studio or YouTube Studio:</p>
          <StudioFind r={r} onFind={(p, videos) => void findInStudio(p, videos)} />
          <StudioReportImport accounts={r.accounts} onImported={reportImported} />
        </div>
      </section>
    )
  }

  const selPost = r.items.find(p => p.key === sel)
  const selNeed = r.needed.find(n => needKey(n) === sel)
  // what the panel shows: what you picked, else a post (5.29.1: it opened on "paste the link" every time while
  // any link was needed, so Results always seemed to be asking for links; the notice above says so and has Show)
  const need = selNeed ?? (selPost || r.items.length ? undefined : r.needed[0])
  // 6.25.0: the list is best first, so the panel starts on the best one of the time picked
  const shownIn = groupPosts(inSpan(r.items, Number(viewSpan)))
  const lead = (order === 'new' ? shownIn : bestFirst(shownIn))[0]?.posts[0] ?? r.items[0]
  const post = need ? undefined : selPost ?? lead
  const shownKey = need ? needKey(need) : post?.key ?? ''
  const tt = usualFor(r, 'tiktok', account)
  const yt = usualFor(r, 'youtube', account)
  const nTT = r.items.filter(p => p.platform === 'tiktok').length
  // 5.14.0: a clip posted on TikTok and on YouTube is one row with both counts
  const shownGroup = post ? groups.find(g => g.posts.some(x => x.key === post.key)) : undefined
  const notEnough = r.progress.week < r.progress.min
  // 5.31.0: how many posts went up each day (Posted today, and a heading over each day's posts)
  const perDay = postsPerDay(r), today = perDay.get(dayOf(Date.now() / 1000)) ?? 0
  const yesterday = perDay.get(dayOf(Date.now() / 1000 - 86400)) ?? 0
  const views = viewTotals(r.items, Number(viewSpan))
  const before = beforeLine(r.items, Number(viewSpan))
  const charted = inSpan(r.items, Number(days))
  const dailyToday = (r.current_days ?? r.daily).at(-1)
  const dailyYesterday = (r.current_days ?? r.daily).at(-2)
  const hasReport = !!dailyToday?.reported.length
  const paused = pausedLine(r.paused)
  const rank = rankingTile(r.ranking)
  const groupDay = (g: PostGroup) => dayOf(g.posts.reduce<number | null>((t, x) => (x.posted_at && (!t || x.posted_at < t) ? x.posted_at : t), null))

  return (
    <section className="results" aria-labelledby="res-title">{head}
      <div className="rs-body">
        <div className="rs-main">
          {paused && <div className="notice" role="status" data-testid="results-paused"><span>{paused}</span></div>}
          {r.needed.length > 0 && (
            <div className="notice" role="status" data-testid="results-needed">
              <span>{r.needed.length === 1 ? '1 posted clip has no link, so its views can’t be checked.'
                : `${r.needed.length} posted clips have no link, so their views can’t be checked.`} Pick the post, paste its link, or let Clip Radar find it in Studio (under your posts).</span>
              <button className="btn sm" onClick={() => pick(needKey(r.needed[0]!))}>Show</button>
            </div>
          )}
          {/* 6.25.0: one very big number leads (docs/plans/fresh-look.md §6), then your posts from best to worst;
              everything else follows under them */}
          <section className="rs-top" aria-label="Total views" data-testid="results-view-tiles">
            <div className="rs-span" data-testid="results-view-span">
              <Seg label="Views from" value={viewSpan} options={VIEW_SPANS} onChange={setSpanTo} />
              <Help label="Views from" text="Which posts the big number and Views a day on average add up, and which ones Your posts lists: the ones that went up in the last week, month or year, or all of them. Views today is always today. Each post counts with the views it has now, both platforms together (and only the platform and account picked at the top)." />
            </div>
            <div className="rs-hero">
              <div className="rs-total" data-testid="results-total">
                <span className="v tnum">{fmtCount(views.total)}</span>
                <span className="w"><b>views from {views.posts} {views.posts === 1 ? 'post' : 'posts'}<Help label="Total views" text={`All the views ${Number(viewSpan) ? `the posts that went up in ${spanWords(Number(viewSpan))}` : 'all your posts'} have now, added up (pick the time above). A post keeps getting views after it goes up, so this grows even on days you don't post. Posts whose link is still needed aren't counted: their views can't be read.`} /></b>
                  {before && <span data-testid="results-before">{before}<Help label="Than before" text="The views all these posts have now, against the ones that went up in the same length of time just before. The earlier posts have had longer to be watched, so a week that's only just ended often looks smaller than it will be." /></span>}
                  {!platform && <span>{fmtCount(views.tiktok)} TikTok · {fmtCount(views.youtube)} YouTube Shorts</span>}</span>
              </div>
              <div className="rs-side">
            <Tile k="Views a day on average" v={views.perDay == null ? 'No data' : fmtCount(Math.round(views.perDay))} s={daysLine(views, Number(viewSpan))}
                  tip="Total views divided by the number of days: on average, how many views a day your posts from that time bring in. If you started posting more recently than the time picked, it's over the days since your first post, so it isn't made to look lower than it is." />
            <Tile k={hasReport ? 'Views today' : 'Estimated views today'} v={dailyToday?.views == null ? 'No data' : fmtCount(dailyToday.views)}
                  s={dailyToday?.views == null ? 'No readings cover today yet'
                    : `${hasReport ? 'Includes Studio reports' : `From ${dailyToday.sampled} measured ${dailyToday.sampled === 1 ? 'post' : 'posts'}`}${hasReport && dailyToday.sampled ? ' and estimates' : ''}${dailyYesterday?.views == null ? '' : ` · ${fmtCount(dailyYesterday.views)} yesterday`}`}
                  tip="Studio reports use the reporting date for the selected account. Without a report, Clip Radar estimates views since midnight on this PC from public readings. Views outside those readings or on untracked posts may be missing." />
              </div>
            </div>
          </section>
          <PostList groups={shownIn} all={groups} needed={r.needed} span={r.span} when={spanWords(Number(viewSpan))} perDay={perDay} groupDay={groupDay}
                    shownKey={shownKey} ticked={ticked} order={order} setOrder={setOrder} pick={pick} tick={tick} onAll={() => setSpanTo('0')}
                    onStop={() => void stopTicked()} onUntick={() => setTicked(new Set())} />
          {notEnough && <NotEnough r={r} />}
          <section className="rs-more" aria-labelledby="rs-more-h">
            <h2 id="rs-more-h">Posts missing?</h2>
            <p className="muted">Clip Radar can read your posts and their numbers from TikTok Studio and YouTube Studio.</p>
            <StudioFind r={r} onFind={(p, videos) => void findInStudio(p, videos)} />
            <StudioReportImport accounts={r.accounts} onImported={reportImported} />
          </section>
          <OldShorts />
          <div className="rs-span" data-testid="results-span">
            <span className="th-help">Your usual from<Help label="Your usual from" text="Which of your posts count as your usual: only the recent ones, or all of them. Your usual is shown as a range: where the middle half of those posts landed at 7 days old (a quarter did better, a quarter worse). Each post's Better than N% is against your posts in the same stretch of time before it went up. It doesn't change as time passes, but it does change when you pick another range here, since that changes which posts it's compared with." /></span>
            <Seg label="Your usual from" value={span} options={SPANS} onChange={v => { setSpan(v); setPref('resultsSpan', v) }} />
          </div>
          <div className="rs-tiles">
            <Tile k="Posts tracked" v={String(r.items.length)}
                  s={`${nTT} TikTok · ${r.items.length - nTT} YouTube Shorts`} />
            <Tile k="Posted today" v={String(today)} s={`${yesterday} yesterday`} tip="How many posts went up today, on this PC's clock. A clip posted on TikTok and on YouTube counts as 2. Posts whose link is still needed count too. The list below has a heading over each day with its count." />
            <Tile k="Your usual on TikTok" help v={usualRange(tt) ?? (tooShort(tt, r.span) ? 'Too few posts' : 'Not yet')} s={usualLine(tt, r.span)} />
            <Tile k="Your usual on YouTube Shorts" v={usualRange(yt) ?? (tooShort(yt, r.span) ? 'Too few posts' : 'Not yet')} s={usualLine(yt, r.span)} />
            {r.needed.length > 0
              ? <Tile k="Links needed" v={String(r.needed.length)} s="posts Clip Radar couldn't find" />
              : <Tile k="With a week of views" v={String(r.progress.week)} s={`${r.progress.collecting} more still in their first week`} />}
            <Tile k="Ranking uses views" v={rank.v} s={rank.s} tip={rankingTip(r.ranking)} />
          </div>
          <div className="row wrap rs-ch">
            <h2>Charts and patterns</h2>
            <label className="ex-source">Posted in
              <select className="input" value={days} onChange={e => { setDays(e.target.value); setPref('resultsDays', e.target.value) }} data-testid="results-days">
                {PERIODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </label>
          </div>
          {!notEnough && <WhatsWorking ins={r.insights} />}
          <div className="rs-charts">
            <DailyActivity days={r.daily} through={through} onThrough={setThrough} />
            {r.studio_figures.length > 0 && <StudioFiguresPanel figures={r.studio_figures} />}
            <ViewsByPeriod items={charted} />
            <ViewsByDay r={Number(days) ? { ...r, items: charted } : r} account={account} onPick={pick} />
            <BuildUp items={charted} />
            <WhatWorked items={charted} />
            {!notEnough && <BestTimesPanel times={r.best_times} />}
          </div>
        </div>
        {need
          ? <NeededDetail n={need} accountName={r.accounts.find(a => a.platform === need.platform)?.name ?? ''}
                          onDone={() => void poll.refresh()} onFind={() => void findInStudio(need.platform)}
                          finding={!!r.studio[need.platform]?.running} />
          : post
            ? <PostDetail p={post} usual={usualFor(r, post.platform, post.account, isVideo(post))} span={r.span} others={shownGroup?.posts ?? [post]} onPick={pick}
                          scores={r.estimates}
                          onChanged={async k => { await poll.refresh(); if (k) pick(k) }}
                          onStop={() => void act('/api/performance/stop', { key: post.key }, 'Stopped tracking that post.')} />
            : null}
      </div>
    </section>
  )
}

const PAGE = 10, MORE = 50

/** 6.25.0: your posts from best to worst, each with its picture and a bar as long as its share of the best one's views
 *  (it was a table under the charts, newest first; Newest first still puts them by day). Ten at first: the charts are
 *  under it, and drawing 1,200 rows at once is slow. */
function PostList({ groups, all, needed, span, when, perDay, groupDay, shownKey, ticked, order, setOrder, pick, tick, onAll, onStop, onUntick }: {
  groups: PostGroup[]; all: PostGroup[]; needed: PerfNeeded[]; span: number; when: string; perDay: ReturnType<typeof postsPerDay>
  groupDay: (g: PostGroup) => ReturnType<typeof dayOf>; shownKey: string; ticked: Set<string>; order: string; setOrder: (v: string) => void
  pick: (key: string) => void; tick: (keys: string[], on: boolean) => void
  onAll: () => void; onStop: () => void; onUntick: () => void
}) {
  const [postSearch, setPostSearch] = useState('')
  const [most, setMost] = useState(PAGE)
  const query = useDeferredValue(postSearch.trim().toLowerCase())
  const matches = (p: PerfPost | PerfNeeded) =>
    [p.title, p.streamer, SITE[p.platform]].some(value => value?.toLowerCase().includes(query))
  const best = order !== 'new'
  const sorted = useMemo(() => (best ? bestFirst(groups) : groups), [groups, best])
  const place = useMemo(() => new Map(sorted.map((g, i) => [g.key, i + 1])), [sorted])
  const found = query ? sorted.filter(g => g.posts.some(matches)) : sorted
  const visibleNeeded = query ? needed.filter(matches) : needed
  const shown = found.slice(0, most)
  const top = Math.max(1, ...groups.map(g => groupViews(g) ?? 0))
  return (
    <section className="rs-posts" aria-labelledby="rs-posts-h">
      <div className="row wrap rs-posts-head">
        <h2 id="rs-posts-h">Your posts</h2>
        <Seg label="Order" value={best ? 'best' : 'new'} onChange={v => { setOrder(v); setPref('resultsOrder', v); setMost(PAGE) }}
             options={[['best', 'Best first', 'The most views now at the top. A clip posted on TikTok and YouTube counts both.'], ['new', 'Newest first', 'By the day they went up.']]} />
        <span className="muted small" data-testid="results-shown">{shown.length < found.length ? `${shown.length} of ${found.length} clips` : ''}</span>
        <span className="grow" />
        <span className="muted small th-help">Against your usual<Help label="Against your usual" text={`Better than 91%: this post had more views at 7 days than 91% of the ${spanBefore(span)} on the same platform (pick which above, under Your usual from). 50% is an ordinary post for you. Above usual: better than 75% of them, past the middle half. Below usual: worse than 75% of them. It needs 5 posts with a week of views to compare with.`} /></span>
        <input type="search" className="input" aria-label="Search your posts" placeholder="Search your posts"
               value={postSearch} onChange={event => setPostSearch(event.target.value)} />
      </div>
      {ticked.size > 0 && (
        <div className="row wrap bulk-bar" role="toolbar" aria-label="Ticked posts" data-testid="results-bulk">
          <span>{ticked.size} ticked</span>
          <button className="btn sm ghost" onClick={onStop} data-testid="results-bulk-stop">Stop tracking</button>
          <button className="btn sm ghost" onClick={onUntick}>Untick all</button>
        </div>)}
      {!found.length && !visibleNeeded.length && (query
        ? <p className="muted" role="status">No posts match your search.</p>
        : <p className="muted row wrap" role="status" data-testid="results-none-in-span">No posts went up in {when}.
            {all.length > 0 && <button className="btn sm" onClick={onAll}>Show all time</button>}</p>)}
      <ol className="rs-list" data-testid="results-table">
        {visibleNeeded.map(n => (
          <li key={needKey(n)} className={`rs-row${needKey(n) === shownKey ? ' sel' : ''}`} onClick={() => pick(needKey(n))}
              data-testid="results-row" data-key={needKey(n)}>
            <span /><span className="n" /><Thumb src={n.thumb} />
            <div className="rs-what"><RowTitle title={n.title} on={needKey(n) === shownKey} onPick={() => pick(needKey(n))} platforms={[n.platform]} />
              <div className="t2">{[n.streamer, postedAt(n.at)].filter(Boolean).join(' · ')}</div></div>
            <div><span className="warn-tx small">Link needed</span></div><div className="rs-pvs muted small">No data</div>
          </li>
        ))}
        {shown.map((g, i) => {
          const day = best ? '' : groupDay(g), first = !!day && (i === 0 || groupDay(shown[i - 1]!) !== day)
          return (
            <PostRow key={g.key} g={g} span={span} place={best ? place.get(g.key)! : 0} share={(groupViews(g) ?? 0) / top}
                     day={first ? <>{dayLabel(day)} <span className="muted">· {perDay.get(day) ?? 0} {perDay.get(day) === 1 ? 'post' : 'posts'}</span></> : null}
                     selected={g.posts.some(p => p.key === shownKey)}
                     ticked={g.posts.every(p => ticked.has(p.key))} onTick={on => tick(g.posts.map(p => p.key), on)}
                     onSelect={() => { if (!g.posts.some(p => p.key === shownKey)) pick(g.posts[0]!.key) }} />
          )
        })}
      </ol>
      {shown.length < found.length && (
        <button className="btn rs-showmore" onClick={() => setMost(most + MORE)} data-testid="results-more">
          Show {Math.min(MORE, found.length - shown.length)} more</button>)}
    </section>
  )
}

/** A post's name in the list: a button, so the row can be picked from the keyboard. */
function RowTitle({ title, on, onPick, platforms }: { title: string; on: boolean; onPick: () => void; platforms: string[] }) {
  return (
    <div className="t1"><button className="rs-name" aria-current={on || undefined} onClick={e => { e.stopPropagation(); onPick() }}>{title || 'Clip'}</button>
      {platforms.map(x => <span key={x} className={`plat ${x}`}>{SITE[x]}</span>)}</div>
  )
}

/** 5.16.0: Find links in TikTok Studio / YouTube Studio, with what each run is doing or found. 6.8.0: YouTube has two,
 *  one for Shorts and one for the long videos Export VOD and Segments upload (its job is studio.youtube_videos). */
const FINDS = [
  { key: 'tiktok', platform: 'tiktok', videos: false, label: 'Find links in TikTok Studio', said: 'TikTok Studio',
    tip: 'Opens TikTok Studio in Clip Radar\'s own window (where you\'re signed in to upload) and reads every post on your account there, scrolling to the oldest: the links for clips waiting for one, and all your other posts, including the ones from before Clip Radar (or Results) was around, so "your usual" and the charts cover your whole account, and each post\'s cover. It only reads; it never changes or posts anything. A few minutes for a big account (about 3 for 900 posts).' },
  { key: 'youtube', platform: 'youtube', videos: false, label: 'Find Shorts links in YouTube Studio', said: 'YouTube Studio Shorts',
    tip: 'Opens YouTube Studio\'s Shorts list in Clip Radar\'s own window and reads every Short on your channel: the links for clips waiting for one, and your other Shorts, so "your usual" covers your whole channel. Long videos from Export VOD and Segments aren\'t on this list: use Find YT video links for those. It only reads; it never changes or posts anything.' },
  { key: 'youtube_videos', platform: 'youtube', videos: true, label: 'Find YT video links in YouTube Studio', said: 'YouTube Studio videos',
    tip: 'Opens YouTube Studio\'s Videos list (long videos, not Shorts) in Clip Radar\'s own window and looks for the videos Export VOD and Segments uploaded that are still waiting for their link. Each is matched by its title and its length. Your other videos aren\'t added. It reads the list once per press, a page at a time, and never changes or posts anything.' },
] as const

function StudioFind({ r, onFind }: { r: PerfResults; onFind: (platform: string, videos: boolean) => void }) {
  return (
    <section className="rs-studio" aria-label="Find links in Studio" data-testid="results-studio">
      <div className="row wrap">
        {FINDS.map(f => {
          const st = r.studio[f.key]
          return (
            <Tip key={f.key} start text={f.tip}>
              <button className="btn sm" disabled={st?.running} onClick={() => onFind(f.platform, f.videos)} data-testid={`results-studio-${f.key}`}>
                {st?.running ? `Reading ${STUDIO[f.platform]}…` : f.label}
              </button>
            </Tip>
          )
        })}
      </div>
      {FINDS.map(f => {
        const st = r.studio[f.key]
        if (!st) return null
        const text = st.running ? st.step : st.error ? st.error
          : st.result ? (f.videos ? videosResult(st.result) : studioResult(st.result, STUDIO[f.platform]!)) : ''
        const short = !st.running && !st.error && st.result && !st.result.complete   // 5.24.0: stopped before the end
        return text ? <span key={f.key} className={`st${st.error ? ' err' : short ? ' warn-tx' : ''}`} role="status" data-testid={`results-studio-said-${f.key}`}>{f.said}: {text}</span> : null
      })}
      {(['tiktok', 'youtube'] as const).map(p => {
        const n = r.progress.old_waiting[p] ?? 0
        return n > 0 ? <span key={`o-${p}`} className="st" data-testid={`results-old-${p}`}>{oldWaiting(n, p)}</span> : null
      })}
    </section>
  )
}

/** 6.8.0: a post's total from TikTok Studio's Content report: a plain line, apart from the first week's readings. */
function ReportLine({ r }: { r: NonNullable<PerfPost['report']> }) {
  const parts = [r.views != null ? `${fmtCount(r.views)} views` : '', r.likes != null ? `${fmtCount(r.likes)} likes` : '',
    r.comments != null ? `${fmtCount(r.comments)} comments` : '', r.shares != null ? `${fmtCount(r.shares)} shares` : ''].filter(Boolean)
  return (
    <p className="fine" data-testid="results-report">TikTok's Content report, {shortDay(r.day)}: {parts.join(' · ')}
      <Help label="TikTok's Content report" text="The totals TikTok Studio's Content report gave for this post on the day you downloaded it. They're kept apart from the readings Clip Radar takes at 1 hour, 1 day, 3 days and 7 days, so they don't change Better than N% or your usual." /></p>
  )
}

const pctWord = (x: number) => `${Math.round(x * 100)}%`
const hourWord = (h: number) => new Date(2000, 0, 1, h).toLocaleTimeString('en-US', { hour: 'numeric' })

/** 6.8.0: what the TikTok Studio reports you imported say about each account: the last 30 days of account figures,
 *  followers and the audience. Smaller than Total views, which leads the page. */
function StudioFiguresPanel({ figures }: { figures: StudioFigures[] }) {
  return (
    <section className="panel rs-panel" aria-labelledby="rs-fig-h" data-testid="results-studio-figures">
      <h2 id="rs-fig-h">From your TikTok Studio reports<Help label="From your TikTok Studio reports" text="Figures for the whole account from the reports you imported under Import a Studio report: Overview (profile views, likes, comments, shares), Viewers, Followers and the audience. They're about the account, not one post, so they never change a post's views, Better than N% or your usual." /></h2>
      {figures.map(f => {
        const x = f.figures, a = f.audience
        const rows: Array<[string, string]> = []
        if (x.followers != null) rows.push(['Followers', `${fmtCount(x.followers)}${x.followers_gained != null ? `, ${x.followers_gained >= 0 ? '+' : ''}${fmtCount(x.followers_gained)} in 30 days` : ''}`])
        if (x.viewers_a_day != null) rows.push(['Viewers a day', `${fmtCount(x.viewers_a_day)}${x.new_share != null ? `, ${pctWord(x.new_share)} new` : ''}`])
        if (x.profile_views != null) rows.push(['Profile views', fmtCount(x.profile_views)])
        const engaged = [x.likes != null ? `${fmtCount(x.likes)} likes` : '', x.comments != null ? `${fmtCount(x.comments)} comments` : '',
          x.shares != null ? `${fmtCount(x.shares)} shares` : ''].filter(Boolean)
        if (engaged.length) rows.push(['Likes, comments, shares', engaged.join(' · ')])
        if (a?.gender.length) rows.push(['Followers by gender', a.gender.map(([g, v]) => `${g} ${pctWord(v)}`).join(' · ')])
        if (a?.territories.length) rows.push(['Where followers are', a.territories.slice(0, 5).map(([t, v]) => `${t} ${pctWord(v)}`).join(' · ')])
        if (a?.busiest_hour != null) rows.push(['Most followers online', `around ${hourWord(a.busiest_hour)} (${a.activity_from ? shortDay(a.activity_from) : ''} to ${a.activity_to ? shortDay(a.activity_to) : ''})`])
        return (
          <div key={f.account} data-testid="results-studio-figure">
            {figures.length > 1 && <h3>{f.name}</h3>}
            {f.through && <p className="muted small">The last 30 days of the reports, {shortDay(f.since)} to {shortDay(f.through)}.</p>}
            <dl className="rs-kv wide">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className="tnum">{v}</dd></div>)}</dl>
            {f.content && <p className="muted small">Content report of {shortDay(f.content.exported)}: totals for {f.content.posts} {f.content.posts === 1 ? 'post' : 'posts'}. TikTok lists your top posts there, not every post.</p>}
          </div>
        )
      })}
    </section>
  )
}

/** 5.20.0: "312 older TikTok posts are waiting for their views: they're read together from your public profile while
 *  Clip Radar is open." */
export function oldWaiting(n: number, platform: string): string {
  const where = platform === 'tiktok' ? 'your public TikTok profile' : "your channel's public Shorts list"
  return `${n} older ${SHORTS[platform]} ${n === 1 ? 'post is' : 'posts are'} waiting for ${n === 1 ? 'its' : 'their'} views: they're read together from ${where} while Clip Radar is open, after the newer posts' checks.`
}

function Tile({ k, v, s, help, tip }: { k: string; v: string; s: string; help?: boolean; tip?: string }) {
  return (
    <div className="rs-tile">
      <span className="k">{k}{tip && <Help label={k} text={tip} />}{help && <Help label={k} text="Where the middle half of your posts on this platform landed by their 7th day: a quarter got more views than the higher number, a quarter fewer than the lower one. Middle is the one in the very middle. Only the posts from the time picked under Your usual from count. Each post is compared with your own posts, not with other accounts: your audience is what matters, and it changes as you grow." />}</span>
      <span className="v tnum">{v}</span>
      <span className="s">{s}</span>
    </div>
  )
}

/** A post's cover. 5.24.0: a post with none (an older one whose cover couldn't be fetched, or not yet), or one that
 *  doesn't load, shows a placeholder instead of a black box. */
export function Thumb({ src, big }: { src: string; big?: boolean }) {
  const [broken, setBroken] = useState('')
  const ok = !!src && broken !== src
  const cls = big ? 'phone rs-phone' : 'vt'
  if (ok) return <span className={cls}><img src={src} alt="" loading="lazy" decoding="async" onError={() => setBroken(src)} /></span>
  return (
    <span className={`${cls} no-cover`} data-testid="no-cover" role="img" aria-label="No cover image">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v14H4z M4 15l4-4 4 4 3-3 5 5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" /></svg>
      {big && <span>No cover image</span>}
    </span>
  )
}

function NotEnough({ r }: { r: PerfResults }) {
  const { week, min, collecting } = r.progress
  return (
    <section className="panel rs-panel" aria-labelledby="ne-h" data-testid="results-not-enough">
      <h2 id="ne-h">Not enough posts yet</h2>
      <div className="rs-prog">
        <div className="row rs-prog-head"><span><b>{week} of {min}</b> posts have a full week of views</span>
          {collecting > 0 && <span className="muted small">{collecting} more {collecting === 1 ? 'is' : 'are'} still in their first week</span>}</div>
        <span className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={min} aria-valuenow={week}
              aria-label={`${week} of ${min} posts with a week of views`}><i style={fill(week / min)} /></span>
      </div>
      <p className="muted">At {min}, Clip Radar starts saying what's working and when your posts did best, and ranking can
        start using views if you turn that on in Settings › Views. How much it uses them grows until {r.progress.full} posts. {etaText(r)}</p>
      <p className="rs-box">Until then: views are collected for every post Clip Radar knows the link to. Each is checked after about
        1, 3, 6 and 12 hours, 1 day, 3 days and 7 days, while Clip Radar is open. Missed checks are caught up when you open it.</p>
      <p className="rs-box">You don't have to wait a week to see something: once 3 posts have been checked at the same milestone (1 hour, 1 day, or 3 days), each newer
        post is compared with them at that point. Those reads are marked <b>early</b>: they're rougher, and change when the week
        is done. Find links in Studio adds your older posts, which count right away.</p>
    </section>
  )
}

function PostRow({ g, span, place, share, day, selected, onSelect, ticked, onTick }: { g: PostGroup; span: number; place: number; share: number
  day: ReactNode; selected: boolean; onSelect: () => void; ticked: boolean; onTick: (on: boolean) => void }) {
  const p = g.posts[0]!
  const two = g.posts.length > 1
  const at = g.posts.reduce<number | null>((t, x) => (x.posted_at && (!t || x.posted_at < t) ? x.posted_at : t), null)
  return (
    <>
      {day && <li className="rs-day" data-testid="results-day">{day}</li>}
      <li className={`rs-row${selected ? ' sel' : ''}${place === 1 ? ' first' : ''}`} onClick={onSelect} data-testid="results-row" data-key={p.key}>
        <label className="cell-chk" onClick={e => e.stopPropagation()}>
          <input type="checkbox" aria-label={`Tick ${p.title || 'clip'}`} checked={ticked} onChange={e => onTick(e.target.checked)} data-testid="results-tick" /></label>
        <span className="n tnum">{place || ''}</span>
        <Thumb src={p.thumb} />
        <div className="rs-what">
          <RowTitle title={p.title} on={selected} onPick={onSelect} platforms={two ? [] : [p.platform]} />
          <div className="t2">{[p.streamer, at ? postedAt(at) : ''].filter(Boolean).join(' · ')}</div>
          <span className="rs-share" aria-hidden="true"><i style={fill(share)} /></span>
        </div>
        <div className="rs-ags">{g.posts.map(x => <Against key={x.platform} p={x} span={span} />)}</div>
        <div className="rs-pvs tnum">
          {g.posts.map(x => (
            <div key={x.platform} className="rs-pv" data-testid="results-views" data-platform={x.platform}>
              {two && <span className={`plat ${x.platform}`}>{SITE[x.platform]}</span>}
              <span><b>{x.views != null ? fmtCount(x.views) : 'No data'}</b><div className="t2">{basis(x)}</div>
                {headingFor(x) && <div className="t2 rs-heading" data-testid="results-heading">{headingFor(x)}</div>}</span>
            </div>
          ))}
        </div>
      </li>
    </>
  )
}

function Against({ p, span }: { p: PerfPost; span: number }) {
  const a = against(p)
  const b = a.pct != null ? bandWord(a.pct) : null
  return (
    <div className="rs-against">
      {a.pct != null
        ? <div className="rs-vs" title={`Compared with the ${spanBefore(span)} on ${SITE[p.platform]}, at ${p.early ? `${atWords(p.early)} (an early read: it changes when the week is done)` : '7 days'}`}>
            <span className="track" aria-hidden="true"><i /><u /><b style={{ left: `calc(${a.pct}% - 1px)` }} /></span>
            <span className={a.tone === 'lo' ? 'muted' : ''}><b className={`rs-band ${b!.tone}`}>{b!.word} ·</b> {a.text}{p.early && <span className="rs-early"> · early, at {atWords(p.early)}</span>}</span>
          </div>
        : <span className={a.tone === 'warn' ? 'warn-tx small' : 'muted small'}>{a.text}</span>}
    </div>
  )
}

const X = [40, 120, 200, 276] as const

/** A post's first week: one line through its readings, the account's usual dashed, and the same numbers as a table. */
export function PostChart({ p, usual, band }: { p: PerfPost; usual: number | null | undefined; band?: { low?: number | null | undefined; high?: number | null | undefined } | undefined }) {
  const lo = usual != null ? band?.low : null, hi = usual != null ? band?.high : null
  const pts = MILESTONES.map(([m], i) => ({ x: X[i]!, s: p.snaps.find(s => s.m === m) })).filter(d => d.s?.views != null)
  const top = niceMax(Math.max(usual ?? 0, hi ?? 0, ...pts.map(d => d.s!.views!)) * 1.05)
  const y = (v: number) => 110 - (v / top) * 100
  const grid = [0, top / 2, top]
  const last = pts.at(-1)
  const label = usualLabelAt(pts.map(d => ({ x: d.x, y: y(d.s!.views!) })), y(usual ?? 0))
  const current = p.snaps.find(s => s.m === 'life')
  return (
    <figure className="rs-fig">
      <svg className="rs-chart" viewBox="0 0 288 130" role="img" aria-label={chartLabel(p.snaps, usual)} data-testid="results-chart">
        {grid.map((g, i) => (
          <g key={i}>
            <line className={i ? 'grid' : 'base'} x1="34" x2="282" y1={y(g)} y2={y(g)} />
            <text x="28" y={y(g) + 3} textAnchor="end">{fmtCount(Math.round(g))}</text>
          </g>
        ))}
        {lo != null && hi != null && hi > lo && <rect className="band" x="34" width="248" y={y(hi)} height={y(lo) - y(hi)} data-testid="results-band" />}
        {usual != null && <>
          <line className="usual" x1="34" x2="282" y1={y(usual)} y2={y(usual)} />
          <text x={label.x} y={label.y} textAnchor={label.x > 150 ? 'end' : 'start'} data-testid="results-usual">your usual at 7 days: {fmtCount(usual)}</text>
        </>}
        {pts.length > 1 && <polyline className="line" points={pts.map(d => `${d.x},${y(d.s!.views!)}`).join(' ')} />}
        {pts.map(d => <circle key={d.x} className="dot" cx={d.x} cy={y(d.s!.views!)} r="4.5" />)}
        {last && <text className="lbl" x={Math.min(262, last.x)} y={y(last.s!.views!) - 8} textAnchor="end">{fmtCount(last.s!.views!)}</text>}
        {MILESTONES.map(([m, w], i) => <text key={m} x={X[i]} y="126" textAnchor={i === 3 ? 'end' : 'middle'}>{w}</text>)}
      </svg>
      <table className="table compact static rs-numbers" data-testid="results-numbers">
        <thead><tr><th>After</th><th className="r">Views</th><th className="r">Likes</th><th className="r">Comments</th></tr></thead>
        <tbody>
          {READINGS.filter(([m]) => MILESTONES.some(([k]) => k === m) || p.snaps.some(x => x.m === m)).map(([m, w]) => {
            const s = p.snaps.find(x => x.m === m)
            return (
              <tr key={m}><td>{w}</td>
                <td className="r tnum">{s?.views != null ? fmtCount(s.views) : 'No data'}</td>
                <td className="r tnum">{s?.likes != null ? fmtCount(s.likes) : 'No data'}</td>
                <td className="r tnum">{s?.comments != null ? fmtCount(s.comments) : 'No data'}</td></tr>
            )
          })}
          {current && <tr><td>Current total</td>
            <td className="r tnum">{current.views != null ? fmtCount(current.views) : 'No data'}</td>
            <td className="r tnum">{current.likes != null ? fmtCount(current.likes) : 'No data'}</td>
            <td className="r tnum">{current.comments != null ? fmtCount(current.comments) : 'No data'}</td></tr>}
        </tbody>
      </table>
    </figure>
  )
}

/** 6.73.0: where a post's views are heading at 7 days: the range at its newest check, the guess at each check before
 *  it (so the range can be seen narrowing), and how good the guesses at this check have been lately. */
function Estimate({ p, score }: { p: PerfPost; score: PerfEstimateScore | undefined }) {
  const e = p.estimate!
  const { head, body } = estimateLines(e)
  const steps = e.final == null && e.steps.length > 1 ? e.steps : []
  return (
    <section className="rs-est" aria-labelledby={`est-${p.key}`} data-testid="results-estimate">
      <h2 id={`est-${p.key}`}>{e.final != null ? 'What it guessed' : "Where it's heading"}
        <Help label="How the estimate works" text={"Clip Radar looks at how much your earlier posts grew from the same point to 7 days, and what set the bigger growers apart (likes, comments and shares so far). Recent posts count more, so it keeps up when things change. The range is where most of its own recent guesses landed: it narrows at 3, 6 and 12 hours and 1 day, then stops changing. A clip can still take off days later, which nothing in its first day shows."} /></h2>
      <p className="rs-est-range tnum">{head}</p>
      <p className="fine">{body}</p>
      {steps.length > 0 && (
        <ol className="rs-est-steps tnum" aria-label="The guess at each check">
          {steps.map(s => <li key={s.at} className={s.at === e.at ? 'now' : ''}><span>{s.at}</span>{range(s)}</li>)}
        </ol>
      )}
      {score && <p className="fine" data-testid="results-estimate-score">{scoreLine(score)}</p>}
    </section>
  )
}

function PostDetail({ p, usual, span, others, onPick, onChanged, onStop, scores = [] }: {
  p: PerfPost; usual: UsualRow | undefined; span: number; others: PerfPost[]; onPick: (key: string) => void
  scores?: PerfEstimateScore[]
  onChanged: (key?: string) => Promise<void>; onStop: () => void
}) {
  const toast = useToast()
  const [editing, setEditing] = useState(false)
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { setEditing(false); setUrl(''); setError('') }, [p.key])
  async function save() {
    try {
      const r = await api(Ok, '/api/performance/relink', { key: p.key, url: url.trim() })
      setEditing(false)
      await onChanged(typeof r.key === 'string' ? r.key : undefined)
    } catch (e) {
      setError(err(e))
    }
  }
  const a = against(p)
  const facts: Array<[string, string]> = [
    ['Title', p.title_kind], ['Length', p.length != null ? `${Math.round(p.length)} s` : ''],
    ['Signals', p.signals.join(', ')], ['Grade', p.score != null ? String(p.score) : ''],
  ].filter(([, v]) => v) as Array<[string, string]>
  return (
    <aside className="rs-detail" aria-label="Selected post" data-testid="results-detail">
      <Thumb src={p.thumb} big />
      <div><div className="t1">{p.title || 'Clip'}<span className={`plat ${p.platform}`}>{SITE[p.platform]}</span></div>
        <div className="t2">{p.streamer && <><a href={`#streamers/${encodeURIComponent(p.streamer.toLowerCase())}`} className="name-link" data-testid="results-streamer"
            title={`${p.streamer}'s page: your posts of them and your notes`}>{p.streamer}</a>{' · '}</>}
          {[p.posted_at ? `posted ${postedAt(p.posted_at)}` : '', p.account_name].filter(Boolean).join(' · ')}</div></div>
      {others.length > 1 && (
        <Seg label="Which post" value={p.key} onChange={onPick}
             options={others.map(x => [x.key, `${SITE[x.platform]}${x.views != null ? ` · ${fmtCount(x.views)}` : ''}`] as [string, string])} />
      )}
      <Takedown p={p} onChanged={onChanged} />
      {p.state === 'gone' || p.state === 'private'
        ? <p className="rs-box">This post is gone or private now. Its numbers so far are kept, and it's left out of your usual. If it's
            back, press Check now.</p>
        : p.state === 'unreadable'
          ? <p className="rs-box warn-tx">Clip Radar couldn't read this post's numbers{p.checked ? ' lately' : ''}. It tries again on its own;
              if this keeps happening, update yt-dlp in Settings › Downloads and tools.</p>
          : p.state === 'public_wait'
            ? <p className="rs-box">Uploaded, but not public yet. Clip Radar looks once a day for a week.</p>
            : null}
      {p.old
        ? <p className="rs-box">An older post, found in {STUDIO[p.platform]} after its first week: it's read once, for the views it has
            now{p.views != null ? ` (${fmtCount(p.views)})` : ''}, and counts toward your usual.</p>
        : <><h2>Views in its first week</h2>
          <PostChart p={p} usual={usual?.views} band={usual} /></>}
      {p.estimate && <Estimate p={p} score={scores.find(s => s.platform === p.platform && s.at === p.estimate!.at)} />}
      {p.report && <ReportLine r={p.report} />}
      {a.pct != null && <p className="fine">{bandWord(a.pct).word}: better than {a.pct}% of the {isVideo(p) ? 'YouTube videos' : SHORTS[p.platform]} {spanBefore(span)}, at {p.early ? `${atWords(p.early)}: an early read that changes once the week is done` : '7 days'}. Counts are
        {` ${SITE[p.platform]}'s`} public ones, rounded the way {SITE[p.platform]} shows them.</p>}
      {facts.length > 0 && <>
        <h2>What the moment had</h2>
        <dl className="rs-kv">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      </>}
      <div className="row wrap">
        {p.url && <button className="btn sm" onClick={() => void openUrl(p.url, toast)}>Open post</button>}
        <button className="btn sm" aria-expanded={editing} onClick={() => setEditing(!editing)}>Change link</button>
        {p.state !== 'stopped' && (
          <Tip start text="Clip Radar stops checking this post and leaves it out of what it learns. Its numbers so far stay until you forget the account.">
            <button className="btn sm ghost" onClick={onStop} data-testid="results-stop">Stop tracking</button>
          </Tip>
        )}
      </div>
      {editing && (
        <div className="fld">
          <label htmlFor={`rl-${p.key}`}>The link to the post</label>
          <input id={`rl-${p.key}`} className="input" spellCheck={false} maxLength={300} value={url} onChange={e => setUrl(e.target.value)}
                 placeholder={p.platform === 'tiktok' ? 'https://www.tiktok.com/@you/video/…' : 'https://youtube.com/shorts/…'} />
          <span className="hint">Its readings start again from the new post.</span>
          {error && <span className="err-tx" role="alert">{error}</span>}
          <span className="row"><button className="btn sm primary" disabled={!url.trim()} onClick={() => void save()}>Save link</button></span>
        </div>
      )}
    </aside>
  )
}

/** 5.28.0: was the post taken down, held back, or deleted by you? The content check learns from the first two. Asked on
 *  its own when a post is gone; on a post that's up, it's there for one TikTok holds back. */
function Takedown({ p, onChanged }: { p: PerfPost; onChanged: (key?: string) => Promise<void> }) {
  const toast = useToast()
  const site = SITE[p.platform] ?? 'TikTok'
  const v = p.takedown?.verdict ?? ''
  async function send(verdict: string, why = '') {
    try {
      await api(Ok, '/api/performance/takedown', { key: p.key, verdict, why })
      await onChanged(p.key)
    } catch (e) {
      toast(err(e), 'err')
    }
  }
  const opts: Array<[string, string, string]> = [
    ['', p.state === 'gone' ? "Don't know" : 'No', 'Nothing to learn from this post.'],
    ['removed', 'Taken down', `${site} removed it for breaking its rules (you got a notice or a strike). The content check learns from what it said.`],
    ['restricted', 'Held back', `Still up, but ${site} keeps it off the For You feed or made it 18+ only. The content check learns from what it said.`],
  ]
  if (p.state === 'gone' || v === 'mine') opts.push(['mine', 'I deleted it', "You took it down yourself: it says nothing about the rules, so it isn't learned from."])
  return (
    <div className="fld" data-testid="results-takedown">
      {p.state === 'gone' && !p.takedown ? `Was it taken down by ${site}?` : `Taken down or held back by ${site}?`}
      <Seg label="Taken down" value={v} options={opts} onChange={x => void send(x, x === 'mine' ? '' : p.takedown?.why ?? '')} />
      {(v === 'removed' || v === 'restricted') && (
        <label className="fld">The reason {site} gave
          <Tip text={`What ${site}'s notice said it broke. It counts twice for that kind of flag, so the content check learns it sooner.`}>
            <select className="input" value={p.takedown?.why ?? ''} onChange={e => void send(v, e.target.value)} data-testid="results-takedown-why">
              {TAKEDOWN_WHY.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Tip>
        </label>
      )}
      {p.takedown && <span className="hint">{takedownLine(p, site)}</span>}
    </div>
  )
}

function NeededDetail({ n, accountName, onDone, onFind, finding }: {
  n: PerfNeeded; accountName: string; onDone: () => void; onFind: () => void; finding: boolean
}) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { setUrl(''); setError('') }, [n.item, n.platform])
  async function send(body: Record<string, unknown>, path = '/api/performance/link') {
    try {
      await api(Ok, path, { item: n.item, platform: n.platform, ...body })
      setError('')
      onDone()
    } catch (e) {
      setError(err(e))
    }
  }
  const time = (t: number | null | undefined) => (t ? new Date(t * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' }) : '')
  return (
    <aside className="rs-detail" aria-label="Post whose link is needed" data-testid="results-need">
      <div><div className="t1">{n.title || 'Clip'}<span className={`plat ${n.platform}`}>{SITE[n.platform]}</span></div>
        <div className="t2">{[n.streamer, n.at ? `sent to ${n.platform === 'tiktok' ? 'TikTok Studio' : 'YouTube Studio'} ${postedAt(n.at)}` : '',
          n.length ? `${Math.round(n.length)} s` : ''].filter(Boolean).join(' · ')}</div></div>
      <section className="post-panel tt-top" aria-labelledby={`wp-${n.item}`}>
        <h3 id={`wp-${n.item}`}>Which post is it?</h3>
        <p className="muted small">{whyExtra(n.why, n.platform) || whyNeeded(n)} {searchNote(n, accountName)}</p>
        {n.candidates.length > 0 && (
          <ul className="rs-cand" data-testid="results-candidates">
            {n.candidates.map((c, i) => (
              <li key={c.video_id}>
                <span><div className="t1">{c.caption || 'A post'}</div>
                  <div className="t2">{[time(c.at), c.length ? `${Math.round(c.length)} s` : '', c.sure ? 'caption and length match' : c.sim >= 0.8 ? 'caption matches' : ''].filter(Boolean).join(' · ')}</div></span>
                <button className={`btn sm${i === 0 ? ' primary' : ''}`} onClick={() => void send({ video_id: c.video_id })}>This one</button>
              </li>
            ))}
          </ul>
        )}
        <span className="row">
          <Tip start text={`Reads your newest posts in ${STUDIO[n.platform]}, in Clip Radar's own window where you're signed in, and takes this clip's link from there when one post matches it.`}>
            <button className="btn sm" disabled={finding} onClick={onFind} data-testid="results-need-studio">
              {finding ? `Reading ${STUDIO[n.platform]}…` : `Find it in ${STUDIO[n.platform]}`}</button>
          </Tip>
        </span>
      </section>
      <section className="post-panel">
        <label className="fld">{n.candidates.length ? 'Or paste the link to the post' : 'Paste the link to the post'}
          <input className="input" spellCheck={false} maxLength={300} value={url} onChange={e => setUrl(e.target.value)}
                 placeholder={n.platform === 'tiktok' ? 'https://www.tiktok.com/@you/video/…' : 'https://youtube.com/shorts/…'} data-testid="results-paste" />
          <span className="hint">Open the post on {SITE[n.platform]}, press Share › Copy link, and paste it here.</span>
        </label>
        {error && <span className="err-tx" role="alert">{error}</span>}
        <div className="row wrap">
          <button className="btn sm" disabled={!url.trim()} onClick={() => void send({ url: url.trim() })}>Save link</button>
          <Tip start text="Stops looking for this post, and counts the clip as one you kept rather than posted.">
            <button className="btn sm ghost" onClick={() => void send({}, '/api/performance/dismiss')}>I didn't post it</button>
          </Tip>
        </div>
      </section>
      <p className="rs-box">Clip Radar looks for a post by reading your public {SITE[n.platform]} {n.platform === 'tiktok' ? 'profile' : 'channel'}:
        the caption and the time it went up. It never signs in to do this, and it never picks a post for you unless only one matches.</p>
    </aside>
  )
}
