# 018 · Promote the picture prompt release once

Stephen requested immediate production rollout of this cumulative urPost Core update, including the workspace from PR #125. This supersedes 017 if it is still pending. Skip only the 30-minute staging dwell for this release. No timer or configuration changes.

## Before you start

Use the checks and Bash procedure in [017](017-promote-workspace.md) on the same production VPS. Apply every guard in order. In the target lookup only, substitute `ops/hermes/inbox/018-promote-picture-prompts.md` for the 017 path. Resolve the commit that **added this file** on main. Never promote the old target. Stop if main has advanced, production is already current, the target failed, a pause or pending promotion exists, or the request expires on Dec 14, 2026 at 22:00 UTC.

## Steps

1. Follow the rest of 017 with this target. Require a successful release with the exact SHA on main and deploy, a quiet production stack and a healthy staging deployment of that SHA before using the installed one-time promotion command.
2. Keep backups, the service quiet window, smoke checks and automatic rollback. Check public production health against the target. Never send content, generate an image, start a broadcast, expose credentials or modify any other stack.
3. Follow the queue README and return the checks, UTC times, old and new hashes and backup status for **018** on branch `hermes/018`. Do not retry a failed switch.
