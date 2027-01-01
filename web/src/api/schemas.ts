import { z } from 'zod'

// What this UI reads from the server, checked at runtime. Objects are "loose": the server adds fields
// over time and older screens must keep working, so only the fields used here are required.
// The server's side of these shapes: queue_public() and the render lifecycle in src/server.py.

export const STAGES = ['queued', 'validating', 'preparing', 'rendering', 'verifying', 'done', 'error', 'cancelled'] as const
export type Stage = (typeof STAGES)[number]

export const Attempt = z.looseObject({
  n: z.number(),
  started: z.number(),
  ended: z.number().optional(),
  outcome: z.enum(['running', 'done', 'error', 'cancelled', 'interrupted']),
  stage: z.string().optional(),
  kind: z.string().optional(),
  error: z.string().optional(),
  encoder: z.string().optional(),
  exit: z.number().optional(),
  fallback: z.string().optional(),
  layout_used: z.string().optional(),
  // the layout's own failure, kept when a fallback layout made the clip
  first_failure: z.looseObject({
    layout: z.string().default(''),
    exit: z.number().nullable().optional(),
    reason: z.string().default(''),
    filter: z.string().default(''),
  }).optional(),
})
export type Attempt = z.infer<typeof Attempt>

/** One thing Clip Radar did with a clip on its own (src/autopilot.py's record): titled, held back, sent, failed. */
export const AutoEntry = z.looseObject({
  t: z.number(), event: z.string().default(''), step: z.string(),
  outcome: z.string(), why: z.string().optional(), ms: z.number().default(0),
})
export type AutoEntry = z.infer<typeof AutoEntry>

/** 5.9.0: where a clip went (TikTok, YouTube) and its post's public numbers so far (src/performance.py views_for). */
export const PostViews = z.looseObject({
  platform: z.enum(['tiktok', 'youtube']),
  /** found: the post's link is known; needed: paste it; dismissed: "I didn't post it" */
  link: z.enum(['found', 'needed', 'dismissed']).catch('needed'),
  /** where the link came from: studio (TikTok's list of posts), youtube_dialog, pasted, campaign (posts from before 6.0.0); by_hand while needed */
  how: z.string().default(''),
  url: z.string().default(''),
  key: z.string().optional(),
  /** waiting, collecting, done, unreadable, public_wait, confirming, gone, private, stopped */
  state: z.string().default(''),
  views: z.number().nullish(),
  likes: z.number().nullish(),
  comments: z.number().nullish(),
  /** the newest reading's milestone (1h, 3h, 6h, 12h, 1d, 3d, 7d) and how many hours after posting it was taken */
  milestone: z.string().default(''),
  age_h: z.number().nullish(),
  checked: z.number().nullish(),
  next: z.number().nullish(),
  fail: z.string().default(''),
  posted_at: z.number().nullish(),
})
export type PostViews = z.infer<typeof PostViews>

export const QueueItem = z.looseObject({
  id: z.string(),
  status: z.enum(['queued', 'rendering', 'done', 'error', 'cancelled']),
  // items saved before 4.13 have no stage: the status stands in for it
  stage: z.enum(STAGES).optional(),
  stage_at: z.number().optional(),
  step: z.string().default(''),
  progress: z.number().default(0),
  eta: z.number().nullable().optional(),
  title: z.string().default(''),
  rank: z.number().optional(),
  source_title: z.string().default(''),
  duration: z.number().default(0),
  /** 5.35.0: where it starts in the video it came from, and that video's length (a finished video only: SrcStrip) */
  start: z.number().optional(), src_len: z.number().optional(),
  thumb: z.string().default(''),
  name: z.string().optional(),
  folder: z.string().optional(),
  url: z.string().optional(),
  error: z.string().default(''),
  detail: z.string().default(''),
  error_kind: z.string().optional(),
  retryable: z.boolean().optional(),
  warning: z.string().optional(),
  captions_skipped: z.boolean().optional(),
  srt: z.boolean().optional(),
  history: z.array(Attempt).default([]),
  pid: z.string().optional(),
  clip_id: z.number().optional(),
  // posting: the caption, a link to the source at this moment, TikTok Studio
  post: z.string().default(''),
  link: z.string().nullish(),
  handoff: z.looseObject({ at: z.number().default(0), took: z.number().optional(), auto: z.string().optional(), step: z.string().optional(),
    error: z.string().optional() }).nullish(),
  tiktok: z.looseObject({ state: z.string().optional(), mode: z.string().optional() }).nullish(),
  /** 5.1: which edit this is: the clip as set (tiktok), or its 16:9 YouTube edit (Moments › YouTube too) */
  platform: z.enum(['tiktok', 'youtube']).catch('tiktok'),
  yt_texts: z.looseObject({ title: z.string().default(''), description: z.string().default('') }).nullish(),
  /** sent to YouTube: Open YouTube Studio (url), or Upload to YouTube (auto: working | ready | published | failed) */
  yt: z.looseObject({ at: z.number().default(0), url: z.string().optional(), auto: z.string().optional(), step: z.string().optional(),
    error: z.string().optional(), left: z.string().optional(), job: z.string().optional(), took: z.number().optional(), thumbnail: z.string().optional(),
    related_note: z.string().optional() }).nullish(),
  auto_log: z.array(AutoEntry).optional(),
  views: z.array(PostViews).default([]),
  /** 5.11.0: its scheduled posts, by platform (tiktok, shorts): src/poster.py */
  sched: z.record(z.string(), z.looseObject({ id: z.string(), local: z.string().default(''), slot: z.number().default(0),
    state: z.string().default('scheduled'), why: z.string().default('') })).nullish(),
})
export type QueueItem = z.infer<typeof QueueItem>

/** 6.69.0: GET /api/related?item= (src/related.py): the long video a Short links to, the match, and all it can be */
export const RelatedView = z.object({ short: z.boolean(), match: z.string(), related: z.string(),
  options: z.array(z.object({ id: z.string(), title: z.string(), kind: z.string() })) })
export type RelatedView = z.infer<typeof RelatedView>

/** 6.71.0: GET /api/related/old (src/related_old.py): your uploaded Shorts, the long video each would link to, and the run */
export const OldShorts = z.object({
  shorts: z.array(z.object({ id: z.string(), title: z.string(), url: z.string(), match: z.string(), state: z.string() })),
  options: RelatedView.shape.options,
  job: z.object({ running: z.boolean(), step: z.string().default(''), at: z.number().default(0), total: z.number().default(0), error: z.string().default('') }) })
export type OldShorts = z.infer<typeof OldShorts>

/** 5.11.0, scheduled posting (src/poster.py view, src/schedule.py): one post */
export const SchedPost = z.looseObject({
  id: z.string(), item: z.string(), platform: z.enum(['tiktok', 'shorts']).catch('tiktok'),
  local: z.string(), at: z.number(),
  /** scheduled, checking, posting, retry, posted, needs */
  state: z.string(), by: z.string().default('you'),
  why: z.string().nullish(), step: z.string().nullish(), moved_from: z.string().nullish(), posted_at: z.number().nullish(),
  tries: z.array(z.looseObject({ t: z.number(), what: z.string(), ok: z.boolean(), why: z.string().default('') })).default([]),
  title: z.string().default(''), thumb: z.string().default(''), source_title: z.string().default(''),
  item_status: z.string().default(''), checked: z.number().default(0), recheck: z.number().default(0), retry_why: z.string().default(''),
  /** 5.13.0: why the platform's own schedule didn't take it (Clip Radar posts it), and a handoff not confirmed */
  native_why: z.string().nullish(), unsure: z.boolean().nullish(),
  /** 5.35.0: where the clip starts in the video it came from, and that video's length (a finished video only) */
  src_at: z.number().nullish(), src_len: z.number().nullish(),
  /** 6.7.2: its moment already posted, on this account (warn) or elsewhere (note); a post still to go out only */
  already: z.looseObject({ warn: z.string().default(''), note: z.string().default('') }).nullish(),
})
export type SchedPost = z.infer<typeof SchedPost>
/** 6.7.2: GET /api/posted-before?item= (poster.posted_view): an Exports clip's moment already posted, per platform */
export const PostedOn = z.looseObject({ text: z.string().default(''), note_text: z.string().default(''),
  warn: z.number().default(0), note: z.number().default(0),
  /** every post warned about is this very clip's: it's posted already, not another take of its moment */
  this_clip: z.boolean().default(false) })
export type PostedOn = z.infer<typeof PostedOn>
export const PostedBefore = z.looseObject({ tiktok: PostedOn.optional(), shorts: PostedOn.optional() })
export type PostedBefore = z.infer<typeof PostedBefore>
export const PlatRules = z.looseObject({ on: z.boolean().default(false), times: z.array(z.string()).default([]),
  days: z.array(z.number()).default([0, 1, 2, 3, 4, 5, 6]), per_day: z.number().default(3), gap_min: z.number().default(120),
  /** 5.13.0: who posts it: Clip Radar at the time, or the platform's own schedule */
  who: z.enum(['clipradar', 'native']).catch('clipradar') })
export type PlatRules = z.infer<typeof PlatRules>
export const SchedRules = z.looseObject({
  agreed: z.number().default(0), paused: z.boolean().default(false),
  platforms: z.looseObject({ tiktok: PlatRules, shorts: PlatRules }),
  keep_awake: z.boolean().default(true), missed: z.enum(['respread', 'ask']).catch('respread'), discord: z.string().default(''),
})
export type SchedRules = z.infer<typeof SchedRules>
export const Schedule = z.looseObject({
  rules: SchedRules, posts: z.array(SchedPost).default([]), now: z.number().default(0),
  free: z.looseObject({ tiktok: z.array(z.number()).default([]), shorts: z.array(z.number()).default([]) }),
  /** 6.23.0: every free time in the next 7 days, for Schedule's week */
  free_week: z.looseObject({ tiktok: z.array(z.number()).default([]), shorts: z.array(z.number()).default([]) }).nullish(),
  missed: z.looseObject({ count: z.number(), from: z.array(z.string()).default([]), to: z.array(z.string()).default([]) }).nullish(),
  needs_you: z.number().default(0), paused: z.boolean().default(false), available: z.boolean().default(true),
  events: z.array(z.looseObject({ t: z.number(), kind: z.string(), text: z.string(), post: z.string().nullish() })).default([]),
  labels: z.record(z.string(), z.string()).default({}),
  /** Open Clip Radar when Windows starts (src/autostart.py): whether this PC can, and whether it's on */
  autostart: z.looseObject({ can: z.boolean().default(false), on: z.boolean().default(false) }).default({ can: false, on: false }),
  /** 5.12.0: how far ahead the posts still to go reach, per platform (a local time) */
  reach: z.record(z.string(), z.string()).default({}),
})
export type Schedule = z.infer<typeof Schedule>
export const SchedAdded = z.looseObject({
  scheduled: z.array(z.looseObject({ id: z.string(), item: z.string(), platform: z.string(), local: z.string(), at: z.number() })).default([]),
  skipped: z.array(z.looseObject({ item: z.string(), platform: z.string(), why: z.string() })).default([]),
})
export type SchedAdded = z.infer<typeof SchedAdded>
/** Exports › TikTok: whether Clip Radar can drive a browser, and Press Post for me. */
export const Studio = z.looseObject({ available: z.boolean().default(false), press_post: z.boolean().default(false) })
export type Studio = z.infer<typeof Studio>

/** Settings › About › Error log (/api/errors): every failure recorded, newest first. */
export const ErrorEntry = z.looseObject({
  at: z.string().default(''), where: z.string().default(''), message: z.string().default(''), version: z.string().default(''),
  detail: z.string().optional(), type: z.string().optional(), context: z.record(z.string(), z.string()).optional(),
})
export type ErrorEntry = z.infer<typeof ErrorEntry>
export const ErrorLog = z.looseObject({
  path: z.string().default(''), session: z.number().default(0), items: z.array(ErrorEntry).default([]),
})

/** Exports › Clear queue (/api/queue/clear): how many came off the list, and how many are still rendering. */
export const QueueCleared = z.looseObject({ removed: z.number().default(0), rendering: z.number().default(0), scheduled_kept: z.number().default(0) })

export const QueueSummary = z.object({
  active: z.number(),
  held: z.number(),
  /** why clips are held: a game is in front, or Gaming mode is on */
  why: z.enum(['', 'game', 'gaming']).catch(''),
  /** live moments whose titles wait too */
  titles: z.number().default(0),
  links_needed: z.number(),
})
export type QueueSummary = z.infer<typeof QueueSummary>

