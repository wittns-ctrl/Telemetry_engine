"""A PC's installed apps and the space each takes (approved design A + C).

One document per PC, replaced by each list the agent sends (once a day and on
"Check now"). Only names, publishers, sizes and install dates.
"""

from datetime import datetime, timezone
from typing import Optional

from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field
from pymongo import ASCENDING, IndexModel

MAX_APPS = 1000


class InstalledApp(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    publisher: Optional[str] = Field(None, max_length=120)
    size_mb: Optional[float] = Field(None, ge=0, le=100_000_000)  # None: the app doesn't tell Windows
    installed_on: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class InstalledAppsDocument(Document):
    user_id: PydanticObjectId
    device_id: PydanticObjectId
    apps: list[InstalledApp] = Field(default_factory=list, max_length=MAX_APPS)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "installed_apps"
        indexes = [
            IndexModel([("device_id", ASCENDING)], name="device", unique=True),
            IndexModel([("user_id", ASCENDING)], name="user"),
        ]
