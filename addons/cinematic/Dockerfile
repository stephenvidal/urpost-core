# Cinematic Bible study add-on. Its own container: it talks to core over HTTP only and never mounts core's data.
# Built from the addons/ folder (compose.yaml and CI give that as the context) so it can reuse the AI drafts add-on's
# AI providers instead of keeping a second copy.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir httpx==0.28.1 anthropic==1.11.0 numpy==2.5.5 pillow==12.1.1
WORKDIR /app
COPY cinematic/fetch_assets.sh /tmp/fetch_assets.sh
RUN sh /tmp/fetch_assets.sh /app/assets && rm /tmp/fetch_assets.sh
COPY drafts/drafts_addon.py drafts/article.py /drafts/
COPY cinematic/engine engine/
COPY cinematic/cinematic_addon.py cinematic/proofread_ai.py ./
ENV PYTHONUNBUFFERED=1 URPOST_CINEMATIC_ASSETS=/app/assets
CMD ["python", "cinematic_addon.py"]
