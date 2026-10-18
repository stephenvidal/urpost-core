# Transcripts add-on. Its own container: it talks to core over HTTP only and never mounts core's data.
FROM python:3.12-slim
RUN pip install --no-cache-dir httpx faster-whisper
WORKDIR /app
COPY transcripts_addon.py .
# Cache models in a volume so they download once: -v whisper-models:/root/.cache
CMD ["python", "transcripts_addon.py"]
