"""
Subscriptions: the free trial, the paid plan (through Paddle) and what a
person may do without one.

  * Everyone gets TRIAL_DAYS free from sign-up, no card needed. Accounts made
    before BILLING_STARTS_AT get theirs from that day instead.
  * One plan, PLAN_MAX_PCS PCs, paid monthly or yearly through Paddle (the
    merchant of record: it takes the payment, charges the tax and sends the
    receipt). Paddle tells us about the plan through webhooks
    (POST /billing/paddle/webhook), copied onto User.subscription.
  * Without a trial or a plan the account is read-only ("paused"): the person
    can sign in and look at what's stored, but new readings aren't stored,
    alerts stop and Lectio AI and fixes don't run. After UNPAID_DELETE_DAYS
    the PCs and their data are removed (BillingWatch).

With BILLING_ENABLED off (the default until Paddle is set up) none of this
applies: everyone has full use, as before. Owners (OWNER_EMAILS) never pay.
"""

import asyncio
import hashlib
import hmac
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from beanie import PydanticObjectId
from fastapi import HTTPException, status

from app.core.config import settings
from app.models.billing import BillingReceipt, PaddleEvent, Subscription
from app.models.telemetry import Device
from app.models.user import BillingState, User

logger = logging.getLogger(__name__)

PAID = ("active", "past_due", "trialing")  # Paddle statuses that still give full use
SIGNATURE_TOLERANCE = timedelta(minutes=5)
WATCH_EVERY_SECONDS = 3600
PAUSED_DETAIL = "Your free trial has ended. Subscribe in Settings > Billing to use this again."


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _parse_time(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        return _aware(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


# ------------------------------------------------------------------ access

def billing_applies(user: User) -> bool:
    from app.api.deps import is_owner  # deps imports models only; avoids a cycle at import time
    return settings.BILLING_ENABLED and not is_owner(user)


def trial_ends_at(user: User) -> datetime:
    start = _aware(user.created_at) or datetime.now(timezone.utc)
    launch = _aware(settings.BILLING_STARTS_AT)
    if launch and launch > start:
        start = launch
    return start + timedelta(days=settings.TRIAL_DAYS)


def _plan_ended_at(sub: Subscription) -> Optional[datetime]:
    """When a plan that no longer gives full use stopped giving it."""
    return _aware(sub.canceled_at) or _aware(sub.cancel_at) or _aware(sub.current_period_end) or _aware(sub.event_at)


def access(user: User, now: Optional[datetime] = None) -> Optional[BillingState]:
    """The person's trial or plan, or None when billing doesn't apply to them."""
    if not billing_applies(user):
        return None
    now = now or datetime.now(timezone.utc)
    sub = user.subscription
    trial_end = trial_ends_at(user)
    if sub and sub.status in PAID:
        return BillingState(state="past_due" if sub.status == "past_due" else "active", trial_ends_at=trial_end)
    if now < trial_end:
        return BillingState(state="trialing", trial_ends_at=trial_end,
                            days_left=max(1, math.ceil((trial_end - now).total_seconds() / 86400)))
    since = trial_end
    if sub is not None:
        ended = _plan_ended_at(sub)
        if ended and ended > since:
            since = ended
    return BillingState(state="paused", trial_ends_at=trial_end, paused_since=since,
                        delete_at=since + timedelta(days=settings.UNPAID_DELETE_DAYS))


def has_full_use(user: Optional[User], now: Optional[datetime] = None) -> bool:
    if user is None:
        return False
    state = access(user, now)
    return state is None or state.state != "paused"


async def owner_of(device: Device) -> Optional[User]:
    from app.api.deps import load_user
    return await load_user(str(device.user_id))


async def device_may_report(device: Device) -> bool:
    """May this PC's readings be stored (and checked for alerts)?"""
    if not settings.BILLING_ENABLED:
        return True
    return has_full_use(await owner_of(device))


def require_full_use(user: User) -> None:
    """For actions a paused account can't take (Lectio AI, fixes): 402."""
    if not has_full_use(user):
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=PAUSED_DETAIL)


async def check_pc_limit(user: User, system_uuid: str) -> None:
    """Refuse a new PC beyond the plan's PLAN_MAX_PCS (re-linking one already on the account is fine)."""
    if not billing_applies(user):
        return
    others = await Device.find(
        Device.user_id == user.id, Device.is_active == True, Device.system_uuid != system_uuid,  # noqa: E712
    ).count()
    if others >= settings.PLAN_MAX_PCS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(f"Your Lectio plan covers {settings.PLAN_MAX_PCS} PCs and this account already has "
                    f"{others}. Remove one on the website (My PCs) to add this PC."),
        )


