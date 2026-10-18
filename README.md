# urPost Core

The lean base of urPost: a self-hosted hub that schedules, approves and publishes
an organization's content (YouTube, Facebook, Instagram, live broadcasts) and
nothing else. Everything else (AI drafts, clips, transcripts, audio repair, blog,
image studio) is an add-on that plugs in through a published contract.

Status: base skeleton (backend). Start with [docs/BLUEPRINT.md](docs/BLUEPRINT.md).

```
cd server && uv sync && uv run pytest -q tests
URPOST_DATA_DIR=./data uv run urpost-core   # http://127.0.0.1:8200/docs
```

The production app lives in `stephenvidal/urpost-hub` and is not touched by this repo.
