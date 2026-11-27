# Result: 006-new-member-five-minute-live

- status: partial
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-27T05:18:00Z / 2026-11-27T05:43:00Z
- urpost-core commit deployed: 5ac3cef59ae6df4300a0b29066a91723b5574b92 ("New team member setup…" #79; autodeploy 04:24:35Z)
- Times: UTC first, then Stephen's (America/New_York, EST = UTC−5)

Secrets were made in `/opt/urpost-core/secrets/hermes-006.env` (root 0600): `CORE_ADMIN_PASSWORD` from the vault, and `TEST_PRODUCER_PASSWORD` generated here and updated when the producer changed it. Nothing printed.

## Checklist

New team member
- [x] 🟢 Invite link made, opened, accepted; used link refused (1) — `POST /api/people/invites` 201, expires 2026-12-04T05:18:53Z; with a fresh jar `GET /api/invites/<token>` named `Realms of Revelation Ecclesia`, `producer-006@nsystems.live`, role `producer`, `has_account: false`; accept 200; `/api/auth/me` role `producer`; same link again **404** "…expired or was already used".
- [x] 🟢 Invite emailed to the test address (1) — `emailed: "sent"` for both invites (mail login already configured).
- [x] 🟢 Join page screenshot at phone width (1) — headless Chromium at 390×844 opened the second invite: "Join Realms of Revelation Ecclesia · You're invited as Producer", name and address prefilled. Screenshot: `t006-join-page.png`.
- [x] 🟢 Get set up list matches the producer's role (2) — 8/8 done; `channels`, `team`, `alerts`, `kit`, `pictures` all `can: false`; `schedule`, `recording`, `voice` all `can: true`. Exactly as expected.
- [x] 🟢 Own password change signs out the old one (3) — `POST /api/auth/password` 200; old password → 401; new password → 200.
Recording and R2
- [x] 🟢 3-minute push filed as a library recording, h264/aac (4-5) — `ffmpeg exit=0`, 5400 frames, 179.98 s; feed 4 `done`, media **29** (`streambox-4.mp4`, 59,524,590 B), `detail: h264 / aac / 180.031 s`. Nearest schedule slot was 34.7 h away, so nothing was matched (feed waits in the library: "It does not match any schedule").
- [x] 🟢 R2 copy present, same size, HEAD confirms (5) — `detail.r2.key = recordings/1/29-streambox-4.mp4`, `detail.r2.size = 59524590` = media size; `r2_error` null; HEAD through the app's own client returned **59524590**.
Thumbnail and approval
- [x] 🟢 Generated picture made by the AI pictures service (6) — 200; media **30**, `generated: true`, `alt` = the prompt, PNG 2,782,988 B; service reported `used 1 / 60`.
- [x] 🟢 Thumbnail built in the designer from that picture (9) — driven in headless Chromium as the producer: Posts › New member test 006 › **Build thumbnail** › Library images › the generated picture › look **"Sermon hero"** (title left as filled: "New member test 006") › **Save & use**. Saved as revision 2 with `thumbnail_id: 31` = `New_member_test_006.jpg`, JPEG **1280×720**, **129,564 B**. Screenshots: `t006-designer-looks.png`, `t006-designer-saved.png`.
- [x] 🟢 Producer refused approval; Admin approved (10-11) — producer `POST …/revisions/2/approve` → **403** "Your role can't do that". Admin (codex) approved rev 2 → `latest_approved_rev: 2`. **Note:** Stephen's own account (actor 1) approved **rev 1** at 05:25:54Z (00:25:54 ET), while this run was mid-flight; the thumbnail revision (2) was then approved by the admin as the task asks.
Live 5 minutes later
- [x] 🟢 Scheduled 5 minutes ahead, test channels only (12) — T = 05:27:42Z (00:27:42 ET); entry **8** at **05:32:42Z** (00:32:42 ET), rev 2, destinations **[6] "Test (records only)"** (provider `test`, connected), privacy `unlisted`. No H.264 warning came back. Channel names printed: *Test (records only)* only.
- [x] 🟢 Pre-flight passed before the start (13) — `POST /api/broadcasts/8/checks` 202; **manual** ok at 05:27:48 (ffmpeg present, recording present, "The recording is H.264 video with AAC audio", reads cleanly, 19.2 GB free, channel login) and **final** ok at 05:28:10. `hour`/`day` did not run — a T+5 service never reaches them; the checks endpoint reports the stages it ran.
- [x] 🟢 Went live once at T+5 (14) — broadcast started **05:32:40Z** (00:32:40 ET); `GET /api/live` as the producer showed `live`, position 17 s and moving, one destination `up`, `behind_s 1`. The task-004 Worker raised no alert (KV `beat` still `{"fails":0,"alerted":false}`).
- [x] 🟢 Ran to the end, receipts honest, events closed (15-16) — ended by itself at **05:35:40Z** after **180.03 s**, reason `finished`; destination `ended` / outcome `ended`, `drops 0`, `off_air_s 0`, ffmpeg `rc 0`, `closed true`. Entry 8 → `published`. Alerts for the run were `update` only ("Ready to go", "Live now", "Finished") — no "not on air" and no "couldn't start".
- [ ] 🟡 Thumbnail on the YouTube event (16) — not applicable this run: no YouTube destination was allowed (`REHEARSAL_CHANNEL_NAMES` is not set, so only the `test` provider channel could be used). The thumbnail is on the content revision and was sent to the only destination; proving it on a YouTube event needs a run that is allowed to use `Stephen Vidal YT`.
After
- [x] 🟢 Transcript job ran (17) — as the producer `POST /api/jobs {"kind":"transcribe","subject":{"media_id":29}}` → job **47**; **succeeded on attempt 1** in about 32 s (created 05:36:22Z, transcript written 05:36:54Z), leased by the Transcripts add-on (`lease_owner 9`, the add-on container on the VPS). Result: `{"language":"en","segments":0,"transcript_media_id":32}`; derived item **32** `transcript.json` (38 B) containing `{"language":"en","segments":[]}`. **No** `captions.vtt` or `captions.srt` — the expected outcome for a sine-tone pattern with no speech.
- [x] 🟢 Nothing reached a church channel (18) — the run's lines name only the chosen channel; the delivery row for entry 8 is channel 6 (`sent`), and the only channel names anywhere in the broadcast/delivery lines of the activity feed are the two Rehearsal test channels from task 004. The church channels (RORE YT, RORE FB, RORE IG) appear nowhere.

## What was touched, and what is left for Stephen

- Created: invite 1 (accepted) and invite 2 (cancelled — `DELETE /api/people/invites/2` → 200; the invites list is empty), producer account `producer-006@nsystems.live` (role producer), feed 4 + recording 29, picture 30, thumbnail 31 + design 7, content 46, entry 8, transcript 32.
- Everything is left in place for Stephen to remove in the app (Team › switch off/remove; Posts › archive/delete for good; Studio for the picture and transcript). Nothing was deleted by me beyond the unused invite.
- The cookie jar and the local file holding the producer's password were deleted; the secrets file keeps `CORE_ADMIN_PASSWORD` and the current `TEST_PRODUCER_PASSWORD`.

## What I did not verify

- The thumbnail on a YouTube event (no YouTube destination this run — see the 🟡 line).
- Real words in a transcript: the recording is a sine tone, so zero segments is correct; a speech file would be needed to see captions.
- Playback of the recording by eye; the pre-flight read it end to end and ffprobe reported h264/aac.

## Questions for Stephen or Claude

1. Stephen: do you want `REHEARSAL_CHANNEL_NAMES=Stephen Vidal YT` in the secrets file so the next run can prove the thumbnail on a real YouTube event (Unlisted)? That is the one uncovered line.
2. Claude: the producer's own approval was refused correctly, but Stephen's account approved revision 1 mid-run — worth knowing that a human in the app can approve while a scripted run is between steps; the run then targeted the latest revision (2) which is what aired.
