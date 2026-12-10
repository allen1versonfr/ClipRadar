import { useState } from 'react'
import { api } from '../../api/client'
import { Ref, Twitch, type Status } from '../../api/schemas'
import { MinScoreSelect, snapScore } from '../../components/ScoreSelect'
import { Seg } from '../../components/Seg'
import { useToast } from '../../components/Toasts'
import { go, liveUrl } from '../../handoff'
import { usePoll } from '../../hooks/usePoll'
import { getPref, renderOpts, setPref } from '../../prefs'
import { AUTO_DEFAULTS, AutoExportForm, type Choices } from './AutoExport'
import { Help } from '../../components/Tip'
import { PRESETS } from './VodCard'

// 5.35.0: what each mode does is its hint (it was a line under the choice)
export const MODES: Array<[string, string, string]> = [
  ['hands', 'Hands-free', 'Every moment is titled, checked and rendered with your style on its own. Finished clips appear in Exports.'],
  ['review', 'Review each clip', 'Moments wait for you in Moments. You keep the ones you want.'],
]
// how many clips (live.py FREQUENCY: the score a moment needs, and the time between two)
export const FREQS: Array<[string, string, string]> = [
  ['fewer', 'Fewer', 'Only the biggest moments, at least 2 minutes apart.'],
  ['normal', 'Normal', 'Clear moments, at least 45 seconds apart.'],
  ['more', 'More', 'Smaller moments too, at least 20 seconds apart.'],
  ['lots', 'Lots', 'Anything that stands out, however close together. Expect many clips to skip.']]
const loadTwitch = () => api(Twitch, '/api/twitch')

