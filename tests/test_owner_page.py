"""The owner page: only OWNER_EMAILS may open it; it shows accounts and activity, never PC data."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.cache import cache
from app.core.config import settings
from app.models.user_activity import UserActivity

URL = "/api/v1/owner/overview"


@pytest.fixture
def owner_is_test_user(monkeypatch):
    monkeypatch.setattr(settings, "OWNER_EMAILS", " Test@Example.com , someone@else.org")


async def test_nobody_is_owner_by_default(async_client, auth_headers):
    assert (await async_client.get(URL, headers=auth_headers)).status_code == 404
    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["is_owner"] is False


async def test_other_people_and_admins_get_not_found(async_client, other_auth_headers, admin_auth_headers,
                                                     owner_is_test_user):
    assert (await async_client.get(URL, headers=other_auth_headers)).status_code == 404
    assert (await async_client.get(URL, headers=admin_auth_headers)).status_code == 404
    assert (await async_client.get(URL)).status_code == 401


async def test_an_unverified_owner_email_is_not_enough(async_client, auth_headers, test_user, owner_is_test_user):
    test_user.email_verified = False
    await test_user.save()
    assert (await async_client.get(URL, headers=auth_headers)).status_code == 404


async def test_the_owner_sees_totals_and_accounts(async_client, auth_headers, other_user, test_device,
                                                  owner_is_test_user):
    now = datetime.now(timezone.utc)
    test_device.last_seen = now
    test_device.agent_version = "1.9.1"
    await test_device.save()
    other_user.created_at = now - timedelta(days=30)
    await other_user.save()

    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["is_owner"] is True

    r = await async_client.get(URL, headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["accounts"] == 2
    assert body["new_this_week"] == 1          # the other account joined a month ago
    assert body["online_now"] == 1             # the owner, using the site right now
    assert body["pcs_linked"] == 1 and body["pcs_reporting"] == 1

    first, second = body["people"]
    assert first["email"] == "test@example.com" and first["online"] is True
    assert first["pcs"] == 1 and first["pcs_reporting"] == 1 and first["agent_versions"] == ["1.9.1"]
    assert second["email"] == "other@example.com" and second["online"] is False and second["pcs"] == 0
    # Accounts and activity only: nothing from the PCs themselves.
    assert set(first) == {"id", "email", "joined", "last_seen", "online", "pcs", "pcs_reporting",
                          "pcs_last_seen", "agent_versions"}


async def test_using_the_site_marks_someone_online(async_client, auth_headers, other_auth_headers, other_user,
                                                   owner_is_test_user):
    await async_client.get("/api/v1/auth/me", headers=other_auth_headers)
    body = (await async_client.get(URL, headers=auth_headers)).json()
    other = next(p for p in body["people"] if p["email"] == "other@example.com")
    assert other["online"] is True and body["online_now"] == 2


async def test_activity_older_than_five_minutes_is_not_online(async_client, auth_headers, other_user,
                                                              owner_is_test_user):
    await UserActivity(user_id=other_user.id, last_active_at=datetime.now(timezone.utc) - timedelta(minutes=6)).insert()
    body = (await async_client.get(URL, headers=auth_headers)).json()
    other = next(p for p in body["people"] if p["email"] == "other@example.com")
    assert other["online"] is False and other["last_seen"] is not None
    assert body["active_this_week"] == 2


async def test_activity_is_written_at_most_once_a_minute(async_client, auth_headers, test_user):
    await async_client.get("/api/v1/auth/me", headers=auth_headers)
    first = (await UserActivity.find_one(UserActivity.user_id == test_user.id)).last_active_at
    await async_client.get("/api/v1/auth/me", headers=auth_headers)
    assert (await UserActivity.find_one(UserActivity.user_id == test_user.id)).last_active_at == first
    await cache.delete(f"active:{test_user.id}")  # a minute later
    await async_client.get("/api/v1/auth/me", headers=auth_headers)
    assert (await UserActivity.find_one(UserActivity.user_id == test_user.id)).last_active_at >= first
    assert await UserActivity.find(UserActivity.user_id == test_user.id).count() == 1
