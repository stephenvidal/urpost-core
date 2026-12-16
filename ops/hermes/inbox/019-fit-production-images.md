# 019 · Prepare existing production images for thumbnail use

Stephen requested a one-time compression of existing production library pictures at least 2,000,000 bytes. Create verified thumbnail copies with a “Thumbnail · ” prefix in the single production church. Keep originals, approved revisions, schedules, media references and channels untouched. No publishing, model calls, file removal, account changes, deployment or service restart.

## Before you start

Follow the queue README. Operate only on the urPost Core production instance on srv1388017. Use the clean main checkout on golden-eye. Review server/scripts/thumbnail_copies.py. Use the existing SSH connection to the production host for the remote commands below. Never print secrets, filenames, media, prompts, organization details or database contents. Stop on errors, an active deployment, a busy service window or an unexpected installation. Do not attempt a restore or modify offloaded originals.

## Steps

1. On the VPS check the production container. Confirm the stack runs the image compression release d4f2d4a or a descendant. Check the host has enough free storage for a database backup and the estimated copies. Keep the application's disk reserve.

```bash
set -euo pipefail
docker exec urpost-core-core-1 python -m urpostcore.healthcheck serve
docker exec urpost-core-core-1 python -m urpostcore.healthcheck smoke
docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 120
docker exec urpost-core-core-1 python -c 'from urpostcore.config import Settings; import shutil; s=Settings(); assert s.environment=="production"; print(s.build,shutil.disk_usage(s.data_dir).free,s.disk_reserve_mb)'
```

2. From golden-eye, in the verified checkout, set VPS to the same SSH destination you used in step 1. Stream the reviewed script over stdin with no flags for a dry run. It prints only aggregate counts. If ready is zero, stop and report the counts.

```bash
set -euo pipefail
script=server/scripts/thumbnail_copies.py
ssh "$VPS" 'docker exec -i urpost-core-core-1 python -' < "$script"
```

3. Check available space against copy_bytes, backup and reserve. Run the normal backup and apply once. The script checks the quiet window, verifies source checksums and decodes each output before committing. Existing matching copies are checked and reused.

```bash
ssh "$VPS" 'docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 120 && docker exec urpost-core-core-1 python -m urpostcore.backup >/dev/null'
ssh "$VPS" 'docker exec -i urpost-core-core-1 python - --apply' < "$script"
ssh "$VPS" 'docker exec -i urpost-core-core-1 python -' < "$script"
ssh "$VPS" 'docker exec urpost-core-core-1 python -m urpostcore.healthcheck smoke && docker exec urpost-core-core-1 python -m urpostcore.healthcheck serve'
```

4. Return the three aggregate reports and health results with UTC timestamps on branch hermes/019. Report partial if any files were skipped, ready remains positive or the verified count differs from the expected total. Report any interruption without sensitive output. Do not remove copies or originals.
