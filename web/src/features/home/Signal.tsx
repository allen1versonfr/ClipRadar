/** The signal: how loud a stream was from start to end, green where a clip was found (docs/plans/fresh-look.md §1).
 *  Two shapes, not a shape per bar, so a list of them is cheap to draw. */
export function Signal({ v, clips }: { v: number[]; clips: number[] }) {
  const n = v.length, hot = new Set(clips)
  const bar = (i: number, min: number) => { const h = Math.max(min, v[i]!); return `M${i + 0.14} 100V${100 - h}h.72V100z` }
  const all = v.map((_, i) => i)
  return (
    <svg className="signal" viewBox={`0 0 ${n} 100`} preserveAspectRatio="none" role="img"
         aria-label={`How loud it was, start to end. Clips found in ${clips.length} place${clips.length === 1 ? '' : 's'}.`}>
      <path className="sig" d={all.filter(i => !hot.has(i)).map(i => bar(i, 5)).join('')} />
      <path className="sig hot" d={all.filter(i => hot.has(i)).map(i => bar(i, 30)).join('')} />
    </svg>
  )
}
