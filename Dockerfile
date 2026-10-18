# One image for urPost Core: the web app is built into it and served by the server.
FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime-base
# ffmpeg includes ffprobe: live broadcasts push the recording with it.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.12.0 /uv /usr/local/bin/uv
WORKDIR /app
COPY server/pyproject.toml server/uv.lock ./server/
RUN cd server && uv sync --frozen --no-dev --no-install-project
COPY server/ ./server/
RUN cd server && uv sync --frozen --no-dev
COPY --from=web /src/web/dist ./web/dist
ENV URPOST_DATA_DIR=/data \
    URPOST_HOST=0.0.0.0 \
    URPOST_PORT=8200 \
    URPOST_WEB_DIR=/app/web/dist \
    PATH="/app/server/.venv/bin:$PATH"
WORKDIR /app/server
VOLUME /data
EXPOSE 8200

# Test target: adds the dev dependencies (never in the production image) and runs the suite.
FROM runtime-base AS test
RUN uv sync --frozen --group dev
HEALTHCHECK NONE
CMD ["python", "-m", "pytest", "-q", "tests"]

# Production is last so an untargeted build can never include pytest.
FROM runtime-base AS runtime
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 CMD ["python", "-m", "urpostcore.healthcheck", "serve"]
CMD ["urpost-core"]
