# Clips add-on. Its own container: it talks to core over HTTP only and never mounts core's data.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir httpx==0.28.1
WORKDIR /app
COPY clips_addon.py .
ENV PYTHONUNBUFFERED=1
CMD ["python", "clips_addon.py"]
