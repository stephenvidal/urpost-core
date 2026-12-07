# Result: 015-staging-public-address

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-12-07T19:00:00Z / 2026-12-07T19:08:00Z
- urpost-core commit deployed (if relevant): both stacks still on 5dfacd3dc8d5d7e4a6097272c45b152d8a961d10; no deploy in this task.

Preconditions: `healthcheck quiet --minutes 180` exit 0 (nothing on air, no feed, no service within 3 h) and `curl http://127.0.0.1:8292/api/health` → `{"ok":true,"build":"5dfacd3…","environment":"staging"}`.

## Steps

### 1. Backup and the ingress list — pass

`cp /etc/cloudflared/srv1388017-files.yml /etc/cloudflared/srv1388017-files.yml.before-015` (1,581 B). Contents are hostnames + services only; no `originRequest` options anywhere in the file, including on the production rule, so there was nothing to copy.

Ingress before (19 hostnames + catch-all): `files`, `urpost`, `stream`, `firebase-vs-vps`, `ten-banners-launch`, `systems`, `rore-migration`, `storybook-studio`, `david-and-goliath`, **`urpost-core` → 127.0.0.1:8291**, `dustline`, `seed`, `mcp-test`, `sparewell`, `care`, `moody-parity`, `care.vidalstudios.com`, `infra-map`, `mmzero`, then `http_status:404`. Tunnel `d0a6e41c-4d3c-4e32-be48-af94e5dffba6`, unit `cloudflared-srv1388017-files.service`.

### 2. One rule added — pass

Inserted directly after the `urpost-core` rule:

```
  - hostname: urpost-core-staging.nsystems.live
    service: http://127.0.0.1:8292
```

Diff against the backup is exactly those two lines (`20a21,22`), nothing else moved.

- `cloudflared --config … tunnel ingress validate` → `Validating rules … OK`
- `cloudflared --config … tunnel ingress rule https://urpost-core-staging.nsystems.live` → **Matched rule #10**, `service: http://127.0.0.1:8292`
- `… https://urpost-core.nsystems.live` → **Matched rule #9**, `service: http://127.0.0.1:8291` (unchanged)

(The `--config` flag must come before `tunnel` in cloudflared 2026.9.3; after the subcommand it prints usage instead.)

### 3. DNS — pass, through the API

`cloudflared tunnel route dns d0a6e41c-… urpost-core-staging.nsystems.live` failed with **`code: 10000, reason: Authentication error`** — the host's `cert.pem` no longer authorises DNS changes.

So I read production's record and mirrored it with the Cloudflare API (vault `CF_DNS_API_TOKEN`, zone `nsystems.live` = `b9461630d1493697e6f8aebf00c1842d`):

```
urpost-core.nsystems.live          CNAME → d0a6e41c-4d3c-4e32-be48-af94e5dffba6.cfargotunnel.com  proxied=true ttl=1
urpost-core-staging.nsystems.live  CNAME → d0a6e41c-4d3c-4e32-be48-af94e5dffba6.cfargotunnel.com  proxied=true ttl=1
```

Created record id `a5f6b5289a67681a5d747de885579d3c`. Before this, the staging name resolved only through the `*.nsystems.live` wildcard (which points at a different tunnel), which is why an explicit record was needed.

### 4. Tunnel restart — pass

`systemctl restart cloudflared-srv1388017-files.service` at **2026-12-07T19:02:42Z**. Journal: stop 19:02:44, start 19:02:45, tunnel connections registered 19:02:45 / :46 / :47 / :48 (connIndex 0–3, quic, London/Manchester). Production's tunnel dropped at 19:02:44 and its first connection was back at 19:02:45 — an outage of about 1 s, at most 4 s until all four were up.

From golden-eye (outside the VPS), after the restart:

```
https://urpost-core.nsystems.live/api/health          {"ok":true,"build":"5dfacd3…","environment":"production"}
https://urpost-core-staging.nsystems.live/api/health  {"ok":true,"build":"5dfacd3…","environment":"staging"}
```

One caveat worth recording: a Python `urllib` poll of the same two URLs returned **HTTP 403** for the whole two minutes after the restart — Cloudflare's bot signature block on Python's default User-Agent. `curl` (with or without a browser UA) returns 200 on both. The 403s were not downtime; anyone scripting against these hostnames needs a browser UA or curl.

### 5. Staging's public URL — pass

`/opt/urpost-core-staging/private.env` line 7 uncommented:

