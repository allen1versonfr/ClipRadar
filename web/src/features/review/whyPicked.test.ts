import { expect, it } from 'vitest'
import { whyPicked } from './whyPicked'

it('uses the two strongest distinct observations without changing the scores', () => {
  const parts = Object.freeze({ chat: 2, laugh: 4, scream: 3, viewers: 6, held: 20, tuned: 10, noise: -3 })
  expect(whyPicked('Laughter; clipped by 3 viewers, 2.9k views', parts)).toBe('3 viewers clipped this · Laughter')
  expect(whyPicked('', { surge: 2, chat: 1, audio: 0.5 })).toBe('Chat sped up · Audio got louder')
})

it('keeps the Deep scan quote intact, even when it contains punctuation', () => {
  expect(whyPicked('Quiet gem: “Wait; what?” (chat reacted)', null)).toBe('Deep scan found “Wait; what?” (chat reacted)')
})

it('handles older projects, manual picks and missing evidence', () => {
  expect(whyPicked('Chat confused; laughter; ??? ×4')).toBe('Chat confused · laughter')
  expect(whyPicked('Added by hand', null)).toBe('Added by hand')
  expect(whyPicked('', { chat: -2, audio: 0, unknown: 10 })).toBe('')
})

it('says when a clip was picked for being like the parts viewers go back to', () => {
  expect(whyPicked('', { rewatch: 3, comments: 1, audio: 0.5 })).toBe('Like parts viewers go back to in other videos · Comments pointed here')
  expect(whyPicked('', { rewatch: -3, audio: 0.5 })).toBe('Audio got louder')
})
