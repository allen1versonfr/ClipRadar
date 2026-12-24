import type { ThumbFrame } from '../../api/schemas'
import { fontCss } from '../watermark/geometry'

// A YouTube thumbnail, drawn on a canvas (6.39.0). The small choices, the big preview and the saved picture are all this one
// drawing, so what you see is what goes to YouTube.

export const W = 1280, H = 720
export const COLORS: Array<[string, string]> = [['#ffe03c', 'Yellow'], ['#ff4d4d', 'Red'], ['#3cf0ff', 'Blue'], ['#5dff6b', 'Green'], ['#ff6bd6', 'Pink'], ['#ffffff', 'White']]
export const FONT_CHOICES: Array<[string, string]> = [['luckiest', 'Luckiest'], ['bangers', 'Bangers'], ['montserrat', 'Montserrat'], ['poppins', 'Poppins']]

/** the streamer cut out with an outline, the face big in a box, or the frame as it is */
export type Look = 'cut' | 'box' | 'full'
/** The look a frame can have: a cut-out needs one that came out well, a box needs a face. */
export const lookOf = (f: ThumbFrame, look: Look): Look => look === 'cut' && !f.person ? lookOf(f, 'box') : look === 'box' && !f.face ? 'full' : look

export interface Design {
  frame: string; words: string; font: string; color: string
  /** the side the words are on; the face takes the other */
  side: 'left' | 'right'
  /** the face's size, in percent */
  size: number
  look: Look
  /** where the arrow points; null for no arrow */
  arrow: { x: number; y: number } | null
  dark: boolean
}

export interface Line { text: string; hit: boolean; size: number; width: number }
const TEXT_W = 590, TEXT_H = 600, STEP = 0.98, BIG = 215, SMALL = 165

/** The words as lines: a starred word (*impossible*) is in colour, on a line of its own; short words before it share one.
 *  Every line fits the words' side. measure(text) is its width at 100 px. */
export function layout(words: string, measure: (text: string) => number): Line[] {
  const rows: Array<{ text: string; hit: boolean }> = []
  for (const part of words.toUpperCase().split(/(\*[^*]+\*)/)) {
    const hit = part.length > 2 && part.startsWith('*') && part.endsWith('*')
    if (hit) { rows.push({ text: part.slice(1, -1).trim(), hit }); continue }
    for (const w of part.replaceAll('*', '').split(/\s+/).filter(Boolean)) {
      const last = rows.at(-1)
      if (last && !last.hit && last.text.length + 1 + w.length <= 9) last.text += ` ${w}`
      else rows.push({ text: w, hit: false })
    }
  }
  const lines = rows.filter(r => r.text).map(r => {
    const w = Math.max(1, measure(r.text)) / 100
    return { ...r, w, size: Math.min(r.hit ? BIG : SMALL, TEXT_W / w) }
  })
  const tall = lines.reduce((n, l) => n + l.size * STEP, 0)
  const fit = tall > TEXT_H ? TEXT_H / tall : 1
  return lines.map(({ text, hit, w, size }) => ({ text, hit, size: size * fit, width: w * size * fit }))
}

/** What the arrow points at, kept where all of its circle shows. */
export const aim = (x: number, y: number) => ({ x: Math.round(Math.min(W - 75, Math.max(75, x))), y: Math.round(Math.min(H - 75, Math.max(75, y))) })

/** The part of the frame around the face for the box, in the frame's pixels. A facecam's box stays inside the facecam. */
export function faceCrop(face: number[], cam: number[] | null | undefined, w: number, h: number, size: number, ratio: number) {
  const [x1, y1, x2, y2] = face as [number, number, number, number]
  const lim = cam ? { x: cam[0]! * w, y: cam[1]! * h, w: cam[2]! * w, h: cam[3]! * h } : { x: 0, y: 0, w, h }
  const ch = Math.min((y2 - y1) * h * 2.3 * 100 / size, lim.h, lim.w / ratio)
  const cw = ch * ratio
  const cx = (x1 + x2) / 2 * w, cy = (y1 + y2) / 2 * h + ch * 0.04        // a little room for the hair
  return { x: Math.min(lim.x + lim.w - cw, Math.max(lim.x, cx - cw / 2)), y: Math.min(lim.y + lim.h - ch, Math.max(lim.y, cy - ch / 2)), w: cw, h: ch }
}

/** Where the whole frame goes when it is the picture: big enough to fill it, the face moved to its side as far as the frame reaches. */
export function place(face: number[] | null | undefined, w: number, h: number, fx: number, size: number) {
  const cover = Math.max(W / w, H / h)
  const s = cover * Math.max(1, face ? size / 100 : 1)
  const u = face ? (face[0]! + face[2]!) / 2 : 0.5, v = face ? (face[1]! + face[3]!) / 2 : 0.5
  return {
    x: Math.min(0, Math.max(W - w * s, (face ? fx : W / 2) - u * w * s)),
    y: Math.min(0, Math.max(H - h * s, H * (face ? 0.45 : 0.5) - v * h * s)), w: w * s, h: h * s,
  }
}

