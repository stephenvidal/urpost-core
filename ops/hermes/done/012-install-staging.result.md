# Result: 012-install-staging

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-12-07T17:19:00Z / 2026-12-07T18:08:00Z
- urpost-core commit deployed (if relevant): **production 5dfacd3dc8d5d7e4a6097272c45b152d8a961d10** (since 16:43:39Z) and **staging 5dfacd3…** (deployed 17:26:08Z, **proven 18:06:21Z**). Both run this task's commit.

Preconditions, checked first: `healthcheck quiet --minutes 180` exit 0 (nothing on air, no feed), production running this commit and `/api/health` returning `{"ok":true,"build":"5dfacd3…","environment":"production"}`, `/` 21 G free, `free -m` 2,336 MB available.

## Steps

### 1. Script — pass

`src` was already at `5dfacd3` (the running commit). Old script kept as `/opt/urpost-core/autodeploy/autodeploy.before-012` (7,612 B); installed `src/deploy/vps/autodeploy.sh` → `bin/autodeploy` (14,645 B, sha256 `81bc9968d12c9d0b` on both).

- `/opt/urpost-core/bin/autodeploy` → exit 0, nothing printed (nothing new).
- `/opt/urpost-core/bin/autodeploy status` →

```
/opt/urpost-core: running 5dfacd3dc8d5d7e4a6097272c45b152d8a961d10
  last.json: {"at":"2026-12-07T16:43:39Z","commit":"5dfacd3…","result":"deployed"}
```

### 2. Checkout — pass

`git clone https://github.com/stephenvidal/urpost-core src` into `/opt/urpost-core-staging` (public repo, same read access): `src` at `5dfacd3` — "Phase 0: staging stack, smoke checks, log shipping, VERIFY list, CLAUDE.md split (#115)".

### 3. Settings — pass

`umask 077 && cp src/deploy/staging/private.env.example private.env` → `-rw------- 1 root root 774`. After masking any line containing KEY/TOKEN/SECRET/PASSWORD: **none** — the file is

```
URPOST_IMAGE=ghcr.io/stephenvidal/urpost-core:none
URPOST_ENV_FILE=/opt/urpost-core-staging/private.env
URPOST_ENVIRONMENT=staging
URPOST_SECURE_COOKIES=true
URPOST_TRUSTED_PROXIES=172.16.0.0/12
URPOST_CORE_PORT=8292
URPOST_RTMP_PUBLISH=127.0.0.1:1936
URPOST_CORE_CPU_SHARES=256
URPOST_TRANSCRIPTS_REPLICAS=0
URPOST_DRAFTS_REPLICAS=0
URPOST_CLIPS_REPLICAS=0
URPOST_CINEMATIC_REPLICAS=0
```

### 4. First deploy, in the foreground — pass

`AUTODEPLOY_STACK=staging /opt/urpost-core/bin/autodeploy` created its own volumes (`urpost-core-staging_{urpost-data,whisper-models,streambox-rec,*-key}`), network and three containers, then:

```
2026-12-07T17:26:08Z [staging] deployed 5dfacd3dc8d5d7e4a6097272c45b152d8a961d10
```

- `docker compose ls --all`: `urpost-core running(7)` and `urpost-core-staging running(3)`.
- `docker ps --filter label=com.docker.compose.project=urpost-core-staging`:

```
urpost-core-staging-front-1      Up
urpost-core-staging-mediamtx-1   Up
urpost-core-staging-core-1       Up (healthy)
```

— exactly front, core and mediamtx; the four add-ons have 0 replicas and do not appear.
- `curl -s http://127.0.0.1:8292/api/health` → `{"ok":true,"build":"5dfacd3dc8d5d7e4a6097272c45b152d8a961d10","environment":"staging"}`.
- `ss -ltnp` → `127.0.0.1:8292` (docker-proxy) and `127.0.0.1:1936` (docker-proxy) only; nothing on 0.0.0.0.

### 5. Timer — pass

Installed `urpost-core-staging-autodeploy.{service,timer}` (0644) into `/etc/systemd/system/`, `daemon-reload`, `enable --now`:

```
Created symlink /etc/systemd/system/timers.target.wants/urpost-core-staging-autodeploy.timer → …
urpost-core-staging-autodeploy.timer  active  LAST 17:36:44  NEXT 18:16:21
```

