"""
When each person last used the website, for the owner page's "online" and
"last seen". One small record per account, written at most once a minute
(app/services/user_activity.py); only the time is kept, never what was opened.
Kept apart from User so a write doesn't drop the cached signed-in user.
"""

from datetime import datetime, timezone

from beanie import Document, Indexed, PydanticObjectId
from pydantic import Field


class UserActivity(Document):
    user_id: Indexed(PydanticObjectId, unique=True)
    last_active_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "user_activity"
