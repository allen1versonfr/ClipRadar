import type { ThumbFrame } from '../../api/schemas'
import { fontCss } from '../watermark/geometry'

// A YouTube thumbnail, drawn on a canvas (6.39.0). The small choices, the big preview and the saved picture are all this one
// drawing, so what you see is what goes to YouTube.

export const W = 1280, H = 720
export const COLORS: Array<[string, string]> = [['#ffe03c', 'Yellow'], ['#ff4d4d', 'Red'], ['#3cf0ff', 'Blue'], ['#5dff6b', 'Green'], ['#ff6bd6', 'Pink'], ['#ffffff', 'White']]
export const FONT_CHOICES: Array<[string, string]> = [['luckiest', 'Luckiest'], ['bangers', 'Bangers'], ['montserrat', 'Montserrat'], ['poppins', 'Poppins']]

/** the streamer cut out with an outline, the face big in a box, the frame as it is, or a video call with a speech bubble */
export type Look = 'cut' | 'box' | 'full' | 'call' | 'split' | 'react'
/** The look a frame can have: a cut-out needs one that came out well, a box needs a face. */
export const lookOf = (f: ThumbFrame, look: Look): Look => look === 'cut' && !f.person ? lookOf(f, 'box') : look === 'react' && !f.person ? lookOf(f, 'box') : (look === 'box' || look === 'call' || look === 'split') && !f.face ? 'full' : look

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
  /** Call and Side by side: the second person, 'same' for the one in this frame, a frame's id for another moment's, '' for
   *  one person. Reaction: a frame's id for the picture behind, '' for this frame's. */
  other?: string
  /** Call: the names on the tiles, left and right */
  name?: string
  name2?: string
  /** a second shout, big along the bottom */
  words2?: string
  /** names put anywhere on the picture */
  labels?: Label[]
}
export interface Label { text: string; x: number; y: number }
export const MOST_LABELS = 3
/** The other frame a look uses, and where the face is in it (Reaction's picture behind needs none). */
export interface Mate { img: HTMLImageElement; face?: number[] | null; cam?: number[] | null }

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
  // 6.42.0: one of the six is a video call, two when there are two people to put in it
  const call = !!face && (n === 2 || (!!f.face2 && n === 5))
  // and one side by side when there are two, one a reaction when there's a facecam to take them out of
  const split = !!f.face2 && n === 4, react = !!f.person && !!f.cam && n === 3
  const look: Look = !face ? 'full' : call ? 'call' : split ? 'split' : react ? 'react' : f.person && n % 3 !== 2 ? 'cut' : f.person || f.cam || face[3]! - face[1]! < 0.25 ? 'box' : 'full'
  const side = face && look === 'full' ? (u >= 0.5 ? 'left' : 'right') : n % 2 ? 'right' : 'left'
  return {
    frame: f.id, words: f.words, font: call ? 'montserrat' : FONT_CHOICES[n % 4]![0], color: COLORS[call ? 0 : [0, 2, 1, 3, 4][n % 5]!]![0], side, size: look === 'full' ? 120 : 100, look,
    other: f.face2 && !react ? 'same' : '',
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

type Box = { x: number; y: number; w: number; h: number }

/** Call: where the tiles go. Two side by side, or one with room beside it for the bubble, on the words' side. */
export function tiles(two: boolean, side: Design['side']): Box[] {
  if (two) return [{ x: 16, y: 112, w: 616, h: 488 }, { x: 648, y: 112, w: 616, h: 488 }]
  return [{ x: side === 'left' ? 334 : 16, y: 100, w: 930, h: 523 }]
}

/** Two people in one frame: each one's tile stops half way to the other, so neither shows twice. */
export function halves(a: number[], b: number[]): [number[], number[]] {
  const left = a[0]! + a[2]! <= b[0]! + b[2]!
  const mid = left ? (a[2]! + b[0]!) / 2 : (b[2]! + a[0]!) / 2
  const l = [0, 0, mid, 1], r = [mid, 0, 1 - mid, 1]
  return left ? [l, r] : [r, l]
}

interface Person { img: HTMLImageElement; face: number[]; cam?: number[] | null | undefined }

/** Call: who is in which tile, left to right. */
function people(img: HTMLImageElement, f: ThumbFrame, d: Design, mate?: Mate | null): Person[] {
  if (d.other === 'same' && f.face2) {
    const [a, b] = halves(f.face!, f.face2)
    const one = { img, face: f.face!, cam: f.cam ?? a }, two = { img, face: f.face2, cam: b }
    return a[0] === 0 ? [one, two] : [two, one]
  }
  // alone, still without the person beside them
  const one = { img, face: f.face!, cam: f.cam ?? (f.face2 ? halves(f.face!, f.face2)[0] : null) }
  return mate?.face && d.other ? [one, { ...mate, face: mate.face }] : [one]
}

/** A small speaker with its sound, the sign Discord puts by a name. */
function speaker(g: CanvasRenderingContext2D, x: number, y: number, color: string) {
  g.fillStyle = color; g.strokeStyle = color; g.lineWidth = 3
  g.beginPath(); g.moveTo(x, y - 5); g.lineTo(x + 6, y - 5); g.lineTo(x + 14, y - 12); g.lineTo(x + 14, y + 12); g.lineTo(x + 6, y + 5); g.lineTo(x, y + 5); g.closePath(); g.fill()
  for (const r of [6, 12]) { g.beginPath(); g.arc(x + 15, y, r, -0.9, 0.9); g.stroke() }
}

/** The buttons along the bottom of a call: camera, microphone, screen, headphones, hang up. */
function buttons(g: CanvasRenderingContext2D) {
  const y = 670
  for (let i = 0; i < 5; i++) {
    const x = 640 + (i - 2) * 82
    g.fillStyle = i === 4 ? '#da373c' : i === 1 ? '#f2f3f5' : '#2b2d31'
    g.beginPath(); g.arc(x, y, 33, 0, 7); g.fill()
    g.strokeStyle = g.fillStyle = i === 1 ? '#111214' : '#f2f3f5'; g.lineWidth = 4
    g.beginPath()
    if (i === 0) { g.roundRect(x - 16, y - 10, 22, 20, 4); g.moveTo(x + 8, y - 3); g.lineTo(x + 17, y - 10); g.lineTo(x + 17, y + 10); g.lineTo(x + 8, y + 3) }
    else if (i === 1) { g.roundRect(x - 6, y - 17, 12, 22, 6); g.moveTo(x - 13, y - 2); g.arc(x, y - 2, 13, Math.PI, 0, true); g.moveTo(x, y + 11); g.lineTo(x, y + 17); g.moveTo(x - 15, y + 15); g.lineTo(x + 15, y - 17) }
    else if (i === 2) { g.roundRect(x - 17, y - 13, 34, 24, 3); g.moveTo(x, y + 6); g.lineTo(x, y - 8); g.moveTo(x - 7, y - 2); g.lineTo(x, y - 8); g.lineTo(x + 7, y - 2) }
    else if (i === 3) { g.arc(x, y, 15, Math.PI, 0); g.roundRect(x - 17, y, 8, 12, 3); g.roundRect(x + 9, y, 8, 12, 3) }
    else { g.lineWidth = 11; g.lineCap = 'round'; g.arc(x, y + 14, 22, Math.PI * 1.25, Math.PI * 1.75) }
    g.stroke()
  }
  g.lineCap = 'butt'
}

/** The words in a white speech bubble, its tail pointing at whoever says them. */
function bubble(g: CanvasRenderingContext2D, d: Design, at: { x: number; y: number; w: number; h: number }, to: { x: number; y: number }) {
  g.font = fontCss(d.font, 100)
  const rows = layout(d.words, t => g.measureText(t).width)
  if (!rows.length) return
  const tall = rows.reduce((n, l) => n + l.size * STEP, 0)
  const fit = Math.min(1, at.w * 0.74 / Math.max(...rows.map(l => l.width)), at.h * 0.7 / tall)
  const cx = at.x + at.w / 2, cy = at.y + at.h / 2, rx = at.w / 2, ry = at.h / 2
  const a = Math.atan2((to.y - cy) / ry, (to.x - cx) / rx)
  const edge = (t: number) => [cx + Math.cos(t) * rx, cy + Math.sin(t) * ry] as const
  const shape = () => {
    g.beginPath(); g.ellipse(cx, cy, rx, ry, 0, a + 0.2, a - 0.2 + 2 * Math.PI)
    g.lineTo(cx + Math.cos(a) * rx * 1.3, cy + Math.sin(a) * ry * 1.45); g.closePath()
  }
  g.lineJoin = 'round'
  g.save(); g.shadowColor = 'rgba(0,0,0,.55)'; g.shadowBlur = 24; g.fillStyle = '#fff'; shape(); g.fill(); g.restore()
  g.strokeStyle = '#000'; g.lineWidth = 9; shape(); g.stroke()
  g.fillStyle = '#fff'; g.beginPath(); g.moveTo(...edge(a - 0.2)); g.lineTo(...edge(a + 0.2)); g.lineTo(cx, cy); g.fill()
  g.textAlign = 'center'; g.textBaseline = 'alphabetic'
  let y = -tall * fit / 2
  for (const l of rows) {
    const size = l.size * fit
    g.save()
    g.translate(cx, cy + y + size * 0.84)
    g.transform(1, 0, -0.14, 1, 0, 0)                    // leaning, like it's being shouted
    g.font = fontCss(d.font, size)
    g.strokeStyle = '#000'; g.lineWidth = Math.max(8, size * 0.2); g.strokeText(l.text, 0, 0)
    g.fillStyle = d.color; g.fillText(l.text, 0, 0)
    g.restore()
    y += size * STEP
  }
}

/** 6.42.0: the faces in a video call window (Discord's), with names and a speech bubble. */
function call(g: CanvasRenderingContext2D, img: HTMLImageElement, f: ThumbFrame, d: Design, mate?: Mate | null) {
  const who = people(img, f, d, mate), two = who.length > 1
  const boxes = tiles(two, d.side)
  const talking = two && d.side === 'right' ? 1 : 0
  const names = [d.name ?? '', d.name2 ?? '']
  g.fillStyle = '#111214'; g.fillRect(0, 0, W, H)
  g.textAlign = 'left'; g.textBaseline = 'middle'
  g.fillStyle = '#b5bac1'; g.font = '700 20px sans-serif'; g.fillText('Discord', 18, 20)
  g.textAlign = 'right'; g.font = '400 24px sans-serif'; g.fillText('\u2013    \u25a1    \u00d7', W - 18, 20)
  speaker(g, 22, 68, '#b5bac1')
  g.textAlign = 'left'; g.fillStyle = '#f2f3f5'; g.font = '600 28px sans-serif'; g.fillText(names[talking] || names[0] || 'Voice call', 60, 69)
  who.forEach((p, i) => {
    const b = boxes[i]!, iw = p.img.naturalWidth, ih = p.img.naturalHeight
    if (!iw || !ih) return
    const s = faceCrop(p.face, p.cam, iw, ih, d.size, b.w / b.h)
    g.save()
    g.beginPath(); g.roundRect(b.x, b.y, b.w, b.h, 18); g.clip()
    g.drawImage(p.img, s.x, s.y, s.w, s.h, b.x, b.y, b.w, b.h)
    g.restore()
    if (i === talking) {
      g.save(); g.shadowColor = '#23a559'; g.shadowBlur = 26
      g.strokeStyle = '#23a559'; g.lineWidth = 8; g.beginPath(); g.roundRect(b.x, b.y, b.w, b.h, 18); g.stroke()
      g.restore()
    }
    const name = names[i]
    if (name) {
      g.font = '600 26px sans-serif'
      const w = Math.min(b.w - 32, g.measureText(name).width + 68), y = b.y + b.h - 62
      g.fillStyle = 'rgba(0,0,0,.72)'; g.beginPath(); g.roundRect(b.x + 16, y, w, 46, 10); g.fill()
      speaker(g, b.x + 28, y + 23, '#3ddc84')
      g.fillStyle = '#fff'; g.textAlign = 'left'; g.textBaseline = 'middle'; g.fillText(name, b.x + 68, y + 24, w - 62)
    }
  })
  buttons(g)
  const b = boxes[talking]!
  const at = two ? { x: 440, y: 24, w: 400, h: 215 }
    : { x: d.side === 'left' ? 24 : W - 454, y: 110, w: 430, h: 300 }
  bubble(g, d, at, two ? { x: b.x + b.w / 2, y: b.y + b.h / 2 } : { x: b.x + b.w / 2, y: b.y + b.h * 0.65 })
}

/** A shout: big, leaning, outlined letters centred on cx, its bottom at base, no wider than most. */
function shout(g: CanvasRenderingContext2D, text: string, font: string, color: string, cx: number, base: number, most: number, big: number) {
  const t = text.replaceAll('*', '').trim().toUpperCase()
  if (!t) return
  g.save()
  g.font = fontCss(font, 100)
  const size = Math.min(big, most * 100 / Math.max(1, g.measureText(t).width))
  g.font = fontCss(font, size)
  g.textAlign = 'center'; g.textBaseline = 'alphabetic'; g.lineJoin = 'round'
  g.translate(cx, base)
  g.transform(1, 0, -0.1, 1, 0, 0)
  g.strokeStyle = '#000'; g.lineWidth = Math.max(12, size * 0.18); g.strokeText(t, 0, 0)
  g.fillStyle = color; g.fillText(t, 0, 0)
  g.restore()
}

/** Name labels: white on a dark box, centred where they were put. */
function labels(g: CanvasRenderingContext2D, all: Label[] = []) {
  g.save()
  g.textAlign = 'center'; g.textBaseline = 'middle'
  for (const l of all) {
    const t = l.text.trim().toUpperCase()
    if (!t) continue
    g.font = '800 34px sans-serif'
    const w = Math.min(420, g.measureText(t).width + 36)
    g.fillStyle = 'rgba(8,12,30,.88)'; g.beginPath(); g.roundRect(l.x - w / 2, l.y - 29, w, 58, 10); g.fill()
    g.fillStyle = '#fff'; g.fillText(t, l.x, l.y + 2, w - 28)
  }
  g.restore()
}

/** 6.42.0: two faces filling half each, the words as a shout on top and the second one along the bottom. */
function split(g: CanvasRenderingContext2D, img: HTMLImageElement, f: ThumbFrame, d: Design, mate?: Mate | null) {
  const who = people(img, f, d, mate)
  const wide = W / who.length
  who.forEach((p, i) => {
    const iw = p.img.naturalWidth, ih = p.img.naturalHeight
    if (!iw || !ih) return
    const s = faceCrop(p.face, p.cam, iw, ih, d.size, wide / H)
    g.drawImage(p.img, s.x, s.y, s.w, s.h, i * wide, 0, wide, H)
  })
  if (who.length > 1) { g.fillStyle = '#fff'; g.fillRect(wide - 4, 0, 8, H) }
  shout(g, d.words, d.font, d.color, d.side === 'left' ? 340 : W - 340, 130, 620, 130)
  shout(g, d.words2 ?? '', d.font, '#fff', W / 2, H - 40, 760, 150)
}

/** 6.42.0: the streamer's face huge on one side, over what they're reacting to. */
function reaction(g: CanvasRenderingContext2D, img: HTMLImageElement, f: ThumbFrame, d: Design, cut: HTMLImageElement | null | undefined, mate: Mate | null | undefined, k: number) {
  const behind = d.other && mate ? mate.img : img
  const at = backdrop(behind === img ? f.cam : mate!.cam, behind.naturalWidth, behind.naturalHeight)
  // this frame behind itself, with no facecam to leave out: blurred, so only the one in front is sharp
  if (behind === img && !f.cam) g.filter = `blur(${10 * k}px)`
  g.drawImage(behind, at.x, at.y, at.w, at.h)
  g.filter = 'none'
  if (d.dark) { g.fillStyle = 'rgba(0,0,0,.35)'; g.fillRect(0, 0, W, H) }
  const fx = d.side === 'left' ? W - 250 : 250
  if (cut?.naturalWidth) streamer(g, cut, stand(f, img.naturalWidth, img.naturalHeight, fx, d.size * 1.25), d.color, k)
  shout(g, d.words, d.font, d.color, d.side === 'left' ? 330 : W - 330, 150, 600, 140)
  shout(g, d.words2 ?? '', d.font, '#fff', d.side === 'left' ? W - 330 : 330, H - 40, 560, 170)      // under the face
}

/** Draw it, on a canvas of any size (16:9). cut: the streamer cut out of the frame, for that look. */
export function draw(c: HTMLCanvasElement, img: HTMLImageElement, f: ThumbFrame, d: Design, cut?: HTMLImageElement | null, mate?: Mate | null) {
  const g = c.getContext('2d')
  const w = img.naturalWidth, h = img.naturalHeight
  if (!g || !w || !h) return
  const k = c.width / W, fx = d.side === 'left' ? 960 : 320
  g.setTransform(k, 0, 0, k, 0, 0)
  g.imageSmoothingQuality = 'high'
  g.fillStyle = '#000'; g.fillRect(0, 0, W, H)
  const look = lookOf(f, d.look), boxed = look === 'box'
  if (look === 'call' || look === 'split' || look === 'react') {
    if (look === 'call') call(g, img, f, d, mate)
    else if (look === 'split') split(g, img, f, d, mate)
    else reaction(g, img, f, d, cut, mate, k)
    labels(g, d.labels)
    if (d.arrow) arrow(g, d.arrow, d.side)
    return
  }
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
  shout(g, d.words2 ?? '', d.font, '#fff', d.side === 'left' ? 330 : W - 330, H - 36, 600, 140)
  labels(g, d.labels)
  if (d.arrow) arrow(g, d.arrow, d.side)
}

/** The picture for YouTube: a JPG under its 2 MB limit. */
export function toJpg(img: HTMLImageElement, f: ThumbFrame, d: Design, cut?: HTMLImageElement | null, mate?: Mate | null): string {
  const c = document.createElement('canvas')
  c.width = W; c.height = H
  draw(c, img, f, d, cut, mate)
  let out = ''
  for (const q of [0.93, 0.85, 0.75, 0.6]) {
    out = c.toDataURL('image/jpeg', q)
    if (out.length * 0.75 < 1_950_000) break
  }
  return out
}
