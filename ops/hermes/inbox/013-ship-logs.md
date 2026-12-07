# 013: Start the log shipper (logs and host numbers to Grafana Cloud)

Goal: urPost Core's container logs (production and staging) and the VPS's CPU, memory, disk and network go to Stephen's
Grafana Cloud free stack, with secrets masked before they leave (deploy/logship/README.md). After this, most questions
about "what happened on the VPS" no longer need a Hermes task.

Touch only `/opt/urpost-core/private.env` (append the lines below) and the new Compose project `urpost-logship`.

## Before you start
- Stephen has made the Grafana Cloud stack and put these in his vault, and gives them to you directly (never in git):
  `URPOST_LOGS_LOKI_URL`, `URPOST_LOGS_LOKI_USER`, `URPOST_METRICS_URL`, `URPOST_METRICS_USER`, `URPOST_LOGS_TOKEN`
  (an access policy token with `logs:write` and `metrics:write` only). If any is missing, `blocked`, naming only which.
- Nothing on air or within 2 hours on production (`healthcheck quiet --minutes 120`). Otherwise `blocked`.
- Production runs this task's commit or later (`deploy/logship/` exists in `/opt/urpost-core/src`).

## Steps
1. Back up the settings file: `install -m 600 /opt/urpost-core/private.env /opt/urpost-core/autodeploy/private.env.before-013`.
   Append the five lines plus `URPOST_LOGS_HOST_NAME=srv1388017` to `/opt/urpost-core/private.env` (still root, 0600).
   Show the file with every value of those lines replaced by `set`.
2. `docker compose -p urpost-logship -f /opt/urpost-core/src/deploy/logship/compose.yaml up -d`, then
   `docker ps --filter label=com.docker.compose.project=urpost-logship --format '{{.Names}} {{.Status}}'` and
   `docker logs --tail 40 urpost-logship-vector-1` (trimmed; it must not print the token; if it does, stop it at once,
   `status: failed`, and tell Stephen to rotate the token).
3. Which containers carry the project label: for each running container of `urpost-core` and `urpost-core-staging`,
   `docker inspect -f '{{.Name}} {{json .HostConfig.LogConfig.Config}}' <c>`. Containers made before this commit's
   deploy have no `labels` option and are skipped until their next deploy: list them.
4. In Grafana (Explore, with the read token if Stephen gave one, or ask Stephen for a screenshot): the query
   `{app="urpost-core"}` shows lines from the last 10 minutes, labelled `env` and `service`. Search the last hour for
   `rtmp://`, `Bearer `, `upa_` and `@`: every hit must be masked (`***`). Any unmasked secret: stop the shipper,
   `status: failed`, say which pattern (never paste the secret).
5. Metrics: `host_cpu_seconds_total` and `host_filesystem_used_ratio` with `instance="srv1388017"` have values.
6. Load after 15 minutes: `docker stats --no-stream urpost-logship-vector-1`.

To undo: `docker compose -p urpost-logship -f /opt/urpost-core/src/deploy/logship/compose.yaml down -v` and put the
settings file back from step 1.

## Result
`ops/hermes/done/013-ship-logs.result.md` on branch `hermes/013`: each step's output (trimmed), the shipper's CPU and
memory, which containers are labelled, and what you did not verify.
