"""
What a PC is doing right now, in one word, from its last sign of life (a
reading or an agent check-in) and the goodbye its agent sends when it stops
normally (app/api/v1/incidents.py):

    online         readings or check-ins in the last ONLINE_WITHIN
    agent_stopped  the agent said it was stopping (service stopped or uninstalled)
    pc_off         the agent said Windows was shutting down
    asleep         the agent said the PC was going to sleep
    catching_up    online, and uploading readings it saved while offline
    offline        silent with no goodbye: lost internet, crashed or lost power
    never          the agent has never reported
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from app.models.telemetry import Device

# Agents send a reading every 5 s and check in every 10 s.
ONLINE_WITHIN = timedelta(seconds=45)
STILL_HERE_AFTER = timedelta(seconds=30)  # check-ins come every 10 s
BY_REASON = {"stop": "agent_stopped", "shutdown": "pc_off", "sleep": "asleep"}


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def heartbeat(device: Device) -> Optional[datetime]:
    times = [t for t in (_aware(device.last_seen), _aware(device.agent_last_seen)) if t]
    return max(times) if times else None


def status_of(device: Device, now: Optional[datetime] = None) -> tuple[str, Optional[datetime]]:
    """(status, since when)."""
    now = now or datetime.now(timezone.utc)
    hb = heartbeat(device)
    goodbye = _aware(device.goodbye_at)
    # Still checking in well after the goodbye: it didn't go after all (for
    # example someone only signed out of Windows).
    if goodbye and (hb is None or goodbye >= hb - STILL_HERE_AFTER):
        return BY_REASON.get(device.goodbye_reason or "", "agent_stopped"), goodbye
    if hb is None:
        return "never", None
    if now - hb <= ONLINE_WITHIN:
        return ("catching_up" if (device.backlog or 0) > 0 else "online"), None
    return "offline", hb


# How often the stored backlog count is refreshed while it shrinks.
BACKLOG_EVERY = timedelta(seconds=30)


async def note_backlog(device: Device, waiting: int) -> None:
    """
    The agent says how many readings are still waiting on the PC. Tell every
    open page when it starts or finishes catching up (and how far it has got,
    every BACKLOG_EVERY), and keep the count on the Device for the PC list.
    Uploads come every few seconds, so the last state is kept in the cache and
    the database is only written on changes.
    """
    from app.core.cache import cache
    from app.services import account_events

    key = f"backlog:{device.id}"
    raw = await cache.get(key)
    try:
        prev_waiting, prev_at = (int(raw.split("|")[0]), float(raw.split("|")[1])) if raw else (0, 0.0)
    except (ValueError, IndexError):
        prev_waiting, prev_at = 0, 0.0
    now = datetime.now(timezone.utc)
    if waiting <= 0:
        if prev_waiting > 0 or raw is None:
            await cache.set(key, f"0|{now.timestamp()}", 3600)
            if prev_waiting > 0 or (device.backlog or 0) > 0:
                await Device.get_pymongo_collection().update_one({"_id": device.id}, {"$set": {"backlog": 0}})
                await account_events.announce(device.user_id, {
                    "type": "device_status", "device_id": str(device.id), "status": "online", "since": None,
                    "backlog": 0})
        return
    started = prev_waiting <= 0
    if started or now.timestamp() - prev_at >= BACKLOG_EVERY.total_seconds():
        await cache.set(key, f"{waiting}|{now.timestamp()}", 3600)
        await Device.get_pymongo_collection().update_one({"_id": device.id}, {"$set": {"backlog": waiting}})
        await account_events.announce(device.user_id, {
            "type": "device_status", "device_id": str(device.id), "status": "catching_up", "since": None,
            "backlog": waiting})
