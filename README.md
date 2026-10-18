# urPost Core

The lean base of urPost: a self-hosted hub that schedules, approves and publishes
an organization's content (YouTube, Facebook, Instagram, live broadcasts) and
nothing else. Everything else (AI drafts, clips, transcripts, audio repair, blog,
image studio) is an add-on that plugs in through a published contract.

Status: base skeleton (backend and phone-width web app). Start with [docs/BLUEPRINT.md](docs/BLUEPRINT.md).

```
cd web && npm ci && npm run build            # builds the app into web/dist
cd ../server && uv sync && uv run pytest -q tests
URPOST_DATA_DIR=./data uv run urpost-core     # app at http://127.0.0.1:8200, API docs at /docs
```

Web development with hot reload: run the server as above, then `cd web && npm run dev` (port 5174).

The production app lives in `stephenvidal/urpost-hub` and is not touched by this repo.