/** The background behind a cut-out or a boxed face: the frame, closer in when that leaves the facecam out of it. */
export function backdrop(cam: number[] | null | undefined, w: number, h: number) {
  const at = place(null, w, h, W / 2, 100)
  if (!cam) return at
  const [x, y, cw, ch] = cam as [number, number, number, number]
  const free = [{ share: x, axis: 'x', end: 0 }, { share: 1 - x - cw, axis: 'x', end: 1 }, { share: y, axis: 'y', end: 0 }, { share: 1 - y - ch, axis: 'y', end: 1 }]
    .sort((a, b) => b.share - a.share)[0]!
  if (free.share < 0.6) return at                         // too close in: the facecam stays
  const s = 1 / free.share, bw = at.w * s, bh = at.h * s
  // the free side fills the picture; the other way, away from the facecam
  const ex = free.axis === 'x' ? free.end : x + cw / 2 < 0.5 ? 1 : 0, ey = free.axis === 'y' ? free.end : y + ch / 2 < 0.5 ? 1 : 0
  return { x: (W - bw) * ex, y: (H - bh) * ey, w: bw, h: bh }
}

/** Where the cut-out goes: the face at fx and a set height, standing on the bottom edge; a side that cuts them off goes
 *  to the picture's own edge when it's the outer one. */
export function stand(f: ThumbFrame, w: number, h: number, fx: number, size: number) {
  const face = f.face!, [bx, by, bw, bh] = f.person!.box as [number, number, number, number]
  const k = 330 * size / 100 / Math.max(1, (face[3]! - face[1]!) * h)
  const r = { x: fx - ((face[0]! + face[2]!) / 2 - bx) * w * k, y: H * 0.47 - ((face[1]! + face[3]!) / 2 - by) * h * k, w: bw * w * k, h: bh * h * k }
  if (r.y + r.h < H + 2) r.y = H + 2 - r.h
  if (fx > W / 2 && f.person!.right && r.x + r.w < W + 14) r.x = W + 14 - r.w
  if (fx < W / 2 && f.person!.left && r.x > -14) r.x = -14
  return r
}

/** The first look of choice n: its own lettering, colours and extras, so the six differ. Four are cut out, two in a box. */
export function preset(f: ThumbFrame, n: number): Design {
  const face = f.face, u = face ? (face[0]! + face[2]!) / 2 : 0
  const look: Look = !face ? 'full' : f.person && n % 3 !== 2 ? 'cut' : f.person || f.cam || face[3]! - face[1]! < 0.25 ? 'box' : 'full'
  const side = face && look === 'full' ? (u >= 0.5 ? 'left' : 'right') : n % 2 ? 'right' : 'left'
  return {
    frame: f.id, words: f.words, font: FONT_CHOICES[n % 4]![0], color: COLORS[[0, 2, 1, 3, 4][n % 5]!]![0], side, size: look === 'full' ? 120 : 100, look,
    arrow: null, dark: look === 'full' || n % 3 === 1,
  }
}

function arrow(g: CanvasRenderingContext2D, at: { x: number; y: number }, side: Design['side']) {
  // in from the words' side, or from the other when there's no room for it there
  const dx = side === 'left' ? (at.x > 330 ? -1 : 1) : at.x < W - 330 ? 1 : -1
  const path = () => {
    g.beginPath(); g.arc(at.x, at.y, 60, 0, 7)
    g.moveTo(at.x + dx * 190, at.y - 32); g.quadraticCurveTo(at.x + dx * 125, at.y - 52, at.x + dx * 74, at.y - 16)
    g.moveTo(at.x + dx * 113, at.y - 56); g.lineTo(at.x + dx * 74, at.y - 16); g.lineTo(at.x + dx * 124, at.y)
    g.stroke()
  }
  g.lineCap = g.lineJoin = 'round'
  g.strokeStyle = 'rgba(0,0,0,.4)'; g.lineWidth = 24; path()
  g.strokeStyle = '#ff2d2d'; g.lineWidth = 15; path()
}

