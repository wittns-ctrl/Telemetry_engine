"""
What a PC is doing right now, in one word, from its last sign of life (a
reading or an agent check-in) and the goodbye its agent sends when it stops
normally (app/api/v1/incidents.py):

    online         readings or check-ins in the last ONLINE_WITHIN
    agent_stopped  the agent said it was stopping (service stopped or uninstalled)
    pc_off         the agent said Windows was shutting down
    asleep         the agent said the PC was going to sleep
    offline        silent with no goodbye: lost internet, crashed or lost power
    never          the agent has never reported
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from app.models.telemetry import Device

# Agents send a reading every 5 s and check in every 10 s.
ONLINE_WITHIN = timedelta(seconds=45)
GOODBYE_SLACK = timedelta(seconds=90)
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
    if goodbye and (hb is None or goodbye >= hb - GOODBYE_SLACK):
        return BY_REASON.get(device.goodbye_reason or "", "agent_stopped"), goodbye
    if hb is None:
        return "never", None
    if now - hb <= ONLINE_WITHIN:
        return "online", None
    return "offline", hb
