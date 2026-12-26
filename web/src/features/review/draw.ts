import type { Clip, Mark, Safety } from '../../api/schemas'
import type { RenderOpts } from '../../prefs'
import { lookFilter } from './look'
import { EMOTE_H, emoteMarks, emoteWidth, type Pic } from './emotes'
import { baseline, drawTextMark, exportFont, fontOf, imageBox, markAnchor, wmUrl } from '../watermark/geometry'

// The clip preview, drawn the way the export renders it (engine.build_filter and build_ass), ported
// from the original page (src/ui/app.js: layoutDraw, drawTitle, captionAt, drawCaption, drawWatermark).
// Sizes are worked out at the export's own size and scaled, so the preview matches the file.

export const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v))
const SHAPES: Record<string, [number, number]> = { '9:16': [1080, 1920], '1:1': [1080, 1080], '16:9': [1920, 1080] }
export const outSize = (o: RenderOpts): [number, number] => SHAPES[String(o.aspect)] ?? SHAPES['9:16']!
/** Cam + game needs a tall frame: a wide clip uses the whole frame. */
export const layoutOf = (o: RenderOpts) => (o.layout === 'split' && o.aspect === '16:9' ? 'full' : String(o.layout))

export interface Box { x: number; y: number; w: number; h: number }

/** Facecams in a clip: cam, then the others (cams), at most 4 (engine.MAX_CAMS). */
export const MAX_CAMS = 4
export const camRects = (o: RenderOpts): number[][] =>
  [o.cam as number[], ...((Array.isArray(o.cams) ? o.cams : []) as number[][])].slice(0, MAX_CAMS)
export type Hits = Record<string, Box | null>

const bg = typeof document !== 'undefined' ? document.createElement('canvas') : null

/** Layout › Punch-in on the box (x, y, w, h) of the canvas: what's drawn next is pushed in zoom times, centred
 *  across and at focus (0..1) down, cut to the box (engine.punch_filter's zoompan). The caller restores g. */
function pushIn(g: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, zoom: number, focus: number) {
  g.save()
  g.beginPath(); g.rect(x, y, w, h); g.clip()
  const rx = x + (w - w / zoom) / 2, ry = y + (h - h / zoom) * focus
  g.translate(x - rx * zoom, y - ry * zoom); g.scale(zoom, zoom)
}

/** The picture in the chosen layout; returns where captions sit by default (y in canvas px).
 *  zoom, focus: Layout › Punch-in right now (punch.ts), pushing in on what the render pushes in on: the facecam
 *  strip on Cam + game, the picture on Whole frame and Cam only, the finished frame on Blur fit and Square blur.
 *  most: the most facecams at once in this clip, so captions keep one place while cameras come and go. */
export function drawLayout(g: CanvasRenderingContext2D, src: CanvasImageSource, sw: number, sh: number, Wd: number, Ht: number,
  o: RenderOpts, follow: number | null, face: { y: number; h: number } | null, zoom = 1, focus = 0.4,
  most = camRects(o).length): number {
  const capY = drawPicture(g, src, sw, sh, Wd, Ht, o, follow, face, zoom, focus, most), look = lookFilter(o)
  if (look) {
    // the finished picture through the look, in one go however many cameras there are, before the title, captions and
    // watermark are drawn: where the render puts it
    g.save()
    g.filter = look; g.globalCompositeOperation = 'copy'
    g.drawImage(g.canvas, 0, 0)
    g.restore()
  }
  return capY
}

