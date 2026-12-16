import type { Doc } from './design/doc'
import type { GoogleFont, OrgLook, Prefs } from './theme'
export type Me = {
  email: string
  name: string
  role: string
  org: { id: number; slug: string; name: string; timezone: string; church: Church; appearance: OrgLook }
  prefs: Prefs
  permissions: string[]
}
/** Church-wide defaults (the owner sets them once): wording and times the app would otherwise guess. */
export type Church = {
  writing_direction?: string; design_direction?: string; teaching_guidance?: string; retired_words?: string
  service_mix?: string; study_mix?: string; special_mix?: string
  broadcast_name?: string; service_name: string; service_day: number; service_time: string; study_name: string; study_day: number; study_time: string; speaker: string; default_privacy: string; saved: boolean }
export type Revision = {
  rev: number
  body: string
  title?: string
  data: Record<string, unknown>
  media_id: number | null
  thumbnail_id: number | null
  upcoming_thumbnail_mode?: 'inherit' | 'custom' | 'leave_unchanged' | null
  thumbnail_default_version?: number | null
  replay_thumbnail_id?: number | null
  replay_thumbnail_intent?: 'draft_only' | null
  author_kind: string
  author_name?: string | null
  created_at: string
  approved: boolean
  approved_by: number | null
  approved_at: string | null
}
export type ThumbnailSettings = { upcoming_thumbnail_id: number | null; version: number }
export type CoversUpdate = { expected_rev: number; upcoming_mode?: 'inherit' | 'custom' | 'leave_unchanged'; upcoming_thumbnail_id?: number | null; thumbnail_default_version?: number; replay_thumbnail_id?: number | null }
export type Content = {
  format?: string | null
  id: number
  kind: 'post' | 'broadcast'
  title: string
  media_id: number | null
  series_id: number | null
  created_at: string
  archived_at: string | null
  latest_rev: number
  latest_approved_rev: number | null
  more_history?: boolean
  revisions: Revision[]
  airs?: Airs | null
  plan?: { purpose: PlanLine['purpose'] | 'post'; at: string | null; channels: number[] } | null
  content_plan?: ContentPlan | null
}
/** What a set of posts is for. A post written on its own has a one-item plan; a campaign (later) has many items. */
export type ContentPlan = { id: number; kind: 'single' | 'campaign'; name: string; goal: string; brief: string; starts_on: string | null; ends_on: string | null; channels: string[]; items: number; archived: boolean }
export type PlanBody = { name?: string; goal?: string; brief?: string; starts_on?: string | null; ends_on?: string | null; channels?: string[] }
export type Platform = 'facebook' | 'instagram' | 'youtube'
export type PostAiStatus = { configured: boolean; over_cap: boolean; spent: number; monthly_cap: number; brand_rev: number | null; platforms: Platform[]; goals: { id: string; words: string }[]; hows: string[] }
/** One piece of AI writing, already checked by the server: gaps it left for facts, words the brand avoids, hashtags. */
export type AiPiece = { text: string; gaps: string[]; avoid: string[]; tags: string[] }
export type AiTask = 'write' | 'rewrite' | 'hooks' | 'hashtags' | 'versions' | 'describe'
export type AiAsk = { task: AiTask; expected_rev?: number; idea?: string; text?: string; how?: string; hint?: string; platforms?: Platform[]; content_id?: number; plan_id?: number; plan?: PlanBody; media_id?: number | null }
export type TranscriptSource = {
  rev: number; video_id: number; recording_id: number; recording: string; transcript_id: number
  included: number; omitted: number; truncated: boolean; fingerprint: string
  evidence: { start: number; end: number; text: string }[]
}
export type AiAnswer = { task: AiTask; source?: TranscriptSource; brand_rev: number | null; options?: (AiPiece & { label: string; hook: string })[]; hashtags?: string[]; hooks?: string[]; versions?: Partial<Record<Platform, AiPiece>>; titles?: string[]; note?: string } & Partial<AiPiece>
/** Where a live service stands on the calendar: its one entry, the weekly date it takes once approved, or nothing yet. */
export type Airs =
  | { state: 'scheduled' | 'held' | 'publishing'; at: string; entry_id: number; rev: number | null; series: string | null; destinations: number[]; privacy?: string }
  | { state: 'waiting'; at: string; slot_id: number; series: string; destinations: number[]; privacy?: string; paused: boolean }
  | { state: 'aired'; status: string; at: string; entry_id: number; rev: number | null; series: string | null; destinations: number[]; privacy?: string }
  | { state: 'no_date'; series: string }
  | { state: 'none' }
/** A private, expiring no-sign-in link to one file, one post, or a whole service (`/s/<secret>`). */
export type ShareMode = 'latest_approved' | 'scheduled' | 'locked'
export type ShareLink = {
  mode: ShareMode
  id: number
  available?: boolean; rev?: number | null; draft?: boolean; include_extras?: boolean
  kind: 'media' | 'post' | 'service'
  media_id: number | null
  content_id: number | null
  label: string
  allow_download: boolean
  state: 'active' | 'expired' | 'off'
  url: string | null
  created_at: string
  created_by: string | null
  expires_at: string
  revoked_at: string | null
  opens: number
  first_opened_at: string | null
  last_opened_at: string | null
  what: string
}
export type ShareTarget = { kind: 'media'; media_id: number } | { kind: 'post' | 'service'; content_id: number }
export type Slot = {
  id: number
  series_id: number
  scheduled_at: string
  status: 'open' | 'filled' | 'skipped' | 'missed'
  entry_id: number | null
  note: string | null
  title: string | null
  default_title?: string | null
  speaker?: string | null
  description?: string | null
  prefill_speaker?: string | null
  prefill_title?: string | null
  prefill_description?: string | null
  schedule_title?: string | null
  schedule_description?: string | null
  details_key: string
  chosen?: { content_id: number; title: string } | null
}
export type Cadence = 'off' | 'week1' | 'week2' | 'week3' | 'hold'
export type ScheduleKind = 'service' | 'study' | 'special'
export type PlanLine = { purpose: 'video' | 'clip' | 'notes' | 'quote' | 'reminder'; weekday: number; time: string; channels: number[] }
export type PostPlan = { enabled: boolean; lines: PlanLine[] }
/** Where a service's posts are: which step, how far, why it waits or stopped, and what it made (postplan.status). */
export type PlanProgress = {
  state: 'none' | 'working' | 'done' | 'failed'
  step?: 'transcript' | 'drafts'; steps?: number; phase?: 'waiting' | 'running'; progress?: number
  why?: string; stage?: string; worker?: string | null; error?: string | null; attempts?: number; max_attempts?: number
  made?: { id: number; title: string; kind: string; archived: boolean }[]; notes?: string[]; finished_at?: string; updated_at?: string
}
export type PlanService = { broadcast_id: number; title: string; series: string | null; ended_at: string; plan_lines: number } & PlanProgress
export type AirDefaults = { intro: 'own' | 'slot' | null; closing: boolean | null }
export type Series = {
  air_defaults?: AirDefaults | null
  id: number
  name: string
  weekday: number
  time: string
  destinations: number[]
  privacy: 'public' | 'unlisted' | 'private'
  active: boolean
  kind: ScheduleKind
  one_date: string | null
  default_title: string | null
  default_speaker: string | null
  default_description: string | null
  recording_cadence: Cadence
  look_design_id?: number | null
  post_plan?: PostPlan | null
  tagged: number[]
  slots: Slot[]
}
export type SeriesBody = {
  air_defaults?: AirDefaults | null; template_id?: number; include_follow_up?: boolean
  name: string; weekday: number; time: string; destinations: number[]; privacy: string
  kind?: ScheduleKind; one_date?: string | null; default_title?: string | null; default_speaker?: string | null; default_description?: string | null; recording_cadence?: Cadence; look_design_id?: number | null
}
export type SbSlot = { id: number; series_id: number; series: string; status: string; scheduled_at: string }
export type SbFeed = {
  waiting: boolean
  id: number; status: 'receiving' | 'finishing' | 'done' | 'failed'; started_at: string; ended_at: string | null; bytes: number
  series: string | null; matched: SbSlot | null; goes_to: { where: 'slot' | 'library' | 'ask'; why: string; slot: SbSlot | null }
  r2: 'copying' | 'copied' | 'failed' | null; r2_error: string | null
  chosen: boolean; media_id: number | null; content_id: number | null; note: string | null; duration_s: number | null
  /** times the push broke and the box connected again (null: filed before this was measured), and what never arrived */
  drops: number | null; missing_s: number; gaps: FeedGap[]
}
export type FeedGap = { at: number; missing_s: number }
export type RecFile = { id: number; title: string; filename: string; size: number; duration_s: number | null; created_at: string | null; offloaded: boolean }
export type ServiceRecording = {
  content_id: number; rev: number; approved: boolean; original: RecFile; airing: RecFile | null
  feed: { id: number; drops: number | null; missing_s: number; gaps: FeedGap[] } | null
  choices: (RecFile & { used_by_another: boolean })[]; blackouts: number
}
export type Streambox = {
  enabled: boolean; address: string | null; host: string | null; host_from_env: boolean; can_manage: boolean; receiving: number[]
  keys: { id: number; label: string; slot_id: number | null; created_at: string; last_used_at: string | null }[]
  feeds: SbFeed[]
  next: { series: string; recorded: SbSlot | null; where: 'slot' | 'library' | 'ask'; why: string; slot: SbSlot | null } | null
  missed: { slot: SbSlot; empty: SbSlot }[]
  schedules: { id: number; name: string; kind: ScheduleKind; recording_cadence: Cadence }[]
}
export type R2View = { account_id: string; bucket: string; prefix: string; key_id_tail: string; secret_set: boolean; configured: boolean }
export type SbNewKey = { id: number; secret: string; stream_key: string; address: string | null; url: string | null; label: string }
export type BinItem = { kind: 'schedule' | 'content' | 'template'; id: number; name: string; detail: string; removed_at: string; expires_at: string }
export type AskView = { configured: boolean; key_tail: string; provider: string; base_url: string; model: string; monthly_cap: number; rate_in: number; rate_out: number; spent: number; calls: number }
export type AskStep = { action: string; label: string; ok: boolean; why: string; status: string; error: string }
export type AskPlan = { id: number; text: string; say: string; status: 'proposed' | 'done' | 'undone' | 'dismissed'; ignored: number; steps: AskStep[]; created_at: string; done_at: string | null }
export type AskItem = { id: number; title: string; detail: string; go: { tab: string; open: Record<string, unknown> | null } }
export type AskResult = { q: string; groups: { name: string; items: AskItem[] }[] }

