import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SpellHint } from './SpellHint'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('5.16.0: Fix spelling asks Windows too', () => {
  it('shows a typo the list does not have, from the spell check, and fixes it', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => new Response(JSON.stringify(
      path === '/api/spelling/check' ? { fixes: { yesteday: 'yesterday' } } : { fixes: {} }), { status: 200 })))
    const fixed = vi.fn()
    render(<SpellHint text="best clip yesteday" onFix={fixed} />)
    const hint = await screen.findByTestId('spell-hint', {}, { timeout: 2000 })
    expect(hint.textContent).toContain('yesteday → yesterday')
    fireEvent.click(screen.getByRole('button', { name: 'Fix spelling' }))
    expect(fixed).toHaveBeenCalledWith('best clip yesterday')
  })
})
