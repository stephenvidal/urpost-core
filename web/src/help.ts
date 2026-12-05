/** Help for every page and tab, written once. Each topic says what the page is, how to use it, and one sentence for each
 *  kind of person: the modal shows the sentence that fits the signed-in role. Plain words, no jargon. */
export type Topic = {
  title: string
  what: string
  how: string[]
  /** What an owner or admin can do here beyond the steps. */
  admin?: string
  /** What a producer or contributor can do here. */
  producer?: string
  /** What a reviewer, viewer or monitor sees here. */
  limited?: string
  tip?: string
}

export const HELP: Record<string, Topic> = {
  home: {
    title: 'Home',
    what: 'The page to start the week from: what is on air now, the next service, and what needs a person.',
    how: ['Ready to air shows the next service, whether its video, words and thumbnail are approved, and what is missing.', 'This week lists what goes out in the next seven days.', 'Get set up lists the one-time steps; each ticks off by itself and you can hide the list.'],
    admin: 'You can approve what is waiting. Open Review to see the exact words, video and thumbnail, then Approve and go on to the next.',
    producer: 'You can prepare everything, but an Admin approves. Anything waiting for approval is marked so you can ask them.',
    limited: 'You can read everything here. Approving and scheduling belong to Admins and Producers.',
    tip: 'The bell at the top lists alerts, and the magnifier (or Ctrl K) searches everything.',
  },
  services: {
    title: 'Services',
    what: 'Every service and study: what is coming, what has aired, and the weekly schedules that make the dates.',
    how: ['Upcoming shows each date and whether it has an approved recording yet.', 'Past is what already aired, with its receipts.', 'Calendar is the month at a glance.', 'Schedules are the weekly patterns that create the dates.'],
    admin: 'You can add or change schedules and approve a recording so a date can air.',
    producer: 'You can add schedules, attach recordings and schedule one-off services. An Admin approves before anything airs.',
    limited: 'You can see every date and its status. You cannot change the schedule.',
  },
  'services.upcoming': {
    title: 'Upcoming services',
    what: 'The dates that are coming and what each one still needs.',
    how: ['A date waiting for a recording says so. Open it to choose one from Studio, or let the streambox fill it.', 'Open a date to change its title, speaker or time for that week only.', 'A date turns ready once its recording is approved by an Admin.'],
    admin: 'Approve the recording on a date to let it air at its time.',
    producer: 'Attach recordings and edit the details. Ask an Admin to approve.',
    limited: 'Read only.',
  },
  'services.past': {
    title: 'Past services',
    what: 'What already aired, and whether each channel received it.',
    how: ['Open a service to see each channel\'s receipt: ended, interrupted or failed, and any time off air.', 'A held or unknown entry needs a person to decide; it says what to check.'],
    limited: 'Read only for you.',
  },
  'services.month': {
    title: 'Calendar',
    what: 'The month at a glance. Every service, study and post that is scheduled.',
    how: ['Tap a day to see what is on it.', 'Tap an entry to open it.'],
  },
  'services.schedules': {
    title: 'Schedules',
    what: 'A schedule is a weekly pattern, such as the main service. It puts its next four weeks of dates on the calendar with the details already filled in.',
    how: ['New schedule: pick the type, day, time, where it goes live and who can watch.', 'Fill in a default title, speaker and description. {date} becomes each week\'s date.', 'Skip a week with no service; skipping can be undone.', 'Post plan says which posts to draft after each service and when to suggest them.'],
    admin: 'Day, time and channels can be changed at any time; empty future weeks are rebuilt.',
    producer: 'You can add and change schedules. Removing one is undoable for 30 days under Settings › Recently removed.',
    limited: 'You can read the schedules. You cannot change them.',
    tip: 'The usual day, time and name come from Settings › Church details.',
  },
  live: {
    title: 'Control room',
    what: 'The page to keep open while a service is on air. It shows the clock, each channel\'s health and a plain-words log.',
    how: ['Each channel shows live, reconnecting or stopped, with any drops and time off air.', 'Stop or Rejoin works on one channel without touching the others.', 'End early ends the whole service. Plan B is for going live by hand if something fails.', 'Live comments can be switched on to catch prayer requests.'],
    producer: 'You can stop, rejoin and use Plan B. Ending is confirmed first.',
    limited: 'You can watch. You cannot change a broadcast.',
  },
  posts: {
    title: 'Posts',
    what: 'Every post: the words, the video or picture, and where it goes. Nothing is sent until an Admin approves its exact words.',
    how: ['Board shows what needs review, what is ready to schedule, what is scheduled and what is sent.', 'List shows the same posts in order, with filters.', 'New post: say what it is for, then Write with AI (three options in your brand voice) or write it yourself. Improve with AI rewrites it, suggests opening lines and hashtags, and writes a version for each platform. Every word still waits for an Admin to approve it.', 'Make posts from a service asks the AI to draft from a transcript.', 'Editing approved words makes a new version that must be approved again.'],
    admin: 'You approve. Open a post, read the exact version, and tap Approve. Archived posts can be deleted for good only if they never went out.',
    producer: 'You write, edit and schedule drafts. An Admin approves; the approval always belongs to the exact words you saw.',
    limited: 'You can read posts. Writing is for Producers and Contributors.',
  },
  'posts.board': {
    title: 'Board',
    what: 'Posts in four columns, left to right: To review, Ready to schedule, Scheduled, Sent.',
    how: ['Each card shows what it is, its words, when it is planned and where it goes.', 'The button on a card is the next step: Approve, or Use suggested time.', 'Tap a card to open the post.'],
    admin: 'Approve right from the card after reading its words.',
    producer: 'Use suggested time schedules an already approved post.',
    limited: 'Read only.',
  },
  'posts.list': {
    title: 'List',
    what: 'The same posts as a list, newest first.',
    how: ['Filter by All, Needs approval, Approved or Archived.', 'Open a post to edit, add a thumbnail or schedule it.'],
  },
  studio: {
    title: 'Studio',
    what: 'Everything you make and keep: recordings, pictures, thumbnails, templates and the brand kit.',
    how: ['Files holds recordings, pictures, transcripts and designs.', 'Templates are saved thumbnail layouts that fill in from a service.', 'Brand kit sets the colours, fonts and logo new designs start from.'],
    admin: 'You also change the brand kit and the upload limit.',
    producer: 'You upload files and design thumbnails.',
    limited: 'You can browse files. Uploading and designing are for Producers and Contributors.',
  },
  'studio.thumbnails': {
    title: 'Thumbnails',
    what: 'Every thumbnail and title card you made and saved. Each one is its own picture.',
    how: ['New thumbnail starts from a size and a layout, or open Templates and choose Use this template.', 'Save thumbnail keeps it here. Changing a thumbnail never changes the template it came from.', 'Pick a thumbnail for a post or service from that post or service; a thumbnail a post uses stays even if you delete it here.'],
    producer: 'You can make, change and delete your own thumbnails.',
    admin: 'You can delete any thumbnail.',
    limited: 'You can look and download.',
  },
  'studio.templates': {
    title: 'Templates',
    what: 'Starting layouts, kept in one place. A template can fill in the title, speaker, date and picture from each service.',
    how: ['Tap a template, then Use this template to make a thumbnail. The template stays as it is.', 'Edit template changes the template itself; Update template saves it. Thumbnails already made don\'t change.', 'A new template is only made with New template or Save as a new template, which asks you to confirm and name it. A name can be used once.', 'When templates look alike, Tidy up keeps one and moves the others to Recently removed.', 'In the designer, mark a text or picture layer "Fills in from the service" so it follows each week.'],
    producer: 'You can add templates and change or remove the ones you made.',
    admin: 'You can change, merge and remove any template.',
    limited: 'You can look at them.',
  },
  'studio.files': {
    title: 'Files',
    what: 'The library of recordings, pictures and transcripts. Thumbnails have their own tab.',
    how: ['Upload sends big files in pieces and carries on if the connection drops.', 'Open a recording to transcribe it, write drafts, or move it to the NAS.', 'Transcripts show once per recording, with a choice of Text, SRT, VTT or JSON.', 'A file in use by a post or a design cannot be deleted; it says what is using it.', 'Make a picture (when AI pictures is on) saves a generated background here.'],
    admin: 'You can delete, change the upload limit and keep a recording from moving to the NAS.',
    producer: 'You can upload, rename and delete your own uploads that nothing uses.',
    limited: 'You can look and download. You cannot change files.',
  },
  'studio.brand': {
    title: 'Brand kit',
    what: 'Your colours, two fonts and a logo. Every new design starts from these.',
    how: ['Pick the four colours, two fonts and a logo from your library.', 'Changing the kit never alters a design you already saved or a thumbnail already approved.', 'The default thumbnail is what shows for a service with none of its own.'],
    admin: 'You can save the kit.',
    limited: 'Only an owner or admin changes the kit.',
  },
  settings: {
    title: 'Settings',
    what: 'Everything that is set once: church details, team, channels, alerts, AI and backups.',
    how: ['Open a row to change it. Each page has its own help.', 'You only see the pages your role can use.'],
    limited: 'You see your account and appearance. An Admin manages the rest.',
  },
  church: {
    title: 'Church details',
    what: 'The words and times the rest of urPost starts from: your church name, time zone, main service day and time, midweek study and usual speaker.',
    how: ['Check each line and Save.', 'New schedules start from the day, time and name here.', 'Thumbnail templates show your service name and speaker as stand-in words.', 'Default privacy fills in a new schedule; each schedule can still differ.'],
    admin: 'Changing these never touches schedules or posts that already exist. Only new forms start from them.',
    limited: 'Only an owner or admin changes these.',
    tip: 'If your main day is not Sunday, set it here once and the examples across the app follow.',
  },
  cinematic: {
    title: 'Cinematic Bible study',
    what: 'A recorded study re-made as a calm video: the teacher\'s own voice, each scripture on screen the moment it is read, a few key lines and study notes, the parts of the teaching, in your brand kit colours. A sound-only recording can air this way too.',
    how: ['Turn on the Transcripts and Cinematic Bible study add-ons (Settings › Add-ons). The AI drafts key, if set, lets it pick key lines and notes; without it only the scripture it hears is shown.', 'Tick which kinds of service get one. A schedule\'s kind is set in Services › Schedules.', 'Turn on Transcribe new recordings, and Make the cinematic version, to have it happen by itself for recordings that arrive from now on.', 'Or open any service and tap Make the cinematic version.', 'With Check the transcript first on (the default), the transcript is checked before the video: your AI lists names, Bible books and words that look misheard, and the words the speech tool doubted. Tap Listen, then Use this (or type what was said) or Keep as heard, and save. Tick Remember for next time and the fix goes into Brand voice › Transcript fixes, so new transcripts are corrected by themselves once the brand voice is approved.', 'It comes back as a new revision of the service. Watch it, then approve it: the calendar entry airs it from then on.'],
    admin: 'Nothing airs until an Admin approves the revision, and the original recording stays: the service sheet can switch back to it. Rendering waits while a service is on air or about to start.',
    limited: 'Only an owner or admin changes these. A producer can ask for one from a service\'s sheet.',
    tip: 'Making the video takes about as long as the recording on a 4-core computer, longer on the 1-CPU server. Run the add-on on the church computer for long studies.',
  },
  program: {
    title: 'Intro and closing',
    what: 'Your own intro video and closing slide, played around every live service: the intro, then the service (or its cinematic version), then the closing. The service video is never re-made, so a new intro can be swapped in any week.',
    how: ['Choose a video or a picture for the Intro, and one for the Closing. A picture stays up 10 seconds unless you change it.', 'Choose what new services do: keep the intro already in their recording (nothing is cut, and the intro here isn\'t played), or use the intro from here.', 'On any service\'s sheet (Posts › the service › Intro and closing) you can choose differently for that one service and set exactly where it starts. The start is suggested from where the old intro ends, or from the first words in the transcript, and the transcript lines around it are shown so you can check nothing is cut.'],
    admin: 'The intro and closing are fitted to each service once, ahead of time, and checked in the pre-flight. A piece that isn\'t ready when the service goes live is left out, and without the new intro the recording plays from its first second. A service on air keeps the order it started with.',
    limited: 'Only an owner or admin changes the files. A producer can choose per service.',
    tip: 'A closing slide that says where to find you (website, address, service times) is a good start.',
  },
  blackouts: {
    title: 'Blackouts',
    what: 'Hide part of a live service while it airs: the picture fades to black (or to a card you choose) and the sound goes quiet, then the service carries on. The service video itself is never changed.',
    how: ['Here, set up how a blackout looks: how long the fade takes, black or a picture, whether the sound is muted, and an optional message such as "We\'ll be right back".', 'On a service (Posts › the service › Blackouts), add the time ranges to hide. You can add several, and change them any time until the service goes live.', 'Use the player on the service to find the exact moment, then "Use the player\'s time".'],
    admin: 'Each hidden stretch is prepared ahead of time (when you save it, and again at each pre-flight). If one is not ready when the service goes live, that stretch is cut out instead, so it is never shown. A service on air keeps the blackouts it started with.',
    limited: 'Only an owner or admin changes the presets. A producer adds blackouts to a service.',
    tip: 'Start the range a second early and end it a second late: the fade happens outside the range, so the range itself is fully hidden.',
  },
  account: {
    title: 'Your account',
    what: 'Your name and password, and signing out.',
    how: ['Change your name so teammates see it.', 'Changing your password signs you out everywhere else.', 'Sign out is here for phones.'],
  },
  appearance: {
    title: 'Appearance',
    what: 'How urPost looks: your own light or dark and text size, and the church\'s colour, fonts, name and logo.',
    how: ['Pick Light, Dark or Match device, and a text size from 90 to 140 percent. These are saved to your account and nobody else sees them.', 'Owners and admins choose the brand colour (follow the church year, a season or their own), the title and text fonts, the app name and the logo.', 'The whole app shows the church look while you choose. Nothing changes for anyone else until you press Save for everyone.'],
    admin: 'The church look reaches everyone on their next load. Colours for live, done and a warning never change, so red always means on air.',
    limited: 'You change your own look. An owner or admin sets the church\'s colour and fonts.',
  },
  shares: {
    title: 'Shared links',
    what: 'Private links that let someone without an account watch, listen to or read something: a file, a post, or a whole service with its posts, clips and transcript.',
    how: ['Open a file in Studio, or a post or service in Posts, and tap Share. A service also has Share the whole service.', 'Choose how long the link works (14 days unless you change it), whether they may download, and who it is for. Copy it or send it from your phone.', 'The page plays on a phone with no sign-in. It shows what is there when it is opened, so posts written later show too, and anything archived or deleted disappears.', 'Each link says whether it has been opened. Opening it yourself while signed in is not counted.', 'Turn off stops a link at once. Keep longer gives it more days from today.'],
    admin: 'You see and can turn off every link the team made.',
    producer: 'You can make links and turn them off.',
    limited: 'Making links is for Owners, Admins, Producers and Contributors.',
    tip: 'Anyone who has the link can open it, so send it only to the people it is for. Turn it off once they have seen it.',
  },
  bin: {
    title: 'Recently removed',
    what: 'Schedules and posts removed in the last 30 days, so a mistake can be undone.',
    how: ['Restore puts it back as it was.', 'Delete removes an archived post for good, only if it never went out.', 'After 30 days an archived post is still under Posts › Archived.'],
    admin: 'You can restore and delete.',
    producer: 'You can restore. Deleting for good is for Admins.',
    limited: 'You can look.',
  },
  brand: {
    title: 'Brand voice',
    what: 'How posts should sound, written once. Every AI draft follows the approved version. The AI never approves it.',
    how: ['Who we are: names, speakers, scripture and language, words to avoid.', 'How we sound: three sliders plus voice words, do and don\'t, greeting, sign-off, emoji and hashtags.', 'Per channel: one line each for YouTube, Facebook and Instagram.', 'Examples: a post that sounds right. In Posts, Add as an example teaches the voice.', 'Save a draft, then an Admin approves the exact version they read.'],
    admin: 'You approve the version. The previous approved one is kept as history.',
    producer: 'You can edit the draft. An Admin approves it.',
    limited: 'You can read it.',
  },
  people: {
    title: 'Team',
    what: 'Who can sign in and what each person can do.',
    how: ['Invite sends a link by email; the person chooses their own password.', 'Pick the role that fits: see what each one does in the list.', 'Switch off signs someone out and blocks them without deleting anything.', 'Remove takes someone out of the church.'],
    admin: 'Only owners change owners. You cannot remove yourself or the last owner.',
  },
  channels: {
    title: 'Channels',
    what: 'The church\'s YouTube, Facebook and Instagram logins, and the website player.',
    how: ['Add › YouTube or Facebook Page opens a sign-in; you register your church\'s own app once.', 'A channel must be checked (connected) before anything is sent to it.', 'Remove takes it off scheduled posts and erases its login; its receipts keep its name.', 'Website player gives a one-time embed code for the church site.'],
    admin: 'Logins are sealed and never shown again.',
  },
  streambox: {
    title: 'Streambox',
    what: 'The church video box pushes the service here. urPost records it as it is and files it as a draft broadcast.',
    how: ['Copy the server and key into the box once. The key is shown only when made.', 'A recording that arrives is matched to the nearest schedule; if unsure it asks you to choose.', 'Nothing airs until an Admin approves it.'],
    admin: 'You make and remove keys and choose where a recording goes.',
    limited: 'You can read what arrived.',
  },
  alerts: {
    title: 'Alerts',
    what: 'The messages urPost sends when a stream drops, cannot start or needs a decision, to Telegram and/or email.',
    how: ['Set up Telegram or email, then Send a test.', 'The list shows recent alerts; clear old ones with Clear.', 'The outside check watches that urPost itself is alive during a service.'],
    admin: 'You set where alerts go. Tokens and passwords are never shown again.',
    limited: 'You can read recent alerts.',
  },
  cutover: {
    title: 'Ready for a real service?',
    what: 'A read-only checklist of what must be set before a church service goes out from here.',
    how: ['Each line is green, or says what to fix and where.', 'Nothing here starts or changes anything.'],
  },
  askai: {
    title: 'Ask urPost',
    what: 'The AI that turns a typed sentence into a plan you approve. You bring your own key.',
    how: ['Choose a provider and paste the key; test the connection.', 'Set a monthly limit; at the limit Ask is search only.', 'In Ask, a plan lists steps you tap Do it on, and Undo reverses.'],
    admin: 'You manage the key and the limit.',
    tip: 'Ask can never approve, schedule, go live or delete for good.',
  },
  pictures: {
    title: 'AI pictures',
    what: 'The service that makes backgrounds for thumbnails and posts. Your own key.',
    how: ['Add the key and test it.', 'The monthly limit stops runaway cost.', 'No faces keeps results to backgrounds and typography.'],
    admin: 'You manage the key, the limit and the no-faces switch.',
  },
  addons: {
    title: 'Add-ons',
    what: 'Separate programs that do heavy work for urPost: transcripts, AI drafts, clips and the NAS.',
    how: ['Included add-ons run beside urPost; turn one on when you need it.', 'Add makes a key for an add-on running on another computer; it is shown once.', 'Turn off revokes the key.', 'Add-ons write drafts only; they never approve and cannot touch a broadcast.'],
    admin: 'You turn add-ons on and off. Nothing runs until somebody asks for a transcript, drafts or a clip.',
  },
  limits: {
    title: 'Limits and status',
    what: 'How close the church is to each free or set limit, and when each part of urPost last showed it was working.',
    how: ['Each bar turns amber past 80%. At 95% an alert goes to Telegram or email.', 'R2 storage is measured once an hour; Measure now asks at once.', 'The list below shows each part, from the website player to the church PC, with when it was last heard from.', 'Red means something is broken: open the part\'s own page to fix it.'],
    admin: 'You raise a limit on the page that sets it: Ask urPost, AI pictures, or your Cloudflare plan for R2.',
    limited: 'You can read every meter and status here. Nothing on this page changes anything.',
  },
  storage: {
    title: 'Storage',
    what: 'Where your recordings live: on this server, on the church NAS, and as a second copy in Cloudflare R2. It also shows what uses the server disk.',
    how: ['A service that aired moves to the NAS after the wait you set (3 days unless changed). The live replay stays on YouTube and Facebook.', 'When the server disk is over 80%, aired services move right away.', 'Keep on a recording (Studio › Files) keeps it on the server. Anything scheduled, or waiting for a weekly service, stays too.', 'R2 keeps a copy of each streambox recording. Above the R2 limit, copies of deleted recordings go first, then the oldest copies the NAS already has. A copy of a recording that is only on this server is never removed.', 'Scheduling a recording that is on the NAS brings it back by itself.'],
    admin: 'You set the wait, the full-disk rule and the R2 limit.',
    limited: 'You can see where everything is. An Admin changes the rules.',
  },
  backups: {
    title: 'Backups',
    what: 'A copy of everything is made each night, and an encrypted copy can go to R2.',
    how: ['Look at the last backup time.', 'Add the R2 login to also keep an off-site copy.', 'Test checks the off-site copy opens.'],
    admin: 'You manage the off-site login.',
  },
}

/** A page's help follows its title. */
export const TOPIC_BY_TITLE: Record<string, string> = {
  Home: 'home', Services: 'services', 'Control room': 'live', Posts: 'posts', Studio: 'studio', Settings: 'settings', 'Church details': 'church', 'Cinematic Bible study': 'cinematic', 'Intro and closing': 'program', Blackouts: 'blackouts',
  'Your account': 'account', Appearance: 'appearance', 'Recently removed': 'bin', 'Shared links': 'shares', 'Brand voice': 'brand', Team: 'people', Channels: 'channels',
  Streambox: 'streambox', Alerts: 'alerts', 'Ready for a real service?': 'cutover', 'Ask urPost': 'askai', 'AI pictures': 'pictures', 'Add-ons': 'addons', Backups: 'backups', 'Limits and status': 'limits', Storage: 'storage',
}
