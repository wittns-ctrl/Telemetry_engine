"""
Encrypted backups of Lectio's database (docs/backup-restore.md).

    python scripts/db_backup.py backup  [--out DIR]
    python scripts/db_backup.py restore FILE --target-db NAME [--force]

Environment: MONGODB_URI, MONGO_DB (the database to back up) and
BACKUP_PASSPHRASE (encrypts the file; without it a backup can't be read, so
keep it in a password manager as well as in the GitHub secret).

A backup is every collection except the raw readings (large, and deleted
after 7 days anyway), one JSON line per document in MongoDB's extended JSON
(types such as dates and ids survive), packed in a .tar.gz and encrypted with
AES-256-GCM using a key derived from the passphrase (scrypt). The file can't
be read or changed without the passphrase.

A restore always goes into a separate database (--target-db) and refuses to
write into one that already has data unless --force is given: check the
restored copy first, then point MONGO_DB at it.
"""

import argparse
import io
import os
import sys
import tarfile
from datetime import datetime, timezone

from bson import json_util
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from pymongo import MongoClient

MAGIC = b"LECTIOBK1"
SKIP = {"telemetry_snapshots"}  # raw readings: large and short-lived
SALT_BYTES, NONCE_BYTES = 16, 12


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


def pack(db) -> tuple[bytes, dict[str, int]]:
    """Every collection (except SKIP) as JSON lines in a .tar.gz, and the counts."""
    buf, counts = io.BytesIO(), {}
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in sorted(db.list_collection_names()):
            if name in SKIP or name.startswith("system."):
                continue
            lines = [json_util.dumps(doc, json_options=json_util.CANONICAL_JSON_OPTIONS) for doc in db[name].find()]
            data = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
            info = tarfile.TarInfo(f"{name}.jsonl")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
            counts[name] = len(lines)
    return buf.getvalue(), counts


def unpack(data: bytes) -> dict[str, list]:
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.endswith(".jsonl") or "/" in member.name:
                continue
            text = tar.extractfile(member).read().decode("utf-8")
            out[member.name[:-6]] = [json_util.loads(line) for line in text.splitlines() if line.strip()]
    return out


def backup(db, passphrase: str, out_dir: str) -> str:
    data, counts = pack(db)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"lectio-backup-{datetime.now(timezone.utc):%Y-%m-%d}.enc")
    with open(path, "wb") as f:
        f.write(encrypt(data, passphrase))
    total = sum(counts.values())
    print(f"Backed up {total} documents from {len(counts)} collections to {path} ({os.path.getsize(path) // 1024} KB)")
    for name, n in counts.items():
        print(f"  {name}: {n}")
    return path


def restore(client, path: str, passphrase: str, target_db: str, force: bool = False) -> dict[str, int]:
    with open(path, "rb") as f:
        collections = unpack(decrypt(f.read(), passphrase))
    db = client[target_db]
    busy = [n for n in collections if db[n].estimated_document_count() > 0]
    if busy and not force:
        raise SystemExit(f"{target_db} already has data in {', '.join(busy)}; restore into an empty database, or pass --force")
    counts = {}
    for name, docs in collections.items():
        if force:
            db[name].delete_many({})
        if docs:
            db[name].insert_many(docs, ordered=False)
        counts[name] = len(docs)
    print(f"Restored {sum(counts.values())} documents into {target_db}. The API rebuilds indexes when it starts on it.")
    return counts


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--out", default="backups")
    r = sub.add_parser("restore")
    r.add_argument("file")
    r.add_argument("--target-db", required=True)
    r.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    passphrase = os.environ.get("BACKUP_PASSPHRASE", "")
    if len(passphrase) < 16:
        sys.exit("Set BACKUP_PASSPHRASE (at least 16 characters).")
    client = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, serverSelectionTimeoutMS=30000)
    if args.cmd == "backup":
        backup(client[os.environ["MONGO_DB"]], passphrase, args.out)
    else:
        restore(client, args.file, passphrase, args.target_db, args.force)


if __name__ == "__main__":
    main()
