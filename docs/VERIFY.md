# What is proven, and what has only met fakes

The development notes said "not yet run" 43 times. On Dec 7, 2026 every one of them was checked against what
production itself recorded (read-only: receipts, reach, limits and status, alerts, storage, add-on keys, the audit log).
This page is the result, ranked by **Sunday risk**: how badly a church service would go if the feature failed the first
time it met the real world. Work down the open list on **staging** (deploy/staging/README.md), Test channels only.

Keep this page current: when a feature first works for real, move it to "Proven" with the date and the evidence, and
take "not yet run" out of its module page.

## Workspace release, local rehearsal on Dec 13, 2026

`web/tests/test_workspace_demo.py` runs two cross-device checks against one temporary church. Build the web app and sync the server dependencies first. Run the script with Python, Playwright, a local Chromium browser (set `CHROME` when needed), FFmpeg and ffprobe. This demo has no publisher, no outside connections and no real AI credentials.

- A Producer at 390 px saved two upcoming dates. An Owner on a 1440 px desktop reopened the exact title, description, guest speaker and selected sample topic.
- With both devices open, the desktop prepared two posts. The phone approved and scheduled one to Test and left the other pending. Additional local checks covered a vertical clip, selective scheduling, a simulated incident, a synthetic recording in the demo archive, timed search, withdrawal, a matched reach series, export and restore.
- Automated provider tests use local substitutes. They do not establish vendor access, an external alert receipt, a real payment, production throughput or an on-air result. Use staging with Test destinations to check the new settings and booked versions. Keep public release and billing off unless explicitly configuring them.

## Service preparation and approval, local rehearsal on Dec 13, 2026

These checks used synthetic churches, Test destinations, temporary files and local Chromium. No church account, external AI provider, real alert destination or staging instance was used. The staging and production checks below remain open.

| What ran locally | What still needs a separate rehearsal |
|---|---|
| A Producer saved one date before a recording existed, reconciled a simultaneous edit, attached a real upload and reopened its words. An Admin chose a different week and approved its reviewed version. See `web/tests/test_service_details.py` and `test_review_flow.py`. | Use a staging test church. Check its time zone, recording cadence, channels and privacy. Confirm a Producer can prepare without approving. Verify a real Streambox upload arrives on the intended air date. |
| File-only FFmpeg checks sampled sound, image and length after preset changes and new emergency hides. A stale review failed without moving the scheduled version. See `server/tests/test_approved_program.py`. | Back up before upgrading. Compare the time, intro, closing, cuts and sound of every upcoming approved service with the intended output. Old approvals can only capture defaults installed at upgrade. Use a private test destination to check the actual result. |
| A fake model received only permitted timed speech. Private links, captions, clip ranges and checked offline recordings were exercised with new restrictions. See `test_service_source.py` and `test_fixed_preview.py`. | Check add-on versions and a disposable draft with staging credentials. Review previously distributed files separately. Copies already downloaded cannot be recalled. |
| Local tests exercised mixed post outcomes, a retry on one destination, an isolated database and media restore, and rejection and recovery of heartbeat notifications. See `test_publishing.py`, `test_restore_service.py` and `deploy/cloudflare/heartbeat/worker.test.mjs`. | Rehearse handoff and recovery with external sending disabled. Check receipt history, restore media and play the approved file. Separately confirm outage and recovery on an authorized test chat. The Worker has its own deployment. |
| On 500 local posts with three revisions each, the two full content and calendar reads used 13 SELECT statements in total, down from 2,508. The 390 px Board rendered 12 scheduled cards initially. Expansion, global search and full history worked. See `test_list_queries.py` and `web/tests/test_review_flow.py`. | Confirm timings and background network traffic on a representative volunteer phone and church connection. Local response times are workload-specific. |

## Open, highest Sunday risk first

