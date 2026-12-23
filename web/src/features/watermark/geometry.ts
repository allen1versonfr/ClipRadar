import type { Mark } from '../../api/schemas'

// Where a watermark layer goes and how big it is: the same numbers as engine.mark_anchor and
// _mark_dialogue (and the original page's wmBox/wmAnchor), so a preview matches the export.

/** The caption fonts, as the renderer has them (watermarks.FONTS). The export's font size is a whole line's height (libass), a
 *  browser's is the em: em is a font's em, and base where its letters stand, as shares of that line (6.28.0; from each file's
 *  unitsPerEm and usWinAscent/usWinDescent; tests/test_text_size.py checks them). */
export const FONTS: Record<string, { label: string; css: string; w: number; scale: number; em: number; base: number }> = {
  classic: { label: 'Classic', css: "'Arial Black', 'Segoe UI Black', 'Segoe UI', sans-serif", w: 900, scale: 1, em: 0.7091, base: 0.7805 },
  montserrat: { label: 'Montserrat', css: "'VC Montserrat'", w: 400, scale: 1, em: 0.6402, base: 0.71 },
  poppins: { label: 'Poppins', css: "'VC Poppins'", w: 400, scale: 1, em: 0.5675, base: 0.6442 },
  inter: { label: 'Inter', css: "'VC Inter'", w: 400, scale: 1.05, em: 0.8265, base: 0.8006 },
  anton: { label: 'Anton', css: "'VC Anton'", w: 400, scale: 1.3, em: 0.5769, base: 0.8101 },
  bebas: { label: 'Bebas', css: "'VC Bebas'", w: 400, scale: 1.4, em: 0.7692, base: 0.7308 },
  bangers: { label: 'Bangers', css: "'VC Bangers'", w: 400, scale: 1.25, em: 0.5692, base: 0.7974 },
  luckiest: { label: 'Luckiest', css: "'VC Luckiest'", w: 400, scale: 1, em: 0.8159, base: 0.7992 },
}
export const fontOf = (k: string) => FONTS[k] ?? FONTS.classic!
export const fontCss = (k: string, px: number) => { const f = fontOf(k); return `${f.w} ${Math.round(px)}px ${f.css}` }
/** Set the canvas to draw text as the export does at its font size fs: its letters' size and spacing, no kerning. Text is
 *  then drawn standing at baseline(k, fs) below the top of its line; lines are fs apart. */
export function exportFont(g: CanvasRenderingContext2D, k: string, fs: number, spacing = 0) {
  const f = fontOf(k)
  g.font = `${f.w} ${(fs * f.em).toFixed(2)}px ${f.css}`
  g.fontKerning = 'none'; g.letterSpacing = `${spacing.toFixed(2)}px`; g.textBaseline = 'alphabetic'
}
export const baseline = (k: string, fs: number) => fontOf(k).base * fs

export const POS_NAMES: Record<Mark['pos'], string> = { tl: 'Top left', tr: 'Top right', bl: 'Bottom left', br: 'Bottom right', c: 'Centre', free: 'Anywhere' }

/** Text size in pixels, and the box padding, for a frame `wd` wide. */
export function textSize(m: Mark, wd: number) {
  const fs = 44 * m.size / 100 * fontOf(m.font).scale * wd / 1080
  return { fs, pad: m.box ? Math.max(6, fs / 4) : 0 }
}
/** An image layer is a fifth of the frame wide at 100 %. */
export function imageBox(m: Mark, wd: number, natW: number, natH: number) {
  const bw = wd * 0.2 * m.size / 100
  return { bw, bh: bw * natH / natW }
}
/** The layer's top-left corner, kept inside the frame. Corners sit clear of TikTok's bars (13 % and 80 %). */
export function markAnchor(m: Mark, wd: number, ht: number, bw: number, bh: number): [number, number] {
  const mg = Math.max(0, Math.min(200, m.margin)) * wd / 1080
  let x: number, y: number
  if (m.pos === 'free') { x = m.x * wd - bw / 2; y = m.y * ht - bh / 2 }
  else if (m.pos === 'c') { x = (wd - bw) / 2; y = (ht - bh) / 2 }
  else { x = m.pos[1] === 'l' ? mg : wd - bw - mg; y = m.pos[0] === 't' ? ht * 0.13 : ht * 0.8 - bh }
  return [Math.max(0, Math.min(x, wd - bw)), Math.max(0, Math.min(y, ht - bh))]
}
/** Draw a text layer where and how the export does (engine._mark_dialogue), on a frame wd × ht. textW: how wide a 1080-wide
 *  frame would be at this scale. Returns the box it takes up. */
export function drawTextMark(g: CanvasRenderingContext2D, m: Mark, wd: number, ht: number, textW = wd) {
  const { fs, pad } = textSize(m, textW)
  exportFont(g, m.font, fs)
  const tw = g.measureText(m.text).width
  let px: number, py: number, ax = 0.5, ay = 0.5           // the point it hangs from and turns about, and where that is on it
  if (m.pos === 'free') {
    // the export estimates the size, to keep it inside the frame
    const ew = Math.min(wd, m.text.trim().length * fs * 0.62 + 2 * pad), eh = fs * 1.25 + 2 * pad
    const [x, y] = markAnchor(m, wd, ht, ew, eh)
    px = x + ew / 2; py = y + eh / 2
  } else {
    [px, py] = markAnchor(m, wd, ht, 0, 0)
    if (m.pos !== 'c') { ax = m.pos[1] === 'l' ? 0 : 1; ay = m.pos[0] === 't' ? 0 : 1 }
  }
  const x = -ax * tw, y = -ay * fs
  g.save()
  g.translate(px, py); g.rotate(m.rotation * Math.PI / 180)
  if (m.box) { g.fillStyle = m.box_color; g.fillRect(x - pad, y - pad, tw + 2 * pad, fs + 2 * pad) }
  g.textAlign = 'left'; g.fillStyle = m.color
  if (!m.box && m.outline) { g.strokeStyle = 'rgba(0,0,0,.9)'; g.lineWidth = Math.max(1, fs / 7); g.lineJoin = 'round'; g.strokeText(m.text, x, y + baseline(m.font, fs)) }
  g.fillText(m.text, x, y + baseline(m.font, fs))
  g.restore()
  return { x: px + x - pad, y: py + y - pad, w: tw + 2 * pad, h: fs + 2 * pad }
}
/** Where a layer dragged so its centre is at (cx, cy) ends up: placed by hand, in shares of the frame,
 *  snapping to the middle across. */
export function dragTo(cx: number, cy: number, wd: number, ht: number): Pick<Mark, 'pos' | 'x' | 'y'> {
  let fx = cx / wd
  if (Math.abs(fx - 0.5) < 0.025) fx = 0.5
  const r = (v: number) => Math.round(Math.max(0, Math.min(1, v)) * 1e4) / 1e4
  return { pos: 'free', x: r(fx), y: r(cy / ht) }
}
/** The image's address for the page (the server serves Clip Radar's own copies by name). */
export const wmUrl = (path: string) => '/wmimg/' + encodeURIComponent(path.split(/[\\/]/).pop() ?? '')
