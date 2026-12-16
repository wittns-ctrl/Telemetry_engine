"""Subscriptions: the 14-day trial, Paddle's webhooks, the 3-PC plan and the read-only (paused) account."""

import hashlib
import hmac
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.core.security import hash_token
from app.models.billing import BillingReceipt, PaddleEvent
from app.models.removed_device import RemovedDevice
from app.models.telemetry import Device, TelemetrySnapshotDocument
from app.models.user import User
from app.services import billing, offline_watch

KEY = "billing-test-device-key-0123456789"
AGENT = {"X-Device-Key": KEY}
SECRET = "pdl_ntfset_test_secret"
WEBHOOK = "/api/v1/billing/paddle/webhook"


@pytest.fixture
def billing_on(monkeypatch):
    monkeypatch.setattr(settings, "BILLING_ENABLED", True)
    monkeypatch.setattr(settings, "BILLING_STARTS_AT", None)
    monkeypatch.setattr(settings, "PADDLE_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(settings, "PADDLE_API_KEY", "pdl_test_key")
    monkeypatch.setattr(settings, "PADDLE_PRICE_MONTHLY", "pri_month")
    monkeypatch.setattr(settings, "PADDLE_PRICE_YEARLY", "pri_year")


@pytest.fixture
async def keyed_device(test_device):
    test_device.ingest_key_hash = hash_token(KEY)
    await test_device.save()
    return test_device


async def _age(user: User, days: int) -> None:
    user.created_at = datetime.now(timezone.utc) - timedelta(days=days)
    await user.save()


def _batch(n=2):
    now = datetime.now(timezone.utc)
    return {"readings": [{"event_id": f"evt-bill-{i:04d}", "timestamp": (now - timedelta(seconds=i)).isoformat(),
                          "sensor_id": "agent-1"} for i in range(n)]}


def _signed(body: dict, secret: str = SECRET, ts: int | None = None) -> tuple[bytes, dict]:
    raw = json.dumps(body).encode()
    ts = ts or int(time.time())
    h1 = hmac.new(secret.encode(), f"{ts}:".encode() + raw, hashlib.sha256).hexdigest()
    return raw, {"Paddle-Signature": f"ts={ts};h1={h1}", "Content-Type": "application/json"}


def _subscription_event(user: User, status="active", interval="month", event_id=None, **extra) -> dict:
    now = datetime.now(timezone.utc)
    data = {
        "id": "sub_01test", "status": status, "customer_id": "ctm_01test",
        "custom_data": {"user_id": str(user.id)},
        "items": [{"price": {"id": "pri_month" if interval == "month" else "pri_year",
                             "billing_cycle": {"interval": interval, "frequency": 1}}}],
        "current_billing_period": {"starts_at": now.isoformat(), "ends_at": (now + timedelta(days=30)).isoformat()},
        "scheduled_change": None,
    }
    data.update(extra)
    return {"event_id": event_id or f"evt_{uuid.uuid4().hex}", "event_type": f"subscription.{'created' if status == 'active' else 'updated'}",
            "occurred_at": now.isoformat(), "data": data}


# ------------------------------------------------------------------ trial and access

async def test_billing_off_changes_nothing(async_client, auth_headers, test_user, keyed_device):
    await _age(test_user, 60)
    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["billing"] is None
    r = await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=_batch())
    assert r.status_code == 202 and r.json()["stored"] == 2


async def test_new_account_is_on_a_14_day_trial(async_client, auth_headers, billing_on):
    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["billing"]["state"] == "trialing"
    assert me["billing"]["days_left"] == 14


async def test_older_accounts_get_their_trial_from_launch(async_client, auth_headers, test_user, billing_on, monkeypatch):
    await _age(test_user, 300)
    monkeypatch.setattr(settings, "BILLING_STARTS_AT", datetime.now(timezone.utc) - timedelta(days=4))
    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["billing"]["state"] == "trialing" and me["billing"]["days_left"] == 10


async def test_after_the_trial_the_account_is_read_only(async_client, auth_headers, test_user, keyed_device, billing_on):
    await _age(test_user, 20)
    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["billing"]["state"] == "paused"
    paused = datetime.fromisoformat(me["billing"]["paused_since"])
    assert datetime.fromisoformat(me["billing"]["delete_at"]) - paused == timedelta(days=30)

    # Readings are accepted (the agent drops them) but not stored.
    r = await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=_batch(3))
    assert r.status_code == 202
    assert r.json() == {"status": "paused", "received": 3, "stored": 0, "duplicates": 0, "too_old": 0}
    assert await TelemetrySnapshotDocument.find(TelemetrySnapshotDocument.device_id == keyed_device.id).count() == 0
    one = await async_client.post("/api/v1/telemetry/ingest", headers=AGENT,
                                  json={"timestamp": datetime.now(timezone.utc).isoformat(), "sensor_id": "agent-1"})
    assert one.status_code == 202 and one.json()["snapshot_id"] is None

    # Past data stays readable; Lectio AI and fixes are refused.
    assert (await async_client.get("/api/v1/devices", headers=auth_headers)).status_code == 200
    r = await async_client.post("/api/v1/diagnostics/analyze", headers=auth_headers,
                                json={"alert_id": "0" * 24, "device_id": str(keyed_device.id)})
    assert r.status_code == 402 and "trial has ended" in r.json()["detail"]
    r = await async_client.post(f"/api/v1/devices/{keyed_device.id}/fixes", headers=auth_headers, json={"action": "flush_dns"})
    assert r.status_code == 402


