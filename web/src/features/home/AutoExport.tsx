import type { AutoExport as Choices } from '../../api/schemas'
import { Help, Tip } from '../../components/Tip'
import { Seg } from '../../components/Seg'
import { QUALITY, SIZES } from '../vodexport/VodExportView'

export type { Choices }

export const AUTO_DEFAULTS: Choices = { on: false, music: 'erase', everywhere: true, claim_check: true, words: 'off',
  size: 'source', quality: 'balanced', youtube: false, segments: false }

// what each choice does, shown when the pointer rests on it
const MUSIC: Array<[string, string, string]> = [
  ['erase', 'Erase songs', 'Each music stretch is dealt with the way Export VOD suggests: the song erased (talking and game sound stay) where the song eraser is installed or the song was recognised, muted otherwise.'],
  ['mute', 'Mute all music', 'Every stretch where music plays is silent in the export, talking and all. Quickest, and nothing of a song is left.'],
  ['off', 'Leave it', 'The music stays as it is. Only the flagged words (if checked) change.']]
const WORDS: Array<[string, string, string]> = [
  ['off', "Don't check", 'Nothing is listened to for words. The quickest.'],
  ['mute', 'Mute', 'The whole stream is heard (Whisper, which takes a while for a long stream), and the flagged words in the categories Settings › Content check mutes are silent.'],
  ['bleep', 'Bleep', 'Like Mute, with a 1 kHz bleep over each flagged word.']]

/** Export when saved (5.18.0): the saved stream exported on its own once the stream ends, with its songs dealt with.
 *  Used by Home › Live stream and each target (Home › Targets). needsVod: Save the whole stream is off. */
export function AutoExportForm({ c, onChange, needsVod, name, testid = 'auto-export' }: {
  c: Choices; onChange: (patch: Partial<Choices>) => void; needsVod: boolean; name?: string; testid?: string
}) {
  const on = c.on && !needsVod
  const of = name ? ` for ${name}` : ''
  return (
    <div className="auto-export" data-testid={testid}>
      <label className="chk"><input type="checkbox" checked={on} disabled={needsVod} data-testid={`${testid}-on`}
                                    onChange={e => onChange({ on: e.target.checked })} />
        <span>Export the stream when it's saved<small>{needsVod ? 'Needs Save the whole stream.'
          : "As soon as the stream ends and is saved, it's exported on its own with the choices below, the way Export VOD would: songs found while recording are erased or muted, and the file goes in VODs › Exported VODs. Export VOD shows it as it goes, and you can cancel it there. Once it's done, the finished video takes the recording's place on Export VOD's list; the recording stays on this PC."}</small></span></label>
      {on && <div className="auto-export-set" data-testid={`${testid}-set`}>
        <div className="fld">Music<Seg label={`Music${of}`} value={c.music} options={MUSIC} onChange={v => onChange({ music: v as Choices['music'] })} /></div>
        {c.music !== 'off' && <>
          <label className="chk"><input type="checkbox" checked={c.everywhere} onChange={e => onChange({ everywhere: e.target.checked })} />
            <span>Look for songs everywhere<small>Also listens for songs quiet under talking, a sample every 30 seconds, and finds each recognised song everywhere it plays. What YouTube still catches is mostly these. Adds a few minutes for each hour of stream.</small></span></label>
          <label className="chk"><input type="checkbox" checked={c.claim_check} onChange={e => onChange({ claim_check: e.target.checked })} />
            <span>Check the erased songs with Shazam<small>After erasing, every song stretch is checked again, and seconds where Shazam still knows the song are muted. YouTube has its own check, so it can still catch a song Shazam misses.</small></span></label>
        </>}
        <div className="fld">Flagged words<Seg label={`Flagged words${of}`} value={c.words} options={WORDS} onChange={v => onChange({ words: v as Choices['words'] })} /></div>
        <div className="row wrap"><span className="muted">Size<Help label="Size" text="Original copies the picture as it is, the quickest by far. Any other size makes every frame again, which takes much longer." /></span>
          <Seg label={`Size${of}`} value={c.size} options={SIZES} onChange={v => onChange({ size: v as Choices['size'] })} /></div>
        {c.size !== 'source' && <div className="row wrap"><span className="muted">Quality<Help label="Quality" text="How hard the encoder works on each frame when the picture is made again." /></span>
          <Seg label={`Quality${of}`} value={c.quality} options={QUALITY} onChange={v => onChange({ quality: v as Choices['quality'] })} /></div>}
        <label className="chk"><input type="checkbox" checked={c.youtube} onChange={e => onChange({ youtube: e.target.checked })} data-testid={`${testid}-yt`} />
          <span>Then put it in YouTube Studio<small>Clip Radar's own browser window fills it in with Settings › YouTube's choices. Publish is left to you, since nobody has watched the export yet. Needs Microsoft Edge or Google Chrome.</small></span></label>
        {/* 5.33.0: Export VOD's Suggest segments, on its own once the export is made */}
        <Tip text="Once it's exported, Clip Radar splits the stream into its parts (a game, a react, just chatting) the way Suggest segments on Export VOD does, so they're waiting for you there to tick and send to Segments. It listens to the whole stream, which takes a while on a long one (minutes on a graphics card, longer on the processor). Clips always go first: it pauses while any clip is rendering or waiting to.">
          <label className="chk"><input type="checkbox" checked={c.segments} onChange={e => onChange({ segments: e.target.checked })} data-testid={`${testid}-segments`} />
            <span>Then suggest segments<small>The stream split into its parts on its own, ready on Export VOD. Clips go first.</small></span></label>
        </Tip>
      </div>}
    </div>
  )
}