export const Queue = z.looseObject({
  items: z.array(QueueItem),
  eta: z.number().nullable(),
  /** 5.7.4: what the time left rests on, and anything notable holding the clips back */
  eta_note: z.string().optional(),
  held: z.array(z.string()).optional(),
  /** 6.23.0: waiting clips are held by a game in front, or by Gaming mode */
  why: z.enum(['', 'game', 'gaming']).catch(''),
  workers: z.number().optional(),
  /** 5.1: whether Clip Radar can upload for you, sent with the list so Exports' buttons are right from the start */
  uploads: z.looseObject({ tiktok: z.boolean().default(false), youtube: z.boolean().default(false),
    press_post: z.boolean().default(false), publish: z.boolean().default(false) }).optional(),
})
/** Settings › YouTube (5.1): how clips go to YouTube */
export const YouTubeSettings = z.looseObject({
  visibility: z.enum(['public', 'unlisted', 'private']).catch('public'), kids: z.boolean().default(false),
  title: z.string().default('{title}'), description: z.string().default(''), tags: z.string().default(''), publish: z.boolean().default(false),
  tokens: z.array(z.string()).default([]),
  /** 6.66.0: when YouTube uploads may start again (seconds since 1970) after the day's limit; 0 when they can now */
  limit_until: z.number().default(0),
})
export type YouTubeSettings = z.infer<typeof YouTubeSettings>
export const YtHandoff = z.looseObject({ title: z.string().default(''), description: z.string().default(''), job: z.string().optional(), thumbnail: z.string().default('') })
export type Queue = z.infer<typeof Queue>

export const Status = z.looseObject({
  version: z.string(),
  api: z.number(),
  ui: z.string(),
  ffmpeg: z.boolean().optional(),
  ytdlp: z.boolean().optional(),
  whisper: z.boolean().optional(),
  laughter: z.boolean().optional(),
  music_remover: z.boolean().optional(),
  song_eraser: z.boolean().optional(),
  /** videos still being opened again where you left off (5.0.2) */
  restoring: z.number().optional(),
  live_alerts: z.array(z.lazy(() => LiveAlert)).default([]),     // 5.23.0: a target went live, told on every screen
  /** 5.2: this page was opened from another device, through server mode */
  remote: z.boolean().optional(),
  twitchdownloader: z.boolean().optional(),
  can_download_tools: z.boolean().optional(),
  live: z.string().default(''),
  lives: z.array(z.looseObject({ id: z.string(), title: z.string().default(''), status: z.string().default(''),
    /** the full stream being saved: keeping, saving (joining it), saved, stopped (disk full), failed, off */
    vod: z.string().default('off') })).default([]),
  running: z.boolean().default(false),
  hotkey: z.lazy(() => Hotkey).optional(),
  /** 5.11.0: scheduled posts that need you, the next one's time, and the one posting now */
  needs_you: z.number().default(0),
  next_post: z.number().nullish(),
  posting: z.looseObject({ platform: z.string(), title: z.string().default('') }).nullish(),
  /** 6.77.0: which compilation is due, by the reminder in Compilations */
  compilation_due: z.enum(['', 'week', 'month']).catch('').default(''),
})
export type Status = z.infer<typeof Status>

/** A background job (/api/job/{id}): only its public fields (server.job_public). */
export const Job = z.looseObject({
  id: z.string(),
  kind: z.string(),
  status: z.enum(['running', 'done', 'error', 'cancelled', 'paused']),
  step: z.string().default(''),
  progress: z.number().default(0),
  eta: z.number().nullable().optional(),
  /** 5.7.4: what the time left rests on, and anything notable holding the job back (exports) */
  eta_note: z.string().nullable().optional(),
  held: z.array(z.string()).nullable().optional(),
  log: z.array(z.string()).default([]),
  error: z.string().nullable().optional(),
  result: z.unknown().optional(),
  /** 5.24.0: Cancel (or Pause) pressed and it's still stopping; its step says what it's finishing */
  cancelling: z.boolean().nullable().optional(),
})
export type Job = z.infer<typeof Job>
/** /api/cancel (5.24.0): the job as it is right after Cancel (null: there's no such job any more) */
export const CancelAnswer = z.looseObject({ ok: z.boolean().default(false), job: Job.nullable().optional() })

/** How long an export would take before it starts (/api/vodexport/estimate, /api/segments/estimate, 5.7.4) */
export const Estimate = z.looseObject({
  seconds: z.number().nullable().default(null),
  note: z.string().default(''),
  held: z.array(z.string()).default([]),
})
export type Estimate = z.infer<typeof Estimate>

export const JobStarted = z.looseObject({ job: z.string(), already: z.boolean().optional() })
/** Save picture (/api/still): where the file went. */
export const Still = z.looseObject({ folder: z.string(), name: z.string() })
/** Just enough of a project or live session to hand it to Review. */
export const Ref = z.looseObject({ pid: z.string().optional(), id: z.string().optional(), title: z.string().optional() })

/** Export when saved (5.18.0): a saved live stream exported on its own once it's saved (autoexport.py) */
export const AutoExport = z.object({
  on: z.boolean().default(false), music: z.enum(['erase', 'mute', 'off']).catch('erase'), everywhere: z.boolean().default(true),
  claim_check: z.boolean().default(true), words: z.enum(['off', 'mute', 'bleep']).catch('off'),
  size: z.enum(['source', '1080', '720', '480']).catch('source'), quality: z.enum(['fast', 'balanced', 'high']).catch('balanced'),
  youtube: z.boolean().default(false),
  segments: z.boolean().default(false),           // 5.33.0: then suggest segments
})
export type AutoExport = z.infer<typeof AutoExport>

/** Home › Targets (5.5): streamers clipped on their own as soon as they go live */
export const TargetSettings = z.object({
  frequency: z.string().default('normal'), preset: z.string().default('any'),
  min_quality: z.number().default(0), length: z.number().default(0),
  min_len: z.number().optional(), max_len: z.number().optional(), save_vod: z.boolean().default(true),
  prep_songs: z.boolean().default(true),         // Recognise songs while recording (5.8)
  auto_export: AutoExport.default(AutoExport.parse({})),
  alert: z.boolean().default(true),               // Alert me when they go live (5.23.0)
})
export type TargetSettings = z.infer<typeof TargetSettings>
export const Target = z.looseObject({
  id: z.string(), platform: z.enum(['twitch', 'youtube']).catch('twitch'), channel: z.string(), name: z.string().default(''),
  source: z.string(), on: z.boolean().default(true), settings: TargetSettings,
  /** live now (null: not checked, or switched off), the live session clipping it, and what's going on in words */
  live: z.boolean().nullable().default(null), session: z.string().default(''), note: z.string().default(''),
  vod: z.string().default('off'), recording: z.boolean().default(false),
  alert_error: z.string().default(''),            // the Discord message about it couldn't be sent (5.23.0)
  next: z.string().default(''),                   // settings changed while live that wait for the next stream (5.41.0)
})
export type Target = z.infer<typeof Target>
/** 5.23.0: a target went live: how you're told, and the alerts given */
export const TargetAlerts = z.looseObject({ desktop: z.boolean().default(true), app: z.boolean().default(true), discord: z.string().default(''),
  /** 6.28.0: also when a recording goes wrong */
  trouble: z.boolean().default(true) })
export type TargetAlerts = z.infer<typeof TargetAlerts>
export const LiveAlert = z.looseObject({ id: z.string(), target: z.string().default(''), name: z.string().default(''),
  platform: z.string().default('twitch'), source: z.string().default(''), at: z.number().default(0), test: z.boolean().default(false),
  /** 6.28.0: about a recording (gone wrong, or fine again) rather than a target going live: what to say, and which */
  text: z.string().default(''), live: z.string().default(''), bad: z.boolean().default(false) })
export type LiveAlert = z.infer<typeof LiveAlert>
export const Targets = z.looseObject({ targets: z.array(Target).default([]), watching: z.boolean().default(false),
  alerts: TargetAlerts.default(TargetAlerts.parse({})), recent: z.array(LiveAlert).default([]),
  tested: z.record(z.string(), z.union([z.boolean(), z.string()])).optional() })

export const Source = z.looseObject({
  type: z.enum(['vod', 'live']),
  id: z.string(),
  status: z.string(),
  title: z.string().default(''),
  source: z.string().default(''),
  label: z.string().default(''),
  step: z.string().default(''),
  progress: z.number().default(0),
  eta: z.number().nullable().optional(),
  pid: z.string().default(''),
  error: z.string().default(''),
  recorded: z.number().default(0),
  /** 5.24.0: Cancel or Pause pressed, still stopping */
  cancelling: z.boolean().optional(),
  moments: z.number().default(0),
  chat_state: z.string().default(''),
  /** 6.28.0: what's wrong with the recording right now */
  trouble: z.looseObject({ kind: z.string().default(''), text: z.string().default('') }).optional(),
  vod: z.string().default('off'),       // a live stream: the full stream being saved (keeping), joined (saving), saved
  todo: z.number().default(0),          // an open video's clips left to review
  duration: z.number().default(0),      // and its length, in seconds
  /** 5.29.1: Hide pressed on a finished one: off Home's list, still open in Review */
  hidden: z.boolean().optional(),
})
export type Source = z.infer<typeof Source>
export const Sources = z.looseObject({
  items: z.array(Source),
  limits: z.looseObject({ downloads: z.number(), lives: z.number() }),
})

export const RecentItem = z.looseObject({
  title: z.string(),
  source: z.string(),
  updated: z.number().default(0),
  duration: z.number().default(0),
  review: z.looseObject({ kept: z.number().default(0), skipped: z.number().default(0), todo: z.number().default(0) })
    .nullable().optional(),
  /** 6.21.0: its picture, and how loud it was (levels 0-100, and which of them hold a found clip) */
  thumb: z.string().default(''),
  signal: z.looseObject({ v: z.array(z.number()).default([]), clips: z.array(z.number()).default([]) }).nullable().optional(),
})
/** Home's counts (6.21.0): finished clips not posted yet, posts due, and posts in the last 7 days. */
export const Overview = z.looseObject({ ready: z.number().default(0), scheduled: z.number().default(0), posted: z.number().default(0) })
export const Recent = z.array(RecentItem)
export type RecentItem = z.infer<typeof RecentItem>

export const Twitch = z.looseObject({
  signed_in: z.boolean().default(false),
  login: z.string().default(''),
  turbo: z.boolean().nullable().optional(),
  error: z.string().default(''),
  /** sign-in in a Twitch window needs the app window; in a browser only a pasted token works */
  window_login: z.boolean().default(false),
})
export const Picked = z.looseObject({ path: z.string().default('') })

export const Ok = z.looseObject({ ok: z.boolean().optional(), retried: z.number().optional() })

/** The clip hotkey (/api/hotkey, and status.hotkey). */
export const Hotkey = z.looseObject({
  supported: z.boolean().default(false),
  enabled: z.boolean().default(true),
  registered: z.boolean().default(false),
  keys: z.string().default('Ctrl+Alt+C'),
  error: z.string().default(''),
})
export type Hotkey = z.infer<typeof Hotkey>

/** Updates (/api/update and its actions): the updater's public state. */
export const Update = z.looseObject({
  current: z.string().default(''),
  state: z.enum(['idle', 'checking', 'downloading', 'ready', 'preparing', 'installing', 'error']).catch('idle'),
  available: z.boolean().default(false),
  latest: z.string().default(''),
  notes: z.string().default(''),
  page: z.string().default(''),
  progress: z.number().default(0),
  error: z.string().default(''),
  /** when it last checked (epoch seconds; 0 = never) */
  checked: z.number().default(0),
  can_install: z.boolean().default(false),
  token: z.boolean().default(false),
  token_hint: z.string().default(''),
  auto: z.boolean().default(true),
  /** 6.10.0: the chosen version is older than this one (going back after an update broke something) */
  rollback: z.boolean().default(false),
  /** what going back does to History, in a sentence ('' when nothing changes) */
  history: z.string().default(''),
  /** went back to this version: automatic checks are off until Resume updates */
  held: z.looseObject({ version: z.string().default(''), from: z.string().default(''), backup: z.string().default('') }).nullable().catch(null).default(null),
  /** a portable copy: going back unpacks the older one beside it (in beside), this one stays in app_dir */
  portable: z.boolean().default(false),
  backups: z.string().default(''),
  beside: z.string().default(''),
  app_dir: z.string().default(''),
})
export type Update = z.infer<typeof Update>