async def test_owners_never_pay(async_client, auth_headers, test_user, keyed_device, billing_on, monkeypatch):
    monkeypatch.setattr(settings, "OWNER_EMAILS", "test@example.com")
    await _age(test_user, 90)
    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["billing"] is None
    r = await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=_batch())
    assert r.json()["stored"] == 2


async def test_no_offline_alert_for_a_paused_account(test_user, keyed_device, billing_on):
    await _age(test_user, 20)
    silent = datetime.now(timezone.utc) - timedelta(minutes=settings.OFFLINE_ALERT_MINUTES + 2)
    keyed_device.last_seen = keyed_device.agent_last_seen = silent
    await keyed_device.save()
    assert await offline_watch.notice_silent(datetime.now(timezone.utc)) == []


# ------------------------------------------------------------------ the 3-PC plan

async def test_a_fourth_pc_is_refused(async_client, auth_headers, test_user, billing_on):
    for i in range(3):
        await Device(user_id=test_user.id, device_name=f"PC {i}", system_uuid=f"uuid-pc-{i:04d}", is_active=True).insert()
    r = await async_client.post("/api/v1/devices/register", headers=auth_headers,
                                json={"device_name": "PC 4", "system_uuid": "uuid-pc-0004"})
    assert r.status_code == 403 and "covers 3 PCs" in r.json()["detail"]
    # Linking one of the three again is fine.
    r = await async_client.post("/api/v1/devices/register", headers=auth_headers,
                                json={"device_name": "PC 0", "system_uuid": "uuid-pc-0000"})
    assert r.status_code == 201


# ------------------------------------------------------------------ Paddle webhooks

async def test_webhook_needs_a_valid_signature(async_client, test_user, billing_on):
    raw, headers = _signed(_subscription_event(test_user), secret="wrong-secret")
    assert (await async_client.post(WEBHOOK, content=raw, headers=headers)).status_code == 401
    raw, headers = _signed(_subscription_event(test_user), ts=int(time.time()) - 3600)  # replayed
    assert (await async_client.post(WEBHOOK, content=raw, headers=headers)).status_code == 401
    assert (await async_client.post(WEBHOOK, content=raw)).status_code == 401


async def test_paying_restores_full_use(async_client, auth_headers, test_user, keyed_device, billing_on):
    await _age(test_user, 20)
    event = _subscription_event(test_user)
    raw, headers = _signed(event)
    assert (await async_client.post(WEBHOOK, content=raw, headers=headers)).status_code == 200
    # The same event again is ignored.
    assert (await async_client.post(WEBHOOK, content=raw, headers=headers)).status_code == 200
    assert await PaddleEvent.find(PaddleEvent.event_id == event["event_id"]).count() == 1

    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["billing"]["state"] == "active"
    r = await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=_batch())
    assert r.json()["stored"] == 2

    tx = {"event_id": "evt_tx_1", "event_type": "transaction.completed", "occurred_at": datetime.now(timezone.utc).isoformat(),
          "data": {"id": "txn_01test", "status": "completed", "customer_id": "ctm_01test", "subscription_id": "sub_01test",
                   "custom_data": {"user_id": str(test_user.id)}, "currency_code": "USD", "invoice_number": "325-10001",
                   "billed_at": datetime.now(timezone.utc).isoformat(), "details": {"totals": {"grand_total": "500"}},
                   "items": [{"price": {"id": "pri_month", "billing_cycle": {"interval": "month"}}}],
                   "payments": [{"method_details": {"type": "card", "card": {"type": "visa", "last4": "4242",
                                                                            "expiry_month": 8, "expiry_year": 2028}}}]}}
    raw, headers = _signed(tx)
    assert (await async_client.post(WEBHOOK, content=raw, headers=headers)).status_code == 200

    b = (await async_client.get("/api/v1/billing", headers=auth_headers)).json()
    assert b["applies"] is True and b["cycle"] == "month" and b["price"] == "$5"
    assert b["next_payment_at"] is not None and b["cancel_at"] is None
    assert b["card"] == {"brand": "visa", "last4": "4242", "expiry": "08/28"}
    assert b["pcs_used"] == 1 and b["max_pcs"] == 3
    assert [(r["total"], r["description"]) for r in b["receipts"]] == [("5.00", "Lectio monthly")]


