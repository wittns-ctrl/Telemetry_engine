"""
The place a PC is at, in words, from its exact position (Windows Location):

  * the address and OpenStreetMap ID of what's there (Nominatim reverse
    geocoding), e.g. "KG 7 Ave, Kimihurura, Kigali" and "way/123456789";
  * the 3 nearest well-known places within NEARBY_M: named places with a
    Wikidata entry (attractions, universities, hospitals, malls...), from the
    Overpass API, with how far each is.

Both are OpenStreetMap services with fair-use rules: at most one request a
second, a descriptive User-Agent, and no repeated lookups of the same place.
So a lookup runs only for an exact position, again only when the PC has moved
more than MOVED_M or the stored one is older than REFRESH_AFTER, and one at a
time. The result is kept on the Device (Device.place) and cleared when the
owner switches location off. Approximate positions (from the internet
address) are never looked up: they're only good to the city.
"""

import asyncio
import logging
import math
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
# Public Overpass servers are often busy; try them in turn.
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
USER_AGENT = "Lectio/1.0 (PC health monitoring; https://getlectio.vercel.app)"
MOVED_M = 100
NEARBY_M = 2000
LANDMARKS = 3
REFRESH_AFTER = timedelta(days=30)
RETRY_NEARBY_AFTER = timedelta(hours=1)  # when every Overpass server failed
MIN_GAP_S = 1.1  # OpenStreetMap's fair use: at most one request a second

# Wikidata-tagged things that aren't places people would call landmarks.
NOT_LANDMARKS = {"highway", "boundary", "route", "admin_level", "place", "railway", "waterway", "power"}


class Landmark(BaseModel):
    name: str = Field(..., max_length=160)
    osm_id: str = Field(..., max_length=40)  # e.g. "node/123"
    distance_m: int


class PlaceInfo(BaseModel):
    name: Optional[str] = Field(None, max_length=200)      # "Kigali Heights", or the street
    address: Optional[str] = Field(None, max_length=300)   # short, readable
    osm_id: Optional[str] = Field(None, max_length=40)     # "way/123456789"
    latitude: float                                        # where it was looked up
    longitude: float
    landmarks: list[Landmark] = Field(default_factory=list)
    nearby_ok: bool = True  # False: the nearby places couldn't be fetched (retried sooner)
    looked_up_at: datetime


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def needs_lookup(place: Optional[dict], lat: float, lon: float, now: Optional[datetime] = None) -> bool:
    if not settings.PLACE_LOOKUP_ENABLED:
        return False
    if not place:
        return True
    now = now or datetime.now(timezone.utc)
    at = place.get("looked_up_at")
    if isinstance(at, datetime) and at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if not at or now - at > REFRESH_AFTER:
        return True
    if place.get("nearby_ok") is False and now - at > RETRY_NEARBY_AFTER:
        return True
    return distance_m(place["latitude"], place["longitude"], lat, lon) > MOVED_M


def short_address(result: dict) -> tuple[Optional[str], Optional[str]]:
    """(name, short address) from a Nominatim reverse result."""
    a = result.get("address") or {}
    road = " ".join(p for p in (a.get("house_number"), a.get("road")) if p) or None
    area = a.get("neighbourhood") or a.get("suburb") or a.get("quarter")
    town = a.get("city") or a.get("town") or a.get("village") or a.get("county")
    parts = [p for p in (road, area, town, a.get("country")) if p]
    name = result.get("name") or road
    address = ", ".join(dict.fromkeys(parts)) or result.get("display_name")
    return (name[:200] if name else None), (address[:300] if address else None)