export type TryBody = { provider?: string; api_key?: string; base_url?: string; model?: string }
export type ModelList = { models: string[]; live: boolean; note: string }
export type TryResult = { ok: boolean; message: string }

export type PictureBrief = { prompt: string; use_brand_colors: boolean; expected_rules: string }
export type PictureSuggestion = { prompt: string; usage: { model: string; cost: number } }

export type PictureView = {
  configured: boolean; key_tail: string; base_url: string; model: string
  no_faces: boolean; no_text: boolean; guidelines: string; rules: string; brand_rule: string; writing_model: string | null
  monthly_cap: number; used: number; max_count: number
}

export type Media = {
  id: number
  kind: string
  title: string
  filename: string
  content_type: string
  size: number
  sha256: string
  parent_id: number | null
  created_at: string
  design_id: number | null
  generated: boolean // made by the picture service, not uploaded
  alt: string | null // what the picture shows, for people who can't see it
  keep: boolean // never moved to the NAS
  offloaded: boolean // the file lives only on the NAS
  restoring: boolean // being brought back
  moving: boolean // a move to the NAS is queued or running
}
export type UsedOn = { content_id: number; title: string; kind: 'post' | 'broadcast'; at: string | null; aired: boolean; chosen_at: string }
export type DesignRow = { id: number; name: string; width: number; height: number; media_id: number | null; version: number; created_by: number | null; created_at: string; updated_at: string; template_id?: number | null; series_id?: number | null; tags?: string[]; used_on?: UsedOn[] }
export type BrandKit = { colors: { primary: string; accent: string; light: string; dark: string }; heading_font: string; body_font: string; logo_media_id: number | null; saved: boolean; updated_at: string | null }
export type TemplateRow = { id: number; name: string; width: number; height: number; doc: Doc; created_by: number | null; created_at: string; updated_at?: string; version?: number; used_by?: number; can_change?: boolean }
export type DesignFull = DesignRow & { doc: Doc }
export type Website = { publish: boolean; category: number | null; featured: boolean }
export type Delivery = {
  website?: "draft" | "publish" | null
  channel_id: number
  status: 'sending' | 'sent' | 'failed' | 'skipped' | 'unknown'
  url: string | null
  error: string | null
  attempts: number
  sent_at: string | null
}
export type Entry = {
  website?: Website | null
  id: number
  content_id: number
  rev: number | null
  scheduled_at: string
  destinations: number[]
  status: 'scheduled' | 'publishing' | 'published' | 'partial' | 'failed' | 'held' | 'cancelled'
  note: string | null
  acknowledged_at: string | null
  live: boolean
  deliveries: Delivery[]
}
export type LiveHealth = { phase: string; drops: number; off_air_s: number; position_s: number | null; behind_s: number | null; backup?: { phase: string; drops: number }; viewer_off_air_s?: number }
export type BroadcastDest = {
  channel_id: number; channel: string | null; status: string; watch_url: string | null; error: string | null
  live: LiveHealth | null; outcome: string | null; summary: string | null; drops: number | null; off_air_s: number | null
}
export type CheckItem = { label: string; ok: boolean; detail: string }
export type Broadcast = {
  id: number; entry_id: number; status: string; privacy: string; duration_s: number | null; note: string | null
  publish_at: string; started_at: string | null; ended_at: string | null; reason: string | null; checking: boolean
  checks: Record<string, { at: string; ok: boolean; items: CheckItem[] }>; destinations: BroadcastDest[]
}
export type LiveDest = {
  channel_id: number; channel: string; provider: string; status: string; phase: string; drops: number; off_air_s: number
  behind_s: number | null; watch_url: string | null; error: string | null; outcome: string | null; summary: string | null
  missing_video?: boolean; stale: boolean; can_stop: boolean; can_rejoin: boolean; viewers?: number | null; peak_viewers?: number | null
}
export type LearnOffer = { suggestions: { id: string; label: string; detail: string }[]; done: boolean; can: boolean }
export type ReachChannel = {
  channel_id: number; channel: string; provider: string; counted: boolean; live_now: number | null; peak_live: number | null
  views: number | null; likes: number | null; comments: number | null; checked_at: string | null; error: string | null
  watch_url: string | null; next_read_at: string | null
}
export type Reach = {
  broadcast_id: number; entry_id: number; status: string; title: string; started_at: string | null; ended_at: string | null; any: boolean
  channels: ReachChannel[]
  totals: { live_now: number | null; peak_live: number | null; views: number | null; likes: number | null; comments: number | null; live_comments: number; prayer: number }
}
export type LiveLog = { id: number; at: string; t: number | null; tone: 'ok' | 'problem' | 'info'; text: string }
export type LiveRoomData = {
  reader_issues?: string[]
  id: number; entry_id: number; status: string; title: string; privacy: string; duration_s: number; position_s: number | null
  ended: boolean; running: boolean; started_at: string | null; ends_at: string | null; reason: string | null; content_id: number | null
  destinations: LiveDest[]; log: LiveLog[]; can_control: boolean
}
export type PlanBKit = {
  entry_id: number; title: string; description: string; privacy: string; status: string; scheduled_at: string
  rev: number; recording_issue: string | null; can_prepare: boolean
  recording: { id: number; name: string; download: string; offloaded: boolean; composite: boolean } | null
  blackouts?: { start_s: number; end_s: number }[]
  thumbnail: { id: number; download: string } | null
  channels: { id: number; name: string; provider: string; sent_by_hand: boolean }[]
  copy: string; can_mark: boolean; why_not: string | null
}
/** The one reply sent from the control room: "unknown" means the platform gave no clear answer (check the chat first). */
export type LiveReply = { state: 'sending' | 'sent' | 'failed' | 'unknown'; text: string; error: string | null; at: string | null }
export type LiveCommentRow = { id: number; channel_id: number; channel: string; platform: string; author: string; text: string; at: string; prayer: boolean; prayer_sent: boolean; reply?: LiveReply | null }
export type LiveComments = { on: boolean; prayer_chat_set: boolean; units_used: number; units_cap: number; reply_units?: number; can_reply?: boolean; comments: LiveCommentRow[]; readers?: LiveCommentReader[] }
export type LiveCommentReader = { destination_id: number; channel: string; platform: string; ok: boolean; detail: string; at: string }
export type Channel = {
  id: number
  provider: string
  name: string
  external_id: string
  external_name: string
  status: 'unchecked' | 'connected' | 'error' | 'removed'
  last_error: string | null
  last_checked_at: string | null
  has_login: boolean
  /** Removed channels stay in the list only so old receipts can still name them. */
  removed: boolean
  /** When the platform says this login stops working; null when it doesn't expire or isn't known. */
  login_expires_at?: string | null
  login_expiry_kind?: 'login' | 'data_access' | 'google_testing' | null
  login_expires_in_days?: number | null
}