| # | Feature | Why it matters on a Sunday | Evidence so far | How to prove it (staging) |
|---|---|---|---|---|
| P2 | **Phase 2: what airs is part of the revision** (Dec 9) | Every service's intro, trims and blackouts now come from its revision; services approved before the upgrade read the old columns | 624 server tests incl. an aired broadcast from an old-style revision with a blackout, trims and an emergency hide (fakes, real ffmpeg) | Staging: an old-style approved service airs its blackout unchanged; edit What airs → new revision, approve, the entry follows; Hide a part now airs black without a new revision; trims cut start and end |
| 4 | **Replace a service's recording** (Dec 7) | The Dec 12 service airs the replaced file | Stephen replaced it Dec 7 (revision 7 approved, entry 17 follows it) | Read the Dec 12 receipt: the aired media is the SD-card file (83) and the duration matches |
| 5 | **Streambox gaps measured and alerted** (Dec 7) | Tells Stephen a feed is choppy before it airs | Not yet a feed since deploy | Next Saturday feed: Streambox row shows Skips; one `streambox.gaps` alert if any |
| 6 | **Facebook "couldn't close" status check** (Oct 20 fix) | An honest receipt after Facebook's own error | Dec 2 and Dec 5 closed normally, so the path wasn't needed | Can't be forced; leave open, note when it happens |
| 7 | **Live comments read during a service** | Prayer requests in the control room | Dec 5 production stored 0 comments though the replay has 1 on YouTube and 1 on Facebook. Dec 7 staging (Hermes 014 D): a chat message posted on the personal YouTube live, 0 stored. Likely cause fixed Dec 8: the reader remembered "no chat yet" for the whole service; it now asks again, and the control room shows each channel's reader state | Hermes 016 on staging (YouTube); Facebook stays open while the RORE Test Page can't go live (needs 100 followers) |
| 8 | **Replies from the control room** (Dec 5) | A public reply as the church | Never sent (014 D had no comment to answer); Facebook Page must sign in again for `pages_manage_engagement` | Hermes 016 step 6 (YouTube) |
| 10 | **Outside heartbeat's Telegram message** | The only alarm if the whole VPS stops | The Worker asks every minute (Limits and status, Dec 7); its 3-miss message never sent | Point a second Worker at staging, stop staging for 4 minutes (Hermes, later) |
| 11 | **Instagram posts** | Weekday posts, not the service | Nothing ever sent to Instagram (the only IG channel is the church's) | Needs a test Instagram professional account linked to the RORE Test Page (Stephen) |
| 12 | **YouTube video upload with thumbnail and privacy** | Clips and replays | Upload proven Oct 18 (no thumbnail then); live-event thumbnail proven Nov 27 | Staging: upload a clip Unlisted with a designed thumbnail |
| 13 | **Facebook photo post** | Weekday posts | Text post proven Oct 18 | Staging: one photo post to the RORE Test Page |
| 14 | **AI help writing a post; Ask urPost plans** | None for Sunday | Key set, 0 requests this month | Staging with the same key and a $1 cap: write, rewrite, hashtags, versions; one Ask plan, Do it, Undo |
| 15 | **AI drafts: quotes and reminder parts** | None for Sunday | Drafts ran Dec 2 (no clip passed the checks); quotes/reminder never asked for | Staging: Make posts with all parts from a recording with real speech |
| 16 | **R2 tidy actually removing a copy** | Keeps R2 free; a wrong delete loses a copy | Real listing works (Dec 5, nothing needed removing); delete never ran. Dec 7: tidy now only touches its own folder | Staging with R2 folder `staging` and a 0.01 GB budget: removes only its own copies |
| 17 | **Restore from a backup** | The only way back after losing the volume | Backups and the R2 off-site copy are made nightly; no restore was ever tried | Hermes: restore the newest backup into a throwaway container with `--network none` and open it (never into staging: it holds church logins) |
| 18 | **Login expiry alerts** | A lapsed Facebook login stops a service | Facebook expiry dates read for real (Jan 16, 2027); the 14-day alert should fire about Jan 2 | Watch for it Jan 2; Google gives no date in Production mode (expected) |
| 19 | **Clips add-on on the VPS** | None for Sunday | Key asking for work; no clip job on record | Staging: one clip from a recording with speech |
| 20 | **Back button on an installed Android app** | Annoyance only | Browser test only | Stephen, on his phone |

## Proven on staging (test channels, Hermes 014, Dec 7 2026)

| Feature | Evidence |
|---|---|
| Intro and closing around a live service | Unlisted to Stephen Vidal YT, 346 s: receipt intro 6 s, service 330 s, closing 10 s, 0 drops; the service-to-closing join had no frozen frame and no silence. The intro join can't be seen in a replay (YouTube's archive starts about 21 s in) |
| Blackouts as an overlay | Replay black and silent in 1:00-1:20, the picture card and silent in 2:30-2:45, normal around them. Pieces are built when the service is primed (or on a change while it is scheduled), not before it is scheduled |
| Restart in the middle of a split service | Core restarted 100 s in: back 3 s later at the clock (184 s vs 186 s), ended on time, 0 drops. The resume is in the audit log, not on the receipt |
| Plan B "sent by hand" | Kit's recording link downloaded the exact file; sent-by-hand once (second time 409), the primed YouTube event removed, nothing aired. Not tried while already live |

