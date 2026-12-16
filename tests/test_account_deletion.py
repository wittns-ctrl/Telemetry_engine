"""DELETE /api/v1/auth/account must erase everything the user owns, and nothing else."""

import uuid
from datetime import datetime, timedelta, timezone

import mongomock_motor
import pytest
from beanie import init_beanie

from app.core.security import create_access_token, get_password_hash
from app.models.ai_script import AiScript
from app.models.alert import AlertSeverity, AnomalyAlertDocument
from app.models.audit_log import AuditEventType, AuditLog
from app.db.session import DOCUMENT_MODELS
from app.models.daily_report import DailyReport
from app.models.installed_apps import InstalledAppsDocument
from app.models.user_activity import UserActivity
from app.models.billing import BillingReceipt, PaddleEvent
from app.models.email_verification import EmailVerification
from app.models.fix import FixRequest, FixStatus
from app.models.incident import Incident
from app.models.location import LocationHistory
from app.models.log_archive import LogArchive
from app.models.metric import Metrics
from app.models.password_reset import PasswordReset
from app.models.refresh_token import RefreshToken
from app.models.removed_device import RemovedDevice
from app.models.rollup import TelemetryRollupDocument
from app.models.telemetry import Device, TelemetrySnapshotDocument
from app.models.user import User, UserRole

# Every collection the app has. counts_for looks in all of them, so a new one
# fails these tests until make_user_with_data fills it and deletion erases it.
ALL_MODELS = DOCUMENT_MODELS
# Collections that never hold a person's data (handled webhooks: ids and types only).
NO_USER_DATA = {PaddleEvent}


@pytest.fixture
async def full_db():
    """In-memory database with every collection that can hold user data."""
    client = mongomock_motor.AsyncMongoMockClient()
    await init_beanie(database=client.account_deletion_test, document_models=ALL_MODELS)
    yield
    await client.drop_database("account_deletion_test")


async def make_user_with_data(email: str) -> User:
    """A user with one record in every collection that references them."""
    now = datetime.now(timezone.utc)
    user = User(
        email=email, normalized_email=email, full_name="Someone",
        hashed_password=get_password_hash("TestPassword123"),
        email_verified=True, role=UserRole.USER, auth_providers=["password"],
    )
    await user.insert()
    uid = str(user.id)

    device = Device(user_id=user.id, device_name="Desk", system_uuid=str(uuid.uuid4()), os_info="Windows 11")
    await device.insert()
    await TelemetrySnapshotDocument(
        user_id=user.id, device_id=device.id, timestamp=now,
        sensor_id=device.system_uuid, collection_duration_ms=10.0,
    ).insert()
    await _summary(user, device, now)
    await AnomalyAlertDocument(
        user_id=user.id, device_id=device.id, rule_name="CPU_OVERHEATING_CRITICAL",
        severity=AlertSeverity.CRITICAL, metric_name="cpu_core_temperature_c",
        trigger_value=95.0, threshold_limit=90.0, message="hot", is_active=True, created_at=now,
    ).insert()
    await Metrics(user_id=uid, sensor_id="s1", metric_type="temperature", value=70.0).insert()
    await RefreshToken(user_id=uid, token_hash=uuid.uuid4().hex, expires_at=now + timedelta(days=7)).insert()
    await EmailVerification(user_id=uid, token_hash=uuid.uuid4().hex, email=email, expires_at=now + timedelta(days=1)).insert()
    await PasswordReset(user_id=uid, token_hash=uuid.uuid4().hex, email=email, expires_at=now + timedelta(hours=1)).insert()
    await AuditLog(user_id=uid, event_type=AuditEventType.LOGIN_SUCCESS, ip_address="203.0.113.7").insert()
    await FixRequest(user_id=user.id, device_id=device.id, fix_id="cool_down", status=FixStatus.SUCCEEDED).insert()
    await LocationHistory(user_id=user.id, device_id=device.id, latitude=1.0, longitude=2.0).insert()
    await DailyReport(user_id=user.id, device_id=device.id, day="2026-12-01").insert()
    await InstalledAppsDocument(user_id=user.id, device_id=device.id, apps=[{"name": "Game", "size_mb": 900.0}]).insert()
    await UserActivity(user_id=user.id).insert()
    await BillingReceipt(paddle_transaction_id=f"txn_{uuid.uuid4().hex}", user_id=user.id, billed_at=now, total="5.00").insert()
    await Incident(user_id=user.id, device_id=device.id, went_silent_at=now).insert()
    await AiScript(user_id=user.id, device_id=device.id, alert_id=device.id, summary="s", script="Get-Date",
                   sha256="0" * 64).insert()
    await RemovedDevice(user_id=user.id, ingest_key_hash=uuid.uuid4().hex, device_name="Old PC").insert()
    await LogArchive(user_id=uid, day="2026-12-01", entries=1, raw_bytes=2, data=b"{}").insert()
    return user


async def _summary(user: User, device: Device, now: datetime) -> None:
    start = now.replace(minute=0, second=0, microsecond=0)
    await TelemetryRollupDocument(
        user_id=user.id, device_id=device.id, granularity="hour", start=start, readings=1,
        sums={"cpu__core_temperature_c": 50.0}, n={"cpu__core_temperature_c": 1},
        expires_at=start + timedelta(days=90),
    ).insert()


