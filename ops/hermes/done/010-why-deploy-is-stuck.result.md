# Result: 010-why-deploy-is-stuck

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-12-07T06:27:00Z / 2026-12-07T06:52:00Z
- urpost-core commit deployed (if relevant): **3fa7b8591d8ecebd625912682a87a253cbb023c3 (#112)** at 2026-12-07T06:34:19Z, up from cfbcaf5.

Nothing was paused, edited or deleted. The hub was only read (its wrapper was not run again after it failed).

## Why it was stuck

**Every tick since 06:03 refused with the same line:**

```
2026-12-07T06:24:43Z couldn't read the hub's schedule
2026-12-07T06:24:43Z not now; 3fa7b8591d8ecebd625912682a87a253cbb023c3 waits for a quiet time
```

`bin/autodeploy` calls `hub_quiet()`, which shells out to the **retired hub's** wrapper `/opt/urpost-hub/bin/viewer-api GET /api/slots?days=2&past=1`; that calls `https://urpost-hub.nsystems.live` and gets **Cloudflare error 1033 / HTTP 530** (the hub's tunnel is not running). The script **fails closed**: an unreadable schedule counts as "not quiet", so it refuses to deploy — forever, not just for #112.

The hub is not installed on this host any more: no `urpost-hub` containers (`docker ps -a` has only the `urpost-core` ones), no `urpost-hub` systemd units, and its hostname answers 1033. The script's own header says the hub only matters "when it is installed on the same host"; the wrapper's presence is what trips it.

There was **no `paused` file** (`ls -la /opt/urpost-core/autodeploy/` shows `last.json`, `lock` and the `private.env.before-*` backups only), the timer is active (next trigger 06:34:43), the service exits 0, and disk was never the problem.

## Steps

### 1. Autodeploy state — pass

- `/opt/urpost-core/autodeploy/`: no `paused`; `lock` (0 bytes, current run); `last.json` held `{"at":"2026-12-05T17:19:26Z","commit":"cfbcaf5…","result":"deployed"}`.
- Units: the task names `urpost-autodeploy.*`; the real ones are **`urpost-core-autodeploy.timer`** (active, waiting, next 06:34:43) and **`urpost-core-autodeploy.service`** (inactive/dead, last run 06:24:43, exit 0).
- Journal 05:30→06:25: silent ticks at 05:32:26, 05:42:45, 05:53:22 (nothing new on `deploy` yet); from 06:03:43 every tick logged `couldn't read the hub's schedule` + `not now; 3fa7b85… waits for a quiet time` (06:03:43, 06:14:14, 06:24:43).
- Core's own check passed each time — the journal never contains a `core: …` line, only the hub's failure.

### 2. Deploy ref vs running image — pass

```
origin/deploy = 3fa7b85    origin/main = 7ddc19a
URPOST_IMAGE=ghcr.io/stephenvidal/urpost-core:cfbcaf536ac0125afa1822926c541c74acd03155
compose ps: core/cinematic/clips/drafts/transcripts all on cfbcaf5…, front caddy:2.8.4-alpine, mediamtx bluenviron/mediamtx:1.9.3
```

### 3. Disk — pass

`/` 48 G, 28 G used, **21 G free (58 %)**; `docker system df` 4.54 GB images, 15.1 GB volumes, 0 B build cache, 0 B reclaimable. No space blocker (so the 008 path did not apply).

### 4. Ran it by hand — pass

The only still-true blocker was the hub probe, and it is a **stale** one: the hub is not installed here (no containers, no units, tunnel 1033), and the script documents the hub check as optional (`AUTODEPLOY_HUB_VIEWER`, skipped when the wrapper isn't executable). I ran it once with that documented override, nothing else changed:

```
AUTODEPLOY_HUB_VIEWER=/nonexistent /opt/urpost-core/bin/autodeploy
2026-12-07T06:33:36Z deploying 3fa7b8591d8ecebd625912682a87a253cbb023c3 (running cfbcaf536ac0125afa1822926c541c74acd03155)
/data/backups/core-20261207T063354524997Z.zip
… Image …:3fa7b85…-cinematic Pulled
… Container urpost-core-{front Running, cinematic/clips/core/drafts/mediamtx/transcripts Recreate → Started}
2026-12-07T06:34:19Z deployed 3fa7b8591d8ecebd625912682a87a253cbb023c3
```

Health right after: `{"ok":true}`; `urpost-core-autodeploy.service` exit 0.

### 5. After the switch — pass

- Running image: `ghcr.io/stephenvidal/urpost-core:3fa7b8591d8ecebd625912682a87a253cbb023c3`; core started 06:34:07Z; `last.json` `{"at":"2026-12-07T06:34:19Z","commit":"3fa7b85…","result":"deployed"}`.
- MediaMTX recreated 06:34:08Z, still `bluenviron/mediamtx:1.9.3`, and **`MTX_READTIMEOUT=30s`** is now set (it was absent before).
- **The loop has stopped.** In the 15+ minutes after the switch the only offload/restore audit is the transfer already in flight: `offload.done` 06:39:18 for "Walking In The Realities Of The Spirit Part 6" (897,084,416 B), after which media 37 sits offloaded (`offload_where 37-11_24_2026_Bible_Study.mp4`). **No `offload.queued` and no `offload.restored` after 06:34:19**, and no new `offload`/`restore` job rows at all. Compare with ~11-minute cycles before.

## What I did not verify

- Whether the loop stays stopped for a full day (only 15 minutes of quiet were observed, as the task asked).
- Whether the deploy rolled anything back — it did not: the script logs a rollback explicitly and there is none, and health came back on the first try.
- The hub itself: I did not start it, fix its tunnel, or read its database. Its wrapper was left exactly as it was.

## Questions for Stephen or Claude

1. **The same blocker is still there for the next commit.** At 06:46:12 the timer refused `7ddc19a` (#113, the docs-only PR) with the identical `couldn't read the hub's schedule` / `waits for a quiet time`. #112 is deployed, but every future deploy will stop unless one of these is done:
   - make `hub_quiet()` test whether the hub is *installed* (containers/unit), not whether the wrapper file exists, or
   - point `AUTODEPLOY_HUB_VIEWER` at nothing in the unit, since the hub is retired, or
   - restore the hub's tunnel (not mine to do).
   I did not change the unit or the script — that is a code/config decision for you.
2. If #113 should be live on the box too, say so and I will run the same one-shot deploy again; it changes only `ops/hermes` documents.
3. The task text names `urpost-autodeploy.*`; the units are `urpost-core-autodeploy.*`. Worth fixing in the next task file.

