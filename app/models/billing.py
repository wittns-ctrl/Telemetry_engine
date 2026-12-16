"""
Subscriptions, paid through Paddle (app/services/billing.py, app/api/v1/billing.py).

A person's plan lives on their User record (User.subscription), copied from
Paddle's webhooks; receipts are kept here so Settings > Billing can list them
without asking Paddle each time. PaddleEvent remembers which webhooks were
already handled, since Paddle may send one more than once.
"""

from datetime import datetime, timezone
from typing import Literal, Optional

from beanie import Document, Indexed, PydanticObjectId
from pydantic import BaseModel, Field
from pymongo import DESCENDING, IndexModel


class Subscription(BaseModel):
    """The person's Paddle subscription, as its last webhook described it."""

    paddle_subscription_id: str
    paddle_customer_id: Optional[str] = None
    # Paddle's status: active, past_due (a payment failed; Paddle is retrying),
    # paused, canceled, trialing.
    status: str
    cycle: Optional[Literal["month", "year"]] = None
    price_id: Optional[str] = None
    current_period_end: Optional[datetime] = None  # the next payment, while active
    cancel_at: Optional[datetime] = None            # set when cancelled for the end of the period
    canceled_at: Optional[datetime] = None
    # occurred_at of the event this came from; older events are ignored.
    event_at: Optional[datetime] = None


class BillingReceipt(Document):
    paddle_transaction_id: Indexed(str, unique=True)
    user_id: PydanticObjectId
    billed_at: datetime
    total: str                    # "5.00", in the currency below
    currency: str = "USD"
    invoice_number: Optional[str] = None
    description: str = "Lectio"
    # The card it was paid with; the newest receipt's is shown as "Paying with".
    card_brand: Optional[str] = None
    card_last4: Optional[str] = None
    card_expiry: Optional[str] = None   # "08/28"

    class Settings:
        name = "billing_receipt"
        indexes = [IndexModel([("user_id", 1), ("billed_at", DESCENDING)], name="user_billed")]


class PaddleEvent(Document):
    event_id: Indexed(str, unique=True)
    event_type: str
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "paddle_event"
        # Paddle retries for a few days at most; a month is plenty.
        indexes = [IndexModel([("received_at", 1)], name="expire", expireAfterSeconds=30 * 86400)]