/** Logins this close to ending are flagged on Channels, Home and Ready to air (alerts go at 14 and 3 days). */
export const EXPIRY_WARN_DAYS = 14
export function expiryWords(c: Pick<Channel, 'login_expires_in_days'>): string | null {
  const n = c.login_expires_in_days
  if (n === null || n === undefined) return null
  return n === 0 ? 'Login expires today' : n === 1 ? 'Login expires tomorrow' : `Login expires in ${n} days`
}
export const expiringSoon = (c: Pick<Channel, 'login_expires_in_days' | 'status'>) => c.status !== 'removed' && c.login_expires_in_days != null && c.login_expires_in_days <= EXPIRY_WARN_DAYS
export type ChannelUsage = {
  upcoming: { id: number; title: string; scheduled_at: string; status: string; only_channel: boolean; live: boolean }[]
  busy: string | null
}
export type ConnectApps = {
  google: { configured: boolean; client_id: string | null }
  facebook: { configured: boolean; app_id: string | null }
  redirect_uris: { google: string; facebook: string }
}
export type Provider = { key: string; label: string; posts: boolean; live: boolean; fields: string[] }
export type Person = { user_id: number; email: string; name: string; role: string; active: boolean; emailed?: string }

export type AddonToken = { id: number; name: string; scopes: string[]; kinds: string[]; created_at: string; last_used_at: string | null; revoked: boolean; bundle?: string | null; token?: string }
export type Job = { id: number; kind: string; subject: Record<string, unknown>; status: 'queued' | 'leased' | 'succeeded' | 'failed' | 'canceled'; attempts: number; max_attempts?: number; progress: number; stage?: string | null; worker?: string | null; updated_at?: string; not_before?: string | null; error: string | null; created_at: string; result?: Record<string, unknown>
  /** A queued job: why it hasn't started, in plain words (addons.why_waiting). */
  waiting?: string | null
  /** Held only by the app's own rules (a service near, the wait before a retry): an owner or admin may start it now. */
  held?: boolean; forced?: boolean }
/** Blackouts (blackout.py): stretches of a live service hidden on air, faded to black or a card, sound muted. */
export type BlackoutPreset = { id: string; name: string; fade_s: number; look: 'black' | 'picture'; media_id: number | null; mute: boolean; message: string; media?: Media | null }
export type BlackoutSettings = { presets: BlackoutPreset[]; default: string; can_edit: boolean }
export type Blackout = { id: string; start_s: number; end_s: number; preset: string | null; note: string; preset_name?: string; ready?: boolean; skipped?: boolean }
export type ServiceBlackouts = { possible: false } | {
  possible: true; items: Blackout[]; presets: BlackoutPreset[]; default: string; duration: number; start: number; video_id: number
  cinematic: boolean; on_air: boolean; can_edit: boolean; notes: string[]
}
/** Settings › Intro and closing (program.py): the church's pieces played around every live service. */
export type ProgramSlot = { media_id: number | null; seconds: number; media: Media | null; image: boolean; missing: boolean; length_s: number | null }
export type ProgramSettings = { intro: ProgramSlot; closing: ProgramSlot; intro_default: 'own' | 'slot'; can_edit: boolean }
export type ProgramPart = { role: 'intro' | 'main' | 'closing'; media_id: number; title: string; image: boolean; inpoint: number; seconds: number; ready: boolean }
/** One service's running order: keep the recording's intro or play the intro slot and start the service where the message begins. */
export type ServiceProgram = { possible: false } | {
  possible: true
  choice: { intro: 'own' | 'slot'; start_s: number | null; closing: boolean; own: boolean }
  suggest: { at: number | null; how: 'picture' | 'words' | null }
  lines: { start: number; end: number; text: string }[]
  parts: ProgramPart[]; total: number; start: number; notes: string[]; duration: number
  video_id: number; cinematic: boolean; rev: number | null
  slots: { intro: boolean; closing: boolean }; default: 'own' | 'slot'
  on_air: { start: number; roles: string[]; notes: string[] } | null
  can_edit: boolean
}
/** Phase 2 (services.py): the service in one answer, with its stage and what changed since the approved revision. */
export type ServiceStage = 'archived' | 'on_air' | 'aired' | 'scheduled' | 'needs_approval' | 'ready'
export type ServiceView = {
  id: number | null; content_id: number; title: string; stage: ServiceStage
  approval: { rev: number | null; approved: boolean; airing_rev: number | null; changes: string[]; legacy: boolean; rule: string }
  entry: { id: number; status: string; at: string } | null; broadcast: { id: number; status: string } | null
  hides: AirHide[]
}
/** A stretch hidden on air: a blackout of the revision, or an emergency hide (`hide`), with how it looks. */
export type Hidden = { start_s: number; end_s: number; hide: boolean; look: 'black' | 'picture'; media_id: number | null; mute: boolean; message: string; fade_s: number }
export type AirHide = { id: string; hide_id?: number; start_s: number; end_s: number; preset: string | null; note: string; hide: true; preset_name?: string; at?: string; by?: number | null; ready?: boolean }
/** What airs (airs.py): how the newest revision plays on air. Part of the revision: a change needs approval again. */
export type ReviewCheck = { review_key: string; timings_checked: boolean }
export type ServiceAirs = { possible: false; archived?: boolean; sound_only?: boolean } | {
  possible: true; content_id: number; rev: number; approved: boolean; airing_rev: number | null; changes: string[]; legacy: boolean
  review_key: string; timing_review: boolean; settings_changes: string[]; recording: string; placement: Airs
  airs: { intro: 'own' | 'slot' | null; start_s: number | null; end_s: number | null; closing: boolean | null; blackouts: Blackout[] }
  choice: { intro: 'own' | 'slot'; closing: boolean }
  hides: AirHide[]
  parts: ProgramPart[]; total: number; start: number; end: number; duration: number; notes: string[]
  hidden: Hidden[]
  suggest: { at: number | null; how: 'picture' | 'words' | null }
  lines: { start: number; end: number; text: string }[]; end_lines: { start: number; end: number; text: string }[]
  video_id: number; cinematic: boolean; replaced: boolean
  slots: { intro: { media_id: number; image: boolean; seconds: number; title: string } | null; closing: { media_id: number; image: boolean; seconds: number; title: string } | null }
  intro_default: 'own' | 'slot'
  presets: BlackoutPreset[]; default_preset: string
  on_air: { start: number; roles: string[]; notes: string[] } | null
  can_edit: boolean; can_hide: boolean; can_approve: boolean; rule: string
}
export type AirsChange = { refresh_settings?: boolean; expected_rev?: number; intro?: 'own' | 'slot' | null; start_s?: number | null; end_s?: number | null; closing?: boolean | null; blackouts?: Partial<Blackout>[] }
/** Settings › Cinematic Bible study (cinematic.py). */
export type CinematicSettings = { kinds: string[]; auto_transcribe: boolean; auto_recreate: boolean; check_transcript: boolean; since: string | null; intro: 'auto' | 'none' | 'fixed'; intro_s: number | null; title_after_intro: boolean; centre_label: 'title' | 'series'; types: string[]; addon: boolean; transcribe_addon: boolean; proofread_addon: boolean; ai: boolean; can_edit: boolean }
/** A service's cinematic version: the work under way, the versions made and which one the latest revision airs. */
export type CinematicState = { possible: boolean; why?: string; recording_id?: number; sound_only?: boolean; transcript?: { id: number; words: boolean } | null; addon?: boolean; transcribe_addon?: boolean; job?: Job | null; transcribe_job?: Job | null; versions?: { id: number; title: string; size: number; created_at: string }[]; using?: number | null; auto?: boolean; check?: boolean; proofread_addon?: boolean; review?: TranscriptReview | null; proofread_job?: Job | null }
/** The transcript check before a cinematic version (proofread.py): each place the AI or the speech tool doubted. */
export type ReviewItem = { id: number; seg: number; start: number; end: number; heard: string; suggest: string; why: string; kind: 'name' | 'scripture' | 'word' | 'unclear'; source: 'ai' | 'speech'; decision: 'accept' | 'keep' | null; final: string | null; remember: boolean; line: string }
export type TranscriptReview = { id: number; status: 'open' | 'saved' | 'clean'; transcript_id: number; recording_id: number; model: string; items: ReviewItem[]; then_content_id: number | null; created_at: string; saved_at: string | null
  result: { applied?: number; also?: number; missed?: string[]; taught?: { brand_rev?: number; added?: string[]; changed?: string[] }; teach_skipped?: number } }
