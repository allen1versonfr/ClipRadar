import { useState } from 'react'
import { api } from '../../api/client'
import { TitlePrefs } from '../../api/schemas'
import { useConfirm } from '../../components/Confirm'
import { Seg } from '../../components/Seg'
import { Help, Tip } from '../../components/Tip'
import { useToast } from '../../components/Toasts'
import { usePoll } from '../../hooks/usePoll'

/** Settings › Titles and captions. Turning post-caption hashtags on or off changes the Hashtags
 *  preview, so onHashtags tells Settings to refresh it. */
export function TitlesPanel({ onHashtags }: { onHashtags: () => void }) {
  const toast = useToast()
  const confirm = useConfirm()
  const poll = usePoll(() => api(TitlePrefs, '/api/titles'), 60_000)
  // a choice shows at once, and the server's answer takes over once it's saved
  const [pending, setPending] = useState<Partial<TitlePrefs>>({})
  const t = poll.data && { ...poll.data, ...pending }
  async function save(patch: Partial<TitlePrefs> | { learn: boolean } | { forget: true }) {
    setPending(p => ({ ...p, ...patch }))
    try {
      await api(TitlePrefs, '/api/titles', patch)
      if ('hashtags' in patch) onHashtags()
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'err')
    }
    await poll.refresh()
    setPending({})
  }
  return (
    <section className="panel set" aria-labelledby="set-titles" data-testid="set-titles">
      <header><h2 id="set-titles">Titles and captions</h2></header>
      <p className="muted">Each clip gets two titles: A, the best line said or how chat reacted, and B, the same idea with the streamer's name. Titles only describe what's in the clip.</p>
      <div className="fld">Title on new clips
        <Seg label="Title on new clips" value={t?.pick ?? 'a'} onChange={v => void save({ pick: v === 'b' ? 'b' : 'a' })}
             options={[['a', 'A · best line or reaction'], ['b', "B · with the streamer's name"]]} />
      </div>
      <label className="chk" title="When several different chatters type the same short phrase about a moment, offer it as a title">
        <input type="checkbox" checked={t?.chat_titles ?? true} disabled={!t} onChange={e => void save({ chat_titles: e.target.checked })} />
        <span>Titles from what chat said</span>
      </label>
      {/* 5.42.0: the first sentence shows; the rest is behind the "?" */}
      <p className="fine">Only when at least three different chatters typed the same phrase.{' '}
        <Help label="Titles from what chat said" text={<>One viewer spamming, emote walls, F's, links, numbers and usernames never count. The actual phrase is offered as a title when it says something about the moment. On a Twitch VOD, the titles viewers gave the clips they made of the moment come before chat's phrase. A strong line said on stream still comes first.</>} /></p>
      <label className="chk">
        <input type="checkbox" checked={t?.hashtags ?? true} disabled={!t} onChange={e => void save({ hashtags: e.target.checked })} />
        <span>Add hashtags to post captions</span>
      </label>
      <p className="fine">Uses the known creator, game or category, and source platform. Your tags from Settings take priority. Hashtags can be switched off. You can edit every caption before posting.</p>
      <div className="row">
        <label className="chk grow">
          <input type="checkbox" checked={t?.learned?.enabled ?? true} disabled={!t} data-testid="titles-learn"
                 onChange={e => void save({ learn: e.target.checked })} />
          <span>Learn from how I change them</span>
        </label>
        <Help label="How titles and captions learn" text={'Each clip you keep is compared with the title and caption Clip Radar wrote for it: which title you go with (a line said on stream, what viewers called their clip, chat\'s phrase, title B, or your own), the ready-made titles you always replace, how you write titles (punctuation and an emoji you add), and what you take out of captions (the question, whose stream it is, the quote marks). Captions you change in Exports count too. After 5 clips, new titles and captions are written that way, for that streamer once they have 5 of their own. Nothing leaves this PC.'} />
      </div>
      {t?.learned?.enabled && <div className="fine" data-testid="titles-learned">
        {t.learned.need > 0
          ? <p>Learning from your clips: {t.learned.edits} so far, {t.learned.need} more before it changes anything.</p>
          : <>
              <p>Learned from {t.learned.edits} of your clips.{t.learned.learned.length === 0 ? ' Nothing to change yet: you keep them as they are.' : ''}</p>
              {t.learned.learned.length > 0 && <ul>{t.learned.learned.map(x => <li key={x}>{x}</li>)}</ul>}
            </>}
        {t.learned.edits > 0 && <Tip text="Forgets every title and caption you kept or changed. New clips get titles written as before.">
          <button className="btn sm ghost" data-testid="titles-forget" onClick={() => void (async () => {
            if (await confirm({ title: 'Forget how you change titles and captions?', body: 'New clips get titles and captions written as before, until it learns again.', ok: 'Forget' })) await save({ forget: true })
          })()}>Forget</button></Tip>}
      </div>}
    </section>
  )
}