function drawPicture(g: CanvasRenderingContext2D, src: CanvasImageSource, sw: number, sh: number, Wd: number, Ht: number,
  o: RenderOpts, follow: number | null, face: { y: number; h: number } | null, zoom: number, focus: number, most: number): number {
  const z = Math.max(1, Number(o.game_zoom) || 1), lay = layoutOf(o), oh = outSize(o)[1], push = zoom > 1.0001
  const gameCrop = (ow: number, ohh: number): [number, number, number, number] => {
    const a = ow / ohh, cw = Math.min(sw, sh * a) / z, ch = cw / a
    const fx = follow ?? Number(o.game_x)
    return [Math.min(Math.max(0, fx * sw - cw / 2), sw - cw), (sh - ch) / 2, cw, ch]
  }
  const rects = camRects(o)
  // one facecam filling a cell of the frame (scaled up to cover it, centred, as the render crops it)
  const camCell = (c: number[], dx: number, dy: number, dw: number, dh: number, target = g) => {
    const x = c[0]! * sw, y = c[1]! * sh, w = Math.max(4, c[2]! * sw), h = Math.max(4, c[3]! * sh)
    const s = Math.max(dw / w, dh / h), vw = dw / s, vh = dh / s
    target.drawImage(src, x + (w - vw) / 2, y + (h - vh) / 2, vw, vh, dx, dy, dw, dh)
  }
  if (lay === 'square_cam') {
    const side = Math.min(Wd, Ht), ch = side / rects.length
    if (push) pushIn(g, 0, 0, Wd, Ht, zoom, focus)
    // A tiny copy of the same camera stack supplies the soft background without a full-size blur.
    if (bg && Wd !== Ht) {
      if (bg.width !== 36 || bg.height !== 36) bg.width = bg.height = 36
      const b = bg.getContext('2d'), cell = 36 / rects.length, scale = Math.max(Wd, Ht)
      if (b) {
        rects.forEach((c, i) => camCell(c, 0, i * cell, 36, cell, b))
        g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high'
        g.drawImage(bg, (Wd - scale) / 2, (Ht - scale) / 2, scale, scale)
      }
      g.fillStyle = 'rgba(0,0,0,.18)'; g.fillRect(0, 0, Wd, Ht)
    }
    rects.forEach((c, i) => camCell(c, (Wd - side) / 2, (Ht - side) / 2 + i * ch, side, ch))
    if (push) g.restore()
    return Math.min(Ht / 2 + side / 2 + Ht * 170 / oh, Ht * 0.8)
  }
  if (lay === 'cam') {
    // several facecams: one above the other, side by side in a wide frame
    const n = rects.length, beside = Wd > Ht, cw = beside ? Wd / n : Wd, ch = beside ? Ht : Ht / n
    if (push) pushIn(g, 0, 0, Wd, Ht, zoom, focus)
    rects.forEach((c, i) => camCell(c, beside ? i * cw : 0, beside ? 0 : i * ch, cw, ch))
    if (push) g.restore()
    return most > 1 && !beside ? Ht / most : Ht * 0.78
  }
  if (lay === 'split') {
    const th = Math.round(Ht * clamp(Number(o.cam_height), 0.2, 0.5))
    // several facecams: side by side above the gameplay
    const cw = Wd / rects.length
    if (push) pushIn(g, 0, 0, Wd, th, zoom, focus)          // on the streamer, not the game
    rects.forEach((c, i) => camCell(c, i * cw, 0, cw, th))
    if (push) g.restore()
    const [gx, gy, gw, gh] = gameCrop(Wd, Ht - th)
    g.drawImage(src, gx, gy, gw, gh, 0, th, Wd, Ht - th)
    return th
  }
  if (lay === 'full') {
    const [gx, gy, gw, gh] = gameCrop(Wd, Ht)
    if (push) pushIn(g, 0, 0, Wd, Ht, zoom, focus)
    g.drawImage(src, gx, gy, gw, gh, 0, 0, Wd, Ht)
    if (push) g.restore()
    if (follow != null && face) {           // captions move off the face, like the render
      const top = (face.y - face.h * 0.7) * Ht, bot = (face.y + face.h * 0.9) * Ht, d = Ht * 0.7, m = Ht * 140 / oh
      if (top - m <= d && d <= bot + m) { const below = bot + Ht * 230 / oh; return below <= Ht * 0.86 ? below : Math.max(Ht * 260 / oh, top - Ht * 230 / oh) }
    }
    return Ht * 0.7
  }
  // a blurred, darkened copy of the picture filling the frame (Blur fit and Square blur); punch-in pushes in on all of it
  if (push) pushIn(g, 0, 0, Wd, Ht, zoom, focus)
  const capY = drawFitted(g, src, sw, sh, Wd, Ht, o, lay, z, oh, gameCrop)
  if (push) g.restore()
  return capY
}

/** Blur fit and Square blur: the picture on a blurred copy of itself; returns where captions sit. */
function drawFitted(g: CanvasRenderingContext2D, src: CanvasImageSource, sw: number, sh: number, Wd: number, Ht: number,
  o: RenderOpts, lay: string, z: number, oh: number, gameCrop: (ow: number, ohh: number) => [number, number, number, number]): number {
  if (bg) {
    const b = bg.getContext('2d'), bw = Math.min(sw, sh * Wd / Ht), bh = bw * Ht / Wd
    bg.width = 36; bg.height = Math.max(8, Math.round(36 * Ht / Wd))
    b?.drawImage(src, (sw - bw) / 2, (sh - bh) / 2, bw, bh, 0, 0, bg.width, bg.height)
    g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high'
    g.drawImage(bg, 0, 0, Wd, Ht)
  }
  g.fillStyle = 'rgba(0,0,0,.18)'; g.fillRect(0, 0, Wd, Ht)
  if (lay === 'square') {
    const s = Math.min(Wd, Ht), [gx, gy, gw, gh] = gameCrop(s, s)
    g.drawImage(src, gx, gy, gw, gh, (Wd - s) / 2, (Ht - s) / 2, s, s)
    return Math.min(Ht / 2 + s / 2 + Ht * 170 / oh, Ht * 0.8)
  }
  const fh = Wd * sh / sw
  if (z > 1) { const [gx, gy, gw, gh] = gameCrop(Wd, fh); g.drawImage(src, gx, gy, gw, gh, 0, (Ht - fh) / 2, Wd, fh) }
  else g.drawImage(src, 0, (Ht - fh) / 2, Wd, fh)
  return Math.min(Ht / 2 + fh / 2 + Ht * 170 / oh, Ht * 0.8)
}

/** How far Text tab › Size goes, percent (engine.MAX_TEXT_SIZE). */
export const MAX_TEXT_SIZE = { title: 300, caption: 250 }
export const TITLE_YELLOW = '#ffe600'
/** The black border of an Outline or Yellow title, at the export's size (engine.title_border). */
export function titleBorder(o: RenderOpts, titleFs: number): number {
  const k = clamp(Number(o.title_outline ?? 100) || 0, 0, 300) / 100
  return Math.round(Math.max(4, Math.floor(titleFs / 10)) * (o.title_style === 'yellow' ? 1.25 : 1) * k)
}

// ---- Text › Auto size (engine.fit_text): sizes from estimated widths, not measured ones, so the preview picks
// the same size as the render (libass lays the render's text out; it can't be measured from here)