export type ReviewState = { transcript_id: number | null; addon: boolean; ai: boolean; review: TranscriptReview | null; job: Job | null; can: { ask: boolean; save: boolean; teach: boolean } }
export type ReviewDecision = { id: number; action: 'accept' | 'keep'; text?: string; remember?: boolean }
/** What the cinematic add-on reports beside its revision (Revision.data.cinematic). */
export type CinematicInfo = { job_id: number; media_id: number; poster_id?: number; version?: string; shown?: { centre: number; notes: number; parts: number }; dropped?: [string, string, string][]; sync?: { ok: boolean; problems: string[]; unchecked: number }; model?: string; seconds?: number; intro?: { end: number; how: string }; title?: { text: string; said_at: number | null; source: string; after_intro: boolean } }
export type AISettings = { provider: 'anthropic' | 'openai' | 'compatible' | null; model: string; base_url: string; has_key: boolean; ready: boolean; uses_ask_key?: boolean }
export type Bundled = { slug: string; name: string; blurb: string; kinds: string[]; scopes: string[]; installed: boolean; on: boolean; token_id: number | null; last_used_at: string | null; settings: AISettings | null }
/** What the AI drafts add-on keeps beside each draft (Revision.data.ai). */
export type ArticleCheck = { text: string; status: 'pass' | 'flag' | 'person' | 'wait'; detail: string }
export type ArticleMeta = { excerpt: string; service_type: string | null; speaker: string | null; service_date: string | null; primary_scripture: string | null; supporting_scriptures: string[]; video: { url: string; source: string } | null; chapters: { at: number; title: string }[]; topics: string[]; review_status: string; words: number }
export type AIDraft = { part: 'video' | 'clip' | 'article' | 'quote' | 'reminder'; hook?: string; next_service?: { name: string; at: string; words: string } | null; article?: ArticleMeta; checklist?: ArticleCheck[]; flags?: string[]; recording_id: number; job_id: number; model: string; title_options?: string[]; notes?: string[]; brand_rev?: number | null; start?: number; end?: number; quote?: string }
/** The cut a rendered clip was made with (Revision.data.clip), set by the clips add-on. */
export type ClipCut = { style?: "study" | "speaker"; pan?: number; start: number; end: number; format: 'vertical' | 'square' | 'landscape'; captions: boolean; job_id: number; poster_id?: number }
export const clipOf = (r: Revision | undefined): ClipCut | null => (r?.data && typeof r.data.clip === 'object' && r.data.clip ? (r.data.clip as ClipCut) : null)
export const aiOf = (r: Revision | undefined): AIDraft | null => (r?.data && typeof r.data.ai === 'object' && r.data.ai ? (r.data.ai as AIDraft) : null)

export type BrandSpeaker = { name: string; title: string; refer_as: string; usual: boolean }
export type BrandPlatform = 'facebook' | 'instagram' | 'youtube'
export type BrandData = {
  name: string; also_known_as: string[]; tagline: string; mission: string; pillars: string[]; audience: string
  speakers: BrandSpeaker[]; voice: string[]; do: string[]; dont: string[]; phrases: string[]; avoid_words: string[]
  language: string; scripture_rule: string; greeting: string; sign_off: string; emoji: 'none' | 'sparing' | 'free'
  hashtags: { policy: 'none' | 'few' | 'always'; tags: string[] }; platforms: Record<BrandPlatform, string>
  examples: { platform: string; text: string }[]; service: { opening_min: number; closing: string }
  misheard: { heard: string; correct: string }[]
  tone: { casual: number; detail: number; energy: number }
  learned: string[]; not_like_us: { platform: string; text: string; why: string }[]
}
export type BrandVersion = {
  rev: number; status: 'draft' | 'approved' | 'superseded'; edits: number; based_on_rev: number | null; data: BrandData
  created_by: string | null; approved_by: string | null; approved_at: string | null; updated_at: string
}
export type BrandState = {
  approved: BrandVersion | null; draft: BrandVersion | null; history: BrandVersion[]; preview: string; sample: string
  defaults: BrandData; can: { edit: boolean; approve: boolean }
}

export type AlertKind = 'problem' | 'update'
export type AlertSettings = {
  kinds: Record<AlertKind, boolean>
  telegram: { enabled: boolean; chat_id: string; chat_name: string; has_token: boolean; ready: boolean }
  email: { enabled: boolean; host: string; port: number; security: 'starttls' | 'ssl' | 'none'; user: string; sender: string; to: string[]; has_password: boolean; ready: boolean }
}
/** What a save sends: a token or password of null keeps the saved one, '' removes it. */
export type AlertSettingsIn = {
  kinds: Record<AlertKind, boolean>
  telegram: { enabled: boolean; chat_id: string; chat_name: string; token: string | null }
  email: { enabled: boolean; host: string; port: number; security: string; user: string; sender: string; to: string[]; password: string | null }
}
export type AlertRow = { id: number; kind: AlertKind; title: string; body: string; entry_id: number | null; delivery: Record<string, string>; pending: boolean; created_at: string }
export type TelegramChat = { id: string; name: string; type: string }

export const ROLES = ['owner', 'admin', 'producer', 'reviewer', 'contributor', 'viewer', 'monitor']
/** How each role reads in the app, and what it lets a person do, in plain words. */
export const ROLE_INFO: Record<string, { label: string; does: string }> = {
  owner: { label: 'Owner', does: 'Everything, including other owners and the church\'s logins.' },
  admin: { label: 'Admin', does: 'Approves posts and services, connects channels and manages the team.' },
  producer: { label: 'Producer', does: 'Schedules services, uploads recordings, designs thumbnails and writes posts. An Admin approves.' },
  reviewer: { label: 'Reviewer', does: 'Reads everything and leaves it for an Admin to approve.' },
  contributor: { label: 'Contributor', does: 'Uploads files and writes drafts. Can\'t schedule.' },
  viewer: { label: 'Viewer', does: 'Reads only.' },
  monitor: { label: 'Monitor', does: 'Reads jobs, add-ons and the activity log for troubleshooting. Changes nothing.' },
}
export const roleLabel = (r: string) => ROLE_INFO[r]?.label ?? r
export type Invite = { id: number; email: string; name: string; role: string; created_at: string; expires_at: string; path?: string; url?: string; emailed?: string }
export type InviteInfo = { org: string; email: string; name: string; role: string; expires_at: string; has_account: boolean }
export type SetupStep = { key: string; title: string; detail: string; done: boolean; can: boolean; tab: string; action: string }

export type Blocker = { text: string; go: { tab: string; open: Record<string, unknown> | null } }

export class ApiError extends Error {
  constructor(public status: number, message: string, public blockers: Blocker[] = []) {
    super(message)
  }
}

