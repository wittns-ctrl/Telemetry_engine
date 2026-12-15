"""Apps using the most space: the agent sends the list, the owner reads it and can ask for a fresh one."""

from unittest.mock import AsyncMock, patch

import pytest

from app.core.security import hash_token
from app.models.installed_apps import InstalledAppsDocument

KEY = "installed-apps-device-key-0123456789"
AGENT = {"X-Device-Key": KEY}
ANNOUNCE = "app.services.account_events.announce"
APPS = [
    {"name": "Big Game", "publisher": "Studio", "size_mb": 99737.6, "installed_on": "2025-03-14"},
    {"name": "Zoom", "size_mb": None},
]


@pytest.fixture
async def keyed_device(test_device):
    test_device.ingest_key_hash = hash_token(KEY)
    await test_device.save()
    return test_device


async def _settings(client):
    return (await client.get("/api/v1/agent/fixes/next", headers=AGENT)).json()["settings"]


async def test_nothing_until_the_pc_sends_a_list(async_client, auth_headers, keyed_device):
    r = await async_client.get(f"/api/v1/devices/{keyed_device.id}/apps", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"apps": [], "checked_at": None, "checking": False}


async def test_the_latest_list_is_kept_and_replaced(async_client, auth_headers, keyed_device):
    with patch(ANNOUNCE, AsyncMock()) as announce:
        r = await async_client.post("/api/v1/agent/apps", headers=AGENT, json={"apps": APPS})
    assert r.status_code == 204
    sent = [c.args[1] for c in announce.await_args_list if c.args[1]["type"] == "apps"]
    assert sent and sent[0]["device_id"] == str(keyed_device.id) and sent[0]["count"] == 2

    got = (await async_client.get(f"/api/v1/devices/{keyed_device.id}/apps", headers=auth_headers)).json()
    assert [a["name"] for a in got["apps"]] == ["Big Game", "Zoom"]
    assert got["apps"][1]["size_mb"] is None and got["checked_at"] is not None

    await async_client.post("/api/v1/agent/apps", headers=AGENT, json={"apps": APPS[:1]})
    got = (await async_client.get(f"/api/v1/devices/{keyed_device.id}/apps", headers=auth_headers)).json()
    assert len(got["apps"]) == 1
    assert await InstalledAppsDocument.find(InstalledAppsDocument.device_id == keyed_device.id).count() == 1


async def test_check_now_asks_the_pc_until_it_answers(async_client, auth_headers, keyed_device):
    assert (await _settings(async_client))["apps_check"] is False
    r = await async_client.post(f"/api/v1/devices/{keyed_device.id}/apps/check", headers=auth_headers)
    assert r.status_code == 200 and r.json()["checking"] is True
    assert (await _settings(async_client))["apps_check"] is True

    await async_client.post("/api/v1/agent/apps", headers=AGENT, json={"apps": APPS})
    assert (await _settings(async_client))["apps_check"] is False
    got = (await async_client.get(f"/api/v1/devices/{keyed_device.id}/apps", headers=auth_headers)).json()
    assert got["checking"] is False and len(got["apps"]) == 2


async def test_bad_lists_are_refused(async_client, keyed_device):
    r = await async_client.post("/api/v1/agent/apps", headers=AGENT,
                                json={"apps": [{"name": "X", "size_mb": -5}]})
    assert r.status_code == 422
    r = await async_client.post("/api/v1/agent/apps", headers=AGENT,
                                json={"apps": [{"name": f"a{i}"} for i in range(1001)]})
    assert r.status_code == 422
    r = await async_client.post("/api/v1/agent/apps", json={"apps": APPS})
    assert r.status_code in (401, 403, 422)  # no device key


async def test_only_the_owner_can_see_or_ask(async_client, other_auth_headers, keyed_device):
    await async_client.post("/api/v1/agent/apps", headers=AGENT, json={"apps": APPS})
    r = await async_client.get(f"/api/v1/devices/{keyed_device.id}/apps", headers=other_auth_headers)
    assert r.status_code in (403, 404)
    r = await async_client.post(f"/api/v1/devices/{keyed_device.id}/apps/check", headers=other_auth_headers)
    assert r.status_code in (403, 404)


async def test_removing_the_pc_removes_its_app_list(async_client, auth_headers, keyed_device):
    await async_client.post("/api/v1/agent/apps", headers=AGENT, json={"apps": APPS})
    r = await async_client.delete(f"/api/v1/devices/{keyed_device.id}", headers=auth_headers)
    assert r.status_code in (200, 204)
    assert await InstalledAppsDocument.find(InstalledAppsDocument.device_id == keyed_device.id).count() == 0
