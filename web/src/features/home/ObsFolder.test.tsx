import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ObsFolder } from './ObsFolder'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('requires confirmation, shows the saved watch and stops without touching the video', async () => {
  const changes: string[] = []
  let folder = ''
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/api/pick_file') {
      expect(JSON.parse(String(init?.body))).toEqual({ kind: 'folder' })
      return Response.json({ path: 'D:/OBS' })
    }
    expect(path).toBe('/api/obs')
    if (init?.body) {
      folder = JSON.parse(String(init.body)).folder
      changes.push(folder)
    }
    return Response.json({ folder, running: false, waiting: folder ? 1 : 0, note: '' })
  }))
  render(<ObsFolder />)
  fireEvent.click(await screen.findByText('Choose folder…'))
  fireEvent.click(await screen.findByText('Cancel'))
  expect(changes).toEqual([])
  fireEvent.click(screen.getByText('Choose folder…'))
  fireEvent.click(await screen.findByText('Watch folder'))
  expect((await screen.findByRole('status')).textContent).toMatch(/Waiting/)
  expect(changes).toEqual(['D:/OBS'])
  fireEvent.click(screen.getByText('Stop watching'))
  await screen.findByText('Off')
  expect(changes).toEqual(['D:/OBS', ''])
})

it('leaves the stop action available if the folder is offline', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ folder: 'D:/OBS', running: false, waiting: 0, note: 'Folder unavailable' })))
  render(<ObsFolder />)
  await screen.findByText('Folder unavailable')
  expect(screen.getByText('Stop watching')).toBeTruthy()
})
