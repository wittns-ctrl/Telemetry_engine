"""
Zipping the activity log before MongoDB deletes it.

The log (AuditLog) keeps 7 days in full. Each entry expires 7 days after it
was written, so day D is complete in the database until the end of day D+6.
Every hour the archiver packs the day that is 6 days old, for every account
with entries that day, into one LogArchive (gzip of JSON lines, about a tenth
of the size), unless it is already packed. Archives are kept ARCHIVE_DAYS and
download as a .zip holding a CSV file that opens in Excel.
"""

import asyncio
import csv
import gzip
import io
import json
import logging
import zipfile
from datetime import datetime, time, timedelta, timezone
from typing import Optional

from beanie import PydanticObjectId
from pymongo.errors import DuplicateKeyError

from app.models.audit_log import AuditLog
from app.models.log_archive import LogArchive
from app.models.telemetry import Device
from app.services import activity

logger = logging.getLogger(__name__)

TICK_SECONDS = 3600
CSV_COLUMNS = ["time_utc", "kind", "title", "detail", "tone", "pc", "event", "success"]


def _day_bounds(day: datetime) -> tuple[datetime, datetime]:
    start = datetime.combine(day.date(), time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def _row(entry: AuditLog, pcs: dict[str, str]) -> dict:
    d = activity.describe(entry, pcs)
    details = entry.details or {}
    return {
        "time_utc": entry.created_at.replace(tzinfo=None).isoformat(timespec="seconds"),
        "kind": d["kind"], "title": d["title"], "detail": d["detail"], "tone": d["tone"],
        "pc": pcs.get(str(details.get("device_id", "")), details.get("device_name") or ""),
        "event": entry.event_type.value, "success": entry.success,
    }


async def _pc_names(user_id: str) -> dict[str, str]:
    try:
        oid = PydanticObjectId(user_id)
    except Exception:
        return {}
    return {str(p.id): p.device_name for p in await Device.find(Device.user_id == oid).to_list()}


async def archive_day(day: datetime) -> int:
    """Pack one UTC day for every account that has entries then. Returns how many archives were made."""
    start, end = _day_bounds(day)
    label = start.date().isoformat()
    users = await AuditLog.get_pymongo_collection().distinct(
        "user_id", {"created_at": {"$gte": start, "$lt": end}})
    made = 0
    for user_id in users:
        if await LogArchive.find_one(LogArchive.user_id == user_id, LogArchive.day == label):
            continue
        entries = await AuditLog.find(AuditLog.user_id == user_id, AuditLog.created_at >= start,
                                      AuditLog.created_at < end).sort("+created_at").to_list()
        if not entries:
            continue
        pcs = await _pc_names(user_id)
        raw = "\n".join(json.dumps(_row(e, pcs), ensure_ascii=False) for e in entries).encode("utf-8")
        try:
            await LogArchive(user_id=user_id, day=label, entries=len(entries), raw_bytes=len(raw),
                             data=gzip.compress(raw, compresslevel=9)).insert()
            made += 1
        except DuplicateKeyError:
            pass  # another API process packed it first
    if made:
        logger.info("Zipped the activity log of %s for %d account(s)", label, made)
    return made


def rows_of(archive: LogArchive) -> list[dict]:
    text = gzip.decompress(archive.data).decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def zip_rows(rows: list[dict], name: str) -> bytes:
    """Rows as a .zip with one CSV file (name.csv) inside."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        # utf-8-sig so Excel reads accents correctly
        z.writestr(f"{name}.csv", out.getvalue().encode("utf-8-sig"))
    return buf.getvalue()


def as_zip(archive: LogArchive) -> bytes:
    """The archive as a .zip with one CSV file inside."""
    return zip_rows(rows_of(archive), f"lectio-log-{archive.day}")


def export_rows(entries: list[AuditLog], pcs: dict[str, str]) -> list[dict]:
    return [_row(e, pcs) for e in entries]


def day_to_pack(now: Optional[datetime] = None) -> datetime:
    """The day that is about to start expiring: 6 days ago."""
    now = now or datetime.now(timezone.utc)
    return now - timedelta(days=activity.RETENTION_DAYS - 1)


class LogArchiver:
    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="log-archiver")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        while True:
            try:
                await archive_day(day_to_pack())
            except Exception:
                logger.exception("Zipping the activity log failed; will try again in an hour")
            await asyncio.sleep(TICK_SECONDS)


log_archiver = LogArchiver()
