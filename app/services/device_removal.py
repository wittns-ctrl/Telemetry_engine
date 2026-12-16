"""
Removing a PC from an account, from either side:

  * the owner removes it on the website (DELETE /devices/{id}): a tombstone
    keeps the PC's key hash for TOMBSTONE_DAYS, so the next time its agent
    calls in it is told "this PC was removed" (410) and asks the person at the
    PC whether to uninstall itself;
  * the agent is uninstalled on the PC and the person agrees to remove it from
    the account too (DELETE /agent/device): no tombstone is needed.

Either way all of the PC's data goes, and every open page of the account is
told (account_events "device_removed").
"""

import logging

from app.core.websocket_manager import manager as stream_manager
from app.models.ai_script import AiScript
from app.models.alert import AnomalyAlertDocument
from app.models.audit_log import AuditEventType
from app.models.daily_report import DailyReport
from app.models.installed_apps import InstalledAppsDocument
from app.models.fix import FixRequest
from app.models.incident import Incident
from app.models.location import LocationHistory
from app.models.removed_device import RemovedDevice
from app.models.rollup import TelemetryRollupDocument
from app.models.telemetry import Device, TelemetrySnapshotDocument
from app.services import account_events, activity
from app.services.anomaly_engine import anomaly_engine

logger = logging.getLogger(__name__)


async def remove_device(device: Device, by: str) -> None:
    """Delete the PC and everything it sent. by: "owner" (website), "pc" (agent
    uninstalled) or "unpaid" (no plan for UNPAID_DELETE_DAYS, app/services/billing.py)."""
    user_id, device_id = device.user_id, device.id
    if by in ("owner", "unpaid") and device.ingest_key_hash:
        await RemovedDevice(ingest_key_hash=device.ingest_key_hash, user_id=user_id,
                            device_name=device.device_name).insert()
    await anomaly_engine.clear_device_state(str(user_id), str(device_id))
    await stream_manager.disconnect_device(str(user_id), str(device_id))
    # Nothing cascades automatically. The device record goes last so a
    # failure part-way leaves it visible and the delete can be retried.
    readings = await TelemetrySnapshotDocument.find(
        TelemetrySnapshotDocument.device_id == device_id, TelemetrySnapshotDocument.user_id == user_id).delete()
    await TelemetryRollupDocument.find(
        TelemetryRollupDocument.device_id == device_id, TelemetryRollupDocument.user_id == user_id).delete()
    await LocationHistory.find(LocationHistory.device_id == device_id, LocationHistory.user_id == user_id).delete()
    await DailyReport.find(DailyReport.device_id == device_id, DailyReport.user_id == user_id).delete()
    await InstalledAppsDocument.find(
        InstalledAppsDocument.device_id == device_id, InstalledAppsDocument.user_id == user_id).delete()
    await Incident.find(Incident.device_id == device_id, Incident.user_id == user_id).delete()
    await AiScript.find(AiScript.device_id == device_id, AiScript.user_id == user_id).delete()
    alerts = await AnomalyAlertDocument.find(
        AnomalyAlertDocument.device_id == device_id, AnomalyAlertDocument.user_id == user_id).delete()
    await FixRequest.find(FixRequest.device_id == device_id, FixRequest.user_id == user_id).delete()
    await device.delete()
    await activity.record(str(user_id), AuditEventType.DEVICE_REMOVED, device_id=str(device_id),
                          device_name=device.device_name, by=by)
    await account_events.announce(user_id, {"type": "device_removed", "device_id": str(device_id),
                                            "device_name": device.device_name, "by": by})
    logger.info("Device %s removed (%s): %s readings, %s alerts", device_id, by,
                getattr(readings, "deleted_count", 0), getattr(alerts, "deleted_count", 0))
