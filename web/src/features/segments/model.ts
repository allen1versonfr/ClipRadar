// The Segments screen's sums, kept apart from the screen so they can be tested. kept() must match
// segments.kept() in src/segments.py: the length shown here is the length the export checks.

export interface Line { start: number; end: number; text: string }
export interface Segment {
  id: string; name: string; start: number; end: number; cuts: number[][]; gain_db: number; on: boolean; lines: Line[] | null
}
export interface Range { seg: string; a: number; b: number }
interface Word { start: number; end: number; word: string }

export const MIN_LEN = 0.5

/** The stretches of a segment that play: start to end with the cut stretches taken out. */
export function kept(s: Pick<Segment, 'start' | 'end' | 'cuts'>): Array<[number, number]> {
  const out: Array<[number, number]> = []
  let at = s.start
  for (const [a, b] of [...s.cuts].sort((x, y) => x[0]! - y[0]!) as Array<[number, number]>) {
    if (b <= at) continue
    if (a > at) out.push([at, Math.min(a, s.end)])
    at = Math.max(at, b)
    if (at >= s.end) break
  }
  if (at < s.end) out.push([at, s.end])
  return out.filter(([a, b]) => b - a >= MIN_LEN)
}

export const segLen = (s: Segment) => kept(s).reduce((t, [a, b]) => t + b - a, 0)
/** How long the export would be: the ticked segments, cuts left out. */
export const editLen = (segs: Segment[]) => segs.filter(s => s.on).reduce((t, s) => t + segLen(s), 0)

/** Everything that plays in the export, in order, for "Play the edit". */
export function playlist(segs: Segment[]): Range[] {
  return segs.filter(s => s.on).flatMap(s => kept(s).map(([a, b]) => ({ seg: s.id, a, b })))
}

/** Where to go from second t while range i of the list plays: stay, jump to the next range, or stop at the end. */
export function step(list: Range[], i: number, t: number): { i: number; seek?: number; stop?: boolean } {
  const r = list[i]
  if (!r) return { i, stop: true }
  if (t < r.b - 0.04) return { i }
  return i + 1 < list.length ? { i: i + 1, seek: list[i + 1]!.a } : { i, stop: true }
}

/** Inside a cut while a single segment plays: where the cut ends, to skip it. */
export function pastCut(s: Pick<Segment, 'cuts'>, t: number): number | null {
  const c = s.cuts.find(([a, b]) => t >= a! && t < b! - 0.04)
  return c ? c[1]! : null
}

/** arr with the item at `from` moved to `to`. */
export function move<T>(arr: T[], from: number, to: number): T[] {
  if (from === to || from < 0 || to < 0 || from >= arr.length || to >= arr.length) return arr
  const out = [...arr]
  const [x] = out.splice(from, 1)
  out.splice(to, 0, x!)
  return out
}

/** The segment with [a, b] cut out of it, joined with any cut it touches. */
export function addCut(s: Segment, a: number, b: number): Segment {
  const [x, y] = [Math.max(s.start, Math.min(a, b)), Math.min(s.end, Math.max(a, b))]
  if (y - x < 0.1) return s
  const all = [...s.cuts, [x, y]].sort((p, q) => p[0]! - q[0]!)
  const merged: number[][] = []
  for (const c of all) {
    const last = merged.at(-1)
    if (last && c[0]! <= last[1]!) last[1] = Math.max(last[1]!, c[1]!)
    else merged.push([c[0]!, c[1]!])
  }
  return { ...s, cuts: merged }
}

/** The captions heard in a segment as lines to edit: `per` words a line, each shown until the next begins. */
export function linesFrom(words: Word[], per: number, a: number, b: number): Line[] {
  const n = Math.max(1, Math.round(per))
  const inside = words.filter(w => w.start >= a && w.start < b)
  const out: Line[] = []
  for (let i = 0; i < inside.length; i += n) {
    const g = inside.slice(i, i + n)
    const next = inside[i + n]
    out.push({ start: g[0]!.start, end: Math.min(g.at(-1)!.end + 0.6, next ? next.start : b), text: g.map(w => w.word).join(' ') })
  }
  return out
}

