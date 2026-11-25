# Hermes task queue

Claude (in the urPost project) can't reach the servers. Hermes can. Note: urpost-core runs on the VPS `srv1388017` (31.187.72.46) under `/opt/urpost-core`; Hermes runs on golden-eye and reaches it over SSH. Core has no `viewer-api` helper; check its state with the database or `docker compose -p urpost-core logs core` (a filed recording logs `streambox feed N filed`). This folder is how work gets across.

## The protocol
1. Claude writes a task as `ops/hermes/inbox/NNN-short-name.md` and merges it to `main`.
2. Hermes (on golden-eye) runs `git pull --ff-only` in a clean checkout of `main` and lists `ops/hermes/inbox/`.
3. For each task with no matching file in `ops/hermes/done/`, in number order: read it, check **Before you start**, run the steps in order, and stop at the first step that fails.
4. Write `ops/hermes/done/NNN-short-name.result.md` (copy `TEMPLATE.result.md`), commit it, and push it to a branch named `hermes/NNN` (never to `main`). Claude reads the branch, and Stephen merges it if he wants it kept.
5. Do not edit the task file. If a task is wrong or unsafe, write a result with `status: refused` and say why.

## Rules for every task
- **No secrets in this folder.** Tasks never contain keys, tokens or passwords; results must not either. Say `set` or `not set`. If a step needs a secret, the task names a file on golden-eye where Stephen put it (mode 0600); read it from there and never print it.
- **Only touch what the task names.** Leave the hub (`/opt/urpost-hub`, `urpost-hub-staging`), the old pipeline, the Cloudflare tunnels, Tailscale and Hermes itself exactly as they are, unless the task says otherwise.
- **Never send anything to a church channel** (church YouTube, church Facebook Page, Instagram). Rehearsals use the Test channel and Stephen's personal channel only.
- **Stop and ask, don't improvise,** for anything that is hard to undo (deleting data or volumes, changing firewall rules beyond what the task lists, restarting the hub). Write `status: blocked` with the question.
- Show real output (trimmed) for each step in the result, including failures. Say what you did not verify.

## Result statuses
`done` (every step passed), `partial` (some steps passed; list which), `blocked` (needs Stephen or Claude; say exactly what), `failed` (a step failed; output included), `refused`.

## Starting Hermes
Stephen gives Hermes this once (or on a schedule, e.g. every 30 minutes):

> Pull `main` of stephenvidal/urpost-core, read `ops/hermes/README.md`, and run any task in `ops/hermes/inbox/` that has no result in `ops/hermes/done/`, following the protocol there.
