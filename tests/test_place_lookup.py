"""Naming the place a PC is at, and the well-known places near it (OpenStreetMap)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.core.security import hash_token
from app.models.telemetry import Device
from app.services import place_lookup

KEY = "place-device-key-0123456789abcdef"
AGENT = {"X-Device-Key": KEY}
LAT, LON = -1.9536, 30.0928  # Kigali

REVERSE = {
    "osm_type": "way", "osm_id": 123456789, "name": "Kigali Heights",
    "address": {"road": "KG 7 Avenue", "suburb": "Kimihurura", "city": "Kigali", "country": "Rwanda"},
    "display_name": "Kigali Heights, KG 7 Avenue, Kimihurura, Kigali, Rwanda",
}
NEARBY = [
    {"type": "way", "id": 1, "center": {"lat": -1.9540, "lon": 30.0960}, "tags": {"name": "Kigali Convention Centre", "wikidata": "Q1"}},
    {"type": "node", "id": 2, "lat": -1.9536, "lon": 30.0930, "tags": {"name": "Kigali Heights", "wikidata": "Q2"}},
    {"type": "way", "id": 3, "center": {"lat": -1.9550, "lon": 30.0930}, "tags": {"name": "KG 7 Avenue", "wikidata": "Q3", "highway": "primary"}},
    {"type": "node", "id": 4, "lat": -1.9600, "lon": 30.1100, "tags": {"name": "Amahoro Stadium", "wikidata": "Q4"}},
    {"type": "node", "id": 5, "lat": -1.9700, "lon": 30.1200, "tags": {"name": "Far Away Hall", "wikidata": "Q5"}},
]


async def test_look_up_names_the_place_and_nearest_landmarks():
    with patch.object(place_lookup, "fetch_reverse", AsyncMock(return_value=REVERSE)), \
         patch.object(place_lookup, "fetch_nearby", AsyncMock(return_value=NEARBY)):
        place = await place_lookup.look_up(LAT, LON, client=object())
    assert place.name == "Kigali Heights"
    assert place.address == "KG 7 Avenue, Kimihurura, Kigali, Rwanda"
    assert place.osm_id == "way/123456789"
    names = [l.name for l in place.landmarks]
    assert names == ["Kigali Heights", "Kigali Convention Centre", "Amahoro Stadium"]  # nearest 3, no roads
    assert place.landmarks[0].distance_m < place.landmarks[1].distance_m


async def test_one_service_failing_still_gives_the_other():
    with patch.object(place_lookup, "fetch_reverse", AsyncMock(side_effect=RuntimeError("down"))), \
         patch.object(place_lookup, "fetch_nearby", AsyncMock(return_value=NEARBY)):
        place = await place_lookup.look_up(LAT, LON, client=object())
    assert place.address is None and len(place.landmarks) == 3


def test_looked_up_again_only_when_moved_or_old():
    now = datetime.now(timezone.utc)
    stored = {"latitude": LAT, "longitude": LON, "looked_up_at": now}
    assert place_lookup.needs_lookup(None, LAT, LON)
    assert not place_lookup.needs_lookup(stored, LAT + 0.0003, LON)          # ~33 m: same place
    assert place_lookup.needs_lookup(stored, LAT + 0.002, LON)               # ~220 m: moved
    old = {**stored, "looked_up_at": now - timedelta(days=31)}
    assert place_lookup.needs_lookup(old, LAT, LON)


@pytest.fixture
async def located_pc(test_device):
    test_device.ingest_key_hash = hash_token(KEY)
    test_device.location_enabled = True
    await test_device.save()
    return test_device


async def test_an_exact_position_starts_a_lookup_and_the_place_is_shown(async_client, auth_headers, located_pc):
    place = place_lookup.PlaceInfo(name="Kigali Heights", address="KG 7 Avenue, Kigali", osm_id="way/1",
                                   latitude=LAT, longitude=LON, looked_up_at=datetime.now(timezone.utc))
    with patch.object(place_lookup, "look_up", AsyncMock(return_value=place)) as look_up, \
         patch("app.services.account_events.announce", AsyncMock()):
        r = await async_client.post("/api/v1/agent/location", headers=AGENT, json={
            "status": "ok", "latitude": LAT, "longitude": LON, "accuracy_m": 84,
            "measured_at": datetime.now(timezone.utc).isoformat()})
        assert r.status_code == 200
        await place_lookup.refresh(located_pc.id, LAT, LON)  # what the background task does
    look_up.assert_awaited()
    d = (await async_client.get("/api/v1/devices", headers=auth_headers)).json()["devices"][0]
    assert d["place"]["osm_id"] == "way/1" and d["place"]["name"] == "Kigali Heights"

    # Switching location off forgets the place too.
    await async_client.patch(f"/api/v1/devices/{located_pc.id}", headers=auth_headers, json={"location_enabled": False})
    assert (await Device.get(located_pc.id)).place is None


async def test_an_approximate_position_is_never_looked_up(async_client, located_pc):
    with patch.object(place_lookup, "refresh", AsyncMock()) as refresh:
        await async_client.post("/api/v1/agent/location", headers=AGENT, json={
            "status": "off", "measured_at": datetime.now(timezone.utc).isoformat()})
    refresh.assert_not_called()


def test_failed_nearby_places_are_retried_after_an_hour():
    now = datetime.now(timezone.utc)
    failed = {"latitude": LAT, "longitude": LON, "nearby_ok": False, "looked_up_at": now - timedelta(minutes=10)}
    assert not place_lookup.needs_lookup(failed, LAT, LON)
    failed["looked_up_at"] = now - timedelta(hours=2)
    assert place_lookup.needs_lookup(failed, LAT, LON)
