import { describe, expect, it } from 'vitest'
import { RENDER_DEFAULTS as DEFAULTS } from '../../prefs'
import { drawTitle, fitText, textWidth } from './draw'
import { emoteMarks, emoteWidth, type Pic, plainTitle, putEmote } from './emotes'

const pic = (w = 128, h = 128) => ({ naturalWidth: w, naturalHeight: h }) as Pic

describe('7TV emotes in a title (6.26.0)', () => {
  it('knows an emote from a time or a name with a colon', () => {
    expect(plainTitle(':KEKW: he fell :OMEGALUL::Clap:')).toBe('KEKW he fell OMEGALULClap')
    for (const t of ['at 10:30:45 today', 'Re:Zero: the end', 'Score 3:2', 'wait: what', ':a:']) expect(plainTitle(t)).toBe(t)
  })
  it('measures as wide as its picture, and writes the name of one without', () => {
    const m = emoteMarks('hi :KEKW: :wide: :gone:', n => n === 'gone' ? null : n === 'wide' ? pic(384) : pic())
    expect(m.pics).toHaveLength(2)
    expect(m.text.endsWith(' gone')).toBe(true)
    expect(emoteWidth(m.text[3]!)).toBeCloseTo(0.92)
    expect(emoteWidth(m.text[5]!)).toBeCloseTo(2.76)
    expect(textWidth(m.text[3]!, 100, 'classic')).toBeCloseTo(92)
    expect(fitText(m.text, 64, 900, 'montserrat', 1080)).toBeGreaterThan(64)
  })
  it('puts it at the cursor with room around it', () => {
    expect(putEmote('Chat lost it', 'KEKW', 12)).toEqual({ title: 'Chat lost it :KEKW:', at: 19 })
    expect(putEmote('Chat lost it', 'KEKW', 4).title).toBe('Chat :KEKW: lost it')
    expect(putEmote('', 'KEKW', 0).title).toBe(':KEKW:')
  })
  it('draws the picture among the words; a title without one is drawn whole, as before', () => {
    const calls: unknown[][] = []
    const g = { measureText: (s: string) => ({ width: s.length * 10 }), fillRect: () => {}, beginPath: () => {}, rect: () => {}, fill: () => {}, fillText: (...a: unknown[]) => calls.push(['text', ...a]),
      strokeText: () => {}, drawImage: (...a: unknown[]) => calls.push(['pic', ...a]) } as unknown as CanvasRenderingContext2D
    drawTitle(g, 'Chat :KEKW: lost it', 540, 960, DEFAULTS, null, 0, () => pic())
    expect(calls.map(c => c[0] === 'pic' ? 'pic' : c[1])).toEqual(['Chat ', 'pic', ' lost it'])
    calls.length = 0
    drawTitle(g, 'Chat lost it: 10:30', 540, 960, DEFAULTS, null, 0, () => pic())
    expect(calls).toHaveLength(1)
    expect(calls[0]!.slice(0, 3)).toEqual(['text', 'Chat lost it: 10:30', 270])
  })
})
