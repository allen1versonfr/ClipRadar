// Opening a video or a live session from Home in Review.

export function go(url: string): void {
  location.assign(url)
}

/** clip: the one to open on (6.74.0), else the first to review. */
export const reviewUrl = (pid: string, clip?: number) => `#review/${encodeURIComponent(pid)}${clip === undefined ? '' : `/${clip}`}`
export const liveUrl = (id: string) => `#review/live/${encodeURIComponent(id)}`