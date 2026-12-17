import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { PostedBefore, type PostedOn } from '../../api/schemas'
import { Help } from '../../components/Tip'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** What the ledger says about a clip's moment, for each platform: loading, an answer, or why it couldn't say. */
export type PostedState = { state: 'loading' } | { state: 'error'; error: string } | { state: 'done'; data: PostedBefore }

/** 6.7.2: GET /api/posted-before for an Exports clip, asked again when the clip or what it's posted on changes. */
export function usePostedBefore(item: string, again = ''): PostedState {
  const [s, setS] = useState<PostedState>({ state: 'loading' })
  useEffect(() => {
    let live = true
    setS({ state: 'loading' })
    api(PostedBefore, `/api/posted-before?item=${encodeURIComponent(item)}`)
      .then(data => { if (live) setS({ state: 'done', data }) })
      .catch(e => { if (live) setS({ state: 'error', error: err(e) }) })
    return () => { live = false }
  }, [item, again])
  return s
}

export const POSTED_TIP = 'Clip Radar looks this moment up among your posts: ones made from it, and older ones matched to it since. '
  + 'It never stops you posting. A scheduled post goes out only if you saw this when you scheduled it; a post of it found later '
  + 'holds it under Needs you.'

export const PERMISSION_TIP = 'From the streamer’s page (Streamers): the status you set and your agreements with them. It never stops '
  + 'you posting. A scheduled post goes out only if you saw this when you scheduled it; a new warning since (they declined, '
  + 'the agreement ended or was revoked) holds it under Needs you.'

/** 6.9.0: the streamer's permission for one platform: a warning (declined, or no agreement in force covers it), a
 *  quiet note (no agreement on file), or, when an agreement covers it, the credit text the caption gets. */
export function Permission({ st, platform }: { st: PostedState; platform: 'tiktok' | 'shorts' }) {
  if (st.state !== 'done') return null
  const pm = st.data[platform]?.permission
  if (!pm || !pm.level) return null
  const page = pm.streamer ? <> <a href={`#streamers/${encodeURIComponent(pm.streamer)}`}>Streamer page</a></> : null
  if (pm.level === 'warn') return (
    <p className="hint warn-tx" role="status" data-testid={`perm-${platform}-warn`}>{pm.text}{page}
      <Help label="Streamer's permission" text={PERMISSION_TIP} /></p>)
  if (pm.level === 'note') return <p className="hint" data-testid={`perm-${platform}-note`}>{pm.text}{page}</p>
  return pm.credit ? <p className="hint" data-testid={`perm-${platform}-credit`}>Added to the caption when it's posted: {pm.credit}</p> : null
}

/** The warning (this moment is on the account it would go to) or the quieter note (on another account or platform),
 *  above a platform's buttons. A clip posted itself is said plainly: nothing to decide (DESIGN.md: only what needs you
 *  is coloured). Nothing when the moment hasn't been posted. Never blocks anything. */
export function AlreadyPosted({ st, platform }: { st: PostedState; platform: 'tiktok' | 'shorts' }) {
  if (st.state === 'loading') return <p className="hint" aria-busy="true" data-testid={`posted-${platform}-loading`}>Checking your past posts…</p>
  if (st.state === 'error') return <p className="hint" data-testid={`posted-${platform}-error`}>Couldn't check your past posts: {st.error}</p>
  const on: PostedOn | undefined = st.data[platform]
  if (!on || (!on.text && !on.note_text)) return <Permission st={st} platform={platform} />
  return (
    <div className="posted-before" data-testid={`posted-${platform}`}>
      <Permission st={st} platform={platform} />
      {on.text && (on.this_clip
        ? <p className="hint" data-testid={`posted-${platform}-own`}>{on.text}</p>
        : <p className="hint warn-tx" role="status" data-testid={`posted-${platform}-warn`}>{on.text}
            <Help label="Already posted" text={POSTED_TIP} /></p>)}
      {on.note_text && <p className="hint" data-testid={`posted-${platform}-note`}>{on.note_text}</p>}
    </div>
  )
}
