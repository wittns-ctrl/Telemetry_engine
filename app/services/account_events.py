"""
Changes pushed to every page the account has open, over the account's feed
socket (/api/v1/ws/alert-feed), so the website never waits for a reload:

    {"type": "device", "device": {...}}                a PC's settings changed
    {"type": "user", "user": {...}}                    the account's settings changed
    {"type": "device_status", "device_id", "status", "since"}   agent stopped, back online...
    {"type": "device_removed", "device_id", "device_name", "by"}
    {"type": "alerts_read", "ids": [...] | "all": true}

A failure to push is logged, never raised: the change itself is already saved.
"""

import logging

logger = logging.getLogger(__name__)


async def announce(user_id, message: dict) -> None:
    from app.api.v1.websocket import ALERT_FEED
    from app.core.websocket_manager import manager

    try:
        await manager.broadcast_to_device(str(user_id), ALERT_FEED, message)
    except Exception:
        logger.exception("Couldn't push %s to the account's open pages", message.get("type"))
