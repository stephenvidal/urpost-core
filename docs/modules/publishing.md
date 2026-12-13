# Publishing posts and channels

The post publisher and the platforms it sends to (Facebook, Instagram, YouTube uploads, Test), channel sign-in and logins, login expiry, removing and editing channels.

**Code:** `publisher.py`, `platforms/` (`facebook.py`, `instagram.py`, `youtube.py`, `testing.py`, `http.py`), `logins.py`, `videolink.py`; `api/channels.py`, `api/connect.py`, `api/public.py`; web `screens/Channels.tsx`

What has really run and what has only met fakes is tracked in [docs/VERIFY.md](../VERIFY.md); a "not yet run" below may be out of date, VERIFY.md wins.

The notes below are the development record, moved here verbatim from CLAUDE.md on Dec 7, 2026 (oldest first). Add new notes at the end of the page that owns the code, and one line to [docs/CHANGELOG.md](../CHANGELOG.md).

## Publishing (built)

`publisher.py` sends due calendar entries to channels (`platforms/`: Facebook Page text and photo, and a Test provider that records). Same contracts as the hub: conditional-UPDATE claim, one Delivery receipt per channel, hold if over 2 h late, unknown after a restart until a person decides, only the approved revision's text. A channel must have had its login checked (`connected`) before anything is sent to it. Instagram posts are built (`platforms/instagram.py`, see below). YouTube video posts are built (see below). Not built yet: the website player, live thumbnails, Facebook backup ingest.

## Sign-in to connect channels (built, Oct 18, 2026)

`api/connect.py`: each organization registers its own Google and Facebook app once (Channels › Add › YouTube or Facebook Page) and its client id and secret are stored in `oauth_apps` (secret sealed, never returned). The sign-in link carries a sealed, expiring state naming the person and organization; the callback completes only for that same signed-in person with `channels.manage`. Google gives a refresh token (`youtube.exchange_code`); Facebook trades the code for a long-lived user token and lists Pages: one Page connects at once, several go to `pending_picks` and the person picks one (the callback sends the browser back to `/?connected=`, `?error=` or `?fbpick=`, which the app shows once and clears). Connecting the same account again refreshes its login. Pasting a key or Page token still works. Set `URPOST_PUBLIC_URL` so the redirect address is the public one. Tests: `test_connect.py` (fakes only; no real Google or Facebook sign-in has been run from core).

## Instagram (built, Oct 18, 2026)

`platforms/instagram.py` posts a picture, or a video as a Reel that also shows in the feed, to a professional account linked to a Facebook Page, with the Page's token. Instagram fetches the media itself, so the hub makes a temporary public link per send (`storage.public_media_url`: a sealed token naming the organization and file, 6 hours, served by the one unauthenticated route `api/public.py`) and needs an https `URPOST_PUBLIC_URL`; without it the post fails at once with nothing created on Instagram. It creates a container, polls until processed, then publishes; a container that errors is final and never published; text alone is skipped (no text posts on Instagram). Connecting a Facebook Page also connects its linked Instagram account. Tests: `test_instagram.py` (fake Instagram only; nothing real has been posted from core).

## YouTube video posts (built, Oct 18, 2026)

`platforms/youtube.py` uploads a library video to the connected YouTube channel (same login as live broadcasts) with the approved text as title and description and the entry's `privacy` (public, unlisted or private; asked for in the Schedule sheet when YouTube is ticked). Text or pictures are skipped for YouTube. The file streams up in chunks over a resumable session. A failure before any bytes arrive is retried; one that breaks while bytes are going up is never retried blindly: the hub asks YouTube about that exact upload (status check). Finished means it is recorded as sent, unfinished means a fresh attempt is safe, and when even that can't be answered the delivery fails with words telling a person to check YouTube Studio and mark it sent or send it again. Tests: `test_youtube_posts.py` (fake YouTube only; nothing real has been uploaded from core). `calendar_entries.privacy` is a new additive column.

## Remove and edit (built, Oct 19, 2026)

