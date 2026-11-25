# urPost restart: product and UX plan

Nov 25, 2026 · @Stephen Vidal

**Status, Nov 25:** Stephen approved the prototype (version 7). The next step is development; see [Development plan](#development-plan). One choice is waiting for Stephen: which repo the code goes in.

urPost should feel like a calm weekly checklist for a small volunteer team: pick the service, confirm it is ready, and let it go live by itself, then turn that service into posts and thumbnails in a few taps.

## Review and revision, Nov 25

I went back through the plan and the prototype as a volunteer would use them on a Sunday morning, on a phone. Nine gaps came out of it. Each one is now in the prototype.

| Gap found | Change | Where to see it |
| --- | --- | --- |
| Approving Sunday took four taps in two places, and nobody saw it the way viewers would. | One-step review: a YouTube-style preview of title, description and thumbnail with one Approve all, still bound to that exact revision. | Home › Review and approve in one step |
| Nothing covered the hour the service is on air. The team only heard about it afterwards. | Sunday control room: each platform's health, drops and recovery, a running log, live comments with prayer requests marked, stop one platform, end early behind a confirm. | Home › Preview the control room |
| Finding anything meant knowing which tab it lived in. | Ask urPost: one box (Ctrl K, or Ask on phones) that searches everything and turns a typed request into a plan you confirm. | Left rail and phone top bar |
| Posts had to be requested one service at a time. | Each schedule carries a post plan (quotes, clips, reminder, study notes) that drafts itself after airing and waits for an Admin. | Schedule › Posts after it airs |
| Templates guessed at colors and logos. | Brand kit: logos, church colors and fonts that templates, auto-design and AI images start from. | Studio › Brand kit |
| The team never learned whether it worked. | Reach on Home and on each receipt: peak live viewers, replays, average watch, top clip. | Home › Last service |
| No record of who changed what. | Activity feed with filters. | Bell icon |
| Settings had nine tabs in a strip that scrolled sideways; on a phone most were hidden. | A grouped menu (Church, Going live, AI and storage, Housekeeping): a side list on desktop, a menu then a page on phones. | Settings |
| No answer to "what if urPost can't go live?" | Plan B: warnings first, one tap to copy everything, go live by hand, then tell urPost so the receipt is honest. | Control room, Guided tour |

One earlier decision changed: the Settings layout, for the reason in the table. Everything else from Nov 25 stands: an Admin approves, copy uses your own key, the faces switch, streambox recording, schedules and slots, the urpost-hub theme, and the removal rule.

## Who it is for

The users are a church multimedia team of two to six people, mostly volunteers, working from phones and a laptop between Sunday services. One person is usually the producer who schedules; others write posts and design graphics; a pastor or admin approves. None of them want to learn a tool.

Their week, in order:

1. A recorded service is uploaded after Sunday.
2. It is scheduled to premiere as a LIVE stream on YouTube and Facebook at the next service time, with a title, description and thumbnail.
3. During the week, posts (a quote, a clip, a reminder) are drafted from the service and scheduled.
4. At service time, the system goes live unattended and the team gets one message that says whether it worked.

The jobs urPost must do, in priority order:

| Job | What good looks like |
| --- | --- |
| Go live reliably | A recording scheduled once goes live on time, every time, with a clear receipt. A person is only asked when something is unclear. |
| Show readiness | One "Ready to air" status per service: video checked, title, thumbnail, channels, approval. Missing items are listed, not hidden. |
| Make a thumbnail fast | A usable thumbnail in under a minute, from a template or from scratch, editable, reusable next week. |
| Draft posts that sound like the church | Copy and images created from the service, in the church's voice, always approved by a person before sending. |
| Keep voice and templates easy to update | Changing the voice or a template takes under two minutes and never breaks scheduled work. |

## The shape of the app

Five spaces, named for what the team does rather than for system parts. The same five appear as a bottom bar on phones and a left rail on desktop.

| Space | Question it answers | What lives there |
| --- | --- | --- |
| Home | What needs me this week? | Next service countdown, readiness checklist, posts waiting for approval, anything that failed. |
| Services | What goes live, and when? | The recording library, a weekly calendar, a per-service sheet with title, thumbnail, channels, privacy, pre-flight checks and the receipt afterward. |
| Posts | What are we saying this week? | A board of drafts, approved and scheduled posts; the composer with copy, image and channel preview; "Make posts from this service". |
| Studio | Where do graphics come from? | Thumbnail designer, templates, the thumbnail library (everything used before), image generation, brand kit (logo, colors, fonts). |
| Settings | How is it set up? | Channels, brand voice, team and roles, alerts, storage. |

Two cross-cutting ideas keep it simple:

- **One status vocabulary everywhere**: Draft, Needs approval, Approved, Scheduled, Live, Done, Needs a person. Colour is used only for Live (red) and problems (amber and red).
- **A global "+ New"** that offers the four things people start: upload a service, schedule a service, write a post, design a thumbnail.

## Core journeys

Each journey is built to finish in a few taps on a phone.

**1. Schedule a service as live (about 2 minutes).**

1. Tap + New, then Schedule a service. Pick a recording from the library, or upload one straight to storage.
2. The sheet opens with the title and description pre-filled from the recording's transcript and the church's recurring-service template.
3. Pick the thumbnail: the auto-designed suggestion is already attached; tap to edit or swap for one used before.
4. Pick channels (YouTube, Facebook) and privacy; the time defaults to the next Sunday service.
5. A readiness checklist shows what is missing. Approve; the service shows as Scheduled, with pre-flight checks running the day before, an hour before and 15 minutes before.
6. After it airs, the receipt says Ended or Needs a person in plain words, with drops and time off air if any.

**2. Make posts from a service (about 5 minutes).**

1. On the service sheet, tap "Make posts". Choose what to write: a quote post, a clip caption, a mid-week reminder, a blog recap.
2. The AI drafts copy in the church's voice, each with a suggested image (a speaker frame, a quote card, or a generated picture) and a suggested day and time.
3. The team swipes through drafts: edit, regenerate with a hint ("shorter", "more warm"), swap the image, or discard.
4. Approve what is good. Approved posts land on the calendar. Nothing is ever sent without a person's approval of that exact version.

**3. Design a thumbnail (about 1 minute).** Detailed in the Thumbnail studio section.

**4. Update the brand voice (about 2 minutes).** Detailed in the Brand voice section.

**5. When something goes wrong.** One red banner on Home and a message to Telegram or email, in plain words: what happened, what urPost already did, and the one thing a person should do (for example "Facebook refused the start. Tap to retry, or skip Facebook for this service").

## Brand voice

The brand voice stays, but as a short guided profile instead of a long form, because a profile nobody edits goes stale. The existing hub fields (names, speakers, do and don't, phrases, words to avoid, scripture rule, sign-off, emoji and hashtags, per-platform notes, examples, "misheard" transcript fixes) are kept and regrouped into four cards.

| Card | Holds | Why it is easy to update |
| --- | --- | --- |
| Who we are | Church name, speakers, how to name people, scripture style, words to avoid, transcript fixes ("Trabaphire" becomes "Tribe of Fire"). | Each item is a chip you add or remove; no free-form walls of text. |
| How we sound | Three sliders (formal to casual, short to detailed, reverent to energetic), do and don't lists, sign-off, emoji and hashtag habits. | Sliders and examples change the voice; the preview rewrites one sentence live. |
| Per channel | Short notes for Facebook, Instagram, YouTube descriptions, reminders. | One line each, with defaults inherited from the voice. |
| Examples | Posts the team liked, and ones they did not. | A thumbs up or down on any draft saves it as an example in one tap. |

Three rules keep it intuitive:

- **Live preview.** Every change shows a sample post rewritten right away, so people judge the sound, not the settings.
- **Learn from edits.** When a person edits a draft before approving, urPost offers "Teach this to the voice?" and proposes a rule or example. Nothing changes without a tap.
- **Versions and approval.** Voice changes are drafts until an admin approves them; the previous version stays one tap away. AI only ever reads the approved version, and records which version wrote each draft.

## Thumbnail studio

One editor serves three entry points, so manual and automatic design are the same tool at different starting points.

1. **Auto-design.** On any service, urPost builds three candidates from a template: a speaker frame grabbed from the recording (or a library photo), the sermon title, series name and date, brand colors, logo and font. Every candidate opens in the editor.
2. **From a template.** Pick from a template gallery (Title card, Speaker, Bold, Series banner, Quote). Templates are layouts with named slots (title, subtitle, speaker, date, photo, logo), so changing the text re-flows the design.
3. **From scratch.** A blank canvas with text, shapes, images, layers, snapping, undo and redo, in YouTube 16:9, square, portrait and story sizes.

The editor is layered, not locked: auto-designed output is a normal layout that stays fully editable (move, resize, restyle, replace the photo, swap the template while keeping the text).

**Reuse.** Every saved thumbnail goes to the Thumbnail library with its layout, tags, series and where it was used. From the library people can:

- Use as is (re-attach to a new service).
- Duplicate and update (new title and date, same look).
- Save as template (turns the layout into a reusable template with slots).
- Set a series default so every week of a series starts from the same look with only text changing.

Image generation lives here too: "Generate a background" produces four options from a prompt that already includes the brand style, and the chosen one becomes a layer. Generated images are always labeled and never replace a real speaker photo without a tap.

## Cloudflare free tier

Cloudflare takes the storage, the small always-on logic and the AI jobs; the one thing it cannot do is hold a 60-minute RTMP push, so a small player (ffmpeg on the existing VPS or a container) stays for going live.

| Need | Cloudflare piece (verified on your account, Nov 25) | Role in urPost |
| --- | --- | --- |
| Recordings, thumbnails, generated images | A new R2 bucket (the existing one belongs to n8n). 10 GB, 1M writes and 10M reads a month, no egress fees | Browser uploads straight to R2 with multipart signed URLs, which avoids the 100 MB tunnel limit. The live player pulls from R2. |
| App and API | Pages + one Worker (5 of your Workers exist; the app adds one) | Pages serves the web app; the Worker is the thin API. Each request must stay under 10 ms CPU, so it only reads and writes rows and signs URLs. |
| Data | D1 (0 used, 5 GB, 100,000 writes a day) | Services, posts, voice versions, templates, job rows. Additive migrations only. |
| Timers and jobs | One Cron Trigger (5 per account) that runs every minute, plus a job table in D1 | Queues are paid, so a single cron tick finds due work: pre-flight, "post is due", transcription requests. |
| Transcription | Your existing `transcribe` Worker | Called with a signed R2 link; returns transcript and captions, stored back in R2. |
| Copy drafts | Your own AI key, kept as a Worker secret | Posts in the brand voice. Calls are made from a Worker with the key sealed, never shown in the app. |
| Image generation | Your own key first; Workers AI image model as an optional free backup (10,000 units a day, shared with everything else) | Backgrounds and quote-card art, with a face toggle (below). |
| Sign-in | Access is unconfirmed (onboarding not completed). Fallback: sign-in with Google through the Worker | Team login and the single Admin approver role. |
| Live push | Existing VPS (ffmpeg); Containers need Workers Paid | Pulls the recording from R2 and plays it to YouTube and Facebook at the clock's position. |

Capacity note: 10 GB holds only a handful of full-quality services, so the plan keeps masters on the NAS or the VPS and uses R2 for working copies, thumbnails, clips and anything the player needs for the next two weeks. Old recordings move out after they air, as the current offload feature already does.

Rules carried over from the hub: approvals bind to an exact revision, secrets are sealed and never shown, schema changes are additive, a slot starts once, nothing posts twice, and a post more than 2 hours late is held for a person.

## Decisions from Stephen, Nov 25

- **Approval:** an Admin approves services, posts and voice versions. The prototype now shows Admin as the only approver.
- **Platforms:** Facebook and Instagram posting ship in phase 3.
- **Faces in images:** allowed, with an "Only backgrounds and typography" switch in Settings that blocks faces in every generated image.
- **Copy AI:** your own key.
- **What your limits change:** no Queues (one cron plus a D1 job table), 10 ms Worker CPU (transcription, images and AI calls stay off the request path), one bucket for urPost, and a Google sign-in fallback until Access is set up.

## Recording straight from the streambox

The streambox sends its RTMP feed to urPost instead of a person uploading a file. urPost records it and attaches it to a service slot that already has its title, description and date, so the only manual step left is approval.

**How the feed gets in.** Cloudflare's free plan has no RTMP ingest (Stream Live is paid) and a tunnel can't carry RTMP unless the box runs cloudflared. So a small RTMP receiver (MediaMTX) runs on the VPS on port 1935, beside the live player. It saves the feed with `-c copy` (no re-encoding, so the 1 vCPU barely notices), checks it is H.264/AAC, then copies it to R2 and the NAS.

**How a recording finds its slot.**

1. A person makes slots ahead of time (or the weekly series makes them): date, title, description, series, channels.
2. Each slot shows its own streambox address and key, plus one standing "weekly" key the box keeps permanently.
3. When a feed arrives on the standing key, urPost matches it to the open slot recorded that day. It asks a person only when two slots match or none does ("Bind to Dec 6, or make a new slot?").
4. A per-slot key always binds to that slot, with no guessing.
5. Once the feed ends and the file is checked, transcription, description draft and thumbnail auto-design start by themselves. The slot moves to "Needs approval".

**Ways it gets better from here.**

| Idea | What it saves | Phase |
| --- | --- | --- |
| Watch the incoming feed: alert if nothing arrives within 10 minutes of the expected start, or the bitrate drops | Finding out on Monday that nothing recorded | 1 |
| Auto-trim: cut the pre-roll and dead air at the start and end, shown as a suggestion a person accepts | Manual trimming | 2 |
| Chapters and clip ideas from the transcript, ready when the recording lands | Scrubbing through an hour of video | 3 |
| One push, many places: the box sends one feed to urPost, which records and also relays live to YouTube and Facebook | Upload bandwidth at church; the box no longer needs each platform's key | Later, after a rehearsal |
| Keep the box's own SD recording as a backup and accept it as a normal upload if the feed failed | Losing a service to a network drop | 1 |
| Rehearse the box: a 30-second test push from the slot page that confirms video, audio and codec | Surprises on Sunday morning | 1 |

**Open:** which streambox model is it, and can it push RTMPS or only RTMP? Can it hold two destinations at once? The answers decide whether the box keeps streaming direct while it also records to urPost.

### Recording cadence, choosing the slot, and missed weeks (Stephen, Nov 25)

**Cadence.** Settings › Streambox › Recording to live sets, per schedule, when a recording made during it airs as LIVE: the next one a week later (default), two or three weeks later, or hold it and ask. A feed is matched to the schedule running when it arrives (within 2 hours of its start). A feed outside every schedule waits in the library and asks.

**Choosing per feed.** The Streambox card on Home and Services says where the next feed will go and why (for example, tonight's Wednesday Bible Study goes to Wed, Dec 2). Change where it goes lets a person pick any waiting service or open slot, or keep it in the library, for that one feed; Back to the cadence undoes it. The same picker works while a feed is recording. The cadence itself is unchanged.

**Missed weeks.** If a feed never arrives, the slot it was meant to fill stays empty. urPost alerts the team (app and Telegram) and offers two actions: use an earlier recording (same schedule first, then others; its title and description become a new draft that an Admin approves, and the original receipt is untouched) or skip that week.

## Recurring schedules and slots

Admins set up schedules once, and each schedule puts slots on the calendar with the stream details already filled in. A person taps a date, checks the prefilled details, changes what is different that week, and saves.

| Schedule field | What it does |
| --- | --- |
| Type: Service, Study or Special | Sets the calendar color and the default look. Special defaults to one date. |
| Repeats: every week on a weekday, or one date | Weekly schedules fill the calendar ahead (5 weeks in the prototype); a one-date schedule makes a single slot. |
| Time (Eastern), channels, privacy | Copied into every slot. |
| Default title, speaker, series, description | `{date}` in the description becomes that slot's date. |
| Thumbnail layout | The template auto-design uses for this schedule's slots. |
| Pause | Stops new slots; filled slots stay. |

A filled slot is a normal service with no recording yet. The streambox feed for that day attaches to it by itself, or a person adds a file later. Approval rules do not change: an Admin approves the exact title, description and thumbnail.

## Themes

The urPost Hub look is the default: warm off-white surfaces, teal primary (#0E6B73), Young Serif titles, Instrument Sans text and soft corners, with the hub's own dark palette. Five presets sit beside it, and each one has light and dark versions. Each person picks a theme and Light, Dark or Match device in Settings › Appearance.

| Theme | Character |
| --- | --- |
| urPost Hub (main) | Calm teal, serif titles, light sidebar |
| Navy and Gold | Deep navy sidebar, gold accents |
| Ember | Bold orange, rounded, friendly type |
| Crimson | Clean and modern, sharp corners |
| Cobalt | Crisp blue with a strong sidebar |
| Forest | Quiet green with serif titles |

Themes change the app only. Thumbnails and posts keep the church's brand colors.

## Anything made can be removed

Stephen's rule: everything a person creates has a Remove. Every removal shows a plain confirm that says what happens next. Then a toast offers Undo, and the item waits 30 days in Settings › Recently removed, where it can be restored or deleted for good.

| Item | Where to remove it | What removing does | Refused when |
| --- | --- | --- | --- |
| Service or filled slot | Service sheet | Leaves the calendar, the slot opens again, and urPost takes down the platform events it made | It is on air, or the streambox is recording into it |
| One date of a schedule | The open slot's sheet (Skip this date) | That date leaves the calendar; the schedule carries on | Never |
| Schedule | Schedule sheet | Its open slots go; filled slots stay as services | Never |
| Post | Post sheet | A scheduled post won't send; a sent post stays on the platform and only urPost's copy goes | It is being sent at that moment |
| Thumbnail or design | Thumbnail sheet | Upcoming services that used it need a new one (and approval again); receipts keep its name | Never |
| Person | Settings › Team | Signed out at once; what they made stays | It is you, or the last Admin |
| Channel | Settings › Channels | urPost signs out, it comes off upcoming services, posts and schedules; receipts keep its name | It is on air |
| Alert destination | Settings › Alerts | Alerts stop going there | Never |
| Brand voice example or old version | Brand voice | Changes the draft voice, which an Admin approves; the live version can't be removed | It is the live version |

Removing never erases a receipt or rewrites an approved revision, so the history of what went out stays true. Recordings that are removed keep their file in the bin for 30 days; the NAS copy is untouched.

## Ask urPost: an assistant on a short leash

Recommendation: build it, as a helper that shows a plan and waits for you to tap Do it. Not an agent that acts on its own.

It works in three layers, cheapest first:

1. **Search and suggestions, free.** Typing searches services, posts, thumbnails, schedules and settings in the browser. No AI call.
2. **Understanding a sentence, one small AI call** with your own key. The Worker sends the sentence, the short list of actions urPost has, and only the data that request needs (for example the open slots for the next five weeks). The model answers with one structured action, never text that runs.
3. **Doing it, only after a tap.** The app shows the plan in plain words. Nothing happens until a person taps Do it. Then the normal API runs it with that person's permissions, with Undo and an Activity entry under their name.

What it can do first: set up a slot from a schedule ("Wednesday study Dec 9 with Pastor Elaine, unlisted"), make posts from a service, auto-design a thumbnail, move a post time, and answer "what's left for Sunday?". What it can never do, and this is not a setting: approve, go live, end a stream, remove people or channels, or delete for good. Those stay a person's tap, so the rule that only people approve, and only an exact revision, still holds.

**Cost.** At Anthropic's published price for its small model, Claude Haiku 5.5 ($0.10 per million tokens in, $0.50 out), a request of about 3,000 tokens in and 300 out costs about $0.0005, a twentieth of a cent. A busy month of 200 requests is about $0.10. Even a mid-size model (Claude Sonnet 5.5, $2 and $10) would be about a cent a request, or $2 a month. Waiting for the AI does not count against the Worker's 10 ms CPU limit. So money is not the risk; trust is, which is why it proposes instead of acting. A monthly cap (default $2) stops sentence reading at the limit while search and the buttons keep working. These are estimates from token counts, not measured bills.

What I would not build: a chat window that holds long conversations, or an agent that loops through several steps by itself. They cost more, are harder to trust, and the team's requests are short commands.

## Sunday control room

It opens on the team's phones at start time, or from Home. For each platform it shows on air or reconnecting, viewers, drops, time off air, and how far behind the service clock it is, plus a plain log of what happened. A person can stop one platform or rejoin it at the clock, and end early behind a confirm that says it can't be undone. It reads the health the broadcast engine already saves every 10 seconds, so it adds no load to the VPS.

Live comments from YouTube and Facebook show beside it, with prayer requests marked so none are missed and a Send to prayer team button (Telegram, first name only). Reading YouTube live chat spends API quota against the channel's daily allowance, so it polls only while on air, every 10 to 15 seconds; check the quota before turning it on. Facebook comments come through the Page login already connected.

Plan B is linked from here. If urPost can't go live, pre-flight warns first and the one-minute Cloudflare tick also checks the VPS heartbeat. Copy for Plan B gives the approved recording, title, description and thumbnail; the team goes live from YouTube Studio or OBS on the church PC, then marks it Sent by hand so the receipt is honest.

## Ideas beyond the brief

| Idea | Why it helps | Phase |
| --- | --- | --- |
| One-step approval | An Admin signs off what viewers will see in one tap | 1 |
| Rehearsal mode | Run any service unlisted to a test channel the Thursday before | 1 |
| Install as an app | Home-screen app on phones with push alerts for drops and approvals | 2 |
| Ask urPost | One box to find or do anything | 2 (search), 3 (sentences) |
| Post plans per schedule | A week of posts drafts itself after every service | 3 |
| Captions and alt text | Burned-in captions on every clip, alt text on every image | 3 |
| Sunday control room and prayer requests | Watch it live; prayer requests reach the prayer team in seconds | 4 |
| Replay tidy-up | Chapters from the transcript, a link to the study notes, the replay added to the series playlist | 6 |
| Weekly digest | A Monday message to the team: reach, what's scheduled, what's waiting | 6 |
| Assignments | "Dana: thumbnail for Dec 6" shows in her Needs you | 6 |
| Guest speaker link | A no-login link where a guest sends their photo, bio and sermon title | 6 |
| Transcript search | Find every sermon that mentioned a verse or topic (D1 full-text search, free) | 6 |
| First-run setup | A 10-minute checklist for a new church: channels, streambox, brand kit, first schedule | 6 |
| Spanish captions | Translated captions and posts | Later |

## Build phases

The existing repos hold working pieces (broadcast engine, publisher, brand voice versions, designer, add-on contract, offload). This is a restart of the experience, not of everything under it: the new front end is built first against the same rules, and old engines are ported behind it only when each is needed.

| Phase | Delivers | Done when |
| --- | --- | --- |
| 0. Prototype | Clickable shell of every screen with sample data. The Nov 25 revision adds Ask urPost, the control room, one-step review, post plans, brand kit, reach, Activity and Plan B. | Stephen and the team walk it and mark what to change. |
| 1. Services | Streambox recording and uploads, schedules and slots, readiness, one-step approval, rehearsal mode, receipts. Reuse the broadcast engine unchanged. | A rehearsal goes live from the new UI. |
| 2. Thumbnails and shell | Studio, templates, brand kit, auto-design, library and reuse; Ask search; Activity; installable app with push alerts. | Every service has an approved thumbnail in under a minute. |
| 3. Posts, voice and Ask | Brand voice, post plans, drafts, images, captions and alt text, Facebook and Instagram sending; Ask understands sentences. | A week of posts made from one service with no copy-paste. |
| 4. Sunday control room | Live health, stop and rejoin, end early, comments with prayer requests, Plan B and the heartbeat check. | The team runs a rehearsal from the control room. |
| 5. Cutover | One real church service from the new app, then retire the old paths. | A clean live service, as the existing rule requires. |
| 6. After Sunday | Reach on receipts, replay tidy-up, weekly digest, assignments, guest link, transcript search, first-run setup. | The team stops opening YouTube Studio during the week. |

What to keep from the repos: the broadcast engine and its reliability lessons, the publisher's no-double-send rules, brand voice versioning and approval, the designer's canvas model, and the add-on contract for transcription and AI. What to drop: the many-tab navigation and the settings-heavy screens.

## Development plan

The prototype is approved, so this section turns it into work.

### What was approved

- **Home:** this week, the readiness checklist, one-step review, Needs you, reach from the last service, and the Streambox card.
- **Services:** upcoming, past, calendar and schedules (Service, Study, Special) with post plans and open slots. The Streambox card shows where the next feed goes by the cadence, lets you change it for one feed, and raises missed-week alerts.
- **Posts:** drafts from the transcript, approvals bound to a revision, AI images with the faces switch.
- **Studio:** thumbnail library, templates, auto-design, the designer, brand kit and images.
- **Settings, as a grouped menu:** brand voice, team, channels, streambox and cadence, alerts, AI and images, Ask urPost, Cloudflare and storage, appearance (six themes, each light and dark), recently removed.
- **Everywhere:** Ask urPost, the Sunday control room, Activity, Plan B, and remove with Undo and a 30-day bin.

### Where the code lives (waiting on Stephen)

Recommendation: build it in **urpost-core**, which is already version controlled with tests and auto-deploy. This changes one thing from the Cloudflare section above, which had a Worker and D1 as the app's database. Looking at it for development, core already does most of this plan with tests: weekly series (schedules), approvals bound to revisions, Facebook, Instagram and YouTube posting, the live engine (proven on the church channels Oct 13 and Oct 20), the designer and thumbnails, brand voice versions, the transcript, drafts and clips add-ons, alerts, remove and edit, the website player, NAS offload, and uploads past Cloudflare's 100 MB limit. Rebuilding that in a Worker limited to 10 ms of CPU would mean a long rewrite and two databases to keep in step.

So core stays the one database and engine on the VPS. Cloudflare does what it does well for free: a new R2 bucket for working copies and the player's reads (zero egress), the existing transcribe Worker as a transcript provider, Workers AI as the image backup, and one cron as an outside heartbeat that alerts if the VPS goes quiet. Sign-in stays core's own login with the Admin role, so Cloudflare Access isn't needed. If Stephen picks a new repo instead, this section and the Cloudflare table change.

### Layout in urpost-core

- `web/`: rebuilt to the prototype. New shell (left rail, phone bottom bar, sheets, Ask), screens Home, Services, Posts, Studio and Settings, and the urpost-hub theme plus five presets.
- `server/urpostcore/`: new pieces are streambox ingest (MediaMTX tells core when a feed starts and ends; core matches the series and applies the cadence), schedule type and one-date schedules on series (additive columns), missed-feed alerts, one-step approval, a removal bin, Ask (search, then plans), live control endpoints, a comments reader, and an R2 storage backend.
- `deploy/`: MediaMTX beside core in Compose (RTMP port 1935), R2 settings in `private.env`.
- `docs/restart/`: a copy of this plan and the approved prototype.

### Milestones

| Milestone | Delivers | Done when |
| --- | --- | --- |
| M1. New shell and Services | Themes, navigation, Home, Services (list, calendar, schedules on core's series), one-step review, remove with Undo and the bin | The team schedules a rehearsal from the new app |
| M2. Streambox | MediaMTX on the VPS, recording without re-encoding, cadence per schedule, choose the slot per feed, missed-week alerts, copy to R2 and the NAS | A real Sunday feed is recorded and attached with no upload |
| M3. Studio | Brand kit, templates, auto-design on the existing designer, library reuse | An approved thumbnail in under a minute |
| M4. Posts, voice and Ask | Post plans per schedule, drafts with your own key, images with the faces switch, Facebook and Instagram sending, Ask search then sentences | A week of posts from one service with no copy-paste |
| M5. Control room | Live health, stop and rejoin, end early, comments with prayer requests, Plan B, the heartbeat cron | The team runs a rehearsal from the control room |
| M6. Cutover | One real church service from core with the new app, then retire urpost-hub and the old pipeline | A clean live service |
| M7. After Sunday | Replay tidy-up, weekly digest, assignments, guest link, transcript search, first-run setup | The team stops opening YouTube Studio during the week |

This is the build phases table above, reordered so the streambox comes right after the shell: it removes the most manual work.

### First tasks (M1)

1. Put this plan and the prototype in `docs/restart/` (in the first pull request).
2. Theme tokens and the new shell in `web/`.
3. Home "This week" on the existing APIs.
4. Services screens on core's series, plus schedule type and one-date schedules.
5. One-step approval: approve a revision and its thumbnail together, still one exact revision.
6. The removal bin: Undo and Recently removed for 30 days, building on core's archive.

### How we work

Each change gets a branch, tests (`pytest` and the web build) and a pull request; it merges only when Stephen says so. Every screen is checked at phone and desktop width, light and dark. Rehearsals go to test channels only, never the church channels.

### Still open

- The streambox model, whether it can send RTMPS, and whether it can send to two places at once (needed for M2).
- A new R2 bucket and an API token for it (Stephen creates these at M2).
- YouTube live chat quota on the church channel (check before M5).

## Questions answered

- Which other Cloudflare features do you have on the free plan? Send the list and I will fit them in. Verified against my account rather than a brochure — here's what's on it, and what the free plan actually allows.

  **Provisioned right now**

  \- **3 zones** — nsystems.live, vectorhost.net, vidalstudios.com

  \- **5 Workers** — transcribe, derby-site, vidal-redirect, vs-preview, vs-sites

  \- **7 Pages projects** — container-estate, overkill, scrapgame, scrap-overview, nas-audit, armored-frontier, hamlet-g1

  \- **26 tunnels** — the whole cloudflared estate, all free

  \- **1 R2 bucket** — `ngaged-n8n-bucket`

  \- **1 Turnstile widget** — vidalstudios-contact

  \- **0 D1 databases, 0 KV namespaces, 0 Queues** — available, unused

  **Free-plan limits, per product**

  \- **Workers** — 100,000 requests/day, 10 ms CPU per invocation, 128 MB memory, 50 subrequests per request, 6 concurrent outbound connections, 20,000 static asset files per version

  \- **Cron Triggers** — 5 per account (this is why scheduled jobs are scarce)

  \- **Pages** — unlimited static requests and bandwidth; 500 builds/month, one at a time, 20-minute build timeout

  \- **R2** — 10 GB-month storage, 1M Class A ops/month, 10M Class B/month, **zero egress** at any volume

  \- **KV** — 100,000 reads/day, 1,000 writes/day, 1 GB stored, 1,000 namespaces

  \- **D1** — 5 GB storage, 10 databases, 5M rows read/day, 100,000 rows written/day

  \- **Workers AI** — 10,000 neurons/day (\~214 minutes of Whisper, or \~536 minutes of MeloTTS)

  \- **Turnstile** — 20 widgets, unlimited challenges, 10 hostnames each; free

  \- **Email Routing** — free inbound routing; sending from a Worker is limited to verified destination addresses on the free plan

  \- **DNS, SSL/TLS certificates, cache, basic WAF** — free and unmetered in practice

  **Not free, despite looking like it should be**

  \- **Containers** — Workers Paid, $5/mo. This is the wall for anything needing a GPU or a multi-hundred-MB model.

  \- **Stream** and **Images** — paid products. No video hosting, no image resizing pipeline.

  \- **Load Balancing**, **Logpush**, **Argo**, **Waiting Room** — paid.

  \- **Queues** — Workers Paid.

  **The numbers that will actually bite you**

  100k requests/day is \~3M/month, which is generous for these demos but not for a busy API. 10 ms CPU is the real constraint on Workers — it's why heavy processing belongs in Workers AI or a host, not in request-path JavaScript. 5 cron triggers means scheduled work has to be consolidated, and KV's 1,000 writes/day rules it out as a per-request counter.

  **One gap in this list:** Cloudflare Access / Zero Trust has a free tier, but your account token gets `403` on the Access org endpoint — the dashboard onboarding was never completed — so I can't quote your seat allowance from the API. Everything above is read from the account or from the limits pages today.
- Do you want Facebook and Instagram posting in phase 3, or YouTube and Facebook only? Yes I want want Facebook and Instagram posting in phase 3
- Who approves: one pastor or admin, or any of the team? This sets the roles shown in the prototype. an Admin
- Is image generation allowed to put people's faces in graphics, or only backgrounds and typography? allowed to put people's faces in graphics but have a toggle to restrict to only backgrounds and typography
- Which AI provider should write copy: Workers AI, or your own key? my own key
