// Points from detect.breakdown are comparable within one pick. Ignore penalties,
// model adjustments and composite bonuses: none names an observed reaction.
const signals: Record<string, [string, string]> = {
  viewers: ['viewers', 'A viewer clipped this moment'],
  laugh: ['sound', 'Laughter'],
  scream: ['sound', 'Screaming'],
  cheer: ['sound', 'Cheering'],
  react: ['sound', 'Sound broke a quiet stretch'],
  audio: ['sound', 'Audio got louder'],
  chat: ['chat', 'Chat activity jumped'],
  surge: ['chat', 'Chat sped up'],
  emotes: ['chat', 'More emotes in chat'],
  screenchat: ['chat', 'On-screen chat sped up'],
  replay: ['replay', 'Viewers replayed this part'],
  comments: ['comments', 'Comments pointed here'],
  rewatch: ['rewatch', 'Like parts viewers go back to in other videos'],
  captions: ['captions', 'A line stood out in captions'],
}

export function whyPicked(reason: string, parts?: Record<string, number> | null): string {
  // Deep scan scores lines separately. Keep its actual quote and supporting observations.
  if (reason.startsWith('Quiet gem: “')) return reason.replace('Quiet gem: ', 'Deep scan found ')
  const evidence = new Map<string, string>()
  for (const [key, points] of Object.entries(parts ?? {}).sort((a, b) => b[1] - a[1])) {
    const signal = signals[key]
    if (!signal || points <= 0 || evidence.has(signal[0])) continue
    const [group, label] = signal
    const viewers = group === 'viewers' && /(?:^|; )clipped by (\d+) viewers\b/i.exec(reason)
    evidence.set(group, viewers ? viewers[1] + ' viewers clipped this' : label)
    if (evidence.size === 2) break
  }
  if (evidence.size) return [...evidence.values()].join(' · ')
  // Older projects and manually chosen moments may have only a saved description.
  return reason.split('; ').slice(0, 2).join(' · ')
}
