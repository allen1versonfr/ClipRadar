import { ClipLengthRange, lengthRange } from '../../components/ClipLengthRange'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client'
import { type Target, type TargetAlerts, Targets, type TargetSettings } from '../../api/schemas'
import { RecBadge } from '../../components/RecBadge'
import { Seg } from '../../components/Seg'
import { MinScoreSelect, snapScore } from '../../components/ScoreSelect'
import { Help } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { liveUrl } from '../../handoff'
import { usePoll } from '../../hooks/usePoll'
import { getPref, renderOpts } from '../../prefs'
import { FREQS } from './LiveCard'
import { AUTO_DEFAULTS, AutoExportForm, type Choices } from './AutoExport'
import { PRESETS } from './VodCard'

/** What Live clipping sends besides a target's own settings: your render style, captions model and the rest. Sent to
 *  every target each time Home opens, so a target clips with the style you use now. */
function liveParams() {
  const o = renderOpts()
  const delay = getPref('delay2', '')
  return { opts: o, model: o.whisper_model, language: o.language, max_height: Number(getPref('maxh', '1080')),
    cookies: getPref('cookies', ''), chat_delay: delay === '' ? 'auto' : Number(delay), emotes: getPref('useEmotes', true),
    events: getPref('events', true) }
}

/** A new target starts with the settings Live stream is on. */
function liveDefaults(): TargetSettings {
  return { frequency: getPref('liveFreq', 'normal'),
    preset: getPref('livePreset', 'any'), min_quality: snapScore(getPref('liveMinQ', '0')), length: Number(getPref('liveLength2', '0')),
    ...getPref<{ min_len?: number; max_len?: number }>('liveLengthRange', {}),
    save_vod: getPref('liveSaveVod', true), prep_songs: getPref('livePrepSongs', true), alert: true,
    auto_export: { ...AUTO_DEFAULTS, ...getPref<Partial<Choices>>('liveAutoExport', {}) } }
}

const load = () => api(Targets, '/api/targets')