export type LimitLevel = 'ok' | 'near' | 'over'
export type LimitMeter = { key: string; label: string; used: number; limit: number; unit: 'bytes' | 'units' | 'usd' | 'pictures'; pct: number | null; level: LimitLevel; note: string; period: string; set?: boolean; measured?: boolean; at?: string | null; error?: string | null }
export type PartState = 'ok' | 'quiet' | 'off' | 'broken'
export type StatusPart = { key: string; label: string; state: PartState; last_at: string | null; detail: string; group: string }
export type StorageRules = { offload_days: number; offload_when_full: boolean; full_pct: number; r2_budget_gb: number; r2_free_gb: number; saved: boolean }
export type StorageHere = { id: number; title: string; size: number; made_from: number | null; keep: boolean; aired_at: string | null; moves_at: string | null; why: string; ready: boolean; moving: boolean }
export type StorageTidy = { at?: string; removed?: { key: string; size: number; media_id: number; title: string; why: 'deleted' | 'on_nas' }[]; freed?: number; error?: string | null; over?: boolean; need?: number; budget?: number; kept_here_only?: number }
export type StorageReport = {
  rules: StorageRules; can_change: boolean; disk_full: boolean; wait_days: number
  server: { used?: number; total?: number; free?: number; pct?: number; error?: string; outside?: number; folders: Record<string, number> }
  nas: { connected: boolean; count: number; bytes: number }
  here: StorageHere[]
  r2: { set: boolean; budget: number; free: number; usage: { bytes?: number; objects?: number; parts?: { recordings: number; backups: number; other: number }; at?: string; error?: string | null }; last_tidy: StorageTidy }
}
export type LimitsReport = { meters: LimitMeter[]; parts: StatusPart[]; near: string[]; broken: string[]; thresholds: { near: number; over: number } }

export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData
  const res = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body && !isForm ? { 'Content-Type': 'application/json' } : undefined,
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  })
  if (!res.ok) {
    let msg = res.statusText
    let blockers: Blocker[] = []
    try {
      const j = await res.json()
      if (j.detail && typeof j.detail === 'object' && typeof j.detail.message === 'string') {
        msg = j.detail.message
        blockers = Array.isArray(j.detail.blockers) ? j.detail.blockers : []
      } else msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j)
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, msg, blockers)
  }
  return (await res.json()) as T
}