/** Average width of a capital (or digit) and of any other character, share of the font size (engine.FONT_GLYPH). */
export const FONT_GLYPH: Record<string, [number, number]> = {
  classic: [0.6, 0.51], montserrat: [0.45, 0.38], poppins: [0.36, 0.32], inter: [0.54, 0.45],
  anton: [0.26, 0.25], bebas: [0.28, 0.28], bangers: [0.23, 0.23], luckiest: [0.44, 0.45],
}
export const TITLE_GROW = 1.3
export const FIT_MIN = 0.6
/** 5.31.0: how small Auto size may go when a title still wraps onto more lines than it may (engine.FIT_FLOOR). */
export const FIT_FLOOR = 0.4
export function textWidth(text: string, fs: number, font: string): number {
  const [up, lo] = FONT_GLYPH[font] ?? FONT_GLYPH.classic!
  let w = 0
  for (const c of text) w += emoteWidth(c) || (/[\u{1F000}-\u{1FAFF}]/u.test(c) ? 1 : c !== c.toLowerCase() || /\d/.test(c) ? up : lo)
  return fs * w
}
/** A title is on this many lines at most (engine.TITLE_LINES), and one more rather than smaller than this share of the
 *  frame's short side (engine.TITLE_LEAST). */
export const TITLE_LINES = 3, TITLE_LEAST = 0.05
/** The font size for a title in a box `width` wide, from fs (Text › Size), at the export's size: as big as it can be on two
 *  lines, its own size on three, and never too small to read on a phone while four will do (engine.fit_text). */
export function fitText(text: string, fs: number, width: number, font: string, short: number): number {
  const words = text.split(/\s+/).filter(Boolean)
  if (!words.length || width <= 0) return Math.floor(fs)
  const fnt = font in FONT_GLYPH ? font : 'classic'
  const fits = (size: number, lines: number) => wrappedLines(words, size, width * 0.92, fnt) <= lines
  let out = fs * TITLE_GROW
  while (out > fs && !fits(out, 2)) out = Math.max(fs, out * 0.97)
  const least = Math.min(fs, TITLE_LEAST * short * fontOf(fnt).scale)
  while (out > least && !fits(out, TITLE_LINES)) out = Math.max(least, out * 0.97)
  const floor = fs * FIT_FLOOR
  while (out > floor && !fits(out, TITLE_LINES + 1)) out = Math.max(floor, out * 0.97)
  out = Math.min(out, width * 0.96 / Math.max(1e-6, Math.max(...words.map(w => textWidth(w, 1, fnt)))))
  return Math.max(20, Math.floor(out))
}
/** How many lines the words take at font size fs, wrapped a word at a time in a box `width` wide (engine.wrapped_lines). */
export function wrappedLines(words: string[], fs: number, width: number, font: string): number {
  const space = textWidth(' ', fs, font)
  let n = 1, cur = -1
  for (const w of words) {
    const ww = textWidth(w, fs, font)
    if (cur < 0) cur = ww
    else if (cur + space + ww <= width) cur += space + ww
    else { n += 1; cur = ww }
  }
  return n
}
/** The title's font size at the export's size: Text › Size, and Auto size when it's on (build_ass). */
export function titleSize(text: string, o: RenderOpts): number {
  const [W, H] = outSize(o), size = clamp(Number(o.title_size), 50, MAX_TEXT_SIZE.title)
  const base = 64 * size / 100 * fontOf(o.title_font).scale
  if (o.title_fit === false || !text.trim()) return base
  const tx = Math.floor(clamp(Number(o.title_x), 0.3, 0.7) * W)
  return fitText(text.trim(), Math.floor(base), 2 * (Math.min(tx, W - tx) - 90), String(o.title_font), Math.min(W, H))
}
/** A caption may be this much smaller to stay on one line (engine.CAP_NEAR). */
const CAP_NEAR = 0.9
/** A caption's font size at the export's size. Auto size keeps a clip's captions one size: a little smaller when that keeps
 *  one on a single line, else its size on two lines, smaller only past that (engine.caption_size). */
export function captionSize(texts: string[], o: RenderOpts, maxW1080: number): number {
  const text = texts.join(' '), chars = text.length, base = 86 * clamp(Number(o.caption_size), 50, MAX_TEXT_SIZE.caption) / 100 * fontOf(o.caption_font).scale
  const words = text.split(/\s+/).filter(Boolean)
  if (o.caption_fit === false || !words.length || maxW1080 <= 0) return chars <= 16 ? base : Math.min(base, Math.max(base * 0.75, base * 18 / chars))
  const font = String(o.caption_font) in FONT_GLYPH ? String(o.caption_font) : 'classic', full = Math.floor(base)
  const one = maxW1080 * 0.97 / Math.max(1e-6, textWidth(words.join(' '), 1, font))
  let out = full
  if (one >= full * CAP_NEAR && one < full) out = one
  else if (one < full) while (out > full * FIT_MIN && wrappedLines(words, out, maxW1080 * 0.92, font) > 2) out = Math.max(full * FIT_MIN, out * 0.94)
  return Math.max(20, Math.floor(Math.min(out, maxW1080 * 0.96 / Math.max(1e-6, ...words.map(w => textWidth(w, 1, font))))))
}

// ---- a title that hasn't been moved keeps off a followed face (engine.title_top, 4.47.1 in the preview)

/** RenderOpts.title_y of a title that was never dragged (engine.TITLE_DEFAULT_Y). */
export const TITLE_DEFAULT_Y = 0.05
/** TikTok's own buttons sit above this share of the frame (engine.TITLE_TOP). */
export const TITLE_TOP = 0.03
export interface Face { face_y?: number | null | undefined; face_h?: number | null | undefined }