Stephen's rule: anything that can be added has a way to be edited or removed. Channels: rename, a new login (back to "unchecked", the check still refuses a different account), sign in again, and Remove (`DELETE /api/channels/{id}`; `GET …/usage` lists what it would touch). Removing takes the channel off scheduled/held entries, cancels an entry that had only it (with a note), takes down a primed live event first (`Broadcaster._drop_unwanted`, which also now drops destinations taken off a live entry by PATCH), erases the login and keeps the row as `status="removed"` so receipts keep its name; refused while it is being sent to, on air or a broadcast needs a decision. People: rename and remove (signs them out of the org; not yourself, not the last owner; only owners touch owners). Content: archive/restore (`content_items.archived_at`, additive; never deleted), which cancels its scheduled entries and queued jobs, blocks edits and scheduling, and is refused while sending or on air. Library: rename. Sign-in apps: `DELETE /api/connect/apps/{google|facebook}` (connected channels keep their own login). Alerts: Remove Telegram / Remove email. Calendar: change time or channels of a scheduled entry; a held one is picked up at a new time. Content titles are not renamable outside a revision: YouTube and live events use them. Tests: `test_remove_edit.py`.

## Login expiry warnings (built, Dec 2, 2026; not yet run against real Facebook or Google)

`logins.py`, additive `channels.login_expires_at/login_expiry_kind/login_expiry_checked_at`. Facebook and Instagram: `debug_token` (asked with the organization's app token `app_id|secret` when saved, else the login itself) gives `expires_at` (0 = never) and `data_access_expires_at` (the 90-day sign-in window); the earlier one is kept. YouTube: Google's refresh answer has `refresh_token_expires_in` only when the Google app is in Testing mode (7 days), also read at sign-in; `invalid_grant` means already ended. `LoginWatcher` (hourly) asks each channel at most once a day, a channel's Check asks at once, a new login clears the date; an unanswerable question keeps the last date and never touches the login. One `channel.expiring` audit event at 14 days and one at 3 (ServerState `login_alert:<channel>`, started over by a new end date), worded by `logins.describe`. Web: Channels row and sheet ("Login expires in N days", why, Sign in again), Home Needs you, Ready to air (a login that ends before the service counts as not working), Limits and status. Tests: `test_logins.py`, `web/tests/test_login_expiry.py`.

## Check delivery by channel (Dec 13, 2026)

Home, the board, list, calendar, service page and receipt distinguish a new draft from the earlier version that went out. A successful channel and an uncertain one read “1 sent · 1 to verify”. Held, failed, uncertain and partial results have a separate section on the board. Long columns show twelve posts initially, with search across the matching titles and words and a way to show the rest. Scheduled cards put the nearest date first. A skipped destination keeps its individual outcome even if every supported channel succeeded.

An operator checks the destination before marking an unknown outcome as posted or explicitly confirming a retry. The server checks the organization, booked approval, channel and receipt under the writer lock. The resulting retry is restricted to the selected channel. A bulk retry leaves successful, skipped and uncertain receipts alone. A manual live handoff is never eligible for a post retry. Interrupted sends get a verification prompt, and a missing receipt counts separately.

Test with multiple Test destinations. Give one a receipt, one an unknown result and one a failure. Compare Home, Posts and the calendar. Confirm the uncertain channel by hand. Check that no new send happened. In a separate rehearsal retry one failure and confirm the other channels' attempt counts remain unchanged. See `test_publishing.py` and `web/tests/test_delivery.py`.

## Select individual approved drafts for scheduling (Dec 13, 2026)

The weekly studio takes a pinned list of post revisions, channels and timezone-aware dates. It checks the current transcript, account role, every channel, duplicate entries and approved versions again inside the write transaction. A rejected or unfinished item outside the selection has no impact. Test an approved quote next to an unrendered clip and verify that only the quote is booked.

## Schedule a WordPress article with its own receipt (Dec 13, 2026)

Channels → Website (WordPress) accepts a direct HTTPS site URL, username and application password. Give a dedicated user only the permissions needed. Check login pins the identity to that URL and user. No redirects or private network addresses. The weekly studio sends approved articles as drafts. Calendar lets you choose a category ID and the picture attached to the approved revision. The media library of a website may expose uploaded pictures even for a draft. An Owner or Admin must explicitly choose public delivery for that exact revision. Other post types and protected recordings cannot go to WordPress.

A stable slug and a durable create marker let retries find a post after a lost response. A retry that cannot resolve an uncertain create stops with a warning. Check the REST result, drafts and trash before proceeding. Publishing from a matching draft replaces its content with the approved revision. It never silently changes a published post back to a draft. A different urPost revision has a different slug. Receipts keep draft and public delivery distinct. Staging still needs a real disposable WordPress installation and application password.

## Refresh the weekly review across devices (Dec 13, 2026)

Opening Review & schedule or returning to the tab refreshes both the studio and the shared post list. Review actions require matching revisions. With a phone session already open, prepare two drafts on desktop, approve just one on the phone and schedule it to Test. Confirm the other revision is still waiting for review.
