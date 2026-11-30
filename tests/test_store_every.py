"""Saving one reading a minute: every reading is still checked and shown live."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.cache import cache, latest_key
from app.core.config import settings
from app.models.telemetry import Device, TelemetrySnapshot, TelemetrySnapshotDocument
from app.services.telemetry_store import store_readings


@pytest.fixture
def every_minute(monkeypatch):
    monkeypatch.setattr(settings, "TELEMETRY_STORE_EVERY_SECONDS", 60)


def _reading(ts: datetime) -> TelemetrySnapshot:
    return TelemetrySnapshot(timestamp=ts, sensor_id="pc-1")


def _minute(offset_minutes: int = 0) -> datetime:
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    return now - timedelta(minutes=10) + timedelta(minutes=offset_minutes)


async def _saved(device) -> int:
    return await TelemetrySnapshotDocument.find(TelemetrySnapshotDocument.device_id == device.id).count()


async def test_one_reading_a_minute_is_saved(every_minute, test_device):
    start = _minute()
    batch = [(f"evt-{i:05d}", _reading(start + timedelta(seconds=5 * i))) for i in range(24)]  # two minutes
    result = await store_readings(test_device, batch)
    assert len(result.stored) == 2
    assert len(result.thinned) == 22
    assert len(result.new_readings()) == 24  # all of them still go to alerts and the live view
    assert await _saved(test_device) == 2


async def test_next_upload_in_the_same_minute_is_not_saved(every_minute, test_device):
    start = _minute(1)
    await store_readings(test_device, [("evt-a0000001", _reading(start))])
    again = await store_readings(test_device, [("evt-a0000002", _reading(start + timedelta(seconds=5)))])
    assert again.stored == [] and len(again.thinned) == 1
    later = await store_readings(test_device, [("evt-a0000003", _reading(start + timedelta(seconds=61)))])
    assert len(later.stored) == 1
    assert await _saved(test_device) == 2


async def test_last_seen_and_latest_move_even_when_not_saved(every_minute, test_device):
    start = _minute(3)
    await store_readings(test_device, [("evt-b0000001", _reading(start))])
    newest = start + timedelta(seconds=30)
    await store_readings(test_device, [("evt-b0000002", _reading(newest))])
    device = await Device.get(test_device.id)
    seen = device.last_seen if device.last_seen.tzinfo else device.last_seen.replace(tzinfo=timezone.utc)
    assert seen == newest
    assert newest.isoformat()[:19] in (await cache.get(latest_key(test_device.id)))


async def test_zero_saves_every_reading(monkeypatch, test_device):
    monkeypatch.setattr(settings, "TELEMETRY_STORE_EVERY_SECONDS", 0)
    start = _minute(5)
    result = await store_readings(test_device, [(f"evt-c{i:07d}", _reading(start + timedelta(seconds=i))) for i in range(5)])
    assert len(result.stored) == 5 and result.thinned == []