/** Where the title's top goes, in the export's pixels (H tall): ty, unless the title is still where it starts
 *  and would cover the face of a clip that follows the streamer. It then sits above the face if there's room
 *  under the platform's top buttons, else below it if that stays clear of the captions (captionY, the
 *  layout's caption line), else where it was. fs, wrap and pad as build_ass works them out. */
export function titleTop(title: string, o: Pick<RenderOpts, 'title_y' | 'title_font'>, H: number, fs: number, wrap: number,
  pad: number, ty: number, face: Face | null | undefined, captionY: number): number {
  if (!face || Math.abs(Number(o.title_y) - TITLE_DEFAULT_Y) > 1e-6) return ty
  const fy = Number(face.face_y), fh = Number(face.face_h)
  if (face.face_y == null || face.face_h == null || !(fy > 0 && fy < 1 && fh > 0 && fh < 1)) return ty
  const font = String(o.title_font) in FONT_GLYPH ? String(o.title_font) : 'classic'
  const lines = wrappedLines(title.split(/\s+/).filter(Boolean), fs, Math.max(1, wrap), font)
  const tall = Math.trunc(lines * fs * 1.15 + 2 * pad)
  const top = (fy - fh * 0.9) * H, bot = (fy + fh * 0.6) * H       // the face, with hair above and chin below
  if (ty + tall <= top || ty >= bot) return ty                       // clear of it already
  const above = Math.trunc(top - 24 - tall)
  if (above >= TITLE_TOP * H) return above
  const below = Math.trunc(bot + 24)
  if (below + tall <= captionY - 150) return below
  return ty
}

/** The title's top in canvas px (the box's top for a boxed title): where Text › Title puts it, moved off a followed
 *  face like the render (titleTop). face: the face the crop follows, or null; capY: the layout's caption line (px). */
export function titleTopPx(text: string, Wd: number, Ht: number, o: RenderOpts, face: Face | null, capY: number,
  fs1080 = titleSize(text, o)): number {
  const top = clamp(Number(o.title_y), 0, 0.92) * Ht
  if (!face) return top
  const [W, H] = outSize(o), fs = Math.floor(fs1080), pad = Math.max(8, Math.floor(fs / 4))
  const boxed = o.title_style !== 'outline' && o.title_style !== 'yellow'
  const tx = Math.floor(clamp(Number(o.title_x), 0.3, 0.7) * W), th = Math.min(tx, W - tx) - 90
  const ty = Math.floor(clamp(Number(o.title_y), 0, 0.92) * H) + (boxed ? pad : 0)
  const moved = titleTop(text, o, H, fs, 2 * th, pad, ty, face, capY * H / Ht)
  return moved === ty ? top : (moved - (boxed ? pad : 0)) * Ht / H
}

/** Words in lines no wider than width, as the export wraps them (libass): as many as fit on each, then words moved down
 *  while that makes a line and the next more alike. */
export function wrapLike<T>(words: T[], wide: (ws: T[]) => number, width: number): T[][] {
  const lines: T[][] = [[]]
  for (const w of words) {
    const l = lines.at(-1)!
    if (l.length && wide([...l, w]) > width) lines.push([w]); else l.push(w)
  }
  for (let moved = true; moved;) {
    moved = false
    for (let i = 0; i + 1 < lines.length; i++) {
      const a = lines[i]!, b = lines[i + 1]!
      if (a.length < 2) continue
      const a2 = a.slice(0, -1), b2 = [a.at(-1)!, ...b]
      if (Math.abs(wide(a2) - wide(b2)) < Math.abs(wide(a) - wide(b))) { lines[i] = a2; lines[i + 1] = b2; moved = true }
    }
  }
  return lines
}

