# Outside heartbeat (Cloudflare Worker, free plan)

If the VPS goes quiet, nothing on it can say so. This Worker runs on Cloudflare every minute, asks core `GET /api/heartbeat`, and
messages the team on Telegram after 3 misses in a row (and again when core is back).

1. In urPost: Settings › Alerts › Outside check › **Make a key**. Copy it (shown once). Or set `URPOST_HEARTBEAT_TOKEN` in `private.env`.
2. `wrangler kv namespace create urpost-heartbeat`, paste the id into `wrangler.toml`; set `CORE_URL` and `TELEGRAM_CHAT_ID`.
3. `wrangler secret put HEARTBEAT_TOKEN`, `wrangler secret put TELEGRAM_BOT_TOKEN`, then `wrangler deploy`.

The endpoint answers 200 when the app is up and, if a service is on air, its broadcaster is running and has saved its health in the last
2 minutes; 503 otherwise. It names no person, channel or title. The Worker holds no church data and writes to KV only when the state changes.
