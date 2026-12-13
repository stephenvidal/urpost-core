# Outside heartbeat (Cloudflare Worker, free plan)

If the VPS goes quiet, nothing on it can say so. This Worker runs on Cloudflare every minute, asks core `GET /api/heartbeat`, and
messages the team on Telegram after 3 misses in a row (and again when core is back).

1. In urPost: Settings › Alerts › Outside check › **Make a key**. Copy it (shown once). Or set `URPOST_HEARTBEAT_TOKEN` in `private.env`.
2. `wrangler kv namespace create urpost-heartbeat`, paste the id into `wrangler.toml`; set `CORE_URL` and `TELEGRAM_CHAT_ID`.
3. `wrangler secret put HEARTBEAT_TOKEN`, `wrangler secret put TELEGRAM_BOT_TOKEN`, then `wrangler deploy`.

The endpoint answers 200 when the app is up and, if a service is on air, its broadcaster is running and has saved its health in the last
2 minutes; 503 otherwise. It names no person, channel or title. The Worker holds no church data and writes to KV only when the state changes.

**Writes:** once the team has been told, a still-failing check changes nothing and writes nothing (found in the first real run, Nov 26: it wrote
every minute, which would pass the free plan's 1,000 KV writes a day after about 17 hours of outage). `node --test worker.test.mjs` checks it.

**Deploying on this account:** the account had no workers.dev subdomain, and a Worker that has only a cron trigger can't be published
(`wrangler deploy` refuses; the schedules API answers error 10063) until one exists. Hermes registered the subdomain `nlivesystems`
(Nov 26; all other Workers on the account have `workers_dev: false`, so nothing became public; this one is `workers_dev: false` too) and
deployed through the Workers API with the same bindings, vars, secrets and cron. On a fresh account either register a subdomain first or
use that API path. Do not put a `workers_dev` line in `wrangler.toml`.

A down or recovery notification must receive a successful Telegram confirmation before the new alert state is saved. Rejections, missing configuration and timeouts fail the check so the next scheduled run can try again. Check Worker failures if no notification arrives. Use `node --test deploy/cloudflare/heartbeat/worker.test.mjs` for the simulated alert and recovery rehearsal.