export function drawTitle(g: CanvasRenderingContext2D, title: string, Wd: number, Ht: number, o: RenderOpts,
  face: Face | null = null, capY = 0, pic: (name: string) => Pic | null = () => null): Box {
  const { text, pics } = emoteMarks(title, pic)          // 6.26.0: 7TV emotes, a character each while it's laid out
  const k = Wd / outSize(o)[0], st = o.title_style
  const fs1080 = titleSize(text, o), fs = fs1080 * k
  const pad = Math.max(8, Math.floor(fs1080 / 4)) * k
  exportFont(g, o.title_font, fs); g.textAlign = 'center'
  const base = baseline(o.title_font, fs)
  const x = clamp(Number(o.title_x), 0.3, 0.7) * Wd, top = titleTopPx(text, Wd, Ht, o, face, capY, fs1080)
  const wrapW = 2 * (Math.min(x, Wd - x) - 90 * k), lines: string[] = []
  // a line in parts, its words and its emotes; a line without any is measured and drawn whole, as ever
  const parts = (l: string) => pics.length ? l.split(/([\uE001-\uE050])/).filter(Boolean) : [l]
  const wide = (p: string) => pics.length && emoteWidth(p) ? emoteWidth(p) * fs : g.measureText(p).width
  const measure = (l: string) => parts(l).reduce((n, p) => n + wide(p), 0)
  let next = 0
  const put = (l: string, y: number, ink: (s: string, x: number) => void) => {
    const ps = parts(l)
    if (ps.length === 1 && !emoteWidth(ps[0]!)) { ink(l, x); return }
    let at = x - measure(l) / 2
    for (const p of ps) {
      const w = wide(p), img = emoteWidth(p) ? pics[next++] : undefined
      if (img) {
        const h = Math.min(EMOTE_H * fs, w * img.naturalHeight / Math.max(1, img.naturalWidth)), iw = h * img.naturalWidth / Math.max(1, img.naturalHeight)
        g.drawImage(img, at + (w - iw) / 2, y + (fs - h) / 2, iw, h)
      } else ink(p, at + w / 2)
      at += w
    }
  }
  for (const l of wrapLike(text.trim().split(/\s+/), ws => measure(ws.join(' ')), wrapW)) lines.push(l.join(' '))
  const lh = fs, tw = Math.max(...lines.map(measure))
  if (st === 'outline' || st === 'yellow') {
    const ob = titleBorder(o, Math.floor(fs / k)) * k
    g.lineJoin = 'round'; g.lineWidth = ob * 2; g.strokeStyle = '#000'
    g.fillStyle = st === 'yellow' ? TITLE_YELLOW : String(o.title_color || '#ffffff')
    lines.forEach((l, i) => put(l, top + i * lh, (s, at) => { if (ob > 0) g.strokeText(s, at, top + i * lh + base); g.fillText(s, at, top + i * lh + base) }))
    return { x: x - tw / 2 - ob, y: top - ob, w: tw + 2 * ob, h: lines.length * lh + ob }
  }
  const [fill, boxc] = st === 'dark' ? ['#fff', 'rgba(20,20,20,.9)'] : st === 'accent' ? ['#141414', String(o.caption_color)] : ['#141414', '#fff']
  const bw = tw + 2 * pad, bh = lines.length * lh + 2 * pad
  // a box behind each line, as wide as it is, in one piece
  g.fillStyle = boxc; g.beginPath()
  for (const [i, l] of lines.entries()) { const w = measure(l) + 2 * pad; g.rect(x - w / 2, top + i * lh, w, lh + 2 * pad) }
  g.fill()
  g.fillStyle = fill; lines.forEach((l, i) => put(l, top + pad + i * lh, (s, at) => g.fillText(s, at, top + pad + i * lh + base)))
  return { x: x - bw / 2, y: top, w: bw, h: bh }
}

// ---- captions: which words show when, as engine.caption_words / build_ass group them

type Word = Clip['words'][number] & { g?: unknown; edited?: boolean }
const FILLER = new Set(['um', 'uh', 'uhh', 'umm', 'erm', 'hmm', 'mm', 'uhm'])
const EMPH = new Set(['no', 'way', 'what', 'insane', 'crazy', 'wait', 'yes', 'never', 'impossible', 'clutch', 'holy',
  'omg', 'wtf', 'bro', 'stop', 'run', 'dead', 'help', 'why', 'how'])

