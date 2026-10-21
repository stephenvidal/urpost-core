"""NAS add-on: moves aired recordings off the server onto a folder (a mounted NAS share) and brings them back.

Takes the job kinds `offload` and `restore`. Core decides what may leave and when; this program only copies.
  offload: download the recording through the core API into the NAS folder, read the copy back from the NAS and
           hash it, then tell core the checksum. Core hashes its own file again and deletes it only if they match.
  restore: read the file from the NAS folder, check it against the checksum core recorded, send it up in pieces;
           core checks it again before putting it back in the library.
Nothing here ever deletes a file on the NAS.

  URPOST_URL=https://core.example URPOST_ADDON_TOKEN=upa_... URPOST_NAS_DIR=/nas python nas_addon.py

Give its key the scopes jobs.work, media.read and media.offload, and the kinds offload and restore.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import time
from pathlib import Path

import httpx

KINDS = ["offload", "restore"]
MB = 2**20
PIECE = 8 * MB
BEAT_S = 20  # the lease is 120 s; ask for more time well inside it
# Free space to leave on the NAS. URPOST_NAS_MARGIN_MB=0 or less turns the check off: Docker Desktop reports a mapped
# network drive as a small made-up disk, and a real shortage still fails the copy (and leaves core's file in place).
MARGIN = int(os.environ.get("URPOST_NAS_MARGIN_MB", "2048")) * MB


class JobError(Exception):
    def __init__(self, message: str, retry: bool = True) -> None:
        super().__init__(message)
        self.retry = retry


class LeaseLost(Exception):
    """Core gave the job to someone else or cancelled it: stop and leave nothing half-reported."""


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")[:100] or "file"


class Beat:
    def __init__(self, client: httpx.Client, job_id: int) -> None:
        self.client, self.job_id, self.last = client, job_id, 0.0

    def __call__(self, progress: float | None = None) -> None:
        if time.monotonic() - self.last < BEAT_S:
            return
        self.last = time.monotonic()
        r = self.client.post(f"/api/addon/jobs/{self.job_id}/heartbeat", json={"progress": progress})
        if r.status_code == 409:
            raise LeaseLost()
        r.raise_for_status()


def hash_file(path: Path, beat: Beat, size: int) -> str:
    h, done = hashlib.sha256(), 0
    with path.open("rb") as f:
        for block in iter(lambda: f.read(MB), b""):
            h.update(block)
            done += len(block)
            beat(0.5 + 0.45 * done / max(size, 1))
    return h.hexdigest()


def place(nas: Path, media_id: int, filename: str) -> tuple[str, Path]:
    where = f"{media_id}-{safe_name(filename)}"
    return where, nas / where


def inside(nas: Path, where: str) -> Path:
    p = (nas / where).resolve()
    if nas.resolve() not in p.parents:
        raise JobError("The recorded NAS location isn't inside the NAS folder", retry=False)
    return p


def offload(client: httpx.Client, job: dict, nas: Path, beat: Beat) -> dict:
    mid = job["subject"]["media_id"]
    info = client.get(f"/api/addon/media/{mid}").raise_for_status().json()
    size = int(info["size"])
    nas.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(nas).free
    if MARGIN > 0 and free < size + MARGIN:
        raise JobError(f"The NAS has {free // MB} MB free; this recording needs {size // MB} MB and {MARGIN // MB} MB spare")
    where, dest = place(nas, mid, info["filename"])
    part = nas / ".incoming" / f"{where}.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    h, got = hashlib.sha256(), 0
    try:
        with client.stream("GET", f"/api/addon/media/{mid}/file") as r:
            if r.status_code != 200:
                raise JobError(f"Core wouldn't send the file ({r.status_code})")
            with part.open("wb") as out:
                for block in r.iter_bytes(MB):
                    out.write(block)
                    h.update(block)
                    got += len(block)
                    beat(0.5 * got / max(size, 1))
                out.flush()
                os.fsync(out.fileno())
        if got != size:
            raise JobError(f"Received {got} bytes of {size}")
        if info.get("sha256") and h.hexdigest() != info["sha256"]:
            raise JobError("The download doesn't match the checksum core has on record")
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)
    back = hash_file(dest, beat, size)  # read it again from the NAS: this is what core compares with its own file
    if back != h.hexdigest() or dest.stat().st_size != size:
        raise JobError("The copy on the NAS doesn't read back the same; it was not accepted")
    r = client.post(f"/api/addon/jobs/{job['id']}/offloaded", json={"sha256": back, "size": size, "where": where})
    if r.status_code == 409:
        raise JobError("Core kept the file: " + _detail(r), retry=False)
    r.raise_for_status()
    return {"where": where}


def restore(client: httpx.Client, job: dict, nas: Path, beat: Beat) -> dict:
    payload = job.get("payload") or {}
    src = inside(nas, payload.get("where") or "")
    if not src.is_file():
        raise JobError(f"The file isn't on the NAS at {payload.get('where')}", retry=False)
    size = src.stat().st_size
    if payload.get("size") and size != payload["size"]:
        raise JobError("The file on the NAS is a different size than core recorded", retry=False)
    if payload.get("sha256") and hash_file(src, beat, size) != payload["sha256"]:
        raise JobError("The file on the NAS no longer matches its checksum; it was not sent", retry=False)
    offset, tries = 0, 0
    with src.open("rb") as f:
        while offset < size:
            f.seek(offset)
            data = f.read(PIECE)
            r = client.put(f"/api/addon/jobs/{job['id']}/restore", params={"offset": offset}, content=data)
            if r.status_code == 409 and isinstance(r.json().get("detail"), dict):  # resume where the server says it stopped
                tries += 1
                if tries > 5:
                    raise JobError("The server keeps disagreeing about how much it has")
                offset = int(r.json()["detail"]["received"])
                continue
            if r.status_code == 409:
                raise LeaseLost()
            if r.status_code == 507:
                raise JobError(_detail(r))
            r.raise_for_status()
            offset = int(r.json()["received"])
            beat(offset / size)
    r = client.post(f"/api/addon/jobs/{job['id']}/restore/finish")
    if r.status_code == 409:
        raise JobError("Core refused the returned file: " + _detail(r))
    r.raise_for_status()
    return {}


def _detail(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
        return d.get("message", "") if isinstance(d, dict) else str(d)
    except ValueError:
        return r.text[:200]


HANDLERS = {"offload": offload, "restore": restore}


def work_once(client: httpx.Client, nas: Path) -> bool:
    """Takes at most one job. Returns whether there was one."""
    job = client.post("/api/addon/jobs/lease", json={"kinds": KINDS}).raise_for_status().json()["job"]
    if not job:
        return False
    try:
        result = HANDLERS[job["kind"]](client, job, nas, Beat(client, job["id"]))
    except LeaseLost:
        return True
    except JobError as e:
        client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": str(e), "retry": e.retry})
    except (OSError, httpx.HTTPError) as e:
        client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": f"{type(e).__name__}: {e}"[:300]})
    else:
        _ = result  # core completed the job itself when it accepted the file (offloaded / restore/finish)
    return True


def current_token() -> str:
    if os.environ.get("URPOST_ADDON_TOKEN"):
        return os.environ["URPOST_ADDON_TOKEN"]
    try:
        return Path(os.environ.get("URPOST_ADDON_TOKEN_FILE", "/key/token")).read_text().strip()
    except OSError:
        return ""


def main() -> None:
    nas = Path(os.environ.get("URPOST_NAS_DIR", "/nas"))
    client, token = None, ""
    while True:
        latest = current_token()
        if not latest:
            time.sleep(10)
            continue
        if client is None or latest != token:
            token = latest
            client = httpx.Client(base_url=os.environ.get("URPOST_URL", "http://core:8200"),
                                  headers={"Authorization": f"Bearer {token}"}, timeout=httpx.Timeout(60, read=300))
        try:
            busy = work_once(client, nas)
        except httpx.HTTPError:
            busy = False
        if not busy:
            time.sleep(30)


if __name__ == "__main__":
    main()