Facebook live can't be tested on the RORE Test Page until it has 100 followers (Facebook's rule), so every Facebook part of 014 is unproven.

## Proven in production (no longer "not yet run")

| Feature | First real proof |
|---|---|
| Live to YouTube (church and personal) and Facebook (church Page), receipts, pre-flights | Oct 18 rehearsal; church services Dec 2 and Dec 5, 0 drops |
| Thumbnail on a YouTube live event | Nov 27 (Hermes 006), personal channel |
| Facebook text post, YouTube upload | Oct 18 rehearsal |
| Streambox push from the real GoStream, R2 copy | Nov 25 test push; Nov 28 real box; Dec 5 feed |
| Transcripts on the VPS (5-minute pieces) | Nov 28, a 78-minute recording |
| AI drafts with the real key | Dec 2 Make posts (no clip passed the checks: a quality issue, not a failure) |
| Cinematic Bible study and transcript check | Cinematic version of "Consecration Is Warfare" rendered on the VPS; proofread saved |
| AI pictures | 2 pictures this month |
| Reach numbers from YouTube and Facebook | Dec 5 service: 32 + 16 views read after 1 day |
| Facebook login expiry dates | data-access expiry Jan 16, 2027 read for the Pages |
| Alerts to Telegram and email | Limits and status: last sent Dec 5 |
| Invite emails | Nov 27 (Hermes 006) |
| Share links | Three links opened 17 times |
| Website player | Asked by a page Dec 3 |
| Outside heartbeat Worker | Asks every minute (Dec 7) |
| Google Fonts downloaded and served | Lora and Roboto in use |
| NAS offload and restore | 100+ moves each way (too many: the Dec 5-7 loop, fixed by #112) |
| Off-site backup copy to R2 | Nightly, last Dec 6 |
| Autodeploy from GHCR with rollback | Every deploy since Nov; Dec 7 fix for the retired hub |

## Housekeeping found on the way (Stephen, in the app)
- Add-on keys that nothing uses any more: "Blackout" (made for the Dec 5 emergency, no job kinds), "Church PC
  transcripts", "Church PC transcripts (replacement)", "Church PC clips", the first "NAS", and two of the three
  "Transcripts" keys. Turning off a key that isn't used changes nothing else (Settings › Add-ons › the key › Turn off).
- R2 holds 8.4 GB (12 files), 78% of the free 10 GB and just over the 8 GB budget, so the next tidy removes copies of
  recordings already on the NAS (never one only on the server). Check Settings › Storage after it runs.
- 14.8 GB of the 50 GB disk is outside urPost (Docker images, the old hub and pipeline, the system): Hermes 008.
