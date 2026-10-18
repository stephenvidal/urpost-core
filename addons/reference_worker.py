"""Reference add-on: the smallest worker that follows the contract. Copy it to start a real one (transcripts, AI drafts).

It takes one job kind, `demo.describe`: reads a library item's details and writes a draft describing it. Run it as
its own process:  URPOST_URL=https://hub.example URPOST_ADDON_TOKEN=upa_... python reference_worker.py
It uses only the HTTP API; it never opens the core database or files.
"""

from __future__ import annotations

import os
import time

import httpx

KINDS = ["demo.describe"]


def handle(client: httpx.Client, job: dict) -> dict:
    media = client.get(f"/api/addon/media/{job['subject']['media_id']}").raise_for_status().json()
    client.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": 0.5}).raise_for_status()
    body = f"{media['title']} ({media['content_type']}, {media['size']} bytes)"
    draft = client.post("/api/addon/drafts", json={"title": media["title"], "body": body, "media_id": media["id"]})
    draft.raise_for_status()
    return {"content_id": draft.json()["content_id"]}


def work_once(client: httpx.Client) -> bool:
    """Takes at most one job. Returns whether there was one."""
    job = client.post("/api/addon/jobs/lease", json={"kinds": KINDS}).raise_for_status().json()["job"]
    if not job:
        return False
    try:
        result = handle(client, job)
    except Exception as e:  # noqa: BLE001  report it; the hub decides whether to retry
        client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": str(e)})
    else:
        client.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": result}).raise_for_status()
    return True


def main() -> None:
    client = httpx.Client(base_url=os.environ["URPOST_URL"], headers={"Authorization": f"Bearer {os.environ['URPOST_ADDON_TOKEN']}"}, timeout=30)
    while True:
        if not work_once(client):
            time.sleep(5)


if __name__ == "__main__":
    main()
