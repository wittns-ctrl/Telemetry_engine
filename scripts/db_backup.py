"""
Encrypted backups of Lectio's database (docs/backup-restore.md).

    python scripts/db_backup.py backup  [--out DIR]
    python scripts/db_backup.py restore FILE --target-db NAME [--force]

Environment: MONGODB_URI, MONGO_DB (the database to back up) and
BACKUP_PASSPHRASE (encrypts the file; without it a backup can't be read, so
keep it in a password manager as well as on Render).

What a backup holds and how it's encrypted: app/services/db_backup.py. The
nightly backup is made by the API with the same code (app/api/v1/backup.py).

A restore always goes into a separate database (--target-db) and refuses to
write into one that already has data unless --force is given: check the
restored copy first, then point MONGO_DB at it.
"""

import argparse
import os
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from anywhere
from app.services.db_backup import (  # noqa: E402
    MIN_PASSPHRASE_LENGTH, decrypt, encrypt, file_name, included, pack, to_line, unpack,
)


def backup(db, passphrase: str, out_dir: str) -> str:
    collections = {name: [to_line(doc) for doc in db[name].find()] for name in included(db.list_collection_names())}
    counts = {name: len(lines) for name, lines in collections.items()}
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, file_name())
    with open(path, "wb") as f:
        f.write(encrypt(pack(collections), passphrase))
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
    if len(passphrase) < MIN_PASSPHRASE_LENGTH:
        sys.exit(f"Set BACKUP_PASSPHRASE (at least {MIN_PASSPHRASE_LENGTH} characters).")
    client = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, serverSelectionTimeoutMS=30000)
    if args.cmd == "backup":
        backup(client[os.environ["MONGO_DB"]], passphrase, args.out)
    else:
        restore(client, args.file, passphrase, args.target_db, args.force)


if __name__ == "__main__":
    main()
