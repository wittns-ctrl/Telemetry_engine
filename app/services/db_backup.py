"""
The encrypted backup file: making one and reading one.

Used by POST /ops/backup (the nightly backup, app/api/v1/backup.py) and by
scripts/db_backup.py (backups and restores by hand), so both write and read
the same format. Nothing here loads the app's settings: the script runs
without a full configuration.

A backup is every collection except the raw readings (large, and deleted
after 7 days anyway), one JSON line per document in MongoDB's extended JSON
(types such as dates and ids survive), packed in a .tar.gz and encrypted with
AES-256-GCM using a key derived from the passphrase (scrypt). The file can't
be read or changed without the passphrase.
"""

import asyncio
import io
import os
import tarfile
from datetime import datetime, timezone

from bson import json_util
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"LECTIOBK1"
SKIP = {"telemetry_snapshots"}  # raw readings: large and short-lived
SALT_BYTES, NONCE_BYTES = 16, 12
MIN_PASSPHRASE_LENGTH = 16
MIN_TOKEN_LENGTH = 32


def configured(token: str | None, passphrase: str | None) -> bool:
    """Both nightly backup settings are present and long enough to be safe."""
    return len((token or "").strip()) >= MIN_TOKEN_LENGTH and len((passphrase or "").strip()) >= MIN_PASSPHRASE_LENGTH


def _key(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(passphrase.encode("utf-8"))


def encrypt(data: bytes, passphrase: str) -> bytes:
    salt, nonce = os.urandom(SALT_BYTES), os.urandom(NONCE_BYTES)
    return MAGIC + salt + nonce + AESGCM(_key(passphrase, salt)).encrypt(nonce, data, MAGIC)


def decrypt(blob: bytes, passphrase: str) -> bytes:
    if not blob.startswith(MAGIC):
        raise ValueError("not a Lectio backup file")
    rest = blob[len(MAGIC):]
    salt, nonce, sealed = rest[:SALT_BYTES], rest[SALT_BYTES:SALT_BYTES + NONCE_BYTES], rest[SALT_BYTES + NONCE_BYTES:]
    return AESGCM(_key(passphrase, salt)).decrypt(nonce, sealed, MAGIC)  # raises if the passphrase is wrong


def included(names) -> list[str]:
    """The collections a backup holds, out of everything in the database."""
    return sorted(n for n in names if n not in SKIP and not n.startswith("system."))


def to_line(doc: dict) -> str:
    return json_util.dumps(doc, json_options=json_util.CANONICAL_JSON_OPTIONS)


def pack(collections: dict[str, list[str]]) -> bytes:
    """{collection: [JSON line, ...]} as a .tar.gz with one file per collection."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, lines in collections.items():
            data = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
            info = tarfile.TarInfo(f"{name}.jsonl")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def unpack(data: bytes) -> dict[str, list]:
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.endswith(".jsonl") or "/" in member.name:
                continue
            text = tar.extractfile(member).read().decode("utf-8")
            out[member.name[:-6]] = [json_util.loads(line) for line in text.split("\n") if line.strip()]
    return out


def file_name() -> str:
    return f"lectio-backup-{datetime.now(timezone.utc):%Y-%m-%d}.enc"


async def create(db, passphrase: str) -> tuple[bytes, int]:
    """(encrypted backup, number of documents) of an async database."""
    collections = {}
    for name in included(await db.list_collection_names()):
        collections[name] = [to_line(doc) async for doc in db[name].find()]
    # Compressing and deriving the key take a moment: off the event loop, so
    # other requests keep being answered.
    blob = await asyncio.to_thread(lambda: encrypt(pack(collections), passphrase))
    return blob, sum(len(lines) for lines in collections.values())