def landmarks_from(elements: list[dict], lat: float, lon: float) -> list[Landmark]:
    found: dict[str, Landmark] = {}
    for el in elements:
        tags = el.get("tags") or {}
        name = tags.get("name:en") or tags.get("name")
        if not name or NOT_LANDMARKS & tags.keys():
            continue
        plat = el.get("lat", (el.get("center") or {}).get("lat"))
        plon = el.get("lon", (el.get("center") or {}).get("lon"))
        if plat is None or plon is None:
            continue
        d = int(round(distance_m(lat, lon, plat, plon)))
        if name not in found or d < found[name].distance_m:  # one entry per name
            found[name] = Landmark(name=name[:160], osm_id=f"{el['type']}/{el['id']}", distance_m=d)
    return sorted(found.values(), key=lambda l: l.distance_m)[:LANDMARKS]


# ------------------------------------------------------------------ requests

_lock = asyncio.Lock()
_last_call = 0.0


async def _polite(client: httpx.AsyncClient, method: str, url: str, **kw) -> httpx.Response:
    """One request at a time, at least MIN_GAP_S apart (OpenStreetMap's rules)."""
    global _last_call
    async with _lock:
        wait = MIN_GAP_S - (time.monotonic() - _last_call)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            return await client.request(method, url, **kw)
        finally:
            _last_call = time.monotonic()


async def fetch_reverse(client: httpx.AsyncClient, lat: float, lon: float) -> dict:
    r = await _polite(client, "GET", NOMINATIM_URL, params={
        "format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "zoom": 18, "addressdetails": 1,
        "accept-language": "en"})
    r.raise_for_status()
    return r.json()


async def fetch_nearby(client: httpx.AsyncClient, lat: float, lon: float) -> list[dict]:
    query = (f'[out:json][timeout:20];nwr(around:{NEARBY_M},{lat:.6f},{lon:.6f})["name"]["wikidata"];'
             "out center 60;")
    last: Exception = RuntimeError("no Overpass server")
    for url in OVERPASS_URLS:
        try:
            # Overpass takes the query as a form post.
            r = await _polite(client, "POST", url, data={"data": query}, headers={"Accept": "application/json"})
            r.raise_for_status()
            return r.json().get("elements", [])
        except Exception as e:
            last = e
            logger.info("Overpass server %s didn't answer (%s); trying the next", url, e)
    raise last


async def look_up(lat: float, lon: float, client: Optional[httpx.AsyncClient] = None) -> PlaceInfo:
    """The place and nearby landmarks; each part is best effort."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=25, headers={"User-Agent": USER_AGENT})
    try:
        name = address = osm_id = None
        try:
            result = await fetch_reverse(client, lat, lon)
            name, address = short_address(result)
            if result.get("osm_type") and result.get("osm_id"):
                osm_id = f"{result['osm_type']}/{result['osm_id']}"
        except Exception as e:
            logger.warning("Place lookup (address) failed: %s", e)
        nearby_ok = True
        try:
            landmarks = landmarks_from(await fetch_nearby(client, lat, lon), lat, lon)
        except Exception as e:
            logger.warning("Place lookup (nearby places) failed: %s", e)
            landmarks, nearby_ok = [], False
        return PlaceInfo(name=name, address=address, osm_id=osm_id, latitude=lat, longitude=lon,
                         landmarks=landmarks, nearby_ok=nearby_ok, looked_up_at=datetime.now(timezone.utc))
    finally:
        if own:
            await client.aclose()


async def refresh(device_id, lat: float, lon: float) -> None:
    """Look the place up and store it on the PC (run in the background)."""
    from app.api.v1.devices import _to_response
    from app.models.telemetry import Device
    from app.services import account_events

    try:
        place = await look_up(lat, lon)
        if not (place.address or place.landmarks):
            return  # both services failed: try again next report
        updated = await Device.get_pymongo_collection().update_one(
            {"_id": device_id, "location_enabled": True}, {"$set": {"place": place.model_dump()}})
        if updated.modified_count:
            device = await Device.get(device_id)
            if device:
                await account_events.announce(device.user_id, {
                    "type": "device", "device": _to_response(device).model_dump(mode="json")})
    except Exception:
        logger.exception("Place lookup failed for device %s", device_id)