export const Version = z.looseObject({
  version: z.string(),
  published: z.string().default(''),
  notes: z.string().default(''),
  page: z.string().default(''),
  current: z.boolean().default(false),
  newer: z.boolean().default(false),
  archive: z.boolean().default(false),
  installable: z.boolean().default(false),
  /** 6.10.0: an older version this copy can go back to (its release has the installer, or the portable zip) */
  can_go_back: z.boolean().default(false),
  /** what going back to it does to History */
  history: z.string().default(''),
})
export const Versions = z.looseObject({
  versions: z.array(Version).default([]),
  error: z.string().default(''),
  can_install: z.boolean().default(false),
  can_go_back: z.boolean().default(false),
  portable: z.boolean().default(false),
})

/** This PC, for Settings › Performance (/api/perf). */
export const Perf = z.looseObject({
  cpus: z.number().default(0),
  mem_free: z.number().default(0),
  mem_total: z.number().default(0),
  waiting_for_memory: z.boolean().default(false),
  encoder: z.string().default(''),
  /** render speed per encoder, × real time */
  speeds: z.record(z.string(), z.number()).default({}),
})

/** /api/gpu: the graphics card and what runs on it (4.36). */
export const Gpu = z.looseObject({
  /** 5.7.5: where the song eraser runs: on the card (DirectML) when it can and it's quicker; 5.23.1: slow, on the processor when the card has done it, how much slower */
  song_eraser: z.looseObject({ can_gpu: z.boolean().default(false), where: z.string().default(''), why: z.string().default(''), slow: z.string().default('') })
    .default({ can_gpu: false, where: '', why: '', slow: '' }),
  /** the NVIDIA card's name, '' when there's none */
  nvidia: z.string().default(''),
  /** Whisper can run on the card: the card and NVIDIA's CUDA libraries */
  whisper_gpu: z.boolean().default(false),
  cuda_libs: z.boolean().default(false),
  /** Clip Radar's own download of those libraries is installed */
  pack: z.boolean().default(false),
  /** where Whisper last ran: 'cuda', 'cpu' or '' (not loaded yet) */
  whisper_device: z.string().default(''),
  /** the video encoder found ('' until checked, 'CPU' when none) */
  encoder: z.string().default(''),
  hw_decode: z.boolean().default(true),
  download_mb: z.number().default(1300),
  /** the card in use, any maker (4.37): '' when there's none */
  card: z.string().default(''),
  vendor: z.string().default(''),
  vram_mb: z.number().default(0),
  /** Whisper can run through Vulkan here (AMD, Intel) */
  vulkan: z.boolean().default(false),
  /** it's installed, but kept failing, so the CPU has it until the card's next try */
  vulkan_off: z.boolean().default(false),
  can_download: z.boolean().default(false),
  mode: z.enum(['auto', 'gpu', 'cpu']).catch('auto').default('auto'),
  /** where each task last ran, and why */
  routes: z.record(z.string(), z.object({ on: z.enum(['gpu', 'cpu']), why: z.string() })).default({}),
  cpu_load: z.number().default(0),
  gpu_load: z.number().default(0),
})
export type Gpu = z.infer<typeof Gpu>

/** Only the Performance part of the export settings (/api/export); the rest isn't ported yet. */
export const ExportPerf = z.looseObject({
  prefs: z.looseObject({
    renders: z.number().default(1),
    downloads: z.number().default(0),
    lives: z.number().default(2),
    priority: z.enum(['responsive', 'fast', 'gaming']).catch('responsive'),
    /** 6.20.0: titles are made while a game is in front, not after it */
    game_titles: z.boolean().default(false),
  }),
})
export type ExportPerf = z.infer<typeof ExportPerf>

export const Storage = z.looseObject({ uninstaller: z.boolean().default(false) })

/** Settings › Storage: where each kind of file goes (/api/locations). */
export const Location = z.looseObject({
  key: z.string(),
  label: z.string(),
  path: z.string().default(''),
  /** the folder, or a description such as "Inside each project folder" */
  where: z.string().default(''),
  set: z.boolean().default(false),
  ok: z.boolean().default(true),
  problem: z.string().default(''),
  free: z.number().nullable().default(null),
  low: z.boolean().default(false),
  bytes: z.number().nullable().default(null),
})
export const Locations = z.looseObject({
  locations: z.array(Location).default([]),
  errors: z.record(z.string(), z.string()).default({}),
})
export const Cleared = z.looseObject({ freed: z.number().default(0), /** 6.63.0: recorded pieces of streams not saved yet */ kept: z.number().default(0), locations: z.array(Location).default([]) })

const Count = z.looseObject({ count: z.number().default(0), bytes: z.number().default(0) })
export const StorageUse = z.looseObject({
  vods: Count,
  clips: Count,
  /** 5.45.0: VODs › Recorded streams and Exported VODs, which Delete VODs doesn't reach */
  recorded: Count.extend({ path: z.string().default('') }).default({ count: 0, bytes: 0, path: '' }),
  exported: Count.extend({ path: z.string().default('') }).default({ count: 0, bytes: 0, path: '' }),
  compilations: Count.extend({ path: z.string().default('') }).default({ count: 0, bytes: 0, path: '' }),
  /** 6.35.0: VODs › Horizontal backups */
  backups: Count.extend({ path: z.string().default('') }).default({ count: 0, bytes: 0, path: '' }),
  segments: Count.extend({ path: z.string().default('') }).default({ count: 0, bytes: 0, path: '' }),
  workroot: z.string().default(''),
  uninstaller: z.boolean().default(false),
})
/** 6.56.0: the videos in VODs › Recorded streams or Exported VODs (/api/storage/files); open: the programs that have it open */
export const StoredVideos = z.looseObject({
  files: z.array(z.looseObject({ file: z.string(), bytes: z.number().default(0), open: z.array(z.string()).default([]) })).default([]),
})
export type StoredVideo = z.infer<typeof StoredVideos>['files'][number]
export const Deleted = z.looseObject({
  deleted: z.number().default(0),
  freed: z.number().default(0),
  failed: z.array(z.string()).default([]),
})

/** Settings › Storage › Clean up automatically (/api/cleanup). */
export const Cleanup = z.looseObject({
  config: z.looseObject({
    temp: z.boolean().default(true),
    vods: z.boolean().default(false),
    vod_days: z.number().default(7),
  }),
  last: z.looseObject({
    at: z.number().default(0),
    freed: z.number().default(0),
    removed: z.array(z.string()).default([]),
    failed: z.array(z.string()).default([]),
  }).default({ at: 0, freed: 0, removed: [], failed: [] }),
})
export type Cleanup = z.infer<typeof Cleanup>

/** 6.12.0: whether ranking uses views. status off: the setting is Off; not_enough: below min posts with a week of views
 *  and the moment's signals; failed_check: the views model didn't beat a coin toss on the newest posts, so it moves
 *  nothing; on: it moves clips, at trust (0..1) of its full effect. */
export const ViewsRanking = z.looseObject({
  status: z.enum(['off', 'not_enough', 'failed_check', 'on']).catch('not_enough'),
  use: z.enum(['off', 'little', 'more']).catch('off'),
  posts: z.number().default(0), needed: z.number().default(0), trust: z.number().default(0),
  check: z.looseObject({ concordance: z.number().nullish(), newest: z.number().nullish(), pairs: z.number().nullish() }).nullish(),
  min: z.number().default(20), full: z.number().default(100),
})
export type ViewsRanking = z.infer<typeof ViewsRanking>

/** 5.9.0: Settings › Views (/api/performance): on or off, and the accounts the posts are on. */
export const Performance = z.looseObject({
  enabled: z.boolean().default(true),
  accounts: z.array(z.looseObject({
    key: z.string(), platform: z.string().default(''), name: z.string().default(''), posts: z.number().default(0),
    first: z.number().nullish(),
  })).default([]),
  posts: z.number().default(0),
  checked: z.number().nullish(),
  paused: z.record(z.string(), z.number()).default({}),
  /** 6.12.0: Settings › Views › Use views when ranking clips */
  use: z.enum(['off', 'little', 'more']).catch('off'),
  /** 6.12.0: how much ranking uses views now (Results' Ranking uses views tile, learning.views_summary) */
  ranking: ViewsRanking.nullish(),
})
export type Performance = z.infer<typeof Performance>
export const PerfLinked = z.looseObject({ ok: z.boolean().optional(), item: QueueItem })

/** 5.10.0: the Results screen (/api/performance/results). */
export const PerfSnap = z.looseObject({
  m: z.string().default(''), age_h: z.number().nullish(), views: z.number().nullish(), likes: z.number().nullish(),
  comments: z.number().nullish(), t: z.number().nullish(),
})
export type PerfSnap = z.infer<typeof PerfSnap>
/** 6.73.0: what a post is heading for at 7 days (viewsestimate.py): its range at the newest check, narrowing to 1 day */
export const PerfEstimate = z.looseObject({
  at: z.string().default(''), hours: z.number().default(0), low: z.number(), mid: z.number(), high: z.number(),
  /** posts the guess is from; early: fewer than 50 */
  n: z.number().default(0), early: z.boolean().default(false),
  steps: z.array(z.looseObject({ at: z.string(), low: z.number(), mid: z.number(), high: z.number() })).default([]),
  /** once the week is done: its 7-day views, and whether they landed in the range it would have given at the time */
  final: z.number().nullish(), landed: z.boolean().nullish(),
})
export type PerfEstimate = z.infer<typeof PerfEstimate>
/** 6.73.0: how the last 30 guesses at a check did (viewsestimate.accuracy) */
export const PerfEstimateScore = z.looseObject({
  platform: z.string().default(''), at: z.string().default(''), words: z.string().default(''),
  guesses: z.number().default(0), landed: z.number().default(0), off: z.number().default(0), n: z.number().default(0),
})
export type PerfEstimateScore = z.infer<typeof PerfEstimateScore>
export const PerfPost = z.looseObject({
  key: z.string(), platform: z.enum(['tiktok', 'youtube']), url: z.string().default(''), state: z.string().default(''),
  how: z.string().default(''), account: z.string().default(''), account_name: z.string().default(''), kind: z.string().default(''),
  title: z.string().default(''), streamer: z.string().default(''), source: z.string().default(''),
  length: z.number().nullish(), title_from: z.string().default(''), title_kind: z.string().default(''),
  score: z.number().nullish(), thumb: z.string().default(''),
  views: z.number().nullish(), likes: z.number().nullish(), comments: z.number().nullish(),
  milestone: z.string().default(''), age_h: z.number().nullish(), checked: z.number().nullish(), next: z.number().nullish(),
  fail: z.string().default(''), posted_at: z.number().nullish(),
  /** better than this % of the account's earlier posts on the platform, at 7 days; null until it can be said */
  pct: z.number().nullish(), v7: z.number().nullish(),
  signals: z.array(z.string()).default([]), snaps: z.array(PerfSnap).default([]), item: z.string().default(''),
  /** 5.16.0: '1d' / '3d' when pct is an early read at that point (it firms up at 7 days); '' when it's the 7-day one */
  early: z.string().default(''),
  /** 5.16.0: a post found in Studio after its first week: read once, for its views by then */
  old: z.boolean().default(false),
  /** 5.26.0: no pct because too few posts went up in the picked span before it (there are enough before that) */
  few: z.boolean().default(false),
  /** 5.28.0: taken down (removed), held back (restricted) or deleted by you (mine); how: you said, or Studio's list did */
  takedown: z.looseObject({ verdict: z.enum(['removed', 'restricted', 'mine']).catch('removed'), why: z.string().default(''),
    how: z.string().default('you'), at: z.number().nullish() }).nullish(),
  /** 6.8.0: the newest total TikTok Studio's Content report gave for it (never a milestone reading) */
  report: z.looseObject({ day: z.string(), views: z.number().nullish(), likes: z.number().nullish(),
    comments: z.number().nullish(), shares: z.number().nullish() }).nullish(),
  estimate: PerfEstimate.nullish(),
})
export type PerfPost = z.infer<typeof PerfPost>
export const PerfCandidate = z.looseObject({
  video_id: z.string(), caption: z.string().default(''), at: z.number().nullish(), length: z.number().nullish(),
  sim: z.number().default(0), sure: z.boolean().default(false),
})
export const PerfNeeded = z.looseObject({
  item: z.string(), platform: z.enum(['tiktok', 'youtube']), title: z.string().default(''), streamer: z.string().default(''),
  thumb: z.string().default(''), length: z.number().nullish(), at: z.number().nullish(),
  /** by_hand: finished in Studio yourself; no_link_read: posted, but the link couldn't be read; … */
  why: z.string().default('by_hand'), tries: z.number().default(0), searched: z.number().nullish(),
  candidates: z.array(PerfCandidate).default([]),
})
export type PerfNeeded = z.infer<typeof PerfNeeded>
export const StudioFind = z.looseObject({
  running: z.boolean().default(false), step: z.string().default(''), at: z.number().nullish(), error: z.string().default(''),
  result: z.looseObject({ linked: z.number().default(0), offered: z.number().default(0), added: z.number().default(0),
    read: z.number().default(0),
    // 5.24.0: when the oldest post read went up; whether the whole list was read, and if not why (time, cap, stuck)
    oldest: z.number().nullish(), complete: z.boolean().default(true), stopped: z.string().default(''),
    most: z.number().nullish(), minutes: z.number().nullish(),
    /** 6.8.0: Find YT video links: Export VOD and Segments uploads that were waiting for their link */
    waiting: z.number().nullish() }).nullish(),
})
export type StudioFind = z.infer<typeof StudioFind>
const PerfDay = z.object({ day: z.string(), posts: z.number(), views: z.number().nullable(), sampled: z.number(),
  tiktok: z.number(), youtube: z.number(), tiktok_sampled: z.number(), youtube_sampled: z.number(),
  reported: z.array(z.enum(['tiktok', 'youtube'])).default([]) })
