"""An off-site copy of the nightly backup, in the organization's own R2 bucket, encrypted first.

The backup zip holds the key that opens every stored login, so it is never uploaded as it is. It is encrypted here with
a recovery key made when the copy is turned on and shown once. The server keeps a sealed copy of that key (so it can
keep encrypting); the person keeps the other copy, which is the one that matters if the server is lost.

  python -m urpostcore.offsite restore <file.enc> <recovery key> <empty data dir>

Names rotate by weekday (core-Mon.zip.enc ...), so R2 holds at most seven copies without anything ever deleting.
Format: b"URPB1\\n", then repeated: 4-byte big-endian length and a Fernet token of up to 4 MiB of the zip.
"""

from __future__ import annotations

import sqlite3
import struct
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from . import r2 as r2mod

MAGIC = b"URPB1\n"
CHUNK = 4 << 20


class OffsiteError(Exception):
    pass


def new_key() -> str:
    return Fernet.generate_key().decode()


def encrypt_file(src: Path, dst: Path, key: str) -> None:
    f = Fernet(key.encode())
    with src.open("rb") as i, dst.open("wb") as o:
        o.write(MAGIC)
        while block := i.read(CHUNK):
            tok = f.encrypt(block)
            o.write(struct.pack(">I", len(tok)) + tok)


def decrypt_file(src: Path, dst: Path, key: str) -> None:
    try:
        f = Fernet(key.encode())
    except (ValueError, TypeError) as e:
        raise OffsiteError("That recovery key isn't valid") from e
    with src.open("rb") as i, dst.open("wb") as o:
        if i.read(len(MAGIC)) != MAGIC:
            raise OffsiteError("That isn't an urPost backup file")
        while head := i.read(4):
            (n,) = struct.unpack(">I", head)
            tok = i.read(n)
            if len(tok) != n:
                raise OffsiteError("The file is cut short")
            try:
                o.write(f.decrypt(tok))
            except InvalidToken as e:
                raise OffsiteError("The recovery key doesn't open this file, or the file is damaged") from e


def check_restore(zip_path: Path) -> dict:
    """Opens a decrypted backup the way a restore would: the database reads and is intact, and the key is there."""
    try:
        with zipfile.ZipFile(zip_path) as z, tempfile.TemporaryDirectory() as tmp:
            names = set(z.namelist())
            if "core.db" not in names:
                raise OffsiteError("The backup has no database")
            db = Path(tmp) / "core.db"
            db.write_bytes(z.read("core.db"))
            c = sqlite3.connect(db)
            try:
                ok = c.execute("pragma integrity_check").fetchone()[0] == "ok"
                orgs = c.execute("select count(*) from organizations").fetchone()[0]
            finally:
                c.close()
            if not ok:
                raise OffsiteError("The database in the backup is damaged")
            return {"database": "ok", "organizations": orgs, "key": "secret.key" in names}
    except zipfile.BadZipFile as e:
        raise OffsiteError("The backup isn't a readable zip") from e
    except sqlite3.DatabaseError as e:
        raise OffsiteError("The database in the backup can't be read") from e


def remote_name(when: datetime | None = None) -> str:
    return f"backups/core-{(when or datetime.now(timezone.utc)):%a}.zip.enc"


# ---- state ---------------------------------------------------------------------------------------------------

def _row(db, org_id: int):  # noqa: ANN001
    from .models import ServerState

    return db.get(ServerState, f"offsite:{org_id}")


def status(db, box, org_id: int) -> dict:  # noqa: ANN001
    row = _row(db, org_id)
    v = dict(row.value) if row else {}
    return {"enabled": bool(v.get("sealed")), "last_ok_at": v.get("last_ok_at"), "last_name": v.get("last_name"),
            "last_error": v.get("last_error"), "last_verified_at": v.get("last_verified_at"), "last_verify": v.get("last_verify")}


def _key(db, box, org_id: int) -> str | None:  # noqa: ANN001
    row = _row(db, org_id)
    return (box.open((row.value or {}).get("sealed")) or {}).get("key") if row and (row.value or {}).get("sealed") else None