async def counts_for(user: User) -> dict:
    """How many records each collection holds for the user (ids are stored as text in some)."""
    ids = [user.id, str(user.id)]
    return {
        model.get_collection_name(): await model.get_pymongo_collection().count_documents(
            {("_id" if model is User else "user_id"): {"$in": ids}})
        for model in ALL_MODELS if model not in NO_USER_DATA
    }


def bearer(user: User) -> dict:
    token = create_access_token(data={"sub": str(user.id), "type": "access"}, expires_delta=timedelta(minutes=15))
    return {"Authorization": f"Bearer {token}"}


PASSWORD = "TestPassword123"


async def delete_account(client, user: User, password: str | None = PASSWORD, headers: dict | None = None):
    """DELETE /auth/account with a JSON body (httpx's delete() takes none)."""
    return await client.request(
        "DELETE", "/api/v1/auth/account",
        headers=headers or bearer(user), json={"password": password},
    )


@pytest.mark.asyncio
async def test_delete_account_needs_the_right_password(full_db, async_client):
    user = await make_user_with_data("careful@example.com")
    for password in (None, "WrongPassword123"):
        response = await delete_account(async_client, user, password=password)
        assert response.status_code == 400
        assert response.json()["detail"]["code"] == "wrong_password"
    assert all(n == 1 for n in (await counts_for(user)).values()), "deleted without the password"


@pytest.mark.asyncio
async def test_google_only_account_must_have_signed_in_recently(full_db, async_client):
    user = await make_user_with_data("google@example.com")
    user.hashed_password = None
    user.last_login_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await user.save()

    response = await delete_account(async_client, user, password=None)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "reauth_required"
    assert (await counts_for(user))[User.get_collection_name()] == 1

    user.last_login_at = datetime.now(timezone.utc)
    await user.save()
    assert (await delete_account(async_client, user, password=None)).status_code == 200
    assert (await counts_for(user))[User.get_collection_name()] == 0


@pytest.mark.asyncio
async def test_delete_account_erases_everything_for_that_user_only(full_db, async_client):
    leaving = await make_user_with_data("leaving@example.com")
    staying = await make_user_with_data("staying@example.com")
    assert all(n == 1 for n in (await counts_for(leaving)).values())

    response = await delete_account(async_client, leaving)

    assert response.status_code == 200
    assert "refresh_token" in response.headers.get("set-cookie", "")  # sign-in cookie cleared
    assert await counts_for(leaving) == {k: 0 for k in await counts_for(leaving)}
    assert all(n == 1 for n in (await counts_for(staying)).values()), "another account's data was touched"


@pytest.mark.asyncio
async def test_delete_device_removes_its_readings_and_alerts_only(full_db, async_client):
    user = await make_user_with_data("owner@example.com")
    other = await make_user_with_data("other@example.com")
    doomed = await Device.find_one(Device.user_id == user.id)

    # A second machine on the same account, which must survive.
    kept = Device(user_id=user.id, device_name="Laptop", system_uuid=str(uuid.uuid4()), os_info="macOS")
    await kept.insert()
    await TelemetrySnapshotDocument(
        user_id=user.id, device_id=kept.id, timestamp=datetime.now(timezone.utc),
        sensor_id=kept.system_uuid, collection_duration_ms=10.0,
    ).insert()
    await _summary(user, kept, datetime.now(timezone.utc))

    response = await async_client.delete(f"/api/v1/devices/{doomed.id}", headers=bearer(user))

    assert response.status_code == 204
    assert await Device.get(doomed.id) is None
    assert await TelemetrySnapshotDocument.find(TelemetrySnapshotDocument.device_id == doomed.id).count() == 0
    assert await TelemetryRollupDocument.find(TelemetryRollupDocument.device_id == doomed.id).count() == 0
    assert await AnomalyAlertDocument.find(AnomalyAlertDocument.device_id == doomed.id).count() == 0
    assert await FixRequest.find(FixRequest.device_id == doomed.id).count() == 0
    # The other machine on this account, and the account itself, are untouched.
    assert await Device.get(kept.id) is not None
    assert await TelemetrySnapshotDocument.find(TelemetrySnapshotDocument.device_id == kept.id).count() == 1
    assert await TelemetryRollupDocument.find(TelemetryRollupDocument.device_id == kept.id).count() == 1
    assert (await counts_for(user))[Metrics.get_collection_name()] == 1
    # Another account is untouched.
    assert all(n == 1 for n in (await counts_for(other)).values())


@pytest.mark.asyncio
async def test_cannot_delete_someone_elses_device(full_db, async_client):
    owner = await make_user_with_data("owner2@example.com")
    intruder = await make_user_with_data("intruder@example.com")
    device = await Device.find_one(Device.user_id == owner.id)

    response = await async_client.delete(f"/api/v1/devices/{device.id}", headers=bearer(intruder))

    assert response.status_code in (403, 404)
    assert all(n == 1 for n in (await counts_for(owner)).values())


@pytest.mark.asyncio
async def test_deleted_account_token_no_longer_works(full_db, async_client):
    user = await make_user_with_data("gone@example.com")
    headers = bearer(user)

    assert (await delete_account(async_client, user, headers=headers)).status_code == 200
    assert (await async_client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (await delete_account(async_client, user, headers=headers)).status_code == 401