export const StudioReportImported = z.looseObject({ days: z.number(), last: z.string(),
  /** 6.8.0: what the download held (overview, viewers, followers, gender, territories, activity, content, youtube) */
  found: z.array(z.string()).default([]), skipped: z.array(z.string()).default([]),
  account_days: z.number().default(0), first: z.string().default(''), through: z.string().default(''),
  /** Content report: posts in it, linked by video id (matched), added to Results, on another account */
  posts: z.number().default(0), matched: z.number().default(0), added: z.number().default(0), other: z.number().default(0),
  exported: z.string().default('') })
export type StudioReportImported = z.infer<typeof StudioReportImported>
/** 6.9.0: several reports in one import: what was saved, and each file with what it held or why it was refused */
export const StudioReportFile = z.looseObject({ name: z.string(), found: z.array(z.string()).default([]),
  days: z.number().default(0), account_days: z.number().default(0), posts: z.number().default(0),
  audience: z.array(z.string()).default([]), skipped: z.array(z.string()).default([]), error: z.string().default(''),
  /** the same file as one before it in the import (read once) */
  same_as: z.string().default('') })
export type StudioReportFile = z.infer<typeof StudioReportFile>
export const StudioReportsImported = StudioReportImported.extend({ files: z.array(StudioReportFile).default([]) })
export type StudioReportsImported = z.infer<typeof StudioReportsImported>
/** 6.8.0: what imported TikTok Studio reports say about an account (Results) */
export const StudioFigures = z.looseObject({
  account: z.string(), name: z.string().default(''), platform: z.string().default(''),
  through: z.string().default(''), since: z.string().default(''),
  figures: z.looseObject({ profile_views: z.number().nullish(), likes: z.number().nullish(), comments: z.number().nullish(),
    shares: z.number().nullish(), viewers_a_day: z.number().nullish(), new_share: z.number().nullish(),
    followers: z.number().nullish(), followers_on: z.string().nullish(), followers_gained: z.number().nullish() }).default({}),
  audience: z.looseObject({ gender: z.array(z.tuple([z.string(), z.number()])).default([]),
    territories: z.array(z.tuple([z.string(), z.number()])).default([]), busiest_hour: z.number().nullish(),
    activity_from: z.string().nullish(), activity_to: z.string().nullish() }).nullish(),
  content: z.looseObject({ exported: z.string(), posts: z.number() }).nullish(),
})
export type StudioFigures = z.infer<typeof StudioFigures>
export type PerfDay = z.infer<typeof PerfDay>
/** 6.12.0: What's working (learning-from-views.md §4.6, §8.3): a difference between two groups of your posts that held
 *  up (sure: early sign or clear pattern). a is the group the sentence is about, b the rest; pct is their middle
 *  "better than N%". */
const InsightSide = z.looseObject({ pct: z.number(), n: z.number() })
export const Insight = z.looseObject({
  kind: z.string().default(''), key: z.string().default(''), text: z.string(), detail: z.string().default(''),
  sure: z.enum(['early', 'clear']).catch('early'), a: InsightSide, b: InsightSide,
  platform: z.string().default(''), mostly: z.string().default(''), better: z.boolean().default(true),
})
export type Insight = z.infer<typeof Insight>
export const Insights = z.looseObject({
  status: z.enum(['not_enough', 'ok']).catch('not_enough'), posts: z.number().default(0), min: z.number().default(20),
  items: z.array(Insight).default([]), footer: z.string().default(''),
})
export type Insights = z.infer<typeof Insights>
/** 6.12.0: When your posts did best (§8.4): up to 3 three-hour windows that held up, and each hour's smoothed middle */
export const BestTimes = z.looseObject({
  basis: z.enum(['yours', 'not_enough']).catch('not_enough'), n: z.number().default(0),
  windows: z.array(z.looseObject({ start: z.number(), end: z.number(), pct: z.number(), n: z.number(),
    sure: z.enum(['early', 'clear']).catch('early') })).default([]),
  hours: z.array(z.looseObject({ hour: z.number(), n: z.number().default(0), pct: z.number().nullish() })).default([]),
  tz: z.string().default(''),
})
export type BestTimes = z.infer<typeof BestTimes>
/** 6.12.1: GET /api/schedule/best_times (performance.schedule_best_times): a platform is null while clipping or
 *  rendering when nothing was kept, and later says so */
export const SchedBest = z.looseObject({ later: z.boolean().default(false),
  tiktok: BestTimes.nullish(), shorts: BestTimes.nullish() })
export type SchedBest = z.infer<typeof SchedBest>
export const PerfResults = Performance.extend({
  items: z.array(PerfPost).default([]),
  needed: z.array(PerfNeeded).default([]),
  daily: z.array(PerfDay).default([]),
  current_days: z.array(PerfDay).optional(),
  usual: z.array(z.looseObject({ key: z.string(), name: z.string().default(''), platform: z.string().default(''), kind: z.string().optional(),
    views: z.number().nullish(), n: z.number().default(0), at: z.string().default('7d'),
    /** 5.26.0: where the middle half of the posts lands, and how many posts a usual needs */
    low: z.number().nullish(), high: z.number().nullish(), need: z.number().default(5),
    /** posts with a week of views, of any age: enough of them and a short span is why there's no usual */
    total: z.number().default(0) })).default([]),
  /** 5.26.0: days of posts your usual is from (0: all time) */
  span: z.number().default(30),
  progress: z.looseObject({ week: z.number().default(0), collecting: z.number().default(0), min: z.number().default(20),
    full: z.number().default(100), eta: z.number().nullish(), per_week: z.number().default(0),
    old_waiting: z.record(z.string(), z.number()).default({}) }),
  /** 5.16.0: Find links in TikTok Studio / YouTube Studio, per platform: going (its step), or how it ended */
  studio: z.record(z.string(), StudioFind).default({}),
  /** 6.8.0: per account, from the TikTok Studio reports you imported */
  studio_figures: z.array(StudioFigures).default([]),
  /** 6.12.0: What's working for the account, platform and time picked */
  insights: Insights.nullish(),
  /** 6.12.0: per platform shown */
  best_times: z.record(z.string(), BestTimes).default({}),
  /** 6.73.0: how good the views estimate's guesses have been, per platform and check */
  estimates: z.array(PerfEstimateScore).default([]),
})
export type PerfResults = z.infer<typeof PerfResults>
export const PerfChecked = z.looseObject({ queued: z.number().default(0) })

/** Settings › Clip ranking: what was learned per streamer (/api/learning). */
const Trim = z.looseObject({ start: z.number().default(0), end: z.number().default(0), n: z.number().default(0) })
export type Trim = z.infer<typeof Trim>
const Reason = z.looseObject({ label: z.string(), n: z.number() })
export const Learning = z.looseObject({
  enabled: z.boolean().default(true),
  profiles: z.array(z.looseObject({
    streamer: z.string(),
    decisions: z.number().default(0),
    kept: z.number().default(0),
    posted: z.number().default(0),
    accept: z.number().nullable().default(null),
    added: z.number().default(0),
    trim: Trim.nullable().default(null),
    reasons: z.array(Reason).default([]),
  })).default([]),
  total: z.number().default(0),
  min_decisions: z.number().default(8),
})
export type Learning = z.infer<typeof Learning>

/** "What it learned" for one streamer (/api/learning/explain). */
export const Explain = z.looseObject({
  status: z.string().default(''),
  status_text: z.string().default(''),
  facts: z.looseObject({
    decisions: z.number().default(0),
    kept: z.number().default(0),
    skipped: z.number().default(0),
    posted: z.number().default(0),
    added: z.number().default(0),
    reasons: z.array(Reason).default([]),
    trim: Trim.nullable().default(null),
  }),
  compare: z.array(z.looseObject({ label: z.string(), kept: z.number(), skipped: z.number(), says: z.string() })).default([]),
  learned: z.array(z.looseObject({ label: z.string(), direction: z.string(), strength: z.string() })).default([]),
  rules: z.array(z.string()).default([]),
  method: z.string().default(''),
  /** 6.12.0: What views taught it (a second model, from how your posts did) */
  views: z.looseObject({
    status: z.enum(['off', 'not_enough', 'failed_check', 'on']).catch('not_enough'), posts: z.number().default(0),
    text: z.string().default(''),
    learned: z.array(z.looseObject({ label: z.string(), direction: z.string(), strength: z.string() })).default([]),
  }).nullish(),
})
export type Explain = z.infer<typeof Explain>

/** Settings › Content check (/api/safety): what's checked, how it's censored, how flags are reviewed. */
export const Safety = z.looseObject({
  enabled: z.boolean().default(true),
  categories: z.record(z.string(), z.boolean()).default({}),
  category_info: z.array(z.looseObject({ key: z.string(), label: z.string(), severity: z.number().default(1),
    /** 5.28.0: what it looks for (hover); taken-down posts that had it, when that made it count a step more serious */
    hint: z.string().default(''), learned: z.number().default(0) })).default([]),
  censor: z.enum(['off', 'mask', 'mute', 'bleep']).catch('off'),
  /** 6.59.0: Mute takes out only the voice; voice_available: the voice splitter (the music remover) is installed */
  mute_voice: z.boolean().default(true),
  voice_available: z.boolean().default(false),
  censor_categories: z.array(z.string()).default([]),
  hold: z.boolean().default(true),
  custom: z.array(z.string()).default([]),
  auto: z.boolean().default(true),
  notify: z.enum(['now', 'later']).catch('now'),
  sensitivity: z.enum(['all', 'skip_mild', 'serious']).catch('all'),
  export_flagged: z.enum(['ask', 'block', 'allow']).catch('ask'),
  remember_dismissed: z.boolean().default(true),
  auto_recheck: z.boolean().default(true),
  /** 5.28.0: learn from posts that were taken down (takedowns.py), and the learned words you said to forget */
  learn_takedowns: z.boolean().default(true),
  /** 5.28.0: read the text on screen too (Windows' own text reader); screen_available: it's there on this PC */
  screen: z.boolean().default(true),
  screen_available: z.boolean().default(false),
  /** 6.32.0: look at the picture too (visual.py), and how far the download of its models is */
  picture: z.boolean().default(false),
  picture_state: z.looseObject({ ready: z.boolean().default(false), downloading: z.boolean().default(false),
    part: z.number().default(0), error: z.string().default(''), mb: z.number().default(0) })
    .default({ ready: false, downloading: false, part: 0, error: '', mb: 0 }),
  unlearn: z.array(z.string()).default([]),
  taught: z.looseObject({ removed: z.number().default(0), kept: z.number().default(0), ready_words: z.boolean().default(false),
    words: z.array(z.looseObject({ term: z.string(), posts: z.number().default(0), kept: z.number().default(0) })).default([]),
    bumps: z.array(z.looseObject({ key: z.string(), label: z.string().default(''), posts: z.number().default(0) })).default([]),
  }).default({ removed: 0, kept: 0, ready_words: false, words: [], bumps: [] }),
})
export type Safety = z.infer<typeof Safety>

