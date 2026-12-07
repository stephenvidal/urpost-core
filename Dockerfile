# One image for urPost Core: the web app is built into it and served by the server.
# Stages: `web` and `venv` do the building and never ship; `base` (Python and ffmpeg) changes rarely, so with the
# build cache (CI keeps it in the registry) its layers keep the same digest and a deploy only pulls what changed.
FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# The commit, shown in the corner of every page. Passed by CI; after the dependency layers so they stay cached.
ARG GIT_SHA=dev
ENV VITE_BUILD=$GIT_SHA
RUN npm run build

FROM python:3.12-slim AS base
# ffmpeg includes ffprobe: live broadcasts push the recording with it.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
ENV URPOST_DATA_DIR=/data \
    URPOST_HOST=0.0.0.0 \
    URPOST_PORT=8200 \
    URPOST_WEB_DIR=/app/web/dist \
    PATH="/app/server/.venv/bin:$PATH"
WORKDIR /app/server

# The Python environment, built with uv. Dependencies first, so they are cached until the lock file changes; the
# project itself is installed as a wheel (not editable), so the finished .venv is all that production needs.
FROM base AS venv
COPY --from=ghcr.io/astral-sh/uv:0.12.0 /uv /usr/local/bin/uv
COPY server/pyproject.toml server/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY server/urpostcore ./urpostcore
RUN uv sync --frozen --no-dev --no-editable

# Test target: adds the dev dependencies (never in the production image) and runs the suite.
FROM venv AS test
COPY --from=web /src/web/dist /app/web/dist
COPY server/ ./
RUN uv sync --frozen --group dev
HEALTHCHECK NONE
CMD ["python", "-m", "pytest", "-q", "tests"]

# Production is last so an untargeted build can never include pytest. No uv, no source tree, no tests.
FROM base AS runtime
COPY --from=venv /app/server/.venv ./.venv
COPY --from=web /src/web/dist /app/web/dist
VOLUME /data
EXPOSE 8200
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 CMD ["python", "-m", "urpostcore.healthcheck", "serve"]
# The commit, last so every layer above stays cached: /api/health reports it and the deploy timer checks it.
ARG GIT_SHA=dev
ENV URPOST_BUILD=$GIT_SHA
CMD ["urpost-core"]
