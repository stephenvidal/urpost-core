# Logs and a few numbers off the VPS

Until now, finding out what happened on the VPS meant a Hermes task and a "run 00N". The log shipper sends urPost Core's
container logs and the host's CPU, memory, disk and network to **Grafana Cloud's free tier** (50 GB of logs and 10,000
metric series a month, kept 14 days, 3 users; checked Dec 7, 2026), so Stephen, and Claude with a read-only Grafana
token, can search them from anywhere.

- **What is sent:** the logs of every container in the `urpost-core` (production) and `urpost-core-staging` projects,
  labelled `env` (production/staging), `service` (core, front, mediamtx, transcripts…) and `level` (error, warning, info,
  guessed from the words); a count of lines per service and level; host CPU, memory, load, disks and network every
  minute. Nothing from the hub, the old pipeline, Hermes or anything else on the VPS.
- **What is never sent:** secrets. The app already masks stream keys; the shipper masks again before sending: stream
  URLs' last part, `k<id>-…` streambox keys, bearer/basic credentials, `upa_` add-on keys, `key=`/`token=`/`secret=`/
  `password=` values and JSON fields of those names, and e-mail addresses. CI runs `vector.tests.yaml` against these
  masks on every change.
- **How:** one small container (Vector, `cpu_shares: 128`, 192 MB) in its own Compose project `urpost-logship`, reading
  Docker's log files read-only. No Docker socket, no open port. It starts from "now" (no history). If Grafana can't be
  reached it keeps up to 256 MB on disk and sends it later. A deploy never restarts it.

## Set it up
1. Stephen: create a free Grafana Cloud account and stack. In it, open **Connections › Add new connection › Hosted logs**
   and **Hosted Prometheus metrics** and note each one's URL and user (a number). Create an **access policy token** with
   `logs:write` and `metrics:write` only.
2. Add to `/opt/urpost-core/private.env` (Stephen gives the token to Hermes from his vault; it is never in git):
   ```
   URPOST_LOGS_LOKI_URL=https://logs-prod-XXX.grafana.net
   URPOST_LOGS_LOKI_USER=<logs user number>
   URPOST_METRICS_URL=https://prometheus-prod-XX-prod-XX.grafana.net/api/prom/push
   URPOST_METRICS_USER=<metrics user number>
   URPOST_LOGS_TOKEN=<the access policy token>
   URPOST_LOGS_HOST_NAME=srv1388017
   ```
3. Start it: `docker compose -p urpost-logship -f /opt/urpost-core/src/deploy/logship/compose.yaml up -d`
   (Hermes task 013). Logs appear in Grafana › Explore › Loki with `{app="urpost-core", env="production"}`.
4. For Claude: a second access policy token with `logs:read` and `metrics:read` only, saved as a Network secret for
   cloud sessions, so a session can look without asking Hermes.

Containers started before the `labels` logging option was added to `compose.yaml` (Dec 7, 2026) carry no project label
and are skipped; each stack is recreated with it at its next deploy.

## Useful searches
- Errors in production today: `{app="urpost-core", env="production", level="error"}`
- A broadcast: `{app="urpost-core", env="production", service="core"} |= "broadcast"`
- The streambox: `{app="urpost-core", service="mediamtx"}`
- Disk: `host_filesystem_used_ratio{instance="srv1388017"}`; CPU waiting on disk: `rate(host_cpu_seconds_total{mode="iowait"}[5m])`; error lines per service: `urpost_log_lines_total{level="error"}`

## Turn it off
`docker compose -p urpost-logship -f /opt/urpost-core/src/deploy/logship/compose.yaml down` (keeps nothing that matters;
the on-disk buffer volume can be removed with `-v`).