/** Settings › Hashtags (/api/hashtags): file-name tags and post tags, set separately, with a preview. */
const Tags = z.array(z.string()).default([])
const PerStreamer = z.record(z.string(), z.array(z.string())).default({})
export const Hashtags = z.looseObject({
  config: z.looseObject({
    file: z.looseObject({ enabled: z.boolean().default(true), streamer_tag: z.boolean().default(true), general: Tags,
      streamers: PerStreamer, max: z.number().default(4) }),
    post: z.looseObject({ auto: z.boolean().default(true), global: Tags, streamers: PerStreamer,
      platforms: z.record(z.string(), z.array(z.string())).default({}), max: z.number().default(8) }),
  }),
  suggestions: Tags,
  preview: z.looseObject({ file: z.string().default(''), post: z.record(z.string(), z.array(z.string())).default({}),
    post_on: z.boolean().default(true) }),
})
export type Hashtags = z.infer<typeof Hashtags>

/** Settings › Titles and captions (/api/titles). */
export const TitlePrefs = z.looseObject({
  pick: z.enum(['a', 'b']).catch('a'),
  hashtags: z.boolean().default(true),
  chat_titles: z.boolean().default(true),
  /** 5.23.0: learned from how you change the titles and captions it writes (titlelearn.py) */
  learned: z.looseObject({ enabled: z.boolean().default(true), edits: z.number().default(0), need: z.number().default(0),
    learned: z.array(z.string()).default([]) }).optional(),
})
export type TitlePrefs = z.infer<typeof TitlePrefs>

/** Settings › Caption words: the part of the export settings (/api/export) that changes caption text. */
export const ExportWords = z.looseObject({
  prefs: z.looseObject({
    replace: z.array(z.tuple([z.string(), z.string()])).default([]),
    vocab: z.array(z.string()).default([]),
  }),
})

/** Settings › Export format (/api/export): presets, the settings they give, and your changes on top. */
const Choice = z.looseObject({ key: z.string(), label: z.string(), note: z.string().default('') })
/** One watermark layer (watermarks.MARK_DEFAULTS). */
export const Mark = z.looseObject({
  kind: z.enum(['text', 'image']).catch('text'), text: z.string().default(''), image: z.string().default(''),
  pos: z.enum(['tl', 'tr', 'bl', 'br', 'c', 'free']).catch('tl'), x: z.number().default(0.5), y: z.number().default(0.5),
  size: z.number().default(100), opacity: z.number().default(70), margin: z.number().default(40), rotation: z.number().default(0),
  color: z.string().default('#FFFFFF'), font: z.string().default('classic'), outline: z.boolean().default(true),
  box: z.boolean().default(false), box_color: z.string().default('#141414'), start: z.number().default(0), end: z.number().default(0),
})
export type Mark = z.infer<typeof Mark>
export const WmPreset = z.looseObject({ name: z.string(), marks: z.array(Mark).default([]) })



export const WmImage = z.looseObject({ image: z.string() })
export const Shared = z.looseObject({ path: z.string().default(''), name: z.string().default('') })
export const Imported = z.discriminatedUnion('kind', [
  z.looseObject({ kind: z.literal('image'), image: z.string() }),
  z.looseObject({ kind: z.literal('watermark'), name: z.string(), marks: z.array(Mark).default([]) }),
])

export const ExportFormat = z.looseObject({
  describe: z.string().default(''),
  presets: z.array(Choice).default([]),
  quality: z.array(Choice).default([]),
  tokens: z.array(z.string()).default([]),
  preview_name: z.string().default(''),
  settings: z.looseObject({
    scale: z.number().default(1), fps: z.number().default(0), vcodec: z.string().default('h264'),
    crf: z.number().default(20), vbitrate: z.number().default(0), abitrate: z.number().default(192),
    container: z.string().default('mp4'), loudness: z.number().default(-14),
  }),
  prefs: z.looseObject({
    preset: z.string().default('tiktok'), quality: z.string().default('balanced'),
    custom: z.record(z.string(), z.unknown()).default({}),
    subtitles: z.enum(['burn', 'burn_srt', 'srt']).catch('burn'),
    sounds: z.boolean().default(true), export_alerts: z.enum(["off", "failed", "long", "all"]).catch("long").default("long"), denoise: z.boolean().default(false), voice: z.boolean().default(false),
    template: z.string().default('{title}'),
    watermark: z.looseObject({ on: z.boolean().default(false), marks: z.array(Mark).default([]) }).default({ on: false, marks: [] }),
    /** 5.19.0: the watermark on YouTube videos: the clips' one, its own, or none; long: on Export VOD and Segments too */
    yt_watermark: z.looseObject({ mode: z.enum(['same', 'own', 'none']).catch('same'), marks: z.array(Mark).default([]),
      long: z.boolean().default(false) }).default({ mode: 'same', marks: [], long: false }),
    /** 6.35.0: a wide copy of every clip that renders, for horizontal compilations */
    wide_backup: z.looseObject({ on: z.boolean().default(true), size: z.number().default(1080), quality: z.enum(['small', 'balanced', 'high']).catch('balanced') })
      .default({ on: true, size: 1080, quality: 'balanced' }),
    wm_presets: z.array(WmPreset).default([]),
    replace: z.array(z.tuple([z.string(), z.string()])).default([]),
    cap_presets: z.array(z.looseObject({ name: z.string(), opts: z.record(z.string(), z.unknown()) })).default([]),
    frame_presets: z.array(z.looseObject({ name: z.string(), opts: z.record(z.string(), z.unknown()) })).default([]),
  }),
})
export type ExportFormat = z.infer<typeof ExportFormat>

/** A content-check flag on a clip (safety.py). */
export const Flag = z.looseObject({ label: z.string().default(''), text: z.string().default(''), status: z.string().default('open') })

/** A caption word (start and end in seconds of the video). */
export const Word = z.looseObject({ start: z.number(), end: z.number(), word: z.string().default(''),
  /** 6.28.0: who says it, when you set it yourself (Text › Captions › A colour for each person) */
  sp: z.number().optional() })
/** A sound effect on a clip (6.28.0): t in seconds of the video. */
export const Cue = z.looseObject({ t: z.number(), s: z.string() })
export type Cue = z.infer<typeof Cue>
export const SoundPlan = z.looseObject({ cues: z.array(Cue).default([]) })
/** The sounds there are: Clip Radar's, and your own from the Sound effects folder. */
export const Sounds = z.looseObject({ sounds: z.array(z.looseObject({ key: z.string(), label: z.string(), mine: z.boolean().default(false) })).default([]) })
export type Sounds = z.infer<typeof Sounds>
/** Who talks when in a clip: [start, end, person], person 0 the main one. */
export const Speakers = z.looseObject({ state: z.string(), turns: z.array(z.tuple([z.number(), z.number(), z.number()])).default([]),
  step: z.string().default(''), error: z.string().default('') })
export type Speakers = z.infer<typeof Speakers>

/** A suggested clip, as /api/project and /api/clips send it (server.py; what you did to it is saved with the VOD). */
/** A moment's YouTube edit (5.4, Moments › YouTube too): only what was changed for it differs from the TikTok edit.
 *  Each part is used when its flag is set (userTrim, userTitle, userPost, userGain, wordsEdited). */
export const YtEdit = z.looseObject({
  start: z.number().optional(), end: z.number().optional(), userTrim: z.boolean().optional(),
  title: z.string().optional(), userTitle: z.boolean().optional(),
  postText: z.string().optional(), userPost: z.boolean().optional(),
  gain: z.number().optional(), userGain: z.boolean().optional(),
  wordsEdited: z.boolean().optional(), words: z.array(Word).optional(), words_edit: z.array(Word).optional(),
  noCaptions: z.boolean().optional(), noWatermark: z.boolean().optional(),
})
export type YtEdit = z.infer<typeof YtEdit>
export const Clip = z.looseObject({
  id: z.number(), pid: z.string(), start: z.number(), end: z.number(),
  kind: z.string().default('hype'), state: z.enum(['todo', 'kept', 'skipped']).catch('todo'),
  title: z.string().default(''), titles: z.array(z.string()).default([]),
  description: z.string().optional(), hashtags: z.array(z.string()).optional(), emoji: z.string().default(''), post: z.string().default(''),
  reason: z.string().default(''), quality: z.number().default(0), vibe: z.string().default(''),
  parts: z.record(z.string(), z.number()).nullish(),
  thumb: z.string().default(''), vod: z.string().default(''), listened: z.boolean().default(false),
  manual: z.boolean().optional(), held: z.string().default(''),
  userTrim: z.boolean().optional(), userTitle: z.boolean().optional(), userPost: z.boolean().optional(),
  postText: z.string().default(''), gain: z.number().default(0), wordsEdited: z.boolean().optional(),
  words: z.array(Word).default([]), words_edit: z.array(Word).optional(), wordsOrig: z.array(Word).optional(),
  fps: z.number().default(30), orig: z.tuple([z.number(), z.number()]).optional(),
  title_a: z.string().optional(), title_b: z.string().optional(), title_b_named: z.boolean().optional(),
  abs_start: z.number().optional(),            // a live moment: where it starts in the stream
  /** a saved live stream's clip that was found while it was live: the moment's number in that session (5.17.0) */
  live_moment: z.number().optional(),
  safety: z.looseObject({ enabled: z.boolean().optional(), status: z.string().optional(), level: z.string().optional(),
    flags: z.array(Flag).default([]), open: z.number().default(0) }).optional(),
  check: z.looseObject({ excluded: z.boolean().default(false), fixes: z.array(z.unknown()).default([]) }).optional(),
  auto_log: z.array(AutoEntry).optional(),
  yt: YtEdit.optional().catch(undefined),
  /** Moments › No captions / No watermark (5.6): this clip without them */
  noCaptions: z.boolean().optional(), noWatermark: z.boolean().optional(),
  /** Moments › Open with the payoff: a second or two of its reaction first. Off unless you turned it on */
  payoff: z.boolean().optional(),
  /** 6.28.0: the sounds you placed or changed on it; none: the ones Clip Radar finds */
  sfx: z.array(Cue).nullish().catch(undefined),
})
export type Clip = z.infer<typeof Clip>

/** GET /api/title-emotes (6.26.0): 7TV emotes for a title, the streamer's own channel's first. */
export const TitleEmotes = z.looseObject({ items: z.array(z.looseObject({ name: z.string(), id: z.string(), from: z.string().default('7tv'),
  animated: z.boolean().default(false) })).default([]),
  error: z.string().default('') })
export type TitleEmotes = z.infer<typeof TitleEmotes>

/** Deep scan (the whole stream transcribed for quiet gems): where it's at. */
export const DeepStatus = z.looseObject({ state: z.string().default('none'), progress: z.number().default(0), step: z.string().default(''),
  error: z.string().default(''), gems: z.number().default(0), can: z.boolean().default(false),
  // 5.21.0: seconds left while it runs, how long it would take before it starts, and no progress for 5 minutes
  eta: z.number().nullish(), estimate: z.number().nullish(), stalled: z.boolean().default(false),
  /** 5.24.0: Stop pressed, still stopping */
  cancelling: z.boolean().default(false) })
export type DeepStatus = z.infer<typeof DeepStatus>

export const Project = z.looseObject({
  pid: z.string(), title: z.string().default(''), duration: z.number().default(0), vod: z.string().default(''),
  has_chat: z.boolean().default(false), chat_count: z.number().default(0),
  chat_stats: z.looseObject({ chatters: z.number().default(0) }).default({ chatters: 0 }),
  estimate: z.looseObject({ strong: z.number().nullish(), good: z.number().nullish() }).default({}),
  clips: z.array(Clip).default([]), gems: z.array(Clip).default([]),
  restored: z.boolean().default(false), pick_note: z.string().default(''),
  review: z.looseObject({ kept: z.number().default(0), skipped: z.number().default(0), todo: z.number().default(0) }).default({ kept: 0, skipped: 0, todo: 0 }),
  detect_text: z.string().default(''),
  origin: z.looseObject({ link: z.string().optional(), platform: z.string().optional(), label: z.string().optional(),
    uploader: z.string().optional(), uploaded: z.string().optional(), url: z.string().optional() }).default({}),
  curve: z.array(z.number()).default([]),
  deep: DeepStatus.optional(),
  streamer_name: z.string().default(''),
  learning: z.looseObject({ active: z.boolean().default(false), decisions: z.number().default(0), using: z.string().default(''),
    trim: z.looseObject({ n: z.number().default(0), start: z.number().default(0), end: z.number().default(0) }).nullish() }).default({ active: false, decisions: 0, using: '' }),
  settings: z.looseObject({ count: z.number().default(0), length: z.number().default(0), chat_weight: z.number().default(60) }).optional(),
  detect: z.looseObject({ preset: z.string().default('any'), sensitivity: z.string().default('normal'),
    min_len: z.number().nullish(), max_len: z.number().nullish() }).default({ preset: 'any', sensitivity: 'normal' }),
  presets: z.array(z.looseObject({ key: z.string(), label: z.string().default(''), hint: z.string().default(''),
    chat: z.number().default(60), min: z.number().default(15), max: z.number().default(60) })).default([]),
  emotes_known: z.number().default(0),
})
export type Project = z.infer<typeof Project>

