import { describe, expect, it } from 'vitest'
import { matches, reading, SECTIONS } from './sections'

describe('settings sections', () => {
  const by = (id: string) => SECTIONS.find(s => s.id === id)!
  it('every section has a place, and ids are unique', () => {
    expect(new Set(SECTIONS.map(s => s.id)).size).toBe(SECTIONS.length)
  })
  it('a search matches the title, the words people use, or what the section says; every word typed counts', () => {
    expect(matches(by('watermark'), 'logo')).toBe(true)
    expect(matches(by('watermark'), 'Watermark')).toBe(true)
    expect(matches(by('tiktok'), 'press post')).toBe(true)
    expect(matches(by('tiktok'), 'press discord')).toBe(false)
    expect(matches(by('storage'), 'anything', 'Delete anything older')).toBe(true)
    expect(matches(by('updates'), '  ')).toBe(true)
  })
  it('the menu marks the section you are reading, and the last ones once you reach the end (5.25.1)', () => {
    const tops: Array<[string, number]> = [['storage', -300], ['server', 116], ['updates', 333], ['about', 555]]
    // in a view from 42 to 774: the reading line is 40% down, at 334.8
    expect(reading(tops, 42, 774, false)).toBe('updates')
    expect(reading([['export', 55], ['watermark', 900]], 42, 774, false)).toBe('export')
    expect(reading([['export', 400], ['watermark', 900]], 42, 774, false)).toBe('export')   // above the first: the first
    // scrolled to the end: the last one on screen, though it can't come up to the reading line
    expect(reading(tops, 42, 774, true)).toBe('about')
    expect(reading([['storage', -300], ['server', 116], ['about', 770]], 42, 774, true)).toBe('server')   // only its edge
    expect(reading([], 0, 800, false)).toBeUndefined()
  })
})
