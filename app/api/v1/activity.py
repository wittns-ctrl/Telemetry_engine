"""
The signed-in person's activity log (approved design A): the last 7 days of
sign-ins, alerts, fixes, PCs and security events, newest first, in plain words.
Only the account's own entries; MongoDB deletes them after 7 days.
"""

from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.models.audit_log import AuditLog
from app.models.telemetry import Device
from app.models.user import User
from app.models.log_archive import ARCHIVE_DAYS, LogArchive
from app.services import activity, log_archive

router = APIRouter(tags=["Activity"])

Kind = Literal["all", "signin", "alerts", "fixes", "pcs", "security"]


class ActivityItem(BaseModel):
    id: str
    at: datetime
    kind: str
    title: str
    detail: str
    tone: str
    device_id: Optional[str] = None
    alert_id: Optional[str] = None


class ActivityPage(BaseModel):
    items: list[ActivityItem]
    kept_days: int = activity.RETENTION_DAYS


async def _matching(user: User, kind: str, device_id, tone, q, limit: int):
    """(entries, their descriptions, PC names), newest first, after the filters."""
    since = activity.oldest_kept(datetime.now(timezone.utc))
    filtered = kind != "all" or device_id or tone or (q and q.strip())
    entries = await AuditLog.find(
        AuditLog.user_id == str(user.id), AuditLog.created_at >= since,
    ).sort("-created_at").limit(5000 if filtered else limit).to_list()
    pcs = {str(d.id): d.device_name for d in await Device.find(Device.user_id == user.id).to_list()}
    pairs = [(e, activity.describe(e, pcs)) for e in entries]
    keep = _filter([d for _, d in pairs], kind, device_id, tone, q)
    ids = {i["id"] for i in keep}
    return [e for e, d in pairs if d["id"] in ids][:limit], keep[:limit], pcs


def _filter(items: list[dict], kind, device_id, tone, q) -> list[dict]:
    if kind != "all":
        items = [i for i in items if i["kind"] == kind]
    if device_id:
        items = [i for i in items if i.get("device_id") == device_id]
    if tone:
        items = [i for i in items if i["tone"] == tone]
    if q and q.strip():
        words = q.strip().lower().split()
        items = [i for i in items if all(w in f"{i['title']} {i['detail']}".lower() for w in words)]
    return items


@router.get("/activity", response_model=ActivityPage, summary="Your Activity Log (Last 7 Days)")
async def list_activity(
    kind: Kind = Query("all"),
    limit: int = Query(200, ge=1, le=500),
    device_id: Optional[str] = Query(None, description="Only this PC's entries"),
    tone: Optional[Literal["ok", "warn", "bad"]] = Query(None, description="Only entries of this tone"),
    q: Optional[str] = Query(None, max_length=80, description="Words to look for in the title or detail"),
    current_user: User = Depends(get_current_user),
):
    _, items, _ = await _matching(current_user, kind, device_id, tone, q, limit)
    return ActivityPage(items=[ActivityItem(**i) for i in items])


@router.get("/activity/export", summary="Download the Log (Last 7 Days, CSV in a .zip)")
async def export_activity(
    kind: Kind = Query("all"),
    device_id: Optional[str] = Query(None),
    tone: Optional[Literal["ok", "warn", "bad"]] = Query(None),
    q: Optional[str] = Query(None, max_length=80),
    current_user: User = Depends(get_current_user),
):
    entries, _, pcs = await _matching(current_user, kind, device_id, tone, q, 5000)
    today = datetime.now(timezone.utc).date().isoformat()
    name = f"lectio-log-last-7-days-{today}"
    return Response(content=log_archive.zip_rows(log_archive.export_rows(entries, pcs), name),
                    media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


class ArchiveInfo(BaseModel):
    day: str
    entries: int
    size_bytes: int


class ArchiveList(BaseModel):
    archives: list[ArchiveInfo]
    kept_days: int = ARCHIVE_DAYS


@router.get("/activity/archives", response_model=ArchiveList, summary="Zipped Days of the Activity Log")
async def list_archives(current_user: User = Depends(get_current_user)):
    found = await LogArchive.find(LogArchive.user_id == str(current_user.id)).sort("-day").to_list()
    return ArchiveList(archives=[ArchiveInfo(day=a.day, entries=a.entries, size_bytes=len(a.data)) for a in found])


@router.get("/activity/archives/{day}", summary="Download One Zipped Day (CSV in a .zip)")
async def download_archive(day: str = Path(..., pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
                           current_user: User = Depends(get_current_user)):
    found = await LogArchive.find_one(LogArchive.user_id == str(current_user.id), LogArchive.day == day)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No archive for that day")
    return Response(content=log_archive.as_zip(found), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="lectio-log-{day}.zip"'})
