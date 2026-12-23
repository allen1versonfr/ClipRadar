import { useMemo, useState } from 'react'
import { api } from '../../api/client'
import { type SameStreamer, StreamerList } from '../../api/schemas'
import { EmptyState } from '../../components/EmptyState'
import { Seg } from '../../components/Seg'
import { Help } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { usePoll } from '../../hooks/usePoll'
import { getPref, setPref } from '../../prefs'
import { fmtCount } from '../exports/postViews'
import { MergeDialog } from './MergeDialog'
import { StreamerPage } from './StreamerPage'
import { type SortBy, pctWords, sortRows } from './streamers'

const load = () => api(StreamerList, '/api/streamers')

const SORTS: Array<[SortBy, string, string]> = [
  ['posts', 'Most posts', 'Streamers you posted most of first.'],
  ['status', 'Status', 'Approved first, then replied, contacted and declined; streamers you haven’t contacted last.'],
  ['pct', 'Against your usual', 'The middle "better than N%" of your posts of them, highest first. Streamers with no post compared yet go last.'],
  ['name', 'Name', 'A to Z.'],
]

/** 6.9.0 (Phase 4): Streamers. #streamers is the list of every streamer; #streamers/<name> is one streamer's page. */
export function StreamersView({ name }: { name?: string | undefined }) {
  if (name) return <StreamerPage name={name} />
  return <StreamerListView />
}