export const ClipsUpdate = z.looseObject({ clips: z.array(Clip).default([]), gems: z.array(Clip).default([]), listening: z.boolean().default(false),
  deep: DeepStatus.optional() })
/** A live session as Review shows it (/api/live/<id>): its state, the stream's hype so far, the moments clipped. */
export const LiveView = z.looseObject({
  id: z.string(), channel: z.string().default(''), title: z.string().default(''), status: z.string().default('starting'),
  trouble: z.looseObject({ kind: z.string().default(''), text: z.string().default('') }).optional(),
  error: z.string().nullish(), recorded: z.number().default(0), curve: z.array(z.number()).default([]),
  chat_per_min: z.number().default(0), chat_connected: z.boolean().default(false), chat_state: z.string().default(''),
  chat_delay: z.number().default(0), delay_auto: z.boolean().default(false), delay_sure: z.boolean().default(false),
  in_ad: z.boolean().default(false), ads_skipped: z.number().default(0), frequency: z.string().default('normal'),
  min_quality: z.number().default(0), listening: z.boolean().default(false),
  // ready_at (5.39.0): the server's clock time the moment's clip should be in the list, null until there's timing to go by
  forming: z.array(z.looseObject({ at: z.number(), quality: z.number().default(0), ready_at: z.number().nullish() })).default([]),
  latency: z.record(z.string(), z.number()).default({}),
  skipped: z.record(z.string(), z.number()).default({}),
  // 5.39.0: seconds from something happening on stream to Clip Radar reading it (null: not reading right now); the server's clock
  behind: z.number().nullish(), now: z.number().default(0),
  clips: z.array(Clip).default([]),
  next: z.string().default(''),                // Keep watching: the channel's next stream, once this one ended
  // Save the whole stream: off | keeping | stopped (disk nearly full, kept up to `upto` s) | saving | saved | failed
  vod: z.looseObject({ state: z.string().default('off'), upto: z.number().nullish(), path: z.string().default(''),
    title: z.string().default(''), note: z.string().default('') }).default({ state: 'off', path: '', title: '', note: '' }),
  // Recognise songs while recording (5.8): songs named so far, stretches still being recognised
  songs: z.looseObject({ on: z.boolean().default(false), named: z.number().default(0), pending: z.number().default(0) })
    .default({ on: false, named: 0, pending: 0 }),
})
export type LiveView = z.infer<typeof LiveView>
/** Detection settings › Try: what other settings would suggest, next to the list you have. */
export const Compared = z.looseObject({ count: z.number().default(0), same: z.number().default(0), added: z.number().default(0),
  dropped: z.number().default(0), text: z.string().default(''),
  top: z.array(z.looseObject({ start: z.number(), end: z.number(), quality: z.number().default(0), reason: z.string().default('') })).default([]) })
/** /api/streamer: the name title B uses, and the titles written again with it. */
export const StreamerSet = z.looseObject({ name: z.string().default(''),
  clips: z.array(z.looseObject({ id: z.number(), title: z.string().nullish(), title_a: z.string().nullish(), title_b: z.string().nullish(),
    title_b_named: z.boolean().nullish(), titles: z.array(z.string()).nullish(), description: z.string().nullish(),
    hashtags: z.array(z.string()).nullish(), post: z.string().nullish() })).default([]) })

export const PreviewCopy = z.looseObject({ ready: z.boolean().default(false), job: z.string().optional() })

/** What the editing timeline draws for a stretch of the video (/api/strip): loudness, laughter etc., chat. */
export const Strip = z.looseObject({
  a: z.number(), b: z.number(), hz: z.number().default(10), start: z.number().default(0),
  wave: z.array(z.number()).default([]), events: z.record(z.string(), z.array(z.number())).default({}),
  chat: z.array(z.number()).default([]),
  /** how much each second sounded like music in Export VOD's copyright scan (0..1), from `start` */
  music: z.array(z.number()).default([]),
})
export type Strip = z.infer<typeof Strip>

/** Layout › Follow the face: where the crop's centre is over the clip ([seconds in, share of width]). */
export const TrackPath = z.looseObject({
  path: z.array(z.tuple([z.number(), z.number()])).default([]), face_y: z.number().nullish(), face_h: z.number().nullish(),
  reason: z.string().default(''), coverage: z.number().default(0),
})

/** Review's live preview (/api/preview/extras): punch-in beats, seconds into the clip, and the face the render follows. */
export const PreviewExtras = z.looseObject({
  punch: z.string().default('off'), punch_at: z.array(z.number()).default([]),
  face_y: z.number().nullish(), face_h: z.number().nullish(), followed: z.boolean().default(false),
})

/** Moments › Open with the payoff (/api/payoff, payoff.py): what the clip opens with and where it then ends, or why it can't. */
export const Payoff = z.looseObject({ teaser: z.object({ a: z.number(), b: z.number(), end: z.number() }).nullable(), why: z.string().default('') })
export type Payoff = z.infer<typeof Payoff>

/** Layout › Facecam › Follow by itself (6.16.0, /api/framing/cams): the boxes from each second they change at, whose
 *  face each is around, and where it came from (auto, learned, yours, fixed, added:<n>). */
export const CamSeg = z.looseObject({
  t: z.number(), rects: z.array(z.array(z.number()).length(4)).default([]),
  faces: z.array(z.array(z.number()).nullable()).default([]), src: z.array(z.string()).default([]),
  // 6.41.0: how each box glides after its face, [second, x, y] of its left top corner (framecams.glide); [] for one that's still
  moves: z.array(z.array(z.array(z.number()).length(3))).optional(),
})
export type CamSeg = z.infer<typeof CamSeg>
export const CamsView = z.looseObject({
  cams: z.array(CamSeg).default([]), reason: z.string().default(''), available: z.boolean().default(true),
  fixes: z.looseObject({ boxes: z.number().default(0), follow: z.array(z.looseObject({ t: z.number(), x: z.number(), y: z.number() })).default([]) })
    .default({ boxes: 0, follow: [] }),
})
/** /api/framing/fix: a correction, kept with the video and learned from. */
export const FramingFixed = z.looseObject({ ok: z.boolean().default(true) })
/** /api/framing/faces: everyone in the picture at a moment, [centre x, centre y, width, height]. */
export const FacesAt = z.looseObject({ faces: z.array(z.array(z.number()).length(4)).default([]) })

/** Layout › Auto-frame (/api/framing/<project>): the layout that fits, or why there's nothing to suggest. */
export const FramingSuggest = z.looseObject({
  layout: z.string().default(''), cam: z.array(z.number()).length(4).optional(), track: z.string().optional(),
  reason: z.string().default(''), confidence: z.number().default(1),
  /** asked with the layout you're on: the options to change for it, and what Auto-frame did */
  set: z.record(z.string(), z.unknown()).default({}), note: z.string().optional(),
})

/** /api/check: the content check's answer for the clips it looked at. */
export const Rechecked = z.looseObject({
  clips: z.array(z.looseObject({ id: z.number(), safety: Clip.shape.safety, check: Clip.shape.check, state: z.string().optional() })).default([]),
  /** Mute all / Bleep all: how many flags were fixed */
  fixed: z.number().default(0),
})
/** /api/clip_restore: the clip back, after Remove's Undo. */
export const Restored = z.looseObject({ clip: Clip.optional() })

/** Export VOD (/api/vodexport): the videos that can be exported, each one's copyright (music) scan and flagged words,
 *  the jobs on it, and the videos on this PC that could be opened. */
/** the song a music stretch was recognised as (5.3): url is its recording on YouTube, "" when only the name is known */
export const FoundSong = z.object({ title: z.string(), artist: z.string().default(''), url: z.string().default('') })
export type FoundSong = z.infer<typeof FoundSong>
export const MusicSpan = z.looseObject({
  start: z.number(), end: z.number(), confidence: z.number().default(0),
  /** the part of the stretch where someone is talking, 0..1 */
  speech: z.number().default(0),
  /** what it starts as: voice (remove the music, keep voices), mute (silence it all), keep */
  suggest: z.enum(['voice', 'mute', 'keep']).catch('mute'),
  song: FoundSong.nullish().catch(null),
})
export type MusicSpan = z.infer<typeof MusicSpan>
export const VodFlag = z.looseObject({
  id: z.string(), start: z.number(), end: z.number(), text: z.string().default(''), label: z.string().default(''),
  cat: z.string().default(''), context: z.string().default(''), on: z.boolean().default(false),
})
export type VodFlag = z.infer<typeof VodFlag>
/** stalled (5.23.1): a job that says how far it's got (Suggest segments) hasn't moved for 5 minutes */
const VodJob = Job.extend({ warning: z.string().default(''), stalled: z.boolean().default(false) }).nullable().optional()
/** 6.39.0 (thumbnail.py): a frame for a thumbnail. words: what to write on it; face and cam: shares of the frame ([x1, y1, x2, y2]
 *  and [x, y, w, h]); round: which press of Make 6 found it (0: the moment you chose) */
export const ThumbFrame = z.looseObject({
  id: z.string(), t: z.number(), title: z.string().default(''), words: z.string().default(''),
  face: z.array(z.number()).length(4).nullable().default(null),
  /** another person in the same frame, for the Call look (6.42.0) */
  face2: z.array(z.number()).length(4).nullable().default(null), cam: z.array(z.number()).length(4).nullable().default(null), round: z.number().default(0),
  /** the streamer cut out of it: which part of the frame the cut-out is, and whether that part's sides cut them off */
  person: z.object({ box: z.array(z.number()).length(4), left: z.boolean(), right: z.boolean() }).nullish(),
})
export type ThumbFrame = z.infer<typeof ThumbFrame>
/** file: the thumbnail the upload takes ('' for none); design: how it was made */
export const VodThumb = z.looseObject({
  round: z.number().default(0), frames: z.array(ThumbFrame).default([]), file: z.string().default(''), note: z.string().default(''),
  /** a compilation: its frames are of several streams */
  mixed: z.boolean().default(false),
  design: z.record(z.string(), z.unknown()).nullish(),
})
/** GET /api/thumbnail (6.40.0): the thumbnail of an exported segment or a compilation. short: YouTube takes none for it */
export const FileThumb = z.looseObject({ id: z.string(), title: z.string().default(''), exists: z.boolean().default(true), short: z.boolean().default(false),
  thumb: VodThumb.nullish(), job: VodJob })
