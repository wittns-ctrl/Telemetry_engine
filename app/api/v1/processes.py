"""
Every program running on a PC, on demand ("Show all programs" on Home).

Readings carry only the 10 busiest programs. When the owner opens the full
list, the website asks for it (POST /devices/{id}/processes/watch, repeated
every 30 s while it stays open). The agent sees that on its next check-in
(AgentSettings.full_processes) and sends every running program every 5 s
(POST /agent/processes) until the request runs out, WATCH_SECONDS after the
last one. The list goes straight to the owner's open pages over the account
feed and is kept in the cache for a few seconds only: never in the database.

Only names, process ids and processor, memory and disk use: never window
titles, files or command lines.
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.api.v1.ingest import get_ingest_device
from app.api.v1.metrics import parse_device_id, require_own_device
from app.core.cache import cache
from app.models.telemetry import Device, ProcessMetrics
from app.models.user import User
from app.services import account_events

router = APIRouter(tags=["Programs"])

WATCH_SECONDS = 60     # how long one request from the website lasts
KEEP_SECONDS = 30      # how long the last full list is kept for a page that opens late
MAX_PROCESSES = 1000


def wanted_key(device_id) -> str:
    return f"procs-wanted:{device_id}"


def list_key(device_id) -> str:
    return f"procs:{device_id}"


async def full_list_wanted(device_id) -> bool:
    """For the agent's check-in: is someone looking at the full list?"""
    return await cache.get(wanted_key(device_id)) is not None


class FullList(BaseModel):
    processes: list[ProcessMetrics] = Field(default_factory=list, max_length=MAX_PROCESSES)
    at: Optional[datetime] = None


class WatchReply(BaseModel):
    watching_seconds: int = WATCH_SECONDS
    latest: Optional[FullList] = None  # the last list, if one arrived in the last few seconds


@router.post("/devices/{device_id}/processes/watch", response_model=WatchReply,
             summary="Ask a PC for Every Running Program (for a Minute)")
async def watch(device_id: str, current_user: User = Depends(get_current_user)):
    oid = parse_device_id(device_id)
    await require_own_device(current_user, oid)
    await cache.set(wanted_key(oid), "1", WATCH_SECONDS)
    raw = await cache.get(list_key(oid))
    return WatchReply(latest=FullList.model_validate_json(raw) if raw else None)


class AgentFullList(BaseModel):
    processes: list[ProcessMetrics] = Field(..., max_length=MAX_PROCESSES)


@router.post("/agent/processes", status_code=status.HTTP_204_NO_CONTENT,
             summary="Agent: Every Running Program, While Someone Is Looking")
async def agent_full_list(body: AgentFullList, device: Device = Depends(get_ingest_device)):
    if not await full_list_wanted(device.id):
        return  # nobody is looking any more: drop it
    full = FullList(processes=body.processes, at=datetime.now(timezone.utc))
    await cache.set(list_key(device.id), full.model_dump_json(), KEEP_SECONDS)
    await account_events.announce(device.user_id, {
        "type": "processes", "device_id": str(device.id), **full.model_dump(mode="json")})
