"""
Note that someone is using the website (any signed-in request). The open site
asks the API at least every 30 seconds, so "active in the last ONLINE_MINUTES"
means "has Lectio open". Written at most once a minute per account; a failure
here never fails the request.
"""

from datetime import datetime, timezone

from app.core import shared
from app.core.cache import cache
from app.models.user_activity import UserActivity

ONLINE_MINUTES = 5
WRITE_EVERY_SECONDS = 60


def _key(user_id) -> str:
    return f"active:{user_id}"


async def note_active(user_id) -> None:
    try:
        if await cache.get(_key(user_id)) is not None:
            return
        await cache.set(_key(user_id), "1", WRITE_EVERY_SECONDS)
        await UserActivity.find_one(UserActivity.user_id == user_id).upsert(
            {"$set": {UserActivity.last_active_at: datetime.now(timezone.utc)}},
            on_insert=UserActivity(user_id=user_id),
        )
    except Exception as e:  # activity is a nice-to-have; never block the person
        shared.warn("noting activity", e)