export type FileThumb = z.infer<typeof FileThumb>
export const VodExportVideo = z.looseObject({
  thumb: VodThumb.nullish(),
  thumb_job: VodJob,
  pid: z.string(),
  /** 5.41.0: the YouTube title and description it starts with, from Settings › YouTube */
  yt_text: z.object({ title: z.string(), description: z.string() }).nullish(),
  /** 6.8.0: chapters for the YouTube description from this video's Segments edit, or why there are none */
  chapters: z.looseObject({ edit: z.string().default(''), text: z.string().default(''), why: z.string().default('') }).nullish(),
  /** Suggest segments: the video split into its activities, each part as long as the activity goes on (5.22.0)
   *  edge: why a part starts there (screen, topic, pause, game, kind, mine); named: the name of yours it was given;
   *  kind (5.25.0): what the streamer does in it (talk, game, react, tiktok, quiet, ...) */
  found: z.object({ at: z.number().default(0), heard: z.string().default('all'), picture: z.boolean().default(false),
    parts: z.array(z.object({ start: z.number(), end: z.number(), name: z.string().default(''), score: z.number().default(0),
      talk: z.number().default(0), quiet: z.boolean().default(false), why: z.string().default(''), on: z.boolean().default(true),
      edge: z.string().default(''), named: z.string().default(''), kind: z.string().default('') })).default([]) }).nullish(),
  found_job: VodJob,
  /** the music as you last left it on the screen (5.0): moved edges, what to do, the stretches you marked */
  music: z.object({ at: z.number().default(0), songs: z.array(z.object({ start: z.number(), end: z.number(),
    act: z.enum(['voice', 'mute', 'keep']).catch('mute'), mine: z.boolean().default(false),
    song: z.string().default(''), found: FoundSong.nullish().catch(null) })).default([]) }).nullish(),
  title: z.string().default(''),
  duration: z.number().default(0),
  exists: z.boolean().default(true),
  has_audio: z.boolean().default(true),
  has_yt_words: z.boolean().default(false),
  width: z.number().default(0),
  height: z.number().default(0),
  copyable: z.boolean().default(false),
  light: z.boolean().default(false),
  /** 6.13.0: exported on its own, in the place of its recording (that recording's pid, '' otherwise); marked: the YouTube
   *  watermark is on it already; original: a recording still listed though its export was made */
  cleaned: z.string().default(''), marked: z.boolean().default(false), original: z.boolean().default(false),
  scan: z.looseObject({ spans: z.array(MusicSpan).default([]), at: z.number().default(0), how: z.string().default(''),
    /** when the songs were recognised (0: not yet), and whether recognition is installed */
    named: z.number().default(0), recognise: z.boolean().default(false),
    /** when Look for songs everywhere last ran (5.7) */
    everywhere: z.number().default(0) }).nullable().optional(),
  scan_job: VodJob,
  flags: z.looseObject({ flags: z.array(VodFlag).default([]), at: z.number().default(0), stale: z.boolean().default(false) }).nullable().optional(),
  words_job: VodJob,
  hear_job: VodJob,
  preview_job: VodJob,
  export_job: VodJob,
  exported: z.boolean().default(false),
  export_name: z.string().default(''),
  export_duration: z.number().default(0),
  trim_job: VodJob,
  youtube: z.looseObject({ state: z.string().default(''), error: z.string().default(''), language: z.string().optional(),
    left: z.string().optional(), thumbnail: z.string().optional() }).nullable().optional(),
  youtube_job: VodJob,
  /** 5.18.0: exported on its own once the live stream was saved (Export when saved) */
  auto: z.looseObject({ id: z.string(), state: z.string().default(''), step: z.string().default(''), note: z.string().default(''),
    out: z.string().default(''),
    /** 5.33.0: exported, and Then suggest segments still to do (or doing); how many it suggested */
    exported: z.boolean().default(false), parts: z.number().nullable().default(null) }).nullable().optional(),
})
export type VodExportVideo = z.infer<typeof VodExportVideo>
export const VodLibraryItem = z.looseObject({
  pid: z.string(), title: z.string().default(''), duration: z.number().default(0), where: z.string().default('downloaded'),
  original: z.boolean().default(false),
})
export const VodExport = z.looseObject({
  videos: z.array(VodExportVideo).default([]),
  library: z.array(VodLibraryItem).default([]),
  music_model: z.boolean().default(false),
  voice_model: z.boolean().default(false),
  voice_model_mb: z.number().default(64),
  whisper: z.boolean().default(false),
  browser: z.boolean().default(false),
  /** 5.19.0: the YouTube watermark goes on Export VOD and Segments exports */
  watermark: z.boolean().default(false),
  censor: z.string().default('off'),
  censor_categories: z.array(z.string()).default([]),
  /** 5.22.0: what Suggest segments learned from your segments (seglearn.py) */
  seglearn: z.looseObject({ enabled: z.boolean().default(true), segments: z.number().default(0), waiting: z.number().default(0),
    names: z.array(z.string()).default([]) }).default({ enabled: true, segments: 0, waiting: 0, names: [] }),
})
export const SegLearn = VodExport.shape.seglearn
export const VodOpened = z.looseObject({ pid: z.string() })
export const VodYoutube = z.looseObject({ job: z.string().optional(), /** 6.63.0: the last upload stopped after Publish was pressed: asked first */ maybe_out: z.boolean().optional(), opened: z.boolean().optional(), thumbnail: z.string().optional() })
export type VodExport = z.infer<typeof VodExport>

/** Segments (segments.py): parts of one video, edited together and exported as one video. */
export const SegLine = z.looseObject({ start: z.number(), end: z.number(), text: z.string().default('') })
export const SegSegment = z.looseObject({
  id: z.string(),
  name: z.string().default(''),
  start: z.number(),
  end: z.number(),
  cuts: z.array(z.array(z.number())).default([]),
  gain_db: z.number().default(0),
  on: z.boolean().default(true),
  lines: z.array(SegLine).nullable().default(null),
})
export const SegEdit = z.looseObject({
  id: z.string(),
  name: z.string().default(''),
  pid: z.string(),
  title: z.string().default(''),
  duration: z.number().default(0),
  segments: z.array(SegSegment).default([]),
  ver: z.number().default(0),
  length: z.number().default(0),
  open: z.boolean().default(false),
  exists: z.boolean().default(true),
  export_job: VodJob,
  hear_job: VodJob,
  /** 6.7.2: the day the stream started (12∕14∕2026), '' when it isn't known; whether the file names get it */
  date: z.string().default(''),
  add_date: z.boolean().default(false),
  /** 6.8.0: Upload all to YouTube, its job and where each exported segment is */
  upload_job: VodJob,
  upload_all: z.array(z.looseObject({ path: z.string(), name: z.string().default(''),
    state: z.enum(['waiting', 'uploading', 'ready', 'published', 'failed', 'skipped']).catch('waiting'),
    error: z.string().default(''), left: z.string().default(''), thumbnail: z.string().default(''), took: z.number().default(0) })).default([]),
})
export type SegEdit = z.infer<typeof SegEdit>
export const Segments = z.looseObject({ edits: z.array(SegEdit).default([]), max: z.number().default(1800),
  /** 5.45.0: the YouTube watermark goes on these exports (so Original doesn't copy the picture) */
  watermark: z.boolean().default(false),
  /** 5.1.3: each exported segment file sent to YouTube, and whether Clip Radar can upload for you */
  youtube: z.record(z.string(), z.looseObject({ auto: z.string().optional(), took: z.number().optional(), error: z.string().optional(), left: z.string().optional(),
    url: z.string().optional(), thumbnail: z.string().optional() })).default({}),
  uploads: z.looseObject({ youtube: z.boolean().default(false), publish: z.boolean().default(false) }).optional() })
export type Segments = z.infer<typeof Segments>
export const SegAdded = z.looseObject({ id: z.string(), name: z.string().default(''), segment: z.string().optional(), ver: z.number().optional(), created: z.boolean().optional() })
export type SegAdded = z.infer<typeof SegAdded>
export const SegSaved = z.looseObject({ ver: z.number() })
/** Export VOD › Clear list and Segments › Clear list (5.8.7): how many went, and how many stayed (something running). */
export const VodCleared = z.looseObject({ closed: z.number().default(0), busy: z.number().default(0) })
export const SegCleared = z.looseObject({ removed: z.number().default(0), busy: z.number().default(0) })

/** 6.9.0 (Phase 4): GET /api/streamers, every streamer Clip Radar knows of */
export const StreamerRow = z.looseObject({
  name: z.string(), display: z.string().default(''), status: z.string().default(''), status_word: z.string().default(''),
  moments: z.number().default(0), kept: z.number().default(0), streams: z.number().default(0), posts: z.number().default(0),
  long_posts: z.number().default(0), median_pct: z.number().nullish(), pct_n: z.number().default(0),
  median_views: z.number().nullish(), target: z.boolean().default(false),
  /** 6.11.0: the names merged into this streamer, as written (a YouTube handle keeps its @) */
  merged: z.array(z.string()).default([]),
})
export type StreamerRow = z.infer<typeof StreamerRow>
/** 6.11.0: "Possibly the same streamer": names (the one to keep first) and their display names, in the same order */
export const SameStreamer = z.looseObject({ names: z.array(z.string()), keep: z.string().default(''),
  why: z.string().default('name'), display: z.array(z.string()).default([]) })
export type SameStreamer = z.infer<typeof SameStreamer>
export const StreamerList = z.looseObject({ rows: z.array(StreamerRow).default([]), same: z.array(SameStreamer).default([]),
  ledger: z.string().default('') })
export type StreamerList = z.infer<typeof StreamerList>

export const VodViews = z.looseObject({ avg: z.number().nullish(), n: z.number().nullish(), at: z.number().nullish(),
  asked: z.number().nullish(), error: z.string().default(''), twitch: z.string().default(''),
  asking: z.boolean().optional() })
export type VodViews = z.infer<typeof VodViews>

/** GET /api/streamers/page?name= (streamers.page) */
export const StreamerPage = z.looseObject({
  name: z.string(), display: z.string().default(''), status: z.string().default(''), status_word: z.string().default(''),
  notes: z.string().default(''), collaborators: z.string().default(''), others: z.string().default(''),
  channels: z.array(z.looseObject({ platform: z.string(), channel: z.string().default(''), source: z.string().default(''),
    target: z.boolean().default(false), on: z.boolean().default(false) })).default([]),
  games: z.array(z.looseObject({ game: z.string(), moments: z.number(), streams: z.number() })).default([]),
  moments: z.looseObject({ found: z.number().default(0), kept: z.number().default(0), streams: z.number().default(0),
    posted: z.number().default(0) }),
  first: z.number().nullish(), last: z.number().nullish(),
  stats: z.looseObject({
    posts: z.number().default(0), made_here: z.number().default(0), matched: z.number().default(0),
    median_pct: z.number().nullish(), pct_n: z.number().default(0), median_views: z.number().nullish(),
    views_n: z.number().default(0),
    long: z.looseObject({ posts: z.number().default(0), median_views: z.number().nullish() }).default({ posts: 0 }),
    takedowns: z.looseObject({ removed: z.number().default(0), restricted: z.number().default(0) }).default({ removed: 0, restricted: 0 }),
  }),
  learned: Explain.nullish(),
  log: z.array(z.looseObject({ id: z.number(), note: z.string(), at: z.number(), from: z.string().default('') })).default([]),
  twitch: z.string().default(''), vod_views: VodViews.nullish(),
  /** 6.11.0: the names merged into this streamer, each with what you'd filled in for it (it comes back with Split).
   *  into: the streamer it was merged into (this one, or a name merged into it) */
  merged: z.array(z.looseObject({ name: z.string(), display: z.string().default(''), at: z.number().nullish(),
    into: z.string().default(''), status: z.string().default(''), status_word: z.string().default(''),
    notes: z.string().default(''), collaborators: z.string().default(''), others: z.string().default('') })).default([]),
  statuses: z.array(z.looseObject({ value: z.string(), label: z.string() })).default([]),
})
export type StreamerPage = z.infer<typeof StreamerPage>
export const Forgot = z.looseObject({ log: z.number().default(0), moments: z.number().default(0),
  posts: z.number().default(0), streams: z.number().default(0), versions: z.number().default(0), readings: z.number().default(0) })

// ---------------------------------------------------------------- 6.11.0 (Phase 5): History

export const HistoryFilters = z.looseObject({
  q: z.string().default(''), stages: z.array(z.string()).default([]), streamer: z.string().default(''),
  game: z.string().default(''), account: z.string().default(''), label: z.string().default(''),
  since: z.string().default(''), until: z.string().default(''), sort: z.string().default('new'),
  special: z.string().default(''),
})
export type HistoryFilters = z.infer<typeof HistoryFilters>

export const HistoryQuestion = z.looseObject({
  id: z.string(), name: z.string(), filters: HistoryFilters, built_in: z.boolean().default(false),
  pinned: z.boolean().default(true), tip: z.string().default(''),
})
export type HistoryQuestion = z.infer<typeof HistoryQuestion>
export const HistoryQuestions = z.looseObject({ questions: z.array(HistoryQuestion).default([]) })

/** GET /api/history/facets (history.facets) */
export const HistoryFacets = z.looseObject({
  ledger: z.string().default(''), moments: z.number().default(0), status: z.string().default(''), to_confirm: z.number().default(0),
  streamers: z.array(z.looseObject({ name: z.string(), moments: z.number() })).default([]),
  games: z.array(z.looseObject({ game: z.string(), moments: z.number() })).default([]),
  accounts: z.array(z.looseObject({ key: z.string(), platform: z.string(), account: z.string(), name: z.string().default(''),
    posts: z.number() })).default([]),
  labels: z.array(z.looseObject({ label: z.string(), moments: z.number(), auto: z.boolean().default(false) })).default([]),
  auto_labels: z.array(z.string()).default([]),
  coverage: z.looseObject({ posts: z.number().default(0), moment: z.number().default(0), streamer_only: z.number().default(0),
    none: z.number().default(0), with_suggestions: z.number().default(0) })
    .default({ posts: 0, moment: 0, streamer_only: 0, none: 0, with_suggestions: 0 }),
  questions: z.array(HistoryQuestion).default([]),
})
export type HistoryFacets = z.infer<typeof HistoryFacets>

