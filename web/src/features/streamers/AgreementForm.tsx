import { useState } from 'react'
import type { Agreement, StreamerPage } from '../../api/schemas'
import { Help } from '../../components/Tip'
import { SITE_NAME, today } from './streamers'

export type AgreementDraft = Pick<Agreement, 'platforms' | 'accounts' | 'monetisation' | 'compilations' | 'credit' | 'start'
  | 'end' | 'revoked' | 'note'>

const blank = (): AgreementDraft => ({ platforms: ['tiktok', 'youtube'], accounts: [], monetisation: false, compilations: false,
  credit: '', start: today(), end: '', revoked: '', note: '' })

/** One agreement with a streamer: what it allows, which of your accounts it covers, the credit it asks for, and when it
 *  holds. Saving is the page's (onSave); errors come back from the server in a sentence. */
export function AgreementForm({ initial, accounts, busy, onSave, onCancel }: {
  initial?: Agreement | undefined
  accounts: StreamerPage['accounts']
  busy: boolean
  onSave: (a: AgreementDraft) => void
  onCancel: () => void
}) {
  const [a, setA] = useState<AgreementDraft>(() => initial ? {
    platforms: initial.platforms, accounts: initial.accounts, monetisation: initial.monetisation, compilations: initial.compilations,
    credit: initial.credit, start: initial.start, end: initial.end, revoked: initial.revoked, note: initial.note } : blank())
  const set = (p: Partial<AgreementDraft>) => setA(cur => ({ ...cur, ...p }))
  const toggle = (list: string[], v: string, on: boolean) => (on ? [...new Set([...list, v])] : list.filter(x => x !== v))
  const shown = accounts.filter(x => a.platforms.includes(x.platform))
  return (
    <form className="st-agreement-form" aria-label={initial ? 'Change the agreement' : 'New agreement'} data-testid="agreement-form"
          onSubmit={e => { e.preventDefault(); onSave({ ...a, accounts: a.accounts.filter(k => shown.some(x => x.key === k)) }) }}>
      <fieldset className="st-checks">
        <legend><span className="th-help">Platforms it allows<Help label="Platforms it allows" text="Exports and Schedule warn when you post this streamer's clip on a platform the agreement doesn't allow. They never stop you." /></span></legend>
        {(['tiktok', 'youtube'] as const).map(p => (
          <label key={p} className="fld inline"><input type="checkbox" checked={a.platforms.includes(p)}
            onChange={e => set({ platforms: toggle(a.platforms, p, e.target.checked) })} data-testid={`agreement-${p}`} />{SITE_NAME[p]}</label>
        ))}
      </fieldset>
      {shown.length > 0 && (
        <fieldset className="st-checks">
          <legend><span className="th-help">Accounts it covers<Help label="Accounts it covers" text="Leave them all unticked when the agreement covers every account you post from. Tick some when it names your channels: a post to another account then gets a warning." /></span></legend>
          {shown.map(x => (
            <label key={x.key} className="fld inline"><input type="checkbox" checked={a.accounts.includes(x.key)}
              onChange={e => set({ accounts: toggle(a.accounts, x.key, e.target.checked) })} />{x.name} <span className="t2">{SITE_NAME[x.platform]}</span></label>
          ))}
        </fieldset>
      )}
      <fieldset className="st-checks">
        <legend><span className="th-help">They allow<Help label="They allow" text="For your own records: Clip Radar keeps what the streamer agreed to, but doesn't check your posts for money or compilations." /></span></legend>
        <label className="fld inline"><input type="checkbox" checked={a.monetisation} onChange={e => set({ monetisation: e.target.checked })} />Monetisation</label>
        <label className="fld inline"><input type="checkbox" checked={a.compilations} onChange={e => set({ compilations: e.target.checked })} />Compilations</label>
      </fieldset>
      <label className="fld"><span className="th-help">Credit text<Help label="Credit text" text="Added once to the end of the caption (and the YouTube description) of each clip of them you post while the agreement holds, unless the caption already has it." /></span>
        <input className="input" value={a.credit} maxLength={300} onChange={e => set({ credit: e.target.value })} placeholder="Clip from @name on Twitch"
               data-testid="agreement-credit" /></label>
      <div className="row wrap">
        <label className="fld">Starts<input className="input" type="date" required value={a.start} onChange={e => set({ start: e.target.value })} data-testid="agreement-start" /></label>
        <label className="fld"><span className="th-help">Ends<Help label="Ends" text="Leave it empty for an agreement with no end date. From the day after it ends, it counts as none." /></span>
          <input className="input" type="date" value={a.end} onChange={e => set({ end: e.target.value })} data-testid="agreement-end" /></label>
        {initial && <label className="fld"><span className="th-help">Revoked<Help label="Revoked" text="The day they took it back. From that day it counts as none, and Exports and Schedule warn." /></span>
          <input className="input" type="date" value={a.revoked} onChange={e => set({ revoked: e.target.value })} /></label>}
      </div>
      <label className="fld">Note<input className="input" value={a.note} maxLength={300} onChange={e => set({ note: e.target.value })}
        placeholder="Where they agreed: a DM, an email" /></label>
      <div className="row">
        <button className="btn primary" type="submit" disabled={busy || !a.platforms.length || !a.start} data-testid="agreement-save">
          {busy ? 'Saving…' : initial ? 'Save the agreement' : 'Add the agreement'}</button>
        <button className="btn ghost" type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  )
}
