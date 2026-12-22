import type { RenderOpts } from '../../prefs'

// Layout › Look: the picture's colours. The same numbers as the render's (LOOKS and look_values in src/render.py), drawn
// here with the canvas's own filters. look.test.ts and tests/test_look.py hold the same table, so neither side drifts.

/** Brightness, contrast and saturation, 1 being as it is. */
export const LOOKS: Record<string, [number, number, number]> = {
  bright: [1.22, 0.92, 1.15], vivid: [1.02, 1.08, 1.3], punchy: [1.03, 1.2, 1.1], soft: [1.03, 0.9, 0.85], bw: [1, 1.08, 0],
}

export const LOOK_OPTIONS: Array<[string, string, string]> = [
  ['none', 'Off', 'The picture exactly as it was streamed.'],
  ['bright', 'Brighter', "Lifts dark games and dim rooms so they can be seen on a phone. On a picture that's already bright, the brightest parts lose detail."],
  ['vivid', 'Vivid', 'Stronger colours, a touch more contrast. Good for colourful games that look flat.'],
  ['punchy', 'Punchy', 'More contrast: darker darks, brighter brights. Hides detail in dark games.'],
  ['soft', 'Soft', 'Calmer colours and less contrast, for harsh lighting or neon games.'],
  ['bw', 'No colour', 'Black and white. Titles, captions and the watermark keep theirs.']]

export function lookValues(o: Partial<RenderOpts>): [number, number, number] | null {
  const full = LOOKS[String(o.look)], n = Number(o.look_amount ?? 100)
  const k = Math.min(100, Math.max(0, Number.isFinite(n) ? n : 100)) / 100
  return full && k > 0 ? full.map(v => 1 + (v - 1) * k) as [number, number, number] : null
}

/** The look as a canvas filter, '' when it's off. Contrast goes before brightness: the render's
 *  one-step sum (look_filter) is that order. Less colour goes first and more goes last, so a filter doesn't cut off what the
 *  next one would have brought back (the sum is the same either way). */
export function lookFilter(o: Partial<RenderOpts>): string {
  const v = lookValues(o)
  if (!v) return ''
  const light = `contrast(${v[1].toFixed(4)}) brightness(${v[0].toFixed(4)})`, colour = `saturate(${v[2].toFixed(4)})`
  return v[2] < 1 ? `${colour} ${light}` : `${light} ${colour}`
}