/** Home › Targets (5.5): streamers Clip Radar starts clipping on its own as soon as they go live. */
export function TargetsCard() {
  const toast = useToast()
  const { data, error: failed, refresh } = usePoll(useCallback(load, []), 10_000)
  const [src, setSrc] = useState('')
  const [error, setError] = useState('')
  const [open, setOpen] = useState('')
  const [adding, setAdding] = useState(false)
  const list = data?.targets ?? []
  // a target clips with the render style and captions you use now
  useEffect(() => { void api(Targets, '/api/targets/update', { id: '*', params: liveParams() }).catch(() => {}) }, [])

  async function add() {
    const source = src.trim()
    if (!source) return
    setError('')
    try {
      await api(Targets, '/api/targets/add', { source, settings: liveDefaults(), params: liveParams() })
      setSrc('')
      await refresh()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }
  async function change(t: Target, patch: Record<string, unknown>) {
    try { await api(Targets, '/api/targets/update', { id: t.id, ...patch }); await refresh() } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
  }
  async function remove(t: Target) {
    try { await api(Targets, '/api/targets/remove', { id: t.id }); await refresh() } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
  }

  return (
    <section className="targets" aria-labelledby="targets-h" data-testid="targets">
      <header>
        <h2 id="targets-h" className="display">Watching for</h2>
        <Help label="Watching for" text="Streamers Clip Radar watches for you (Targets). As soon as one goes live it starts clipping them on its own, with their settings, and starts again on their next stream. With Export the stream when it's saved on, each stream is also exported on its own once it ends, its songs erased. Clip Radar has to be open." />
        <button className="btn sm" aria-expanded={adding} onClick={() => setAdding(!adding)} data-testid="target-new">{adding ? 'Done' : 'Add'}</button>
      </header>
      {adding && <div className="row">
        <input className="input grow" aria-label="Streamer to add: a Twitch channel or a YouTube channel" data-testid="target-input" autoFocus
               placeholder="twitch.tv/name or youtube.com/@name" spellCheck={false} autoComplete="off" value={src}
               onChange={e => setSrc(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') void add() }} />
        <button className="btn" onClick={() => void add()} disabled={!src.trim()} data-testid="target-add">Add</button>
      </div>}
      {error && <p className="err-tx" role="alert">{error}</p>}
      {!data ? <p className={failed ? 'err-tx small' : 'muted small'}>{failed ? `Couldn't list who you're watching for: ${failed}` : 'Loading…'}</p>
        : list.length === 0
        ? <p className="muted small" data-testid="targets-empty">Nobody yet. Add a streamer and they're clipped every time they go live.</p>
        : <ul className="targets-list" aria-label="Watching for">
          {list.map(t => {
            const name = t.name || t.channel
            return (
              <li key={t.id} className={`target${!t.on ? ' off' : !t.live && !t.session ? ' idle' : ''}`} data-testid="target">
                <div className="target-row">
                  <span className={`dot ${!t.on ? 'off' : t.live ? 'live' : 'idle'}`} aria-hidden />
                  <div className="target-main">
                    <a className="ellipsis target-name name-link" href={`#streamers/${encodeURIComponent(name.replace(/^@/, '').toLowerCase())}`}
                       title={`${t.source}: open ${name}'s page`} data-testid="target-page"><b>{name}</b></a>
                    <span className="small target-note" data-testid="target-note">{t.note}{t.alert_error ? ` ${t.alert_error}` : ''}{t.next ? ` ${t.next}` : ''}</span>
                    {t.session && <RecBadge vod={t.vod} active={t.recording} compact />}
                  </div>
                  {t.session && <a className="btn sm" href={liveUrl(t.session)}>Open</a>}
                  <button className="btn sm ghost" aria-expanded={open === t.id} aria-label={`Settings for ${name}`} onClick={() => setOpen(open === t.id ? '' : t.id)}
                          data-testid="target-edit">Settings</button>
                </div>
                {open === t.id && <div className="target-more">
                  <div className="target-top">
                    <label className="chk inline"><input type="checkbox" checked={t.on} aria-label={`Watch ${name}`} data-testid="target-on"
                           onChange={e => void change(t, { on: e.target.checked })} /><span>Watch<small>{t.platform === 'youtube' ? 'YouTube' : 'Twitch'}. Off: not clipped when they go live.</small></span></label>
                    <button className="btn sm ghost" aria-label={`Remove ${name}`} onClick={() => void remove(t)}>Remove</button>
                  </div>
                  <TargetSettingsForm s={t.settings} name={name} onChange={p => change(t, { settings: p })} />
                </div>}
              </li>
            )
          })}
        </ul>}
      {data && <AlertsForm a={data.alerts} onSaved={refresh} />}
    </section>
  )
}

function TargetSettingsForm({ s, name, onChange }: { s: TargetSettings; name: string; onChange: (p: Partial<TargetSettings> | { auto_export: Partial<Choices> }) => Promise<void> }) {
  return (
    <div className="target-set" data-testid="target-settings">
      <div className="form-grid two">
        <div className="fld">How many clips<Seg label={`How many clips for ${name}`} value={s.frequency} options={FREQS} onChange={v => onChange({ frequency: v })} /></div>
        <label>Stream type
          <select className="input" value={s.preset} onChange={e => onChange({ preset: e.target.value })}>
            {PRESETS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label>Lowest score
          <MinScoreSelect label="Lowest score" value={s.min_quality} onChange={v => onChange({ min_quality: v })} />
        </label>
        <ClipLengthRange value={lengthRange(s.length, s)} commitOnly
                         onChange={([min_len, max_len]) => onChange({ length: 0, min_len, max_len })} />
      </div>
      <label className="chk"><input type="checkbox" checked={s.save_vod} onChange={e => onChange({ save_vod: e.target.checked })} data-testid="target-vod" />
        <span>Save the whole stream<small>Keeps the full recording and saves it as one video when the stream ends, ready in Export VOD. About 3 GB an hour at 1080p.</small></span></label>
      <label className="chk"><input type="checkbox" checked={s.save_vod && s.prep_songs} disabled={!s.save_vod}
                                    onChange={e => onChange({ prep_songs: e.target.checked })} data-testid="target-songs" />
        <span>Recognise songs while recording<small>{s.save_vod ? 'Each song that plays is recognised in the background as the stream goes on, so the saved stream opens in Export VOD with its music found and its songs named, ready to erase. Sends a few 12-second samples of each song to Shazam.'
          : 'Needs Save the whole stream.'}</small></span></label>
      <label className="chk"><input type="checkbox" checked={s.alert} onChange={e => onChange({ alert: e.target.checked })} data-testid="target-alert" />
        <span>Alert me when they go live<small>Tells you the way chosen under Alerts above, once for each stream. Off: they're still clipped, without telling you.</small></span></label>
      <AutoExportForm c={s.auto_export} onChange={p => onChange({ auto_export: p })} needsVod={!s.save_vod} name={name} testid="target-auto" />
    </div>
  )
}

/** 5.23.0: how you're told a target went live: a Windows notification, a message in Clip Radar, a Discord channel. */
function AlertsForm({ a, onSaved }: { a: TargetAlerts; onSaved: () => Promise<unknown> }) {
  const toast = useToast()
  const [hook, setHook] = useState(a.discord)
  const [err, setErr] = useState('')
  useEffect(() => { setHook(a.discord) }, [a.discord])
  async function save(patch: Partial<TargetAlerts>) {
    setErr('')
    try { await api(Targets, '/api/targets/alerts', patch); await onSaved() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  async function test() {
    setErr('')
    try {
      const r = await api(Targets, '/api/targets/alerts', { test: true })
      const d = r.tested?.discord
      toast(typeof d === 'string' ? d : 'Test alert sent' + (d ? ', and to Discord.' : '.'), typeof d === 'string' ? 'err' : '')
      await onSaved()
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  return (
    <details className="target-alerts" data-testid="target-alerts">
      <summary className="small">Alerts: {[a.desktop && 'Windows notification', a.app && 'in Clip Radar', a.discord && 'Discord']
        .filter(Boolean).join(', ') || 'none'}</summary>
      <div className="row wrap">
        <label className="chk inline"><input type="checkbox" checked={a.desktop} data-testid="alert-desktop" onChange={e => void save({ desktop: e.target.checked })} />
          <span className="small">Windows notification</span></label>
        <Help label="Windows notification" text="A notification in the corner of the screen, and in Windows' notification centre, even with Clip Radar hidden in the notification area. Clip Radar has to be open." />
        <label className="chk inline"><input type="checkbox" checked={a.app} data-testid="alert-app" onChange={e => void save({ app: e.target.checked })} />
          <span className="small">In Clip Radar</span></label>
        <Help label="In Clip Radar" text="A message at the bottom of Clip Radar's window, on whatever screen is open, with a button to open their live clipping." />
        <label className="chk inline"><input type="checkbox" checked={a.trouble} data-testid="alert-trouble" onChange={e => void save({ trouble: e.target.checked })} />
          <span className="small">Also when a recording goes wrong</span></label>
        <Help label="Also when a recording goes wrong" text="Tells you the same ways when a live recording gets no new video for 3 minutes (and when it's back), stops because of an error, or the disk is running out of room for the full stream. For every stream you record, targets or not." />
      </div>
      <div className="row">
        <input className="input grow" aria-label="Discord webhook for alerts" data-testid="alert-discord" placeholder="Discord webhook (optional)"
               spellCheck={false} autoComplete="off" value={hook} onChange={e => setHook(e.target.value)}
               onBlur={() => { if (hook.trim() !== a.discord) void save({ discord: hook.trim() }) }} />
        <Help label="Discord webhook for alerts" text="A message in a Discord channel (on your phone too) when a target goes live, with the link to the stream. In Discord: Server settings › Integrations › Webhooks › New Webhook › Copy Webhook URL, and paste it here. Leave it empty for none." />
        <button className="btn sm" data-testid="alert-test" onClick={() => void test()}>Send a test</button>
      </div>
      {err && <p className="err-tx" role="alert">{err}</p>}
    </details>
  )
}
