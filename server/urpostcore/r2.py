"""Cloudflare R2 (S3-compatible) by hand: signing and three calls, so no cloud SDK is needed.

A filed streambox recording is copied here as a second copy. Credentials are an R2 API token's access key id and secret
for one bucket; they are saved in the app (sealed, shown only as set/not set) or taken from URPOST_R2_* as a fallback.
Uploads stream the file in one PUT (R2 allows up to 5 GB that way) with an unsigned payload over HTTPS.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree

import httpx

REGION = "auto"
SERVICE = "s3"
UNSIGNED = "UNSIGNED-PAYLOAD"


class R2Error(Exception):
    pass


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def sign(method: str, path: str, query: str, headers: dict[str, str], payload_hash: str, amz_date: str,
         key_id: str, secret: str, region: str = REGION, service: str = SERVICE) -> str:
    """The Authorization header value (AWS Signature V4) for these exact headers (all of them are signed)."""
    lower = {k.lower(): " ".join(v.split()) for k, v in headers.items()}
    names = sorted(lower)
    canonical = "\n".join([method, path, query, "".join(f"{n}:{lower[n]}\n" for n in names), ";".join(names), payload_hash])
    day = amz_date[:8]
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = _hmac(_hmac(_hmac(_hmac(("AWS4" + secret).encode(), day), region), service), "aws4_request")
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, SignedHeaders={';'.join(names)}, Signature={sig}"


class R2:
    def __init__(self, account_id: str, bucket: str, key_id: str, secret: str, prefix: str = "",
                 transport: httpx.BaseTransport | None = None, endpoint: str | None = None) -> None:
        if not re.fullmatch(r"[a-zA-Z0-9-]{3,63}", bucket or ""):
            raise R2Error("The bucket name looks wrong")
        self.bucket, self.key_id, self.secret = bucket, key_id, secret
        self.prefix = prefix.strip("/")
        self.host = f"{account_id}.r2.cloudflarestorage.com"
        self.base = endpoint or f"https://{self.host}"
        self.client = httpx.Client(transport=transport, timeout=httpx.Timeout(30, read=600, write=600))

    def _key(self, name: str) -> str:
        return f"{self.prefix}/{name}" if self.prefix else name

    def _request(self, method: str, name: str | None, body=None, length: int | None = None, content_type: str | None = None):
        path = "/" + self.bucket + (("/" + quote(self._key(name), safe="/-_.~")) if name else "")
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        headers = {"host": self.host, "x-amz-content-sha256": UNSIGNED, "x-amz-date": now}
        if length is not None:
            headers["content-length"] = str(length)
        if content_type:
            headers["content-type"] = content_type
        query = "location=" if name is None and method == "GET" else ""
        auth = sign(method, path, query, headers, UNSIGNED, now, self.key_id, self.secret)
        send = {k: v for k, v in headers.items() if k != "host"} | {"Authorization": auth}
        try:
            r = self.client.request(method, self.base + path + (("?" + query) if query else ""), headers=send, content=body)
        except httpx.HTTPError as e:
            raise R2Error(f"Could not reach R2: {type(e).__name__}") from e
        return r

    def check(self) -> None:
        """Raises R2Error with a plain reason unless the bucket can be reached with these credentials."""
        r = self._request("HEAD", None)
        if r.status_code in (401, 403):
            raise R2Error("R2 refused the access key (check the key, its secret and that it covers this bucket)")
        if r.status_code == 404:
            raise R2Error("That bucket was not found in this account")
        if r.status_code >= 300:
            raise R2Error(f"R2 answered {r.status_code}")

    def put_file(self, path: Path, name: str, content_type: str = "application/octet-stream") -> int:
        size = path.stat().st_size
        with path.open("rb") as f:
            r = self._request("PUT", name, body=_chunks(f), length=size, content_type=content_type)
        if r.status_code >= 300:
            raise R2Error(f"R2 refused the upload ({r.status_code})")
        return size

    def get_file(self, name: str, dest: Path) -> int:
        """Downloads one object to `dest`. Raises R2Error if it is missing or refused."""
        path = "/" + self.bucket + "/" + quote(self._key(name), safe="/-_.~")
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        headers = {"host": self.host, "x-amz-content-sha256": UNSIGNED, "x-amz-date": now}
        auth = sign("GET", path, "", headers, UNSIGNED, now, self.key_id, self.secret)
        send = {k: v for k, v in headers.items() if k != "host"} | {"Authorization": auth}
        try:
            with self.client.stream("GET", self.base + path, headers=send) as r:
                if r.status_code == 404:
                    raise R2Error("That copy isn't in R2 any more")
                if r.status_code >= 300:
                    raise R2Error(f"R2 answered {r.status_code}")
                n = 0
                with dest.open("wb") as f:
                    for block in r.iter_bytes(1 << 20):
                        f.write(block)
                        n += len(block)
        except httpx.HTTPError as e:
            raise R2Error(f"Could not reach R2: {type(e).__name__}") from e
        return n

    def objects(self, max_pages: int = 200):
        """Every object in the bucket as {"key", "size", "modified"} (keys include the folder prefix), from ListObjectsV2
        a page of 1,000 at a time. Listing is a class A operation on R2 (1 million a month are free), so callers do this
        at most hourly. Ends with {"partial": True} if it stopped after `max_pages`."""
        token = ""
        for _ in range(max_pages):
            params = {"list-type": "2", "max-keys": "1000"} | ({"continuation-token": token} if token else {})
            query = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(params.items()))
            path = "/" + self.bucket
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            headers = {"host": self.host, "x-amz-content-sha256": UNSIGNED, "x-amz-date": stamp}
            auth = sign("GET", path, query, headers, UNSIGNED, stamp, self.key_id, self.secret)
            send = {k: v for k, v in headers.items() if k != "host"} | {"Authorization": auth}
            try:
                r = self.client.get(f"{self.base}{path}?{query}", headers=send)
            except httpx.HTTPError as e:
                raise R2Error(f"Could not reach R2: {type(e).__name__}") from e
            if r.status_code in (401, 403):
                raise R2Error("R2 refused to list the bucket (the access key needs read access to it)")
            if r.status_code >= 300:
                raise R2Error(f"R2 answered {r.status_code}")
            try:
                root = ElementTree.fromstring(r.content)
            except ElementTree.ParseError as e:
                raise R2Error("R2 sent a listing that could not be read") from e
            ns = root.tag[: root.tag.index("}") + 1] if root.tag.startswith("{") else ""
            for item in root.iter(f"{ns}Contents"):
                yield {"key": item.findtext(f"{ns}Key") or "", "size": int(item.findtext(f"{ns}Size") or 0),
                       "modified": item.findtext(f"{ns}LastModified") or ""}
            token = root.findtext(f"{ns}NextContinuationToken") or ""
            if (root.findtext(f"{ns}IsTruncated") or "").lower() != "true" or not token:
                return
        yield {"partial": True}

    def usage(self, max_pages: int = 200) -> dict:
        """How much the whole bucket holds: {"bytes", "objects"}, plus "parts": bytes per kind of copy (recordings,
        backups, other) as this app names them."""
        total = count = 0
        parts = {"recordings": 0, "backups": 0, "other": 0}
        partial = False
        for o in self.objects(max_pages):
            if o.get("partial"):
                partial = True
                continue
            total += o["size"]
            count += 1
            parts[self.part_of(o["key"])] += o["size"]
        return {"bytes": total, "objects": count, "parts": parts} | ({"partial": True} if partial else {})

    def relative(self, key: str) -> str | None:
        """The key inside this app's folder, or None when it is outside it. With no folder set, a key that begins
        with another app's folder (anything but recordings/ or backups/ at the top) is someone else's too."""
        if self.prefix:
            return key[len(self.prefix) + 1:] if key.startswith(self.prefix + "/") else None
        return key if key.split("/", 1)[0] in ("recordings", "backups") else None

    def part_of(self, key: str) -> str:
        rest = key[len(self.prefix) + 1:] if self.prefix and key.startswith(self.prefix + "/") else key
        top = rest.split("/", 1)[0]
        return top if top in ("recordings", "backups") else "other"

    def delete(self, key: str) -> None:
        """Removes one object by its full key (as `objects()` gives it). A key that is already gone counts as done."""
        path = "/" + self.bucket + "/" + quote(key, safe="/-_.~")
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        headers = {"host": self.host, "x-amz-content-sha256": UNSIGNED, "x-amz-date": now}
        auth = sign("DELETE", path, "", headers, UNSIGNED, now, self.key_id, self.secret)
        send = {k: v for k, v in headers.items() if k != "host"} | {"Authorization": auth}
        try:
            r = self.client.delete(self.base + path, headers=send)
        except httpx.HTTPError as e:
            raise R2Error(f"Could not reach R2: {type(e).__name__}") from e
        if r.status_code in (401, 403):
            raise R2Error("R2 refused to remove a copy (the access key needs write access to the bucket)")
        if r.status_code >= 300 and r.status_code != 404:
            raise R2Error(f"R2 answered {r.status_code}")

    def size_of(self, name: str) -> int | None:
        r = self._request("HEAD", name)
        if r.status_code == 404:
            return None
        if r.status_code >= 300:
            raise R2Error(f"R2 answered {r.status_code}")
        return int(r.headers.get("content-length", "0"))


def _chunks(f, size: int = 1 << 20):
    while block := f.read(size):
        yield block


def load(settings, db, box, org_id: int) -> dict:  # noqa: ANN001
    """What is saved for this organization (sealed in the app) over what the server's environment says."""
    from .models import ServerState

    row = db.get(ServerState, f"r2:{org_id}")
    saved = box.open((row.value or {}).get("sealed")) if row else {}
    env = {"account_id": settings.r2_account_id, "bucket": settings.r2_bucket, "key_id": settings.r2_access_key_id,
           "secret": settings.r2_secret_access_key, "prefix": settings.r2_prefix}
    return {k: (saved.get(k) or env.get(k) or "") for k in env}


