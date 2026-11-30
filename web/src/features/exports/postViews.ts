import type { PostViews, QueueItem } from '../../api/schemas'

// 5.9.0 (docs/plans/learning-from-views.md, phase 1): what Exports says about where a clip went and how its post is
// doing. The numbers are the site's public ones, read a few times in the post's first week (src/performance.py).

export const PLATFORM_NAME: Record<PostViews['platform'], string> = { tiktok: 'TikTok', youtube: 'YouTube' }

/** 9100 → 9.1k, 84200 → 84.2k, 1250000 → 1.3M; under 1,000 as it is. */
export function fmtCount(n: number | null | undefined): string {
  if (n == null) return ''
  if (n < 1000) return String(n)
  const short = (v: number) => (v < 100 ? v.toFixed(1) : String(Math.round(v))).replace(/\.0$/, '')
  return n < 999_500 ? `${short(n / 1000)}k` : `${short(n / 1_000_000)}M`
}

const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`

/** How old a reading is, said the way people say it: "1 hour", "5 hours", "2 days". */
export function age(hours: number | null | undefined): string {
  if (hours == null) return ''
  if (hours < 24) return plural(Math.max(1, Math.round(hours)), 'hour')
  return plural(Math.round(hours / 24), 'day')
}

/** The post a row speaks for: the clip's own platform's, else the first one it has. */
export function mainPost(q: QueueItem): PostViews | undefined {
  const own = q.views.find(v => v.platform === q.platform && v.link !== 'dismissed')
  return own ?? q.views.find(v => v.link !== 'dismissed')
}

/** One line under a post's views: when it was read, or why there's no number. */
export function viewsNote(v: PostViews): { text: string; tone: '' | 'warn' } {
  if (v.link === 'needed') return { text: 'Link needed', tone: 'warn' }
  if (v.link === 'dismissed') return { text: '', tone: '' }
  switch (v.state) {
    case 'gone': return { text: 'Post gone', tone: '' }
    case 'private': return { text: 'Post is private', tone: '' }
    case 'stopped': return { text: 'Not tracked', tone: '' }
    case 'public_wait': return { text: 'Not public yet', tone: '' }
    case 'unreadable': return { text: "Couldn't read", tone: 'warn' }
  }
  if (v.views == null) return { text: v.next ? `First check at ${clock(v.next)}` : 'Waiting', tone: '' }
  if (v.milestone === '7d') return { text: '7 days', tone: '' }
  return { text: v.age_h != null ? `${age(v.age_h)} so far` : 'so far', tone: '' }
}

/** The Views column: the number and the line under it, and what the hover says. Nothing for a clip not posted. */
export function viewsCell(q: QueueItem): { views: string; note: string; tone: '' | 'warn'; title: string } | null {
  const v = mainPost(q)
  if (!v) return null
  const note = viewsNote(v)
  const others = q.views.filter(x => x !== v && x.link === 'found' && x.views != null)
  const title = [v.views != null ? `${PLATFORM_NAME[v.platform]}: ${v.views.toLocaleString('en-US')} views` : '',
    ...others.map(x => `${PLATFORM_NAME[x.platform]}: ${x.views!.toLocaleString('en-US')} views`)].filter(Boolean).join(' · ')
  return { views: fmtCount(v.views), note: note.text, tone: note.tone, title }
}

/** Where a post's link came from, under its box in Links to the posts. */
export function linkHint(v: PostViews | undefined, platform: PostViews['platform']): string {
  if (!v || v.link !== 'found') {
    return platform === 'tiktok'
      ? "Paste it once it's posted: open the post on TikTok, press Share › Copy link."
      : "Paste it once it's posted: open the Short on YouTube, press Share › Copy link."
  }
  switch (v.how) {
    case 'studio': return 'Found by Clip Radar after TikTok said it was posted.'
    case 'youtube_dialog': return 'Read from YouTube Studio while uploading.'
    case 'campaign': return "From the campaign's link to your post."
    default: return 'Pasted by you.'
  }
}

/** The boxes Links to the posts shows for a clip: a TikTok clip can go up as a Short too (5.1.3). */
export function linkPlatforms(q: QueueItem): Array<{ platform: PostViews['platform']; label: string }> {
  return q.platform === 'youtube'
    ? [{ platform: 'youtube', label: 'YouTube' }]
    : [{ platform: 'tiktok', label: 'TikTok' }, { platform: 'youtube', label: 'YouTube Shorts' }]
}
