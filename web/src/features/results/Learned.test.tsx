import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { BestTimes, Insights, ViewsRanking } from '../../api/schemas'
import { BestTimesPanel, WhatsWorking, bestSentence, hourWord, inWindow, rankingTile } from './Learned'

afterEach(cleanup)

const FOOTER = 'These are patterns in your own posts, not proof.'
const item = (o: Record<string, unknown> = {}) => ({
  kind: 'signal', key: 'chat', text: 'Clips where chat reacted hard did better than the rest.',
  detail: 'Usually better than 64% of your posts, against 41% for the rest · 38 and 33 posts', sure: 'clear',
  a: { pct: 64, n: 38 }, b: { pct: 41, n: 33 }, platform: '', mostly: '', better: true, ...o,
})
const hours = (f: (h: number) => [number, number | null]) => Array.from({ length: 24 }, (_, h) => ({ hour: h, n: f(h)[0], pct: f(h)[1] }))

describe('Ranking uses views tile (6.12.0)', () => {
  const R = (o: Record<string, unknown>) => ViewsRanking.parse({ use: 'little', posts: 52, min: 20, full: 100, ...o })
  it('says Off, Not yet, Paused or how much', () => {
    expect(rankingTile(R({ status: 'off' }))).toEqual({ v: 'Off', s: 'Settings › Views › Use views when ranking clips' })
    expect(rankingTile(R({ status: 'not_enough', posts: 12 })).v).toBe('Not yet')
    expect(rankingTile(R({ status: 'not_enough', posts: 12 })).s).toBe('12 of 20 posts with a week of views and the moment’s signals')
    expect(rankingTile(R({ status: 'failed_check' }))).toEqual({ v: 'Paused', s: 'it didn’t pass the check on your posts' })
    expect(rankingTile(R({ status: 'on', trust: 0.52 }))).toEqual({ v: '52%', s: 'of the full effect · full at 100 posts' })
    expect(rankingTile(undefined).v).toBe('Not yet')
  })
})

describe("What's working (6.12.0)", () => {
  it('shows each difference with its certainty, both sides and the footer', () => {
    render(<WhatsWorking ins={Insights.parse({ status: 'ok', posts: 71, items: [item(), item({ key: 'len', kind: 'length', sure: 'early',
      text: 'Clips under 30 seconds did better than longer ones on TikTok.' })], footer: FOOTER })} />)
    const rows = screen.getAllByTestId('insight')
    expect(rows.map(r => r.querySelector('.rs-sure')!.textContent)).toEqual(['Clear pattern', 'Early sign'])
    expect(rows[0]!.textContent).toContain('Usually better than 64% of your posts, against 41% for the rest · 38 and 33 posts')
    expect(rows[1]!.textContent).toContain('on TikTok.')
    expect(screen.getByText(FOOTER)).toBeTruthy()
    const help = within(screen.getByTestId('results-whats-working')).getByRole('button', { name: 'What this does' })
    expect(document.getElementById(help.getAttribute('aria-describedby')!)?.textContent).toMatch(/read these as hints/)
  })

  it('says when nothing stands out, and when there are too few posts for what is picked', () => {
    const { rerender } = render(<WhatsWorking ins={Insights.parse({ status: 'ok', posts: 40, items: [], footer: FOOTER })} />)
    expect(screen.getByTestId('whats-working-none').textContent).toMatch(/^Nothing stands out yet/)
    rerender(<WhatsWorking ins={Insights.parse({ status: 'not_enough', posts: 7, min: 20, footer: FOOTER })} />)
    expect(screen.getByTestId('whats-working-few').textContent).toMatch(/once 20 posts picked above have a week of views \(7 so far\)/)
    expect(screen.queryByText(FOOTER)).toBeNull()
  })

  it('never words a pattern as a cause or a prediction', () => {
    // the server keeps the wording rules (viewslearn.BANNED); this guards the screen's own text around them
    render(<WhatsWorking ins={Insights.parse({ status: 'ok', posts: 71, items: [item()], footer: FOOTER })} />)
    const text = screen.getByTestId('results-whats-working').textContent!.toLowerCase()
    for (const bad of ['gets you', 'makes', 'causes', 'boost', 'secret', 'will get']) expect(text).not.toContain(bad)
  })
})

describe('When your posts did best (6.12.0)', () => {
  const bt = BestTimes.parse({ basis: 'yours', n: 111, tz: 'Europe/Paris',
    windows: [{ start: 22, end: 1, pct: 70, n: 111, sure: 'clear' }],
    hours: hours(h => (h >= 3 && h < 9 ? [0, null] : [5, h >= 22 || h < 1 ? 70 : 45])) })

  it('words the best window, wrapping midnight', () => {
    expect(hourWord(22)).toBe('22:00')
    expect(hourWord(24)).toBe('00:00')
    expect(inWindow(23, 22, 1) && inWindow(0, 22, 1) && !inWindow(1, 22, 1) && !inWindow(21, 22, 1)).toBe(true)
    expect(bestSentence('tiktok', bt)).toBe('Your TikTok posts that went up between 22:00 and 01:00 did better than the rest: the middle one beat 70% of your posts (111 posts).')
    expect(bestSentence('youtube', BestTimes.parse({ basis: 'not_enough', n: 9 }))).toBe('Needs 20 YouTube Shorts posts with a week of views (9 so far).')
    expect(bestSentence('tiktok', BestTimes.parse({ basis: 'yours', n: 40 }))).toBe('No time of day stands out yet for your TikTok posts.')
  })

  it('draws 24 hours, an hour with no posts as an empty tick, the best window lighter, with a table', () => {
    render(<BestTimesPanel times={{ tiktok: bt }} />)
    const chart = screen.getByRole('img')
    expect(chart.getAttribute('aria-label')).toMatch(/^Your TikTok posts that went up between 22:00 and 01:00/)
    expect(chart.getAttribute('aria-label')).toContain('03:00 no posts')
    const bars = chart.querySelectorAll('.col b')
    expect(bars).toHaveLength(24)
    expect([...bars].filter(b => b.classList.contains('none'))).toHaveLength(6)        // 03:00 to 08:00: nobody posted
    expect([...bars].filter(b => b.classList.contains('best'))).toHaveLength(3)        // 22, 23 and 0
    expect(screen.getByText('Clear pattern')).toBeTruthy()
    const toggle = screen.getByRole('button', { name: 'Show as table' })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(toggle)
    const rows = within(screen.getByTestId('best-times-table')).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(24)
    expect(rows[3]!.textContent).toBe('03:00 to 04:000no posts')
    expect(rows[22]!.textContent).toBe('22:00 to 23:00570%')
    expect(screen.getByRole('button', { name: 'Hide table' }).getAttribute('aria-expanded')).toBe('true')
  })

  it('names each platform when both are shown, and draws nothing below 20 posts', () => {
    render(<BestTimesPanel times={{ youtube: BestTimes.parse({ basis: 'not_enough', n: 9 }), tiktok: bt }} />)
    expect(screen.getAllByTestId('best-times').map(b => b.dataset.platform)).toEqual(['tiktok', 'youtube'])
    expect(screen.getAllByRole('img')).toHaveLength(1)
    expect(screen.getByText('Needs 20 YouTube Shorts posts with a week of views (9 so far).')).toBeTruthy()
  })
})