export function LiveCard({ status }: { status: Status | undefined }) {
  const toast = useToast()
  const pref = <T,>(k: string, d: T) => getPref<T>(k, d)
  const [src, setSrc] = useState(() => pref('liveSrc', ''))
  const [mode, setMode] = useState(() => pref('liveMode', 'hands'))
  const [freq, setFreq] = useState(() => pref('liveFreq', 'normal'))
  const [preset, setPreset] = useState(() => pref('livePreset', 'any'))
  const [minQ, setMinQ] = useState(() => pref('liveMinQ', '0'))
  const [length, setLength] = useState(() => pref('liveLength2', '0'))
  const [keep, setKeep] = useState(() => pref('liveKeep', false))
  const [saveVod, setSaveVod] = useState(() => pref('liveSaveVod', true))
  const [prepSongs, setPrepSongs] = useState(() => pref('livePrepSongs', true))
  const [auto, setAuto] = useState<Choices>(() => ({ ...AUTO_DEFAULTS, ...pref<Partial<Choices>>('liveAutoExport', {}) }))
  const changeAuto = (p: Partial<Choices>) => setAuto(cur => { const n = { ...cur, ...p }; setPref('liveAutoExport', n); return n })
  // 5.46.0: Replay: a video already on this PC, read as if it were live, to see what live clipping would clip
  const [replay, setReplay] = useState(() => pref('liveReplay', false))
  const [speed, setSpeed] = useState(() => pref('liveReplaySpeed', '4'))
  const [replaySrc, setReplaySrc] = useState(() => pref('liveReplaySrc', ''))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const twitch = usePoll(loadTwitch, 60_000).data
  const save = <T,>(k: string, set: (v: T) => void) => (v: T) => { set(v); setPref(k, v) }

  async function start() {
    const source = (replay ? replaySrc : src).trim().replace(/^"(.*)"$/, '$1')
    if (!source) return
    if (status?.ffmpeg === false) { toast('Download the missing tools first.', 'err'); return }
    setPref(replay ? 'liveReplaySrc' : 'liveSrc', source)
    setError('')
    setBusy(true)
    const opts = renderOpts()
    const delay = getPref('delay2', '')
    try {
      const v = await api(Ref, '/api/live/start', {
        source, length: Number(length), frequency: freq, events: getPref('events', true), hands_free: mode === 'hands',
        // 5.18.0: no waiting for an offline channel any more (Targets does that); Keep watching still waits for the next stream
        wait_for_live: false, keep_watching: keep, save_vod: saveVod, prep_songs: saveVod && prepSongs,
        auto_export: { ...auto, on: auto.on && saveVod }, opts, model: opts.whisper_model, language: opts.language,
        max_height: Number(getPref('maxh', '1080')), cookies: getPref('cookies', ''),
        chat_delay: delay === '' ? 'auto' : Number(delay), preset, emotes: getPref('useEmotes', true), min_quality: snapScore(minQ),
        ...(replay ? { replay: Number(speed) } : {}),
      })
      if (v.id) go(liveUrl(v.id))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
    setBusy(false)
  }

  const hk = status?.hotkey
  return (
    <section className="panel source" aria-labelledby="live-h">
      <header>
        <h2 id="live-h">Live stream</h2>
        <p className="muted">Clip a stream that's on air now.<Help label="Live stream" text="Clip a Twitch or YouTube stream that's on air now, so you can just watch. You can clip more than one at once. To clip a streamer as soon as they go live, add them under Targets." /></p>
      </header>
      {replay
        ? <input className="input" aria-label="Video to replay" placeholder="A video file, or a past broadcast you've opened before"
                 spellCheck={false} autoComplete="off" value={replaySrc} onChange={e => save('liveReplaySrc', setReplaySrc)(e.target.value)}
                 onKeyDown={e => { if (e.key === 'Enter') void start() }} data-testid="live-replay-src" />
        : <input className="input" aria-label="Twitch channel or YouTube livestream" placeholder="twitch.tv/name, or a YouTube live link"
                 spellCheck={false} autoComplete="off" value={src} onChange={e => save('liveSrc', setSrc)(e.target.value)}
                 onKeyDown={e => { if (e.key === 'Enter') void start() }} />}
      <div className="row wrap">
        <label className="chk"><input type="checkbox" checked={replay} onChange={e => save('liveReplay', setReplay)(e.target.checked)} data-testid="live-replay" />
          <span><span className="chk-head">Replay a saved video<Help label="Replay a saved video" text="Reads a video already on this PC as if it were live, with the settings below, to see what live clipping would have clipped. Use a video file or the link of a past broadcast you've opened before. Its saved chat is read along with it. The live page's times are real seconds: at 4×, a minute of the video goes by in 15 s." /></span></span></label>
        {replay && <label>Speed
          <select className="input" value={speed} onChange={e => save('liveReplaySpeed', setSpeed)(e.target.value)} data-testid="live-replay-speed">
            <option value="1">1× (as live)</option><option value="2">2×</option><option value="4">4×</option><option value="8">8×</option>
          </select></label>}
      </div>
      <div className="fld">Mode
        <Seg label="Mode" value={mode} options={MODES} onChange={save('liveMode', setMode)} />
      </div>
      <div className="form-grid two">
        <div className="fld span2">How many clips<Seg label="How many clips" value={freq} options={FREQS} onChange={save('liveFreq', setFreq)} /></div>
        <label>Stream type
          <select className="input" value={preset} onChange={e => save('livePreset', setPreset)(e.target.value)}>
            {PRESETS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label>Lowest score
          <MinScoreSelect label="Lowest score" value={minQ} onChange={v => save('liveMinQ', setMinQ)(String(v))} />
        </label>
        <label>Clip length
          <select className="input" value={length} onChange={e => save('liveLength2', setLength)(e.target.value)}>
            <option value="0">Auto (15–120 s)</option><option value="20">20 s</option><option value="30">30 s</option>
            <option value="45">45 s</option><option value="60">60 s</option><option value="90">90 s</option><option value="120">2 min</option>
          </select>
        </label>
      </div>
      {!replay && <>
      <label className="chk"><input type="checkbox" checked={keep} onChange={e => save('liveKeep', setKeep)(e.target.checked)} />
        <span>Keep watching after the stream ends<small>Waits for the channel's next stream and starts again.</small></span></label>
      <label className="chk"><input type="checkbox" checked={saveVod} onChange={e => save('liveSaveVod', setSaveVod)(e.target.checked)} />
        <span><span className="chk-head">Save the whole stream<Help label="Save the whole stream" text="Keeps the full recording and saves it as one video when the stream ends, ready in Export VOD. About 3 GB an hour at 1080p." /></span>
          <small>Ready in Export VOD when it ends.</small></span></label>
      <label className="chk"><input type="checkbox" checked={saveVod && prepSongs} disabled={!saveVod}
                                    onChange={e => save('livePrepSongs', setPrepSongs)(e.target.checked)} data-testid="live-songs" />
        <span><span className="chk-head">Recognise songs while recording{saveVod && <Help label="Recognise songs while recording" text="Each song that plays is recognised in the background as the stream goes on, so the saved stream opens in Export VOD with its music found and its songs named, ready to erase. Sends a few 12-second samples of each song to Shazam." />}</span>
          <small>{saveVod ? 'Songs named, ready to erase.' : 'Needs Save the whole stream.'}</small></span></label>
      <AutoExportForm c={auto} onChange={changeAuto} needsVod={!saveVod} testid="live-auto" />
      </>}
      {!replay && <p className="fine">
        {twitch?.signed_in
          ? twitch.turbo ? <>Signed in to Twitch as <b>{twitch.login}</b> with Turbo: recordings come without ads.</>
            : <>Signed in to Twitch as <b>{twitch.login}</b>. Without Turbo or a sub, ad breaks are left out of the recording.</>
          : <>Ad breaks are left out of recordings. <a href="#settings/twitch">Sign in to Twitch</a> with Turbo for an ad-free stream.</>}
      </p>}
      {!replay && (hk?.registered || !saveVod) && <p className="fine">{hk?.registered ? `Press ${hk.keys ?? ''} anywhere to clip the last 30 seconds. ` : ''}{saveVod ? '' : 'Only the last 15 minutes of the stream are kept on disk.'}</p>}
      {error && <p className="err-tx" role="alert">{error}</p>}
      <footer><button className="btn" disabled={busy} onClick={() => void start()}>{replay ? 'Start replay' : 'Start live clipping'}</button></footer>
    </section>
  )
}
