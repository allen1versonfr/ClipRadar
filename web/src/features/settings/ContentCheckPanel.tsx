import { useState, type ChangeEvent } from 'react'
import { api } from '../../api/client'
import { Safety } from '../../api/schemas'
import { Seg } from '../../components/Seg'
import { Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { usePoll } from '../../hooks/usePoll'
import { SEV } from '../review/checks'

const SENS: Array<[string, string]> = [['all', 'Everything'], ['skip_mild', 'Skip mild'], ['serious', 'Only serious']]
const SENS_HINT: Record<string, string> = {
  all: 'Flags everything it knows, swearing included.',
  skip_mild: 'Leaves out swearing and gambling talk.',
  serious: 'Only slurs, self-harm or harassment, personal info and your own words.',
}
const CENSOR: Array<[string, string]> = [['off', 'Just flag it'], ['mask', 'Hide in captions'], ['mute', 'Mute it'], ['bleep', 'Bleep it']]
const CENSOR_HINT: Record<string, string> = {
  off: 'Clips are flagged in Moments and Exports. Nothing is changed.',
  mask: 'Flagged words show as f*** in captions and titles. The audio is left alone.',
  mute: 'Flagged words are hidden in captions and silenced in the audio.',
  bleep: 'Flagged words are hidden in captions and bleeped in the audio.',
}

/** 5.28.0: what it learned from your taken-down posts, with Forget on each learned word. */
function Taught({ c, onForget, onReset }: { c: Safety; onForget: (term: string) => void; onReset: () => void }) {
  const t = c.taught
  const n = (k: number, one: string) => `${k} ${one}${k === 1 ? '' : 's'}`
  return (
    <div className="fld" data-testid="sf-taught">
      <span className="hint">
        {t.removed === 0
          ? 'No posts marked as taken down yet. In Results, pick a post that was and say so; Find links in TikTok Studio marks the ones Studio shows as a violation.'
          : `${n(t.removed, 'post')} taken down or held back, ${n(t.kept, 'post')} that stayed up to compare with.`}
        {t.removed > 0 && t.removed < 2 && ' It learns once 2 posts were taken down.'}
        {t.removed >= 2 && !t.ready_words && ` Words are learned once ${5 - t.kept > 0 ? 5 - t.kept : 0} more posts have been up 2 days, so your usual words aren't taken for the reason.`}
      </span>
      {t.bumps.length > 0 && <span className="hint">Counts more serious now: {t.bumps.map(b => `${b.label} (${n(b.posts, 'post')})`).join(', ')}.</span>}
      {t.words.length > 0 && (
        <div className="chips" role="list" aria-label="Learned words">
          {t.words.map(w => (
            <span key={w.term} className="chip" role="listitem">
              <span>{w.term}</span><span className="muted small"> · {n(w.posts, 'post')}</span>
              <Tip text="Forget this word: it isn't flagged any more, and isn't learned again.">
                <button className="ibtn" aria-label={`Forget ${w.term}`} onClick={() => onForget(w.term)}>×</button>
              </Tip>
            </span>
          ))}
        </div>
      )}
      {c.unlearn.length > 0 && (
        <Tip start text={`Words you told it to forget (${c.unlearn.join(', ')}) can be learned again.`}>
          <button className="btn sm ghost" onClick={onReset}>Learn forgotten words again ({c.unlearn.length})</button>
        </Tip>
      )}
    </div>
  )
}

/** Settings › Content check: the same settings, and the same server, as the current UI's. */
export function ContentCheckPanel() {
  const toast = useToast()
  const [fetching, setFetching] = useState(false)              // the picture check's models: ask often while they download
  const poll = usePoll(() => api(Safety, '/api/safety').then(d => { setFetching(d.picture_state.downloading); return d }), fetching ? 1000 : 60_000)
  // a choice shows at once, and the server's answer takes over once it's saved
  const [pending, setPending] = useState<Partial<Safety>>({})
  const [custom, setCustom] = useState<string>()
  const c = poll.data && { ...poll.data, ...pending }

  async function save(patch: Partial<Safety> | { custom: string }) {
    setPending(p => ({ ...p, ...(patch as Partial<Safety>) }))
    try {
      await api(Safety, '/api/safety', patch)
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
    await poll.refresh()
    setPending({})
  }
  const toggle = (k: keyof Safety) => (e: ChangeEvent<HTMLInputElement>) => void save({ [k]: e.target.checked })

  return (
    <section className="panel set" aria-labelledby="set-safety" data-testid="set-safety">
      <header className="row">
        <h2 id="set-safety" className="grow">Content check</h2>
        <label className="chk"><input type="checkbox" checked={c?.enabled ?? true} disabled={!c} onChange={toggle('enabled')} /><span>Check clips</span></label>
      </header>
      <p className="muted">Checks what each clip says, the text on its screen, its title and its post caption for things that get TikTok videos taken down or held back, before anything is posted.</p>
      {c?.enabled && (
        <>
          <div className="table-scroll"><table className="table compact static sf-table" data-testid="sf-table">
            <thead><tr><th>Look for</th><th className="c">Check</th><th className="c">Censor</th></tr></thead>
            <tbody>
              {c.category_info.map(k => {
                const on = !!c.categories[k.key]
                return (
                  <tr key={k.key}>
                    <td><Tip start text={k.hint || undefined}><span tabIndex={k.hint ? 0 : undefined}>{k.label}</span></Tip>
                      <span className="muted small"> · {SEV[k.severity] ?? ''}</span>
                      {k.learned > 0 && <Tip start text={`${k.learned} of your posts that were taken down had this, so it now counts one step more serious (Mild is Medium, Medium is Serious).`}>
                        <span className="muted small" tabIndex={0} data-testid={`sf-learned-${k.key}`}> · learned: one step more serious</span></Tip>}</td>
                    <td className="c"><label className="cell-chk"><input type="checkbox" aria-label={`Check ${k.label}`} checked={on}
                      onChange={e => void save({ categories: { ...c.categories, [k.key]: e.target.checked } })} /></label></td>
                    <td className="c"><label className="cell-chk"><input type="checkbox" aria-label={`Censor ${k.label}`} disabled={!on} checked={c.censor_categories.includes(k.key)}
                      onChange={e => void save({ censor_categories: e.target.checked ? [...new Set([...c.censor_categories, k.key])]
                        : c.censor_categories.filter(x => x !== k.key) })} /></label></td>
                  </tr>
                )
              })}
            </tbody>
          </table></div>
          <div className="fld">Sensitivity
            <Seg label="Sensitivity" value={c.sensitivity} options={SENS} onChange={v => void save({ sensitivity: v as Safety['sensitivity'] })} />
            <span className="hint">{SENS_HINT[c.sensitivity]}</span>
          </div>
          <div className="fld">When something is flagged
            <Seg label="When something is flagged" value={c.censor} options={CENSOR} onChange={v => void save({ censor: v as Safety['censor'] })} />
            <span className="hint">{CENSOR_HINT[c.censor]}</span>
          </div>
          {c.censor === 'mute' && (
            <Tip start text={c.voice_available
              ? 'Takes out only voices for the moment a word is muted, so the game and music play on. Someone singing in a song drops out too. Adds a few seconds to a clip for each word. Switched off, everything goes silent for that moment. Export VOD and Segments always go silent.'
              : 'Needs the music remover: get it in Settings › Downloads and tools. Until then, everything goes silent for the moment a word is muted.'}>
              <label className="chk"><input type="checkbox" checked={c.mute_voice && c.voice_available} disabled={!c.voice_available}
                                            onChange={toggle('mute_voice')} /><span>Keep the game sound under muted words</span></label>
            </Tip>)}
          <Tip start text={c.screen_available
            ? "Reads the words written on screen too (a chat overlay, alerts, usernames, a website, an email or address), a frame every 2 seconds, with Windows' own text reader. It adds a few seconds to Check now and to each render. For what the picture itself shows, turn on Look at the picture."
            : "Needs Windows 10 or 11: it uses Windows' own text reader. It isn't there on this computer, so only words said, the title and the caption are checked."}>
            <label className="chk"><input type="checkbox" checked={c.screen && c.screen_available} disabled={!c.screen_available}
                                          onChange={toggle('screen')} /><span>Read the text on screen</span></label>
          </Tip>
          <Tip start text={`Looks at a frame every 2 seconds for a real gun, smoking or vaping, and nudity. A game's guns aren't flagged. It misses small things, like a gun across the room or a cigarette far from the camera, so no flag doesn't mean it's clear. It takes about 5 seconds for each minute of clip, sometimes up to 30, in Check now and when a clip exports. It uses the processor, not the graphics card. Turning it on downloads ${c.picture_state.mb || 209} MB once. Nothing leaves this computer.`}>
            <label className="chk"><input type="checkbox" checked={c.picture} onChange={toggle('picture')} /><span>Look at the picture</span></label>
          </Tip>
          {c.picture && pending.picture === undefined && !c.picture_state.ready && (c.picture_state.downloading
            ? <div className="row" data-testid="sf-picture-dl">
                <span className="meter" role="progressbar" aria-label="Downloading the picture check" aria-valuemin={0} aria-valuemax={100}
                      aria-valuenow={Math.round(c.picture_state.part * 100)}><i style={{ width: `${Math.round(c.picture_state.part * 100)}%` }} /></span>
                <span className="muted small">Downloading, {Math.round(c.picture_state.part * 100)}%</span>
              </div>
            : <div className="row wrap" data-testid="sf-picture-dl">
                <span className="hint">{c.picture_state.error ? `The download didn't work: ${c.picture_state.error}` : "Its download isn't finished, so pictures aren't looked at yet."}</span>
                <button className="btn sm" onClick={() => void save({ picture: true })}>{c.picture_state.error ? 'Try the download again' : 'Finish the download'}</button>
              </div>)}
          <h3 className="sub">Reviewing flags</h3>
          <label className="chk"><input type="checkbox" checked={c.auto} onChange={toggle('auto')} /><span>Check clips by themselves</span></label>
          <div className="fld">Show flags
            <Seg label="Show flags" value={c.notify} options={[['now', 'Right away'], ['later', 'Collect in the Flagged tab']]}
                 onChange={v => void save({ notify: v as Safety['notify'] })} />
          </div>
          <div className="fld">Rendering a clip with flags you haven't reviewed
            <Seg label="Rendering a clip with flags you haven't reviewed" value={c.export_flagged}
                 options={[['ask', 'Ask me first'], ['block', 'Not until reviewed'], ['allow', 'Just render it']]}
                 onChange={v => void save({ export_flagged: v as Safety['export_flagged'] })} />
          </div>
          <label className="chk"><input type="checkbox" checked={c.remember_dismissed} onChange={toggle('remember_dismissed')} /><span>Remember flags I dismiss</span></label>
          <label className="chk"><input type="checkbox" checked={c.auto_recheck} onChange={toggle('auto_recheck')} /><span>Check a clip again after I edit or fix it</span></label>
          <h3 className="sub">Learning from posts that were taken down</h3>
          <Tip start text="When TikTok or YouTube takes a post down or holds it back (mark it in Results, or Find links in TikTok Studio reads it), the check learns from what that post said: words that keep coming up in those posts and not in the ones that stayed up get flagged, and a kind of flag they had counts one step more serious.">
            <label className="chk"><input type="checkbox" checked={c.learn_takedowns} onChange={toggle('learn_takedowns')} /><span>Learn from posts that were taken down</span></label>
          </Tip>
          {c.learn_takedowns && <Taught c={c} onForget={term => void save({ unlearn: [...c.unlearn, term] })}
                                        onReset={() => void save({ unlearn: [] })} />}
          <label className="fld">Your own blocked words
            <textarea className="input" rows={2} placeholder="Your real name, your town, a friend's gamertag… separated by commas"
                      value={custom ?? c.custom.join(', ')} onChange={e => setCustom(e.target.value)}
                      onBlur={() => { if (custom !== undefined && custom !== c.custom.join(', ')) void save({ custom }).then(() => setCustom(undefined)); else setCustom(undefined) }} />
            <span className="hint">Always treated as serious. Use it to keep personal details out of clips.</span>
          </label>
        </>
      )}
      <p className="fine">The check reads words: said, written on screen, in the title and caption. With Look at the picture on, it also looks for a few things a picture shows. It misses some and can't recognise music, so it's a safety net, not a guarantee.</p>
    </section>
  )
}