/** The cut-out with a white edge and a glow in the words' colour around it. */
function streamer(g: CanvasRenderingContext2D, cut: HTMLImageElement, r: { x: number; y: number; w: number; h: number }, color: string, k: number) {
  const c = document.createElement('canvas')
  c.width = g.canvas.width; c.height = g.canvas.height
  const s = c.getContext('2d')
  if (!s) return
  // the white shape: the cut-out a little to every side, then filled in
  for (let i = 0; i < 32; i++) {
    const a = i / 32 * 2 * Math.PI
    s.drawImage(cut, (r.x + Math.cos(a) * 9) * k, (r.y + Math.sin(a) * 9) * k, r.w * k, r.h * k)
  }
  s.globalCompositeOperation = 'source-in'
  s.fillStyle = '#fff'; s.fillRect(0, 0, c.width, c.height)
  g.save()
  g.setTransform(1, 0, 0, 1, 0, 0)
  g.shadowColor = color; g.shadowBlur = 42 * k
  g.drawImage(c, 0, 0); g.drawImage(c, 0, 0)
  g.restore()
  g.drawImage(cut, r.x, r.y, r.w, r.h)
}

/** Draw it, on a canvas of any size (16:9). cut: the streamer cut out of the frame, for that look. */
export function draw(c: HTMLCanvasElement, img: HTMLImageElement, f: ThumbFrame, d: Design, cut?: HTMLImageElement | null) {
  const g = c.getContext('2d')
  const w = img.naturalWidth, h = img.naturalHeight
  if (!g || !w || !h) return
  const k = c.width / W, fx = d.side === 'left' ? 960 : 320
  g.setTransform(k, 0, 0, k, 0, 0)
  g.imageSmoothingQuality = 'high'
  g.fillStyle = '#000'; g.fillRect(0, 0, W, H)
  const look = lookOf(f, d.look), boxed = look === 'box'
  if (look === 'full') {
    const at = place(f.face, w, h, fx, d.size)
    g.drawImage(img, at.x, at.y, at.w, at.h)
  } else {
    const at = backdrop(f.cam, w, h)
    const blur = !f.cam ? 14 : boxed ? 0 : 6                // the same person twice: only the one in front is sharp
    if (blur) {
      g.filter = `blur(${blur * k}px)`
      g.drawImage(img, at.x - 40, at.y - 23, at.w + 80, at.h + 46)
      g.filter = 'none'
    } else g.drawImage(img, at.x, at.y, at.w, at.h)
  }
  if (d.dark) {
    g.fillStyle = 'rgba(0,0,0,.48)'
    if (f.face && look === 'full') {                               // only behind the words: the face is in the picture itself
      const from = d.side === 'left' ? 0 : W, fade = g.createLinearGradient(from, 0, W - from, 0)
      fade.addColorStop(0, 'rgba(0,0,0,.72)'); fade.addColorStop(0.35, 'rgba(0,0,0,.6)'); fade.addColorStop(0.62, 'rgba(0,0,0,0)')
      g.fillStyle = fade
    }
    g.fillRect(0, 0, W, H)
  }
  if (boxed) {
    const b = { x: fx - 285, y: 70, w: 570, h: 580 }
    const s = faceCrop(f.face!, f.cam, w, h, d.size, b.w / b.h)
    g.save()
    g.shadowColor = 'rgba(0,0,0,.6)'; g.shadowBlur = 30 * k
    g.fillStyle = '#fff'; g.beginPath(); g.roundRect(b.x, b.y, b.w, b.h, 26); g.fill()
    g.shadowColor = 'transparent'
    g.beginPath(); g.roundRect(b.x + 9, b.y + 9, b.w - 18, b.h - 18, 18); g.clip()
    g.drawImage(img, s.x, s.y, s.w, s.h, b.x + 9, b.y + 9, b.w - 18, b.h - 18)
    g.restore()
  }
  if (look === 'cut' && cut?.naturalWidth) streamer(g, cut, stand(f, w, h, fx, d.size), d.color, k)
  g.textAlign = d.side === 'left' ? 'left' : 'right'
  g.textBaseline = 'alphabetic'; g.lineJoin = 'round'
  g.font = fontCss(d.font, 100)
  const lines = layout(d.words, t => g.measureText(t).width)
  let y = H / 2 - lines.reduce((n, l) => n + l.size * STEP, 0) / 2
  const x = d.side === 'left' ? 48 : W - 48
  for (const l of lines) {
    g.font = fontCss(d.font, l.size)
    const base = y + l.size * 0.84
    g.strokeStyle = '#000'; g.lineWidth = Math.max(10, l.size * 0.14); g.strokeText(l.text, x, base)
    g.fillStyle = l.hit ? d.color : '#fff'; g.fillText(l.text, x, base)
    y += l.size * STEP
  }
  if (d.arrow) arrow(g, d.arrow, d.side)
}

/** The picture for YouTube: a JPG under its 2 MB limit. */
export function toJpg(img: HTMLImageElement, f: ThumbFrame, d: Design, cut?: HTMLImageElement | null): string {
  const c = document.createElement('canvas')
  c.width = W; c.height = H
  draw(c, img, f, d, cut)
  let out = ''
  for (const q of [0.93, 0.85, 0.75, 0.6]) {
    out = c.toDataURL('image/jpeg', q)
    if (out.length * 0.75 < 1_950_000) break
  }
  return out
}