async def test_a_cancelled_plan_runs_to_the_end_of_its_period(async_client, auth_headers, test_user, billing_on):
    await _age(test_user, 40)
    end = datetime.now(timezone.utc) + timedelta(days=10)
    event = _subscription_event(test_user, scheduled_change={"action": "cancel", "effective_at": end.isoformat()})
    raw, headers = _signed(event)
    await async_client.post(WEBHOOK, content=raw, headers=headers)
    b = (await async_client.get("/api/v1/billing", headers=auth_headers)).json()
    assert b["access"]["state"] == "active" and b["cancel_at"] and b["next_payment_at"] is None

    # Paddle then ends it: read-only from the cancellation, data removed 30 days later.
    gone = datetime.now(timezone.utc) - timedelta(days=1)
    raw, headers = _signed(_subscription_event(test_user, status="canceled", canceled_at=gone.isoformat()))
    await async_client.post(WEBHOOK, content=raw, headers=headers)
    me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
    assert me["billing"]["state"] == "paused"
    assert abs(datetime.fromisoformat(me["billing"]["paused_since"]) - gone) < timedelta(seconds=1)


async def test_an_older_event_doesnt_undo_a_newer_one(test_user, billing_on):
    newer = _subscription_event(test_user, status="canceled", canceled_at=datetime.now(timezone.utc).isoformat())
    older = _subscription_event(test_user)
    older["occurred_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    await billing.handle_event(newer)
    await billing.handle_event(older)
    assert (await User.get(test_user.id)).subscription.status == "canceled"


# ------------------------------------------------------------------ managing the plan

async def test_switch_to_yearly_asks_paddle(async_client, auth_headers, test_user, billing_on):
    await billing.handle_event(_subscription_event(test_user))
    with patch.object(billing, "paddle_api", AsyncMock(return_value={})) as api:
        r = await async_client.post("/api/v1/billing/switch-yearly", headers=auth_headers)
    assert r.status_code == 204
    method, path, body = api.await_args.args
    assert (method, path) == ("PATCH", "/subscriptions/sub_01test")
    assert body["items"] == [{"price_id": "pri_year", "quantity": 1}]


async def test_portal_link_for_changing_the_card(async_client, auth_headers, test_user, billing_on):
    r = await async_client.post("/api/v1/billing/portal", headers=auth_headers, json={"target": "payment"})
    assert r.status_code == 409  # no plan yet
    await billing.handle_event(_subscription_event(test_user))
    urls = {"general": {"overview": "https://customer-portal.paddle.com/x"},
            "subscriptions": [{"id": "sub_01test", "cancel_subscription": "https://c/cancel",
                               "update_subscription_payment_method": "https://c/card"}]}
    with patch.object(billing, "paddle_api", AsyncMock(return_value={"urls": urls})):
        r = await async_client.post("/api/v1/billing/portal", headers=auth_headers, json={"target": "payment"})
    assert r.json() == {"url": "https://c/card"}


async def test_receipts_belong_to_their_owner(async_client, auth_headers, other_auth_headers, test_user, billing_on):
    receipt = BillingReceipt(paddle_transaction_id="txn_x", user_id=test_user.id,
                             billed_at=datetime.now(timezone.utc), total="5.00")
    await receipt.insert()
    url = f"/api/v1/billing/receipts/{receipt.id}/pdf"
    assert (await async_client.get(url, headers=other_auth_headers)).status_code == 404
    with patch.object(billing, "paddle_api", AsyncMock(return_value={"url": "https://pdf"})):
        r = await async_client.get(url, headers=auth_headers)
    assert r.json() == {"url": "https://pdf"}


async def test_deleting_the_account_cancels_the_plan(async_client, auth_headers, test_user, billing_on):
    await billing.handle_event(_subscription_event(test_user))
    with patch.object(billing, "paddle_api", AsyncMock(return_value={})) as api:
        r = await async_client.request("DELETE", "/api/v1/auth/account", headers=auth_headers,
                                       json={"password": "TestPassword123"})
    assert r.status_code == 200
    api.assert_awaited_once_with("POST", "/subscriptions/sub_01test/cancel", {"effective_from": "immediately"})


# ------------------------------------------------------------------ removing unpaid PCs

async def test_pcs_are_removed_30_days_after_the_trial(test_user, keyed_device, billing_on):
    await _age(test_user, 14 + 29)
    assert await billing.remove_unpaid() == 0
    await _age(test_user, 14 + 31)
    assert await billing.remove_unpaid() == 1
    assert await Device.get(keyed_device.id) is None
    # The agent is told it was removed (410) and offers to uninstall itself.
    assert await RemovedDevice.find_one(RemovedDevice.ingest_key_hash == hash_token(KEY))
    assert (await User.get(test_user.id)).unpaid_data_removed_at is not None
