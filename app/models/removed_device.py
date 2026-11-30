"""A PC its owner removed on the website, remembered so its agent can be told (app/services/device_removal.py)."""

from datetime import datetime, timezone

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, IndexModel

TOMBSTONE_DAYS = 30


class RemovedDevice(Document):
    ingest_key_hash: str
    user_id: PydanticObjectId
    device_name: str = ""
    removed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "removed_devices"
        indexes = [
            IndexModel([("ingest_key_hash", ASCENDING)], name="key_hash"),
            IndexModel([("removed_at", ASCENDING)], name="removed_ttl", expireAfterSeconds=TOMBSTONE_DAYS * 24 * 3600),
        ]