def enable(db, box, org_id: int) -> str:  # noqa: ANN001
    """Turns the copy on with a new recovery key, returned once. Turning on again makes a new key."""
    from .models import ServerState

    key = new_key()
    row = _row(db, org_id)
    value = {**(row.value if row else {}), "sealed": box.seal({"key": key}), "last_error": None}
    if row is None:
        db.add(ServerState(key=f"offsite:{org_id}", value=value))
    else:
        row.value = value
    return key


def disable(db, org_id: int) -> None:  # noqa: ANN001
    row = _row(db, org_id)
    if row is not None:
        db.delete(row)


def _note(db, org_id: int, **kw) -> None:  # noqa: ANN001
    row = _row(db, org_id)
    if row is not None:
        row.value = {**row.value, **kw}


def upload(settings, db, box, org_id: int, zip_path: Path, transport=None) -> str:  # noqa: ANN001
    """Encrypts the zip and puts it in R2, then asks R2 for its size. Records what happened; raises OffsiteError."""
    key = _key(db, box, org_id)
    if not key:
        raise OffsiteError("The off-site copy is not turned on")
    client = r2mod.client(settings, db, box, org_id, transport=transport)
    if client is None:
        raise OffsiteError("The R2 login isn't saved yet (Settings › Streambox)")
    name = remote_name()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            enc = Path(tmp) / "backup.enc"
            encrypt_file(zip_path, enc, key)
            size = client.put_file(enc, name)
            got = client.size_of(name)
        if got != size:
            raise OffsiteError(f"R2 reports {got} bytes, expected {size}")
    except (r2mod.R2Error, OffsiteError, OSError) as e:
        _note(db, org_id, last_error=str(e)[:300])
        raise OffsiteError(str(e)) from e
    _note(db, org_id, last_ok_at=datetime.now(timezone.utc).isoformat(), last_name=name, last_error=None)
    return name


def verify(settings, db, box, org_id: int, transport=None) -> dict:  # noqa: ANN001
    """The restore test: downloads the newest copy from R2, decrypts it with the recovery key and opens it like a restore."""
    key = _key(db, box, org_id)
    row = _row(db, org_id)
    name = (row.value or {}).get("last_name") if row else None
    client = r2mod.client(settings, db, box, org_id, transport=transport)
    if not key or client is None or not name:
        raise OffsiteError("There is no off-site copy to test yet")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            enc, zp = Path(tmp) / "b.enc", Path(tmp) / "b.zip"
            client.get_file(name, enc)
            decrypt_file(enc, zp, key)
            result = check_restore(zp)
    except (r2mod.R2Error, OSError) as e:
        raise OffsiteError(str(e)) from e
    _note(db, org_id, last_verified_at=datetime.now(timezone.utc).isoformat(), last_verify=result)
    return result


def run_all(settings, factory, box, zip_path: Path, transport=None) -> None:  # noqa: ANN001
    """After a nightly backup: copy it for every organization that turned the off-site copy on. One failing never stops
    the others, and a failure is kept on the status, never retried blind (the next backup tries again)."""
    from .models import ServerState

    with factory() as db:
        ids = [int(k.key.split(":", 1)[1]) for k in db.query(ServerState).filter(ServerState.key.like("offsite:%"))]
    for org_id in ids:
        with factory() as db:
            try:
                upload(settings, db, box, org_id, zip_path, transport=transport)
            except OffsiteError:
                pass  # recorded on the status by upload()
            db.commit()


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "restore":
        from .backup import restore

        with tempfile.TemporaryDirectory() as tmp:
            zp = Path(tmp) / "b.zip"
            decrypt_file(Path(sys.argv[2]), zp, sys.argv[3])
            restore(zp, Path(sys.argv[4]))
        print(f"restored into {sys.argv[4]}")
    else:
        print("usage: python -m urpostcore.offsite restore <file.enc> <recovery key> <empty data dir>")
