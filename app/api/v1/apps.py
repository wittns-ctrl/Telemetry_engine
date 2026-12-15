"""
"Apps using the most space" on a PC (approved design A + C).

The agent sends every installed app with the size Windows records for it
(POST /agent/apps): a minute after it starts, then once a day. The latest list
is kept, one per PC. "Check now" on the website (POST /devices/{id}/apps/check)
asks for a fresh one: the agent sees it on its next check-in
(AgentSettings.apps_check) and sends the list within seconds; the request then
ends, or runs out after CHECK_SECONDS. Open pages hear about each new list
over the account feed ("apps") and fetch it.
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.api.v1.ingest import get_ingest_device
from app.api.v1.metrics import parse_device_id, require_own_device
from app.core.cache import cache
from app.models.installed_apps import MAX_APPS, InstalledApp, InstalledAppsDocument
from app.models.telemetry import Device
from app.models.user import User
from app.services import account_events

router = APIRouter(tags=["Apps"])

CHECK_SECONDS = 300  # how long one "Check now" waits for the PC


def check_key(device_id) -> str:
    return f"apps-check:{device_id}"


async def apps_check_wanted(device_id) -> bool:
    """For the agent's check-in: did the owner press "Check now"?"""
    return await cache.get(check_key(device_id)) is not None


class AppsOut(BaseModel):
    apps: list[InstalledApp] = Field(default_factory=list)
    checked_at: Optional[datetime] = None  # None: the PC hasn't sent a list yet
    checking: bool = False                 # "Check now" is waiting for the PC


@router.get("/devices/{device_id}/apps", response_model=AppsOut,
            summary="Installed Apps and Their Sizes")
async def get_apps(device_id: str, current_user: User = Depends(get_current_user)):
    oid = parse_device_id(device_id)
    await require_own_device(current_user, oid)
    doc = await InstalledAppsDocument.find_one(
        InstalledAppsDocument.device_id == oid, InstalledAppsDocument.user_id == current_user.id)
    checking = await apps_check_wanted(oid)
    if doc is None:
        return AppsOut(checking=checking)
    return AppsOut(apps=doc.apps, checked_at=doc.checked_at, checking=checking)


@router.post("/devices/{device_id}/apps/check", response_model=AppsOut,
             summary="Ask a PC for a Fresh App List")
async def check_now(device_id: str, current_user: User = Depends(get_current_user)):
    oid = parse_device_id(device_id)
    await require_own_device(current_user, oid)
    await cache.set(check_key(oid), "1", CHECK_SECONDS)
    return await get_apps(device_id, current_user)


class AgentApps(BaseModel):
    apps: list[InstalledApp] = Field(..., max_length=MAX_APPS)


@router.post("/agent/apps", status_code=status.HTTP_204_NO_CONTENT,
             summary="Agent: Installed Apps and Their Sizes")
async def agent_apps(body: AgentApps, device: Device = Depends(get_ingest_device)):
    now = datetime.now(timezone.utc)
    await InstalledAppsDocument.get_pymongo_collection().update_one(
        {"device_id": device.id},
        {"$set": {"user_id": device.user_id, "apps": [a.model_dump() for a in body.apps], "checked_at": now}},
        upsert=True,
    )
    await cache.delete(check_key(device.id))
    await account_events.announce(device.user_id, {
        "type": "apps", "device_id": str(device.id), "checked_at": now.isoformat(), "count": len(body.apps)})
