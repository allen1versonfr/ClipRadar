import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toasts'
import { RENDER_DEFAULTS, type RenderOpts } from '../../prefs'
import type { Cams, Fix } from './cams'
import { LayoutPanel } from './StylePanels'

afterEach(cleanup)

let last: RenderOpts
function Harness() {
  const [opts, setOpts] = useState<RenderOpts>({ ...RENDER_DEFAULTS } as RenderOpts)
  last = opts
  return <LayoutPanel opts={opts} set={p => setOpts(o => ({ ...o, ...p }) as RenderOpts)} pid="p" frameAt={0}
                      framePresets={[]} trackNote="" onSavePresets={async () => {}} />
}

describe('Layout › Facecams', () => {
  it('adds a facecam for each person on camera, up to 4, and removes one', () => {
    render(<ToastProvider><Harness /></ToastProvider>)
    expect(screen.getAllByTestId('rv-cambox')).toHaveLength(1)
    fireEvent.click(screen.getByTestId('rv-add-cam'))
    expect(screen.getAllByTestId('rv-cambox')).toHaveLength(2)
    expect(last.cams).toEqual([[0.75, 0, 0.25, 0.25]])               // a corner the first one doesn't use
    expect(screen.getByRole('button', { name: 'Cam 2' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByText(/side by side above the game/)).toBeTruthy()
    fireEvent.click(screen.getByTestId('rv-add-cam'))
    fireEvent.click(screen.getByTestId('rv-add-cam'))
    expect(last.cams).toHaveLength(3)
    expect(screen.queryByTestId('rv-add-cam')).toBeNull()             // 4 is the most
    fireEvent.click(screen.getByRole('button', { name: 'Cam 1' }))
    fireEvent.click(screen.getByTestId('rv-remove-cam'))              // removing the first: the next one takes its place
    expect(last.cam).toEqual([0.75, 0, 0.25, 0.25])
    expect(last.cams).toHaveLength(2)
  })
})

const found = (p: Partial<Cams> = {}): Cams => ({ segs: [{ t: 0, rects: [[0, 0.7, 0.2, 0.3], [0.7, 0, 0.3, 0.3]],
  faces: [[0.1, 0.85, 0.05, 0.1], [0.85, 0.15, 0.05, 0.1]], src: ['auto', 'auto'] }], reason: 'Following 2 facecams', fixed: 0, follow: [], available: true, ...p })
function Auto({ cams, onFix, start = {}, busy = false }: { cams: Cams | null; onFix: (f: Fix) => void; start?: Partial<RenderOpts>; busy?: boolean }) {
  const [opts, setOpts] = useState<RenderOpts>({ ...RENDER_DEFAULTS, ...start } as RenderOpts)
  last = opts
  return <LayoutPanel opts={opts} set={p => setOpts(o => ({ ...o, ...p }) as RenderOpts)} pid="p" frameAt={12.4} framePresets={[]} trackNote=""
                      onSavePresets={async () => {}} cams={cams} camsBusy={busy} onFix={onFix} />
}
function dragBox(x1: number, y1: number, x2: number, y2: number) {
  const el = screen.getByTestId('rv-picker')
  el.getBoundingClientRect = () => ({ left: 0, top: 0, width: 100, height: 100 }) as DOMRect
  // jsdom has no PointerEvent with a position
  const at = (type: string, x: number, y: number) => fireEvent(el, new MouseEvent(type, { bubbles: true, clientX: x, clientY: y }))
  at('pointerdown', x1, y1); at('pointermove', x2, y2); at('pointerup', x2, y2)
}

describe('Layout › Facecam › Follow by itself (6.16.0)', () => {
  it('shows the boxes found, and sends a drag as a correction without touching the drawn box', () => {
    const fix = vi.fn()
    render(<ToastProvider><Auto cams={found()} onFix={fix} /></ToastProvider>)
    expect(screen.getAllByTestId('rv-cambox')).toHaveLength(2)
    expect(screen.getByTestId('rv-cams-note').textContent).toBe('Following 2 facecams.')
    expect(screen.queryByTestId('rv-cams-reset')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Cam 2' }))
    dragBox(60, 0, 100, 40)
    expect(fix.mock.calls[0]![0]).toEqual({ do: 'move', face: [0.85, 0.15, 0.05, 0.1], box: [0.6, 0, 0.4, 0.4] })
    expect(last.cam).toEqual(RENDER_DEFAULTS.cam)
    dragBox(50, 50, 51, 51)                                          // a click isn't a box
    expect(fix).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByTestId('rv-remove-cam'))
    expect(fix.mock.calls[1]![0]).toEqual({ do: 'remove', face: [0.85, 0.15, 0.05, 0.1] })
    fireEvent.click(screen.getByTestId('rv-add-cam'))
    expect(fix.mock.calls[2]![0]).toMatchObject({ do: 'add' })
  })
  it('6.41.0: Cam only takes a second camera, sized on its own, and says what Auto-frame and Add a facecam do', () => {
    const cam = [0, 0.5, 0.3, 0.5]
    render(<ToastProvider><Auto cams={null} onFix={vi.fn()} start={{ cam_track: 'off', layout: 'cam', cam }} /></ToastProvider>)
    expect(screen.getByText(/On Cam only, the cameras fill the whole frame together/)).toBeTruthy()
    expect(screen.getByText(/fits the box to it/)).toBeTruthy()
    fireEvent.click(screen.getByTestId('rv-add-cam'))
    expect(screen.getByText(/The cameras are stacked/)).toBeTruthy()
    dragBox(50, 10, 90, 60)
    expect(last.cam).toEqual(cam)
    expect(last.cams).toEqual([[0.5, 0.1, 0.4, 0.5]])
  })
  it('goes back to automatic, and says when it is still looking', () => {
    const fix = vi.fn()
    const v = render(<ToastProvider><Auto cams={found({ fixed: 1 })} onFix={fix} /></ToastProvider>)
    fireEvent.click(screen.getByTestId('rv-cams-reset'))
    expect(fix).toHaveBeenCalledWith({ do: 'reset', what: 'boxes' })
    v.unmount()
    render(<ToastProvider><Auto cams={null} busy onFix={fix} /></ToastProvider>)
    expect(screen.getByTestId('rv-cams-note').textContent).toMatch(/Finding the facecam/)
    expect(screen.queryAllByTestId('rv-cambox')).toHaveLength(0)        // 6.70.1: not the box from another video
    expect(screen.queryByTestId('rv-add-cam')).toBeNull()
  })
  it('6.70.1: a box drawn while it is still looking is kept, and is the correction of what is found', () => {
    const fix = vi.fn(), at = (cams: Cams | null, busy: boolean) => <ToastProvider><Auto cams={cams} busy={busy} onFix={fix} /></ToastProvider>
    const v = render(at(null, true))
    dragBox(60, 0, 100, 40)
    expect(screen.getAllByTestId('rv-cambox')).toHaveLength(1)
    expect(fix).not.toHaveBeenCalled()
    v.rerender(at(found(), false))
    expect(fix.mock.calls).toEqual([[{ do: 'move', face: [0.85, 0.15, 0.05, 0.1], box: [0.6, 0, 0.4, 0.4] }, expect.any(Function)]])
    expect(fix.mock.calls[0]![1](found().segs)[0].rects).toHaveLength(2)
    v.unmount()
    fix.mockClear()
    const w = render(at(null, true))                                 // nothing found: it's the box that's used
    dragBox(0, 0, 40, 40)
    w.rerender(at(found({ segs: [], reason: 'No face found' }), false))
    expect(fix).not.toHaveBeenCalled()
    expect(last.cam).toEqual([0, 0, 0.4, 0.4])
    expect(screen.getAllByTestId('rv-cambox')).toHaveLength(1)
  })
  it('nothing found, or Fixed: your own box, as before, and it teaches', () => {
    const fix = vi.fn()
    const v = render(<ToastProvider><Auto cams={found({ segs: [], reason: 'No face found' })} onFix={fix} /></ToastProvider>)
    dragBox(0, 0, 40, 40)
    expect(last.cam).toEqual([0, 0, 0.4, 0.4])
    v.unmount()
    render(<ToastProvider><Auto cams={null} onFix={fix} start={{ cam_track: 'off' }} /></ToastProvider>)
    expect(screen.getAllByTestId('rv-cambox')).toHaveLength(1)
    dragBox(20, 0, 50, 40)
    expect(last.cam).toEqual([0.2, 0, 0.3, 0.4])
    expect(fix).toHaveBeenLastCalledWith({ do: 'learn', t: 12.4, box: [0.2, 0, 0.3, 0.4] })
    fireEvent.click(screen.getByRole('radio', { name: 'Follow by itself' }))
    expect(last.cam_track).toBe('auto')
  })
  it('6.70.2: Fixed starts from the boxes found, or your own when there are none', () => {
    const v = render(<ToastProvider><Auto cams={found()} onFix={vi.fn()} /></ToastProvider>)
    fireEvent.click(screen.getByRole('radio', { name: 'Fixed' }))
    expect([last.cam_track, last.cam, last.cams]).toEqual(['off', [0, 0.7, 0.2, 0.3], [[0.7, 0, 0.3, 0.3]]])
    expect(screen.getAllByTestId('rv-cambox')).toHaveLength(2)
    v.unmount()
    const cam = [0, 0.5, 0.3, 0.5]
    render(<ToastProvider><Auto cams={found({ segs: [] })} onFix={vi.fn()} start={{ cam }} /></ToastProvider>)
    fireEvent.click(screen.getByRole('radio', { name: 'Fixed' }))
    expect(last.cam).toEqual(cam)
  })
  it('Follow face: click who to follow from the moment shown', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ faces: [[0.2, 0.4, 0.1, 0.2], [0.8, 0.4, 0.1, 0.2]] }), { headers: { 'Content-Type': 'application/json' } })))
    const fix = vi.fn()
    render(<ToastProvider><Auto cams={found({ segs: [], follow: [{ t: 65, x: 0.2, y: 0.4 }] })} onFix={fix} start={{ layout: 'full' }} /></ToastProvider>)
    fireEvent.click(screen.getByTestId('rv-pick-face'))
    fireEvent.click(await screen.findByRole('button', { name: 'Follow person 2' }))
    expect(fix).toHaveBeenCalledWith({ do: 'follow', t: 12.4, x: 0.8, y: 0.4 })
    expect(screen.queryByTestId('rv-people')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Stop following who you picked/ }))
    expect(fix).toHaveBeenLastCalledWith({ do: 'unfollow', t: 65 })
    vi.unstubAllGlobals()
  })
})