export const api = {
  health: () => call<{ ok: boolean }>('GET', '/api/health'),
  me: () => call<Me>('GET', '/api/auth/me'),
  appearance: () => call<OrgLook>('GET', '/api/appearance'),
  saveAppearance: (b: Partial<Omit<OrgLook, 'saved'>> & { clear_logo?: boolean; reset?: boolean }) => call<OrgLook>('PUT', '/api/appearance', b),
  googleFonts: (kind: 'display' | 'body', q: string, category: string, offset: number) =>
    call<{ total: number; fonts: { id: string; family: string; category: string }[]; suggested: { id: string; family: string; category: string }[] }>('GET', `/api/appearance/fonts?kind=${kind}&q=${encodeURIComponent(q)}&category=${encodeURIComponent(category)}&offset=${offset}&limit=40`),
  getGoogleFont: (id: string, kind: 'display' | 'body') => call<GoogleFont>('POST', `/api/appearance/fonts/${id}`, { kind }),
  savePrefs: (b: Partial<Prefs>) => call<Prefs>('PUT', '/api/appearance/me', b),
  setupStatus: () => call<{ needs_setup: boolean; code_required?: boolean; slug?: string }>('GET', '/api/setup/status'),
  setup: (b: Record<string, string>) => call('POST', '/api/setup', b),
  login: (email: string, password: string) => call('POST', '/api/auth/login', { email, password }),
  logout: () => call('POST', '/api/auth/logout'),
  content: () => call<Content[]>('GET', '/api/content?compact=true'),
  contentHistory: (id: number) => call<Content>('GET', `/api/content/${id}`),
  createContent: (b: { suggest_time?: boolean; compose_version?: number; kind: string; title: string; body: string; media_id?: number | null; thumbnail_default_version?: number; plan?: PlanBody; plan_id?: number; data?: Record<string, unknown> }) =>
    call<Content>('POST', '/api/content', b),
  useAsService: (media_id: number, slot_id?: number, expected_key?: string) => call<Content & { created: boolean; format_problem: string | null }>('POST', '/api/content/from-media', { media_id, ...(slot_id ? { slot_id, expected_key } : {}) }),
  thumbnailSettings: () => call<ThumbnailSettings>('GET', '/api/thumbnail-settings'),
  setThumbnailSettings: (upcoming_thumbnail_id: number | null, expected_version: number) => call<ThumbnailSettings>('PUT', '/api/thumbnail-settings', { upcoming_thumbnail_id, expected_version }),
  setCovers: (id: number, b: CoversUpdate) => call<Content>('PUT', `/api/content/${id}/covers`, b),
  postAiStatus: () => call<PostAiStatus>('GET', '/api/postai/status'),
  postAi: (b: AiAsk) => call<AiAnswer>('POST', '/api/postai', b),
  editPlan: (id: number, b: PlanBody) => call<ContentPlan>('PATCH', `/api/plans/${id}`, b),
  edit: (id: number, body: string, extra?: { withdraw?: Pick<Entry, "id" | "scheduled_at" | "rev" | "destinations">; expected_rev?: number; thumbnail_id?: number | null; media_id?: number | null; title?: string; data?: Record<string, unknown> }) => call<Content>('POST', `/api/content/${id}/revisions`, { body, ...extra }),
  approve: (id: number, rev: number, check?: ReviewCheck) => call<Content>('POST', `/api/content/${id}/revisions/${rev}/approve`, check),
  library: () => call<Media[]>('GET', '/api/library'),
  media: (id: number) => call<Media>('GET', `/api/library/${id}`),
  upload: (file: File, title: string, kind: string) => {
    const f = new FormData()
    f.append('file', file)
    f.append('title', title)
    f.append('kind', kind)
    return call<Media>('POST', '/api/library', f)
  },
  startUpload: (b: { filename: string; size: number; title: string; kind: string; content_type: string }) =>
    call<{ id: number; size: number; received: number; chunk_bytes: number }>('POST', '/api/library/uploads', b),
  uploadStatus: (id: number) => call<{ id: number; size: number; received: number; chunk_bytes: number }>('GET', `/api/library/uploads/${id}`),
  finishUpload: (id: number) => call<Media>('POST', `/api/library/uploads/${id}/finish`),
  cancelUpload: (id: number) => call('DELETE', `/api/library/uploads/${id}`),
  player: () => call<PlayerInfo>('GET', '/api/player'),
  setPlayer: (enabled: boolean, slug?: string) => call<PlayerInfo>('PUT', '/api/player', { enabled, slug }),
  uploadLimits: () => call<import('./upload').UploadLimits>('GET', '/api/library/limits'),
  setUploadLimit: (mb: number | null) => call<import('./upload').UploadLimits>('PUT', '/api/library/limits', { upload_limit_mb: mb }),
  deleteMedia: (id: number) => call('DELETE', `/api/library/${id}`),
  shares: (q: { kind?: string; media_id?: number; content_id?: number } = {}) =>
    call<ShareLink[]>('GET', `/api/shares?${new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]))}`),
  makeShare: (b: ShareTarget & { mode?: ShareMode; days: number; label?: string; allow_download?: boolean; rev?: number; include_extras?: boolean }) => call<ShareLink>('POST', '/api/shares', b),
  changeShare: (id: number, b: { mode?: ShareMode; rev?: number; days?: number; label?: string; allow_download?: boolean }) => call<ShareLink>('PATCH', `/api/shares/${id}`, b),
  turnOffShare: (id: number) => call<ShareLink>('DELETE', `/api/shares/${id}`),
  cinematicSettings: () => call<CinematicSettings>('GET', '/api/cinematic/settings'),
  saveCinematic: (b: Partial<Pick<CinematicSettings, 'kinds' | 'auto_transcribe' | 'auto_recreate' | 'check_transcript' | 'intro' | 'intro_s' | 'title_after_intro' | 'centre_label'>>) => call<CinematicSettings>('PUT', '/api/cinematic/settings', b),
  cinematic: (contentId: number) => call<CinematicState>('GET', `/api/content/${contentId}/cinematic`),
  makeCinematic: (contentId: number) => call<CinematicState>('POST', `/api/content/${contentId}/cinematic`),
  review: (recordingId: number) => call<ReviewState>('GET', `/api/library/${recordingId}/review`),
  askReview: (recordingId: number) => call<ReviewState>('POST', `/api/library/${recordingId}/review`),
  saveReview: (id: number, decisions: ReviewDecision[]) => call<ReviewState>('PUT', `/api/reviews/${id}`, { decisions }),
  blackoutSettings: () => call<BlackoutSettings>('GET', '/api/blackouts/settings'),
  saveBlackoutSettings: (b: { presets: Partial<BlackoutPreset>[]; default?: string }) => call<BlackoutSettings>('PUT', '/api/blackouts/settings', b),
  service: (contentId: number) => call<ServiceView>('GET', `/api/services/${contentId}`),
  serviceAirs: (contentId: number) => call<ServiceAirs>('GET', `/api/services/${contentId}/airs`),
  saveServiceAirs: (contentId: number, b: AirsChange) => call<ServiceAirs & { saved: string[] }>('PUT', `/api/services/${contentId}/airs`, b),
  addHide: (contentId: number, b: { start_s: number; end_s: number; preset?: string | null; note?: string }) => call<ServiceAirs>('POST', `/api/services/${contentId}/hides`, b),
  removeHide: (contentId: number, hideId: number) => call<ServiceAirs>('DELETE', `/api/services/${contentId}/hides/${hideId}`),
  serviceBlackouts: (contentId: number) => call<ServiceBlackouts>('GET', `/api/content/${contentId}/blackouts`),
  saveServiceBlackouts: (contentId: number, items: Partial<Blackout>[]) => call<ServiceBlackouts>('PUT', `/api/content/${contentId}/blackouts`, { items }),
  programSettings: () => call<ProgramSettings>('GET', '/api/program/settings'),
  saveProgram: (b: { intro_media_id?: number | null; intro_seconds?: number; closing_media_id?: number | null; closing_seconds?: number; intro_default?: 'own' | 'slot' }) => call<ProgramSettings>('PUT', '/api/program/settings', b),
  serviceProgram: (contentId: number) => call<ServiceProgram>('GET', `/api/content/${contentId}/program`),
  saveServiceProgram: (contentId: number, b: { intro?: 'own' | 'slot' | null; start_s?: number | null; closing?: boolean | null }) => call<ServiceProgram>('PUT', `/api/content/${contentId}/program`, b),
  recording: (contentId: number) => call<ServiceRecording>('GET', `/api/content/${contentId}/recording`),
  replaceRecording: (contentId: number, mediaId: number, expected_rev: number) => call<Content & { changed: boolean; format_problem: string | null }>('PUT', `/api/content/${contentId}/recording`, { media_id: mediaId, expected_rev }),
  useCinematic: (contentId: number, mediaId: number | null) => call<Content>('PUT', `/api/content/${contentId}/cinematic/use`, { media_id: mediaId }),
  church: () => call<Church & { name: string; timezone: string }>('GET', '/api/church'),
  saveChurch: (b: Partial<Omit<Church, 'saved'>> & { timezone?: string; name?: string }) => call<Church & { name: string; timezone: string }>('PUT', '/api/church', b),
  brandKit: () => call<BrandKit>('GET', '/api/studio/brand'),
  saveBrandKit: (b: Partial<Pick<BrandKit, 'colors' | 'heading_font' | 'body_font'>> & { logo_media_id?: number; clear_logo?: boolean }) => call<BrandKit>('PUT', '/api/studio/brand', b),
  templates: () => call<TemplateRow[]>('GET', '/api/studio/templates'),
  saveTemplate: (name: string, doc: Doc) => call<TemplateRow>('POST', '/api/studio/templates', { name, doc }),
  deleteTemplate: (id: number) => call('DELETE', `/api/studio/templates/${id}`),
  updateTemplate: (id: number, b: { version: number; name?: string; doc?: Doc }) => call<TemplateRow>('PUT', `/api/studio/templates/${id}`, b),
  templatesAlike: () => call<number[][]>('GET', '/api/studio/templates/alike'),
  mergeTemplates: (keep: number, remove: number[]) => call<{ kept: TemplateRow; removed: number[] }>('POST', '/api/studio/templates/merge', { keep, remove }),
  designs: () => call<DesignRow[]>('GET', '/api/designs'),
  design: (id: number) => call<DesignFull>('GET', `/api/designs/${id}`),
  saveDesign: (b: { id?: number; name: string; doc: unknown; version?: number; picture: Blob; frame?: Blob; createKey?: string; templateId?: number | null; seriesId?: number | null }) => {
    const f = new FormData()
    f.append('name', b.name)
    f.append('doc', JSON.stringify(b.doc))
    if (b.version !== undefined) f.append('version', String(b.version))
    f.append('file', b.picture, 'design.jpg')
    if (!b.id && b.frame) f.append('frame', b.frame, 'frame.jpg')
    if (!b.id && b.createKey) f.append('create_key', b.createKey)
    if (!b.id && b.templateId) f.append('template_id', String(b.templateId))
    if (!b.id && b.seriesId) f.append('series_id', String(b.seriesId))
    return b.id ? call<DesignFull & { kept_previous: boolean }>('PUT', `/api/designs/${b.id}`, f) : call<DesignFull>('POST', '/api/designs', f)
  },
  tagDesign: (id: number, b: { name?: string; series_id?: number | null; tags?: string[] }) => call<DesignRow>('PATCH', `/api/designs/${id}`, b),
  learnOffer: (contentId: number) => call<LearnOffer>('GET', `/api/brand/learn/${contentId}`),
  learnApply: (contentId: number, ids: string[], platform = '') => call<BrandState & { changed: string[] }>('POST', `/api/brand/learn/${contentId}`, { ids, platform }),
  learnDismiss: (contentId: number) => call<{ ok: boolean }>('POST', `/api/brand/learn/${contentId}/dismiss`),
  notLikeUs: (b: { content_id: number; reasons: string[]; note?: string; platform?: string }) => call<BrandState & { rev: number }>('POST', '/api/brand/not-like-us', b),
  reachEntry: (entryId: number) => call<Reach>('GET', `/api/reach/entry/${entryId}`),
  reachLast: () => call<{ last: Reach | null; change?: { peak_live: number | null; views: number | null; title: string } | null }>('GET', '/api/reach/last'),
  deleteDesign: (id: number) => call<{ ok: boolean; kept_image: boolean }>('DELETE', `/api/designs/${id}`),
  setKeep: (id: number, keep: boolean) => call<Media>('PUT', `/api/library/${id}/keep`, { keep }),
  moveMedia: (id: number) => call<Media>('POST', `/api/library/${id}/offload`),
  restoreMedia: (id: number) => call<Media>('POST', `/api/library/${id}/restore`),
  renameMedia: (id: number, title: string) => call<Media>('PATCH', `/api/library/${id}`, { title }),
  setAlt: (id: number, alt: string) => call<Media>('PATCH', `/api/library/${id}`, { alt }),
  ask: (q: string) => call<AskResult>('GET', `/api/ask/search?q=${encodeURIComponent(q)}`),
  askAi: () => call<AskView>('GET', '/api/ask/ai'),
  saveAskAi: (b: { provider?: string; api_key?: string; base_url?: string; model?: string; monthly_cap?: number; rate_in?: number; rate_out?: number }) => call<AskView>('PUT', '/api/ask/ai', b),
  removeAskKey: () => call<AskView>('DELETE', '/api/ask/ai/key'),
  askModels: (b: TryBody) => call<ModelList>('POST', '/api/ask/ai/models', b),
  testAsk: (b: TryBody) => call<TryResult>('POST', '/api/ask/ai/test', b),
  pictureModels: (b: TryBody) => call<ModelList>('POST', '/api/studio/images/models', b),
  testPictures: (b: TryBody) => call<TryResult>('POST', '/api/studio/images/test', b),
  askPlan: (text: string) => call<AskPlan & AskView>('POST', '/api/ask/plan', { text }),
  doPlan: (id: number) => call<AskPlan>('POST', `/api/ask/plans/${id}/do`),
  undoPlan: (id: number) => call<AskPlan>('POST', `/api/ask/plans/${id}/undo`),
  dismissPlan: (id: number) => call<AskPlan>('POST', `/api/ask/plans/${id}/dismiss`),
  pictures: () => call<PictureView>('GET', '/api/studio/images'),
  savePictures: (b: { api_key?: string; base_url?: string; model?: string; no_faces?: boolean; no_text?: boolean; guidelines?: string; monthly_cap?: number }) => call<PictureView>('PUT', '/api/studio/images', b),
  removePictureKey: () => call<PictureView>('DELETE', '/api/studio/images/key'),
  enhancePicturePrompt: (b: PictureBrief) => call<PictureSuggestion>('POST', '/api/studio/images/enhance', b),
  makePictures: (b: PictureBrief & { shape: string; count: number }) => call<PictureView & { items: Media[] }>('POST', '/api/studio/images/generate', b),
  archive: (id: number) => call<Content>('POST', `/api/content/${id}/archive`),
  restore: (id: number) => call<Content>('POST', `/api/content/${id}/restore`),
  deleteContent: (id: number) => call<{ ok: boolean; files_removed: number; files_kept: number }>('DELETE', `/api/content/${id}`),
  series: () => call<Series[]>('GET', '/api/series'),
  createSeries: (b: SeriesBody) => call<Series>('POST', '/api/series', b),
  changeSeries: (id: number, b: Partial<SeriesBody> & { active?: boolean }) => call<Series>('PATCH', `/api/series/${id}`, b),
  deleteAllArchived: () => call<{ ok: boolean; deleted: number; kept: number; files_removed: number }>('POST', '/api/content/delete-archived'),
  bin: () => call<BinItem[]>('GET', '/api/bin'),
  restoreFromBin: (kind: BinItem['kind'], id: number) => call('POST', `/api/bin/${kind}/${id}/restore`),
  planServices: () => call<PlanService[]>('GET', '/api/postplan/services'),
  makePosts: (broadcast_id: number, parts: string[]) => call<PlanProgress>('POST', '/api/postplan/run', { broadcast_id, parts }),
  setPostPlan: (id: number, plan: PostPlan) => call<Series>('PUT', `/api/series/${id}/post-plan`, plan),
  removeSeries: (id: number) => call('DELETE', `/api/series/${id}`),
  streambox: () => call<Streambox>('GET', '/api/streambox'),
  newStreamboxKey: (label: string) => call<SbNewKey>('POST', '/api/streambox/keys', { label }),
  setStreamboxHost: (host: string) => call<{ address: string | null; host: string | null }>('PUT', '/api/streambox/host', { host }),
  r2: () => call<R2View>('GET', '/api/streambox/r2'),
  saveR2: (b: { account_id: string; bucket: string; prefix: string; key_id?: string; secret?: string }) => call<R2View>('PUT', '/api/streambox/r2', b),
  removeR2: () => call<R2View>('DELETE', '/api/streambox/r2'),
  testR2: () => call<{ ok: boolean }>('POST', '/api/streambox/r2/test'),
  retryR2: (feedId: number) => call<SbFeed>('POST', `/api/streambox/feeds/${feedId}/r2`),
  revokeStreamboxKey: (id: number) => call('DELETE', `/api/streambox/keys/${id}`),
  removeFeed: (id: number) => call('DELETE', `/api/streambox/feeds/${id}`),
  retargetFeed: (id: number, b: { slot_id?: number | null; library?: boolean }) => call<SbFeed>('PUT', `/api/streambox/feeds/${id}/target`, b),
  useEarlier: (slotId: number, contentId: number) => call<{ content_id: number }>('POST', `/api/streambox/slots/${slotId}/earlier`, { content_id: contentId }),
  saveSlotDetails: (slot: Slot, title: string | null, description: string | null, speaker?: string | null) =>
    call<Slot>('PATCH', `/api/series/slots/${slot.id}/details`, { expected_key: slot.details_key, title, description, speaker }),
  useSlot: (id: number, content_id: number, review?: { expected_key: string; expected_rev: number; apply_details?: boolean; approve?: boolean } & Partial<ReviewCheck>) =>
    call<Slot>('POST', `/api/series/slots/${id}/use`, { content_id, ...review }),
  skipSlot: (id: number) => call<Slot>('POST', `/api/series/slots/${id}/skip`),
  reopenSlot: (id: number) => call<Slot>('POST', `/api/series/slots/${id}/reopen`),
  tagSeries: (contentId: number, seriesId: number | null) => call<Content>('PUT', `/api/content/${contentId}/series`, { series_id: seriesId }),
  calendar: () => call<Entry[]>('GET', '/api/calendar'),
  schedule: (b: { website?: Website; content_id: number; rev: number; scheduled_at: string; destinations: number[]; privacy?: string }) =>
    call<Entry & { warnings?: string[] }>('POST', '/api/calendar', b),
  acknowledgeEntry: (id: number, undo = false) => call<Entry>('POST', `/api/calendar/${id}/acknowledge`, { undo }),
  retryEntry: (id: number) => call('POST', `/api/calendar/${id}/retry`),
  resolve: (id: number, channel: number, decision: 'sent' | 'resend') =>
    call<Entry>('POST', `/api/calendar/${id}/deliveries/${channel}/resolve`, { decision }),
  channels: () => call<Channel[]>('GET', '/api/channels'),
  providers: () => call<Provider[]>('GET', '/api/channels/providers'),
  addChannel: (b: { provider: string; name: string; external_id: string; token?: string; secrets?: Record<string, string> }) =>
    call<Channel>('POST', '/api/channels', b),
  checkChannel: (id: number) => call<Channel>('POST', `/api/channels/${id}/check`),
  editChannel: (id: number, b: { name?: string; token?: string; secrets?: Record<string, string> }) => call<Channel>('PATCH', `/api/channels/${id}`, b),
  channelUsage: (id: number) => call<ChannelUsage>('GET', `/api/channels/${id}/usage`),
  removeChannel: (id: number) => call<{ ok: boolean; entries_changed: number; entries_cancelled: number }>('DELETE', `/api/channels/${id}`),
  removeApp: (p: 'google' | 'facebook') => call('DELETE', `/api/connect/apps/${p}`),
  connectApps: () => call<ConnectApps>('GET', '/api/connect/apps'),
  setGoogleApp: (b: { client_id: string; client_secret: string }) => call('PUT', '/api/connect/apps/google', b),
  setFacebookApp: (b: { app_id: string; app_secret: string }) => call('PUT', '/api/connect/apps/facebook', b),
  startConnect: (p: 'youtube' | 'facebook') => call<{ url: string }>('POST', `/api/connect/${p}/start`),
  pendingPages: (nonce: string) => call<{ pages: { id: string; name: string }[] }>('GET', `/api/connect/facebook/pending/${nonce}`),
  pickPage: (pending: string, page_id: string) => call<Channel>('POST', '/api/connect/facebook/pick', { pending, page_id }),
  broadcast: (entryId: number) => call<Broadcast>('GET', `/api/broadcasts/${entryId}`),
  runChecks: (entryId: number) => call('POST', `/api/broadcasts/${entryId}/checks`),
  liveRoom: () => call<{ broadcast: LiveRoomData | null }>('GET', '/api/live'),
  stopDestination: (entryId: number, channelId: number) => call('POST', `/api/live/${entryId}/destinations/${channelId}/stop`),
  rejoinDestination: (entryId: number, channelId: number) => call('POST', `/api/live/${entryId}/destinations/${channelId}/rejoin`),
  planB: (entryId: number) => call<PlanBKit>('GET', `/api/planb/${entryId}`),
  preparePlanB: (entryId: number) => call<{ ready: boolean }>('POST', `/api/planb/${entryId}/prepare`),
  sentByHand: (entryId: number, channel_ids: number[], url?: string, expected_rev?: number) => call<{ ok: boolean; status: string }>('POST', `/api/planb/${entryId}/sent-by-hand`, { channel_ids, url: url || null, expected_rev }),
  limits: () => call<LimitsReport>('GET', '/api/limits'),
  storage: () => call<StorageReport>('GET', '/api/storage'),
  saveStorage: (b: { offload_days: number; offload_when_full: boolean; r2_budget_gb: number }) => call<StorageReport>('PUT', '/api/storage', b),
  tidyR2: () => call<StorageTidy & { ok: boolean }>('POST', '/api/storage/r2/tidy'),
  measureR2: () => call<{ ok: boolean; error: string | null; bytes: number | null }>('POST', '/api/limits/r2/measure'),
  offsite: () => call<OffsiteState>('GET', '/api/offsite'),
  offsiteEnable: () => call<OffsiteState & { recovery_key: string }>('POST', '/api/offsite/enable'),
  offsiteOff: () => call<OffsiteState>('DELETE', '/api/offsite'),
  offsiteRun: () => call<OffsiteState>('POST', '/api/offsite/run'),
  offsiteVerify: () => call<OffsiteState & { result: { database: string; organizations: number; key: boolean } }>('POST', '/api/offsite/verify'),
  cutover: () => call<{ ready: boolean; rows: { key: string; label: string; state: 'ok' | 'todo' | 'warn'; detail: string; fix: string }[] }>('GET', '/api/cutover'),
  heartbeatSettings: () => call<{ token_set: boolean; env_token: boolean }>('GET', '/api/heartbeat/settings'),
  heartbeatMake: () => call<{ token: string }>('POST', '/api/heartbeat/token'),
  heartbeatForget: () => call('DELETE', '/api/heartbeat/token'),
  liveComments: () => call<LiveComments>('GET', '/api/live/comments'),
  liveCommentSettings: (b: { on?: boolean; prayer_chat_id?: string }) => call<{ on: boolean; prayer_chat_set: boolean }>('PUT', '/api/live/comments/settings', b),
  markPrayer: (id: number, on: boolean) => call('PUT', `/api/live/comments/${id}/prayer`, { on }),
  sendPrayer: (id: number) => call('POST', `/api/live/comments/${id}/send-prayer`),
  replyComment: (id: number, text: string, checked = false) => call<LiveCommentRow>('POST', `/api/live/comments/${id}/reply`, { text, checked }),
  stopBroadcast: (entryId: number) => call('POST', `/api/broadcasts/${entryId}/stop`),
  closeBroadcast: (entryId: number) => call('POST', `/api/broadcasts/${entryId}/close`),
  changeEntry: (id: number, b: Record<string, unknown>) => call<Entry>('PATCH', `/api/calendar/${id}`, b),
  addons: () => call<AddonToken[]>('GET', '/api/addons'),
  createAddon: (b: { name: string; scopes: string[]; kinds: string[] }) => call<AddonToken>('POST', '/api/addons', b),
  revokeAddon: (id: number) => call<AddonToken>('DELETE', `/api/addons/${id}`),
  bundled: () => call<Bundled[]>('GET', '/api/addons/bundled'),
  turnOn: (slug: string) => call<Bundled>('POST', `/api/addons/bundled/${slug}`),
  turnOff: (slug: string) => call<Bundled>('DELETE', `/api/addons/bundled/${slug}`),
  saveAddonSettings: (slug: string, b: { provider: string; model: string; base_url: string; api_key: string | null }) =>
    call<Bundled>('PUT', `/api/addons/bundled/${slug}/settings`, b),
  jobKinds: () => call<string[]>('GET', '/api/jobs/kinds'),
  clipProfile: (id: number) => call<{ style: 'speaker' | 'study'; video: boolean }>('GET', '/api/content/' + id + '/clip-profile'),
  makeClip: (contentId: number, b: { pan?: number; start: number; end: number; format: string; captions: boolean }) =>
    call<{ job_id: number; status: string }>('POST', `/api/content/${contentId}/clip`, b),
  forceJob: (id: number) => call<Job>('POST', `/api/jobs/${id}/force`),
  createJob: (kind: string, subject: Record<string, unknown>, payload?: Record<string, unknown>) => call<Job>('POST', '/api/jobs', { kind, subject, ...(payload ? { payload } : {}) }),
  jobs: () => call<Job[]>('GET', '/api/jobs'),
  brand: () => call<BrandState>('GET', '/api/brand'),
  startBrand: () => call<BrandState>('POST', '/api/brand/draft'),
  /** Adds a post as an example to the brand voice's open draft (starting one if needed). An Admin still approves the version. */
  teachVoice: async (text: string, platform: string) => {
    let st = await call<BrandState>('GET', '/api/brand')
    if (!st.draft) st = await call<BrandState>('POST', '/api/brand/draft')
    const d = st.draft!
    const have = [...(d.data.examples ?? [])]
    if (have.some((x) => x.text.trim() === text.trim())) return 'already'
    if (have.length >= 4) throw new ApiError(409, 'The four example slots are full. Remove one in Brand voice first.')
    return call<BrandState>('PATCH', '/api/brand/draft', { data: { ...d.data, examples: [...have, { platform, text }] }, expected_edits: d.edits }).then(() => 'added')
  },
  saveBrand: (data: BrandData, expected_edits: number) => call<BrandState>('PATCH', '/api/brand/draft', { data, expected_edits }),
  discardBrand: () => call<BrandState>('DELETE', '/api/brand/draft'),
  approveBrand: (rev: number, edits: number) => call<BrandState>('POST', '/api/brand/draft/approve', { rev, edits }),
  alerts: () => call<AlertRow[]>('GET', '/api/alerts'),
  dismissAlert: (id: number) => call('DELETE', `/api/alerts/${id}`),
  clearAlerts: (b: { kind?: AlertKind; older_than_days?: number }) => call<{ removed: number }>('POST', '/api/alerts/clear', b),
  alertSettings: () => call<AlertSettings>('GET', '/api/alerts/settings'),
  saveAlertSettings: (b: AlertSettingsIn) => call<AlertSettings>('PUT', '/api/alerts/settings', b),
  testAlert: (b: { outlet?: 'telegram' | 'email'; samples?: boolean }) => call<{ results: Record<string, string> }>('POST', '/api/alerts/test', b),
  telegramChats: (token: string | null) => call<{ chats: TelegramChat[] }>('POST', '/api/alerts/telegram/chats', { token }),
  people: () => call<Person[]>('GET', '/api/people'),
  addPerson: (b: { email: string; name: string; password: string; role: string; send_email?: boolean }) =>
    call<Person>('POST', '/api/people', b),
  setRole: (id: number, role: string) => call<Person>('PATCH', `/api/people/${id}`, { role }),
  editPerson: (id: number, b: { name?: string; role?: string; active?: boolean }) => call<Person>('PATCH', `/api/people/${id}`, b),
  removePerson: (id: number) => call('DELETE', `/api/people/${id}`),
  invites: () => call<Invite[]>('GET', '/api/people/invites'),
  invite: (b: { email: string; name: string; role: string; send_email?: boolean }) => call<Invite>('POST', '/api/people/invites', b),
  inviteMail: () => call<{ ready: boolean; why: string; sender: string }>('GET', '/api/people/mail'),
  revokeInvite: (id: number) => call('DELETE', `/api/people/invites/${id}`),
  inviteInfo: (token: string) => call<InviteInfo>('GET', `/api/invites/${encodeURIComponent(token)}`),
  acceptInvite: (token: string, b: { name: string; password: string }) => call('POST', `/api/invites/${encodeURIComponent(token)}/accept`, b),
  renameMe: (name: string) => call<{ name: string }>('PATCH', '/api/auth/me', { name }),
  changePassword: (current: string, next: string) => call('POST', '/api/auth/password', { current, new: next }),
  getStarted: () => call<{ steps: SetupStep[]; done: number; total: number }>('GET', '/api/getstarted'),
}