The service is `Type=oneshot`, `Environment=AUTODEPLOY_STACK=staging`, `ExecStart=/opt/urpost-core/bin/autodeploy`. I also started the service once by hand at 17:45 to confirm it ran cleanly; it exited 0 and changed nothing.

### 6. Production now waits for staging — pass

- `/opt/urpost-core/bin/autodeploy` twice after staging came up (17:29 and 18:07): **exit 0, no output, production did not change** — `last.json` still `{"at":"2026-12-07T16:43:39Z","commit":"5dfacd3…"}`, image unchanged.
- The staging tick at 18:06:21 logged: `[staging] proven 5dfacd3dc8d5d7e4a6097272c45b152d8a961d10 (healthy on staging for 30+ min); production may take it`.
- `status` now shows `proven: 5dfacd3dc8d5d7e4a6097272c45b152d8a961d10` and both stacks on that commit — production stays where it is, which is right.

Production's rule has changed as intended: with staging on this host, it takes `promote` if set, else staging's `proven`, and never `deploy` directly any more.

### 7. Load — pass (staging left running)

Measured at 17:39:46Z, 13 minutes after staging came up and idle:

```
Mem: total 3915  used 1674  free 256  buff/cache 2271  available 2240
Swap: 2047 total, 491 used
uptime: load average 0.52, 0.55, 0.48 (1 CPU)
```

```
urpost-core-core-1          1.46%  104.8MiB / 3.823GiB
urpost-core-front-1         0.00%  32.88MiB / 128MiB
urpost-core-mediamtx-1      0.05%  7.219MiB / 256MiB
urpost-core-staging-core-1  0.20%  94.99MiB / 3.823GiB
urpost-core-staging-front-1 0.00%  10.11MiB / 128MiB
urpost-core-staging-mediamtx-1 0.00% 6.605MiB / 256MiB
```

`available` is 2,240 MB, far above the 500 MB stop line, so staging stays up.

### 8. Reach it privately — pass

`tailscale serve status` before: only `https://srv1388017-1.tail209ed.ts.net/ → http://127.0.0.1:8290`. Added 8446:

```
tailscale serve --bg --https=8446 http://127.0.0.1:8292
https://hostinger-vps.tail209ed.ts.net:8446 (tailnet only)
|-- / proxy http://127.0.0.1:8292
```

Listener is `100.70.236.8%tailscale0:8446` (tailnet address only). No Cloudflare hostname was added.

**Where the public ingress would live:** locally, not in the dashboard — `/etc/cloudflared/srv1388017-files.yml` line 24 already carries `- hostname: urpost-core.nsystems.live → http://127.0.0.1:8291`, so `urpost-core-staging.nsystems.live → http://127.0.0.1:8292` would be one entry there plus a proxied CNAME (not done).

### 9. Step-aside check — recorded, not exercised

`journalctl -u urpost-core-staging-autodeploy --since "-30 min"` (trimmed) contains one line:

```
Dec 07 18:06:21 autodeploy[658713]: 2026-12-07T18:06:21Z [staging] proven 5dfacd3… (healthy on staging for 30+ min); production may take it
```

The other ticks logged nothing (nothing to deploy, nothing to prove). No broadcast was on air, so the yield path did not fire.

## What I did not verify

- **The yield path** (staging stopping itself while production is busy, and restarting after): needs a live service or a 3-hour window; it will show in the journal the first time production has one.
- **Sign-in on staging** (Google/Facebook/Instagram): needs a public URL, which Stephen has not asked for. The app is reachable only over the tailnet at `https://hostinger-vps.tail209ed.ts.net:8446`.
- **Add-ons on staging**: they run with 0 replicas by design; transcoding, drafts, clips and cinematic were not started.
- **A real promotion** of a *newer* commit through staging into production: no commit newer than `5dfacd3` exists yet, so the first end-to-end promote happens on the next merge.

## Questions for Stephen or Claude

1. Production will now **not** follow `deploy` by itself — it waits for `proven` (or `autodeploy promote <commit>`). If a hotfix ever has to skip staging, that is the command to use.
2. The staging timer uses `OnInactiveSec=10min` and `OnBootSec=5min`; it came up ticking normally at 17:36:44. No change needed.
3. If you want staging reachable for OAuth testing, say so and I will add the ingress line in `/etc/cloudflared/srv1388017-files.yml` plus a proxied CNAME — but that makes staging public, so it is your call.
