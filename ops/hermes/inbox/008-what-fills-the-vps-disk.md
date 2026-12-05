# 008: What fills the VPS disk

Goal: find out what is using the VPS disk, so Claude can fix the cause in code or write a safe clean-up task. On Dec 5,
2026 the Limits page showed the disk at 83.6% (42.5 of 50.9 GB, 7.8 GB free), but library files add up to only about
11.5 GB and nothing has been moved to the NAS yet. So about 30 GB is something else.

This task **only reads and measures**. It deletes nothing, prunes nothing, restarts nothing and queues no jobs. Where a
step finds something that looks safe to remove, write it under "Could be removed" in the result with its size and why,
and leave it in place.

Never print a key, token, password or stream key; say "set" or "not set". Stream keys sit in folder names under the
streambox recordings (`in/k<id>-<secret>`): print those as `in/k<id>-…`.

## Before you start
- Read-only, so it can run at any time, including during a service. Keep `du` runs gentle: prefix them with
  `nice -n 19 ionice -c3`, and skip a step if a broadcast is on air and the step would scan more than a few GB.
- Read the core volume from a throwaway container with it mounted read-only, as in earlier tasks:
  `docker run --rm --network none -v urpost-core_urpost-data:/data:ro <core image> sh -c '…'`. Do the same for the
  `streambox-rec` volume (`urpost-core_streambox-rec`).

## Steps
1. **The whole disk.** Record the output of `df -h /`, `df -i /`, `nproc` and `free -m`. Then run
   `nice -n 19 ionice -c3 du -xh --max-depth=2 / 2>/dev/null | sort -h | tail -40` (`-x` stays on the root disk, so a
   NAS mount is not counted). Also record the swap file's size, `journalctl --disk-usage`, and `du -sh /var/log /tmp /root /home /opt/*`.
2. **Docker.** Record `docker system df -v`, trimmed to the parts that matter:
   - images, with repository, tag, size, and whether a container uses each. Group them as core, core add-ons
     (`-transcripts`, `-transcripts-cuda`, `-drafts`, `-clips`, `-cinematic`, `-nas`), the hub, the old pipeline,
     and other;
   - containers, with their writable layer size (`docker ps -as --format '{{.Names}} {{.Size}}'`);
   - volumes, with their sizes;
   - build cache.

   Then record `docker image ls --filter dangling=true` with its total size. For the core repository
   (`ghcr.io/stephenvidal/urpost-core`), say how many tags exist and whether that is more than `AUTODEPLOY_KEEP_IMAGES`
   (3) per image family, counting each add-on family separately. If autodeploy only prunes the main image and leaves
   the add-on images behind, say so plainly: Claude will fix that in code.
3. **Container logs.** Record `ls -la /var/lib/docker/containers/*/*-json.log*` sizes, totalled per container name. Say
   which containers have no `max-size` log limit (`docker inspect -f '{{.Name}} {{.HostConfig.LogConfig}}'`).
4. **Inside core's data volume.** Run `du -sh` on each of these, and report the file count for each:
   - `/data/media` (and inside it, `.uploads`, `.restore`, and every organization folder)
   - `/data/backups`
   - `/data/tmp` (and `tmp/bumpers` inside it)
   - `/data/fonts`
   - `/data/core.db*`
   - anything else at the top level of `/data`

   Then compare the library with the files on disk. From the database (read-only copy), sum `size` of `media_items`
   that have `offloaded_at IS NULL AND removed_at IS NULL`, grouped by `kind` and by whether `parent_id` is set. Compare
   that with `du` of the media folder. List the files under `/data/media` that no `media_items` row points to (orphans):
   give their count, total size, and the 10 biggest with their sizes and dates. Don't print file names that look
   like stream keys.
5. **Streambox recordings volume.** Run `du -sh` on the `streambox-rec` volume, and list each folder under `in/` with its
   size, its number of segments, and its newest segment's date (mask the key as above). From the database, list the
   `streambox_feeds` rows with id, status, `media_id`, `started_at`, `ended_at` and `note`. Say which folders still hold
   segments of a feed that is `done` (they should have been removed) or `failed` (they are kept for a person to look at).
6. **The NAS add-on on the VPS.** Find where the NAS add-on's folder lives on the host (its compose file or `docker
   inspect` mounts). Run `findmnt` on that path, and say whether the CIFS share is mounted right now. Then run
   `nice -n 19 ionice -c3 du -xsh <path>`. With `-x`, a mounted share counts as nothing, so any size here is files that
   were written to the VPS's own disk while the share was not mounted. Record the add-on container's state, its last 50
   log lines (masked), and the `offload`/`restore` jobs in the database (id, status, `media_id`, attempts, `error`,
   `updated_at`).
7. **The hub and the old pipeline.** Record `du -sh` on the `urpost-hub-staging_urpost-data` volume, its `media`
   folder and its `backups` folder. Record `du -sh` on the old pipeline's folders (the dashboard, spine and HLS origin
   data; whatever `docker inspect` or `/opt` shows). **Only measure these. The hub and the old pipeline stay exactly
   as they are.**
8. **Summary table.** Give a table of every item over 500 MB, with its size and what it is. Mark each item as `needed`,
   `could be removed` (say why, and what would remove it safely), or `ask Stephen`. The rows should add up to roughly
   the `df` used figure. Say how much is left unexplained, if any.

## Result
Write `ops/hermes/done/008-what-fills-the-vps-disk.result.md` from the template, and push it to branch `hermes/008`.
