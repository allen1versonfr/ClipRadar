/** The menu's pictures (6.21.0): solid shapes drawn for what each screen holds, so the menu is read at a glance. */
const PATHS: Record<string, string> = {
  home: 'M10 2 2 8.6V17a1 1 0 0 0 1 1h4.5v-5h5v5H17a1 1 0 0 0 1-1V8.6z',
  // the loud spike in a stream
  review: 'M2 8h2.4v4H2zM5.7 5.5h2.4v9H5.7zM9.4 1.5h2.4v17H9.4zM13.1 6h2.4v8h-2.4zM16.8 8.5H19v3h-2.2z',
  // out of the box
  exports: 'M10 1.5 5 7h3.4v5.5h3.2V7H15zM2 11h3v4.2h10V11h3v6a1.2 1.2 0 0 1-1.2 1.2H3.2A1.2 1.2 0 0 1 2 17z',
  schedule: 'M5 1.5h2.4V4h5.2V1.5H15V4h2a1 1 0 0 1 1 1v2.4H2V5a1 1 0 0 1 1-1h2zM2 9.2h16V17a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1zM11 12v3.4h4V12z',
  results: 'M2 11h4v7H2zM8 6.5h4V18H8zM14 2h4v16h-4z',
  streamers: 'M10 2a4 4 0 1 1 0 8 4 4 0 0 1 0-8zM2.5 18c0-4 3.2-6.4 7.5-6.4s7.5 2.4 7.5 6.4z',
  history: 'M10 1.8a8.2 8.2 0 1 1 0 16.4 8.2 8.2 0 0 1 0-16.4zM8.8 5.5v5.2l4 2.6 1.3-1.9-2.9-1.9v-4z',
  // clips stacked into one, and play
  compilations: 'M5 2h10v1.8H5zM3.4 5h13.2v1.8H3.4zM3 8h14a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1zM8.2 10v6l5-3z',
  // a strip of film
  vod: 'M3 3h14a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM3.6 5v2.2h2V5zM3.6 8.9v2.2h2V8.9zM3.6 12.8V15h2v-2.2zM14.4 5v2.2h2V5zM14.4 8.9v2.2h2V8.9zM14.4 12.8V15h2v-2.2z',
  // one stream cut in three
  segments: 'M2 5h4.2v10H2zM7.9 5h6.2v10H7.9zM15.8 5H18v10h-2.2z',
  settings: 'M2 4.4h7.2a2.6 2.6 0 0 1 5 0H18v2.2h-3.8a2.6 2.6 0 0 1-5 0H2zM2 13.4h2.8a2.6 2.6 0 0 1 5 0H18v2.2H9.8a2.6 2.6 0 0 1-5 0H2z',
}

export function NavIcon({ id }: { id: string }) {
  return <svg className="nav-ic" viewBox="0 0 20 20" width="20" height="20" aria-hidden="true"><path fill="currentColor" fillRule="evenodd" d={PATHS[id]} /></svg>
}
