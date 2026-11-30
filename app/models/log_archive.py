"""
One day of an account's activity log, zipped (gzip JSON lines), made just
before MongoDB deletes the raw entries at 7 days (app/services/log_archive.py).
Kept ARCHIVE_DAYS, then MongoDB deletes it too.
"""

from datetime import datetime, timezone

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel

ARCHIVE_DAYS = 90


class LogArchive(Document):
    user_id: str
    day: str  # YYYY-MM-DD, UTC
    entries: int
    raw_bytes: int
    data: bytes  # gzip of one JSON object per line
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "log_archives"
        indexes = [
            IndexModel([("user_id", ASCENDING), ("day", DESCENDING)], name="user_day", unique=True),
            IndexModel([("created_at", ASCENDING)], name="created_ttl", expireAfterSeconds=ARCHIVE_DAYS * 24 * 3600),
        ]
