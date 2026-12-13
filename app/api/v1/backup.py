"""
The nightly backup.

  POST /ops/backup   the whole database (except raw readings) as one
                     encrypted file. For GitHub's nightly job only
                     (.github/workflows/backup.yml).

GitHub can't reach the database itself: Atlas only lets this server in. So the
job asks here, with BACKUP_TOKEN in the X-Backup-Token header, and receives a
file already encrypted with BACKUP_PASSPHRASE. It never sees the passphrase or
the database address. Without both settings the endpoint is switched off.
"""

import asyncio
import hmac
import logging
import time

from fastapi import APIRouter, Header, HTTPException, Response

from app.core.config import settings
from app.models.user import User
from app.services import db_backup

logger = logging.getLogger(__name__)

router = APIRouter(tags=["System"])

# One at a time: a backup holds the whole database in memory while it's made.
_running = asyncio.Lock()


@router.post("/ops/backup", summary="Encrypted Database Backup (Nightly Job)", include_in_schema=False)
async def make_backup(x_backup_token: str = Header(default="")):
    if not db_backup.configured(settings.BACKUP_TOKEN, settings.BACKUP_PASSPHRASE):
        raise HTTPException(503, "Backups aren't set up on this server: set BACKUP_TOKEN (32+ characters) and BACKUP_PASSPHRASE (16+).")
    if not hmac.compare_digest(x_backup_token.strip().encode(), settings.BACKUP_TOKEN.strip().encode()):
        raise HTTPException(403, "Wrong backup token.")
    if _running.locked():
        raise HTTPException(409, "A backup is already being made.")

    async with _running:
        started = time.perf_counter()
        # The database Beanie was set up with (also the test suite's in-memory one).
        database = User.get_pymongo_collection().database
        blob, documents = await db_backup.create(database, settings.BACKUP_PASSPHRASE.strip())
    logger.info("Backup made: %d documents, %d KB, %.1f s", documents, len(blob) // 1024, time.perf_counter() - started)
    return Response(
        blob,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{db_backup.file_name()}"',
            "Cache-Control": "no-store",
        },
    )