export function captionWords(ws: Word[], o: RenderOpts): Word[] {
  const out: Word[] = []
  for (let w of ws) {
    const core = w.word.replace(/[^\w']/g, '').toLowerCase()
    if (o.caption_filler === false && FILLER.has(core)) continue
    if (o.caption_punct === false) { const t = w.word.replace(/[.,!?;:…"“”]+/g, '').trim(); if (!t) continue; w = { ...w, word: t } }
    out.push(w)
  }
  return out
}
export const emphasised = (w: string) => {
  const core = w.replace(/[^\w']/g, '')
  return EMPH.has(core.toLowerCase()) || w.endsWith('!') || (core.length > 2 && core === core.toUpperCase() && /[A-Z]/.test(core))
}
export interface Chunk { words: Word[]; start: number; end: number }
// a caption line doesn't end on a word that leads into the next ("I went to the | store"): engine.LINE_LEADS
const LINE_LEADS = new Set(['the', 'a', 'an', 'to', 'of', 'my', 'your', 'his', 'her', 'our', 'their', 'its', 'in', 'on',
  'at', 'for', 'with', 'from'])
const LINE_LEADS_SOFT = new Set(['and', 'or', 'but', 'this', 'that', 'i', "i'm", 'we', 'you', 'he', 'she', 'they',
  "it's", 'is', 'was', 'are', 'be', 'if', 'so', 'as'])

/** How bad ws[i:j] is as one line of at most m words: the same sums as the render (engine._line_cost). */
function lineCost(ws: Word[], i: number, j: number, m: number): number {
  const n = ws.length, k = j - i, last = ws[j - 1]!.word
  let c = 1 + 0.15 * (m - k)
  const bare = last.replace(/[^\w']/g, '').toLowerCase()
  if (j < n && /[\p{L}\p{N}]$/u.test(last)) c += LINE_LEADS.has(bare) ? 2 : LINE_LEADS_SOFT.has(bare) ? 0.8 : 0
  if (k === 1) c += 1.2
  if (j < n && /[,;:]$/.test(last)) c -= 0.8
  return c
}

/** One run of speech in lines of at most m words: the fewest, evenest lines that don't end on "the" or leave a
 *  word on its own (engine._balance). Ties go to the longer first line. */
function balance(ws: Word[], m: number): Word[][] {
  const n = ws.length
  if (n <= m) return [ws]
  const best = [0, ...Array<number>(n).fill(Infinity)], back = Array<number>(n + 1).fill(0)
  for (let j = 1; j <= n; j++) {
    for (let i = j - 1; i >= Math.max(0, j - m); i--) {
      const c = best[i]! + lineCost(ws, i, j, m)
      if (c < best[j]! - 1e-9) { best[j] = c; back[j] = i }
    }
  }
  const lines: Word[][] = []
  for (let j = n; j > 0; j = back[j]!) lines.unshift(ws.slice(back[j]!, j))
  return lines
}

export function chunksFor(c: Pick<Clip, 'words' | 'start' | 'end'>, o: RenderOpts): Chunk[] {
  const ws = captionWords((c.words as Word[]).filter(w => w.start >= c.start - 0.2 && w.start < c.end), o)
  const runs: Word[][] = []
  let ch: Word[] = []
  for (const w of ws) {
    const prev = ch.at(-1)
    // a line typed in the Captions tab stays together (g); otherwise runs of speech end at pauses and sentence
    // ends, and each is split into balanced lines
    const brk = prev && ((w.g || prev.g) ? w.g !== prev.g : (w.start - prev.end > 0.6 || /[.?!]$/.test(prev.word) || (!!o.speakers && (w.sp ?? 0) !== (prev.sp ?? 0))))   // someone else talks
    if (brk) { runs.push(ch); ch = [] }
    ch.push(w)
  }
  if (ch.length) runs.push(ch)
  const m = Math.max(1, Number(o.words_per_line) || 1)
  const chunks = runs.flatMap(r => r[0]!.g ? [r] : balance(r, m))
  return chunks.map((k, i) => {
    const last = k.at(-1)!
    const end = i + 1 < chunks.length ? Math.min(Math.max(last.end, last.end + 0.3), chunks[i + 1]![0]!.start) : last.end + 0.4
    return { words: k, start: k[0]!.start, end: Math.min(end, c.end) }
  })
}

export const maskWord = (w: string) => w.replace(/^(\W*)(\w)(\w*)/, (_m, a: string, b: string, r: string) => a + b + '*'.repeat(r.length))
/** A replacement from Settings › Caption words, keeping the word's capitals. */
export function replaceWord(w: string, table: Record<string, string>): string {
  const core = w.replace(/^\W+|\W+$/g, ''), r = table[core.toLowerCase()]
  if (r === undefined || !core) return w
  const rr = core === core.toUpperCase() && core.length > 1 ? r.toUpperCase()
    : core[0] === core[0]!.toUpperCase() ? r.charAt(0).toUpperCase() + r.slice(1) : r
  return w.replace(core, rr)
}
type Flag = { source?: string; cat?: string; status?: string; start?: number; end?: number }
/** What will be masked: fixes made in Review, and automatic censoring when it's on. */
export function censorWord(c: Clip, w: Word, safety: Pick<Safety, 'enabled' | 'censor' | 'censor_categories'> | undefined): string {
  const abs = w.start + 0.01
  const fixes = ((c.check?.fixes ?? []) as Array<{ span?: [number, number] }>).filter(f => f.span)
  if (fixes.some(f => abs >= f.span![0] - 0.02 && abs <= f.span![1] + 0.02)) return maskWord(w.word)
  if (!safety?.enabled || !safety.censor || safety.censor === 'off' || !c.safety) return w.word
  const t = w.start - c.start + 0.01
  return (c.safety.flags as Flag[]).some(f => f.source === 'speech' && safety.censor_categories.includes(f.cat ?? '') && f.status !== 'accepted'
    && f.status !== 'dismissed' && t >= (f.start ?? 0) - 0.02 && t <= (f.end ?? 0) + 0.02) ? maskWord(w.word) : w.word
}

export interface Cap { texts: string[]; hi: number; t0: number; wt?: number; emph?: boolean[]; theirs?: string | undefined }   // theirs: someone else's colour (6.28.0)
export function captionAt(c: Clip, t: number, o: RenderOpts, table: Record<string, string>, safety?: Pick<Safety, 'enabled' | 'censor' | 'censor_categories'>): Cap | null {
  t -= (Number(o.caption_offset) || 0) / 1000          // captions moved earlier or later (Text › Timing)
  for (const ch of chunksFor(c, o)) {
    if (t >= ch.start && t < ch.end) {
      let hi = 0
      ch.words.forEach((w, j) => { if (w.start <= t) hi = j })
      return { texts: ch.words.map(w => { const x = replaceWord(censorWord(c, w, safety), table); return o.uppercase ? x.toUpperCase() : x }),
        hi, t0: ch.start, wt: ch.words[hi]!.start, emph: ch.words.map(w => !!o.caption_emph && emphasised(w.word)), theirs: personColour(o, ch.words[0]!.sp) }
    }
  }
  return null
}

/** The caption colour of person sp; none for the main person, whose captions keep the style as it is. */
export const personColour = (o: RenderOpts, sp: number | undefined): string | undefined => {
  const cs = Array.isArray(o.speaker_colors) && o.speaker_colors.length ? o.speaker_colors : ['#4fd1ff']
  return o.speakers && sp ? cs[(sp - 1) % cs.length] : undefined
}

export function capAnchor(capY: number, Wd: number, Ht: number, o: RenderOpts): [number, number] {
  const oh = outSize(o)[1]
  if (o.caption_pos === 'custom') return [clamp(Number(o.cap_x), 0.3, 0.7) * Wd, clamp(Number(o.cap_y) * Ht, Ht * 120 / oh, Ht - Ht * 120 / oh)]
  const y = ({ top: Ht * 0.22, middle: Ht * 0.5, bottom: Ht * 0.78 } as Record<string, number>)[String(o.caption_pos)] ?? capY
  return [Wd / 2, clamp(y, Ht * 260 / oh, Ht - Ht * 220 / oh)]
}

export function drawCaption(g: CanvasRenderingContext2D, cap: Cap, capY: number, Wd: number, Ht: number, t: number, o: RenderOpts): Box {
  const k = Wd / outSize(o)[0], st = o.caption_style
  // someone else: their colour, with the word being said in white (glow: the glow is their colour)
  const hi = !cap.theirs ? String(o.caption_color) : st === 'glow' ? cap.theirs : '#fff', base = cap.theirs && st !== 'glow' ? cap.theirs : '#fff'
  const [cx, cy] = capAnchor(capY, Wd, Ht, o)
  const chars = cap.texts.join(' ').length, capX = Math.floor(cx / k)
  const fs1080 = captionSize(cap.texts, o, 2 * (Math.min(capX, outSize(o)[0] - capX) - 70)), fs = fs1080 * k
  g.save()                                     // (the letter spacing is the captions' own)
  exportFont(g, o.caption_font, fs, k); g.textAlign = 'left'
  const bord = Math.max(4, Math.floor(fs1080 / 12)) * k * clamp(Number(o.cap_outline ?? 100), 0, 250) / 100
  // the same animations as the render: how a group comes in, and how the word being said moves
  let motion = String(o.caption_motion || (o.caption_anim ? 'pop' : 'none'))
  if (st === 'clean' && motion === 'pop') motion = 'none'
  const dur = 0.12 * 100 / clamp(Number(o.caption_speed) || 100, 50, 200), age = t - cap.t0, wage = t - (cap.wt ?? cap.t0)
  const sc = motion === 'pop' && age >= 0 && age < dur ? 1.14 - 0.14 * age / dur : 1
  const inP = clamp(age / (2 * dur), 0, 1)
  const alpha = motion === 'fade' || motion === 'slide' ? inP : 1, dy = motion === 'slide' ? fs * 0.6 * (1 - inP) : 0
  // the word being said, bigger than the rest: it takes that much more room on its line, as in the export
  const end = st === 'glow' ? 1.12 : 1, big = (() => {
    if (motion !== 'word' && motion !== 'bounce') return end
    if (wage < 0 || wage >= dur) return end
    if (motion === 'word') return 1.32 + (end - 1.32) * wage / dur
    return wage < dur / 2 ? 0.7 + 0.52 * wage / (dur / 2) : 1.22 + (end - 1.22) * (wage - dur / 2) / (dur / 2)
  })()
  const scaleOf = (i: number) => (i === cap.hi ? big : 1)
  const sp = g.measureText(' ').width, widths = cap.texts.map((w, i) => g.measureText(w).width * scaleOf(i))
  const wide = (idx: number[]) => idx.reduce((a, i) => a + widths[i]!, 0) + sp * (idx.length - 1)
  const maxW = 2 * (Math.min(cx, Wd - cx) - 70 * k), all = cap.texts.map((_w, i) => i)
  const spacing = clamp(Number(o.caption_spacing) || 100, 100, 200)
  // more line spacing: a caption too wide for one line is split into two balanced ones (engine._join_lines); otherwise
  // it's wrapped where it's full
  let lines: number[][], gap = 0
  if (spacing > 100 && all.length > 1 && chars * fs * (o.uppercase ? 0.62 : 0.54) > maxW) {
    let acc = 0, best = 1, bd = Infinity
    for (let i = 1; i < all.length; i++) { acc += cap.texts[i - 1]!.length + 1; if (Math.abs(acc - chars / 2) < bd) { bd = Math.abs(acc - chars / 2); best = i } }
    lines = [all.slice(0, best), all.slice(best)]; gap = fs * (spacing - 100) / 100
  } else lines = wrapLike(all, wide, maxW)
  const heights = lines.map(idx => fs * Math.max(1, ...idx.map(scaleOf)))
  const tall = heights.reduce((a, h) => a + h, 0) + gap * (lines.length - 1), y0 = cy - tall / 2
  g.save(); g.globalAlpha *= alpha; g.translate(0, dy); g.translate(cx, cy); g.scale(sc, sc); g.translate(-cx, -cy)
  let minX = Infinity, maxX = -Infinity
  lines.forEach((idx, li) => {
    const lwid = wide(idx)
    let x = cx - lwid / 2
    minX = Math.min(minX, x); maxX = Math.max(maxX, x + lwid)
    const y = y0 + heights.slice(0, li).reduce((a, h) => a + h + gap, 0) + baseline(o.caption_font, heights[li]!)
    for (const i of idx) {
      const on = i === cap.hi, word = cap.texts[i]!
      if (motion === 'reveal' && i > cap.hi) { x += widths[i]! + sp; continue }     // not said yet: its place is kept
      const ws = scaleOf(i)
      g.save()
      if (ws !== 1) { g.translate(x, y); g.scale(ws, ws); g.translate(-x, -y) }
      const strong = !!cap.emph?.[i] && !on
      g.lineJoin = 'round'
      g.shadowColor = 'transparent'; g.shadowBlur = 0; g.shadowOffsetX = g.shadowOffsetY = 0
      if (st === 'clean') {
        const sh = clamp(Number(o.cap_shadow ?? 100), 0, 250) / 100
        g.shadowColor = sh ? 'rgba(0,0,0,.6)' : 'transparent'; g.shadowBlur = 6 * k * sh; g.shadowOffsetX = g.shadowOffsetY = 4 * k * sh
        g.fillStyle = strong ? hi : base; g.fillText(word, x, y)
      } else if (st === 'glow') {
        g.shadowColor = hi; g.shadowBlur = Math.max(5, fs1080 / 8) * k * 1.6
        g.lineWidth = bord * 2; g.strokeStyle = hi; g.strokeText(word, x, y)
        g.shadowBlur = 0; g.fillStyle = '#fff'; g.fillText(word, x, y)
      } else if (st === 'box' && on) {
        g.lineWidth = Math.max(8, Math.floor(fs1080 * 0.22)) * k * 2; g.strokeStyle = hi; g.strokeText(word, x, y)
        g.fillStyle = '#141414'; g.fillText(word, x, y)
      } else {
        g.lineWidth = bord * 2; g.strokeStyle = '#000'; g.strokeText(word, x, y)
        g.fillStyle = (st === 'pop' && on) || (st === 'karaoke' && i <= cap.hi) || (strong && st !== 'karaoke') ? hi : base
        g.fillText(word, x, y)
      }
      g.restore()
      x += widths[i]! + sp
    }
  })
  g.restore(); g.restore()
  return { x: minX - bord, y: y0 - bord, w: maxX - minX + 2 * bord, h: tall + 2 * bord }
}

// ---- watermark layers (Settings › Watermark), with each layer's box for dragging

const wmImages = new Map<string, HTMLImageElement>()
export function wmImage(path: string, onLoad: () => void): HTMLImageElement {
  const url = wmUrl(path)
  let im = wmImages.get(url)
  if (!im) { im = new Image(); im.onload = onLoad; im.src = url; wmImages.set(url, im) }
  return im
}
export function drawMarks(g: CanvasRenderingContext2D, marks: Mark[], Wd: number, Ht: number, t: number, dragging: number,
  onLoad: () => void, textW = Wd): Array<Box | null> {
  return marks.map((m, i) => {
    if (i !== dragging && (t < m.start || (m.end && t > m.end))) return null
    g.save()
    g.globalAlpha = clamp(m.opacity / 100, 0.05, 1)
    let box: Box
    if (m.kind === 'image') {
      const im = wmImage(m.image, onLoad)
      if (!im.complete || !im.naturalWidth) { g.restore(); return null }
      const { bw, bh } = imageBox(m, Wd, im.naturalWidth, im.naturalHeight), [x, y] = markAnchor(m, Wd, Ht, bw, bh)
      g.translate(x + bw / 2, y + bh / 2); g.rotate(m.rotation * Math.PI / 180)
      g.drawImage(im, -bw / 2, -bh / 2, bw, bh)
      box = { x, y, w: bw, h: bh }
    } else box = drawTextMark(g, m, Wd, Ht, textW)
    g.restore()
    return box
  })
}

/** What TikTok's own buttons and caption cover, so text can be kept clear of them. */
export function drawGuides(g: CanvasRenderingContext2D, Wd: number, Ht: number, snapX: boolean) {
  g.save()
  g.fillStyle = 'rgba(255,70,90,.13)'
  g.fillRect(Wd * 0.86, Ht * 0.36, Wd * 0.14, Ht * 0.5); g.fillRect(0, Ht * 0.86, Wd, Ht * 0.14); g.fillRect(0, 0, Wd, Ht * 0.06)
  g.fillStyle = 'rgba(255,255,255,.55)'; g.font = `500 ${Math.round(Wd / 40)}px Inter, "Segoe UI", sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle'
  g.fillText('Covered by TikTok', Wd / 2, Ht * 0.93)
  if (snapX) { g.strokeStyle = 'rgba(255,214,102,.9)'; g.lineWidth = 1; g.setLineDash([6, 5]); g.beginPath(); g.moveTo(Wd / 2, 0); g.lineTo(Wd / 2, Ht); g.stroke() }
  g.restore()
}
export function drawSelection(g: CanvasRenderingContext2D, r: Box | null | undefined, strong: boolean) {
  if (!r) return
  g.save(); g.strokeStyle = strong ? '#fff' : 'rgba(255,255,255,.7)'; g.lineWidth = 1.5; g.setLineDash(strong ? [] : [5, 4])
  g.strokeRect(r.x - 4, r.y - 4, r.w + 8, r.h + 8)
  if (strong) {
    g.fillStyle = '#fff'
    for (const [x, y] of [[r.x - 4, r.y - 4], [r.x + r.w + 4, r.y - 4], [r.x - 4, r.y + r.h + 4], [r.x + r.w + 4, r.y + r.h + 4]] as const) { g.beginPath(); g.arc(x, y, 4, 0, 7); g.fill() }
  }
  g.restore()
}

/** Where a dragged item lands (the original page's pointermove): shares of the frame, snapping to the middle. */
export function dragPlace(what: string, cx: number, top: number, cy: number, Wd: number, Ht: number, o: RenderOpts): { patch: Partial<RenderOpts> | Partial<Mark>; snapX: boolean } {
  let fx = cx / Wd
  const snapX = Math.abs(fx - 0.5) < 0.025
  if (snapX) fx = 0.5
  const r4 = (v: number) => Math.round(clamp(v, 0, 1) * 1e4) / 1e4
  if (what.startsWith('wm')) return { patch: { pos: 'free', x: r4(fx), y: r4(cy / Ht) } as Partial<Mark>, snapX }
  if (what === 'title') return { patch: { title_x: clamp(fx, 0.3, 0.7), title_y: clamp(top / Ht, 0, 0.92) }, snapX }
  const oh = outSize(o)[1]
  return { patch: { caption_pos: 'custom', cap_x: clamp(fx, 0.3, 0.7), cap_y: clamp(cy / Ht, 120 / oh, 1 - 120 / oh) }, snapX }
}