# ------------------------------------------------------------------ Paddle API

class PaddleError(Exception):
    pass


def paddle_ready() -> bool:
    return bool(settings.PADDLE_API_KEY)


def _api_base() -> str:
    return "https://api.paddle.com" if settings.PADDLE_ENV == "production" else "https://sandbox-api.paddle.com"


async def paddle_api(method: str, path: str, body: Optional[dict] = None) -> dict:
    """One call to Paddle's API; its "data", or PaddleError."""
    if not paddle_ready():
        raise PaddleError("Paddle isn't set up (PADDLE_API_KEY)")
    try:
        async with httpx.AsyncClient(base_url=_api_base(), timeout=15) as client:
            r = await client.request(method, path, json=body,
                                     headers={"Authorization": f"Bearer {settings.PADDLE_API_KEY}"})
    except httpx.HTTPError as e:
        raise PaddleError(f"Paddle didn't answer: {e}") from e
    if r.status_code >= 400:
        logger.warning("Paddle %s %s -> %s %s", method, path, r.status_code, r.text[:300])
        raise PaddleError(f"Paddle refused the request ({r.status_code})")
    return (r.json() or {}).get("data") or {}


async def cancel_now(user: User) -> None:
    """Stop the plan straight away (the account is being deleted); never raises."""
    sub = user.subscription
    if not sub or sub.status not in PAID or not paddle_ready():
        return
    try:
        await paddle_api("POST", f"/subscriptions/{sub.paddle_subscription_id}/cancel",
                         {"effective_from": "immediately"})
    except PaddleError as e:
        logger.error("Couldn't cancel subscription %s of a deleted account: %s", sub.paddle_subscription_id, e)


# ------------------------------------------------------------------ webhooks

def signature_ok(raw: bytes, header: Optional[str], secret: str, now: Optional[datetime] = None) -> bool:
    """Paddle-Signature: "ts=<unix>;h1=<hex HMAC-SHA256 of '<ts>:<body>'>"."""
    if not header or not secret:
        return False
    parts = [p.strip().split("=", 1) for p in header.split(";") if "=" in p]
    ts = next((v for k, v in parts if k == "ts"), None)
    given = [v for k, v in parts if k == "h1"]  # more than one while the secret is being rotated
    if not ts or not given or not ts.isdigit():
        return False
    now = now or datetime.now(timezone.utc)
    if abs(now - datetime.fromtimestamp(int(ts), timezone.utc)) > SIGNATURE_TOLERANCE:
        return False
    expected = hmac.new(secret.encode(), ts.encode() + b":" + raw, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, g) for g in given)


async def _find_user(data: dict) -> Optional[User]:
    user_id = (data.get("custom_data") or {}).get("user_id")
    if user_id:
        try:
            user = await User.get(PydanticObjectId(user_id))
        except Exception:
            user = None
        if user:
            return user
    sub_id = data.get("subscription_id") or (data.get("id") if str(data.get("id", "")).startswith("sub_") else None)
    if sub_id:
        user = await User.find_one({"subscription.paddle_subscription_id": sub_id})
        if user:
            return user
    if data.get("customer_id"):
        return await User.find_one({"subscription.paddle_customer_id": data["customer_id"]})
    return None


def _cycle(data: dict) -> Optional[str]:
    for item in data.get("items") or []:
        interval = ((item.get("price") or {}).get("billing_cycle") or {}).get("interval")
        if interval in ("month", "year"):
            return interval
    interval = (data.get("billing_cycle") or {}).get("interval")
    return interval if interval in ("month", "year") else None


def _price_id(data: dict) -> Optional[str]:
    for item in data.get("items") or []:
        pid = (item.get("price") or {}).get("id")
        if pid:
            return pid
    return None