```
URPOST_PUBLIC_URL=https://urpost-core-staging.nsystems.live
```

Only staging's core was recreated (`docker compose -p urpost-core-staging … up -d core` → Recreate/Recreated/Started). Inside: `{"ok":true,"build":"5dfacd3…","environment":"staging"}`; outside: same answer over the public hostname.


## Follow-up the same day (asked by Stephen): staging set up as production's twin

Not part of the numbered steps, done after they passed, on his instruction ("set up the staging application to mimic the production env, with the owner account and password, store in vault.home").

- **Organization** created through the app's own `POST /api/setup`: name `Realms of Revelation Ecclesia`, slug `rore`, timezone `America/New_York` — the same as production.
- **Owner**: `vidalstephen@gmail.com`, name "Stephen Vidal", role `owner`. Password generated (28 chars, cryptographically random) and stored **only** in the vault as `URPOST_CORE_STAGING_OWNER_PASSWORD` (companion `URPOST_CORE_STAGING_OWNER_EMAIL`). Neither value appears in this file, in argv or in the shell history.
- **Church defaults and appearance copied** through `PUT /api/church` and `PUT /api/appearance`, matching production exactly: Weekly service / Bible study, Bishop Marlon Curtis, service day 5 at 11:00, study day 1 at 19:30, privacy public; colour `year` `#4B44C2`, fonts `g:lora` / `g:roboto`.
- **Verified from outside**: `POST https://urpost-core-staging.nsystems.live/api/auth/login` → 200, then `/api/auth/me` → `role: owner`, org "Realms of Revelation Ecclesia", tz `America/New_York`.
- **Not copied** (deliberately): the other production users, channels and OAuth connections, media, series and content, `player_slug` (`test` on production) — staging stays free of church integrations.

One behaviour worth knowing: a request made *immediately* after `POST /api/auth/login` can answer 401, because the session row is committed just after the response goes out; ~1–2 s later the same cookie works. Browsers never notice (a human takes longer than that); scripts should retry once.

### Follow-up: the test channels and the OAuth apps in staging

Asked by Stephen after the address was live ("configure the TEST channel for Facebook and YouTube in the staging app, extract it from the production app and configure the respective ClientID and Secrets").

- **Google and Facebook app credentials copied** from production into staging's `oauth_apps`: same client id (72 chars) and app id `357041070676819`; the secrets were decrypted with production's key and **re-sealed with staging's own** (164-byte blobs). The transfer ran as a pipe between the two containers — never written to disk, never in argv, never printed.
- **Two test channels created** in staging from production's rows, re-sealed the same way: `Stephen Vidal YT` (`UCAjP3V9fUdBX4jOqH1RjmAQ`) and `RORE FB (test)` (`1298460660023821`), both `connected`.
- **Proven with the app's own check**: `POST /api/channels/1/check` → 200, external name "Stephen Vidal", `last_error: null`, checked 2026-12-07T20:17:30Z; `POST /api/channels/2/check` → 200, "RORE Test", `last_error: null`, 20:17:31Z. That call talks to Google/Facebook with the copied logins.
- **Not copied**: the church channels (`RORE YT`, `RORE FB`, `RORE IG`) and the records-only test channel — staging publishes only to the two test destinations.
- **Still needed for connecting *new* channels by sign-in**: the staging redirect URIs (`https://urpost-core-staging.nsystems.live/api/oauth/google/callback` and `…/facebook/callback`) registered in the Google and Facebook apps. The copied channels do not depend on that.

## What I did not verify

- **The OAuth round trip.** Google/Facebook sign-in needs the redirect URIs added to the apps (Stephen's step below) and a real consent screen; I did not attempt a sign-in.
- **Instagram links** from staging.
- **What the app does with `URPOST_PUBLIC_URL`.** Only the env line, the recreated core and health were proven; generated links (share pages, OAuth redirects, email) were not exercised.
- **Access control on the new hostname.** It is public and protected only by the app's own login — no Cloudflare Access policy, by design per the task.
- Any other hostname on that tunnel: untouched, but they shared the ~4-second restart.

## For Stephen

Add these redirect addresses to the same Google and Facebook apps production uses (or create test apps), then sign in to staging, create the organization and connect only **Stephen Vidal YT** and the **RORE Test Page**:

```
https://urpost-core-staging.nsystems.live/api/oauth/google/callback
https://urpost-core-staging.nsystems.live/api/oauth/facebook/callback
```
