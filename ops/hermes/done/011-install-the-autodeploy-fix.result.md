# Result: 011-install-the-autodeploy-fix

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-12-07T07:11:00Z / 2026-12-07T07:30:00Z
- urpost-core commit deployed (if relevant): **ab8557020d142fe2491a4a845a0181e16acd79e4 (#114)** at 2026-12-07T07:28:13Z — by the **timer**, with no override and no hand run.

Nothing on air and no streambox feed when this started (`broadcasts` with `starting`/`live` = none, open `streambox_feeds` = none). The hub's files, the old pipeline, Cloudflare and Tailscale were not touched.

## Steps

### 1. `src` brought to main — pass

`/opt/urpost-core/src` was on `3fa7b85` (checked out detached by the previous deploy). Brought it forward the way the deploy does:

```
git -C src fetch -q origin main deploy
git -C src checkout -q --detach origin/main
src HEAD now: ab85570 (Autodeploy: ask the hub only when it runs on this host; Hermes task 011 installs it (#114))
```

`grep -n HUB_PROJECT src/deploy/vps/autodeploy.sh`:

```
23:HUB_PROJECT=${AUTODEPLOY_HUB_PROJECT:-urpost-hub-staging}   # the hub's Compose project on this host
64:  if [ -z "$(docker ps -q --filter "label=com.docker.compose.project=$HUB_PROJECT" 2>/dev/null)" ]; then return 0; fi
```

### 2. Old script kept, new one installed — pass

```
-rwxr-xr-x 1 root root 7175 Dec  7 07:13 autodeploy/autodeploy.before-011
-rwxr-xr-x 1 root root 7612 Dec  7 07:13 bin/autodeploy
sha256 installed: 64c7ac030cd2d054  repo file: 64c7ac030cd2d054
```

The installed copy is byte-identical to `src/deploy/vps/autodeploy.sh`.

### 3. No hub containers — pass

```
docker ps -q --filter label=com.docker.compose.project=urpost-hub-staging
(empty)
```

### 4. Ran it once by hand — pass

`origin/deploy` was `7ddc19a` at that moment (CI for `ab85570` was still running). Output, trimmed:

```
2026-12-07T07:13:59Z deploying 7ddc19a1866b3897a90a7d9ce7a59c31c4eb8e4e (running 3fa7b8591d8ecebd625912682a87a253cbb023c3)
 Image caddy:2.8.4-alpine Pulled
/data/backups/core-20261207T071413947804Z.zip
 Container urpost-core-{mediamtx Running, front Running, cinematic/clips/core/drafts/transcripts Recreate → Started}
2026-12-07T07:14:29Z deployed 7ddc19a1866b3897a90a7d9ce7a59c31c4eb8e4e
health: {"ok":true}
```

No `couldn't read the hub's schedule`, no `waits for a quiet time`, exit 0.

### 5. The timer after the install — pass

```
Dec 07 07:06:41 autodeploy[233143]: HTTP 530
Dec 07 07:06:41 autodeploy[233143]: couldn't read the hub's schedule
Dec 07 07:06:41 autodeploy[233143]: not now; 7ddc19a… waits for a quiet time        ← the old script, 7 min before the install
Dec 07 07:17:27 systemd: Starting urpost-core-autodeploy.service …
Dec 07 07:17:29 systemd: Finished … (no output: 7ddc19a was already running)
Dec 07 07:27:55 autodeploy[247984]: Container urpost-core-core-1 Started
Dec 07 07:28:13 autodeploy[247561]: 2026-12-07T07:28:13Z deployed ab8557020d142fe2491a4a845a0181e16acd79e4
```

That last pair is the real proof: CI moved `deploy` to `ab85570` at 07:24 and the **timer** deployed it on its own at 07:28:13 — no `AUTODEPLOY_HUB_VIEWER` override, no hand run, no hub line. `URPOST_IMAGE=…:ab85570…`, `last.json` `{"at":"2026-12-07T07:28:13Z","commit":"ab85570…","result":"deployed"}`, health `{"ok":true}`.

## What I did not verify

- That `hub_quiet()` still refuses when a hub **is** running: that would need the retired hub started, which this task (and the ops rules) forbid. The new branch is a straight `docker ps` filter and reads as correct.
- Rollback behaviour: not exercised — the app came back healthy on the first try both times.

## Questions for Stephen or Claude

1. `src` is now detached at `ab85570`; the next autodeploy keeps it current with `origin/main` on every run, so nothing else is needed.
2. The old script is kept at `/opt/urpost-core/autodeploy/autodeploy.before-011` (7,175 B) if you ever want it back.