async def _apply_subscription(data: dict, occurred_at: Optional[datetime]) -> None:
    user = await _find_user(data)
    if user is None:
        logger.warning("Paddle subscription %s: no Lectio account matches", data.get("id"))
        return
    old = user.subscription
    if old and old.paddle_subscription_id == data.get("id") and old.event_at and occurred_at and occurred_at < _aware(old.event_at):
        return  # an older event arriving late
    change = data.get("scheduled_change") or {}
    period = data.get("current_billing_period") or {}
    user.subscription = Subscription(
        paddle_subscription_id=data["id"],
        paddle_customer_id=data.get("customer_id"),
        status=data.get("status") or "active",
        cycle=_cycle(data),
        price_id=_price_id(data),
        current_period_end=_parse_time(period.get("ends_at")) or _parse_time(data.get("next_billed_at")),
        cancel_at=_parse_time(change.get("effective_at")) if change.get("action") == "cancel" else None,
        canceled_at=_parse_time(data.get("canceled_at")),
        event_at=occurred_at,
    )
    if user.subscription.status in PAID:
        user.unpaid_data_removed_at = None
    await user.save()
    logger.info("Account %s: subscription %s is %s", user.id, data["id"], user.subscription.status)


def _money(amount: Any) -> str:
    try:
        return f"{int(amount) / 100:.2f}"  # Paddle sends the lowest unit (cents)
    except (TypeError, ValueError):
        return str(amount or "0")


async def _apply_transaction(data: dict) -> None:
    user = await _find_user(data)
    if user is None:
        logger.warning("Paddle transaction %s: no Lectio account matches", data.get("id"))
        return
    if await BillingReceipt.find_one(BillingReceipt.paddle_transaction_id == data["id"]):
        return
    totals = (data.get("details") or {}).get("totals") or {}
    card = {}
    for payment in data.get("payments") or []:
        card = ((payment.get("method_details") or {}).get("card")) or card
    expiry = None
    if card.get("expiry_month") and card.get("expiry_year"):
        expiry = f"{int(card['expiry_month']):02d}/{str(card['expiry_year'])[-2:]}"
    cycle = _cycle(data)
    await BillingReceipt(
        paddle_transaction_id=data["id"],
        user_id=user.id,
        billed_at=_parse_time(data.get("billed_at")) or _parse_time(data.get("created_at")) or datetime.now(timezone.utc),
        total=_money(totals.get("grand_total") or totals.get("total")),
        currency=data.get("currency_code") or "USD",
        invoice_number=data.get("invoice_number"),
        description=f"Lectio {'yearly' if cycle == 'year' else 'monthly'}" if cycle else "Lectio",
        card_brand=card.get("type"),
        card_last4=card.get("last4"),
        card_expiry=expiry,
    ).insert()


async def handle_event(event: dict) -> bool:
    """Apply one verified webhook. False if it was already handled."""
    event_id, event_type = event.get("event_id"), event.get("event_type") or ""
    if not event_id:
        return False
    if await PaddleEvent.find_one(PaddleEvent.event_id == event_id):
        return False
    data = event.get("data") or {}
    occurred_at = _parse_time(event.get("occurred_at"))
    if event_type.startswith("subscription.") and data.get("id"):
        await _apply_subscription(data, occurred_at)
    elif event_type == "transaction.completed" and data.get("id"):
        await _apply_transaction(data)
    await PaddleEvent(event_id=event_id, event_type=event_type).insert()
    return True


# ------------------------------------------------------------------ removing unpaid PCs

async def remove_unpaid(now: Optional[datetime] = None) -> int:
    """Remove the PCs of accounts paused for UNPAID_DELETE_DAYS. Returns how many accounts."""
    if not settings.BILLING_ENABLED:
        return 0
    from app.services.device_removal import remove_device

    now = now or datetime.now(timezone.utc)
    owners = await Device.get_pymongo_collection().distinct("user_id", {"is_active": True})
    done = 0
    for user_id in owners:
        user = await User.get(user_id)
        if user is None or user.unpaid_data_removed_at is not None:
            continue
        state = access(user, now)
        if state is None or state.state != "paused" or not state.delete_at or state.delete_at > now:
            continue
        for device in await Device.find(Device.user_id == user.id).to_list():
            await remove_device(device, by="unpaid")
        user.unpaid_data_removed_at = now
        await user.save()
        done += 1
        logger.info("Account %s: PCs removed after %s days without a plan", user.id, settings.UNPAID_DELETE_DAYS)
    return done


class BillingWatch:
    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if settings.BILLING_ENABLED and self._task is None:
            self._task = asyncio.create_task(self._run(), name="billing-watch")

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
            await asyncio.sleep(WATCH_EVERY_SECONDS)
            try:
                await remove_unpaid()
            except Exception:
                logger.exception("Billing watch failed")


billing_watch = BillingWatch()
