# Transcripts add-on. Its own container: it talks to core over HTTP only and never mounts core's data.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir httpx==0.28.1 faster-whisper==1.2.1 av==16.1.0
WORKDIR /app
COPY transcripts_addon.py .
ENV PYTHONUNBUFFERED=1
# Models are cached in a volume so they download once: -v whisper-models:/root/.cache
CMD ["python", "transcripts_addon.py"]