export const HistoryLabel = z.looseObject({ label: z.string(), by: z.string().default('auto') })
export type HistoryLabel = z.infer<typeof HistoryLabel>
export const HistoryLabels = z.looseObject({ labels: z.array(HistoryLabel).default([]) })

export const HistoryPost = z.looseObject({
  post_id: z.string(), platform: z.string().default(''), account: z.string().default(''), posted_at: z.number().nullish(),
  url: z.string().default(''), gone: z.boolean().default(false), views: z.number().nullish(), pct: z.number().nullish(),
})
export type HistoryPost = z.infer<typeof HistoryPost>

export const HistoryRow = z.looseObject({
  moment_id: z.number(), title: z.string().default(''), reason: z.string().default(''),
  start: z.number().nullish(), end: z.number().nullish(), peak: z.number().nullish(),
  stage: z.string().default('found'), game: z.string().default(''), streamer: z.string().default(''),
  labels: z.array(HistoryLabel).default([]), skip_why: z.string().default(''), found_by: z.string().default(''),
  best: z.looseObject({ by: z.string().default('score'), pct: z.number().nullish(), views: z.number().nullish(),
    score: z.number().nullish(), post_id: z.string().optional() }),
  versions: z.array(z.looseObject({ version_id: z.string(), platform: z.string().default(''), rendered_at: z.number().nullish(),
    file: z.string().default(''), title: z.string().default(''), length: z.number().nullish() })).default([]),
  posts: z.array(HistoryPost).default([]),
  stream: z.looseObject({ title: z.string().default(''), platform: z.string().default(''), source: z.string().default(''),
    duration: z.number().nullish(), started_at: z.number().nullish(), file: z.string().default(''), kind: z.string().default('') }),
  when: z.number().nullish(), link: z.string().default(''),
})
export type HistoryRow = z.infer<typeof HistoryRow>

/** GET /api/history/callbacks (callbacks.py, 6.15.0): a running joke in a moment, and where else it was said */
export const Callback = z.looseObject({ phrase: z.string(), count: z.number().default(1),
  moments: z.array(z.looseObject({ moment_id: z.number(), title: z.string().default(''), when: z.number().nullish(),
    start: z.number().nullish(), link: z.string().default('') })).default([]) })
export type Callback = z.infer<typeof Callback>
export const MomentCallbacks = z.looseObject({ links: z.array(Callback).default([]) })
/** ... for Review's open video, by "<kind>:<clip id>" */
export const Callbacks = z.record(z.string(), z.array(Callback))
export type Callbacks = z.infer<typeof Callbacks>
/** GET /api/history/running?streamer= */
export const RunningJokes = z.looseObject({ streams: z.number().default(0), phrases: z.array(z.looseObject({
  phrase: z.string(), streams: z.number(), moments: z.number(), first: z.number().nullish(), last: z.number().nullish() })).default([]) })
export type RunningJokes = z.infer<typeof RunningJokes>
/** GET /api/history/missed (missed.summary) */
export const MissedMoments = z.looseObject({ streams: z.number().default(0), clipped: z.number().default(0), found: z.number().default(0),
  added: z.number().default(0), missed: z.array(z.looseObject({
    start: z.number(), end: z.number(), title: z.string().default(''), views: z.number().default(0), clips: z.number().default(0),
    added: z.boolean().default(false), streamer: z.string().default(''), stream: z.string().default(''), when: z.number().nullish(),
    why: z.string().default(''), link: z.string().default('') })).default([]) })
export type MissedMoments = z.infer<typeof MissedMoments>
/** 6.76.0: GET /api/search (streamsearch.py). A line's text: the words found are every second piece. */
export const SearchLine = z.looseObject({ id: z.number(), t: z.number(), where: z.enum(['said', 'chat']), text: z.array(z.string()), link: z.string().default('') })
export type SearchLine = z.infer<typeof SearchLine>
export const SearchStream = z.looseObject({ id: z.number(), streamer: z.string().default(''), title: z.string().default(''), started: z.number().default(0),
  length: z.number().default(0), heard: z.number().default(0), video: z.boolean().default(false), lines: z.array(SearchLine),
  /** the row to go on after, for what was said and for chat */
  more: z.record(z.string(), z.number().nullable()).default({}) })
export type SearchStream = z.infer<typeof SearchStream>
export const SearchPage = z.looseObject({ streams: z.array(SearchStream).default([]), cursor: z.string().default(''), back_to: z.number().nullish() })
export type SearchPage = z.infer<typeof SearchPage>
export const SearchLines = z.looseObject({ lines: z.array(SearchLine).default([]), more: z.number().nullish().transform(v => v ?? null) })
/** GET /api/search/status. rate: seconds of stream heard in a second on this PC */
export const SearchStatus = z.looseObject({ state: z.enum(['filling', 'ready']).catch('ready'), done: z.number().default(0), total: z.number().default(0),
  streams: z.number().default(0), partly: z.number().default(0), rate: z.number().default(0) })
/** POST /api/compilation/plan (compilation.plan) */
export const CompilationPlan = z.looseObject({
  clips: z.array(z.looseObject({ moment_id: z.number(), title: z.string().default(''), length: z.number().default(0),
    /** for a horizontal video: its backup, one made from its stream, a wide render with its edits, or on a blurred background */
    how: z.enum(['', 'wide', 'remake', 'edited', 'blur']).catch('').default(''),
    /** 6.61.0: the compilations it's in already, newest first */
    used: z.array(z.string()).default([]) })).default([]),
  /** 6.61.0: clips that are in more than once, each with the title of the earlier one */
  twice: z.array(z.looseObject({ moment_id: z.number(), title: z.string(), with: z.string() })).default([]),
  missing: z.array(z.string()).default([]), missing_ids: z.array(z.number()).default([]),
  /** 6.76.0: the missing ones whose render is waiting or being made */
  rendering_ids: z.array(z.number()).default([]),
  /** 6.38.0: the shape Auto picks ("" when it's the shape most clips have), and the censoring used when none is picked */
  shape: z.string().default(''), censor: z.enum(['mute', 'bleep', 'off']).catch('mute').default('mute') })
export type CompilationPlan = z.infer<typeof CompilationPlan>
/** GET /api/compilation/clips (compilation.clips, 6.24.0): rendered clips that are on this PC */
export const CompilationClip = z.looseObject({ moment_id: z.number(), title: z.string().default(''), streamer: z.string().default(''),
  score: z.number().nullish(), when: z.number().default(0), length: z.number().default(0), used: z.array(z.string()).default([]) })
export type CompilationClip = z.infer<typeof CompilationClip>
export const CompilationClips = z.looseObject({ clips: z.array(CompilationClip).default([]), total: z.number().default(0),
  streamers: z.array(z.looseObject({ name: z.string(), clips: z.number() })).default([]), months: z.array(z.looseObject({ month: z.string(), clips: z.number() })).default([]), any: z.boolean().default(false), ledger: z.string().default('') })
export type CompilationClips = z.infer<typeof CompilationClips>
/** GET /api/compilation/last_month?streamer= (compilation.last_month, 6.61.0) */
export const LastMonth = z.looseObject({ month: z.string(), name: z.string(), moments: z.array(z.number()) })
/** POST /api/compilation/chapters (ytclips.check_chapters): the description without chapters YouTube wouldn't take, and why */
export const ChapterCheck = z.looseObject({ description: z.string(), count: z.number(), why: z.string() })
export type ChapterCheck = z.infer<typeof ChapterCheck>
/** POST /api/segments/chapters: chapters for an exported segment, or why there are none */
export const SegChapters = z.looseObject({ text: z.string(), why: z.string() })
/** GET /api/compilation (compilation.state): the ones made, and the job making one now */
export const MadeCompilation = z.looseObject({ name: z.string(), bytes: z.number().default(0), at: z.number().default(0), duration: z.number().default(0),
  shape: z.string().default(''), clips: z.number().default(0), moments: z.array(z.number()).default([]),
  /** 6.61.0: why it has no chapters, and whether it's Best of last month's, whose thumbnail is made by itself */
  chapters: z.looseObject({ why: z.string().default('') }).optional(), best: z.boolean().default(false),
  /** 6.37.0: what the upload buttons work on, as an Exports clip */
  upload: QueueItem.optional() })
export type MadeCompilation = z.infer<typeof MadeCompilation>
/** 6.77.0: the reminder (compilation.reminder). day: 0 (Monday) to 6, or 1 to 28 with 0 for the month's last day; moments: the clips for the one that's due */
export const Reminder = z.looseObject({ every: z.enum(['', 'week', 'month']).catch(''), day: z.number(), next: z.number(), due: z.number(), last: z.number(),
  moments: z.array(z.number()) })
export type Reminder = z.infer<typeof Reminder>
export const Compilations = z.looseObject({ made: z.array(MadeCompilation).default([]), job: z.string().default(''),
  reminder: Reminder.default({ every: '', day: 0, next: 0, due: 0, last: 0, moments: [] }),
  uploads: Queue.shape.uploads })
export type Compilations = z.infer<typeof Compilations>

/** GET /api/history (history.query) */
export const HistoryPage = z.looseObject({
  ledger: z.string().default(''), total: z.number().default(0), offset: z.number().default(0),
  stages: z.record(z.string(), z.number()).default({}), rows: z.array(HistoryRow).default([]),
})
export type HistoryPage = z.infer<typeof HistoryPage>

export const HistorySplit = z.looseObject({
  kind: z.string(), title: z.string(),
  groups: z.array(z.looseObject({ name: z.string(), posts: z.number(), median: z.number(), differs: z.string().default('') })).default([]),
  few: z.array(z.looseObject({ name: z.string(), posts: z.number() })).default([]),
})
export type HistorySplit = z.infer<typeof HistorySplit>
/** GET /api/history/analytics (history.analytics) */
export const HistoryAnalytics = z.looseObject({
  posts: z.number().default(0), median: z.number().nullish(), splits: z.array(HistorySplit).default([]),
  settings_need_streamer: z.boolean().default(false), min: z.number().default(8), gap: z.number().default(10),
  /** 6.14.0: why you skipped, and the share kept of what each version found */
  picks: z.looseObject({
    reasons: z.array(z.looseObject({ label: z.string(), n: z.number() })).default([]), unsaid: z.number().default(0),
    versions: z.array(z.looseObject({ name: z.string(), decided: z.number(), kept: z.number() })).default([]),
    few: z.array(z.looseObject({ name: z.string(), decided: z.number() })).default([]), min: z.number().default(20),
  }).default({ reasons: [], unsaid: 0, versions: [], few: [], min: 20 }),
})
export type HistoryAnalytics = z.infer<typeof HistoryAnalytics>

const ConfirmPost = z.looseObject({ post_id: z.string(), platform: z.string().default(''), account: z.string().default(''),
  posted_at: z.number().nullish(), caption: z.string().default(''), url: z.string().default(''), views: z.number().nullish() })
export type ConfirmPost = z.infer<typeof ConfirmPost>
/** GET /api/history/confirm (history.to_confirm) */
export const HistoryConfirm = z.looseObject({
  ledger: z.string().default(''),
  suggestions: z.array(ConfirmPost.extend({ options: z.array(z.looseObject({
    level: z.string(), target: z.string(), confidence: z.string().default(''), evidence: z.string().default(''),
    title: z.string().default(''), streamer: z.string().default(''), at: z.number().nullish(), stream: z.string().nullish(),
    when: z.number().nullish() })).default([]) })).default([]),
  which: z.looseObject({ posts: z.number().default(0),
    groups: z.array(z.looseObject({ tag: z.string(), n: z.number(), posts: z.array(ConfirmPost).default([]) })).default([]),
    untagged: z.array(ConfirmPost).default([]) }).default({ posts: 0, groups: [], untagged: [] }),
  streamers: z.array(z.string()).default([]),
})
export type HistoryConfirm = z.infer<typeof HistoryConfirm>

/** GET /api/history/posted-in?pid= (history.posted_in): Review's "Posted before", by "<kind>:<clip id>" */
export const PostedIn = z.record(z.string(), z.looseObject({ text: z.string().default(''), how: z.string().default('same'),
  posted_at: z.number().nullish(), views: z.number().nullish(), post_id: z.string().default(''), platform: z.string().default('') }))
export type PostedIn = z.infer<typeof PostedIn>
