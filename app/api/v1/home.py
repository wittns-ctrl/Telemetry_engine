"""
The first Home screen in one request (GET /home): the user's PCs, the newest
reading of the first one, its open alerts and the unread alert count. Before,
the website asked for these one after another, so on a slow connection each
round trip added seconds before anything showed.
"""

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.api.v1.devices import _to_response
from app.core.cache import cache, latest_key
from app.models.alert import AnomalyAlertDocument
from app.models.telemetry import Device
from app.models.user import User
from app.schemas.api import AlertResponse, DeviceResponse, TelemetrySnapshotResponse
from app.services.storage_service import StorageService

router = APIRouter(tags=["Home"])


class HomeResponse(BaseModel):
    devices: list[DeviceResponse]
    latest: Optional[TelemetrySnapshotResponse] = None  # newest reading of devices[0]
    alerts: list[AlertResponse] = []                    # open alerts of devices[0]
    unread_alerts: int = 0                              # across all the user's PCs


def alert_response(a: AnomalyAlertDocument) -> AlertResponse:
    return AlertResponse(
        id=str(a.id), user_id=str(a.user_id), device_id=str(a.device_id), rule_name=a.rule_name,
        severity=a.severity.value, metric_name=a.metric_name, trigger_value=a.trigger_value,
        threshold_limit=a.threshold_limit, message=a.message, is_active=a.is_active,
        created_at=a.created_at, resolved_at=a.resolved_at, resolved_reason=a.resolved_reason,
        last_breach_at=a.last_breach_at, read_at=a.read_at,
    )


async def _latest(user: User, device: Optional[Device]) -> Optional[TelemetrySnapshotResponse]:
    if device is None:
        return None
    cached = await cache.get(latest_key(device.id))
    if cached is not None:
        return TelemetrySnapshotResponse.model_validate_json(cached)
    stored = await StorageService.get_historical_telemetry(user_id=str(user.id), device_id=str(device.id), limit=1)
    return TelemetrySnapshotResponse.from_document(stored[0]) if stored else None


async def _open_alerts(user: User, device: Optional[Device]) -> list[AlertResponse]:
    if device is None:
        return []
    found = await AnomalyAlertDocument.find(
        AnomalyAlertDocument.user_id == user.id, AnomalyAlertDocument.device_id == device.id,
        AnomalyAlertDocument.is_active == True,  # noqa: E712
    ).sort("-created_at").limit(50).to_list()
    return [alert_response(a) for a in found]


async def _unread(user: User) -> int:
    return await AnomalyAlertDocument.find(
        AnomalyAlertDocument.user_id == user.id, AnomalyAlertDocument.read_at == None,  # noqa: E711
    ).count()


@router.get("/home", response_model=HomeResponse, summary="Everything the First Home Screen Shows")
async def home(current_user: User = Depends(get_current_user)):
    devices = await StorageService.get_user_devices(str(current_user.id))
    first = devices[0] if devices else None
    latest, alerts, unread = await asyncio.gather(
        _latest(current_user, first), _open_alerts(current_user, first), _unread(current_user))
    return HomeResponse(devices=[_to_response(d) for d in devices], latest=latest, alerts=alerts, unread_alerts=unread)