/** A player can only turn the sound down; louder than the original is heard in the export. */
export const gainToVolume = (db: number) => Math.min(1, 10 ** (db / 20))

/** Two segments as one (5.25.0, Merge with next): from the earlier start to the later end, named and set like the
 *  first. Anything between them that neither played (a gap, or a stretch either cut out) is cut out of the merged one,
 *  so it plays what the two played, in time order. */
export function merge(first: Segment, second: Segment): Segment {
  const start = Math.min(first.start, second.start), end = Math.max(first.end, second.end)
  const playing = [...kept(first), ...kept(second)].sort((p, q) => p[0] - q[0])
  let out: Segment = { ...first, start, end, cuts: [], on: first.on || second.on,
    lines: first.lines && second.lines ? [...first.lines, ...second.lines].sort((p, q) => p.start - q.start) : null }
  let at = start
  for (const [a, b] of playing) {
    if (a > at) out = addCut(out, at, a)
    at = Math.max(at, b)
  }
  if (at < end) out = addCut(out, at, end)
  return out
}

/** The list with segment i and the one after it merged into one, in i's place. */
export function mergeNext(segs: Segment[], i: number): Segment[] {
  const a = segs[i], b = segs[i + 1]
  if (!a || !b) return segs
  return [...segs.slice(0, i), merge(a, b), ...segs.slice(i + 2)]
}

/** Each side of a split is at least this long, in seconds. */
export const SPLIT_MIN = 1
/** What the second half of a split segment is called: "Boss fight" gives "Boss fight part 2" (or the next number free). */
export function splitName(name: string, taken: string[]): string {
  const base = name.trim().replace(/ part \d+$/i, '') || 'Segment'
  for (let n = 2; ; n++) {
    const tail = ` part ${n}`, out = base.slice(0, 80 - tail.length).trimEnd() + tail
    if (!taken.some(t => t.trim().toLowerCase() === out.toLowerCase())) return out
  }
}

/** Why a segment can't be split at second t, or undefined when it can. */
export function cantSplit(s: Pick<Segment, 'start' | 'end' | 'cuts'>, t: number): string | undefined {
  if (t <= s.start || t >= s.end) return 'Move the playhead inside this segment first.'
  if (t - s.start < SPLIT_MIN || s.end - t < SPLIT_MIN) return 'Too close to the edge: each side needs at least a second.'
  const plays = (a: number, b: number) => kept({ start: a, end: b, cuts: s.cuts }).length > 0
  return plays(s.start, t) && plays(t, s.end) ? undefined : 'Everything on one side is cut out.'
}

/** The list with segment id split in two at second t (6.29.0): it now ends there, and a new one (named fresh) runs from there
 *  to where it ended, right under it. Each side keeps its own cuts and lines; both keep the volume and the tick. */
export function split(segs: Segment[], id: string, t: number, fresh: string): Segment[] {
  const i = segs.findIndex(s => s.id === id), s = segs[i]
  if (!s || cantSplit(s, t)) return segs
  const at = +t.toFixed(2)
  const side = (a: number, b: number) => ({ start: a, end: b,
    cuts: s.cuts.map(([x, y]) => [Math.max(a, x!), Math.min(b, y!)]).filter(([x, y]) => y! - x! >= 0.1),
    lines: s.lines && s.lines.filter(l => l.start >= a && l.start < b).map(l => ({ ...l, end: Math.min(l.end, b) })) })
  return [...segs.slice(0, i), { ...s, ...side(s.start, at) },
    { ...s, ...side(at, s.end), id: fresh, name: splitName(s.name || `Segment ${i + 1}`, segs.map(x => x.name)) }, ...segs.slice(i + 1)]
}