def save(db, box, org_id: int, values: dict) -> None:  # noqa: ANN001
    from .models import ServerState

    row = db.get(ServerState, f"r2:{org_id}")
    sealed = box.seal(values)
    if row is None:
        db.add(ServerState(key=f"r2:{org_id}", value={"sealed": sealed}))
    else:
        row.value = {"sealed": sealed}


def forget(db, org_id: int) -> None:  # noqa: ANN001
    from .models import ServerState

    row = db.get(ServerState, f"r2:{org_id}")
    if row is not None:
        db.delete(row)


def client(settings, db, box, org_id: int, transport=None) -> R2 | None:  # noqa: ANN001
    v = load(settings, db, box, org_id)
    if not (v["account_id"] and v["bucket"] and v["key_id"] and v["secret"]):
        return None
    return R2(v["account_id"], v["bucket"], v["key_id"], v["secret"], v["prefix"], transport=transport)


def copy_media(r2: R2, settings, m) -> dict:  # noqa: ANN001
    """Copies one library file to R2 and checks the size R2 reports. Returns what to remember about it."""
    from .storage import media_path

    path = media_path(settings.media_dir, m)
    name = f"recordings/{m.org_id}/{m.id}-{path.name.split('-', 1)[-1]}"
    size = r2.put_file(path, name, m.content_type)
    got = r2.size_of(name)
    if got != size:
        raise R2Error(f"R2 reports {got} bytes, expected {size}")
    return {"key": name, "size": size, "at": datetime.now(timezone.utc).isoformat()}
