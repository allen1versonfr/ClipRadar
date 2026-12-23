// 7TV emotes in a title (6.26.0, src/titleemotes.py): written :KEKW:, drawn as a picture among the words.

/** The same marks as the render's (titleemotes.MARK): "at 10:30:45" isn't one. */
const MARK = /(?<![A-Za-z0-9]):(?=[^:\s]*[A-Za-z])([A-Za-z0-9_\-()&'!.]{2,40}):(?![A-Za-z0-9])/g
/** Pictures in one title; any more are written as their names (render.EMOTE_KEYS). */
export const MOST_EMOTES = 6
/** An emote's height, share of the font size (render.EMOTE_H). */
export const EMOTE_H = 0.92
const AT = 0xE000

/** The title in words only: where a picture can't go (posts, lists), an emote is its name. */
export const plainTitle = (t: string) => t.includes(':') ? t.replace(MARK, '$1') : t

export type Pic = CanvasImageSource & { naturalWidth: number; naturalHeight: number }
/** The title with each emote that has a picture as one character that says how wide it is, and those pictures in order
 *  (render.emote_marks). */
export function emoteMarks(title: string, pic: (name: string) => Pic | null): { text: string; pics: Pic[] } {
  const pics: Pic[] = []
  if (!title.includes(':')) return { text: title, pics }
  const text = title.replace(MARK, (_m, name: string) => {
    const p = pics.length < MOST_EMOTES ? pic(name) : null
    if (!p) return name
    pics.push(p)
    return String.fromCharCode(AT + Math.max(8, Math.min(80, Math.round(16 * p.naturalWidth / Math.max(1, p.naturalHeight)))))
  })
  return { text, pics }
}
/** How wide the emote a character stands for is, in font sizes; 0 for any other character. */
export const emoteWidth = (c: string) => { const n = c.charCodeAt(0) - AT; return n > 0 && n <= 80 ? n / 16 * EMOTE_H : 0 }

// pictures by video and name, asked for once and kept while the app is open
const got = new Map<string, { img: HTMLImageElement; ok: boolean; failed: number }>()
/** The picture a title's :name: is drawn with (the one the render uses), null until it's here. One that couldn't be had is
 *  asked for again after a minute. */
export function emotePicture(pid: string, name: string): HTMLImageElement | null {
  const key = `${pid}|${name}`
  let e = got.get(key)
  if (!e || (e.failed && Date.now() - e.failed > 60_000)) {
    const made = { img: new Image(), ok: false, failed: 0 }
    made.img.onload = () => { made.ok = made.img.naturalWidth > 0 }
    made.img.onerror = () => { made.failed = Date.now() }
    made.img.src = `/api/title-emotes/picture?name=${encodeURIComponent(name)}&pid=${encodeURIComponent(pid)}`
    got.set(key, e = made)
  }
  return e.ok ? e.img : null
}
/** You picked another emote of this name: its picture is asked for again. */
export function forgetPicture(name: string) {
  for (const k of [...got.keys()]) if (k.endsWith(`|${name}`)) got.delete(k)
}
/** A title with an emote put in at the cursor, a space on each side where there's a word. */
export function putEmote(title: string, name: string, at: number): { title: string; at: number } {
  const a = title.slice(0, at), b = title.slice(at)
  const mid = `${a && !/\s$/.test(a) ? ' ' : ''}:${name}:${b && !/^\s/.test(b) ? ' ' : ''}`
  return { title: a + mid + b, at: a.length + mid.length }
}
