import { afterEach, expect, it } from 'vitest'
import { getPref, setPref } from '../../prefs'
import { addToDraft } from './draft'

afterEach(() => localStorage.clear())

it('addToDraft saves at once, keeps what was there and adds nothing twice', () => {
  setPref('compilationDraft', { moments: [3, 1], name: 'Roofs' })
  addToDraft([1, 7])
  expect(getPref('compilationDraft', {})).toMatchObject({ moments: [3, 1, 7], name: 'Roofs' })
})
