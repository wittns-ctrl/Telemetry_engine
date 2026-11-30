"""
The agent's own PC record:

  DELETE /agent/device    (X-Device-Key) the agent is being uninstalled and the
                          person at the PC agreed to remove it from the account
"""

from fastapi import APIRouter, Depends, status

from app.api.v1.ingest import get_ingest_device
from app.models.telemetry import Device
from app.services.device_removal import remove_device

router = APIRouter(tags=["Agent"])


@router.delete("/agent/device", status_code=status.HTTP_204_NO_CONTENT,
               summary="Agent: Remove This PC From Its Account (Agent Uninstalled)")
async def remove_this_pc(device: Device = Depends(get_ingest_device)):
    fresh = await Device.get(device.id)
    if fresh is not None:
        await remove_device(fresh, by="pc")
