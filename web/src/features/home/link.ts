export type Mode = 'vod' | 'live'

/** What a link in Home's box is: a channel's own page is live, anything that names a video (or is a file) is finished.
 *  A YouTube video link can be either, so it counts as finished: the switch is there for the rest. '' = can't tell yet. */
export function linkKind(raw: string): Mode | '' {
  const s = raw.trim().replace(/^"(.*)"$/, '$1')
  if (!s) return ''
  const m = /^(?:https?:\/\/)?(?:www\.|m\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)\/([^?#]*)/i.exec(s)
  if (!m) return /^[a-z]:[\\/]|^[\\/]/i.test(s) ? 'vod' : ''
  const host = m[1]!.toLowerCase(), path = m[2]!.replace(/\/+$/, '')
  if (host === 'twitch.tv') return !path ? '' : path.includes('/') || path === 'videos' ? 'vod' : 'live'
  if (host === 'youtube.com' && /^(@[^/]+|channel\/[^/]+|c\/[^/]+)\/live$/i.test(path)) return 'live'
  return path ? 'vod' : ''
}
