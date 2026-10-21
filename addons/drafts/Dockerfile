# AI drafts add-on. Its own container: it talks to core over HTTP only and never mounts core's data.
FROM python:3.12-slim
RUN pip install --no-cache-dir httpx==0.28.1 anthropic==1.11.0
WORKDIR /app
COPY drafts_addon.py article.py ./
ENV PYTHONUNBUFFERED=1
CMD ["python", "drafts_addon.py"]
