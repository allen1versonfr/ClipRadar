import { z } from 'zod'
import { api } from '../../api/client'

// Spelling fixes as you type a title or post caption: the same list and rules as src/spelling.py (the
// server's titles use it too), fetched once from /api/spelling. Only words on the list change, so slang,
// names and emotes stay; hashtags, @names and links are never touched.

export const Spelling = z.looseObject({ fixes: z.record(z.string(), z.string()).default({}) })
export type Fixes = Record<string, string>

let loading: Promise<Fixes> | null = null
/** The fix list, fetched once (an empty list when Clip Radar can't be reached: nothing is suggested). */
export function loadFixes(): Promise<Fixes> {
  loading ??= api(Spelling, '/api/spelling').then(r => r.fixes).catch(() => { loading = null; return {} })
  return loading
}

export const Checked = z.looseObject({ fixes: z.record(z.string(), z.string()).default({}) })
const checked = new Map<string, Fixes>()
/** 5.16.0: the typos in text that Windows' own spell checker has a close fix for ({} when it can't be asked). The
 *  answer for a text is kept, so typing back and forth doesn't ask again. */
export async function checkSpelling(text: string): Promise<Fixes> {
  const hit = checked.get(text)
  if (hit) return hit
  try {
    const f = (await api(Checked, '/api/spelling/check', { text })).fixes
    if (checked.size > 200) checked.clear()
    checked.set(text, f)
    return f
  } catch {
    return {}
  }
}

const cased = (src: string, fix: string) =>
  src.length > 1 && src === src.toUpperCase() ? fix.toUpperCase() : src[0] === src[0]!.toUpperCase() ? fix[0]!.toUpperCase() + fix.slice(1) : fix

/** [text with the fixes made, [was, now] pairs]: spelling.fix in src/spelling.py. */
export function fixSpelling(text: string, fixes: Fixes): [string, Array<[string, string]>] {
  // 6.13.0: a name keeps its 's ("yugi's" → "Yugi's"); a contraction never does ("dont's" isn't a word to fix)
  const name = (w: string) => { const f = fixes[w.toLowerCase()]; return !!f && f.toLowerCase() === w.toLowerCase() }
  const changes: Array<[string, string]> = []
  if (!text) return [text, changes]
  const one = (w: string) => {
    const k = w.toLowerCase()
    if (k === 'i') { if (w === 'i') { changes.push([w, 'I']); return 'I' } return w }
    const rep = fixes[k]
    if (!rep) return w
    // only a name typed all in lower case gets its capitals: "KAI" and "Kaicenat" are how you meant them
    const now = name(w) ? (w === k ? rep : w) : cased(w, rep)
    if (now !== w) changes.push([w, now])
    return now
  }
  const out = text.split(/(https?:\/\/\S+|www\.\S+)/).map((p, i) => (i % 2 ? p
    : p.replace(/(?<![\w#@/.'’:])([A-Za-z]+)(['’]s\b)?(?![\w'’]|\.\w)/g,
      (m, w: string, s?: string) => (s ? (name(w) ? one(w) + s : m) : one(w))))).join('')
  const fixedI = out.replace(/(?<![\w#@])i(?=['’][a-z])['’][a-z]+/g, m => { changes.push([m, 'I' + m.slice(1)]); return 'I' + m.slice(1) })
  return [fixedI, changes]
}
