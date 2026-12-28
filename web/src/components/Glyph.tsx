/** Small drawn symbols for buttons and notes. Typed ones (▶ ♪) come from whichever font has them, so they don't match each other. */
const PATHS = {
  play: 'M3 1.5v9L10 6z',
  pause: 'M2 1.5h3v9H2zM7 1.5h3v9H7z',
  note: 'M4 1.5 10.5.5v7.7a1.9 1.6 0 1 1-1.3-1.5V3.3L5.3 4v5.7A1.9 1.6 0 1 1 4 8.2z',
}

export function Glyph({ id }: { id: keyof typeof PATHS }) {
  return <svg className="glyph" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path fill="currentColor" d={PATHS[id]} /></svg>
}
