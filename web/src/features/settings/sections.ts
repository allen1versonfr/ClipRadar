// Settings' sections, in the order they're shown, in four groups, with the words people look for them by.

export const GROUPS = ['Clips', 'Posting', 'Finding clips', 'App'] as const
export type Group = (typeof GROUPS)[number]
export interface Section { id: string; title: string; group: Group; words: string }

export const SECTIONS: Section[] = [
  { id: 'export', title: 'Export format', group: 'Clips', words: 'preset quality resolution size codec h264 h265 vp9 fps frame rate bitrate captions srt subtitles loudness volume noise voice file name template' },
  { id: 'watermark', title: 'Watermark', group: 'Clips', words: 'logo text image overlay position opacity handle channel name youtube vod segments' },
  { id: 'titles', title: 'Titles and captions', group: 'Clips', words: 'title a b streamer name chat post caption hashtags description' },
  { id: 'words', title: 'Caption words', group: 'Clips', words: 'replacements spelling vocabulary names emotes whisper' },
  { id: 'tags', title: 'Hashtags', group: 'Clips', words: 'hashtags tags file name post caption streamer' },
  { id: 'safety', title: 'Content check', group: 'Clips', words: 'flags slurs swearing censor bleep mute safety tiktok rules' },
  { id: 'tiktok', title: 'TikTok', group: 'Posting', words: 'tiktok studio upload post press post browser edge chrome' },
  { id: 'youtube', title: 'YouTube', group: 'Posting', words: 'youtube studio upload publish visibility public unlisted private kids audience tags title description template' },
  { id: 'schedule', title: 'Posting schedule', group: 'Posting', words: 'schedule scheduled posting times when to post days per day gap later timer auto post calendar missed discord awake sleep tray notification area' },
  { id: 'views', title: 'Views', group: 'Posting', words: 'views likes comments how did my clips do posts results statistics analytics tiktok youtube shorts accounts forget link' },
  { id: 'campaigns', title: 'Campaigns', group: 'Posting', words: 'campaign clipping server discord webhook rules submit' },
  { id: 'learn', title: 'Clip ranking', group: 'Finding clips', words: 'ranking learning picks keeps skips trims forget tuned' },
  { id: 'twitch', title: 'Twitch sign-in', group: 'Finding clips', words: 'twitch sign in login turbo ads token subscriber' },
  { id: 'live', title: 'Live clipping', group: 'Finding clips', words: 'live hotkey shortcut keyboard clip last 30 seconds' },
  { id: 'perf', title: 'Performance', group: 'App', words: 'renders downloads at once speed gpu encoder nvenc priority responsive faster' },
  { id: 'tools', title: 'Downloads and tools', group: 'App', words: 'ffmpeg yt-dlp twitchdownloader whisper laughter download quality cookies browser' },
  { id: 'storage', title: 'Storage', group: 'App', words: 'folders disk space cleanup delete vods clips projects' },
  { id: 'backup', title: 'Backup', group: 'App', words: 'backup restore settings move new pc export import file' },
  { id: 'server', title: 'Server mode', group: 'App', words: 'server mode safari iphone ipad phone mac browser network wifi remote access code lan' },
  { id: 'updates', title: 'Updates', group: 'App', words: 'update version new release automatic token' },
  { id: 'about', title: 'About', group: 'App', words: 'about version log error errors crash bug report uninstall' },
]

/** A section matches a search when every word typed is in its title, its keywords or what it says. */
export function matches(s: Section, query: string, text = ''): boolean {
  const q = query.trim().toLowerCase()
  if (!q) return true
  const hay = `${s.title} ${s.group} ${s.words} ${text}`.toLowerCase()
  return q.split(/\s+/).every(w => hay.includes(w))
}

/** Which section the menu marks as the one you're reading (5.26.1): the last one whose top has come up past 40% of the
 *  way down the view. Scrolled all the way down, the last one on screen: the sections at the bottom (Server mode,
 *  Updates, About) can't come up that far, so before they were never marked, and clicking one marked Storage.
 *  `tops` are the shown sections' tops, in page order, measured like the view's top and bottom. */
export function reading(tops: Array<[string, number]>, viewTop: number, viewBottom: number, atBottom: boolean): string | undefined {
  if (!tops.length) return undefined
  if (atBottom) return tops.filter(([, y]) => y < viewBottom - 24).at(-1)?.[0] ?? tops.at(-1)![0]
  const line = viewTop + (viewBottom - viewTop) * 0.4
  return tops.filter(([, y]) => y <= line).at(-1)?.[0] ?? tops[0]![0]
}