function StreamerListView() {
  const poll = usePoll(load, 60_000)
  const [by, setBy] = useState<SortBy>(() => getPref<SortBy>('streamersSort', 'posts'))
  const [q, setQ] = useState('')
  const [ticked, setTicked] = useState<string[]>([])
  const [merging, setMerging] = useState<{ names: string[]; keep?: string } | null>(null)
  const toast = useToast()
  const r = poll.data
  const rows = useMemo(() => {
    const query = q.trim().toLowerCase()
    const all = r?.rows ?? []
    return sortRows(query ? all.filter(x => x.name.includes(query) || x.display.toLowerCase().includes(query)) : all, by)
  }, [r, q, by])

  const head = (
    <header className="view-head">
      <h1 id="st-title">Streamers</h1>
      {!!r?.rows.length && <>
        <label className="ex-source">Find
          <input className="input" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="A streamer's name"
                 aria-label="Find a streamer" data-testid="streamers-find" spellCheck={false} />
        </label>
        <span className="th-help">Sort by</span>
        <Seg label="Sort by" value={by} options={SORTS} onChange={v => { setBy(v as SortBy); setPref('streamersSort', v) }} />
        <span className="th-help">
          <button className="btn" disabled={ticked.length < 2} onClick={() => setMerging({ names: ticked })} data-testid="streamers-merge">
            {ticked.length > 1 ? `Merge ${ticked.length}` : 'Merge'}</button>
          <Help label="Merge" text="Tick two or more streamers that are the same person (their main channel, their VOD or clips channel, their YouTube handle) and merge them: their moments, posts and views are counted together under the name you keep. Split on the page puts a name back." />
        </span>
      </>}
    </header>
  )
  if (poll.error && !r) {
    return <section className="streamers" aria-labelledby="st-title">{head}<p className="banner err" role="alert" data-testid="streamers-error">{poll.error}</p></section>
  }
  if (!r) {
    return <section className="streamers" aria-labelledby="st-title" aria-busy="true">{head}<p className="muted pad" data-testid="streamers-loading">Loading…</p></section>
  }
  if (!r.rows.length) {
    return (
      <section className="streamers" aria-labelledby="st-title">{head}
        {r.ledger === 'off' || r.ledger === 'broken'
          ? <EmptyState title="Clip Radar's history is off" testId="streamers-off">Streamer pages are built from the history Clip Radar keeps of every moment and post. It's switched off or couldn't be opened, so there's nothing to show.</EmptyState>
          : <EmptyState title="No streamers yet" testId="streamers-empty" action={{ href: '#home', label: 'Find moments in a stream' }}>
              Each streamer you clip gets a page here: your posts of them, how they did against your usual, and your notes about them.
            </EmptyState>}
      </section>
    )
  }
  const all = r.rows
  async function notSame(g: SameStreamer) {
    try {
      await api(StreamerList, '/api/streamers/not-same', { names: g.names })
      toast(`Kept apart: ${g.display.join(', ')}. They won't be suggested again.`)
      await poll.refresh()
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
  }
  const tick = (name: string, on: boolean) => setTicked(t => (on ? [...t, name] : t.filter(x => x !== name)))
  return (
    <section className="streamers" aria-labelledby="st-title">{head}
      {r.same.length > 0 && (
        <div className="panel st-panel st-same pad-x" role="region" aria-labelledby="st-same-h" data-testid="streamers-same">
          <h2 id="st-same-h" className="th-help">Possibly the same streamer<Help label="Possibly the same streamer" text="Names that look like one streamer's channels: the same name with clips, VOD, live, TV or news added, or posts of one that are of the other's streams. A YouTube channel named after one streamer you clip on Twitch is merged into them on its own (Split on their page undoes it for good). Nothing else is merged until you say so; Not the same keeps them apart for good." /></h2>
          <ul className="st-same-list">
            {r.same.map(g => (
              <li key={g.names.join('|')} data-testid="streamers-same-group">
                <span className="grow">{g.display.join(', ')}
                  <span className="t2"> · {g.why === 'name' ? 'same name' : 'tied by their posts'}</span></span>
                <span className="st-same-acts">
                  <button className="btn sm" onClick={() => setMerging({ names: g.names, keep: g.keep })}
                          aria-label={`Merge ${g.display.join(', ')}`} data-testid="streamers-same-merge">Merge…</button>
                  <button className="btn ghost sm" onClick={() => void notSame(g)}
                          aria-label={`${g.display.join(', ')} are not the same`} data-testid="streamers-same-no">Not the same</button>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {merging && <MergeDialog picked={merging.names} keep={merging.keep} rows={all}
        onDone={p => { toast(`Merged into ${p.display || p.name}.`); setTicked([]); void poll.refresh() }}
        onClose={() => setMerging(null)} />}
      <div className="table-scroll pad">
        <table className="ex-table st-table" data-testid="streamers-table">
          <thead><tr>
            <th className="tick"><span className="sr-only">Tick to merge</span></th>
            <th>Streamer</th><th><span className="th-help">Status<Help label="Status" text="Your own note of where you are with them about posting their clips: not contacted, contacted, replied, approved or declined. Set it on their page. Clip Radar never messages anyone, and it changes nothing about finding or posting clips." /></span></th><th className="r">Posts</th><th className="r st-wide">Median views</th>
            <th><span className="th-help">Against your usual<Help label="Against your usual" text='The middle "better than N%" of your posts of this streamer: each post against your posts on the same account before it, as Results shows it. 50% is an ordinary post for you.' /></span></th>
          </tr></thead>
          <tbody>
            {!rows.length && <tr><td colSpan={6} className="muted" role="status" data-testid="streamers-nomatch">No streamer matches “{q}”.</td></tr>}
            {rows.map(x => (
              <tr key={x.name} data-testid="streamers-row" data-name={x.name}
                  onClick={e => { if (!(e.target as HTMLElement).closest('a, label, input')) location.hash = `#streamers/${encodeURIComponent(x.name)}` }}>
                <td className="tick"><label className="cell-chk"><input type="checkbox" aria-label={`Tick ${x.display || x.name} to merge`}
                  checked={ticked.includes(x.name)} onChange={e => tick(x.name, e.target.checked)} data-testid="streamers-tick" /></label></td>
                <td><a className="t1 name-link" href={`#streamers/${encodeURIComponent(x.name)}`}>{x.display || x.name}</a>
                  <div className="t2">{[x.target ? 'Target' : '', x.streams ? `${x.streams} stream${x.streams === 1 ? '' : 's'}` : '',
                    x.moments ? `${x.moments} moment${x.moments === 1 ? '' : 's'}` : '',
                    x.merged.length ? `also ${x.merged.join(', ')}` : ''].filter(Boolean).join(' · ')}</div></td>
                <td className={x.status ? '' : 't2'}>{x.status_word}</td>
                <td className="r tnum">{x.posts || <span className="t2">0</span>}</td>
                <td className="r tnum st-wide">{x.median_views != null ? fmtCount(x.median_views) : ''}</td>
                <td className="tnum">{x.median_pct != null ? pctWords(x.median_pct) : <span className="t2">{x.posts ? 'Not enough posts yet' : ''}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
