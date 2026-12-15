"""
The owner page (approved design A + C, without the sign-ups chart): four
totals and every account with when it joined, when it was last seen and its
PCs. Only the emails in OWNER_EMAILS may open it; everyone else gets 404.

It shows accounts and activity only: never a PC's readings, location, apps
or logs.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import require_owner
from app.core.config import settings
from app.models.telemetry import Device
from app.models.user import User
from app.models.user_activity import UserActivity
from app.services.user_activity import ONLINE_MINUTES

router = APIRouter(prefix="/owner", tags=["Owner"])


class OwnerAccount(BaseModel):
    id: str
    email: str
    joined: datetime
    last_seen: Optional[datetime] = None  # last use of the website (or sign-in)
    online: bool = False
    pcs: int = 0                          # linked PCs
    pcs_reporting: int = 0                # of those, sending readings now
    pcs_last_seen: Optional[datetime] = None
    agent_versions: list[str] = []


class OwnerOverview(BaseModel):
    accounts: int
    new_this_week: int
    online_now: int
    pcs_linked: int
    pcs_reporting: int
    active_this_week: int
    online_minutes: int = ONLINE_MINUTES
    people: list[OwnerAccount]


def _aware(t: Optional[datetime]) -> Optional[datetime]:
    if t is not None and t.tzinfo is None:
        return t.replace(tzinfo=timezone.utc)  # MongoDB hands back naive UTC
    return t


def _version_key(v: str):
    try:
        return tuple(int(p) for p in v.split("."))
    except ValueError:
        return (-1,)


@router.get("/overview", response_model=OwnerOverview, summary="Accounts and Who's Online (owner only)")
async def overview(_: User = Depends(require_owner)):
    now = datetime.now(timezone.utc)
    online_since = now - timedelta(minutes=ONLINE_MINUTES)
    reporting_since = now - timedelta(minutes=max(settings.OFFLINE_ALERT_MINUTES, 1))
    week_ago = now - timedelta(days=7)

    users = await User.find_all().to_list()
    active = {a.user_id: _aware(a.last_active_at) for a in await UserActivity.find_all().to_list()}
    devices: dict = {}
    for d in await Device.find(Device.is_active == True).to_list():  # noqa: E712 (Beanie query)
        devices.setdefault(d.user_id, []).append(d)

    people = []
    for u in users:
        seen = [t for t in (active.get(u.id), _aware(u.last_login_at)) if t is not None]
        last_seen = max(seen) if seen else None
        pcs = devices.get(u.id, [])
        pc_seen = [t for t in (_aware(d.last_seen) for d in pcs) if t is not None]
        people.append(OwnerAccount(
            id=str(u.id),
            email=str(u.email),
            joined=_aware(u.created_at),
            last_seen=last_seen,
            online=active.get(u.id) is not None and active[u.id] >= online_since,
            pcs=len(pcs),
            pcs_reporting=sum(1 for t in pc_seen if t >= reporting_since),
            pcs_last_seen=max(pc_seen) if pc_seen else None,
            agent_versions=sorted({d.agent_version for d in pcs if d.agent_version}, key=_version_key, reverse=True),
        ))

    # Online first, then most recently seen; never-seen accounts last.
    people.sort(key=lambda p: (not p.online, -p.last_seen.timestamp() if p.last_seen else float("inf")))

    return OwnerOverview(
        accounts=len(people),
        new_this_week=sum(1 for p in people if p.joined >= week_ago),
        online_now=sum(1 for p in people if p.online),
        pcs_linked=sum(p.pcs for p in people),
        pcs_reporting=sum(p.pcs_reporting for p in people),
        active_this_week=sum(1 for p in people if p.last_seen is not None and p.last_seen >= week_ago),
        people=people,
    )
