# NAS add-on. Its own container: it talks to core over HTTP only and writes to a mounted NAS folder (/nas).
FROM python:3.12-slim
RUN pip install --no-cache-dir httpx==0.28.1
WORKDIR /app
COPY nas_addon.py .
ENV PYTHONUNBUFFERED=1
CMD ["python", "nas_addon.py"]
