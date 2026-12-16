"""
Settings > Billing and Paddle's webhooks (rules in app/services/billing.py).

  GET  /billing/config                public: is billing on, prices, Paddle.js token
  GET  /billing                       the signed-in person's trial or plan, card, receipts
  POST /billing/portal                a link into Paddle's customer portal (manage, card, cancel)
  POST /billing/switch-yearly         move a monthly plan to yearly
  GET  /billing/receipts/{id}/pdf     a short-lived link to a receipt's PDF
  POST /billing/paddle/webhook        Paddle's notifications (signed)
"""

import json
import logging
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.core.config import settings
from app.models.billing import BillingReceipt
from app.models.telemetry import Device
from app.models.user import BillingState, User
from app.services import billing

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Billing"])


class Price(BaseModel):
    id: str
    label: str


class BillingConfig(BaseModel):
    enabled: bool
    environment: str
    client_token: Optional[str] = None
    monthly: Optional[Price] = None
    yearly: Optional[Price] = None
    trial_days: int
    max_pcs: int


@router.get("/billing/config", response_model=BillingConfig, summary="Billing: Prices and Checkout Settings")
async def billing_config():
    ready = settings.BILLING_ENABLED and bool(settings.PADDLE_CLIENT_TOKEN)
    return BillingConfig(
        enabled=settings.BILLING_ENABLED,
        environment=settings.PADDLE_ENV,
        client_token=settings.PADDLE_CLIENT_TOKEN if ready else None,
        monthly=Price(id=settings.PADDLE_PRICE_MONTHLY, label=settings.PLAN_PRICE_MONTHLY) if ready and settings.PADDLE_PRICE_MONTHLY else None,
        yearly=Price(id=settings.PADDLE_PRICE_YEARLY, label=settings.PLAN_PRICE_YEARLY) if ready and settings.PADDLE_PRICE_YEARLY else None,
        trial_days=settings.TRIAL_DAYS,
        max_pcs=settings.PLAN_MAX_PCS,
    )


class ReceiptOut(BaseModel):
    id: str
    billed_at: datetime
    total: str
    currency: str
    description: str


class Card(BaseModel):
    brand: Optional[str] = None
    last4: str
    expiry: Optional[str] = None


class BillingOut(BaseModel):
    applies: bool                       # false: billing off, or an owner account
    access: Optional[BillingState] = None
    cycle: Optional[Literal["month", "year"]] = None
    price: Optional[str] = None         # "$5"
    next_payment_at: Optional[datetime] = None
    cancel_at: Optional[datetime] = None
    card: Optional[Card] = None
    pcs_used: int
    max_pcs: int
    receipts: list[ReceiptOut] = []


@router.get("/billing", response_model=BillingOut, summary="Billing: Your Plan")
async def my_billing(current_user: User = Depends(get_current_user)):
    state = billing.access(current_user)
    sub = current_user.subscription
    receipts = await BillingReceipt.find(BillingReceipt.user_id == current_user.id).sort("-billed_at").limit(24).to_list()
    paid = sub is not None and sub.status in billing.PAID
    card = next((r for r in receipts if r.card_last4), None)
    return BillingOut(
        applies=state is not None,
        access=state,
        cycle=sub.cycle if paid else None,
        price=(settings.PLAN_PRICE_YEARLY if sub.cycle == "year" else settings.PLAN_PRICE_MONTHLY) if paid else None,
        next_payment_at=sub.current_period_end if paid and not sub.cancel_at else None,
        cancel_at=sub.cancel_at if paid else None,
        card=Card(brand=card.card_brand, last4=card.card_last4, expiry=card.card_expiry) if card else None,
        pcs_used=await Device.find(Device.user_id == current_user.id, Device.is_active == True).count(),  # noqa: E712
        max_pcs=settings.PLAN_MAX_PCS,
        receipts=[ReceiptOut(id=str(r.id), billed_at=r.billed_at, total=r.total, currency=r.currency,
                             description=r.description) for r in receipts],
    )


def _paid_subscription(user: User):
    sub = user.subscription
    if not sub or sub.status not in billing.PAID or not sub.paddle_customer_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You don't have a plan to manage yet.")
    return sub


class PortalRequest(BaseModel):
    target: Literal["overview", "payment", "cancel"] = "overview"


class Link(BaseModel):
    url: str


@router.post("/billing/portal", response_model=Link, summary="Billing: Open Paddle's Customer Portal")
async def billing_portal(body: PortalRequest, current_user: User = Depends(get_current_user)):
    sub = _paid_subscription(current_user)
    try:
        data = await billing.paddle_api("POST", f"/customers/{sub.paddle_customer_id}/portal-sessions",
                                        {"subscription_ids": [sub.paddle_subscription_id]})
    except billing.PaddleError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Paddle didn't answer. Try again in a minute.")
    urls = data.get("urls") or {}
    url = (urls.get("general") or {}).get("overview")
    for item in urls.get("subscriptions") or []:
        if item.get("id") == sub.paddle_subscription_id:
            if body.target == "cancel":
                url = item.get("cancel_subscription") or url
            elif body.target == "payment":
                url = item.get("update_subscription_payment_method") or url
    if not url:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Paddle didn't send a link. Try again in a minute.")
    return Link(url=url)


@router.post("/billing/switch-yearly", status_code=status.HTTP_204_NO_CONTENT, summary="Billing: Switch to Yearly")
async def switch_yearly(current_user: User = Depends(get_current_user)):
    sub = _paid_subscription(current_user)
    if sub.cycle == "year":
        return
    if not settings.PADDLE_PRICE_YEARLY:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Yearly plans aren't available yet.")
    try:
        await billing.paddle_api("PATCH", f"/subscriptions/{sub.paddle_subscription_id}", {
            "items": [{"price_id": settings.PADDLE_PRICE_YEARLY, "quantity": 1}],
            "proration_billing_mode": "prorated_immediately",
        })
    except billing.PaddleError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Paddle couldn't switch the plan. Try again in a minute.")
    # Paddle's subscription.updated webhook brings the new cycle.


@router.get("/billing/receipts/{receipt_id}/pdf", response_model=Link, summary="Billing: A Receipt's PDF")
async def receipt_pdf(receipt_id: str, current_user: User = Depends(get_current_user)):
    try:
        from beanie import PydanticObjectId
        receipt = await BillingReceipt.get(PydanticObjectId(receipt_id))
    except Exception:
        receipt = None
    if receipt is None or receipt.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt not found")
    try:
        data = await billing.paddle_api("GET", f"/transactions/{receipt.paddle_transaction_id}/invoice")
    except billing.PaddleError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Paddle didn't answer. Try again in a minute.")
    if not data.get("url"):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Paddle didn't send the PDF. Try again in a minute.")
    return Link(url=data["url"])


@router.post("/billing/paddle/webhook", status_code=status.HTTP_200_OK, summary="Paddle: Notifications", include_in_schema=False)
async def paddle_webhook(request: Request):
    raw = await request.body()
    if not billing.signature_ok(raw, request.headers.get("Paddle-Signature"), settings.PADDLE_WEBHOOK_SECRET):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bad signature")
    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Not JSON")
    await billing.handle_event(event)
    return {"ok": True}