export type Transcript = { language: string; segments: { start: number; end: number; text: string }[] }
export const getTranscript = async (mediaId: number): Promise<Transcript> => {
  const r = await fetch(`/api/library/${mediaId}/file`, { credentials: 'same-origin' })
  if (!r.ok) throw new ApiError(r.status, 'Couldn\'t open the transcript')
  return (await r.json()) as Transcript
}

export const can = (me: Me, p: string) => me.permissions.includes(p)

export interface PlayerInfo {
  enabled: boolean
  slug: string | null
  default_slug: string
  embed_url?: string
  watch_url?: string
  hub_address?: string
  snippet?: string
}

export type OffsiteState = {
  enabled: boolean; r2_ready: boolean; last_ok_at: string | null; last_name: string | null; last_error: string | null
  last_verified_at: string | null; local_age_h: number | null; local_count: number
}

/** A failed job's reason in words a person can act on. Older add-ons reported the HTTP library's own text, which names
 *  an internal address and ends with a link to Mozilla's docs; that is turned into one plain sentence. */
export function plainJobError(error: string | null | undefined): string {
  if (!error) return ''
  const http = /HTTPStatusError: (?:Client|Server) error '(\d{3})[^']*' for url '[^']*?(\/api\/[^']*)'/.exec(error)
  if (http) {
    const what = /uploads|derived/.test(http[2]) ? 'the finished video' : /cinematic-video/.test(http[2]) ? "the video's hand-back" : 'a request'
    return `urPost turned down ${what} (${http[1]}). Try again; if it happens again, tell your admin.`
  }
  return error.replace(/\s*For more information check: \S+/g, '').trim()
}
